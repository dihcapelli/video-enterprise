// Personagem pixel art customizável (16x24), montado em camadas: corpo, roupa, rosto, cabelo, acessório.
// Tudo gerado por código (SVG): nenhuma imagem binária, recolorível e nítido em qualquer tela.

export const OPTIONS = {
  body: [["m", "Masculino"], ["f", "Feminino"]],
  hair: [["none", "Careca"], ["buzz", "Raspado"], ["short", "Curto"], ["side", "Lateral"], ["spiky", "Espetado"],
    ["mohawk", "Moicano"], ["curly", "Cacheado"], ["afro", "Black power"], ["bob", "Chanel"], ["long", "Longo"],
    ["ponytail", "Rabo de cavalo"], ["bun", "Coque"], ["braids", "Tranças"]],
  eyes: [["normal", "Normal"], ["big", "Grandes"], ["round", "Redondos"], ["lashes", "Cílios"], ["calm", "Fechados"], ["wink", "Piscando"]],
  mouth: [["neutral", "Neutra"], ["smile", "Sorriso"], ["open", "Aberta"], ["serious", "Séria"]],
  facial: [["none", "Nenhuma"], ["stubble", "Por fazer"], ["mustache", "Bigode"], ["goatee", "Cavanhaque"], ["beard", "Barba"]],
  top: [["tshirt", "Camiseta"], ["longsleeve", "Manga longa"], ["polo", "Polo"], ["shirt_tie", "Social + gravata"],
    ["suit", "Terno"], ["hoodie", "Moletom"], ["sweater", "Suéter"], ["jacket", "Jaqueta"], ["blouse", "Blusa"],
    ["tank", "Regata"], ["dress", "Vestido"]],
  bottom: [["pants", "Calça"], ["jeans", "Jeans"], ["shorts", "Bermuda"], ["skirt", "Saia"], ["long_skirt", "Saia longa"]],
  shoes: [["sneakers", "Tênis"], ["social", "Social"], ["boots", "Botas"], ["sandals", "Sandália"]],
  accessory: [["none", "Nenhum"], ["glasses", "Óculos"], ["sunglasses", "Óculos escuros"], ["headset", "Headset"],
    ["cap", "Boné"], ["beanie", "Gorro"], ["earrings", "Brincos"], ["bow", "Laço"]],
};

export const COLORS = {
  skin: ["#ffdfc4", "#f1c27d", "#e0ac69", "#c68642", "#8d5524", "#5c3a21"],
  hair: ["#1f1b1a", "#4a2f1b", "#7b4a26", "#a0522d", "#e6c15a", "#f1e6c8", "#c0392b", "#9aa0a6", "#f5f5f5",
    "#4a7bd8", "#e86fb0", "#8e4ec6", "#30a46c"],
  eyes: ["#5a3a1a", "#1d1d1d", "#3b82f6", "#2f9e44", "#8a6d2f", "#7a8794", "#8e4ec6"],
  clothes: ["#f4f4f4", "#22252c", "#3b82f6", "#1e3a8a", "#e5484d", "#f5a623", "#30a46c", "#12a594", "#8e4ec6",
    "#e86fb0", "#7b4a26", "#9aa0a6", "#b08d57", "#5c6b7a"],
};

const LABEL = { body: "Corpo", skin: "Pele", hair: "Cabelo", hair_color: "Cor do cabelo", eyes: "Olhos", eye_color: "Cor dos olhos",
  mouth: "Boca", facial: "Barba", top: "Roupa superior", top_color: "Cor", bottom: "Roupa inferior", bottom_color: "Cor",
  shoes: "Calçado", shoes_color: "Cor", accessory: "Acessório", accessory_color: "Cor" };

/** Aparência padrão (também converte o visual antigo: classic/cap/long/glasses + cor). */
export function defaultAppearance(color = "#3b82f6", sprite = "classic", body = "m") {
  const f = body === "f" || sprite === "long";
  return {
    body: f ? "f" : "m", skin: "#f1c27d", hair: sprite === "long" ? "long" : f ? "bob" : "short", hair_color: "#4a2f1b",
    eyes: f ? "lashes" : "normal", eye_color: "#5a3a1a", mouth: "smile", facial: "none",
    top: "tshirt", top_color: color, bottom: f ? "skirt" : "pants", bottom_color: "#22252c",
    shoes: "sneakers", shoes_color: "#22252c",
    accessory: sprite === "cap" ? "cap" : sprite === "glasses" ? "glasses" : "none", accessory_color: color,
  };
}

