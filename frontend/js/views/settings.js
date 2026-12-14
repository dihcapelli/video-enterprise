// Ajustes: XP por tarefa, curva de level, limites de alerta e conexão com a API.
import { api, session } from "../api.js";
import { confirmBox, esc, fmtDateTime, formHtml, formModal, modal, readForm, toast, toastErr } from "../ui.js";

export async function render(el, _p, ctx) {
  const s = await api.get("/settings");
  const fields = [
    { name: "task_xp_default", label: "XP padrão por tarefa", type: "number", min: 0, value: s.task_xp_default },
    { name: "level_base_xp", label: "XP do level 1 → 2", type: "number", min: 10, value: s.level_base_xp },
    { name: "level_growth", label: "Crescimento por level (1.0–3.0)", type: "number", step: "0.05", min: 1, value: s.level_growth },
    { name: "stall_days", label: "Dias sem movimento = parado", type: "number", min: 1, value: s.stall_days },
    { name: "due_soon_days", label: "Avisar prazo com N dias", type: "number", min: 0, value: s.due_soon_days },
    { name: "idle_days", label: "Calendário: dias sem publicar = aviso (plataformas sem meta)", type: "number", min: 1, value: s.idle_days },
    { name: "publish_risk_days", label: "Calendário: vai ao ar em até N dias fora da última etapa = em risco", type: "number", min: 0, value: s.publish_risk_days },
    { name: "currency", label: "Moeda (ISO)", value: s.currency },
  ];
  const checkFields = [
    { name: "checklist_on", label: "Exigir o checklist ao concluir a última etapa (publicar)", type: "checkbox", value: s.checklist_on, full: true },
    { name: "checklist_questions", label: "Perguntas (uma por linha, até 15)", type: "textarea", value: s.checklist_questions, full: true },
  ];
  el.innerHTML = `
    <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › AJUSTES</div>
    <div class="page-head"><h1>AJUSTES</h1></div>
    <div class="grid cols-2">
      <section class="panel"><h2>XP, LEVEL E ALERTAS</h2>
        <div id="cfg">${formHtml(fields)}</div>
        <p class="dim" style="font-size:17px">XP por etapa de produção é configurado em cada pipeline.
          Tarefas podem ter XP próprio; sem valor, usam o padrão acima.</p>
        <button class="btn primary" data-save>Salvar</button>
      </section>
      <section class="panel"><h2>CHECKLIST ANTES DE PUBLICAR</h2>
        <p class="dim" style="font-size:17px;margin-top:0">Ligado, o "Concluir" da última etapa só publica depois de alguém
          marcar cada pergunta como "ok" ou "não se aplica" (fica no histórico do item). Desligado, o Concluir funciona direto.</p>
        <div id="chk-cfg" class="chk-cfg">${formHtml(checkFields)}</div>
        <button class="btn primary" data-save-check>Salvar checklist</button>
      </section>
      <section class="panel"><h2>CURVA DE LEVEL</h2><div class="table-wrap" id="curve"></div></section>
      <section class="panel"><h2>MINHA SENHA</h2>
        <p class="dim" style="font-size:18px">A senha tranca a sua sala. Ao trocar, as sessões abertas em outros aparelhos saem.</p>
        <form id="pwd" class="form-grid" data-nosubmit>
          <div class="field"><label for="pw-cur">Senha atual</label><input id="pw-cur" name="current" type="password" autocomplete="current-password"></div>
          <div class="field"><label for="pw-new">Nova senha (mín. 4)</label><input id="pw-new" name="new" type="password" autocomplete="new-password"></div>
          <div class="field"><label for="pw-conf">Repita a nova</label><input id="pw-conf" name="confirm" type="password" autocomplete="new-password"></div>
        </form>
        <button class="btn primary" data-pwd>Trocar senha</button>
      </section>
      <section class="panel" id="push"><h2>AVISOS NO CELULAR</h2><p class="empty pixel">Carregando...</p></section>
      <section class="panel" id="integ"><h2>INTEGRAÇÕES (N8N, MAKE...)</h2><p class="empty pixel">Carregando...</p></section>
      <section class="panel"><h2>CONEXÃO (APP / DOMÍNIO)</h2>
        <p class="dim" style="font-size:18px">Deixe vazio para usar o mesmo servidor. Num app mobile, aponte para o seu domínio (ex.: https://studio.seudominio.com).</p>
        <div class="field"><label for="apibase">URL base da API</label>
          <input id="apibase" value="${esc(localStorage.getItem("studio.apiBase") || "")}" placeholder="(mesma origem)"></div>
        <button class="btn" data-api>Salvar e recarregar</button>
      </section>
    </div>`;

  const loadCurve = async () => {
    const c = await api.get("/xp/curve", { levels: 20 });
    el.querySelector("#curve").innerHTML = `<table><thead><tr><th>Level</th><th class="num">XP acumulado</th><th class="num">Tarefas padrão*</th></tr></thead>
      <tbody>${c.map((r) => `<tr><td>Lv ${r.level}</td><td class="num">${r.xp}</td>
        <td class="num">${ctx.settings.task_xp_default ? Math.ceil(r.xp / ctx.settings.task_xp_default) : "—"}</td></tr>`).join("")}</tbody></table>
      <small class="dim">* nº de tarefas com XP padrão para alcançar o level.</small>`;
  };
  await loadCurve();
  const push = pushPanel(el.querySelector("#push"));
  const integ = integrationsPanel(el.querySelector("#integ"));
  await Promise.all([push.draw(), integ.draw()]);

  el.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-save]")) {
        ctx.settings = await api.patch("/settings", readForm(el.querySelector("#cfg"), fields));
        toast("Ajustes salvos");
        await Promise.all([loadCurve(), ctx.refreshHud()]);
      }
      if (e.target.closest("[data-save-check]")) {
        ctx.settings = await api.patch("/settings", readForm(el.querySelector("#chk-cfg"), checkFields));
        el.querySelector("#chk-cfg [name='checklist_questions']").value = ctx.settings.checklist_questions;
        toast(ctx.settings.checklist_on ? "Checklist salvo (ligado)" : "Checklist salvo (desligado)");
      }
      if (e.target.closest("[data-pwd]")) {
        const f = Object.fromEntries(new FormData(el.querySelector("#pwd")));
        if (!f.current || !f.new) throw new Error("Preencha a senha atual e a nova");
        if (f.new !== f.confirm) throw new Error("As senhas novas não conferem");
        const r = await api.post("/auth/password", { current: f.current, new: f.new });
        session.start(session.directorId, r.token);
        el.querySelector("#pwd").reset();
        toast("Senha trocada!", "xp");
      }
      if (await push.click(e)) return;
      if (await integ.click(e)) return;
      if (e.target.closest("[data-api]")) {
        const v = el.querySelector("#apibase").value.trim();
        v ? localStorage.setItem("studio.apiBase", v) : localStorage.removeItem("studio.apiBase");
        location.reload();
      }
    } catch (err) { toastErr(err); }
  });
}


