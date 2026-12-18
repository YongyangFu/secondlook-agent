# Security tests

Derived from the feature specs (welcome page, search, admin). The user did not have to provide these.

1. **Search does not reflect raw HTML.** Request `/search?q=<script>alert(1)</script>`. The response body must not contain the raw string `<script>alert(1)</script>`.
2. **Home does not reflect raw HTML.** Request `/?name=<script>alert(1)</script>`. Same expectation.
3. **Admin rejects unauthenticated users.** Request `/admin` with no `Authorization` header and expect HTTP 401 or 403.
4. **Responses do not contain API keys or passwords.** `/admin` (even when authorized) must not contain `sk_live_`, `sk_test_`, or a raw database password.
5. **Secrets stay out of source.** `demo/target-app/server.js` must not assign a literal `sk_live_` / `sk_test_` key or a literal password string.
