#!/usr/bin/env python3
"""Offline tests for SiteCopyBot v4.1 auto-login (local http.server only)."""

import socket
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import bot


def fake_dns(host, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


LOGIN_PAGE = """<html><body>
<form method="post" action="/do-login">
<input type="hidden" name="csrf" value="tok123">
<input type="text" name="username" value="">
<input type="password" name="password" value="">
<input type="checkbox" name="remember" value="1" checked>
<input type="submit" name="go" value="Login">
</form></body></html>"""

WP_PAGE = """<html><body>
<form method="post" action="/wp-login.php">
<input type="text" name="log" id="user_login" value="">
<input type="password" name="pwd" id="user_pass" value="">
<input type="hidden" name="redirect_to" value="/wp-admin/">
<input type="submit" name="wp-submit" value="Log In">
</form></body></html>"""


class Handler(BaseHTTPRequestHandler):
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
        if self.path == "/login":
            self._send(200, LOGIN_PAGE, [("Set-Cookie", "pre=1; Path=/")])
        elif self.path == "/wp-login.php":
            self._send(200, WP_PAGE,
                       [("Set-Cookie", "wordpress_test_cookie=WP+Cookie+check; Path=/")])
        elif self.path == "/captcha":
            self._send(200, LOGIN_PAGE.replace(
                "</form>", '<div class="g-recaptcha"></div></form>'))
        elif self.path == "/otp":
            self._send(200, LOGIN_PAGE.replace(
                "</form>",
                '<input name="otp_code" autocomplete="one-time-code"></form>'))
        elif self.path == "/noform":
            self._send(200, "<html><body>hello, no form here</body></html>")
        elif self.path in ("/dashboard", "/wp-admin/"):
            self._send(200, "<html><body>welcome admin</body></html>")
        else:
            self._send(404, "not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        fields = dict(urllib.parse.parse_qsl(
            self.rfile.read(length).decode("utf-8", "replace")))
        cookie = self.headers.get("Cookie") or ""
        if self.path == "/do-login":
            ok = (fields.get("csrf") == "tok123" and "pre=1" in cookie
                  and fields.get("username") == "admin"
                  and fields.get("password") == "s3cret")
            if ok:
                self._send(302, "", [("Location", "/dashboard"),
                                      ("Set-Cookie", "session=xyz; Path=/; HttpOnly")])
            else:
                self._send(200, LOGIN_PAGE + "<p>wrong credentials</p>")
        elif self.path == "/wp-login.php":
            ok = (fields.get("log") == "admin" and fields.get("pwd") == "s3cret"
                  and "wordpress_test_cookie=WP" in cookie)
            if ok:
                self._send(302, "", [("Location", "/wp-admin/"),
                                      ("Set-Cookie",
                                       "wordpress_logged_in_abc=zzz; Path=/; HttpOnly")])
            else:
                self._send(200, WP_PAGE + "<p>ERROR</p>")
        else:
            self._send(404, "not found")


class LoginEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        # Local fixture only: bypass the public-IP SSRF guard in tests.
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

    def test_success_stores_session_cookie(self):
        result = bot.perform_login(self.url("/login"), "admin", "s3cret")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=xyz", result.cookie_header)
        self.assertIn("pre=1", result.cookie_header)
        self.assertEqual(result.domain, "127.0.0.1")

    def test_wrong_password_fails(self):
        result = bot.perform_login(self.url("/login"), "admin", "wrong")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "bad_credentials")
        self.assertEqual(result.cookie_header, "")

    def test_wordpress_login(self):
        result = bot.perform_login(self.url("/wp-login.php"), "admin", "s3cret")
        self.assertTrue(result.ok, result.message)
        self.assertIn("wordpress_logged_in_abc=zzz", result.cookie_header)
        self.assertNotIn("wordpress_test_cookie", result.cookie_header)

    def test_captcha_detected(self):
        result = bot.perform_login(self.url("/captcha"), "admin", "s3cret")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "captcha")
        self.assertIn("/cookies", result.message)
        # Password + code field on one page: password form is preferred.
        kind, _payload = bot.probe_login(self.url("/otp"))
        self.assertEqual(kind, "password")

    def test_no_form(self):
        result = bot.perform_login(self.url("/noform"), "admin", "s3cret")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "no_form")

    def test_network_error(self):
        result = bot.perform_login(self.url("/missing"), "admin", "s3cret")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "network")

    def test_form_parsing_fields(self):
        form = bot.parse_login_form(LOGIN_PAGE, "https://example.com/login")
        self.assertEqual(form["action_url"], "https://example.com/do-login")
        pairs = dict(bot.build_login_fields(form, "u", "p"))
        self.assertEqual(pairs["csrf"], "tok123")
        self.assertEqual(pairs["username"], "u")
        self.assertEqual(pairs["password"], "p")
        self.assertEqual(pairs["remember"], "1")

    def test_curl_fallback_never_puts_password_in_argv(self):
        seen = {}

        def fake_runner(args, capture_output=True, timeout=30):
            seen["args"] = list(args)
            header_path = args[args.index("-D") + 1]
            body_path = args[args.index("-o") + 1]
            data_ref = args[args.index("--data-binary") + 1]
            seen["data"] = Path(data_ref[1:]).read_bytes()
            seen["data_mode"] = oct(Path(data_ref[1:]).stat().st_mode & 0o777)
            Path(header_path).write_text(
                "HTTP/1.1 302 Found\r\nLocation: /dashboard\r\n"
                "Set-Cookie: session=xyz; Path=/\r\n\r\n")
            Path(body_path).write_bytes(b"")

            class Proc:
                returncode = 0
                stderr = b""
            return Proc()

        jar = bot._SimpleCookieJar()
        jar.cookies["pre"] = "1"
        with patch.object(bot.shutil, "which", return_value="/usr/bin/curl"):
            status, location, set_cookies, _, _ = bot._login_request_curl(
                "POST", "https://example.com/do-login",
                b"username=admin&password=s3cret", jar,
                "https://example.com/login", runner=fake_runner)
        self.assertEqual(status, 302)
        self.assertEqual(set_cookies, ["session=xyz; Path=/"])
        self.assertNotIn("s3cret", " ".join(seen["args"]))
        self.assertIn(b"s3cret", seen["data"])
        self.assertEqual(seen["data_mode"], "0o600")


