#!/usr/bin/env python3
"""Deterministic guardrail checker for tplink-dashboard (Python 3.9+ stdlib)."""

from __future__ import annotations

import argparse
import ast
import json
import os
import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Optional, Sequence, Set, Tuple


@dataclass(frozen=True)
class Violation:
    rule_id: str
    message: str
    path: str = ""
    line: int = 0

    def format(self) -> str:
        if self.path and self.line > 0:
            return f"{self.path}:{self.line}: [{self.rule_id}] {self.message}"
        if self.path:
            return f"{self.path}: [{self.rule_id}] {self.message}"
        return f"[{self.rule_id}] {self.message}"


FORBIDDEN_NODE_DOCKER_NAMES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
    }
)

PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
MAC_RE = re.compile(
    r"(?<![0-9A-Fa-f:-])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])"
)
ENV_FILE_RE = re.compile(r"^\.env($|\.)")
KEY_FILE_RE = re.compile(r"\.(pem|key)$")
DB_FILE_RE = re.compile(r"^data/[^/]+\.db([-.].*)?$")
SECRET_IDENT_RE = re.compile(r"(deco_password|sysauth|stok)", re.IGNORECASE)
BRANCH_RE = re.compile(r"^(feat|fix|chore|docs)/[0-9]+-[a-z0-9-]+$")
CLOSES_RE = re.compile(r"(?i)\bCloses\s+#[0-9]+\b")
REQUIRES_PY_RE = re.compile(r'requires-python\s*=\s*["\'][^"\']*>=3\.15')
COMMIT_SKIP_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ")
DIFF_MAX_LINES = 300
DIFF_MAX_FILES = 8
CONTEXT_CHAR_BUDGET = 60000
RULE_MAX_BYTES = 24000

SECRET_SCAN_EXCLUDE_REL = frozenset(
    {
        "scripts/check_guardrails.py",
        "scripts/test_guardrails.py",
    }
)

EXTERNAL_URL_RE = re.compile(r"https?://", re.IGNORECASE)
PROTO_REL_URL_RE = re.compile(r"""(?:src|href)\s*=\s*["']\s*//|url\(\s*["']?\s*//""", re.IGNORECASE)
CSS_IMPORT_RE = re.compile(r"@import\b", re.IGNORECASE)
CDN_DOMAIN_RE = re.compile(
    r"(googleapis\.com|gstatic\.com|cdnjs\.|jsdelivr\.net|unpkg\.com)",
    re.IGNORECASE,
)
JS_DANGEROUS_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\beval\s*\("), "eval() is forbidden in offline SPA"),
    (re.compile(r"\bnew\s+Function\s*\("), "new Function() is forbidden in offline SPA"),
    (re.compile(r"\bdocument\.write\s*\("), "document.write() is forbidden in offline SPA"),
    (re.compile(r"\.outerHTML\b"), "outerHTML is forbidden; use textContent or escapeHtml()"),
    (
        re.compile(r"\.insertAdjacentHTML\s*\("),
        "insertAdjacentHTML() is forbidden; use DOM APIs or escapeHtml()",
    ),
)
INNER_HTML_ASSIGN_RE = re.compile(r"\.innerHTML\s*\+?=\s*")
INLINE_EVENT_RE = re.compile(r"""<[^>]*\bon[a-z]+\s*=""", re.IGNORECASE)
JAVASCRIPT_URL_RE = re.compile(r"""(?:href|src|action)\s*=\s*["']\s*javascript:""", re.IGNORECASE)
LOG_METHOD_NAMES = frozenset(
    {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}
)
SQL_METHOD_NAMES = frozenset({"execute", "executemany", "executescript"})
HTTPX_METHODS = frozenset(
    {"AsyncClient", "Client", "get", "post", "put", "patch", "delete", "request"}
)
DECO_MUTATION_OPS = frozenset({"write", "set", "delete", "reboot", "remove"})
DECO_RETRY_LIBS = frozenset({"tenacity", "backoff", "retrying"})
DOTENV_IMPORTS = frozenset({"dotenv", "load_dotenv", "dotenv_values"})


def _repo_root_default() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


def _run_git(root: pathlib.Path, args: Sequence[str], check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(root),
        text=True,
        capture_output=True,
        check=check,
    )


