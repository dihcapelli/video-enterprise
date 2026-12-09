// Canais/perfis: organização por nicho, status, responsável, prioridade e tags.
import { api } from "../api.js";
import { LABELS, alertDot, confirmBox, esc, formModal, prioBadge, statusBadge, tagList, toast, toastErr } from "../ui.js";
import { alertsList, bindTasks, directorOptions, newTask, taskRow } from "./shared.js";

function channelForm(ctx, c = {}, facets = {}, pipelines = []) {
  const f = [
    { name: "name", label: "Nome do canal/perfil", value: c.name, required: true, full: true },
    { name: "platform", label: "Plataforma", type: "select", value: c.platform || "youtube", options: Object.entries(LABELS.platform) },
    { name: "niche", label: "Nicho", value: c.niche, list: facets.niches || [], emptyAs: "" },
    { name: "status", label: "Status", type: "select", value: c.status || "active", options: Object.entries(LABELS.status) },
    { name: "priority", label: "Prioridade", type: "select", value: c.priority || "medium", options: Object.entries(LABELS.priority) },
    { name: "director_id", label: "Diretor responsável", type: "select", numeric: true, value: c.director_id ?? ctx.me?.id ?? "",
      options: directorOptions(ctx) },
    { name: "tags", label: "Tags (separadas por vírgula)", value: (c.tags || []).join(", "), emptyAs: "" },
    { name: "notes", label: "Observações", type: "textarea", value: c.notes, emptyAs: "" },
  ];
  if (!c.id && pipelines.length > 1) {
    f.splice(6, 0, { name: "pipeline_id", label: "Pipeline", type: "select", numeric: true, value: "",
      options: [["", "Padrão"], ...pipelines.filter((p) => !p.is_default).map((p) => [p.id, p.name])] });
  }
  return f;
}

