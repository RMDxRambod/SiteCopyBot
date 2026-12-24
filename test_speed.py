#!/usr/bin/env python3
"""v4.4.3 speed: parallel page crawl, 32 asset workers, keep-alive
connection reuse, DNS cache, fast zip. Offline only."""

import os
import socket
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import bot


def html(url, body):
    return bot.FetchResult(url, "text/html", "utf-8", body.encode())


class WorkerConfigTests(unittest.TestCase):
    def test_defaults(self):
        config = bot.Config()
        self.assertEqual(config.download_workers, 32)
        self.assertEqual(config.page_workers, 16)
        self.assertEqual(config.preflight_workers, 32)

    def test_legacy_env_defaults_migrate_up(self):
        env = {"DOWNLOAD_WORKERS": "8", "PREFLIGHT_WORKERS": "16"}
        with patch.dict(os.environ, env):
            config = bot.Config.from_env()
        self.assertEqual(config.download_workers, 32)
        self.assertEqual(config.preflight_workers, 32)

    def test_explicit_workers_respected_and_clamped(self):
        env = {"DOWNLOAD_WORKERS": "12", "PAGE_WORKERS": "99"}
        with patch.dict(os.environ, env):
            config = bot.Config.from_env()
        self.assertEqual(config.download_workers, 12)
        self.assertEqual(config.page_workers, 64)


class ParallelPageCrawlTests(unittest.TestCase):
    def _site(self, count=40):
        links = "".join(f'<a href="/p{i}/">p{i}</a>' for i in range(count))
        pages = {"https://example.com/": html(
            "https://example.com/", f"<html><body>{links}</body></html>")}
        for i in range(count):
            url = f"https://example.com/p{i}/"
            pages[url] = html(url, f"<html><body>page {i}</body></html>")
        return pages

    def test_pages_crawl_in_parallel(self):
        pages = self._site()
        lock = threading.Lock()
        state = {"active": 0, "peak": 0}

        def fetcher(url, max_bytes):
            if url not in pages:
                raise bot.MirrorError("404")
            with lock:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
            time.sleep(0.05)
            with lock:
                state["active"] -= 1
            return pages[url]

        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=0), fetcher=fetcher)
        self.assertEqual(result.pages, 41)
        self.assertGreaterEqual(state["peak"], 8)

    def test_page_cap_exact_under_parallelism(self):
        pages = self._site()

        def fetcher(url, max_bytes):
            if url not in pages:
                raise bot.MirrorError("404")
            time.sleep(0.01)
            return pages[url]

        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=0), max_pages=10,
                fetcher=fetcher)
        self.assertEqual(result.pages, 10)
        self.assertGreater(result.stats["skipped"]["page_cap"], 0)


class KeepAliveTests(unittest.TestCase):
    def test_connection_reused_across_fetches(self):
        connections = []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                connections.append(1)

            def do_GET(self):
                body = b"<html>ok</html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            with patch.object(bot, "validate_public_url",
                              side_effect=lambda u: bot.urllib.parse.urlparse(u)):
                for i in range(5):
                    result = bot._fetch_with_context(
                        f"http://127.0.0.1:{port}/f{i}.html", 0, None)
                    self.assertEqual(result.data, b"<html>ok</html>")
        finally:
            server.shutdown()
        self.assertEqual(len(connections), 1)

    def test_stale_pooled_connection_retried_fresh(self):
        import http.client as hc

        class DeadConn:
            sock = None
            timeout = 20

            def request(self, *args, **kwargs):
                raise hc.RemoteDisconnected("stale")

            def close(self):
                pass

        class LiveConn:
            sock = None
            timeout = 20

            def request(self, *args, **kwargs):
                pass

            def getresponse(self):
                return "response"

            def close(self):
                pass

        conns = [(("k",), DeadConn(), True), (("k",), LiveConn(), False)]
        with patch.object(bot, "_get_conn", side_effect=lambda *a: conns.pop(0)):
            key, response = bot._pooled_request(
                "https://example.com/", "GET", {}, None)
        self.assertEqual(response, "response")


class DnsCacheTests(unittest.TestCase):
    def test_dns_cached(self):
        calls = []

        def fake_dns(host, *args, **kwargs):
            calls.append(host)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                     ("93.184.216.34", 0))]

        bot._DNS_CACHE.clear()
        with patch.object(bot.socket, "getaddrinfo", fake_dns):
            for _ in range(5):
                bot.validate_public_url("https://example.com/page")
        self.assertEqual(len(calls), 1)
        bot._DNS_CACHE.clear()


class FastZipTests(unittest.TestCase):
    def test_media_stored_text_deflated(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "site"
            src.mkdir()
            (src / "index.html").write_text("<html>" + "x" * 5000 + "</html>")
            (src / "pic.jpg").write_bytes(b"\xff\xd8" + b"y" * 5000)
            zip_path = bot.make_zip(src, Path(tmp) / "out.zip")
            with zipfile.ZipFile(zip_path) as archive:
                infos = {i.filename: i.compress_type
                         for i in archive.infolist()}
        self.assertEqual(infos["pic.jpg"], zipfile.ZIP_STORED)
        self.assertEqual(infos["index.html"], zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    unittest.main()
