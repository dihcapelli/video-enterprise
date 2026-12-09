// Módulos transversais da Sala do Diretor: Financeiro, Marketing, Operações.
import { api } from "../api.js";
import { barChart } from "../pixelchart.js";
import { confirmBox, esc, fmtDate, fmtMoney, formModal, toastErr, today } from "../ui.js";
import { bindTasks, newTask, taskRow } from "./shared.js";

const META = {
  finance: { title: "FINANCEIRO", icon: "coin", desc: "Receitas, custos, saldo e pendências financeiras." },
  marketing: { title: "MARKETING", icon: "mega", desc: "Campanhas, parcerias, divulgação e calendário de ações." },
  ops: { title: "OPERAÇÕES / GERAL", icon: "gear", desc: "Processos, equipe, ferramentas e rotinas gerais." },
  data: { title: "DADOS", icon: "chart", desc: "" },
};

export async function render(el, params, ctx) {
  const key = META[params[0]] ? params[0] : "ops";
  if (key === "data") return ctx.go("#/data");
  const meta = META[key];
  const channels = await api.get("/channels");
  const cur = ctx.settings?.currency || "BRL";

  el.innerHTML = `
    <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › ${meta.title}</div>
    <div class="page-head"><h1><i class="ico" data-ico="${meta.icon}" style="width:28px;height:28px"></i> ${meta.title}</h1>
      <button class="btn primary" data-new-task>+ Tarefa</button></div>
    <p class="dim">${meta.desc}</p>
    ${key === "finance" ? `<div id="fin"></div>` : ""}
    <div class="grid cols-2" style="margin-top:16px">
      <section class="panel" id="tasks"></section>
      <section class="panel" id="notes"></section>
    </div>`;

  // ---- tarefas ----
  let tasks = [];
  const tasksEl = el.querySelector("#tasks");
  const loadTasks = async () => {
    tasks = await api.get("/tasks", { module: key });
    const open = tasks.filter((t) => t.status === "open"), done = tasks.filter((t) => t.status === "done").slice(0, 8);
    tasksEl.innerHTML = `<h2>TAREFAS (${open.length} ABERTAS)</h2>
      ${open.length ? `<ul class="list">${open.map((t) => taskRow(t, ctx)).join("")}</ul>` : `<p class="empty">Nenhuma tarefa aberta.</p>`}
      ${done.length ? `<h3 style="margin-top:14px">Concluídas recentes</h3><ul class="list">${done.map((t) => taskRow(t, ctx)).join("")}</ul>` : ""}`;
  };
  bindTasks(tasksEl, ctx, () => tasks, loadTasks, channels);

  // ---- notas ----
  const notesEl = el.querySelector("#notes");
  const loadNotes = async () => {
    const notes = await api.get("/notes", { module: key });
    notesEl.innerHTML = `<h2>QUADRO DE NOTAS</h2>
      <form class="stack" id="note-form" onsubmit="return false">
        <textarea name="content" placeholder="Anotação, decisão, link útil..." style="min-height:60px"></textarea>
        <div class="row"><label class="check"><input type="checkbox" name="pinned"> fixar</label><span class="spacer"></span>
          <button class="btn sm primary" data-add-note>Adicionar</button></div>
      </form>
      ${notes.length ? `<ul class="list" style="margin-top:8px">${notes.map((n) => `<li>
        <div class="grow"><div style="white-space:pre-wrap">${n.pinned ? "📌 " : ""}${esc(n.content)}</div>
        <small>${n.director_id ? esc(ctx.directorName(n.director_id)) + " · " : ""}${fmtDate(n.created_at)}</small></div>
        <button class="btn sm ghost" data-del-note="${n.id}" aria-label="Excluir nota">✕</button></li>`).join("")}</ul>` : `<p class="empty">Sem notas.</p>`}`;
  };
  notesEl.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-add-note]")) {
        const f = notesEl.querySelector("#note-form");
        const content = f.querySelector("[name=content]").value.trim();
        if (!content) return;
        await api.post("/notes", { module: key, content, pinned: f.querySelector("[name=pinned]").checked });
        loadNotes();
      }
      const del = e.target.closest("[data-del-note]");
      if (del) { await api.del(`/notes/${del.dataset.delNote}`); loadNotes(); }
    } catch (err) { toastErr(err); }
  });

  // ---- financeiro ----
  const finEl = el.querySelector("#fin");
  const now = new Date();
  let period = { start: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-01`, end: "" };
  let entries = [];
  const entryFields = (en = {}) => [
    { name: "date", label: "Data", type: "date", value: en.date || today(), required: true },
    { name: "kind", label: "Tipo", type: "select", value: en.kind || "income", options: [["income", "Receita"], ["expense", "Despesa"]] },
    { name: "amount", label: `Valor (${cur})`, type: "number", step: "0.01", min: 0, value: en.amount, required: true },
    { name: "category", label: "Categoria", value: en.category || "", emptyAs: "geral",
      list: ["adsense", "patrocínio", "afiliados", "edição", "roteiro", "narração", "ferramentas", "anúncios", "impostos"] },
    { name: "channel_id", label: "Canal (opcional)", type: "select", numeric: true, value: en.channel_id ?? "",
      options: [["", "— geral —"], ...channels.map((c) => [c.id, c.name])] },
    { name: "description", label: "Descrição", value: en.description, emptyAs: "", full: true },
  ];
  const loadFin = async () => {
    if (!finEl) return;
    const [sum, all, list] = await Promise.all([
      api.get("/finance/summary", period), api.get("/finance/summary"), api.get("/finance/entries", period),
    ]);
    entries = list;
    const chName = Object.fromEntries(channels.map((c) => [c.id, c.name]));
    finEl.innerHTML = `
      <section class="panel">
        <div class="panel-title"><h2>RESUMO DO PERÍODO</h2>
          <form class="row" id="period" onsubmit="return false">
            <input type="date" name="start" value="${period.start}" aria-label="De" style="width:auto">
            <input type="date" name="end" value="${period.end}" aria-label="Até" style="width:auto">
            <button class="btn sm primary" data-entry>+ Lançamento</button>
          </form></div>
        <div class="grid cols-3">
          <div class="kpi"><small>Receitas</small><div class="v up">${fmtMoney(sum.income, cur)}</div></div>
          <div class="kpi"><small>Despesas</small><div class="v down">${fmtMoney(sum.expense, cur)}</div></div>
          <div class="kpi"><small>Saldo</small><div class="v ${sum.balance >= 0 ? "up" : "down"}">${fmtMoney(sum.balance, cur)}</div></div>
        </div>
      </section>
      <div class="grid cols-2" style="margin-top:16px">
        <section class="panel"><h2>EVOLUÇÃO MENSAL (GERAL)</h2>
          <div class="chart-box"><canvas id="fin-chart"></canvas></div>
          <div class="legend"><span><i style="background:#56f0a6"></i>Receitas</span><span><i style="background:#ff5e6c"></i>Despesas</span></div></section>
        <section class="panel"><h2>POR CATEGORIA / CANAL</h2>
          <div class="table-wrap"><table><thead><tr><th>Categoria</th><th>Tipo</th><th class="num">Valor</th></tr></thead><tbody>
          ${sum.by_category.map((r) => `<tr><td>${esc(r.category)}</td><td>${r.kind === "income" ? "Receita" : "Despesa"}</td>
            <td class="num ${r.kind === "income" ? "up" : "down"}">${fmtMoney(r.amount, cur)}</td></tr>`).join("") || `<tr><td colspan="3" class="empty">—</td></tr>`}
          </tbody></table>
          <table style="margin-top:10px"><thead><tr><th>Canal</th><th class="num">Saldo</th></tr></thead><tbody>
          ${sum.by_channel.map((r) => `<tr><td>${esc(r.channel)}</td><td class="num ${r.balance >= 0 ? "up" : "down"}">${fmtMoney(r.balance, cur)}</td></tr>`).join("") || `<tr><td colspan="2" class="empty">—</td></tr>`}
          </tbody></table></div></section>
      </div>
      <section class="panel" style="margin-top:16px"><h2>LANÇAMENTOS</h2>
        <div class="table-wrap"><table><thead><tr><th>Data</th><th>Descrição</th><th>Categoria</th><th>Canal</th><th class="num">Valor</th><th></th></tr></thead><tbody>
        ${entries.map((en) => `<tr><td>${fmtDate(en.date)}</td><td>${esc(en.description)}</td><td>${esc(en.category)}</td>
          <td>${esc(chName[en.channel_id] || "—")}</td>
          <td class="num ${en.kind === "income" ? "up" : "down"}">${en.kind === "income" ? "+" : "−"}${fmtMoney(en.amount, cur)}</td>
          <td class="num"><button class="btn sm ghost" data-edit-entry="${en.id}" aria-label="Editar">✎</button></td></tr>`).join("")
          || `<tr><td colspan="6" class="empty">Nenhum lançamento no período.</td></tr>`}
        </tbody></table></div></section>`;
    const months = all.by_month.slice(-8);
    barChart(finEl.querySelector("#fin-chart"), months.map((m) => m.month.slice(5) + "/" + m.month.slice(2, 4)), [
      { name: "Receitas", color: "#56f0a6", values: months.map((m) => m.income) },
      { name: "Despesas", color: "#ff5e6c", values: months.map((m) => m.expense) },
    ]);
  };
  if (finEl) {
    finEl.addEventListener("change", (e) => {
      if (!e.target.closest("#period")) return;
      period = { start: finEl.querySelector("[name=start]").value, end: finEl.querySelector("[name=end]").value };
      loadFin().catch(toastErr);
    });
    finEl.addEventListener("click", async (e) => {
      try {
        if (e.target.closest("[data-entry]")) {
          const ok = await formModal({ title: "Novo lançamento", fields: entryFields(), submitLabel: "Lançar",
            onSubmit: (d) => api.post("/finance/entries", d) });
          if (ok) loadFin();
        }
        const ed = e.target.closest("[data-edit-entry]");
        if (ed) {
          const en = entries.find((x) => x.id === Number(ed.dataset.editEntry));
          const ok = await formModal({ title: "Editar lançamento", fields: entryFields(en),
            extraActions: [{ label: "Excluir", cls: "danger", onClick: async () => {
              if (!(await confirmBox("Excluir lançamento?", "Excluir"))) return false;
              await api.del(`/finance/entries/${en.id}`); return true; } }],
            onSubmit: (d) => api.put(`/finance/entries/${en.id}`, d) });
          if (ok) loadFin();
        }
      } catch (err) { toastErr(err); }
    });
  }

  el.querySelector("[data-new-task]").addEventListener("click", async () => {
    if (await newTask(ctx, { module: key }, channels)) loadTasks();
  });
  await Promise.all([loadTasks(), loadNotes(), loadFin()]);
}
