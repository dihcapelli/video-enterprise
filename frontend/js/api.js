// Cliente HTTP da API. O frontend só conversa com o backend por aqui,
// o que permite empacotá-lo num app (Capacitor/WebView) apontando para um domínio.
//   - Base da API: window.STUDIO_API_BASE  ||  localStorage "studio.apiBase"  ||  mesma origem.
const BASE = (window.STUDIO_API_BASE || localStorage.getItem("studio.apiBase") || "").replace(/\/$/, "");

// Sessão: cada diretor entra na própria sala com senha; o servidor devolve um token assinado.
export const session = {
  get directorId() { return Number(localStorage.getItem("studio.director")) || null; },
  get token() { return localStorage.getItem("studio.token") || ""; },
  start(directorId, token) {
    localStorage.setItem("studio.director", String(directorId));
    localStorage.setItem("studio.token", token);
    forget();
  },
  clear() { localStorage.removeItem("studio.director"); localStorage.removeItem("studio.token"); forget(); },
};

function apiUrl(path, params) {
  let url = `${BASE}/api${path}`;
  if (params) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") qs.set(k, v);
    const s = qs.toString();
    if (s) url += `?${s}`;
  }
  return url;
}

async function request(method, path, body, params) {
  const url = apiUrl(path, params);
  // Qualquer gravação invalida o que foi guardado: nada de dado velho depois de criar/editar/excluir.
  if (method !== "GET") forget();
  try {
    return await send(method, url, path, body);
  } finally {
    if (method !== "GET") forget();
  }
}

async function send(method, url, path, body) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  const res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    let msg = data?.detail ?? res.statusText;
    if (Array.isArray(msg)) msg = msg.map(validationMsg).join(" · ");
    if (res.status === 401 && session.token && !path.startsWith("/auth/")) {
      // Sessão expirada ou senha trocada em outro aparelho: volta ao escritório.
      session.clear();
      window.dispatchEvent(new CustomEvent("studio:logout"));
    }
    const err = new Error(msg || `Erro ${res.status}`);
    err.status = res.status;
    if (data?.code) err.code = data.code;
    throw err;
  }
  return data;
}

// ---- erros de validação (422) em português: nome do campo + o que corrigir
const FIELD_NAMES = {
  name: "Nome", title: "Título", text: "Texto", content: "Conteúdo", description: "Descrição", notes: "Notas", format: "Formato",
  key: "Chave", label: "Nome", unit: "Unidade", state: "UF", city: "Cidade", email: "E-mail", phone: "Telefone", website: "Site",
  linkedin: "LinkedIn", url: "Link", published_url: "Link publicado", published_url_short: "Link do Short", amount: "Valor",
  date: "Data", due_date: "Prazo", password: "Senha", current: "Senha atual", new: "Nova senha", priority: "Prioridade",
  status: "Status", kind: "Tipo", category: "Categoria", niche: "Nicho", platform: "Plataforma", handle: "@ do perfil",
  xp: "XP", xp_reward: "XP da etapa", sla_days: "SLA (dias)", currency: "Moeda", country: "País", terms: "Termos", links: "Links",
  max_channels: "Máx. de canais", reason: "Motivo", segment: "Segmento", source: "Origem", objetivo: "Objetivo",
  temperature: "Temperatura", max_tokens: "Máx. de tokens", timeout: "Tempo limite", api_key_env: "Variável da chave",
};
function validationMsg(e) {
  const loc = (e.loc || []).filter((x) => x !== "body");
  const raw = loc[0];
  const field = typeof raw === "string" ? (FIELD_NAMES[raw] || raw.replace(/_/g, " ")) : "";
  const c = e.ctx || {};
  const opts = (c.expected || "").replace(/'/g, "\"").replace(/ or /g, ", ");
  const t = e.type || "";
  const what = t === "missing" ? "é obrigatório"
    : t === "string_too_short" ? (c.min_length === 1 ? "não pode ficar vazio" : `precisa de pelo menos ${c.min_length} caracteres`)
    : t === "string_too_long" ? `aceita no máximo ${c.max_length} caracteres`
    : t === "string_pattern_mismatch" ? "está num formato inválido"
    : t === "literal_error" || t === "enum" ? `precisa ser uma destas opções: ${opts || "valor válido"}`
    : t === "greater_than" ? `precisa ser maior que ${c.gt}` : t === "greater_than_equal" ? `precisa ser no mínimo ${c.ge}`
    : t === "less_than" ? `precisa ser menor que ${c.lt}` : t === "less_than_equal" ? `precisa ser no máximo ${c.le}`
    : t.startsWith("int_") || t.startsWith("float_") || t === "decimal_parsing" ? "precisa ser um número"
    : t.startsWith("date") || t.startsWith("datetime") ? "precisa ser uma data válida"
    : t === "too_long" ? `aceita no máximo ${c.max_length} itens`
    : t === "value_error" ? String(e.msg || "").replace(/^Value error, /, "")
    : "tem um valor inválido";
  return field ? `${field} ${what}` : what.charAt(0).toUpperCase() + what.slice(1);
}

// ---- Leitura rápida ao trocar de tela
// Ao abrir uma tela, os GETs devolvem na hora o que veio na última visita e buscam a versão nova
// em segundo plano; se algo mudou, o app redesenha a tela (navCache.end). Fora da abertura
// (botões, atualização automática), toda leitura vai ao servidor. Pedidos iguais ao mesmo tempo
// viram um só.
const FRESH_MS = 5000;     // abaixo disso nem confere de novo (ex.: o redesenho logo após conferir)
const MAX_ENTRIES = 80;
const cache = new Map();     // url -> { t, data, json }
const inflight = new Map();  // url -> Promise
let gen = 0;                 // muda a cada gravação/login: respostas antigas não entram no cache
let nav = null;              // abertura de tela em andamento

function forget() { gen++; cache.clear(); inflight.clear(); }
const copy = (d) => (d === null || typeof d !== "object" ? d : structuredClone(d));

function fetchGet(url, path) {
  let p = inflight.get(url);
  if (!p) {
    const g = gen;
    p = send("GET", url, path).then((data) => {
      if (g === gen) {
        cache.delete(url);
        cache.set(url, { t: Date.now(), data, json: JSON.stringify(data) });
        if (cache.size > MAX_ENTRIES) cache.delete(cache.keys().next().value);
      }
      return data;
    }).finally(() => { if (inflight.get(url) === p) inflight.delete(url); });
    inflight.set(url, p);
  }
  return p;
}

function cachedGet(path, params) {
  const url = apiUrl(path, params);
  const hit = cache.get(url);
  const n = nav;
  if (n && hit) {
    if (Date.now() - hit.t > FRESH_MS) {
      n.pending.push(fetchGet(url, path).then((d) => { if (JSON.stringify(d) !== hit.json) n.changed = true; }, () => {}));
    }
    return Promise.resolve(copy(hit.data));
  }
  return fetchGet(url, path).then(copy);
}

/** Usado pelo roteador: begin() ao abrir uma tela; end() diz (depois de conferir) se precisa redesenhar. */
export const navCache = {
  begin() { nav = { changed: false, pending: [] }; return nav; },
  async end(n) {
    if (nav === n) nav = null;
    await Promise.all(n.pending);
    return n.changed;
  },
  clear: forget,
};

export const api = {
  get: (p, params) => cachedGet(p, params),
  post: (p, body = {}) => request("POST", p, body),
  put: (p, body = {}) => request("PUT", p, body),
  patch: (p, body = {}) => request("PATCH", p, body),
  del: (p) => request("DELETE", p),
};
