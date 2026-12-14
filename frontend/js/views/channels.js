// Canais = times/departamentos multiplataforma. Cada time opera em várias plataformas
// e tem tudo (produção, tarefas, KPIs, avisos, agentes) num único bloco, separado por plataforma.
import { api } from "../api.js";
import {
  LABELS, alertDot, confirmBox, esc, fmtDate, fmtMetric, fmtMoney, formModal, pfChip, pfColor,
  prioBadge, statusBadge, tagList, toast, toastErr,
} from "../ui.js";
import { briefingModal } from "./stage_ai.js";
import { advanceItem, alertsList, bindTasks, collabModal, directorChips, directorOptions, itemAlertsHtml, lockBadge, newTask, taskRow } from "./shared.js";

const PLATFORM_OPTS = Object.entries(LABELS.platform);

function channelForm(ctx, c = {}, facets = {}, pipelines = []) {
  const f = [
    { name: "name", label: "Nome do canal / time", value: c.name, required: true, full: true },
    { name: "niche", label: "Nicho", value: c.niche, list: facets.niches || [], emptyAs: "" },
    { name: "status", label: "Status", type: "select", value: c.status || "active", options: Object.entries(LABELS.status) },
    { name: "priority", label: "Prioridade", type: "select", value: c.priority || "medium", options: Object.entries(LABELS.priority) },
    ...(c.id && c.can_manage === false ? [] : [{ name: "director_id", label: "Diretor responsável", type: "select", numeric: true,
      value: c.director_id ?? ctx.me?.id ?? "", options: directorOptions(ctx) }]),
    { name: "tags", label: "Tags (separadas por vírgula)", value: (c.tags || []).join(", "), emptyAs: "" },
    { name: "notes", label: "Observações", type: "textarea", value: c.notes, emptyAs: "" },
  ];
  if (!c.id && pipelines.length > 1) {
    f.splice(5, 0, { name: "pipeline_id", label: "Pipeline", type: "select", numeric: true, value: "",
      options: [["", "Padrão"], ...pipelines.filter((p) => !p.is_default).map((p) => [p.id, p.name])] });
  }
  return f;
}

const platformForm = (p = {}) => [
  { name: "platform", label: "Plataforma", type: "select", value: p.platform || "youtube", options: PLATFORM_OPTS },
  { name: "handle", label: "Perfil / @", value: p.handle, emptyAs: "", placeholder: "@meucanal" },
  { name: "url", label: "Link", value: p.url, emptyAs: "", placeholder: "https://..." },
  { name: "status", label: "Status", type: "select", value: p.status || "active", options: Object.entries(LABELS.status) },
  { name: "posts_per_week", label: "Meta: publicações por semana", type: "number", min: 1, max: 50, value: p.posts_per_week ?? "",
    placeholder: "vazio = sem meta", ...(p.id ? { emptyAs: 0 } : {}) },
  { name: "notes", label: "Notas da plataforma", type: "textarea", value: p.notes, emptyAs: "" },
];

/** Modal de criação de time: dados + seleção múltipla de plataformas. */
async function createTeam(ctx, facets, pipelines) {
  const fields = channelForm(ctx, {}, facets, pipelines);
  const pfBoxes = PLATFORM_OPTS.map(([k, l]) => ({ name: `pf_${k}`, label: l, type: "checkbox", value: k === "youtube" }));
  const others = ctx.directors.filter((x) => x.id !== ctx.me?.id);
  const collabBoxes = others.map((x) => ({ name: `co_${x.id}`, label: `🤝 Collab com ${x.name}`, type: "checkbox", value: false }));
  return formModal({
    title: "Novo canal / time", fields: [...fields, ...pfBoxes, ...collabBoxes], submitLabel: "Criar",
    onSubmit: (d) => {
      const platforms = PLATFORM_OPTS.filter(([k]) => d[`pf_${k}`]).map(([k]) => ({ platform: k }));
      if (!platforms.length) throw new Error("Marque ao menos uma plataforma");
      const collaborators = others.filter((x) => d[`co_${x.id}`]).map((x) => x.id);
      const body = Object.fromEntries(Object.entries(d).filter(([k]) => !k.startsWith("pf_") && !k.startsWith("co_")));
      if (collaborators.length && body.director_id && body.director_id !== ctx.me?.id)
        throw new Error("Collab só pode ser escolhida pelo responsável. Crie como responsável ou convide depois.");
      return api.post("/channels", { ...body, platforms, collaborators: collaborators.filter((id) => id !== body.director_id) });
    },
  });
}