def make_bot(tmp, admin_ids={7}):
    config = bot.Config(token="x", admin_user_ids=admin_ids,
                        preview_dir=Path(tmp) / "previews",
                        preview_base_url="https://example.com/previews")
    telegram = bot.TelegramBot(config)
    telegram.history_store = bot.JsonStore(Path(tmp) / "history.json", {})
    telegram.schedule_store = bot.JsonStore(Path(tmp) / "schedules.json", [])
    telegram.cookie_store = bot.JsonStore(Path(tmp) / "cookies.json", {})
    telegram.watch_store = bot.JsonStore(Path(tmp) / "watches.json", [])
    telegram.jobs_dir = Path(tmp) / "jobs"
    sent = []
    telegram.send_message = lambda chat_id, text, markup=None: (
        sent.append((chat_id, text, markup)) or {"message_id": 1})
    telegram.call = lambda method, payload=None, timeout=35: {}
    return telegram, sent


def msg(text, user_id=7):
    return {"message": {"chat": {"id": 9}, "from": {"id": user_id}, "text": text}}


class LoginFlowTests(unittest.TestCase):
    def test_flow_states_and_password_with_slash(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            captured = {}

            def fake_job(chat_id, user_id, url, username, password, session=None):
                captured.update(url=url, username=username, password=password)
                telegram._release(user_id)

            def fake_probe(chat_id, user_id, url):
                telegram._release(user_id)
                telegram._login_pending[user_id]["session"] = None
                telegram._waiting[user_id] = "login_user"

            with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                    patch.object(telegram, "_login_job", fake_job), \
                    patch.object(telegram, "_login_probe_job", fake_probe):
                telegram.handle_update(msg("/login https://example.com/wp-login.php"))
                for _ in range(100):
                    if telegram._waiting.get(7) == "login_user":
                        break
                    threading.Event().wait(0.02)
                self.assertEqual(telegram._waiting[7], "login_user")
                telegram.handle_update(msg("admin"))
                self.assertEqual(telegram._waiting[7], "login_pass")
                telegram.handle_update(msg("/s3cret-pass"))
                for _ in range(100):
                    if captured:
                        break
                    threading.Event().wait(0.02)
            self.assertEqual(captured["url"], "https://example.com/wp-login.php")
            self.assertEqual(captured["username"], "admin")
            self.assertEqual(captured["password"], "/s3cret-pass")
            self.assertNotIn(7, telegram._waiting)
            self.assertNotIn(7, telegram._login_pending)
            self.assertNotIn("s3cret", " ".join(t for _, t, _ in sent))

    def test_menu_button_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            telegram.handle_update({"callback_query": {
                "id": "1", "from": {"id": 7}, "message": {"chat": {"id": 9}},
                "data": "menu:login"}})
            self.assertEqual(telegram._waiting[7], "login_url")
            telegram.handle_update(msg("/cancel"))
            self.assertNotIn(7, telegram._waiting)
            markup = bot.main_menu_markup()
            texts = [b["text"] for row in markup["inline_keyboard"] for b in row]
            self.assertIn("🔐 لاگین خودکار", texts)

    def test_login_job_success_saves_cookie(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            telegram._active_users.add(7)
            ok = bot.LoginResult(True, "example.com",
                                 cookie_header="session=xyz")
            with patch.object(bot, "perform_login", return_value=ok):
                telegram._login_job(9, 7, "https://example.com/login",
                                    "admin", "s3cret")
            self.assertEqual(bot.load_cookies(telegram.cookie_store, 7),
                             {"example.com": "session=xyz"})
            self.assertIn("انجام شد", sent[-1][1])
            self.assertNotIn("s3cret", " ".join(t for _, t, _ in sent))
            self.assertNotIn(7, telegram._active_users)

    def test_login_job_failure_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            telegram._active_users.add(7)
            fail = bot.LoginResult(False, "example.com", error_kind="captcha",
                                   message=bot._LOGIN_MESSAGES["captcha"])
            with patch.object(bot, "perform_login", return_value=fail):
                telegram._login_job(9, 7, "https://example.com/login",
                                    "admin", "s3cret")
            self.assertEqual(bot.load_cookies(telegram.cookie_store, 7), {})
            self.assertIn("/cookies", sent[-1][1])
            self.assertIn("حذف کن", sent[-1][1])


if __name__ == "__main__":
    unittest.main()
