"""v4.5.0: Connection refused (errno 111) at copy start.

Live bug: after heavy crawling the origin temporarily refused the
host IP and the copy died instantly with
«اتصال به سایت نشد: [Errno 111] Connection refused».
Refusal is retryable everywhere: TLS profiles rotate, curl fallback
runs, and the initial page retries with backoff for ~2.5 minutes
with a Persian progress message.
"""
import unittest
from unittest.mock import patch

import bot


REFUSED = bot.MirrorError(
    "اتصال به سایت نشد: [Errno 111] Connection refused")


class TestClassification(unittest.TestCase):
    def test_errno111_classified(self):
        exc = ConnectionRefusedError(111, "Connection refused")
        self.assertTrue(bot._is_conn_refused(exc))
        self.assertTrue(bot._is_congestion(exc))
        self.assertTrue(bot._is_retryable_asset_error(exc))

    def test_message_markers_classified(self):
        for text in ("[Errno 111] Connection refused",
                      "curl هم نتوانست وصل شود: curl: (7) Failed to connect",
                      "ECONNREFUSED"):
            exc = bot.MirrorError(text)
            self.assertTrue(bot._is_conn_refused(exc), text)
            self.assertTrue(bot._is_congestion(exc), text)
            self.assertTrue(bot._is_retryable_asset_error(exc), text)

    def test_other_errors_not_refused(self):
        self.assertFalse(bot._is_conn_refused(
            bot.MirrorError("سایت پاسخ 404 داد.", status=404)))


class TestProfileRotationAndCurl(unittest.TestCase):
    def test_refused_rotates_profiles_then_curl(self):
        calls = []

        def fake_ctx(url, max_bytes, context, **kw):
            calls.append(context)
            raise ConnectionRefusedError(111, "Connection refused")

        def fake_curl(url, max_bytes, **kw):
            return bot.FetchResult(url, "text/html", "utf-8", b"ok")

        with patch.object(bot, "validate_public_url", lambda u: None), \
             patch.object(bot, "_fetch_with_context", fake_ctx), \
             patch.object(bot, "_fetch_with_curl", fake_curl):
            result = bot._fetch_url_once("https://example.com/", 0)
        self.assertEqual(result.data, b"ok")
        self.assertEqual(len(calls), 3)  # default + tls12 + legacy

    def test_refused_all_paths_clear_persian_error(self):
        def fake_ctx(url, max_bytes, context, **kw):
            raise ConnectionRefusedError(111, "Connection refused")

        def fake_curl(url, max_bytes, **kw):
            raise bot.MirrorError(
                "curl هم نتوانست وصل شود: curl: (7) Failed to connect")

        with patch.object(bot, "validate_public_url", lambda u: None), \
             patch.object(bot, "_fetch_with_context", fake_ctx), \
             patch.object(bot, "_fetch_with_curl", fake_curl):
            with self.assertRaises(bot.MirrorError) as cm:
                bot._fetch_url_once("https://example.com/", 0)
        self.assertIn("Connection refused", str(cm.exception))
        self.assertIn("چند دقیقه دیگر", str(cm.exception))


class TestInitialRetry(unittest.TestCase):
    def _config(self):
        return bot.Config(disk_reserve_bytes=0)

    def test_refused_then_success_with_progress(self):
        calls = []
        progress = []

        def flaky(url, max_bytes):
            calls.append(1)
            if len(calls) <= 2:
                raise REFUSED
            return bot.FetchResult(url, "text/html", "utf-8",
                                   b"<html>ok</html>")

        with patch.object(bot, "activate_auto_proxy",
                          lambda *a, **k: None), \
             patch.object(bot.time, "sleep", lambda s: None):
            result = bot._fetch_initial_with_retry(
                flaky, "https://example.com/", self._config(),
                connect_progress=lambda a, d: progress.append((a, d)))
        self.assertEqual(result.data, b"<html>ok</html>")
        self.assertEqual(len(calls), 3)
        self.assertEqual([a for a, _ in progress], [1, 2])

    def test_permanent_error_not_retried(self):
        calls = []

        def gone(url, max_bytes):
            calls.append(1)
            raise bot.MirrorError("سایت پاسخ 404 داد.", status=404)

        with patch.object(bot.time, "sleep", lambda s: None):
            with self.assertRaises(bot.MirrorError):
                bot._fetch_initial_with_retry(
                    gone, "https://example.com/", self._config())
        self.assertEqual(len(calls), 1)

    def test_gives_up_after_deadline(self):
        calls = []
        clock = [1000.0]

        def always_refused(url, max_bytes):
            calls.append(1)
            raise REFUSED

        def fake_sleep(sec):
            clock[0] += sec

        with patch.object(bot, "activate_auto_proxy",
                          lambda *a, **k: None), \
             patch.object(bot.time, "sleep", fake_sleep), \
             patch.object(bot.time, "time", lambda: clock[0]):
            with self.assertRaises(bot.MirrorError):
                bot._fetch_initial_with_retry(
                    always_refused, "https://example.com/",
                    self._config())
        self.assertGreater(len(calls), 3)
        self.assertLessEqual(clock[0] - 1000.0,
                             bot._INITIAL_RETRY_DEADLINE_SEC + 1)

    def test_main_page_recovers(self):
        calls = []

        def flaky(url, max_bytes):
            calls.append(1)
            if len(calls) == 1:
                raise REFUSED
            return bot.FetchResult(url, "text/html", "utf-8",
                                   b"<html>ok</html>")

        with patch.object(bot, "activate_auto_proxy",
                          lambda *a, **k: None), \
             patch.object(bot.time, "sleep", lambda s: None):
            final, html, _ = bot._fetch_main_page(
                flaky, "https://example.com/", self._config(), None)
        self.assertIn("ok", html)


if __name__ == "__main__":
    unittest.main()
