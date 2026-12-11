// Ambiente Enterprise: CRM comercial (empresas Target, contatos e organograma do cliente).
// Rotas: #/enterprise (painel), #/enterprise/companies (carteira), #/enterprise/company/<id>.
import { api } from "../api.js";
import { confirmBox, esc, fmtDate, formModal, toast, toastErr } from "../ui.js";
import { directorOptions, lockBadge } from "./shared.js";

export const STATUS = { target: "Target", prospect: "Prospect", client: "Cliente", inactive: "Inativa" };
const SIZE = { "": "—", micro: "Micro", small: "Pequena", medium: "Média", large: "Grande" };
const PRIORITY = { A: "A · alta", B: "B · média", C: "C · baixa" };
const ROLE = { "": "—", decisor: "Decisor", influenciador: "Influenciador", usuario: "Usuário", bloqueador: "Bloqueador" };
const RELATIONSHIP = { frio: "Frio", morno: "Morno", quente: "Quente" };

const statusBadge = (s) => `<span class="badge ent-${esc(s)}">${esc(STATUS[s] || s)}</span>`;
const prioBadge = (p) => `<span class="badge ent-p-${esc(p)}" title="Prioridade ${esc(p)}">${esc(p)}</span>`;
const roleBadge = (r) => (r ? `<span class="badge ent-role-${esc(r)}">${esc(ROLE[r] || r)}</span>` : "");
const relBadge = (r) => `<span class="badge ent-rel-${esc(r)}">${esc(RELATIONSHIP[r] || r)}</span>`;
const tagList = (tags) => (tags || []).map((t) => `<span class="tag">#${esc(t)}</span>`).join(" ");

/** Só links http(s): nada de javascript: vindo de um campo de texto. */
function safeUrl(u) {
  const v = String(u || "").trim();
  if (!v) return "";
  const full = /^https?:\/\//i.test(v) ? v : /^[a-z][a-z0-9+.-]*:/i.test(v) ? "" : `https://${v}`;
  try { return full && /^https?:$/.test(new URL(full).protocol) ? full : ""; } catch { return ""; }
}
const link = (u, label) => { const s = safeUrl(u); return s ? `<a href="${esc(s)}" target="_blank" rel="noopener noreferrer">${esc(label || u)}</a>` : esc(u || "—"); };

export async function render(el, params, ctx) {
  const [page = "home", id] = params;
  if (page === "companies") return companiesView(el, ctx);
  if (page === "company") return companyView(el, Number(id), ctx);
  return homeView(el, ctx);
}

// ------------------------------------------------------------------ formulários
function companyFields(ctx, c = {}, segments = []) {
  return [
    { name: "name", label: "Nome da empresa", value: c.name, required: true, full: true },
    { name: "status", label: "Situação", type: "select", value: c.status || "target", options: Object.entries(STATUS) },
    { name: "priority", label: "Prioridade", type: "select", value: c.priority || "B", options: Object.entries(PRIORITY) },
    { name: "segment", label: "Segmento", value: c.segment, list: segments, emptyAs: "", placeholder: "indústria, varejo, saúde…" },
    { name: "size", label: "Porte", type: "select", value: c.size ?? "", emptyAs: "", options: Object.entries(SIZE) },
    { name: "city", label: "Cidade", value: c.city, emptyAs: "" },
    { name: "state", label: "UF", value: c.state, emptyAs: "", placeholder: "SP", maxlength: 2, pattern: "[A-Za-z]{2}", patternHint: "Sigla do estado com 2 letras (ex.: SP)" },
    { name: "website", label: "Site", value: c.website, emptyAs: "" },
    { name: "source", label: "Origem do contato", value: c.source, emptyAs: "", placeholder: "indicação, evento, LinkedIn…" },
    { name: "director_id", label: "Responsável comercial", type: "select", numeric: true,
      value: c.director_id ?? ctx.me?.id ?? "", options: directorOptions(ctx) },
    { name: "tags", label: "Tags (separe por vírgula)", value: (c.tags || []).join(", "), emptyAs: "", full: true },
    { name: "notes", label: "Observações", type: "textarea", value: c.notes, emptyAs: "" },
  ];
}

