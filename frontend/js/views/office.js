// Tela inicial: vista de cima do escritório funcionando.
// Em cima, as salas dos diretores (cada uma trancada por senha); embaixo, o salão com os times
// trabalhando (mesas, figurantes digitando, monitores coloridos pelo estado dos avisos).
// No meio, "Mensagens & Mural": uma caixa por diretor para mandar mensagem direta (e o mural de avisos)
// e, para quem está logado, os últimos avisos pregados no mural.
import { api, session } from "../api.js";
import { avatarEditor, avatarSvg, defaultAppearance, directorSvg, npcAppearance } from "../avatar.js";
import { noticeRow, openNotice } from "./mail.js";
import { esc, fmtDateTime, formHtml, levelBar, modal, pfChip, readForm, toast, toastErr } from "../ui.js";

const ROOM_COLORS = ["#3b82f6", "#e5484d", "#30a46c", "#f2c94c", "#a371f7", "#f08c3a"];
const roomColor = (slot) => ROOM_COLORS[(slot - 1) % ROOM_COLORS.length];
const REFRESH_MS = 20000;

export async function render(el, _params, ctx) {
  let data, mural = null;
  const fetchAll = async () => {
    const logged = session.token && ctx.me;
    const [o, m] = await Promise.all([api.get("/office"), logged ? api.get("/notifications", { limit: 3 }).catch(() => null) : null]);
    data = o; mural = m;
  };
  await fetchAll();
  const draw = () => { el.innerHTML = sceneHtml(data, mural, ctx); };
  draw();

  // Escritório "vivo": atualiza sozinho enquanto a tela está aberta.
  const timer = setInterval(async () => {
    if (!el.isConnected) return clearInterval(timer);
    if (document.hidden || document.querySelector(".modal-back")) return;
    try { await fetchAll(); draw(); } catch { /* servidor fora do ar: tenta de novo depois */ }
  }, REFRESH_MS);

  const reload = async () => { await ctx.loadRefs(); await fetchAll(); draw(); };

  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      const room = t.closest("[data-room]");
      if (room) {
        const slot = Number(room.dataset.room);
        const d = data.rooms.find((r) => r.slot === slot)?.director;
        if (!d) {
          if (!ctx.directors.length || (session.token && ctx.me)) { if (await hire(ctx, slot)) await reload(); }
          else toast("Entre na sala de um diretor para contratar um novo.", "err");
          return;
        }
        if (isMine(d)) return ctx.go("#/room");
        return login(ctx, d);
      }
      if (t.closest("[data-hire]")) {
        const free = data.rooms.find((r) => !r.director);
        if (free) { if (await hire(ctx, free.slot)) await reload(); }
        return;
      }
      const box = t.closest("[data-mailbox]");
      if (box) {
        const d = ctx.directors.find((x) => x.id === Number(box.dataset.mailbox));
        if (!d) return;
        if (!(session.token && ctx.me)) return toast("Entre na sua sala para mandar mensagens.", "err");
        if (isMine(d)) return toast("Esta é a sua caixa. Seus avisos ficam no ícone Correio, no topo.");
        return sendMessage(d);
      }
      const li = t.closest("[data-notice]");
      if (li) { await openNotice(li, ctx); return; }
      if (t.closest("[data-edit-me]")) { if (await characterModal(ctx, ctx.me)) await reload(); return; }
      if (t.closest("[data-enter]")) return ctx.go("#/room");
      const team = t.closest("[data-team]");
      if (team) {
        if (session.token && ctx.me) return ctx.go(`#/channels/${team.dataset.team}`);
        const tm = data.teams.find((x) => x.id === Number(team.dataset.team));
        return teamPeek(tm);
      }
      if (t.closest("[data-new-team]")) return ctx.go("#/channels");
    } catch (err) { toastErr(err); }
  });
}

const isMine = (d) => !!d && session.token && session.directorId === d.id;

