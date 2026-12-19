#!/usr/bin/env bash
set -euo pipefail

if ! command -v jq >/dev/null 2>&1; then
  printf '{"decision":"ask","reason":"guard-owner-actions.sh could not find jq"}\n'
  exit 0
fi

payload="$(cat)"
if [[ -z "$payload" ]] || ! jq -e . >/dev/null 2>&1 <<<"$payload"; then
  printf '{"decision":"ask","reason":"guard-owner-actions.sh could not parse hook input"}\n'
  exit 0
fi

allow() {
  printf '{"decision":"allow"}\n'
  exit 0
}

deny() {
  jq -nc --arg r "$1" '{decision:"deny",reason:$r}'
  exit 0
}

ask() {
  jq -nc --arg r "$1" '{decision:"ask",reason:$r}'
  exit 0
}

force_ask() {
  jq -nc --arg r "$1" '{decision:"force_ask",reason:$r}'
  exit 0
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET_REPO="nimeshjm/tplink-dashboard"
tool="$(jq -r '.toolCall.name // ""' <<<"$payload" 2>/dev/null || true)"
cwd="$(jq -r '.cwd // ""' <<<"$payload" 2>/dev/null || true)"
cwd="${cwd%/}"

in_repo_cwd() {
  [[ -n "$cwd" && ( "$cwd" == "$REPO_ROOT" || "$cwd" == "$REPO_ROOT/"* ) ]]
}

gh_repo_arg_ok() {
  local s="$1" target="$2"
  local -a toks=()
  local cur="" q="" ch i n=${#s}
  for ((i = 0; i < n; i++)); do
    ch="${s:i:1}"
    if [[ -n "$q" ]]; then
      if [[ "$ch" == "$q" ]]; then
        q=""
      else
        cur+="$ch"
      fi
    elif [[ "$ch" == "'" || "$ch" == '"' ]]; then
      q="$ch"
    elif [[ "$ch" =~ [[:space:]] ]]; then
      if [[ -n "$cur" ]]; then
        toks+=("$cur")
        cur=""
      fi
    else
      cur+="$ch"
    fi
  done
  [[ -n "$q" ]] && return 1
  if [[ -n "$cur" ]]; then
    toks+=("$cur")
  fi
  local found=0 val="" expect_val=0 t
  for t in "${toks[@]}"; do
    if [[ "$expect_val" -eq 1 ]]; then
      val="$t"
      expect_val=0
      continue
    fi
    case "$t" in
      -R|--repo)
        found=$((found + 1))
        expect_val=1
        ;;
      -R=*|--repo=*)
        found=$((found + 1))
        val="${t#*=}"
        ;;
      -R*)
        found=$((found + 1))
        val="${t#-R}"
        ;;
    esac
  done
  [[ "$expect_val" -eq 1 ]] && return 1
  if [[ "$found" -eq 0 ]]; then
    in_repo_cwd
    return $?
  fi
  [[ "$found" -eq 1 && -n "$target" && "$val" == "$target" ]]
}

