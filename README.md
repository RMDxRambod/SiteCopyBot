<div align="center">

<img src="docs/banner.svg" alt="SiteCopyBot" width="100%">

# 🗿 SiteCopyBot

**Send a URL. Get the whole site back — source ZIP + live preview. From Telegram.**

A personal, admin-only Telegram bot that mirrors websites for migration:
every page, every subdomain, every asset — *all the way*. 🔥

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](#quick-start)
[![Dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib%20only)-brightgreen)](#quick-start)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-274%20passing-brightgreen)](#tests)

**[فارسی](README-fa.md)** · English

</div>

---

## 🚀 New here? Start here

Never programmed before? No problem:
**[the absolute-beginner guide](docs/START-HERE-fa.md)** (Persian, click-by-click
for Windows / Termux / cPanel, with a troubleshooting table) takes you to your
first copy.

One-click install — it asks for your token + ID, writes `.env` and starts the bot:

```bash
# Linux / macOS / Termux
bash install.sh
```

```bat
:: Windows — or just double-click install.bat
install.bat
```

⚠️ In Iran, on a computer or phone the **VPN must stay ON** or the bot cannot
reach Telegram. On a foreign host/VPS no VPN is needed.

---

## ⚡ Why

You designed a site, the client changes hosts, and now you need the front-end
back — fast. SiteCopyBot crawls the site like a browser, rewrites every link
to local paths, and hands you a ready-to-host ZIP plus a temporary preview
link, without leaving Telegram.

## 🔥 Features

| | Feature |
|---|---|
| 🌐 | **Whole-site copy** — multi-page crawl with sitemap, robots.txt, RSS feeds, pagination, hreflang/canonical, same-domain iframes and downloadable files |
| 🕸️ | **Subdomains included** — `shop.`, `blog.`, `login.`… each in `_subdomains/<host>/`, cross-links rewritten both ways |
| 🚀 | **No caps** — unlimited pages/files/size/subdomains, parallel downloads (8 workers), preflight disk report before downloading |
| 🔐 | **Auto-login** — fills the real login form (CSRF + WordPress aware), mobile-number usernames, **SMS OTP**, password + 2FA, JS/API JSON logins |
| 🍪 | **Cookie mode** — paste a session cookie for login-walled sites |
| 🕵️ | **Honeypot-proof** — hidden form fields are never filled; method-choice buttons when a site offers both OTP and password |
| 🧹 | **Cleaner output** — chat widgets/ads/trackers stripped, duplicate files merged |
| 📦 | **Exports** — source ZIP (download link when >20 MB), WordPress theme skeleton, React/Vite project |
| 👁️ | **Temporary preview** — forms disabled + `noindex`; list/delete previews from the bot |
| 📅 | **Scheduled backups** + 🔔 **site-change monitor** with auto re-copy |
| 📊 | **SEO/speed report** inside every ZIP |
| 🛡️ | **Admin-only, SSRF-guarded, disk-space guard** — runs safely on cheap shared hosting |
| 🐍 | **Zero dependencies** — pure Python 3.10+ standard library, one file |

## 🧭 How it works

```mermaid
flowchart TD
    A[📱 You: /copyall example.com] --> B[🤖 SiteCopyBot]
    B --> C{Login needed?}
    C -->|/login or /cookies| D[🔐 Session cookie stored on your host]
    C -->|public site| E
    D --> E[🕸️ Crawl pages + subdomains<br/>sitemap · robots · feeds · links]
    E --> F[🚀 Parallel asset download<br/>CSS · JS · images · fonts · files]
    F --> G[🧹 Strip junk · dedupe · rewrite links]
    G --> H[📦 Source ZIP]
    G --> I[👁️ Temporary preview link]
    H --> A
    I --> A
```

## 🚀 Quick start

First create your bot (same for every method below):

1. Create a bot with [@BotFather](https://t.me/BotFather) (`/newbot`) and get its token. **Never send the token in chat.**
2. You need your numeric Telegram ID: message [@userinfobot](https://t.me/userinfobot), or send `/myid` to your own bot after the first run.

No `pip install` — there is nothing to install. 🗿

### 💻 Local (Windows / macOS / Linux)

1. Install Python **3.10+** from [python.org](https://www.python.org/downloads/) (Windows: tick **Add python.exe to PATH**). Check with `python --version`.
2. Clone and create your config:

   ```bash
   git clone https://github.com/RMDxRambod/SiteCopyBot.git
   cd SiteCopyBot
   cp .env.example .env
   ```

   Windows (PowerShell):

   ```powershell
   git clone https://github.com/RMDxRambod/SiteCopyBot.git
   cd SiteCopyBot
   copy .env.example .env
   notepad .env
   ```

3. Fill in `.env`:

   ```ini
   BOT_TOKEN=your-botfather-token
   ADMIN_USER_IDS=your-numeric-telegram-id
   ```

4. Run it and send `/start` to your bot:

   ```bash
   python bot.py
   ```

Local notes:

> ⚠️ **In Iran, keep your VPN ON.** Telegram is filtered there, so when running locally or on Termux your VPN must be on or the bot cannot reach Telegram and won't respond. The target site must also be reachable from that same connection. On a foreign host/VPS no VPN is needed.

- The bot lives while the terminal is open. For always-on on a Linux server use `screen`/`tmux` or a small systemd service.
- **Preview:** the bot has a built-in preview server (`PREVIEW_PORT`, default 8080), but on a home computer the preview link isn't reachable from outside (no public IP). The source ZIP is always delivered via Telegram; for a shareable preview link run the bot on a host/VPS and set `PREVIEW_DIR` + `PREVIEW_BASE_URL` (see cPanel below).
- Copies are unlimited and use your own disk locally; before asset downloads the bot reports estimated size vs free space (preflight) and stops if it cannot fit. The disk guard (`DISK_RESERVE_MB`, default 500) always keeps that much free; `0` disables it.

### 📱 Termux (Android)

It runs on your phone too — great for copying and getting the ZIP:

```bash
pkg update && pkg upgrade
pkg install python git
git clone https://github.com/RMDxRambod/SiteCopyBot.git
cd SiteCopyBot
cp .env.example .env
nano .env
```

Fill `BOT_TOKEN` and `ADMIN_USER_IDS` in `nano`, save with `Ctrl+O`, exit with `Ctrl+X`, then:

```bash
termux-wake-lock
python bot.py
```

Termux notes:

> ⚠️ **In Iran, keep the phone's VPN ON** — Telegram is filtered, so without it the bot on your phone can't reach Telegram. The target site must be reachable from that connection too.

- `termux-wake-lock` stops Android from sleeping the bot mid-copy. Also disable **battery optimization** for Termux in phone settings, or Android will kill the process.
- Background run: `nohup python bot.py > bot.log 2>&1 &`, watch with `tail -f bot.log`.
- **Preview doesn't work on a phone:** no public IP, so the preview link can't be opened from outside. The ZIP arrives via Telegram; live preview needs a host/VPS.
- Copies are unlimited and eat phone storage; the preflight report warns before downloading. Set an explicit cap in `.env` if space is tight (e.g. `MAX_TOTAL_MB=500`).
- Run `termux-setup-storage` once if you want to browse files in phone storage; the bot itself doesn't need it.

### Shared hosting (cPanel)

1. Upload the files to a folder **outside** `public_html` (e.g. `~/SiteCopyBot/`).
2. Create `.env` there (see above) and set preview paths:
   ```ini
   PREVIEW_DIR=/home/USERNAME/public_html/sitecopy-previews
   PREVIEW_BASE_URL=https://example.com/sitecopy-previews
   ```
3. Add a cron job every minute so the bot stays alive:
   ```
   * * * * * /bin/bash /home/USERNAME/SiteCopyBot/deploy/watchdog.sh >/dev/null 2>&1
   ```
4. Send `/start` to your bot. Done.

> Screenshots and React/Vue rendering need a headless Chrome on the host
> (`CHROME_BIN`); shared hosting usually doesn't have one — copying, ZIP and
> preview work fine without it.

## 🎮 Commands

| Command | What it does |
|---|---|
| `/copy <url>` | Copy one page + source ZIP + preview |
| `/copyall <url> [pages]` | Copy the whole site incl. subdomains (unlimited; optional number limits pages) |
| `/copyall <url> 50 depth=2 exclude=/blog/*` | Crawl controls (`no-strip`, `no-optimize`, `no-clean` too) |
| `/copyjs <url>` | Render SPA (React/Vue) with headless Chrome, then copy |
| `/login <login-url>` | Auto-login (password / mobile / SMS OTP / 2FA), then copy behind the login |
| `/cookies <domain>` | Store a session cookie manually |
| `/previews` | List/delete temporary previews on the host |
| `/history` | Past copies, re-copy with one tap |
| `/schedule`, `/schedules` | Daily/weekly scheduled backups |
| `/watch <url>`, `/watches` | Monitor a site for changes (optional auto re-copy) |
| `/proxy` | Manual/auto free-proxy status (masked) |
| `/myid`, `/menu`, `/help`, `/cancel` | Your Telegram ID, menu, help, abort current flow |
- `/resume` — resume an interrupted copy after cancel/restart (downloaded files are kept)

## ⚙️ Configuration (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `BOT_TOKEN` | — | BotFather token (required) |
| `ADMIN_USER_IDS` | — | Comma-separated admin Telegram IDs (required; empty = nobody) |
| `DEFAULT_MAX_PAGES` | `0` (unlimited) | Pages per whole-site copy; positive value = explicit cap |
| `MAX_FILES` | `0` (unlimited) | Max files per copy |
| `MAX_TOTAL_MB` | `0` (unlimited) | Max total size per copy |
| `MAX_FILE_MB` | `0` (unlimited) | Max single file size |
| `MAX_ASSET_QUEUE` / `MAX_SUBDOMAINS` | `0` (unlimited) | Queued assets / subdomains per copy |
| `DOWNLOAD_WORKERS` | `32` | Max parallel asset downloads per host (1–64); concurrency adapts automatically (starts 12/host, AIMD); retryable files rotate and retry until they land (only permanent 404/410 drop); live status at `<PREVIEW_BASE_URL>/_status.json` |
| `PAGE_WORKERS` | `12` | Parallel page crawl workers (1–64) |
| `DISK_RESERVE_MB` | `500` | Free disk space always kept on the host (`0` disables the guard) |
| `PREFLIGHT_TIMEOUT_SECONDS` | `10` | Time budget for the pre-download size estimate (sampled HEADs, hard cap 10s — never stalls the copy) |
| `PREVIEW_TTL_HOURS` | `2` | Temporary preview lifetime |
| `DOWNLOAD_TTL_HOURS` | `24` | Large-ZIP download link lifetime |
| `PREVIEW_DIR` / `PREVIEW_BASE_URL` | — | Serve previews from a public folder (cPanel) |
| `PREVIEW_PORT` | `8080` | Built-in preview server port (VPS) |
| `AUTO_PROXY` | on-block | Auto free-proxy pool: empty = only when origin blocks host IP, `1` = always, `0` = off; never used with login cookies |
| `PROXY_TG_CHANNELS` | freeproxysocks5,proxy_lists,mtproxy_lists | Telegram public channels scraped (t.me/s) for SOCKS candidates in auto-proxy pool; `none` disables |
| `PROXY_URL` | — | Optional proxy for **site fetching only** (never Telegram): `socks5://[user:pass@]host:port` or `http://[user:pass@]host:port` — use when the origin blocks the host IP; set in `.env` only, restart after changing |
| `CHROME_BIN` | — | Headless Chrome for screenshots/SPA rendering |
| `FTP_*` | — | Optional direct upload to a destination host |
| `WP_DB_*` | — | Optional WordPress DB import from backup ZIPs |

Full annotated template: [`.env.example`](.env.example).

🎨 **WordPress theme export:** step-by-step Persian guide for classmates — [docs/wordpress-fa.md](docs/wordpress-fa.md) (install, menus, Loop, WooCommerce, RTL, common errors).

## 📤 Direct upload to destination host (FTP)

Destination credentials live **only** in `.env` on the bot's host, never in chat:

```ini
FTP_HOST=ftp.example.com
FTP_PORT=21
FTP_USER=username
FTP_PASS=password
FTP_REMOTE_DIR=public_html
FTP_TLS=1
```

When set, an "upload to destination host" button appears after every copy (and
after a WordPress backup check). Copy files stay on the bot host for
`JOB_TTL_HOURS` (default 6) so the button works, then are cleaned up.

## 🔄 WordPress migration

Send a WordPress backup ZIP to the bot. It inspects it (WordPress version,
themes, plugins, database `.sql`, wp-config) and reports what's left to do.

- **Telegram cap:** bots can't download files over ~**20 MB**; upload big
  backups straight to the host instead.
- With FTP configured, you get an upload button for the WordPress files.
- DB import is automatic only when all `WP_DB_HOST/NAME/USER/PASS` are set in
  `.env`, a `.sql` is in the backup, and a `mysql` client exists on the host
  (then `wp-config.php` is generated too). Otherwise the bot lists the exact
  manual steps.
- Backup PHP files are never executed or previewed on the bot host.

## ❓ FAQ / Limitations

**Can it copy the back-end (PHP, database)?**
No — and nothing can from a public URL. Only what a browser sees:
HTML/CSS/JS/images/fonts/files. For a dynamic site, export files + database
from the old host; the bot can then help with WordPress backup ZIPs.

**The site has a captcha / heavy JS login.**
Auto-login covers HTML forms and common JSON APIs (incl. SMS OTP). Captcha or
undiscoverable SPA logins need manual cookie mode (`/cookies`).

**A subdomain wasn't copied.**
Subdomains are discovered from links/sitemaps/feeds inside the site. A
subdomain nothing links to can't be found — copy it directly once.

**Is it safe to run?**
Admin-only, SSRF-guarded (public http/https, ports 80/443, redirects
re-validated), previews have forms disabled, credentials are never stored or
logged. See [SECURITY.md](SECURITY.md).

**Responsible use:** only copy sites you own or have permission to
copy/migrate. This is a migration tool, not a scraper for other people's work.

## 🧪 Tests

274 offline tests (fixtures only, no network):

```bash
python3 -m unittest discover -p "test_*.py"
```

CI runs them on every push/PR (Python 3.11 + 3.12).

## 🗺️ Roadmap

- [ ] Resume interrupted copies instead of restarting
- [ ] More login API shapes (GraphQL auth, OAuth buttons)
- [ ] Optional headless-browser rendering on shared hosting
- [ ] English bot UI toggle (currently Persian)

## 🤝 Contributing

PRs welcome — stdlib only, tests required, secrets never logged.
See [CONTRIBUTING.md](CONTRIBUTING.md).

## 📄 License

[MIT](LICENSE) © 2026 Rambod — use it, fork it, ship it. 🗿🔥
