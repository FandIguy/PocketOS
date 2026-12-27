// Theme, accent, text size and the wallpaper.
import { toast, base } from './ui.js';
import { rawUrl } from './api.js';
import { settings, announce } from './store.js';

// accent and the ink that sits on it: [dark, dark ink, light, light ink]
const ACCENTS = { cyan: ['#5ccbf0', '#0b2b3a', '#0a688f', '#ffffff'], blue: ['#7aa7ff', '#14264d', '#2a5bc0', '#ffffff'], mint: ['#69d8b4', '#0f3129', '#0c6b53', '#ffffff'], amber: ['#e6bd6a', '#382a10', '#805207', '#ffffff'], violet: ['#b09cff', '#271f4a', '#6345bd', '#ffffff'] };
export const accents = Object.keys(ACCENTS);
export const accentColour = a => ACCENTS[a][resolved() === 'light' ? 2 : 0];
export const WALLS = [['contour', 'Contour map'], ['ridges', 'Ridge lines'], ['stars', 'Star chart'], ['grid', 'Dot grid'], ['plain', 'Plain'], ['image', 'Your image']];
export const THEMES = [['dark', 'Dark'], ['light', 'Light'], ['auto', 'Match iPhone']];
export const TEXT_SIZES = [90, 100, 110, 120, 130];

const wantsLight = matchMedia('(prefers-color-scheme: light)');
export const resolved = () => settings.theme === 'light' || (settings.theme === 'auto' && wantsLight.matches) ? 'light' : 'dark';
wantsLight.addEventListener('change', () => { if (settings.theme === 'auto') { theme(); announce({ theme: 'auto' }); } });

export function theme() {
  const root = document.documentElement, mode = resolved(), i = mode === 'light' ? 2 : 0, a = ACCENTS[settings.accent] || ACCENTS.cyan;
  root.dataset.theme = mode; root.style.colorScheme = mode;
  root.style.setProperty('--accent', a[i]); root.style.setProperty('--accent-ink', a[i + 1]);
  root.style.setProperty('--ts', (+settings.textSize || 100) / 100);
  document.querySelector('meta[name=theme-color]').content = getComputedStyle(root).getPropertyValue('--bar').trim();
  wallpaper();
}

// Small fixed generator, so a wallpaper looks the same every time.
const random = seed => () => { seed = seed + 0x6d2b79f5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

// A height field traced with marching squares. One line is lit in the accent colour.
function contour(g, W, H, c) {
  const S = 11, nx = Math.ceil(W / S) + 1, ny = Math.ceil(H / S) + 1, F = new Float32Array(nx * ny);
  const k = 1 / Math.max(420, Math.min(W, H) * 1.05);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const x = i * S * k, y = j * S * k; F[j * nx + i] = Math.sin(x * 3.1 + 1.3 * Math.sin(y * 2.3 + .4)) + Math.cos(y * 3.7 - 1.1 * Math.sin(x * 1.9 + 2.1)) + .45 * Math.sin((x + y) * 6.1 + 1.7) + .22 * Math.cos(x * 11 - y * 8.3); }
  for (let n = 0; n < 15; n++) {
    const v = -2.1 + n * .3, lit = n === 11; g.beginPath();
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const a = F[j * nx + i], b = F[j * nx + i + 1], d = F[(j + 1) * nx + i], e = F[(j + 1) * nx + i + 1];
      const A = a > v, B = b > v, D = d > v, E = e > v; if (A === B && B === D && D === E) continue;
      const p = [];
      if (A !== B) p.push([i + (v - a) / (b - a), j]); if (B !== E) p.push([i + 1, j + (v - b) / (e - b)]);
      if (D !== E) p.push([i + (v - d) / (e - d), j + 1]); if (A !== D) p.push([i, j + (v - a) / (d - a)]);
      for (let q = 0; q + 1 < p.length; q += 2) { g.moveTo(p[q][0] * S, p[q][1] * S); g.lineTo(p[q + 1][0] * S, p[q + 1][1] * S); }
    }
    g.strokeStyle = lit ? c.accent : c.line; g.globalAlpha = lit ? .8 : .3 + (n % 5 === 0 ? .25 : 0); g.lineWidth = (lit ? 1.3 : 1) * c.w; g.stroke();
  }
}
// Layered hills seen at night (or in morning haze). The skyline of one layer carries the accent.
function ridges(g, W, H, c) {
  const rnd = random(11), L = 7;
  for (let n = 0; n < L; n++) {
    const t = n / (L - 1), y0 = H * (.34 + .6 * t), amp = H * (.05 + .06 * t), f = (3.4 - 1.5 * t) / Math.max(600, W), a = rnd() * 9, b = rnd() * 9, d = rnd() * 9;
    const y = x => y0 - amp * (Math.sin(x * f * 2.1 + a) + .5 * Math.sin(x * f * 5.3 + b) + .22 * Math.sin(x * f * 12.7 + d) + .08 * Math.sin(x * f * 31 + a));
    g.beginPath(); g.moveTo(0, y(0)); for (let x = 5; x <= W + 5; x += 5) g.lineTo(x, y(x));
    const lit = n === 2; g.strokeStyle = lit ? c.accent : c.line; g.globalAlpha = lit ? .8 : .35 + .3 * t; g.lineWidth = (lit ? 1.3 : 1) * c.w; g.stroke();
    g.lineTo(W + 5, H + 5); g.lineTo(0, H + 5); g.closePath(); g.globalAlpha = 1; g.fillStyle = c.bottom; g.globalAlpha = .55; g.fill();
  }
}
// A chart of an invented sky: declination rings, hour lines, and a few joined-up figures.
function stars(g, W, H, c) {
  const rnd = random(5), cx = W * .72, cy = H * .3, R = Math.hypot(W, H);
  g.strokeStyle = c.line; g.lineWidth = c.w; g.globalAlpha = .38;
  for (let r = 90; r < R; r += 115) { g.beginPath(); g.arc(cx, cy, r, 0, 7); g.stroke(); }
  g.beginPath(); for (let i = 0; i < 12; i++) { const a = i * Math.PI / 6 + .2; g.moveTo(cx + 90 * Math.cos(a), cy + 90 * Math.sin(a)); g.lineTo(cx + R * Math.cos(a), cy + R * Math.sin(a)); } g.stroke();
  g.fillStyle = c.star;
  for (let i = 0, n = Math.min(420, W * H / 2600); i < n; i++) { const s = rnd() ** 4; g.globalAlpha = .25 + .55 * rnd(); g.beginPath(); g.arc(rnd() * W, rnd() * H, .5 + 1.3 * s, 0, 7); g.fill(); }
  const figures = [[[0, 0], [58, -22], [104, 10], [150, -8], [176, 46], [120, 70], [104, 10]], [[0, 0], [34, 48], [22, 104], [78, 128], [128, 96]], [[0, 0], [60, 14], [92, 62], [150, 54], [196, 92]]];
  [[.1, .3], [.5, .62], [.14, .8]].forEach(([fx, fy], n) => {
    const p = figures[n].map(([x, y]) => [W * fx + x, H * fy + y]), lit = n === 0;
    g.strokeStyle = lit ? c.accent : c.line; g.globalAlpha = lit ? .75 : .9; g.beginPath(); p.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.stroke();
    g.globalAlpha = 1; g.fillStyle = lit ? c.accent : c.star; p.forEach(q => { g.beginPath(); g.arc(q[0], q[1], 2.4 * c.w, 0, 7); g.fill(); });
  });
}
function grid(g, W, H, c) { g.fillStyle = c.dot; for (let y = 14; y < H; y += 26) for (let x = 14; x < W; x += 26) g.fillRect(x, y, 1.5 * c.w, 1.5 * c.w); }
const DRAW = { contour, ridges, stars, grid, plain: () => {} };

