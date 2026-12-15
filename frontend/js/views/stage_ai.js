// Esteira com IA por etapa: versões da etapa atual do item, gerar com IA, modo manual
// (copiar prompt → claude.ai → colar resposta), feedback, edição e aprovação (conclui a etapa + XP).
import { api } from "../api.js";
import { confirmBox, esc, fmtDateTime, formModal, modal, toast, toastErr, xpFeedback } from "../ui.js";
import { withChecklist } from "./checklist.js";

const STATUS = {
  running: ["RODANDO", "info"], draft: ["RASCUNHO", ""], approved: ["APROVADA", "count"],
  discarded: ["DESCARTADA", "lock"], removed: ["REMOVIDA", "lock"], error: ["ERRO", "critical"],
};
const SOURCE = { ia: "IA (API)", manual: "colada do claude.ai", diretor: "escrita por diretor" };
const BRIEFING = [
  ["tema", "Tema / subnicho", "text"],
  ["idioma", "Idioma", "text", "pt-BR"],
  ["publico", "Público", "text"],
  ["formatos", "Formatos", "text", "longo + short"],
  ["numero_ideias", "Nº de ideias na Pesquisa", "number", "10"],
  ["tom_de_voz", "Tom de voz", "textarea"],
  ["estilo_visual", "Estilo visual (animação 2D)", "textarea"],
  ["estilo_thumb", "Estilo das thumbs", "textarea"],
  ["abordagem", "Abordagem", "textarea"],
  ["exemplos_de_temas", "Exemplos de temas", "textarea"],
];
export const FORMAT_OPTIONS = [["", "— do canal —"], ["longo", "Longo"], ["short", "Short"], ["longo+short", "Longo + Short"]];

const badge = (st) => { const [l, c] = STATUS[st] || [st, ""]; return `<span class="badge ${c}">${l}</span>`; };
// Rótulos a partir das chaves do JSON das salas, com os acentos de volta.
const ACCENTS = { descricao: "descrição", animacao: "animação", narracao: "narração", duracao: "duração", inicio: "início",
  referencia: "referência", referencias: "referências", composicao: "composição", capitulos: "capítulos", titulo: "título",
  titulos: "títulos", angulo: "ângulo", recomendacao: "recomendação", publicacao: "publicação", producao: "produção",
  afirmacao: "afirmação", sugestao: "sugestão", acao: "ação", video: "vídeo", audio: "áudio", musica: "música",
  cenario: "cenário", edicao: "edição", revisao: "revisão", conferencia: "conferência", correcao: "correção", transicao: "transição", exportacao: "exportação", resolucao: "resolução",
  graficos: "gráficos", grafico: "gráfico", versao: "versão", ideia: "ideia", conteudo: "conteúdo" };
const label = (k) => k.split("_").map((w) => ACCENTS[w] || w).join(" ").toUpperCase();
const empty = (x) => x === undefined || x === null || x === "" || (Array.isArray(x) && !x.length);

/** Mostra qualquer saída JSON em blocos legíveis (textos longos com quebra de linha). */
export function show(v, depth = 0) {
  if (v === null || v === undefined || v === "") return `<span class="dim">—</span>`;
  if (typeof v === "boolean") return v ? "sim" : "não";
  if (typeof v !== "object") return `<span class="pre">${esc(v)}</span>`;
  if (Array.isArray(v)) {
    if (!v.length) return `<span class="dim">—</span>`;
    if (v.every((x) => typeof x !== "object" || x === null)) {
      // Palavras curtas (tags) numa linha só; frases (pendências, fontes) uma por linha.
      if (v.every((x) => String(x ?? "").length <= 40)) return v.map((x) => esc(x)).join(" · ");
      return `<ul style="margin:2px 0;padding-left:18px">${v.map((x) => `<li style="margin:3px 0">${esc(x)}</li>`).join("")}</ul>`;
    }
    return `<ol class="list">${v.map((x) => `<li><div class="grow">${show(x, depth + 1)}</div></li>`).join("")}</ol>`;
  }
  return Object.entries(v).filter(([, x]) => !empty(x)).map(([k, x]) => `<div style="margin:${depth ? 2 : 8}px 0">
    <small class="dim">${esc(label(k))}</small><div>${show(x, depth + 1)}</div></div>`).join("");
}

