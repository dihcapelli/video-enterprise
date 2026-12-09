// Bootstrap da SPA: roteador por hash, HUD do diretor ativo e cache de referência.
import { api, session } from "./api.js";
import { $, $$, esc, hydrateIcons, levelBar, toastErr } from "./ui.js";
import { characterSvg } from "./sprites.js";

const VIEWS = {
  select: () => import("./views/select.js"),
  room: () => import("./views/room.js"),
  production: () => import("./views/production.js"),
  channels: () => import("./views/channels.js"),
  pipelines: () => import("./views/pipelines.js"),
  module: () => import("./views/module.js"),
  ai: () => import("./views/ai.js"),
  data: () => import("./views/data.js"),
  settings: () => import("./views/settings.js"),
};

/** Contexto compartilhado com as telas. */
export const ctx = {
  directors: [],
  settings: null,
  get me() { return this.directors.find((d) => d.id === session.directorId) || null; },
  directorName(id) { return this.directors.find((d) => d.id === id)?.name || "—"; },
  async loadRefs() {
    [this.directors, this.settings] = await Promise.all([api.get("/directors"), api.get("/settings")]);
    if (session.directorId && !this.me) session.directorId = null;
  },
  async refreshHud() {
    ctx.directors = await api.get("/directors");
    renderHud();
  },
  go(hash) { location.hash = hash; },
  rerender() { route(); },
};

function renderHud() {
  const me = ctx.me;
  const hud = $("#hud");
  if (!me) { hud.innerHTML = ""; return; }
  hud.innerHTML = `
    <div class="who">
      <span class="sprite" style="width:34px;height:34px">${characterSvg(me.color, me.sprite)}</span>
      <span class="name">${esc(me.name)}</span>
    </div>
    <span class="lv">Lv ${me.level.level}</span>
    ${levelBar(me.level)}
    <a class="btn sm ghost" href="#/select" title="Trocar de sala/diretor">Trocar</a>`;
}

async function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const [name = "", ...params] = hash.split("/").filter(Boolean);
  let view = name || (session.directorId ? "room" : "select");
  if (!VIEWS[view]) view = "room";
  if (view !== "select" && !ctx.me) view = "select";

  document.body.classList.toggle("no-nav", view === "select");
  $$("#bottomnav a").forEach((a) => a.classList.toggle("on", a.dataset.nav === view));
  renderHud();

  // Novo nó a cada rota: descarta listeners da tela anterior.
  const old = $("#view");
  const el = old.cloneNode(false);
  old.replaceWith(el);
  el.innerHTML = `<p class="empty pixel">Carregando...</p>`;
  try {
    const mod = await VIEWS[view]();
    await mod.render(el, params, ctx);
    hydrateIcons(el);
  } catch (e) {
    console.error(e);
    el.innerHTML = `<div class="panel"><h2>Ops!</h2><p>${esc(e.message)}</p>
      <p class="dim">Verifique se o servidor está rodando (python run.py).</p></div>`;
  }
  el.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

async function boot() {
  hydrateIcons(document);
  // Ícones pixelados em conteúdo re-renderizado dinamicamente.
  new MutationObserver((muts) => {
    if (muts.some((m) => m.addedNodes.length)) hydrateIcons(document.body);
  }).observe(document.body, { childList: true, subtree: true });
  try { await ctx.loadRefs(); } catch (e) { toastErr(e); }
  window.addEventListener("hashchange", route);
  route();
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
}

boot();
