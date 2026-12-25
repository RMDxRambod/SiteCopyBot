"""v4.5.6: root tail fix — route-exhaustion finish + resume retry.

Live twice: 5049 files, 6 left, counter frozen forever. Deterministic
retryable failures (403 via free proxy etc.) requeued unlimited."""
import itertools
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bot


def _cfg(td):
    cfg = bot.Config(disk_reserve_bytes=0)
    cfg.preview_dir = Path(td) / "previews"
    return cfg


class TestTailExhaustion(unittest.TestCase):
    def test_hanging_tail_finishes_listed(self):
        def fetcher(url, max_bytes):
            if "/stuck" in url:
                raise bot.MirrorError("سایت پاسخ 403 داد.", status=403)
            return bot.FetchResult(url, "image/png", "utf-8", b"x" + url.encode())
        urls = [f"https://example.com/ok{i}.png" for i in range(5)] + \
               [f"https://example.com/stuck{i}.png" for i in range(6)]
        routes = itertools.cycle([f"auto:p{i}:1080" for i in range(6)])
        with TemporaryDirectory() as td, patch.object(
                bot, "current_route_identity", lambda: next(routes)):
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.enqueue(urls)
            started = time.time()
            dl.process()  # must FINISH, not hang
            self.assertLess(time.time() - started, 60)
            self.assertEqual(len(dl.mapping), 5)
            self.assertEqual(len(dl.exhausted), 6)
            self.assertTrue(all("403" in f and "/resume" in f
                                for f in dl.failures))
            # resume requeues exactly the exhausted, fresh ledger
            snap = dl.snapshot()
            dl2 = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl2.restore(snap)
            self.assertEqual(len(dl2.queue), 6)
            self.assertEqual(dl2._ledger, {})
            self.assertFalse(any("403" in f for f in dl2.failures))

    def test_single_route_ceiling_and_slow_success(self):
        counts = {}
        lock = threading.Lock()
        def fetcher(url, max_bytes):
            with lock:
                counts[url] = counts.get(url, 0) + 1
                n = counts[url]
            if "slow" in url and n <= 10:  # lands on 11th: never dropped
                raise bot.MirrorError("اتصال به سایت نشد: timed out")
            if "dead" in url:
                raise bot.MirrorError("اتصال به سایت نشد: timed out")
            return bot.FetchResult(url, "image/png", "utf-8", b"y" + url.encode())
        with TemporaryDirectory() as td:
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.enqueue(["https://example.com/slow.png",
                        "https://example.com/dead.png"])
            dl.process()
            self.assertIn("https://example.com/slow.png", dl.mapping)
            self.assertEqual(dl.exhausted, ["https://example.com/dead.png"])
            self.assertGreaterEqual(counts["https://example.com/dead.png"], 16)

    def test_bulk_not_exhausted_and_tail_info(self):
        def fetcher(url, max_bytes):
            raise bot.MirrorError("سایت پاسخ 403 داد.", status=403)
        with TemporaryDirectory() as td:
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl._tail_mode = False
            for _ in range(20):
                dl._download_one("https://example.com/a.png")
            self.assertEqual(dl.exhausted, ["https://example.com/a.png"])  # v4.6.0 bulk exhausts too
            dl.enqueue(["https://example.com/a.png"])
            info = dl.tail_info()
            self.assertEqual(info[0]["host"], "example.com")
            self.assertEqual(info[0]["file"], "a.png")
            self.assertEqual(info[0]["attempts"], 20)
            self.assertIn("403", info[0]["last_error"])

    def test_route_identity_and_curl_bounds(self):
        self.assertIn(bot.current_route_identity().split(":")[0],
                      ("direct", "manual", "auto"))
        src = Path(bot.__file__).read_text(encoding="utf-8")
        self.assertIn('"--speed-limit", "8192"', src)
        self.assertIn("timeout=600", src)
        self.assertNotIn("timeout=3600", src)


if __name__ == "__main__":
    unittest.main()
