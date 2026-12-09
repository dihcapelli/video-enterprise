// Ajustes: XP por tarefa, curva de level, limites de alerta e conexão com a API.
import { api, session } from "../api.js";
import { esc, formHtml, readForm, toast, toastErr } from "../ui.js";

export async function render(el, _p, ctx) {
  const s = await api.get("/settings");
  const fields = [
    { name: "task_xp_default", label: "XP padrão por tarefa", type: "number", min: 0, value: s.task_xp_default },
    { name: "level_base_xp", label: "XP do level 1 → 2", type: "number", min: 10, value: s.level_base_xp },
    { name: "level_growth", label: "Crescimento por level (1.0–3.0)", type: "number", step: "0.05", min: 1, value: s.level_growth },
    { name: "stall_days", label: "Dias sem movimento = parado", type: "number", min: 1, value: s.stall_days },
    { name: "due_soon_days", label: "Avisar prazo com N dias", type: "number", min: 0, value: s.due_soon_days },
    { name: "currency", label: "Moeda (ISO)", value: s.currency },
  ];
  el.innerHTML = `
    <div class="crumbs"><a href="#/room">SALA DO DIRETOR</a> › AJUSTES</div>
    <div class="page-head"><h1>AJUSTES</h1></div>
    <div class="grid cols-2">
      <section class="panel"><h2>XP, LEVEL E ALERTAS</h2>
        <div id="cfg">${formHtml(fields)}</div>
        <p class="dim" style="font-size:17px">XP por etapa de produção é configurado em cada pipeline.
          Tarefas podem ter XP próprio; sem valor, usam o padrão acima.</p>
        <button class="btn primary" data-save>Salvar</button>
      </section>
      <section class="panel"><h2>CURVA DE LEVEL</h2><div class="table-wrap" id="curve"></div></section>
      <section class="panel"><h2>MINHA SENHA</h2>
        <p class="dim" style="font-size:18px">A senha tranca a sua sala. Ao trocar, as sessões abertas em outros aparelhos saem.</p>
        <form id="pwd" class="form-grid" onsubmit="return false">
          <div class="field"><label for="pw-cur">Senha atual</label><input id="pw-cur" name="current" type="password" autocomplete="current-password"></div>
          <div class="field"><label for="pw-new">Nova senha (mín. 4)</label><input id="pw-new" name="new" type="password" autocomplete="new-password"></div>
          <div class="field"><label for="pw-conf">Repita a nova</label><input id="pw-conf" name="confirm" type="password" autocomplete="new-password"></div>
        </form>
        <button class="btn primary" data-pwd>Trocar senha</button>
      </section>
      <section class="panel"><h2>CONEXÃO (APP / DOMÍNIO)</h2>
        <p class="dim" style="font-size:18px">Deixe vazio para usar o mesmo servidor. Num app mobile, aponte para o seu domínio (ex.: https://studio.seudominio.com).</p>
        <div class="field"><label for="apibase">URL base da API</label>
          <input id="apibase" value="${esc(localStorage.getItem("studio.apiBase") || "")}" placeholder="(mesma origem)"></div>
        <button class="btn" data-api>Salvar e recarregar</button>
      </section>
    </div>`;

  const loadCurve = async () => {
    const c = await api.get("/xp/curve", { levels: 20 });
    el.querySelector("#curve").innerHTML = `<table><thead><tr><th>Level</th><th class="num">XP acumulado</th><th class="num">Tarefas padrão*</th></tr></thead>
      <tbody>${c.map((r) => `<tr><td>Lv ${r.level}</td><td class="num">${r.xp}</td>
        <td class="num">${ctx.settings.task_xp_default ? Math.ceil(r.xp / ctx.settings.task_xp_default) : "—"}</td></tr>`).join("")}</tbody></table>
      <small class="dim">* nº de tarefas com XP padrão para alcançar o level.</small>`;
  };
  await loadCurve();

  el.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-save]")) {
        ctx.settings = await api.patch("/settings", readForm(el.querySelector("#cfg"), fields));
        toast("Ajustes salvos");
        await Promise.all([loadCurve(), ctx.refreshHud()]);
      }
      if (e.target.closest("[data-pwd]")) {
        const f = Object.fromEntries(new FormData(el.querySelector("#pwd")));
        if (!f.current || !f.new) throw new Error("Preencha a senha atual e a nova");
        if (f.new !== f.confirm) throw new Error("As senhas novas não conferem");
        const r = await api.post("/auth/password", { current: f.current, new: f.new });
        session.start(session.directorId, r.token);
        el.querySelector("#pwd").reset();
        toast("Senha trocada!", "xp");
      }
      if (e.target.closest("[data-api]")) {
        const v = el.querySelector("#apibase").value.trim();
        v ? localStorage.setItem("studio.apiBase", v) : localStorage.removeItem("studio.apiBase");
        location.reload();
      }
    } catch (err) { toastErr(err); }
  });
}
