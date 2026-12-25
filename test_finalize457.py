"""v4.5.7: finalize phases show real percent + heartbeat.

Live: after the tail exhausted, the progress message froze at the
files phase (5:35) while rewrite/zip/preview ran. User: «اگه داره
زیپ می‌کنه بنویسه اره زیپ می‌کنه و چند درصد رفته».
"""
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import bot


class FormatTests(unittest.TestCase):
    def test_zip_percent_from_counted_bytes(self):
        text = bot.format_finalize_fa("zip", 2500, 5049, "6:10",
                                      "https://example.com/",
                                      150 * 1024 * 1024, 300 * 1024 * 1024)
        self.assertIn("زیپ‌کردن", text)
        self.assertIn("2500 از 5049 فایل", text)
        self.assertIn("(50٪)", text)

    def test_rewrite_percent_from_counted_files(self):
        text = bot.format_finalize_fa("rewrite", 1, 3, "0:05", "u")
        self.assertIn("بازنویسی لینک‌ها", text)
        self.assertIn("(33٪)", text)

    def test_sending_never_invents_percent(self):
        text = bot.format_finalize_fa("sending", 0, 0, "0:05", "u",
                                      5 * 1024 * 1024, 0)
        self.assertIn("فرستادن نتیجه", text)
        self.assertNotIn("٪", text)


class ReporterTests(unittest.TestCase):
    def test_heartbeat_edits_and_status(self):
        edits = []
        with tempfile.TemporaryDirectory() as td:
            cfg = bot.Config(preview_dir=Path(td))
            status = bot.CopyStatus(cfg, "example.com")
            rep = bot.FinalizeReporter(edits.append, "https://example.com/",
                                       lambda: "6:00", interval=0.05)
            rep.set_status(status)
            rep.start()
            try:
                rep.update("zip", 10, 100, 1000, 10000, force=True)
                time.sleep(0.22)
            finally:
                rep.stop()
            data = json.loads((Path(td) / "_status.json").read_text())
        self.assertGreaterEqual(len(edits), 3)  # initial + heartbeats
        self.assertTrue(all("زیپ‌کردن" in e for e in edits))
        self.assertEqual(data["phase"], "zip")
        self.assertEqual(data["finalize_percent"], 10)
        self.assertEqual(data["finalize_done"], 10)
        self.assertEqual(data["finalize_total"], 100)

    def test_inactive_until_first_finalize_update(self):
        edits = []
        rep = bot.FinalizeReporter(edits.append, "u", lambda: "0:01",
                                   interval=0.05)
        rep.start()
        try:
            time.sleep(0.16)
        finally:
            rep.stop()
        self.assertEqual(edits, [])


class ProgressWiringTests(unittest.TestCase):
    def test_make_zip_reports_counted_progress(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "site"
            src.mkdir()
            (src / "a.txt").write_bytes(b"x" * 1000)
            (src / "b.jpg").write_bytes(b"y" * 3000)
            calls = []
            out = bot.make_zip(src, Path(td) / "o.zip",
                               progress=lambda *a, **k: calls.append(a))
            with zipfile.ZipFile(out) as z:
                self.assertEqual(sorted(z.namelist()), ["a.txt", "b.jpg"])
        self.assertEqual(calls[0], ("zip", 0, 2, 0, 4000))
        self.assertEqual(calls[-1], ("zip", 2, 2, 4000, 4000))

    def test_preview_and_download_link_progress(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "site"
            src.mkdir()
            (src / "index.html").write_text("<html><head></head>hi</html>")
            (src / "a.bin").write_bytes(b"z" * 5000)
            cfg = bot.Config(preview_dir=Path(td) / "prev", disk_reserve_bytes=0)
            calls = []
            bot.create_preview(src, cfg,
                               progress=lambda *a, **k: calls.append(a))
            self.assertEqual(calls[0][0], "preview")
            self.assertEqual(calls[-1][1], calls[-1][2])  # done == total
            zip_path = Path(td) / "big.zip"
            zip_path.write_bytes(b"q" * (2 * 1024 * 1024 + 5))
            calls.clear()
            bot.create_download_link(zip_path, cfg,
                                     progress=lambda *a, **k: calls.append(a))
            self.assertEqual(calls[0][0], "upload")
            self.assertEqual(calls[-1], ("upload", 1, 1,
                                         2 * 1024 * 1024 + 5,
                                         2 * 1024 * 1024 + 5))

    def test_mirror_rewrite_phase_reported(self):
        html = ('<html><head><link rel="stylesheet" href="/s.css"></head>'
                '<body>hi</body></html>')

        def fetcher(url, max_bytes):
            if url.endswith("s.css"):
                return bot.FetchResult(url, "text/css", "utf-8", b"body{color:red}")
            return bot.FetchResult("https://example.com/", "text/html",
                                   "utf-8", html.encode())

        with tempfile.TemporaryDirectory() as td:
            cfg = bot.Config(preview_dir=Path(td) / "prev", disk_reserve_bytes=0)
            calls = []
            bot.mirror_site("https://example.com/", Path(td) / "site", cfg,
                            fetcher=fetcher,
                            finalize_progress=lambda *a, **k: calls.append(a))
        phases = [c[0] for c in calls]
        self.assertIn("rewrite", phases)
        rewrite = [c for c in calls if c[0] == "rewrite"]
        self.assertEqual(rewrite[-1][1], rewrite[-1][2])  # reaches total


if __name__ == "__main__":
    unittest.main()
