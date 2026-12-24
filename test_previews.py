#!/usr/bin/env python3
"""v4.2.3: preview management — list, delete one, delete all with
confirmation, and strict deletion confinement (traversal / symlink /
root files preserved)."""

import os
import tempfile
import time
import unittest
from pathlib import Path

import bot
from test_login import make_bot, msg

TOKEN_A = "kk3uKYKdSnzxH__W"
TOKEN_B = "AbCdEfGh12345678"
TOKEN_DL = "dl-XyZ1234567890abc"


def make_preview(root: Path, token: str, source: str = "",
                 payload: bytes = b"x" * 2048, age_hours: float = 0) -> Path:
    dest = root / token
    dest.mkdir(parents=True)
    (dest / "index.html").write_bytes(payload)
    if source:
        (dest / "_site-copy-info.txt").write_text(
            f"Site copy made by SiteCopyBot\nSource: {source}\nFiles: 3\n",
            encoding="utf-8")
    if age_hours:
        old = time.time() - age_hours * 3600
        os.utime(dest, (old, old))
    return dest


def callback(data, user_id=7, message_id=55):
    return {"callback_query": {
        "id": "cb1", "from": {"id": user_id}, "data": data,
        "message": {"chat": {"id": 9}, "message_id": message_id}}}


class PreviewCoreTests(unittest.TestCase):
    def _config(self, tmp):
        return bot.Config(token="t", admin_user_ids={7},
                          preview_dir=Path(tmp) / "previews",
                          preview_ttl_hours=2, download_ttl_hours=24)

    def test_list_with_size_age_source_and_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            root = config.preview_dir
            root.mkdir(parents=True)
            (root / ".htaccess").write_text("Options -ExecCGI\n")
            make_preview(root, TOKEN_A, "https://example.com/",
                         payload=b"x" * 3000, age_hours=1)
            make_preview(root, TOKEN_B, "https://shop.example.com/",
                         payload=b"y" * 1000)
            dl = root / TOKEN_DL
            dl.mkdir()
            (dl / "site.zip").write_bytes(b"z" * 5000)
            (root / "random-folder").mkdir()  # not a token: ignored
            (root / "notes.txt").write_text("hi")  # file in root: ignored

            items = bot.list_previews(config)
            self.assertEqual([i.token for i in items],
                             [TOKEN_DL, TOKEN_B, TOKEN_A])  # newest first
            by_token = {i.token: i for i in items}
            self.assertGreaterEqual(by_token[TOKEN_A].size, 3000)
            self.assertEqual(by_token[TOKEN_A].source_url,
                             "https://example.com/")
            self.assertTrue(by_token[TOKEN_DL].is_download)
            self.assertIn("site.zip", by_token[TOKEN_DL].source_url)
            # expiry: preview TTL 2h, download TTL 24h
            now = time.time()
            self.assertLess(by_token[TOKEN_A].expires_at(config) - now, 3600 + 60)
            self.assertGreater(by_token[TOKEN_DL].expires_at(config) - now,
                               23 * 3600)

    def test_delete_one_frees_and_preserves_root_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            root = config.preview_dir
            root.mkdir(parents=True)
            (root / ".htaccess").write_text("Options -ExecCGI\n")
            make_preview(root, TOKEN_A, payload=b"x" * 4000)
            make_preview(root, TOKEN_B)
            freed = bot.delete_preview(config, TOKEN_A)
            self.assertGreaterEqual(freed, 4000)
            self.assertFalse((root / TOKEN_A).exists())
            self.assertTrue((root / TOKEN_B).exists())
            self.assertTrue((root / ".htaccess").exists())
            self.assertTrue(root.exists())

    def test_delete_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            root = config.preview_dir
            root.mkdir(parents=True)
            (root / ".htaccess").write_text("x")
            for token in (TOKEN_A, TOKEN_B, TOKEN_DL):
                make_preview(root, token)
            count, freed = bot.delete_all_previews(config)
            self.assertEqual(count, 3)
            self.assertGreater(freed, 0)
            self.assertEqual(bot.list_previews(config), [])
            self.assertTrue((root / ".htaccess").exists())

    def test_traversal_and_bad_tokens_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            root = config.preview_dir
            root.mkdir(parents=True)
            outside = Path(tmp) / "outside"
            outside.mkdir()
            (outside / "keep.txt").write_text("keep")
            for bad in ("../outside", "..", ".", "", "a/b", "short",
                        ".htaccess", "token with space", "x" * 100):
                with self.assertRaises(bot.MirrorError, msg=bad):
                    bot.delete_preview(config, bad)
            self.assertTrue((outside / "keep.txt").exists())
            self.assertTrue(root.exists())

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            root = config.preview_dir
            root.mkdir(parents=True)
            outside = Path(tmp) / "outside"
            outside.mkdir()
            (outside / "keep.txt").write_text("keep")
            link = root / TOKEN_A
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("symlinks unavailable")
            self.assertEqual(bot.list_previews(config), [])
            with self.assertRaises(bot.MirrorError):
                bot.delete_preview(config, TOKEN_A)
            self.assertTrue((outside / "keep.txt").exists())

    def test_empty_and_missing_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = self._config(tmp)
            self.assertEqual(bot.list_previews(config), [])
            self.assertEqual(bot.delete_all_previews(config), (0, 0))
            config.preview_dir.mkdir(parents=True)
            self.assertEqual(bot.list_previews(config), [])


