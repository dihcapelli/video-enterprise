// Resultados: desempenho dos vídeos publicados no YouTube, comparados com o normal do próprio canal
// (views ÷ mediana dos outros vídeos do mesmo formato com 7 dias ou mais).
import { api } from "../api.js";
import { esc, fmtDate, fmtDateTime, fmtNum, toast, toastErr } from "../ui.js";

const ORDERS = { ratio: "Maior razão", views: "Mais views", date: "Mais recentes" };
const BAND = { viral: "collab", destaque: "collab", acima: "info", normal: "", sem_dados: "lock" };
const BAND_LABEL = { viral: "VIRAL", destaque: "DESTAQUE", acima: "ACIMA", normal: "NORMAL", sem_dados: "SEM BASE" };
const KIND = { longo: "LONGO", short: "SHORT" };
const x = (r) => (r == null ? "—" : `${String(r.toFixed(1)).replace(".", ",")}×`);

function rowHtml(r) {
  const ages = r.ages.filter((a) => a.views != null)
    .map((a) => `${a.days}d: ${fmtNum(a.views)}${a.ratio != null ? ` (${x(a.ratio)})` : ""}`).join(" · ");
  const p = r.packaging || {};
  return `<li>
    <div class="grow">
      <div class="row between"><b>${esc(r.title)}</b><span class="badge">${KIND[r.kind] || esc(r.kind)}</span></div>
      <div class="row" style="gap:8px"><span class="badge ${BAND[r.comparison.band] ?? ""}">${BAND_LABEL[r.comparison.band] || ""}</span>
        <b>${esc(r.comparison.text)}</b></div>
      <small>${fmtNum(r.views)} views · ${fmtNum(r.likes)} likes · ${fmtNum(r.comments)} comentários
        ${r.published_at ? ` · no ar desde ${fmtDate(r.published_at.slice(0, 10))}` : ""}</small>
      ${ages ? `<div class="dim">Na mesma idade, contra a mediana do canal: ${ages}</div>` : ""}
      ${p.title || p.thumb ? `<div class="dim">${p.formula ? `Fórmula do título: ${esc(p.formula)}` : ""}${p.formula && p.thumb ? " · " : ""}${p.thumb ? `Thumb: ${esc(p.thumb)}` : ""}</div>` : ""}
    </div>
    <a class="btn sm" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer" title="Abrir no YouTube">▶ Ver</a>
  </li>`;
}

export async function render(el, params, ctx) {
  const channels = (await api.get("/channels")).filter((c) => c.status !== "archived");
  if (!channels.length) {
    el.innerHTML = `<div class="page-head"><h1>RESULTADOS</h1></div><div class="panel"><p class="empty">Nenhum canal cadastrado.</p></div>`;
    return;
  }
  let channelId = Number(params[0]) || channels[0].id;
  if (!channels.some((c) => c.id === channelId)) channelId = channels[0].id;
  const ch = channels.find((c) => c.id === channelId);
  let order = sessionStorage.getItem("studio.results.order") || "ratio";
  let data = await api.get(`/results/${channelId}`);

  const paint = () => {
    const key = { ratio: (r) => r.ratio ?? -1, views: (r) => r.views ?? -1, date: (r) => Date.parse(r.published_at || 0) }[order];
    const rows = [...data.rows].sort((a, b) => key(b) - key(a));
    const y = data.youtube;
    const m = data.medians || {};
    const lr = data.last_run || {};
    el.innerHTML = `
      <div class="crumbs"><a href="#/data">DADOS / KPIs</a> › RESULTADOS</div>
      <div class="page-head"><h1>RESULTADOS</h1>
        <div class="row"><a class="btn ghost" href="#/production/${channelId}">Quadro</a>
          ${ch.can_edit === false ? "" : `<button class="btn primary" data-collect ${data.has_key ? "" : "disabled"}>↻ Atualizar agora</button>`}</div></div>
      <nav class="channel-tabs" aria-label="Canais">
        ${channels.map((c) => `<a class="btn sm ${c.id === channelId ? "active" : ""}" href="#/results/${c.id}">${esc(c.name)}</a>`).join("")}
      </nav>
      <p class="dim">Como cada vídeo publicado foi em relação ao normal do canal: views ÷ mediana dos outros vídeos
        do mesmo formato (longo ou Short) com 7 dias ou mais. Atualiza sozinho 1 vez por dia.</p>
      ${data.has_key ? "" : `<section class="panel" style="margin-bottom:16px"><h2>FALTA A CHAVE DO YOUTUBE</h2>
        <p>Crie uma chave da <b>YouTube Data API v3</b> no Google Cloud Console e coloque no arquivo <code>.env</code>
        do Studio: <code>YOUTUBE_API_KEY=...</code>. Depois reinicie o Studio. A chave fica só no computador, nunca no banco.</p></section>`}
      <section class="panel" style="margin-bottom:16px">
        ${y ? `<div class="row between"><h2 style="margin:0">${esc(y.title || ch.name)}</h2>
            <small>${fmtNum(y.subscribers)} inscritos · ${fmtNum(y.total_views)} views no canal · ${y.videos_read} vídeos lidos</small></div>
          <p style="margin-bottom:0">Mediana do canal: ${m.longo != null ? `<b>${fmtNum(m.longo)}</b> views nos longos` : "longos ainda sem base"}
            · ${m.short != null ? `<b>${fmtNum(m.short)}</b> nos Shorts` : "Shorts ainda sem base"}</p>
          <small class="dim">Última leitura: ${fmtDateTime(y.updated_at)}${lr.day ? ` · coleta diária: ${fmtDate(lr.day)}` : ""}</small>
          ${y.error ? `<p><span class="badge critical" style="white-space:normal">${esc(y.error)}</span></p>` : ""}`
        : `<p class="empty" style="margin:0">Ainda sem leitura do YouTube para este canal. Salve o link do vídeo no item (✎ → Link publicado)
            e preencha o @ da plataforma YouTube do time.</p>`}
      </section>
      <nav class="pf-filter" aria-label="Ordenar">
        ${Object.entries(ORDERS).map(([k, l]) => `<button class="btn sm ${order === k ? "active" : ""}" data-order="${k}">${l}</button>`).join("")}
      </nav>
      <section class="panel">
        ${rows.length ? `<ul class="list">${rows.map(rowHtml).join("")}</ul>`
          : `<p class="empty">Nenhum vídeo com dados ainda. Quando o link estiver público, a primeira leitura sai na hora.</p>`}
        ${data.pending.length ? `<p class="dim">${data.pending.length} item(ns) com link ainda sem leitura (vídeo ainda não público, ou link de outro canal):
          ${data.pending.map((p) => esc(p.title)).join(", ")}</p>` : ""}
      </section>`;
  };
  paint();

  el.addEventListener("click", async (e) => {
    const t = e.target;
    try {
      if (t.closest("[data-order]")) {
        order = t.closest("[data-order]").dataset.order;
        sessionStorage.setItem("studio.results.order", order);
        paint();
      } else if (t.closest("[data-collect]")) {
        const b = t.closest("[data-collect]");
        b.disabled = true;
        const out = await api.post(`/results/${channelId}/collect`);
        data = out.results;
        paint();
        toast(out.errors.length ? esc(out.errors.join(" · ")) : `Lido! ${out.photos} vídeo(s) · ${out.units} unidade(s) da cota`, out.errors.length ? "err" : "xp");
      }
    } catch (err) { toastErr(err); paint(); }
  });
}
