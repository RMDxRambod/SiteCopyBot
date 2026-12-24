#!/usr/bin/env python3
"""Animation/media asset regression tests (gameplay video + sound)."""
import tempfile
import unittest
from pathlib import Path

import bot


class AnimationAssetTests(unittest.TestCase):
    def test_collect_data_video_audio(self):
        html = ('<section data-video="/media/valorant.mp4" data-audio="/media/sound.mp3">'
                '<button data-game-clip="clips/warzone.webm">صدا</button></section>')
        found = bot.collect_html_assets(html, "https://example.com/")
        self.assertIn("https://example.com/media/valorant.mp4", found)
        self.assertIn("https://example.com/media/sound.mp3", found)
        self.assertIn("https://example.com/clips/warzone.webm", found)

    def test_collect_inline_script_assets(self):
        html = ('<script>const games=["/media/a.mp4","/media/b.webm"];'
                'const snd=new Audio("/media/click.mp3");</script>')
        found = bot.collect_html_assets(html, "https://example.com/")
        self.assertIn("https://example.com/media/a.mp4", found)
        self.assertIn("https://example.com/media/click.mp3", found)

    def test_rewrite_data_and_inline(self):
        html = ('<html><head><title>x</title></head><body>'
                '<div data-video="/media/a.mp4"></div>'
                '<script>play("/media/a.mp4")</script></body></html>')
        mapping = {"https://example.com/media/a.mp4": "media/a.mp4"}
        out = bot.rewrite_html(html, "https://example.com/", mapping)
        self.assertIn('data-video="media/a.mp4"', out)
        self.assertIn('window.__SITECOPY_BASE__="./"', out)
        self.assertIn('__SITECOPY_BASE__||"./")+"media/a.mp4")', out)
        self.assertNotIn('"/media/a.mp4"', out)

    def test_rewrite_js_root_relative(self):
        js = 'const v="/wp-content/uploads/game.mp4"; btn.onclick=()=>new Audio("/s.mp3").play();'
        mapping = {"https://example.com/wp-content/uploads/game.mp4": "wp-content/uploads/game.mp4",
                   "https://example.com/s.mp3": "s.mp3"}
        out = bot.rewrite_js_text(js, "https://example.com/js/app.js", mapping)
        self.assertIn('+"wp-content/uploads/game.mp4")', out)
        self.assertIn('+"s.mp3")', out)
        self.assertNotIn('"/wp-content', out)

    def test_scan_bare_media_filename(self):
        found = bot.scan_js_assets('const a="valorant.mp4"; const b="logo.png";',
                                   "https://example.com/js/app.js")
        self.assertIn("https://example.com/js/valorant.mp4", found)
        self.assertNotIn("https://example.com/js/logo.png", found)

    def test_strip_junk_keeps_large_inline_site_script(self):
        big = "<script>/* analytics note */" + "animateGameplay();" * 200 + "</script>"
        html = ('<script src="https://www.googletagmanager.com/gtag/js"></script>'
                '<script>gtag("config","X")</script>' + big)
        cleaned, removed = bot.strip_junk_html(html)
        self.assertIn("animateGameplay", cleaned)
        self.assertNotIn("googletagmanager", cleaned)
        self.assertEqual(removed, 2)

    def test_mirror_gameplay_end_to_end(self):
        pages = {
            "https://example.com/": bot.FetchResult(
                "https://example.com/", "text/html", "utf-8",
                ('<html><head><script src="/js/app.js"></script></head><body>'
                 '<div data-video="/media/a.mp4"></div></body></html>').encode()),
            "https://example.com/js/app.js": bot.FetchResult(
                "https://example.com/js/app.js", "text/javascript", "utf-8",
                b'const v="/media/a.mp4"; const s="/media/s.mp3";'),
            "https://example.com/media/a.mp4": bot.FetchResult(
                "https://example.com/media/a.mp4", "video/mp4", "", b"VID"),
            "https://example.com/media/s.mp3": bot.FetchResult(
                "https://example.com/media/s.mp3", "audio/mpeg", "", b"SND"),
        }
        def fetch(url, max_bytes):
            if url not in pages:
                raise bot.MirrorError("404")
            return pages[url]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            cfg=bot.Config(); cfg.disk_reserve_bytes=0
            bot.mirror_site("https://example.com/", dest, cfg,
                            fetcher=fetch, head_fetcher=lambda u: None)
            self.assertTrue((dest / "media/a.mp4").exists())
            self.assertTrue((dest / "media/s.mp3").exists())
            js = (dest / "js/app.js").read_text()
            self.assertIn('+"media/a.mp4")', js)
            index = (dest / "index.html").read_text()
            self.assertIn('data-video="media/a.mp4"', index)
            self.assertIn("__SITECOPY_BASE__", index)


if __name__ == "__main__":
    unittest.main()
