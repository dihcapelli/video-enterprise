// Componentes compartilhados entre telas: tarefas, itens de produção e avisos.
import { api } from "../api.js";
import { directorSvg } from "../avatar.js";
import { LABELS, alertDot, confirmBox, esc, fmtDate, formModal, modal, prioBadge, toastErr, today, xpFeedback } from "../ui.js";
import { withChecklist } from "./checklist.js";

const PRIO_OPTS = Object.entries(LABELS.priority);

export function directorOptions(ctx, emptyLabel = "— nenhum —") {
  return [["", emptyLabel], ...ctx.directors.map((d) => [d.id, d.name])];
}

/** Chips dos diretores (mini personagem + nome), usados para mostrar a collab. */
export function directorChips(ctx, ids) {
  return (ids || []).map((id) => ctx.directors.find((d) => d.id === id)).filter(Boolean)
    .map((d) => `<span class="dchip" title="${esc(d.name)}"><span class="dchip-av">${directorSvg(d)}</span>${esc(d.name)}</span>`).join("");
}

/** Modal para o responsável escolher os collabs do time. Retorna o canal atualizado ou null. */
export async function collabModal(ctx, c) {
  const others = ctx.directors.filter((d) => d.id !== c.director_id);
  if (!others.length) {
    await modal({ title: "Collab", body: `<p>Ainda não há outros diretores. Contrate um no Escritório para convidar.</p>`,
      actions: [{ label: "OK", cls: "primary", value: true }] });
    return null;
  }
  return modal({
    title: `Collab — ${c.name}`,
    body: `<p class="dim" style="margin-top:0;font-size:18px">Quem você marcar edita o time junto com você: itens, tarefas, plataformas, pipeline, KPIs e agentes.
      Só você exclui o time, passa a responsabilidade e muda esta lista.</p>
      <div class="collab-pick">${others.map((d) => `<label class="collab-opt">
        <input type="checkbox" value="${d.id}" ${(c.collaborators || []).includes(d.id) ? "checked" : ""}>
        <span class="dchip-av lg">${directorSvg(d)}</span><span><b>${esc(d.name)}</b><small>${esc(d.title)} · Lv ${d.level.level}</small></span></label>`).join("")}</div>`,
    actions: [{ label: "Cancelar", cls: "ghost", value: false }, { label: "Salvar collab", cls: "primary", onClick: async (root) => {
      const ids = [...root.querySelectorAll(".collab-opt input:checked")].map((i) => Number(i.value));
      return api.put(`/channels/${c.id}/collaborators`, { director_ids: ids });
    } }],
  });
}

/** Selo de "só visualização" para o que pertence a outro diretor. */
export const lockBadge = (title = "Só o diretor responsável (ou quem ele atribuiu) pode editar") =>
  `<span class="badge lock" title="${esc(title)}">🔒 leitura</span>`;

// ---------- tarefas ----------
export function taskForm(ctx, t = {}, channels = [], platforms = []) {
  return [
    { name: "title", label: "Título", value: t.title, required: true, full: true },
    { name: "module", label: "Módulo", type: "select", value: t.module || "ops", options: Object.entries(LABELS.module) },
    { name: "director_id", label: "Responsável", type: "select", numeric: true,
      value: t.director_id ?? ctx.me?.id ?? "", options: directorOptions(ctx) },
    { name: "priority", label: "Prioridade", type: "select", value: t.priority || "medium", options: PRIO_OPTS },
    { name: "due_date", label: "Prazo", type: "date", value: t.due_date },
    { name: "xp", label: `XP (vazio = padrão ${ctx.settings?.task_xp_default ?? 20})`, type: "number", min: 0, value: t.xp },
    ...(channels.length ? [{ name: "channel_id", label: "Canal (opcional)", type: "select", numeric: true,
      value: t.channel_id ?? "", options: [["", "— geral —"], ...channels.map((c) => [c.id, c.name])] }] : []),
    ...(platforms.length ? [{ name: "platform_id", label: "Plataforma", type: "select", numeric: true,
      value: t.platform_id ?? "", options: [["", "— geral (todas) —"], ...platforms.map((p) => [p.id, p.label])] }] : []),
    { name: "description", label: "Descrição", type: "textarea", value: t.description },
  ];
}

