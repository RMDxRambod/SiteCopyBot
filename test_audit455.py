"""v4.5.5 overnight audit regression tests (groups 1-12)."""
import hashlib
import json
import threading
import time
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bot


def _cfg(td):
    cfg = bot.Config(disk_reserve_bytes=0)
    cfg.preview_dir = Path(td) / "previews"
    return cfg


class ProxyBase(unittest.TestCase):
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


def _activate_two():
    return bot.activate_auto_proxy(
        "example.com",
        finder=lambda *a, **k: [bot.parse_proxy_url("socks5://1.1.1.1:1080"),
                                bot.parse_proxy_url("socks5://2.2.2.2:1080"),
                                bot.parse_proxy_url("socks5://8.8.8.8:1080")])


class Test1ProxyHerd(ProxyBase):
    def test_rotate_expected_identity_noop_if_changed(self):
        first = _activate_two()
        stale_identity = first.identity
        nxt = bot.rotate_auto_proxy(stale_identity)
        self.assertEqual(nxt.host, "2.2.2.2")
        # Second caller from same failure wave: no-op, pool intact.
        again = bot.rotate_auto_proxy(stale_identity)
        self.assertEqual(again.host, "2.2.2.2")
        self.assertEqual(bot.get_proxy().host, "2.2.2.2")

    def test_find_single_flight(self):
        list_calls = []
        def list_fetcher(url):
            list_calls.append(url)
            return "9.9.9.9:1080\n"
        def tester(cfg, host, port):
            time.sleep(0.15)
            return 0.01 if cfg.host == "9.9.9.9" else None
        results = []
        def run():
            results.append(bot.find_auto_proxies(
                "example.com", 443, list_fetcher=list_fetcher, tester=tester))
        threads = [threading.Thread(target=run) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertEqual(len(results), 3)
        self.assertTrue(all(r and r[0].host == "9.9.9.9" for r in results))
        # One search only: 3 list URLs fetched once, waiters hit cache.
        self.assertEqual(len(list_calls), 6)  # 3 lists + 3 telegram channels (v4.6.3)

    def test_initial_loop_deadline_blocks_rotation(self):
        _activate_two()
        def fetch(url, max_bytes):
            raise bot.MirrorError("اتصال به سایت نشد: [Errno 111] Connection refused")
        with patch.object(bot, "rotate_auto_proxy") as rotate:
            with self.assertRaises(bot.MirrorError):
                bot._fetch_initial_loop(
                    fetch, "https://example.com/", _cfg("/tmp"), None, None,
                    True, "example.com", 443, time.time() - 1, True)
        rotate.assert_not_called()

    def test_initial_loop_rotation_cap(self):
        _activate_two()
        def fetch(url, max_bytes):
            raise bot.MirrorError("اتصال به سایت نشد: [Errno 111] Connection refused")
        with patch.object(bot, "rotate_auto_proxy",
                          return_value=bot.get_proxy()) as rotate, \
                patch.object(bot, "_INITIAL_RETRY_DELAYS", (0.02,)):
            with self.assertRaises(bot.MirrorError):
                bot._fetch_initial_loop(
                    fetch, "https://example.com/", _cfg("/tmp"), None, None,
                    True, "example.com", 443, time.time() + 0.4, True)
        self.assertEqual(rotate.call_count, bot._INITIAL_MAX_ROTATIONS)


class Test2Tail(ProxyBase):
    def test_progress_counts_unique_files(self):
        with TemporaryDirectory() as td:
            seen = []
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com",
                                     lambda u, m: None,
                                     progress=lambda d, r: seen.append(d))
            dl.mapping = {"https://example.com/a": "a.png",
                          "https://example.com/b": "a.png"}  # redirect alias
            dl._report_progress(force=True)
            self.assertEqual(seen[-1], 1)

    def test_terminal_failure_updates_last_progress(self):
        with TemporaryDirectory() as td:
            def fetcher(url, max_bytes):
                raise bot.MirrorError("سایت پاسخ 404 داد.", status=404)
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl._last_progress_time = time.time() - 3600
            self.assertEqual(dl._download_one("https://example.com/x.png"),
                             "failure")
            self.assertGreater(dl._last_progress_time, time.time() - 5)

    def test_tail_counts_in_flight_and_stamps_after_search(self):
        with TemporaryDirectory() as td:
            release = threading.Event()
            def fetcher(url, max_bytes):
                release.wait(10)
                return bot.FetchResult(url, "image/png", "utf-8", b"x")
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.enqueue(["https://example.com/slow.png"])
            search_end = []
            def fake_activate(host, port, progress=None):
                time.sleep(0.2)
                search_end.append(time.time())
                return None
            with patch.object(bot, "activate_auto_proxy", fake_activate):
                worker = threading.Thread(target=dl.process)
                worker.start()
                for _ in range(100):
                    if dl._in_flight:
                        break
                    time.sleep(0.02)
                self.assertEqual(dl._in_flight, 1)
                dl._last_progress_time = time.time() - 120
                dl._tail_rotated_at = 0.0
                for _ in range(100):
                    if search_end:
                        break
                    time.sleep(0.02)
                release.set()
                worker.join(10)
            self.assertTrue(search_end, "tail search never ran for in-flight file")
            self.assertGreaterEqual(dl._tail_rotated_at, search_end[0] - 0.01)


