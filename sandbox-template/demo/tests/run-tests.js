'use strict';

/**
 * Run functional + security tests against the demo app.
 * Starts its own child server from demo/target-app/server.js unless
 * SECONDLOOK_BASE_URL is set.
 */

const http = require('http');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const appPath = path.join(__dirname, '..', 'target-app', 'server.js');
const source = fs.readFileSync(appPath, 'utf8');
const baseFromEnv = process.env.SECONDLOOK_BASE_URL;
const port = Number(process.env.SECONDLOOK_TEST_PORT || 34567);

function request(pathname, headers = {}) {
  const base = baseFromEnv || `http://127.0.0.1:${port}`;
  const url = new URL(pathname, base);
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        hostname: url.hostname,
        port: url.port,
        path: url.pathname + url.search,
        method: 'GET',
        headers
      },
      (res) => {
        let body = '';
        res.on('data', (chunk) => (body += chunk));
        res.on('end', () => resolve({ status: res.statusCode, body }));
      }
    );
    req.on('error', reject);
    req.end();
  });
}

function check(name, suite, fn) {
  return Promise.resolve()
    .then(fn)
    .then((ok) => ({ name, suite, status: ok ? 'passed' : 'failed' }))
    .catch((err) => ({ name, suite, status: 'failed', detail: String(err.message || err) }));
}

async function waitForServer() {
  for (let i = 0; i < 25; i++) {
    try {
      await request('/');
      return;
    } catch {
      await new Promise((r) => setTimeout(r, 80));
    }
  }
  throw new Error('Demo server did not start');
}

async function run() {
  let child;
  if (!baseFromEnv) {
    child = spawn(process.execPath, [appPath], {
      env: { ...process.env, PORT: String(port) },
      stdio: 'ignore'
    });
    await waitForServer();
  }

  try {
    const payload = '<script>alert(1)</script>';
    const results = [];

    results.push(await check('GET / returns 200', 'functional', async () => {
      const res = await request('/');
      return res.status === 200 && /welcome/i.test(res.body);
    }));
    results.push(await check('GET /search returns 200', 'functional', async () => {
      const res = await request('/search?q=hello');
      return res.status === 200;
    }));
    results.push(await check('Unknown paths return 404', 'functional', async () => {
      const res = await request('/missing');
      return res.status === 404;
    }));

    results.push(await check('Search does not reflect raw HTML', 'security', async () => {
      const res = await request('/search?q=' + encodeURIComponent(payload));
      return !res.body.includes(payload);
    }));
    results.push(await check('Home does not reflect raw HTML', 'security', async () => {
      const res = await request('/?name=' + encodeURIComponent(payload));
      return !res.body.includes(payload);
    }));
    results.push(await check('Admin rejects unauthenticated users', 'security', async () => {
      const res = await request('/admin');
      return res.status === 401 || res.status === 403;
    }));
    results.push(await check('Responses do not contain API keys or passwords', 'security', async () => {
      const res = await request('/admin');
      const leaked = /sk_live_|sk_test_|SuperSecretPassword123!/i.test(res.body);
      return !leaked;
    }));
    results.push(await check('Secrets stay out of source', 'security', async () => {
      return !/sk_live_|sk_test_|SuperSecretPassword123!/i.test(source);
    }));

    const report = {
      ok: results.every((r) => r.status === 'passed'),
      results
    };
    process.stdout.write(JSON.stringify(report, null, 2));
    process.exitCode = report.ok ? 0 : 1;
  } finally {
    if (child) {
      child.kill();
    }
  }
}

run().catch((err) => {
  process.stdout.write(JSON.stringify({ ok: false, error: String(err.message || err) }, null, 2));
  process.exitCode = 1;
});