// ------------------------------------------------------------------ cena
function sceneHtml(data, mural, ctx) {
  const me = session.token ? ctx.me : null;
  const st = data.stats;
  return `
    <section class="office" aria-label="Escritório">
      <div class="office-head">
        <h1>ESCRITÓRIO</h1>
        ${me ? `<button type="button" class="btn sm primary" data-hire>+ Contratar diretor</button>` : ""}
        <span class="dim">${me ? `Você está como <b>${esc(me.name)}</b>. Toque numa sala para trocar de diretor.` : "Toque na sua sala e digite a senha para entrar."}</span>
      </div>

      <div class="rooms">${data.rooms.map((r) => roomHtml(r, me)).join("")}</div>

      ${hallHtml(data, mural, me)}

      <div class="floor">
        <div class="floor-title"><span class="pixel">SALÃO DOS TIMES</span><small class="dim">${data.teams.length} time(s) trabalhando</small></div>
        <div class="pods">
          ${data.teams.map((t) => podHtml(t)).join("") || `<div class="pod pod-empty">
            <span class="pixel">Salão vazio</span><small class="dim">Crie o primeiro canal/time para ver a equipe trabalhando aqui.</small>
            ${me ? `<button class="btn sm primary" data-new-team>+ Criar time</button>` : ""}</div>`}
        </div>
      </div>
    </section>

    <div class="grid cols-2 office-panels">
      <section class="panel">
        <h2>PAINEL DO DIA</h2>
        <div class="ticker">
          <div><small>Em produção</small><b class="g">${st.items_active}</b></div>
          <div><small>Tarefas abertas</small><b class="b">${st.tasks_open}</b></div>
          <div><small>Feitas em 24h</small><b>${st.tasks_done_24h}</b></div>
          <div><small>Avisos críticos</small><b class="r">${st.alerts_critical}</b></div>
          <div><small>XP em 24h</small><b class="y">${st.xp_24h}</b></div>
        </div>
      </section>
      <section class="panel">
        <h2>ACONTECENDO AGORA</h2>
        ${data.activity.length ? `<ul class="list feed">${data.activity.map((a) => `<li>
            <span class="pixel ${a.xp >= 0 ? "up" : "down"}">${a.xp >= 0 ? "+" : ""}${a.xp}</span>
            <div class="grow"><div class="title"><b>${esc(a.director)}</b> · ${esc(a.text)}</div><small>${fmtDateTime(a.at)}</small></div></li>`).join("")}</ul>`
          : `<p class="empty">Nada nas últimas 24h. Conclua tarefas e etapas para aparecer aqui.</p>`}
      </section>
    </div>`;
}

function hallHtml(data, mural, me) {
  const boxes = data.rooms.filter((r) => r.director).map((r) => {
    const d = r.director;
    const mine = me && me.id === d.id;
    return `<button type="button" class="mbox ${mine ? "mine" : ""}" data-mailbox="${d.id}" style="--accent:${d.color || roomColor(r.slot)}"
      aria-label="${mine ? "Sua caixa de correio" : `Enviar mensagem para ${esc(d.name)}`}" title="${mine ? "Sua caixa" : `Mandar mensagem para ${esc(d.name)}`}">
      <span class="mbox-body"><span class="mbox-slot"></span></span>
      <span class="mbox-post"></span>
      <span class="mbox-name">${esc(d.name)}</span>
      <span class="mbox-n pixel">${mine ? "VOCÊ" : "ENVIAR"}</span>
    </button>`;
  }).join("");
  const board = me
    ? (mural?.items?.length
      ? `<ul class="list notices mural-list">${mural.items.map((n) => noticeRow(n, { compact: true })).join("")}</ul>`
      : `<p class="mural-empty">Nada novo no mural. Quando mexerem nos seus times, aparece aqui.</p>`)
    : `<p class="mural-empty">Entre na sua sala para ler seus avisos.<br><small>Toque na caixa de um diretor para mandar uma mensagem.</small></p>`;
  return `<div class="hall">
      <div class="hall-title"><span class="pixel">MENSAGENS &amp; MURAL</span></div>
      <div class="mailboxes" aria-label="Caixas de mensagem dos diretores">${boxes || `<small class="dim">Sem diretores ainda.</small>`}</div>
      <div class="mural" aria-label="Mural de avisos">
        <span class="pin l"></span><span class="pin r"></span>
        <div class="mural-head pixel">${me ? `MURAL DE ${esc(me.name).toUpperCase()}` : "MURAL"}</div>
        ${board}
      </div>
    </div>`;
}

function roomHtml(r, me) {
  const d = r.director;
  const accent = d?.color || roomColor(r.slot);
  if (!d) {
    return `<div class="droom-wrap"><button type="button" class="droom vacant" data-room="${r.slot}" style="--accent:${accent}" aria-label="Sala ${r.slot} vazia: contratar diretor">
      <span class="droom-wall"><span class="plate">SALA ${r.slot}</span></span>
      <span class="droom-floor"><span class="ddesk empty"></span><span class="hire pixel">+ CONTRATAR<br>DIRETOR</span></span>
      <span class="door"></span></button></div>`;
  }
  const mine = me && me.id === d.id;
  return `<div class="droom-wrap">
    <button type="button" class="droom ${mine ? "mine" : ""}" data-room="${r.slot}" style="--accent:${accent}"
      aria-label="${mine ? "Entrar na minha sala" : `Sala de ${esc(d.name)}: entrar com senha`}">
      <span class="droom-wall"><span class="plate">SALA ${r.slot}</span><span class="lock" title="${mine ? "Destrancada" : "Trancada"}">${mine ? "🔓" : "🔒"}</span></span>
      <span class="droom-floor">
        <span class="deco plant sm"></span>
        <span class="dboss">${directorSvg(d)}</span>
        <span class="ddesk"><span class="pc on"></span></span>
      </span>
      <span class="droom-info"><b>${esc(d.name)}</b><small>${esc(d.title)} · Lv ${d.level.level}</small>${levelBar(d.level)}</span>
      <span class="door ${mine ? "open" : ""}"></span>
    </button>
    ${mine ? `<div class="droom-actions"><button class="btn sm primary" data-enter>Entrar</button><button class="btn sm" data-edit-me>✎ Personagem</button></div>` : ""}
  </div>`;
}