export function normalize(a, color, sprite) {
  return { ...defaultAppearance(color, sprite, a?.body), ...(a || {}) };
}

// ------------------------------------------------------------------ cores
function shade(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  const ch = (s) => Math.max(0, Math.min(255, Math.round(((n >> s) & 255) * f)));
  return `#${[16, 8, 0].map((s) => ch(s).toString(16).padStart(2, "0")).join("")}`;
}
function light(hex) {
  const n = parseInt(hex.slice(1), 16);
  return (((n >> 16) & 255) * 0.299 + ((n >> 8) & 255) * 0.587 + (n & 255) * 0.114) > 150;
}

// ------------------------------------------------------------------ moldes (16 colunas; "." = transparente)
const HEAD = [
  "................",
  "................",
  ".....KKKKKK.....",
  "....KSSSSSSK....",
  "...KSSSSSSSSK...",
  "...KSSSSSSSSK...",
  "...KSSSSSSSSK...",
  "...KSSSSSSSSK...",
  "...KSSSSSSSSK...",
  "....KSSSSSSK....",
  ".....KKSSKK.....",
  "......KSSK......",
];

const BODY = {
  m: [
    "..KKCCCvvCCCKK..",
    ".KaaCCCCCCCCaaK.",
    ".KaaKCCCCCCKaaK.",
    ".KbbKCCCCCCKbbK.",
    ".KbbKCCCCCCKbbK.",
    ".KnnKccccccKnnK.",
    "..KKKDDDDDDKKK..",
    "....KDDDDDDK....",
    "....KllKKllK....",
    "....KllKKllK....",
    "...KFFFKKFFFK...",
    "...KKKKKKKKKK...",
  ],
  f: [
    "...KKCCvvCCKK...",
    "..KaCCCCCCCCaK..",
    "..KaKCCCCCCKaK..",
    "..KbKCCCCCCKbK..",
    "..KbKKCCCCKKbK..",
    "..KnKccccccKnK..",
    "...KKDDDDDDKK...",
    "....KDDDDDDK....",
    "....KllKKllK....",
    "....KllKKllK....",
    "....KFFKKFFK....",
    "....KKKKKKKK....",
  ],
};

// a = manga (ombro), b = antebraço, v = decote; overlay começa na linha 12
const TOPS = {
  tshirt: { a: "C", b: "S", v: "S" },
  longsleeve: { a: "C", b: "C", v: "S" },
  polo: { a: "C", b: "S", v: "S", o: ["......X..X......", "........X......."] },
  shirt_tie: { a: "C", b: "C", v: "T", o: ["......XTTX......", ".......TT.......", ".......TT.......", ".......TT.......", "........T......."] },
  suit: { a: "C", b: "C", v: "W", o: ["......WTTW......", "......cTTc......", ".......TT.......", "......c..c......"] },
  hoodie: { a: "C", b: "C", v: "c", o: [".....cc..cc.....", "......W..W......", "................", "................", ".....cccccc....."] },
  sweater: { a: "C", b: "C", v: "c", o: ["................", "................", "................", "....XXXXXXXX...."] },
  jacket: { a: "C", b: "C", v: "X", o: ["................", ".......XX.......", ".......XX.......", ".......XX.......", ".......XX.......", ".......XX......."] },
  blouse: { a: "C", b: "S", v: "S", o: ["......X..X......", "................", "................", "................", "......cccc......"] },
  tank: { a: "S", b: "S", v: "S" },
  dress: { a: "C", b: "S", v: "S", dress: true },
};

