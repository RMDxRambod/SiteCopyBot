"""v4.6.2: real sheltertm preview patterns.

- JSON config / ld+json blocks must stay valid JSON after rewriting
  (JS expressions inside them broke parsers).
- "/chat/widget.js?v=" + V must keep the ?v= query.
"""
import json
import unittest

import bot

MAPPING = {
    "https://www.sheltertm.com/assets/globe/night_1k-4967915d22.webp":
        "assets/globe/night_1k-4967915d22.webp",
    "https://www.sheltertm.com/wp-content/uploads/logo.webp":
        "wp-content/uploads/logo.webp",
    "https://www.sheltertm.com/chat/widget.js?v=":
        "chat/widget-775c510b.js",
    "https://www.sheltertm.com/media/gameplay/valorant/640.mp4":
        "media/gameplay/valorant/640.mp4",
}
BASE = "https://www.sheltertm.com/"


class JsonScriptTest(unittest.TestCase):
    def test_ld_json_stays_valid(self):
        html = ('<html><head><script type="application/ld+json">'
                '{"logo":"https://www.sheltertm.com/wp-content/uploads/logo.webp"}'
                '</script></head><body></body></html>')
        out = bot.rewrite_html(html, BASE, MAPPING)
        body = out.split('ld+json">', 1)[1].split("</script>", 1)[0]
        data = json.loads(body)
        self.assertEqual(data["logo"], "wp-content/uploads/logo.webp")

    def test_application_json_config_stays_valid(self):
        html = ('<html><head></head><body>'
                '<script type="application/json" class="cfg">'
                '{"assets":{"globe/night_1k":'
                '"/assets/globe/night_1k-4967915d22.webp"}}'
                '</script></body></html>')
        out = bot.rewrite_html(html, BASE, MAPPING)
        body = out.split('class="cfg">', 1)[1].split("</script>", 1)[0]
        data = json.loads(body)
        self.assertEqual(data["assets"]["globe/night_1k"],
                         "assets/globe/night_1k-4967915d22.webp")

    def test_plain_script_config_still_js_expr(self):
        html = ('<html><head></head><body><script>'
                'window.CFG={"vids":{"/media/gameplay/valorant/640.mp4":1},'
                '"art":"/media/gameplay/valorant/640.mp4"};'
                '</script></body></html>')
        out = bot.rewrite_html(html, BASE, MAPPING)
        self.assertIn('__SITECOPY_BASE__', out)
        self.assertIn('"media/gameplay/valorant/640.mp4"', out)

    def test_query_concat_preserved(self):
        js = """var S='/chat/widget.js?v='+V;"""
        out = bot.rewrite_js_text(js, BASE, MAPPING)
        self.assertIn('"chat/widget-775c510b.js?v="', out)


if __name__ == "__main__":
    unittest.main()
