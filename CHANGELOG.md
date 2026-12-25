# Changelog

## v4.6.5
- **Dynamic-import root fix (animations, proven live)**: CSP was already gone and every local ref returned 200, yet particle morph/spine/gameplay video stayed dead. Cause: `import("/assets/scene.js")` inside `assets/landing.js` was rewritten to `__SITECOPY_BASE__+"assets/scene.js"`; dynamic import resolves against the MODULE file, not the page, producing `assets/assets/scene.js` (404, verified live). Dynamic imports now get a literal module-relative specifier like static imports.
- **Subdomain seeding from inline config**: a subdomain root that only appears in inline config JSON (e.g. `links.cloud`) had no anchor and was never crawled (293 vs 598 pages). Page-like absolute same-site URLs in HTML now seed the crawl; asset/API URLs stay filtered.
- 319 tests.

## v4.6.4
- **CSP hash root fix (animations)**: a mirrored page's CSP meta pins sha256 hashes of the original inline scripts; rewriting an inline config script (e.g. `window.SHELTER_CONFIG` with spine/particle/gameplay-video assets) invalidated its hash, so the browser silently blocked it — morph/spine/video fell back to fade/black even though every file existed (verified by hashing live preview inline scripts vs its CSP). Enforcing CSP meta is now dropped in the copy (report-only kept); SRI `integrity` attributes are stripped for the same reason.
- 316 tests.

## v4.6.3
- **Telegram proxy sources**: auto-proxy finder also scrapes public Telegram channels (`t.me/s/<channel>`, default freeproxysocks5/proxy_lists/mtproxy_lists, `PROXY_TG_CHANNELS` env, `none` disables), parsing ip:port and t.me/socks links; candidates tested vs target like list candidates. Curl fallback for list fetching.
- 313 tests.

## v4.6.2
- **Animation/preview comparison fix**: compared live sheltertm preview vs original asset-by-asset (HTML, landing/scene/emblem/chunks, config, globe/spine/gameplay media all present). Real breakages found: asset URLs inside `<script type="application/json">` / `ld+json` blocks were rewritten to JS expressions, making the JSON invalid for config parsers; and `"/chat/widget.js?v=" + V` lost its `?v=` query, concatenating the version onto the filename (404). JSON blocks now get plain relative strings, queries are preserved.
- 310 tests.

## v4.6.1
- **Mid-copy proxy rotation**: `/proxy rotate` and a «🔄 عوض کن پروکسی رو» button on the progress message force-rotate the auto free proxy immediately (single-flight, pooled connections dropped, progress message updated); 5 proxy timeouts within 60s auto-rotate without waiting for the stall watchdog.
- **Your own proxy in-bot**: `/proxy set` (admin-only) prompts for socks5/socks4/http URL, tests it, stores it host-side in `data/manual_proxy.txt` (0600, password masked, never echoed/logged; user told to delete the message if it contained a password), `/proxy clear` removes it. Manual proxy takes priority immediately, even mid-copy.
- 306 tests.

## v4.6.0
- **Bulk stall root fix**: live 5045 files done, 573 left, counter frozen — tail mode exited above 64 remaining, so route-exhaustion never fired for a large failing bulk (API/query variants + external media retrying forever). Ledger exhaustion now applies in bulk too; external non-site media is lower priority with a shorter ledger, site-domain files keep the full ledger and are listed + resumable, never dropped silently.
- **API/query dedupe**: variants differing only by volatile params, order, fragment, host case or default port are one asset.
- **Progress breakdown**: remaining by site/external, top hosts/types and last error in the progress message and `_status.json`.
- 298 tests.