class Test3ProxyState(ProxyBase):
    def test_off_clears_and_get_proxy_respects_mode(self):
        _activate_two()
        self.assertIsNotNone(bot.get_proxy())
        bot.set_auto_proxy_mode("off")
        self.assertIsNone(bot.get_proxy())
        self.assertEqual(bot._AUTO_PROXY_POOL, [])
        # Even a stale current must not be handed out while off.
        bot._AUTO_PROXY_CURRENT = bot.parse_proxy_url("socks5://1.1.1.1:1080")
        self.assertIsNone(bot.get_proxy())


class Test4ResumeSafety(ProxyBase):
    def test_keep_resumable(self):
        with TemporaryDirectory() as td:
            job = Path(td)
            self.assertFalse(bot._keep_job_resumable(job))
            bot.save_job_state(job, {"status": "incomplete"})
            self.assertTrue(bot._keep_job_resumable(job))
            bot.save_job_state(job, {"status": "done"})
            self.assertTrue(bot._keep_job_resumable(job))
            self.assertEqual(bot.load_job_state(job)["status"], "incomplete")

    def _copy_job_stub(self, td):
        obj = bot.TelegramBot.__new__(bot.TelegramBot)
        obj.config = _cfg(td)
        obj.jobs_dir = Path(td) / "jobs"
        obj.jobs_dir.mkdir(parents=True, exist_ok=True)
        obj._cancel_events = {}
        obj._active_jobs = {}
        obj.cookie_store = bot.JsonStore(Path(td) / "cookies.json", {})
        obj.history_store = bot.JsonStore(Path(td) / "history.json", {})
        obj.messages = []
        obj.send_message = lambda chat, text, markup=None: (
            obj.messages.append(text), {"message_id": 1})[1]
        obj.edit_message = lambda *a, **k: obj.messages.append(a[2] if len(a) > 2 else "")
        obj._release = lambda user_id: None
        return obj

    def test_copy_job_error_keeps_checkpoint_job(self):
        with TemporaryDirectory() as td:
            obj = self._copy_job_stub(td)
            def boom(url, site_dir, config, **kwargs):
                bot.save_job_state(kwargs["checkpoint_dir"],
                                   {"status": "incomplete", "mode": "copy"})
                raise bot.MirrorError("شبکه قطع شد")
            with patch.object(bot, "mirror_site", boom), \
                    patch.object(bot, "find_browser_binary", return_value=None):
                obj._copy_job(1, 7, "copy", "https://example.com/", None, False)
            jobs = list(obj.jobs_dir.iterdir())
            self.assertEqual(len(jobs), 1, "checkpoint job was deleted")
            self.assertTrue(any("/resume" in m for m in obj.messages))

    def test_copy_job_error_without_checkpoint_cleans_up(self):
        with TemporaryDirectory() as td:
            obj = self._copy_job_stub(td)
            def boom(url, site_dir, config, **kwargs):
                raise bot.MirrorError("اصلاً وصل نشد")
            with patch.object(bot, "mirror_site", boom), \
                    patch.object(bot, "find_browser_binary", return_value=None):
                obj._copy_job(1, 7, "copy", "https://example.com/", None, False)
            self.assertEqual(list(obj.jobs_dir.iterdir()), [])

    def test_snapshot_includes_in_flight_and_restore_requeues(self):
        with TemporaryDirectory() as td:
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com",
                                     lambda u, m: None)
            dl._in_flight_urls = {"https://example.com/flying.png"}
            dl.enqueue(["https://example.com/queued.png"])
            snap = dl.snapshot()
            self.assertIn("https://example.com/flying.png", snap["queue"])
            self.assertIn("https://example.com/flying.png", snap["in_flight"])
            dl2 = bot.AssetDownloader(Path(td), _cfg(td), "example.com",
                                      lambda u, m: None)
            dl2.restore(snap)
            self.assertIn("https://example.com/flying.png", list(dl2.queue))

    def test_mapping_commit_after_write_rollback(self):
        with TemporaryDirectory() as td:
            (Path(td) / "a.png").mkdir()  # replace onto a dir fails
            def fetcher(url, max_bytes):
                return bot.FetchResult(url, "image/png", "utf-8", b"png")
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl._run_one("https://example.com/a.png", "example.com")
            self.assertEqual(dl.mapping, {})
            self.assertEqual(dl.used_paths, {})
            self.assertEqual(dl.total_bytes, 0)
            self.assertTrue(dl.failures)

    def test_collision_suffix_loop(self):
        with TemporaryDirectory() as td:
            url = "https://example.com/a.png"
            suffix = hashlib.sha1(url.encode()).hexdigest()[:8]
            def fetcher(u, max_bytes):
                return bot.FetchResult(u, "image/png", "utf-8", b"png")
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.used_paths = {"a.png": "other1", f"a-{suffix}.png": "other2"}
            self.assertEqual(dl._download_one(url), "success")
            self.assertEqual(dl.mapping[url], f"a-{suffix}-2.png")
            self.assertTrue((Path(td) / f"a-{suffix}-2.png").exists())


