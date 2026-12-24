#!/usr/bin/env python3
"""v4.3.0: exhaustive caps, parallel asset downloads, disk guard.

Real case: example-site.com copy queued 4832 assets after 647 files at
~40 files/min sequentially; the user asked for caps raised so everything
copies. Defaults now: 5000 hard pages / 1000 default, 15000 files,
2 GB total, 100 MB per file, 100 subdomains, 8 parallel downloads,
500 MB disk reserve guard.
"""

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import bot


def asset(url, data=b"PNGDATA", ctype="image/png"):
    return bot.FetchResult(url, ctype, "utf-8", data)


class ExhaustiveCapsTests(unittest.TestCase):
    def test_new_defaults(self):
        config = bot.Config()
        self.assertEqual(config.hard_max_pages, 5000)
        self.assertEqual(config.default_max_pages, 1000)
        self.assertEqual(config.max_files, 15000)
        self.assertEqual(config.max_total_bytes, 2048 * 1024 * 1024)
        self.assertEqual(config.max_file_bytes, 100 * 1024 * 1024)
        self.assertEqual(config.download_workers, 8)
        self.assertEqual(bot.MAX_SUBDOMAINS, 100)
        self.assertEqual(bot.MAX_ASSET_QUEUE, 60000)

    def test_v42_defaults_in_env_migrate_up(self):
        legacy = {"MAX_FILES": "3000", "MAX_TOTAL_MB": "500",
                  "MAX_FILE_MB": "50", "DEFAULT_MAX_PAGES": "300"}
        with patch.dict(os.environ, legacy):
            config = bot.Config.from_env()
        self.assertEqual(config.max_files, 15000)
        self.assertEqual(config.max_total_bytes, 2048 * 1024 * 1024)
        self.assertEqual(config.max_file_bytes, 100 * 1024 * 1024)
        self.assertEqual(config.default_max_pages, 1000)

    def test_non_default_explicit_respected_and_workers_clamped(self):
        env = {"MAX_FILES": "3001", "DEFAULT_MAX_PAGES": "301",
               "DOWNLOAD_WORKERS": "99"}
        with patch.dict(os.environ, env):
            config = bot.Config.from_env()
        self.assertEqual(config.max_files, 3001)
        self.assertEqual(config.default_max_pages, 301)
        self.assertEqual(config.download_workers, 16)
        with patch.dict(os.environ, {"DOWNLOAD_WORKERS": "0"}):
            self.assertEqual(bot.Config.from_env().download_workers, 1)