function contactFields(contact = {}, contacts = []) {
  return [
    { name: "name", label: "Nome", value: contact.name, required: true, full: true },
    { name: "job_title", label: "Cargo", value: contact.job_title, emptyAs: "" },
    { name: "department", label: "Área / departamento", value: contact.department, emptyAs: "" },
    { name: "reports_to_id", label: "Responde a (organograma)", type: "select", numeric: true, value: contact.reports_to_id ?? "",
      options: [["", "— ninguém (topo) —"], ...contacts.filter((x) => x.id !== contact.id).map((x) => [x.id, `${x.name}${x.job_title ? " · " + x.job_title : ""}`])] },
    { name: "role_in_deal", label: "Papel na decisão", type: "select", value: contact.role_in_deal ?? "", emptyAs: "", options: Object.entries(ROLE) },
    { name: "relationship", label: "Relacionamento", type: "select", value: contact.relationship || "frio", options: Object.entries(RELATIONSHIP) },
    { name: "email", label: "E-mail", type: "email", value: contact.email, emptyAs: "" },
    { name: "phone", label: "Telefone", value: contact.phone, emptyAs: "" },
    { name: "linkedin", label: "LinkedIn", value: contact.linkedin, emptyAs: "" },
    { name: "last_contact_at", label: "Último contato", type: "date", value: contact.last_contact_at },
    { name: "notes", label: "Observações", type: "textarea", value: contact.notes, emptyAs: "" },
  ];
}

async function newCompany(ctx, segments = []) {
  return formModal({
    title: "Nova empresa", fields: companyFields(ctx, {}, segments), submitLabel: "Cadastrar",
    onSubmit: (data) => api.post("/enterprise/companies", data),
  });
}

// ------------------------------------------------------------------ painel
async function homeView(el, ctx) {
  const s = await api.get("/enterprise/summary");
  const tile = (label, value, cls = "") => `<div><small>${label}</small><b class="${cls}">${value}</b></div>`;
  el.innerHTML = `
    <div class="page-head">
      <div><div class="crumbs">ENTERPRISE · CRM COMERCIAL</div><h1>Painel Enterprise</h1></div>
      <div class="row"><a class="btn" href="#/enterprise/companies">Ver empresas</a>
        <button class="btn primary" data-new-company>+ Empresa</button></div>
    </div>
    <section class="panel hi">
      <h2>CARTEIRA</h2>
      <div class="ticker">
        ${tile("Empresas", s.companies)}${tile("Contatos", s.contacts, "b")}
        ${tile("Targets", s.by_status.target, "b")}${tile("Prospects", s.by_status.prospect, "y")}
        ${tile("Clientes", s.by_status.client, "g")}${tile("Prioridade A", s.by_priority.A, "r")}
      </div>
    </section>
    <div class="grid cols-2" style="margin-top:16px">
      <section class="panel">
        <h2>SEM NENHUM CONTATO</h2>
        ${s.without_contacts.length ? `<ul class="list">${s.without_contacts.map((c) => `<li>${prioBadge(c.priority)}
          <div class="grow"><a class="title" href="#/enterprise/company/${c.id}">${esc(c.name)}</a></div></li>`).join("")}</ul>
          ${s.without_contacts_total > s.without_contacts.length ? `<small class="dim">e mais ${s.without_contacts_total - s.without_contacts.length}…</small>` : ""}`
          : `<p class="empty">${s.companies ? "Todas as empresas em prospecção têm contato." : "Cadastre a primeira empresa para começar."}</p>`}
      </section>
      <section class="panel">
        <h2>SEGMENTOS</h2>
        ${s.top_segments.length ? `<ul class="list">${s.top_segments.map((x) => `<li><div class="grow">
          <a class="title" href="#/enterprise/companies?segment=${encodeURIComponent(x.segment)}">${esc(x.segment)}</a></div>
          <span class="badge">${x.count}</span></li>`).join("")}</ul>` : `<p class="empty">Preencha o segmento das empresas para ver a distribuição.</p>`}
      </section>
      <section class="panel">
        <h2>CADASTRADAS RECENTEMENTE</h2>
        ${s.recent.length ? `<ul class="list">${s.recent.map((c) => `<li><div class="grow">
          <a class="title" href="#/enterprise/company/${c.id}">${esc(c.name)}</a></div>${statusBadge(c.status)}</li>`).join("")}</ul>`
          : `<p class="empty">Nenhuma empresa ainda.</p>`}
      </section>
    </div>`;
  el.addEventListener("click", async (e) => {
    if (!e.target.closest("[data-new-company]")) return;
    try { const c = await newCompany(ctx, s.top_segments.map((x) => x.segment)); if (c?.id) ctx.go(`#/enterprise/company/${c.id}`); } catch (err) { toastErr(err); }
  });
}

