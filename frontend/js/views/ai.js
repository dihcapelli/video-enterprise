// TI & IA: hub de robôs, agentes de IA, scripts e automações.
// Lista com filtros, modelos prontos, editor por tipo de execução, execução manual e histórico.
import { api } from "../api.js";
import { LABELS, confirmBox, esc, fmtDateTime, modal, toast, toastErr } from "../ui.js";
import { aiTabs, specFieldsHtml, stepsHtml } from "./ai_workers.js";

const EFFORTS = ["low", "medium", "high", "xhigh", "max"];
const MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"];
const OUTPUT = { none: "Só registrar no histórico", note: "Criar nota no módulo", task: "Criar tarefa no módulo" };

const statusBadge = (s) => `<span class="badge st-${esc(s)}">${esc(LABELS.agentStatus[s] || s)}</span>`;
const runDot = (s) => (s ? `<span class="run-${esc(s)}" title="${esc(s)}">●</span>` : "");
const scopeText = (a) => (a.channel_name ? esc(a.channel_name) + (a.platform_label ? " › " + esc(a.platform_label) : "") : "Operação inteira");
const triggerText = (a) => (a.trigger === "interval" && a.interval_minutes
  ? `a cada ${a.interval_minutes >= 60 && a.interval_minutes % 60 === 0 ? a.interval_minutes / 60 + " h" : a.interval_minutes + " min"}${a.next_run_at ? " · próxima " + fmtDateTime(a.next_run_at) : ""}`
  : "manual");

