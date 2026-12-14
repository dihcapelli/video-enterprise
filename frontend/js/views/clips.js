// Cortes: de um vídeo longo para Shorts, Reels e TikToks (itens filhos na produção).
// Passo 1: opções (quantos, plataformas, duração, datas) e geração (IA ou copiar/colar no claude.ai).
// Passo 2: revisão (editar, desmarcar, plataforma e data de cada corte) e criação dos itens.
import { api } from "../api.js";
import { esc, formModal, modal, toast, toastErr, today } from "../ui.js";
import { copyText } from "./stage_ai.js";

const addDays = (s, n) => { const d = new Date(`${s}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
const ENGINE = { claude: "API do Claude", llm: "Motor LLM" };

/** Abre os cortes do item. Resolve com o número de itens criados (0 se nada mudou). */
export async function clipsModal(itemId) {
  const st = await api.get(`/items/${itemId}/clips`);
  const anyEngine = st.engines.claude || st.engines.llm;
  const opts = { quantidade: 3, duracao_s: 60, platform_ids: st.platforms.map((p) => p.id),
    start: addDays(today(), 1), every: 1 };
  let cortes = null; // depois de gerar: [{...campos, on, platform_id, planned_publish_date}]
  let created = 0;
  let busy = false;
  let root = null;

  const payload = () => ({ quantidade: opts.quantidade, duracao_s: opts.duracao_s, platform_ids: opts.platform_ids });
  const withDefaults = (list) => list.map((c, i) => ({ ...c, on: true,
    platform_id: opts.platform_ids.length === 1 ? opts.platform_ids[0] : null,
    planned_publish_date: addDays(opts.start, i * opts.every) }));

  const optionsHtml = () => `
    ${st.has_script ? `<p class="dim" style="margin-top:0">A IA lê o <b>roteiro aprovado</b> de "${esc(st.title)}" e o briefing do canal.</p>`
      : `<p class="clip-warn">Este item ainda não tem <b>Roteiro aprovado</b> na esteira com IA. Os cortes vão sair só da pauta e do título, bem mais fracos. O ideal é aprovar o roteiro antes.</p>`}
    ${st.clips ? `<p class="dim">Este item já tem ${st.clips} corte(s). Os novos são somados a eles.</p>` : ""}
    <div class="clip-opts">
      <div class="field"><label for="clip-n">Quantos cortes</label>
        <select id="clip-n" data-o="quantidade">${Array.from({ length: st.max }, (_, i) => i + 1).map((n) => `<option value="${n}" ${n === opts.quantidade ? "selected" : ""}>${n}</option>`).join("")}</select></div>
      <div class="field"><label for="clip-d">Duração de cada um</label>
        <select id="clip-d" data-o="duracao_s">${st.durations.map((d) => `<option value="${d}" ${d === opts.duracao_s ? "selected" : ""}>${d} segundos</option>`).join("")}</select></div>
      <div class="field"><label for="clip-s">1º corte vai ao ar em</label>
        <input id="clip-s" type="date" data-o="start" value="${esc(opts.start)}"></div>
      <div class="field"><label for="clip-e">Os seguintes, a cada</label>
        <select id="clip-e" data-o="every">${[1, 2, 3, 7].map((d) => `<option value="${d}" ${d === opts.every ? "selected" : ""}>${d} dia(s)</option>`).join("")}</select></div>
    </div>
    <div class="field"><span class="clip-label">Plataformas</span>
      <div class="chips" style="margin:6px 0 0">${st.platforms.map((p) => `<label class="chip ${opts.platform_ids.includes(p.id) ? "on" : ""}">
        <input type="checkbox" data-clip-pf="${p.id}" ${opts.platform_ids.includes(p.id) ? "checked" : ""} class="sr-only"> ${esc(p.label)}</label>`).join("")}</div></div>
    <p class="dim" style="font-size:17px">Os cortes começam na etapa <b>${esc(st.start_stage || "inicial")}</b> (já nascem com roteiro), em formato Short.</p>
    <div class="row clip-go">
      ${anyEngine ? `<button class="btn primary" data-gen ${busy ? "disabled" : ""}>${busy ? "Gerando..." : "✦ Gerar com IA"}</button>` : ""}
      <button class="btn sm" data-copy>📋 Copiar prompt</button>
      <button class="btn sm" data-paste>Colar resposta</button>
    </div>
    <p class="dim" style="font-size:16px;margin-bottom:0">${anyEngine
      ? `IA: ${[st.engines.claude && ENGINE.claude, st.engines.llm && st.engines.llm_label].filter(Boolean).map(esc).join(" → ")}. Sem IA, copie o prompt para um chat do claude.ai e cole a resposta.`
      : "Nenhuma IA configurada no servidor: copie o prompt para um chat do claude.ai e cole a resposta aqui."}</p>`;

  const reviewHtml = () => {
    const pfOpts = (cur) => [`<option value="">Todas (geral)</option>`,
      ...st.platforms.map((p) => `<option value="${p.id}" ${p.id === cur ? "selected" : ""}>${esc(p.label)}</option>`)].join("");
    const n = cortes.filter((c) => c.on).length;
    return `<p class="dim" style="margin-top:0">Revise, ajuste e desmarque o que não quiser. Cada corte marcado vira um item na produção.</p>
      <ol class="clip-list">${cortes.map((c, i) => `<li class="clip ${c.on ? "" : "off"}">
        <label class="clip-on"><input type="checkbox" data-on="${i}" ${c.on ? "checked" : ""}> usar</label>
        <div class="field"><label for="clip-t${i}">Título</label><input id="clip-t${i}" data-c="${i}" data-k="titulo" maxlength="160" value="${esc(c.titulo)}"></div>
        <div class="clip-row">
          <div class="field"><label for="clip-p${i}">Plataforma</label><select id="clip-p${i}" data-c="${i}" data-k="platform_id">${pfOpts(c.platform_id)}</select></div>
          <div class="field"><label for="clip-w${i}">Publicar em</label><input id="clip-w${i}" type="date" data-c="${i}" data-k="planned_publish_date" value="${esc(c.planned_publish_date || "")}"></div>
        </div>
        <div class="field"><label for="clip-g${i}">Gancho (3 s)</label><input id="clip-g${i}" data-c="${i}" data-k="gancho" maxlength="300" value="${esc(c.gancho)}"></div>
        <div class="field"><label for="clip-r${i}">Roteiro do corte</label><textarea id="clip-r${i}" data-c="${i}" data-k="roteiro" maxlength="4000">${esc(c.roteiro)}</textarea></div>
        <p class="dim clip-meta">${c.trecho_origem ? `Trecho do longo: ${esc(c.trecho_origem)}` : ""}${c.texto_na_tela ? ` · Texto na tela: ${esc(c.texto_na_tela)}` : ""}${c.chamada_para_o_longo ? ` · Chamada: ${esc(c.chamada_para_o_longo)}` : ""}</p>
      </li>`).join("")}</ol>
      <div class="row clip-go">
        <button class="btn ghost" data-back>◀ Voltar às opções</button>
        <button class="btn primary" data-create ${n && !busy ? "" : "disabled"}>${busy ? "Criando..." : `Criar ${n} item(ns)`}</button>
      </div>`;
  };

  const paint = () => { root.querySelector("[data-clip-body]").innerHTML = cortes ? reviewHtml() : optionsHtml(); };
  const close = () => root.querySelector("[data-close]")?.click();

  const done = modal({
    title: `✂ Cortes de "${st.title}"`, wide: true, body: `<div data-clip-body>${optionsHtml()}</div>`,
    actions: [{ label: "Fechar", cls: "ghost", value: true }],
    onMount: (r) => {
      root = r;
      const body = r.querySelector("[data-clip-body]");
      body.addEventListener("change", (e) => {
        const t = e.target;
        if (t.matches("[data-o]")) {
          const k = t.dataset.o;
          opts[k] = k === "start" ? t.value : Number(t.value);
        } else if (t.matches("[data-clip-pf]")) {
          const id = Number(t.dataset.clipPf);
          opts.platform_ids = t.checked ? [...opts.platform_ids, id] : opts.platform_ids.filter((x) => x !== id);
          t.closest(".chip").classList.toggle("on", t.checked);
        } else if (t.matches("[data-on]")) {
          cortes[Number(t.dataset.on)].on = t.checked; paint();
        } else if (t.matches("[data-c]")) {
          const c = cortes[Number(t.dataset.c)];
          c[t.dataset.k] = t.dataset.k === "platform_id" ? (t.value ? Number(t.value) : null) : t.value;
        }
      });
      body.addEventListener("input", (e) => {
        const t = e.target;
        if (t.matches("[data-c]") && t.dataset.k !== "platform_id") cortes[Number(t.dataset.c)][t.dataset.k] = t.value;
      });
      body.addEventListener("click", async (e) => {
        const t = e.target;
        try {
          if (t.closest("[data-gen]") && !busy) {
            busy = true; paint();
            try {
              const out = await api.post(`/items/${itemId}/clips/generate`, payload());
              cortes = withDefaults(out.cortes);
              toast(`${out.cortes.length} corte(s) propostos (${ENGINE[out.engine]}${out.model ? ` · ${out.model}` : ""}).`);
            } finally { busy = false; paint(); }
          } else if (t.closest("[data-copy]")) {
            await copyText((await api.post(`/items/${itemId}/clips/prompt`, payload())).text);
          } else if (t.closest("[data-paste]")) {
            const out = await formModal({ title: "Colar resposta do claude.ai", submitLabel: "Ler cortes",
              fields: [{ name: "resposta", label: "Resposta (o bloco ```json, pode colar com texto em volta)", type: "textarea", required: true }],
              onSubmit: (d) => api.post(`/items/${itemId}/clips/parse`, { resposta: d.resposta, quantidade: opts.quantidade }) });
            if (out && out.cortes) { cortes = withDefaults(out.cortes); paint(); }
          } else if (t.closest("[data-back]")) {
            cortes = null; paint();
          } else if (t.closest("[data-create]") && !busy) {
            const chosen = cortes.filter((c) => c.on);
            if (chosen.some((c) => !c.titulo.trim())) throw new Error("Todo corte marcado precisa de título.");
            busy = true; paint();
            try {
              const out = await api.post(`/items/${itemId}/clips`, { cortes: chosen.map(({ on, ...c }) => ({
                ...c, titulo: c.titulo.trim(), planned_publish_date: c.planned_publish_date || null })) });
              created = out.created.length;
              toast(`${created} corte(s) criado(s) na produção!`, "xp");
              close();
            } finally { busy = false; if (!created) paint(); }
          }
        } catch (err) { toastErr(err); }
      });
    },
  });
  await done;
  return created;
}
