// Bootstrap da SPA: roteador por hash, HUD do diretor logado e cache de referência.
import { api, session } from "./api.js";
import { $, $$, esc, hydrateIcons, levelBar, toast, toastErr } from "./ui.js";
import { directorSvg } from "./avatar.js";

const VIEWS = {
  office: () => import("./views/office.js"),
  room: () => import("./views/room.js"),
  production: () => import("./views/production.js"),
  channels: () => import("./views/channels.js"),
  pipelines: () => import("./views/pipelines.js"),
  module: () => import("./views/module.js"),
  ai: () => import("./views/ai.js"),
  data: () => import("./views/data.js"),
  enterprise: () => import("./views/enterprise.js"),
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
    if (session.directorId && !this.me) session.clear();
  },
  async refreshHud() {
    ctx.directors = await api.get("/directors");
    renderHud();
  },
  go(hash) { if (location.hash === hash) route(); else location.hash = hash; },
  logout(msg) {
    session.clear();
    if (msg) toast(esc(msg));
    ctx.go("#/office");
  },
  rerender() { route(); },
};

function renderHud() {
  const me = ctx.me;
  const hud = $("#hud");
  if (!me) { hud.innerHTML = ""; return; }
  hud.innerHTML = `
    <div class="who">
      <a class="sprite avatar-sm" href="#/room" title="Minha sala">${directorSvg(me)}</a>
      <span class="name">${esc(me.name)}</span>
    </div>
    <span class="lv">Lv ${me.level.level}</span>
    ${levelBar(me.level)}
    <a class="btn sm ghost" href="#/enterprise" title="Ambiente Enterprise (CRM)" aria-label="Enterprise"><i class="ico" data-ico="enterprise"></i><span class="hide-sm">Enterprise</span></a>
    <a class="btn sm ghost" href="#/office" title="Vista do escritório" aria-label="Escritório"><i class="ico" data-ico="office"></i><span class="hide-sm">Escritório</span></a>
    <button class="btn sm ghost" data-logout title="Sair da sala (trancar)" aria-label="Sair"><i class="ico" data-ico="power"></i><span class="hide-sm">Sair</span></button>`;
}

async function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const [name = "", ...params] = hash.split("/").filter(Boolean);
  let view = name === "select" ? "office" : name || (session.token && ctx.me ? "room" : "office");
  if (!VIEWS[view]) view = "room";
  // Ver os detalhes exige estar logado; sem sessão, tudo leva ao escritório (que é público).
  if (view !== "office" && !(session.token && ctx.me)) view = "office";

  document.body.classList.toggle("no-nav", !ctx.me || !session.token);
  document.body.classList.toggle("office-view", view === "office");
  const ent = view === "enterprise";
  document.body.classList.toggle("enterprise-mode", ent);
  $("#bottomnav").hidden = false;
  $("#bottomnav-studio").hidden = ent;
  $("#bottomnav-ent").hidden = !ent;
  $(".brand").setAttribute("href", ent ? "#/enterprise" : "#/room");
  $(".brand-text").innerHTML = ent ? "ENTER<b>PRISE</b>" : "STUDIO<b>16</b>";
  $$("#bottomnav-ent a").forEach((a) => a.classList.toggle("on", a.dataset.entnav === (params[0] === "company" ? "companies" : params[0] || "home")));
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
  try {
    await ctx.loadRefs();
    // Confere se o token salvo ainda vale (pode ter expirado ou a senha mudado).
    if (session.token) {
      const r = await api.get("/me");
      if (!r.director) session.clear();
    }
  } catch (e) { toastErr(e); }
  window.addEventListener("hashchange", route);
  window.addEventListener("studio:logout", () => { toast("Sessão expirada. Entre de novo na sua sala.", "err"); ctx.go("#/office"); });
  $("#hud").addEventListener("click", (e) => { if (e.target.closest("[data-logout]")) ctx.logout("Sala trancada. Até logo!"); });
  route();
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
}

boot();
