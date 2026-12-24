#!/usr/bin/env python3
"""v4.2.1 regression: both-methods login pages, hidden password steps,
and JS/API (JSON endpoint) login. Local http.server fixtures only."""

import json
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import bot
from test_login import make_bot, msg

# Both methods VISIBLE, plain HTML forms.
BOTH_PAGE = """<html><body>
<form method="post" action="/send-code">
<input type="tel" name="phone" placeholder="09xxxxxxxxx">
<button>دریافت کد</button></form>
<form method="post" action="/do-login">
<input type="tel" name="username"><input type="password" name="password">
<button>ورود</button></form>
</body></html>"""

CODE_PAGE = """<html><body><form method="post" action="/verify-code">
<input name="otp_code" autocomplete="one-time-code">
</form></body></html>"""

# Shelter-style: visible OTP step, dormant hidden password step, JS API.
API_PAGE = """<html><head><meta name="csrf-token" content="csrf42"></head><body>
<form class="step on" id="sPhone"><input type="tel" name="phone" id="phone"
 placeholder="09xxxxxxxxx"><button>دریافت کد</button></form>
<form class="step" id="sOtp"><input autocomplete="one-time-code"></form>
<form class="step" id="sPass"><input type="tel" name="username">
<input type="password" name="password"></form>
<script>window.LOGIN={"endpoints":{"otp":"/auth/request-otp",
"verify":"/auth/verify","pass":"/auth/login-password"},"csrf":"meta"};</script>
</body></html>"""

# Both methods visible AND JS/API driven.
API_BOTH_PAGE = API_PAGE.replace('class="step" id="sPass"',
                                 'class="step on" id="sPass"')


