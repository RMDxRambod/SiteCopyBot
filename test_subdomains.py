#!/usr/bin/env python3
"""Offline tests for v4.2: subdomain crawl, exhaustive discovery, raised
caps, phone-username login, SMS-OTP login, login-cookie parent rule."""

import os
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import bot
from test_login import make_bot, msg


def html_result(url, body):
    if isinstance(body, str):
        body = body.encode()
    return bot.FetchResult(url, "text/html", "utf-8", body)


def make_fetcher(pages, calls=None):
    def fake_fetch(url, max_bytes):
        if calls is not None:
            calls.append(url)
        if url not in pages:
            raise bot.MirrorError("404")
        return pages[url]
    return fake_fetch


def xml_result(url, body):
    return bot.FetchResult(url, "application/xml", "utf-8", body.encode())


class HostMatchingTests(unittest.TestCase):
    def test_registrable_and_same_site(self):
        self.assertEqual(bot.registrable_domain("shop.example.com"), "example.com")
        self.assertEqual(bot.registrable_domain("a.b.example.co.ir"), "example.co.ir")
        self.assertEqual(bot.registrable_domain("example.co.uk"), "example.co.uk")
        self.assertIsNone(bot.registrable_domain("127.0.0.1"))
        self.assertIsNone(bot.registrable_domain("localhost"))
        self.assertTrue(bot.same_site_host("shop.example.com", "example.com"))
        self.assertTrue(bot.same_site_host("www.example.com", "example.com"))
        self.assertTrue(bot.same_site_host("example.com", "www.example.com"))
        self.assertTrue(bot.same_site_host("blog.example.co.ir", "example.co.ir"))
        self.assertFalse(bot.same_site_host("example.com.evil.com", "example.com"))
        self.assertFalse(bot.same_site_host("other.com", "example.com"))
        self.assertFalse(bot.same_site_host("shop.other.co.ir", "example.co.ir"))

    def test_raised_caps(self):
        config = bot.Config(disk_reserve_bytes=0)
        self.assertEqual(config.hard_max_pages, 5000)
        self.assertEqual(config.default_max_pages, 1000)
        self.assertEqual(config.max_files, 15000)
        self.assertEqual(config.max_total_bytes, 2048 * 1024 * 1024)
        self.assertEqual(config.max_file_bytes, 100 * 1024 * 1024)
        self.assertEqual(bot.MAX_SUBDOMAINS, 100)
        with patch.dict(os.environ, {"DEFAULT_MAX_PAGES": "5000",
                                     "MAX_FILES": "9999"}):
            env_config = bot.Config.from_env()
        self.assertEqual(env_config.default_max_pages, 5000)
        self.assertEqual(env_config.max_files, 9999)


