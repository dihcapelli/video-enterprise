// Dimensão de Produção: quadro kanban por canal/perfil sobre o pipeline efetivo.
import { api } from "../api.js";
import { LABELS, alertDot, confirmBox, esc, fmtDate, fmtDateTime, formModal, hydrateIcons, modal, pfChip, prioBadge, statusBadge, toast, toastErr } from "../ui.js";
import { advanceItem, alertsList, directorOptions, itemAlertsHtml, lockBadge, toggleBlock, worstLevel } from "./shared.js";
import { clipsModal } from "./clips.js";
import { FORMAT_OPTIONS, stageWorkModal } from "./stage_ai.js";

export function itemForm(ctx, it = {}, platforms = []) {
  return [
    { name: "title", label: "Título", value: it.title, required: true, full: true },
    { name: "platform_id", label: "Plataforma", type: "select", numeric: true, value: it.platform_id ?? "",
      options: [["", "— geral (todas) —"], ...platforms.map((p) => [p.id, p.label])] },
    { name: "director_id", label: "Responsável", type: "select", numeric: true, value: it.director_id ?? "",
      options: directorOptions(ctx, "— do canal —") },
    { name: "priority", label: "Prioridade", type: "select", value: it.priority || "medium", options: Object.entries(LABELS.priority) },
    { name: "due_date", label: "Prazo (pronto até)", type: "date", value: it.due_date },
    { name: "planned_publish_date", label: "Publicar em", type: "date", value: it.planned_publish_date },
    { name: "format", label: "Formato", type: "select", value: it.format || "", options: FORMAT_OPTIONS },
    { name: "description", label: "Notas / briefing", type: "textarea", value: it.description },
    // Depois de publicado (só na edição): link do conteúdo no ar e a data em que foi ao ar.
    ...(it.id ? [
      { name: "published_url", label: it.format === "longo+short" ? "Link publicado (longo)" : "Link publicado", value: it.published_url, placeholder: "https://...", emptyAs: "", full: true },
      ...(it.format === "longo+short" || it.published_url_short ? [
        { name: "published_url_short", label: "Link do Short", value: it.published_url_short, placeholder: "https://youtube.com/shorts/...", emptyAs: "", full: true }] : []),
      { name: "published_at", label: "Foi ao ar em", type: "date", value: it.published_at },
    ] : []),
  ];
}

// Botão do card com ícone pixel grande (o texto fica no title/aria-label e aparece ao passar o mouse).
const ico = (name) => `<i class="ico" data-ico="${name}" aria-hidden="true"></i>`;
const talkBtn = (it) => `<button class="btn sm ico-btn ${it.comments ? "gold" : "ghost"}" data-talk="${it.id}"
  title="Comentários e histórico" aria-label="Comentários e histórico (${it.comments || 0})">${ico("chat")}<b>${it.comments || 0}</b></button>`;