export async function render(el, params, ctx) {
  if (params[0]) return renderDept(el, Number(params[0]), ctx);
  const facets = await api.get("/channels/facets");
  const filters = JSON.parse(sessionStorage.getItem("studio.chFilters") || "{}");
  const sel = (name, all, opts) => `<div class="field"><label>${all[0]}</label><select name="${name}"><option value="">${all[1]}</option>
    ${opts.map(([v, l]) => `<option value="${esc(v)}" ${String(filters[name] ?? "") === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>`;

  el.innerHTML = `
    <div class="page-head"><h1>CANAIS · TIMES</h1><button class="btn primary" data-new>+ Novo canal / time</button></div>
    <p class="dim">Cada canal é um <b>departamento completo</b> operando em várias plataformas. Abra um time para ver tudo num só bloco.</p>
    <section class="panel" style="margin-bottom:16px">
      <form class="filters" id="filters" data-nosubmit>
        <div class="field"><label>Busca</label><input name="q" value="${esc(filters.q || "")}" placeholder="nome ou nicho"></div>
        ${sel("platform", ["Plataforma", "Todas"], facets.platforms.map((p) => [p, LABELS.platform[p] || p]))}
        ${sel("niche", ["Nicho", "Todos"], facets.niches.map((n) => [n, n]))}
        ${sel("status", ["Status", "Todos"], Object.entries(LABELS.status))}
        ${sel("director_id", ["Responsável", "Todos"], ctx.directors.map((d) => [d.id, d.name]))}
        ${sel("priority", ["Prioridade", "Todas"], Object.entries(LABELS.priority))}
        ${sel("tag", ["Tag", "Todas"], facets.tags.map((t) => [t, t]))}
      </form>
    </section>
    <div id="list" class="grid cols-2"></div>`;

  const list = el.querySelector("#list");
  const load = async () => {
    const f = Object.fromEntries(new FormData(el.querySelector("#filters")));
    sessionStorage.setItem("studio.chFilters", JSON.stringify(f));
    const rows = await api.get("/channels", f);
    list.innerHTML = rows.length ? rows.map((c) => `
      <article class="panel channel-card">
        <div class="row between"><h2 style="margin:0">${alertDot(c.worst_alert)} <a href="#/channels/${c.id}">${esc(c.name)}</a></h2>
          ${statusBadge(c.status)}</div>
        <div class="meta">${prioBadge(c.priority)} ${c.niche ? `<span class="tag">${esc(c.niche)}</span>` : ""} ${tagList(c.tags)}</div>
        <div class="meta">${c.platforms.map((p) => pfChip(p, p.active_items)).join(" ") || '<small class="dim">sem plataformas</small>'}</div>
        ${c.collaborators?.length ? `<div class="meta collab-row"><span class="badge collab">🤝 COLLAB</span>${directorChips(ctx, c.collaborators)}</div>` : ""}
        <small>${c.can_edit === false ? lockBadge() + " " : c.is_collab ? `<span class="badge collab">você é collab</span> ` : ""}Resp.: ${c.director_id ? esc(ctx.directorName(c.director_id)) : "—"} · Pipeline: ${esc(c.effective_pipeline_name)}${c.uses_custom_pipeline ? " ★" : ""}</small>
        <small>${c.active_items} em produção · ${c.done_items} concluídos · ${c.alerts} aviso(s)</small>
        <div class="row"><a class="btn sm primary" href="#/channels/${c.id}">Abrir time</a><a class="btn sm" href="#/production/${c.id}">Quadro</a></div>
      </article>`).join("") : `<div class="panel"><p class="empty">Nenhum canal encontrado com esses filtros.</p></div>`;
  };
  el.querySelector("#filters").addEventListener("input", () => load().catch(toastErr));
  await load();

  el.addEventListener("click", async (e) => {
    if (!e.target.closest("[data-new]")) return;
    try {
      const created = await createTeam(ctx, facets, await api.get("/pipelines"));
      if (created) ctx.go(`#/channels/${created.id}`);
    } catch (err) { toastErr(err); }
  });
}

