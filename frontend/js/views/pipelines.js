// Pipelines: padrão compartilhado + pipelines específicos (edição de etapas, SLA e XP).
import { api } from "../api.js";
import { confirmBox, esc, formModal, toast, toastErr } from "../ui.js";

export async function render(el, params, ctx) {
  if (params[0]) return renderDetail(el, Number(params[0]), ctx);
  const [pipelines, channels] = await Promise.all([api.get("/pipelines"), api.get("/channels")]);
  const chName = Object.fromEntries(channels.map((c) => [c.id, c.name]));
  el.innerHTML = `
    <div class="page-head"><h1>PIPELINES</h1><div class="row">
      ${pipelines.some((p) => p.name === "Esteira Animação 2D") ? "" : `<button class="btn gold" data-esteira title="Pesquisa → Roteiro → Embalagem → Plano de animação → Animação/Edição → Revisão → Publicação, com os agentes das salas">🤖 Instalar Esteira Animação 2D</button>`}
      <button class="btn primary" data-new>+ Novo pipeline</button></div></div>
    <p class="dim">O pipeline <b>padrão</b> é compartilhado por todos os canais/perfis que não tenham um específico.
      Crie pipelines específicos quando um canal exigir etapas diferentes.</p>
    <div class="grid cols-2">
      ${pipelines.map((p) => `<article class="panel ${p.is_default ? "hi" : ""} stack">
        <div class="row between"><h2 style="margin:0"><a href="#/pipelines/${p.id}">${esc(p.name)}</a></h2>
          ${p.is_default ? `<span class="badge warning">PADRÃO</span>` : `<span class="badge">ESPECÍFICO</span>`}</div>
        ${p.description ? `<small>${esc(p.description)}</small>` : ""}
        <div class="pipe-flow">${p.stages.map((s) => `<span>${s.agent_id ? "🤖 " : ""}${esc(s.name)}</span>`).join("<i>›</i>")}</div>
        <small>${p.stages.length} etapas · ${p.stages.reduce((a, s) => a + s.xp_reward, 0)} XP por item completo</small>
        <small>Canais: ${p.channel_ids.length ? p.channel_ids.map((id) => esc(chName[id] || "#" + id)).join(", ") : "nenhum"}</small>
        <div class="row"><a class="btn sm primary" href="#/pipelines/${p.id}">Editar etapas</a>
          ${p.is_default ? "" : `<button class="btn sm" data-default="${p.id}">Tornar padrão</button>
          <button class="btn sm danger" data-del="${p.id}">Excluir</button>`}</div>
      </article>`).join("")}
    </div>`;

  el.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-esteira]")) {
        const p = await api.post("/pipelines/animation-2d");
        toast("Esteira instalada! Atribua-a a um canal na tela do canal.", "xp");
        ctx.go(`#/pipelines/${p.id}`);
      }
      if (e.target.closest("[data-new]")) {
        const created = await formModal({
          title: "Novo pipeline", submitLabel: "Criar",
          fields: [
            { name: "name", label: "Nome", required: true, full: true },
            { name: "clone_from", label: "Copiar etapas de", type: "select", numeric: true,
              value: pipelines.find((p) => p.is_default)?.id, options: pipelines.map((p) => [p.id, p.name]) },
            { name: "description", label: "Descrição", type: "textarea", emptyAs: "" },
          ],
          onSubmit: (d) => api.post("/pipelines", d),
        });
        if (created) ctx.go(`#/pipelines/${created.id}`);
      }
      const def = e.target.closest("[data-default]");
      if (def && await confirmBox("Tornar este o pipeline padrão? Canais que seguem o padrão terão os itens remapeados.", "Confirmar", "gold")) {
        await api.post(`/pipelines/${def.dataset.default}/default`); ctx.rerender();
      }
      const del = e.target.closest("[data-del]");
      if (del && await confirmBox("Excluir pipeline? Canais que o usam voltam ao padrão.", "Excluir")) {
        await api.del(`/pipelines/${del.dataset.del}`); ctx.rerender();
      }
    } catch (err) { toastErr(err); }
  });
}

