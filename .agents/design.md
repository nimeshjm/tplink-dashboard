# Offline Dark-Mode NOC Design Rules (`src/deco_dash/web/static/`)

The dashboard is a static, zero-build, offline-first SPA served directly by FastAPI on the home LAN. It must remain 100% functional during an ONT or ISP outage. Zero-CDN, vendored ECharts, XSS-safe DOM patterns, inline-handler bans, and semantic HTML checks are enforced deterministically by `scripts/check_guardrails.py` (post-edit hook, pre-commit hook, and CI).

## Zero external assets

- Vendor `echarts.min.js` locally at `src/deco_dash/web/static/vendor/echarts.min.js`.
- Use system font stacks (`system-ui, -apple-system, ...`) — never Google Fonts, external icon packs, or CDN scripts/stylesheets.
- No external `http://` or `https://` asset URLs anywhere in `index.html`, `styles.css`, or `app.js`.

## XSS safety (untrusted router text)

Router-supplied node `nickname`, client `name`, user-editable `custom_alias`, `server_name`, and `error_msg` are **untrusted free text**.

- Prefer `element.textContent = value` and DOM construction over `innerHTML`.
- Where HTML templates are unavoidable, pass every interpolated value through a strict `escapeHtml()` helper (`&`, `<`, `>`, `"`, `'`).
- Validate any ECharts tooltip formatter output escapes untrusted strings.
- Add hostile-text (`<script>alert(1)</script>`) test cases for API responses and static UI helpers.

## Layout, accessibility & states

- **Dark-mode NOC palette:** maintain WCAG AA contrast (`>= 4.5:1` for body text, `>= 3:1` for large text and UI controls).
- **Semantic HTML:** `<header>`, `<main>`, `<nav>`, `<section>`, proper heading hierarchy (`<h1>` once), `<table>` with `<thead>` / `<th>`.
- **Keyboard & focus:** range selector (`1h`, `6h`, `24h`, `7d`, `30d`), clickable mesh node cards, inline `custom_alias` editor, **Poll Now** / **Run Speedtest** buttons, and the **Client History Drawer** must be keyboard-operable with visible focus indicators.
- **Explicit states:** render clear loading, empty (`No data yet`), missing value (`-`), stale/session-busy, and error states. Never silently show `0` when data is unavailable.
- **Zero browser console errors** in both `--demo` and live modes.