// ------------------------------------------------------------------ departamento
function kpisHtml(snap, metrics, cur) {
  if (!snap) return `<small class="dim">Sem Foto do Dia. <a href="#/data">Registrar</a></small>`;
  const byKey = Object.fromEntries(metrics.map((m) => [m.key, m]));
  return `<div class="pf-kpis">${Object.entries(snap.values).slice(0, 6).map(([k, v]) => {
    const d = snap.deltas[k];
    return `<div>${esc(byKey[k]?.label || k)}<b>${fmtMetric(v, byKey[k], cur)}</b>${d ? `<small class="${d > 0 ? "up" : "down"}">${d > 0 ? "▲" : "▼"}${Math.abs(d)}</small>` : ""}</div>`;
  }).join("")}</div><small class="dim">Foto de ${fmtDate(snap.date)}</small>`;
}

function blockHtml(b, ctx, metrics, cur, platforms, canEdit) {
  const p = b.platform;
  const color = p ? pfColor(p.platform) : "#55607f";
  const head = p
    ? `${pfChip(p)} ${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener" class="dim" style="font-size:16px">abrir ↗</a>` : ""}
       ${p.status !== "active" ? statusBadge(p.status) : ""}`
    : `${pfChip(null)} <small class="dim">itens e tarefas para todas as plataformas</small>`;
  return `<section class="pf-block" style="--pf:${color}">
    <h3><span class="row" style="gap:6px">${head}</span>
      <span class="row" style="gap:4px">${canEdit ? `
        <button class="btn sm" data-new-item="${p?.id ?? ""}" title="Novo item de produção">+ Item</button>
        <button class="btn sm" data-new-task="${p?.id ?? ""}" title="Nova tarefa">+ Tarefa</button>
        ${p ? `<button class="btn sm ghost" data-edit-pf="${p.id}" aria-label="Editar plataforma">✎</button>` : ""}` : ""}
      </span></h3>
    <div class="row" style="gap:14px;font-size:18px">
      <span><b class="pixel" style="color:var(--green)">${b.items.length}</b> em produção</span>
      <span><b class="pixel" style="color:var(--blue)">${b.tasks_open.length}</b> tarefas</span>
      <span><b class="pixel" style="color:var(--gold)">${b.done_count}</b> publicados</span>
      ${b.alerts.length ? `<span class="down">⚠ ${b.alerts.length} aviso(s)</span>` : ""}
    </div>
    <div class="sub">Produção</div>
    ${b.items.length ? `<ul class="list">${b.items.map((i) => `<li>
      ${i.can_edit === false ? `<span class="lock-ico" title="Somente leitura">🔒</span>` : `<button class="btn sm primary" data-adv="${i.id}" ${i.blocked ? "disabled" : ""} title="Concluir etapa">▶</button>`}
      <div class="grow"><div class="title">${i.blocked ? "⛔ " : ""}${esc(i.title)}</div>
        <small>${esc(i.stage_name)}${i.due_date ? " · " + fmtDate(i.due_date) : ""}</small>${itemAlertsHtml(i.alerts)}</div>
      ${prioBadge(i.priority)}</li>`).join("")}</ul>` : `<small class="dim">Nada em produção.</small>`}
    <div class="sub">Tarefas</div>
    ${b.tasks_open.length ? `<ul class="list">${b.tasks_open.map((t) => taskRow(t, ctx, { showModule: true })).join("")}</ul>`
      : `<small class="dim">Sem tarefas abertas.</small>`}
    ${b.tasks_done.length ? `<details><summary class="dim" style="cursor:pointer;font-size:17px">Concluídas recentes (${b.tasks_done.length})</summary>
      <ul class="list">${b.tasks_done.map((t) => taskRow(t, ctx)).join("")}</ul></details>` : ""}
    <div class="sub">KPIs</div>
    ${kpisHtml(b.latest_snapshot, metrics, cur)}
    ${p?.notes ? `<div class="sub">Notas</div><small style="white-space:pre-wrap">${esc(p.notes)}</small>` : ""}
  </section>`;
}

async function renderDept(el, id, ctx) {
  const cur = ctx.settings?.currency || "BRL";
  const load = async () => {
    const [ov, pipelines, facets, metrics] = await Promise.all([
      api.get(`/channels/${id}/overview`), api.get("/pipelines"), api.get("/channels/facets"), api.get("/metrics"),
    ]);
    const c = ov.channel;
    const canEdit = c.can_edit !== false;
    const eff = pipelines.find((p) => p.id === c.effective_pipeline_id);
    const allTasks = [...ov.platforms, ov.general].flatMap((b) => [...b.tasks_open, ...b.tasks_done]);
    const allItems = [...ov.platforms, ov.general].flatMap((b) => b.items);
    el._s = { c, pipelines, facets, ov, allTasks, allItems };
    const blocks = [...ov.platforms, ...(ov.general.items.length || ov.general.tasks_open.length || ov.general.latest_snapshot || !ov.platforms.length ? [ov.general] : [])];
    el.innerHTML = `
      <div class="crumbs"><a href="#/channels">CANAIS</a> › ${esc(c.name).toUpperCase()}</div>
      <section class="panel hi">
        <div class="dept-head">
          <div>
            <h1 style="margin-bottom:8px">${alertDot(c.worst_alert)} ${esc(c.name)}</h1>
            <div class="row">${statusBadge(c.status)} ${prioBadge(c.priority)} ${c.niche ? `<span class="tag">nicho: ${esc(c.niche)}</span>` : ""} ${tagList(c.tags)}</div>
            <div class="row" style="margin-top:8px">${c.platforms.map((p) => pfChip(p, p.active_items)).join(" ")}
              ${canEdit ? `<button class="btn sm" data-add-pf>+ Plataforma</button>` : ""}</div>
            <div class="dept-stats">
              <div class="stat green"><small>Em produção</small><b>${c.active_items}</b></div>
              <div class="stat blue"><small>Tarefas abertas</small><b>${ov.tasks_open_total}</b></div>
              <div class="stat"><small>Publicados</small><b>${ov.done_total}</b></div>
              <div class="stat red"><small>Avisos</small><b>${ov.alerts.length}</b></div>
              <div class="stat green"><small>Receita mês</small><b style="font-size:11px">${fmtMoney(ov.finance_month.income, cur)}</b></div>
              <div class="stat red"><small>Custos mês</small><b style="font-size:11px">${fmtMoney(ov.finance_month.expense, cur)}</b></div>
            </div>
          </div>
          <div class="stack" style="min-width:200px">
            <small>Responsável: <b>${c.director_id ? esc(ctx.directorName(c.director_id)) : "—"}</b></small>
            <div class="collab-box">
              <div class="row" style="gap:6px"><span class="badge collab">🤝 COLLAB</span>
                ${c.collaborators.length ? directorChips(ctx, c.collaborators) : `<small class="dim">ninguém ainda</small>`}</div>
              <div class="row" style="gap:6px;margin-top:6px">
                ${c.can_manage ? `<button class="btn sm" data-collab>${c.collaborators.length ? "Gerenciar collab" : "+ Convidar para collab"}</button>` : ""}
                ${c.is_collab ? `<button class="btn sm ghost" data-leave-collab>Sair da collab</button>` : ""}
              </div>
            </div>
            ${canEdit ? "" : `<div>${lockBadge()} <small class="dim">Você vê tudo; só ${esc(ctx.directorName(c.director_id))}${c.collaborators.length ? " e os collabs" : ""} editam.</small></div>`}
            <small>Pipeline: <a href="#/pipelines/${eff.id}">${esc(eff.name)}</a> ${c.uses_custom_pipeline ? "(específico)" : "(padrão)"}</small>
            <div class="row"><a class="btn sm primary" href="#/production/${c.id}">Quadro</a>
              <a class="btn sm" href="#/results/${c.id}" title="Desempenho dos vídeos no YouTube">📈 Resultados</a>
              ${canEdit ? `<button class="btn sm" data-edit>Editar</button><button class="btn sm" data-briefing title="O que os agentes da esteira sabem do canal">🤖 Briefing da IA</button>` : ""}${c.can_manage ? `<button class="btn sm danger" data-del>Excluir</button>` : ""}</div>
          </div>
        </div>

        <div class="dept-grid">${blocks.map((b) => blockHtml(b, ctx, metrics, cur, c.platforms, canEdit)).join("")}</div>

        <div class="grid cols-2" style="margin-top:14px">
          <section class="pf-block"><h3>AVISOS DO TIME</h3>${alertsList(ov.alerts)}</section>
          <section class="pf-block">
            <h3>AGENTES & AUTOMAÇÕES <a class="btn sm" href="#/ai">TI & IA ›</a></h3>
            ${ov.agents.length ? `<ul class="list">${ov.agents.map((a) => `<li><i class="ico" data-ico="robot"></i>
              <div class="grow"><a href="#/ai/${a.id}">${esc(a.name)}</a><br><small>${esc(LABELS.agentKind[a.kind] || a.kind)}
              ${a.platform_id ? " · " + esc(c.platforms.find((p) => p.id === a.platform_id)?.label || "") : ""}</small></div>
              <span class="badge st-${a.status}">${esc(LABELS.agentStatus[a.status])}</span>
              ${a.last_status ? `<small class="run-${a.last_status}">●</small>` : ""}</li>`).join("")}</ul>`
              : `<small class="dim">Nenhum agente ligado a este time.</small>`}
            <div class="sub">Pipeline</div>
            <div class="pipe-flow">${eff.stages.map((s) => `<span>${esc(s.name)}</span>`).join("<i>›</i>")}</div>
            ${canEdit ? `<div class="row">
              <button class="btn sm gold" data-customize>Criar pipeline específico</button>
              ${c.uses_custom_pipeline ? `<button class="btn sm" data-reset>Voltar ao padrão</button>` : ""}
              <select data-assign style="width:auto;max-width:100%">${pipelines.map((p) => `<option value="${p.is_default ? "" : p.id}" ${p.id === eff.id ? "selected" : ""}>${esc(p.name)}${p.is_default ? " (padrão)" : ""}</option>`).join("")}</select>
            </div>` : ""}
            ${c.notes ? `<div class="sub">Observações</div><small style="white-space:pre-wrap">${esc(c.notes)}</small>` : ""}
          </section>
        </div>
      </section>`;
  };
  await load();
  const S = () => el._s;
  bindTasks(el, ctx, () => S().allTasks, load, [], () => S().c.platforms);

  const itemForm = (pid) => [
    { name: "title", label: "Título", required: true, full: true },
    { name: "platform_id", label: "Plataforma", type: "select", numeric: true, value: pid ?? "",
      options: [["", "— geral (todas) —"], ...S().c.platforms.map((p) => [p.id, p.label])] },
    { name: "priority", label: "Prioridade", type: "select", value: "medium", options: Object.entries(LABELS.priority) },
    { name: "due_date", label: "Prazo (pronto até)", type: "date" },
    { name: "planned_publish_date", label: "Publicar em", type: "date" },
    { name: "description", label: "Briefing", type: "textarea" },
  ];

  el.addEventListener("change", async (e) => {
    if (!e.target.matches("[data-assign]")) return;
    try {
      await api.put(`/channels/${id}/pipeline`, { pipeline_id: e.target.value ? Number(e.target.value) : null });
      toast("Pipeline atualizado; itens remapeados por etapa."); load();
    } catch (err) { toastErr(err); }
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    const { c, pipelines, facets } = S();
    const pidOf = (v) => (v ? Number(v) : null);
    try {
      if (t.closest("[data-edit]")) {
        if (await formModal({ title: "Editar canal / time", fields: channelForm(ctx, c, facets, pipelines),
          onSubmit: (d) => api.patch(`/channels/${id}`, d) })) load();
      } else if (t.closest("[data-briefing]")) {
        if (await briefingModal(c)) { toast("Briefing salvo"); load(); }
      } else if (t.closest("[data-del]")) {
        if (await confirmBox(`Excluir "${c.name}", suas plataformas e todos os itens de produção?`, "Excluir")) {
          await api.del(`/channels/${id}`); ctx.go("#/channels");
        }
      } else if (t.closest("[data-collab]")) {
        if (await collabModal(ctx, c)) { toast("Collab atualizada!", "xp"); load(); }
      } else if (t.closest("[data-leave-collab]")) {
        if (await confirmBox(`Sair da collab de "${c.name}"? Você continua vendo tudo, mas deixa de editar.`, "Sair")) {
          await api.del(`/channels/${id}/collaborators/${ctx.me.id}`); load();
        }
      } else if (t.closest("[data-add-pf]")) {
        if (await formModal({ title: `Nova plataforma — ${c.name}`, fields: platformForm(), submitLabel: "Adicionar",
          onSubmit: (d) => api.post(`/channels/${id}/platforms`, d) })) load();
      } else if (t.closest("[data-edit-pf]")) {
        const p = c.platforms.find((x) => x.id === Number(t.closest("[data-edit-pf]").dataset.editPf));
        const ok = await formModal({ title: `Plataforma: ${p.label}`, fields: platformForm(p),
          extraActions: [{ label: "Remover", cls: "danger", onClick: async () => {
            if (!(await confirmBox(`Remover ${p.label} do time? Itens e tarefas dela vão para "geral" e as fotos dela são apagadas.`, "Remover"))) return false;
            await api.del(`/platforms/${p.id}`); return true; } }],
          onSubmit: (d) => api.patch(`/platforms/${p.id}`, d) });
        if (ok) load();
      } else if (t.closest("[data-new-item]")) {
        const pid = pidOf(t.closest("[data-new-item]").dataset.newItem);
        if (await formModal({ title: "Novo item de produção", fields: itemForm(pid), submitLabel: "Criar",
          onSubmit: (d) => api.post("/items", { ...d, channel_id: id }) })) load();
      } else if (t.closest("[data-new-task]")) {
        const pid = pidOf(t.closest("[data-new-task]").dataset.newTask);
        if (await newTask(ctx, { channel_id: id, platform_id: pid, module: "production" }, [c], c.platforms)) load();
      } else if (t.closest("[data-adv]")) {
        await advanceItem(t.closest("[data-adv]").dataset.adv, ctx); load();
      } else if (t.closest("[data-customize]")) {
        const p = await api.post(`/channels/${id}/pipeline/customize`);
        toast("Pipeline específico criado. Edite as etapas!"); ctx.go(`#/pipelines/${p.id}`);
      } else if (t.closest("[data-reset]")) {
        await api.put(`/channels/${id}/pipeline`, { pipeline_id: null }); load();
      }
    } catch (err) { toastErr(err); }
  });
}
