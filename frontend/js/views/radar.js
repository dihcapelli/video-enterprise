// Radar de Nichos: pesquisas no YouTube, canais analisados (notas 0 a 100) e vídeos → outlier/ideia.
// As pesquisas ficam na aba "📡 Radar · Outliers" da página Ideias; aqui ficam os canais e a ficha.
import { api } from "../api.js";
import { barChart } from "../pixelchart.js";
import { confirmBox, esc, fmtDate, fmtDateTime, fmtNum, formModal, toast, toastErr } from "../ui.js";
import { copyText } from "./stage_ai.js";

const STATUS = {
  fila: ["NA FILA", "info"], rodando: ["RODANDO", "info"], pausada: ["PAUSADA", "warning"], concluida: ["CONCLUÍDA", "collab"],
  erro: ["ERRO", "critical"], cancelada: ["CANCELADA", ""], aguarda_ia: ["ESPERANDO A IA", "warning"],
};
const NOTE_NAMES = { crescimento: "Crescimento recente", desempenho: "Desempenho dos vídeos", recorrencia: "Recorrência de sucesso", maturidade: "Idade e maturidade" };
const FORMAT = { short: "SHORTS", longo: "LONGOS", misto: "MISTO" };
const x = (r) => (r == null ? "—" : `${String(Number(r).toFixed(1)).replace(".", ",")}×`);
const scoreBadge = (c) => `<span class="badge ${c.score == null ? "" : c.score >= 75 ? "collab" : c.score >= 60 ? "count" : c.score >= 40 ? "info" : ""}" title="${esc(c.band)}">${c.score == null ? "—" : Math.round(c.score)}</span>`;

const units = (n) => (n >= 1000 && n % 1000 === 0 ? `${n / 1000} mil` : fmtNum(n));
const SOURCES = { radar: "Radar", resultados: "Resultados", outliers: "Outliers" };

/** Cota do YouTube hoje: total gasto pelo Studio (Radar + Resultados + outliers), buscas e quando zera. */
export function quotaHtml(q) {
  const pct = Math.min(100, (q.total_today / Math.max(1, q.google_daily)) * 100);
  const resets = new Date(q.resets_at + "Z").toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });
  const parts = Object.entries(q.by_source || {}).filter(([, v]) => v).map(([k, v]) => `${SOURCES[k] || k} ${fmtNum(v)}`);
  return `<section class="panel" style="margin:12px 0">
    <div class="row between" style="gap:8px"><h3 style="margin:0">COTA DO YOUTUBE HOJE</h3>
      <small>${fmtNum(q.total_today)} de ${units(q.google_daily)} unidades · ${q.searches_today} busca${q.searches_today === 1 ? "" : "s"}</small></div>
    <div class="bar ${pct >= 80 ? "gold" : ""}" style="margin:10px 0" title="${pct.toFixed(1)}% da cota diária">
      <i style="width:calc(${pct.toFixed(1)}% - 4px)"></i><span>${pct < 1 && q.total_today ? "<1" : Math.round(pct)}%</span></div>
    <small class="dim">Zera à meia-noite do Pacífico (4h ou 5h em Brasília; hoje às ${resets}). Uma busca custa 100; ler canais e vídeos custa 1 a cada 50.
      ${parts.length ? `Gasto hoje: ${parts.join(" · ")}.` : ""}${q.cap < q.google_daily ? ` Teto do Radar: ${fmtNum(q.radar_today)} de ${fmtNum(q.cap)}.` : ""}</small>
  </section>`;
}

