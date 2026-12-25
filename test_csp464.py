"""v4.6.4: CSP meta hash pins blocked rewritten inline config scripts.

Real sheltertm pattern: <meta CSP script-src 'self' 'sha256-...'> +
window.SHELTER_CONFIG={assets:{spine:...},games:[{vids:...}]} rewritten
to local paths -> hash mismatch -> browser blocks config -> particle
morph/spine/gameplay video fall back to fade/black despite files present.
"""
import hashlib, base64, unittest
import bot
MAPPING={"https://www.sheltertm.com/assets/m/spine-abc.glb":"assets/m/spine-abc.glb",
"https://www.sheltertm.com/media/gameplay/valorant/640.mp4":"media/gameplay/valorant/640.mp4",
"https://www.sheltertm.com/assets/app.js":"assets/app.js"}
BASE="https://www.sheltertm.com/"
CFG='window.SHELTER_CONFIG={"assets":{"spine":"/assets/m/spine-abc.glb"},"games":[{"vids":{"640":"/media/gameplay/valorant/640.mp4"}}]};'
class CspTest(unittest.TestCase):
 def html(self):
  h=base64.b64encode(hashlib.sha256(CFG.encode()).digest()).decode()
  return (f'<html><head><meta http-equiv="Content-Security-Policy" '
   f'content="script-src \'self\' \'sha256-{h}\'">'
   f'<script>{CFG}</script>'
   '<script src="/assets/app.js" integrity="sha384-abc"></script>'
   '</head><body></body></html>')
 def test_csp_meta_removed_config_kept(self):
  out=bot.rewrite_html(self.html(),BASE,MAPPING)
  self.assertNotIn("Content-Security-Policy",out)
  self.assertIn("SHELTER_CONFIG",out)
  self.assertIn("assets/m/spine-abc.glb",out)
 def test_integrity_stripped(self):
  out=bot.rewrite_html(self.html(),BASE,MAPPING)
  self.assertNotIn("integrity=",out)
  self.assertIn('src="assets/app.js"',out)
 def test_report_only_kept(self):
  html='<html><head><meta http-equiv="Content-Security-Policy-Report-Only" content="script-src \'self\'"></head></html>'
  self.assertIn("Report-Only",bot.rewrite_html(html,BASE,MAPPING))
if __name__=="__main__": unittest.main()
