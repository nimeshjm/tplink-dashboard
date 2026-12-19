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

check_out=""
rc=0

case "$rel" in
  .agents/hooks.json)
    check_out="$(jq empty "$ROOT/$rel" 2>&1)" || rc=$?
    ;;
  .agents/hooks/*.sh|deploy/*.sh)
    if command -v shellcheck >/dev/null 2>&1; then
      check_out="$(shellcheck -x "$ROOT/$rel" 2>&1)" || rc=$?
    fi
    ;;
  .github/workflows/*.yml|.github/workflows/*.yaml)
    if command -v actionlint >/dev/null 2>&1; then
      check_out="$(actionlint "$ROOT/$rel" 2>&1)" || rc=$?
    fi
    ;;
  .github/dependabot.yml|.github/dependabot.yaml)
    if command -v yq >/dev/null 2>&1; then
      check_out="$(yq -o=json '.' "$ROOT/$rel" 2>&1 >/dev/null)" || rc=$?
    fi
    ;;
  src/*.py|tests/*.py)
    if [[ -f "$ROOT/pyproject.toml" ]]; then
      if [[ -x "$ROOT/.venv/bin/ruff" ]]; then
        check_out="$("$ROOT/.venv/bin/ruff" check "$ROOT/$rel" 2>&1)" || rc=$?
      elif command -v ruff >/dev/null 2>&1; then
        check_out="$(ruff check "$ROOT/$rel" 2>&1)" || rc=$?
      fi
    fi
    ;;
  *)
    printf '{}\n'
    exit 0
    ;;
esac

if [[ "$rc" -ne 0 ]]; then
  out="${check_out:0:2000}"
  jq -nc --arg rel "$rel" --arg out "$out" \
    '{overwriteResult: ("File saved, but post-edit hook check failed for " + $rel + ":\n\n" + $out)}'
  exit 0
fi

printf '{}\n'
exit 0