// substitui as linhas 18..21 (quadril às canelas)
const BOTTOMS = {
  pants: { l: "D" },
  jeans: { l: "D", o: ["....KddddddK....", ".....d....d....."] },
  shorts: { l: "S" },
  skirt: { l: "S", rows: [null, "...KDDDDDDDDK...", "...KddddddddK...", "....KSK..KSK...."] },
  long_skirt: { l: "S", rows: [null, "...KDDDDDDDDK...", "..KDDDDDDDDDDK..", "..KddddddddddK.."] },
};
const DRESS_ROWS = ["...KCCCCCCCCK...", "...KCCCCCCCCK...", "..KccccccccccK..", "....KSK..KSK...."];

const SHOES = {
  sneakers: { o: { 22: "....W......W...." } },
  social: {},
  boots: { o: { 21: "....KFFKKFFK...." } },
  sandals: { o: { 22: "....KSFKKFSK...." } },
};

const HAIR = {
  none: { front: [] },
  buzz: { front: ["", "", ".....KKKKKK.....", "....KhhhhhhK....", "...Kh......hK..."] },
  short: { front: ["", ".....KKKKKK.....", "....KHHHHHHK....", "...KHHHHHHHHK...", "...KHH....HHK...", "...KH......HK..."] },
  side: { front: ["", ".....KKKKKK.....", "....KHHHHHHKK...", "...KHHHHHHHHHK..", "...KHHHHH..HHK..", "...KH.......HK.."] },
  spiky: { front: ["....K.K..K.K....", "...KHKHKKHKHK...", "...KHHHHHHHHK...", "...KHHHHHHHHK...", "...KHH....HHK..."] },
  mohawk: { front: [".......KK.......", "......KHHK......", ".....KKHHKK.....", "......hHHh......", "......hHHh......"] },
  curly: { front: ["....KKKKKKKK....", "...KHhHhHhHhK...", "..KhHhHhHhHhHK..", "..KHhHhHhHhHhK..", "..KhHh....hHhK..", "..KHh......hHK..", "..Kh........hK.."] },
  afro: { back: ["...KKKKKKKKKK...", "..KHHhHHhHHhHK..", ".KHhHHhHHhHHhHK.", ".KHHhHHhHHhHHHK.", ".KHhHK....KHhHK.", ".KHHK......KHHK.", ".KHhK......KhHK.", "..KKK......KKK.."],
    front: ["", "", "", "....KhHHhHHhK...", "...KH......HK..."] },
  bob: { front: ["", ".....KKKKKK.....", "....KHHHHHHK....", "...KHHHHHHHHK...", "..KHHHHHHHHHHK..", "..KHH......HHK..", "..KHH......HHK..", "..KHH......HHK..", "..KHHH....HHHK..", "...KKK....KKK..."] },
  long: { front: ["", ".....KKKKKK.....", "....KHHHHHHK....", "...KHHHHHHHHK...", "..KHHH....HHHK..", "..KHH......HHK..", "..KH........HK..",
    "..KH........HK..", "..KH........HK..", "..KHH......HHK..", "..KHHK....KHHK..", "..KHHK....KHHK..", "..KhHK....KHhK..", "..KhK......KhK..", "...K........K..."] },
  ponytail: { back: ["", "", "............KK..", "............KHK.", "............KHHK", ".............KHK", ".............KhK", ".............KK."],
    front: ["", ".....KKKKKK.....", "....KHHHHHHK....", "...KHHHHHHHHK...", "...KHHHH...HK...", "...KH......HK..."] },
  bun: { front: ["......KKKK......", ".....KHHHHK.....", "....KKHHHHKK....", "...KHHHHHHHHK...", "...KHH....HHK...", "...KH......HK..."] },
  braids: { front: ["", ".....KKKKKK.....", "....KHHHhHHK....", "...KHHHHhHHHK...", "...KHH....HHK...", "...KH......HK...", "..KH........HK..",
    "..KH........HK..", "..KH........HK..", "..KH........HK..", "..KHK......KHK..", "..KhK......KhK..", "..KHK......KHK..", "..KhK......KhK..", "..KHK......KHK..", "...K........K..."] },
};

const FACIAL = {
  none: [],
  stubble: [[7, "....s......s...."], [8, "....s.s..s.s...."], [9, "......ssss......"]],
  mustache: [[7, "......HHHH......"], [8, "......H..H......"]],
  goatee: [[10, "......KHHK......"]],
  beard: [[7, "...KH......HK..."], [8, "...KHH....HHK..."], [9, "....KHH..HHK...."], [10, ".....KHHHHK....."]],
};