/** Conversa do time e linha do tempo do item. Todo diretor comenta; só o autor apaga o próprio comentário. */
async function talkModal(it) {
  let data = await api.get(`/items/${it.id}/thread`);
  const html = () => `
    <h3 style="margin-top:0">COMENTÁRIOS</h3>
    ${data.comments.length ? `<ul class="list">${data.comments.map((c) => `<li>
      <div class="grow"><small>${esc(c.author)} · ${fmtDateTime(c.created_at)}</small>
        <div class="talk-text">${esc(c.text)}</div></div>
      ${c.can_delete ? `<button class="btn sm ghost" data-del-comment="${c.id}" aria-label="Apagar comentário">X</button>` : ""}
    </li>`).join("")}</ul>` : `<p class="empty" style="padding:8px">Nenhum comentário ainda.</p>`}
    <div class="field"><label for="talk_text">Novo comentário</label>
      <textarea id="talk_text" maxlength="1000" placeholder="Escreva para o time..."></textarea></div>
    <div class="row" style="justify-content:flex-end"><button class="btn primary" data-send-comment>Comentar</button></div>
    <h3>HISTÓRICO</h3>
    ${data.history.length ? `<ul class="list">${data.history.map((h) => `<li><div class="grow">
      <small>${fmtDateTime(h.created_at)} · ${esc(h.author)} ${esc(h.label)}</small>
      ${h.action === "checklist" ? `<div class="dim">${esc(h.to_stage)}</div>`
        : h.from_stage || h.to_stage ? `<div class="dim">${esc(h.from_stage || "—")} → ${esc(h.to_stage || "concluído")}</div>` : ""}
    </div></li>`).join("")}</ul>` : `<p class="empty" style="padding:8px">Sem registros (itens criados antes do histórico).</p>`}`;
  let changed = false;
  await modal({
    title: it.title, body: `<div data-talk-body>${html()}</div>`,
    actions: [{ label: "Fechar", cls: "ghost", value: true }],
    onMount: (root) => {
      const box = root.querySelector("[data-talk-body]");
      const refresh = async () => { data = await api.get(`/items/${it.id}/thread`); box.innerHTML = html(); changed = true; };
      box.addEventListener("click", async (e) => {
        try {
          if (e.target.closest("[data-send-comment]")) {
            const text = box.querySelector("#talk_text").value.trim();
            if (!text) throw new Error("Escreva o comentário.");
            await api.post(`/items/${it.id}/comments`, { text });
            await refresh();
            toast("Comentário enviado!", "xp");
          } else if (e.target.closest("[data-del-comment]")) {
            if (!(await confirmBox("Apagar este comentário?", "Apagar"))) return;
            await api.del(`/item-comments/${e.target.closest("[data-del-comment]").dataset.delComment}`);
            await refresh();
          }
        } catch (err) { toastErr(err); }
      });
    },
  });
  return changed;
}

// Arrastar (HTML5 drag-and-drop) só existe com mouse; no toque usa-se o botão ⇄.
const CAN_DRAG = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

// Etapa com agente: o card ganha o botão da esteira com IA.
const aiBtn = (it, stage) => (stage?.agent_id ? `<button class="btn sm ico-btn ai" data-ai="${it.id}" title="Esteira com IA desta etapa" aria-label="Esteira com IA">${ico("robot")}<b>IA</b></button>` : "");

function card(it, ctx, isFirst, platforms, stage) {
  const lvl = worstLevel(it.alerts);
  const pf = platforms.find((p) => p.id === it.platform_id);
  const ro = it.can_edit === false;
  return `<article class="card ${lvl} ${ro ? "ro" : ""}" ${ro || !CAN_DRAG ? "" : 'draggable="true"'} data-item="${it.id}">
    <div class="card-title">${it.blocked ? "⛔ " : ""}${esc(it.title)}</div>
    ${it.parent_id ? `<small class="clip-of" title="Corte gerado a partir deste item">✂ corte de: ${esc(it.parent_title || "item excluído")}</small>` : ""}
    <div class="row" style="gap:6px">${pfChip(pf || null)} ${prioBadge(it.priority)}
      <small>${it.director_id ? esc(ctx.directorName(it.director_id)) : "sem resp."}</small>
      ${it.due_date ? `<small>· ${fmtDate(it.due_date)}</small>` : ""}</div>
    ${itemAlertsHtml(it.alerts)}
    ${ro ? `<div class="card-actions">${aiBtn(it, stage)} ${talkBtn(it)} ${lockBadge()}</div>` : `<div class="card-actions">
      <button class="btn sm primary" data-adv="${it.id}" ${it.blocked ? "disabled" : ""} title="Concluir etapa e avançar">▶ Concluir</button>
      ${aiBtn(it, stage)}
      ${isFirst ? "" : `<button class="btn sm ico-btn" data-back="${it.id}" title="Voltar etapa (retrabalho)" aria-label="Voltar etapa">${ico("back")}</button>`}
      <button class="btn sm ico-btn" data-move="${it.id}" title="Mover para outra etapa (sem XP)" aria-label="Mover para outra etapa">${ico("move")}</button>
      <button class="btn sm ico-btn ghost" data-edit="${it.id}" title="Editar item" aria-label="Editar">${ico("pencil")}</button>
      ${it.parent_id ? "" : `<button class="btn sm ico-btn ${it.clips ? "gold" : ""}" data-clips="${it.id}" title="Gerar cortes (Shorts, Reels, TikTok) deste vídeo" aria-label="Cortes${it.clips ? ` (${it.clips})` : ""}">${ico("scissors")}${it.clips ? `<b>${it.clips}</b>` : ""}</button>`}
      <button class="btn sm ico-btn ${it.blocked ? "gold" : ""}" data-block="${it.id}" title="${it.blocked ? "Desbloquear" : "Bloquear (impedimento)"}" aria-label="${it.blocked ? "Desbloquear" : "Bloquear"}">${ico("lock")}${it.blocked ? "<b>Desbloquear</b>" : ""}</button>
      ${talkBtn(it)}
    </div>`}
  </article>`;
}

