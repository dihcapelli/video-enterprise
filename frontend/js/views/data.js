// Dados / KPIs: visão geral, "Foto do Dia X" (snapshot manual datado) e evolução histórica.
import { api } from "../api.js";
import { SERIES_COLORS, barChart, lineChart } from "../pixelchart.js";
import { LABELS, confirmBox, esc, fmtDate, fmtMetric, fmtNum, formModal, toast, toastErr, today } from "../ui.js";

export async function render(el, _params, ctx) {
  const cur = ctx.settings?.currency || "BRL";
  let [overview, channels, metrics] = await Promise.all([
    api.get("/kpis/overview"), api.get("/channels"), api.get("/metrics"),
  ]);
  // Escopo: "" = global | "c:ID" = time todo | "c:ID:p:PID" = plataforma do time
  const scopeOpts = () => [`<option value="">Global (operação inteira)</option>`,
    ...channels.map((c) => `<optgroup label="${esc(c.name)}"><option value="c:${c.id}">${esc(c.name)} — time todo</option>
      ${c.platforms.map((p) => `<option value="c:${c.id}:p:${p.id}">${esc(c.name)} › ${esc(p.label)}</option>`).join("")}</optgroup>`)].join("");
  const parseScope = (v) => {
    const m = /^c:(\d+)(?::p:(\d+))?$/.exec(v || "");
    return m ? { channel_id: Number(m[1]), platform_id: m[2] ? Number(m[2]) : null } : { channel_id: null, platform_id: null };
  };
  const scopeOf = (snap) => (snap.channel_id ? `c:${snap.channel_id}${snap.platform_id ? `:p:${snap.platform_id}` : ""}` : "");
  const active = () => metrics.filter((m) => m.active);
  const byKey = () => Object.fromEntries(metrics.map((m) => [m.key, m]));
  const pr = overview.production;

  el.innerHTML = `
    <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › DADOS / KPIs</div>
    <div class="page-head"><h1><i class="ico" data-ico="chart" style="width:28px;height:28px"></i> DADOS & KPIs</h1>
      <div class="row"><a class="btn" href="#/results" title="Desempenho dos vídeos no YouTube">📈 Resultados</a>
      <a class="btn gold" href="#foto" data-jump>📷 Foto do Dia X</a></div></div>

    <section class="grid cols-4">
      ${[["Canais ativos", `${pr.channels_active}/${pr.channels_total}`], ["Itens em produção", pr.items_active],
         ["Bloqueados", pr.items_blocked], ["Publicados (30d)", pr.items_done_30d], ["Tarefas abertas", pr.tasks_open],
         ["Tarefas feitas (30d)", pr.tasks_done_30d]].map(([l, v]) =>
        `<div class="panel kpi"><small>${l}</small><div class="v">${v}</div></div>`).join("")}
    </section>

    <div class="grid cols-2" style="margin-top:16px">
      <section class="panel"><h2>ENTREGAS POR SEMANA</h2>
        <div class="chart-box"><canvas id="thr"></canvas></div>
        <div class="legend"><span><i style="background:#56f0a6"></i>Itens concluídos</span><span><i style="background:#5fa8ff"></i>Tarefas</span></div>
      </section>
      <section class="panel"><h2>XP NOS ÚLTIMOS 30 DIAS</h2>
        ${Object.keys(overview.xp_30d).length ? `<ul class="list">${Object.entries(overview.xp_30d).map(([n, v]) =>
          `<li><div class="grow">${esc(n)}</div><span class="pixel up">${v} XP</span></li>`).join("")}</ul>` : `<p class="empty">—</p>`}
        <h2 style="margin-top:16px">ÚLTIMAS FOTOS POR ESCOPO</h2>
        ${overview.latest_snapshots.length ? `<ul class="list">${overview.latest_snapshots.map((s) =>
          `<li><div class="grow"><b>${esc(s.scope_label)}</b><br><small>${fmtDate(s.date)} · ${Object.keys(s.values).length} métricas</small></div>
           <small>${Object.entries(s.values).slice(0, 3).map(([k, v]) => `${esc(byKey()[k]?.label || k)}: ${fmtMetric(v, byKey()[k], cur)}`).join("<br>")}</small></li>`).join("")}</ul>`
          : `<p class="empty">Nenhuma foto registrada ainda.</p>`}
      </section>
    </div>

    <section class="panel hi" id="foto" style="margin-top:16px">
      <div class="panel-title"><h2>📷 FOTO DO DIA X</h2><small>Registre manualmente os valores observados numa data.</small></div>
      <form id="snap-form" data-nosubmit>
        <div class="form-grid">
          <div class="field"><label for="s_date">Dia X</label><input id="s_date" type="date" name="date" value="${today()}" max="${today()}" required></div>
          <div class="field"><label for="s_scope">Escopo</label><select id="s_scope" name="scope">${scopeOpts()}</select></div>
        </div>
        <div class="form-grid" id="snap-metrics"></div>
        <div class="field"><label for="s_notes">Observações do dia</label><textarea id="s_notes" name="notes" style="min-height:50px"
          placeholder="Contexto: vídeo viralizou, mudança de thumbnail, campanha..."></textarea></div>
        <div class="row"><small id="snap-status" class="dim"></small><span class="spacer"></span>
          <button class="btn primary" data-save-snap>Salvar foto</button></div>
      </form>
    </section>

    <section class="panel" style="margin-top:16px">
      <div class="panel-title"><h2>EVOLUÇÃO</h2>
        <div class="row"><select id="ev-scope" style="width:auto">${scopeOpts()}</select>
          <select id="ev-metric" style="width:auto"></select></div></div>
      <div class="chart-box"><canvas id="ev-chart"></canvas></div>
      <div class="legend" id="ev-legend"></div>
    </section>

    <section class="panel" style="margin-top:16px">
      <div class="panel-title"><h2>REGISTROS SALVOS</h2>
        <select id="hist-scope" style="width:auto"><option value="all">Todos os escopos</option>${scopeOpts()}</select></div>
      <div class="table-wrap" id="hist"></div>
    </section>

    <section class="panel" style="margin-top:16px">
      <div class="panel-title"><h2>CAMPOS DA FOTO (MÉTRICAS)</h2><button class="btn sm primary" data-new-metric>+ Métrica</button></div>
      <div id="metrics"></div>
    </section>`;

  barChart(el.querySelector("#thr"), overview.throughput.map((w) => fmtDate(w.week)), [
    { name: "Itens", color: "#56f0a6", values: overview.throughput.map((w) => w.items) },
    { name: "Tarefas", color: "#5fa8ff", values: overview.throughput.map((w) => w.tasks) },
  ]);

  // ---------- Foto do Dia X ----------
  const form = el.querySelector("#snap-form");
  const f = (n) => form.querySelector(`[name="${n}"]`);
  const renderMetricInputs = (values = {}) => {
    el.querySelector("#snap-metrics").innerHTML = active().map((m) => `<div class="field">
      <label for="m_${m.key}">${esc(m.label)}${m.unit ? ` (${esc(m.unit)})` : ""}</label>
      <input id="m_${m.key}" type="number" step="any" name="m_${m.key}" value="${values[m.key] ?? ""}" placeholder="—"></div>`).join("")
      || `<p class="empty">Ative ou crie métricas abaixo.</p>`;
  };
  const loadExisting = async () => {
    const sc = parseScope(f("scope").value);
    const rows = await api.get("/snapshots", sc.channel_id
      ? { channel_id: sc.channel_id, platform_id: sc.platform_id || undefined, exact: true, start: f("date").value, end: f("date").value }
      : { scope: "global", start: f("date").value, end: f("date").value });
    const s = rows[0];
    renderMetricInputs(s?.values);
    f("notes").value = s?.notes || "";
    el.querySelector("#snap-status").textContent = s
      ? `Já existe uma foto para este dia/escopo (salvar substitui).` : "Nova foto.";
  };
  form.addEventListener("change", (e) => { if (e.target.name === "date" || e.target.name === "scope") loadExisting().catch(toastErr); });
  form.querySelector("[data-save-snap]").addEventListener("click", async () => {
    try {
      const values = {};
      for (const m of active()) {
        const v = f(`m_${m.key}`)?.value;
        if (v !== undefined && v !== "") values[m.key] = Number(v);
      }
      const scope = f("scope").value;
      const sc = parseScope(scope);
      const s = await api.post("/snapshots", { date: f("date").value, channel_id: sc.channel_id,
        platform_id: sc.platform_id, values, notes: f("notes").value });
      toast(`Foto de ${fmtDate(s.date)} salva · ${esc(s.scope_label)}`, "xp");
      el.querySelector("#ev-scope").value = scope;
      await Promise.all([loadExisting(), loadEvolution(), loadHist()]);
    } catch (err) { toastErr(err); }
  });

  // ---------- evolução ----------
  const evScope = el.querySelector("#ev-scope"), evMetric = el.querySelector("#ev-metric");
  const fillMetricSelect = () => {
    const prev = evMetric.value;
    evMetric.innerHTML = `<option value="__all">Todas (normalizado 0–100)</option>` +
      metrics.map((m) => `<option value="${m.key}">${esc(m.label)}</option>`).join("");
    evMetric.value = prev && [...evMetric.options].some((o) => o.value === prev) ? prev : (metrics[0]?.key || "__all");
  };
  const loadEvolution = async () => {
    const sc = parseScope(evScope.value);
    const data = await api.get("/snapshots/series", { channel_id: sc.channel_id || undefined, platform_id: sc.platform_id || undefined });
    const labels = data.points.map((p) => fmtDate(p.date));
    let series;
    if (evMetric.value === "__all") {
      series = data.metrics.map((m, i) => {
        const vals = data.points.map((p) => p[m.key] ?? null);
        const nums = vals.filter((v) => v !== null);
        const lo = Math.min(...nums), hi = Math.max(...nums);
        return { name: m.label, color: SERIES_COLORS[i % SERIES_COLORS.length],
          values: vals.map((v) => (v === null ? null : hi === lo ? 50 : ((v - lo) / (hi - lo)) * 100)) };
      }).filter((s) => s.values.some((v) => v !== null));
    } else {
      const m = metrics.find((x) => x.key === evMetric.value);
      series = [{ name: m?.label || evMetric.value, color: SERIES_COLORS[0], values: data.points.map((p) => p[evMetric.value] ?? null) }];
    }
    lineChart(el.querySelector("#ev-chart"), labels, series);
    el.querySelector("#ev-legend").innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("");
  };
  evScope.addEventListener("change", () => loadEvolution().catch(toastErr));
  evMetric.addEventListener("change", () => loadEvolution().catch(toastErr));

  // ---------- histórico ----------
  const histScope = el.querySelector("#hist-scope");
  const loadHist = async () => {
    const v = histScope.value;
    const sc = parseScope(v);
    const rows = await api.get("/snapshots", v === "all" ? {} : sc.channel_id
      ? { channel_id: sc.channel_id, platform_id: sc.platform_id || undefined, exact: true } : { scope: "global" });
    const cols = metrics.filter((m) => m.active || rows.some((r) => m.key in r.values));
    el.querySelector("#hist").innerHTML = rows.length ? `<table><thead><tr><th>Dia X</th><th>Escopo</th>
      ${cols.map((m) => `<th class="num">${esc(m.label)}</th>`).join("")}<th>Obs.</th><th></th></tr></thead><tbody>
      ${rows.map((r) => `<tr><td>${fmtDate(r.date)}</td><td>${esc(r.scope_label)}</td>
        ${cols.map((m) => {
          const d = r.deltas[m.key];
          return `<td class="num">${fmtMetric(r.values[m.key], m, cur)}${d ? `<br><small class="${d > 0 ? "up" : "down"}">${d > 0 ? "▲" : "▼"} ${fmtNum(Math.abs(d))}</small>` : ""}</td>`;
        }).join("")}
        <td><small>${esc(r.notes)}</small></td>
        <td class="num"><button class="btn sm" data-load-snap="${r.id}" title="Abrir no formulário">✎</button>
          <button class="btn sm danger" data-del-snap="${r.id}" aria-label="Excluir">✕</button></td></tr>`).join("")}
      </tbody></table>` : `<p class="empty">Nenhum registro.</p>`;
    el._hist = rows;
  };
  histScope.addEventListener("change", () => loadHist().catch(toastErr));

  // ---------- métricas ----------
  const loadMetrics = async () => {
    metrics = await api.get("/metrics");
    el.querySelector("#metrics").innerHTML = `<ul class="list">${metrics.map((m) => `<li>
      <label class="check" style="margin:0"><input type="checkbox" data-toggle-metric="${m.id}" ${m.active ? "checked" : ""}></label>
      <div class="grow"><b>${esc(m.label)}</b> <small class="dim">${esc(m.key)} · ${esc(LABELS.kind[m.kind])}${m.unit ? " · " + esc(m.unit) : ""}</small></div>
      <button class="btn sm ghost" data-edit-metric="${m.id}">✎</button></li>`).join("")}</ul>
      <p class="dim" style="font-size:17px">Desmarcar oculta o campo no formulário sem apagar o histórico.</p>`;
    fillMetricSelect();
  };
  const metricFields = (m = {}) => [
    ...(m.id ? [] : [{ name: "key", label: "Chave (a-z, 0-9, _)", required: true, placeholder: "ex.: ctr", maxlength: 40, pattern: "[a-z0-9_]+", patternHint: "Só letras minúsculas sem acento, números e _ (ex.: ctr_medio)" }]),
    { name: "label", label: "Nome exibido", value: m.label, required: true },
    { name: "kind", label: "Tipo", type: "select", value: m.kind || "number", options: Object.entries(LABELS.kind) },
    { name: "unit", label: "Unidade", value: m.unit, emptyAs: "" },
  ];
  el.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-jump]")) { e.preventDefault(); el.querySelector("#foto").scrollIntoView({ behavior: "smooth" }); }
      if (e.target.closest("[data-new-metric]")) {
        const ok = await formModal({ title: "Nova métrica", fields: metricFields(), submitLabel: "Criar",
          onSubmit: (d) => api.post("/metrics", d) });
        if (ok) { await loadMetrics(); await loadExisting(); }
      }
      const em = e.target.closest("[data-edit-metric]");
      if (em) {
        const m = metrics.find((x) => x.id === Number(em.dataset.editMetric));
        const ok = await formModal({ title: `Métrica: ${m.label}`, fields: metricFields(m),
          extraActions: [{ label: "Excluir", cls: "danger", onClick: async () => {
            if (!(await confirmBox("Excluir a métrica e TODOS os valores registrados dela?", "Excluir"))) return false;
            await api.del(`/metrics/${m.id}`); return true; } }],
          onSubmit: (d) => api.patch(`/metrics/${m.id}`, d) });
        if (ok) { await loadMetrics(); await Promise.all([loadExisting(), loadHist(), loadEvolution()]); }
      }
      const ld = e.target.closest("[data-load-snap]");
      if (ld) {
        const s = el._hist.find((x) => x.id === Number(ld.dataset.loadSnap));
        f("date").value = s.date; f("scope").value = scopeOf(s);
        await loadExisting();
        el.querySelector("#foto").scrollIntoView({ behavior: "smooth" });
      }
      const ds = e.target.closest("[data-del-snap]");
      if (ds && await confirmBox("Excluir esta foto?", "Excluir")) {
        await api.del(`/snapshots/${ds.dataset.delSnap}`);
        await Promise.all([loadHist(), loadEvolution(), loadExisting()]);
      }
    } catch (err) { toastErr(err); }
  });
  el.addEventListener("change", async (e) => {
    const t = e.target.closest("[data-toggle-metric]");
    if (!t) return;
    try {
      await api.patch(`/metrics/${t.dataset.toggleMetric}`, { active: t.checked });
      await loadMetrics(); await loadExisting();
    } catch (err) { toastErr(err); }
  });

  await loadMetrics();
  await Promise.all([loadExisting(), loadEvolution(), loadHist()]);
}