case "$tool" in
  read_file)
    path="$(jq -r '.toolCall.args.Path // ""' <<<"$payload")"
    base="${path##*/}"
    # Explicitly allow .env.example (committed template with no secrets).
    if [[ "$base" == ".env.example" ]]; then
      allow
    fi
    re_env_file='^\.env($|\.)'
    re_key_file='\.(pem|key)$'
    if [[ "$base" =~ $re_env_file ]] || [[ "$base" =~ $re_key_file ]]; then
      deny "Blocked by .agents/hooks.json: reading .env, .pem, or .key secret files is forbidden (.env.example is allowed)."
    fi
    allow
    ;;
  run_command)
    cmd="$(jq -r '.toolCall.args.CommandLine // ""' <<<"$payload")"
    bypass="$(jq -r '.toolCall.args.BypassSandbox // false' <<<"$payload")"
    NL=$'\n'

    # Hard deny: reading or sourcing .env / .env.* (except .env.example) or .pem / .key files.
    # Bash ERE does not support negative lookahead, so strip safe .env.example tokens first.
    cmd_no_example="${cmd//.env.example/__ENV_EXAMPLE_SAFE__}"
    re_env_cmd='(^|[[:space:];&|(])(cat|head|tail|less|more|sed|awk|grep|rg|bat|source|\.)[[:space:]<]+([^;&|'"$NL"']*[[:space:]/'"'"'"<])?\.env(\.[A-Za-z0-9_.-]+)?([[:space:]"'"'"';&|)]|$)'
    re_key_cmd='(^|[[:space:];&|(])(cat|head|tail|less|more|sed|awk|grep|rg|bat)[[:space:]<]+[^;&|'"$NL"']*\.(pem|key)([[:space:]"'"'"';&|)]|$)'
    if [[ "$cmd_no_example" =~ $re_env_cmd ]] || [[ "$cmd" =~ $re_key_cmd ]]; then
      deny "Blocked by .agents/hooks.json: reading or sourcing .env, .pem, or .key secret files is forbidden (.env.example is allowed)."
    fi

    # Force explicit approval before any allowlist for owner-only actions.
    cmd_pos='(^|[;|&('"$NL"'])[[:space:]]*([A-Za-z_][A-Za-z0-9_]*=[^[:space:]]*[[:space:]]+)*((uv|python3?)[[:space:]]+(run[[:space:]]+|-m[[:space:]]+))?'
    end_tok='([[:space:];&|)]|$)'
    re_help='(^|[[:space:]])(-h|--help)([[:space:];&|)]|$)'
    re_demo='(^|[[:space:]])--demo([[:space:];&|)]|$)'

    re_gh_secret="${cmd_pos}gh[[:space:]]+secret${end_tok}"
    re_gh_workflow_run="${cmd_pos}gh[[:space:]]+workflow[[:space:]]+run${end_tok}"
    re_gh_pr_merge="${cmd_pos}gh[[:space:]]+pr[[:space:]]+merge${end_tok}"
    re_launchctl="${cmd_pos}launchctl${end_tok}"
    re_deploy_script="${cmd_pos}((bash|sh)[[:space:]]+)?(\./)?deploy/(install|uninstall)-macos\.sh${end_tok}"
    re_deco_discover="${cmd_pos}deco-dash[[:space:]]+discover${end_tok}"
    re_deco_speedtest="${cmd_pos}deco-dash[[:space:]]+speedtest${end_tok}"
    re_deco_serve="${cmd_pos}deco-dash[[:space:]]+serve${end_tok}"

    if [[ "$cmd" =~ $re_gh_secret ]]; then
      force_ask "Owner-only action requires explicit approval: gh secret."
    fi
    if [[ "$cmd" =~ $re_gh_workflow_run ]]; then
      force_ask "Owner-only action requires explicit approval: gh workflow run."
    fi
    if [[ "$cmd" =~ $re_gh_pr_merge ]]; then
      force_ask "Owner-only action requires explicit approval: gh pr merge."
    fi
    if [[ "$cmd" =~ $re_launchctl ]]; then
      force_ask "Owner-only action requires explicit approval: launchctl."
    fi
    if [[ "$cmd" =~ $re_deploy_script ]]; then
      force_ask "Owner-only action requires explicit approval: macOS launchd deploy script."
    fi
    if [[ "$cmd" =~ $re_deco_discover ]] && [[ ! "$cmd" =~ $re_help ]]; then
      force_ask "Live router command requires explicit approval: deco-dash discover."
    fi
    if [[ "$cmd" =~ $re_deco_speedtest ]] && [[ ! "$cmd" =~ $re_help ]]; then
      force_ask "Live network command requires explicit approval: deco-dash speedtest."
    fi
    if [[ "$cmd" =~ $re_deco_serve ]] && [[ ! "$cmd" =~ $re_demo ]] && [[ ! "$cmd" =~ $re_help ]]; then
      force_ask "Live router server requires explicit approval: deco-dash serve without --demo."
    fi

    # Allowlist single, non-chained local git and repo-scoped gh commands.
    re_shell_meta='[;&|<>()$`'"$NL"']'
    if [[ ! "$cmd" =~ $re_shell_meta ]]; then
      re_git_repo='^[[:space:]]*git[[:space:]]+(status|diff|log|show|branch|add|commit|push|fetch|pull|checkout|switch|restore|stash|rev-parse|ls-files|remote)([[:space:]]|$)'
      re_git_push='^[[:space:]]*git[[:space:]]+push([[:space:]]|$)'
      re_git_push_bad='(^|[[:space:]])(-f|--force|--force-with-lease|--mirror|--delete)([[:space:]]|$)|https?://|ssh://|git@'
      if in_repo_cwd && [[ "$cmd" =~ $re_git_repo ]]; then
        if [[ ! "$cmd" =~ $re_git_push ]] || [[ ! "$cmd" =~ $re_git_push_bad ]]; then
          allow
        fi
      fi

      re_gh_repo='^[[:space:]]*gh[[:space:]]+(issue[[:space:]]+(list|view|comment|create|edit|close|reopen)|pr[[:space:]]+(list|view|comment|create|checks|diff|status)|run[[:space:]]+(list|view|watch|download)|label[[:space:]]+(list|create)|repo[[:space:]]+view)([[:space:]]|$)'
      if [[ "$cmd" =~ $re_gh_repo ]] && gh_repo_arg_ok "$cmd" "$TARGET_REPO"; then
        allow
      fi

      re_gh_readonly='^[[:space:]]*gh[[:space:]]+(issue[[:space:]]+(list|view)|pr[[:space:]]+(list|view))([[:space:]]|$)'
      if [[ "$cmd" =~ $re_gh_readonly ]]; then
        allow
      fi
    fi

    # Remaining force pushes or non-allowlisted git/gh mutating commands.
    re_git_mut="${cmd_pos}git[[:space:]]+([^;&|${NL}]*[[:space:]])?(commit|push)${end_tok}"
    re_gh_mut="${cmd_pos}gh[[:space:]]+pr[[:space:]]+create${end_tok}"
    if [[ "$cmd" =~ $re_git_mut ]]; then
      force_ask "Owner-only action requires explicit approval: git commit / git push."
    fi
    if [[ "$cmd" =~ $re_gh_mut ]]; then
      force_ask "Owner-only action requires explicit approval: gh pr create."
    fi

    if [[ "$bypass" == "true" ]]; then
      ask "Command requests BypassSandbox=true."
    fi

    allow
    ;;
  *)
    allow
    ;;
esac
