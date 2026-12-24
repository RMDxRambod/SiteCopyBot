#!/usr/bin/env python3
"""v4.2.2 regression: legacy .env caps upgraded, page-priority crawl so the
file cap can never starve pages, page-cap vs file-cap report split.

Real case: copying example-site.com gave pages=2, files=251, cap-skipped=691
because the host .env (generated at v3 install) pinned MAX_FILES=250 and
assets were downloaded during the page crawl.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bot


def html_result(url, body):
    return bot.FetchResult(url, "text/html", "utf-8", body.encode())


class LegacyEnvMigrationTests(unittest.TestCase):
    def test_exact_legacy_defaults_upgraded(self):
        legacy = {"MAX_FILES": "250", "MAX_TOTAL_MB": "60",
                  "MAX_FILE_MB": "15", "DEFAULT_MAX_PAGES": "30"}
        with patch.dict(os.environ, legacy):
            config = bot.Config.from_env()
        # v4.4: legacy defaults migrate to unlimited (0 = no cap).
        self.assertEqual(config.max_files, 0)
        self.assertEqual(config.max_total_bytes, 0)
        self.assertEqual(config.max_file_bytes, 0)
        self.assertEqual(config.default_max_pages, 0)

    def test_non_legacy_explicit_values_respected(self):
        custom = {"MAX_FILES": "251", "MAX_TOTAL_MB": "61",
                  "MAX_FILE_MB": "16", "DEFAULT_MAX_PAGES": "31"}
        with patch.dict(os.environ, custom):
            config = bot.Config.from_env()
        self.assertEqual(config.max_files, 251)
        self.assertEqual(config.max_total_bytes, 61 * 1024 * 1024)
        self.assertEqual(config.max_file_bytes, 16 * 1024 * 1024)
        self.assertEqual(config.default_max_pages, 31)

    def test_smaller_than_legacy_also_respected(self):
        custom = {"MAX_FILES": "100", "DEFAULT_MAX_PAGES": "10"}
        with patch.dict(os.environ, custom):
            config = bot.Config.from_env()
        self.assertEqual(config.max_files, 100)
        self.assertEqual(config.default_max_pages, 10)


class PagePriorityCrawlTests(unittest.TestCase):
    def _site(self, page_count=10, assets_per_page=20):
        pages = {}
        links = "".join(f'<a href="/p{i}/">p{i}</a>' for i in range(page_count))
        imgs = "".join(f'<img src="/img/home-{i}.png">'
                       for i in range(assets_per_page))
        pages["https://example.com/"] = html_result(
            "https://example.com/",
            f"<html><body>{links}{imgs}</body></html>")
        for i in range(page_count):
            page_imgs = "".join(f'<img src="/img/p{i}-{j}.png">'
                                for j in range(assets_per_page))
            pages[f"https://example.com/p{i}/"] = html_result(
                f"https://example.com/p{i}/",
                f"<html><body>page {i}{page_imgs}</body></html>")
        for i in range(assets_per_page):
            pages[f"https://example.com/img/home-{i}.png"] = bot.FetchResult(
                f"https://example.com/img/home-{i}.png", "image/png",
                "utf-8", b"PNG")
            for p in range(page_count):
                url = f"https://example.com/img/p{p}-{i}.png"
                pages[url] = bot.FetchResult(url, "image/png", "utf-8", b"PNG")
        return pages

    def test_file_cap_never_starves_pages(self):
        pages = self._site()
        calls = []

        def fetcher(url, max_bytes):
            calls.append(url)
            if url not in pages:
                raise bot.MirrorError("404")
            return pages[url]

        config = bot.Config(max_files=15, disk_reserve_bytes=0)
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site", config,
                max_pages=50, fetcher=fetcher)
        # All 11 pages crawled despite 220 assets and a 15-file cap.
        self.assertEqual(result.pages, 11)
        self.assertEqual(result.stats["skipped"]["page_cap"], 0)
        self.assertGreater(result.stats["skipped"]["file_cap"], 0)
        self.assertEqual(
            result.stats["skipped"]["cap"],
            result.stats["skipped"]["file_cap"])
        # Every page fetch happened before the first asset fetch.
        page_urls = {u for u in pages if u.endswith("/")}
        asset_calls = [i for i, u in enumerate(calls) if "/img/" in u]
        page_calls = [i for i, u in enumerate(calls) if u in page_urls]
        self.assertTrue(asset_calls)
        self.assertLess(max(page_calls), min(asset_calls))
        # No page-cap suggestion when only the file cap was hit.
        self.assertFalse(any("برای صفحه بیشتر" in f for f in result.failures))
        self.assertTrue(any("سقف تعداد فایل" in f for f in result.failures))

    def test_page_cap_reported_separately_with_suggestion(self):
        pages = self._site(page_count=10, assets_per_page=0)
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site", bot.Config(disk_reserve_bytes=0),
                max_pages=3,
                fetcher=lambda u, m: pages[u] if u in pages
                else (_ for _ in ()).throw(bot.MirrorError("404")))
        self.assertEqual(result.pages, 3)
        self.assertGreater(result.stats["skipped"]["page_cap"], 0)
        self.assertEqual(result.stats["skipped"]["file_cap"], 0)
        self.assertTrue(any("سقف 3 صفحه" in f for f in result.failures))
        self.assertTrue(any("بدون عدد (نامحدود)" in f
                            for f in result.failures))

    def test_no_suggestion_at_hard_page_cap(self):
        pages = self._site(page_count=10, assets_per_page=0)
        config = bot.Config(hard_max_pages=3, disk_reserve_bytes=0)
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site", config,
                max_pages=3,
                fetcher=lambda u, m: pages[u] if u in pages
                else (_ for _ in ()).throw(bot.MirrorError("404")))
        self.assertGreater(result.stats["skipped"]["page_cap"], 0)
        self.assertFalse(any("برای صفحه بیشتر" in f for f in result.failures))


class AssetQueueBoundTests(unittest.TestCase):
    def test_enqueue_bound_counts_skipped(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "MAX_ASSET_QUEUE", 5):
            downloader = bot.AssetDownloader(
                Path(tmp), bot.Config(disk_reserve_bytes=0), "example.com",
                fetcher=lambda u, m: None)
            downloader.enqueue(
                [f"https://example.com/a{i}.png" for i in range(10)])
            self.assertEqual(len(downloader.queue), 5)
            self.assertEqual(downloader.queue_skipped, 5)
            # Duplicates are neither re-queued nor counted as skipped.
            downloader.enqueue(["https://example.com/a0.png"])
            self.assertEqual(downloader.queue_skipped, 5)


class UnlimitedCapsTests(unittest.TestCase):
    def test_defaults_unlimited(self):
        config = bot.Config()
        self.assertEqual(
            (config.max_files, config.max_total_bytes, config.max_file_bytes,
             config.max_asset_queue, config.max_subdomains,
             config.default_max_pages, config.hard_max_pages),
            (0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(bot.MAX_ASSET_QUEUE, 0)
        self.assertEqual(bot.MAX_SUBDOMAINS, 0)

    def test_current_legacy_defaults_migrate_to_unlimited(self):
        legacy = {"MAX_FILES": "15000", "MAX_TOTAL_MB": "2048",
                  "MAX_FILE_MB": "100", "DEFAULT_MAX_PAGES": "1000",
                  "MAX_ASSET_QUEUE": "60000", "MAX_SUBDOMAINS": "100"}
        with patch.dict(os.environ, legacy):
            config = bot.Config.from_env()
        self.assertEqual(
            (config.max_files, config.max_total_bytes, config.max_file_bytes,
             config.default_max_pages, config.max_asset_queue,
             config.max_subdomains), (0, 0, 0, 0, 0, 0))

    def test_explicit_positive_caps_still_respected(self):
        env = {"MAX_FILES": "42", "MAX_TOTAL_MB": "7", "MAX_FILE_MB": "3",
               "DEFAULT_MAX_PAGES": "9", "MAX_ASSET_QUEUE": "11",
               "MAX_SUBDOMAINS": "2"}
        with patch.dict(os.environ, env):
            config = bot.Config.from_env()
        self.assertEqual(config.max_files, 42)
        self.assertEqual(config.max_total_bytes, 7 * 1024 * 1024)
        self.assertEqual(config.max_file_bytes, 3 * 1024 * 1024)
        self.assertEqual(config.default_max_pages, 9)
        self.assertEqual(config.max_asset_queue, 11)
        self.assertEqual(config.max_subdomains, 2)

    def test_unlimited_copy_no_cap_skips(self):
        pages = PagePriorityCrawlTests()._site(page_count=5, assets_per_page=10)
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=0),
                fetcher=lambda u, m: pages[u] if u in pages
                else (_ for _ in ()).throw(bot.MirrorError("404")))
        self.assertEqual(result.pages, 6)
        self.assertEqual(result.stats["skipped"]["cap"], 0)
        self.assertFalse(any("سقف" in f for f in result.failures))

    def test_copyall_number_still_limits_pages(self):
        pages = PagePriorityCrawlTests()._site(page_count=10, assets_per_page=0)
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=0), max_pages=4,
                fetcher=lambda u, m: pages[u] if u in pages
                else (_ for _ in ()).throw(bot.MirrorError("404")))
        self.assertEqual(result.pages, 4)
        self.assertGreater(result.stats["skipped"]["page_cap"], 0)


if __name__ == "__main__":
    unittest.main()
