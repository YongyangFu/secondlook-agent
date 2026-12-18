---
name: SecondLook Semgrep gate
description: Use this when a feature's code is ready to check: run Semgrep SAST (or the project fallback scanner) and do not run tests until the scan is clean.
---

# SecondLook Semgrep gate

This gate runs *after* a feature is implemented and *before* functional or security tests.

## How to run
Preferred command:

```bash
semgrep --config security/semgrep --json demo/target-app/server.js
```

On Windows PowerShell, `scripts/run-pipeline.ps1` runs Semgrep when it is installed and writes dashboard data.

If Semgrep is not installed, run the pipeline fallback scanner for:

- Hardcoded secrets or credential-like string literals
- User-controlled query or body data written into HTML without escaping
- A sensitive path such as `/admin` served without an authentication check

## Gate decision
Any error or vulnerability finding: **FAIL**. Do not run tests.
No findings: **PASS**. The orchestrator may run tests next.