export function searchesHtml(items) {
  if (!items.length) return `<p class="empty" style="padding:8px">Nenhuma pesquisa ainda.</p>`;
  return `<ul class="list">${items.map((s) => {
    const [l, c] = STATUS[s.status] || [s.status, ""];
    const what = s.kind === "rapido" ? `Rápido · ${esc(s.category_name)}` : s.kind === "profundo" ? `Profundo · ${esc(s.category_name)}`
      : s.kind === "atualizar" ? "Atualizar salvos"
      : `Personalizado · ${esc([...s.terms, ...s.links].slice(0, 3).join(", "))}${s.terms.length + s.links.length > 3 ? "…" : ""}`;
    return `<li><div class="grow">
      <div class="row" style="gap:6px"><b>#${s.id} ${what}</b> <span class="badge ${c}">${l}</span>
        <span class="tag">${esc(s.country)} · ${esc(s.language)}</span> <span class="tag">outlier: longo ${x(s.min_ratio)} · Short ${x(s.min_ratio_short)}</span>
        ${s.ai_check ? `<span class="tag" title="A IA confere o tema antes de criar os outliers">🤖 tema</span>` : ""}</div>
      <small>${esc(s.progress)} · ${fmtNum(s.units_spent)} de ~${fmtNum(s.units_estimated)} unidades · ${fmtDateTime(s.created_at)}</small>
      ${s.error ? `<div class="dim">${esc(s.error)}</div>` : ""}</div>
      <div class="row" style="gap:4px">
        ${s.channels_analyzed ? `<a class="btn sm" href="#/radar/busca/${s.id}">Canais (${s.channels_analyzed})</a>` : ""}
        ${s.status === "aguarda_ia" ? `<button class="btn sm" data-ai-copy="${s.id}" title="Cole num chat do claude.ai">📋 Copiar prompt</button>
          <button class="btn sm primary" data-ai-paste="${s.id}">Colar resposta</button>
          <button class="btn sm ghost" data-ai-skip="${s.id}" title="Cria todos os candidatos, sem checar o tema">Pular</button>` : ""}
        ${["pausada", "erro"].includes(s.status) ? `<button class="btn sm primary" data-resume="${s.id}">▶ Retomar</button>` : ""}
        ${["fila", "rodando", "pausada", "aguarda_ia"].includes(s.status) ? `<button class="btn sm" data-cancel="${s.id}">Cancelar</button>` : ""}
      </div></li>`;
  }).join("")}</ul>`;
}

/** Formulário de nova pesquisa: mostra a cota estimada antes de rodar. Resolve com a pesquisa criada. */
export async function newSearchModal(meta, channels) {
  const opts = (o) => Object.entries(o);
  const fields = [
    { name: "kind", label: "Tipo", type: "select", value: "rapido", options: opts(meta.kinds) },
    { name: "category", label: "Categoria (Rápido e Profundo)", type: "select", value: "historia", options: [["", "—"], ...opts(meta.categories)] },
    { name: "country", label: "País", type: "select", value: "BR", options: opts(meta.countries) },
    { name: "language", label: "Idioma", type: "select", value: "pt", options: opts(meta.languages) },
    { name: "channel_id", label: "Outliers vão para o canal", type: "select", numeric: true, value: "",
      options: [["", "— todos do nicho —"], ...channels.filter((c) => c.can_edit !== false).map((c) => [c.id, c.name])] },
    { name: "niche", label: "Nicho dos outliers", value: "", list: [], emptyAs: "", placeholder: "do canal escolhido" },
    { name: "min_ratio", label: "Vídeo longo vira outlier a partir de", type: "select", value: "5",
      options: [["2", "2× (acima da média)"], ["3", "3×"], ["5", "5× (destaque)"], ["10", "10× (possível viral)"]] },
    { name: "min_ratio_short", label: "Short vira outlier a partir de", type: "select", value: "10",
      options: [["5", "5×"], ["10", "10×"], ["20", "20×"], ["50", "50×"]] },
    { name: "ai_check", label: "🤖 IA confere o tema antes de criar os outliers (sem a chave da Anthropic: copiar e colar no claude.ai)", type: "checkbox", value: true, full: true },
    { name: "max_channels", label: "Máx. de canais analisados (vazio: 30; Profundo: 60)", type: "number", min: 5, value: "", emptyAs: "" },
    { name: "terms", label: "Personalizado: termos de busca (um por linha, até 10)", type: "textarea", value: "", emptyAs: "" },
    { name: "links", label: "Personalizado: links ou @ de canais e vídeos (um por linha, até 50)", type: "textarea", value: "", emptyAs: "" },
    { name: "pages", label: "Páginas por termo (1 a 3)", type: "number", min: 1, value: 1 },
  ];
  return formModal({
    title: "📡 Nova pesquisa do Radar", fields, submitLabel: "Ver custo e pesquisar",
    onSubmit: async (d) => {
      const body = { ...d, min_ratio: Number(d.min_ratio), min_ratio_short: Number(d.min_ratio_short), max_channels: d.max_channels ? Number(d.max_channels) : null, pages: Number(d.pages || 1),
        channel_id: d.channel_id || null, terms: (d.terms || "").split("\n").map((t) => t.trim()).filter(Boolean),
        links: (d.links || "").split(/\s+/).filter(Boolean) };
      const est = await api.post("/radar/searches", { ...body, estimate_only: true });
      const left = est.quota.cap - est.quota.radar_today;
      if (!(await confirmBox(`Esta pesquisa gasta cerca de ${fmtNum(est.units)} unidades da cota do YouTube. Restam ${fmtNum(left)} das ${fmtNum(est.quota.cap)} do Radar hoje. Rodar agora?`, "Pesquisar", "primary"))) return false;
      return api.post("/radar/searches", body);
    },
  });
}