export async function render(el, params, ctx) {
  if (params[0] && /^\d+$/.test(params[0])) return renderDetail(el, Number(params[0]), ctx);
  if (params[0]) return (await import("./ai_workers.js")).render(el, params[0], ctx);
  const [meta, channels] = await Promise.all([api.get("/agents/meta"), api.get("/channels")]);
  const st = meta.stats;
  const filters = JSON.parse(sessionStorage.getItem("studio.aiFilters") || "{}");
  const opt = (name, label, all, entries) => `<div class="field"><label>${label}</label><select name="${name}"><option value="">${all}</option>
    ${entries.map(([v, l]) => `<option value="${esc(v)}" ${String(filters[name] ?? "") === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>`;

  el.innerHTML = `
    <div class="page-head"><h1><i class="ico" data-ico="robot" style="width:28px;height:28px"></i> TI & IA</h1>
      <button class="btn primary" data-new>+ Novo agente</button></div>
    ${aiTabs("")}
    <p class="dim">Hub de robôs, agentes de IA, scripts e automações. Configure, conecte a um time/plataforma, execute e acompanhe o histórico.</p>
    <section class="grid cols-4" style="margin-bottom:16px">
      ${[["Agentes", st.total], ["Ativos", st.active], ["Agendados", st.scheduled], ["Execuções 24h", st.runs_24h], ["Erros 24h", st.errors_24h]]
        .map(([l, v], i) => `<div class="panel kpi"><small>${l}</small><div class="v ${i === 4 && v ? "down" : ""}">${v}</div></div>`).join("")}
    </section>
    <div class="grid" style="grid-template-columns:minmax(0,2fr) minmax(280px,1fr);align-items:start" id="ai-layout">
      <div>
        <section class="panel" style="margin-bottom:16px">
          <form class="filters" id="filters" onsubmit="return false" style="margin:0">
            <div class="field"><label>Busca</label><input name="q" value="${esc(filters.q || "")}" placeholder="nome, descrição, tag"></div>
            ${opt("kind", "Tipo", "Todos", Object.entries(LABELS.agentKind))}
            ${opt("status", "Status", "Todos", Object.entries(LABELS.agentStatus))}
            ${opt("channel_id", "Time", "Todos", channels.map((c) => [c.id, c.name]))}
          </form>
        </section>
        <div id="list" class="grid cols-2"></div>
      </div>
      <div class="stack">
        <section class="panel"><h2>CONEXÕES</h2>${envHtml(meta)}</section>
        <section class="panel"><h2>EXECUÇÕES RECENTES</h2><div id="runs"></div></section>
      </div>
    </div>`;
  if (window.matchMedia("(max-width: 900px)").matches) el.querySelector("#ai-layout").style.gridTemplateColumns = "1fr";

  const list = el.querySelector("#list");
  const load = async () => {
    const f = Object.fromEntries(new FormData(el.querySelector("#filters")));
    sessionStorage.setItem("studio.aiFilters", JSON.stringify(f));
    const [agents, runs] = await Promise.all([api.get("/agents", f), api.get("/agents/runs", { limit: 12 })]);
    el._agents = agents;
    list.innerHTML = agents.length ? agents.map((a) => `
      <article class="panel agent-card">
        <div class="head"><i class="ico" data-ico="robot"></i>
          <div class="grow" style="min-width:0"><h2><a href="#/ai/${a.id}">${esc(a.name)}</a></h2>
            <small>${esc(LABELS.agentKind[a.kind] || a.kind)} · ${esc(LABELS.runner[a.runner] || a.runner)}</small></div>
          ${statusBadge(a.status)}</div>
        ${a.description ? `<small class="dim">${esc(a.description)}</small>` : ""}
        <small>Escopo: ${scopeText(a)}</small>
        <small>Execução: ${triggerText(a)}</small>
        <small>Última: ${a.last_run_at ? `${runDot(a.last_status)} ${fmtDateTime(a.last_run_at)}` : "nunca"}</small>
        <div class="row" style="gap:6px">${a.can_edit === false ? `
          <span class="badge lock" title="Agente de outro diretor/time">🔒 leitura</span>
          <a class="btn sm" href="#/ai/${a.id}">Ver</a>
          <button class="btn sm ghost" data-dup="${a.id}" title="Duplicar para mim">⧉ Copiar</button>` : `
          <button class="btn sm primary" data-run="${a.id}">▶ Executar</button>
          <a class="btn sm" href="#/ai/${a.id}">Configurar</a>
          <button class="btn sm" data-toggle="${a.id}">${a.status === "active" ? "⏸ Pausar" : "Ativar"}</button>
          <button class="btn sm ghost" data-dup="${a.id}" title="Duplicar">⧉</button>
          <button class="btn sm ghost" data-del="${a.id}" title="Excluir">✕</button>`}
        </div>
      </article>`).join("") : `<div class="panel"><p class="empty">Nenhum agente. Clique em "+ Novo agente" e escolha um modelo.</p></div>`;
    el.querySelector("#runs").innerHTML = runsHtml(runs, true);
    el._runs = runs;
  };
  el.querySelector("#filters").addEventListener("input", () => load().catch(toastErr));
  await load();

  el.addEventListener("click", async (e) => {
    const t = e.target;
    const find = (id) => el._agents.find((a) => a.id === Number(id));
    try {
      if (t.closest("[data-new]")) {
        const created = await pickTemplate(meta);
        if (created) ctx.go(`#/ai/${created.id}`);
      } else if (t.closest("[data-run]")) {
        await runModal(find(t.closest("[data-run]").dataset.run)); load();
      } else if (t.closest("[data-toggle]")) {
        const a = find(t.closest("[data-toggle]").dataset.toggle);
        await api.patch(`/agents/${a.id}`, { status: a.status === "active" ? "paused" : "active" }); load();
      } else if (t.closest("[data-dup]")) {
        const d = await api.post(`/agents/${t.closest("[data-dup]").dataset.dup}/duplicate`);
        toast(`Criado: ${esc(d.name)}`); load();
      } else if (t.closest("[data-del]")) {
        const a = find(t.closest("[data-del]").dataset.del);
        if (await confirmBox(`Excluir "${a.name}" e todo o histórico de execuções?`, "Excluir")) { await api.del(`/agents/${a.id}`); load(); }
      } else if (t.closest("[data-show-run]")) {
        showRun(el._runs.find((r) => r.id === Number(t.closest("[data-show-run]").dataset.showRun)));
      }
    } catch (err) { toastErr(err); }
  });
}

