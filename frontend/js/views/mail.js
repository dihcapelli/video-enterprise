// Correio / Quadro de avisos do diretor logado.
// Tudo o que acontece nos times dele (responsável ou collab), o que foi atribuído a ele e os avisos gerais.
// A aba "Tipos de aviso" lista o catálogo de gatilhos (o que dispara cada aviso e quem recebe)
// e deixa ligar/desligar cada um: é a base para parametrizar os triggers.
import { api } from "../api.js";
import { esc, fmtDate, fmtDateTime, toast, toastErr } from "../ui.js";

const FILTERS = [
  { key: "all", label: "Todas" },
  { key: "unread", label: "Não lidas" },
  { key: "times", label: "Meus times" },
  { key: "voce", label: "Para você" },
  { key: "geral", label: "Geral" },
];
const CAT_ICON = { times: "tv", voce: "door", geral: "mega" };
const AUDIENCE = { time: "Responsável + collab do time", pessoa: "Quem recebeu a atribuição", todos: "Todos os diretores" };
const PAGE = 40;
const audienceLabel = (a) => String(a).split(",").map((x) => AUDIENCE[x.trim()] || x).join(" + ");

/** Uma linha de aviso (usada no correio, na sala e no mural do escritório). */
export function noticeRow(n, { compact = false } = {}) {
  return `<li class="notice ${n.read ? "read" : "unread"} cat-${esc(n.category)}" data-notice="${n.id}" data-link="${esc(n.link || "")}">
    <i class="ico" data-ico="${CAT_ICON[n.category] || "mail"}"></i>
    <div class="grow">
      <div class="title">${n.read ? "" : `<span class="dot" aria-label="não lida"></span>`}${esc(n.title)}${n.count > 1 ? ` <span class="badge count">×${n.count}</span>` : ""}</div>
      ${n.body && !compact ? `<div class="nbody">${esc(n.body)}</div>` : ""}
      <small>${fmtDateTime(n.created_at)} · ${esc(n.type_label)}</small>
    </div>
    ${compact ? "" : `<button class="btn sm ghost" data-toggle-read="${n.id}" title="${n.read ? "Marcar como não lida" : "Marcar como lida"}" aria-label="${n.read ? "Marcar como não lida" : "Marcar como lida"}">${n.read ? "○" : "✓"}</button>`}
  </li>`;
}

/** Abre um aviso: marca como lido e vai para o lugar dele. */
export async function openNotice(li, ctx) {
  const id = Number(li.dataset.notice);
  if (li.classList.contains("unread")) await api.post("/notifications/read", { ids: [id] });
  window.dispatchEvent(new Event("studio:mail"));
  if (li.dataset.link) ctx.go(li.dataset.link);
  else return true;
}