/** Pesquisa e Embalagem: a aprovação pede para escolher (rádios ao lado de cada opção). */
function choiceHtml(room, c, def) {
  const radio = (name, i, checked, extra) => `<label class="check"><input type="radio" name="${name}" value="${i}" ${checked ? "checked" : ""}> ${extra}</label>`;
  if (room === "pesquisa" && Array.isArray(c.ideias)) {
    const rec = Array.isArray(c.recomendadas) ? c.recomendadas : [];
    return `<h3>ESCOLHA 1 IDEIA</h3><ol class="list">${c.ideias.map((x, i) => `<li><div class="grow">
      ${radio("ideia", i, def.ideia === i, `<b>${esc(x.titulo || `Ideia ${i + 1}`)}</b> ${rec.includes(i) ? `<span class="badge count">★ ${rec.indexOf(i) + 1}ª RECOMENDADA</span>` : ""}`)}
      ${show({ ...x, titulo: undefined })}</div></li>`).join("")}</ol>
      ${c.recomendacao ? `<p class="dim">${esc(c.recomendacao)}</p>` : ""}`;
  }
  if (room === "embalagem" && Array.isArray(c.titulos)) {
    const rest = { ...c, titulos: undefined, thumbs: undefined, recomendacao: undefined };
    return `<h3>ESCOLHA O TÍTULO</h3><ul class="list">${c.titulos.map((x, i) => `<li><div class="grow">
      ${radio("titulo", i, def.titulo === i, `<b>${esc(x.texto || "")}</b>`)}<div class="dim">${esc(x.formula || "")}${x.por_que ? ` · ${esc(x.por_que)}` : ""}</div></div></li>`).join("")}</ul>
      <h3>ESCOLHA A THUMB</h3><ol class="list">${(c.thumbs || []).map((x, i) => `<li><div class="grow">
      ${radio("thumb", i, def.thumb === i, `<b>${esc(x.nome || `Thumb ${i + 1}`)}</b>`)}${show({ ...x, nome: undefined })}</div></li>`).join("")}</ol>
      ${c.recomendacao?.por_que ? `<p class="dim">Recomendação: ${esc(c.recomendacao.por_que)}</p>` : ""}
      ${show(rest)}`;
  }
  return show(c);
}

function versionHtml(w, v) {
  if (!v) return `<p class="empty">Nenhuma versão ainda. Gere com a IA ou use o modo manual (copiar prompt → claude.ai → colar a resposta).</p>`;
  const meta = `<small>v${v.version} · ${esc(SOURCE[v.source] || v.source)} · ${fmtDateTime(v.created_at)}${v.author ? ` · ${esc(v.author)}` : ""}
    ${v.approved_by ? ` · aprovada por ${esc(v.approved_by)}` : ""}${v.edited ? " · editada" : ""}</small>`;
  let body;
  if (v.status === "running") body = `<p class="empty">⏳ O agente está trabalhando nesta versão. A tela atualiza sozinha.</p>`;
  else if (v.status === "error") body = `<p class="badge critical" style="white-space:normal">${esc(v.error)}</p>`;
  else if (!v.content) body = `<div class="output">${esc(v.raw)}</div>`;
  else if (v.status === "draft" && w.can_edit) body = choiceHtml(w.room, v.content, v.default_choice || {});
  else body = show(v.content);
  return `<div class="row between">${meta} ${badge(v.status)}</div>
    ${v.feedback ? `<p class="dim">Feedback: ${esc(v.feedback)}</p>` : ""}
    <div data-out>${body}</div>`;
}