const ACCESSORIES = {
  none: [],
  glasses: [[6, "....K..KK..K...."], [5, "....KKKKKKKK...."]],
  sunglasses: [[5, "....KKKKKKKK...."], [6, "....KGGKKGGK...."]],
  headset: [[1, ".....KKKKKK....."], [2, "....K......K...."], [5, "..KA........AK.."], [6, "..KA........AK.."], [7, "...KA..........."], [8, "....AA.........."]],
  cap: [[0, "................"], [1, ".....KKKKKK....."], [2, "....KPPPPPPK...."], [3, "...KPPPPPPPPK..."], [4, "...KKKKKKKKKKKK."]],
  beanie: [[0, "......KKKK......"], [1, ".....KPPPPK....."], [2, "....KPPPPPPK...."], [3, "...KPPPPPPPPK..."], [4, "...KppppppppK..."]],
  earrings: [[8, "...Y........Y..."]],
  bow: [[1, "..........KPK..."], [2, ".........KPPPK.."], [3, "..........KPK..."]],
};

const EYES = {
  normal: { 6: ["W", "I"] },
  big: { 5: ["K", "K"], 6: ["W", "I"], brows: 4 },
  round: { 6: ["I", "I"] },
  lashes: { 6: ["W", "I"], lash: true },
  calm: { 6: ["K", "K"] },
  wink: { 6: ["W", "I"], wink: true },
};

const MOUTHS = {
  neutral: [[8, 7, "M"], [8, 8, "M"]],
  smile: [[8, 6, "M"], [9, 7, "M"], [9, 8, "M"], [8, 9, "M"]],
  open: [[8, 7, "K"], [8, 8, "K"], [9, 7, "M"], [9, 8, "M"]],
  serious: [[8, 6, "K"], [8, 7, "K"], [8, 8, "K"], [8, 9, "K"]],
};

// ------------------------------------------------------------------ montagem
function grid() { return Array.from({ length: 24 }, () => Array(16).fill(".")); }
function paste(g, rows, start = 0) {
  rows.forEach((row, i) => {
    if (!row) return;
    [...row].forEach((ch, x) => { if (ch !== "." && g[start + i]) g[start + i][x] = ch; });
  });
}
function set(g, y, x, ch) { if (g[y] && x >= 0 && x < 16) g[y][x] = ch; }