class ParallelDownloaderTests(unittest.TestCase):
    def _downloader(self, tmp, fetcher, **cfg):
        config = bot.Config(disk_reserve_bytes=0, **cfg)
        return bot.AssetDownloader(Path(tmp), config, "example.com", fetcher)

    def test_downloads_run_in_parallel(self):
        lock = threading.Lock()
        state = {"active": 0, "peak": 0}

        def fetcher(url, max_bytes):
            with lock:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
            time.sleep(0.05)
            with lock:
                state["active"] -= 1
            return asset(url, data=url.encode())

        with tempfile.TemporaryDirectory() as tmp:
            dl = self._downloader(tmp, fetcher, download_workers=8)
            dl.enqueue([f"https://example.com/img/{i}.png" for i in range(40)])
            start = time.time()
            dl.process()
            elapsed = time.time() - start
            self.assertEqual(len(dl.mapping), 40)
            self.assertGreaterEqual(state["peak"], 4)
            self.assertLess(elapsed, 1.5)  # sequential would be ~2s+
            self.assertEqual(len(list(Path(tmp).rglob("*.png"))), 40)

    def test_caps_respected_under_parallelism(self):
        def fetcher(url, max_bytes):
            return asset(url, data=(url * 20).encode())

        with tempfile.TemporaryDirectory() as tmp:
            dl = self._downloader(tmp, fetcher, download_workers=8,
                                  max_files=10, max_total_bytes=10_000)
            dl.enqueue([f"https://example.com/img/{i}.png" for i in range(60)])
            dl.process()
            files = [p for p in Path(tmp).rglob("*") if p.is_file()]
            self.assertLessEqual(len(files), 10)
            self.assertLessEqual(dl.total_bytes, 10_000)
            self.assertGreater(len(dl.queue) + dl.cap_skipped, 0)

    def test_total_bytes_cap_atomic(self):
        def fetcher(url, max_bytes):
            return asset(url, data=(url + "x" * 500).encode())

        with tempfile.TemporaryDirectory() as tmp:
            dl = self._downloader(tmp, fetcher, download_workers=8,
                                  max_total_bytes=2000)
            dl.enqueue([f"https://example.com/img/{i}.png" for i in range(30)])
            dl.process()
            self.assertLessEqual(dl.total_bytes, 2000)

    def test_dedupe_and_failures_parallel(self):
        def fetcher(url, max_bytes):
            if "bad" in url:
                raise RuntimeError("boom")
            return asset(url, data=b"SAME-CONTENT")

        with tempfile.TemporaryDirectory() as tmp:
            dl = self._downloader(tmp, fetcher, download_workers=8)
            dl.enqueue([f"https://example.com/img/{i}.png" for i in range(10)]
                       + ["https://example.com/bad.png"])
            dl.process()
            self.assertEqual(dl.deduped, 9)
            self.assertEqual(len([p for p in Path(tmp).rglob("*.png")]), 1)
            self.assertTrue(any("bad" in f for f in dl.failures))

    def test_css_discovered_assets_downloaded(self):
        def fetcher(url, max_bytes):
            if url.endswith(".css"):
                return bot.FetchResult(url, "text/css", "utf-8",
                                       b"body{background:url(/img/bg.png)}")
            return asset(url, data=url.encode())

        with tempfile.TemporaryDirectory() as tmp:
            dl = self._downloader(tmp, fetcher, download_workers=4)
            dl.enqueue(["https://example.com/style.css"])
            dl.process()
            self.assertIn("https://example.com/img/bg.png", dl.mapping)


class DiskGuardTests(unittest.TestCase):
    def test_ensure_disk_space_raises_persian(self):
        config = bot.Config(disk_reserve_bytes=500 * 1024 * 1024)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "disk_free_bytes", return_value=100 * 1024 * 1024):
            with self.assertRaises(bot.MirrorError) as ctx:
                bot.ensure_disk_space(Path(tmp), config)
            self.assertIn("فضای خالی هاست", str(ctx.exception))
            self.assertIn("/previews", str(ctx.exception))

    def test_ensure_disk_space_ok_when_plenty(self):
        config = bot.Config(disk_reserve_bytes=500 * 1024 * 1024)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "disk_free_bytes",
                             return_value=10 * 1024 * 1024 * 1024):
            bot.ensure_disk_space(Path(tmp), config, needed_bytes=1024 ** 3)

    def test_downloader_stops_on_low_disk(self):
        def fetcher(url, max_bytes):
            return asset(url, data=url.encode())

        with tempfile.TemporaryDirectory() as tmp:
            config = bot.Config(download_workers=4)  # reserve 500MB default
            dl = bot.AssetDownloader(Path(tmp), config, "example.com", fetcher)
            dl.enqueue([f"https://example.com/img/{i}.png" for i in range(20)])
            with patch.object(bot, "disk_free_bytes", return_value=1024):
                dl.process()
            self.assertTrue(dl.disk_stopped)
            self.assertEqual(len(dl.mapping), 0)
            self.assertTrue(any("فضای خالی هاست" in f for f in dl.failures))

    def test_preview_needs_mirror_size_plus_reserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            mirror = Path(tmp) / "site"
            mirror.mkdir()
            (mirror / "index.html").write_text("<html></html>")
            (mirror / "big.bin").write_bytes(b"x" * 100000)
            config = bot.Config(preview_dir=Path(tmp) / "previews",
                                disk_reserve_bytes=500 * 1024 * 1024)
            with patch.object(bot, "disk_free_bytes",
                              return_value=500 * 1024 * 1024 + 50_000):
                # free covers reserve but not reserve + mirror copy
                with self.assertRaises(bot.MirrorError):
                    bot.create_preview(mirror, config)


if __name__ == "__main__":
    unittest.main()