function html(w, sel) {
  if (!w.agent) {
    return `<p class="empty">${w.item.status !== "active" ? "Item concluído." : `A etapa "${esc(w.stage?.name || "—")}" não tem agente.`}</p>
      <p class="dim">Ligue um agente a cada etapa em <a href="#/pipelines">Pipelines</a> (ou instale a "Esteira Animação 2D").</p>`;
  }
  const v = w.versions.find((x) => x.id === sel) || w.versions[0];
  const draft = v && v.status === "draft";
  const choice = w.room_info.choice;
  const running = w.versions.some((x) => x.status === "running");
  return `
    <p style="margin-top:0"><small>Etapa: <b>${esc(w.stage.name)}</b> · Agente: ${esc(w.agent.name)}${w.agent.model ? ` (${esc(w.agent.model)})` : ""}
      · Aprovação: ${esc(w.room_info.approval)} · +${w.stage.xp_reward} XP</small></p>
    ${w.versions.length > 1 ? `<div class="row" style="gap:4px">${w.versions.map((x) => `<button class="btn sm ${x.id === v.id ? "gold" : ""}" data-ver="${x.id}">v${x.version} ${x.status === "approved" ? "✓" : x.status === "error" ? "!" : x.status === "running" ? "⏳" : ""}</button>`).join("")}</div>` : ""}
    <section class="panel" style="margin:8px 0">${versionHtml(w, v)}</section>
    ${w.can_edit ? `
      ${draft ? `<div class="row">
        ${choice ? `<label class="check"><input type="checkbox" data-use-title checked> Usar como título do card</label>` : ""}
        ${w.room === "pesquisa" ? `<label class="check"><input type="checkbox" data-keep-others checked> Guardar as outras ideias no banco</label>` : ""}
        <span style="flex:1"></span>
        <button class="btn sm ghost" data-edit-out>✎ Editar</button>
        <button class="btn sm" data-discard>Descartar</button>
        <button class="btn gold" data-approve ${w.item.blocked ? "disabled" : ""}>✓ Aprovar e concluir</button></div>` : ""}
      <div class="field"><label for="ai_feedback">${v ? "Feedback para refazer (opcional)" : "Observações para o agente (opcional)"}</label>
        <textarea id="ai_feedback" maxlength="4000" placeholder="Ex.: mais foco em história, menos listas..."></textarea></div>
      <div class="row" style="justify-content:flex-end">
        <button class="btn sm" data-copy>📋 Copiar prompt</button>
        <button class="btn sm" data-paste>Colar resposta</button>
        ${w.agent.runner === "llm" ? `<button class="btn primary" data-gen ${running ? "disabled" : ""}>🤖 ${v ? "Refazer com IA" : "Gerar com IA"}</button>` : ""}
      </div>
      ${w.agent.runner === "llm" && !w.has_key ? `<p class="dim" style="font-size:17px">Sem ANTHROPIC_API_KEY no servidor: a IA só roda se este computador tiver login (<code>ant auth login</code>). Sem isso, use o modo manual.</p>` : ""}`
    : `<p class="dim">Você vê as versões, mas só o time do canal e o responsável pelo item trabalham nesta etapa.</p>`}`;
}

export async function copyText(text, { done = "Prompt copiado! Cole num chat novo do claude.ai.", title = "Prompt para o claude.ai",
  hint = "Copie tudo (Ctrl+A, Ctrl+C) e cole num chat novo do claude.ai." } = {}) {
  try { await navigator.clipboard.writeText(text); toast(done); return; } catch { /* sem permissão: mostra para copiar à mão */ }
  await modal({ title, wide: true,
    body: `<p class="dim" style="margin-top:0">${esc(hint)}</p>
      <textarea readonly style="width:100%;min-height:50vh">${esc(text)}</textarea>`,
    actions: [{ label: "Fechar", cls: "ghost", value: true }],
    onMount: (r) => r.querySelector("textarea").select() });
}