## v4.5.9
- **Preview runtime fidelity**: sheltertm preview sections (menu overlay, hero particles, game list) stayed blank/broken because runtime JS fetched root-relative API URLs (`/wp-json/...`, `admin-ajax.php`) that 404 under the preview sub-path, and dynamically-set media srcs were never rerouted. Now API endpoints found in HTML/JS/JSON/data-* are downloaded as local copies, JS API strings are rewritten, static ES imports get literal relative specifiers, embedded media inside Elementor-style `data-settings` JSON is rewritten, and every page gets a runtime shim: fetch/XHR reroute same-origin requests to local copies and replay downloaded API JSON, non-replayable API POSTs stub to empty JSON instead of hanging, WebSocket stubs gracefully, and a MutationObserver rewrites dynamically-set src/poster/data-video attributes. The shim never contacts the original site.
- **Junk stripper safety**: only known tracker/chat hosts are removed (a site's own `/js/analytics.js`/`chat-widget.js` survives), inline site config (`ajaxurl`, Elementor, GSAP) is never deleted, and large sections whose class merely mentions chat are kept.
- 295 tests.

## v4.5.8
- **Preview media/animation completeness**: live sheltertm copy (5051 files) still missed films/animations in preview. Causes: cleanup deleted runtime-loaded media/code/data with no textual reference; Elementor-style JSON in `data-settings` and custom-element `src` (lottie-player) were never collected; JS template/concatenated absolute media refs were skipped; `.ogg/.mov/.m4v/.lottie/.riv/.glb/.vtt/.m3u8/.mpd` were unknown extensions; Lottie/JSON/HLS files were not scanned for their own media. All fixed; CSS `image-set()` quoted refs collected too.
- 290 tests.

## v4.5.7
- **Finalize progress phases**: after the file tail exhausted, the progress message froze at the files phase while link-rewriting, cleanup, image optimizing, zipping, preview copying and result delivery ran silently for minutes. Now each phase edits the same message with a real percent grounded in counted files/bytes (zip and preview by bytes + files, rewrite/cleanup/optimize by files, download-link copy by bytes; direct Telegram send shows phase + size with no invented %). A heartbeat re-edits at least every 10s even when no counter moves, and `_status.json` carries the same phase + `finalize_done/total/percent`.
- 286 tests.

## v4.5.6
- **Root tail-stall fix**: live twice a copy froze at ~5049 files with 6 left, timer rising, counter frozen forever. Cause: any non-permanent error (403 via a free proxy, SSL failure, slow-drip) requeued unlimited with no per-file ledger, no route tracking and no finish condition, so deterministically-failing files looped forever, unlisted. Now tail mode (few files left or 45s no progress) runs all remaining files in parallel on fresh connections, rotates the route after 30s without progress, and ledgers each file's attempts + distinct routes + last error; after exhausting distinct routes (≥4 routes and ≥8 attempts, or 16 attempts on a single route) the file is listed as failed and the copy finishes — `/resume` requeues exactly those files with a fresh ledger. Not a time cap: slow-but-progressing files are never dropped.
- **Tail visibility**: progress message and `_status.json` name the remaining host/file with attempts, route count and last error instead of a frozen counter.
- **Bounded attempts**: curl fallback hard-bounded (600s, `--speed-limit 8192 --speed-time 15`; was 3600s at >1KB/s trickle).
- 278 tests.

## v4.5.5
- **Overnight audit fixes**: proxy thundering-herd guard (`rotate_auto_proxy(expected_identity)` no-op when already rotated, single-flight proxy search, initial-retry deadline + rotation cap); tail-stall counts in-flight files, stamps rotation after the search, progress counts unique files (redirect aliases once), terminal failures count as progress, stall clock resets at download start; `AUTO_PROXY=off` clears the pool and `get_proxy()` respects the mode.
- **Resume safety**: copy-job errors no longer delete a job with a checkpoint (kept resumable with a `/resume` message); snapshots include in-flight asset URLs and restore requeues them; asset mapping/hash commit only after an atomic temp+replace write (rollback on error, collision-suffix loop); single-page `_pages_tmp` spool removed from output/zip/preview; `save_job_state` uses a unique tmp file + lock.
- **Credential/SSRF hardening**: Cookie/Authorization stripped on cross-host redirects (fetch, HEAD, curl, login follow); login never uses an auto free proxy (manual `PROXY_URL` only); cross-host login form actions and GET password forms rejected with a Persian message; cookie clear removes exact+parent; login cookies never stored on public suffixes (github.io/blogspot.com/...); Bearer prefix fixed in the HEAD fetcher; auto-proxy candidates reject private/loopback/link-local/CGNAT IPs (`is_global`); WordPress theme PHP escapes body class and asset paths; API `success:false`/`ok:false` is failure despite cookie changes.
- **Preflight/limiter**: a known lower-bound size that already exceeds free space blocks even with unknown sizes (unknowns alone still never block); AdaptiveLimiter failure resets the success streak; idle scheduler respects Retry-After/429/503 backoff instead of hot-looping.
- 274 tests.

## v4.5.4
- **Resume/checkpoint**: copy jobs persist state to `data/jobs/<id>/state.json` periodically and on cancel (source, pages, asset queue done/remaining, failures). `/cancel` now really stops the job and offers «▶️ ادامه کپی» / «📦 همینا رو زیپ کن»; `/resume` (and the menu button) continues the same job after cancel or bot restart, downloading only remaining files, then finalizes preview+zip with ALL files. Partial finalize zips what was downloaded. Resumable jobs are never auto-deleted by cleanup.
- **Tail stall**: 60s without progress rotates the auto proxy (or activates the pool) automatically.
- 240 tests.

## v4.5.3
- **Proxy-first on Connection refused**: when the origin refuses the host IP at copy start, the bot now goes **straight to the auto free-proxy search** — the progress message switches immediately to «🔎 دارم پروکسی سالم پیدا می‌کنم…» (wired through a context var so activation deep inside `fetch_url` also shows it) — instead of sitting in direct backoff («تلاش 5، حدود 30 ثانیه دیگه»). Direct retry with backoff only runs if **no working proxy was found**. Failed proxy searches are negative-cached for 120s per host so retry attempts don't each re-run a ~60s search; an already-active proxy rotates before any new search.
- **Root cause**: a stored login cookie (saved under the parent domain, e.g. from `user.example.com`) blanket-disabled auto-proxy for the whole site, so a blocked IP never triggered the pool. Login sessions no longer disable it: credentialed requests still bypass free proxies, but on refusal the fetcher activates the pool and retries **publicly without credentials**; once the proxy is active, page/asset/HEAD fetches drop the login header instead of leaking it.
- 237 tests.

## v4.5.2
- **Auto free-proxy pool**: when the origin refuses/blocks the host IP (or `AUTO_PROXY=1` always; `AUTO_PROXY=0` off; default on-block only), the bot finds a working free proxy itself — user-supplied seed proxies first, then public SOCKS5/SOCKS4 lists (ProxyScrape + proxygenerator Stable), parallel-tested against the target host:443 with TLS verification (60s cap, fastest wins, 30min cache), progress «🔎 دارم پروکسی سالم پیدا می‌کنم…», and rotates to the next proxy on failure/refusal mid-copy. SOCKS4/SOCKS4a support added (`socks4://`, curl `socks4a`). **Login cookies/Authorization NEVER go through a free proxy** (credentialed requests bypass it; copies with a login session for the target disable auto-proxy). Manual `PROXY_URL` still wins; `/proxy` shows auto mode + current masked proxy.
- 231 tests.

## v4.5.1
- **Proxy support (`PROXY_URL`)**: optional proxy for **site fetching only** (Telegram never uses it), set in `.env` only — `socks5://[user:pass@]host:port` (stdlib SOCKS5 handshake, domain-name CONNECT = remote DNS) or `http://[user:pass@]host:port` (HTTP CONNECT tunnel). Covers pooled page/asset downloads, preflight HEAD, auto-login, the curl fallback (`--proxy` via 0600 config, never argv) and headless Chrome (`--proxy-server`, host:port only). For when the origin blocks/rate-limits the host IP («کانفیگ بدیم به سایت؟»). The proxy is user-configured/trusted; target URLs are still SSRF-validated (public http/https, ports 80/443) on every hop, and TLS still verifies against the real site. New `/proxy` command shows masked status (password never echoed); changing the proxy is `.env` + restart only.
- 223 tests.

## v4.5.0
- **Connection-refused resilience (errno 111)**: after heavy crawling the origin temporarily refused the host IP and the copy died at start («اتصال به سایت نشد: [Errno 111] Connection refused»). Refusal is now classified retryable/congestion everywhere (errno 111, `ConnectionRefusedError`, curl `(7) Failed to connect`), rotates all TLS profiles (default/TLS1.2/legacy), falls back to host curl, and the **initial page retries with backoff for ~2.5 minutes** (2s→60s) while the progress message shows «⏳ سایت موقتاً وصل نمی‌شه، دوباره تلاش می‌کنم…». Only after every path fails does it report a clear Persian error explaining the site is temporarily blocking the host and to retry in a few minutes. Permanent errors (404 etc.) are not retried.
- 213 tests.

## v4.4.9
- **Preflight stall fix**: after the page phase the copy froze for minutes HEAD-ing ~4867 assets for the size estimate (602 pages done, progress message frozen) — the old pool exit awaited every slow HEAD even past the deadline. Preflight now has a **hard 10s cap** (config/env clamped, running HEADs abandoned via `shutdown(wait=False, cancel_futures=True)`), HEADs at most **300 sampled assets** and extrapolates, per-HEAD timeout 3s with **no retries**, heartbeat progress («🔎 مرحله برآورد حجم» + elapsed, `_status.json` phase=`preflight`), and an incomplete/unknown estimate **never blocks** the copy (in-download disk guard is the backstop); only a complete estimate that cannot fit stops early.
- 204 tests.

## v4.4.8
- **Stale pooled-connection fix (`Request-sent`)**: a keep-alive connection left in a bad state made `http.client` raise `CannotSendRequest("Request-sent")` / `ResponseNotReady` / `ImproperConnectionState` on the next request; it was not classified as stale and the broken connection stayed in the pool, so every retry reused it and the copy died at start («اتصال به سایت نشد: Request-sent»). Those state errors now discard the pooled connection and retry on a fresh socket (all pooled paths: pages, assets, preflight HEAD), are classified as congestion/retryable everywhere, and any pooled-request error drops the connection so upper retries never reuse a broken one. Login path also wraps `http.client` state errors as retryable connection errors.
- 199 tests.

## v4.4.7
- **Tail rotation, NO give-up**: retryable asset errors (429/5xx, timeouts, resets, stalls, dead/slow hosts) rotate back into the queue and retry **unlimited** times until the file lands — there is no per-asset deadline dropping files. Only permanent HTTP errors (404/410 and friends) are dropped, and every one is listed in `_site-copy-info.txt`. Hung attempts abort fast (15s connect/headers, 10s no-bytes stall, slow-drip throughput abort; curl `--speed-limit/--speed-time`), in-worker fetch attempts 5 -> 3, and the scheduler never sits idle while retryable files remain (earliest delayed batch rotates in immediately). Fixes the live tail stall (4522 done, 719 left, size stuck 10+ min).
- **Heartbeat + live status JSON**: progress updates at least every 30s with elapsed time even when no file completes, and the bot atomically writes `<preview_dir>/_status.json` (version, state, phase, source host only, pages/files done/remaining, bytes, failures, elapsed, `updated_at`, `last_progress_at`) on progress + heartbeat — monitor a copy by fetching `<preview_base_url>/_status.json`, no cPanel needed.
- 192 tests.

## v4.4.6
- **Adaptive speed (AIMD)**: asset concurrency is now per-host and adaptive instead of fixed 32 workers — starts at 12/host, halves on 429/503/connection-reset, and additively increases after a window of successes up to the `DOWNLOAD_WORKERS` cap (default 32). Subdomains adapt independently. Congested assets go to a delayed requeue heap (max 8, honoring `Retry-After`) instead of sleeping in a worker and blocking the pool; fetch backoff is shorter (0.25s doubling, cap 2s) and honors `Retry-After`. Page crawl workers default 16 -> 12. Progress messages now label the phase (📄 pages / 📦 files). Fixes the v4.4.5 crawl where 32 workers triggered rate-limiting and retry sleeps stalled the asset phase (604 done, 3491 left).
- 184 tests.

## v4.4.5
- **Rate-limit regression fix**: v4.4.3's 32 parallel download workers made rate-limiting hosts answer 429/5xx or reset connections, and every such asset was dropped permanently (live copy: 4147 failures vs 1014 before, files 4664 -> 1687). Fetches now retry transient statuses (408/425/429/500/502/503/504) and connection errors with backoff+jitter (5 attempts), and rate-limited assets requeue up to 3 times after a worker cooldown, adaptively lowering concurrency instead of losing files.
- 175 tests.

## v4.4.4
- **Help/menu redesign (Persian)**: `/start` is a short welcome; `/help` is grouped by category (quick start, copy, login/cookies, files/previews, tools) with one-line descriptions and examples instead of a wall of text. Menu buttons reordered: main copy actions first, then history/previews, login/cookies, monitor/backup, help. A test guarantees every handled command appears in help (or is explicitly hidden).
- 171 tests.

## v4.4.3
- **Max speed**: pages now crawl in parallel (`PAGE_WORKERS`, default 16; sitemap/feed discovery is parallel too, page cap counts in-flight pages so it stays exact), asset downloads default to 32 workers (`DOWNLOAD_WORKERS`, up to 64), preflight HEADs default to 32 workers. Old explicit `.env` worker defaults (8/16) migrate up automatically.
- **Keep-alive connections**: fetches and preflight HEADs reuse per-thread pooled HTTP(S) connections instead of a fresh TCP+TLS handshake per file (stale sockets retry once on a fresh connection; SSRF validation still runs on every URL and redirect hop). DNS answers are cached for 5 minutes.
- **Faster finishing**: CSS/JS/page rewriting and preview copying run in parallel; ZIP stores already-compressed media (jpg/mp4/woff2/...) instead of deflating it and deflates text at level 1.
- 166 tests.

## v4.4.2
- **Animation/gameplay media fix**: asset URLs inside external JS files and inline scripts (video playlists, sound-button handlers) are now collected and rewritten to the copied local files via a per-page `__SITECOPY_BASE__` prefix, instead of pointing at the original site's root paths (which 404 inside a preview sub-path). Custom `data-*` media attributes (`data-video`, `data-audio`, ...) on any tag are collected and rewritten; bare media filenames in JS resolve next to the script; JS asset scan limit raised to 500.
- **Junk stripper narrowed**: external scripts are removed only when their URL is a tracker/chat host, and only small inline tracker inits are removed — large inline site scripts that merely mention e.g. "analytics" (animations) survive.
- 157 tests.

## v4.4.1
- **Persian/non-ASCII URL fix**: raw UTF-8 URLs (e.g. WordPress slugs like `/games/وارزون/`, `/category/اخبار/`) no longer fail with `'ascii' codec can't encode characters`. Path, query and fragment are percent-encoded at collection, normalization and every fetch layer (page crawl, assets, HEAD preflight, login, curl fallback, redirects); already-encoded URLs are never double-encoded, and raw vs encoded forms of the same URL dedupe to one.
- 150 tests.

## v4.4.0
- **No copy caps**: pages, files, total size, single-file size, asset queue and subdomains are unlimited by default (`0` = no limit). Explicit positive `.env` values still cap; legacy default values in old `.env` files migrate to unlimited. `/copyall <url> N` still limits pages when given.
- **Preflight disk report**: on copy start the bot reports host free space + reserve; after crawling pages and before downloading assets it estimates total size via parallel HEAD requests, reports pages/files/estimated size/free space, and stops before downloading if site + preview + zip cannot fit. Unknown sizes proceed with the in-download disk guard as backstop.
- 135 tests.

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
