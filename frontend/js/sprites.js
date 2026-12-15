// Pixel art gerada por código (SVG): ícones do menu. Os personagens ficam em avatar.js.
// Nada de assets binários: leve, nítido em qualquer densidade de tela e fácil de recolorir.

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
  cal:  ["KKKKKKKKKK", "KRKRRRRKRK", "KRRRRRRRRK", "KKKKKKKKKK", "KWWWWWWWWK",
         "KWAWAWAWWK", "KWWWWWWWWK", "KWAWAWGGWK", "KWWWWWGGWK", "KKKKKKKKKK"],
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
  office:["..KKKKKK..", "..KAAAAK..", "..KBABAK..", "..KAAAAK..", "KKKBABAKKK",
          "KAKAAAAKAK", "KBKBABAKBK", "KAKAAAAKAK", "KAKAKKAKAK", "KKKKKKKKKK"],
  power: ["....RR....", ".R..RR..R.", "R...RR...R", "R...RR...R", "R........R",
          "R........R", ".R......R.", "..RRRRRR..", "..........", ".........."],
  enterprise:["..KKKKKK..", ".KBBBBBBK.", ".KBKBBKBK.", ".KBBBBBBK.", ".KBKBBKBK.",
              ".KBBBBBBK.", ".KBKKKKBK.", ".KBKYYKBK.", ".KBKYYKBK.", "KKKKKKKKKK"],
  mail:  ["..........", "KKKKKKKKKK", "KKWWWWWWKK", "KWKWWWWKWK", "KWWKWWKWWK",
          "KWWWKKWWWK", "KWWWWWWWWK", "KWWWWWWRRK", "KKKKKKKKKK", ".........."],
  lupa:  ["..KKKK....", ".KBBBBK...", "KBWBBBBK..", "KBWBBBBK..", "KBBBBBBK..",
          ".KBBBBK...", "..KKKKAK..", "......KAK.", ".......KAK", "........KK"],
  camera:["..........", "...KKK....", "KKKKKKKKKK", "KAAKKKKAAK", "KAAKBBKAAK",
          "KAKBWBBKAK", "KAAKBBKAAK", "KAAAKKAAAK", "KKKKKKKKKK", ".........."],
  // ações do card da Produção
  back:  ["..........", "....K.....", "...KYK....", "..KYYKKKKK", ".KYYYYYYYK",
          ".KYYYYYYYK", "..KYYKKKKK", "...KYK....", "....K.....", ".........."],
  move:  ["......K...", "KKKKKKYK..", "KYYYYYYYK.", "KKKKKKYK..", "......K...",
          "...K......", "..KBKKKKKK", ".KBBBBBBBK", "..KBKKKKKK", "...K......"],
  pencil:["........KK", ".......KRK", "......KYKK", ".....KYYK.", "....KYYK..",
          "...KYYK...", "..KYYK....", ".KWYK.....", ".KAK......", "KK........"],
  scissors:["W........W", ".W......W.", "..W....W..", "...W..W...", "....WW....",
            "...R..R...", "..R....R..", ".RRR..RRR.", "R..R..R..R", ".RR....RR."],
  chat:  [".KKKKKKKK.", "KWWWWWWWWK", "KWWWWWWWWK", "KWBWWBWWBK", "KWWWWWWWWK",
          ".KKKWKKKK.", "...KWK....", "...KK.....", "..........", ".........."],
  lock:  ["...KKKK...", "..KAAAAK..", "..KA..AK..", "..KA..AK..", ".KKKKKKKK.",
          ".KYYYYYYK.", ".KYYKKYYK.", ".KYYKKYYK.", ".KYYYYYYK.", ".KKKKKKKK."],
  pipeline:["BBB.......", "BWBYYY....", "BBB..Y....", "....GGG...", "....GWGYY.",
            "....GGG.Y.", "........Y.", ".......OOO", ".......OWO", ".......OOO"],
  box:   ["..........", ".KKKKKKKK.", "KOOOOOOOOK", "KKKKKKKKKK", "KOOOKKOOOK",
          "KOOOKKOOOK", "KOOOOOOOOK", "KOOOOOOOOK", "KKKKKKKKKK", ".........."],
};

export const icon = (name) => matrixSvg(ICONS[name] || ICONS.gear, ICON_PAL);
