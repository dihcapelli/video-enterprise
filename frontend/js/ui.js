// Utilitários de interface: escape, formatação, modal, toast, formulários.
import { icon } from "./sprites.js";

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

export function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

export const LABELS = {
  priority: { low: "Baixa", medium: "Média", high: "Alta", critical: "Crítica" },
  status: { planning: "Planejamento", active: "Ativo", paused: "Pausado", archived: "Arquivado" },
  module: { production: "Produção", finance: "Financeiro", marketing: "Marketing", data: "Dados", ops: "Operações" },
  kind: { number: "Número", currency: "Moeda", percent: "Percentual" },
  platform: { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram", kwai: "Kwai", facebook: "Facebook",
    x: "X / Twitter", threads: "Threads", linkedin: "LinkedIn", pinterest: "Pinterest", twitch: "Twitch",
    podcast: "Podcast", site: "Site / Blog", newsletter: "Newsletter", outro: "Outro" },
  agentKind: { agent: "Agente de IA", bot: "Robô", script: "Script", automation: "Automação", integration: "Integração" },
  runner: { llm: "IA (Claude)", builtin: "Ação interna", webhook: "Webhook / API", script: "Script local", manual: "Manual / checklist", worker: "Trabalhador (Ollama/API)" },
  agentStatus: { active: "Ativo", paused: "Pausado", draft: "Rascunho" },
};

export const PLATFORM_COLORS = {
  youtube: "#ff5e6c", tiktok: "#56f0e0", instagram: "#ff7ad9", kwai: "#ffa94d", facebook: "#5fa8ff", x: "#e8ecf8",
  threads: "#c9cfe0", linkedin: "#4ea3e8", pinterest: "#ff6b6b", twitch: "#b48cff", podcast: "#a3e36b",
  site: "#f2c94c", newsletter: "#f2c94c", outro: "#9aa6c8",
};
export const pfColor = (key) => PLATFORM_COLORS[key] || PLATFORM_COLORS.outro;
/** Chip de plataforma. p = {platform, label?, handle?}; count opcional. */
export function pfChip(p, count) {
  if (!p) return `<span class="pf" style="--pf:#55607f;color:#fff">GERAL</span>`;
  const name = LABELS.platform[p.platform] || p.platform;
  return `<span class="pf" style="--pf:${pfColor(p.platform)}" title="${esc(p.label || name)}">${esc(name)}${p.handle ? " " + esc(p.handle) : ""}${count !== undefined ? ` <b>${count}</b>` : ""}</span>`;
}

export const prioBadge = (p) => `<span class="badge p-${esc(p)}">${esc(LABELS.priority[p] || p)}</span>`;
export const statusBadge = (s) => `<span class="badge s-${esc(s)}">${esc(LABELS.status[s] || s)}</span>`;
export const tagList = (tags) => (tags || []).map((t) => `<span class="tag">#${esc(t)}</span>`).join(" ");
export const alertDot = (lvl) => (lvl ? `<span class="alert-dot ${esc(lvl)}" title="${esc(lvl)}"></span>` : "");

