import unittest
import bot
BASE="https://www.example.com/"
class Fidelity459(unittest.TestCase):
    def test_api_endpoints_collected(self):
        html='''<div data-config="{&quot;api&quot;:&quot;/wp-json/wp/v2/games&quot;}"></div>
        <script>fetch("/wp-admin/admin-ajax.php?action=games");const u="https://www.example.com/api/prices";</script>'''
        got=bot.collect_html_assets(html,BASE)
        self.assertIn("https://www.example.com/wp-json/wp/v2/games",got)
        self.assertIn("https://www.example.com/wp-admin/admin-ajax.php?action=games",got)
        self.assertIn("https://www.example.com/api/prices",got)
    def test_runtime_shim_injected(self):
        mapping={"https://www.example.com/wp-json/wp/v2/games":"wp-json/wp/v2/games.json"}
        out=bot.rewrite_html("<html><head></head><body>x</body></html>",BASE,mapping,from_dir="games/valorant")
        self.assertIn("__SITECOPY_RUNTIME__",out)
        self.assertIn("__SITECOPY_ORIGIN__",out)
        self.assertIn("games.json",out)
        self.assertIn("../../",out)
        self.assertIn("MutationObserver",out)
        self.assertIn("XMLHttpRequest",out)
    def test_js_api_rewrite_and_static_import(self):
        mapping={"https://www.example.com/wp-json/x":"wp-json/x.json",
                 "https://www.example.com/js/chunk.js":"js/chunk.js"}
        js='fetch("/wp-json/x");import y from "/js/chunk.js";const z=import("/js/chunk.js");'
        out=bot.rewrite_js_text(js,"https://www.example.com/js/app.js",mapping,local_dir="js")
        self.assertIn("wp-json/x.json",out)
        self.assertIn('from "./chunk.js"',out)
        self.assertIn("__SITECOPY_BASE__",out)
    def test_data_settings_embedded_rewrite(self):
        mapping={"https://cdn.example.com/hero.mp4":"assets/external/cdn.example.com/hero.mp4"}
        html='<section data-settings="{&quot;video&quot;:&quot;https://cdn.example.com/hero.mp4&quot;}"></section>'
        out=bot.rewrite_html(html,BASE,mapping)
        self.assertIn("assets/external/cdn.example.com/hero.mp4",out)
    def test_junk_keeps_site_code(self):
        html=('''<script src="/js/analytics.js"></script>
        <script src="/js/chat-widget.js"></script>
        <script>var cfg={ajaxurl:"/wp-admin/admin-ajax.php",analytics:1};</script>
        <script src="https://www.googletagmanager.com/gtag/js"></script>
        <section class="chat-widget-hero">'''+"x"*4000+"</section>")
        cleaned,removed=bot.strip_junk_html(html)
        self.assertIn("/js/analytics.js",cleaned)
        self.assertIn("/js/chat-widget.js",cleaned)
        self.assertIn("ajaxurl",cleaned)
        self.assertNotIn("googletagmanager",cleaned)
        self.assertIn("chat-widget-hero",cleaned)
if __name__=="__main__": unittest.main()