/** Botão "✂ Cortes" na edição do item (só em itens que não são cortes). Fecha a edição se criar cortes. */
const clipAction = (it) => (it.parent_id ? [] : [{ label: it.clips ? `✂ Cortes (${it.clips})` : "✂ Cortes", cls: "",
  onClick: async () => ((await clipsModal(it.id)) ? true : false) }]);

/** Editar um item fora do quadro (ex.: no Calendário). Devolve true se algo mudou. */
export async function editItemModal(ctx, itemId) {
  const it = await api.get(`/items/${itemId}`);
  const platforms = await api.get(`/channels/${it.channel_id}/platforms`);
  if (!it.can_edit) {
    toast("Só o time do canal ou o responsável pelo item pode editar.");
    return false;
  }
  return formModal({ title: "Editar item", fields: itemForm(ctx, it, platforms),
    extraActions: [...clipAction(it), { label: "Excluir", cls: "danger", onClick: async () => {
      if (!(await confirmBox(`Excluir "${it.title}"?`, "Excluir"))) return false;
      await api.del(`/items/${it.id}`); return true; } }],
    onSubmit: (d) => api.patch(`/items/${it.id}`, d) });
}

/** Novo item já com canal e data de publicação (Calendário). */
export async function newItemModal(ctx, channelId, pre = {}) {
  const platforms = await api.get(`/channels/${channelId}/platforms`);
  return formModal({ title: "Novo item de produção", fields: itemForm(ctx, pre, platforms), submitLabel: "Criar",
    onSubmit: (d) => api.post("/items", { ...d, channel_id: channelId }) });
}