class Test5Spool(unittest.TestCase):
    def test_single_page_spool_not_in_output_zip_preview(self):
        with TemporaryDirectory() as td:
            def fetcher(url, max_bytes):
                if url.endswith(".png"):
                    return bot.FetchResult(url, "image/png", "utf-8", b"png")
                return bot.FetchResult(
                    url, "text/html", "utf-8",
                    b'<html><body><img src="/a.png"></body></html>')
            dest = Path(td) / "site"
            cfg = _cfg(td)
            bot.mirror_site("https://example.com/", dest, cfg, fetcher=fetcher)
            self.assertFalse((dest / "_pages_tmp").exists())
            zip_path = bot.make_zip(dest, Path(td) / "out.zip")
            with zipfile.ZipFile(zip_path) as zf:
                self.assertFalse(any("_pages_tmp" in n for n in zf.namelist()))
            token, _ = bot.create_preview(dest, cfg)
            self.assertFalse((cfg.preview_dir / token / "_pages_tmp").exists())


class _FakeHeaders(dict):
    def get_content_charset(self):
        return "utf-8"


class _FakeResponse:
    def __init__(self, status, headers, body=b""):
        self.status = status
        self.headers = _FakeHeaders(headers)
        self._body = body
        self.will_close = False
        self.reason = "OK"
    def read(self, n=-1):
        if n < 0:
            data, self._body = self._body, b""
            return data
        data, self._body = self._body[:n], self._body[n:]
        return data
    def read1(self, n=-1):
        return self.read(n)


