// Pixel art gerada por código (SVG): personagens dos diretores e ícones do menu.
// Nada de assets binários: leve, nítido em qualquer densidade de tela e fácil de recolorir.

const BODY = [
  "...KKCWTTWCKK...",
  "..KCCCWTTWCCCK..",
  ".KCCCCWTTWCCCCK.",
  ".KCCCCCTTCCCCCK.",
  ".KSKCCCCCCCCKSK.",
  "..KKDDDDDDDDKK..",
  "...KDDDKKDDDK...",
  "...KKKK..KKKK...",
];

const HEADS = {
  classic: [
    ".....KKKKKK.....",
    "....KHHHHHHK....",
    "...KHHHHHHHHK...",
    "...KHSSSSSSHK...",
    "...KSSESSESSK...",
    "...KSSSSSSSSK...",
    "...KSSSMMSSSK...",
    "....KSSSSSSK....",
  ],
  cap: [
    "....KKKKKKKK....",
    "...KCCCCCCCCK...",
    "..KDDDDDDDDDDK..",
    "...KHSSSSSSHK...",
    "...KSSESSESSK...",
    "...KSSSSSSSSK...",
    "...KSSSMMSSSK...",
    "....KSSSSSSK....",
  ],
  long: [
    "......KKKK......",
    ".....KHHHHK.....",
    "...KKHHHHHHKK...",
    "..KHHSSSSSSHHK..",
    "..KHSSESSESSHK..",
    "..KHSSSSSSSSHK..",
    "..KHSSSMMSSSHK..",
    "..KHKSSSSSSKHK..",
  ],
  glasses: [
    ".....KKKKKK.....",
    "....KHHHHHHK....",
    "...KHHHHHHHHK...",
    "...KHSSSSSSHK...",
    "...KKKKSSKKKK...",
    "...KSKKSSKKSK...",
    "...KSSSMMSSSK...",
    "....KSSSSSSK....",
  ],
};
export const SPRITES = Object.keys(HEADS);

function shade(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  const ch = (s) => Math.max(0, Math.min(255, Math.round(((n >> s) & 255) * f)));
  return `#${[16, 8, 0].map((s) => ch(s).toString(16).padStart(2, "0")).join("")}`;
}

function matrixSvg(rows, palette) {
  const w = rows[0].length, h = rows.length;
  let rects = "";
  rows.forEach((row, y) => {
    // agrupa pixels iguais adjacentes numa linha (SVG mais enxuto)
    let x = 0;
    while (x < w) {
      const c = row[x];
      let len = 1;
      while (x + len < w && row[x + len] === c) len++;
      if (palette[c]) rects += `<rect x="${x}" y="${y}" width="${len}" height="1" fill="${palette[c]}"/>`;
      x += len;
    }
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" shape-rendering="crispEdges">${rects}</svg>`;
}

export function characterSvg(color = "#3b82f6", sprite = "classic") {
  const rows = [...(HEADS[sprite] || HEADS.classic), ...BODY];
  return matrixSvg(rows, {
    K: "#000000", S: "#f1c27d", H: "#4a2f1b", E: "#000000", M: "#9c3d3d",
    C: color, D: shade(color, 0.55), W: "#ffffff", T: "#f2c94c",
  });
}

const ICON_PAL = {
  K: "#000000", W: "#ffffff", Y: "#f2c94c", O: "#ffa94d", G: "#56f0a6",
  B: "#5fa8ff", R: "#ff5e6c", A: "#9aa6c8", P: "#b48cff",
};

const ICONS = {
  door: [".KKKKKKKK.", ".KOOOOOOK.", ".KOKKKKOK.", ".KOKOOKOK.", ".KOKKKKOK.",
         ".KOOOOYOK.", ".KOKKKKOK.", ".KOKOOKOK.", ".KOKKKKOK.", ".KKKKKKKK."],
  film: ["KKKKKKKKKK", "KYKYKYKYKK", "KKKKKKKKKK", "KBBBBBBBBK", "KBBWBBBBBK",
         "KBBWWBBBBK", "KBBWBBBBBK", "KKKKKKKKKK", "KYKYKYKYKK", "KKKKKKKKKK"],
  tv:   ["..K....K..", "...K..K...", "KKKKKKKKKK", "KBBBBBBKGK", "KBWBBBBKRK",
         "KBBBBBBKGK", "KBBBBBBKKK", "KKKKKKKKKK", ".K......K.", ".........."],
  flow: ["KKKK......", "KGGK......", "KGGKKKKK..", "KKKK...K..", ".......K..",
         "......KKKK", "......KYYK", "......KYYK", "......KKKK", ".........."],
  coin: ["...KKKK...", "..KYYYYK..", ".KYYWYYYK.", ".KYWYYYOK.", ".KYWYYYOK.",
         ".KYYYYYOK.", ".KYYYYOOK.", "..KYOOOK..", "...KKKK...", ".........."],
  mega: ["......KK..", ".....KRK..", "...KKRRK..", "KKKRRRRK.W", "KWKRRRRK..",
         "KWKRRRRK.W", "KKKRRRRK..", "...KKRRK..", "....KKRK..", "......KK.."],
  chart:["K.........", "K......KK.", "K......KGK", "K...KK.KGK", "K...KBKKGK",
         "KKK.KBKKGK", "KRK.KBKKGK", "KRK.KBKKGK", "KKKKKKKKKK", ".........."],
  gear: ["...KKKK...", ".K.KAAK.K.", "KAKKAAKKAK", ".KAAAAAAK.", "KKAAKKAAKK",
         "KAAK..KAAK", "KKAAKKAAKK", ".KAAAAAAK.", "KAKKAAKKAK", ".K.KKKK.K."],
  wrench:["......K.K.", "......KAK.", ".....KAAK.", "....KAAK..", "...KAAK...",
          "..KAAK....", ".KAAK.....", "KAAK......", "KAK.......", "KK........"],
  robot:["....YY....", "....KK....", ".KKKKKKKK.", ".KAAAAAAK.", ".KABAABAK.",
         ".KAAAAAAK.", ".KAKKKKAK.", ".KKKKKKKK.", "..KAAAAK..", "..KK..KK.."],
  camera:["..........", "...KKK....", "KKKKKKKKKK", "KAAKKKKAAK", "KAAKBBKAAK",
          "KAKBWBBKAK", "KAAKBBKAAK", "KAAAKKAAAK", "KKKKKKKKKK", ".........."],
};

export const icon = (name) => matrixSvg(ICONS[name] || ICONS.gear, ICON_PAL);
