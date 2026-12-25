"""v4.6.1 mid-copy proxy rotate + user manual proxy set/clear."""
import os, stat, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import bot

class Base(unittest.TestCase):
    def setUp(self):
        bot.set_proxy_url(""); bot.set_auto_proxy_mode("on-block")
        bot.clear_auto_proxy(); bot._AUTO_PROXY_CACHE.clear()
        bot._PROXY_TIMEOUTS.clear()
    def tearDown(self): self.setUp()
    def _pool(self, n=3):
        cfgs=[bot.parse_proxy_url(f"socks5://1.2.3.{i}:1080") for i in range(1,n+1)]
        with bot._AUTO_PROXY_LOCK:
            bot._AUTO_PROXY_POOL=list(cfgs); bot._AUTO_PROXY_CURRENT=cfgs[0]
            bot._AUTO_PROXY_TARGET="example.com"
        return cfgs

class TestForceRotate(Base):
    def test_rotate_mid_copy(self):
        cfgs=self._pool()
        ok,msg=bot.force_rotate_auto_proxy()
        self.assertTrue(ok); self.assertIn("عوض شد",msg)
        self.assertEqual(bot.get_proxy().host,"1.2.3.2")
    def test_single_flight(self):
        self._pool(); bot._PROXY_ROTATE_LOCK.acquire()
        try:
            ok,msg=bot.force_rotate_auto_proxy()
            self.assertFalse(ok); self.assertIn("در جریانه",msg)
        finally: bot._PROXY_ROTATE_LOCK.release()
    def test_manual_blocks_rotate(self):
        bot.set_proxy_url("socks5://9.9.9.9:1080")
        ok,msg=bot.force_rotate_auto_proxy()
        self.assertFalse(ok); self.assertIn("دستی",msg)
    def test_no_active(self):
        ok,msg=bot.force_rotate_auto_proxy()
        self.assertFalse(ok)

class TestTimeoutRotate(Base):
    def test_five_timeouts_rotate(self):
        cfgs=self._pool()
        for _ in range(4):
            self.assertFalse(bot.note_proxy_timeout(cfgs[0].identity))
        self.assertTrue(bot.note_proxy_timeout(cfgs[0].identity))
        self.assertEqual(bot.get_proxy().host,"1.2.3.2")

class TestManualProxyFile(Base):
    def test_save_load_0600_masked(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"manual_proxy.txt"
            cfg=bot.parse_proxy_url("socks5://user:secret@5.6.7.8:1080")
            bot.save_manual_proxy(cfg,path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            loaded=bot.load_manual_proxy_file(path)
            self.assertEqual(loaded.host,"5.6.7.8")
            self.assertNotIn("secret",loaded.masked)
            bot.save_manual_proxy(None,path)
            self.assertFalse(path.exists())

class TestBotFlow(Base):
    def _bot(self):
        cfg=bot.Config(token="x",admin_user_ids={1})
        b=bot.TelegramBot(cfg); sent=[]
        b.send_message=lambda cid,text,markup=None: sent.append((text,markup)) or {"message_id":1}
        return b,sent
    def test_proxy_set_flow(self):
        b,sent=self._bot()
        with tempfile.TemporaryDirectory() as d, \
             patch.object(bot,"_MANUAL_PROXY_FILE",Path(d)/"m.txt"), \
             patch.object(bot,"test_manual_proxy",return_value=0.2):
            b._handle_proxy_command(1,1,"set")
            self.assertEqual(b._waiting[1],"proxy_url")
            b.handle_update({"message":{"chat":{"id":1},"from":{"id":1},
                "text":"socks5://u:p@5.6.7.8:1080"}})
            self.assertEqual(bot.get_manual_proxy().host,"5.6.7.8")
            self.assertTrue(any("فعال شد" in t for t,_ in sent))
            self.assertFalse(any(":p@" in t for t,_ in sent))
            b._handle_proxy_command(1,1,"clear")
            self.assertIsNone(bot.get_manual_proxy())
    def test_progress_markup_button(self):
        m=bot.progress_markup()
        datas=[x["callback_data"] for row in m["inline_keyboard"] for x in row]
        self.assertIn("proxy_rotate",datas)

if __name__=="__main__": unittest.main()
