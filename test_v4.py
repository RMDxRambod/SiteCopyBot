#!/usr/bin/env python3
"""Offline tests for SiteCopyBot v4 upgrades (no network/Telegram/host)."""

import socket
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import bot


def fake_dns(host, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


def html_result(url, body):
    if isinstance(body, str):
        body = body.encode()
    return bot.FetchResult(url, "text/html", "utf-8", body)


def make_bot(tmp, admin_ids={7}):
    config = bot.Config(token="test", admin_user_ids=admin_ids,
                        preview_dir=Path(tmp) / "previews",
                        preview_base_url="https://example.com/previews", disk_reserve_bytes=0)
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


class AdminOnlyTests(unittest.TestCase):
    def test_non_admin_blocked_everywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            for text in ("/start", "/copy https://example.com", "/history",
                         "/cookies", "/watch https://example.com", "/help"):
                telegram.handle_update({"message": {
                    "chat": {"id": 9}, "from": {"id": 9}, "text": text}})
                self.assertIn("فقط برای ادمین", sent[-1][1], text)
            telegram.handle_update({"callback_query": {
                "id": "1", "from": {"id": 9}, "message": {"chat": {"id": 9}},
                "data": "menu:copy"}})
            self.assertIn("فقط برای ادمین", sent[-1][1])
            self.assertNotIn(9, telegram._waiting)
            telegram.handle_update({"message": {
                "chat": {"id": 9}, "from": {"id": 9},
                "document": {"file_id": "x", "file_name": "a.zip", "file_size": 10}}})
            self.assertIn("فقط برای ادمین", sent[-1][1])

    def test_myid_open_and_no_admin_means_nobody(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp, admin_ids=set())
            telegram.handle_update({"message": {
                "chat": {"id": 7}, "from": {"id": 7}, "text": "/myid"}})
            self.assertIn("7", sent[-1][1])
            telegram.handle_update({"message": {
                "chat": {"id": 7}, "from": {"id": 7}, "text": "/start"}})
            self.assertIn("فقط برای ادمین", sent[-1][1])

    def test_legacy_allowed_ids_become_admin(self):
        config = bot.Config(allowed_user_ids={5})
        self.assertEqual(config.admin_user_ids, {5})


class CookieTests(unittest.TestCase):
    def test_parse_and_match(self):
        self.assertEqual(
            bot.parse_cookie_header("Cookie: session=abc; user=1; bad"),
            "session=abc; user=1")
        cookies = {"example.com": "session=abc"}
        self.assertEqual(
            bot.cookie_header_for("https://panel.example.com/x", cookies),
            "session=abc")
        self.assertEqual(
            bot.cookie_header_for("https://other.com/x", cookies), "")
        self.assertEqual(
            bot.cookie_header_for("https://notexample.com/x", cookies), "")

    def test_cookie_flow_never_echoes_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            with patch.object(bot.socket, "getaddrinfo", fake_dns):
                telegram.handle_update({"message": {
                    "chat": {"id": 7}, "from": {"id": 7},
                    "text": "/cookies example.com"}})
            telegram.handle_update({"message": {
                "chat": {"id": 7}, "from": {"id": 7},
                "text": "session=SECRETVALUE; user=1"}})
            self.assertNotIn("SECRETVALUE", sent[-1][1])
            self.assertEqual(
                bot.load_cookies(telegram.cookie_store, 7),
                {"example.com": "session=SECRETVALUE; user=1"})
            telegram.handle_update({"message": {
                "chat": {"id": 7}, "from": {"id": 7}, "text": "/cookies"}})
            self.assertIn("example.com", sent[-1][1])
            self.assertNotIn("SECRETVALUE", sent[-1][1])
            telegram.handle_update({"message": {
                "chat": {"id": 7}, "from": {"id": 7},
                "text": "/cookies clear example.com"}})
            self.assertEqual(bot.load_cookies(telegram.cookie_store, 7), {})

    def test_cookie_fetcher_only_for_matching_domain(self):
        seen = {}

        def fake_fetch(url, max_bytes, cookie_header=""):
            seen[url] = cookie_header
            return html_result(url, "<html></html>")

        with patch.object(bot, "fetch_url", fake_fetch):
            fetch = bot.make_cookie_fetcher({"example.com": "s=1"})
            fetch("https://example.com/a", 100)
            fetch("https://cdn.other.com/a.js", 100)
        self.assertEqual(seen["https://example.com/a"], "s=1")
        self.assertEqual(seen["https://cdn.other.com/a.js"], "")


class CrawlControlTests(unittest.TestCase):
    def test_parse_args(self):
        url, pages, options = bot.parse_copy_args(
            "https://example.com 50 depth=2 exclude=/blog/*,/tag/* no-strip")
        self.assertEqual(url, "https://example.com")
        self.assertEqual(pages, 50)
        self.assertEqual(options.max_depth, 2)
        self.assertEqual(options.exclude_patterns, ["/blog/*", "/tag/*"])
        self.assertFalse(options.strip_junk)
        self.assertTrue(options.optimize_images)

    def test_strip_junk(self):
        html = ('<html><body><p>سلام</p>'
                '<script src="https://www.googletagmanager.com/gtag/js"></script>'
                '<script>console.log(1)</script>'
                '<div id="crisp-chatbox">chat</div></body></html>')
        cleaned, removed = bot.strip_junk_html(html)
        self.assertGreaterEqual(removed, 2)
        self.assertNotIn("googletagmanager", cleaned)
        self.assertIn("console.log", cleaned)
        self.assertIn("سلام", cleaned)

    def test_depth_and_exclude_in_multi(self):
        pages = {
            "https://example.com/": html_result(
                "https://example.com/",
                '<html><body><a href="/a">a</a><a href="/blog/x">b</a></body></html>'),
            "https://example.com/a": html_result(
                "https://example.com/a",
                '<html><body><a href="/a/deep">deep</a></body></html>'),
            "https://example.com/a/deep": html_result(
                "https://example.com/a/deep", "<html><body>deep</body></html>"),
            "https://example.com/blog/x": html_result(
                "https://example.com/blog/x", "<html><body>blog</body></html>"),
            "https://example.com/sitemap.xml": bot.FetchResult(
                "https://example.com/sitemap.xml", "application/xml", "utf-8",
                b"<urlset></urlset>"),
        }
        calls = []

        def fetch(url, max_bytes):
            calls.append(url)
            if url not in pages:
                raise bot.MirrorError("404")
            return pages[url]

        with tempfile.TemporaryDirectory() as tmp:
            options = bot.CopyOptions(max_depth=1, exclude_patterns=["/blog/*"])
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site",
                bot.Config(disk_reserve_bytes=0), fetcher=fetch, options=options)
            self.assertEqual(result.pages, 2)  # home + /a only
            self.assertNotIn("https://example.com/a/deep", calls)
            self.assertNotIn("https://example.com/blog/x", calls)