async function renderDetail(el, id, ctx) {
  const load = async () => {
    const [p, channels, agents] = await Promise.all([api.get(`/pipelines/${id}`), api.get("/channels"), api.get("/agents")]);
    el._p = p;
    // Só agentes de IA (runner llm) trabalham numa etapa; o agente já ligado aparece mesmo se mudou de tipo.
    const usable = agents.filter((a) => a.runner === "llm");
    const agentSel = (s) => `<select data-f="agent_id" aria-label="Agente da etapa">
      <option value="">— manual —</option>
      ${[...usable, ...agents.filter((a) => a.id === s.agent_id && a.runner !== "llm")].map((a) => `<option value="${a.id}" ${a.id === s.agent_id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}
    </select>`;
    const names = channels.filter((c) => p.channel_ids.includes(c.id));
    el.innerHTML = `
      <div class="crumbs"><a href="#/pipelines">PIPELINES</a> › ${esc(p.name).toUpperCase()}</div>
      <div class="page-head"><h1>${esc(p.name)} ${p.is_default ? '<span class="badge warning">PADRÃO</span>' : ""}</h1>
        <button class="btn" data-rename>Renomear</button></div>
      ${p.description ? `<p class="dim">${esc(p.description)}</p>` : ""}
      <section class="panel">
        <div class="panel-title"><h2>ETAPAS</h2><small>Alterações salvam automaticamente</small></div>
        <div class="stage-row dim pixel" style="font-size:7px"><span>#</span><span>NOME</span><span>SLA (DIAS)</span><span>XP</span><span>AGENTE (IA)</span><span></span></div>
        ${p.stages.map((s, i) => `<div class="stage-row" data-stage="${s.id}">
          <span class="stage-n">${i + 1}</span>
          <input data-f="name" value="${esc(s.name)}" aria-label="Nome da etapa">
          <input data-f="sla_days" type="number" min="0" value="${s.sla_days}" aria-label="SLA em dias">
          <input data-f="xp_reward" type="number" min="0" value="${s.xp_reward}" aria-label="XP da etapa">
          ${agentSel(s)}
          <div class="row stage-actions" style="gap:4px">
            <button class="btn sm" data-up="${i}" ${i === 0 ? "disabled" : ""} aria-label="Subir">▲</button>
            <button class="btn sm" data-down="${i}" ${i === p.stages.length - 1 ? "disabled" : ""} aria-label="Descer">▼</button>
            <button class="btn sm danger" data-rm="${s.id}" aria-label="Remover">✕</button>
          </div></div>`).join("")}
        <form class="row" id="add" style="margin-top:12px" onsubmit="return false">
          <input name="name" placeholder="Nova etapa (ex.: Legendas)" style="flex:2;min-width:160px">
          <input name="sla_days" type="number" min="0" value="2" style="width:90px" aria-label="SLA">
          <input name="xp_reward" type="number" min="0" value="10" style="width:90px" aria-label="XP">
          <button class="btn primary" data-add>+ Etapa</button>
        </form>
        <p class="dim" style="font-size:17px">Ao remover uma etapa, os itens nela voltam para a etapa anterior. A última etapa conclui o item.
          Etapa com agente ganha o botão 🤖 nos cards: o agente gera versões e aprovar uma versão conclui a etapa. Os agentes ficam em <a href="#/ai">TI & IA</a>.</p>
      </section>
      <section class="panel" style="margin-top:16px"><h2>CANAIS USANDO ESTE PIPELINE</h2>
        ${names.length ? `<div class="row">${names.map((c) => `<a class="btn sm" href="#/channels/${c.id}">${esc(c.name)}</a>`).join("")}</div>`
          : `<p class="empty">Nenhum canal. Atribua pela tela do canal.</p>`}</section>`;
  };
  await load();

  el.addEventListener("change", async (e) => {
    const row = e.target.closest("[data-stage]");
    if (!row || !e.target.dataset.f) return;
    const f = e.target.dataset.f;
    const v = f === "name" ? e.target.value.trim() : f === "agent_id" ? (e.target.value ? Number(e.target.value) : null) : Number(e.target.value);
    if (f === "name" && !v) return toastErr("Nome obrigatório");
    try { await api.patch(`/stages/${row.dataset.stage}`, { [f]: v }); toast("Etapa salva"); } catch (err) { toastErr(err); }
  });
  el.addEventListener("click", async (e) => {
    const p = el._p;
    const ids = p.stages.map((s) => s.id);
    const swap = async (i, j) => { [ids[i], ids[j]] = [ids[j], ids[i]]; await api.put(`/pipelines/${id}/stages/order`, { stage_ids: ids }); load(); };
    try {
      if (e.target.closest("[data-up]")) { const i = Number(e.target.closest("[data-up]").dataset.up); await swap(i, i - 1); }
      else if (e.target.closest("[data-down]")) { const i = Number(e.target.closest("[data-down]").dataset.down); await swap(i, i + 1); }
      else if (e.target.closest("[data-rm]")) {
        if (await confirmBox("Remover etapa? Itens nela voltam para a etapa anterior.", "Remover")) {
          await api.del(`/stages/${e.target.closest("[data-rm]").dataset.rm}`); load();
        }
      } else if (e.target.closest("[data-add]")) {
        const form = el.querySelector("#add");
        const q = (n) => form.querySelector(`[name="${n}"]`).value;
        const name = q("name").trim();
        if (!name) return toastErr("Informe o nome da etapa");
        await api.post(`/pipelines/${id}/stages`, { name, sla_days: Number(q("sla_days")), xp_reward: Number(q("xp_reward")) });
        load();
      } else if (e.target.closest("[data-rename]")) {
        const ok = await formModal({ title: "Renomear pipeline", fields: [
          { name: "name", label: "Nome", value: p.name, required: true, full: true },
          { name: "description", label: "Descrição", type: "textarea", value: p.description, emptyAs: "" }],
          onSubmit: (d) => api.patch(`/pipelines/${id}`, d) });
        if (ok) load();
      }
    } catch (err) { toastErr(err); }
  });
}