/** Abre o trabalho da etapa atual do item. Resolve true se algo mudou no quadro (aprovação, título). */
export async function stageWorkModal(itemId, ctx) {
  let w = await api.get(`/items/${itemId}/stage-work`);
  let sel = w.versions[0]?.id;
  let changed = false;
  let timer = null;
  let mod = null;
  const feedback = () => mod?.querySelector("#ai_feedback")?.value.trim() || "";
  const paint = () => { mod.querySelector("[data-ai-body]").innerHTML = html(w, sel); };
  const refresh = async (selectNewest = false) => {
    w = await api.get(`/items/${itemId}/stage-work`);
    if (selectNewest || !w.versions.some((x) => x.id === sel)) sel = w.versions[0]?.id;
    paint();
    const running = w.versions.some((x) => x.status === "running");
    if (running && !timer) timer = setInterval(() => { if (!document.body.contains(mod)) { clearInterval(timer); return; } refresh().catch(() => {}); }, 4000);
    if (!running && timer) { clearInterval(timer); timer = null; }
  };
  const done = modal({
    title: w.item.title, wide: true, body: `<div data-ai-body>${html(w, sel)}</div>`,
    actions: [{ label: "Fechar", cls: "ghost", value: true }],
    onMount: (root) => {
      mod = root;
      if (w.versions.some((x) => x.status === "running")) refresh();
      root.querySelector("[data-ai-body]").addEventListener("click", async (e) => {
        const t = e.target;
        const cur = () => w.versions.find((x) => x.id === sel) || w.versions[0];
        try {
          if (t.closest("[data-ver]")) { sel = Number(t.closest("[data-ver]").dataset.ver); paint(); }
          else if (t.closest("[data-gen]")) {
            await api.post(`/items/${itemId}/stage-work/generate`, { feedback: feedback() });
            toast("🤖 Agente trabalhando..."); await refresh(true);
          } else if (t.closest("[data-copy]")) {
            const r = await api.post(`/items/${itemId}/stage-work/prompt`, { feedback: feedback() });
            await copyText(r.text);
          } else if (t.closest("[data-paste]")) {
            const fb = feedback();
            const ok = await formModal({ title: "Colar resposta do claude.ai", submitLabel: "Salvar versão",
              fields: [{ name: "resposta", label: "Resposta (o bloco ```json, pode colar com texto em volta)", type: "textarea", required: true }],
              onSubmit: (d) => api.post(`/items/${itemId}/stage-work/paste`, { resposta: d.resposta, feedback: fb }) });
            if (ok) { toast("Versão salva!", "xp"); await refresh(true); }
          } else if (t.closest("[data-edit-out]")) {
            const v = cur();
            const ok = await formModal({ title: `Editar v${v.version}`, submitLabel: "Salvar edição",
              fields: [{ name: "json", label: "Saída (JSON)", type: "textarea", value: JSON.stringify(v.content, null, 2), required: true }],
              onSubmit: (d) => {
                let content;
                try { content = JSON.parse(d.json); } catch { throw new Error("JSON inválido: confira vírgulas e aspas."); }
                return api.patch(`/stage-outputs/${v.id}`, { content });
              } });
            if (ok) { toast("Edição salva"); await refresh(); }
          } else if (t.closest("[data-discard]")) {
            if (!(await confirmBox(`Descartar a v${cur().version}?`, "Descartar"))) return;
            await api.post(`/stage-outputs/${cur().id}/discard`); await refresh();
          } else if (t.closest("[data-approve]")) {
            const v = cur();
            const pick = (n) => { const r = mod.querySelector(`input[name="${n}"]:checked`); return r ? Number(r.value) : undefined; };
            const choice = Object.fromEntries(["ideia", "titulo", "thumb"].map((n) => [n, pick(n)]).filter(([, x]) => x !== undefined));
            const useTitle = mod.querySelector("[data-use-title]")?.checked ?? false;
            const keepOthers = mod.querySelector("[data-keep-others]")?.checked ?? true;
            const res = await withChecklist(itemId, () => api.post(`/stage-outputs/${v.id}/approve`, { choice, use_title: useTitle, keep_others: keepOthers }));
            if (!res) return; // checklist cancelado: a versão continua em rascunho
            xpFeedback(res, () => ctx.refreshHud());
            toast(`✓ Etapa ${esc(w.stage.name)} aprovada`, "xp");
            changed = true;
            mod.querySelector("[data-close]").click();
          }
        } catch (err) { toastErr(err); }
      });
    },
  });
  await done;
  if (timer) clearInterval(timer);
  return changed;  // só a aprovação muda o quadro (etapa, título)
}

/** Briefing do canal que os agentes da esteira leem (idioma, tom, estilo visual...). */
export async function briefingModal(channel) {
  const b = channel.briefing || {};
  return formModal({
    title: `Briefing da IA · ${channel.name}`, submitLabel: "Salvar briefing",
    fields: BRIEFING.map(([k, l, type, ph]) => ({ name: k, label: l, type, value: b[k] ?? "", placeholder: ph || "", emptyAs: "",
      ...(type === "number" ? { min: 1 } : {}) })),
    onSubmit: (d) => api.patch(`/channels/${channel.id}`, { briefing: d }),
  });
}
