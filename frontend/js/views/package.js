// Aprovados: o que cada etapa da esteira com IA aprovou para um item, para levar às ferramentas de produção
// (narração no ElevenLabs, prompts na IA de imagem/animação, legendas no YouTube), mesmo depois de o card avançar.
import { api } from "../api.js";
import { confirmBox, esc, fmtDateTime, hydrateIcons, toast, toastErr } from "../ui.js";
import { copyText, show } from "./stage_ai.js";

const store = (k, v) => { try { localStorage.setItem(`studio.pkg.${k}`, v); } catch { /* sem armazenamento */ } };
const load = (k, d) => { try { return localStorage.getItem(`studio.pkg.${k}`) || d; } catch { return d; } };
const list = (v) => (Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : []);
const STATUS = { active: "em produção", done: "publicado" };

// Modelos de voz do ElevenLabs: os antigos entendem <break>; o v3 e o v4 usam audio tags entre colchetes.
export const VOICE_MODELS = {
  v2: "Multilingual v2 / Flash (pausa com <break>)",
  v3: "Eleven v3 / v4 (audio tags)",
};

/** Narração da sala de Edição ([pausa], *ênfase*) no formato do modelo de voz escolhido. */
export function forElevenLabs(text, model) {
  let t = String(text || "");
  if (model === "v3") {
    t = t.replace(/\[pausa longa\]/gi, "[long pause]").replace(/\[pausa\]/gi, "[pause]");
    t = t.replace(/\*([^*]+)\*/g, (_, w) => w.toUpperCase()); // ênfase por maiúsculas
  } else {
    t = t.replace(/\[pausa longa\]/gi, '<break time="1.2s" />').replace(/\[pausa\]/gi, '<break time="0.5s" />');
    t = t.replace(/\*([^*]+)\*/g, "$1");
  }
  return t.replace(/[ \t]+/g, " ").trim();
}

