---
name: SecondLook secret audit
description: Use this before every git commit and at the end of a build to scan for leaked API keys, passwords, tokens, and other secrets.
---

# SecondLook secret audit

Run this before every git commit and once more when a build is finished.

Prefer `security/secret-audit.ps1`. Skip `node_modules`, `.git`, lockfiles, `dashboard/data`, and `.env.example`.

Any real secret in the active tree: **block the commit**. Move the value to an environment variable and keep only placeholders in `.env.example`.

Never print the full secret in chat or on the dashboard. Show a short redacted excerpt only.
