#!/usr/bin/env python3
"""Regression tests: raw UTF-8 (Persian) URLs must fetch, not crash.

Live evidence (sheltertm copy): https://www.sheltertm.com/games/وارزون/
failed with "'ascii' codec can't encode characters" while the
percent-encoded form fetched fine. encode_url() is applied at collection,
normalization and every fetch layer; raw and encoded forms dedupe.
"""

import socket
import subprocess as sp
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

import bot


def fake_dns(host, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


RAW_PAGE = "https://www.sheltertm.com/games/وارزون/"
ENC_PAGE = ("https://www.sheltertm.com/games/"
            "%D9%88%D8%A7%D8%B1%D8%B2%D9%88%D9%86/")


class EncodeUrlTests(unittest.TestCase):
    def test_raw_persian_page_url(self):
        self.assertEqual(bot.encode_url(RAW_PAGE), ENC_PAGE)
        bot.encode_url(RAW_PAGE).encode("ascii")  # request-line safe

    def test_query_and_fragment_persian(self):
        url = "https://example.com/جستجو/?q=بازی جنگی#بخش"
        encoded = bot.encode_url(url)
        encoded.encode("ascii")
        self.assertIn("q=%D8%A8%D8%A7%D8%B2%DB%8C%20", encoded)
        self.assertNotIn("بازی", encoded)

    def test_already_encoded_unchanged_no_double_encode(self):
        self.assertEqual(bot.encode_url(ENC_PAGE), ENC_PAGE)
        lower = ENC_PAGE.replace("%D9", "%d9")
        result = bot.encode_url(lower)
        self.assertNotIn("%25", result)  # never double-encoded
        self.assertEqual(result, ENC_PAGE)  # hex normalized for dedupe

    def test_ascii_url_unchanged(self):
        url = "https://example.com/a/b.css?v=1&x[]=2"
        self.assertEqual(bot.encode_url(url), url)

    def test_stray_percent_encoded(self):
        self.assertIn("%25", bot.encode_url("https://example.com/100%/"))


class DedupeTests(unittest.TestCase):
    def test_normalize_raw_vs_encoded_same(self):
        self.assertEqual(bot.normalize_page_url(RAW_PAGE),
                         bot.normalize_page_url(ENC_PAGE))

    def test_collect_page_links_dedupes_raw_and_encoded(self):
        html = (f'<a href="/games/وارزون/">a</a>'
                f'<a href="/games/%d9%88%d8%a7%d8%b1%d8%b2%d9%88%d9%86/">b</a>')
        links = bot.collect_page_links(html, "https://www.sheltertm.com/",
                                       "sheltertm.com")
        self.assertEqual(links, [ENC_PAGE])

    def test_collect_assets_persian_and_dedupe(self):
        html = ('<img src="/عکس/لوگو.png">'
                '<img src="/%D8%B9%DA%A9%D8%B3/%D9%84%D9%88%DA%AF%D9%88.png">')
        assets = bot.collect_html_assets(html, "https://example.com/")
        self.assertEqual(len(assets), 1)
        assets[0].encode("ascii")
        self.assertTrue(assets[0].endswith(".png"))

    def test_scan_js_assets_persian(self):
        found = bot.scan_js_assets(
            'const a="/static/عکس.png";', "https://example.com/app.js")
        self.assertEqual(len(found), 1)
        found[0].encode("ascii")


class FetchLayerTests(unittest.TestCase):
    def test_fetch_url_encodes_before_request(self):
        seen = []

        def fake_context(url, max_bytes, context, **kwargs):
            seen.append(url)
            return bot.FetchResult(url, "text/html", "utf-8", b"<html>ok</html>")

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(bot, "_fetch_with_context", fake_context):
            result = bot.fetch_url(RAW_PAGE, 1024)
        self.assertEqual(seen, [ENC_PAGE])
        self.assertEqual(result.final_url, ENC_PAGE)

    def test_head_preflight_encodes(self):
        seen = []

        class FakeResponse:
            headers = {"Content-Length": "123"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return seen[-1]

        class FakeOpener:
            def open(self, request, timeout=None):
                seen.append(request.full_url)
                return FakeResponse()

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(bot.urllib.request, "build_opener",
                             return_value=FakeOpener()):
            length = bot.head_content_length(
                "https://example.com/عکس/لوگو.png")
        self.assertEqual(length, 123)
        seen[0].encode("ascii")
        self.assertNotIn("عکس", seen[0])

    def test_curl_fallback_encodes_url_and_redirect(self):
        calls = []
        responses = [
            (301, {"Location": "/games/وارزون/"}, b""),
            (200, {"Content-Type": "text/html; charset=utf-8"},
             b"<html>ok</html>"),
        ]

        def fake_runner(args, capture_output=True, timeout=30):
            calls.append(args[-1])
            status, headers, body = responses.pop(0)
            header_path = Path(args[args.index("-D") + 1])
            body_path = Path(args[args.index("-o") + 1])
            lines = [f"HTTP/1.1 {status} X"] + \
                [f"{k}: {v}" for k, v in headers.items()]
            header_path.write_text("\r\n".join(lines) + "\r\n\r\n",
                                   encoding="utf-8")
            body_path.write_bytes(body)
            return sp.CompletedProcess(args, 0, b"", b"")

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(bot.shutil, "which", return_value="/usr/bin/curl"):
            result = bot._fetch_with_curl(RAW_PAGE, 1024, runner=fake_runner)
        self.assertEqual(calls, [ENC_PAGE, ENC_PAGE])
        self.assertEqual(result.final_url, ENC_PAGE)

    def test_redirect_handler_encodes_target(self):
        handler = bot._ValidatingRedirectHandler()
        captured = {}

        def fake_super(self_, req, fp, code, msg, headers, newurl):
            captured["newurl"] = newurl
            return "request"

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(urllib.request.HTTPRedirectHandler,
                             "redirect_request", fake_super):
            handler.redirect_request(None, None, 301, "Moved", {}, RAW_PAGE)
        self.assertEqual(captured["newurl"], ENC_PAGE)


class LoginLayerTests(unittest.TestCase):
    def test_login_form_action_persian_encoded(self):
        html = ('<form action="/ورود/" method="post">'
                '<input name="username"><input type="password" name="pw">'
                '</form>')
        form = bot.parse_login_form(html, "https://example.com/")
        self.assertIsNotNone(form)
        form["action_url"].encode("ascii")
        self.assertNotIn("ورود", form["action_url"])

    def test_login_follow_redirect_persian_encoded(self):
        jar = bot._SimpleCookieJar()
        seen = []
        responses = [
            (302, "/داشبورد/", [], "text/html", b""),
            (200, "", [], "text/html; charset=utf-8", b"<html>ok</html>"),
        ]

        def fake_request(method, url, data, jar_, referer="", extra_headers=None):
            seen.append(url)
            return responses.pop(0)

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(bot, "_login_request", fake_request):
            final, status, _, _ = bot._login_follow(
                "GET", "https://example.com/ورود/", None, jar)
        self.assertEqual(status, 200)
        for url in seen + [final]:
            url.encode("ascii")
        self.assertNotIn("داشبورد", final)


if __name__ == "__main__":
    unittest.main()