let photo = { path: '', img: null, bad: false };
function picture(path) {
  if (photo.path === path) return photo.img;
  const img = new Image(), me = photo = { path, img: null, bad: false };
  img.onload = () => { if (photo === me) { me.img = img; wallpaper(); } };
  img.onerror = () => { if (photo === me) { me.bad = true; toast(`The wallpaper image “${base(path)}” could not be loaded. Showing the contour map instead.`, 'warn'); wallpaper(); } };
  img.src = rawUrl(path); return null;
}
export const wallpaperFailed = () => photo.bad;
export const retryWallpaper = () => { photo = { path: '', img: null, bad: false }; wallpaper(); };

// Paints one wallpaper on any canvas; `kind` and the colours can be overridden for previews.
export function paint(canvas, W, H, kind = settings.wall, scale = 1) {
  const css = getComputedStyle(document.documentElement), v = n => css.getPropertyValue(n).trim(), r = Math.min(devicePixelRatio || 1, 2);
  const c = { top: v('--wall1'), bottom: v('--wall2'), line: v('--wall-line'), dot: v('--wall-dot'), star: v('--wall-star'), accent: v('--accent'), w: scale < 1 ? .75 / scale : 1 };
  canvas.width = W * r; canvas.height = H * r; const g = canvas.getContext('2d'); g.scale(r, r);
  const bg = g.createLinearGradient(0, 0, W * .3, H); bg.addColorStop(0, c.top); bg.addColorStop(1, c.bottom); g.fillStyle = bg; g.fillRect(0, 0, W, H);
  const img = kind === 'image' && settings.wallImage ? picture(settings.wallImage) : null;
  if (img) {
    const w = img.naturalWidth || W, ht = img.naturalHeight || H, k = Math.max(W / w, H / ht);
    g.drawImage(img, (W - w * k) / 2, (H - ht * k) / 2, w * k, ht * k);
    g.globalAlpha = +v('--wall-dim'); g.fillStyle = c.bottom; g.fillRect(0, 0, W, H);
  } else { g.scale(scale, scale); (DRAW[kind] || (kind === 'image' && settings.wallImage && !photo.bad ? DRAW.plain : contour))(g, W / scale, H / scale, c); }
  g.globalAlpha = 1;
}
export function wallpaper() {
  const c = document.getElementById('wall'); if (!c) return;
  const t = performance.now(); paint(c, innerWidth, innerHeight);
  document.body.classList.toggle('photo', settings.wall === 'image' && !!settings.wallImage && !photo.bad);
  c.dataset.ms = (performance.now() - t).toFixed(1);
}
