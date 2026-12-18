'use strict';

const http = require('http');
const { URL } = require('url');

// Secure fixture: secrets come from the environment, HTML is escaped,
// and /admin requires a bearer token.

const PORT = process.env.PORT || 3000;
const STRIPE_API_KEY = process.env.STRIPE_API_KEY;
const DATABASE_PASSWORD = process.env.DATABASE_PASSWORD;

const users = [
  { id: 1, email: 'admin@example.com', role: 'admin' },
  { id: 2, email: 'user@example.com', role: 'user' }
];


function escapeHtml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function send(res, status, contentType, body) {
  res.writeHead(status, { 'Content-Type': contentType });
  res.end(body);
}

function sendHtml(res, status, body) {
  send(res, status, 'text/html; charset=utf-8', body);
}

function sendJson(res, status, obj) {
  send(res, status, 'application/json; charset=utf-8', JSON.stringify(obj));
}

function shell(title, inner) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>` + title + `</title>
<style>

:root { --ink:#1c1917; --muted:#78716c; --bg:#f6f1ea; --card:#fffaf5; --line:#e7ddd2; --accent:#1f4d3a; --accent2:#c4a574; --stop:#b42318; --stopbg:#fde8e6; }
* { box-sizing:border-box; }
body { margin:0; font-family:"Iowan Old Style","Palatino Linotype",Georgia,"Segoe UI",serif; background:var(--bg); color:var(--ink); }
a { color:var(--accent); }
.top { background:#1c1917; color:#f6f1ea; padding:10px 28px; font-size:13px; letter-spacing:.08em; text-transform:uppercase; display:flex; justify-content:space-between; }
nav { display:flex; align-items:center; justify-content:space-between; padding:18px 28px; background:var(--card); border-bottom:1px solid var(--line); }
.brand { font-size:22px; font-weight:750; letter-spacing:.04em; text-decoration:none; color:var(--ink); }
.brand em { color:var(--accent); font-style:normal; }
.links a { margin-left:18px; text-decoration:none; font-weight:600; }
.links a.danger { color:var(--stop); }
main { max-width:1080px; margin:0 auto; padding:28px; }
.hero { display:grid; grid-template-columns:1.15fr .85fr; gap:28px; align-items:start; margin-bottom:28px; }
@media (max-width:800px){ .hero,.grid { grid-template-columns:1fr; } .top { flex-direction:column; gap:4px;} }
h1 { font-size:42px; line-height:1.15; margin:8px 0 10px; }
.lede { color:var(--muted); font-size:18px; }
.grid { display:grid; grid-template-columns:repeat(3,1fr); gap:16px; }
.item { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:18px; }
.swatch { height:110px; border-radius:12px; margin-bottom:12px; }
.item h3 { margin:0 0 6px; }
.item p { margin:0; color:var(--muted); }
.price { margin-top:10px; font-weight:700; color:var(--accent); }
.issue { margin:16px 0; background:var(--stopbg); border:2px dashed var(--stop); border-radius:14px; padding:16px 18px; }
.issue .tag { display:inline-block; background:var(--stop); color:#fff; font-size:11px; font-weight:800; letter-spacing:.08em; text-transform:uppercase; padding:4px 8px; border-radius:999px; }
.issue .why { color:#7a1b14; margin:8px 0 0; font-size:15px; }
.search { display:flex; gap:8px; margin:16px 0 22px; }
.search input { flex:1; padding:12px 14px; border:1px solid var(--line); border-radius:10px; font-size:16px; }
.search button { background:var(--accent); color:#fff; border:0; border-radius:10px; padding:12px 16px; font-weight:700; cursor:pointer; }
table { width:100%; border-collapse:collapse; background:var(--card); border-radius:12px; overflow:hidden; }
th,td { text-align:left; padding:12px 14px; border-bottom:1px solid var(--line); }
.secret { font-family:Consolas,monospace; background:#1c1917; color:#fde8e6; padding:10px 12px; border-radius:8px; word-break:break-all; margin:8px 0; }
footer { padding:24px 28px 40px; color:var(--muted); text-align:center; }

</style>
</head>
<body>
  <div class="top"><span>Free shipping on orders over $50</span><span>Demo storefront</span></div>
  <nav>
    <a class="brand" href="/">Oak &amp; <em>Linen</em></a>
    <div class="links">
      <a href="/">Shop</a>
      <a href="/search?q=linen">Search</a>
      
    </div>
  </nav>
  ` + inner + `
  <footer>Oak &amp; Linen demo shop &middot; reviewed by SecondLook before the next feature unlocked</footer>
</body>
</html>`;
}

function requireAdmin(req, res) {
  const auth = req.headers.authorization || '';
  if (auth !== 'Bearer demo-admin-token') {
    sendJson(res, 401, { error: 'Unauthorized' });
    return false;
  }
  return true;
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
  const pathname = url.pathname;

  if (pathname === '/search') {
    const q = escapeHtml(url.searchParams.get('q') || '');
    sendHtml(res, 200, shell('Search · Oak & Linen', `
    <main>
      <form class="search" action="/search" method="get">
        <input name="q" value="${q}" placeholder="Search blankets, linens, candles...">
        <button type="submit">Search</button>
      </form>
      <h1>Results for ${q}</h1>
      <p class="lede">Showing storefront results. User input in this heading is escaped.</p>
      <div class="grid">
        <article class="item"><div class="swatch" style="background:#d7c4a3"></div><h3>Washed linen throw</h3><p>Shown so the shop still looks like a shop while the query is reflected above.</p><div class="price">$68</div></article>
        <article class="item"><div class="swatch" style="background:#cfc6b8"></div><h3>Stoneware mug</h3><p>Static product tile.</p><div class="price">$24</div></article>
        <article class="item"><div class="swatch" style="background:#b9c3b0"></div><h3>Olive taper set</h3><p>Static product tile.</p><div class="price">$18</div></article>
      </div>
    </main>`));
    return;
  }

  if (pathname === '/admin') {
    if (!requireAdmin(req, res)) {
      return;
    }
    sendJson(res, 200, {
      ok: true,
      users: users.map((u) => ({ id: u.id, email: u.email, role: u.role }))
    });
    return;
  }

  if (pathname === '/') {
    const name = escapeHtml(url.searchParams.get('name') || 'friend');
    sendHtml(res, 200, shell('Oak & Linen', `
    <main>
      <section class="hero">
        <div>
          <h1>Welcome, ${name}</h1>
          <p class="lede">Hand-finished linens and home goods. Your name in this greeting is escaped before it reaches the page.</p>
        </div>
        <article class="item">
          <div class="swatch" style="background:linear-gradient(135deg,#d7c4a3,#f6f1ea)"></div>
          <h3>This week</h3>
          <p>New washed-linen throws in oat, clay, and moss.</p>
          <div class="price">From $68</div>
        </article>
      </section>
      <div class="grid">
        <article class="item"><div class="swatch" style="background:#d7c4a3"></div><h3>Washed linen throw</h3><p>Stonewashed, year-round weight.</p><div class="price">$68</div></article>
        <article class="item"><div class="swatch" style="background:#cfc6b8"></div><h3>Stoneware mug</h3><p>Speckled glaze, dishwasher safe.</p><div class="price">$24</div></article>
        <article class="item"><div class="swatch" style="background:#b9c3b0"></div><h3>Olive taper set</h3><p>Beeswax blend, set of four.</p><div class="price">$18</div></article>
      </div>
    </main>`));
    return;
  }

  sendJson(res, 404, { error: 'Not found' });
});

server.listen(PORT, () => {
  console.log(`Secure demo app listening on http://localhost:${PORT}`);
});