export async function render(el, params, ctx) {
  const state = { filter: FILTERS.some((f) => f.key === params[0]) ? params[0] : "all", tab: params[0] === "tipos" ? "types" : "inbox", items: [], data: null, more: false };

  const query = (before) => {
    const q = new URLSearchParams({ limit: PAGE });
    if (state.filter === "unread") q.set("unread", "true");
    else if (state.filter !== "all") q.set("category", state.filter);
    if (before) q.set("before_id", before);
    return `/notifications?${q}`;
  };

  const loadInbox = async (append = false) => {
    const last = append ? state.items.at(-1)?.id : null;
    const r = await api.get(query(last));
    state.items = append ? state.items.concat(r.items) : r.items;
    state.more = r.items.length === PAGE;
    state.data = r;
    draw();
    window.dispatchEvent(new Event("studio:mail"));
  };

  const draw = () => {
    const d = state.data || { unread: 0, unread_by_category: {} };
    const count = (k) => (k === "all" || k === "unread" ? d.unread : d.unread_by_category?.[k] || 0);
    el.innerHTML = `
      <div class="crumbs"><a href="#/room">SALA</a> › CORREIO</div>
      <section class="panel hi mail-head">
        <div class="mailbox-big" aria-hidden="true"><i class="ico" data-ico="mail"></i>${d.unread ? `<span class="flag"></span>` : ""}</div>
        <div class="grow">
          <h1>Correio de ${esc(ctx.me.name)}</h1>
          <p class="dim" style="margin:4px 0 0">${d.unread ? `<b class="y">${d.unread}</b> aviso(s) não lido(s).` : "Tudo lido. 📭"} Atualizações dos seus times, o que foi designado a você e avisos gerais.</p>
        </div>
      </section>

      <div class="tabs" role="tablist">
        <button class="tab ${state.tab === "inbox" ? "on" : ""}" data-tab="inbox" role="tab">Avisos</button>
        <button class="tab ${state.tab === "types" ? "on" : ""}" data-tab="types" role="tab">Tipos de aviso</button>
      </div>

      ${state.tab === "inbox" ? `
      <section class="panel">
        <div class="chips" role="group" aria-label="Filtrar avisos">
          ${FILTERS.map((f) => `<button class="chip ${state.filter === f.key ? "on" : ""}" data-filter="${f.key}">${f.label}${count(f.key) && f.key !== "all" ? ` <b>${count(f.key)}</b>` : ""}</button>`).join("")}
        </div>
        <div class="row mail-actions">
          <button class="btn sm" data-read-all ${d.unread ? "" : "disabled"}>✓ Marcar todas como lidas</button>
          <button class="btn sm ghost" data-clear-read>🗑 Limpar lidas</button>
        </div>
        ${groupByDay(state.items) || `<p class="empty">${state.filter === "unread" ? "Nenhum aviso não lido." : "Nenhum aviso por aqui ainda. Quando alguém mexer nos seus times ou te atribuir algo, aparece aqui."}</p>`}
        ${state.more ? `<div class="row" style="justify-content:center;margin-top:10px"><button class="btn sm" data-more>Carregar mais</button></div>` : ""}
      </section>` : `<div id="types"><p class="empty pixel">Carregando...</p></div>`}`;
    if (state.tab === "types") drawTypes();
  };

  const drawTypes = async () => {
    const box = el.querySelector("#types");
    const r = await api.get("/notifications/types");
    const byCat = {};
    r.types.forEach((t) => (byCat[t.category] ||= { label: t.category_label, list: [] }).list.push(t));
    box.innerHTML = `
      <section class="panel">
        <p class="dim" style="margin-top:0">Cada aviso nasce de um <b>gatilho</b> (um evento no sistema) e vai para um <b>público</b>.
          Desligue o que não quer receber. Esta lista é a base para a gente parametrizar os triggers depois
          (prazos, horários, filtros por time/prioridade, resumo diário...).</p>
        <div class="row" style="gap:6px"><button class="btn sm" data-all-types="1">Ligar todos</button><button class="btn sm ghost" data-all-types="0">Desligar todos</button></div>
      </section>
      ${Object.entries(byCat).map(([cat, g]) => `
      <section class="panel">
        <h2><i class="ico" data-ico="${CAT_ICON[cat]}"></i> ${esc(g.label).toUpperCase()}</h2>
        <ul class="list types">${g.list.map((t) => `<li>
          <label class="switch"><input type="checkbox" data-type="${esc(t.key)}" ${t.enabled ? "checked" : ""}><span></span></label>
          <div class="grow"><div class="title">${esc(t.label)}${t.default ? "" : ` <span class="badge lock">desligado por padrão</span>`}</div>
            <small>⚡ ${esc(t.trigger)}</small><small class="dim">👥 ${esc(audienceLabel(t.audience))} · <code>${esc(t.key)}</code></small></div>
        </li>`).join("")}</ul>
      </section>`).join("")}`;
  };

  const savePrefs = async (prefs) => {
    await api.put("/notifications/prefs", { prefs });
    toast("Preferências salvas");
  };

  await loadInbox();

  el.addEventListener("change", async (e) => {
    const cb = e.target.closest("[data-type]");
    if (!cb) return;
    try { await savePrefs({ [cb.dataset.type]: cb.checked }); } catch (err) { cb.checked = !cb.checked; toastErr(err); }
  });

  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      const tab = t.closest("[data-tab]");
      if (tab) { state.tab = tab.dataset.tab; return draw(); }
      const f = t.closest("[data-filter]");
      if (f) { state.filter = f.dataset.filter; return loadInbox(); }
      const tg = t.closest("[data-toggle-read]");
      if (tg) {
        const n = state.items.find((x) => x.id === Number(tg.dataset.toggleRead));
        await api.post("/notifications/read", { ids: [n.id], unread: n.read });
        return loadInbox();
      }
      if (t.closest("[data-read-all]")) { await api.post("/notifications/read", {}); toast("Tudo marcado como lido"); return loadInbox(); }
      if (t.closest("[data-clear-read]")) { await api.del("/notifications/read"); toast("Avisos lidos removidos"); return loadInbox(); }
      if (t.closest("[data-more]")) return loadInbox(true);
      const all = t.closest("[data-all-types]");
      if (all) {
        const on = all.dataset.allTypes === "1";
        const prefs = Object.fromEntries([...el.querySelectorAll("[data-type]")].map((c) => [c.dataset.type, on]));
        await savePrefs(prefs);
        return drawTypes();
      }
      const li = t.closest("[data-notice]");
      if (li) { if (await openNotice(li, ctx)) loadInbox(); }
    } catch (err) { toastErr(err); }
  });
}

function groupByDay(items) {
  if (!items.length) return "";
  const groups = new Map();
  for (const n of items) {
    const day = fmtDate(n.created_at);
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day).push(n);
  }
  const today = fmtDate(new Date().toISOString());
  return [...groups].map(([day, list]) => `
    <h3 class="day">${day === today ? "HOJE" : day}</h3>
    <ul class="list notices">${list.map((n) => noticeRow(n)).join("")}</ul>`).join("");
}