export function avatarSvg(appearance, { color = "#3b82f6", sprite = "classic", title = "" } = {}) {
  const a = normalize(appearance, color, sprite);
  const g = grid();
  const hair = HAIR[a.hair] || HAIR.short;
  const top = TOPS[a.top] || TOPS.tshirt;
  const bottom = BOTTOMS[a.bottom] || BOTTOMS.pants;
  const body = BODY[a.body] || BODY.m;

  if (hair.back) paste(g, hair.back);
  paste(g, HEAD);
  // corpo com mapeamento de mangas, decote, pernas
  body.forEach((row, i) => {
    const y = 12 + i;
    [...row].forEach((ch, x) => {
      let c = ch;
      if (ch === "a") c = top.a;
      else if (ch === "b") c = top.b;
      else if (ch === "n") c = "S";
      else if (ch === "v") c = top.v;
      else if (ch === "l") c = bottom.l;
      if (c !== ".") g[y][x] = c;
    });
  });
  if (top.dress) DRESS_ROWS.forEach((row, i) => paste(g, [row], 18 + i));
  else {
    if (bottom.rows) bottom.rows.forEach((row, i) => row && paste(g, [row], 18 + i));
    if (bottom.o) paste(g, bottom.o, 18);
  }
  if (top.o) paste(g, top.o, 12);
  const shoes = SHOES[a.shoes] || SHOES.sneakers;
  Object.entries(shoes.o || {}).forEach(([y, row]) => paste(g, [row], Number(y)));

  // rosto
  const eyes = EYES[a.eyes] || EYES.normal;
  const browY = eyes.brows || 5;
  [[5, 6], [9, 10]].forEach(([x1, x2]) => { set(g, browY, x1, "B"); set(g, browY, x2, "B"); });
  for (const y of [5, 6]) {
    if (!eyes[y]) continue;
    const [p1, p2] = eyes[y];
    set(g, y, 5, p1); set(g, y, 6, p2);
    if (eyes.wink && y === 6) { set(g, y, 9, "K"); set(g, y, 10, "K"); } else { set(g, y, 9, p2); set(g, y, 10, p1); }
  }
  if (eyes.lash) { set(g, 5, 4, "K"); set(g, 5, 11, "K"); }
  (MOUTHS[a.mouth] || MOUTHS.neutral).forEach(([y, x, ch]) => set(g, y, x, ch));
  (FACIAL[a.facial] || []).forEach(([y, row]) => paste(g, [row], y));
  paste(g, hair.front || []);
  (ACCESSORIES[a.accessory] || []).forEach(([y, row]) => paste(g, [row], y));

  const top_c = a.top_color, acc = a.accessory_color;
  const pal = {
    K: "#0b0b10", S: a.skin, s: shade(a.skin, 0.82), H: a.hair_color, h: shade(a.hair_color, 0.7), B: shade(a.hair_color, 0.6),
    W: "#ffffff", I: a.eye_color, M: a.body === "f" ? "#c2185b" : "#9c3d3d",
    C: top_c, c: shade(top_c, 0.72), X: a.top === "sweater" ? shade(top_c, light(top_c) ? 0.85 : 1.5) : "#f4f4f4",
    T: light(top_c) ? "#c0392b" : "#f2c94c",
    D: a.bottom_color, d: shade(a.bottom_color, 0.7), F: a.shoes_color, P: acc, p: shade(acc, 0.7),
    A: "#9aa6c8", Y: "#f2c94c", G: "#1b2a41",
  };
  let rects = "";
  g.forEach((row, y) => {
    let x = 0;
    while (x < 16) {
      const c = row[x];
      let len = 1;
      while (x + len < 16 && row[x + len] === c) len++;
      if (c !== "." && pal[c]) rects += `<rect x="${x}" y="${y}" width="${len}" height="1" fill="${pal[c]}"/>`;
      x += len;
    }
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 24" shape-rendering="crispEdges"${title ? ` role="img" aria-label="${title}"` : ' aria-hidden="true"'}>${rects}</svg>`;
}

/** Atalho para um diretor (usa a aparência salva ou converte o visual antigo). */
export const directorSvg = (d) => avatarSvg(d?.appearance && Object.keys(d.appearance).length ? d.appearance : null,
  { color: d?.color, sprite: d?.sprite });

/** Aparência determinística a partir de um número (figurantes do escritório). */
export function npcAppearance(seed) {
  let s = seed * 9301 + 49297;
  const rnd = (n) => { s = (s * 9301 + 49297) % 233280; return Math.floor((s / 233280) * n); };
  const pick = (arr) => arr[rnd(arr.length)];
  const body = rnd(2) ? "f" : "m";
  const hairs = body === "f" ? ["bob", "long", "ponytail", "bun", "braids", "curly", "afro"] : ["short", "side", "buzz", "spiky", "curly", "afro", "none"];
  return {
    body, skin: pick(COLORS.skin), hair: pick(hairs), hair_color: pick(COLORS.hair.slice(0, 9)),
    eyes: body === "f" ? "lashes" : pick(["normal", "round"]), eye_color: pick(COLORS.eyes), mouth: pick(["smile", "neutral"]),
    facial: body === "m" && rnd(3) === 0 ? pick(["beard", "mustache", "stubble"]) : "none",
    top: pick(["tshirt", "hoodie", "polo", "sweater", "longsleeve"]), top_color: pick(COLORS.clothes),
    bottom: "jeans", bottom_color: "#1e3a8a", shoes: "sneakers", shoes_color: "#22252c",
    accessory: rnd(4) === 0 ? pick(["glasses", "headset"]) : "none", accessory_color: "#22252c",
  };
}

export function randomAppearance() {
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const body = pick(["m", "f"]);
  return {
    body, skin: pick(COLORS.skin), hair: pick(OPTIONS.hair)[0], hair_color: pick(COLORS.hair),
    eyes: pick(OPTIONS.eyes)[0], eye_color: pick(COLORS.eyes), mouth: pick(OPTIONS.mouth)[0],
    facial: body === "m" ? pick(OPTIONS.facial)[0] : "none",
    top: pick(OPTIONS.top)[0], top_color: pick(COLORS.clothes), bottom: pick(OPTIONS.bottom)[0], bottom_color: pick(COLORS.clothes),
    shoes: pick(OPTIONS.shoes)[0], shoes_color: pick(COLORS.clothes), accessory: pick(OPTIONS.accessory)[0], accessory_color: pick(COLORS.clothes),
  };
}

// ------------------------------------------------------------------ editor
const SECTIONS = [
  ["Corpo", [["body", "opts"], ["skin", "skin"]]],
  ["Cabelo", [["hair", "opts"], ["hair_color", "hair"]]],
  ["Rosto", [["eyes", "opts"], ["eye_color", "eyes"], ["mouth", "opts"], ["facial", "opts"]]],
  ["Roupa", [["top", "opts"], ["top_color", "clothes"], ["bottom", "opts"], ["bottom_color", "clothes"], ["shoes", "opts"], ["shoes_color", "clothes"]]],
  ["Acessório", [["accessory", "opts"], ["accessory_color", "clothes"]]],
];

/**
 * Monta o editor de personagem dentro de `root`. Retorna { get() } com a aparência atual.
 * Cada opção mostra uma miniatura do próprio personagem com aquela escolha.
 */
export function avatarEditor(root, initial, { onChange } = {}) {
  let state = normalize(initial);
  let tab = 0;
  const thumb = (key, val) => avatarSvg({ ...state, [key]: val });
  const draw = () => {
    root.innerHTML = `
      <div class="av-editor">
        <div class="av-preview">
          <div class="av-stage">${avatarSvg(state, { title: "Pré-visualização do personagem" })}</div>
          <button type="button" class="btn sm ghost" data-av-random>🎲 Aleatório</button>
        </div>
        <div class="av-controls">
          <div class="av-tabs" role="tablist">${SECTIONS.map(([name], i) =>
            `<button type="button" role="tab" aria-selected="${i === tab}" class="btn sm ${i === tab ? "active" : ""}" data-av-tab="${i}">${name}</button>`).join("")}</div>
          ${SECTIONS[tab][1].map(([key, kind]) => `
            <div class="av-group"><label>${LABEL[key]}</label>
              ${kind === "opts"
                ? `<div class="av-opts">${OPTIONS[key].map(([v, l]) => `<button type="button" class="av-opt ${state[key] === v ? "on" : ""}" data-av-key="${key}" data-av-val="${v}" title="${l}">
                    <span class="av-thumb">${thumb(key, v)}</span><span>${l}</span></button>`).join("")}</div>`
                : `<div class="av-swatches">${COLORS[kind].map((c) => `<button type="button" class="av-sw ${state[key] === c ? "on" : ""}" style="background:${c}" data-av-key="${key}" data-av-val="${c}" aria-label="${c}"></button>`).join("")}
                    <label class="av-custom" title="Outra cor"><input type="color" value="${state[key]}" data-av-color="${key}"><span>+</span></label></div>`}
            </div>`).join("")}
        </div>
      </div>`;
  };
  const change = (key, val) => { state = { ...state, [key]: val }; draw(); onChange?.(state); };
  root.addEventListener("click", (e) => {
    const t = e.target.closest("[data-av-tab],[data-av-key],[data-av-random]");
    if (!t) return;
    if (t.dataset.avTab) { tab = Number(t.dataset.avTab); draw(); }
    else if (t.dataset.avRandom !== undefined) { state = randomAppearance(); draw(); onChange?.(state); }
    else change(t.dataset.avKey, t.dataset.avVal);
  });
  root.addEventListener("change", (e) => { if (e.target.dataset.avColor) change(e.target.dataset.avColor, e.target.value); });
  draw();
  return { get: () => ({ ...state }) };
}