const fmtT = (s) => { const n = Math.round(Number(s) || 0); return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`; };

function scenesText(plano) {
  return list(plano).map((c) => [
    `CENA ${c.n ?? "?"} · ${fmtT(c.inicio_s)}–${fmtT((Number(c.inicio_s) || 0) + (Number(c.duracao_s) || 0))} · ${c.tipo_visual || ""}`,
    c.cena ? `Cena: ${c.cena}` : "", c.animacao ? `Movimento: ${c.animacao}` : "",
    c.texto_na_tela ? `Texto na tela: ${c.texto_na_tela}` : "",
    Array.isArray(c.assets) && c.assets.length ? `Assets: ${c.assets.join(", ")}` : "",
    c.prompt_imagem ? `Prompt: ${c.prompt_imagem}` : "",
  ].filter(Boolean).join("\n")).join("\n\n");
}

/** Botões de cada etapa: só o que se leva para fora do Studio. */
function actions(sec) {
  const c = sec.content || {};
  const b = (key, label, title = "") => `<button class="btn sm" data-act="${key}" data-room="${esc(sec.room)}"${title ? ` title="${esc(title)}"` : ""}>${label}</button>`;
  const out = [];
  if (sec.room === "roteiro" && (c.roteiro_longo || c.roteiro_short)) out.push(b("roteiro", "📋 Copiar roteiro"));
  if (sec.room === "embalagem") {
    if (c.titulo_escolhido) out.push(b("titulo", "📋 Copiar título"));
    if (c.prompt_imagem) out.push(b("thumb", "📋 Copiar prompt da thumb", "Para a IA de imagem"));
  }
  if (sec.room === "producao") {
    if (list(c.biblioteca_assets).length) out.push(b("assets", "📋 Copiar prompts dos assets", "Gere cada asset uma vez e reaproveite"));
    if (list(c.plano_longo).length) out.push(b("cenas_longo", "📋 Copiar cenas (longo)", "Para a IA de animação"));
    if (list(c.plano_short).length) out.push(b("cenas_short", "📋 Copiar cenas (Short)"));
  }
  if (sec.room === "edicao") {
    if (c.legendas_srt_longo) out.push(b("srt_longo", "⬇ Baixar .srt (longo)"));
    if (c.legendas_srt_short) out.push(b("srt_short", "⬇ Baixar .srt (Short)"));
  }
  if (sec.room === "revisao" && list(c.roteiro_de_conferencia).length) out.push(b("conferencia", "📋 Copiar roteiro de conferência"));
  if (sec.room === "publicacao") {
    if (c.descricao_youtube) out.push(b("descricao", "📋 Copiar descrição"));
    if (list(c.capitulos).length) out.push(b("capitulos", "📋 Copiar capítulos"));
    if (Array.isArray(c.tags) && c.tags.length) out.push(b("tags", "📋 Copiar tags"));
  }
  out.push(`<button class="btn sm ghost" data-act="json" data-room="${esc(sec.room)}" title="Tudo desta etapa em JSON">Copiar JSON</button>`);
  return out.join("");
}

/** Narração da Edição pronta para o ElevenLabs: uma caixa por cena, já no formato do modelo escolhido. */
function voiceHtml(c, model) {
  const blocks = [["longo", c.narracao_longo], ["short", c.narracao_short]].filter(([, v]) => list(v).length);
  if (!blocks.length) return "";
  return `<div class="card" style="margin:10px 0">
    <div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap">
      <b>NARRAÇÃO PARA O ELEVENLABS</b>
      <label class="row" style="gap:6px"><small class="dim">Modelo de voz</small>
        <select data-voice>${Object.entries(VOICE_MODELS).map(([k, l]) => `<option value="${k}"${k === model ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
    </div>
    ${c.voz ? `<p class="dim" style="margin:6px 0">${esc(c.voz)}</p>` : ""}
    ${blocks.map(([fmt, v]) => `<div style="margin-top:8px"><div class="row" style="justify-content:space-between;gap:8px">
        <small class="dim">${fmt === "longo" ? "VÍDEO LONGO" : "SHORT"} · ${list(v).length} cena(s)</small>
        <button class="btn sm primary" data-act="voz_tudo" data-fmt="${fmt}">📋 Copiar narração inteira</button></div>
      <ol class="list">${list(v).map((n, i) => `<li><div class="grow"><small class="dim">Cena ${esc(n.cena ?? i + 1)}</small>
        <div class="pre">${esc(forElevenLabs(n.texto, model))}</div></div>
        <button class="btn sm" data-act="voz_cena" data-fmt="${fmt}" data-i="${i}" aria-label="Copiar a narração da cena ${esc(n.cena ?? i + 1)}">📋</button></li>`).join("")}</ol></div>`).join("")}
    <p class="dim" style="font-size:16px;margin:6px 0 0">Gere o áudio cena por cena e anime cada cena com a duração do áudio real. Confira as marcações de pausa no ElevenLabs: elas mudam conforme o modelo.</p>
  </div>`;
}

function sectionHtml(sec, i, model, canManage) {
  const rest = sec.room === "edicao"
    ? { ...sec.content, voz: undefined, narracao_longo: undefined, narracao_short: undefined } : sec.content;
  return `<section class="panel" id="pkg-${esc(sec.room)}">
    <div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap">
      <h2 style="margin:0">${sec.n ?? i + 1}. ${esc(sec.name.toUpperCase())}</h2>
      <small class="dim">v${sec.version}${sec.approved_by ? ` · aprovada por ${esc(sec.approved_by)}` : ""}${sec.approved_at ? ` · ${fmtDateTime(sec.approved_at)}` : ""}</small>
    </div>
    <div class="row" style="gap:6px;flex-wrap:wrap;margin:10px 0">${actions(sec)}
      ${canManage ? `<button class="btn sm danger" data-remove="${esc(sec.room)}" title="Tira esta etapa dos aprovados e volta o item para ela, para refazer">Remover etapa</button>` : ""}</div>
    ${sec.room === "edicao" ? voiceHtml(sec.content || {}, model) : ""}
    <div>${show(rest)}</div>
  </section>`;
}

function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/x-subrip;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const slug = (t) => String(t || "video").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-zA-Z0-9]+/g, "-")
  .replace(/^-|-$/g, "").toLowerCase().slice(0, 60) || "video";

