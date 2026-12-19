---
name: verify-all
description: Runs the full local verification matrix for tplink-dashboard matching .github/workflows/ci.yml — Python ruff and pytest (once pyproject.toml exists), shellcheck, actionlint, Dependabot YAML validation, Antigravity customization and context-budget checks, and offline zero-CDN / optional demo smoke checks.
---

# Verify All

Run the complete local verification suite matching `.github/workflows/ci.yml` plus Antigravity `.agents/` customization checks. Execute from the repository root (`/Users/admin/repos/tplink-dashboard`).

## 1. Python lint & tests (skipped cleanly on Day 0)

```sh
if [ -f pyproject.toml ]; then
  uv run ruff check src tests
  uv run pytest -v
else
  echo "SKIP: pyproject.toml not present yet (Issue #1 pending)"
fi
```

- Offline/sandboxed fallback when `.venv` is already synced: `.venv/bin/ruff check src tests && .venv/bin/pytest -v`.

## 2. Shell, workflow & Dependabot lint

```sh
shell_files=(.agents/hooks/*.sh)
if compgen -G 'deploy/*.sh' >/dev/null; then
  shell_files+=(deploy/*.sh)
fi
shellcheck -x "${shell_files[@]}"
actionlint
yq -o=json '.' .github/dependabot.yml >/dev/null
```

## 3. Antigravity customization & context-budget checks

```sh
jq empty .agents/hooks.json
test -x .agents/hooks/guard-owner-actions.sh
test -x .agents/hooks/post-edit-check.sh

for f in GEMINI.md AGENTS.md; do
  bytes="$(wc -c < "$f")"
  [ "$bytes" -lt 24000 ] || { echo "ERROR: $f is $bytes bytes (>= 24000)"; exit 1; }
  [ "$(head -n1 "$f")" != "---" ] || { echo "ERROR: $f must not have YAML frontmatter"; exit 1; }
done

for f in .agents/skills/*/SKILL.md; do
  dir="$(basename "$(dirname "$f")")"
  python3 -c '
import sys, pathlib
lines = pathlib.Path(sys.argv[1]).read_text().splitlines()
assert lines and lines[0] == "---", f"{sys.argv[1]}: missing opening ---"
end = lines.index("---", 1)
fm = "\n".join(lines[1:end])
assert f"name: {sys.argv[2]}" in fm, f"{sys.argv[1]}: name does not match {sys.argv[2]}"
assert "description:" in fm, f"{sys.argv[1]}: missing description"
' "$f" "$dir"
done

python3 -c '
import pathlib
files = [pathlib.Path("AGENTS.md"), *sorted(pathlib.Path(".agents").glob("*.md")), pathlib.Path("docs/product-spec.md")]
total = sum(len(f.read_text()) for f in files)
print(f"Total context chars: {total}")
assert total < 60000, f"Context docs exceed 60000 chars: {total}"
'
```

## 4. Offline zero-CDN check (once SPA files exist)

```sh
if [ -d src/deco_dash/web/static ]; then
  if grep -rnE 'https?://' src/deco_dash/web/static/index.html src/deco_dash/web/static/styles.css src/deco_dash/web/static/app.js 2>/dev/null; then
    echo "ERROR: External URL found in offline static SPA assets"
    exit 1
  fi
fi
```

## 5. Optional `--demo` smoke check (once CLI & API exist)

Boot `uv run deco-dash serve --demo --host 127.0.0.1 --port <free-port>` briefly in the background, verify HTTP `200` on `/`, `/api/overview`, and `/api/health` (confirming `DECO_PASSWORD` is redacted), then cleanly terminate the test process. Never run non-demo `serve`, `discover`, or `speedtest` during automated verification.
