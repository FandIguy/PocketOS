// Pictures in the browser: loading, small previews, and edits drawn on a canvas.
import { post } from '../api.js';
export const MAX_PIXELS = 16e6;        // iOS gives up on canvases a little above this
export const fileUrl = (p, dl) => '/api/media/file?path=' + encodeURIComponent(p) + (dl ? '&dl=1' : '');
// SVG only ever reaches the page through <img>, where scripts can't run.
export const loadImage = (src, ms = 60000) => new Promise((ok, no) => { const i = new Image(), t = setTimeout(() => { i.src = ''; no(Error('The picture took too long to load.')); }, ms); i.onload = () => { clearTimeout(t); ok(i); }; i.onerror = () => { clearTimeout(t); no(Error('This browser can’t show that picture. HEIC and AVIF need a recent Safari, or the file is damaged.')); }; i.decoding = 'async'; i.src = src; });
const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
const free = c => { c.width = c.height = 0; };        // Safari is slow to release canvas memory by itself
export const toBlob = (c, type, q) => new Promise((ok, no) => c.toBlob(b => b ? ok(b) : no(Error('The picture could not be saved. It may be too large for this phone.')), type, q));
const b64 = blob => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1]); r.onerror = no; r.readAsDataURL(blob); });
export const dims = i => [i.naturalWidth || 1024, i.naturalHeight || 1024];

async function small(src, w, h, alpha) {
  const k = Math.min(1, 320 / Math.max(w, h)), c = canvas(Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k)));
  c.getContext('2d').drawImage(src, 0, 0, c.width, c.height);
  let b = await toBlob(c, alpha ? 'image/png' : 'image/jpeg', .78);
  if (b.size > 190000) { const x = c.getContext('2d'); x.globalCompositeOperation = 'destination-over'; x.fillStyle = '#808080'; x.fillRect(0, 0, c.width, c.height); b = await toBlob(c, 'image/jpeg', .7); }
  free(c); return b;
}
function videoFrame(src) {
  return new Promise((ok, no) => { const v = document.createElement('video'), t = setTimeout(() => done(no, Error('no frame')), 8000), done = (f, x) => { clearTimeout(t); f(x); }; v.muted = true; v.playsInline = true; v.preload = 'auto'; v.onloadeddata = () => { v.currentTime = Math.min(1, (v.duration || 2) / 3); }; v.onseeked = () => done(ok, v); v.onerror = () => done(no, Error('no frame')); v.src = src; v.load(); });
}
// Makes the preview for one file and stores it in iSH. Resolves to a Blob.
export async function makeThumb(it) {
  let b;
  if (it.kind === 'video') { const v = await videoFrame(fileUrl(it.path)); try { b = await small(v, v.videoWidth, v.videoHeight, false); } finally { v.removeAttribute('src'); v.load(); } }
  else { const i = await loadImage(fileUrl(it.path), 30000); b = await small(i, ...dims(i), /\.(png|gif|svg|webp)$/i.test(it.name)); i.src = ''; }
  await post('/api/media/thumb', { path: it.path, data: await b64(b) }); return b;
}

export const NOOP = { rot: 0, flipH: false, flipV: false, crop: [0, 0, 1, 1], side: 0, bright: 0, contrast: 0, gray: false };
export const outSize = (img, o) => { const [w, h] = dims(img), t = o.rot % 180 ? [h, w] : [w, h]; let W = Math.max(1, Math.round(t[0] * o.crop[2])), H = Math.max(1, Math.round(t[1] * o.crop[3])), k = o.side ? Math.min(1, o.side / Math.max(W, H)) : 1; const cut = W * H * k * k > MAX_PIXELS; if (cut) k = Math.sqrt(MAX_PIXELS / (W * H)) * .999; return { w: Math.max(1, Math.round(W * k)), h: Math.max(1, Math.round(H * k)), cut }; };
export function draw(img, o, limit = Infinity) {
  const [w, h] = dims(img), s = outSize(img, o), k = Math.min(1, limit / Math.max(s.w, s.h)), c = canvas(Math.max(1, Math.round(s.w * k)), Math.max(1, Math.round(s.h * k))), x = c.getContext('2d', { willReadFrequently: false });
  if (!x) throw Error('This phone has no memory left for a picture that size. Close other tabs, or choose a smaller size.');
  const tw = o.rot % 180 ? h : w, th = o.rot % 180 ? w : h; x.imageSmoothingQuality = 'high';
  x.scale(c.width / (tw * o.crop[2]), c.height / (th * o.crop[3])); x.translate(-tw * o.crop[0], -th * o.crop[1]);
  x.translate(tw / 2, th / 2); x.scale(o.flipH ? -1 : 1, o.flipV ? -1 : 1); x.rotate(o.rot * Math.PI / 180); x.drawImage(img, -w / 2, -h / 2, w, h); x.setTransform(1, 0, 0, 1, 0, 0);
  if (o.bright || o.contrast || o.gray) {      // by hand, in strips: Safari has no canvas filters
    const cf = 1 + o.contrast / 100, k2 = cf > 1 ? 1 + (cf - 1) * 2 : cf, lut = Uint8ClampedArray.from({ length: 256 }, (_, i) => (i - 128) * k2 + 128 + o.bright * 1.28);
    for (let y = 0; y < c.height; y += 256) { const d = x.getImageData(0, y, c.width, Math.min(256, c.height - y)), p = d.data; for (let i = 0; i < p.length; i += 4) { if (o.gray) p[i] = p[i + 1] = p[i + 2] = .2126 * p[i] + .7152 * p[i + 1] + .0722 * p[i + 2]; p[i] = lut[p[i]]; p[i + 1] = lut[p[i + 1]]; p[i + 2] = lut[p[i + 2]]; } x.putImageData(d, 0, y); }
  }
  return c;
}
export const FORMATS = [['image/jpeg', 'JPEG', 'jpg'], ['image/png', 'PNG', 'png'], ['image/webp', 'WebP', 'webp']];
export const formatFor = name => /\.(png|svg|gif)$/i.test(name) ? 'image/png' : /\.webp$/i.test(name) ? 'image/webp' : 'image/jpeg';
// Drawing on a canvas drops every kind of metadata, including the location.
export async function render(img, o, type, q) {
  let c = draw(img, o);
  if (type === 'image/jpeg') { const x = c.getContext('2d'); x.globalCompositeOperation = 'destination-over'; x.fillStyle = '#ffffff'; x.fillRect(0, 0, c.width, c.height); }
  try { const b = await toBlob(c, type, q); return { blob: b, type: b.type, w: c.width, h: c.height, ext: FORMATS.find(f => f[0] === b.type)[2] }; } finally { free(c); c = null; }
}