class CleanerTests(unittest.TestCase):
    def test_dedupe_and_unused_and_seo_files(self):
        png = b"\x89PNG" + b"x" * 100
        pages = {
            "https://example.com/": html_result(
                "https://example.com/",
                '<html lang="fa"><head><title>عنوان تست صفحه</title></head>'
                '<body><h1>سلام</h1><img src="/a.png"><img src="/b.png" alt="ب">'
                '<script src="https://connect.facebook.net/pixel.js"></script>'
                "</body></html>"),
            "https://example.com/a.png": bot.FetchResult(
                "https://example.com/a.png", "image/png", "utf-8", png),
            "https://example.com/b.png": bot.FetchResult(
                "https://example.com/b.png", "image/png", "utf-8", png),
        }

        def fetch(url, max_bytes):
            if url not in pages:
                raise bot.MirrorError("404")
            return pages[url]

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "site"
            result = bot.mirror_site(
                "https://example.com/", dest, bot.Config(disk_reserve_bytes=0), fetcher=fetch)
            self.assertEqual(result.stats["deduped"], 1)
            self.assertGreaterEqual(result.stats["junk_removed"], 1)
            self.assertTrue((dest / "_seo-report.txt").exists())
            self.assertEqual(result.seo["images_no_alt"], 1)
            self.assertEqual(result.seo["h1_count"], 1)
            index = (dest / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("facebook", index)

    def test_optimize_images_with_pillow(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            img = Image.new("RGB", (3000, 2000), (200, 30, 30))
            img.save(dest / "big.jpg", quality=98)
            before = (dest / "big.jpg").stat().st_size
            stats = bot.optimize_images(dest)
            self.assertTrue(stats["pillow"])
            self.assertEqual(stats["optimized"], 1)
            self.assertLess((dest / "big.jpg").stat().st_size, before)
            with Image.open(dest / "big.jpg") as out:
                self.assertLessEqual(max(out.size), 1920)

    def test_cleanup_unused(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "index.html").write_text('<img src="used.png">', encoding="utf-8")
            (dest / "used.png").write_bytes(b"x" * 10)
            (dest / "orphan.png").write_bytes(b"y" * 10)
            stats = bot.cleanup_unused_assets(dest)
            self.assertEqual(stats["removed"], 1)
            self.assertTrue((dest / "used.png").exists())
            self.assertFalse((dest / "orphan.png").exists())


class ExportTests(unittest.TestCase):
    def make_site(self, tmp):
        site = Path(tmp) / "site"
        site.mkdir()
        (site / "index.html").write_text(
            '<html><head><title>T</title><link href="style.css"></head>'
            '<body><h1>سلام</h1><img src="logo.png"></body></html>',
            encoding="utf-8")
        (site / "style.css").write_text("body{}", encoding="utf-8")
        (site / "logo.png").write_bytes(b"png")
        return site

    def test_wordpress_theme_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = bot.export_wordpress_theme(self.make_site(tmp), Path(tmp) / "theme")
            for name in ("style.css", "index.php", "header.php", "footer.php",
                         "functions.php", "README-fa.txt"):
                self.assertTrue((out / name).exists(), name)
            self.assertIn("Theme Name:", (out / "style.css").read_text(encoding="utf-8"))
            self.assertTrue((out / "assets/site/logo.png").exists())
            self.assertIn("assets/site/style.css",
                          (out / "functions.php").read_text(encoding="utf-8"))

    def test_react_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = bot.export_react_project(self.make_site(tmp), Path(tmp) / "react")
            for name in ("package.json", "vite.config.js", "index.html",
                         "src/main.jsx", "src/App.jsx", "public/site/index.html"):
                self.assertTrue((out / name).exists(), name)
            self.assertIn("vite", (out / "package.json").read_text(encoding="utf-8"))


class DownloadTests(unittest.TestCase):
    def test_large_zip_gets_expiring_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            big = Path(tmp) / "big.zip"
            big.write_bytes(b"x" * 2048)
            with patch.object(bot, "TELEGRAM_DIRECT_LIMIT", 1024):
                telegram._deliver_zip(7, big, "تموم شد")
            self.assertIn("لینک دانلود موقت", sent[-1][1])
            self.assertIn("https://example.com/previews/dl-", sent[-1][1])
            token_dirs = list((Path(tmp) / "previews").glob("dl-*"))
            self.assertEqual(len(token_dirs), 1)
            self.assertTrue((token_dirs[0] / "big.zip").exists())

    def test_small_zip_sent_directly(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            small = Path(tmp) / "small.zip"
            with zipfile.ZipFile(small, "w") as archive:
                archive.writestr("a.txt", "hi")
            docs = []
            telegram.send_document = lambda chat, path, caption: docs.append(path)
            telegram._deliver_zip(7, small, "تموم شد")
            self.assertEqual(docs, [small])


class MonitorTests(unittest.TestCase):
    def test_fingerprint_ignores_scripts(self):
        a = bot.page_fingerprint("<html><body><p>سلام</p><script>x=1</script></body></html>")
        b = bot.page_fingerprint("<html><body><p>سلام</p><script>y=2</script></body></html>")
        c = bot.page_fingerprint("<html><body><p>خداحافظ</p></body></html>")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_watch_change_notifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            entry = {"id": "w1", "user_id": 7, "chat_id": 7,
                     "url": "https://example.com/", "recopy": False,
                     "fingerprint": "", "next_check": 0}
            bot.watch_add(telegram.watch_store, entry)
            bodies = ["<html><body>نسخه یک</body></html>",
                      "<html><body>نسخه دو</body></html>"]

            def fake_fetch(url, max_bytes, cookie_header=""):
                return html_result(url, bodies.pop(0))

            with patch.object(bot, "fetch_url", fake_fetch):
                first = telegram.run_watch_checks(now=1000)
                self.assertEqual(first[0]["changed"], False)
                # force due again
                data = telegram.watch_store.load()
                data[0]["next_check"] = 0
                telegram.watch_store.save(data)
                second = telegram.run_watch_checks(now=2000)
                self.assertEqual(second[0]["changed"], True)
            self.assertTrue(any("عوض شده" in text for _, text, _ in sent))

    def test_watch_command_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            with patch.object(bot.socket, "getaddrinfo", fake_dns):
                telegram.handle_update({"message": {
                    "chat": {"id": 7}, "from": {"id": 7},
                    "text": "/watch https://example.com recopy"}})
            watches = telegram.watch_store.load()
            self.assertEqual(len(watches), 1)
            self.assertTrue(watches[0]["recopy"])
            telegram.handle_update({"callback_query": {
                "id": "1", "from": {"id": 7}, "message": {"chat": {"id": 7}},
                "data": f"watch_cancel:{watches[0]['id']}"}})
            self.assertEqual(telegram.watch_store.load(), [])


class SeoTests(unittest.TestCase):
    def test_seo_issues(self):
        seo = bot.analyze_seo(
            "<html><body><img src='a.png'></body></html>",
            "https://example.com/", 5, 1000, 10)
        self.assertTrue(any("عنوان" in issue for issue in seo["issues"]))
        self.assertTrue(any("alt" in issue for issue in seo["issues"]))
        report = bot.format_seo_report(seo)
        self.assertIn("گزارش سئو", report)


if __name__ == "__main__":
    unittest.main()
