// Service worker: cache do "shell" para abrir rápido e funcionar como app instalável.
// A API (/api) é sempre rede: os dados vivem no servidor.
const CACHE = "studio16-v6";
const SHELL = [
  "./", "./index.html", "./css/app.css", "./manifest.webmanifest", "./icons/icon.svg",
  "./js/app.js", "./js/api.js", "./js/ui.js", "./js/sprites.js", "./js/avatar.js", "./js/pixelchart.js",
  "./js/views/office.js", "./js/views/room.js", "./js/views/production.js",
  "./js/views/channels.js", "./js/views/pipelines.js", "./js/views/module.js",
  "./js/views/data.js", "./js/views/settings.js", "./js/views/shared.js", "./js/views/ai.js", "./js/views/ai_workers.js", "./js/views/enterprise.js",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api")) return;
  // network-first para o shell (sempre pega a versão nova quando online)
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        if (res.ok && url.origin === location.origin) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(e.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(e.request))
  );
});
