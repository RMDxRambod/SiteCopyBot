import re
import unittest
from pathlib import Path

import bot


class HelpTextTests(unittest.TestCase):
    def test_every_command_in_help_or_hidden(self):
        for cmd in bot.COMMANDS:
            if cmd in bot.HIDDEN_COMMANDS:
                continue
            self.assertIn(cmd, bot.HELP_TEXT, f"{cmd} missing from HELP_TEXT")

    def test_commands_match_dispatcher(self):
        src = Path(bot.__file__).read_text(encoding="utf-8")
        handled = set(re.findall(r'command (?:==|in) \(?"(/[\w]+)"', src))
        handled |= set(re.findall(r'\("(/\w+)", "(/\w+)"\)', src)[0]) if False else set()
        for a, b in re.findall(r'command in \("(/\w+)", "(/\w+)"\)', src):
            handled |= {a, b}
        handled |= set(re.findall(r'"(/copy\w*)"', src))
        self.assertEqual(set(bot.COMMANDS), handled)

    def test_help_grouped_and_short(self):
        for heading in ("شروع سریع", "کپی سایت", "سایت لاگین‌دار",
                        "فایل‌ها و پیش‌نمایش", "ابزارها"):
            self.assertIn(heading, bot.HELP_TEXT)
        self.assertLess(len(bot.HELP_TEXT), 2200)

    def test_start_text_short(self):
        self.assertLessEqual(bot.START_TEXT.count("\n"), 2)

    def test_menu_main_actions_first(self):
        rows = bot.main_menu_markup()["inline_keyboard"]
        self.assertEqual(rows[0][0]["callback_data"], "menu:copyall")
        self.assertEqual(rows[-1][0]["callback_data"], "menu:resume")
        self.assertEqual(rows[-1][-1]["callback_data"], "menu:help")


if __name__ == "__main__":
    unittest.main()