export async function render(el, params, ctx) {
  const channels = (await api.get("/channels")).filter((c) => c.status !== "archived");
  if (!channels.length) {
    el.innerHTML = `<div class="page-head"><h1>PRODUÇÃO</h1></div>
      <div class="panel"><p class="empty">Nenhum canal/perfil cadastrado.</p>
      <div class="row" style="justify-content:center"><a class="btn primary" href="#/channels">Cadastrar canal</a></div></div>`;
    return;
  }
  let channelId = Number(params[0]) || channels[0].id;
  let pfFilter = sessionStorage.getItem(`studio.pf.${params[0] || ""}`) || "all";
  if (!channels.some((c) => c.id === channelId)) channelId = channels[0].id;

  const load = async () => {
    const [b, alerts] = await Promise.all([
      api.get(`/channels/${channelId}/board`),
      api.get("/alerts"),
    ]);
    const items = b.columns.flatMap((c) => c.items);
    el._items = [...items, ...b.done];
    const ch = b.channel;
    el._platforms = ch.platforms;
    el._stages = b.columns.map((c) => c.stage);
    const show = (it) => pfFilter === "all" || (pfFilter === "general" ? !it.platform_id : String(it.platform_id) === pfFilter);
    const count = (pred) => items.filter(pred).length;
    const prodAlerts = alerts.filter((a) => a.item_id);
    el.innerHTML = `
      <div class="page-head">
        <h1>PRODUÇÃO</h1>
        <div class="row"><a class="btn ghost" href="#/calendar">${ico("cal")}Calendário</a><a class="btn ghost" href="#/package" title="O que a esteira com IA aprovou: narração, cenas, prompts e legendas">${ico("box")}Aprovados</a><a class="btn ghost" href="#/pipelines">${ico("pipeline")}Pipelines</a>${ch.can_edit === false ? lockBadge(`Só o responsável pelo time e os collabs editam. Você vê tudo.`) : `<button class="btn primary" data-new>+ Novo item</button>`}</div>
      </div>
      <nav class="channel-tabs" aria-label="Canais">
        ${channels.map((c) => `<a class="btn sm ${c.id === channelId ? "active" : ""}" href="#/production/${c.id}">
          ${alertDot(c.worst_alert)} ${esc(c.name)} <span class="dim">(${c.active_items})</span></a>`).join("")}
      </nav>
      <section class="panel" style="margin-bottom:16px">
        <div class="row between">
          <div class="row">
            <h2 style="margin:0">${esc(ch.name)}</h2>
            ${statusBadge(ch.status)} ${prioBadge(ch.priority)}
            ${(ch.platforms || []).map((p) => pfChip(p)).join(" ")}
            ${ch.niche ? `<span class="tag">${esc(ch.niche)}</span>` : ""}
          </div>
          <div class="row">
            <small>Pipeline: <a href="#/pipelines/${b.pipeline.id}">${esc(b.pipeline.name)}</a>
            ${b.pipeline.is_default ? "(padrão)" : "(específico)"}</small>
            <a class="btn sm ghost" href="#/channels/${ch.id}">Canal ›</a>
          </div>
        </div>
      </section>
      <nav class="pf-filter" aria-label="Filtrar por plataforma">
        <button class="btn sm ${pfFilter === "all" ? "active" : ""}" data-pf="all">Todas <span class="dim">(${items.length})</span></button>
        ${ch.platforms.map((p) => `<button class="btn sm ${pfFilter === String(p.id) ? "active" : ""}" data-pf="${p.id}">${esc(p.label)} <span class="dim">(${count((i) => i.platform_id === p.id)})</span></button>`).join("")}
        <button class="btn sm ${pfFilter === "general" ? "active" : ""}" data-pf="general">Geral <span class="dim">(${count((i) => !i.platform_id)})</span></button>
      </nav>
      <div class="board" id="board">
        ${b.columns.map((col, idx) => `<section class="col" data-stage="${col.stage.id}">
          <div class="col-head"><h3>${idx + 1}. ${esc(col.stage.name)}</h3><span class="badge">${col.items.filter(show).length}</span></div>
          <div class="col-meta">SLA ${col.stage.sla_days}d · +${col.stage.xp_reward} XP</div>
          ${col.items.filter(show).map((it) => card(it, ctx, idx === 0, ch.platforms, col.stage)).join("") || `<p class="empty" style="padding:8px">—</p>`}
        </section>`).join("")}
      </div>
      <p class="dim" style="font-size:17px">Dica: "Concluir" finaliza a etapa e concede XP (uma vez por etapa). Arrastar um card (ou tocar em ⇄ no celular) só reposiciona, sem XP.</p>
      <div class="grid cols-2" style="margin-top:16px">
        <section class="panel"><h2>AVISOS DE PRODUÇÃO (TODOS OS CANAIS)</h2>${alertsList(prodAlerts)}</section>
        <section class="panel"><h2>CONCLUÍDOS RECENTES</h2>
          ${b.done.length ? `<ul class="list">${b.done.slice().reverse().map((it) => `<li><span class="up pixel">✓</span>
            <div class="grow"><div class="title">${esc(it.title)}</div><small>${it.published_at ? `No ar em ${fmtDate(it.published_at)}` : fmtDateTime(it.completed_at)}</small>
              ${it.performance ? ` <a class="badge ${["destaque", "viral"].includes(it.performance.band) ? "collab" : it.performance.band === "acima" ? "info" : ""}" href="#/results/${channelId}" title="Views ÷ mediana do canal (mesmo formato)">${String(it.performance.ratio.toFixed(1)).replace(".", ",")}×</a>` : ""}</div>
            ${it.published_url ? `<a class="btn sm" href="${esc(it.published_url)}" target="_blank" rel="noopener noreferrer" title="Abrir o conteúdo publicado">▶ Ver</a>` : ""}
            ${talkBtn(it)}
            ${it.can_edit === false ? "" : `<button class="btn sm ico-btn ghost" data-edit="${it.id}" title="Editar item" aria-label="Editar">${ico("pencil")}</button>
              <button class="btn sm ico-btn" data-back="${it.id}" title="Reabrir (volta para a última etapa)" aria-label="Reabrir">${ico("back")}</button>`}</li>`).join("")}</ul>`
            : `<p class="empty">Nada publicado ainda neste canal.</p>`}
        </section>
      </div>`;
    hydrateIcons(el);
    bindDrag();
  };

  function bindDrag() {
    const board = el.querySelector("#board");
    board.addEventListener("dragstart", (e) => {
      const c = e.target.closest("[data-item]");
      if (c) e.dataTransfer.setData("text/plain", c.dataset.item);
    });
    board.querySelectorAll(".col").forEach((col) => {
      col.addEventListener("dragover", (e) => { e.preventDefault(); col.classList.add("drop"); });
      col.addEventListener("dragleave", () => col.classList.remove("drop"));
      col.addEventListener("drop", async (e) => {
        e.preventDefault(); col.classList.remove("drop");
        const id = e.dataTransfer.getData("text/plain");
        if (!id) return;
        try { await api.post(`/items/${id}/move`, { stage_id: Number(col.dataset.stage) }); load(); } catch (err) { toastErr(err); }
      });
    });
  }

  await load();

  el.addEventListener("click", async (e) => {
    const t = e.target;
    const find = (id) => el._items.find((i) => i.id === Number(id));
    try {
      if (t.closest("[data-pf]")) {
        pfFilter = t.closest("[data-pf]").dataset.pf;
        sessionStorage.setItem(`studio.pf.${params[0] || ""}`, pfFilter);
        load();
      } else if (t.closest("[data-new]")) {
        const pre = /^\d+$/.test(pfFilter) ? { platform_id: Number(pfFilter) } : {};
        const ok = await formModal({ title: "Novo item de produção", fields: itemForm(ctx, pre, el._platforms), submitLabel: "Criar",
          onSubmit: (d) => api.post("/items", { ...d, channel_id: channelId }) });
        if (ok) load();
      } else if (t.closest("[data-adv]")) {
        await advanceItem(t.closest("[data-adv]").dataset.adv, ctx); load();
      } else if (t.closest("[data-back]")) {
        await api.post(`/items/${t.closest("[data-back]").dataset.back}/back`); load();
      } else if (t.closest("[data-move]")) {
        const it = find(t.closest("[data-move]").dataset.move);
        const stageId = await modal({ title: `Mover "${it.title}"`,
          body: `<p class="dim" style="margin-top:0">Escolha a etapa. Só reposiciona, sem XP.</p>`,
          actions: [...el._stages.map((st, i) => ({ label: `${i + 1}. ${st.name}`, cls: st.id === it.stage_id ? "gold" : "", value: st.id })),
            { label: "Cancelar", cls: "ghost", value: false }] });
        if (stageId && stageId !== it.stage_id) { await api.post(`/items/${it.id}/move`, { stage_id: stageId }); load(); }
      } else if (t.closest("[data-ai]")) {
        if (await stageWorkModal(Number(t.closest("[data-ai]").dataset.ai), ctx)) load();
      } else if (t.closest("[data-talk]")) {
        if (await talkModal(find(t.closest("[data-talk]").dataset.talk))) load();
      } else if (t.closest("[data-block]")) {
        if (await toggleBlock(find(t.closest("[data-block]").dataset.block))) load();
      } else if (t.closest("[data-clips]")) {
        if (await clipsModal(Number(t.closest("[data-clips]").dataset.clips))) load();
      } else if (t.closest("[data-edit]")) {
        const it = find(t.closest("[data-edit]").dataset.edit);
        const ok = await formModal({ title: "Editar item", fields: itemForm(ctx, it, el._platforms),
          extraActions: [...clipAction(it), { label: "Excluir", cls: "danger", onClick: async () => {
            if (!(await confirmBox(`Excluir "${it.title}"?`, "Excluir"))) return false;
            await api.del(`/items/${it.id}`); return true; } }],
          onSubmit: (d) => api.patch(`/items/${it.id}`, d) });
        if (ok) load();
      }
    } catch (err) { toastErr(err); }
  });
}
