"""v4.6.0 bulk stall: 573 failing bulk must finish listed."""
import itertools, time, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import bot

def _cfg(td):
    cfg=bot.Config(disk_reserve_bytes=0); cfg.preview_dir=Path(td)/"previews"; return cfg

class TestBulk(unittest.TestCase):
    def test_573_failing_bulk_finishes(self):
        def fetcher(url,max_bytes):
            if "/ok" in url: return bot.FetchResult(url,"image/png","utf-8",b"x"+url.encode())
            raise bot.MirrorError("سایت پاسخ 403 داد.",status=403)
        urls=[f"https://example.com/ok{i}.png" for i in range(20)]+\
             [f"https://example.com/wp-json/wp/v2/posts?page={i}" for i in range(300)]+\
             [f"https://cdn.other.com/song{i}.mp3" for i in range(273)]
        routes=itertools.cycle([f"auto:p{i}:1080" for i in range(8)])
        with TemporaryDirectory() as td, patch.object(bot,"current_route_identity",lambda:next(routes)):
            dl=bot.AssetDownloader(Path(td),_cfg(td),"example.com",fetcher)
            dl.enqueue(urls); t=time.time(); dl.process()
            self.assertLess(time.time()-t,120)
            self.assertEqual(len(dl.mapping),20)
            self.assertEqual(len(dl.exhausted),573)
            self.assertTrue(all("/resume" in f for f in dl.failures))
            snap=dl.snapshot(); dl2=bot.AssetDownloader(Path(td),_cfg(td),"example.com",fetcher)
            dl2.restore(snap); self.assertEqual(len(dl2.queue),573)
    def test_api_variant_dedupe(self):
        with TemporaryDirectory() as td:
            dl=bot.AssetDownloader(Path(td),_cfg(td),"example.com",lambda u,m:None)
            dl.enqueue(["https://example.com/wp-json/x?a=1&b=2&_ =123".replace(" ",""),
                        "https://EXAMPLE.com:443/wp-json/x?b=2&a=1&utm_source=z#frag",
                        "https://example.com/wp-json/x?a=9&b=2"])
            self.assertEqual(len(dl.queue),2)
    def test_breakdown_and_priority(self):
        with TemporaryDirectory() as td:
            dl=bot.AssetDownloader(Path(td),_cfg(td),"example.com",lambda u,m:None)
            dl.enqueue(["https://cdn.other.com/a.mp3","https://example.com/a.png",
                        "https://example.com/wp-json/x"])
            b=dl.remaining_breakdown()
            self.assertEqual((b["site"],b["external"]),(2,1))
            self.assertEqual(b["types"]["mp3"],1)
            self.assertTrue(dl._is_external_media("https://cdn.other.com/a.mp3"))
            self.assertFalse(dl._is_external_media("https://example.com/a.mp3"))
if __name__=="__main__": unittest.main()
