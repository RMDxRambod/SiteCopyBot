"""v4.4.7: tail rotation (NO give-up), heartbeat, live status JSON.

Live: 4522 files done, 719 left, job size stuck 10+ min. User override:
«سقف زمان چیه آخه من کلش رو میخوام» — retryable files rotate and retry
until they land; only permanent HTTP errors (404/410) drop.
"""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bot


def _cfg(td):
    cfg = bot.Config(disk_reserve_bytes=0)
    cfg.preview_dir = Path(td) / "previews"
    return cfg


class TestClassification(unittest.TestCase):
    def test_permanent_vs_retryable(self):
        for status in (404, 410, 400):
            self.assertFalse(bot._is_retryable_asset_error(
                bot.MirrorError(f"سایت پاسخ {status} داد.", status=status)))
        for status in (408, 429, 500, 502, 503, 504):
            self.assertTrue(bot._is_retryable_asset_error(
                bot.MirrorError(f"سایت پاسخ {status} داد.", status=status)))
        self.assertTrue(bot._is_retryable_asset_error(
            bot.MirrorError("اتصال به سایت نشد: timed out")))
        self.assertTrue(bot._is_retryable_asset_error(
            bot.MirrorError("دامنه پیدا نشد: dead.example")))


class TestTailRotation(unittest.TestCase):
    def test_retries_past_old_cap_until_success(self):
        # Fails 15 times (> old max-8 requeue) then lands. Nothing drops.
        attempts = {"n": 0}
        lock = threading.Lock()

        def fetcher(url, max_bytes):
            with lock:
                attempts["n"] += 1
                n = attempts["n"]
            if url.endswith("/tail.png") and n <= 15:
                raise bot.MirrorError("اتصال به سایت نشد: timed out")
            return bot.FetchResult(url, "image/png", "utf-8",
                                   b"data-" + url.encode())

        with TemporaryDirectory() as td:
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.enqueue(["https://example.com/tail.png"])
            started = time.time()
            dl.process()
            self.assertLess(time.time() - started, 10)  # rotates, no idle wait
            self.assertEqual(len(dl.mapping), 1)
            self.assertEqual(dl.failures, [])
            self.assertGreater(attempts["n"], 15)

    def test_permanent_404_dropped_once_and_listed(self):
        calls = {"n": 0}

        def fetcher(url, max_bytes):
            calls["n"] += 1
            raise bot.MirrorError("سایت پاسخ 404 داد.", status=404)

        with TemporaryDirectory() as td:
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.enqueue(["https://example.com/gone.png"])
            dl.process()
            self.assertEqual(calls["n"], 1)
            self.assertEqual(len(dl.failures), 1)
            self.assertIn("gone.png", dl.failures[0])

    def test_heartbeat_progress_and_status(self):
        def fetcher(url, max_bytes):
            time.sleep(0.35)
            return bot.FetchResult(url, "image/png", "utf-8", b"x" * 10)

        calls = []
        with TemporaryDirectory() as td:
            cfg = _cfg(td)
            status = bot.CopyStatus(cfg, "example.com")
            dl = bot.AssetDownloader(
                Path(td), cfg, "example.com", fetcher,
                progress=lambda d, r: calls.append((d, r)), status=status)
            dl.enqueue(["https://example.com/a.png"])
            with patch.object(bot, "_HEARTBEAT_SEC", 0.1):
                dl.process()
            self.assertGreaterEqual(len(calls), 3)  # heartbeat, not just done
            data = json.loads((cfg.preview_dir / "_status.json")
                              .read_text(encoding="utf-8"))
            self.assertEqual(data["phase"], "files")
            self.assertEqual(data["files_remaining"], 0)
            self.assertEqual(data["source_host"], "example.com")
            self.assertEqual(data["version"], bot.VERSION)
            self.assertIn("elapsed_sec", data)
            self.assertIn("last_progress_at", data)


class TestStatusJson(unittest.TestCase):
    def test_atomic_fields_host_only(self):
        with TemporaryDirectory() as td:
            cfg = _cfg(td)
            st = bot.CopyStatus(cfg, "sheltertm.com")
            st.update(phase="files", files_done=4522, files_remaining=719,
                      force=True)
            raw = (cfg.preview_dir / "_status.json").read_text(encoding="utf-8")
            data = json.loads(raw)
            self.assertEqual(data["files_done"], 4522)
            self.assertEqual(data["files_remaining"], 719)
            self.assertNotIn("http", raw)       # host only, no URLs/secrets
            self.assertFalse(list(cfg.preview_dir.glob("*.tmp")))

    def test_mirror_writes_done_status(self):
        def fetcher(url, max_bytes):
            if url.endswith(".png"):
                return bot.FetchResult(url, "image/png", "utf-8", b"img")
            return bot.FetchResult(
                url, "text/html", "utf-8",
                b'<html><head></head><body><img src="/a.png"></body></html>')

        with TemporaryDirectory() as td:
            cfg = _cfg(td)
            bot.mirror_site("https://example.com/", Path(td) / "site", cfg,
                            fetcher=fetcher)
            data = json.loads((cfg.preview_dir / "_status.json")
                              .read_text(encoding="utf-8"))
            self.assertEqual(data["state"], "done")
            self.assertEqual(data["phase"], "done")
            self.assertEqual(data["source_host"], "example.com")
            self.assertEqual(data["files_remaining"], 0)


class _Server:
    def __init__(self, handler):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"


class TestStallAbort(unittest.TestCase):
    def test_hanging_server_aborts_fast(self):
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(3)
            def log_message(self, *a):
                pass
        srv = _Server(H)
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)), \
             patch.object(bot, "_CONNECT_TIMEOUT", 0.2):
            started = time.time()
            with self.assertRaises(bot.MirrorError):
                bot.fetch_url(srv.url("/hang.png"), 0)
            self.assertLess(time.time() - started, 2.5)

    def test_slow_drip_aborts_and_is_retryable(self):
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", "100000")
                    self.end_headers()
                    for _ in range(200):
                        self.wfile.write(b"x")
                        self.wfile.flush()
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            def log_message(self, *a):
                pass
        srv = _Server(H)
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)), \
             patch.object(bot, "_THROUGHPUT_WINDOW", 0.2), \
             patch.object(bot, "_MIN_THROUGHPUT_BPS", 8192):
            started = time.time()
            with self.assertRaises(bot.MirrorError) as ctx:
                bot.fetch_url(srv.url("/drip.png"), 0)
            self.assertLess(time.time() - started, 5)
            self.assertTrue(bot._is_retryable_asset_error(ctx.exception))


if __name__ == "__main__":
    unittest.main()
