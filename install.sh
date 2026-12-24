#!/usr/bin/env bash
# SiteCopyBot one-click installer — Linux / macOS / Termux (Android)
# Usage:  bash install.sh
set -u
cd "$(dirname "$0")" || exit 1

echo "🗿 SiteCopyBot installer"
echo "------------------------"

# --- find Python >= 3.10 ---------------------------------------------------
PY=""
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
            PY="$cand"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "❌ Python 3.10+ not found."
    if [ -n "${TERMUX_VERSION:-}" ] || [ -d /data/data/com.termux ]; then
        echo "   Termux: run this first, then run the installer again:"
        echo "   pkg update -y && pkg install -y python git"
    elif command -v apt-get >/dev/null 2>&1; then
        echo "   Debian/Ubuntu:  sudo apt-get install -y python3"
    elif command -v brew >/dev/null 2>&1; then
        echo "   macOS:  brew install python3"
    else
        echo "   Install Python 3.10+ from https://www.python.org/downloads/"
    fi
    exit 1
fi
echo "✅ Python: $($PY --version 2>&1) ($PY)"

# --- existing .env ----------------------------------------------------------
if [ -f .env ]; then
    printf "⚠️  .env already exists. Overwrite it? [y/N] "
    read -r answer
    case "$answer" in
        y|Y|yes|YES) ;;
        *)
            echo "Keeping existing .env."
            printf "Start the bot now? [y/N] "
            read -r start
            case "$start" in
                y|Y|yes|YES) exec "$PY" bot.py ;;
                *) echo "Later, run:  $PY bot.py" ;;
            esac
            exit 0
            ;;
    esac
fi

# --- ask token + admin id ---------------------------------------------------
echo ""
echo "1) Bot token: create a bot with @BotFather in Telegram (/newbot),"
echo "   it gives you a token like 123456789:AAE...  Never share it."
printf "   Paste your bot token: "
# hidden input when running on a real terminal
if [ -t 0 ]; then
    stty -echo 2>/dev/null
    read -r TOKEN
    stty echo 2>/dev/null
    echo ""
else
    read -r TOKEN
fi
TOKEN="$(printf '%s' "$TOKEN" | tr -d '[:space:]')"

case "$TOKEN" in
    *:*)
        case "${TOKEN%%:*}" in
            ''|*[!0-9]*)
                echo "❌ That token does not look right (it should start with digits, then a colon)."
                exit 1
                ;;
        esac
        ;;
    *)
        echo "❌ That token does not look right (it should look like 123456789:AAE...)."
        exit 1
        ;;
esac

echo ""
echo "2) Your numeric Telegram ID: send /start to @userinfobot, it replies with a number."
printf "   Your numeric ID: "
read -r ADMIN_ID
ADMIN_ID="$(printf '%s' "$ADMIN_ID" | tr -d '[:space:]')"
case "$ADMIN_ID" in
    ''|*[!0-9,]*)
        echo "❌ ID must be digits only (comma-separate several admins, e.g. 111111,222222)."
        exit 1
        ;;
esac

# --- write .env -------------------------------------------------------------
umask 077
cat > .env <<EOF
# SiteCopyBot config — keep this file private, never share the token.
BOT_TOKEN=$TOKEN
ADMIN_USER_IDS=$ADMIN_ID

# Safe defaults (edit if you know what you are doing)
PREVIEW_TTL_HOURS=2
DOWNLOAD_TTL_HOURS=24
DEFAULT_MAX_PAGES=1000
MAX_FILES=15000
MAX_TOTAL_MB=2048
MAX_FILE_MB=100
DOWNLOAD_WORKERS=8
DISK_RESERVE_MB=500
EOF
echo ""
echo "✅ .env written. Only you ($ADMIN_ID) can use this bot."
echo "⚠️  In Iran: keep your VPN ON while the bot runs, or it cannot reach Telegram."

printf "Start the bot now? [y/N] "
read -r start
case "$start" in
    y|Y|yes|YES)
        echo "Starting… you should see: [bot] @your_bot online"
        echo "Stop it any time with Ctrl+C. This window must stay open."
        exec "$PY" bot.py
        ;;
    *)
        echo "Later, run:  $PY bot.py"
        ;;
esac