class PreviewBotUiTests(unittest.TestCase):
    def _bot_with_previews(self, tmp, count=2):
        telegram, sent = make_bot(tmp)
        root = telegram.config.preview_dir
        root.mkdir(parents=True, exist_ok=True)
        (root / ".htaccess").write_text("Options -ExecCGI\n")
        tokens = [TOKEN_A, TOKEN_B][:count]
        for token in tokens:
            make_preview(root, token, "https://example.com/")
        edits = []
        telegram.edit_message = lambda chat_id, mid, text, markup=None: (
            edits.append((chat_id, mid, text, markup)) or True)
        return telegram, sent, edits, root

    @staticmethod
    def _buttons(markup):
        return [b for row in (markup or {}).get("inline_keyboard", [])
                for b in row]

    def test_list_command_shows_items_and_delete_buttons(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent, edits, root = self._bot_with_previews(tmp)
            telegram.handle_update(msg("/previews"))
            text, markup = sent[-1][1], sent[-1][2]
            self.assertIn("2 مورد", text)
            self.assertIn("https://example.com/", text)
            datas = [b["callback_data"] for b in self._buttons(markup)]
            self.assertIn(f"pv_del:0:{TOKEN_A}", datas)
            self.assertIn("pv_clear_ask", datas)

    def test_menu_button_present(self):
        datas = [b["callback_data"]
                 for b in self._buttons(bot.main_menu_markup())]
        self.assertIn("menu:previews", datas)

    def test_delete_one_via_button_refreshes_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent, edits, root = self._bot_with_previews(tmp)
            telegram.handle_update(callback(f"pv_del:0:{TOKEN_A}"))
            self.assertFalse((root / TOKEN_A).exists())
            self.assertTrue((root / TOKEN_B).exists())
            self.assertTrue((root / ".htaccess").exists())
            self.assertIn("حذف شد", edits[-1][2])
            self.assertIn("1 مورد", edits[-1][2])

    def test_delete_all_needs_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent, edits, root = self._bot_with_previews(tmp)
            telegram.handle_update(msg("/previews clear"))
            # confirmation shown, nothing deleted yet
            self.assertTrue((root / TOKEN_A).exists())
            datas = [b["callback_data"]
                     for b in self._buttons(sent[-1][2])]
            self.assertIn("pv_clear_yes", datas)
            self.assertIn("pv_clear_no", datas)
            # "no" keeps everything
            telegram.handle_update(callback("pv_clear_no"))
            self.assertTrue((root / TOKEN_A).exists())
            # ask again, then "yes" deletes all
            telegram.handle_update(callback("pv_clear_ask"))
            telegram.handle_update(callback("pv_clear_yes"))
            self.assertFalse((root / TOKEN_A).exists())
            self.assertFalse((root / TOKEN_B).exists())
            self.assertTrue((root / ".htaccess").exists())
            self.assertIn("آزاد شد", edits[-1][2])

    def test_empty_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent = make_bot(tmp)
            telegram.handle_update(msg("/previews"))
            self.assertIn("هیچ پیش‌نمایشی", sent[-1][1])

    def test_pagination(self):
        with tempfile.TemporaryDirectory() as tmp:
            telegram, sent, edits, root = self._bot_with_previews(tmp, count=0)
            for i in range(12):
                make_preview(root, f"Token{i:011d}", "https://example.com/")
            telegram.handle_update(msg("/previews"))
            text, markup = sent[-1][1], sent[-1][2]
            self.assertIn("12 مورد", text)
            self.assertIn("صفحه 1 از 2", text)
            datas = [b["callback_data"] for b in self._buttons(markup)]
            self.assertIn("pv_page:1", datas)
            self.assertEqual(
                len([d for d in datas if d.startswith("pv_del:")]), 10)
            telegram.handle_update(callback("pv_page:1"))
            self.assertIn("صفحه 2 از 2", edits[-1][2])
            datas = [b["callback_data"]
                     for b in self._buttons(edits[-1][3])]
            self.assertEqual(
                len([d for d in datas if d.startswith("pv_del:1:")]), 2)


if __name__ == "__main__":
    unittest.main()