const nf = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
export const fmtNum = (v) => (v === null || v === undefined || v === "" ? "—" : nf.format(Number(v)));
export function fmtMoney(v, currency = "BRL") {
  if (v === null || v === undefined) return "—";
  try { return new Intl.NumberFormat("pt-BR", { style: "currency", currency }).format(v); } catch { return nf.format(v); }
}
export function fmtMetric(v, metric, currency) {
  if (v === null || v === undefined) return "—";
  if (metric?.kind === "currency") return fmtMoney(v, currency);
  if (metric?.kind === "percent") return `${nf.format(v)}%`;
  return `${nf.format(v)}${metric?.unit ? " " + esc(metric.unit) : ""}`;
}
/** Data DD/MM/AAAA. Aceita "AAAA-MM-DD" ou timestamp do servidor (convertido para o dia local). */
export function fmtDate(d) {
  if (!d) return "—";
  const s = String(d);
  if (s.length > 10) {
    const dt = new Date(/Z|[+-]\d\d:?\d\d$/.test(s) ? s : s.replace(" ", "T") + "Z");
    if (!Number.isNaN(dt.getTime())) return `${String(dt.getDate()).padStart(2, "0")}/${String(dt.getMonth() + 1).padStart(2, "0")}/${dt.getFullYear()}`;
  }
  const [y, m, day] = s.slice(0, 10).split("-");
  return `${day}/${m}/${y}`;
}
const pad2 = (n) => String(n).padStart(2, "0");
/** Data/hora local (DD/MM/AAAA HH:mm, 24h) a partir de um timestamp UTC do servidor. */
export function fmtDateTime(ts) {
  if (!ts) return "—";
  const d = new Date(/Z|[+-]\d\d:?\d\d$/.test(ts) ? ts : ts + "Z");
  if (Number.isNaN(d.getTime())) return "—";
  return `${pad2(d.getDate())}/${pad2(d.getMonth() + 1)}/${d.getFullYear()} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}
/** Mês de um "AAAA-MM" como MM/AAAA. */
export const fmtMonth = (ym) => (ym ? `${String(ym).slice(5, 7)}/${String(ym).slice(0, 4)}` : "—");
export const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

export function levelBar(level, cls = "") {
  if (!level) return "";
  const span = Math.max(1, level.next_level_xp - level.level_floor_xp);
  const cur = level.xp - level.level_floor_xp;
  return `<div class="bar ${cls}" title="${level.xp} XP no total"><i style="width:calc(${(level.progress * 100).toFixed(1)}% - 4px)"></i><span>${cur}/${span} XP</span></div>`;
}

// ---------- toast ----------
export function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = msg;
  const box = $("#toasts");
  box.appendChild(el);
  while (box.children.length > 2) box.firstElementChild.remove(); // no celular, no máximo 2 avisos na tela
  setTimeout(() => el.remove(), kind === "lvl" ? 4200 : 2800);
}
export const toastErr = (e) => toast(esc(e?.message || e), "err");

/** Feedback padrão ao ganhar XP (retorno de advance/complete). */
export function xpFeedback(res, refreshHud) {
  if (res?.xp_awarded) toast(`+${res.xp_awarded} XP${res.director ? " · " + esc(res.director.name) : ""}`, "xp");
  if (res?.level_up) toast(`★ LEVEL UP! ★<br>${esc(res.director.name)} → Lv ${res.director.level.level}`, "lvl");
  refreshHud?.();
}

// ---------- modal ----------
export function modal({ title, body, actions = [], onMount, wide = false }) {
  return new Promise((resolve) => {
    const root = $("#modal-root");
    const back = document.createElement("div");
    back.className = "modal-back";
    back.innerHTML = `<div class="modal panel hi" role="dialog" aria-modal="true" aria-label="${esc(title)}" ${wide ? 'style="width:min(900px,100%)"' : ""}>
      <div class="panel-title"><h2>${esc(title)}</h2><button class="btn sm ghost" data-close aria-label="Fechar">X</button></div>
      <div class="modal-body">${body}</div>
      <div class="actions">${actions.map((a, i) => `<button class="btn ${a.cls || ""}" data-act="${i}">${esc(a.label)}</button>`).join("")}</div>
    </div>`;
    const close = (v) => { back.remove(); document.removeEventListener("keydown", onKey); resolve(v); };
    // Esc fecha só o modal de cima (um modal pode abrir outro, ex.: confirmar dentro de um formulário).
    const onKey = (e) => { if (e.key === "Escape" && root.lastElementChild === back) close(null); };
    document.addEventListener("keydown", onKey);
    back.addEventListener("click", async (e) => {
      if (e.target === back || e.target.closest("[data-close]")) return close(null);
      const b = e.target.closest("[data-act]");
      if (!b) return;
      const a = actions[Number(b.dataset.act)];
      try {
        const v = a.onClick ? await a.onClick(back) : a.value;
        if (v !== false) close(v ?? true);
      } catch (err) { toastErr(err); }
    });
    root.appendChild(back);
    onMount?.(back);
    back.querySelector("input,select,textarea")?.focus();
  });
}

export async function confirmBox(text, okLabel = "Confirmar", cls = "danger") {
  return modal({ title: "Confirmar", body: `<p>${esc(text)}</p>`, actions: [
    { label: "Cancelar", cls: "ghost", value: false }, { label: okLabel, cls, value: true }] });
}

// ---------- formulários declarativos ----------
// fields: [{name, label, type: text|number|date|select|textarea|color|checkbox, options:[[v,l]], value, required, step}]
export function formHtml(fields) {
  return `<form class="form-grid" data-nosubmit>${fields.map(fieldHtml).join("")}</form>`;
}
function fieldHtml(f) {
  const id = `f_${f.name}`;
  const req = f.required ? "required" : "";
  const val = f.value ?? "";
  const full = f.full || f.type === "textarea" ? 'style="grid-column:1/-1"' : "";
  if (f.type === "hidden") return `<input type="hidden" name="${f.name}" value="${esc(val)}">`;
  if (f.type === "checkbox")
    return `<div class="field" ${full}><label class="check"><input type="checkbox" name="${f.name}" ${val ? "checked" : ""}> ${esc(f.label)}</label></div>`;
  let input;
  if (f.type === "select") {
    input = `<select id="${id}" name="${f.name}" ${req}>${f.options.map(([v, l]) =>
      `<option value="${esc(v)}" ${String(v) === String(val) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  } else if (f.type === "textarea") {
    input = `<textarea id="${id}" name="${f.name}" ${req} placeholder="${esc(f.placeholder || "")}">${esc(val)}</textarea>`;
  } else {
    input = `<input id="${id}" name="${f.name}" type="${f.type || "text"}" value="${esc(val)}" ${req}
      ${f.step ? `step="${f.step}"` : ""} ${f.min !== undefined ? `min="${f.min}"` : ""} placeholder="${esc(f.placeholder || "")}"
      ${f.maxlength ? `maxlength="${f.maxlength}"` : ""} ${f.pattern ? `pattern="${esc(f.pattern)}" title="${esc(f.patternHint || "")}"` : ""}
      ${f.list ? `list="${id}_list"` : ""}>`;
    if (f.list) input += `<datalist id="${id}_list">${f.list.map((o) => `<option value="${esc(o)}">`).join("")}</datalist>`;
  }
  return `<div class="field" ${full}><label for="${id}">${esc(f.label)}</label>${input}</div>`;
}

/** Lê o formulário: números viram Number, vazio vira null, checkbox vira boolean. */
export function readForm(root, fields) {
  const out = {};
  for (const f of fields) {
    const el = root.querySelector(`[name="${f.name}"]`);
    if (!el) continue;
    if (f.type === "checkbox") { out[f.name] = el.checked; continue; }
    let v = el.value.trim();
    if (f.required && !v) throw new Error(`Preencha: ${f.label}`);
    if (v && f.pattern && !new RegExp(`^(?:${f.pattern})$`).test(v)) throw new Error(`${f.label}: ${f.patternHint || "formato inválido"}`);
    if (v === "") v = f.emptyAs !== undefined ? f.emptyAs : null;
    else if (f.type === "number" || f.numeric) v = Number(v);
    out[f.name] = v;
  }
  return out;
}

/** Abre um modal com formulário e chama onSubmit(dados). */
export function formModal({ title, fields, submitLabel = "Salvar", onSubmit, extraActions = [] }) {
  return modal({
    title,
    body: formHtml(fields),
    actions: [...extraActions, { label: "Cancelar", cls: "ghost", value: false },
      { label: submitLabel, cls: "primary", onClick: async (root) => onSubmit(readForm(root, fields)) }],
    onMount: (root) => root.querySelector("form").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target.tagName !== "TEXTAREA") { e.preventDefault(); root.querySelector(".actions .primary").click(); }
    }),
  });
}

export function hydrateIcons(root = document) {
  $$("[data-ico]", root).forEach((el) => { if (!el.firstChild) el.innerHTML = icon(el.dataset.ico); });
}

// ---------- campos de data no padrão brasileiro ----------
// O <input type="date"> nativo mostra a data no idioma do navegador (em inglês: MM/DD/YYYY).
// Cada um ganha na frente um campo de texto DD/MM/AAAA com máscara e um botão de calendário;
// o nativo continua no DOM guardando o valor ISO (AAAA-MM-DD), então o resto do código não muda.
const isoToBr = (iso) => (/^\d{4}-\d{2}-\d{2}$/.test(iso || "") ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");
function brToIso(br) {
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(br || "");
  if (!m) return null;
  const [, d, mo, y] = m;
  const dt = new Date(Number(y), Number(mo) - 1, Number(d));
  return dt.getFullYear() === Number(y) && dt.getMonth() === Number(mo) - 1 && dt.getDate() === Number(d) ? `${y}-${mo}-${d}` : null;
}
const maskBr = (v) => {
  const n = v.replace(/\D/g, "").slice(0, 8);
  return [n.slice(0, 2), n.slice(2, 4), n.slice(4, 8)].filter(Boolean).join("/");
};
const VALUE = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");

export function enhanceDates(root = document) {
  $$('input[type="date"]:not([data-br])', root).forEach((native) => {
    native.dataset.br = "1";
    const wrap = document.createElement("span");
    wrap.className = "date-br";
    if (native.style.width) wrap.style.width = native.style.width;
    native.replaceWith(wrap);
    const text = document.createElement("input");
    Object.assign(text, { type: "text", inputMode: "numeric", placeholder: "DD/MM/AAAA", maxLength: 10, autocomplete: "off" });
    text.className = "date-text";
    text.setAttribute("aria-label", native.getAttribute("aria-label") || native.closest(".field")?.querySelector("label")?.textContent || "Data");
    const btn = document.createElement("button");
    Object.assign(btn, { type: "button", className: "btn sm ghost date-pick", textContent: "📅", title: "Abrir calendário" });
    native.classList.add("date-native");
    native.tabIndex = -1;
    native.setAttribute("aria-hidden", "true");
    wrap.append(text, btn, native);

    const show = () => { text.value = isoToBr(VALUE.get.call(native)); text.classList.remove("bad"); };
    // quando o código define .value no nativo, o texto acompanha
    Object.defineProperty(native, "value", {
      configurable: true,
      get() { return VALUE.get.call(this); },
      set(v) { VALUE.set.call(this, v); show(); },
    });
    const commit = (iso) => {
      VALUE.set.call(native, iso);
      native.dispatchEvent(new Event("input", { bubbles: true }));
      native.dispatchEvent(new Event("change", { bubbles: true }));
    };
    text.addEventListener("input", (e) => {
      e.stopPropagation(); // quem avisa a tela é o nativo (evita filtrar com data incompleta)
      text.value = maskBr(text.value);
      const iso = brToIso(text.value);
      text.classList.toggle("bad", text.value.length === 10 && !iso);
      if (iso) commit(iso);
      else if (!text.value && VALUE.get.call(native)) commit("");
    });
    text.addEventListener("change", (e) => e.stopPropagation());
    text.addEventListener("blur", () => { if (text.value && !brToIso(text.value)) show(); });
    native.addEventListener("change", show);
    btn.addEventListener("click", () => {
      try { native.showPicker(); } catch { native.focus(); native.click(); }
    });
    show();
  });
}
