#!/usr/bin/env python3
"""Offline tests for SiteCopyBot v3 (no network, no Telegram, no host)."""

import json
import socket
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import bot


def fake_dns(host, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


def make_fetcher(pages, calls=None):
    def fake_fetch(url, max_bytes):
        if calls is not None:
            calls.append(url)
        if url not in pages:
            raise bot.MirrorError("404")
        return pages[url]
    return fake_fetch


def html_result(url, body):
    if isinstance(body, str):
        body = body.encode()
    return bot.FetchResult(url, "text/html", "utf-8", body)


class ValidateUrlTests(unittest.TestCase):
    def test_rejects_local_and_private(self):
        for url in (
            "http://localhost/admin", "http://127.0.0.1/", "http://192.168.1.1/",
            "http://10.0.0.5/", "file:///etc/passwd",
            "https://user:pass@example.com/", "https://example.com:8080/",
        ):
            with self.assertRaises(bot.MirrorError, msg=url):
                bot.validate_public_url(url)

    def test_accepts_public(self):
        with patch.object(bot.socket, "getaddrinfo", fake_dns):
            self.assertEqual(
                bot.validate_public_url("https://example.com/page").hostname,
                "example.com",
            )


class LocalPathTests(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(
            bot.local_path_for_url("https://example.com/css/style.css", "example.com", "text/css"),
            "css/style.css",
        )
        self.assertEqual(
            bot.local_path_for_url("https://cdn.other.com/lib.js", "example.com", "text/javascript"),
            "assets/external/cdn.other.com/lib.js",
        )
        path = bot.local_path_for_url("https://example.com/a.php?v=2", "example.com", "text/css")
        self.assertTrue(path.startswith("a-") and path.endswith(".txt"), path)
        self.assertNotIn(
            "..", bot.local_path_for_url("https://example.com/../../etc/passwd", "example.com", "")
        )


class DiscoveryTests(unittest.TestCase):
    def test_scan_js_assets(self):
        js = """
        const a = "static/js/chunk-123.js";
        const b = '/images/hero.webp';
        const c = "./local-font.woff2";
        const d = "https://cdn.other.com/lib.css";
        const junk1 = "file.png";
        const junk2 = `images/${name}.png`;
        const junk3 = "data:image/png;base64,AAAA";
        const junk4 = "not an asset.txt";
        const e = "media/intro.mp4?v=3";
        """
        found = bot.scan_js_assets(js, "https://example.com/js/app.js")
        self.assertIn("https://example.com/static/js/chunk-123.js", found)
        self.assertIn("https://example.com/images/hero.webp", found)
        self.assertIn("https://example.com/js/local-font.woff2", found)
        self.assertIn("https://cdn.other.com/lib.css", found)
        self.assertIn("https://example.com/media/intro.mp4?v=3", found)
        self.assertEqual(len(found), 5, found)

    def test_manifest_icons(self):
        text = json.dumps({"icons": [{"src": "/icon-192.png"}, {"src": "icon-512.png"}]})
        self.assertEqual(
            bot.collect_manifest_icons(text, "https://example.com/manifest.webmanifest"),
            ["https://example.com/icon-192.png", "https://example.com/icon-512.png"],
        )
        self.assertEqual(bot.collect_manifest_icons("not json", "https://example.com/"), [])

    def test_html_og_and_jsonld(self):
        html = (
            '<html><head><meta property="og:image" content="/og.png">'
            '<script type="application/ld+json">'
            '{"@type":"Organization","logo":"https://example.com/logo.svg"}</script>'
            "</head><body></body></html>"
        )
        found = bot.collect_html_assets(html, "https://example.com/")
        self.assertIn("https://example.com/og.png", found)
        self.assertIn("https://example.com/logo.svg", found)

    def test_page_links_and_paths(self):
        html = (
            '<a href="/about/">About</a><a href="https://other.com/x">ext</a>'
            '<a href="/files/doc.pdf">pdf</a><a href="/wp-admin/">admin</a>'
            '<a href="/blog/post-1?utm_source=x#top">post</a><a href="mailto:a@b.c">m</a>'
        )
        links = bot.collect_page_links(html, "https://example.com/", "example.com")
        self.assertEqual(
            links,
            ["https://example.com/about/", "https://example.com/blog/post-1"],
        )
        self.assertEqual(bot.page_local_path("https://example.com/"), "index.html")
        self.assertEqual(bot.page_local_path("https://example.com/about/"), "about/index.html")
        self.assertEqual(bot.page_local_path("https://example.com/page.html"), "page.html")
        self.assertTrue(
            bot.page_local_path("https://example.com/search?q=hi").startswith("search-")
        )
        self.assertEqual(
            bot.normalize_page_url("https://example.com/about/index.html"),
            "https://example.com/about/",
        )

    def test_parse_sitemap(self):
        xml = """<?xml version="1.0"?>
        <sitemapindex>
          <sitemap><loc>https://example.com/sitemap-pages.xml</loc></sitemap>
          <url><loc>https://example.com/contact/</loc></url>
          <url><loc>https://other.com/x/</loc></url>
        </sitemapindex>"""
        pages, children = bot.parse_sitemap(xml, "example.com")
        self.assertEqual(pages, ["https://example.com/contact/"])
        self.assertEqual(children, ["https://example.com/sitemap-pages.xml"])

    def test_spa_shell_detection(self):
        shell = ('<html><head><script src="/static/js/main.js"></script></head>'
                 '<body><div id="root"></div></body></html>')
        real = ('<html><body><div id="root"><h1>Title</h1><p>' + "word " * 100 +
                "</p></div></body></html>")
        self.assertTrue(bot.looks_like_spa_shell(shell))
        self.assertFalse(bot.looks_like_spa_shell(real))


class RewriteTests(unittest.TestCase):
    def test_nested_page_rewrite(self):
        html = (
            '<html><head><link rel="stylesheet" href="/css/style.css"></head>'
            '<body><a href="/about/">About</a><a href="/">Home</a>'
            '<img src="/img/logo.png"></body></html>'
        )
        mapping = {
            "https://example.com/css/style.css": "css/style.css",
            "https://example.com/img/logo.png": "img/logo.png",
        }
        pages = {
            "https://example.com/": "index.html",
            "https://example.com/about/": "about/index.html",
            "https://example.com/blog/post/": "blog/post/index.html",
        }
        out = bot.rewrite_html(
            html, "https://example.com/blog/post/", mapping,
            from_dir="blog/post", page_mapping=pages,
        )
        self.assertIn('href="../../css/style.css"', out)
        self.assertIn('src="../../img/logo.png"', out)
        self.assertIn('href="../../about/index.html"', out)
        self.assertIn('href="../../index.html"', out)

    def test_single_page_anchor_untouched(self):
        html = '<html><body><a href="/about">About</a></body></html>'
        out = bot.rewrite_html(html, "https://example.com/", {})
        self.assertIn('href="/about"', out)


class MirrorTests(unittest.TestCase):
    def test_single_page_with_js_and_manifest_assets(self):
        pages = {
            "https://example.com/": html_result(
                "https://example.com/",
                '<html><head><link rel="manifest" href="/manifest.webmanifest">'
                '<script src="/js/app.js"></script></head><body>Hi</body></html>',
            ),
            "https://example.com/js/app.js": bot.FetchResult(
                "https://example.com/js/app.js", "text/javascript", "utf-8",
                b'const img = "images/hero.png";',
            ),
            "https://example.com/images/hero.png": bot.FetchResult(
                "https://example.com/images/hero.png", "image/png", "utf-8", b"PNG",
            ),
            "https://example.com/manifest.webmanifest": bot.FetchResult(
                "https://example.com/manifest.webmanifest",
                "application/manifest+json", "utf-8",
                json.dumps({"icons": [{"src": "/icon.png"}]}).encode(),
            ),
            "https://example.com/icon.png": bot.FetchResult(
                "https://example.com/icon.png", "image/png", "utf-8", b"ICO",
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "site"
            result = bot.mirror_site(
                "https://example.com/", dest, bot.Config(disk_reserve_bytes=0),
                fetcher=make_fetcher(pages),
            )
            self.assertEqual(result.failures, [])
            self.assertTrue((dest / "images" / "hero.png").exists())
            self.assertTrue((dest / "icon.png").exists())
            self.assertEqual(result.pages, 1)

    def test_multi_page_whole_site(self):
        css = bot.FetchResult(
            "https://example.com/css/style.css", "text/css", "utf-8", b"body{}"
        )
        pages = {
            "https://example.com/": html_result(
                "https://example.com/",
                '<html><head><link rel="stylesheet" href="/css/style.css"></head>'
                '<body><a href="/about/">About</a><a href="/blog/post/">Post</a></body></html>',
            ),
            "https://example.com/about/": html_result(
                "https://example.com/about/",
                '<html><head><link rel="stylesheet" href="/css/style.css"></head>'
                '<body><a href="/">Home</a></body></html>',
            ),
            "https://example.com/blog/post/": html_result(
                "https://example.com/blog/post/",
                '<html><head><link rel="stylesheet" href="/css/style.css"></head>'
                '<body><img src="/img/logo.png"></body></html>',
            ),
            "https://example.com/contact/": html_result(
                "https://example.com/contact/", "<html><body>Contact</body></html>"
            ),
            "https://example.com/sitemap.xml": bot.FetchResult(
                "https://example.com/sitemap.xml", "application/xml", "utf-8",
                b"<urlset><url><loc>https://example.com/contact/</loc></url></urlset>",
            ),
            "https://example.com/css/style.css": css,
            "https://example.com/img/logo.png": bot.FetchResult(
                "https://example.com/img/logo.png", "image/png", "utf-8", b"PNG"
            ),
        }
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "site"
            result = bot.mirror_site_multi(
                "https://example.com/", dest, bot.Config(disk_reserve_bytes=0), max_pages=30,
                fetcher=make_fetcher(pages, calls),
            )
            self.assertEqual(result.pages, 4)  # home, about, post, contact (sitemap)
            self.assertEqual(calls.count("https://example.com/css/style.css"), 1)
            self.assertTrue((dest / "about" / "index.html").exists())
            self.assertTrue((dest / "blog" / "post" / "index.html").exists())
            self.assertTrue((dest / "contact" / "index.html").exists())
            home = (dest / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="about/index.html"', home)
            self.assertIn('href="blog/post/index.html"', home)
            post = (dest / "blog" / "post" / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="../../css/style.css"', post)
            self.assertIn('src="../../img/logo.png"', post)

    def test_multi_page_cap(self):
        pages = {
            "https://example.com/": html_result(
                "https://example.com/",
                '<html><body><a href="/a/">a</a><a href="/b/">b</a></body></html>',
            ),
            "https://example.com/a/": html_result(
                "https://example.com/a/", "<html><body>a</body></html>"
            ),
            "https://example.com/b/": html_result(
                "https://example.com/b/", "<html><body>b</body></html>"
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            result = bot.mirror_site_multi(
                "https://example.com/", Path(tmp) / "site", bot.Config(disk_reserve_bytes=0),
                max_pages=2, fetcher=make_fetcher(pages),
            )
            self.assertEqual(result.pages, 2)
            self.assertTrue(any("سقف 2 صفحه" in f for f in result.failures))


class StateTests(unittest.TestCase):
    def test_history_and_schedules(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = bot.JsonStore(Path(tmp) / "history.json", {})
            bot.history_add(history, 7, {"id": "a", "url": "https://x.com", "time": 1})
            bot.history_add(history, 7, {"id": "b", "url": "https://y.com", "time": 2})
            items = bot.history_list(history, 7)
            self.assertEqual([i["id"] for i in items], ["b", "a"])
            self.assertFalse((Path(tmp) / "history.json.tmp").exists())

            schedules = bot.JsonStore(Path(tmp) / "schedules.json", [])
            bot.schedule_add(schedules, {
                "id": "s1", "user_id": 7, "chat_id": 7, "url": "https://x.com",
                "interval": "daily", "next_run": 100,
            })
            self.assertEqual(len(bot.schedules_due(schedules.load(), 200)), 1)
            self.assertEqual(len(bot.schedules_due(schedules.load(), 50)), 0)
            bot.schedule_mark_run(schedules, "s1", 200)
            self.assertEqual(schedules.load()[0]["next_run"], 200 + 24 * 3600)
            self.assertFalse(bot.schedule_remove(schedules, "s1", 999))
            self.assertTrue(bot.schedule_remove(schedules, "s1", 7))
            self.assertEqual(schedules.load(), [])


class BrowserServiceTests(unittest.TestCase):
    def test_screenshot_with_fake_runner(self):
        config = bot.Config(chrome_bin="chromium")
        seen = {}

        def runner(cmd, timeout=60):
            seen["cmd"] = cmd
            for arg in cmd:
                if arg.startswith("--screenshot="):
                    Path(arg.split("=", 1)[1]).write_bytes(b"PNGDATA")
            return None

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "shot.png"
            result = bot.screenshot_url(
                "https://example.com/", out, config,
                runner=runner, which=lambda name: "/usr/bin/" + name,
            )
            self.assertEqual(result, out)
            self.assertIn("--headless=new", seen["cmd"])

    def test_screenshot_no_binary(self):
        result = bot.screenshot_url(
            "https://example.com/", Path("/tmp/never.png"), bot.Config(disk_reserve_bytes=0),
            runner=lambda cmd, timeout=60: None, which=lambda name: None,
        )
        self.assertIsNone(result)

    def test_render_dom_fake_runner(self):
        config = bot.Config(chrome_bin="chromium")

        class Result:
            stdout = "<html><body>rendered</body></html>"

        with patch.object(bot.socket, "getaddrinfo", fake_dns):
            html = bot.render_dom(
                "https://example.com/", config,
                runner=lambda cmd, timeout=90: Result(),
                which=lambda name: "/usr/bin/" + name,
            )
        self.assertIn("rendered", html)

    def test_render_dom_wkhtml_unsupported(self):
        config = bot.Config(chrome_bin="wkhtmltoimage")
        html = bot.render_dom(
            "https://example.com/", config,
            runner=lambda cmd, timeout=90: None,
            which=lambda name: "/usr/bin/" + name,
        )
        self.assertIsNone(html)


class FtpTests(unittest.TestCase):
    def test_upload_tree_fake_ftp(self):
        uploaded = {}
        dirs = []

        class FakeFtp:
            def connect(self, host, port, timeout=30):
                self.host, self.port = host, port

            def login(self, user, password):
                self.user = user

            def prot_p(self):
                self.protected = True

            def mkd(self, path):
                if path in dirs:
                    raise Exception("exists")
                dirs.append(path)

            def storbinary(self, cmd, handle):
                uploaded[cmd[5:]] = handle.read()

            def quit(self):
                pass

        config = bot.Config(
            ftp_host="ftp.example.com", ftp_user="u", ftp_pass="p",
            ftp_remote_dir="public_html/site", ftp_tls=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_text("hi", encoding="utf-8")
            (root / "css").mkdir()
            (root / "css" / "style.css").write_text("body{}", encoding="utf-8")
            count, total = bot.upload_tree_ftp(root, config, ftp_factory=FakeFtp)
        self.assertEqual(count, 2)
        self.assertEqual(total, 8)
        self.assertIn("public_html/site/index.html", uploaded)
        self.assertIn("public_html/site/css/style.css", uploaded)
        self.assertIn("public_html/site/css", dirs)

    def test_upload_not_configured(self):
        with self.assertRaises(bot.MirrorError):
            bot.upload_tree_ftp(Path("/tmp"), bot.Config(disk_reserve_bytes=0))


def build_wp_zip(path: Path, extra_entries=None):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("wordpress/index.php", "<?php // wp")
        archive.writestr(
            "wordpress/wp-config-sample.php",
            "define('DB_NAME', 'database_name_here');\n"
            "define('DB_USER', 'username_here');\n"
            "define('DB_PASSWORD', 'password_here');\n"
            "define('DB_HOST', 'localhost');\n"
            "define('AUTH_KEY', 'put your unique phrase here');\n"
            "define('SECURE_AUTH_KEY', 'put your unique phrase here');\n",
        )
        archive.writestr("wordpress/wp-includes/version.php", "$wp_version = '6.8.1';")
        archive.writestr("wordpress/wp-content/themes/astra/style.css", "/* theme */")
        archive.writestr("wordpress/wp-content/plugins/akismet/akismet.php", "<?php")
        archive.writestr("wordpress/wp-content/uploads/pic.jpg", "jpg")
        archive.writestr("wordpress/database.sql", "CREATE TABLE x (id INT);")
        for name, content in (extra_entries or {}).items():
            archive.writestr(name, content)


class WordPressTests(unittest.TestCase):
    def test_analyze_and_extract(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "backup.zip"
            build_wp_zip(zip_path, {"../evil.php": "<?php evil"})
            extract = Path(tmp) / "wp"
            report = bot.analyze_and_extract_wp(zip_path, extract)
            self.assertTrue(report.is_wordpress)
            self.assertEqual(report.version, "6.8.1")
            self.assertEqual(report.themes, ["astra"])
            self.assertEqual(report.plugins, ["akismet"])
            self.assertEqual(len(report.sql_files), 1)
            self.assertFalse(report.has_wp_config)
            self.assertTrue((extract / "index.php").exists())
            self.assertTrue((extract / "wp-content" / "themes" / "astra" / "style.css").exists())
            self.assertFalse((Path(tmp) / "evil.php").exists())
            self.assertTrue(any("ناامن" in p for p in report.problems))

    def test_not_wordpress(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "x.zip"
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("readme.txt", "hello")
            report = bot.analyze_and_extract_wp(zip_path, Path(tmp) / "wp")
            self.assertFalse(report.is_wordpress)

    def test_generate_wp_config(self):
        config = bot.Config(
            wp_db_host="db.host", wp_db_name="wpdb",
            wp_db_user="wpuser", wp_db_pass="s3cret'pass",
        )
        sample = (
            "define('DB_NAME', 'database_name_here');\n"
            "define('DB_USER', 'username_here');\n"
            "define('DB_PASSWORD', 'password_here');\n"
            "define('DB_HOST', 'localhost');\n"
            "define('AUTH_KEY', 'put your unique phrase here');\n"
            "define('NONCE_KEY', 'put your unique phrase here');\n"
        )
        out = bot.generate_wp_config(sample, config)
        self.assertIn("'wpdb'", out)
        self.assertIn("'wpuser'", out)
        self.assertIn("s3cret\\'pass", out)
        self.assertIn("'db.host'", out)
        self.assertNotIn("put your unique phrase here", out)
        salts = [line for line in out.splitlines() if "KEY" in line]
        self.assertNotEqual(salts[0], salts[1])

    def test_import_sql_conditions(self):
        config = bot.Config(
            wp_db_host="h", wp_db_name="db", wp_db_user="u", wp_db_pass="p"
        )
        ok, _ = bot.import_sql_dump(Path("/tmp/x.sql"), bot.Config(disk_reserve_bytes=0))
        self.assertFalse(ok)
        ok, message = bot.import_sql_dump(
            Path("/tmp/x.sql"), config, which=lambda name: None
        )
        self.assertFalse(ok)
        self.assertIn("mysql", message)

        class Result:
            returncode = 0
            stderr = ""

        seen = {}

        def runner(cmd, sql_path, env):
            seen["cmd"] = cmd
            seen["env"] = env
            return Result()

        ok, _ = bot.import_sql_dump(
            Path("/tmp/x.sql"), config, runner=runner,
            which=lambda name: "/usr/bin/mysql",
        )
        self.assertTrue(ok)
        self.assertNotIn("p", seen["cmd"])  # password not in argv
        self.assertEqual(seen["env"]["MYSQL_PWD"], "p")


class TelegramFlowTests(unittest.TestCase):
    def make_bot(self, tmp):
        config = bot.Config(token="test", allowed_user_ids={7})
        telegram = bot.TelegramBot(config)
        telegram.history_store = bot.JsonStore(Path(tmp) / "history.json", {})
        telegram.schedule_store = bot.JsonStore(Path(tmp) / "schedules.json", [])
        telegram.jobs_dir = Path(tmp) / "jobs"
        sent = []
        telegram.send_message = lambda chat_id, text, markup=None: (
            sent.append((chat_id, text, markup)) or {"message_id": 1}
        )
        telegram.call = lambda method, payload=None, timeout=35: {}
        return telegram, sent

    def test_start_menu_and_waiting_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = self.make_bot(tmp)
            telegram.handle_update({
                "message": {"chat": {"id": 7}, "from": {"id": 7}, "text": "/start"}
            })
            markup = sent[-1][2]
            labels = [b["text"] for row in markup["inline_keyboard"] for b in row]
            self.assertTrue(any("کپی کل سایت" in label for label in labels))
            self.assertTrue(any("تاریخچه" in label for label in labels))

            telegram.handle_update({
                "callback_query": {
                    "id": "1", "from": {"id": 7},
                    "message": {"chat": {"id": 7}}, "data": "menu:copyall",
                }
            })
            self.assertEqual(telegram._waiting[7], "copyall")
            started = []
            telegram._start_copy = lambda chat, user, mode, args: started.append((mode, args))
            telegram.handle_update({
                "message": {"chat": {"id": 7}, "from": {"id": 7},
                            "text": "https://example.com"}
            })
            self.assertEqual(started, [("copyall", "https://example.com")])

    def test_history_recopy_and_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = self.make_bot(tmp)
            bot.history_add(telegram.history_store, 7, {
                "id": "abc", "url": "https://example.com", "mode": "copyall",
                "max_pages": 50, "time": 0, "files": 10, "size": 2048,
            })
            telegram.handle_update({
                "message": {"chat": {"id": 7}, "from": {"id": 7}, "text": "/history"}
            })
            self.assertIn("example.com", sent[-1][1])
            started = []
            telegram._start_copy = lambda chat, user, mode, args: started.append((mode, args))
            telegram.handle_update({
                "callback_query": {
                    "id": "2", "from": {"id": 7},
                    "message": {"chat": {"id": 7}}, "data": "recopy:abc",
                }
            })
            self.assertEqual(started, [("copyall", "https://example.com 50")])

            with patch.object(bot.socket, "getaddrinfo", fake_dns):
                telegram.handle_update({
                    "message": {"chat": {"id": 7}, "from": {"id": 7},
                                "text": "/schedule https://example.com weekly"}
                })
            schedules = telegram.schedule_store.load()
            self.assertEqual(len(schedules), 1)
            self.assertEqual(schedules[0]["interval"], "weekly")

    def test_document_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = self.make_bot(tmp)
            telegram.handle_update({
                "message": {"chat": {"id": 7}, "from": {"id": 7},
                            "document": {"file_id": "x", "file_name": "a.txt",
                                         "file_size": 10}}
            })
            self.assertIn("زیپ", sent[-1][1])
            telegram.handle_update({
                "message": {"chat": {"id": 7}, "from": {"id": 7},
                            "document": {"file_id": "x", "file_name": "big.zip",
                                         "file_size": 30 * 1024 * 1024}}
            })
            self.assertIn("۲۰ مگ", sent[-1][1])

    def test_allowlist_and_job_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = self.make_bot(tmp)
            telegram.handle_update({
                "message": {"chat": {"id": 9}, "from": {"id": 9}, "text": "/start"}
            })
            self.assertIn("فقط برای ادمین", sent[-1][1])
            job_id, job_dir = telegram._new_job(7, "copy")
            self.assertEqual(telegram._job_dir_for(job_id, 7), job_dir.resolve())
            self.assertIsNone(telegram._job_dir_for(job_id, 8))
            self.assertIsNone(telegram._job_dir_for("../etc", 7))


class PreviewTests(unittest.TestCase):
    def test_preview_forms_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            site.mkdir()
            (site / "index.html").write_text(
                "<html><head></head><body><form></form></body></html>",
                encoding="utf-8",
            )
            config = bot.Config(preview_dir=Path(tmp) / "previews", disk_reserve_bytes=0)
            token, url = bot.create_preview(site, config)
            text = (config.preview_dir / token / "index.html").read_text(encoding="utf-8")
            self.assertIn("noindex", text)
            self.assertIn("submit", text)
            self.assertIn(token, url)


class SslFallbackTests(unittest.TestCase):
    def test_handshake_failure_retries_with_tls12(self):
        import ssl as ssl_mod
        import urllib.error

        calls = []

        def flaky(url, max_bytes, context, cookie_header=""):
            calls.append(context)
            if len(calls) == 1:
                raise urllib.error.URLError(
                    ssl_mod.SSLError("SSL: SSLV3_ALERT_HANDSHAKE_FAILURE")
                )
            return bot.FetchResult(url, "text/html", "utf-8", b"<html>ok</html>")

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(bot, "_fetch_with_context", flaky):
            result = bot.fetch_url("https://example.com/", 1024)
        self.assertEqual(result.data, b"<html>ok</html>")
        self.assertEqual(len(calls), 2)
        self.assertIsNone(calls[0])
        self.assertIsNotNone(calls[1])

    def test_curl_fallback_follows_redirect_and_validates(self):
        import subprocess as sp

        responses = [
            (301, {"Location": "https://example.com/final"}, b""),
            (200, {"Content-Type": "text/html; charset=utf-8"}, b"<html>curl</html>"),
        ]

        def fake_runner(args, capture_output=True, timeout=30):
            status, headers, body = responses.pop(0)
            header_path = Path(args[args.index("-D") + 1])
            body_path = Path(args[args.index("-o") + 1])
            lines = [f"HTTP/1.1 {status} X"] + [f"{k}: {v}" for k, v in headers.items()]
            header_path.write_text("\r\n".join(lines) + "\r\n\r\n", encoding="utf-8")
            body_path.write_bytes(body)
            return sp.CompletedProcess(args, 0, b"", b"")

        with patch.object(bot.socket, "getaddrinfo", fake_dns), \
                patch.object(bot.shutil, "which", return_value="/usr/bin/curl"):
            result = bot._fetch_with_curl(
                "https://example.com/", 1024, runner=fake_runner
            )
        self.assertEqual(result.final_url, "https://example.com/final")
        self.assertEqual(result.data, b"<html>curl</html>")
        self.assertEqual(result.content_type, "text/html")

    def test_parse_curl_headers(self):
        status, headers = bot._parse_curl_headers(
            "HTTP/1.1 200 OK\r\nContent-Type: text/css\r\n\r\n"
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/css")


if __name__ == "__main__":
    unittest.main()
