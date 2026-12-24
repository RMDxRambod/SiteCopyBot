# Changelog

## v4.3.1
- WordPress theme export fully audited: proper enqueue of site CSS/JS, menus, Loop templates (index/page/single/404), no duplicate title/charset, fixed asset-path rewriting (srcset/inline url), screenshot, expanded in-theme README + docs/wordpress-fa.md guide.

## v4.3.0
- Exhaustive caps: 1000 pages default / 5000 hard cap, 15000 files, 2 GB total, 100 MB per file, 100 subdomains.
- Parallel asset downloads (8 workers, `DOWNLOAD_WORKERS`).
- Disk-space guard so a huge copy never fills the host.
- Preview manager: `/previews` list + delete one/all from the host.
- Legacy `.env` caps auto-upgrade to new defaults; page-first crawl so assets never starve pages.
- Hidden/honeypot form fields ignored; JS/API (JSON) login incl. SMS OTP; method-choice buttons when a site offers both OTP and password.

## v4.2.0
- Subdomain crawling (`_subdomains/<host>/`), sitemap/robots/feed/iframe/download discovery, per-host report, progress updates.
- Mobile-number usernames, SMS OTP login, password + 2FA.
- Login cookie on a subdomain also applies to the parent domain.

## v4.1.0
- Auto-login: `/login <url>` fills the real login form (CSRF, WordPress) and stores the session cookie.

## v4.0.0
- Admin-only lock, cookie-authenticated copying, crawl controls, junk stripping, cleaner output, WordPress-theme and React exports, large-ZIP download links, site-change monitor, SEO/speed report.

## v3.0.0
- Whole-site multi-page copy, dynamic asset discovery, Persian button menu, history, scheduled backups, screenshots + SPA rendering when Chrome exists, FTP upload, WordPress backup handling.

## v1.0.0
- Single-page mirror: `/copy <url>` → source ZIP + temporary preview.
