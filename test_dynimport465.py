"""v4.6.5: dynamic import() resolves against module file, not page.
landing.js in assets/ imported __SITECOPY_BASE__+"assets/scene.js"
-> assets/assets/scene.js 404 -> particle morph/spine/video dead.
Also cloud subdomain only in inline config was never crawled."""
import unittest
import bot
class T(unittest.TestCase):
 def test_dynamic_import_module_relative(self):
  js='import("/assets/scene-ABC.js").then(t=>t.run());import("/assets/emblem-X.js")'
  mapping={'https://www.sheltertm.com/assets/scene-ABC.js':'assets/scene-ABC.js','https://www.sheltertm.com/assets/emblem-X.js':'assets/emblem-X.js'}
  out=bot.rewrite_js_text(js,'https://www.sheltertm.com/assets/landing.js',mapping,local_dir='assets')
  self.assertIn('import("./scene-ABC.js")',out); self.assertNotIn('assets/assets',out); self.assertNotIn('__SITECOPY_BASE__',out)
 def test_page_asset_still_base(self):
  out=bot.rewrite_js_text('var v="/assets/movie.mp4"','https://x.com/assets/a.js',{'https://x.com/assets/movie.mp4':'assets/movie.mp4'},local_dir='assets')
  self.assertIn('__SITECOPY_BASE__',out)
 def test_cloud_seeded_from_config(self):
  html='<script>window.C={"cloud":"https://cloud.sheltertm.com/","api":"https://cloud.sheltertm.com/api/x.json","img":"https://cloud.sheltertm.com/a.webp"}</script>'
  links=bot.collect_page_links(html,'https://www.sheltertm.com/','www.sheltertm.com')
  self.assertIn('https://cloud.sheltertm.com/',links)
  self.assertFalse(any('api' in l or 'webp' in l for l in links),links)
if __name__=='__main__': unittest.main()