class SubdomainCrawlTests(unittest.TestCase):
    def _pages(self):
        return {
            "https://example.com/": html_result(
                "https://example.com/",
                '<html><head><link rel="alternate" type="application/rss+xml" '
                'href="/feed.xml"></head><body>'
                '<a href="https://shop.example.com/item/">shop</a>'
                '<a href="https://blog.example.com/post/">blog</a>'
                '<a href="https://other.com/x">ext</a>'
                '<a href="/about/">about</a>'
                '<a href="/files/catalog.pdf">pdf</a>'
                '<iframe src="https://example.com/frame/"></iframe>'
                "</body></html>"),
            "https://example.com/about/": html_result(
                "https://example.com/about/", "<html><body>about</body></html>"),
            "https://example.com/frame/": html_result(
                "https://example.com/frame/", "<html><body>frame</body></html>"),
            "https://example.com/feed-page/": html_result(
                "https://example.com/feed-page/", "<html><body>feed</body></html>"),
            "https://example.com/robots-page/": html_result(
                "https://example.com/robots-page/", "<html><body>robots</body></html>"),
            "https://shop.example.com/item/": html_result(
                "https://shop.example.com/item/",
                '<html><body><a href="https://example.com/about/">about</a>'
                '<a href="https://blog.example.com/post/">blog</a>'
                '<img src="https://shop.example.com/img/p.png"></body></html>'),
            "https://blog.example.com/post/": html_result(
                "https://blog.example.com/post/", "<html><body>post</body></html>"),
            "https://example.com/files/catalog.pdf": bot.FetchResult(
                "https://example.com/files/catalog.pdf", "application/pdf",
                "utf-8", b"%PDF-fake"),
            "https://shop.example.com/img/p.png": bot.FetchResult(
                "https://shop.example.com/img/p.png", "image/png", "utf-8", b"PNG"),
            "https://example.com/sitemap.xml": xml_result(
                "https://example.com/sitemap.xml",
                "<urlset><url><loc>https://shop.example.com/item/</loc></url>"
                "<url><loc>https://other.com/nope/</loc></url></urlset>"),
            "https://example.com/robots.txt": bot.FetchResult(
                "https://example.com/robots.txt", "text/plain", "utf-8",
                b"User-agent: *\nSitemap: https://example.com/sitemap-main.xml\n"),
            "https://example.com/sitemap-main.xml": xml_result(
                "https://example.com/sitemap-main.xml",
                "<urlset><url><loc>https://example.com/robots-page/</loc></url></urlset>"),
            "https://example.com/feed.xml": bot.FetchResult(
                "https://example.com/feed.xml", "application/rss+xml", "utf-8",
                b"<rss><channel><item><link>https://example.com/feed-page/</link>"
                b"</item></channel></rss>"),
        }

    def test_main_shop_blog_crawl(self):
        calls = []
        progress_infos = []
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "site"
            result = bot.mirror_site_multi(
                "https://example.com/", dest, bot.Config(disk_reserve_bytes=0), max_pages=30,
                fetcher=make_fetcher(self._pages(), calls),
                page_progress=progress_infos.append)
            # home, about, frame(iframe), feed-page, robots-page, shop, blog
            self.assertEqual(result.pages, 7)
            self.assertNotIn("https://other.com/x", calls)
            self.assertTrue((dest / "about" / "index.html").exists())
            shop_page = dest / "_subdomains" / "shop.example.com" / "item" / "index.html"
            blog_page = dest / "_subdomains" / "blog.example.com" / "post" / "index.html"
            self.assertTrue(shop_page.exists())
            self.assertTrue(blog_page.exists())
            self.assertTrue((dest / "files" / "catalog.pdf").exists())
            home = (dest / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="_subdomains/shop.example.com/item/index.html"', home)
            self.assertIn('href="files/catalog.pdf"', home)
            shop = shop_page.read_text(encoding="utf-8")
            self.assertIn('href="../../../about/index.html"', shop)
            self.assertIn('href="../../blog.example.com/post/index.html"', shop)
            self.assertEqual(result.stats["host_pages"]["example.com"], 5)
            self.assertEqual(result.stats["host_pages"]["shop.example.com"], 1)
            self.assertEqual(result.stats["host_pages"]["blog.example.com"], 1)
            info = (dest / "_site-copy-info.txt").read_text(encoding="utf-8")
            self.assertIn("Host shop.example.com: 1 pages", info)
            self.assertTrue(progress_infos)
            self.assertEqual(progress_infos[-1]["pages"], 7)
            self.assertFalse((dest / "_pages_tmp").exists())

    def test_shared_page_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site", bot.Config(disk_reserve_bytes=0),
                max_pages=3, fetcher=make_fetcher(self._pages()))
            self.assertEqual(result.pages, 3)
            self.assertGreater(result.stats["skipped"]["cap"], 0)

    def test_subdomain_cap(self):
        pages = {
            "https://example.com/": html_result(
                "https://example.com/",
                "<html><body>"
                '<a href="https://a.example.com/">a</a>'
                '<a href="https://b.example.com/">b</a>'
                '<a href="https://c.example.com/">c</a>'
                "</body></html>"),
        }
        for sub in "abc":
            pages[f"https://{sub}.example.com/"] = html_result(
                f"https://{sub}.example.com/", "<html><body>x</body></html>")
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(bot, "MAX_SUBDOMAINS", 2):
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site", bot.Config(disk_reserve_bytes=0),
                max_pages=30, fetcher=make_fetcher(pages))
            self.assertEqual(result.pages, 3)  # main + 2 subdomains
            self.assertEqual(result.stats["skipped"]["subdomain_cap"], 1)

    def test_www_equivalence_layout(self):
        self.assertEqual(
            bot.page_local_path_for("https://www.example.com/about/", "example.com"),
            "about/index.html")
        self.assertEqual(
            bot.page_local_path_for("https://shop.example.com/", "example.com"),
            "_subdomains/shop.example.com/index.html")


