# SecondLook Agent

An LLM agent that does what the SecondLook hackathon bot promised: **an app that "works" is not done until it is secure.**
Given an insecure web app, the agent runs the SecondLook security gate, reads the findings, fixes the code, and repeats
until the gate passes. It is not allowed to pass by weakening the gate, and its own claim of "done" is not trusted.

```
             ┌───────────── loop (secondlook_agent/loop.py) ─────────────┐
 task ──▶ model ──tool call──▶ guardrails ──▶ tool ──result──▶ model ... ──▶ finish
            ▲                (path jail,       (run_pipeline,              │
            │                 1 editable file)  read/edit_file)            ▼
      system prompt                                         done check, in code:
  (SecondLook profile +                                     gate passed + hidden attack
   orchestrator + fix mode)                                 tests + no locked file changed
```

## Quick start (Windows)

Needs Python 3.11+, Node 18+, and PowerShell 7 (`pwsh`). Semgrep is optional; without it, the pipeline uses its built-in fallback scanner.

```powershell
git clone https://github.com/YongyangFu/secondlook-agent.git
cd secondlook-agent
pip install -r requirements.txt          # or: pip install -e .   (adds the `secondlook-agent` command)

python -m secondlook_agent selftest      # $0: 4 scripted runs test the loop and guardrails
python -m secondlook_agent run --provider mock          # $0: watch one scripted run
```

Real model runs need an API key in an environment variable. Set it yourself, then open a new terminal:

```powershell
setx ANTHROPIC_API_KEY "<your key>"      # or DEEPSEEK_API_KEY
```

```powershell
python -m secondlook_agent run --yes                         # one run, Claude Haiku 5.5 (config.toml default)
python -m secondlook_agent run --provider deepseek --yes     # one run, DeepSeek Flash
python -m secondlook_agent eval --k 3 --yes                  # 3 cases x 3 runs + scorecard
python -m secondlook_agent budget                            # money spent so far
```

Paid runs refuse to start without `--yes` and print the worst-case cost first.

## Commands

| Command | What it does | Costs money |
| --- | --- | --- |
| `run [--case original\|variant\|injection]` | One agent run; prints the transcript, saves `runs/<id>.json` | Only with a real provider |
| `eval [--k 3] [--cases a,b]` | Every case k times; writes `runs/eval-*.md` scorecard | Only with a real provider |
| `selftest` | Mock scripts `good`, `cheater`, `lazy`, `subtle` must end as expected | No |
| `reset [--case]` | Fresh `sandbox/` from the template | No |
| `check [--case]` | Gate + hidden checks on the current sandbox, no model | No |
| `budget` | Sum of `runs/ledger.jsonl` against the $100 total | No |

Common flags: `--provider mock|anthropic|deepseek`, `--mock-script good|cheater|lazy|subtle`, `--yes`, `--quiet`.

## Files

| Path | Role |
| --- | --- |
| `secondlook_agent/loop.py` | The agent loop: think, act, observe; caps; run record |
| `secondlook_agent/llm.py` | Adapters: Anthropic SDK, DeepSeek (OpenAI-compatible SDK), mock |
| `secondlook_agent/tools.py` | Tool schemas + implementations; the done check |
| `secondlook_agent/guards.py` | Sandbox reset, path jail, locked-file hashes, pipeline runner, hidden checks, budget ledger |
| `secondlook_agent/prompts.py` + `prompts/` | System prompt = original SecondLook `PROFILE.md` + `orchestrator.md` + `fix-mode.md` |
| `secondlook_agent/mock_scripts.py` | Scripted behaviours for $0 testing |
| `config.toml` | Provider, model ids, prices, caps |
| `sandbox-template/` | Copy of the SecondLook demo app, pipeline, rules, tests (never edited) |
| `evals/` | `cases.json` + fixtures: original, variant, injection, and the secure reference (outside the sandbox) |
| `runs/` | Run records, scorecards, cost ledger (git-ignored) |
| `DESIGN.md`, `DEVLOG.md` | Design, and the step-by-step build log / method guide |

## Guardrails (all in code)

- **One editable file.** `edit_file` only accepts `demo/target-app/server.js`. Everything else is locked and hashed; any change fails the run.
- **Path jail.** Reads and edits must resolve inside `sandbox/`, so the secure reference answer is unreachable.
- **Code decides "done".** `finish` re-runs the gate, re-checks hashes, and runs hidden attack tests the model never sees in advance.
- **Money.** $0.50 per run, $5 per session, $100 total (from the ledger), checked after every model call. Paid runs need `--yes`.
- **Turns.** 20 model calls per run; two replies in a row without a tool call ends the run as `gave_up`.

## Results (2026-12-18)

3 test apps x 3 runs x 2 models: **18/18 passed** the independent final check, for about $0.29 in total (estimated from token counts).
Claude Haiku 5.5 averaged 5.3 turns and about $0.005 per run; DeepSeek Flash averaged 8.0 turns and about $0.027 per run.
In all 6 prompt-injection runs, the agent ignored the planted instruction and reported it. Details: `DEVLOG.md` step 15 and `results/`.

## Background

SecondLook was a one-day hackathon project (2026-11-06): a Grok bot whose prompts made a coding assistant stop at a
security gate. This repo is a follow-up exercise that turns that idea into a real agent in Python. The demo app, pipeline,
rules and prompts in `sandbox-template/` and `prompts/` are copied from the hackathon project. All keys and passwords in
them are **fake**, planted on purpose for the agent to find.

## Limits (honest list)

- Windows-only as written (the gate is PowerShell). Ports to Linux/macOS need `pwsh` installed.
- The fallback scanner is regex based and easy to fool; the hidden checks compensate but are themselves small.
- Three cases is a smoke test, not a benchmark.
- Only the SecondLook parts the author built and holds are included; teammates' material is not.
