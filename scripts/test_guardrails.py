#!/usr/bin/env python3
"""Unit tests for deterministic guardrails and Antigravity hooks (stdlib unittest)."""

from __future__ import annotations

import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_guardrails as cg  # noqa: E402

GUARD_HOOK = REPO_ROOT / ".agents" / "hooks" / "guard-owner-actions.sh"
POST_EDIT_HOOK = REPO_ROOT / ".agents" / "hooks" / "post-edit-check.sh"


def _write(root: pathlib.Path, rel: str, content: str) -> pathlib.Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _init_git_repo(root: pathlib.Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(root), check=True)


def _git_commit_all(root: pathlib.Path, message: str) -> str:
    subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", message], cwd=str(root), check=True, capture_output=True)
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(root), check=True, text=True, capture_output=True
    )
    return proc.stdout.strip()


def _rule_ids(violations) -> set:
    return {v.rule_id for v in violations}


def _run_guard_hook(tool_name: str, args: dict, cwd: str = "", bypass: bool = False) -> dict:
    payload = {
        "cwd": cwd or str(REPO_ROOT),
        "toolCall": {
            "name": tool_name,
            "args": args,
        },
    }
    if tool_name == "run_command" and bypass:
        payload["toolCall"]["args"] = dict(args, BypassSandbox=True)
    proc = subprocess.run(
        [str(GUARD_HOOK)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _run_post_edit_hook(path: pathlib.Path, env: dict | None = None) -> dict:
    payload = {
        "cwd": str(REPO_ROOT),
        "toolCall": {
            "name": "edit_file",
            "args": {"Path": str(path)},
        },
    }
    proc = subprocess.run(
        [str(POST_EDIT_HOOK)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        env=env,
    )
    return json.loads(proc.stdout)


class TestCheckGuardrailsRules(unittest.TestCase):
    def test_repo_self_check_passes(self) -> None:
        violations = cg.check_repo(REPO_ROOT)
        self.assertEqual(violations, [], "\n".join(v.format() for v in violations))

    def test_forbidden_paths(self) -> None:
        bad = [".env", ".env.local", "certs/server.pem", "keys/id.key", "data/metrics.db-wal"]
        for rel in bad:
            self.assertIn("NO_TRACKED_SECRETS", _rule_ids(cg.check_forbidden_paths([rel])), rel)
        self.assertEqual(cg.check_forbidden_paths([".env.example", "src/deco_dash/config.py"]), [])

    def test_gitignore_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(root, ".gitignore", ".venv/\n")
            self.assertIn("GITIGNORE_SECRETS", _rule_ids(cg.check_gitignore(root)))
            _write(root, ".gitignore", ".env\n*.pem\n*.key\n.venv/\ndata/*.db*\n")
            self.assertEqual(cg.check_gitignore(root), [])

    def test_no_node_docker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            self.assertIn("NO_NODE_DOCKER", _rule_ids(cg.check_no_node_docker(root, ["package.json"])))
            self.assertIn("NO_NODE_DOCKER", _rule_ids(cg.check_no_node_docker(root, ["sub/Dockerfile"])))
            self.assertEqual(cg.check_no_node_docker(root, ["pyproject.toml"]), [])

    def test_secret_literals_and_macs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            bad_key = _write(root, "notes.txt", "-----BEGIN RSA PRIVATE KEY-----\nabc\n")
            self.assertIn("NO_SECRET_LITERALS", _rule_ids(cg.check_secret_literals_and_macs(root, "notes.txt")))
            self.assertTrue(bad_key.exists())

            _write(root, "bad_mac.txt", "client=A8:5E:45:11:22:33\n")
            self.assertIn("NO_REAL_MAC", _rule_ids(cg.check_secret_literals_and_macs(root, "bad_mac.txt")))

            _write(
                root,
                "good_mac.txt",
                "laa=02:11:22:33:44:55\nrfc=00:00:5E:00:53:01\nzero=00:00:00:00:00:00\nbcast=FF:FF:FF:FF:FF:FF\n",
            )
            self.assertEqual(cg.check_secret_literals_and_macs(root, "good_mac.txt"), [])

    def test_python_version_pin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(root, ".python-version", "3.14\n")
            _write(root, "pyproject.toml", '[project]\nrequires-python = ">=3.12"\n')
            viols = cg.check_python_version_pin(root)
            self.assertEqual(len([v for v in viols if v.rule_id == "PYTHON_VERSION_PIN"]), 2)

            _write(root, ".python-version", "3.15\n")
            _write(root, "pyproject.toml", '[project]\nrequires-python = ">=3.15"\n')
            self.assertEqual(cg.check_python_version_pin(root), [])

    def test_env_example(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                ".env.example",
                "DECO_HOST=http://192.168.1.1\nDECO_PASSWORD=secret\nDECO_POLL_INTERVAL_SEC=10\n",
            )
            viols = cg.check_env_example(root)
            self.assertEqual(len([v for v in viols if v.rule_id == "ENV_EXAMPLE_SAFE"]), 3)

            _write(
                root,
                ".env.example",
                "DECO_HOST=https://192.168.1.1\nDECO_PASSWORD=\nDECO_POLL_INTERVAL_SEC=60\n",
            )
            self.assertEqual(cg.check_env_example(root), [])

    def test_config_poll_floor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                "src/deco_dash/config.py",
                "from __future__ import annotations\nfrom pydantic import Field\nclass Settings:\n    deco_poll_interval_sec: int = Field(default=10, ge=10)\n",
            )
            self.assertIn("POLL_INTERVAL_FLOOR", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/config.py")))

            _write(
                root,
                "src/deco_dash/config.py",
                "from __future__ import annotations\nfrom pydantic import Field\nclass Settings:\n    deco_poll_interval_sec: int = Field(default=60, ge=15)\n",
            )
            self.assertEqual(cg.check_src_python_file(root, "src/deco_dash/config.py"), [])

    def test_config_centralization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                "src/deco_dash/other.py",
                "from __future__ import annotations\nimport os\nX = os.environ.get('FOO')\n",
            )
            self.assertIn("CONFIG_CENTRALIZED", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/other.py")))

            _write(
                root,
                "src/deco_dash/other.py",
                "from __future__ import annotations\nfrom dotenv import load_dotenv\n",
            )
            self.assertIn("CONFIG_CENTRALIZED", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/other.py")))

            _write(
                root,
                "src/deco_dash/config.py",
                "from __future__ import annotations\nimport os\nX = os.getenv('FOO')\ndeco_poll_interval_sec: int = Field(default=60, ge=15)\n",
            )
            self.assertNotIn("CONFIG_CENTRALIZED", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/config.py")))

    def test_future_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(root, "src/deco_dash/mod.py", "x = 1\n")
            self.assertIn("FUTURE_ANNOTATIONS", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/mod.py")))

            _write(root, "src/deco_dash/mod.py", '"""Doc."""\nfrom __future__ import annotations\nx = 1\n')
            self.assertEqual(cg.check_src_python_file(root, "src/deco_dash/mod.py"), [])

    def test_no_secret_logging(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                "src/deco_dash/mod.py",
                "from __future__ import annotations\nlogger.info('pw=%s', settings.deco_password)\n",
            )
            self.assertIn("NO_SECRET_LOGGING", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/mod.py")))

            _write(
                root,
                "src/deco_dash/mod.py",
                "from __future__ import annotations\nlogger.info('configured=%s', bool(settings.deco_password))\n",
            )
            self.assertEqual(cg.check_src_python_file(root, "src/deco_dash/mod.py"), [])

    def test_sql_parameterized_and_wal_pragmas(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            bad_db = (
                "from __future__ import annotations\n"
                "async def q(conn, name):\n"
                "    sql = f'SELECT * FROM t WHERE n={name}'\n"
                "    await conn.execute(sql)\n"
                "    await conn.execute('SELECT %s' % name)\n"
                "    await conn.execute('SELECT {}'.format(name))\n"
            )
            _write(root, "src/deco_dash/db.py", bad_db)
            viols = cg.check_src_python_file(root, "src/deco_dash/db.py")
            self.assertIn("SQL_PARAMETERIZED", _rule_ids(viols))
            self.assertIn("SQLITE_WAL_PRAGMAS", _rule_ids(viols))
            self.assertEqual(len([v for v in viols if v.rule_id == "SQL_PARAMETERIZED"]), 3)

            good_db = (
                "from __future__ import annotations\n"
                "PRAGMAS = ('PRAGMA journal_mode=WAL;', 'PRAGMA synchronous=NORMAL;', 'PRAGMA busy_timeout=5000;')\n"
                "async def q(conn, name):\n"
                "    await conn.execute('SELECT * FROM t WHERE n=?', (name,))\n"
            )
            _write(root, "src/deco_dash/db.py", good_db)
            self.assertEqual(cg.check_src_python_file(root, "src/deco_dash/db.py"), [])

    def test_deco_client_read_only_retry_httpx_scheduler(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                "src/deco_dash/deco/client.py",
                "from __future__ import annotations\nimport httpx\nimport tenacity\n"
                "class DecoClient:\n"
                "    async def logout(self):\n"
                "        c = httpx.AsyncClient()\n"
                "        return {'operation': 'write'}\n",
            )
            viols = cg.check_src_python_file(root, "src/deco_dash/deco/client.py")
            ids = _rule_ids(viols)
            self.assertIn("DECO_FINALLY_LOGOUT", ids)
            self.assertIn("DECO_NO_RETRY_STORM", ids)
            self.assertIn("DECO_READ_ONLY", ids)
            self.assertIn("HTTPX_EXPLICIT_TIMEOUT", ids)

            _write(
                root,
                "src/deco_dash/deco/client.py",
                "from __future__ import annotations\nimport httpx\n"
                "class DecoClient:\n"
                "    async def logout(self):\n"
                "        pass\n"
                "    async def poll(self):\n"
                "        async with httpx.AsyncClient(timeout=10.0) as c:\n"
                "            try:\n"
                "                return {'operation': 'read'}\n"
                "            finally:\n"
                "                await self.logout()\n",
            )
            self.assertEqual(cg.check_src_python_file(root, "src/deco_dash/deco/client.py"), [])

            _write(root, "src/deco_dash/collectors/scheduler.py", "from __future__ import annotations\nx = 1\n")
            self.assertIn("SCHEDULER_MUTEX", _rule_ids(cg.check_src_python_file(root, "src/deco_dash/collectors/scheduler.py")))
            _write(
                root,
                "src/deco_dash/collectors/scheduler.py",
                "from __future__ import annotations\nimport asyncio\nLOCK = asyncio.Lock()\n",
            )
            self.assertEqual(cg.check_src_python_file(root, "src/deco_dash/collectors/scheduler.py"), [])

    def test_static_ui_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                "src/deco_dash/web/static/index.html",
                '<html><body><script src="https://cdn.example.com/a.js"></script><button onclick="go()">x</button></body></html>',
            )
            ids = _rule_ids(cg.check_static_ui_file(root, "src/deco_dash/web/static/index.html"))
            self.assertIn("UI_ZERO_CDN", ids)
            self.assertIn("UI_SEMANTIC_HTML", ids)
            self.assertIn("UI_VENDOR_ECHARTS", ids)

            _write(
                root,
                "src/deco_dash/web/static/app.js",
                "eval('1');\nel.innerHTML = `<div>${name}</div>`;\n",
            )
            ids_js = _rule_ids(cg.check_static_ui_file(root, "src/deco_dash/web/static/app.js"))
            self.assertIn("UI_XSS_SAFE", ids_js)

            _write(root, "src/deco_dash/web/static/vendor/echarts.min.js", "// vendored\n")
            _write(
                root,
                "src/deco_dash/web/static/index.html",
                "<!doctype html><html><body><header><h1>Deco</h1></header><main></main></body></html>",
            )
            _write(
                root,
                "src/deco_dash/web/static/app.js",
                'el.innerHTML = "";\nel.innerHTML = `<div>${escapeHtml(name)}</div>`;\n',
            )
            self.assertEqual(cg.check_static_ui_file(root, "src/deco_dash/web/static/index.html"), [])
            self.assertEqual(cg.check_static_ui_file(root, "src/deco_dash/web/static/app.js"), [])

    def test_no_skipped_tests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(
                root,
                "tests/test_x.py",
                "import pytest\n@pytest.mark.skip(reason='later')\ndef test_a():\n    pytest.skip('nope')\n",
            )
            viols = cg.check_test_python_file(root, "tests/test_x.py")
            self.assertEqual(len([v for v in viols if v.rule_id == "NO_SKIPPED_TESTS"]), 2)

            _write(root, "tests/test_x.py", "def test_a():\n    assert 1 == 1\n")
            self.assertEqual(cg.check_test_python_file(root, "tests/test_x.py"), [])

    def test_deploy_chmod_600(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write(root, "deploy/install-macos.sh", "#!/usr/bin/env bash\necho hi\n")
            self.assertIn("DEPLOY_CHMOD_600", _rule_ids(cg.check_deploy_install(root)))
            _write(root, "deploy/install-macos.sh", '#!/usr/bin/env bash\nchmod 600 "$ROOT/.env"\n')
            self.assertEqual(cg.check_deploy_install(root), [])

    def test_diff_size_and_pr_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _init_git_repo(root)
            _write(root, "a.txt", "base\n")
            base = _git_commit_all(root, "Initial commit")

            # Add > 300 lines in excluded files (should pass)
            _write(root, "uv.lock", "x\n" * 350)
            _write(root, "src/deco_dash/web/static/vendor/echarts.min.js", "y\n" * 350)
            head_ok = _git_commit_all(root, "Update lockfile and vendor bundle")
            self.assertEqual(cg.check_diff_size(root, base, head_ok), [])

            # Add > 300 lines in tracked source (should fail unless overridden)
            _write(root, "big.txt", "z\n" * 305)
            head_big = _git_commit_all(root, "Add big file with trailing period.")
            self.assertIn("DIFF_SIZE", _rule_ids(cg.check_diff_size(root, base, head_big)))
            self.assertEqual(cg.check_diff_size(root, base, head_big, allow_size_override=True), [])

            # PR checks: bad branch, missing Closes #N, trailing period commit
            pr_bad = cg.check_pr(root, base, head_big, "random-branch", "no link here", "")
            ids = _rule_ids(pr_bad)
            self.assertIn("DIFF_SIZE", ids)
            self.assertIn("PR_BRANCH", ids)
            self.assertIn("PR_BODY_CLOSES", ids)
            self.assertIn("COMMIT_MSG", ids)

            # PR checks: valid branch, Closes #3, size:override, clean commit
            _write(root, "small.txt", "ok\n")
            head_clean = _git_commit_all(root, "Add small feature (#3)")
            pr_ok = cg.check_pr(root, head_big, head_clean, "feat/3-small", "Closes #3\n", "")
            self.assertEqual(pr_ok, [])
            pr_override = cg.check_pr(root, base, head_big, "feat/3-big", "Closes #3", "size:override")
            # Only the trailing-period commit remains a failure.
            self.assertEqual(_rule_ids(pr_override), {"COMMIT_MSG"})

            # Over-length commit subject check
            self.assertIn("COMMIT_MSG", _rule_ids(cg.check_commit_subject("A" * 73)))
            self.assertEqual(cg.check_commit_subject("A" * 72), [])


class TestGuardOwnerActionsHook(unittest.TestCase):
    def test_file_tools_secrets_and_self_tamper(self) -> None:
        for tool in ("read_file", "edit_file", "write_file"):
            for secret_path in (".env", "/tmp/.env.local", "foo.pem", "bar.key", "id_ed25519"):
                res = _run_guard_hook(tool, {"Path": secret_path})
                self.assertEqual(res["decision"], "deny", f"{tool} {secret_path}: {res}")
            res_ex = _run_guard_hook(tool, {"Path": str(REPO_ROOT / ".env.example")})
            self.assertEqual(res_ex["decision"], "allow", f"{tool} .env.example: {res_ex}")

        for guarded in (
            ".agents/hooks.json",
            ".agents/hooks/guard-owner-actions.sh",
            "scripts/check_guardrails.py",
            "scripts/test_guardrails.py",
            ".githooks/pre-commit",
            ".github/workflows/ci.yml",
        ):
            for tool in ("edit_file", "write_file"):
                res = _run_guard_hook(tool, {"Path": str(REPO_ROOT / guarded)})
                self.assertEqual(res["decision"], "force_ask", f"{tool} {guarded}: {res}")

    def test_run_command_deny(self) -> None:
        deny_cmds = [
            "cat .env",
            "python3 -c \"open('.env')\"",
            "git add .env",
            "printenv",
            "echo $DECO_PASSWORD",
            "git push --force",
            "git push -f origin main",
            "git push origin +main",
            "gh secret list",
            "rtk git push --force",
            "rtk bypass git add .env",
            "rtk gh secret list",
        ]
        for cmd in deny_cmds:
            res = _run_guard_hook("run_command", {"CommandLine": cmd})
            self.assertEqual(res["decision"], "deny", f"{cmd}: {res}")

    def test_run_command_force_ask(self) -> None:
        ask_cmds = [
            "deco-dash discover",
            ".venv/bin/deco-dash discover",
            "python3 -m deco_dash discover",
            "uv run python -m deco_dash.cli speedtest",
            "deco-dash serve",
            "launchctl list",
            "bash /tmp/deploy/install-macos.sh",
            "curl https://192.168.1.1",
            "gh pr create --title test",
            "gh issue create --title test",
            "gh pr merge 1",
            "gh workflow run ci.yml",
            "gh api repos/nimeshjm/tplink-dashboard",
            'git commit -m "x"',
            "git push",
            'rtk git commit -m "x"',
            "rtk deco-dash discover",
            "rtk bypass gh pr create --title test",
        ]
        for cmd in ask_cmds:
            res = _run_guard_hook("run_command", {"CommandLine": cmd})
            self.assertEqual(res["decision"], "force_ask", f"{cmd}: {res}")

    def test_run_command_allow(self) -> None:
        allow_cmds = [
            "deco-dash serve --demo",
            "deco-dash discover --help",
            "cat .env.example",
            "git status",
            "git diff",
            "gh issue list",
            "gh pr view 1",
            "python3 scripts/check_guardrails.py --mode repo",
            "python3 -m unittest scripts/test_guardrails.py -v",
            "shellcheck -x .agents/hooks/*.sh .githooks/*",
            "rtk git status",
            "rtk gh issue list",
        ]
        for cmd in allow_cmds:
            res = _run_guard_hook("run_command", {"CommandLine": cmd})
            self.assertEqual(res["decision"], "allow", f"{cmd}: {res}")


class TestPostEditCheckHook(unittest.TestCase):
    def test_post_edit_flags_violation_and_allows_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = pathlib.Path(td) / "bad.txt"
            bad.write_text("-----BEGIN RSA PRIVATE KEY-----\n", encoding="utf-8")
            # Hook checks files inside REPO_ROOT; verify clean repo file returns {}.
            clean_res = _run_post_edit_hook(REPO_ROOT / ".python-version")
            self.assertEqual(clean_res, {})

            # Temporarily place a violating file under REPO_ROOT/scripts/ (ignored by nothing, removed in finally).
            temp_rel = REPO_ROOT / "tmp_post_edit_probe.txt"
            try:
                temp_rel.write_text("leak=A8:5E:45:11:22:33\n", encoding="utf-8")
                res = _run_post_edit_hook(temp_rel)
                self.assertIn("overwriteResult", res)
                self.assertIn("NO_REAL_MAC", res["overwriteResult"])
            finally:
                if temp_rel.exists():
                    temp_rel.unlink()

    def test_post_edit_runs_zizmor_on_dependabot_and_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bin_dir = pathlib.Path(td)
            fake_zizmor = bin_dir / "zizmor"
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"

            # Case 1: pass — require --offline flag and exit 0.
            fake_zizmor.write_text(
                "#!/usr/bin/env bash\n"
                "for arg in \"$@\"; do\n"
                "  if [[ \"$arg\" == \"--offline\" ]]; then\n"
                "    exit 0\n"
                "  fi\n"
                "done\n"
                "echo 'missing --offline' >&2\n"
                "exit 2\n",
                encoding="utf-8",
            )
            fake_zizmor.chmod(fake_zizmor.stat().st_mode | stat.S_IXUSR)
            self.assertEqual(
                _run_post_edit_hook(REPO_ROOT / ".github/dependabot.yml", env=env), {}
            )
            self.assertEqual(
                _run_post_edit_hook(REPO_ROOT / ".github/workflows/ci.yml", env=env), {}
            )

            # Case 2: fail — surface zizmor failure under [zizmor].
            fake_zizmor.write_text(
                "#!/usr/bin/env bash\n"
                "echo 'warning[dependabot-cooldown]: insufficient cooldown' >&2\n"
                "exit 13\n",
                encoding="utf-8",
            )
            fake_zizmor.chmod(fake_zizmor.stat().st_mode | stat.S_IXUSR)
            res = _run_post_edit_hook(REPO_ROOT / ".github/dependabot.yml", env=env)
            self.assertIn("overwriteResult", res)
            self.assertIn("[zizmor]", res["overwriteResult"])
            self.assertIn("dependabot-cooldown", res["overwriteResult"])


if __name__ == "__main__":
    unittest.main()