// ------------------------------------------------------------------ carteira
async function companiesView(el, ctx) {
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const f = { q: "", status: "", priority: "", segment: params.get("segment") || "", size: "", mine: false };
  let all = [];
  const filtered = () => all;

  const loadList = async () => {
    all = await api.get("/enterprise/companies", {
      q: f.q.trim(), status: f.status, priority: f.priority, segment: f.segment, size: f.size,
      director_id: f.mine ? ctx.me?.id : "",
    });
  };
  const segmentsOf = (rows) => [...new Set(rows.map((c) => c.segment).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  await loadList();
  let known = segmentsOf(all);

  const drawList = () => {
    const rows = filtered();
    el.querySelector("#co-list").innerHTML = rows.length ? `<ul class="list">${rows.map((c) => `<li>
      ${prioBadge(c.priority)}
      <div class="grow"><a class="title" href="#/enterprise/company/${c.id}">${esc(c.name)}</a>
        <small>${[c.segment, [c.city, c.state].filter(Boolean).join("/"), SIZE[c.size] !== "—" ? SIZE[c.size] : ""].filter(Boolean).map(esc).join(" · ") || "sem segmento"}
          · ${esc(ctx.directorName(c.director_id))} · ${c.contacts_count} contato(s)</small>
        ${c.tags.length ? `<div>${tagList(c.tags)}</div>` : ""}</div>
      ${c.can_edit ? "" : lockBadge("Só o responsável comercial edita esta empresa")}
      ${statusBadge(c.status)}</li>`).join("")}</ul>`
      : `<p class="empty">${all.length || f.q || f.status || f.priority || f.segment || f.size || f.mine ? "Nenhuma empresa com esses filtros." : "Nenhuma empresa cadastrada. Comece pela primeira Target."}</p>`;
    el.querySelector("#co-count").textContent = `${rows.length} empresa(s)`;
  };

  const opts = (entries, current) => entries.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(current) ? "selected" : ""}>${esc(l)}</option>`).join("");
  el.innerHTML = `
    <div class="page-head">
      <div><div class="crumbs">ENTERPRISE · CRM COMERCIAL</div><h1>Empresas</h1></div>
      <div class="row"><small class="dim" id="co-count"></small><button class="btn primary" data-new-company>+ Empresa</button></div>
    </div>
    <div class="filters">
      <div class="field"><label for="f_q">Buscar</label><input id="f_q" type="search" placeholder="nome da empresa" value="${esc(f.q)}"></div>
      <div class="field"><label for="f_status">Situação</label><select id="f_status">${opts([["", "Todas"], ...Object.entries(STATUS)], f.status)}</select></div>
      <div class="field"><label for="f_priority">Prioridade</label><select id="f_priority">${opts([["", "Todas"], ...Object.entries(PRIORITY)], f.priority)}</select></div>
      <div class="field"><label for="f_segment">Segmento</label><select id="f_segment">${opts([["", "Todos"], ...known.map((x) => [x, x])], f.segment)}</select></div>
      <div class="field"><label for="f_size">Porte</label><select id="f_size">${opts([["", "Todos"], ...Object.entries(SIZE).filter(([k]) => k)], f.size)}</select></div>
      <div class="field"><label class="check"><input id="f_mine" type="checkbox"> Só as minhas</label></div>
    </div>
    <section class="panel" id="co-list"></section>`;
  drawList();

  let timer;
  const refresh = async () => { try { await loadList(); known = [...new Set([...known, ...segmentsOf(all)])]; drawList(); } catch (err) { toastErr(err); } };
  el.addEventListener("input", (e) => {
    if (e.target.id === "f_q") { f.q = e.target.value; clearTimeout(timer); timer = setTimeout(refresh, 250); }
  });
  el.addEventListener("change", (e) => {
    const map = { f_status: "status", f_priority: "priority", f_segment: "segment", f_size: "size" };
    if (map[e.target.id]) { f[map[e.target.id]] = e.target.value; refresh(); }
    if (e.target.id === "f_mine") { f.mine = e.target.checked; refresh(); }
  });
  el.addEventListener("click", async (e) => {
    if (!e.target.closest("[data-new-company]")) return;
    try { const c = await newCompany(ctx, known); if (c?.id) ctx.go(`#/enterprise/company/${c.id}`); } catch (err) { toastErr(err); }
  });
}