export async function render(el, params) {
  const channels = (await api.get("/channels")).filter((c) => c.status !== "archived");
  let channelId = load("channel", "");
  let model = load("voice", "v2");
  let items = await api.get("/package", channelId ? { channel_id: channelId } : {});
  let itemId = params[0] || "";
  if (!itemId && items.length) itemId = String(items[0].id);
  let pk = itemId ? await api.get(`/items/${itemId}/package`).catch((e) => { toastErr(e); return null; }) : null;

  const opt = (v, label, cur) => `<option value="${esc(v)}"${String(v) === String(cur) ? " selected" : ""}>${esc(label)}</option>`;
  const draw = () => {
    const known = items.some((x) => String(x.id) === String(itemId));
    el.innerHTML = `
      <div class="page-head">
        <h1>APROVADOS</h1>
        <div class="row" style="gap:6px">
          <a class="btn ghost" href="#/production"><i class="ico" data-ico="film" aria-hidden="true"></i>Produção</a>
          <a class="btn ghost" href="#/calendar"><i class="ico" data-ico="cal" aria-hidden="true"></i>Calendário</a>
          <a class="btn ghost" href="#/pipelines"><i class="ico" data-ico="pipeline" aria-hidden="true"></i>Pipelines</a>
        </div>
      </div>
      <section class="panel">
        <p class="dim" style="margin-top:0">O que cada etapa da esteira com IA aprovou para o vídeo: narração para o ElevenLabs,
          prompts dos assets e das cenas para a IA de animação, legendas, descrição e tags. Fica disponível mesmo depois que o card avança.</p>
        <div class="cal-filters">
          <div class="field"><label for="pkg-ch">Time</label><select id="pkg-ch" data-ch>${opt("", "Todos", channelId)}${channels.map((c) => opt(c.id, c.name, channelId)).join("")}</select></div>
          <div class="field"><label for="pkg-it">Vídeo</label><select id="pkg-it" data-it ${items.length ? "" : "disabled"}>
            ${!known && pk ? opt(pk.item.id, pk.item.title, itemId) : ""}
            ${items.map((x) => opt(x.id, `${x.title} · ${x.channel} · ${x.status === "done" ? "publicado" : x.stage}`, itemId)).join("")}</select></div>
        </div>
        ${pk ? `<p style="margin:4px 0 0"><b>${esc(pk.item.title)}</b> <span class="dim">· ${esc(pk.item.channel)} · ${esc(pk.item.status === "done" ? STATUS.done : `etapa atual: ${pk.item.stage || "—"}`)}</span></p>
          <div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:8px">
            <div class="chips" style="margin:0">${pk.sections.map((s, i) => `<a class="chip" href="#/package/${pk.item.id}" data-jump="${esc(s.room)}">${s.n ?? i + 1}. ${esc(s.name)}</a>`).join("")}</div>
            ${pk.can_manage && pk.sections.length ? `<button class="btn sm danger" data-clear title="Tira todas as etapas dos aprovados e volta o item para a primeira delas">Limpar tudo</button>` : ""}
          </div>`
          : `<p class="empty">${items.length ? "Escolha um vídeo." : "Nenhum vídeo com etapa aprovada na esteira com IA ainda."}</p>`}
      </section>
      ${pk && !pk.sections.length ? `<section class="panel"><p class="empty">Este vídeo ainda não tem etapa aprovada pela esteira com IA.</p></section>` : ""}
      ${pk ? pk.sections.map((s, i) => sectionHtml(s, i, model, pk.can_manage)).join("") : ""}`;
    hydrateIcons(el);
  };

  const sec = (room) => pk?.sections.find((s) => s.room === room)?.content || {};
  const copy = (text, what) => copyText(text, { done: `${what}: copiado!`, title: what, hint: "Copie tudo (Ctrl+A, Ctrl+C)." });

  el.addEventListener("change", async (e) => {
    const t = e.target;
    try {
      if (t.matches("[data-ch]")) {
        channelId = t.value; store("channel", channelId);
        items = await api.get("/package", channelId ? { channel_id: channelId } : {});
        itemId = items.length ? String(items[0].id) : "";
        pk = itemId ? await api.get(`/items/${itemId}/package`) : null;
        history.replaceState(null, "", itemId ? `#/package/${itemId}` : "#/package");
        draw();
      } else if (t.matches("[data-it]")) {
        itemId = t.value;
        pk = await api.get(`/items/${itemId}/package`);
        history.replaceState(null, "", `#/package/${itemId}`);
        draw();
      } else if (t.matches("[data-voice]")) {
        model = t.value; store("voice", model); draw();
        el.querySelector("#pkg-edicao")?.scrollIntoView({ block: "start" });
      }
    } catch (err) { toastErr(err); }
  });

  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      const jump = t.closest("[data-jump]");
      if (jump) { e.preventDefault(); el.querySelector(`#pkg-${CSS.escape(jump.dataset.jump)}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
      const rm = t.closest("[data-remove]");
      if (rm || t.closest("[data-clear]")) {
        const all = !rm;
        const name = all ? "" : pk.sections.find((x) => x.room === rm.dataset.remove)?.name || rm.dataset.remove;
        const msg = all
          ? `Limpar tudo de "${pk.item.title}"? Todas as etapas saem dos aprovados e o item volta para a primeira delas, para refazer. As versões ficam guardadas no histórico da etapa, mas não são mais enviadas às salas seguintes.`
          : `Remover a etapa ${name} de "${pk.item.title}"? Ela sai dos aprovados e, se o item já passou dela (ou foi publicado), ele volta para ${name} para ser refeita. As etapas depois dela continuam aprovadas até você aprovar versões novas.`;
        if (!(await confirmBox(msg, all ? "Limpar tudo" : "Remover etapa"))) return;
        const r = await api.post(`/items/${pk.item.id}/package/remove`, all ? {} : { room: rm.dataset.remove });
        toast(r.moved ? `Removido. O item voltou para ${r.stage}.` : "Removido dos aprovados.");
        items = await api.get("/package", channelId ? { channel_id: channelId } : {});
        pk = await api.get(`/items/${pk.item.id}/package`);
        draw();
        window.scrollTo(0, 0);
        return;
      }
      const btn = t.closest("[data-act]");
      if (!btn) return;
      const act = btn.dataset.act;
      const title = pk?.item.title || "";
      if (act === "json") return copy(JSON.stringify(sec(btn.dataset.room), null, 2), "JSON da etapa");
      if (act === "roteiro") { const c = sec("roteiro"); return copy([c.roteiro_longo, c.roteiro_short ? `## SHORT\n${c.roteiro_short}` : ""].filter(Boolean).join("\n\n"), "Roteiro"); }
      if (act === "titulo") return copy(sec("embalagem").titulo_escolhido || "", "Título");
      if (act === "thumb") return copy(sec("embalagem").prompt_imagem || "", "Prompt da thumb");
      if (act === "assets") {
        return copy(list(sec("producao").biblioteca_assets).filter((a) => a.prompt_imagem)
          .map((a) => `${a.id} (${a.tipo || "asset"}): ${a.prompt_imagem}`).join("\n\n"), "Prompts dos assets");
      }
      if (act === "cenas_longo" || act === "cenas_short") {
        return copy(scenesText(sec("producao")[act === "cenas_longo" ? "plano_longo" : "plano_short"]), "Cenas");
      }
      if (act === "voz_tudo") return copy(list(sec("edicao")[`narracao_${btn.dataset.fmt}`]).map((n) => forElevenLabs(n.texto, model)).join("\n\n"), "Narração");
      if (act === "voz_cena") return copy(forElevenLabs(list(sec("edicao")[`narracao_${btn.dataset.fmt}`])[Number(btn.dataset.i)]?.texto, model), "Narração da cena");
      if (act === "srt_longo" || act === "srt_short") {
        const fmt = act === "srt_longo" ? "longo" : "short";
        download(`${slug(title)}-${fmt}.srt`, sec("edicao")[`legendas_srt_${fmt}`] || "");
        return toast("Legendas baixadas");
      }
      if (act === "conferencia") {
        return copy(list(sec("revisao").roteiro_de_conferencia).map((r) => `[ ] ${r.trecho}: ${r.conferir}`).join("\n"), "Roteiro de conferência");
      }
      if (act === "descricao") return copy(sec("publicacao").descricao_youtube || "", "Descrição");
      if (act === "capitulos") return copy(list(sec("publicacao").capitulos).map((c) => `${c.tempo} ${c.titulo}`).join("\n"), "Capítulos");
      if (act === "tags") return copy((sec("publicacao").tags || []).join(", "), "Tags");
    } catch (err) { toastErr(err); }
  });

  draw();
}
