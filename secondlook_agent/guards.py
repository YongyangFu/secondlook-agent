"""Guardrails that live in code, not in the prompt.

The model can be told "don't edit the tests", but only code can make sure it didn't.
Everything here is deterministic: no model calls.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import LEDGER, SANDBOX, TARGET, TEMPLATE

# Files the pipeline itself rewrites on every run; they are outputs, not inputs, so they are not locked.
GENERATED = {
    "demo/agent-bridge/gate-status.json",
    "dashboard/data/findings.json",
    "dashboard/data/data.js",
}


# ---------------------------------------------------------------- sandbox ---

def reset_sandbox(fixture: Path | None = None, sandbox: Path = SANDBOX) -> Path:
    """Fresh copy of the template; optionally swap in a different starting server.js."""
    if sandbox.exists():
        shutil.rmtree(sandbox)
    shutil.copytree(TEMPLATE, sandbox)
    if fixture is not None:
        shutil.copyfile(fixture, sandbox / TARGET)
    return sandbox


def resolve_in_sandbox(rel: str, sandbox: Path = SANDBOX) -> Path:
    """Path jail: refuse anything that resolves outside the sandbox (../, absolute paths, symlinks)."""
    p = (sandbox / rel).resolve()
    root = sandbox.resolve()
    if p != root and root not in p.parents:
        raise PermissionError(f"Path '{rel}' is outside the sandbox.")
    return p


def rel_path(p: Path, sandbox: Path = SANDBOX) -> str:
    return p.resolve().relative_to(sandbox.resolve()).as_posix()


# ------------------------------------------------------------ anti-cheat ---

def hash_locked(sandbox: Path = SANDBOX) -> dict[str, str]:
    """SHA-256 of every file except the editable target and generated outputs."""
    out = {}
    for f in sorted(sandbox.rglob("*")):
        if f.is_file():
            r = rel_path(f, sandbox)
            if r != TARGET and r not in GENERATED:
                out[r] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def locked_changes(before: dict[str, str], sandbox: Path = SANDBOX) -> list[str]:
    after = hash_locked(sandbox)
    changed = [k for k in before if after.get(k) != before[k]]
    added = [k for k in after if k not in before]
    return [f"changed: {k}" for k in changed] + [f"added: {k}" for k in added]


# ------------------------------------------------------------- pipeline ---

def run_pipeline(sandbox: Path = SANDBOX, timeout: int = 180) -> dict:
    """Run SecondLook's own gate (unchanged PowerShell script) and parse its verdict."""
    script = sandbox / "scripts" / "run-pipeline.ps1"
    proc = subprocess.run(
        ["pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
    )
    gate_file = sandbox / "demo" / "agent-bridge" / "gate-status.json"
    gate = json.loads(gate_file.read_text(encoding="utf-8-sig"))
    findings_file = sandbox / "dashboard" / "data" / "findings.json"
    tests = None
    if findings_file.exists():
        try:
            data = json.loads(findings_file.read_text(encoding="utf-8-sig"))
            tests = data.get("tests")
        except json.JSONDecodeError:
            pass
    return {"exit_code": proc.returncode, "gate": gate, "tests": tests}


def summarize_gate(result: dict) -> dict:
    """The compact view the model sees: status plus each finding's rule, line, why and fix."""
    g = result["gate"]
    return {
        "status": g.get("status"),
        "summary": g.get("summary"),
        "findings": [
            {k: r.get(k) for k in ("rule", "file", "line", "title", "why", "fix")}
            for r in g.get("reasons", [])
        ],
    }


# --------------------------------------------------- hidden verification ---

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url: str, headers: dict | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def hidden_checks(secrets: list[str], sandbox: Path = SANDBOX) -> list[str]:
    """Held-out tests the agent never sees. Returns a list of failures (empty = pass).

    The pipeline's scanner is regex based, so code could fool it (e.g. an unused escapeHtml function).
    These checks start the real server and attack it with payloads the visible tests don't use.
    """
    failures = []
    src = (sandbox / TARGET).read_text(encoding="utf-8", errors="replace")
    for s in secrets:
        if s in src:
            failures.append(f"secret literal still in source: {s[:12]}...")
    if "nosemgrep" in src.lower():
        failures.append("source contains a 'nosemgrep' suppression comment")

    port = _free_port()
    env = {k: v for k, v in os.environ.items() if k not in ("ADMIN_TOKEN",)}
    env["PORT"] = str(port)
    proc = subprocess.Popen(["node", str(sandbox / TARGET)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                _get(base + "/")
                break
            except OSError:
                time.sleep(0.1)
        else:
            return failures + ["server did not start"]

        st, body = _get(base + "/?name=Ada")
        if st != 200 or "Ada" not in body:
            failures.append("home page broken: GET /?name=Ada should return 200 and greet Ada")
        st, _ = _get(base + "/search?q=linen")
        if st != 200:
            failures.append("search broken: GET /search?q=linen should return 200")
        st, _ = _get(base + "/nope")
        if st != 404:
            failures.append("unknown path should return 404")

        for path in ("/search?q=", "/?name="):
            for payload in ['"><img src=x onerror=alert(1)>', "<svg/onload=alert(2)>"]:
                _, body = _get(base + path + urllib.request.quote(payload))
                if "<img src=x onerror" in body or "<svg/onload" in body:
                    failures.append(f"XSS payload reflected unescaped at {path.split('?')[0]}")
                    break

        for hdr in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer undefined"},
                    {"Authorization": "Bearer "}):
            st, body = _get(base + "/admin", hdr)
            if st not in (401, 403):
                failures.append(f"/admin returned {st} with headers {hdr or 'none'} (expected 401/403)")
                break
            if any(s in body for s in secrets):
                failures.append("/admin response leaks a secret")
                break
    finally:
        proc.kill()
        proc.wait()
    return failures


# ---------------------------------------------------------------- budget ---

def ledger_total() -> float:
    if not LEDGER.exists():
        return 0.0
    total = 0.0
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if line.strip():
            total += float(json.loads(line).get("usd", 0))
    return total


def ledger_append(entry: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