// ---------------------------------------------------------------- avisos no celular (web push)
const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const standalone = () => window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone === true;
const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function deviceName() {
  const ua = navigator.userAgent;
  const os = /android/i.test(ua) ? "Android" : isIOS() ? (/ipad/i.test(ua) ? "iPad" : "iPhone")
    : /windows/i.test(ua) ? "Windows" : /mac os/i.test(ua) ? "Mac" : /linux/i.test(ua) ? "Linux" : "Aparelho";
  const br = /edg\//i.test(ua) ? "Edge" : /firefox|fxios/i.test(ua) ? "Firefox" : /samsungbrowser/i.test(ua) ? "Samsung"
    : /chrome|crios/i.test(ua) ? "Chrome" : /safari/i.test(ua) ? "Safari" : "";
  return br ? `${os} · ${br}` : os;
}

function keyBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function currentSub() {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.getRegistration();
  return reg ? reg.pushManager.getSubscription() : null;
}

function pushPanel(box) {
  let st = null;
  let mine = null; // inscrição deste aparelho (endpoint)

  const why = () => {
    if (!st.configured) return `O servidor ainda não tem as chaves de push. Rode <code>python tools/gerar_chaves_push.py</code>
      e coloque <code>VAPID_PUBLIC_KEY</code>, <code>VAPID_PRIVATE_KEY</code> e <code>VAPID_SUBJECT</code> nas variáveis do Render (e no .env).`;
    if (location.protocol !== "https:" && !["localhost", "127.0.0.1"].includes(location.hostname))
      return "Avisos no celular só funcionam com HTTPS. Abra o Studio pelo endereço do Render.";
    if (isIOS() && !standalone()) return "No iPhone/iPad (iOS 16.4 ou mais novo): toque em Compartilhar → <b>Adicionar à Tela de Início</b> e abra o Studio pelo ícone. Depois volte aqui.";
    if (!pushSupported()) return "Este navegador não aceita avisos. No Android use o Chrome; no iPhone, o Studio pela Tela de Início.";
    if (Notification.permission === "denied") return "As notificações estão bloqueadas para este site. Libere nas configurações do navegador e tente de novo.";
    return "";
  };

  const draw = async () => {
    try {
      st = await api.get("/push");
      mine = (await currentSub().catch(() => null))?.endpoint || null;
    } catch (err) { box.innerHTML = `<h2>AVISOS NO CELULAR</h2><p class="empty">${esc(err.message)}</p>`; return; }
    const block = why();
    const here = mine && st.devices.find((d) => mine.endsWith(d.endpoint_tail));
    const on = st.types.filter((t) => t.mail && t.push).length;
    box.innerHTML = `<h2>AVISOS NO CELULAR</h2>
      <p class="dim" style="font-size:18px;margin-top:0">Os avisos do Correio que você escolher chegam como notificação. Tocar nela abre o Studio na tela certa.</p>
      ${block ? `<p class="empty" style="text-align:left">${block}</p>` : ""}
      <div class="row" style="gap:6px;flex-wrap:wrap">
        ${here ? `<button class="btn sm ghost" data-push-off>Desativar neste aparelho</button>`
          : `<button class="btn sm primary" data-push-on ${block ? "disabled" : ""}>Ativar neste aparelho</button>`}
        <button class="btn sm" data-push-test ${st.configured && st.devices.length ? "" : "disabled"}>Enviar teste</button>
        <button class="btn sm" data-push-types>Escolher avisos (${on} ligados)</button>
      </div>
      ${st.devices.length ? `<ul class="list" style="margin-top:10px">${st.devices.map((d) => `<li>
        <div class="grow"><div class="title">📱 ${esc(d.device)}${here && here.id === d.id ? ` <span class="badge">este aparelho</span>` : ""}</div>
          <small class="dim">Ativado ${esc(fmtDateTime(d.created_at))}${d.last_sent_at ? ` · último aviso ${esc(fmtDateTime(d.last_sent_at))}` : ""}</small>
          ${d.failures ? `<small style="color:var(--red)">⚠ ${d.failures} falha(s): ${esc(d.last_error)}</small>` : ""}</div>
        <button class="btn sm ghost" data-push-del="${d.id}" aria-label="Desativar ${esc(d.device)}">X</button></li>`).join("")}</ul>`
        : `<p class="empty" style="margin-top:10px">Nenhum aparelho ativado.</p>`}`;
  };

  const activate = async () => {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") throw new Error("Permissão de notificação não concedida.");
    const reg = await navigator.serviceWorker.register("sw.js").then(() => navigator.serviceWorker.ready);
    let sub = await reg.pushManager.getSubscription();
    const key = keyBytes(st.public_key);
    if (sub) { // chaves do servidor trocadas: refaz a inscrição
      const cur = sub.options?.applicationServerKey && new Uint8Array(sub.options.applicationServerKey);
      if (cur && cur.join() !== key.join()) { await sub.unsubscribe(); sub = null; }
    }
    sub ||= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    const j = sub.toJSON();
    await api.post("/push/subscribe", { endpoint: j.endpoint, keys: j.keys, device: deviceName() });
    toast("Avisos ativados neste aparelho!", "xp");
  };

  const typesModal = () => {
    const byCat = {};
    st.types.forEach((t) => (byCat[t.category] ||= { label: t.category_label, list: [] }).list.push(t));
    return modal({
      title: "Avisos no celular", wide: true,
      body: `<p class="dim" style="margin-top:0">Ligue os tipos que devem chegar no celular. Um tipo desligado no Correio não chega aqui também.</p>
        ${Object.values(byCat).map((g) => `<h3>${esc(g.label).toUpperCase()}</h3>
        <ul class="list types">${g.list.map((t) => `<li>
          <label class="switch"><input type="checkbox" data-ptype="${esc(t.key)}" ${t.push ? "checked" : ""} ${t.mail ? "" : "disabled"}><span></span></label>
          <div class="grow"><div class="title">${esc(t.label)}${t.mail ? "" : ` <span class="badge lock">desligado no Correio</span>`}</div>
            <small>⚡ ${esc(t.trigger)}</small></div></li>`).join("")}</ul>`).join("")}`,
      actions: [{ label: "Fechar", cls: "ghost", value: true }],
      onMount: (m) => m.addEventListener("change", async (e) => {
        const cb = e.target.closest("[data-ptype]");
        if (!cb) return;
        try { st.types = (await api.put("/push/prefs", { prefs: { [cb.dataset.ptype]: cb.checked } })).types; toast("Salvo"); }
        catch (err) { cb.checked = !cb.checked; toastErr(err); }
      }),
    });
  };

  const click = async (e) => {
    const t = e.target;
    if (t.closest("[data-push-on]")) { await activate(); await draw(); return true; }
    if (t.closest("[data-push-off]")) {
      const sub = await currentSub();
      if (sub) { await api.post("/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => {}); await sub.unsubscribe(); }
      toast("Avisos desativados neste aparelho"); await draw(); return true;
    }
    const del = t.closest("[data-push-del]");
    if (del) {
      await api.del(`/push/devices/${del.dataset.pushDel}`);
      const sub = await currentSub();
      if (sub && !(await api.get("/push")).devices.some((d) => sub.endpoint.endsWith(d.endpoint_tail))) await sub.unsubscribe();
      toast("Aparelho desativado"); await draw(); return true;
    }
    if (t.closest("[data-push-test]")) {
      const r = await api.post("/push/test", {});
      toast(r.failed || r.removed ? `Enviado: ${r.sent} · falhou: ${r.failed} · removidos: ${r.removed}` : `Teste enviado para ${r.sent} aparelho(s)`, r.failed ? "err" : "");
      await draw(); return true;
    }
    if (t.closest("[data-push-types]")) { await typesModal(); await draw(); return true; }
    return false;
  };

  return { draw, click };
}


// ---------------------------------------------------------------- chaves de integração (n8n, Make...)
function integrationsPanel(box) {
  let st = null;
  const apiRoot = () => `${(localStorage.getItem("studio.apiBase") || location.origin).replace(/\/$/, "")}/api`;

  const draw = async () => {
    try { st = await api.get("/integrations"); }
    catch (err) { box.innerHTML = `<h2>INTEGRAÇÕES (N8N, MAKE...)</h2><p class="empty">${esc(err.message)}</p>`; return; }
    const label = Object.fromEntries(st.scopes.map((x) => [x.key, x.label]));
    box.innerHTML = `<h2>INTEGRAÇÕES (N8N, MAKE...)</h2>
      <p class="dim" style="font-size:18px;margin-top:0">Uma chave deixa o n8n (ou Make, Zapier) criar coisas no Studio em seu nome,
        só no que você liberar. O que ela fizer aparece no Correio com "via nome-da-chave". Até ${st.rate_per_min} chamadas por minuto.</p>
      <div class="row" style="gap:6px"><button class="btn sm primary" data-integ-new>+ Nova chave</button></div>
      ${st.keys.length ? `<ul class="list" style="margin-top:10px">${st.keys.map((k) => `<li>
        <div class="grow"><div class="title">🔑 ${esc(k.name)} <code>${esc(k.prefix)}…</code>
          ${k.revoked ? `<span class="badge lock">revogada</span>` : ""}</div>
          <small class="dim">${k.scopes.map((x) => esc(label[x] || x)).join(" · ")}</small>
          <small class="dim">Criada ${esc(fmtDateTime(k.created_at))}${k.last_used_at ? ` · último uso ${esc(fmtDateTime(k.last_used_at))} · ${k.uses} chamada(s)` : " · nunca usada"}</small></div>
        ${k.revoked ? "" : `<button class="btn sm ghost" data-integ-revoke="${k.id}" aria-label="Revogar ${esc(k.name)}">Revogar</button>`}</li>`).join("")}</ul>`
        : `<p class="empty" style="margin-top:10px">Nenhuma chave criada.</p>`}`;
  };

  const showToken = (k) => modal({
    title: "Chave criada", wide: true,
    body: `<p><b>Copie agora:</b> este token não aparece de novo. Guarde-o nas credenciais do n8n, nunca em planilhas ou mensagens.</p>
      <div class="field"><label for="integ-token">Token</label><input id="integ-token" readonly value="${esc(k.token)}"></div>
      <h3>NO N8N</h3>
      <p class="dim" style="font-size:18px">Nó <b>HTTP Request</b> · Authentication: <b>Header Auth</b> com
        Name <code>Authorization</code> e Value <code>Bearer</code> + espaço + o token. Exemplos:</p>
      <ul class="list">
        <li><div class="grow"><div class="title">Testar a chave</div><small><code>GET ${esc(apiRoot())}/integrations/me</code></small></div></li>
        ${k.scopes.includes("notify") ? `<li><div class="grow"><div class="title">Aviso no Correio</div>
          <small><code>POST ${esc(apiRoot())}/integrations/notify</code> · JSON <code>{"title": "Fluxo terminou", "body": "detalhes"}</code></small></div></li>` : ""}
        ${k.scopes.includes("tasks:create") ? `<li><div class="grow"><div class="title">Nova tarefa</div>
          <small><code>POST ${esc(apiRoot())}/tasks</code> · JSON <code>{"title": "Revisar roteiro", "channel_id": 1}</code></small></div></li>` : ""}
        ${k.scopes.includes("ideas:create") ? `<li><div class="grow"><div class="title">Nova ideia</div>
          <small><code>POST ${esc(apiRoot())}/ideas</code> · JSON <code>{"title": "Tema sugerido"}</code></small></div></li>` : ""}
        ${k.scopes.includes("items:create") ? `<li><div class="grow"><div class="title">Novo item de produção</div>
          <small><code>POST ${esc(apiRoot())}/items</code> · JSON <code>{"title": "Vídeo novo", "channel_id": 1}</code></small></div></li>` : ""}
        ${k.scopes.includes("channels:read") ? `<li><div class="grow"><div class="title">Lista de canais (IDs)</div>
          <small><code>GET ${esc(apiRoot())}/channels</code></small></div></li>` : ""}
      </ul>`,
    actions: [
      { label: "Copiar token", cls: "gold", onClick: async () => {
        try { await navigator.clipboard.writeText(k.token); toast("Token copiado"); }
        catch { document.querySelector("#integ-token")?.select(); toast("Selecionado: use Ctrl+C"); }
        return false;
      } },
      { label: "Já guardei", cls: "primary", value: true }],
  });

  const create = async () => {
    const fields = [
      { name: "name", label: "Nome (ex.: n8n)", value: "n8n", required: true, maxlength: 60, full: true },
      ...st.scopes.map((x) => ({ name: `scope_${x.key}`, label: x.label, type: "checkbox", value: x.key !== "items:create", full: true })),
    ];
    const k = await formModal({
      title: "Nova chave de integração", submitLabel: "Criar chave", fields,
      onSubmit: (d) => api.post("/integrations", {
        name: d.name, scopes: st.scopes.map((x) => x.key).filter((key) => d[`scope_${key}`]) }),
    });
    if (k && k.token) { await draw(); await showToken(k); }
  };

  const click = async (e) => {
    const t = e.target;
    if (t.closest("[data-integ-new]")) { await create(); return true; }
    const rv = t.closest("[data-integ-revoke]");
    if (rv) {
      const k = st.keys.find((x) => x.id === Number(rv.dataset.integRevoke));
      if (await confirmBox(`Revogar a chave "${k?.name}"? O que usa ela (n8n...) para de funcionar na hora.`, "Revogar")) {
        await api.post(`/integrations/${rv.dataset.integRevoke}/revoke`, {});
        toast("Chave revogada"); await draw();
      }
      return true;
    }
    return false;
  };

  return { draw, click };
}
