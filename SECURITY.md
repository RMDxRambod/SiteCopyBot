# Security Policy

## Reporting
Found a security issue? Please open a GitHub issue **without** including any
real token, password, cookie or OTP code — or contact the maintainer privately
if the issue is sensitive. Never paste secrets into issues, PRs or logs.

## How SiteCopyBot handles credentials
- **Bot token** lives only in `.env` on your host (gitignored). Never send it in chat.
- **Admin-only:** only numeric Telegram IDs in `ADMIN_USER_IDS` can use the bot.
  If unset, nobody can (except `/myid` to find your own ID).
- **Login passwords / OTP codes** are kept in memory only for the login attempt,
  never written to disk or logs, and never echoed back. Delete those Telegram
  messages after use anyway.
- **Session cookies** are stored in `data/cookies.json` (mode 0600) on your own
  host and only sent to the matching domain and its subdomains.
- **FTP / WordPress DB credentials** belong in `.env` on the host only.
- **SSRF guard:** only public http/https URLs on ports 80/443 are fetched;
  redirects are re-validated hop by hop.
- **Preview safety:** copied pages are served with forms disabled and `noindex`,
  so a preview can never collect credentials; executable uploads are renamed.
- **Honeypot awareness:** hidden form fields are never filled with credentials.
