"""v4.4.8: stale pooled connection state errors (Request-sent).

Live bug: copy start died with «نشد ❌ اتصال به سایت نشد: Request-sent».
http.client raises CannotSendRequest("Request-sent") / ResponseNotReady
when a pooled keep-alive connection is in a bad state; it was not in the
stale-retry tuple and the broken connection stayed in the pool, so every
retry reused it and failed the same way.
"""
import http.client as hc
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import bot


class _DeadConn:
    sock = None
    timeout = 20
    closed = False

    def __init__(self, exc, where="request"):
        self.exc = exc
        self.where = where

    def request(self, *args, **kwargs):
        if self.where == "request":
            raise self.exc

    def getresponse(self):
        raise self.exc

    def close(self):
        self.closed = True


class _LiveConn:
    sock = None
    timeout = 20

    def request(self, *args, **kwargs):
        pass

    def getresponse(self):
        return "response"

    def close(self):
        pass


class TestStaleStateErrors(unittest.TestCase):
    def _run(self, dead):
        conns = [(("k",), dead, True), (("k",), _LiveConn(), False)]
        dropped = []
        with patch.object(bot, "_get_conn",
                          side_effect=lambda *a: conns.pop(0)), \
             patch.object(bot, "_drop_conn",
                          side_effect=lambda k: dropped.append(k)):
            key, response = bot._pooled_request(
                "https://example.com/", "GET", {}, None)
        self.assertEqual(response, "response")
        self.assertEqual(dropped, [("k",)])  # broken conn discarded

    def test_request_sent_retried_fresh(self):
        self._run(_DeadConn(hc.CannotSendRequest("Request-sent")))

    def test_response_not_ready_retried_fresh(self):
        self._run(_DeadConn(hc.ResponseNotReady(), where="getresponse"))

    def test_improper_state_retried_fresh(self):
        self._run(_DeadConn(hc.ImproperConnectionState("bad state")))

    def test_fresh_bad_state_also_discarded_and_retried(self):
        conns = [(("k",), _DeadConn(hc.CannotSendRequest("Request-sent")),
                  False),
                 (("k",), _LiveConn(), False)]
        with patch.object(bot, "_get_conn",
                          side_effect=lambda *a: conns.pop(0)), \
             patch.object(bot, "_drop_conn", lambda k: None):
            _, response = bot._pooled_request(
                "https://example.com/", "GET", {}, None)
        self.assertEqual(response, "response")

    def test_classified_congestion_and_retryable(self):
        for marker in ("Request-sent", "CannotSendRequest",
                       "ResponseNotReady", "ImproperConnectionState"):
            exc = bot.MirrorError(f"اتصال به سایت نشد: {marker}")
            self.assertTrue(bot._is_congestion(exc), marker)
            self.assertTrue(bot._is_retryable_asset_error(exc), marker)

    def test_fetch_url_retries_request_sent(self):
        calls = []

        def flaky(url, max_bytes, cookie_header="", auth_header=""):
            calls.append(1)
            if len(calls) == 1:
                raise bot.MirrorError("اتصال به سایت نشد: Request-sent")
            return bot.FetchResult(url, "text/html", "utf-8", b"ok")

        with patch.object(bot, "_fetch_url_once", flaky), \
             patch.object(bot.time, "sleep", lambda s: None):
            result = bot.fetch_url("https://example.com/", 0)
        self.assertEqual(result.data, b"ok")
        self.assertEqual(len(calls), 2)

    def test_initial_page_fetch_recovers_from_dead_pooled_conn(self):
        """End to end: pool holds a Request-sent conn; first page fetch
        discards it, opens a fresh socket, and succeeds."""
        class Handler(BaseHTTPRequestHandler):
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
        port = server.server_address[1]
        import threading
        threading.Thread(target=server.serve_forever, daemon=True).start()
        dead = _DeadConn(hc.CannotSendRequest("Request-sent"))
        key = ("http", "127.0.0.1", port, 0, None)  # + proxy identity (v4.5.1)
        bot._conn_pool()[key] = dead
        try:
            with patch.object(
                    bot, "validate_public_url",
                    side_effect=lambda u: bot.urllib.parse.urlparse(u)):
                result = bot._fetch_with_context(
                    f"http://127.0.0.1:{port}/", 0, None)
            self.assertEqual(result.data, b"<html>ok</html>")
            self.assertTrue(dead.closed)
            self.assertIsNot(bot._conn_pool().get(key), dead)
        finally:
            bot._drop_conn(key)
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
