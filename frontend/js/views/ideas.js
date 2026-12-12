// Ideias: banco de ideias, outliers (vídeos de referência) e insights dos diretores.
// A Sala de Pesquisa usa os outliers e os insights; a Embalagem usa os insights.
import { api } from "../api.js";
import { confirmBox, esc, fmtDate, fmtNum, formModal, modal, toast, toastErr } from "../ui.js";
import { newSearchModal, nichesLine, quotaHtml, searchesHtml } from "./radar.js";
import { FORMAT_OPTIONS, copyText } from "./stage_ai.js";

const TABS = { ideas: "💡 Ideias", outliers: "📡 Radar · Outliers", insights: "🧠 Insights" };
const STATUS = { nova: ["NOVA", "info"], boa: ["BOA", "count"], virou_item: ["VIROU ITEM", "collab"], descartada: ["DESCARTADA", ""] };
const CATEGORIES = [["thumb", "Thumb"], ["titulo", "Título"], ["gancho", "Gancho"], ["roteiro", "Roteiro"], ["formato", "Formato"], ["geral", "Geral"]];
const FORMAT_LABEL = { longo: "LONGO", short: "SHORT", "longo+short": "LONGO + SHORT" };
const x = (m) => (m == null ? "—" : `${String(Number(m).toFixed(1)).replace(".", ",")}×`);

