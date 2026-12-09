// Cliente HTTP da API. O frontend só conversa com o backend por aqui,
// o que permite empacotá-lo num app (Capacitor/WebView) apontando para um domínio.
//   - Base da API: window.STUDIO_API_BASE  ||  localStorage "studio.apiBase"  ||  mesma origem.
const BASE = (window.STUDIO_API_BASE || localStorage.getItem("studio.apiBase") || "").replace(/\/$/, "");

export const session = {
  get directorId() { return Number(localStorage.getItem("studio.director")) || null; },
  set directorId(id) { id ? localStorage.setItem("studio.director", String(id)) : localStorage.removeItem("studio.director"); },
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
  if (session.directorId) headers["X-Director-Id"] = String(session.directorId);
  const res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    let msg = data?.detail ?? res.statusText;
    if (Array.isArray(msg)) msg = msg.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join(" | ");
    const err = new Error(msg || `Erro ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  get: (p, params) => request("GET", p, undefined, params),
  post: (p, body = {}) => request("POST", p, body),
  put: (p, body = {}) => request("PUT", p, body),
  patch: (p, body = {}) => request("PATCH", p, body),
  del: (p) => request("DELETE", p),
};
