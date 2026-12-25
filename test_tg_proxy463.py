"""v4.6.3 Telegram channel proxy sources."""
import os, unittest
from unittest.mock import patch
import bot
FIXTURE='''<div class="tgme_widget_message_text">socks5 5.6.7.8:10808<br>
<a href="https://t.me/socks?server=1.2.3.4&amp;port=1080&amp;user=u1&amp;pass=p1">connect</a>
<a href="tg://socks?server=9.9.9.9&port=1080">x</a> private 10.0.0.1:1080 dup 5.6.7.8:10808</div>'''
class T(unittest.TestCase):
 def setUp(self):
  bot.set_proxy_url(""); bot.set_auto_proxy_mode("on-block"); bot.clear_auto_proxy(); bot._AUTO_PROXY_CACHE.clear(); bot._AUTO_PROXY_NEGATIVE.clear()
 def tearDown(self): self.setUp()
 def test_parse_fixture(self):
  out=bot._parse_tg_proxy_page(FIXTURE)
  self.assertEqual([(c.host,c.port) for c in out],[("1.2.3.4",1080),("9.9.9.9",1080),("5.6.7.8",10808)])
  self.assertEqual(out[0].username,"u1"); self.assertNotIn("p1",out[0].masked)
 def test_channels_env(self):
  with patch.dict(os.environ,{"PROXY_TG_CHANNELS":"@mychan, other_chan"}):
   self.assertEqual(bot._proxy_tg_channels(),["mychan","other_chan"])
  with patch.dict(os.environ,{"PROXY_TG_CHANNELS":"none"}):
   self.assertEqual(bot._proxy_tg_channels(),[])
 def test_tg_candidates_tested_and_merged(self):
  urls=[]
  def fetcher(url):
   urls.append(url)
   return FIXTURE if "t.me/s/" in url else "8.8.8.8:1080\n"
  found=bot.find_auto_proxies("example.com",443,list_fetcher=fetcher,
   tester=lambda c,h,p: 0.01 if c.host=="5.6.7.8" else None)
  self.assertEqual(found[0].host,"5.6.7.8")
  self.assertTrue(any("t.me/s/freeproxysocks5" in u for u in urls))
if __name__=="__main__": unittest.main()