export async function render(el, params, ctx) {
  if (params[0]) return renderDetail(el, Number(params[0]), ctx);
  const facets = await api.get("/channels/facets");
  const filters = JSON.parse(sessionStorage.getItem("studio.chFilters") || "{}");

  el.innerHTML = `
    <div class="page-head"><h1>CANAIS & PERFIS</h1><button class="btn primary" data-new>+ Novo canal</button></div>
    <section class="panel" style="margin-bottom:16px">
      <form class="filters" id="filters" onsubmit="return false">
        <div class="field"><label>Busca</label><input name="q" value="${esc(filters.q || "")}" placeholder="nome ou nicho"></div>
        <div class="field"><label>Nicho</label><select name="niche"><option value="">Todos</option>
          ${facets.niches.map((n) => `<option ${filters.niche === n ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></div>
        <div class="field"><label>Status</label><select name="status"><option value="">Todos</option>
          ${Object.entries(LABELS.status).map(([v, l]) => `<option value="${v}" ${filters.status === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        <div class="field"><label>Responsável</label><select name="director_id"><option value="">Todos</option>
          ${ctx.directors.map((d) => `<option value="${d.id}" ${String(filters.director_id) === String(d.id) ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></div>
        <div class="field"><label>Prioridade</label><select name="priority"><option value="">Todas</option>
          ${Object.entries(LABELS.priority).map(([v, l]) => `<option value="${v}" ${filters.priority === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        <div class="field"><label>Tag</label><select name="tag"><option value="">Todas</option>
          ${facets.tags.map((t) => `<option ${filters.tag === t ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></div>
      </form>
    </section>
    <div id="list" class="grid cols-3"></div>`;

  const list = el.querySelector("#list");
  const load = async () => {
    const f = Object.fromEntries(new FormData(el.querySelector("#filters")));
    sessionStorage.setItem("studio.chFilters", JSON.stringify(f));
    const rows = await api.get("/channels", f);
    list.innerHTML = rows.length ? rows.map((c) => `
      <article class="panel channel-card">
        <div class="row between"><h2 style="margin:0">${alertDot(c.worst_alert)} <a href="#/channels/${c.id}">${esc(c.name)}</a></h2>
          ${statusBadge(c.status)}</div>
        <div class="meta">${prioBadge(c.priority)} <span class="tag">${esc(LABELS.platform[c.platform] || c.platform)}</span>
          ${c.niche ? `<span class="tag">${esc(c.niche)}</span>` : ""}</div>
        <div>${tagList(c.tags)}</div>
        <small>Resp.: ${c.director_id ? esc(ctx.directorName(c.director_id)) : "—"} · Pipeline: ${esc(c.effective_pipeline_name)}${c.uses_custom_pipeline ? " ★" : ""}</small>
        <small>${c.active_items} em produção · ${c.done_items} concluídos · ${c.alerts} aviso(s)</small>
        <div class="row"><a class="btn sm primary" href="#/production/${c.id}">Quadro</a><a class="btn sm" href="#/channels/${c.id}">Detalhes</a></div>
      </article>`).join("") : `<div class="panel"><p class="empty">Nenhum canal encontrado com esses filtros.</p></div>`;
  };
  el.querySelector("#filters").addEventListener("input", () => load().catch(toastErr));
  await load();

  el.addEventListener("click", async (e) => {
    if (!e.target.closest("[data-new]")) return;
    const pipelines = await api.get("/pipelines");
    const fields = channelForm(ctx, {}, facets, pipelines);
    const ok = await formModal({ title: "Novo canal/perfil", fields, submitLabel: "Criar",
      onSubmit: (d) => api.post("/channels", d) });
    if (ok) ctx.rerender();
  });
}

async function renderDetail(el, id, ctx) {
  const load = async () => {
    const [c, pipelines, tasks, alerts, facets] = await Promise.all([
      api.get(`/channels/${id}`), api.get("/pipelines"), api.get("/tasks", { channel_id: id }),
      api.get("/alerts", { channel_id: id }), api.get("/channels/facets"),
    ]);
    const eff = pipelines.find((p) => p.id === c.effective_pipeline_id);
    el._state = { c, pipelines, tasks, facets };
    el.innerHTML = `
      <div class="crumbs"><a href="#/channels">CANAIS</a> › ${esc(c.name).toUpperCase()}</div>
      <div class="page-head"><h1>${esc(c.name)}</h1>
        <div class="row"><a class="btn primary" href="#/production/${c.id}">Abrir quadro</a>
          <button class="btn" data-edit>Editar</button><button class="btn danger" data-del>Excluir</button></div></div>
      <div class="grid cols-2">
        <section class="panel stack">
          <h2>FICHA</h2>
          <div class="row">${statusBadge(c.status)} ${prioBadge(c.priority)} <span class="tag">${esc(LABELS.platform[c.platform] || c.platform)}</span>
            ${c.niche ? `<span class="tag">nicho: ${esc(c.niche)}</span>` : ""}</div>
          <div>${tagList(c.tags) || '<small class="dim">sem tags</small>'}</div>
          <div>Responsável: <b>${c.director_id ? esc(ctx.directorName(c.director_id)) : "—"}</b></div>
          <div>${c.active_items} em produção · ${c.done_items} concluídos</div>
          ${c.notes ? `<p style="white-space:pre-wrap">${esc(c.notes)}</p>` : ""}
        </section>
        <section class="panel stack">
          <div class="panel-title"><h2>PIPELINE</h2>
            <span class="badge ${c.uses_custom_pipeline ? "warning" : "info"}">${c.uses_custom_pipeline ? "Específico" : "Padrão"}</span></div>
          <div><a href="#/pipelines/${eff.id}">${esc(eff.name)}</a></div>
          <div class="pipe-flow">${eff.stages.map((s) => `<span>${esc(s.name)}</span>`).join("<i>›</i>")}</div>
          <div class="row">
            <button class="btn sm gold" data-customize title="Copia o pipeline atual para um exclusivo deste canal">Criar pipeline específico</button>
            ${c.uses_custom_pipeline ? `<button class="btn sm" data-reset>Voltar ao padrão</button>` : ""}
          </div>
          <div class="field" style="margin:0"><label>Ou usar um pipeline existente</label>
            <select data-assign>
              ${pipelines.map((p) => `<option value="${p.is_default ? "" : p.id}" ${p.id === eff.id ? "selected" : ""}>${esc(p.name)}${p.is_default ? " (padrão)" : ""}</option>`).join("")}
            </select></div>
        </section>
        <section class="panel"><h2>AVISOS</h2>${alertsList(alerts)}</section>
        <section class="panel">
          <div class="panel-title"><h2>TAREFAS DO CANAL</h2><button class="btn sm primary" data-new-task>+ Tarefa</button></div>
          ${tasks.length ? `<ul class="list">${tasks.map((t) => taskRow(t, ctx, { showModule: true })).join("")}</ul>` : `<p class="empty">Sem tarefas.</p>`}
        </section>
      </div>`;
  };
  await load();
  bindTasks(el, ctx, () => el._state.tasks, load);

  el.addEventListener("change", async (e) => {
    if (!e.target.matches("[data-assign]")) return;
    try {
      const v = e.target.value;
      await api.put(`/channels/${id}/pipeline`, { pipeline_id: v ? Number(v) : null });
      toast("Pipeline atualizado; itens remapeados por etapa.");
      load();
    } catch (err) { toastErr(err); }
  });
  el.addEventListener("click", async (e) => {
    const { c, pipelines, facets } = el._state;
    try {
      if (e.target.closest("[data-edit]")) {
        const ok = await formModal({ title: "Editar canal", fields: channelForm(ctx, c, facets, pipelines),
          onSubmit: (d) => api.patch(`/channels/${id}`, d) });
        if (ok) load();
      } else if (e.target.closest("[data-del]")) {
        if (await confirmBox(`Excluir "${c.name}" e todos os seus itens de produção?`, "Excluir")) {
          await api.del(`/channels/${id}`); ctx.go("#/channels");
        }
      } else if (e.target.closest("[data-customize]")) {
        const p = await api.post(`/channels/${id}/pipeline/customize`);
        toast("Pipeline específico criado. Edite as etapas!");
        ctx.go(`#/pipelines/${p.id}`);
      } else if (e.target.closest("[data-reset]")) {
        await api.put(`/channels/${id}/pipeline`, { pipeline_id: null }); load();
      } else if (e.target.closest("[data-new-task]")) {
        if (await newTask(ctx, { channel_id: id, module: "production" }, [c])) load();
      }
    } catch (err) { toastErr(err); }
  });
}