// ------------------------------------------------------------------ empresa
async function companyView(el, id, ctx) {
  let tab = "contacts";
  let company, contacts, tree;

  const load = async () => {
    [company, contacts, tree] = await Promise.all([
      api.get(`/enterprise/companies/${id}`),
      api.get(`/enterprise/companies/${id}/contacts`),
      api.get(`/enterprise/companies/${id}/orgchart`),
    ]);
  };
  await load();

  const byId = () => Object.fromEntries(contacts.map((c) => [c.id, c]));

  const dataTab = () => `<dl class="kv">
    <div><dt>Segmento</dt><dd>${esc(company.segment || "—")}</dd></div>
    <div><dt>Porte</dt><dd>${esc(SIZE[company.size] || "—")}</dd></div>
    <div><dt>Cidade / UF</dt><dd>${esc([company.city, company.state].filter(Boolean).join(" / ") || "—")}</dd></div>
    <div><dt>Site</dt><dd>${company.website ? link(company.website) : "—"}</dd></div>
    <div><dt>Origem do contato</dt><dd>${esc(company.source || "—")}</dd></div>
    <div><dt>Responsável</dt><dd>${esc(ctx.directorName(company.director_id))}</dd></div>
    <div><dt>Tags</dt><dd>${company.tags.length ? tagList(company.tags) : "—"}</dd></div>
    <div><dt>Cadastro</dt><dd>${fmtDate(company.created_at)}</dd></div>
    <div class="wide"><dt>Observações</dt><dd class="pre">${esc(company.notes || "—")}</dd></div></dl>`;

  const contactsTab = () => {
    const names = byId();
    return `<div class="panel-title"><h2>CONTATOS</h2>${company.can_edit ? `<button class="btn sm primary" data-new-contact>+ Contato</button>` : ""}</div>
      ${contacts.length ? `<ul class="list">${contacts.map((c) => `<li>
        <div class="grow"><div class="title"><b>${esc(c.name)}</b>${c.job_title ? " · " + esc(c.job_title) : ""}</div>
          <small>${[c.department ? esc(c.department) : "",
            c.email ? `<a href="mailto:${esc(c.email)}">${esc(c.email)}</a>` : "",
            c.phone ? `<a href="tel:${esc(c.phone.replace(/[^\d+]/g, ""))}">${esc(c.phone)}</a>` : "",
            c.linkedin ? link(c.linkedin, "LinkedIn") : "",
            c.reports_to_id && names[c.reports_to_id] ? "responde a " + esc(names[c.reports_to_id].name) : "",
            c.last_contact_at ? "último contato " + fmtDate(c.last_contact_at) : ""].filter(Boolean).join(" · ") || "sem detalhes"}</small></div>
        ${roleBadge(c.role_in_deal)}${relBadge(c.relationship)}
        ${c.can_edit ? `<button class="btn sm ghost" data-edit-contact="${c.id}" aria-label="Editar contato">✎</button>` : ""}</li>`).join("")}</ul>`
        : `<p class="empty">Nenhum contato. Cadastre quem decide, quem influencia e quem usa.</p>`}`;
  };

  const orgNode = (n) => `<li><div class="org-node ${company.can_edit ? "click" : ""}" ${company.can_edit ? `data-edit-contact="${n.id}" title="Editar"` : ""}>
      <b>${esc(n.name)}</b><small>${esc(n.job_title || "—")}${n.department ? " · " + esc(n.department) : ""}</small>
      <span class="row" style="gap:4px">${roleBadge(n.role_in_deal)}${relBadge(n.relationship)}</span></div>
      ${n.children.length ? `<ul>${n.children.map(orgNode).join("")}</ul>` : ""}</li>`;

  const orgTab = () => `<div class="panel-title"><h2>ORGANOGRAMA</h2>${company.can_edit ? `<button class="btn sm primary" data-new-contact>+ Contato</button>` : ""}</div>
    ${tree.length ? `<ul class="org">${tree.map(orgNode).join("")}</ul>
      <p class="dim" style="font-size:17px">A hierarquia vem do campo "Responde a" de cada contato.</p>`
      : `<p class="empty">Sem contatos para desenhar. Cadastre o primeiro e indique a quem cada pessoa responde.</p>`}`;

  const draw = () => {
    el.innerHTML = `
      <div class="crumbs"><a href="#/enterprise/companies">EMPRESAS</a> · ${esc(STATUS[company.status]).toUpperCase()}</div>
      <section class="panel hi">
        <div class="page-head" style="margin-bottom:8px">
          <div><h1>${esc(company.name)}</h1>
            <div class="row">${statusBadge(company.status)}${prioBadge(company.priority)}
              <small class="dim">${esc(company.segment || "sem segmento")} · responsável: ${esc(ctx.directorName(company.director_id))}</small>
              ${company.can_edit ? "" : lockBadge("Só o responsável comercial edita esta empresa")}</div></div>
          ${company.can_edit ? `<div class="row"><button class="btn" data-edit-company>✎ Editar</button><button class="btn danger" data-del-company>Excluir</button></div>` : ""}
        </div>
      </section>
      <div class="channel-tabs" style="margin-top:16px">
        ${[["contacts", `Contatos (${contacts.length})`], ["org", "Organograma"], ["data", "Dados"]].map(([k, l]) =>
          `<button class="btn ${tab === k ? "active" : ""}" data-tab="${k}">${esc(l)}</button>`).join("")}
      </div>
      <section class="panel">${tab === "data" ? dataTab() : tab === "org" ? orgTab() : contactsTab()}</section>`;
  };
  draw();

  const reload = async () => { await load(); draw(); };
  el.addEventListener("click", async (e) => {
    try {
      const t = e.target.closest("[data-tab]");
      if (t) { tab = t.dataset.tab; draw(); return; }
      if (e.target.closest("[data-edit-company]")) {
        const ok = await formModal({
          title: "Editar empresa", fields: companyFields(ctx, company), submitLabel: "Salvar",
          onSubmit: (data) => api.patch(`/enterprise/companies/${id}`, data),
        });
        if (ok) { await ctx.loadRefs(); await reload(); toast("Empresa atualizada", "xp"); }
        return;
      }
      if (e.target.closest("[data-del-company]")) {
        if (!(await confirmBox(`Excluir "${company.name}" e os ${contacts.length} contato(s) dela? Isso não pode ser desfeito.`, "Excluir"))) return;
        await api.del(`/enterprise/companies/${id}`);
        toast("Empresa excluída");
        ctx.go("#/enterprise/companies");
        return;
      }
      if (e.target.closest("[data-new-contact]")) {
        const ok = await formModal({
          title: "Novo contato", fields: contactFields({}, contacts), submitLabel: "Cadastrar",
          onSubmit: (data) => api.post(`/enterprise/companies/${id}/contacts`, data),
        });
        if (ok) await reload();
        return;
      }
      const edit = e.target.closest("[data-edit-contact]");
      if (edit) {
        const c = contacts.find((x) => x.id === Number(edit.dataset.editContact));
        if (!c) return;
        const ok = await formModal({
          title: "Editar contato", fields: contactFields(c, contacts), submitLabel: "Salvar",
          extraActions: [{ label: "Excluir", cls: "danger", onClick: async () => {
            if (!(await confirmBox(`Excluir o contato "${c.name}"? Quem responde a ele passa para o topo do organograma.`, "Excluir"))) return false;
            await api.del(`/enterprise/contacts/${c.id}`); return true;
          } }],
          onSubmit: (data) => api.patch(`/enterprise/contacts/${c.id}`, data),
        });
        if (ok) await reload();
      }
    } catch (err) { toastErr(err); }
  });
}
