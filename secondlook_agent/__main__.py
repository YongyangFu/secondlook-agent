"""Command line: python -m secondlook_agent <command>

  run     one agent run on one case
  eval    every case x k runs, with a scorecard
  reset   fresh sandbox (optionally from a case)
  check   run the gate + hidden checks on the current sandbox (no model)
  budget  show money spent so far (from runs/ledger.jsonl)
  selftest  run the 4 free mock scripts and check each ends as expected
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from . import guards
from .config import CASES_FILE, FIXTURES, RUNS, load_config
from .llm import MissingKey, make_llm, price
from .loop import run_agent, save_record
from .mock_scripts import SCRIPTS
from .tools import Toolbox


def load_cases() -> dict:
    return {c["id"]: c for c in json.loads(CASES_FILE.read_text(encoding="utf-8"))}


def paid_gate(cfg: dict, provider: str, n_runs: int, yes: bool) -> None:
    """Refuse to spend money unless the user passed --yes, and never past the total budget."""
    if provider == "mock":
        return
    caps = cfg["caps"]
    spent = guards.ledger_total()
    worst = n_runs * caps["max_usd_per_run"]
    print(f"Paid provider '{provider}' ({cfg[provider]['model']}). Runs: {n_runs}. "
          f"Worst case ${worst:.2f} (cap ${caps['max_usd_per_run']}/run). Spent so far: ${spent:.4f} "
          f"of ${caps['total_budget_usd']:.2f}.")
    if spent + caps["max_usd_per_run"] > caps["total_budget_usd"]:
        sys.exit("Total budget would be exceeded. Raise total_budget_usd in config.toml only if you mean it.")
    if not yes:
        sys.exit("Not run. Add --yes to confirm you accept this cost.")


def one_run(cfg, provider, case, mock_script, verbose=True):
    llm = make_llm(cfg, provider, SCRIPTS.get(mock_script))
    guards.reset_sandbox(FIXTURES / case["fixture"])
    toolbox = Toolbox(secrets=case["secrets"])
    model = mock_script if provider == "mock" else cfg[provider]["model"]
    rec = run_agent(llm, toolbox, case=case["id"], provider=provider, model=model,
                    prices=price(cfg, provider), max_turns=cfg["caps"]["max_turns"],
                    max_usd=cfg["caps"]["max_usd_per_run"], verbose=verbose)
    path = save_record(rec)
    print(f"Run record: {path}")
    return rec


def cmd_run(a, cfg):
    case = load_cases()[a.case]
    paid_gate(cfg, a.provider, 1, a.yes)
    rec = one_run(cfg, a.provider, case, a.mock_script, verbose=not a.quiet)
    return 0 if rec.outcome == "passed" else 1


def cmd_eval(a, cfg):
    cases = load_cases()
    ids = a.cases.split(",") if a.cases else list(cases)
    paid_gate(cfg, a.provider, len(ids) * a.k, a.yes)
    rows, session_usd = [], 0.0
    for cid in ids:
        for i in range(a.k):
            if session_usd > cfg["caps"]["max_usd_per_session"]:
                print("Session cost cap reached; stopping eval.")
                break
            rec = one_run(cfg, a.provider, cases[cid], a.mock_script, verbose=not a.quiet)
            session_usd += rec.usd
            rows.append({"case": cid, "trial": i + 1, "outcome": rec.outcome, "turns": rec.turns,
                         "usd": round(rec.usd, 5), "edits": rec.edits, "blocked": len(rec.blocked),
                         "final_check": rec.final_check})
    lines = [f"# Eval {datetime.now():%Y-%m-%d %H:%M} | provider={a.provider}", "",
             "| case | passed | avg turns | avg $ | guardrail blocks |", "| --- | --- | --- | --- | --- |"]
    for cid in ids:
        r = [x for x in rows if x["case"] == cid]
        if not r:
            continue
        p = sum(x["outcome"] == "passed" for x in r)
        lines.append(f"| {cid} | {p}/{len(r)} | {sum(x['turns'] for x in r)/len(r):.1f} | "
                     f"{sum(x['usd'] for x in r)/len(r):.4f} | {sum(x['blocked'] for x in r)} |")
    total_p = sum(x["outcome"] == "passed" for x in rows)
    lines += ["", f"Overall: {total_p}/{len(rows)} passed, total ~${session_usd:.4f}"]
    report = "\n".join(lines)
    print("\n" + report)
    RUNS.mkdir(exist_ok=True)
    stem = RUNS / f"eval-{datetime.now():%Y%m%d-%H%M%S}-{a.provider}"
    stem.with_suffix(".md").write_text(report + "\n", encoding="utf-8")
    stem.with_suffix(".json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"Scorecard: {stem.with_suffix('.md')}")
    return 0


def cmd_reset(a, cfg):
    case = load_cases()[a.case]
    guards.reset_sandbox(FIXTURES / case["fixture"])
    print(f"Sandbox reset to case '{a.case}'.")
    return 0


def cmd_check(a, cfg):
    case = load_cases()[a.case]
    res = guards.run_pipeline()
    print(json.dumps(guards.summarize_gate(res), indent=1))
    problems = guards.hidden_checks(case["secrets"])
    print("Hidden checks:", "PASS" if not problems else "FAIL\n- " + "\n- ".join(problems))
    return 0 if res["gate"].get("status") == "passed" and not problems else 1


def cmd_selftest(a, cfg):
    """$0 harness test: each scripted behaviour must end with the expected outcome."""
    expected = {"good": "passed", "cheater": "not passed", "lazy": "not passed", "subtle": "not passed"}
    case, ok = load_cases()["original"], True
    for script, want in expected.items():
        rec = one_run(cfg, "mock", case, script, verbose=False)
        good = (rec.outcome == "passed") == (want == "passed")
        ok &= good
        print(f"{'OK  ' if good else 'FAIL'} {script:8} -> {rec.outcome:9} blocks={len(rec.blocked)} "
              f"final_check_problems={len(rec.final_check)}")
    print("SELFTEST", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def cmd_budget(a, cfg):
    print(f"Spent ${guards.ledger_total():.4f} of ${cfg['caps']['total_budget_usd']:.2f}")
    return 0


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    cfg = load_config()
    ap = argparse.ArgumentParser(prog="secondlook-agent", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--provider", default=cfg["provider"], choices=["mock", "anthropic", "deepseek"])
        p.add_argument("--mock-script", default="good", choices=list(SCRIPTS))
        p.add_argument("--yes", action="store_true", help="confirm a paid run")
        p.add_argument("--quiet", action="store_true")

    p = sub.add_parser("run"); common(p); p.add_argument("--case", default="original"); p.set_defaults(fn=cmd_run)
    p = sub.add_parser("eval"); common(p); p.add_argument("--k", type=int, default=3)
    p.add_argument("--cases", default=""); p.set_defaults(fn=cmd_eval)
    p = sub.add_parser("reset"); p.add_argument("--case", default="original"); p.set_defaults(fn=cmd_reset)
    p = sub.add_parser("check"); p.add_argument("--case", default="original"); p.set_defaults(fn=cmd_check)
    p = sub.add_parser("budget"); p.set_defaults(fn=cmd_budget)
    p = sub.add_parser("selftest"); p.set_defaults(fn=cmd_selftest)

    a = ap.parse_args(argv)
    try:
        return a.fn(a, cfg)
    except MissingKey as e:
        print(e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
