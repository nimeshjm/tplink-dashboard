---
name: build-orchestrate
description: Orchestrate an approved slice or multi-area change in tplink-dashboard from a Neon, Carbon, or Orchestrator main session — orient in HANDOFF.md and CONTRACTS.md, research unknowns via read-only research subagents, update CONTRACTS.md first, dispatch scoped deco-implementer subagents on Helium (flash) with pro escalation for complex work, run fresh-context read-only 3rd-amigo review via deco-reviewer, inspect git diff and run verify-all, and update HANDOFF.md.
---

# Orchestrating Build Work

The main Antigravity session orchestrates and owns decisions; subagents execute scoped work.

| Role | Who | Does |
|---|---|---|
| Orchestrate | Main session (**Neon** / **Carbon** / **Orchestrator**) | Scope, `CONTRACTS.md`, work packages, `git diff` inspection, `verify-all`, `HANDOFF.md` |
| Research | `invoke_subagent` (`TypeName: "research"`, `Model: "flash"` **Helium**; `Model: "pro"` / `"inherit"` for deep architecture) | Read-only lookups using [references/researcher.md](./references/researcher.md) |
| Implement | `deco-implementer` (`define_subagent`, `EnableWriteTools: true`, `Model: "flash"` **Helium**; escalate to `Model: "pro"` for complex crypto/concurrency) | One disjoint vertical slice each with tests, using [references/implementer.md](./references/implementer.md) |
| Review (3rd amigo) | `deco-reviewer` (`define_subagent`, `EnableWriteTools: false`, fresh-context `invoke_subagent`, `Model: "pro"` / `"inherit"`; `Model: "flash"` **Helium** for trivial diffs) | Independent split review against `CONTRACTS.md`, invariants, tests, security/WCAG, using [references/reviewer.md](./references/reviewer.md) |

## 1. Orient

Read `HANDOFF.md`, `CONTRACTS.md` `## Index` (open only touched sections), `AGENTS.md`, and relevant `.agents/*.md` files.

## 2. Research (only what is still unknown)

Spawn read-only `research` subagents (`TypeName: "research"`, `Model: "flash"` **Helium**) in parallel for independent questions using [references/researcher.md](./references/researcher.md). Skip research when a quick direct read answers the question.

## 3. Contract first

Update `CONTRACTS.md` in the main session **before** any implementation when changing shared interfaces, config keys, DB schema, Deco client methods, REST endpoints, or CLI commands.

## 4. Work packages

Split the change into disjoint file sets (keep total diff `<= 300` lines and `<= 8` files per slice/PR). Define `deco-implementer` once with `define_subagent`:
- `Name: "deco-implementer"`
- `EnableWriteTools: true`
- System prompt from [references/implementer.md](./references/implementer.md)

Invoke each package with `TypeName: "deco-implementer"` and `Model: "flash"` (**Helium**; escalate to `Model: "pro"` only for complex RSA/AES crypto, async concurrency, or tricky schema work). Brief each subagent with:
- Goal, acceptance criteria, and touched `CONTRACTS.md` sections.
- Exact files owned (must not touch anything else).
- Area checks to run (`uv run ruff check`, `uv run pytest`, `shellcheck -x`).

Run independent packages in parallel; run dependent ones sequentially.

## 5. 3rd-amigo review and verify

Before final verification, run an independent read-only review in a fresh context. Define `deco-reviewer` once with `define_subagent`:
- `Name: "deco-reviewer"`
- `EnableWriteTools: false`
- System prompt from [references/reviewer.md](./references/reviewer.md)

Invoke a fresh-context `deco-reviewer` (`Model: "pro"` / `"inherit"`; `Model: "flash"` **Helium** for trivial diffs) passing:
- Current `git diff` and any untracked file paths/contents.
- Touched `CONTRACTS.md` sections, acceptance criteria, and diff stats.

If `deco-reviewer` returns `request_changes`, route blocking findings back to the owning `deco-implementer` via `send_message` using its `conversationId` (preserving context). After fixes, invoke a **new fresh-context** `deco-reviewer` pass until it returns `approve`.

Inspect `git diff` yourself in the main session, then run the **`verify-all`** skill.

## 6. Hand off

Update `HANDOFF.md` (`## Current state`, `## Do next`, `## Verification table`). Commit, push, or open PRs only when explicitly asked by the user.

Owner-only actions never run autonomously: reading `.env`, `uv run deco-dash discover`, `uv run deco-dash speedtest`, non-demo `uv run deco-dash serve`, `deploy/install-macos.sh`, `deploy/uninstall-macos.sh`, `launchctl`, `gh secret`, `gh pr merge`.
