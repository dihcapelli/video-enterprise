// TI & IA › Orquestrador: motor LLM híbrido (Ollama local / API compatível com OpenAI),
// criador de agentes (arquiteto) e executor com log de passos.
import { api } from "../api.js";
import { confirmBox, esc, fmtDateTime, toast, toastErr } from "../ui.js";

export const TABS = [["", "Agentes"], ["motor", "Motor LLM"], ["criar", "Criador"], ["executar", "Executor"]];
export const aiTabs = (active) => `<nav class="channel-tabs ai-tabs">${TABS.map(([k, l]) =>
  `<a class="btn sm ${k === active ? "active" : ""}" href="#/ai${k ? "/" + k : ""}">${l}</a>`).join("")}</nav>`;

const MODE_LABEL = { local: "Local (Ollama)", api: "API externa" };
const DRAFT_KEY = "studio.workerDraft";

// ------------------------------------------------------------------ componentes compartilhados
/** Log de passos de uma execução de agente trabalhador. */
export function stepsHtml(steps) {
  if (!steps?.length) return "";
  return `<ol class="steps">${steps.map((s) => `
    <li class="step step-${esc(s.tipo || "erro")}">
      <div class="step-head"><b>Passo ${s.n}</b>
        <span class="badge">${s.tipo === "final" ? "RESPOSTA FINAL" : s.tipo === "ferramenta" ? esc(s.ferramenta || "?") : "ERRO"}</span>
        <small class="dim">${esc(s.modo || "")} ${esc(s.modelo || "")} · ${(s.ms / 1000).toFixed(1)}s${s.tentativas > 1 ? ` · ${s.tentativas} tentativas` : ""}</small></div>
      ${s.pensamento ? `<div class="step-thought">💭 ${esc(s.pensamento)}</div>` : ""}
      ${s.tipo === "ferramenta" ? `<div class="step-io"><small>Ação</small><code>${esc(s.ferramenta)}(${esc(JSON.stringify(s.argumentos || {}))})</code></div>` : ""}
      ${s.erro ? `<div class="step-io down"><small>Erro</small>${esc(s.erro)}</div>` : ""}
      ${s.resultado && s.tipo !== "final" ? `<details class="step-io"><summary>Resultado</summary><pre class="output">${esc(s.resultado)}</pre></details>` : ""}
    </li>`).join("")}</ol>`;
}

/** Editor da definição estruturada do agente (usado no Criador e no editor do hub). */
export function specFieldsHtml(spec, tools, prefix = "") {
  const n = (k) => `${prefix}${k}`;
  const on = new Set(spec.ferramentas || []);
  return `
    <div class="field"><label>Papel</label><input name="${n("papel")}" value="${esc(spec.papel || "")}" maxlength="300"></div>
    <div class="field"><label>Máx. de passos</label><input name="${n("max_steps")}" type="number" min="1" max="25" value="${esc(spec.max_steps ?? 8)}"></div>
    <div class="field" style="grid-column:1/-1"><label>System prompt (instruções e restrições)</label>
      <textarea name="${n("system_prompt")}" style="min-height:130px">${esc(spec.system_prompt || "")}</textarea></div>
    <div class="field" style="grid-column:1/-1"><label>Ferramentas permitidas (catálogo fechado)</label>
      <div class="tool-list">${tools.map((t) => `<label class="check tool-opt" title="${esc(t.description)}">
        <input type="checkbox" data-tool="${esc(t.name)}" ${on.has(t.name) ? "checked" : ""}>
        <span><code>${esc(t.name)}</code><small class="dim">${esc(t.description)}</small></span></label>`).join("")}</div></div>
    <div class="field" style="grid-column:1/-1"><label>Passos de execução (um por linha)</label>
      <textarea name="${n("passos_execucao")}" style="min-height:110px">${esc((spec.passos_execucao || []).join("\n"))}</textarea></div>
    <div class="field" style="grid-column:1/-1"><label>Critério de conclusão</label>
      <textarea name="${n("criterio_conclusao")}" style="min-height:50px">${esc(spec.criterio_conclusao || "")}</textarea></div>`;
}

