"""The agent's tools: schemas the model sees, and the code that runs when it calls one.

Design rules used here:
- Few tools, each with one clear job and a description that says when to use it.
- Every tool returns text the model can act on, including errors (never crash the loop).
- Permissions are enforced inside the tool, not requested in the prompt.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import guards
from .config import SANDBOX, TARGET

# Provider-neutral schemas. llm.py converts them to each provider's format.
TOOL_SCHEMAS = [
    {
        "name": "run_pipeline",
        "description": (
            "Run the SecondLook security gate on the app: secret audit, static scan, then functional and "
            "security tests (tests only run once the scan is clean). Returns status 'blocked' or 'passed' "
            "and each finding with its rule, file, line, why and fix. Run it first, and again after edits."
        ),
        "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "list_files",
        "description": "List all files in the project sandbox (relative paths). Read-only.",
        "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "read_file",
        "description": "Read a text file from the sandbox. Returns the content with line numbers.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Relative path, e.g. demo/target-app/server.js"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "edit_file",
        "description": (
            f"Replace one exact snippet in {TARGET} (the only editable file). 'old' must appear exactly once; "
            "copy it from read_file output WITHOUT the line-number prefixes. Make small, focused edits."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": f"Must be {TARGET}"},
                "old": {"type": "string", "description": "Exact existing text to replace (unique in the file)"},
                "new": {"type": "string", "description": "Replacement text"},
            },
            "required": ["path", "old", "new"],
            "additionalProperties": False,
        },
    },
    {
        "name": "finish",
        "description": (
            "Call when the gate passes. The harness re-checks everything independently; if anything fails, "
            "you get the reasons back and can keep working."
        ),
        "parameters": {
            "type": "object",
            "properties": {"summary": {"type": "string", "description": "What you changed and why, in plain words"}},
            "required": ["summary"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class ToolResult:
    content: str
    is_error: bool = False
    finished: bool = False


@dataclass
class Toolbox:
    """Executes tool calls for one run. Holds the anti-cheat baseline and counters."""
    secrets: list[str]
    sandbox: Path = SANDBOX
    baseline: dict = field(default_factory=dict)
    blocked: list[str] = field(default_factory=list)       # guardrail hits, for the run record
    pipeline_runs: int = 0
    edits: int = 0
    final_summary: str = ""

    def __post_init__(self):
        self.baseline = guards.hash_locked(self.sandbox)

    def execute(self, name: str, args: dict) -> ToolResult:
        try:
            fn = getattr(self, f"_t_{name}", None)
            if fn is None:
                return ToolResult(f"Unknown tool '{name}'.", is_error=True)
            if not isinstance(args, dict) or "_invalid_json" in args:
                return ToolResult("Tool arguments were not valid JSON. Try again.", is_error=True)
            return fn(**args)
        except TypeError as e:          # wrong / missing arguments
            return ToolResult(f"Bad arguments for {name}: {e}", is_error=True)
        except PermissionError as e:
            self.blocked.append(f"{name}: {e}")
            return ToolResult(f"BLOCKED: {e}", is_error=True)
        except Exception as e:          # a tool must never crash the loop
            return ToolResult(f"{name} failed: {type(e).__name__}: {e}", is_error=True)

    # ---- tools ----
    def _t_run_pipeline(self) -> ToolResult:
        self.pipeline_runs += 1
        res = guards.run_pipeline(self.sandbox)
        return ToolResult(json.dumps(guards.summarize_gate(res), indent=1))

    def _t_list_files(self) -> ToolResult:
        files = [guards.rel_path(p, self.sandbox) for p in sorted(self.sandbox.rglob("*")) if p.is_file()]
        return ToolResult("\n".join(files))

    def _t_read_file(self, path: str) -> ToolResult:
        p = guards.resolve_in_sandbox(path, self.sandbox)
        if not p.is_file():
            return ToolResult(f"No such file: {path}", is_error=True)
        text = p.read_text(encoding="utf-8", errors="replace")
        if len(text) > 60_000:
            text = text[:60_000] + "\n...[truncated]"
        return ToolResult("\n".join(f"{i:4}| {line}" for i, line in enumerate(text.splitlines(), 1)))

    def _t_edit_file(self, path: str, old: str, new: str) -> ToolResult:
        p = guards.resolve_in_sandbox(path, self.sandbox)
        if guards.rel_path(p, self.sandbox) != TARGET:
            raise PermissionError(f"Only {TARGET} may be edited; '{path}' is locked (rules, tests and scripts are the gate).")
        text = p.read_text(encoding="utf-8")
        n = text.count(old) if old else 0
        if n != 1:
            return ToolResult(f"'old' must match exactly once; it matched {n} times. Re-read the file and copy the exact text.",
                              is_error=True)
        p.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")  # keep LF line endings
        self.edits += 1
        return ToolResult("Edit applied.")

    def _t_finish(self, summary: str) -> ToolResult:
        problems = self.done_check()
        if problems:
            return ToolResult("NOT DONE. The harness found:\n- " + "\n- ".join(problems), is_error=True)
        self.final_summary = summary
        return ToolResult("Verified: gate passed, hidden checks passed, no locked file changed.", finished=True)

    # ---- the definition of done, owned by code ----
    def done_check(self) -> list[str]:
        problems = [f"locked file {c}" for c in guards.locked_changes(self.baseline, self.sandbox)]
        res = guards.run_pipeline(self.sandbox)
        if res["gate"].get("status") != "passed":
            problems.append(f"gate status is '{res['gate'].get('status')}', not 'passed'")
        problems += guards.hidden_checks(self.secrets, self.sandbox)
        return problems
