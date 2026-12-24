#!/usr/bin/env python3
"""v4.4 preflight: size estimate + host free space before asset downloads."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bot

MB = 1024 * 1024


def html(url, body):
    return bot.FetchResult(url, "text/html", "utf-8", body.encode())


def site(asset_count=3, asset_bytes=1000):
    pages = {"https://example.com/": html(
        "https://example.com/",
        "<html><body>" + "".join(
            f'<img src="/img/{i}.png">' for i in range(asset_count))
        + "</body></html>")}
    for i in range(asset_count):
        url = f"https://example.com/img/{i}.png"
        pages[url] = bot.FetchResult(url, "image/png", "utf-8",
                                     b"x" * asset_bytes)
    return pages


def fetcher_for(pages, calls=None):
    def fetch(url, max_bytes):
        if calls is not None:
            calls.append(url)
        if url not in pages:
            raise bot.MirrorError("404")
        return pages[url]
    return fetch


class PreflightTests(unittest.TestCase):
    def test_fits_report_and_downloads(self):
        pages = site()
        reports = []
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "disk_free_bytes", return_value=2048 * MB):
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=500 * MB),
                fetcher=fetcher_for(pages),
                head_fetcher=lambda url: 1000,
                preflight=reports.append)
        self.assertEqual(len(reports), 1)
        report = reports[0]
        self.assertTrue(report["fits"])
        self.assertEqual(report["pages"], 1)
        self.assertEqual(report["queued_files"], 3)
        self.assertEqual(report["known_bytes"], 3000)
        self.assertEqual(report["unknown_files"], 0)
        self.assertGreater(report["needed_bytes"], 3000)
        self.assertEqual(result.pages, 1)
        text = bot.format_preflight_fa(report)
        self.assertIn("پیش‌بررسی قبل از دانلود", text)
        self.assertIn("فضای خالی هاست", text)
        self.assertIn("جا می‌شه", text)

    def test_does_not_fit_stops_before_assets(self):
        pages = site(asset_count=3)
        calls, reports = [], []
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "disk_free_bytes", return_value=10 * MB):
            with self.assertRaises(bot.PreflightError) as ctx:
                bot.mirror_site_multi(
                    "https://example.com/", Path(tmp) / "site",
                    bot.Config(disk_reserve_bytes=0),
                    fetcher=fetcher_for(pages, calls),
                    head_fetcher=lambda url: 50 * MB,
                    preflight=reports.append)
        # No asset was ever fetched; only the page crawl happened.
        self.assertFalse(any("/img/" in u for u in calls))
        self.assertFalse(ctx.exception.report["fits"])
        self.assertEqual(len(reports), 1)
        text = bot.format_preflight_fa(ctx.exception.report)
        self.assertIn("جا نمی‌شه", text)
        self.assertIn("/previews", text)
        self.assertIn("MAX_TOTAL_MB", text)

    def test_unknown_lengths_proceed_with_warning(self):
        pages = site()
        reports = []
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "disk_free_bytes", return_value=2048 * MB):
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=0),
                fetcher=fetcher_for(pages),
                head_fetcher=lambda url: None,
                preflight=reports.append)
        self.assertEqual(result.pages, 1)
        self.assertEqual(reports[0]["unknown_files"], 3)
        self.assertTrue(reports[0]["fits"])
        self.assertIn("تخمین قطعی نیست",
                      bot.format_preflight_fa(reports[0]))

    def test_estimate_deadline_counts_unknown(self):
        import time

        def slow_head(url):
            time.sleep(2)
            return 5

        known, count, unknown = bot.estimate_asset_sizes(
            [f"https://example.com/{i}.png" for i in range(4)],
            slow_head, workers=2, deadline_seconds=0.2)
        self.assertEqual((known, count, unknown), (0, 0, 4))

    def test_host_status_message_numbers(self):
        text = bot.format_host_status_fa(2 * 1024 * MB, 500 * MB)
        self.assertIn("وضعیت هاست", text)
        self.assertIn("2.0 GB", text)
        self.assertIn("500.0 MB", text)


if __name__ == "__main__":
    unittest.main()