export function readSpec(root, prefix = "") {
  const v = (k) => root.querySelector(`[name="${prefix}${k}"]`)?.value ?? "";
  return {
    papel: v("papel").trim(), system_prompt: v("system_prompt").trim(),
    ferramentas: [...root.querySelectorAll("[data-tool]:checked")].map((c) => c.dataset.tool),
    passos_execucao: v("passos_execucao").split("\n").map((s) => s.trim()).filter(Boolean),
    criterio_conclusao: v("criterio_conclusao").trim(), max_steps: Number(v("max_steps")) || 8,
  };
}

function engineLine(p) {
  return p ? `${esc(MODE_LABEL[p.mode] || p.mode)} · ${esc(p.model)} · ${(p.ms / 1000).toFixed(1)}s${p.fallback_used ? " · via fallback" : ""}` : "";
}

export async function render(el, tab, ctx) {
  if (tab === "motor") return renderEngine(el);
  if (tab === "criar") return renderBuilder(el, ctx);
  return renderExecutor(el);
}

// ------------------------------------------------------------------ Motor LLM
async function renderEngine(el) {
  const head = `<div class="page-head"><h1><i class="ico" data-ico="robot" style="width:28px;height:28px"></i> TI & IA</h1></div>${aiTabs("motor")}`;
  el.innerHTML = `${head}<p class="pixel">Carregando motor...</p>`;
  let [cfg, st] = await Promise.all([api.get("/llm/config"), api.get("/llm/status")]);

  const src = (k) => `<small class="src">${cfg.overridden.includes(k) ? "ajustado na tela" : `.env: ${esc(cfg.env_names[k])}`}</small>`;
  const draw = () => {
    const L = st.local;
    const modelOpts = [...new Set([...L.models.map((m) => m.name), ...Object.keys(cfg.suggested_local_models), cfg.local_model])];
    el.innerHTML = `${head}
      <p class="dim">Escolha onde os agentes trabalhadores rodam: no próprio computador (Ollama, grátis e offline) ou numa API externa compatível com OpenAI. Os valores vêm do <code>.env</code> e podem ser ajustados aqui.</p>
      <div class="grid cols-2" style="align-items:start" id="eng-layout">
        <div class="stack">
          <section class="panel">
            <div class="panel-title"><h2>OLLAMA (LOCAL)</h2>
              <span class="badge ${L.online ? "st-active" : "st-paused"}">${L.online ? "● ONLINE" : "● OFFLINE"}</span></div>
            <div class="env-row"><span>Endereço</span><code>${esc(L.base_url)}</code></div>
            ${L.online ? `<div class="env-row"><span>Resposta</span><span>${L.ms} ms</span></div>` : ""}
            <div class="env-row"><span>Modelo ativo</span><span class="${L.active_installed ? "up" : "down"}">${esc(L.active_model)}${L.online ? (L.active_installed ? " ✓ instalado" : " ✗ não instalado") : ""}</span></div>
            ${L.error ? `<p class="down" style="margin:8px 0">${esc(L.error)}</p>` : ""}
            ${!L.online ? `<p class="dim" style="font-size:16px">Sem Ollama? Instale em ollama.com, abra o app e baixe um modelo leve:<br><code>ollama pull qwen2.5:3b</code></p>` : ""}
            <h3 style="margin-top:12px">MODELOS INSTALADOS</h3>
            ${L.models.length ? `<ul class="list">${L.models.map((m) => `<li>
              <div class="grow"><div class="title">${esc(m.name)}</div><small>${esc(m.parameters || "")} ${m.size_gb ? `· ${m.size_gb} GB` : ""}</small></div>
              ${m.name === cfg.local_model ? `<span class="badge st-active">ATIVO</span>` : `<button class="btn sm" data-use="${esc(m.name)}">Usar</button>`}</li>`).join("")}</ul>`
              : `<p class="empty">${L.online ? "Nenhum modelo. Rode: ollama pull qwen2.5:3b" : "—"}</p>`}
            <div class="row" style="margin-top:8px"><button class="btn sm" data-refresh>↻ Verificar de novo</button></div>
          </section>
          <section class="panel">
            <div class="panel-title"><h2>API EXTERNA</h2>
              <span class="badge ${st.api.configured && st.api.key_set ? "st-active" : "st-draft"}">${st.api.configured ? (st.api.key_set ? "CONFIGURADA" : "SEM CHAVE") : "NÃO CONFIGURADA"}</span></div>
            <div class="env-row"><span>URL</span><code>${esc(st.api.base_url || "—")}</code></div>
            <div class="env-row"><span>Modelo</span><span>${esc(st.api.model || "—")}</span></div>
            <div class="env-row"><span>Chave (<code>${esc(st.api.key_env)}</code>)</span><span class="${st.api.key_set ? "up" : "dim"}">${st.api.key_set ? "definida" : "não definida"}</span></div>
            ${st.api.host_allowed === false ? `<p class="dim" style="font-size:16px;margin:8px 0 0">⚠ O domínio desta URL não está liberado no servidor, então a chave não será enviada. Use a URL do provedor configurado (<code>LLM_API_BASE_URL</code>) ou inclua o domínio em <code>LLM_ALLOWED_HOSTS</code> no <code>.env</code>.</p>` : ""}
            <p class="dim" style="font-size:16px;margin:8px 0 0">A chave nunca é salva no banco: coloque-a no arquivo <code>.env</code> (ex.: <code>${esc(st.api.key_env)}=...</code>) e reinicie o Studio.</p>
          </section>
          <section class="panel"><h2>TESTE</h2><div id="test-out"><p class="empty">Clique em "Testar conexão".</p></div></section>
        </div>
        <section class="panel" id="eng-form">
          <div class="panel-title"><h2>CONFIGURAÇÃO DO MOTOR</h2><span class="badge">${esc(MODE_LABEL[cfg.mode])}</span></div>
          <form class="form-grid" data-nosubmit>
            <div class="field" style="grid-column:1/-1"><label>Modo padrão ${src("mode")}</label>
              <div class="seg">${Object.entries(MODE_LABEL).map(([k, l]) => `<label class="check"><input type="radio" name="mode" value="${k}" ${cfg.mode === k ? "checked" : ""}> ${l}</label>`).join("")}</div></div>
            <h3 style="grid-column:1/-1">LOCAL (OLLAMA)</h3>
            <div class="field" style="grid-column:1/-1"><label>URL base ${src("local_base_url")}</label><input name="local_base_url" value="${esc(cfg.local_base_url)}"></div>
            <div class="field" style="grid-column:1/-1"><label>Modelo local ${src("local_model")}</label>
              <input name="local_model" list="local-models" value="${esc(cfg.local_model)}">
              <datalist id="local-models">${modelOpts.map((m) => `<option value="${esc(m)}">${esc(cfg.suggested_local_models[m] || "")}</option>`).join("")}</datalist>
              <small class="dim">Leves: qwen2.5:3b, llama3.2:3b · Maiores: qwen2.5:7b ou um modelo seu (fine-tuned) importado no Ollama.</small></div>
            <h3 style="grid-column:1/-1">API EXTERNA (COMPATÍVEL COM OPENAI)</h3>
            <div class="field" style="grid-column:1/-1"><label>URL base ${src("api_base_url")}</label><input name="api_base_url" value="${esc(cfg.api_base_url)}" placeholder="https://.../v1"></div>
            <div class="field"><label>Modelo ${src("api_model")}</label><input name="api_model" value="${esc(cfg.api_model)}"></div>
            <div class="field"><label>Variável da chave ${src("api_key_env")}</label><input name="api_key_env" value="${esc(cfg.api_key_env)}" pattern="[A-Z_][A-Z0-9_]*"></div>
            <h3 style="grid-column:1/-1">PARÂMETROS</h3>
            <div class="field"><label>Temperatura ${src("temperature")}</label><input name="temperature" type="number" step="0.1" min="0" max="2" value="${cfg.temperature}"></div>
            <div class="field"><label>Máx. tokens ${src("max_tokens")}</label><input name="max_tokens" type="number" min="16" max="32000" value="${cfg.max_tokens}"></div>
            <div class="field"><label>Tempo limite (s) ${src("timeout")}</label><input name="timeout" type="number" min="5" max="1800" value="${cfg.timeout}"></div>
            <div class="field"><label>Retentativas de JSON ${src("json_retries")}</label><input name="json_retries" type="number" min="0" max="5" value="${cfg.json_retries}"></div>
            <div class="field" style="grid-column:1/-1"><label class="check"><input type="checkbox" name="fallback" ${cfg.fallback ? "checked" : ""}>
              Fallback: se o modo padrão estiver fora do ar, usar o outro modo automaticamente</label></div>
          </form>
          <div class="row" style="justify-content:flex-end;flex-wrap:wrap">
            <button class="btn ghost" data-reset title="Descarta os ajustes da tela">Voltar ao .env</button>
            <button class="btn" data-test>Testar conexão</button>
            <button class="btn primary" data-save>Salvar</button></div>
        </section>
      </div>`;
    if (window.matchMedia("(max-width: 900px)").matches) el.querySelector("#eng-layout").style.gridTemplateColumns = "1fr";
  };

  const readCfg = () => {
    const f = el.querySelector("#eng-form form");
    const val = (n) => f.querySelector(`[name=${n}]`).value.trim();
    return {
      mode: f.querySelector("[name=mode]:checked")?.value || "local",
      local_base_url: val("local_base_url"), local_model: val("local_model"),
      api_base_url: val("api_base_url"), api_model: val("api_model"), api_key_env: val("api_key_env") || "LLM_API_KEY",
      temperature: Number(val("temperature")), max_tokens: Number(val("max_tokens")), timeout: Number(val("timeout")),
      json_retries: Number(val("json_retries")), fallback: f.querySelector("[name=fallback]").checked,
    };
  };
  // só envia o que mudou, para os demais campos continuarem seguindo o .env
  const changed = () => Object.fromEntries(Object.entries(readCfg()).filter(([k, v]) => v !== cfg[k]));
  const reload = async () => { [cfg, st] = await Promise.all([api.get("/llm/config"), api.get("/llm/status")]); draw(); };

  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      if (t.closest("[data-save]")) { cfg = await api.put("/llm/config", changed()); toast("Motor LLM salvo"); await reload(); }
      else if (t.closest("[data-refresh]")) { await reload(); }
      else if (t.closest("[data-use]")) { await api.put("/llm/config", { local_model: t.closest("[data-use]").dataset.use }); toast("Modelo local ativo"); await reload(); }
      else if (t.closest("[data-reset]")) {
        if (await confirmBox("Descartar os ajustes feitos na tela e voltar aos valores do .env?", "Voltar ao .env", "")) { await api.del("/llm/config"); await reload(); }
      } else if (t.closest("[data-test]")) {
        const btn = t.closest("[data-test]"), out = el.querySelector("#test-out");
        btn.disabled = true; out.innerHTML = `<p class="pixel run-running">Testando... (a 1ª chamada a um modelo local pode levar alguns segundos)</p>`;
        try {
          cfg = await api.put("/llm/config", changed());
          const r = await api.post("/llm/test", {});
          out.innerHTML = `<p class="up">✓ ${engineLine(r)}</p><pre class="output">${esc(r.text)}</pre>`;
        } catch (err) { out.innerHTML = `<p class="down">✗ ${esc(err.message)}</p>`; }
        finally { btn.disabled = false; }
      }
    } catch (err) { toastErr(err); }
  });
  draw();
}

