// Seleção de diretor (até 3 salas). No modo online isto vira login por diretor.
import { api, session } from "../api.js";
import { characterSvg, SPRITES } from "../sprites.js";
import { confirmBox, esc, formModal, levelBar, toast } from "../ui.js";

const SPRITE_LABEL = { classic: "Clássico", cap: "Boné", long: "Cabelo longo", glasses: "Óculos" };
const COLORS = ["#3b82f6", "#e5484d", "#30a46c", "#f5a623", "#8e4ec6", "#12a594"];

export function directorForm(d = {}, slot) {
  return [
    { name: "name", label: "Nome", value: d.name, required: true },
    { name: "title", label: "Cargo / área", value: d.title || "Diretor" },
    { name: "color", label: "Cor do personagem", type: "color", value: d.color || COLORS[(slot || 1) - 1] },
    { name: "sprite", label: "Visual", type: "select", value: d.sprite || "classic",
      options: SPRITES.map((s) => [s, SPRITE_LABEL[s] || s]) },
  ];
}

export function attachPreview(root) {
  const form = root.querySelector("form");
  const prev = document.createElement("div");
  prev.className = "sprite";
  prev.style.cssText = "width:96px;height:96px;margin:0 auto 10px";
  form.parentElement.prepend(prev);
  const upd = () => (prev.innerHTML = characterSvg(form.color.value, form.sprite.value));
  form.addEventListener("input", upd);
  upd();
}

export async function render(el, _params, ctx) {
  await ctx.loadRefs();
  const bySlot = Object.fromEntries(ctx.directors.map((d) => [d.slot, d]));
  el.innerHTML = `
    <section class="select-screen">
      <h1>SELECIONE SUA SALA</h1>
      <p class="dim">Até 3 diretores. Cada um tem sua Sala do Diretor, seu personagem e seu nível de produtividade.</p>
      <div class="slots">
        ${[1, 2, 3].map((n) => {
          const d = bySlot[n];
          if (!d) return `<div class="panel slot empty-slot" data-new="${n}" tabindex="0" role="button">
              <span class="slot-n">SALA ${n}</span>
              <div class="sprite" style="opacity:.25">${characterSvg("#55607f")}</div>
              <span class="pixel">+ NOVO DIRETOR</span>
            </div>`;
          return `<div class="panel slot ${d.id === session.directorId ? "hi" : ""}" data-pick="${d.id}" tabindex="0" role="button">
              <span class="slot-n">SALA ${n}</span>
              <div class="sprite">${characterSvg(d.color, d.sprite)}</div>
              <div class="pixel">${esc(d.name)}</div>
              <small>${esc(d.title)}</small>
              <div class="pixel" style="color:var(--gold)">Lv ${d.level.level}</div>
              <div style="width:100%">${levelBar(d.level)}</div>
              <div class="row">
                <button class="btn sm" data-edit="${d.id}">Editar</button>
                <button class="btn sm danger" data-del="${d.id}">Excluir</button>
              </div>
            </div>`;
        }).join("")}
      </div>
    </section>`;

  const create = (slot) => formModal({
    title: `Novo diretor — Sala ${slot}`,
    fields: directorForm({}, slot),
    submitLabel: "Criar",
    onSubmit: async (data) => {
      const d = await api.post("/directors", { ...data, slot });
      session.directorId = d.id;
      await ctx.loadRefs();
      toast(`Bem-vindo, ${esc(d.name)}!`, "xp");
      ctx.go("#/room");
    },
  });

  el.addEventListener("click", async (e) => {
    const t = e.target;
    if (t.closest("[data-edit]")) {
      e.stopPropagation();
      const d = ctx.directors.find((x) => x.id === Number(t.closest("[data-edit]").dataset.edit));
      const ok = formModal({
        title: `Editar ${d.name}`, fields: directorForm(d),
        onSubmit: async (data) => { await api.patch(`/directors/${d.id}`, data); },
      });
      document.querySelector(".modal-back:last-child") && attachPreview(document.querySelector(".modal-back:last-child"));
      if (await ok) ctx.rerender();
      return;
    }
    if (t.closest("[data-del]")) {
      e.stopPropagation();
      const id = Number(t.closest("[data-del]").dataset.del);
      if (await confirmBox("Excluir este diretor? O histórico de XP dele será apagado.", "Excluir")) {
        await api.del(`/directors/${id}`);
        if (session.directorId === id) session.directorId = null;
        ctx.rerender();
      }
      return;
    }
    const pick = t.closest("[data-pick]");
    if (pick) { session.directorId = Number(pick.dataset.pick); ctx.go("#/room"); return; }
    const nw = t.closest("[data-new]");
    if (nw) {
      const p = create(Number(nw.dataset.new));
      attachPreview(document.querySelector(".modal-back:last-child"));
      await p;
    }
  });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.matches(".slot")) e.target.click();
  });
}
