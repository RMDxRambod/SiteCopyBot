#!/bin/bash
# SiteCopyBot watchdog: start the bot if it is not running.
# Called every minute by cron; never starts a second copy.
cd "$(dirname "$0")/.." || exit 1

[ -f .env ] || exit 0
grep -q '^BOT_TOKEN=.\+' .env || exit 0

if pgrep -f "bot.py" >/dev/null 2>&1; then
  exit 0
fi

# Serialize concurrent watchdog runs (cron + setup page).
if command -v flock >/dev/null 2>&1; then
  exec 9>.watchdog.lock
  flock -n 9 || exit 0
  if pgrep -f "bot.py" >/dev/null 2>&1; then
    exit 0
  fi
fi

PYTHON="$(command -v python3 || command -v python)"
[ -n "$PYTHON" ] || exit 1

# Keep the log from growing forever.
if [ -f bot.log ] && [ "$(stat -c%s bot.log 2>/dev/null || echo 0)" -gt 5242880 ]; then
  tail -c 1048576 bot.log > bot.log.tmp && mv bot.log.tmp bot.log
fi

nohup "$PYTHON" -u "$PWD/bot.py" >> bot.log 2>&1 &
exit 0