class Test6CredentialLeak(ProxyBase):
    def test_fetch_redirect_strips_credentials_cross_host(self):
        calls = []
        responses = [
            _FakeResponse(302, {"Location": "https://other.example/x.png",
                                "Content-Length": "0"}),
            _FakeResponse(200, {"Content-Type": "image/png"}, b"png"),
        ]
        def pooled(url, method, headers, context, timeout=None, retries=3):
            calls.append(dict(headers))
            return ("k", responses.pop(0))
        with patch.object(bot, "_pooled_request", pooled), \
                patch.object(bot, "validate_public_url", lambda u: None):
            result = bot._fetch_with_context(
                "https://example.com/a.png", 0, None,
                cookie_header="session=secret", auth_header="Bearer secret")
        self.assertEqual(result.data, b"png")
        self.assertEqual(calls[0].get("Cookie"), "session=secret")
        self.assertNotIn("Cookie", calls[1])
        self.assertNotIn("Authorization", calls[1])

    def test_head_redirect_strips_credentials_cross_host(self):
        calls = []
        responses = [
            _FakeResponse(302, {"Location": "https://other.example/x.png"}),
            _FakeResponse(200, {"Content-Length": "123"}),
        ]
        def pooled(url, method, headers, context, timeout=None, retries=3):
            calls.append(dict(headers))
            return ("k", responses.pop(0))
        with patch.object(bot, "_pooled_request", pooled), \
                patch.object(bot, "validate_public_url", lambda u: None):
            size = bot.head_content_length(
                "https://example.com/a.png", cookie_header="session=secret",
                auth_header="Bearer secret")
        self.assertEqual(size, 123)
        self.assertNotIn("Cookie", calls[1])
        self.assertNotIn("Authorization", calls[1])

    def test_curl_redirect_strips_credentials_cross_host(self):
        cfgs = []
        state = {"n": 0}
        def runner(args, capture_output=True, timeout=0):
            state["n"] += 1
            header_path = Path(args[args.index("-D") + 1])
            body_path = Path(args[args.index("-o") + 1])
            cfg_text = ""
            if "-K" in args:
                cfg_text = Path(args[args.index("-K") + 1]).read_text()
            cfgs.append(cfg_text)
            if state["n"] == 1:
                header_path.write_text(
                    "HTTP/1.1 302 Found\r\nLocation: https://other.example/x.png\r\n\r\n")
                body_path.write_bytes(b"")
            else:
                header_path.write_text(
                    "HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n")
                body_path.write_bytes(b"png")
            class Proc:
                returncode = 0
                stderr = b""
            return Proc()
        with patch.object(bot, "validate_public_url", lambda u: None), \
                patch.object(bot.shutil, "which", return_value="/usr/bin/curl"):
            result = bot._fetch_with_curl(
                "https://example.com/a.png", 0, runner=runner,
                cookie_header="session=secret", auth_header="Bearer secret")
        self.assertEqual(result.data, b"png")
        self.assertIn("session=secret", cfgs[0])
        self.assertNotIn("secret", cfgs[1])

    def test_login_bypasses_auto_proxy_manual_only(self):
        _activate_two()
        seen = []
        def inner(method, url, data, jar, referer="", extra_headers=None):
            seen.append(bot.get_proxy())
            return 200, "", [], "text/html", b"<html></html>"
        with patch.object(bot, "_login_request_inner", inner), \
                patch.object(bot, "validate_public_url", lambda u: None):
            bot._login_request("GET", "https://example.com/login", None,
                               bot._SimpleCookieJar())
        self.assertEqual(seen, [None])
        bot.set_proxy_url("socks5://127.0.0.1:1080")
        with patch.object(bot, "_login_request_inner", inner):
            bot._login_request("GET", "https://example.com/login", None,
                               bot._SimpleCookieJar())
        self.assertIsNotNone(seen[-1])
        self.assertEqual(seen[-1].host, "127.0.0.1")

    def _session_with_form(self, action, method):
        session = bot.LoginSession(domain="example.com",
                                   jar=bot._SimpleCookieJar(),
                                   page_url="https://example.com/login")
        session.form = {
            "action_url": action, "method": method,
            "fields": [
                {"name": "user", "type": "text", "value": "", "id": "",
                 "autocomplete": "", "placeholder": "", "checked": False},
                {"name": "pass", "type": "password", "value": "", "id": "",
                 "autocomplete": "", "placeholder": "", "checked": False},
            ]}
        return session

    def test_login_form_cross_host_rejected(self):
        session = self._session_with_form("https://evil.example/steal", "post")
        result = bot.submit_password(session, "u", "p")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "unsafe_form")
        self.assertIn("دامنه", result.message)

    def test_login_form_get_password_rejected(self):
        session = self._session_with_form("https://example.com/login", "get")
        result = bot.submit_password(session, "u", "p")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_kind, "unsafe_form")
        self.assertIn("GET", result.message)

    def test_cookies_clear_parent_and_exact(self):
        cookies = {"login.example.com": "a=1", "example.com": "a=1",
                   "other.com": "b=2"}
        out = bot.clear_login_cookies(cookies, "login.example.com")
        self.assertEqual(out, {"other.com": "b=2"})

    def test_store_login_cookie_public_suffix(self):
        self.assertEqual(bot.store_login_cookie({}, "github.io", "s=1"), {})
        self.assertEqual(
            bot.store_login_cookie({}, "user.github.io", "s=1"),
            {"user.github.io": "s=1"})
        self.assertEqual(
            bot.store_login_cookie({}, "login.user.github.io", "s=1"),
            {"login.user.github.io": "s=1", "user.github.io": "s=1"})
        self.assertEqual(
            bot.store_login_cookie({}, "x.blogspot.com", "s=1"),
            {"x.blogspot.com": "s=1"})

    def test_head_fetcher_bearer_prefix(self):
        captured = {}
        def fake_head(url, cookie_header="", auth_header=""):
            captured["auth"] = auth_header
            captured["cookie"] = cookie_header
            return 10
        with patch.object(bot, "head_content_length", fake_head):
            head = bot.make_cookie_head_fetcher(
                {"example.com": "__bearer__:tok123"})
            self.assertEqual(head("https://example.com/a.png"), 10)
        self.assertEqual(captured["auth"], "Bearer tok123")


