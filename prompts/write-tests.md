---
name: SecondLook write tests
description: Use this when turning product or feature specifications into functional and security test cases before any application code is written.
---

# SecondLook write tests

Write tests from specifications *before* application code exists. The tests are the contract the implementation must satisfy.

## Inputs
Feature specifications from the user: pages, APIs, actors, and expected behavior. If security requirements were not provided, derive them.

## Outputs
Create or update:

- Functional tests in `demo/tests/functional` (or the repo's equivalent)
- Security tests in `demo/tests/security`
- A short index of cases so the orchestrator knows what must pass before the next feature unlocks

Prefer runnable tests (for example `demo/tests/run-tests.js`). If the app cannot be started yet, still write the cases with clear names, steps, and expected results.

## Functional cases
For each feature, cover the happy path and important failure paths:

- Each page or endpoint is reachable and returns the expected status
- Each user-visible action produces the stated result
- Invalid input is rejected without crashing

## Security cases (minimum for every web feature)
1. **Secrets stay out of source and responses.**
2. **XSS.** User-controlled values that appear in HTML are escaped.
3. **Access control.** Sensitive routes reject anonymous requests (401 or 403).
4. **Injection** when the feature touches queries or commands.
5. **Sensitive data** does not leak through errors or JSON.

Do not weaken a security test to make current code pass. The code changes to match the test.
