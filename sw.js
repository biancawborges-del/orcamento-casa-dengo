/* brejinho · service worker
   - abre sem internet: guarda o "esqueleto" do app (HTML, scripts, imagens, fontes)
   - com internet, sempre busca a versão nova primeiro (o app atualiza sozinho)
   - os dados em si ficam no cache local do db.js; chamadas ao Supabase nunca passam por aqui
   - recebe os lembretes (push) e abre o app ao tocar na notificação */
const CACHE = "brejinho-v12";
const SHELL = [
  "./", "index.html", "db.js", "config.js", "manifest.webmanifest",
  "img/abertura.gif", "img/iara-moedas.webp", "img/iara-chega.webp", "img/sapo-acena.webp", "img/sapo-anotando.webp", "img/sapo-mala.webp", "img/sapo-pescando.webp", "img/sapo-tijolo.webp","img/sapo-dormindo.webp","img/sapo-veu.webp", "img/icon-192.png", "img/apple-touch-icon.png",
  "img/sapo-meditando.webp", "img/sapo-dupla.webp", "img/sapo-livro.webp", "img/sapo-pago.webp",
  "img/sapo-moeda.webp", "img/sapo-pote.webp","img/sapo-cesta.webp", "img/sapo-festa.webp",
  "img/bianca.webp", "img/thais.webp", "img/bianca-anim.webp?v=2", "img/thais-anim.webp?v=2",
  "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.118.0/dist/umd/supabase.js"
];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.all(SHELL.map(u => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

function timeout(ms) { return new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), ms)); }
async function networkFirst(req) {
  const c = await caches.open(CACHE);
  try {
    const res = await Promise.race([fetch(req.mode === "navigate" ? req.url : req, { cache: "no-cache" }), timeout(5000)]);
    if (res && res.ok) c.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await c.match(req, { ignoreSearch: req.mode === "navigate" }) || (req.mode === "navigate" ? await c.match("index.html") : null);
    if (hit) return hit;
    throw err;
  }
}
async function staleWhileRevalidate(req) {
  const c = await caches.open(CACHE);
  const hit = await c.match(req);
  const net = fetch(req).then(res => { if (res && (res.ok || res.type === "opaque")) c.put(req, res.clone()); return res; }).catch(() => null);
  return hit || (await net) || Response.error();
}

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (/supabase\.co$/.test(url.hostname)) return;              // dados e login: sempre direto
  if (url.pathname.endsWith("version.txt")) return;             // checagem de versão: sempre direto
  if (url.origin === location.origin) {
    if (/\.(webp|png|gif|jpg|svg)$/.test(url.pathname)) { e.respondWith(staleWhileRevalidate(req)); return; }
    e.respondWith(networkFirst(req)); return;                    // HTML, JS, manifest
  }
  if (/cdn\.jsdelivr\.net|fonts\.googleapis\.com|fonts\.gstatic\.com/.test(url.hostname)) { e.respondWith(staleWhileRevalidate(req)); }
});

/* ---------- lembretes ---------- */
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "brejinho", {
    body: d.body || "", icon: "img/icon-192.png", badge: "img/icon-192.png", tag: d.tag || "brejinho", data: { url: d.url || "./" }
  }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const u = new URL((e.notification.data && e.notification.data.url) || "./", self.registration.scope); u.searchParams.set("via", "aviso"); const target = u.href;  // a notificação abre direto na tela certa
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
    for (const w of list) { if (w.url.startsWith(self.registration.scope)) { w.navigate(target).catch(() => {}); return w.focus(); } }
    return self.clients.openWindow(target);
  }));
});
