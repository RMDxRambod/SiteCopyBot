"""v4.4.5 regression: rate-limit (429) must not drop assets.

Live sheltertm copy on v4.4.4: 4147 failures (was 1014) after workers
went 8 -> 32; host rate-limited and every 429 was permanent.
"""
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bot


class RateLimitServer:
    def __init__(self, fail_first=2):
        self.counts = {}
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                with outer.lock:
                    n = outer.counts.get(self.path, 0) + 1
                    outer.counts[self.path] = n
                if n <= fail_first:
                    self.send_response(429)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = (b"asset:" + self.path.encode()) * 10
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"


class TestRateLimitRetry(unittest.TestCase):
    def test_fetch_retries_429_then_succeeds(self):
        srv = RateLimitServer(fail_first=2)
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)), \
             patch.object(bot.time, "sleep", lambda s: None):
            result = bot.fetch_url(srv.url("/img.png"), 0)
        self.assertIn(b"asset:/img.png", result.data)
        self.assertEqual(srv.counts["/img.png"], 3)

    def test_fetch_gives_up_after_retries_on_persistent_429(self):
        srv = RateLimitServer(fail_first=99)
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)), \
             patch.object(bot.time, "sleep", lambda s: None):
            with self.assertRaises(bot.MirrorError):
                bot.fetch_url(srv.url("/x.png"), 0)
        self.assertEqual(srv.counts["/x.png"], 3)

    def test_non_transient_404_not_retried(self):
        srv = RateLimitServer(fail_first=0)

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                srv.counts[self.path] = srv.counts.get(self.path, 0) + 1
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
            def log_message(self, *a):
                pass
        srv.server.RequestHandlerClass = H
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)), \
             patch.object(bot.time, "sleep", lambda s: None):
            with self.assertRaises(bot.MirrorError):
                bot.fetch_url(srv.url("/nope.png"), 0)
        self.assertEqual(srv.counts["/nope.png"], 1)

    def test_downloader_requeues_rate_limited_assets(self):
        # Fetcher that 429s each asset twice (after fetch-level retries are
        # bypassed by injecting fetcher directly), then succeeds: all
        # assets must land, none in failures.
        attempts = {}
        lock = threading.Lock()

        def fetcher(url, max_bytes):
            with lock:
                n = attempts.get(url, 0) + 1
                attempts[url] = n
            if n <= 2:
                raise bot.MirrorError("سایت پاسخ 429 داد.")
            return bot.FetchResult(url, "image/png", "utf-8",
                                   b"data-" + url.encode())

        with TemporaryDirectory() as td:
            cfg = bot.Config(disk_reserve_bytes=0)
            cfg.download_workers = 16
            dl = bot.AssetDownloader(Path(td), cfg, "example.com", fetcher)
            urls = [f"https://example.com/a{i}.png" for i in range(40)]
            dl.enqueue(urls)
            with patch.object(bot.time, "sleep", lambda s: None):
                dl.process()
            self.assertEqual(len(dl.mapping), 40)
            self.assertEqual(dl.failures, [])
            files = [p for p in Path(td).rglob("*") if p.is_file()]
            self.assertEqual(len(files), 40)


if __name__ == "__main__":
    unittest.main()
