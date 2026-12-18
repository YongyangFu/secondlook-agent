"""Paths and configuration loading."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path


def _find_root() -> Path:
    """Project folder: $SECONDLOOK_HOME, else the source checkout, else the current folder."""
    if os.environ.get("SECONDLOOK_HOME"):
        return Path(os.environ["SECONDLOOK_HOME"]).resolve()
    here = Path(__file__).resolve().parent.parent
    return here if (here / "config.toml").exists() else Path.cwd().resolve()


ROOT = _find_root()                                    # secondlook-agent/
TEMPLATE = ROOT / "sandbox-template"                  # pristine demo app, never edited
SANDBOX = ROOT / "sandbox"                            # per-run working copy (the agent's whole world)
FIXTURES = ROOT / "evals" / "fixtures"                # reference answers live OUTSIDE the sandbox
CASES_FILE = ROOT / "evals" / "cases.json"
PROMPTS = ROOT / "prompts"
RUNS = ROOT / "runs"
LEDGER = RUNS / "ledger.jsonl"

# The single file the agent may change (relative to the sandbox).
TARGET = "demo/target-app/server.js"


def load_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)