function envHtml(meta) {
  return `<div class="env-row"><span>SDK Anthropic</span><span class="${meta.anthropic_sdk ? "up" : "down"}">${meta.anthropic_sdk ? "instalado" : "ausente"}</span></div>
    ${meta.env.map((v) => `<div class="env-row"><code>${esc(v.name)}</code><span class="${v.set ? "up" : "dim"}">${v.set ? "definida" : "não definida"}</span></div>`).join("")}
    <div class="env-row"><span>Scripts locais</span><span class="${meta.scripts_enabled ? "up" : "dim"}">${meta.scripts_enabled ? "permitidos" : "desligados"}</span></div>
    <div class="env-row"><span>Agendador</span><span class="${meta.scheduler ? "up" : "dim"}">${meta.scheduler ? "ligado" : "desligado"}</span></div>
    <p class="dim" style="font-size:16px;margin:8px 0 0">Chaves e tokens ficam em variáveis de ambiente, nunca no banco.
      Agentes de IA também funcionam após <code>ant auth login</code>. Scripts: inicie com <code>ALLOW_SCRIPT_AGENTS=1</code>.
      Webhooks só leem variáveis que começam com <code>WEBHOOK_</code> (ou listadas em <code>WEBHOOK_ENV_ALLOW</code>).</p>`;
}

function runsHtml(runs, withAgent = false) {
  if (!runs.length) return `<p class="empty">Nenhuma execução ainda.</p>`;
  return `<ul class="list">${runs.map((r) => `<li data-show-run="${r.id}" style="cursor:pointer">
    ${runDot(r.status)}
    <div class="grow"><div class="title">${withAgent ? esc(r.agent_name) : esc((r.output || r.error || "—").split("\n")[0].slice(0, 80))}</div>
      <small>${fmtDateTime(r.started_at)} · ${esc(r.trigger === "interval" ? "agendada" : r.trigger)}${r.duration_ms != null ? ` · ${(r.duration_ms / 1000).toFixed(1)}s` : ""}</small></div>
    <span class="badge">${r.status === "success" ? "OK" : r.status === "error" ? "ERRO" : "..."}</span></li>`).join("")}</ul>`;
}

function showRun(r) {
  if (!r) return;
  modal({ title: `${r.agent_name} · ${fmtDateTime(r.started_at)}`, wide: true,
    body: `<p>${runDot(r.status)} <b>${esc(r.status)}</b> · ${esc(r.trigger)}${r.duration_ms != null ? ` · ${(r.duration_ms / 1000).toFixed(1)}s` : ""}</p>
      ${r.input ? `<label>Entrada</label><pre class="output">${esc(r.input)}</pre>` : ""}
      ${r.steps?.length ? `<label style="margin-top:10px">Passos</label>${stepsHtml(r.steps)}` : ""}
      <label style="margin-top:10px">${r.status === "error" ? "Erro" : "Saída"}</label>
      <pre class="output">${esc(r.status === "error" ? r.error : r.output) || "(vazio)"}</pre>`,
    actions: [{ label: "Copiar", cls: "ghost", onClick: () => { navigator.clipboard?.writeText(r.output || r.error || ""); toast("Copiado"); return false; } },
      { label: "Fechar", cls: "primary", value: true }] });
}

async function runModal(a) {
  let last = null;
  await modal({
    title: `Executar: ${a.name}`, wide: true,
    body: `<p class="dim">${esc(LABELS.runner[a.runner])} · escopo ${scopeText(a)}</p>
      <div class="field"><label for="run-input">Entrada (opcional, vira {{input}})</label>
        <textarea id="run-input" placeholder="Tema, briefing, observações..."></textarea></div>
      <div id="run-out"></div>`,
    actions: [{ label: "Fechar", cls: "ghost", value: true },
      { label: "▶ Executar", cls: "primary", onClick: async (root) => {
        const btn = root.querySelector(".actions .primary");
        btn.disabled = true; btn.textContent = "Executando...";
        const out = root.querySelector("#run-out");
        out.innerHTML = `<p class="pixel run-running">Executando... (agentes de IA podem levar alguns minutos)</p>`;
        try {
          last = await api.post(`/agents/${a.id}/run`, { input: root.querySelector("#run-input").value });
          out.innerHTML = `${stepsHtml(last.steps)}<label>${runDot(last.status)} ${last.status === "error" ? "Erro" : "Saída"} · ${(last.duration_ms / 1000).toFixed(1)}s</label>
            <pre class="output">${esc(last.status === "error" ? last.error : last.output) || "(vazio)"}</pre>`;
          toast(last.status === "success" ? "Execução concluída" : "Execução falhou", last.status === "success" ? "xp" : "err");
        } finally { btn.disabled = false; btn.textContent = "▶ Executar de novo"; }
        return false;
      } }],
  });
  return last;
}