export function taskRow(t, ctx, { showModule = false, platforms = null } = {}) {
  const pf = platforms && t.platform_id ? platforms.find((p) => p.id === t.platform_id) : null;
  const overdue = t.status === "open" && t.due_date && t.due_date < today();
  const ro = t.can_edit === false;
  return `<li data-task="${t.id}">
    ${ro ? `<span class="lock-ico" title="Somente leitura">🔒</span>` : t.status === "done"
      ? `<button class="btn sm" data-task-reopen="${t.id}" title="Reabrir (estorna XP)">↺</button>`
      : `<button class="btn sm primary" data-task-done="${t.id}" title="Concluir (+${t.effective_xp} XP)">✓</button>`}
    <div class="grow">
      <div class="title" style="${t.status === "done" ? "text-decoration:line-through;opacity:.6" : ""}">${esc(t.title)}</div>
      <small>${pf ? esc(pf.label) + " · " : ""}${showModule ? esc(LABELS.module[t.module] || t.module) + " · " : ""}${t.director_id ? esc(ctx.directorName(t.director_id)) : "sem responsável"}
        ${t.due_date ? ` · <span class="${overdue ? "down" : ""}">prazo ${fmtDate(t.due_date)}</span>` : ""}</small>
    </div>
    ${prioBadge(t.priority)}
    <span class="badge" title="XP ao concluir">${t.effective_xp} XP</span>
    ${ro ? "" : `<button class="btn sm ghost" data-task-edit="${t.id}" aria-label="Editar">✎</button>`}
  </li>`;
}

/** Liga os botões de tarefa dentro de `root`. tasks = lista atual; onChange = recarregar. */
export function bindTasks(root, ctx, getTasks, onChange, channels = [], platforms = []) {
  root.addEventListener("click", async (e) => {
    const done = e.target.closest("[data-task-done]");
    const reopen = e.target.closest("[data-task-reopen]");
    const edit = e.target.closest("[data-task-edit]");
    try {
      if (done) {
        const res = await api.post(`/tasks/${done.dataset.taskDone}/complete`);
        xpFeedback(res, () => ctx.refreshHud());
        onChange();
      } else if (reopen) {
        await api.post(`/tasks/${reopen.dataset.taskReopen}/reopen`);
        await ctx.refreshHud();
        onChange();
      } else if (edit) {
        const t = getTasks().find((x) => x.id === Number(edit.dataset.taskEdit));
        const ok = await formModal({
          title: "Editar tarefa", fields: taskForm(ctx, t, channels, typeof platforms === "function" ? platforms() : platforms),
          extraActions: [{ label: "Excluir", cls: "danger", onClick: async () => {
            if (!(await confirmBox("Excluir esta tarefa?", "Excluir"))) return false;
            await api.del(`/tasks/${t.id}`); return true;
          } }],
          onSubmit: (data) => api.patch(`/tasks/${t.id}`, data),
        });
        if (ok) onChange();
      }
    } catch (err) { toastErr(err); }
  });
}

export async function newTask(ctx, preset = {}, channels = [], platforms = []) {
  return formModal({
    title: "Nova tarefa", fields: taskForm(ctx, preset, channels, platforms), submitLabel: "Criar",
    onSubmit: (data) => api.post("/tasks", data),
  });
}

// ---------- itens de produção ----------
export function itemAlertsHtml(alerts) {
  if (!alerts?.length) return "";
  return `<div class="card-alerts">${alerts.map((a) =>
    `<div class="${a.level === "critical" ? "crit" : ""}">${a.level === "critical" ? "■" : "▲"} ${esc(a.message)}</div>`).join("")}</div>`;
}

export function worstLevel(alerts) {
  if (!alerts?.length) return "";
  return alerts.some((a) => a.level === "critical") ? "critical" : alerts.some((a) => a.level === "warning") ? "warning" : "";
}

export async function advanceItem(id, ctx) {
  // Na última etapa (publicar), o servidor pode pedir o checklist de risco antes.
  const res = await withChecklist(Number(id), () => api.post(`/items/${id}/advance`));
  if (res) xpFeedback(res, () => ctx.refreshHud());
  return res;
}

export async function toggleBlock(item) {
  if (item.blocked) return api.post(`/items/${item.id}/unblock`);
  const reason = await formModal({
    title: "Bloquear item", fields: [{ name: "reason", label: "Motivo do bloqueio", full: true }],
    submitLabel: "Bloquear", onSubmit: (d) => api.post(`/items/${item.id}/block`, { reason: d.reason || "" }),
  });
  return reason;
}

// ---------- avisos ----------
export function alertsList(alerts, { empty = "Nenhum aviso. Operação em dia!" } = {}) {
  if (!alerts.length) return `<p class="empty">${empty}</p>`;
  return `<ul class="list">${alerts.map((a) => {
    const href = a.channel_id ? `#/production/${a.channel_id}` : a.module ? `#/module/${a.module}` : "#/room";
    return `<li>${alertDot(a.level)}<div class="grow"><a href="${href}" class="title">${esc(a.title || "")}</a>
      <small>${a.channel_name ? esc(a.channel_name) + " · " : ""}${esc(a.message)}</small></div></li>`;
  }).join("")}</ul>`;
}
