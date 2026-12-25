import tempfile, unittest
from pathlib import Path
import bot

BASE="https://www.example.com/"
HTML='''<section data-settings="{&quot;background_video&quot;:&quot;https://cdn.example.com/hero.mp4&quot;}">
<div data-video="/uploads/game.webm"></div>
<video poster="/p.jpg"><source data-src="/v/clip.m4v"></video>
<img data-srcset="/a-300.webp 300w, /a-600.webp 600w">
<lottie-player src="/anim/intro.json"></lottie-player>
<script>const v=`https://cdn.example.com/full.mp4`; el.src=base+"/snd/hit.ogg";</script>
</section>'''

class Media458(unittest.TestCase):
    def test_collect(self):
        got=bot.collect_html_assets(HTML,BASE)
        for u in ["https://cdn.example.com/hero.mp4","https://www.example.com/uploads/game.webm",
                  "https://www.example.com/v/clip.m4v","https://www.example.com/a-600.webp",
                  "https://www.example.com/anim/intro.json","https://cdn.example.com/full.mp4",
                  "https://www.example.com/snd/hit.ogg","https://www.example.com/p.jpg"]:
            self.assertIn(u,got)
    def test_js_exts_and_embedded(self):
        got=bot.scan_js_assets('x="/a/b.lottie";y="https://cdn.example.com/s.m3u8";z="clip.mov"',"https://www.example.com/js/app.js")
        self.assertIn("https://www.example.com/a/b.lottie",got)
        self.assertIn("https://cdn.example.com/s.m3u8",got)
        self.assertIn("https://www.example.com/js/clip.mov",got)
    def test_cleanup_keeps_runtime_media(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"index.html").write_text("<html></html>")
            for n in ["hero.mp4","anim.json","app.js","x.lottie","unused.png"]:
                (root/n).write_bytes(b"x"*10)
            bot.cleanup_unused_assets(root)
            for n in ["hero.mp4","anim.json","app.js","x.lottie"]:
                self.assertTrue((root/n).exists(),n)
    def test_css_image_set(self):
        got=bot.collect_css_assets('a{background:image-set("/img/bg.webp" 1x)}',BASE)
        self.assertIn("https://www.example.com/img/bg.webp",got)
if __name__=="__main__": unittest.main()
