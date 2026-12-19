#!/usr/bin/env bash
set -euo pipefail

if ! command -v jq >/dev/null 2>&1; then
  printf '{}\n'
  exit 0
fi

payload="$(cat)"
if [[ -z "$payload" ]] || ! jq -e . >/dev/null 2>&1 <<<"$payload"; then
  printf '{}\n'
  exit 0
fi

err="$(jq -r '.error // ""' <<<"$payload" 2>/dev/null || true)"
if [[ -n "$err" ]]; then
  printf '{}\n'
  exit 0
fi

ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel 2>/dev/null || (cd "$(dirname "$0")/../.." && pwd))"
path="$(jq -r '.toolCall.args.Path // ""' <<<"$payload" 2>/dev/null || true)"
rel="${path#"$ROOT/"}"

if [[ -z "$path" ]] || [[ ! -f "$ROOT/$rel" ]]; then
  printf '{}\n'
  exit 0
fi

combined=""
rc=0

append_failure() {
  local label="$1"
  local msg="$2"
  rc=1
  if [[ -n "$combined" ]]; then
    combined+=$'\n\n'
  fi
  combined+="[$label]"$'\n'"$msg"
}

lint_out=""
lint_rc=0
case "$rel" in
  .agents/hooks.json)
    lint_out="$(jq empty "$ROOT/$rel" 2>&1)" || lint_rc=$?
    ;;
  .agents/hooks/*.sh|.githooks/*|deploy/*.sh)
    if command -v shellcheck >/dev/null 2>&1; then
      lint_out="$(shellcheck -x "$ROOT/$rel" 2>&1)" || lint_rc=$?
    fi
    ;;
  .github/workflows/*.yml|.github/workflows/*.yaml)
    if command -v actionlint >/dev/null 2>&1; then
      lint_out="$(actionlint "$ROOT/$rel" 2>&1)" || lint_rc=$?
    fi
    ;;
  .github/dependabot.yml|.github/dependabot.yaml)
    if command -v yq >/dev/null 2>&1; then
      lint_out="$(yq -o=json '.' "$ROOT/$rel" 2>&1 >/dev/null)" || lint_rc=$?
    fi
    ;;
  src/*.py|tests/*.py)
    if [[ -f "$ROOT/pyproject.toml" ]]; then
      if [[ -x "$ROOT/.venv/bin/ruff" ]]; then
        lint_out="$("$ROOT/.venv/bin/ruff" check "$ROOT/$rel" 2>&1)" || lint_rc=$?
      elif command -v ruff >/dev/null 2>&1; then
        lint_out="$(ruff check "$ROOT/$rel" 2>&1)" || lint_rc=$?
      fi
    fi
    ;;
esac

if [[ "$lint_rc" -ne 0 ]]; then
  append_failure "linter" "$lint_out"
fi

case "$rel" in
  .github/workflows/*.yml|.github/workflows/*.yaml|.github/dependabot.yml|.github/dependabot.yaml)
    if command -v zizmor >/dev/null 2>&1; then
      zizmor_out=""
      zizmor_rc=0
      zizmor_out="$(zizmor --offline --no-progress "$ROOT/$rel" 2>&1)" || zizmor_rc=$?
      if [[ "$zizmor_rc" -ne 0 ]]; then
        append_failure "zizmor" "$zizmor_out"
      fi
    fi
    ;;
esac

if [[ -f "$ROOT/scripts/check_guardrails.py" ]] && command -v python3 >/dev/null 2>&1; then
  guard_out=""
  guard_rc=0
  guard_out="$(python3 "$ROOT/scripts/check_guardrails.py" --root "$ROOT" --file "$ROOT/$rel" 2>&1)" || guard_rc=$?
  if [[ "$guard_rc" -ne 0 ]]; then
    append_failure "guardrails" "$guard_out"
  fi
fi

if [[ "$rc" -ne 0 ]]; then
  out="${combined:0:2000}"
  jq -nc --arg rel "$rel" --arg out "$out" \
    '{overwriteResult: ("File saved, but post-edit hook check failed for " + $rel + ":\n\n" + $out)}'
  exit 0
fi

printf '{}\n'
exit 0
