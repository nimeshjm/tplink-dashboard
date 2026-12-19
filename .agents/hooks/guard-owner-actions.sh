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

norm_rel_path() {
  local p="$1"
  local rel="$p"
  if [[ "$p" == "$REPO_ROOT/"* ]]; then
    rel="${p#"$REPO_ROOT/"}"
  elif [[ -n "$cwd" && "$p" != /* ]]; then
    rel="${cwd}/$p"
    rel="${rel#"$REPO_ROOT/"}"
  fi
  rel="${rel#./}"
  printf '%s' "$rel"
}

is_guarded_rel_path() {
  local rel="$1"
  case "$rel" in
    .agents/hooks.json|.agents/hooks/*|scripts/check_guardrails.py|scripts/test_guardrails.py|.githooks/*|.github/workflows/*)
      return 0
      ;;
  esac
  return 1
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
  read_file|edit_file|write_file)
    path="$(jq -r '.toolCall.args.Path // ""' <<<"$payload")"
    base="${path##*/}"
    # Explicitly allow .env.example (committed template with no secrets).
    if [[ "$base" == ".env.example" ]]; then
      allow
    fi
    re_env_file='^\.env($|\.)'
    re_key_file='\.(pem|key)$'
    re_ssh_key='^(id_rsa|id_ed25519|id_ecdsa)$'
    if [[ "$base" =~ $re_env_file ]] || [[ "$base" =~ $re_key_file ]] || [[ "$base" =~ $re_ssh_key ]]; then
      deny "Blocked by .agents/hooks.json: accessing .env, .pem, .key, or SSH private key files is forbidden (.env.example is allowed)."
    fi
    if [[ "$tool" == "edit_file" || "$tool" == "write_file" ]]; then
      rel="$(norm_rel_path "$path")"
      if is_guarded_rel_path "$rel"; then
        force_ask "Modifying guardrail, hook, or CI file requires explicit approval: $rel"
      fi
    fi
    allow
    ;;
  run_command)
    cmd="$(jq -r '.toolCall.args.CommandLine // ""' <<<"$payload")"
    bypass="$(jq -r '.toolCall.args.BypassSandbox // false' <<<"$payload")"
    NL=$'\n'

    # Strip safe .env.example tokens before scanning for .env access (Bash ERE lacks lookahead).
    cmd_no_example="${cmd//.env.example/__ENV_EXAMPLE_SAFE__}"

    # Hard deny: reading/sourcing/copying/staging .env / .env.*, .pem / .key, or SSH private keys.
    rtk_opt='(rtk[[:space:]]+(bypass[[:space:]]+)?)?'
    secret_cmds='cat|head|tail|less|more|sed|awk|grep|rg|bat|source|\.|cp|mv|ln|tee|nl|od|xxd|hexdump|strings|base64|jq|yq|tr|cut|sort|uniq|wc|diff|cmp|file|stat|python3?|uv|ruby|perl|node|sh|bash|zsh'
    re_env_cmd='(^|[[:space:];&|(])('"$secret_cmds"')[[:space:]<]+([^;&|'"$NL"']*[[:space:]/'"'"'"<])?\.env(\.[A-Za-z0-9_.-]+)?([[:space:]"'"'"';&|)]|$)'
    re_env_redir='<[[:space:]]*([^;&|'"$NL"']*/)?\.env(\.[A-Za-z0-9_.-]+)?([[:space:]"'"'"';&|)]|$)'
    re_key_cmd='(^|[[:space:];&|(])('"$secret_cmds"')[[:space:]<]+[^;&|'"$NL"']*(\.(pem|key)|(^|[[:space:]/'"'"'"])(id_rsa|id_ed25519|id_ecdsa))([[:space:]"'"'"';&|)]|$)'
    re_git_stage_secret='(^|[;|&('"$NL"'])[[:space:]]*'"${rtk_opt}"'git[[:space:]]+(add|stage)[[:space:]]+[^;&|'"$NL"']*((\.env(\.[A-Za-z0-9_.-]+)?)|(\.(pem|key))|(id_rsa|id_ed25519|id_ecdsa))([[:space:]"'"'"';&|)]|$)'
    if [[ "$cmd_no_example" =~ $re_env_cmd ]] || [[ "$cmd_no_example" =~ $re_env_redir ]] || [[ "$cmd" =~ $re_key_cmd ]] || [[ "$cmd_no_example" =~ $re_git_stage_secret ]]; then
      deny "Blocked by .agents/hooks.json: accessing, copying, or staging .env, .pem, .key, or SSH private key files is forbidden (.env.example is allowed)."
    fi

    # Hard deny: dumping environment or expanding secret variables.
    cmd_pos='(^|[;|&('"$NL"'])[[:space:]]*([A-Za-z_][A-Za-z0-9_]*=[^[:space:]]*[[:space:]]+)*'"${rtk_opt}"'((uv|python3?)[[:space:]]+(run[[:space:]]+|-m[[:space:]]+))?'
    end_tok='([[:space:];&|)]|$)'
    re_printenv="${cmd_pos}printenv${end_tok}"
    re_secret_var='\$\{?(DECO_PASSWORD|SYSAUTH)(\}|[^A-Za-z0-9_]|$)'
    if [[ "$cmd" =~ $re_printenv ]] || [[ "$cmd" =~ $re_secret_var ]]; then
      deny "Blocked by .agents/hooks.json: printenv and secret variable expansion (DECO_PASSWORD/SYSAUTH) are forbidden."
    fi

    # Hard deny: gh secret and force pushes.
    re_gh_secret="${cmd_pos}gh[[:space:]]+secret${end_tok}"
    re_git_push_any="${cmd_pos}git[[:space:]]+([^;&|${NL}]*[[:space:]])?push${end_tok}"
    re_git_force_flag='(^|[[:space:]])(-f|--force|--force-with-lease|--mirror|--delete)([[:space:]=;&|)]|$)'
    re_git_plus_ref='(^|[[:space:]])\+[A-Za-z0-9._/-]+'
    if [[ "$cmd" =~ $re_gh_secret ]]; then
      deny "Blocked by .agents/hooks.json: gh secret is forbidden."
    fi
    if [[ "$cmd" =~ $re_git_push_any ]]; then
      if [[ "$cmd" =~ $re_git_force_flag ]] || [[ "$cmd" =~ $re_git_plus_ref ]]; then
        deny "Blocked by .agents/hooks.json: force push or ref deletion is forbidden."
      fi
    fi

    # Force explicit approval before any allowlist for owner-only actions.
    re_help='(^|[[:space:]])(-h|--help)([[:space:];&|)]|$)'
    re_demo='(^|[[:space:]])--demo([[:space:];&|)]|$)'
    deco_prefix='(^|[;|&('"$NL"'])[[:space:]]*([A-Za-z_][A-Za-z0-9_]*=[^[:space:]]*[[:space:]]+)*'"${rtk_opt}"'((uv[[:space:]]+run[[:space:]]+)?((python3?[[:space:]]+-m[[:space:]]+deco_dash(\.cli)?)|([^[:space:];&|'"$NL"']*/)?deco-dash))[[:space:]]+'

    re_gh_workflow_run="${cmd_pos}gh[[:space:]]+workflow[[:space:]]+run${end_tok}"
    re_gh_pr_merge="${cmd_pos}gh[[:space:]]+pr[[:space:]]+merge${end_tok}"
    re_gh_api="${cmd_pos}gh[[:space:]]+api${end_tok}"
    re_gh_mut="${cmd_pos}gh[[:space:]]+(issue|pr|label|release|repo)[[:space:]]+(create|comment|edit|close|reopen|delete|ready|review)${end_tok}"
    re_launchctl="${cmd_pos}launchctl${end_tok}"
    re_deploy_script="${cmd_pos}((bash|sh|zsh)[[:space:]]+)?([^[:space:];&|${NL}]*/)?(install|uninstall)-macos\.sh${end_tok}"
    re_deco_discover="${deco_prefix}discover${end_tok}"
    re_deco_speedtest="${deco_prefix}speedtest${end_tok}"
    re_deco_serve="${deco_prefix}serve${end_tok}"
    re_router_probe="${cmd_pos}(curl|wget|nc|http)[[:space:]]+[^;&|${NL}]*192\.168\.1\.1([^0-9]|$)"
    guarded_path='(\.agents/hooks|scripts/(check|test)_guardrails\.py|\.githooks/|\.github/workflows/)'
    re_guard_shell_mut='(^|[;|&('"$NL"'])[[:space:]]*'"${rtk_opt}"'(rm|mv|cp|chmod|tee|sed[[:space:]]+-i)[[:space:]]+[^;&|'"$NL"']*'"$guarded_path"
    re_guard_redir='>[[:space:]]*[^;&|'"$NL"']*'"$guarded_path"

    if [[ "$cmd" =~ $re_gh_workflow_run ]]; then
      force_ask "Owner-only action requires explicit approval: gh workflow run."
    fi
    if [[ "$cmd" =~ $re_gh_pr_merge ]]; then
      force_ask "Owner-only action requires explicit approval: gh pr merge."
    fi
    if [[ "$cmd" =~ $re_gh_api ]]; then
      force_ask "Owner-only action requires explicit approval: gh api."
    fi
    if [[ "$cmd" =~ $re_gh_mut ]]; then
      force_ask "Owner-only action requires explicit approval: mutating gh command."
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
    if [[ "$cmd" =~ $re_router_probe ]]; then
      force_ask "Direct network probe to Deco router (192.168.1.1) requires explicit approval."
    fi
    if [[ "$cmd" =~ $re_guard_shell_mut ]] || [[ "$cmd" =~ $re_guard_redir ]]; then
      force_ask "Modifying guardrail, hook, or CI files via shell requires explicit approval."
    fi

    # Require explicit approval for git commit / git push.
    re_git_mut="${cmd_pos}git[[:space:]]+([^;&|${NL}]*[[:space:]])?(commit|push)${end_tok}"
    if [[ "$cmd" =~ $re_git_mut ]]; then
      force_ask "Owner-only action requires explicit approval: git commit / git push."
    fi

    # Allowlist single, non-chained local non-commit/non-push git and read-only gh commands.
    re_shell_meta='[;&|<>()$`'"$NL"']'
    if [[ ! "$cmd" =~ $re_shell_meta ]]; then
      re_git_repo='^[[:space:]]*'"${rtk_opt}"'git[[:space:]]+(status|diff|log|show|branch|add|fetch|pull|checkout|switch|restore|stash|rev-parse|ls-files|remote)([[:space:]]|$)'
      if in_repo_cwd && [[ "$cmd" =~ $re_git_repo ]]; then
        allow
      fi

      re_gh_repo='^[[:space:]]*'"${rtk_opt}"'gh[[:space:]]+(issue[[:space:]]+(list|view)|pr[[:space:]]+(list|view|checks|diff|status)|run[[:space:]]+(list|view|watch)|label[[:space:]]+list|repo[[:space:]]+view)([[:space:]]|$)'
      if [[ "$cmd" =~ $re_gh_repo ]] && gh_repo_arg_ok "$cmd" "$TARGET_REPO"; then
        allow
      fi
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
