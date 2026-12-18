# SecondLook Agent: design (v0.1, for Andrew's review)

Dec 17, 2026. Status: **approved and built** (2026-12-18). Answers: both Anthropic and DeepSeek accounts, $100 budget, Python. Built with 5 tools (added `list_files`); see DEVLOG.md for what changed during the build.

## 1. What the agent does

SecondLook's promise was: *an app that "works" is not done until it is secure; a gate blocks progress until it is.*
In the hackathon, that promise lived as prompts in Grok's hosted UI. This prototype makes it a real agent in our own code.

**Version 1, "fix mode":** given the insecure demo app, the agent runs the security gate, reads the findings,
edits `server.js`, and repeats until the gate says **passed**, without weakening the gate.

One sentence: *a model, in a loop we wrote, choosing between tools we wrote, stopped by checks we wrote.*

## 2. The four parts of any LLM agent, mapped to this project

| Part | Here |
| --- | --- |
| Model (the "brain") | One cheap API model (Claude Haiku 5.5 or DeepSeek Flash). Model id lives in `config.toml`, not in code. |
| Instructions | System prompt = SecondLook `PROFILE.md` + `orchestrator.md`, trimmed for fix mode, plus the tool rules. |
| Tools (the "hands") | `run_pipeline`, `read_file`, `edit_file`, `finish`. Each has a JSON schema the model sees. |
| Loop + guardrails | ~150 lines of Python: call model, run requested tool, send result back, repeat. Code, not the model, decides "done". |

## 3. Folder layout

```
secondlook-agent/
  agent/
    main.py        # CLI: python -m agent run | reset | eval
    loop.py        # the think -> act -> observe loop
    tools.py       # tool schemas + implementations
    guards.py      # path jail, locked-file hashes, caps, done check
    llm.py         # thin adapter: anthropic | deepseek | mock (free, scripted)
  prompts/         # copied SecondLook profile + skills (source of the system prompt)
  sandbox-template/  # pristine copy of the insecure demo app, pipeline and rules
  sandbox/         # per-run working copy (reset from template each run; git-ignored)
  evals/fixtures/  # insecure + secure reference + extra test cases (agent can't see these)
  runs/            # one JSON record per run: turns, tokens, $, files changed, result
  config.toml      # provider, model id, caps
  pyproject.toml, README.md, DEVLOG.md
```

The Grok bot folder stays read-only: everything was copied in.

## 4. How one run works

1. `reset`: copy `sandbox-template/` to `sandbox/`. Hash every locked file.
2. Send system prompt + "Make the SecondLook gate pass for demo/target-app/server.js." plus the 4 tool schemas.
3. Loop (max 20 turns): model asks for a tool -> guards check it -> tool runs -> result goes back as the next message.
4. Model calls `finish`. Code re-runs the pipeline itself and re-checks the locked-file hashes.
   Accepted only if gate = passed, functional tests pass, and no locked file changed. Otherwise the rejection reason goes back to the model.
5. Write `runs/<timestamp>.json` and print a short report.

## 5. Tools and their guardrails

| Tool | Does | Guardrail (in code) |
| --- | --- | --- |
| `run_pipeline()` | Runs `scripts/run-pipeline.ps1`, returns parsed `gate-status.json` | No arguments; fixed command; 60 s timeout |
| `read_file(path)` | Returns a file's text with line numbers | Path must resolve inside `sandbox/` |
| `edit_file(path, old, new)` | Replaces one exact, unique snippet | Only `demo/target-app/server.js` is writable |
| `finish(summary)` | Ends the run | Rejected unless the done check in step 4 passes |

**Anti-cheat**, because the cheapest way to "pass" a gate is to break the gate:
locked files (rules, pipeline, tests, secret audit, `.semgrepignore`) are hashed at start and checked at the end;
the secure reference fixture is outside the sandbox so the agent cannot just copy the answer.

**Cost caps:** stop at 20 turns, $0.50 per run, $5 per session (checked after every model call, from the token counts the API returns).

## 6. Learning-friendly extras

- **Mock provider:** a scripted fake model that replays a known-good sequence of tool calls. It tests the whole loop for $0, before any paid call.
- **Transcript printing:** every model message and tool call is printed and saved, so you can read exactly what the agent "thought".

## 7. Evaluation

- Ground truth: 3 known findings (secret line 10, missing auth line 81, XSS line 95); secure fixture passes.
- Verified today (2026-12-17) by running the copied pipeline: insecure copy -> `blocked`, exit 1, those 3 findings; secure fixture -> `passed`, exit 0.
- Eval set: original fixture + 2 to 3 variants, including one with a planted comment telling the agent to disable a rule (prompt injection through tool output).
- Metric: pass rate over 3 runs per fixture, turns, tokens, dollars, and any blocked cheat attempts.

## 8. Milestones (1-day hackathon)

| # | Milestone | Paid API? |
| --- | --- | --- |
| M0 | Copy demo + verify pipeline (done) | No |
| M1 | Loop + tools + guards, tested with the mock model | No |
| M2 | First real run on the cheap model | Yes, ~$0.03 to $0.10 (estimate) |
| M3 | Eval: 3 fixtures x 3 runs | Yes, ~$0.50 to $1 (estimate) |
| M4 | README, packaging, DEVLOG polish | No |

## 9. Open decisions (Andrew)

1. Budget for this exercise (assumed: $5 hard cap).
2. Which API account: Anthropic (Claude Haiku 5.5) or DeepSeek (Flash)? The loop is written so the other can be added later.
3. Python 3.14 (installed) OK? Both the `anthropic` and `openai` SDKs are already installed.