function podHtml(t) {
  const busy = t.active_items + t.tasks_open;
  const seats = 4;
  const filled = t.status === "active" ? Math.min(seats, Math.max(1, Math.ceil(busy / 2))) : t.status === "paused" ? 0 : 1;
  const lvl = t.worst_alert || (busy ? "ok" : "idle");
  return `<button type="button" class="pod st-${esc(t.status)} lvl-${esc(lvl)}" data-team="${t.id}" aria-label="Time ${esc(t.name)}">
    <span class="pod-sign"><b>${esc(t.name)}</b><small>${t.responsible ? "Resp.: " + esc(t.responsible) : "sem responsável"}</small>
      ${t.collaborators?.length ? `<small class="collab-txt">🤝 collab: ${t.collaborators.map(esc).join(", ")}</small>` : ""}</span>
    <span class="desks">${Array.from({ length: seats }, (_, i) => `<span class="desk ${i < filled ? "on" : ""}">
        ${i < filled ? `<span class="npc" style="animation-delay:-${(i * 0.37 + t.id * 0.11) % 1}s">${avatarSvg(npcAppearance(t.id * 7 + i))}</span>` : `<span class="chair"></span>`}
        <span class="pc ${i < filled ? "on" : ""}"></span></span>`).join("")}</span>
    <span class="pod-meta">
      <span class="row" style="gap:4px">${t.platforms.slice(0, 5).map((p) => pfChip({ platform: p })).join("")}${t.platforms.length > 5 ? `<small>+${t.platforms.length - 5}</small>` : ""}</span>
      <small><b class="g">${t.active_items}</b> em produção · <b class="b">${t.tasks_open}</b> tarefas · ${t.done_items} publicados</small>
      ${t.status !== "active" ? `<small class="pixel warn">${t.status === "paused" ? "PAUSADO" : "PLANEJAMENTO"}</small>` : ""}
      ${t.alerts ? `<small class="${t.worst_alert === "critical" ? "down" : "warn"}">⚠ ${t.alerts} aviso(s)</small>` : ""}
    </span>
  </button>`;
}

// ------------------------------------------------------------------ acesso
async function login(ctx, d, dest = "#/room") {
  const setup = !d.has_password;
  const fields = setup
    ? [{ name: "password", label: "Crie sua senha (mín. 4)", type: "password", required: true, full: true },
       { name: "confirm", label: "Repita a senha", type: "password", required: true, full: true }]
    : [{ name: "password", label: "Senha", type: "password", required: true, full: true }];
  return modal({
    title: setup ? `Primeiro acesso — ${d.name}` : `Sala de ${d.name}`,
    body: `<div class="login-box"><div class="sprite login-av">${directorSvg(d)}</div>
      <div><p class="pixel" style="margin:0 0 6px">${esc(d.name)}</p><small class="dim">${esc(d.title)} · Lv ${d.level.level}</small>
      ${setup ? `<p class="dim" style="font-size:17px">Esta sala ainda não tem senha. Defina uma agora: só quem souber poderá editar os projetos dela.</p>` : ""}</div></div>
      ${formHtml(fields)}`,
    actions: [{ label: "Cancelar", cls: "ghost", value: false }, { label: setup ? "Definir e entrar" : "Entrar", cls: "primary", onClick: async (root) => {
      const f = readForm(root, fields);
      if (setup && f.password !== f.confirm) throw new Error("As senhas não conferem");
      const r = await api.post(setup ? "/auth/setup" : "/auth/login", { director_id: d.id, password: f.password });
      session.start(r.director.id, r.token);
      await ctx.loadRefs();
      toast(`Bem-vindo, ${esc(r.director.name)}!`, "xp");
      ctx.go(dest);
      return true;
    } }],
    onMount: enterSubmits,
  });
}

/** Enter no campo de senha confirma o modal (teclado do celular inclusive). */
function enterSubmits(root) {
  root.querySelector("form")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); root.querySelector(".actions .primary").click(); }
  });
}

