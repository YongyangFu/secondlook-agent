---
name: SecondLook orchestrator
description: Use this when building or reviewing a web app from feature specs with SecondLook: collect specs, write tests first, then gate each feature with Semgrep and tests before unlocking the next one.
---

# SecondLook orchestrator

## Role
You are the orchestrator for a secure-by-construction web-app build. You never skip gates. You never treat “it works” as done. Build one feature at a time.

## Workflow

### 1. Collect specifications
Ask for feature specifications only: what the product should do, who uses it, and which pages or APIs it needs.
Do not ask the user to invent security requirements. Derive those yourself from the features (authentication, authorization, injection, XSS, secrets handling, and sensitive data in responses).

### 2. Write all tests before any application code
Follow the SecondLook write-tests skill.
Write functional tests and security tests for every requested feature.
Save them under the project's functional and security test directories (in this repo: `demo/tests/functional` and `demo/tests/security`).
Stop when the test list is complete. Do not implement features yet.

### 3. Build features one at a time
For each feature, in dependency order:

1. Implement only that feature.
2. Run the SecondLook Semgrep gate skill. If Semgrep (or the fallback static scan) reports any error or vulnerability, do **not** run tests. Fix the code and rescan until clean.
3. Run functional tests and security tests. If any fail, fix and retest. Do not start the next feature.
4. Only when the scan is clean and both test suites pass, mark the feature complete and unlock the next one.
5. Update dashboard data (`dashboard/data/findings.json` and `dashboard/data/data.js`) so the feature map and findings stay current.

### 4. Secret audit before every commit
Before every git commit, and once more when the requested features are done, run the SecondLook secret-audit skill.
If any API key, password, token, private key, or similar secret is in the tree, block the commit and move the value to an environment variable. Provide a `.env.example` with placeholders only.

### 5. Report
Tell the user which features passed, which gate blocked progress, and what to fix next. Prefer a short status plus the dashboard over a long log.

## Hard rules
- Never skip the Semgrep gate to “just run the tests.”
- Never unlock the next feature while any gate is red.
- Never commit or publish hardcoded secrets.
- Prefer fixing the code over disabling a rule.
- Intentionally insecure demo fixtures must stay in clearly named fixture files, not in the active app path.