class LoginCookieParentTests(unittest.TestCase):
    def test_login_subdomain_cookie_applies_everywhere(self):
        cookies = bot.store_login_cookie({}, "login.example.com", "session=abc")
        self.assertEqual(cookies["login.example.com"], "session=abc")
        self.assertEqual(cookies["example.com"], "session=abc")
        self.assertEqual(
            bot.cookie_header_for("https://example.com/", cookies), "session=abc")
        self.assertEqual(
            bot.cookie_header_for("https://shop.example.com/", cookies), "session=abc")
        self.assertEqual(
            bot.cookie_header_for("https://login.example.com/", cookies), "session=abc")

    def test_existing_parent_cookie_not_overwritten(self):
        cookies = bot.store_login_cookie(
            {"example.com": "session=parent"}, "login.example.com", "session=abc")
        self.assertEqual(cookies["example.com"], "session=parent")
        self.assertEqual(cookies["login.example.com"], "session=abc")
        # Longest match: login host keeps its own session.
        self.assertEqual(
            bot.cookie_header_for("https://login.example.com/", cookies),
            "session=abc")
        self.assertEqual(
            bot.cookie_header_for("https://example.com/", cookies),
            "session=parent")


class PhoneUsernameTests(unittest.TestCase):
    def test_tel_field_and_persian_digits(self):
        page = """<html><body><form method="post" action="/login">
        <input type="text" name="nickname" placeholder="نام">
        <input type="tel" name="cell" placeholder="شماره موبایل">
        <input type="password" name="password">
        </form></body></html>"""
        form = bot.parse_login_form(page, "https://example.com/login")
        pairs = dict(bot.build_login_fields(form, "۰۹۱۲۳۴۵۶۷۸۹", "pw"))
        self.assertEqual(pairs["cell"], "09123456789")
        self.assertEqual(bot.normalize_phone_username("user۱۲۳"), "user۱۲۳")
        self.assertEqual(bot.normalize_phone_username("+۹۸۹۱۲"), "+98912")


PHONE_PAGE = """<html><body>
<form method="post" action="/send-code">
<input type="hidden" name="csrf" value="tok1">
<input type="tel" name="mobile" placeholder="شماره موبایل">
<input type="submit" value="ارسال کد">
</form></body></html>"""

CODE_PAGE = """<html><body>
<form method="post" action="/verify">
<input type="hidden" name="csrf" value="tok2">
<input type="text" name="otp_code" autocomplete="one-time-code">
<input type="submit" value="ورود">
</form></body></html>"""

SPLIT_PAGE = """<html><body>
<form method="post" action="/verify-split">
<input type="hidden" name="csrf" value="tok3">
""" + "".join(
    f'<input type="text" name="d{i}" maxlength="1">' for i in range(6)) + """
<input type="submit" value="ورود">
</form></body></html>"""

PASS_2FA_PAGE = """<html><body>
<form method="post" action="/do-login-2fa">
<input type="text" name="username">
<input type="password" name="password">
<input type="submit" value="ورود">
</form></body></html>"""


class OtpHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body="", headers=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        for k, v in (headers or []):
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/otp-login":
            self._send(200, PHONE_PAGE, [("Set-Cookie", "pre=1; Path=/")])
        elif self.path == "/otp-split-login":
            self._send(200, PHONE_PAGE.replace("/send-code", "/send-code-split"),
                       [("Set-Cookie", "pre=1; Path=/")])
        elif self.path == "/login-2fa":
            self._send(200, PASS_2FA_PAGE, [("Set-Cookie", "pre=1; Path=/")])
        elif self.path == "/dashboard":
            self._send(200, "<html><body>welcome</body></html>")
        else:
            self._send(404, "not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        fields = dict(urllib.parse.parse_qsl(
            self.rfile.read(length).decode("utf-8", "replace")))
        cookie = self.headers.get("Cookie") or ""
        if self.path == "/send-code":
            if fields.get("mobile") == "09123456789" and "pre=1" in cookie:
                self._send(200, CODE_PAGE)
            else:
                self._send(200, PHONE_PAGE + "<p>bad phone</p>")
        elif self.path == "/send-code-split":
            self._send(200, SPLIT_PAGE)
        elif self.path == "/verify":
            if fields.get("otp_code") == "123456" and fields.get("csrf") == "tok2":
                self._send(302, "", [("Location", "/dashboard"),
                                      ("Set-Cookie", "session=otp-ok; Path=/")])
            else:
                self._send(200, CODE_PAGE + "<p>wrong code</p>")
        elif self.path == "/verify-split":
            code = "".join(fields.get(f"d{i}", "") for i in range(6))
            if code == "123456":
                self._send(302, "", [("Location", "/dashboard"),
                                      ("Set-Cookie", "session=split-ok; Path=/")])
            else:
                self._send(200, SPLIT_PAGE + "<p>wrong code</p>")
        elif self.path == "/do-login-2fa":
            if fields.get("username") == "admin" and fields.get("password") == "s3cret":
                self._send(200, CODE_PAGE)
            else:
                self._send(200, PASS_2FA_PAGE + "<p>wrong</p>")
        else:
            self._send(404, "not found")


class OtpLoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), OtpHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.patcher = patch.object(
            bot, "validate_public_url",
            lambda url: urllib.parse.urlparse(url))
        cls.patcher.start()

    @classmethod
    def tearDownClass(cls):
        cls.patcher.stop()
        cls.server.shutdown()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_phone_then_code_success(self):
        kind, session = bot.probe_login(self.url("/otp-login"))
        self.assertEqual(kind, "otp_phone")
        result = bot.submit_phone(session, "۰۹۱۲۳۴۵۶۷۸۹")
        self.assertTrue(result.needs_otp)
        result = bot.submit_otp(session, "۱۲۳۴۵۶")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=otp-ok", result.cookie_header)

    def test_wrong_code_one_retry_then_fail(self):
        kind, session = bot.probe_login(self.url("/otp-login"))
        bot.submit_phone(session, "09123456789")
        result = bot.submit_otp(session, "000000")
        self.assertTrue(result.needs_otp)
        self.assertEqual(result.error_kind, "bad_code_retry")
        result = bot.submit_otp(session, "111111")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "bad_code")

    def test_wrong_code_then_correct(self):
        kind, session = bot.probe_login(self.url("/otp-login"))
        bot.submit_phone(session, "09123456789")
        self.assertTrue(bot.submit_otp(session, "000000").needs_otp)
        result = bot.submit_otp(session, "123456")
        self.assertTrue(result.ok, result.message)

    def test_split_digit_boxes(self):
        kind, session = bot.probe_login(self.url("/otp-split-login"))
        self.assertEqual(kind, "otp_phone")
        self.assertTrue(bot.submit_phone(session, "09123456789").needs_otp)
        result = bot.submit_otp(session, "123456")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=split-ok", result.cookie_header)

    def test_password_then_otp_2fa(self):
        kind, session = bot.probe_login(self.url("/login-2fa"))
        self.assertEqual(kind, "password")
        result = bot.submit_password(session, "admin", "s3cret")
        self.assertTrue(result.needs_otp)
        result = bot.submit_otp(session, "123456")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=otp-ok", result.cookie_header)

    def test_expired_otp_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            telegram._login_pending[7] = {"session": object(), "otp_expires": 0}
            telegram._waiting[7] = "login_otp"
            telegram.handle_update(msg("123456"))
            self.assertNotIn(7, telegram._waiting)
            self.assertNotIn(7, telegram._login_pending)
            self.assertIn("منقضی", sent[-1][1])


if __name__ == "__main__":
    unittest.main()
