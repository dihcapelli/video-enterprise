// Sala do Diretor: hub central com progresso, menu transversal, pendências e avisos.
import { api } from "../api.js";
import { directorSvg } from "../avatar.js";
import { characterModal } from "./office.js";
import { esc, fmtDate, fmtDateTime, levelBar, prioBadge, toastErr } from "../ui.js";
import { noticeRow, openNotice } from "./mail.js";
import { advanceItem, alertsList, bindTasks, itemAlertsHtml, newTask, taskRow } from "./shared.js";

export async function render(el, _p, ctx) {
  const me = ctx.me;
  const load = async () => {
    const [r, mail] = await Promise.all([api.get(`/directors/${me.id}/room`),
      api.get("/notifications", { unread: true, limit: 5 }).catch(() => ({ items: [], unread: 0 }))]);
    const lv = r.director.level;
    el.innerHTML = `
      <div class="crumbs">SALA ${r.director.slot} · ${esc(r.director.title).toUpperCase()}</div>
      <section class="panel hi room-hero">
        <div class="room-av"><div class="sprite">${directorSvg(r.director)}</div>
          <button class="btn sm" data-edit-char>✎ Personagem</button></div>
        <div>
          <h1>Sala de ${esc(r.director.name)}</h1>
          <div class="row"><span class="pixel" style="color:var(--gold)">LEVEL ${lv.level}</span>
            <div style="flex:1;max-width:340px">${levelBar(lv, "gold")}</div>
            <small>${lv.xp} XP total · faltam ${lv.next_level_xp - lv.xp} p/ Lv ${lv.level + 1}</small></div>
          <div class="stats">
            <div class="stat red"><small>Críticos</small><b>${r.alert_counts.critical}</b></div>
            <div class="stat orange"><small>Atenção</small><b>${r.alert_counts.warning}</b></div>
            <div class="stat blue"><small>Tarefas</small><b>${r.my_tasks.length}</b></div>
            <div class="stat green"><small>Em produção</small><b>${r.my_items.length}</b></div>
            <div class="stat"><small>Meus canais</small><b>${r.my_channels.length}</b></div>
          </div>
        </div>
      </section>

      <section class="panel" style="margin-top:16px">
        <h2>MENU DA DIRETORIA</h2>
        <nav class="menu-grid">
          ${r.modules.map((m) => `<a class="menu-tile" href="${m.route}">
            <i class="ico" data-ico="${m.icon === "chart" ? "chart" : m.icon}"></i><b>${esc(m.label)}</b><small class="dim">${esc(m.desc)}</small></a>`).join("")}
        </nav>
      </section>

      <div class="grid cols-2" style="margin-top:16px">
        <section class="panel" id="my-mail">
          <div class="panel-title"><h2>CORREIO${mail.unread ? ` <span class="badge count">${mail.unread}</span>` : ""}</h2><a class="btn sm ghost" href="#/mail">Abrir correio</a></div>
          ${mail.items.length ? `<ul class="list notices">${mail.items.map((n) => noticeRow(n, { compact: true })).join("")}</ul>`
            : `<p class="empty">Nenhum aviso novo. 📭</p>`}
        </section>
        <section class="panel">
          <div class="panel-title"><h2>ALERTAS DE PRAZO</h2><a class="btn sm ghost" href="#/production">Ver produção</a></div>
          ${alertsList(r.alerts)}
        </section>
        <section class="panel" id="my-tasks">
          <div class="panel-title"><h2>MINHAS TAREFAS</h2><button class="btn sm primary" data-new-task>+ Tarefa</button></div>
          ${r.my_tasks.length ? `<ul class="list">${r.my_tasks.map((t) => taskRow(t, ctx, { showModule: true })).join("")}</ul>`
            : `<p class="empty">Sem tarefas abertas.</p>`}
        </section>
        <section class="panel" id="my-items">
          <div class="panel-title"><h2>MEUS ITENS EM PRODUÇÃO</h2></div>
          ${r.my_items.length ? `<ul class="list">${r.my_items.map((i) => `<li>
            <button class="btn sm primary" data-adv="${i.id}" ${i.blocked ? "disabled" : ""} title="Concluir etapa">▶</button>
            <div class="grow"><a class="title" href="#/production/${i.channel_id}">${esc(i.title)}</a>
              <small>${i.due_date ? "prazo " + fmtDate(i.due_date) : "sem prazo"}</small>${itemAlertsHtml(i.alerts)}</div>
            ${prioBadge(i.priority)}</li>`).join("")}</ul>`
            : `<p class="empty">Nenhum item sob sua responsabilidade.</p>`}
        </section>
        <section class="panel">
          <h2>HISTÓRICO DE XP</h2>
          ${r.xp_history.length ? `<ul class="list">${r.xp_history.map((x) => `<li>
            <span class="pixel ${x.amount >= 0 ? "up" : "down"}">${x.amount >= 0 ? "+" : ""}${x.amount}</span>
            <div class="grow"><div class="title">${esc(x.description)}</div><small>${fmtDateTime(x.created_at)}</small></div></li>`).join("")}</ul>`
            : `<p class="empty">Conclua tarefas e etapas para ganhar XP.</p>`}
        </section>
      </div>`;
    el._tasks = r.my_tasks;
  };
  await load();

  bindTasks(el, ctx, () => el._tasks, () => load().then(() => ctx.refreshHud()));
  el.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-edit-char]")) {
        if (await characterModal(ctx, ctx.me)) load();
      }
      if (e.target.closest("[data-new-task]")) {
        if (await newTask(ctx, { director_id: me.id })) load();
      }
      const li = e.target.closest("[data-notice]");
      if (li) { if (await openNotice(li, ctx)) load(); return; }
      const adv = e.target.closest("[data-adv]");
      if (adv) { await advanceItem(adv.dataset.adv, ctx); load(); }
    } catch (err) { toastErr(err); }
  });
}
