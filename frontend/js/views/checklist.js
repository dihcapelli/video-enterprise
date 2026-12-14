// Checklist de risco antes de publicar: aparece ao concluir a última etapa (se ligado em Ajustes).
import { api } from "../api.js";
import { esc, modal, toast, toastErr } from "../ui.js";

/** Abre o checklist do item. Resolve true se foi confirmado (aí quem chamou tenta publicar de novo). */
export async function checklistModal(itemId) {
  const st = await api.get(`/items/${itemId}/checklist`);
  const ans = st.questions.map(() => "");
  let confirmed = false;
  let root = null;

  const html = () => {
    const missing = ans.filter((a) => !a).length;
    return `<p class="dim" style="margin-top:0">Antes de publicar, confira cada ponto. Isso protege o canal contra
        desmonetização e reclamação de direitos. Fica registrado no histórico do item quem confirmou.</p>
      ${st.hint ? `<p class="clip-warn">⚠ ${esc(st.hint)}</p>` : ""}
      <ol class="chk-list">${st.questions.map((q, i) => `<li class="chk ${ans[i] ? `done ${ans[i]}` : ""}">
        <div class="chk-q">${esc(q)}</div>
        <div class="chk-a" role="group" aria-label="Resposta da pergunta ${i + 1}">
          <button class="btn sm ${ans[i] === "ok" ? "primary" : ""}" data-a="ok" data-i="${i}" aria-pressed="${ans[i] === "ok"}">✓ Ok</button>
          <button class="btn sm ${ans[i] === "na" ? "gold" : "ghost"}" data-a="na" data-i="${i}" aria-pressed="${ans[i] === "na"}">Não se aplica</button>
        </div></li>`).join("")}</ol>
      <div class="row chk-go">
        <button class="btn primary" data-confirm ${missing ? "disabled" : ""}>${missing ? `Faltam ${missing}` : "Confirmar e publicar"}</button>
      </div>`;
  };
  const paint = () => { root.querySelector("[data-chk-body]").innerHTML = html(); };

  await modal({
    title: `Checklist antes de publicar: "${st.title}"`, wide: true, body: `<div data-chk-body>${html()}</div>`,
    actions: [{ label: "Cancelar", cls: "ghost", value: true }],
    onMount: (r) => {
      root = r;
      r.querySelector("[data-chk-body]").addEventListener("click", async (e) => {
        const t = e.target;
        try {
          const b = t.closest("[data-a]");
          if (b) { ans[Number(b.dataset.i)] = b.dataset.a; paint(); }
          else if (t.closest("[data-confirm]")) {
            await api.post(`/items/${itemId}/checklist`, { answers: st.questions.map((q, i) => ({ q, a: ans[i] })) });
            confirmed = true;
            toast("Checklist confirmado");
            r.querySelector("[data-close]").click();
          }
        } catch (err) { toastErr(err); }
      });
    },
  });
  return confirmed;
}

/** Roda uma ação que publica; se o servidor pedir o checklist, abre, confirma e tenta de novo. */
export async function withChecklist(itemId, action) {
  try {
    return await action();
  } catch (err) {
    if (err.code !== "checklist_required") throw err;
    if (!(await checklistModal(itemId))) return null;
    return action();
  }
}
