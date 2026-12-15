// Service worker: cache do "shell" para abrir rápido e funcionar como app instalável.
// A API (/api) é sempre rede: os dados vivem no servidor.
const CACHE = "studio16-v28";
const SHELL = [
  "./", "./index.html", "./css/app.css?v=16", "./manifest.webmanifest", "./icons/icon.svg",
  "./js/app.js", "./js/api.js", "./js/ui.js", "./js/sprites.js", "./js/avatar.js", "./js/pixelchart.js",
  "./js/views/office.js", "./js/views/room.js", "./js/views/production.js",
  "./js/views/channels.js", "./js/views/pipelines.js", "./js/views/module.js",
  "./js/views/ai.js", "./js/views/ai_workers.js", "./js/views/data.js", "./js/views/results.js",
  "./js/views/ideas.js", "./js/views/radar.js", "./js/views/enterprise.js", "./js/views/settings.js",
  "./js/views/mail.js", "./js/views/shared.js", "./js/views/stage_ai.js", "./js/views/calendar.js", "./js/views/clips.js", "./js/views/checklist.js", "./js/views/package.js",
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

// ---- Avisos no celular (web push): o servidor manda {title, body, link, tag}.
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Studio 16-bit", {
    body: d.body || "", tag: d.tag || undefined, renotify: Boolean(d.tag),
    icon: "./icons/icon-192.png", badge: "./icons/icon-192.png", data: { link: d.link || "#/mail" },
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = new URL("./" + (e.notification.data?.link || "#/mail"), self.registration.scope).href;
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const w = wins.find((c) => c.url.startsWith(self.registration.scope));
    if (w) { await w.focus(); try { await w.navigate(url); } catch { w.postMessage({ go: e.notification.data?.link }); } return; }
    await self.clients.openWindow(url);
  })());
});