def _to_rel(root: pathlib.Path, path: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _is_binary_bytes(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def _read_text_safe(path: pathlib.Path) -> Optional[str]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if _is_binary_bytes(data):
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def _is_allowed_mac(mac: str) -> bool:
    norm = mac.lower().replace("-", ":")
    if norm in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"):
        return True
    if norm.startswith("00:00:5e:00:52:") or norm.startswith("00:00:5e:00:53:"):
        return True
    first_octet = int(norm.split(":", 1)[0], 16)
    return (first_octet & 0x02) != 0


def _is_forbidden_secret_path(rel: str) -> bool:
    base = rel.rsplit("/", 1)[-1]
    if base == ".env.example":
        return False
    if ENV_FILE_RE.match(base):
        return True
    if KEY_FILE_RE.search(base):
        return True
    if base in ("id_rsa", "id_ed25519", "id_ecdsa"):
        return True
    if DB_FILE_RE.match(rel):
        return True
    return False


def _is_diff_excluded(rel: str) -> bool:
    return rel == "uv.lock" or rel.startswith("src/deco_dash/web/static/vendor/")


def _is_vendor_static(rel: str) -> bool:
    return rel.startswith("src/deco_dash/web/static/vendor/")


def _list_repo_files(root: pathlib.Path) -> List[str]:
    proc = _run_git(root, ["ls-files", "-z"])
    if proc.returncode == 0 and proc.stdout:
        files = [f for f in proc.stdout.split("\x00") if f and (root / f).is_file()]
        return sorted(files)
    # Fallback for non-git temporary test directories.
    results: List[str] = []
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts or not p.is_file():
            continue
        results.append(_to_rel(root, p))
    return results


def _list_staged_files(root: pathlib.Path) -> List[str]:
    proc = _run_git(root, ["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"])
    if proc.returncode != 0:
        return []
    return [f for f in proc.stdout.split("\x00") if f]


def check_forbidden_paths(rels: Sequence[str]) -> List[Violation]:
    out: List[Violation] = []
    for rel in rels:
        if _is_forbidden_secret_path(rel):
            out.append(
                Violation(
                    "NO_TRACKED_SECRETS",
                    "Forbidden secret/key/database file must never be tracked or staged",
                    rel,
                )
            )
    return out


def check_no_node_docker(root: pathlib.Path, rels: Sequence[str]) -> List[Violation]:
    out: List[Violation] = []
    for rel in rels:
        base = rel.rsplit("/", 1)[-1]
        if base in FORBIDDEN_NODE_DOCKER_NAMES:
            out.append(
                Violation(
                    "NO_NODE_DOCKER",
                    f"Node.js/Docker file '{base}' is forbidden in this zero-Node/zero-Docker repo",
                    rel,
                )
            )
    return out


def check_gitignore(root: pathlib.Path) -> List[Violation]:
    path = root / ".gitignore"
    if not path.is_file():
        return []
    text = _read_text_safe(path) or ""
    lines = {ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")}
    out: List[Violation] = []
    required_checks = (
        (".env", lambda s: ".env" in s),
        ("*.pem", lambda s: "*.pem" in s),
        ("*.key", lambda s: "*.key" in s),
        (".venv/", lambda s: any(x in s for x in (".venv/", ".venv"))),
        ("data/*.db*", lambda s: any("data/" in x and ".db" in x for x in s)),
    )
    for label, pred in required_checks:
        if not pred(lines):
            out.append(
                Violation(
                    "GITIGNORE_SECRETS",
                    f".gitignore must exclude '{label}'",
                    ".gitignore",
                )
            )
    return out


def check_secret_literals_and_macs(root: pathlib.Path, rel: str) -> List[Violation]:
    if rel in SECRET_SCAN_EXCLUDE_REL or _is_vendor_static(rel):
        return []
    path = root / rel
    if not path.is_file():
        return []
    text = _read_text_safe(path)
    if text is None:
        return []
    out: List[Violation] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if PRIVATE_KEY_RE.search(line):
            out.append(
                Violation(
                    "NO_SECRET_LITERALS",
                    "PEM private key material is forbidden in repository files",
                    rel,
                    lineno,
                )
            )
        for m in MAC_RE.finditer(line):
            mac = m.group(0)
            if not _is_allowed_mac(mac):
                out.append(
                    Violation(
                        "NO_REAL_MAC",
                        f"Possible real vendor OUI MAC address '{mac}'; use a locally administered (02:..) or RFC 7042 (00:00:5E:00:53:..) placeholder",
                        rel,
                        lineno,
                    )
                )
    return out


def check_python_version_pin(root: pathlib.Path) -> List[Violation]:
    out: List[Violation] = []
    pv = root / ".python-version"
    if pv.is_file():
        content = (_read_text_safe(pv) or "").strip()
        if not content.startswith("3.15"):
            out.append(
                Violation(
                    "PYTHON_VERSION_PIN",
                    f".python-version must start with '3.15' (got '{content}')",
                    ".python-version",
                    1,
                )
            )
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = _read_text_safe(pyproject) or ""
        if not REQUIRES_PY_RE.search(text):
            out.append(
                Violation(
                    "PYTHON_VERSION_PIN",
                    "pyproject.toml must declare requires-python containing '>=3.15'",
                    "pyproject.toml",
                )
            )
    return out


def check_env_example(root: pathlib.Path) -> List[Violation]:
    path = root / ".env.example"
    if not path.is_file():
        return []
    text = _read_text_safe(path) or ""
    out: List[Violation] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if key == "DECO_PASSWORD" and val != "":
            out.append(
                Violation(
                    "ENV_EXAMPLE_SAFE",
                    "DECO_PASSWORD in .env.example must be empty",
                    ".env.example",
                    lineno,
                )
            )
        elif key == "DECO_POLL_INTERVAL_SEC":
            try:
                ival = int(val)
            except ValueError:
                out.append(
                    Violation(
                        "ENV_EXAMPLE_SAFE",
                        f"DECO_POLL_INTERVAL_SEC must be an integer >= 15 (got '{val}')",
                        ".env.example",
                        lineno,
                    )
                )
            else:
                if ival < 15:
                    out.append(
                        Violation(
                            "ENV_EXAMPLE_SAFE",
                            f"DECO_POLL_INTERVAL_SEC must be >= 15 (got {ival})",
                            ".env.example",
                            lineno,
                        )
                    )
        elif key == "DECO_HOST" and not val.startswith("https://"):
            out.append(
                Violation(
                    "ENV_EXAMPLE_SAFE",
                    f"DECO_HOST must use https:// (got '{val}')",
                    ".env.example",
                    lineno,
                )
            )
    return out


def _is_docstring_expr(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _node_contains_secret_ident(node: ast.AST) -> Optional[str]:
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and SECRET_IDENT_RE.search(child.id):
            return child.id
        if isinstance(child, ast.Attribute) and SECRET_IDENT_RE.search(child.attr):
            return child.attr
    return None


def _is_safe_secret_bool_expr(node: ast.AST) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return True
    if isinstance(node, ast.Compare):
        if all(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
            if all(isinstance(c, ast.Constant) and c.value is None for c in node.comparators):
                return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "bool":
        return True
    return False


def _is_dynamic_sql_expr(node: ast.AST, tainted: Set[str]) -> bool:
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        if not (isinstance(node.left, ast.Constant) and isinstance(node.right, ast.Constant)):
            return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return True
    if isinstance(node, ast.Name) and node.id in tainted:
        return True
    return False


def _collect_tainted_names_in_scope(stmts: Sequence[ast.stmt]) -> Set[str]:
    tainted: Set[str] = set()
    # Simple fixed-point over direct statements in the scope (skipping nested defs).
    nodes: List[ast.stmt] = []

    def _walk_scope(body: Sequence[ast.stmt]) -> None:
        for st in body:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            nodes.append(st)
            for attr in ("body", "orelse", "finalbody"):
                sub = getattr(st, attr, None)
                if isinstance(sub, list):
                    _walk_scope(sub)
            if isinstance(st, ast.Try):
                for h in st.handlers:
                    _walk_scope(h.body)

    _walk_scope(stmts)
    for _ in range(3):
        changed = False
        for st in nodes:
            target_names: List[str] = []
            val: Optional[ast.AST] = None
            if isinstance(st, ast.Assign):
                val = st.value
                for t in st.targets:
                    if isinstance(t, ast.Name):
                        target_names.append(t.id)
            elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name) and st.value is not None:
                val = st.value
                target_names.append(st.target.id)
            elif isinstance(st, ast.AugAssign) and isinstance(st.target, ast.Name):
                if isinstance(st.op, ast.Add) and not isinstance(st.value, ast.Constant):
                    if st.target.id not in tainted:
                        tainted.add(st.target.id)
                        changed = True
                continue
            if val is not None and _is_dynamic_sql_expr(val, tainted):
                for name in target_names:
                    if name not in tainted:
                        tainted.add(name)
                        changed = True
        if not changed:
            break
    return tainted


def _check_sql_in_scope(stmts: Sequence[ast.stmt], rel: str, out: List[Violation]) -> None:
    tainted = _collect_tainted_names_in_scope(stmts)
    # Walk nodes excluding nested defs to avoid double-reporting.
    stack: List[ast.AST] = list(stmts)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _check_sql_in_scope(node.body, rel, out)
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in SQL_METHOD_NAMES and node.args:
                if _is_dynamic_sql_expr(node.args[0], tainted):
                    out.append(
                        Violation(
                            "SQL_PARAMETERIZED",
                            f"Dynamic SQL passed to .{node.func.attr}(); use parameterized '?' placeholders only",
                            rel,
                            getattr(node, "lineno", 0),
                        )
                    )
        for child in ast.iter_child_nodes(node):
            stack.append(child)


def _check_config_poll_floor(tree: ast.Module, rel: str) -> List[Violation]:
    out: List[Violation] = []
    found_field = False
    default_ok = False
    bound_ok = False
    validator_ok = False

    def _const_num(n: ast.AST) -> Optional[float]:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        return None

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_src = ast.dump(node)
            if "deco_poll_interval_sec" in fn_src or "poll_interval" in node.name:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Compare) and sub.comparators:
                        for op, comp in zip(sub.ops, sub.comparators):
                            num = _const_num(comp)
                            if isinstance(op, ast.Lt) and num is not None and num >= 15:
                                validator_ok = True
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "deco_poll_interval_sec":
                found_field = True
                val = node.value
                if val is None:
                    continue
                direct = _const_num(val)
                if direct is not None:
                    default_ok = direct >= 15
                    if direct < 15:
                        out.append(
                            Violation(
                                "POLL_INTERVAL_FLOOR",
                                f"deco_poll_interval_sec default must be >= 15 (got {int(direct)})",
                                rel,
                                node.lineno,
                            )
                        )
                elif isinstance(val, ast.Call):
                    if val.args:
                        arg0 = _const_num(val.args[0])
                        if arg0 is not None:
                            default_ok = arg0 >= 15
                            if arg0 < 15:
                                out.append(
                                    Violation(
                                        "POLL_INTERVAL_FLOOR",
                                        f"deco_poll_interval_sec default must be >= 15 (got {int(arg0)})",
                                        rel,
                                        node.lineno,
                                    )
                                )
                    for kw in val.keywords:
                        if kw.arg == "default":
                            d = _const_num(kw.value)
                            if d is not None:
                                default_ok = d >= 15
                                if d < 15:
                                    out.append(
                                        Violation(
                                            "POLL_INTERVAL_FLOOR",
                                            f"deco_poll_interval_sec default must be >= 15 (got {int(d)})",
                                            rel,
                                            node.lineno,
                                        )
                                    )
                        elif kw.arg == "ge":
                            g = _const_num(kw.value)
                            if g is not None and g >= 15:
                                bound_ok = True
                            elif g is not None and g < 15:
                                out.append(
                                    Violation(
                                        "POLL_INTERVAL_FLOOR",
                                        f"deco_poll_interval_sec Field(ge=...) must be >= 15 (got {int(g)})",
                                        rel,
                                        node.lineno,
                                    )
                                )
    if not found_field:
        out.append(
            Violation(
                "POLL_INTERVAL_FLOOR",
                "config.py must define deco_poll_interval_sec with default >= 15 and ge >= 15 (or < 15 validator)",
                rel,
            )
        )
    elif not default_ok:
        out.append(
            Violation(
                "POLL_INTERVAL_FLOOR",
                "deco_poll_interval_sec must have a numeric default >= 15",
                rel,
            )
        )
    elif not (bound_ok or validator_ok):
        out.append(
            Violation(
                "POLL_INTERVAL_FLOOR",
                "deco_poll_interval_sec must enforce >= 15 via Field(ge=15) or a validator checking < 15",
                rel,
            )
        )
    return out


def _check_deco_client(tree: ast.Module, rel: str) -> List[Violation]:
    out: List[Violation] = []
    defines_logout = False
    calls_logout_in_finally = False
    calls_logout_in_aexit = False

    def _has_logout_call(nodes: Sequence[ast.AST]) -> bool:
        for st in nodes:
            for sub in ast.walk(st):
                if isinstance(sub, ast.Call):
                    f = sub.func
                    if isinstance(f, ast.Attribute) and f.attr == "logout":
                        return True
                    if isinstance(f, ast.Name) and f.id == "logout":
                        return True
        return False

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "logout":
                defines_logout = True
            if node.name == "__aexit__" and _has_logout_call(node.body):
                calls_logout_in_aexit = True
        if isinstance(node, ast.Try) and node.finalbody:
            if _has_logout_call(node.finalbody):
                calls_logout_in_finally = True

    if not defines_logout:
        out.append(
            Violation(
                "DECO_FINALLY_LOGOUT",
                "Deco client must define logout()",
                rel,
            )
        )
    if not (calls_logout_in_finally or calls_logout_in_aexit):
        out.append(
            Violation(
                "DECO_FINALLY_LOGOUT",
                "Deco client must invoke logout() inside a try...finally block or __aexit__()",
                rel,
            )
        )
    return out


def _check_deco_read_only_and_no_retry(tree: ast.Module, rel: str) -> List[Violation]:
    out: List[Violation] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in DECO_RETRY_LIBS:
                    out.append(
                        Violation(
                            "DECO_NO_RETRY_STORM",
                            f"Retry library '{top}' is forbidden under src/deco_dash/deco/ (use explicit backoff, never retry storms)",
                            rel,
                            node.lineno,
                        )
                    )
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".", 1)[0]
            if top in DECO_RETRY_LIBS:
                out.append(
                    Violation(
                        "DECO_NO_RETRY_STORM",
                        f"Retry library '{top}' is forbidden under src/deco_dash/deco/ (use explicit backoff, never retry storms)",
                        rel,
                        node.lineno,
                    )
                )
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (
                    isinstance(k, ast.Constant)
                    and k.value == "operation"
                    and isinstance(v, ast.Constant)
                    and isinstance(v.value, str)
                    and v.value.lower() in DECO_MUTATION_OPS
                ):
                    out.append(
                        Violation(
                            "DECO_READ_ONLY",
                            f"Mutating Deco operation '{v.value}' is forbidden; router access must remain read-only",
                            rel,
                            getattr(v, "lineno", 0),
                        )
                    )
    return out


def check_src_python_file(root: pathlib.Path, rel: str) -> List[Violation]:
    path = root / rel
    if not path.is_file():
        return []
    text = _read_text_safe(path)
    if text is None:
        return []
    out: List[Violation] = []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        out.append(Violation("PYTHON_SYNTAX", str(exc), rel, exc.lineno or 0))
        return out

    # FUTURE_ANNOTATIONS: require when module has code beyond optional docstring.
    body = tree.body
    if body:
        idx = 1 if _is_docstring_expr(body[0]) else 0
        if idx < len(body):
            first = body[idx]
            ok_future = (
                isinstance(first, ast.ImportFrom)
                and first.module == "__future__"
                and any(a.name == "annotations" for a in first.names)
            )
            if not ok_future:
                out.append(
                    Violation(
                        "FUTURE_ANNOTATIONS",
                        "First non-docstring statement must be 'from __future__ import annotations'",
                        rel,
                        getattr(first, "lineno", 1),
                    )
                )

    # CONFIG_CENTRALIZED (outside config.py)
    if rel != "src/deco_dash/config.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if node.value.id == "os" and node.attr in ("environ", "getenv"):
                    out.append(
                        Violation(
                            "CONFIG_CENTRALIZED",
                            f"os.{node.attr} is forbidden outside src/deco_dash/config.py",
                            rel,
                            node.lineno,
                        )
                    )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".", 1)[0] == "dotenv":
                        out.append(
                            Violation(
                                "CONFIG_CENTRALIZED",
                                "Importing dotenv is forbidden outside src/deco_dash/config.py",
                                rel,
                                node.lineno,
                            )
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").split(".", 1)[0]
                if mod == "dotenv" or any(a.name in DOTENV_IMPORTS for a in node.names):
                    out.append(
                        Violation(
                            "CONFIG_CENTRALIZED",
                            "Importing dotenv helpers is forbidden outside src/deco_dash/config.py",
                            rel,
                            node.lineno,
                        )
                    )
            elif isinstance(node, ast.Call):
                is_open = (isinstance(node.func, ast.Name) and node.func.id == "open") or (
                    isinstance(node.func, ast.Attribute) and node.func.attr in ("read_text", "read_bytes")
                )
                if is_open:
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            base = arg.value.rsplit("/", 1)[-1]
                            if base == ".env" or (base.startswith(".env.") and base != ".env.example"):
                                out.append(
                                    Violation(
                                        "CONFIG_CENTRALIZED",
                                        "Reading .env directly is forbidden outside src/deco_dash/config.py",
                                        rel,
                                        node.lineno,
                                    )
                                )

    # NO_SECRET_LOGGING
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            is_print = (isinstance(node.func, ast.Name) and node.func.id == "print") or (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "print"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "console"
            )
            is_log = isinstance(node.func, ast.Attribute) and node.func.attr in LOG_METHOD_NAMES
            if not (is_print or is_log):
                continue
            for arg in list(node.args) + [kw.value for kw in node.keywords]:
                if _is_safe_secret_bool_expr(arg):
                    continue
                ident = _node_contains_secret_ident(arg)
                if ident is not None:
                    # Check if the identifier is only used inside a safe boolean sub-expression.
                    unsafe = False
                    parent_safe: Set[int] = set()
                    for sub in ast.walk(arg):
                        if _is_safe_secret_bool_expr(sub):
                            for inner in ast.walk(sub):
                                if inner is not sub:
                                    parent_safe.add(id(inner))
                    for sub in ast.walk(arg):
                        if id(sub) in parent_safe:
                            continue
                        if isinstance(sub, ast.Name) and SECRET_IDENT_RE.search(sub.id):
                            unsafe = True
                            break
                        if isinstance(sub, ast.Attribute) and SECRET_IDENT_RE.search(sub.attr):
                            unsafe = True
                            break
                    if unsafe:
                        out.append(
                            Violation(
                                "NO_SECRET_LOGGING",
                                f"Potential secret '{ident}' passed to log/print call",
                                rel,
                                node.lineno,
                            )
                        )
                        break

    # SQL_PARAMETERIZED
    _check_sql_in_scope(tree.body, rel, out)

    # HTTPX_EXPLICIT_TIMEOUT
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name) and node.func.value.id == "httpx":
                if node.func.attr in HTTPX_METHODS:
                    if not any(kw.arg == "timeout" for kw in node.keywords):
                        out.append(
                            Violation(
                                "HTTPX_EXPLICIT_TIMEOUT",
                                f"httpx.{node.func.attr}() must specify an explicit timeout= argument",
                                rel,
                                node.lineno,
                            )
                        )

    # File-specific rules
    if rel == "src/deco_dash/config.py":
        out.extend(_check_config_poll_floor(tree, rel))

    if rel == "src/deco_dash/db.py":
        if not re.search(r"journal_mode\s*=\s*WAL", text, re.IGNORECASE):
            out.append(Violation("SQLITE_WAL_PRAGMAS", "db.py must set PRAGMA journal_mode=WAL", rel))
        if not re.search(r"synchronous\s*=\s*NORMAL", text, re.IGNORECASE):
            out.append(Violation("SQLITE_WAL_PRAGMAS", "db.py must set PRAGMA synchronous=NORMAL", rel))
        if not re.search(r"busy_timeout\s*=\s*5000", text, re.IGNORECASE):
            out.append(Violation("SQLITE_WAL_PRAGMAS", "db.py must set PRAGMA busy_timeout=5000", rel))

    if rel == "src/deco_dash/deco/client.py":
        out.extend(_check_deco_client(tree, rel))

    if rel.startswith("src/deco_dash/deco/"):
        out.extend(_check_deco_read_only_and_no_retry(tree, rel))

    if rel == "src/deco_dash/collectors/scheduler.py":
        uses_lock = any(
            (isinstance(n, ast.Name) and n.id == "Lock")
            or (isinstance(n, ast.Attribute) and n.attr == "Lock")
            for n in ast.walk(tree)
        )
        if not uses_lock:
            out.append(
                Violation(
                    "SCHEDULER_MUTEX",
                    "scheduler.py must use Lock (asyncio.Lock) to serialize Deco polls / speedtests",
                    rel,
                )
            )

    return out


def check_test_python_file(root: pathlib.Path, rel: str) -> List[Violation]:
    path = root / rel
    if not path.is_file():
        return []
    text = _read_text_safe(path)
    if text is None:
        return []
    out: List[Violation] = []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        out.append(Violation("PYTHON_SYNTAX", str(exc), rel, exc.lineno or 0))
        return out

    def _dotted_name(n: ast.AST) -> str:
        parts: List[str] = []
        cur: ast.AST = n
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return ".".join(reversed(parts))

    forbidden_marks = {"pytest.mark.skip", "pytest.mark.skipif", "pytest.mark.xfail"}
    forbidden_calls = {"pytest.skip", "unittest.skip", "unittest.skipIf", "unittest.skipUnless"}

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                target = dec.func if isinstance(dec, ast.Call) else dec
                name = _dotted_name(target)
                if name in forbidden_marks or name in forbidden_calls:
                    out.append(
                        Violation(
                            "NO_SKIPPED_TESTS",
                            f"Skipped/xfail test decorator '{name}' is forbidden",
                            rel,
                            getattr(dec, "lineno", node.lineno),
                        )
                    )
        if isinstance(node, ast.Call):
            name = _dotted_name(node.func)
            if name in forbidden_calls:
                out.append(
                    Violation(
                        "NO_SKIPPED_TESTS",
                        f"Calling '{name}()' to skip tests is forbidden",
                        rel,
                        node.lineno,
                    )
                )
    return out


def _is_safe_inner_html_rhs(rhs: str) -> bool:
    s = rhs.strip()
    if s in ('""', "''", "``"):
        return True
    # Direct escapeHtml(...) expression (no trailing concatenation)
    if s.startswith("escapeHtml(") and s.endswith(")"):
        depth = 0
        for i, ch in enumerate(s):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(s) - 1:
                    return False
        return depth == 0
    # Template literal where every ${...} is escapeHtml(...), Number(...), or numeric literal.
    if s.startswith("`") and s.endswith("`") and len(s) >= 2:
        inner = s[1:-1]
        i = 0
        while i < len(inner):
            idx = inner.find("${", i)
            if idx == -1:
                break
            depth = 1
            j = idx + 2
            while j < len(inner) and depth > 0:
                if inner[j] == "{":
                    depth += 1
                elif inner[j] == "}":
                    depth -= 1
                j += 1
            if depth != 0:
                return False
            expr = inner[idx + 2 : j - 1].strip()
            safe_expr = (
                expr.startswith("escapeHtml(")
                or expr.startswith("Number(")
                or bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", expr))
            )
            if not safe_expr:
                return False
            i = j
        return True
    return False


def check_static_ui_file(root: pathlib.Path, rel: str) -> List[Violation]:
    if _is_vendor_static(rel):
        return []
    path = root / rel
    if not path.is_file():
        return []
    ext = path.suffix.lower()
    if ext not in (".html", ".css", ".js"):
        return []
    text = _read_text_safe(path)
    if text is None:
        return []
    out: List[Violation] = []
    lines = text.splitlines()

    # UI_ZERO_CDN
    for lineno, line in enumerate(lines, 1):
        if EXTERNAL_URL_RE.search(line):
            out.append(Violation("UI_ZERO_CDN", "External http(s):// URL is forbidden in offline SPA", rel, lineno))
        if PROTO_REL_URL_RE.search(line):
            out.append(Violation("UI_ZERO_CDN", "Protocol-relative // URL is forbidden in offline SPA", rel, lineno))
        if CDN_DOMAIN_RE.search(line):
            out.append(Violation("UI_ZERO_CDN", "External CDN domain reference is forbidden in offline SPA", rel, lineno))
        if ext == ".css" and CSS_IMPORT_RE.search(line):
            out.append(Violation("UI_ZERO_CDN", "CSS @import is forbidden in offline SPA", rel, lineno))

    # UI_XSS_SAFE (JS)
    if ext == ".js":
        for lineno, line in enumerate(lines, 1):
            for pat, msg in JS_DANGEROUS_PATTERNS:
                if pat.search(line):
                    out.append(Violation("UI_XSS_SAFE", msg, rel, lineno))
        for m in INNER_HTML_ASSIGN_RE.finditer(text):
            start = m.end()
            # Scan until ';' or end-of-line for single-line/template assignments.
            semi = text.find(";", start)
            end = semi if semi != -1 else text.find("\n", start)
            if end == -1:
                end = len(text)
            rhs = text[start:end].strip()
            if not _is_safe_inner_html_rhs(rhs):
                lineno = text.count("\n", 0, m.start()) + 1
                out.append(
                    Violation(
                        "UI_XSS_SAFE",
                        "Unsafe .innerHTML assignment; use textContent or wrap every interpolation in escapeHtml()",
                        rel,
                        lineno,
                    )
                )

    # UI_SEMANTIC_HTML + UI_VENDOR_ECHARTS (HTML)
    if ext == ".html":
        for lineno, line in enumerate(lines, 1):
            if INLINE_EVENT_RE.search(line):
                out.append(
                    Violation("UI_SEMANTIC_HTML", "Inline on*= event handler is forbidden; use addEventListener", rel, lineno)
                )
            if JAVASCRIPT_URL_RE.search(line):
                out.append(Violation("UI_SEMANTIC_HTML", "javascript: URL is forbidden", rel, lineno))
        if rel == "src/deco_dash/web/static/index.html":
            low = text.lower()
            if "<header" not in low:
                out.append(Violation("UI_SEMANTIC_HTML", "index.html must include a semantic <header> element", rel))
            if "<main" not in low:
                out.append(Violation("UI_SEMANTIC_HTML", "index.html must include a semantic <main> element", rel))
            h1_count = len(re.findall(r"<h1\b", low))
            if h1_count != 1:
                out.append(
                    Violation(
                        "UI_SEMANTIC_HTML",
                        f"index.html must contain exactly one <h1> element (found {h1_count})",
                        rel,
                    )
                )
            echarts = root / "src/deco_dash/web/static/vendor/echarts.min.js"
            if not echarts.is_file() or echarts.stat().st_size == 0:
                out.append(
                    Violation(
                        "UI_VENDOR_ECHARTS",
                        "Vendored src/deco_dash/web/static/vendor/echarts.min.js must exist and be non-empty",
                        rel,
                    )
                )

    return out


def check_deploy_install(root: pathlib.Path) -> List[Violation]:
    rel = "deploy/install-macos.sh"
    path = root / rel
    if not path.is_file():
        return []
    text = _read_text_safe(path) or ""
    if not re.search(r"chmod\s+0?600\s+.*\.env", text):
        return [
            Violation(
                "DEPLOY_CHMOD_600",
                "deploy/install-macos.sh must enforce chmod 600 on .env",
                rel,
            )
        ]
    return []


def check_agy_customizations(root: pathlib.Path) -> List[Violation]:
    out: List[Violation] = []
    hooks_json = root / ".agents/hooks.json"
    if hooks_json.is_file():
        try:
            json.loads(hooks_json.read_text(encoding="utf-8"))
        except Exception as exc:
            out.append(Violation("AGY_CUSTOMIZATIONS", f"Invalid JSON in .agents/hooks.json: {exc}", ".agents/hooks.json"))

    hooks_dir = root / ".agents/hooks"
    if hooks_dir.is_dir():
        for sh in sorted(hooks_dir.glob("*.sh")):
            if not os.access(str(sh), os.X_OK):
                out.append(
                    Violation(
                        "AGY_CUSTOMIZATIONS",
                        "Hook script must be executable (chmod +x)",
                        _to_rel(root, sh),
                    )
                )

    for rule_name in ("GEMINI.md", "AGENTS.md"):
        rf = root / rule_name
        if not rf.is_file():
            continue
        size = rf.stat().st_size
        if size >= RULE_MAX_BYTES:
            out.append(
                Violation(
                    "AGY_CUSTOMIZATIONS",
                    f"{rule_name} is {size} bytes (must be < {RULE_MAX_BYTES})",
                    rule_name,
                )
            )
        lines = (rf.read_text(encoding="utf-8")).splitlines()
        if lines and lines[0] == "---":
            out.append(
                Violation(
                    "AGY_CUSTOMIZATIONS",
                    f"{rule_name} must not have YAML frontmatter",
                    rule_name,
                    1,
                )
            )

    skills_dir = root / ".agents/skills"
    if skills_dir.is_dir():
        for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
            rel = _to_rel(root, skill_md)
            dir_name = skill_md.parent.name
            lines = skill_md.read_text(encoding="utf-8").splitlines()
            if not lines or lines[0] != "---":
                out.append(Violation("AGY_CUSTOMIZATIONS", "Missing opening --- YAML frontmatter", rel, 1))
                continue
            try:
                end = lines.index("---", 1)
            except ValueError:
                out.append(Violation("AGY_CUSTOMIZATIONS", "Missing closing --- YAML frontmatter", rel, 1))
                continue
            fm = "\n".join(lines[1:end])
            if f"name: {dir_name}" not in fm:
                out.append(
                    Violation("AGY_CUSTOMIZATIONS", f"Frontmatter name must match directory '{dir_name}'", rel, 2)
                )
            if "description:" not in fm:
                out.append(Violation("AGY_CUSTOMIZATIONS", "Frontmatter missing description:", rel, 2))

    # Context doc character budget
    context_files: List[pathlib.Path] = []
    if (root / "AGENTS.md").is_file():
        context_files.append(root / "AGENTS.md")
    agents_dir = root / ".agents"
    if agents_dir.is_dir():
        context_files.extend(sorted(agents_dir.glob("*.md")))
    if (root / "docs/product-spec.md").is_file():
        context_files.append(root / "docs/product-spec.md")
    if context_files:
        total = sum(len(f.read_text(encoding="utf-8")) for f in context_files)
        if total >= CONTEXT_CHAR_BUDGET:
            out.append(
                Violation(
                    "AGY_CUSTOMIZATIONS",
                    f"Context docs total {total} chars (must be < {CONTEXT_CHAR_BUDGET})",
                )
            )
    return out


def check_single_file(root: pathlib.Path, rel: str) -> List[Violation]:
    out: List[Violation] = []
    out.extend(check_forbidden_paths([rel]))
    out.extend(check_no_node_docker(root, [rel]))
    out.extend(check_secret_literals_and_macs(root, rel))

    if rel == ".gitignore":
        out.extend(check_gitignore(root))
    elif rel in (".python-version", "pyproject.toml"):
        out.extend(check_python_version_pin(root))
    elif rel == ".env.example":
        out.extend(check_env_example(root))
    elif rel.startswith("src/deco_dash/") and rel.endswith(".py"):
        out.extend(check_src_python_file(root, rel))
    elif rel.startswith("tests/") and rel.endswith(".py"):
        out.extend(check_test_python_file(root, rel))
    elif rel.startswith("src/deco_dash/web/static/"):
        out.extend(check_static_ui_file(root, rel))
    elif rel == "deploy/install-macos.sh":
        out.extend(check_deploy_install(root))

    if (
        rel in ("GEMINI.md", "AGENTS.md", "docs/product-spec.md", ".agents/hooks.json")
        or (rel.startswith(".agents/") and (rel.endswith(".md") or rel.endswith(".sh")))
    ):
        out.extend(check_agy_customizations(root))
    return out


def check_repo(root: pathlib.Path) -> List[Violation]:
    rels = _list_repo_files(root)
    out: List[Violation] = []
    out.extend(check_forbidden_paths(rels))
    out.extend(check_no_node_docker(root, rels))
    out.extend(check_gitignore(root))
    out.extend(check_python_version_pin(root))
    out.extend(check_env_example(root))
    out.extend(check_deploy_install(root))
    out.extend(check_agy_customizations(root))

    for rel in rels:
        out.extend(check_secret_literals_and_macs(root, rel))
        if rel.startswith("src/deco_dash/") and rel.endswith(".py"):
            out.extend(check_src_python_file(root, rel))
        elif rel.startswith("tests/") and rel.endswith(".py"):
            out.extend(check_test_python_file(root, rel))
        elif rel.startswith("src/deco_dash/web/static/"):
            out.extend(check_static_ui_file(root, rel))
    return out


def check_staged(root: pathlib.Path) -> List[Violation]:
    rels = _list_staged_files(root)
    out: List[Violation] = []
    seen_agy = False
    for rel in rels:
        if (
            rel in ("GEMINI.md", "AGENTS.md", "docs/product-spec.md", ".agents/hooks.json")
            or (rel.startswith(".agents/") and (rel.endswith(".md") or rel.endswith(".sh")))
        ):
            if seen_agy:
                # Avoid duplicate AGY_CUSTOMIZATIONS messages across multiple staged docs.
                out.extend(check_forbidden_paths([rel]))
                out.extend(check_no_node_docker(root, [rel]))
                out.extend(check_secret_literals_and_macs(root, rel))
                continue
            seen_agy = True
        out.extend(check_single_file(root, rel))
    return out


def check_diff_size(
    root: pathlib.Path,
    base: str,
    head: str = "HEAD",
    allow_size_override: bool = False,
) -> List[Violation]:
    if allow_size_override:
        return []
    proc = _run_git(root, ["diff", "--numstat", "--diff-filter=ACMRT", f"{base}...{head}"])
    if proc.returncode != 0:
        return [
            Violation(
                "DIFF_SIZE",
                f"Failed to compute git diff {base}...{head}: {proc.stderr.strip()}",
            )
        ]
    total_lines = 0
    counted_files = 0
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added, deleted, path = parts[0], parts[1], parts[2]
        if _is_diff_excluded(path):
            continue
        counted_files += 1
        if added.isdigit():
            total_lines += int(added)
        if deleted.isdigit():
            total_lines += int(deleted)
    out: List[Violation] = []
    if counted_files > DIFF_MAX_FILES:
        out.append(
            Violation(
                "DIFF_SIZE",
                f"Diff touches {counted_files} files (limit is {DIFF_MAX_FILES}; excludes uv.lock, vendor/, deleted files)",
            )
        )
    if total_lines > DIFF_MAX_LINES:
        out.append(
            Violation(
                "DIFF_SIZE",
                f"Diff changes {total_lines} lines (limit is {DIFF_MAX_LINES}; excludes uv.lock, vendor/, deleted files)",
            )
        )
    return out


def check_commit_subject(subject: str, label: str = "commit") -> List[Violation]:
    s = subject.strip()
    if any(s.startswith(pfx) for pfx in COMMIT_SKIP_PREFIXES):
        return []
    if not s:
        return [Violation("COMMIT_MSG", f"{label}: commit subject must not be empty")]
    out: List[Violation] = []
    if len(s) > 72:
        out.append(
            Violation(
                "COMMIT_MSG",
                f"{label}: commit subject is {len(s)} chars (must be <= 72): '{s}'",
            )
        )
    if s.endswith("."):
        out.append(
            Violation(
                "COMMIT_MSG",
                f"{label}: commit subject must not end with a trailing period: '{s}'",
            )
        )
    return out


def check_commit_msg_file(msg_file: pathlib.Path) -> List[Violation]:
    try:
        text = msg_file.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [Violation("COMMIT_MSG", f"Could not read commit message file: {exc}", str(msg_file))]
    first = ""
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        if line.strip():
            first = line
            break
    return check_commit_subject(first, msg_file.name)


def check_pr(
    root: pathlib.Path,
    base: str,
    head: str,
    branch: str,
    pr_body: str,
    pr_labels: str,
) -> List[Violation]:
    out: List[Violation] = []
    labels = {lb.strip().lower() for lb in re.split(r"[,\n]", pr_labels) if lb.strip()}
    allow_override = "size:override" in labels

    out.extend(check_diff_size(root, base, head, allow_size_override=allow_override))

    if not BRANCH_RE.match(branch):
        out.append(
            Violation(
                "PR_BRANCH",
                f"Branch '{branch}' must match ^(feat|fix|chore|docs)/[0-9]+-[a-z0-9-]+$",
            )
        )

    if not CLOSES_RE.search(pr_body or ""):
        out.append(
            Violation(
                "PR_BODY_CLOSES",
                "PR body must reference an issue with 'Closes #N'",
            )
        )

    proc = _run_git(root, ["log", "--no-merges", "--format=%h%x09%s", f"{base}..{head}"])
    if proc.returncode != 0:
        out.append(
            Violation(
                "COMMIT_MSG",
                f"Failed to list commits in {base}..{head}: {proc.stderr.strip()}",
            )
        )
    else:
        for line in proc.stdout.splitlines():
            if "\t" not in line:
                continue
            sha, subject = line.split("\t", 1)
            out.extend(check_commit_subject(subject, f"commit {sha}"))
    return out


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic guardrails for tplink-dashboard")
    p.add_argument(
        "--mode",
        choices=("repo", "staged", "diff", "pr", "commit-msg"),
        default="repo",
        help="Check mode (default: repo)",
    )
    p.add_argument("--file", dest="single_file", help="Check a single file (fast post-edit mode)")
    p.add_argument("--root", dest="root", help="Repository root override")
    p.add_argument("--base", help="Base git ref/sha for diff or pr mode")
    p.add_argument("--head", default="HEAD", help="Head git ref/sha for diff or pr mode")
    p.add_argument("--branch", help="PR head branch name for pr mode")
    p.add_argument("--pr-body-env", help="Environment variable holding PR body")
    p.add_argument("--labels-env", help="Environment variable holding comma/newline-separated PR labels")
    p.add_argument("--allow-size-override", action="store_true", help="Skip diff-size limit check")
    p.add_argument("--msg-file", help="Commit message file path for commit-msg mode")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = pathlib.Path(args.root).resolve() if args.root else _repo_root_default()

    violations: List[Violation] = []
    if args.single_file:
        target = pathlib.Path(args.single_file)
        if not target.is_absolute():
            target = (root / target).resolve()
        rel = _to_rel(root, target)
        violations = check_single_file(root, rel)
    elif args.mode == "repo":
        violations = check_repo(root)
    elif args.mode == "staged":
        violations = check_staged(root)
    elif args.mode == "diff":
        if not args.base:
            parser.error("--mode diff requires --base")
        violations = check_diff_size(
            root,
            args.base,
            args.head,
            allow_size_override=args.allow_size_override,
        )
    elif args.mode == "pr":
        if not args.base or not args.branch or not args.pr_body_env:
            parser.error("--mode pr requires --base, --branch, and --pr-body-env")
        pr_body = os.environ.get(args.pr_body_env, "")
        pr_labels = os.environ.get(args.labels_env, "") if args.labels_env else ""
        violations = check_pr(root, args.base, args.head, args.branch, pr_body, pr_labels)
    elif args.mode == "commit-msg":
        if not args.msg_file:
            parser.error("--mode commit-msg requires --msg-file")
        violations = check_commit_msg_file(pathlib.Path(args.msg_file))

    if violations:
        for v in violations:
            print(v.format(), file=sys.stderr)
        return 1

    if args.single_file:
        return 0
    print(f"OK: deterministic guardrails passed ({args.mode})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
