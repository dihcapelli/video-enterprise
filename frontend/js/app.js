// Bootstrap da SPA: roteador por hash, HUD do diretor logado e cache de referência.
import { api, navCache, session } from "./api.js";
import { $, $$, enhanceDates, esc, hydrateIcons, levelBar, toast, toastErr } from "./ui.js";
import { directorSvg } from "./avatar.js";

const VIEWS = {
  office: () => import("./views/office.js"),
  room: () => import("./views/room.js"),
  production: () => import("./views/production.js"),
  calendar: () => import("./views/calendar.js"),
  package: () => import("./views/package.js"),
  channels: () => import("./views/channels.js"),
  pipelines: () => import("./views/pipelines.js"),
  module: () => import("./views/module.js"),
  ai: () => import("./views/ai.js"),
  data: () => import("./views/data.js"),
  results: () => import("./views/results.js"),
  ideas: () => import("./views/ideas.js"),
  radar: () => import("./views/radar.js"),
  enterprise: () => import("./views/enterprise.js"),
  settings: () => import("./views/settings.js"),
  mail: () => import("./views/mail.js"),
};
const MAIL_POLL_MS = 30000;
let unread = 0;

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
    unread = 0;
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
    <a class="btn sm ghost mail-btn" href="#/mail" title="Correio (avisos)" aria-label="Correio: ${unread} não lido(s)"><i class="ico" data-ico="mail"></i><span class="hide-sm">Correio</span><b class="mail-badge" ${unread ? "" : "hidden"}>${unread > 99 ? "99+" : unread}</b></a>
    <a class="btn sm ghost" href="#/office" title="Vista do escritório" aria-label="Escritório"><i class="ico" data-ico="office"></i><span class="hide-sm">Escritório</span></a>
    <button class="btn sm ghost" data-logout title="Sair da sala (trancar)" aria-label="Sair"><i class="ico" data-ico="power"></i><span class="hide-sm">Sair</span></button>`;
}

/** Contador de avisos não lidos no HUD (polling leve + evento "studio:mail" após ler). */
async function refreshMail() {
  if (!session.token || !ctx.me || document.hidden) return;
  try {
    const r = await api.get("/notifications/summary");
    if (r.unread === unread) return;
    unread = r.unread;
    const b = $("#hud .mail-badge");
    if (!b) return;
    b.hidden = !unread;
    b.textContent = unread > 99 ? "99+" : unread;
    b.closest("a").setAttribute("aria-label", `Correio: ${unread} não lido(s)`);
  } catch { /* offline ou sessão expirada: o fluxo de logout já trata */ }
}

let navSeq = 0;

async function route(revalidate = false) {
  const seq = ++navSeq;
  const hash = location.hash.replace(/^#\/?/, "");
  const [name = "", ...params] = hash.split("/").filter(Boolean);
  let view = name === "select" ? "office" : name || (session.token && ctx.me ? "room" : "office");
  const unknown = !VIEWS[view];
  if (unknown) view = "room";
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
  $$("#bottomnav a").forEach((a) => a.classList.toggle("on", a.dataset.nav === (["calendar", "package"].includes(view) ? "production" : view)));
  if (!revalidate) { renderHud(); refreshMail(); }

  // Novo nó a cada rota: descarta listeners da tela anterior.
  const old = $("#view");
  const el = old.cloneNode(false);
  // Redesenho com dados novos: mantém a altura e a rolagem para a tela não pular.
  const keepY = window.scrollY;
  if (revalidate) el.style.minHeight = `${old.offsetHeight}px`;
  else el.innerHTML = `<p class="empty pixel">Carregando...</p>`;
  old.replaceWith(el);
  if (unknown && session.token && ctx.me) {
    el.innerHTML = `<div class="panel"><h2>Página não encontrada</h2><p>O endereço <code>${esc(location.hash)}</code> não existe no Studio.</p>
      <p><a class="btn primary" href="#/room">Ir para a Sala do Diretor</a></p></div>`;
    el.focus({ preventScroll: true });
    return;
  }
  const n = navCache.begin();
  try {
    const mod = await VIEWS[view]();
    await mod.render(el, params, ctx);
    hydrateIcons(el);
    if (revalidate) { navCache.end(n); el.style.minHeight = ""; window.scrollTo(0, keepY); return; }
    navCache.end(n).then((changed) => {
      if (changed && seq === navSeq && canRedraw(el)) route(true);
    });
  } catch (e) {
    navCache.end(n);
    console.error(e);
    // Só sugere o servidor quando a falha foi de rede (sem resposta); erro da API já traz a explicação.
    const offline = e instanceof TypeError || !e.status;
    el.innerHTML = `<div class="panel"><h2>Ops!</h2><p>${esc(e.message)}</p>
      ${offline ? `<p class="dim">Verifique sua conexão e se o servidor está no ar.</p>` : `<p><a class="btn" href="#/room">Voltar para a Sala</a></p>`}</div>`;
  }
  el.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

/** Só redesenha se a pessoa não estiver digitando ou com uma janela (modal) aberta. */
function canRedraw(el) {
  if (!el.isConnected || $(".modal-back")) return false;
  const a = document.activeElement;
  return !(a && a !== el && el.contains(a) && a.matches("input, textarea, select, [contenteditable]"));
}

/** Baixa o código de todas as telas com o app parado, para a troca não esperar a rede. */
function preloadViews() {
  const idle = window.requestIdleCallback || ((f) => setTimeout(f, 1500));
  idle(() => { for (const load of Object.values(VIEWS)) load().catch(() => {}); });
}

async function boot() {
  hydrateIcons(document);
  // Ícones pixelados em conteúdo re-renderizado dinamicamente.
  new MutationObserver((muts) => {
    if (muts.some((m) => m.addedNodes.length)) { hydrateIcons(document.body); enhanceDates(document.body); }
  }).observe(document.body, { childList: true, subtree: true });
  try {
    await ctx.loadRefs();
    // Confere se o token salvo ainda vale (pode ter expirado ou a senha mudado).
    if (session.token) {
      const r = await api.get("/me");
      if (!r.director) session.clear();
    }
  } catch (e) { toastErr(e); }
  window.addEventListener("hashchange", () => route());
  // Formulários da SPA nunca recarregam a página no Enter (sem handler inline, para a CSP).
  document.addEventListener("submit", (e) => { if (e.target.matches("form[data-nosubmit]")) e.preventDefault(); }, true);
  window.addEventListener("studio:logout", () => { toast("Sessão expirada. Entre de novo na sua sala.", "err"); ctx.go("#/office"); });
  $("#hud").addEventListener("click", (e) => { if (e.target.closest("[data-logout]")) ctx.logout("Sala trancada. Até logo!"); });
  window.addEventListener("studio:mail", refreshMail);
  setInterval(refreshMail, MAIL_POLL_MS);
  document.addEventListener("visibilitychange", refreshMail);
  route();
  preloadViews();
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    navigator.serviceWorker.register("sw.js").catch(() => {});
    // aviso do celular tocado com o Studio já aberto: o service worker pede para ir à tela
    navigator.serviceWorker.addEventListener("message", (e) => { if (e.data?.go) ctx.go(e.data.go); });
  }
}

boot();