class Test7SsrfCandidates(unittest.TestCase):
    def test_ip_is_public_cgnat_and_private(self):
        for ip in ("100.64.1.1", "10.0.0.1", "127.0.0.1", "169.254.1.1",
                   "192.168.1.1", "172.16.0.1", "::1", "fe80::1"):
            self.assertFalse(bot._ip_is_public(ip), ip)
        self.assertTrue(bot._ip_is_public("8.8.8.8"))

    def test_proxy_candidates_reject_non_public(self):
        text = ("10.0.0.1:1080\n127.0.0.1:1080\n100.64.1.1:1080\n"
                "169.254.1.1:1080\nlocalhost:1080\n8.8.8.8:1080\n")
        out = bot._parse_proxy_candidates(text)
        self.assertEqual([(c.host, c.port) for c in out], [("8.8.8.8", 1080)])


class Test8WordpressPhp(unittest.TestCase):
    def test_php_single_quote_escape(self):
        self.assertEqual(bot._php_single_quote("a'b\\c"), "a\\'b\\\\c")

    def test_body_class_and_asset_path_escaped(self):
        with TemporaryDirectory() as td:
            site = Path(td) / "site"
            site.mkdir()
            (site / "index.html").write_text(
                "<html><head>"
                '<link rel="stylesheet" href="x.css">'
                "</head><body class=\"a');evil();//\">hi</body></html>",
                encoding="utf-8")
            (site / "x.css").write_text("body{}", encoding="utf-8")
            out = bot.export_wordpress_theme(site, Path(td) / "theme")
            header = (out / "header.php").read_text(encoding="utf-8")
            self.assertIn("body_class('a\\');evil();//')", header)
            self.assertNotIn("body_class('a');", header)


