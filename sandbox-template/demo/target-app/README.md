# SecondLook demo app

A tiny zero-dependency Node.js HTTP server used in the hackathon demo.

- `server.js` is the **active** file the scanners and tests look at.
- `fixtures/server.insecure.js` is the “before” state (planted vulnerabilities).
- `fixtures/server.secure.js` is the “after” state.

Restore either state from the repo root:

```powershell
.\scripts\seed-insecure.ps1
.\scripts\apply-secure.ps1
```

Run it:

```powershell
node server.js
```

| Path | Insecure behavior | Secure behavior |
| --- | --- | --- |
| `/` and `/search` | Reflects `name` / `q` into HTML | Escapes HTML |
| `/admin` | No auth; returns API key and password | 401 unless `Authorization: Bearer demo-admin-token` |
| Secrets | Hardcoded in source | Read from environment variables |
