#!/usr/bin/env python3
"""WordPress theme export audit tests (offline fixture, Persian RTL site)."""
import tempfile
import unittest
from pathlib import Path

import bot


def make_site(tmp):
    site = Path(tmp) / "site"
    (site / "css").mkdir(parents=True)
    (site / "js").mkdir()
    (site / "img").mkdir()
    (site / "index.html").write_text(
        '<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="UTF-8">'
        "<title>سایت من</title>"
        '<link rel="stylesheet" href="css/main.css">'
        "<link href='/css/extra.css' rel='stylesheet'>"
        '<script src="js/app.js"></script></head>'
        '<body class="home rtl"><nav><a href="about/">درباره</a>'
        '<a href="https://t.me/x">تلگرام</a><a href="tel:0912">تماس</a></nav>'
        '<img src="/img/logo.png" srcset="img/logo.png 1x, /img/logo@2x.png 2x">'
        "<div style=\"background:url('img/bg.jpg')\">سلام</div>"
        "<script src='js/footer.js'></script></body></html>",
        encoding="utf-8")
    (site / "css/main.css").write_text("body{direction:rtl}", encoding="utf-8")
    (site / "css/extra.css").write_text("h1{}", encoding="utf-8")
    (site / "js/app.js").write_text("console.log(1)", encoding="utf-8")
    (site / "js/footer.js").write_text("console.log(2)", encoding="utf-8")
    (site / "logo.png").write_bytes(b"PNG")
    (site / "img/logo.png").write_bytes(b"PNG")
    return site


class WordPressThemeTests(unittest.TestCase):
    def export(self, tmp):
        return bot.export_wordpress_theme(make_site(tmp), Path(tmp) / "theme", "My Theme")

    def test_theme_files_and_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.export(tmp)
            for name in ("style.css", "functions.php", "header.php", "footer.php",
                         "front-page.php", "index.php", "page.php", "single.php",
                         "404.php", "README-fa.txt", "screenshot.png"):
                self.assertTrue((out / name).exists(), name)
            style = (out / "style.css").read_text(encoding="utf-8")
            for field in ("Theme Name: My Theme", "Author:", "Version:",
                          "Text Domain: my-theme", "Requires PHP:"):
                self.assertIn(field, style)

    def test_functions_enqueue_and_supports(self):
        with tempfile.TemporaryDirectory() as tmp:
            fn = (self.export(tmp) / "functions.php").read_text(encoding="utf-8")
            self.assertIn("wp_enqueue_style('sitecopy-site-0'", fn)
            self.assertIn("/assets/site/css/main.css", fn)
            self.assertIn("/assets/site/css/extra.css", fn)
            self.assertIn("wp_enqueue_script('sitecopy-site-0'", fn)
            self.assertIn("/assets/site/js/app.js", fn)
            self.assertIn("/assets/site/js/footer.js", fn)
            self.assertIn("filemtime", fn)
            for support in ("title-tag", "post-thumbnails", "custom-logo",
                            "register_nav_menus", "load_theme_textdomain"):
                self.assertIn(support, fn)

    def test_header_footer_structure_no_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.export(tmp)
            header = (out / "header.php").read_text(encoding="utf-8")
            self.assertIn("language_attributes()", header)
            self.assertIn("bloginfo('charset')", header)
            self.assertIn("wp_head()", header)
            self.assertIn("body_class('home rtl')", header)
            self.assertIn("wp_body_open()", header)
            self.assertNotIn("<title>", header)          # title-tag prints it
            self.assertEqual(header.count("charset="), 1)  # no duplicate meta
            self.assertNotIn("css/main.css", header)      # enqueued, not raw
            footer = (out / "footer.php").read_text(encoding="utf-8")
            self.assertIn("wp_footer()", footer)

    def test_asset_paths_rewritten_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            front = (self.export(tmp) / "front-page.php").read_text(encoding="utf-8")
            self.assertIn("/assets/site/about/", front)
            self.assertIn("/assets/site/img/logo.png", front)
            self.assertIn("/assets/site/img/logo@2x.png 2x", front)
            self.assertIn("/assets/site/img/bg.jpg", front)
            self.assertNotIn("esc_url(<?php", front)      # double-rewrite bug
            self.assertIn('href="https://t.me/x"', front)  # external untouched
            self.assertIn('href="tel:0912"', front)
            self.assertNotIn("js/app.js", front)           # enqueued instead

    def test_loop_templates_and_escaping(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.export(tmp)
            for name in ("index.php", "page.php", "single.php"):
                text = (out / name).read_text(encoding="utf-8")
                self.assertIn("have_posts()", text, name)
                self.assertIn("the_post()", text, name)
                self.assertIn("esc_html_e", text, name)
            not_found = (out / "404.php").read_text(encoding="utf-8")
            self.assertIn("esc_url(home_url('/'))", not_found)

    def test_readme_teaches_install_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            readme = (self.export(tmp) / "README-fa.txt").read_text(encoding="utf-8")
            for phrase in ("نصب", "wp-content/themes", "منو", "ووکامرس",
                           "راست‌چین", "خطاهای رایج", "front-page.php"):
                self.assertIn(phrase, readme)


if __name__ == "__main__":
    unittest.main()