async function pickTemplate(meta) {
  return modal({
    title: "Novo agente — escolha um modelo", wide: true,
    body: `<div class="tpl-grid">${meta.templates.map((t) => `<button class="tpl" data-tpl="${esc(t.key)}">
      <b>${esc(t.name)}</b><span class="dim">${esc(LABELS.runner[t.runner])}</span><span>${esc(t.description)}</span></button>`).join("")}</div>`,
    actions: [{ label: "Cancelar", cls: "ghost", value: null }],
    onMount: (root) => root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-tpl]");
      if (!b) return;
      try {
        const created = await api.post("/agents/from-template", { template: b.dataset.tpl });
        root.remove();
        location.hash = `#/ai/${created.id}`;
      } catch (err) { toastErr(err); }
    }),
  });
}

// ------------------------------------------------------------------ detalhe / editor
function field(label, input, full = false) {
  return `<div class="field" ${full ? 'style="grid-column:1/-1"' : ""}><label>${label}</label>${input}</div>`;
}
const sel = (name, value, entries) => `<select name="${name}">${entries.map(([v, l]) =>
  `<option value="${esc(v)}" ${String(v) === String(value ?? "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
const inp = (name, value, attrs = "") => `<input name="${name}" value="${esc(value ?? "")}" ${attrs}>`;
const txt = (name, value, attrs = "") => `<textarea name="${name}" ${attrs}>${esc(value ?? "")}</textarea>`;

function configHtml(runner, cfg, meta) {
  const vars = `<div class="vars">${Object.entries(meta.variables).map(([k, d]) => `<code data-var="${k}" title="${esc(d)}">{{${k}}}</code>`).join("")}</div>
    <small class="dim">Clique numa variável para inserir no campo de texto selecionado.</small>`;
  if (runner === "llm") return `
    ${field("Modelo", inp("cfg.model", cfg.model || meta.default_model, `list="models"`) + `<datalist id="models">${MODELS.map((m) => `<option value="${m}">`).join("")}</datalist>`)}
    ${field("Esforço (effort)", sel("cfg.effort", cfg.effort || "medium", EFFORTS.map((e) => [e, e])))}
    ${field("Variável da chave de API", inp("cfg.api_key_env", cfg.api_key_env, `placeholder="ANTHROPIC_API_KEY"`))}
    ${field("Máx. tokens de saída", inp("cfg.max_tokens", cfg.max_tokens || 16000, `type="number" min="256" max="128000"`))}
    ${field("Instruções de sistema (papel do agente)", txt("cfg.system_prompt", cfg.system_prompt, `data-var-target style="min-height:90px"`), true)}
    ${field("Modelo de prompt", txt("cfg.prompt_template", cfg.prompt_template, `data-var-target style="min-height:140px"`), true)}
    <div class="field" style="grid-column:1/-1">${vars}</div>
    <div class="field" style="grid-column:1/-1"><label class="check"><input type="checkbox" name="cfg.fallbacks" ${cfg.fallbacks === false ? "" : "checked"}>
      Se o modelo recusar o pedido, refazer automaticamente num modelo de reserva (fallback da API)</label></div>`;
  if (runner === "builtin") return `
    ${field("Ação", sel("cfg.action", cfg.action, Object.entries(meta.builtin_actions)), true)}
    ${field("Backups a manter (só para backup)", inp("cfg.keep_backups", cfg.keep_backups ?? 10, `type="number" min="1"`))}`;
  if (runner === "webhook") return `
    ${field("URL (aceita ${WEBHOOK_...} de ambiente)", inp("cfg.url", cfg.url, `placeholder="https://..."`), true)}
    ${field("Método", sel("cfg.method", cfg.method || "POST", ["POST", "PUT", "PATCH", "GET", "DELETE"].map((m) => [m, m])))}
    ${field("Tempo limite (s)", inp("cfg.timeout", cfg.timeout ?? 30, `type="number" min="1" max="600"`))}
    ${field("Cabeçalhos (JSON; valores aceitam ${WEBHOOK_...})", txt("cfg.headers", JSON.stringify(cfg.headers || {}, null, 2), `style="min-height:70px"`), true)}
    ${field("Corpo (vazio = JSON com todo o contexto)", txt("cfg.body_template", cfg.body_template, `data-var-target style="min-height:110px"`), true)}
    <div class="field" style="grid-column:1/-1">${vars}</div>`;
  if (runner === "script") return `
    ${!meta.scripts_enabled ? `<p class="down" style="grid-column:1/-1">Scripts estão desligados. Inicie o Studio com ALLOW_SCRIPT_AGENTS=1 para executá-los.</p>` : ""}
    ${field("Script (pasta agents/scripts)", meta.scripts.length ? sel("cfg.script", cfg.script, [["", "— escolha —"], ...meta.scripts.map((s) => [s, s])]) : inp("cfg.script", cfg.script))}
    ${field("Tempo limite (s)", inp("cfg.timeout", cfg.timeout ?? 120, `type="number" min="1" max="3600"`))}
    ${field("Argumentos", inp("cfg.args", cfg.args, `data-var-target placeholder='"{{canal}}"'`), true)}
    <div class="field" style="grid-column:1/-1">${vars}
      <small class="dim">O script recebe a entrada pelo stdin e o contexto completo em JSON na variável STUDIO_CONTEXT.</small></div>`;
  if (runner === "worker") return `
    ${specFieldsHtml(cfg, meta.worker_tools, "cfg.")}
    ${field("Motor", sel("cfg.modo", cfg.modo || "", [["", "Padrão do motor (aba Motor LLM)"], ["local", "Local (Ollama)"], ["api", "API externa"]]))}
    ${field("Modelo (vazio = do motor)", inp("cfg.modelo", cfg.modelo, `placeholder="ex.: qwen2.5:7b"`))}
    ${field("Temperatura (vazio = do motor)", inp("cfg.temperatura", cfg.temperatura ?? "", `type="number" step="0.1" min="0" max="2"`))}
    <p class="dim" style="grid-column:1/-1;font-size:16px">Gere agentes a partir de uma demanda na aba <a href="#/ai/criar">Criador</a> e acompanhe os passos no <a href="#/ai/executar">Executor</a>.</p>`;
  return field("Procedimento / checklist", txt("cfg.instructions", cfg.instructions, `style="min-height:160px"`), true);
}

function readEditor(root) {
  const v = (n) => root.querySelector(`[name="${n}"]`);
  const num = (n) => (v(n)?.value ? Number(v(n).value) : null);
  const runner = v("runner").value;
  const cfg = {};
  root.querySelectorAll("[name^='cfg.']").forEach((input) => {
    const key = input.name.slice(4);
    if (input.type === "checkbox") cfg[key] = input.checked;
    else if (input.type === "number") cfg[key] = input.value === "" ? null : Number(input.value);
    else cfg[key] = input.value;
  });
  if (runner === "worker") cfg.ferramentas = [...root.querySelectorAll("[data-tool]:checked")].map((c) => c.dataset.tool);
  if (runner === "webhook") {
    try { cfg.headers = JSON.parse(cfg.headers || "{}"); } catch { throw new Error("Cabeçalhos: JSON inválido"); }
  }
  const trigger = v("trigger").value;
  return {
    name: v("name").value.trim(), description: v("description").value, kind: v("kind").value, runner,
    status: v("status").value, trigger, interval_minutes: trigger === "interval" ? num("interval_minutes") : null,
    output_action: v("output_action").value, output_module: v("output_module").value,
    tags: v("tags").value, channel_id: num("channel_id"), platform_id: num("platform_id"),
    director_id: num("director_id"), config: cfg,
  };
}

async function renderDetail(el, id, ctx) {
  const [meta, channels] = await Promise.all([api.get("/agents/meta"), api.get("/channels")]);
  let a = await api.get(`/agents/${id}`);
  let runner = a.runner;

  const platformOpts = (chId) => {
    const ch = channels.find((c) => c.id === Number(chId));
    return [["", ch ? "— todas as plataformas do time —" : "— escolha um time —"], ...(ch ? ch.platforms.map((p) => [p.id, p.label]) : [])];
  };

  const draw = () => {
    const ro = a.can_edit === false;
    el.innerHTML = `
      <div class="crumbs"><a href="#/ai">TI & IA</a> › ${esc(a.name).toUpperCase()}</div>
      <div class="page-head"><h1><i class="ico" data-ico="robot" style="width:28px;height:28px"></i> ${esc(a.name)} ${statusBadge(a.status)}</h1>
        <div class="row">${ro ? `<span class="badge lock">🔒 somente leitura</span><button class="btn" data-dup>⧉ Copiar para mim</button>` : `<button class="btn" data-toggle>${a.status === "active" ? "⏸ Pausar" : "Ativar"}</button>
          <button class="btn" data-dup>⧉ Duplicar</button><button class="btn danger" data-del>Excluir</button>`}</div></div>
      <div class="grid cols-2" style="align-items:start">
        <section class="panel" id="editor">
          <div class="panel-title"><h2>CONFIGURAÇÃO</h2>${ro ? "" : `<button class="btn sm primary" data-save>Salvar</button>`}</div>
          ${ro ? `<p class="dim" style="margin-top:0;font-size:17px">Este agente pertence a outro diretor ou a um time de outro responsável: você pode ver e copiar, mas não editar nem executar.</p>` : ""}
          <form class="form-grid" onsubmit="return false" ${ro ? "inert" : ""}>
            ${field("Nome", inp("name", a.name, "required"), true)}
            ${field("Tipo", sel("kind", a.kind, Object.entries(LABELS.agentKind)))}
            ${field("Execução", sel("runner", runner, Object.entries(LABELS.runner)))}
            ${field("Status", sel("status", a.status, Object.entries(LABELS.agentStatus)))}
            ${field("Dono", sel("director_id", a.director_id ?? "", [["", "—"], ...ctx.directors.map((d) => [d.id, d.name])]))}
            ${field("Time / canal", sel("channel_id", a.channel_id ?? "", [["", "— operação inteira —"], ...channels.map((c) => [c.id, c.name])]))}
            ${field("Plataforma", sel("platform_id", a.platform_id ?? "", platformOpts(a.channel_id)))}
            ${field("Quando executar", sel("trigger", a.trigger, [["manual", "Só manualmente"], ["interval", "Automaticamente, em intervalo"]]))}
            ${field("Intervalo (minutos)", inp("interval_minutes", a.interval_minutes, `type="number" min="1" placeholder="ex.: 60"`))}
            ${field("Resultado", sel("output_action", a.output_action, Object.entries(OUTPUT)))}
            ${field("Módulo do resultado", sel("output_module", a.output_module, Object.entries(LABELS.module)))}
            ${field("Tags", inp("tags", a.tags.join(", ")))}
            ${field("Descrição", txt("description", a.description, `style="min-height:50px"`), true)}
            <h3 style="grid-column:1/-1;margin-top:8px">${esc(LABELS.runner[runner]).toUpperCase()}</h3>
            <div id="cfg" class="form-grid" style="grid-column:1/-1">${configHtml(runner, runner === a.runner ? a.config : {}, meta)}</div>
          </form>
          ${ro ? "" : `<div class="row" style="justify-content:flex-end"><button class="btn primary" data-save>Salvar</button></div>`}
        </section>
        <div class="stack">
          <section class="panel">
            <div class="panel-title"><h2>EXECUTAR</h2><small>Última: ${a.last_run_at ? `${runDot(a.last_status)} ${fmtDateTime(a.last_run_at)}` : "nunca"}</small></div>
            <small class="dim">Escopo: ${scopeText(a)} · ${triggerText(a)}</small>
            <div class="field" style="margin-top:8px"><label for="run-input">Entrada (opcional, vira {{input}})</label>
              <textarea id="run-input" placeholder="Tema, briefing, observações..."></textarea></div>
            <div class="row"><small class="dim">Salve antes de executar se mudou a configuração.</small><span class="spacer"></span>
              <button class="btn primary" data-run ${ro ? "disabled" : ""}>▶ Executar agora</button></div>
            <div id="run-out" style="margin-top:10px"></div>
          </section>
          <section class="panel">
            <div class="panel-title"><h2>HISTÓRICO</h2>${ro ? "" : `<button class="btn sm ghost" data-clear>Limpar</button>`}</div>
            <div id="runs"></div>
          </section>
        </div>
      </div>`;
    if (window.matchMedia("(max-width: 900px)").matches) el.querySelector(".grid.cols-2").style.gridTemplateColumns = "1fr";
    loadRuns();
  };

  const loadRuns = async () => {
    el._runs = await api.get(`/agents/${id}/runs`, { limit: 30 });
    el.querySelector("#runs").innerHTML = runsHtml(el._runs);
  };

  let lastFocus = null;
  el.addEventListener("focusin", (e) => { if (e.target.matches("[data-var-target]")) lastFocus = e.target; });
  el.addEventListener("change", (e) => {
    const n = e.target.name;
    if (n === "runner") {
      runner = e.target.value;
      el.querySelector("#cfg").innerHTML = configHtml(runner, runner === a.runner ? a.config : {}, meta);
      el.querySelector("#cfg").previousElementSibling.textContent = LABELS.runner[runner].toUpperCase();
    } else if (n === "channel_id") {
      el.querySelector("[name=platform_id]").outerHTML = sel("platform_id", "", platformOpts(e.target.value));
    }
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      if (t.closest("[data-var]")) {
        const target = lastFocus || el.querySelector("[data-var-target]");
        if (!target) return;
        const ins = `{{${t.closest("[data-var]").dataset.var}}}`;
        const pos = target.selectionStart ?? target.value.length;
        target.value = target.value.slice(0, pos) + ins + target.value.slice(target.selectionEnd ?? pos);
        target.focus(); target.selectionStart = target.selectionEnd = pos + ins.length;
      } else if (t.closest("[data-save]")) {
        const body = readEditor(el.querySelector("#editor"));
        if (!body.name) throw new Error("Informe o nome");
        a = await api.patch(`/agents/${id}`, body);
        runner = a.runner;
        toast("Agente salvo"); draw();
      } else if (t.closest("[data-run]")) {
        const btn = t.closest("[data-run]");
        btn.disabled = true; btn.textContent = "Executando...";
        el.querySelector("#run-out").innerHTML = `<p class="pixel run-running">Executando... (agentes de IA podem levar alguns minutos)</p>`;
        try {
          const r = await api.post(`/agents/${id}/run`, { input: el.querySelector("#run-input").value });
          el.querySelector("#run-out").innerHTML = `${stepsHtml(r.steps)}<label>${runDot(r.status)} ${r.status === "error" ? "Erro" : "Saída"} · ${(r.duration_ms / 1000).toFixed(1)}s</label>
            <pre class="output">${esc(r.status === "error" ? r.error : r.output) || "(vazio)"}</pre>
            ${r.status === "success" && a.output_action !== "none" ? `<small class="up">Resultado enviado para ${esc(LABELS.module[a.output_module])} (${a.output_action === "note" ? "nota" : "tarefa"}).</small>` : ""}`;
          toast(r.status === "success" ? "Execução concluída" : "Execução falhou", r.status === "success" ? "xp" : "err");
          a = await api.get(`/agents/${id}`);
          loadRuns();
        } finally { btn.disabled = false; btn.textContent = "▶ Executar agora"; }
      } else if (t.closest("[data-show-run]")) {
        showRun(el._runs.find((r) => r.id === Number(t.closest("[data-show-run]").dataset.showRun)));
      } else if (t.closest("[data-clear]")) {
        if (await confirmBox("Apagar todo o histórico de execuções deste agente?", "Apagar")) { await api.del(`/agents/${id}/runs`); loadRuns(); }
      } else if (t.closest("[data-toggle]")) {
        a = await api.patch(`/agents/${id}`, { status: a.status === "active" ? "paused" : "active" }); draw();
      } else if (t.closest("[data-dup]")) {
        const d = await api.post(`/agents/${id}/duplicate`); ctx.go(`#/ai/${d.id}`);
      } else if (t.closest("[data-del]")) {
        if (await confirmBox(`Excluir "${a.name}" e todo o histórico?`, "Excluir")) { await api.del(`/agents/${id}`); ctx.go("#/ai"); }
      }
    } catch (err) { toastErr(err); }
  });
  draw();
}
