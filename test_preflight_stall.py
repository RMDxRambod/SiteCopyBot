#!/usr/bin/env python3
"""v4.4.9: preflight must never stall the copy (live: 602 pages done,
then frozen minutes HEAD-ing ~4867 assets)."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import bot

MB = 1024 * 1024


def html(url, body):
    return bot.FetchResult(url, "text/html", "utf-8", body.encode())


class PreflightStallTests(unittest.TestCase):
    def test_slow_head_abandoned_at_cap_with_heartbeat(self):
        beats = []

        def slow_head(url):
            time.sleep(5)
            return 1000

        started = time.monotonic()
        known, count, unknown = bot.estimate_asset_sizes(
            [f"https://example.com/{i}.png" for i in range(64)],
            slow_head, workers=8, deadline_seconds=1.0,
            heartbeat=lambda e, c, s: beats.append((e, c, s)))
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.5)          # not 5s+, not awaited
        self.assertEqual((known, count, unknown), (0, 0, 64))
        self.assertTrue(beats)                  # heartbeat fired

    def test_hard_cap_10s_even_if_config_says_60(self):
        cfg = bot.Config(preflight_timeout_seconds=60.0)
        # run_preflight clamps via estimate cap; direct check of cap const
        self.assertEqual(bot.PREFLIGHT_HARD_CAP_SEC, 10.0)
        with patch.dict("os.environ",
                        {"PREFLIGHT_TIMEOUT_SECONDS": "60"}):
            self.assertEqual(
                bot.Config.from_env().preflight_timeout_seconds, 10.0)
        self.assertEqual(cfg.preflight_timeout_seconds, 60.0)  # raw field

    def test_sample_max_300_and_extrapolates(self):
        calls = []

        def head(url):
            calls.append(url)
            return 1000

        estimated, known, unknown = bot.estimate_asset_sizes(
            [f"https://example.com/{i}.png" for i in range(4867)],
            head, workers=32, deadline_seconds=10.0)
        self.assertLessEqual(len(calls), 300)
        self.assertEqual(known, 300)
        self.assertEqual(estimated, 4867 * 1000)   # extrapolated
        self.assertEqual(unknown, 4867 - 300)

    def test_slow_preflight_still_downloads_and_status_phase(self):
        pages = {"https://example.com/": html(
            "https://example.com/",
            "<html><body>" + "".join(
                f'<img src="/img/{i}.png">' for i in range(5))
            + "</body></html>")}
        for i in range(5):
            url = f"https://example.com/img/{i}.png"
            pages[url] = bot.FetchResult(url, "image/png", "utf-8", b"x" * 10)

        def fetch(url, max_bytes):
            if url not in pages:
                raise bot.MirrorError("404")
            return pages[url]

        def slow_head(url):
            time.sleep(5)
            return 10

        phases = []
        with tempfile.TemporaryDirectory() as tmp:
            preview = Path(tmp) / "previews"
            cfg = bot.Config(disk_reserve_bytes=0, preview_dir=preview,
                             preflight_timeout_seconds=1.0)

            def beat(elapsed, checked, sampled):
                data = json.loads((preview / "_status.json").read_text())
                phases.append(data["phase"])

            started = time.monotonic()
            with patch.object(bot, "disk_free_bytes",
                              return_value=2048 * MB):
                result = bot.mirror_site_multi(
                    "https://example.com/", Path(tmp) / "site", cfg,
                    fetcher=fetch, head_fetcher=slow_head,
                    preflight_progress=beat)
            self.assertLess(time.monotonic() - started, 4.0)
            self.assertEqual(result.pages, 1)
            self.assertTrue(list((Path(tmp) / "site").rglob("*.png")))
            self.assertIn("preflight", phases)

    def test_incomplete_estimate_never_blocks(self):
        # Unknown sizes alone never block when the known lower bound
        # fits (disk guard backstop). v4.5.5: a lower bound that
        # already exceeds free space DOES block (see test_audit455).
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "disk_free_bytes", return_value=2048 * MB):
            report = bot.run_preflight(
                Path(tmp), bot.Config(disk_reserve_bytes=0), pages=602,
                page_bytes=100 * MB,
                queued_urls=[f"https://example.com/{i}.png"
                             for i in range(4867)],
                head_fetcher=lambda url: None)
        self.assertTrue(report["fits"])
        self.assertFalse(report["estimate_complete"])


if __name__ == "__main__":
    unittest.main()