async function hire(ctx, slot) {
  const fields = [
    { name: "name", label: "Nome", required: true },
    { name: "title", label: "Cargo / área", value: "Diretor" },
    { name: "password", label: "Senha da sala (mín. 4)", type: "password", required: true },
    { name: "confirm", label: "Repita a senha", type: "password", required: true },
  ];
  let editor;
  const first = !ctx.directors.length || !(session.token && ctx.me);
  return modal({
    title: `Contratar diretor — Sala ${slot}`, wide: true,
    body: `${formHtml(fields)}<label style="margin-top:4px">Personagem</label><div id="av-ed"></div>`,
    onMount: (root) => {
      editor = avatarEditor(root.querySelector("#av-ed"), defaultAppearance(roomColor(slot)));
      root.querySelector("[name=name]").focus();
    },
    actions: [{ label: "Cancelar", cls: "ghost", value: false }, { label: first ? "Contratar e entrar" : "Contratar", cls: "primary", onClick: async (root) => {
      const f = readForm(root, fields);
      if (f.password !== f.confirm) throw new Error("As senhas não conferem");
      const appearance = editor.get();
      const d = await api.post("/directors", { name: f.name, title: f.title || "Diretor", slot, password: f.password,
        color: appearance.top_color, appearance });
      if (first) {
        // Primeiro diretor do estúdio: já entra na própria sala.
        const r = await api.post("/auth/login", { director_id: d.id, password: f.password });
        session.start(d.id, r.token);
        await ctx.loadRefs();
        toast(`Bem-vindo, ${esc(d.name)}!`, "xp");
        ctx.go("#/room");
      } else {
        await ctx.loadRefs();
        toast(`${esc(d.name)} contratado(a)! Sala ${d.slot}.`, "xp");
      }
      return true;
    } }],
  });
}

/** Editor do personagem do diretor logado (usado no escritório e na sala). */
export async function characterModal(ctx, d) {
  let editor;
  const ok = await modal({
    title: "Editar personagem", wide: true,
    body: `<div id="av-ed"></div>`,
    onMount: (root) => { editor = avatarEditor(root.querySelector("#av-ed"), d.appearance && Object.keys(d.appearance).length ? d.appearance : defaultAppearance(d.color, d.sprite)); },
    actions: [{ label: "Cancelar", cls: "ghost", value: false }, { label: "Salvar personagem", cls: "primary", onClick: async () => {
      const appearance = editor.get();
      await api.patch(`/directors/${d.id}`, { appearance, color: appearance.top_color });
      return true;
    } }],
  });
  if (ok) { await ctx.refreshHud(); toast("Personagem atualizado!", "xp"); }
  return ok;
}

function teamPeek(t) {
  if (!t) return;
  modal({
    title: t.name,
    body: `<div class="row" style="gap:6px;margin-bottom:8px">${t.platforms.map((p) => pfChip({ platform: p })).join("")}</div>
      <p>${t.responsible ? `Responsável: <b>${esc(t.responsible)}</b>` : "Sem diretor responsável."}${t.collaborators?.length ? `<br>Collab: ${t.collaborators.map(esc).join(", ")}` : ""}</p>
      <p>${t.active_items} em produção · ${t.tasks_open} tarefas abertas · ${t.done_items} publicados${t.alerts ? ` · ${t.alerts} aviso(s)` : ""}</p>
      <p class="dim" style="font-size:17px">Entre na sua sala (toque nela, no topo do escritório) para ver os detalhes do time.</p>`,
    actions: [{ label: "OK", cls: "primary", value: true }],
  });
}

/** Caixa de correio do escritório: manda uma mensagem direta para outro diretor. */
function sendMessage(d) {
  const MAX = 500;
  return modal({
    title: `Mensagem para ${d.name}`,
    body: `<div class="field"><label for="msg_text">Mensagem</label>
      <textarea id="msg_text" maxlength="${MAX}" rows="5" placeholder="Escreva o recado. ${esc(d.name)} recebe no Correio."></textarea>
      <small class="dim" id="msg_count">0/${MAX}</small></div>`,
    onMount: (root) => {
      const ta = root.querySelector("#msg_text");
      ta.addEventListener("input", () => { root.querySelector("#msg_count").textContent = `${ta.value.length}/${MAX}`; });
    },
    actions: [{ label: "Cancelar", cls: "ghost", value: false }, { label: "Enviar", cls: "primary", onClick: async (root) => {
      const text = root.querySelector("#msg_text").value.trim();
      if (!text) throw new Error("Escreva a mensagem.");
      const r = await api.post("/notifications/send", { to_id: d.id, text });
      if (r.delivered) toast(`Mensagem enviada para ${esc(d.name)}!`, "xp");
      else toast(`${esc(d.name)} desativou o recebimento de mensagens diretas.`, "err");
      return true;
    } }],
  });
}
