# Contributing

Thanks for helping make SiteCopyBot better! 🗿

## Ground rules
- **Stdlib only.** No third-party dependencies — the bot must run on cheap shared hosting with nothing but Python 3.10+.
- **Admin-only stays.** No multi-user/subscription features; this is a personal tool.
- **Never log or echo secrets.** Tokens, passwords, OTP codes and cookies must never reach logs, messages, disk (except cookies in `data/cookies.json`, mode 0600) or tests.
- **Responsible use.** Features must serve copying/migrating sites you own or have permission to copy.

## Workflow
1. Fork, branch, code.
2. Add/adjust tests — every behavior change needs a test.
3. Run the suite: `python3 -m unittest discover -p "test_*.py"` (all green).
4. Open a PR describing what and why.

## Style
- Persian user-facing bot messages, English code/comments.
- Keep functions small, prefer the existing patterns in `bot.py`.