export async function render(el, params, ctx) {
  let tab = TABS[params[0]] ? params[0] : "ideas";
  const [channels, facets] = await Promise.all([api.get("/channels"), api.get("/channels/facets")]);
  const chName = Object.fromEntries(channels.map((c) => [c.id, c.name]));
  const canEdit = (r) => !r.channel_id || channels.find((c) => c.id === r.channel_id)?.can_edit !== false;
  let channelFilter = sessionStorage.getItem("studio.ideas.channel") || "";
  let statusFilter = sessionStorage.getItem("studio.ideas.status") || "abertas";
  let kindFilter = "";
  let rows = [];
  let radar = null; // {meta, searches, quota} na aba Radar · Outliers
  let poll = null;

  const channelOpts = (empty) => [["", empty], ...channels.filter((c) => c.can_edit !== false).map((c) => [c.id, c.name])];
  const scopeTag = (r) => (r.channel_id ? `<span class="tag">${esc(chName[r.channel_id] || r.channel_name || "canal")}</span>`
    : r.niche ? `<span class="tag">nicho: ${esc(r.niche)}</span>` : `<span class="tag">todos os canais</span>`);

  const ideaForm = (i = {}) => [
    { name: "title", label: "Ideia (título provisório)", value: i.title, required: true, full: true },
    { name: "channel_id", label: "Canal / time", type: "select", numeric: true, value: i.channel_id ?? (channelFilter || ""), options: channelOpts("— geral —") },
    { name: "format", label: "Formato", type: "select", value: i.format || "", options: FORMAT_OPTIONS },
    { name: "notes", label: "Notas (ângulo, gancho, por que pode funcionar)", type: "textarea", value: i.notes, emptyAs: "" },
    { name: "refs", label: "Links de referência (um por linha)", type: "textarea", value: (i.refs || []).join("\n"), emptyAs: "" },
  ];
  const ideaBody = (d) => ({ ...d, refs: (d.refs || "").split(/\s+/).filter(Boolean) });
  const outlierForm = (o = {}) => [
    ...(o.id ? [] : [{ name: "url", label: "Link do vídeo de referência", required: true, full: true, placeholder: "https://www.youtube.com/watch?v=..." }]),
    { name: "channel_id", label: "Só para o canal", type: "select", numeric: true, value: o.channel_id ?? "", options: channelOpts("— todos do nicho —") },
    { name: "niche", label: "Nicho", value: o.niche, list: facets.niches || [], emptyAs: "" },
    { name: "notes", label: "Notas: thumb, gatilho, padrão do título", type: "textarea", value: o.notes, emptyAs: "" },
    { name: "title", label: "Título (sem a chave do YouTube)", value: o.title, emptyAs: "", full: true },
    { name: "ref_channel", label: "Canal de referência (sem a chave)", value: o.ref_channel, emptyAs: "" },
    { name: "kind", label: "Formato", type: "select", value: o.kind || "longo", options: [["longo", "Longo"], ["short", "Short"]] },
    { name: "views", label: "Views (sem a chave)", type: "number", min: 0, value: o.views ?? "" },
    { name: "multiplier", label: "Multiplicador (×)", type: "number", min: 0, step: "0.1", value: o.multiplier ?? "" },
    ...(o.id ? [] : [{ name: "median", label: "Ou: mediana de views do canal (o Studio calcula o ×)", type: "number", min: 1, value: "" }]),
  ];
  const insightForm = (i = {}) => [
    { name: "text", label: "Aprendizado", type: "textarea", value: i.text, required: true },
    { name: "category", label: "Categoria", type: "select", value: i.category || "geral", options: CATEGORIES },
    { name: "channel_id", label: "Canal / time", type: "select", numeric: true, value: i.channel_id ?? "", options: channelOpts("— todos do nicho —") },
    { name: "niche", label: "Nicho", value: i.niche, list: facets.niches || [], emptyAs: "" },
    { name: "source", label: "Fonte (vídeo, resultado, conversa...)", value: i.source, emptyAs: "", full: true },
    { name: "use_in_agents", label: "Usar nos agentes (Pesquisa e Embalagem)", type: "checkbox", value: i.use_in_agents ?? true },
  ];

  const ideaHtml = (i) => {
    const [l, c] = STATUS[i.status] || [i.status, ""];
    const ed = canEdit(i);
    return `<li><div class="grow">
      <div class="row" style="gap:6px"><b>${esc(i.title)}</b> <span class="badge ${c}">${l}</span>
        ${i.format ? `<span class="badge">${FORMAT_LABEL[i.format]}</span>` : ""} ${i.origin === "pesquisa" ? `<span class="badge info">DA PESQUISA</span>` : ""} ${scopeTag(i)}</div>
      ${i.notes ? `<div class="talk-text dim">${esc(i.notes)}</div>` : ""}
      ${i.refs.length ? `<div>${i.refs.map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60))}</a>`).join(" · ")}</div>` : ""}
      <small>${i.author ? `${esc(i.author)} · ` : ""}${fmtDate(String(i.created_at).slice(0, 10))}</small></div>
      <div class="row" style="gap:4px">
        ${i.status === "virou_item" ? `<a class="btn sm" href="#/production/${i.channel_id}">Ver no quadro</a>` : ed ? `
          <button class="btn sm primary" data-to-item="${i.id}" title="Criar o item de produção">▶ Virar item</button>
          <button class="btn sm ${i.status === "boa" ? "gold" : ""}" data-good="${i.id}" title="Marcar como boa">★</button>
          <button class="btn sm" data-discard="${i.id}">${i.status === "descartada" ? "Reabrir" : "Descartar"}</button>` : ""}
        ${ed ? `<button class="btn sm ghost" data-edit="${i.id}" aria-label="Editar">✎</button>` : ""}
      </div></li>`;
  };
  const outlierHtml = (o) => `<li><div class="grow">
      <div class="row" style="gap:6px"><span class="badge count" title="Views ÷ mediana do canal de referência">${x(o.multiplier)}</span>
        <a href="${esc(o.url)}" target="_blank" rel="noopener noreferrer"><b>${esc(o.title || o.url)}</b></a>
        <span class="badge">${o.kind === "short" ? "SHORT" : "LONGO"}</span> ${o.origin === "radar" ? `<span class="badge info">📡 RADAR</span>` : ""} ${scopeTag(o)}</div>
      <small>${esc(o.ref_channel || "canal ?")} · ${fmtNum(o.views)} views${o.base ? ` · mediana ${fmtNum(o.base)}` : ""}${o.year ? ` · ${o.year}` : ""}${o.origin === "youtube" ? " · lido do YouTube" : ""}</small>
      ${o.notes ? `<div class="talk-text dim">${esc(o.notes)}</div>` : ""}</div>
      <div class="row" style="gap:4px">
        <button class="btn sm" data-to-idea="${o.id}" title="Guardar numa ideia">💡</button>
        ${canEdit(o) ? `${o.youtube_id ? `<button class="btn sm" data-refresh="${o.id}" title="Reler no YouTube">↻</button>` : ""}
          <button class="btn sm ghost" data-edit="${o.id}" aria-label="Editar">✎</button>` : ""}
      </div></li>`;
  const insightHtml = (i) => `<li><div class="grow">
      <div class="row" style="gap:6px"><span class="badge info">${esc((CATEGORIES.find(([k]) => k === i.category) || [, i.category])[1].toUpperCase())}</span>
        ${scopeTag(i)} ${i.use_in_agents ? `<span class="badge collab" title="Vai para as salas de Pesquisa e Embalagem">🤖 AGENTES</span>` : `<span class="badge">SÓ ANOTAÇÃO</span>`}</div>
      <div class="talk-text">${esc(i.text)}</div>
      <small>${i.source ? `${esc(i.source)} · ` : ""}${i.author ? `${esc(i.author)} · ` : ""}${fmtDate(String(i.created_at).slice(0, 10))}</small></div>
      ${canEdit(i) ? `<button class="btn sm ghost" data-edit="${i.id}" aria-label="Editar">✎</button>` : ""}</li>`;

  const load = async () => {
    const q = channelFilter ? { channel_id: channelFilter } : {};
    rows = tab === "ideas" ? await api.get("/ideas", { ...q, status: statusFilter === "todas" ? "" : statusFilter })
      : tab === "outliers" ? await api.get("/outliers", { ...q, kind: kindFilter })
      : await api.get("/insights", q);
    if (tab === "outliers") {
      const [meta, sr, ni] = await Promise.all([radar?.meta ? radar.meta : api.get("/radar/meta"), api.get("/radar/searches"),
        api.get("/radar/niches")]);
      radar = { meta, searches: sr.items, quota: sr.quota, niches: { total: ni.items.length, pending_ai: ni.pending_ai } };
      // Pesquisa em andamento: a lista se atualiza sozinha (e os outliers novos aparecem).
      clearTimeout(poll);
      if (sr.items.some((x) => ["fila", "rodando"].includes(x.status))) {
        poll = setTimeout(() => { if (document.body.contains(el) && tab === "outliers") load().catch(() => {}); }, 4000);
      }
    }
    paint();
  };
  const radarHtml = () => `<section class="panel" style="margin-bottom:16px">
      <div class="panel-title"><h2>📡 RADAR DE NICHOS</h2><div class="row" style="gap:4px">
        <a class="btn sm" href="#/radar">Canais analisados ›</a>
        <button class="btn sm primary" data-radar-new ${radar.meta.has_key ? "" : "disabled"}>+ Nova pesquisa</button></div></div>
      ${radar.meta.has_key ? "" : `<p class="dim">Falta a chave do YouTube (YOUTUBE_API_KEY no .env) para pesquisar.</p>`}
      <p class="dim" style="margin-top:0">Cada pesquisa acha canais no YouTube, dá notas de 0 a 100 e já separa como outlier todo vídeo
        que passou do corte escolhido (ex.: 5× a mediana do próprio canal). Os outliers caem na lista abaixo e vão para a Sala de Pesquisa.</p>
      ${quotaHtml(radar.quota)}
      ${searchesHtml(radar.searches.slice(0, 5))}
      ${nichesLine(radar.niches)}
    </section>`;
  const sub = (key, opts, cur) => `<nav class="pf-filter">${opts.map(([v, l]) => `<button class="btn sm ${cur === v ? "active" : ""}" data-${key}="${v}">${l}</button>`).join("")}</nav>`;
  const paint = () => {
    const html = { ideas: ideaHtml, outliers: outlierHtml, insights: insightHtml }[tab];
    el.innerHTML = `
      <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › IDEIAS & RADAR</div>
      <div class="page-head"><h1><i class="ico" data-ico="lupa" style="width:28px;height:28px"></i> IDEIAS & RADAR</h1>
        <div class="row"><button class="btn primary" data-new>${{ ideas: "+ Nova ideia", outliers: "+ Outlier", insights: "+ Insight" }[tab]}</button></div></div>
      <nav class="channel-tabs" aria-label="Seções">${Object.entries(TABS).map(([k, l]) => `<a class="btn sm ${k === tab ? "active" : ""}" href="#/ideas/${k}">${l}</a>`).join("")}</nav>
      <p class="dim">${{
        ideas: "Guarde ideias para depois. As que a Sala de Pesquisa sugere e vocês não escolhem também caem aqui. \"Virar item\" cria o card no quadro do canal.",
        outliers: "Outliers são vídeos que fizeram muito mais views que a mediana do próprio canal. Eles chegam pelo Radar ou à mão (\"+ Outlier\", basta o link). A Sala de Pesquisa recebe os do canal, os do mesmo nicho e os gerais.",
        insights: "Aprendizados de vocês (o que funciona em thumb, título, gancho...). Os marcados com 🤖 vão para as salas de Pesquisa e Embalagem, e valem mais que as suposições do agente.",
      }[tab]}</p>
      ${tab === "outliers" && radar ? radarHtml() : ""}
      <div class="row" style="gap:8px;margin-bottom:8px">
        <select data-channel aria-label="Canal" style="max-width:260px"><option value="">Todos os canais</option>
          ${channels.map((c) => `<option value="${c.id}" ${String(c.id) === String(channelFilter) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
        ${tab === "ideas" ? sub("status", [["abertas", "Abertas"], ["virou_item", "Viraram item"], ["descartada", "Descartadas"], ["todas", "Todas"]], statusFilter) : ""}
        ${tab === "outliers" ? sub("kind", [["", "Longo e Short"], ["longo", "Só longo"], ["short", "Só Short"]], kindFilter) : ""}
      </div>
      <section class="panel">${rows.length ? `<ul class="list">${rows.map(html).join("")}</ul>` : `<p class="empty">Nada aqui ainda.</p>`}</section>`;
  };
  await load();

  const find = (id) => rows.find((r) => r.id === Number(id));
  el.addEventListener("change", (e) => {
    if (!e.target.matches("[data-channel]")) return;
    channelFilter = e.target.value;
    sessionStorage.setItem("studio.ideas.channel", channelFilter);
    load().catch(toastErr);
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    const d = (k) => t.closest(`[data-${k}]`)?.dataset[k.replace(/-(\w)/g, (_, c) => c.toUpperCase())];
    try {
      if (t.closest("[data-radar-new]")) {
        const created = await newSearchModal(radar.meta, channels);
        if (created) { toast(`📡 Pesquisa #${created.id} começou`, "xp"); await load(); }
      } else if (d("ai-copy")) {
        const r = await api.post(`/radar/searches/${d("ai-copy")}/ai-prompt`);
        await copyText(r.text);
      } else if (d("ai-paste")) {
        const id = d("ai-paste");
        const ok = await formModal({ title: "Colar a resposta da IA", submitLabel: "Criar outliers",
          fields: [{ name: "resposta", label: "Resposta do claude.ai (o bloco ```json)", type: "textarea", required: true }],
          onSubmit: (v) => api.post(`/radar/searches/${id}/ai-answer`, { resposta: v.resposta }) });
        if (ok) { toast(`${ok.outliers_added} outliers no tema`, "xp"); await load(); }
      } else if (d("ai-skip")) {
        if (await confirmBox("Pular a checagem de tema? Todos os candidatos viram outlier.", "Pular", "gold")) {
          await api.post(`/radar/searches/${d("ai-skip")}/ai-answer`, { skip: true }); await load();
        }
      } else if (d("resume")) { await api.post(`/radar/searches/${d("resume")}/resume`); await load(); }
      else if (d("cancel")) {
        if (await confirmBox("Cancelar esta pesquisa? O que já foi lido fica salvo.", "Cancelar pesquisa")) { await api.post(`/radar/searches/${d("cancel")}/cancel`); await load(); }
      } else if (d("status") !== undefined) { statusFilter = d("status"); sessionStorage.setItem("studio.ideas.status", statusFilter); await load(); }
      else if (d("kind") !== undefined) { kindFilter = d("kind"); await load(); }
      else if (t.closest("[data-new]")) {
        const ok = tab === "ideas" ? await formModal({ title: "Nova ideia", fields: ideaForm(), submitLabel: "Guardar", onSubmit: (v) => api.post("/ideas", ideaBody(v)) })
          : tab === "outliers" ? await formModal({ title: "Novo outlier", fields: outlierForm(), submitLabel: "Cadastrar",
            onSubmit: (v) => api.post("/outliers", Object.fromEntries(Object.entries(v).filter(([, y]) => y !== null && y !== ""))) })
          : await formModal({ title: "Novo insight", fields: insightForm(), submitLabel: "Guardar", onSubmit: (v) => api.post("/insights", v) });
        if (ok) { toast(tab === "outliers" && ok.origin === "youtube" ? `Lido do YouTube: ${x(ok.multiplier)} a mediana do canal` : "Salvo!", "xp"); await load(); }
      } else if (d("edit")) {
        const r = find(d("edit"));
        const path = { ideas: "ideas", outliers: "outliers", insights: "insights" }[tab];
        const fields = tab === "ideas" ? ideaForm(r) : tab === "outliers" ? outlierForm(r) : insightForm(r);
        const ok = await formModal({ title: "Editar", fields,
          extraActions: [{ label: "Excluir", cls: "danger", onClick: async () => {
            if (!(await confirmBox("Excluir este registro?", "Excluir"))) return false;
            await api.del(`/${path}/${r.id}`); return true; } }],
          onSubmit: (v) => api.patch(`/${path}/${r.id}`, tab === "ideas" ? ideaBody(v) : v) });
        if (ok) await load();
      } else if (d("to-item")) {
        const i = find(d("to-item"));
        let channelId = i.channel_id;
        if (!channelId) {
          channelId = await modal({ title: "Em qual canal?", body: `<p class="dim" style="margin-top:0">A ideia é geral. Escolha o canal do item.</p>`,
            actions: [...channels.filter((c) => c.can_edit !== false).map((c) => ({ label: c.name, value: c.id })), { label: "Cancelar", cls: "ghost", value: false }] });
          if (!channelId) return;
        }
        const out = await api.post(`/ideas/${i.id}/to-item`, { channel_id: channelId });
        toast(`Item criado no quadro de ${esc(chName[channelId] || "")}`, "xp");
        if (await confirmBox("Abrir o quadro do canal agora?", "Abrir", "primary")) ctx.go(`#/production/${out.item.channel_id}`); else await load();
      } else if (d("good")) {
        const i = find(d("good"));
        await api.patch(`/ideas/${i.id}`, { status: i.status === "boa" ? "nova" : "boa" }); await load();
      } else if (d("discard")) {
        const i = find(d("discard"));
        await api.patch(`/ideas/${i.id}`, { status: i.status === "descartada" ? "nova" : "descartada" }); await load();
      } else if (d("refresh")) {
        const o = await api.post(`/outliers/${d("refresh")}/refresh`);
        toast(`Relido: ${fmtNum(o.views)} views · ${x(o.multiplier)}`); await load();
      } else if (d("to-idea")) {
        const o = find(d("to-idea"));
        const open = await api.get("/ideas", { status: "abertas" });
        const target = await modal({ title: "Guardar numa ideia", body: `<p class="dim" style="margin-top:0">O link do outlier entra nas referências da ideia.</p>`,
          actions: [{ label: "+ Nova ideia com este outlier", cls: "primary", value: "new" },
            ...open.filter(canEdit).slice(0, 12).map((i) => ({ label: i.title.slice(0, 60), value: i.id })), { label: "Cancelar", cls: "ghost", value: false }] });
        if (!target) return;
        if (target === "new") {
          await formModal({ title: "Nova ideia", fields: ideaForm({ refs: [o.url], channel_id: o.channel_id, format: o.kind,
            notes: `Padrão do outlier "${o.title}" (${x(o.multiplier)}): ${o.notes}` }), submitLabel: "Guardar",
          onSubmit: (v) => api.post("/ideas", ideaBody(v)) });
        } else {
          await api.post(`/ideas/${target}/refs`, { url: o.url });
        }
        toast("Guardado no banco de ideias", "xp");
      }
    } catch (err) { toastErr(err); }
  });
}