class Test9ApiSuccess(unittest.TestCase):
    def test_success_false_is_failure_despite_cookie_change(self):
        session = bot.LoginSession(domain="example.com",
                                   jar=bot._SimpleCookieJar())
        session.before = {}
        session.jar.cookies = {"session": "new"}
        self.assertIsNone(bot._api_success(session, 200, {"success": False}))
        self.assertIsNone(bot._api_success(session, 200, {"ok": False}))
        ok = bot._api_success(session, 200, {"success": True})
        self.assertIsNotNone(ok)
        self.assertTrue(ok.ok)


class Test10Preflight(unittest.TestCase):
    def test_lower_bound_blocks_despite_unknowns(self):
        MB = 1024 * 1024
        with TemporaryDirectory() as td, \
                patch.object(bot, "disk_free_bytes", return_value=1 * MB):
            with self.assertRaises(bot.PreflightError) as ctx:
                bot.run_preflight(
                    Path(td), bot.Config(disk_reserve_bytes=0), pages=1,
                    page_bytes=1000,
                    queued_urls=["https://example.com/big.png",
                                 "https://example.com/unknown.png"],
                    head_fetcher=lambda u: 50 * MB if "big" in u else None)
        self.assertFalse(ctx.exception.report["fits"])
        self.assertEqual(ctx.exception.report["unknown_files"], 1)

    def test_unknowns_alone_do_not_block(self):
        MB = 1024 * 1024
        with TemporaryDirectory() as td, \
                patch.object(bot, "disk_free_bytes", return_value=100 * MB):
            report = bot.run_preflight(
                Path(td), bot.Config(disk_reserve_bytes=0), pages=1,
                page_bytes=1000,
                queued_urls=["https://example.com/unknown.png"],
                head_fetcher=lambda u: None)
        self.assertTrue(report["fits"])


class Test11LimiterRetryAfter(unittest.TestCase):
    def test_failure_resets_streak(self):
        lim = bot.AdaptiveLimiter(cap=32, start=12)
        for _ in range(11):
            lim.try_acquire("h")
            lim.release("h", "success")
        lim.try_acquire("h")
        lim.release("h", "failure")
        # Streak was reset: one more success must not bump the limit.
        lim.try_acquire("h")
        lim.release("h", "success")
        self.assertEqual(lim.limit_for("h"), 12)

    def test_retry_after_respected_when_idle(self):
        with TemporaryDirectory() as td:
            calls = {"n": 0}
            def fetcher(url, max_bytes):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise bot.MirrorError("سایت پاسخ 429 داد.", status=429,
                                          retry_after=0.6)
                return bot.FetchResult(url, "image/png", "utf-8", b"x")
            dl = bot.AssetDownloader(Path(td), _cfg(td), "example.com", fetcher)
            dl.enqueue(["https://example.com/a.png"])
            started = time.time()
            dl.process()
            self.assertGreaterEqual(time.time() - started, 0.55)
            self.assertEqual(calls["n"], 2)
            self.assertEqual(len(dl.mapping), 1)


class Test12SaveJobState(unittest.TestCase):
    def test_concurrent_writes_no_tmp_leftovers(self):
        with TemporaryDirectory() as td:
            job = Path(td)
            def write(n):
                for i in range(20):
                    bot.save_job_state(job, {"status": "incomplete",
                                             "n": n, "i": i})
            threads = [threading.Thread(target=write, args=(n,))
                       for n in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(10)
            state = bot.load_job_state(job)
            self.assertIsNotNone(state)
            self.assertIn(state["n"], range(4))
            leftovers = [p.name for p in job.iterdir()
                         if p.name != "state.json"]
            self.assertEqual(leftovers, [])
            json.loads((job / "state.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
