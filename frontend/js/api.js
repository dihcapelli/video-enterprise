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
  },
  clear() { localStorage.removeItem("studio.director"); localStorage.removeItem("studio.token"); },
};

async function request(method, path, body, params) {
  let url = `${BASE}/api${path}`;
  if (params) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") qs.set(k, v);
    const s = qs.toString();
    if (s) url += `?${s}`;
  }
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

export const api = {
  get: (p, params) => request("GET", p, undefined, params),
  post: (p, body = {}) => request("POST", p, body),
  put: (p, body = {}) => request("PUT", p, body),
  patch: (p, body = {}) => request("PATCH", p, body),
  del: (p) => request("DELETE", p),
};