// ------------------------------------------------------------------ Criador de agentes
async function renderBuilder(el, ctx) {
  const [tools, channels, cfg] = await Promise.all([api.get("/workers/tools"), api.get("/channels"), api.get("/llm/config")]);
  let draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null");
  const saveDraft = () => sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));

  const draw = () => {
    el.innerHTML = `
      <div class="page-head"><h1><i class="ico" data-ico="robot" style="width:28px;height:28px"></i> TI & IA</h1></div>${aiTabs("criar")}
      <section class="panel" style="margin-bottom:16px">
        <h2>1 · DESCREVA O TRABALHO</h2>
        <div class="field"><label for="objetivo">Objetivo / demanda</label>
          <textarea id="objetivo" style="min-height:90px" placeholder="Ex.: revisar dois documentos de contrato e extrair divergências de valores, prazos e cláusulas">${esc(draft?.objetivo || "")}</textarea></div>
        <div class="row" style="flex-wrap:wrap">
          <div class="field" style="margin:0"><label>Motor</label><select id="b-mode">
            <option value="">Padrão (${esc(MODE_LABEL[cfg.mode])})</option>${Object.entries(MODE_LABEL).map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select></div>
          <div class="field" style="margin:0"><label>Modelo (opcional)</label><input id="b-model" placeholder="${esc(cfg.mode === "local" ? cfg.local_model : cfg.api_model)}"></div>
          <span class="spacer"></span>
          <button class="btn ghost" data-blank>Começar do zero</button>
          <button class="btn primary" data-generate>✦ Gerar Agente</button>
        </div>
        <div id="gen-out"></div>
      </section>
      ${draft?.spec ? `
      <section class="panel" id="spec-panel">
        <div class="panel-title"><h2>2 · REVISE E SALVE</h2>${draft.provider ? `<small class="dim">${engineLine(draft.provider)}${draft.attempts > 1 ? ` · ${draft.attempts} tentativas` : ""}</small>` : ""}</div>
        ${(draft.warnings || []).map((w) => `<p class="down">⚠ ${esc(w)}</p>`).join("")}
        <form class="form-grid" data-nosubmit>
          <div class="field" style="grid-column:1/-1"><label>Nome</label><input name="nome" value="${esc(draft.spec.nome || "")}" maxlength="80" required></div>
          ${specFieldsHtml(draft.spec, tools)}
          <div class="field"><label>Time / canal (escopo)</label><select name="channel_id"><option value="">— operação inteira —</option>
            ${channels.map((c) => `<option value="${c.id}" ${draft.channel_id === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
          <div class="field"><label>Motor do agente</label><select name="modo"><option value="">Padrão do motor</option>
            ${Object.entries(MODE_LABEL).map(([k, l]) => `<option value="${k}" ${draft.spec.modo === k ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        </form>
        <div class="row" style="justify-content:flex-end"><button class="btn ghost" data-discard>Descartar</button>
          <button class="btn primary" data-save-agent>💾 Salvar Agente</button></div>
      </section>` : ""}`;
  };

  const collect = () => {
    const root = el.querySelector("#spec-panel");
    if (!root) return;
    draft.spec = { ...draft.spec, ...readSpec(root), nome: root.querySelector("[name=nome]").value.trim(),
      modo: root.querySelector("[name=modo]").value };
    draft.channel_id = Number(root.querySelector("[name=channel_id]").value) || null;
    saveDraft();
  };

  el.addEventListener("input", (e) => {
    if (e.target.id === "objetivo") { draft = { ...(draft || {}), objetivo: e.target.value }; saveDraft(); }
    else if (e.target.closest("#spec-panel")) collect();
  });
  el.addEventListener("change", (e) => { if (e.target.closest("#spec-panel")) collect(); });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      if (t.closest("[data-generate]")) {
        const objetivo = el.querySelector("#objetivo").value.trim();
        if (objetivo.length < 5) throw new Error("Descreva o trabalho desejado");
        const btn = t.closest("[data-generate]"); btn.disabled = true; btn.textContent = "Gerando...";
        el.querySelector("#gen-out").innerHTML = `<p class="pixel run-running">O arquiteto está desenhando o agente... (modelos locais podem levar até alguns minutos)</p>`;
        try {
          const r = await api.post("/workers/architect", { objetivo, mode: el.querySelector("#b-mode").value || null,
            model: el.querySelector("#b-model").value.trim() || null });
          draft = { objetivo, spec: r.spec, provider: r.provider, attempts: r.attempts, warnings: r.warnings, channel_id: draft?.channel_id ?? null };
          saveDraft(); draw();
          toast(r.attempts > 1 ? `Agente gerado (JSON corrigido em ${r.attempts} tentativas)` : "Agente gerado", "xp");
        } catch (err) {
          el.querySelector("#gen-out").innerHTML = `<p class="down">✗ ${esc(err.message)}</p>
            ${err.status === 503 ? `<p class="dim">Confira a aba <a href="#/ai/motor">Motor LLM</a>.</p>` : ""}`;
        } finally { btn.disabled = false; btn.textContent = "✦ Gerar Agente"; }
      } else if (t.closest("[data-blank]")) {
        draft = { objetivo: el.querySelector("#objetivo").value, channel_id: null, spec: {
          nome: "", papel: "", system_prompt: "", ferramentas: [], passos_execucao: [], criterio_conclusao: "", max_steps: 6 } };
        saveDraft(); draw();
      } else if (t.closest("[data-discard]")) {
        if (await confirmBox("Descartar o agente em edição?", "Descartar")) { sessionStorage.removeItem(DRAFT_KEY); draft = null; draw(); }
      } else if (t.closest("[data-save-agent]")) {
        collect();
        const { nome, modo, ...spec } = draft.spec;
        if (!nome) throw new Error("Informe o nome do agente");
        if (!spec.system_prompt || !spec.passos_execucao.length || !spec.criterio_conclusao) throw new Error("Preencha system prompt, passos e critério de conclusão");
        const a = await api.post("/agents", { name: nome, description: spec.papel, kind: "agent", runner: "worker", status: "active",
          channel_id: draft.channel_id, tags: ["orquestrador"], config: { ...spec, modo: modo || "" } });
        sessionStorage.removeItem(DRAFT_KEY);
        sessionStorage.setItem("studio.execAgent", String(a.id));
        toast(`Agente "${esc(a.name)}" salvo`, "xp");
        ctx.go("#/ai/executar");
      }
    } catch (err) { toastErr(err); }
  });
  draw();
}

