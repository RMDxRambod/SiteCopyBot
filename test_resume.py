"""v4.5.4: checkpoint/resume — downloaded files never lost."""
import threading, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import bot

def _cfg(td):
    cfg = bot.Config(disk_reserve_bytes=0)
    cfg.preview_dir = Path(td)/"previews"
    return cfg

HTML = ('<html><head><link rel="stylesheet" href="/a.css"></head>'
        '<body><img src="/1.png"><img src="/2.png">'
        '<a href="/page2/">p2</a></body></html>')
HTML2 = '<html><body><img src="/3.png"></body></html>'

def make_fetcher(calls, cancel=None):
    def fetcher(url, max_bytes):
        calls.append(url)
        if url.endswith(("/1.png",)):
            if cancel: cancel.set()
            return bot.FetchResult(url, "image/png", "utf-8", b"one")
        if url.endswith(".png"):
            return bot.FetchResult(url, "image/png", "utf-8", b"png-"+url.encode())
        if url.endswith(".css"):
            return bot.FetchResult(url, "text/css", "utf-8", b"body{}")
        if "page2" in url:
            return bot.FetchResult(url, "text/html", "utf-8", HTML2.encode())
        return bot.FetchResult(url, "text/html", "utf-8", HTML.encode())
    return fetcher

class TestResume(unittest.TestCase):
    def test_cancel_then_resume_no_redownload(self):
        with TemporaryDirectory() as td:
            job = Path(td)/"job"; site = job/"site"
            cancel = threading.Event(); calls1=[]
            with self.assertRaises(bot.CopyCancelled):
                bot.mirror_site_multi("https://example.com/", site, _cfg(td),
                    fetcher=make_fetcher(calls1, cancel),
                    checkpoint_dir=job, cancel_event=cancel,
                    job_meta={"user_id":1,"job_id":"x"})
            state = bot.load_job_state(job)
            self.assertIsNotNone(state)
            self.assertEqual(state["status"], "incomplete")
            done_before = set((state["downloader"]["mapping"]).keys())
            # simulated restart: fresh call, only state from disk
            calls2=[]
            result = bot.mirror_site_multi(state["source_url"], site, _cfg(td),
                fetcher=make_fetcher(calls2), checkpoint_dir=job,
                resume_state=state, job_meta={"user_id":1,"job_id":"x"})
            self.assertGreaterEqual(result.pages, 1)
            for u in done_before:
                self.assertNotIn(u, calls2, f"redownloaded {u}")
            self.assertTrue((site/"index.html").exists())
            self.assertEqual(bot.load_job_state(job)["status"], "done")

    def test_partial_finalize_keeps_downloaded(self):
        with TemporaryDirectory() as td:
            job = Path(td)/"job"; site = job/"site"
            cancel = threading.Event(); calls=[]
            with self.assertRaises(bot.CopyCancelled):
                bot.mirror_site("https://example.com/", site, _cfg(td),
                    fetcher=make_fetcher(calls, cancel),
                    checkpoint_dir=job, cancel_event=cancel)
            state = bot.load_job_state(job)
            result = bot.mirror_site(state["source_url"], site, _cfg(td),
                fetcher=make_fetcher([]), checkpoint_dir=job,
                resume_state=state, partial=True)
            self.assertTrue((site/"index.html").exists())
            self.assertGreaterEqual(result.file_count, 2)

    def test_state_roundtrip(self):
        with TemporaryDirectory() as td:
            bot.save_job_state(Path(td), {"status":"incomplete","queue":[1]})
            self.assertEqual(bot.load_job_state(Path(td))["queue"], [1])

if __name__ == "__main__":
    unittest.main()
