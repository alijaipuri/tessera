/* Tessera web app: keep the app shell available offline. Market data always comes from the network. */
const CACHE = "tessera-app-0.7.0-2";
const SHELL = ["./", "index.html", "app.css?v=2", "app.js?v=2", "manifest.webmanifest", "vendor/lightweight-charts.standalone.production.js",
  "fonts/CormorantGaramond.woff2", "fonts/IBMPlexSans.woff2", "fonts/IBMPlexMono-400.woff2", "fonts/IBMPlexMono-500.woff2", "icons/icon-192.png", "icons/icon.svg"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))); self.clients.claim(); });
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || !u.pathname.includes("/app/")) return;   // APIs and the snapshot: network only
  e.respondWith(fetch(e.request).then((r) => { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); return r; })
    .catch(() => caches.match(e.request, { ignoreSearch: false }).then((m) => m || caches.match("index.html"))));
});
