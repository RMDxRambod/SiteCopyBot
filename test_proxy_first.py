"""v4.5.3: Connection refused -> auto-proxy IMMEDIATELY.

Live complaint: IP blocked, yet the bot sat in direct backoff
(«تلاش 5، حدود 30 ثانیه دیگه») instead of going to a proxy.
Now: first refusal switches progress to the proxy search before any
direct sleep/connect_progress; direct retry only if no proxy found;
failed searches are negative-cached so retries don't re-search.
"""
import unittest
from unittest.mock import patch

import bot

REFUSED = bot.MirrorError(
    "اتصال به سایت نشد: [Errno 111] Connection refused")


class Base(unittest.TestCase):
    def setUp(self):
        bot.set_proxy_url("")
        bot.set_auto_proxy_mode("on-block")
        bot.clear_auto_proxy()
        bot._AUTO_PROXY_CACHE.clear()
        bot._AUTO_PROXY_NEGATIVE.clear()

    def tearDown(self):
        bot.set_proxy_url("")
        bot.set_auto_proxy_mode("on-block")
        bot.clear_auto_proxy()
        bot._AUTO_PROXY_CACHE.clear()
        bot._AUTO_PROXY_NEGATIVE.clear()


class TestProxyFirst(Base):
    def test_refused_goes_proxy_before_any_direct_retry(self):
        events = []
        calls = []

        def fetch(url, max_bytes):
            calls.append(bot.get_proxy())
            if len(calls) == 1:
                raise REFUSED
            return "ok"

        def fake_activate(host, port=443, progress=None, finder=None):
            events.append("proxy-search")
            if progress:
                progress()
            cfg = bot.parse_proxy_url("socks5://1.1.1.1:1080")
            bot._AUTO_PROXY_CURRENT = cfg
            bot._AUTO_PROXY_POOL = [cfg]
            return cfg

        cfg = bot.Config(token="x", auto_proxy="on-block")
        with patch.object(bot, "activate_auto_proxy", fake_activate), \
             patch.object(bot.time, "sleep",
                          lambda s: events.append("sleep")):
            out = bot._fetch_initial_with_retry(
                fetch, "https://example.com/", cfg,
                connect_progress=lambda a, d: events.append("direct"),
                auto_proxy_progress=lambda: events.append("proxy-msg"))
        self.assertEqual(out, "ok")
        # Proxy search + message first; NO direct retry message/sleep.
        self.assertEqual(events, ["proxy-search", "proxy-msg"])
        self.assertIsNotNone(calls[1])

    def test_no_proxy_found_then_direct_retry(self):
        events = []
        calls = []

        def fetch(url, max_bytes):
            calls.append(1)
            if len(calls) <= 2:
                raise REFUSED
            return "ok"

        cfg = bot.Config(token="x", auto_proxy="on-block")
        with patch.object(bot, "activate_auto_proxy",
                          lambda *a, **k: events.append("proxy") or None), \
             patch.object(bot.time, "sleep", lambda s: None):
            out = bot._fetch_initial_with_retry(
                fetch, "https://example.com/", cfg,
                connect_progress=lambda a, d: events.append("direct"),
                auto_proxy_progress=lambda: events.append("proxy-msg"))
        self.assertEqual(out, "ok")
        self.assertEqual(events[0], "proxy")       # proxy tried first
        self.assertIn("direct", events)            # then direct retry
        self.assertEqual(events.count("proxy"), 1)  # searched only once

    def test_fetch_url_activation_shows_progress(self):
        events = []

        def once(url, max_bytes, cookie_header="", auth_header=""):
            if bot.get_proxy() is None:
                raise REFUSED
            return bot.FetchResult(url, "text/html", "utf-8", b"ok")

        def fake_activate(host, port=443, progress=None, finder=None):
            if progress:
                progress()
            cfg = bot.parse_proxy_url("socks5://1.1.1.1:1080")
            bot._AUTO_PROXY_CURRENT = cfg
            bot._AUTO_PROXY_POOL = [cfg]
            return cfg

        token = bot._AUTO_PROXY_PROGRESS.set(
            lambda: events.append("proxy-msg"))
        try:
            with patch.object(bot, "_fetch_url_once", once), \
                 patch.object(bot, "activate_auto_proxy", fake_activate), \
                 patch.object(bot.time, "sleep", lambda s: None):
                result = bot.fetch_url("https://example.com/", 1000)
        finally:
            bot._AUTO_PROXY_PROGRESS.reset(token)
        self.assertEqual(result.data, b"ok")
        self.assertEqual(events, ["proxy-msg"])

    def test_negative_cache_no_research(self):
        searches = []

        def list_fetcher(url):
            searches.append(url)
            return ""

        found = bot.find_auto_proxies(
            "example.com", 443, list_fetcher=list_fetcher,
            tester=lambda cfg, h, p: None)
        self.assertEqual(found, [])
        first = len(searches)
        self.assertGreater(first, 0)
        found2 = bot.find_auto_proxies(
            "example.com", 443, list_fetcher=list_fetcher,
            tester=lambda cfg, h, p: None)
        self.assertEqual(found2, [])
        self.assertEqual(len(searches), first)  # no re-search


if __name__ == "__main__":
    unittest.main()


class TestLoginCookieStillGetsProxy(Base):
    def test_e2e_refused_direct_proxy_success_with_login_cookie(self):
        """Root cause: login cookie stored under parent domain used to
        disable auto-proxy for www. Now refused direct -> proxy public."""
        events = []
        seen = []

        def once(url, max_bytes, cookie_header="", auth_header=""):
            seen.append((bool(cookie_header or auth_header),
                         bot.get_proxy() is not None))
            if cookie_header or auth_header or bot.get_proxy() is None:
                raise REFUSED
            return bot.FetchResult(url, "text/html", "utf-8",
                                   b"<html>ok</html>")

        def finder(host, port=443, progress=None):
            events.append("proxy-search")
            if progress:
                progress()
            return [bot.parse_proxy_url("socks5://1.1.1.1:1080")]

        cookies = {"example.com": "session=secret"}
        fetcher = bot.make_cookie_fetcher(cookies)
        cfg = bot.Config(token="x", auto_proxy="on-block")
        with patch.object(bot, "_fetch_url_once", once), \
             patch.object(bot, "find_auto_proxies", finder), \
             patch.object(bot.time, "sleep", lambda s: None):
            result = bot._fetch_initial_with_retry(
                fetcher, "https://www.example.com/", cfg,
                connect_progress=lambda a, d: events.append("direct"),
                auto_proxy_progress=lambda: events.append("proxy-msg"),
                allow_auto_proxy=True)
        self.assertEqual(result.data, b"<html>ok</html>")
        self.assertIn("proxy-search", events)
        self.assertNotIn("direct", events)
        # credentials were only ever sent direct (no proxy), and the
        # successful proxy fetch carried NO credentials.
        for credentialed, via_proxy in seen:
            self.assertFalse(credentialed and via_proxy)
        self.assertEqual(seen[-1], (False, True))

    def test_auto_proxy_env_parsing(self):
        self.assertEqual(bot.parse_auto_proxy_mode(""), "on-block")
        self.assertEqual(bot.parse_auto_proxy_mode("on-block"), "on-block")
        self.assertEqual(bot.parse_auto_proxy_mode("0"), "off")
        self.assertEqual(bot.parse_auto_proxy_mode("1"), "always")