// ------------------------------------------------------------------ Executor & histórico
async function renderExecutor(el) {
  const workers = await api.get("/agents", {}).then((all) => all.filter((a) => a.runner === "worker"));
  let selected = Number(sessionStorage.getItem("studio.execAgent")) || workers[0]?.id || null;
  if (!workers.some((w) => w.id === selected)) selected = workers[0]?.id || null;
  let runs = [];

  const head = `<div class="page-head"><h1><i class="ico" data-ico="robot" style="width:28px;height:28px"></i> TI & IA</h1></div>${aiTabs("executar")}`;
  if (!workers.length) {
    el.innerHTML = `${head}<section class="panel"><p class="empty">Nenhum agente trabalhador salvo ainda.</p>
      <div class="row" style="justify-content:center"><a class="btn primary" href="#/ai/criar">✦ Criar agente</a></div></section>`;
    return;
  }
  const agentInfo = (a) => `
    <small class="dim">${esc(a.description || a.config.papel || "")}</small>
    <div class="row" style="gap:6px;flex-wrap:wrap;margin-top:6px">${(a.config.ferramentas || []).map((t) => `<span class="tag">${esc(t)}</span>`).join("") || `<span class="dim">sem ferramentas</span>`}</div>
    <small>Máx. ${a.config.max_steps} passos · motor ${esc(a.config.modo ? MODE_LABEL[a.config.modo] : "padrão")}${a.config.modelo ? " · " + esc(a.config.modelo) : ""} · <a href="#/ai/${a.id}">editar</a></small>
    <details style="margin-top:6px"><summary>Plano</summary><ol>${(a.config.passos_execucao || []).map((s) => `<li>${esc(s)}</li>`).join("")}</ol>
      <small><b>Concluído quando:</b> ${esc(a.config.criterio_conclusao || "—")}</small></details>`;

  el.innerHTML = `${head}
    <div class="grid" style="grid-template-columns:minmax(0,3fr) minmax(260px,2fr);align-items:start" id="ex-layout">
      <div class="stack">
        <section class="panel">
          <h2>EXECUTAR AGENTE</h2>
          <div class="field"><label>Agente</label><select id="ex-agent">${workers.map((w) => `<option value="${w.id}" ${w.id === selected ? "selected" : ""}>${esc(w.name)}</option>`).join("")}</select></div>
          <div id="ex-info"></div>
          <div class="field" style="margin-top:10px"><label for="ex-input">Demanda / texto (para comparar documentos, separe-os com uma linha ---)</label>
            <textarea id="ex-input" style="min-height:150px" placeholder="Cole aqui o texto, os dados ou a tarefa..."></textarea></div>
          <div class="row" style="flex-wrap:wrap">
            <label class="btn sm ghost" style="cursor:pointer">📄 Carregar arquivo<input type="file" id="ex-file" accept=".txt,.md,.csv,.json,.tsv,.log,.xml,.html" hidden></label>
            <small class="dim" id="ex-file-name"></small><span class="spacer"></span>
            <button class="btn primary" data-exec>▶ Executar</button></div>
        </section>
        <section class="panel"><div class="panel-title"><h2>LOG DE PASSOS</h2><small class="dim" id="ex-meta"></small></div>
          <div id="ex-out"><p class="empty">Execute um agente para ver cada passo: pensamento, ferramenta, resultado e resposta final.</p></div></section>
      </div>
      <section class="panel"><div class="panel-title"><h2>HISTÓRICO</h2><button class="btn sm ghost" data-clear>Limpar</button></div><div id="ex-runs"></div></section>
    </div>`;
  if (window.matchMedia("(max-width: 900px)").matches) el.querySelector("#ex-layout").style.gridTemplateColumns = "1fr";

  const showRun = (r) => {
    el.querySelector("#ex-meta").textContent = `${fmtDateTime(r.started_at)} · ${r.duration_ms != null ? (r.duration_ms / 1000).toFixed(1) + "s" : "..."}`;
    el.querySelector("#ex-out").innerHTML = `${stepsHtml(r.steps)}
      <h3 style="margin-top:12px" class="${r.status === "error" ? "down" : "up"}">${r.status === "error" ? "✗ ERRO" : "✓ RESULTADO FINAL"}</h3>
      <pre class="output">${esc(r.status === "error" ? r.error : r.output) || "(vazio)"}</pre>
      ${r.status === "error" && /Ollama|respond/i.test(r.error) ? `<p class="dim">Confira a aba <a href="#/ai/motor">Motor LLM</a>.</p>` : ""}
      ${r.status === "success" ? `<div class="row" style="justify-content:flex-end"><button class="btn sm ghost" data-copy="${r.id}">Copiar resultado</button></div>` : ""}`;
  };
  const loadRuns = async () => {
    runs = await api.get(`/agents/${selected}/runs`, { limit: 30 });
    el.querySelector("#ex-runs").innerHTML = runs.length ? `<ul class="list">${runs.map((r) => `<li data-run="${r.id}" style="cursor:pointer">
      <span class="run-${esc(r.status)}">●</span>
      <div class="grow"><div class="title">${esc((r.input || "(sem entrada)").split("\n")[0].slice(0, 60))}</div>
        <small>${fmtDateTime(r.started_at)} · ${r.steps.length} passo(s)${r.duration_ms != null ? ` · ${(r.duration_ms / 1000).toFixed(1)}s` : ""}</small></div>
      <span class="badge">${r.status === "success" ? "OK" : r.status === "error" ? "ERRO" : "..."}</span></li>`).join("")}</ul>` : `<p class="empty">Nenhuma execução.</p>`;
  };
  const selectAgent = async () => {
    const a = workers.find((w) => w.id === selected);
    sessionStorage.setItem("studio.execAgent", String(selected));
    el.querySelector("#ex-info").innerHTML = agentInfo(a);
    await loadRuns();
  };

  el.addEventListener("change", async (e) => {
    try {
      if (e.target.id === "ex-agent") { selected = Number(e.target.value); await selectAgent(); }
      else if (e.target.id === "ex-file") {
        const file = e.target.files[0];
        if (!file) return;
        if (file.size > 200_000) throw new Error("Arquivo grande demais (máx. 200 KB de texto)");
        const text = await file.text();
        const box = el.querySelector("#ex-input");
        box.value = box.value.trim() ? `${box.value.trim()}\n---\n${text}` : text;
        el.querySelector("#ex-file-name").textContent = `${file.name} carregado`;
        e.target.value = "";
      }
    } catch (err) { toastErr(err); }
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      if (t.closest("[data-exec]")) {
        const btn = t.closest("[data-exec]"); btn.disabled = true; btn.textContent = "Executando...";
        el.querySelector("#ex-out").innerHTML = `<p class="pixel run-running">Agente trabalhando... cada passo é uma chamada ao modelo (local pode levar alguns minutos).</p>`;
        try {
          const r = await api.post(`/agents/${selected}/run`, { input: el.querySelector("#ex-input").value });
          showRun(r);
          toast(r.status === "success" ? "Agente concluiu o trabalho" : "Execução falhou", r.status === "success" ? "xp" : "err");
          await loadRuns();
        } finally { btn.disabled = false; btn.textContent = "▶ Executar"; }
      } else if (t.closest("[data-run]")) {
        showRun(runs.find((r) => r.id === Number(t.closest("[data-run]").dataset.run)));
        el.querySelector("#ex-out").scrollIntoView({ behavior: "smooth", block: "start" });
      } else if (t.closest("[data-copy]")) {
        const r = runs.find((x) => x.id === Number(t.closest("[data-copy]").dataset.copy));
        await navigator.clipboard?.writeText(r?.output || ""); toast("Copiado");
      } else if (t.closest("[data-clear]")) {
        if (await confirmBox("Apagar o histórico deste agente?", "Apagar")) { await api.del(`/agents/${selected}/runs`); await loadRuns(); }
      }
    } catch (err) { toastErr(err); }
  });
  await selectAgent();
}