// ---------------------------------------------------------------- tela de canais e ficha
export async function render(el, params, ctx) {
  if (params[0] && /^\d+$/.test(params[0])) return renderChannel(el, Number(params[0]), ctx);
  if (params[0] === "nichos") return renderNiches(el, ctx);
  const meta = await api.get("/radar/meta");
  const f = { order: "nota", page: 1, saved: "", language: "", min_score: "", format: "", q: "", search_id: params[0] === "busca" ? params[1] || "" : "" };
  const load = async () => {
    const data = await api.get("/radar/channels", f);
    el.innerHTML = `
      <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › <a href="#/ideas/outliers">IDEIAS & RADAR</a> › CANAIS ANALISADOS</div>
      <div class="page-head"><h1>📡 CANAIS DO RADAR</h1><a class="btn ghost" href="#/ideas/outliers">Pesquisas e outliers</a></div>
      <p class="dim">Notas de 0 a 100 só com dados lidos do YouTube: crescimento, desempenho (3º melhor vídeo recente), recorrência
        e maturidade. Sem dado, a nota fica em branco e o peso vai para as outras.${f.search_id ? ` Mostrando a pesquisa #${esc(f.search_id)}.` : ""}</p>
      <div class="row" style="gap:8px;margin-bottom:8px">
        <input data-f="q" placeholder="Buscar canal" value="${esc(f.q)}" style="max-width:200px">
        <select data-f="language"><option value="">Todos os idiomas</option>${Object.entries(meta.languages).map(([k, l]) => `<option value="${k}" ${f.language === k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
        <select data-f="format"><option value="">Qualquer formato</option>${Object.entries(FORMAT).map(([k, l]) => `<option value="${k}" ${f.format === k ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select data-f="min_score"><option value="">Qualquer nota</option>${[40, 60, 75, 90].map((n) => `<option value="${n}" ${String(f.min_score) === String(n) ? "selected" : ""}>${n}+</option>`).join("")}</select>
        <select data-f="saved"><option value="">Todos</option><option value="favoritos" ${f.saved === "favoritos" ? "selected" : ""}>★ Favoritos</option><option value="observados" ${f.saved === "observados" ? "selected" : ""}>👁 Observados</option></select>
        <select data-f="order">${[["nota", "Maior nota"], ["inscritos", "Mais inscritos"], ["recentes", "Lidos por último"]].map(([k, l]) => `<option value="${k}" ${f.order === k ? "selected" : ""}>${l}</option>`).join("")}</select>
        ${f.search_id ? `<button class="btn sm" data-clear-search>Ver todos</button>` : ""}
      </div>
      <section class="panel">${data.items.length ? `<ul class="list">${data.items.map((c) => `<li>
        ${scoreBadge(c)}
        <div class="grow"><div class="row" style="gap:6px"><a href="#/radar/${c.id}"><b>${esc(c.title)}</b></a>
          ${c.favorite ? "★" : ""}${c.watch ? "👁" : ""} ${c.format ? `<span class="badge">${FORMAT[c.format]}</span>` : ""}
          ${c.incomplete ? `<span class="badge" title="Algumas notas sem dado">INCOMPLETA</span>` : ""} <span class="tag">${esc(c.country || "?")} · ${esc(c.language)}</span></div>
          <small>${fmtNum(c.subscribers)} inscritos · ${fmtNum(c.views)} views · ${fmtNum(c.video_count)} vídeos · ${esc(c.band)}</small></div>
        <a class="btn sm" href="#/radar/${c.id}">Ficha ›</a></li>`).join("")}</ul>
        <div class="row between"><small>${data.total} canais · página ${data.page} de ${data.pages}</small><div class="row" style="gap:4px">
          <button class="btn sm" data-page="${data.page - 1}" ${data.page <= 1 ? "disabled" : ""}>◀</button>
          <button class="btn sm" data-page="${data.page + 1}" ${data.page >= data.pages ? "disabled" : ""}>▶</button></div></div>`
        : `<p class="empty">Nenhum canal analisado com esses filtros. Rode uma pesquisa em Ideias & Radar → 📡 Radar · Outliers.</p>`}</section>`;
  };
  await load();
  el.addEventListener("change", (e) => {
    const k = e.target.dataset.f;
    if (!k) return;
    f[k] = e.target.value; f.page = 1;
    load().catch(toastErr);
  });
  el.addEventListener("click", (e) => {
    const p = e.target.closest("[data-page]");
    if (p && !p.disabled) { f.page = Number(p.dataset.page); load().catch(toastErr); }
    if (e.target.closest("[data-clear-search]")) { f.search_id = ""; ctx.go("#/radar"); }
  });
}

async function renderChannel(el, id, ctx) {
  const channels = await api.get("/channels");
  let c = await api.get(`/radar/channels/${id}`);
  const paint = () => {
    const vids = c.videos;
    const med = c.metrics?.mediana;
    el.innerHTML = `
      <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › <a href="#/ideas/outliers">IDEIAS & RADAR</a> › <a href="#/radar">CANAIS</a> › ${esc(c.title).toUpperCase()}</div>
      <div class="page-head"><h1>${esc(c.title)}</h1>
        <div class="row"><a class="btn ghost" href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">▶ YouTube</a>
          <button class="btn ${c.favorite ? "gold" : ""}" data-fav>★ ${c.favorite ? "Favorito" : "Favoritar"}</button>
          <button class="btn ${c.watch ? "gold" : ""}" data-watch>👁 ${c.watch ? "Observando" : "Observar"}</button>
          <button class="btn" data-refresh title="Lê de novo agora (~3 unidades)">↻ Analisar de novo</button></div></div>
      <section class="panel" style="margin-bottom:16px">
        <div class="row between"><div class="row" style="gap:8px">${scoreBadge(c)} <b>${esc(c.band)}</b>
          ${c.incomplete ? `<span class="badge">ANÁLISE INCOMPLETA</span>` : ""}</div>
          <small>${fmtNum(c.subscribers)} inscritos · ${fmtNum(c.views)} views · ${fmtNum(c.video_count)} vídeos
            ${c.metrics?.idade_dias != null ? ` · ${fmtNum(c.metrics.idade_dias)} dias de canal` : ""} · lido ${fmtDateTime(c.analyzed_at)}</small></div>
        <p class="dim">${esc(c.score_how)}</p>
        <ul class="list">${Object.entries(NOTE_NAMES).map(([k, l]) => { const n = c.scores[k] || {}; return `<li>
          <span class="badge ${n.valor == null ? "" : "info"}">${n.valor == null ? "—" : Math.round(n.valor)}</span>
          <div class="grow"><b>${l}</b><div class="dim">${esc(n.como || "")}</div></div></li>`; }).join("")}</ul>
      </section>
      <section class="panel" style="margin-bottom:16px"><h2>VIEWS POR VÍDEO (ÚLTIMOS ${vids.length})</h2>
        <div class="chart-box"><canvas id="rv-chart"></canvas></div>
        <small class="dim">Linha tracejada: mediana dos vídeos recentes (${fmtNum(med)} views). Formato: ${esc(FORMAT[c.metrics?.formato] || "—")}
          · ${fmtNum(c.metrics?.posts_30d)} posts em 30 dias.</small></section>
      <section class="panel" style="margin-bottom:16px"><div class="field"><label for="rc_notes">Notas de vocês sobre o canal</label>
        <textarea id="rc_notes" maxlength="4000">${esc(c.notes || "")}</textarea></div>
        <div class="row" style="justify-content:flex-end"><button class="btn sm primary" data-save-notes>Salvar notas</button></div></section>
      <section class="panel"><h2>VÍDEOS</h2><ul class="list">${[...vids].sort((a, b) => (b.ratio ?? -1) - (a.ratio ?? -1)).map((v) => `<li>
        <span class="badge ${v.ratio >= 5 ? "collab" : v.ratio >= 2 ? "info" : ""}" title="Views ÷ mediana do canal">${x(v.ratio)}</span>
        <div class="grow"><a href="${esc(v.url)}" target="_blank" rel="noopener noreferrer"><b>${esc(v.title)}</b></a>
          <small>${v.kind === "short" ? "Short" : "Longo"} · ${fmtNum(v.views)} views · ${fmtDate(String(v.published_at).slice(0, 10))}${v.partial ? " · parcial (menos de 7 dias)" : ""}${v.is_outlier ? " · 📈 já é outlier" : ""}</small></div>
        <div class="row" style="gap:4px">
          ${v.is_outlier ? "" : `<button class="btn sm" data-outlier="${v.id}" title="Vai para Ideias → Outliers">📈 Virar outlier</button>`}
          <button class="btn sm" data-idea="${v.id}" title="Vai para o banco de ideias">💡 Virar ideia</button></div></li>`).join("")}</ul></section>`;
    const recent = [...vids].sort((a, b) => String(a.published_at).localeCompare(String(b.published_at)));
    const canvas = el.querySelector("#rv-chart");
    barChart(canvas, recent.map((v) => fmtDate(String(v.published_at).slice(0, 10))), [{ name: "Views", color: "#5fa8ff", values: recent.map((v) => v.views || 0) }]);
    if (med) {
      // mesma área de desenho do barChart (pad 52/12/12/26)
      const g = canvas.getContext("2d"); const { width: w, height: h } = canvas.getBoundingClientRect();
      const max = Math.max(1, ...recent.map((v) => v.views || 0)); const ih = h - 12 - 26;
      const y = Math.round(12 + ih - (med / max) * ih) + 0.5;
      g.strokeStyle = "#f2c94c"; g.lineWidth = 2; g.setLineDash([6, 4]); g.beginPath(); g.moveTo(52, y); g.lineTo(w - 12, y); g.stroke(); g.setLineDash([]);
    }
  };
  paint();
  const pickChannel = (title) => formModal({ title, submitLabel: "Confirmar", fields: [
    { name: "channel_id", label: "Para o canal", type: "select", numeric: true, value: "",
      options: [["", "— geral (todos do nicho) —"], ...channels.filter((ch) => ch.can_edit !== false).map((ch) => [ch.id, ch.name])] }],
  onSubmit: (d) => d });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      if (t.closest("[data-fav]")) { c = { ...c, ...(await api.patch(`/radar/channels/${id}`, { favorite: !c.favorite })) }; paint(); }
      else if (t.closest("[data-watch]")) { c = { ...c, ...(await api.patch(`/radar/channels/${id}`, { watch: !c.watch })) }; paint(); }
      else if (t.closest("[data-save-notes]")) { await api.patch(`/radar/channels/${id}`, { notes: el.querySelector("#rc_notes").value }); toast("Notas salvas"); }
      else if (t.closest("[data-refresh]")) { c = await api.post(`/radar/channels/${id}/refresh`); paint(); toast("Canal relido", "xp"); }
      else if (t.closest("[data-outlier]")) {
        const d = await pickChannel("Virar outlier"); if (!d) return;
        await api.post(`/radar/videos/${t.closest("[data-outlier]").dataset.outlier}/outlier`, { channel_id: d.channel_id || null });
        c = await api.get(`/radar/channels/${id}`); paint(); toast("Foi para Ideias → Outliers", "xp");
      } else if (t.closest("[data-idea]")) {
        const d = await pickChannel("Virar ideia"); if (!d) return;
        await api.post(`/radar/videos/${t.closest("[data-idea]").dataset.idea}/idea`, { channel_id: d.channel_id || null });
        toast("Foi para o banco de ideias", "xp");
      }
    } catch (err) { toastErr(err); }
  });
}


// ---------------------------------------------------------------- subnichos (fase 2)
/** Resumo para o painel do Radar: quantos subnichos e quantos esperam a IA. */
export function nichesLine(n) {
  if (!n) return "";
  return `<div class="row between" style="gap:8px;margin-top:10px">
    <span>🧩 <b>SUBNICHOS</b> · ${n.total} achado${n.total === 1 ? "" : "s"}${n.pending_ai ? ` · <span class="badge warning">${n.pending_ai} esperando nome da IA</span>` : ""}</span>
    <a class="btn sm" href="#/radar/nichos">Ver subnichos ›</a></div>`;
}

const AI_HELP = "Sem a chave da Anthropic? Use 📋 Copiar prompt, cole num chat do claude.ai e traga a resposta em Colar resposta.";

async function renderNiches(el, ctx) {
  const channels = await api.get("/channels");
  const f = { market: sessionStorage.getItem("studio.niches.market") || "", hidden: false };
  let data = null;
  const chOpts = [["", "— geral —"], ...channels.filter((c) => c.can_edit !== false).map((c) => [c.id, c.name])];

  const nicheHtml = (n) => `<li><div class="grow">
      <div class="row" style="gap:6px"><b>${esc(n.ai_name || n.name)}</b>
        ${n.ai_name ? `<span class="badge info" title="Nome dado pela IA">🤖 SUGESTÃO DA IA</span> <span class="tag">termo: ${esc(n.name)}</span>` : `<span class="badge">SEM NOME DA IA</span>`}
        <span class="tag">${esc(n.market_name)}</span>${n.category_name ? ` <span class="tag">${esc(n.category_name)}</span>` : ""}</div>
      <small>${n.videos} vídeos de ${n.channels.length} canais · ${fmtNum(n.views)} views${n.ratio_avg != null ? ` · média ${x(n.ratio_avg)} a mediana do canal` : ""} · ${fmtDateTime(n.updated_at)}</small>
      ${n.terms.length > 1 ? `<div><small>Termos: ${n.terms.map(esc).join(" · ")}</small></div>` : ""}
      <div><small>Canais: ${n.channels.map((c) => `<a href="#/radar/${c.id}">${esc(c.title)}</a>`).join(" · ")}</small></div>
      <ul class="list" style="margin:6px 0">${n.examples.map((e) => `<li style="padding:4px 8px"><div class="grow">
        <a href="https://www.youtube.com/watch?v=${esc(e.youtube_id)}" target="_blank" rel="noopener noreferrer">${esc(e.title)}</a>
        <small>${fmtNum(e.views)} views${e.ratio != null ? ` · ${x(e.ratio)}` : ""}</small></div></li>`).join("")}</ul>
      ${n.patterns.length ? `<div class="dim"><small>Padrões de título (IA):</small> ${n.patterns.map((p) => `<span class="tag">${esc(p)}</span>`).join(" ")}</div>` : ""}
      ${n.topics.length ? `<div class="row" style="gap:4px;flex-wrap:wrap;margin-top:6px"><small class="dim">Temas sugeridos (IA):</small>
        ${n.topics.map((t, i) => `<button class="btn sm" data-topic="${n.id}:${i}" title="Guardar no banco de ideias">💡 ${esc(t)}</button>`).join("")}</div>` : ""}
    </div>
    <div class="row" style="gap:4px">
      <button class="btn sm" data-topic="${n.id}:-1" title="Ideia com outro tema">💡</button>
      <button class="btn sm ghost" data-hide="${n.id}">${n.hidden ? "Mostrar" : "Esconder"}</button></div></li>`;

  const paint = () => {
    el.innerHTML = `
      <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › <a href="#/ideas/outliers">IDEIAS & RADAR</a> › SUBNICHOS</div>
      <div class="page-head"><h1>🧩 SUBNICHOS</h1>
        <div class="row" style="gap:4px"><a class="btn ghost" href="#/radar">Canais analisados</a><a class="btn ghost" href="#/ideas/outliers">Pesquisas e outliers</a></div></div>
      <p class="dim">No fim de cada pesquisa, o Radar junta os vídeos de canais diferentes que repetem o mesmo par de palavras no título
        (pelo menos 3 vídeos de 2 canais). Isso é só contagem. Depois a IA dá um nome legível, os padrões de título e 3 temas novos:
        tudo marcado como sugestão. Um tema vira ideia com os vídeos de exemplo como referência.</p>
      ${data.pending_ai ? `<section class="panel" style="margin-bottom:12px">
        <div class="row between" style="gap:8px"><b>🤖 ${data.pending_ai} subnicho${data.pending_ai === 1 ? "" : "s"} esperando nome da IA</b>
          <div class="row" style="gap:4px"><button class="btn sm primary" data-ai-run>Nomear com IA</button>
            <button class="btn sm" data-ai-copy title="Cole num chat do claude.ai">📋 Copiar prompt</button>
            <button class="btn sm" data-ai-paste>Colar resposta</button></div></div>
        <small class="dim">${AI_HELP}</small></section>` : ""}
      <div class="row" style="gap:8px;margin-bottom:8px">
        <select data-market aria-label="Mercado" style="max-width:260px"><option value="">Todos os mercados</option>
          ${data.markets.map((m) => `<option value="${esc(m)}" ${f.market === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select>
        <nav class="pf-filter"><button class="btn sm ${f.hidden ? "" : "active"}" data-show="0">Visíveis</button>
          <button class="btn sm ${f.hidden ? "active" : ""}" data-show="1">Escondidos (${data.hidden_count})</button></nav>
      </div>
      <section class="panel">${data.items.length ? `<ul class="list">${data.items.map(nicheHtml).join("")}</ul>`
        : `<p class="empty">${f.hidden ? "Nenhum subnicho escondido." : "Nenhum subnicho ainda. Eles aparecem no fim das pesquisas Rápida, Profunda e Personalizada."}</p>`}</section>`;
  };
  const load = async () => { data = await api.get("/radar/niches", { market: f.market, hidden: f.hidden }); paint(); };
  await load();

  el.addEventListener("change", (e) => {
    if (!e.target.matches("[data-market]")) return;
    f.market = e.target.value;
    sessionStorage.setItem("studio.niches.market", f.market);
    load().catch(toastErr);
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      const show = t.closest("[data-show]");
      if (show) { f.hidden = show.dataset.show === "1"; return await load(); }
      if (t.closest("[data-ai-run]")) {
        const r = await api.post("/radar/niches/ai-run").catch((err) => {
          throw new Error(/credencial/i.test(err.message) ? AI_HELP : err.message);
        });
        toast(`${r.named} subnicho(s) nomeados pela IA`, "xp"); return await load();
      }
      if (t.closest("[data-ai-copy]")) return copyText((await api.post("/radar/niches/ai-prompt")).text);
      if (t.closest("[data-ai-paste]")) {
        const ok = await formModal({ title: "Colar a resposta da IA", submitLabel: "Gravar nomes",
          fields: [{ name: "resposta", label: "Resposta do claude.ai (o bloco ```json)", type: "textarea", required: true }],
          onSubmit: (v) => api.post("/radar/niches/ai-answer", { resposta: v.resposta }) });
        if (ok) { toast(`${ok.named} subnicho(s) nomeados${ok.ignored.length ? ` · ${ok.ignored.length} ignorado(s)` : ""}`, "xp"); await load(); }
        return;
      }
      const hide = t.closest("[data-hide]");
      if (hide) {
        const n = data.items.find((i) => i.id === Number(hide.dataset.hide));
        await api.patch(`/radar/niches/${n.id}`, { hidden: !n.hidden });
        toast(n.hidden ? "Subnicho de volta à lista" : "Subnicho escondido"); return await load();
      }
      const tp = t.closest("[data-topic]");
      if (tp) {
        const [id, i] = tp.dataset.topic.split(":").map(Number);
        const n = data.items.find((x) => x.id === id);
        const ok = await formModal({ title: "💡 Guardar no banco de ideias", submitLabel: "Guardar",
          fields: [{ name: "topic", label: "Tema da ideia", value: i >= 0 ? n.topics[i] : "", required: true, full: true },
            { name: "channel_id", label: "Canal / time", type: "select", numeric: true, value: "", options: chOpts }],
          onSubmit: (v) => api.post(`/radar/niches/${id}/idea`, { topic: v.topic, channel_id: v.channel_id || null }) });
        if (ok) toast("Guardado no banco de ideias (com os vídeos de exemplo)", "xp");
      }
    } catch (err) { toastErr(err); }
  });
}
