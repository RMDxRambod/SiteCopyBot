"""v4.4.6: adaptive per-host concurrency (AIMD) + delayed requeue.

Live v4.4.5 sheltertm asset phase crawled (604 done, 3491 left): fixed
32 workers triggered rate-limiting and retry sleeps blocked the pool.
"""
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bot


class TestAdaptiveLimiter(unittest.TestCase):
    def test_starts_moderate_and_caps(self):
        lim = bot.AdaptiveLimiter(cap=32, start=12)
        self.assertEqual(lim.limit_for("a.com"), 12)
        acquired = [lim.try_acquire("a.com") for _ in range(13)]
        self.assertEqual(acquired.count(True), 12)
        self.assertFalse(acquired[-1])

    def test_halves_on_congestion_floor_one(self):
        lim = bot.AdaptiveLimiter(cap=32, start=12)
        for expected in (6, 3, 1.5, 1.0, 1.0):
            lim.try_acquire("a.com")
            lim.release("a.com", "congested")
            self.assertEqual(lim.limit_for("a.com"), expected)

    def test_additive_increase_after_success_window(self):
        lim = bot.AdaptiveLimiter(cap=32, start=12)
        lim.try_acquire("a.com")
        lim.release("a.com", "congested")          # 12 -> 6
        for _ in range(6):
            lim.try_acquire("a.com")
            lim.release("a.com", "success")
        self.assertEqual(lim.limit_for("a.com"), 7)

    def test_never_exceeds_cap(self):
        lim = bot.AdaptiveLimiter(cap=4, start=4)
        for _ in range(50):
            lim.try_acquire("a.com")
            lim.release("a.com", "success")
        self.assertEqual(lim.limit_for("a.com"), 4)

    def test_hosts_independent(self):
        lim = bot.AdaptiveLimiter(cap=32, start=12)
        lim.try_acquire("sheltertm.com")
        lim.release("sheltertm.com", "congested")
        self.assertEqual(lim.limit_for("sheltertm.com"), 6)
        self.assertEqual(lim.limit_for("cloud.sheltertm.com"), 12)


class TestRetryAfter(unittest.TestCase):
    def test_parse_seconds_and_cap(self):
        self.assertEqual(bot._retry_after_seconds("3"), 3.0)
        self.assertEqual(bot._retry_after_seconds("999"),
                         bot._RETRY_AFTER_CAP)
        self.assertIsNone(bot._retry_after_seconds(""))
        self.assertIsNone(bot._retry_after_seconds("junk"))

    def test_fetch_honors_retry_after(self):
        calls = {"n": 0}
        sleeps = []

        def once(url, max_bytes, cookie_header="", auth_header=""):
            calls["n"] += 1
            if calls["n"] == 1:
                raise bot.MirrorError("سایت پاسخ 429 داد.", status=429,
                                      retry_after=3.0)
            return bot.FetchResult(url, "image/png", "utf-8", b"ok")

        with patch.object(bot, "_fetch_url_once", once), \
             patch.object(bot.time, "sleep", sleeps.append):
            result = bot.fetch_url("https://example.com/a.png", 0)
        self.assertEqual(result.data, b"ok")
        self.assertTrue(sleeps and sleeps[0] >= 3.0)


class TestAdaptiveDownload(unittest.TestCase):
    def test_concurrency_threshold_host_completes_all(self):
        # Host allows <=4 concurrent; above that it 429s. Starting at 12
        # must adapt down and still land every file (delayed requeue,
        # no worker sleeping).
        lock = threading.Lock()
        state = {"in_flight": 0, "peak": 0, "rejected": 0}

        def fetcher(url, max_bytes):
            with lock:
                state["in_flight"] += 1
                state["peak"] = max(state["peak"], state["in_flight"])
                over = state["in_flight"] > 4
                if over:
                    state["rejected"] += 1
            try:
                time.sleep(0.01)
                if over:
                    raise bot.MirrorError("سایت پاسخ 429 داد.", status=429)
                return bot.FetchResult(url, "image/png", "utf-8",
                                       b"data-" + url.encode())
            finally:
                with lock:
                    state["in_flight"] -= 1

        with TemporaryDirectory() as td:
            cfg = bot.Config(disk_reserve_bytes=0)
            cfg.download_workers = 32
            dl = bot.AssetDownloader(Path(td), cfg, "example.com", fetcher)
            urls = [f"https://example.com/a{i}.png" for i in range(120)]
            dl.enqueue(urls)
            started = time.time()
            dl.process()
            elapsed = time.time() - started
            self.assertEqual(len(dl.mapping), 120)
            self.assertEqual(dl.failures, [])
            self.assertGreater(state["rejected"], 0)      # it did adapt
            self.assertLess(dl.limiter.limit_for("example.com"), 12)
            self.assertLess(elapsed, 20)                  # did not crawl

    def test_delayed_requeue_does_not_block_other_files(self):
        # First asset 429s once; the rest must not wait behind a sleeping
        # worker — all land, failures empty.
        attempts = {}
        lock = threading.Lock()

        def fetcher(url, max_bytes):
            with lock:
                n = attempts.get(url, 0) + 1
                attempts[url] = n
            if url.endswith("/slow.png") and n == 1:
                raise bot.MirrorError("سایت پاسخ 503 داد.", status=503)
            return bot.FetchResult(url, "image/png", "utf-8",
                                   b"data-" + url.encode())

        with TemporaryDirectory() as td:
            cfg = bot.Config(disk_reserve_bytes=0)
            dl = bot.AssetDownloader(Path(td), cfg, "example.com", fetcher)
            dl.enqueue(["https://example.com/slow.png"] +
                       [f"https://example.com/b{i}.png" for i in range(20)])
            dl.process()
            self.assertEqual(len(dl.mapping), 21)
            self.assertEqual(dl.failures, [])


if __name__ == "__main__":
    unittest.main()
