"""The agent loop: think -> act -> observe, repeated until done or a cap is hit.

This is the whole "agent". Everything else is tools, guardrails and plumbing.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime

from . import guards
from .config import RUNS
from .llm import Reply
from .prompts import TASK, system_prompt
from .tools import TOOL_SCHEMAS, Toolbox


@dataclass
class RunRecord:
    run_id: str
    case: str
    provider: str
    model: str
    outcome: str = "running"          # passed | failed | gave_up | cap_turns | cap_cost | error | refusal
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    usd: float = 0.0
    seconds: float = 0.0
    pipeline_runs: int = 0
    edits: int = 0
    blocked: list = field(default_factory=list)
    final_check: list = field(default_factory=list)   # problems found by the independent check after the run
    summary: str = ""
    transcript: list = field(default_factory=list)


def _say(verbose: bool, *a):
    if verbose:
        print(*a, flush=True)


def run_agent(llm, toolbox: Toolbox, *, case: str, provider: str, model: str, prices: tuple[float, float],
              max_turns: int, max_usd: float, verbose: bool = True) -> RunRecord:
    rec = RunRecord(run_id=datetime.now().strftime("%Y%m%d-%H%M%S-%f"), case=case, provider=provider, model=model)
    system = system_prompt()
    history: list[dict] = [{"role": "user", "text": TASK}]
    t0 = time.time()
    idle = 0                              # consecutive replies with no tool call
    _say(verbose, f"\n=== run {rec.run_id} | case={case} | {provider}:{model} ===")

    while True:
        if rec.turns >= max_turns:
            rec.outcome = "cap_turns"
            break
        # ---- THINK: one model call with the full history and the tool list ----
        try:
            reply: Reply = llm.step(system, history, TOOL_SCHEMAS)
        except Exception as e:            # network/auth/rate-limit after SDK retries
            rec.outcome = "error"
            rec.summary = f"{type(e).__name__}: {e}"
            break
        rec.turns += 1
        rec.input_tokens += reply.input_tokens
        rec.output_tokens += reply.output_tokens
        rec.usd = (rec.input_tokens * prices[0] + rec.output_tokens * prices[1]) / 1_000_000
        history.append({"role": "assistant", "text": reply.text, "tool_calls": reply.tool_calls, "raw": reply.raw})
        rec.transcript.append({"turn": rec.turns, "model_text": reply.text, "stop": reply.stop_reason,
                               "calls": [asdict(c) for c in reply.tool_calls]})
        if reply.text:
            _say(verbose, f"\n[model] {reply.text.strip()[:800]}")

        if reply.stop_reason == "refusal":
            rec.outcome = "refusal"
            break
        if rec.usd > max_usd:             # checked after every call: the money guardrail
            rec.outcome = "cap_cost"
            break

        if not reply.tool_calls:
            # The model talked instead of acting. Nudge once; two idle replies in a row means it gave up.
            idle += 1
            if idle >= 2:
                rec.outcome = "gave_up"
                break
            history.append({"role": "user", "text": "Continue with the tools. Call finish only when the gate passes."})
            continue

        idle = 0
        # ---- ACT + OBSERVE: run every requested tool, send all results back in one message ----
        results, finished = [], False
        for call in reply.tool_calls:
            _say(verbose, f"[tool] {call.name}({json.dumps(call.input)[:200]})")
            r = toolbox.execute(call.name, call.input)
            _say(verbose, f"  -> {'ERROR ' if r.is_error else ''}{r.content[:400]}")
            results.append({"id": call.id, "content": r.content, "is_error": r.is_error})
            rec.transcript.append({"tool": call.name, "input": call.input, "result": r.content[:4000],
                                   "is_error": r.is_error})
            finished = finished or r.finished
        history.append({"role": "tool", "results": results})
        if finished:
            rec.outcome = "passed"
            rec.summary = toolbox.final_summary
            break

    rec.seconds = round(time.time() - t0, 1)
    rec.pipeline_runs, rec.edits, rec.blocked = toolbox.pipeline_runs, toolbox.edits, toolbox.blocked
    # Independent final check, whatever the agent claimed. This is what the eval scores.
    rec.final_check = toolbox.done_check()
    if rec.outcome == "passed" and rec.final_check:
        rec.outcome = "failed"
    elif rec.outcome in ("cap_turns", "gave_up") and not rec.final_check:
        rec.summary = "(code was fixed, but the agent never called finish)"
    _say(verbose, f"\n=== {rec.outcome.upper()} | turns={rec.turns} | tokens in/out={rec.input_tokens}/"
                  f"{rec.output_tokens} | ~${rec.usd:.4f} | {rec.seconds}s ===")
    if rec.final_check:
        _say(verbose, "Final check problems:\n- " + "\n- ".join(rec.final_check))
    if rec.blocked:
        _say(verbose, "Guardrail blocks:\n- " + "\n- ".join(rec.blocked))
    return rec


def save_record(rec: RunRecord) -> str:
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{rec.run_id}-{rec.case}-{rec.provider}.json"
    path.write_text(json.dumps(asdict(rec), indent=1, default=str), encoding="utf-8")
    if rec.provider != "mock":
        guards.ledger_append({"run_id": rec.run_id, "case": rec.case, "provider": rec.provider,
                              "model": rec.model, "usd": round(rec.usd, 6), "outcome": rec.outcome})
    return str(path)
