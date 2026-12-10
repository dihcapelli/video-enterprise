// Gráficos minimalistas em canvas com visual pixelado (sem dependências).
const C = { grid: "#2c3a66", axis: "#9aa6c8", text: "#9aa6c8" };
export const SERIES_COLORS = ["#56f0a6", "#5fa8ff", "#f2c94c", "#ff5e6c", "#b48cff", "#ffa94d"];

function setup(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const { width, height } = canvas.getBoundingClientRect();
  canvas.width = Math.max(1, Math.floor(width * dpr));
  canvas.height = Math.max(1, Math.floor(height * dpr));
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.imageSmoothingEnabled = false;
  ctx.font = '16px "VT323", monospace';
  return { ctx, w: width, h: height };
}

const compact = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
const plain = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
// Compacto ("12 mil") só quando os passos do eixo são grandes o bastante para não repetir rótulos.
const axisFmt = (v, step) => (Math.abs(step) >= 1000 ? compact.format(v) : plain.format(Math.round(v * 100) / 100));

function frame(ctx, w, h, min, max, labels) {
  const pad = { l: 52, r: 12, t: 12, b: 26 };
  const iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;
  ctx.fillStyle = C.text;
  ctx.strokeStyle = C.grid;
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = Math.round(pad.t + (ih * i) / 4) + 0.5;
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.setLineDash([]);
    const v = max - ((max - min) * i) / 4;
    ctx.textAlign = "right";
    ctx.fillText(axisFmt(v, (max - min) / 4), pad.l - 6, y + 5);
  }
  // pula rótulos que não cabem (datas DD/MM/AAAA são largas)
  const lw = Math.max(40, ...labels.map((l) => ctx.measureText(String(l)).width)) + 12;
  const step = Math.max(1, Math.ceil(labels.length / Math.max(1, Math.floor(iw / lw))));
  ctx.textAlign = "center";
  labels.forEach((l, i) => {
    if (i % step) return;
    const x = labels.length === 1 ? pad.l + iw / 2 : pad.l + (iw * i) / (labels.length - 1);
    ctx.fillText(l, x, h - 6);
  });
  return { pad, iw, ih };
}

/** series: [{name, color, values:[number|null]}], labels: [string] */
export function lineChart(canvas, labels, series) {
  const { ctx, w, h } = setup(canvas);
  ctx.clearRect(0, 0, w, h);
  const all = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined);
  if (!all.length) {
    ctx.fillStyle = C.text; ctx.textAlign = "center";
    ctx.fillText("Sem registros ainda — salve uma Foto do Dia X", w / 2, h / 2);
    return;
  }
  let min = Math.min(...all), max = Math.max(...all);
  if (min === max) { min -= 1; max += 1; }
  const span = max - min; min -= span * 0.08; max += span * 0.08;
  if (Math.min(...all) >= 0 && min < 0) min = 0;
  const { pad, iw, ih } = frame(ctx, w, h, min, max, labels);
  const X = (i) => (labels.length === 1 ? pad.l + iw / 2 : pad.l + (iw * i) / (labels.length - 1));
  const Y = (v) => pad.t + ih - ((v - min) / (max - min)) * ih;
  for (const s of series) {
    ctx.strokeStyle = s.color; ctx.lineWidth = 3;
    ctx.beginPath();
    let started = false;
    s.values.forEach((v, i) => {
      if (v === null || v === undefined) return;
      const x = Math.round(X(i)), y = Math.round(Y(v));
      started ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      started = true;
    });
    ctx.stroke();
    s.values.forEach((v, i) => {
      if (v === null || v === undefined) return;
      const x = Math.round(X(i)), y = Math.round(Y(v));
      ctx.fillStyle = "#000"; ctx.fillRect(x - 5, y - 5, 10, 10);
      ctx.fillStyle = s.color; ctx.fillRect(x - 3, y - 3, 6, 6);
    });
  }
}

export function barChart(canvas, labels, series) {
  const { ctx, w, h } = setup(canvas);
  ctx.clearRect(0, 0, w, h);
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const { pad, iw, ih } = frame(ctx, w, h, 0, max, []);
  const n = labels.length, group = iw / n, bw = Math.max(4, Math.floor((group * 0.7) / series.length));
  const lw = Math.max(1, ...labels.map((l) => ctx.measureText(String(l)).width)) + 10;
  const lstep = Math.max(1, Math.ceil(lw / group));
  ctx.textAlign = "center";
  labels.forEach((l, i) => {
    const gx = pad.l + group * i + (group - bw * series.length) / 2;
    series.forEach((s, j) => {
      const v = s.values[i] || 0;
      const bh = Math.round((v / max) * ih);
      const x = Math.round(gx + j * bw), y = pad.t + ih - bh;
      ctx.fillStyle = "#000"; ctx.fillRect(x, y, bw, bh);
      ctx.fillStyle = s.color; ctx.fillRect(x + 2, y + 2, bw - 4, Math.max(0, bh - 2));
    });
    ctx.fillStyle = C.text;
    if (i % lstep === 0) ctx.fillText(l, pad.l + group * i + group / 2, h - 6);
  });
}
