// Calendário editorial: o que foi ao ar, o que está planejado (com risco) e a constância por plataforma.
import { api } from "../api.js";
import { esc, fmtDate, formModal, hydrateIcons, toastErr, today } from "../ui.js";
import { directorOptions } from "./shared.js";
import { editItemModal, newItemModal } from "./production.js";

const WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
  "outubro", "novembro", "dezembro"];
const RISK = { ok: "no prazo", risk: "em risco", late: "atrasado" };
const MAX_PER_DAY = 4;

// Datas como "AAAA-MM-DD" em UTC: somar dias sem depender do fuso do aparelho.
const parse = (s) => new Date(`${s}T00:00:00Z`);
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (s, n) => { const d = parse(s); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const weekStart = (s) => addDays(s, -((parse(s).getUTCDay() + 6) % 7));
const monthStart = (s) => `${s.slice(0, 7)}-01`;
const addMonths = (s, n) => { const d = parse(monthStart(s)); d.setUTCMonth(d.getUTCMonth() + n); return iso(d); };

function range(mode, anchor) {
  if (mode === "week") { const a = weekStart(anchor); return [a, addDays(a, 6)]; }
  const first = monthStart(anchor);
  const last = addDays(addMonths(first, 1), -1);
  return [weekStart(first), addDays(weekStart(last), 6)];
}

function title(mode, anchor, start, end) {
  if (mode === "week") return `Semana de ${fmtDate(start)} a ${fmtDate(end)}`;
  const d = parse(anchor);
  return `${MONTHS[d.getUTCMonth()]} de ${d.getUTCFullYear()}`;
}

function evHtml(e) {
  const cls = e.kind === "published" ? "pub" : e.kind === "planned" ? `plan ${e.risk || "ok"}` : "due";
  const icon = e.kind === "published" ? "✅" : e.kind === "planned" ? "📅" : "⏳";
  const what = e.kind === "published" ? "publicado" : e.kind === "planned" ? `planejado · ${RISK[e.risk] || ""}` : "prazo de produção";
  const where = [e.channel, e.platform].filter(Boolean).join(" · ");
  const extra = e.kind === "published" ? "" : e.stage ? ` · etapa: ${e.stage}` : "";
  return `<button class="cal-ev ${cls}" data-item="${e.item_id}"
    title="${esc(`${e.title} — ${what}${extra}. ${where}${e.director ? ` · ${e.director}` : ""}`)}">
    <span aria-hidden="true">${icon}</span> <span class="cal-ev-t">${esc(e.title)}</span>
    <small>${esc(where)}</small></button>`;
}

function gridHtml(data, mode, anchor, expanded) {
  const byDay = {};
  for (const e of data.events) (byDay[e.date] ||= []).push(e);
  const month = anchor.slice(0, 7);
  const cells = [];
  for (let d = data.start; d <= data.end; d = addDays(d, 1)) {
    const evs = byDay[d] || [];
    const out = mode === "month" && d.slice(0, 7) !== month;
    const limit = mode === "week" || expanded.has(d) ? evs.length : MAX_PER_DAY;
    const wd = WEEKDAYS[(parse(d).getUTCDay() + 6) % 7];
    cells.push(`<div class="cal-day${out ? " out" : ""}${d === data.today ? " today" : ""}${evs.length ? "" : " empty"}" data-day="${d}">
      <div class="cal-dn"><span class="cal-wd">${wd}</span> ${Number(d.slice(8))}${d.slice(5, 7) !== month || mode === "week" ? `/${d.slice(5, 7)}` : ""}</div>
      ${evs.slice(0, limit).map(evHtml).join("")}
      ${evs.length > limit ? `<button class="btn sm ghost cal-more" data-more="${d}">+${evs.length - limit}</button>` : ""}
    </div>`);
  }
  return `<div class="cal-grid ${mode}">
    ${WEEKDAYS.map((w) => `<div class="cal-head">${w}</div>`).join("")}
    ${cells.join("")}</div>`;
}

function constancyHtml(rows, today) {
  if (!rows.length) {
    return `<p class="empty">Nenhuma plataforma com meta. Defina "Meta: publicações por semana" na plataforma do time
      (Canais → time → ✎ na plataforma) para acompanhar a constância aqui.</p>`;
  }
  const weeks = rows[0].weeks.map((w) => w.week);
  return `<div class="table-wrap"><table class="cal-const">
    <thead><tr><th>Time · plataforma</th><th>Meta</th>${weeks.map((w) => `<th>${fmtDate(w).slice(0, 5)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr><td>${esc(r.channel)} · ${esc(r.platform)}</td><td>${r.target}/sem</td>
      ${r.weeks.map((w) => {
        const cur = !w.past && w.week <= today;
        const st = w.gap ? (w.past ? "gap" : "warn") : "ok";
        const tip = `${w.published} publicado(s)${w.planned ? ` + ${w.planned} planejado(s)` : ""} de ${r.target}`;
        return `<td><span class="cal-k ${st}${cur ? " cur" : ""}" title="${esc(tip)}">${w.published}${w.planned ? `<small>+${w.planned}</small>` : ""}/${r.target}</span></td>`;
      }).join("")}</tr>`).join("")}</tbody></table></div>
    <p class="dim" style="font-size:17px">Semana passada abaixo da meta = <span class="cal-k gap">buraco</span> ·
      semana atual/futura que ainda não fecha a meta com os planejados = <span class="cal-k warn">atenção</span>.</p>`;
}

export async function render(el, params, ctx) {
  const store = (k, v) => { try { sessionStorage.setItem(`studio.cal.${k}`, v); } catch { /* sem armazenamento */ } };
  const load = (k, d) => { try { return sessionStorage.getItem(`studio.cal.${k}`) || d; } catch { return d; } };
  const channels = await api.get("/channels");
  let mode = load("mode", "month");
  let anchor = load("anchor", "");
  let showDue = load("due", "0") === "1";
  let f = { channel_id: load("channel", ""), platform_id: load("platform", ""), director_id: load("director", "") };
  let data = null;
  const expanded = new Set();

  const platformsOf = (cid) => channels.find((c) => String(c.id) === String(cid))?.platforms || [];
  const opt = (v, label, cur) => `<option value="${esc(v)}"${String(v) === String(cur) ? " selected" : ""}>${esc(label)}</option>`;

  const draw = () => {
    const events = data.events.filter((e) => showDue || e.kind !== "due");
    const counts = { published: 0, planned: 0, risk: 0 };
    for (const e of data.events) {
      if (e.kind === "published") counts.published++;
      if (e.kind === "planned") { counts.planned++; if (e.risk !== "ok") counts.risk++; }
    }
    el.innerHTML = `
      <div class="page-head">
        <h1>CALENDÁRIO</h1>
        <div class="row" style="gap:6px">
          <a class="btn ghost" href="#/production"><i class="ico" data-ico="film" aria-hidden="true"></i>Produção</a>
          <a class="btn ghost" href="#/package"><i class="ico" data-ico="box" aria-hidden="true"></i>Aprovados</a>
          <button class="btn primary" data-new>+ Novo item</button>
        </div>
      </div>
      <section class="panel">
        <div class="cal-bar">
          <div class="row" style="gap:6px">
            <button class="btn sm" data-nav="-1" aria-label="Anterior">◀</button>
            <button class="btn sm ghost" data-nav="0">Hoje</button>
            <button class="btn sm" data-nav="1" aria-label="Próximo">▶</button>
            <h2 class="cal-title">${esc(title(mode, anchor, data.start, data.end))}</h2>
          </div>
          <div class="chips" role="group" aria-label="Visão" style="margin:0">
            <button class="chip ${mode === "month" ? "on" : ""}" data-mode="month">Mês</button>
            <button class="chip ${mode === "week" ? "on" : ""}" data-mode="week">Semana</button>
          </div>
        </div>
        <div class="cal-filters">
          <div class="field"><label for="cal-ch">Time</label><select id="cal-ch" data-f="channel_id">${opt("", "Todos", f.channel_id)}${channels.map((c) => opt(c.id, c.name, f.channel_id)).join("")}</select></div>
          <div class="field"><label for="cal-pf">Plataforma</label><select id="cal-pf" data-f="platform_id" ${f.channel_id ? "" : "disabled"}>${opt("", "Todas", f.platform_id)}${platformsOf(f.channel_id).map((p) => opt(p.id, p.label, f.platform_id)).join("")}</select></div>
          <div class="field"><label for="cal-dir">Responsável</label><select id="cal-dir" data-f="director_id">${directorOptions(ctx, "Todos").map(([v, l]) => opt(v, l, f.director_id)).join("")}</select></div>
          <label class="cal-check"><input type="checkbox" data-due ${showDue ? "checked" : ""}> Mostrar prazos de produção</label>
        </div>
        <p class="cal-legend">
          <span class="cal-ev pub static">✅ publicado</span>
          <span class="cal-ev plan ok static">📅 planejado</span>
          <span class="cal-ev plan risk static">📅 em risco</span>
          <span class="cal-ev plan late static">📅 atrasado</span>
          ${showDue ? `<span class="cal-ev due static">⏳ prazo</span>` : ""}
          <span class="dim">· ${counts.published} no ar · ${counts.planned} planejado(s)${counts.risk ? ` · <b class="down">${counts.risk} em risco/atrasado(s)</b>` : ""}</span>
        </p>
        ${gridHtml({ ...data, events }, mode, anchor, expanded)}
        <p class="dim" style="font-size:17px;margin-bottom:0">Clique num item para editar (campo "Publicar em") ou num dia vazio para criar um item já com a data.</p>
      </section>
      <section class="panel">
        <h2>CONSTÂNCIA POR PLATAFORMA</h2>
        ${constancyHtml(data.constancy, data.today)}
      </section>`;
    hydrateIcons(el);
  };

  const fetchData = async () => {
    if (!anchor) anchor = today();
    const [start, end] = range(mode, anchor);
    data = await api.get("/calendar", { start, end, ...f });
    draw();
  };

  const createOn = async (day) => {
    let cid = f.channel_id ? Number(f.channel_id) : null;
    const editable = channels.filter((c) => c.can_edit !== false);
    if (!cid) {
      if (!editable.length) throw new Error("Você não edita nenhum time.");
      const pick = await formModal({ title: "Novo item: escolha o time", submitLabel: "Continuar",
        fields: [{ name: "channel_id", label: "Time", type: "select", numeric: true, required: true,
          options: editable.map((c) => [c.id, c.name]), value: editable[0].id }],
        onSubmit: (d) => d });
      if (!pick) return false;
      cid = pick.channel_id;
    }
    return newItemModal(ctx, cid, { planned_publish_date: day, platform_id: f.platform_id ? Number(f.platform_id) : null });
  };

  el.addEventListener("change", async (e) => {
    try {
      const t = e.target;
      if (t.matches("[data-f]")) {
        f[t.dataset.f] = t.value;
        if (t.dataset.f === "channel_id") f.platform_id = "";
        store("channel", f.channel_id); store("platform", f.platform_id); store("director", f.director_id);
        await fetchData();
      } else if (t.matches("[data-due]")) {
        showDue = t.checked; store("due", showDue ? "1" : "0"); draw();
      }
    } catch (err) { toastErr(err); }
  });

  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      const nav = t.closest("[data-nav]");
      if (nav) {
        const step = Number(nav.dataset.nav);
        anchor = step === 0 ? data.today : mode === "week" ? addDays(anchor, 7 * step) : addMonths(anchor, step);
        store("anchor", step === 0 ? "" : anchor);
        expanded.clear();
        await fetchData();
      } else if (t.closest("[data-mode]")) {
        mode = t.closest("[data-mode]").dataset.mode; store("mode", mode); await fetchData();
      } else if (t.closest("[data-more]")) {
        expanded.add(t.closest("[data-more]").dataset.more); draw();
      } else if (t.closest("[data-item]")) {
        if (await editItemModal(ctx, Number(t.closest("[data-item]").dataset.item))) await fetchData();
      } else if (t.closest("[data-new]")) {
        if (await createOn(data.today)) await fetchData();
      } else if (t.closest("[data-day]") && !t.closest("button")) {
        if (await createOn(t.closest("[data-day]").dataset.day)) await fetchData();
      }
    } catch (err) { toastErr(err); }
  });

  await fetchData();
}