class Handler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def _send(self, code, body="", ctype="text/html; charset=utf-8",
              headers=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or []):
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        pages = {"/both": BOTH_PAGE, "/api": API_PAGE,
                 "/api-both": API_BOTH_PAGE,
                 "/dashboard": "<html><body>welcome</body></html>"}
        if self.path in pages:
            self._send(200, pages[self.path],
                       headers=[("Set-Cookie", "pre=1; Path=/")])
        else:
            self._send(404, "not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        Handler.seen.append((self.path, raw, dict(self.headers)))
        if self.path == "/send-code":
            self._send(200, CODE_PAGE)
        elif self.path == "/verify-code":
            fields = dict(urllib.parse.parse_qsl(raw))
            if fields.get("otp_code") == "12345":
                self._send(302, "", headers=[
                    ("Location", "/dashboard"),
                    ("Set-Cookie", "session=form-otp; Path=/; HttpOnly")])
            else:
                self._send(200, CODE_PAGE)
        elif self.path == "/do-login":
            fields = dict(urllib.parse.parse_qsl(raw))
            if fields.get("password") == "s3cret":
                self._send(302, "", headers=[
                    ("Location", "/dashboard"),
                    ("Set-Cookie", "session=form-pass; Path=/; HttpOnly")])
            else:
                self._send(200, BOTH_PAGE)
        elif self.path.startswith("/auth/"):
            if self.headers.get("X-CSRF-TOKEN") != "csrf42":
                self._send(419, json.dumps({"message": "csrf"}),
                           "application/json")
                return
            data = json.loads(raw or "{}")
            if self.path == "/auth/request-otp":
                if data.get("phone") == "09123456789":
                    self._send(200, json.dumps({"ok": True}),
                               "application/json")
                else:
                    self._send(422, json.dumps({"message": "شماره نامعتبر"}),
                               "application/json")
            elif self.path == "/auth/verify":
                if data.get("code") == "12345":
                    self._send(200, json.dumps({"redirect": "/dashboard"}),
                               "application/json",
                               [("Set-Cookie",
                                 "session=api-otp; Path=/; HttpOnly")])
                else:
                    self._send(422, json.dumps({"message": "کد اشتباه"}),
                               "application/json")
            elif self.path == "/auth/login-password":
                if data.get("phone") == "09123456789" and \
                        data.get("password") == "s3cret":
                    self._send(200, json.dumps(
                        {"access_token": "tok-1234567890abcdef"}),
                        "application/json")
                else:
                    self._send(401, json.dumps({"message": "رمز اشتباه"}),
                               "application/json")
        else:
            self._send(404, "not found")


class ChoiceAndApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.patcher = patch.object(
            bot, "validate_public_url",
            lambda url: urllib.parse.urlparse(url))
        cls.patcher.start()

    @classmethod
    def tearDownClass(cls):
        cls.patcher.stop()
        cls.server.shutdown()

    def setUp(self):
        Handler.seen = []

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_both_visible_offers_choice_otp_path(self):
        kind, session = bot.probe_login(self.url("/both"))
        self.assertEqual(kind, "choice")
        self.assertEqual(bot.choose_login_method(session, "otp"), "otp_phone")
        self.assertTrue(bot.submit_phone(session, "09123456789").needs_otp)
        result = bot.submit_otp(session, "12345")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=form-otp", result.cookie_header)

    def test_both_visible_choice_password_path(self):
        kind, session = bot.probe_login(self.url("/both"))
        self.assertEqual(kind, "choice")
        self.assertEqual(bot.choose_login_method(session, "password"),
                         "password")
        result = bot.submit_password(session, "09123456789", "s3cret")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=form-pass", result.cookie_header)

    def test_hidden_password_step_otp_direct_api(self):
        # Regression (real-world site): visible phone form + hidden password
        # step => OTP directly, password never asked.
        kind, session = bot.probe_login(self.url("/api"))
        self.assertEqual(kind, "otp_phone")
        self.assertIsNone(session.password_form)
        self.assertEqual(session.api["otp"], self.url("/auth/request-otp"))
        self.assertEqual(session.api["verify"], self.url("/auth/verify"))
        result = bot.submit_phone(session, "۰۹۱۲۳۴۵۶۷۸۹")
        self.assertTrue(result.needs_otp, result.message)
        result = bot.submit_otp(session, "۱۲۳۴۵")
        self.assertTrue(result.ok, result.message)
        self.assertIn("session=api-otp", result.cookie_header)
        bodies = [json.loads(raw) for path, raw, _ in Handler.seen
                  if path.startswith("/auth/")]
        self.assertEqual(bodies[0], {"phone": "09123456789"})
        self.assertEqual(bodies[1],
                         {"phone": "09123456789", "code": "12345"})

    def test_api_both_visible_choice_password_bearer(self):
        kind, session = bot.probe_login(self.url("/api-both"))
        self.assertEqual(kind, "choice")
        bot.choose_login_method(session, "password")
        result = bot.submit_password(session, "09123456789", "s3cret")
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.cookie_header,
                         "__bearer__:tok-1234567890abcdef")
        # Copy fetcher turns the stored marker into an Authorization header.
        captured = {}

        def fake_fetch(url, max_bytes, cookie_header="", auth_header=""):
            captured.update(cookie=cookie_header, auth=auth_header)
            return "ok"

        with patch.object(bot, "fetch_url", fake_fetch):
            fetch = bot.make_cookie_fetcher(
                {"127.0.0.1": result.cookie_header})
            # make_cookie_fetcher compares base identity; rebuild inside patch
            fetch = bot.make_cookie_fetcher(
                {"127.0.0.1": result.cookie_header}, base_fetch=bot.fetch_url)
            fetch(self.url("/dashboard"), 1000)
        self.assertEqual(captured["auth"], "Bearer tok-1234567890abcdef")
        self.assertEqual(captured["cookie"], "")

    def test_api_wrong_code_retry(self):
        kind, session = bot.probe_login(self.url("/api"))
        bot.submit_phone(session, "09123456789")
        result = bot.submit_otp(session, "00000")
        self.assertTrue(result.needs_otp)
        result = bot.submit_otp(session, "12345")
        self.assertTrue(result.ok, result.message)

    def test_bot_choice_buttons_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            kind, session = bot.probe_login(self.url("/both"))
            telegram._login_pending[7] = {
                "url": self.url("/both"), "session": session,
                "choice_expires": bot.time.time() + 300}
            telegram._waiting[7] = "login_probe"
            telegram._release(7)
            # Simulate probe job result handling for choice.
            with patch.object(bot, "probe_login",
                              return_value=(kind, session)):
                telegram._login_probe_job(9, 7, self.url("/both"))
            self.assertEqual(telegram._waiting[7], "login_choice")
            markup = sent[-1][2]
            texts = [b["text"] for row in markup["inline_keyboard"]
                     for b in row]
            self.assertEqual(texts, ["📱 کد پیامکی", "🔑 رمز عبور"])
            # Typing instead of tapping: reminded, state kept.
            telegram.handle_update(msg("09123456789"))
            self.assertEqual(telegram._waiting[7], "login_choice")
            # Tap OTP.
            telegram.handle_update({"callback_query": {
                "id": "1", "from": {"id": 7}, "message": {"chat": {"id": 9}},
                "data": "login_method:otp"}})
            self.assertEqual(telegram._waiting[7], "login_phone")
            self.assertIn("شماره موبایل", sent[-1][1])

    def test_bot_choice_cancel_and_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            kind, session = bot.probe_login(self.url("/both"))
            telegram._login_pending[7] = {"session": session,
                                          "choice_expires": 0}
            telegram._waiting[7] = "login_choice"
            telegram.handle_update({"callback_query": {
                "id": "1", "from": {"id": 7}, "message": {"chat": {"id": 9}},
                "data": "login_method:pass"}})
            self.assertNotIn(7, telegram._waiting)
            self.assertNotIn(7, telegram._login_pending)
            self.assertIn("منقضی", sent[-1][1])


if __name__ == "__main__":
    unittest.main()


class HoneypotTests(unittest.TestCase):
    PAGE = """<html><body>
    <form method="post" action="/do-login">
    <input type="hidden" name="csrf" value="tok123">
    <input type="text" name="username">
    <input type="password" name="password">
    <input type="password" name="password_confirm" style="display:none">
    <input type="text" name="website" tabindex="-1" autocomplete="off">
    <input type="text" name="honeypot" class="hidden">
    </form></body></html>"""

    def test_honeypot_fields_submitted_empty(self):
        form = bot.parse_login_form(self.PAGE, "https://example.com/login")
        self.assertIsNotNone(form)
        pairs = dict(bot.build_login_fields(form, "admin", "s3cret"))
        self.assertEqual(pairs["username"], "admin")
        self.assertEqual(pairs["password"], "s3cret")
        self.assertEqual(pairs["csrf"], "tok123")  # genuine hidden as-is
        self.assertEqual(pairs["password_confirm"], "")
        self.assertEqual(pairs["website"], "")
        self.assertEqual(pairs["honeypot"], "")
        self.assertNotIn("s3cret",
                         [v for k, v in pairs.items() if k != "password"])
