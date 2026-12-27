// Full-window viewer (swipe, pinch, arrows, slideshow, details) and the picture editor.
import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, confirmBox, field, select, check, size, base, dir, ext, spinner, copyText } from '../ui.js';
import { get, post, upload, download } from '../api.js';
import { loadImage, fileUrl, draw, render, outSize, dims, NOOP, FORMATS, formatFor, MAX_PIXELS } from './images.js';
import { mmss } from './files.js';
import './icons.js';

const LABEL = { make: 'Camera', model: 'Model', lens: 'Lens', taken: 'Taken', exposure: 'Exposure', fnumber: 'Aperture', iso: 'ISO', focal: 'Focal length', software: 'Software', artist: 'Artist', copyright: 'Copyright', caption: 'Caption' };
const TAG = { title: 'Title', artist: 'Artist', album: 'Album', track: 'Track', year: 'Year', genre: 'Genre', bpm: 'BPM', key: 'Key', comment: 'Comment' };
const num = v => Math.round(v * 100) / 100;
export function details(it, r) {
  const m = r.meta, R = (k, v) => v != null && v !== '' && h('tr', null, h('td', { class: 'dim' }, k), h('td', { class: 'val' }, String(v))), x = m.exif || {};
  return [m.damaged && h('p', { class: 'warn' }, 'Part of this file could not be read. It may be damaged or cut short.'),
    it.kind !== 'audio' && (m.gps ? h('div', { class: 'cr-gps', role: 'note' }, icon('warn', 20), h('div', { class: 'grow' }, h('b', null, 'This file contains the place where it was taken'), h('p', null, Array.isArray(m.gps) ? `Latitude ${m.gps[0]}, longitude ${m.gps[1]}. ` : '', 'Anyone you send it to can read that. ', it.kind === 'image' ? 'Save an edited copy to leave it out.' : 'This app can’t remove it from a video.'))) : m.gps === false ? h('p', { class: 'dim' }, 'No location is stored in this file.') : m.gps === null ? h('p', { class: 'dim' }, 'This format could not be fully checked for a stored location. An edited copy never has one.') : null),
    h('table', { class: 'info' }, R('File', base(it.path)), R('Folder', dir(it.path)), R('Size', size(r.size)), m.w && R('Dimensions', `${m.w} × ${m.h}` + (m.w * m.h > 1e6 ? `, ${num(m.w * m.h / 1e6)} megapixels` : '')), m.dur != null && R('Length', mmss(m.dur) + (m.guess ? ' (estimated from the bit rate)' : '')),
      R('Sound', [m.rate && `${m.rate / 1000} kHz`, m.bits && `${m.bits}-bit`, m.ch && (m.ch === 1 ? 'mono' : m.ch === 2 ? 'stereo' : `${m.ch} channels`), m.kbps && `${m.kbps} kbit/s`].filter(Boolean).join(', ')), Object.entries(m.tags || {}).map(([k, v]) => R(TAG[k] || k, v)),
      Object.entries(LABEL).map(([k, l]) => R(l, x[k] == null ? null : k === 'exposure' && x[k] > 0 && x[k] < 1 ? `1/${Math.round(1 / x[k])} s` : k === 'fnumber' ? 'f/' + num(x[k]) : k === 'focal' ? num(x[k]) + ' mm' : typeof x[k] === 'number' ? num(x[k]) : x[k])), R('Changed', new Date(r.mtime * 1000).toLocaleString()))];
}

export function openViewer(win, api) {
  let i = api.items.findIndex(x => x.path === api.path), it = api.items[i], z = { s: 1, x: 0, y: 0 }, show = null, editor = null, seq = 0;
  const stage = h('div', { class: 'cr-stage' }), cap = h('span', { class: 'doc-name' }), star = ibtn('star', 'Favourite', guard(async () => { await api.fav([it.path], !it.fav); head(); })), pos = h('small', { class: 'dim' });
  const prev = ibtn('back', 'Previous', () => go(-1), { class: 'cr-prev' }), next = ibtn('fwd', 'Next', () => go(1), { class: 'cr-next' });
  const editB = ibtn('code', 'Edit picture', () => edit()), playB = ibtn('play', 'Slideshow', () => slides());
  const el = h('div', { class: 'cr-viewer', tabIndex: -1, role: 'region', 'aria-label': 'Viewer' }, h('div', { class: 'bar' }, ibtn('back', 'Back to the library', () => leave().then(ok => ok && close())), cap, pos, star, editB, playB, ibtn('list', 'Details', () => info()), ibtn('more', 'More', e => menu(e.currentTarget, [{ label: 'Rename', icon: 'docs', run: async () => { const p = await api.rename(it.path); if (p) find(p); } }, { label: 'Move to folder', icon: 'folder', run: async () => { await api.moveTo([it.path]); stay(); } }, { label: 'Add to album', icon: 'plus', run: () => api.addTo([it.path]) }, { label: 'Copy path', icon: 'link', run: () => copyText(it.path) }, { label: 'Download', icon: 'download', run: () => download(fileUrl(it.path, 1)) }, '-', { label: 'Move to trash', icon: 'trash', danger: true, run: async () => { if (await api.trash([it.path])) stay(); } }]))), h('div', { class: 'cr-stagewrap' }, stage, prev, next));
  editB.replaceChildren(icon('utils', 19));
  const head = () => { win.title(it.name); cap.textContent = it.name; pos.textContent = `${i + 1} of ${api.items.length}`; star.classList.toggle('lit', !!it.fav); star.setAttribute('aria-pressed', !!it.fav); prev.disabled = i <= 0; next.disabled = i >= api.items.length - 1; editB.hidden = it.kind !== 'image'; playB.hidden = it.kind !== 'image'; };
  const place = anim => { const c = stage.firstChild; if (c && c.tagName === 'IMG') { c.style.transition = anim ? 'transform .18s' : ''; c.style.transform = `translate(${z.x}px,${z.y}px) scale(${z.s})`; } };
  async function load() {
    const n = ++seq; it = api.items[i]; head(); z = { s: 1, x: 0, y: 0 }; const url = fileUrl(it.path);
    stage.querySelectorAll('audio,video').forEach(m => { m.pause(); m.removeAttribute('src'); m.load(); });
    if (it.kind === 'image') { if (!show) fill(stage, spinner()); try { const img = await loadImage(url); if (n !== seq) return; img.alt = it.name; img.draggable = false; img.className = 'cr-img'; fill(stage, img); if (/\.svg$/i.test(it.name) && !img.naturalWidth) img.style.width = '80%'; } catch (e) { if (n === seq) fill(stage, h('div', { class: 'empty' }, icon('warn', 32), h('p', null, e.message), btn('Download', () => download(fileUrl(it.path, 1))))); } }
    else { const m = h(it.kind, { src: url, controls: true, playsInline: true, preload: 'metadata', class: it.kind === 'video' ? 'cr-img' : 'cr-aud' }); m.onerror = () => { if (n === seq) fill(stage, h('div', { class: 'empty' }, icon('warn', 32), h('p', null, 'This browser can’t play that file.'), btn('Download', () => download(fileUrl(it.path, 1))))); }; const box = h('div', { class: 'cr-audbox' }, icon('note', 46), h('b', null, it.name), m, h('div', { class: 'cr-audinfo' })); fill(stage, it.kind === 'audio' ? box : m); if (it.kind === 'audio') get('/api/media/meta', { path: it.path }).then(r => n === seq && fill(box.lastChild, details(it, r))).catch(fail); }
    if (i >= api.items.length - 3) api.loadMore().then(head).catch(() => {});
  }
  const go = d => { const t = i + d; if (t < 0 || t >= api.items.length || editor) return false; i = t; load(); return true; };
  const find = p => { const k = api.items.findIndex(x => x.path === p); if (k < 0) return stay(); i = k; load(); };
  const stay = () => { if (!api.items.length) return close(); i = Math.min(i, api.items.length - 1); load(); };
  const info = guard(async () => { const r = await get('/api/media/meta', { path: it.path }); it.meta = r.meta; dialog({ title: 'Details', wide: true, body: details(it, r), actions: [{ label: 'Done', class: 'primary' }] }); });

  // -- slideshow
  const slides = () => { if (show) { clearTimeout(show); show = null; } else { const step = () => { show = setTimeout(async () => { if (document.hidden || !show) return step(); let ok = false; do ok = go(1); while (ok && it.kind !== 'image'); if (!ok) { const f = api.items.findIndex(x => x.kind === 'image'); if (f < 0 || f === i) return slides(); i = f; load(); } step(); }, 4000); }; step(); toast('Slideshow: a new picture every 4 seconds'); } el.classList.toggle('show', !!show); playB.replaceChildren(icon(show ? 'stop' : 'play', 19)); playB.setAttribute('aria-label', show ? 'Stop slideshow' : 'Slideshow'); };

  // -- swipe, pinch, pan, double tap, wheel
  const pts = new Map(); let g = null, tap = 0;
  const limit = () => { const c = stage.firstChild, r = stage.getBoundingClientRect(); if (!c || z.s <= 1) { z = { s: 1, x: 0, y: 0 }; return; } const mx = Math.max(0, (c.offsetWidth * z.s - r.width) / 2), my = Math.max(0, (c.offsetHeight * z.s - r.height) / 2); z.x = Math.max(-mx, Math.min(mx, z.x)); z.y = Math.max(-my, Math.min(my, z.y)); };
  const zoom = (s, cx, cy) => { const r = stage.getBoundingClientRect(), px = cx - r.left - r.width / 2, py = cy - r.top - r.height / 2, n = Math.max(1, Math.min(10, s)), k = n / z.s; z = { s: n, x: px - (px - z.x) * k, y: py - (py - z.y) * k }; };
  const mid = () => { const [a, b] = [...pts.values()]; return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.hypot(a.x - b.x, a.y - b.y) || 1 }; };
  stage.addEventListener('pointerdown', e => { if (it.kind !== 'image' || e.button || e.target.closest('button')) return; try { stage.setPointerCapture(e.pointerId); } catch { /* already gone */ } pts.set(e.pointerId, { x: e.clientX, y: e.clientY }); g = pts.size === 2 ? { ...mid(), s: z.s, pinch: true } : { x0: e.clientX, y0: e.clientY, zx: z.x, zy: z.y, pinched: g && g.pinch }; });
  stage.addEventListener('pointermove', e => { if (!pts.has(e.pointerId) || !g) return; pts.set(e.pointerId, { x: e.clientX, y: e.clientY }); if (g.pinch && pts.size === 2) { const m = mid(); zoom(g.s * m.d / g.d, m.x, m.y); z.x += m.x - g.x; z.y += m.y - g.y; g.x = m.x; g.y = m.y; } else if (!g.pinch) { const dx = e.clientX - g.x0, dy = e.clientY - g.y0; if (z.s > 1) { z.x = g.zx + dx; z.y = g.zy + dy; limit(); } else { z.x = dx; z.y = 0; } } place(); });
  const up = e => {
    if (!pts.delete(e.pointerId) || !g) return; const cancelled = e.type === 'pointercancel';
    if (g.pinch) { limit(); place(true); const p = [...pts.values()][0]; g = p ? { x0: p.x, y0: p.y, zx: z.x, zy: z.y, pinched: true } : null; return; }
    const dx = e.clientX - g.x0, dy = e.clientY - g.y0, was = g; g = null;
    if (z.s === 1) { z.x = 0; if (!cancelled && !was.pinched && Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.3 && go(dx < 0 ? 1 : -1)) return; place(true); }
    if (!cancelled && Math.hypot(dx, dy) < 8) { const t = Date.now(); if (t - tap < 320) { tap = 0; z.s > 1 ? z = { s: 1, x: 0, y: 0 } : zoom(2.5, e.clientX, e.clientY); limit(); place(true); } else tap = t; }
  };
  stage.addEventListener('pointerup', up); stage.addEventListener('pointercancel', up);
  for (const n of ['touchstart', 'gesturestart']) stage.addEventListener(n, e => { if (n === 'gesturestart' || (e.touches && e.touches.length > 1)) e.preventDefault(); }, { passive: false });     // Safari would zoom the whole page
  stage.addEventListener('wheel', e => { if (it.kind !== 'image') return; e.preventDefault(); zoom(z.s * Math.exp(-e.deltaY / 300), e.clientX, e.clientY); limit(); place(); }, { passive: false });
  el.addEventListener('keydown', e => { if (e.target.matches('input,select,audio,video') || e.metaKey || e.ctrlKey || e.altKey) return; const f = editor ? { Escape: () => editor.quit() } : { ArrowRight: () => go(1), ArrowLeft: () => go(-1), Escape: close, ' ': () => it.kind === 'image' && slides(), '+': () => { const r = stage.getBoundingClientRect(); zoom(z.s * 1.4, r.left + r.width / 2, r.top + r.height / 2); place(true); }, '-': () => { const r = stage.getBoundingClientRect(); zoom(z.s / 1.4, r.left + r.width / 2, r.top + r.height / 2); limit(); place(true); }, i: info, Delete: async () => { if (await api.trash([it.path])) stay(); } }; if (e.key === ' ' && e.target.closest('button')) return; if (f[e.key]) { f[e.key](); e.preventDefault(); e.stopPropagation(); } });

  const edit = guard(async () => { if (show) slides(); const r = await get('/api/media/meta', { path: it.path }), img = await loadImage(fileUrl(it.path)); editor = editPicture(it, r, img, async (path) => { editor.el.remove(); editor = null; el.classList.remove('editing'); if (path) { await api.reload(); find(path); } else el.focus(); }); el.classList.add('editing'); el.append(editor.el); });
  const leave = async () => !editor || await editor.ok();
  function close() { seq++; if (show) clearTimeout(show); show = null; el.remove(); api.onclose(it && it.path); }
  win.body.append(el); el.focus({ preventScroll: true }); load();
  return { close, leave, dirty: () => !!editor && editor.dirty() };
}

function editPicture(it, meta, img, done) {
  let o = { ...NOOP, crop: [0, 0, 1, 1] }, ratio = 0, W0 = 1, H0 = 1; const [iw, ih] = dims(img), pv = h('div', { class: 'cr-pv' }), box = h('div', { class: 'cr-crop' }, ['nw', 'ne', 'sw', 'se'].map(c => h('i', { data: { c } }))), msg = h('p', { class: 'note', role: 'status' });
  const dirty = () => JSON.stringify(o) !== JSON.stringify(NOOP);
  const type = select(FORMATS.map(f => [f[0], f[1]]), formatFor(it.name), () => draw1()), qual = h('input', { type: 'range', min: 30, max: 100, value: 88, 'aria-label': 'Quality', oninput: () => { qn.textContent = qual.value; } }), qn = h('output', null, '88'), ql = h('label', { class: 'cr-slide' }, h('span', null, 'Quality'), qual, qn);
  const side = h('input', { inputMode: 'numeric', placeholder: 'Full size', oninput: () => { o.side = Math.max(0, parseInt(side.value) || 0); draw1(); } });
  const slider = (l, k) => { const n = h('output', null, '0'), r = h('input', { type: 'range', min: -100, max: 100, value: 0, oninput: () => { o[k] = +r.value; n.textContent = r.value; later(); } }); return h('label', { class: 'cr-slide' }, h('span', null, l), r, n); };
  const bright = slider('Brightness', 'bright'), contrast = slider('Contrast', 'contrast'), gray = check('Black and white', false, v => { o.gray = v; draw1(); });
  let t = 0; const later = () => { cancelAnimationFrame(t); t = requestAnimationFrame(draw1); };
  function draw1() {
    ql.hidden = type.value === 'image/png';
    const full = { ...o, crop: [0, 0, 1, 1], side: 0 }; let c;
    try { c = draw(img, full, 1000); } catch (e) { msg.textContent = e.message; return; }
    c.className = 'cr-cv'; W0 = c.width; H0 = c.height; pv.replaceChildren(h('div', { class: 'cr-frame', style: { aspectRatio: `${c.width}/${c.height}`, maxWidth: '100%', maxHeight: '100%' } }, c, box)); fit(); place();
    const s = outSize(img, o), notes = [`Result: ${s.w} × ${s.h}.`]; if (s.cut) notes.push(`Made smaller to fit the ${MAX_PIXELS / 1e6} megapixel limit iOS puts on editing.`);
    if (/\.gif$/i.test(it.name)) notes.push('Only the first frame of an animation is kept.'); if (type.value === 'image/jpeg' && /\.(png|webp|svg|gif)$/i.test(it.name)) notes.push('Transparent parts become white.'); notes.push(meta.meta.gps ? 'The stored location and all other hidden details are left out.' : 'Hidden details such as camera data are left out.'); msg.textContent = notes.join(' ');
  }
  const fit = () => { const f = pv.firstChild, r = pv.getBoundingClientRect(); if (!f || !r.width) return; const k = Math.min((r.width - 24) / W0, (r.height - 24) / H0); f.style.width = Math.max(20, W0 * k) + 'px'; f.style.height = Math.max(20, H0 * k) + 'px'; };
  const place = () => { const [x, y, w, k] = o.crop; Object.assign(box.style, { left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: k * 100 + '%' }); };
  const ro = new ResizeObserver(fit); ro.observe(pv);
  const setRatio = r => { ratio = r; if (!r) return; const w = W0, k = H0; let cw = 1, ch = w / r / k; if (ch > 1) { ch = 1; cw = k * r / w; } o.crop = [(1 - cw) / 2, (1 - ch) / 2, cw, ch]; draw1(); };
  box.addEventListener('pointerdown', e => {
    e.preventDefault(); e.stopPropagation(); const f = pv.firstChild.getBoundingClientRect(), c = e.target.dataset.c, [x, y, w, k] = o.crop, sx = e.clientX, sy = e.clientY, cl = (v, a, b) => Math.max(a, Math.min(b, v)), min = Math.min(.5, 24 / f.width); box.setPointerCapture(e.pointerId);
    const move = m => { const dx = (m.clientX - sx) / f.width, dy = (m.clientY - sy) / f.height; if (!c) o.crop = [cl(x + dx, 0, 1 - w), cl(y + dy, 0, 1 - k), w, k]; else { let l = x, t = y, r = x + w, b = y + k; if (c[1] === 'w') l = cl(l + dx, 0, r - min); else r = cl(r + dx, l + min, 1); if (c[0] === 'n') t = cl(t + dy, 0, b - min); else b = cl(b + dy, t + min, 1); if (ratio) { let nh = (r - l) * f.width / ratio / f.height, nw = r - l; const room = c[0] === 'n' ? b : 1 - t; if (nh > room) { nw *= room / nh; nh = room; } if (c[0] === 'n') t = b - nh; else b = t + nh; if (c[1] === 'w') l = r - nw; else r = l + nw; } o.crop = [l, t, r - l, b - t]; } place(); };
    const end = () => { box.removeEventListener('pointermove', move); draw1(); }; box.addEventListener('pointermove', move); box.addEventListener('pointerup', end, { once: true }); box.addEventListener('pointercancel', end, { once: true });
  });
  const turn = d => { const [x, y, w, k] = o.crop; o.crop = d > 0 ? [1 - y - k, x, k, w] : [y, 1 - x - w, k, w]; o.rot = (o.rot + (d > 0 ? 90 : 270)) % 360; if (o.flipH !== o.flipV) [o.flipH, o.flipV] = [o.flipV, o.flipH]; ratio = 0; asp.value = '0'; draw1(); };
  const flip = k => { o[k] = !o[k]; const c = o.crop; if (k === 'flipH') c[0] = 1 - c[0] - c[2]; else c[1] = 1 - c[1] - c[3]; draw1(); };
  const asp = select([['0', 'Free'], [String(iw / ih), 'Original'], ['1', 'Square'], [String(4 / 5), '4:5 portrait'], [String(9 / 16), '9:16 tall'], [String(16 / 9), '16:9 wide'], [String(4 / 3), '4:3'], [String(3 / 2), '3:2']], '0', v => setRatio(+v));
  const save = replace => guard(async () => {
    if (replace && !await confirmBox('Replace the original?', `The original ${it.name} goes to the trash first, so you can still restore it from there.`, 'Replace', false)) return;
    const b = [...bar.querySelectorAll('button')]; b.forEach(x => { x.disabled = true; }); msg.textContent = 'Saving';
    try {
      const r = await render(img, o, type.value, +qual.value / 100), stem = it.name.replace(/\.\w+$/, ''), x = await upload(dir(it.path), r.blob, `${stem} edited.${r.ext}`); let path = x.path;
      if (replace) { path = (await post('/api/media/replace', { path: it.path, with: x.path, etag: meta.etag })).path; } else await post('/api/media/added', { paths: [path] });
      const other = r.type !== type.value ? ` This browser can’t write ${FORMATS.find(f => f[0] === type.value)[1]}, so it is a ${FORMATS.find(f => f[0] === r.type)[1]} file.` : '';
      toast(`${replace ? 'Replaced' : 'Saved as'} ${base(path)}, ${size(r.blob.size)}.${other}`, 'good', { ms: 5000 }); ro.disconnect(); await done(path);
    } finally { b.forEach(x => { x.disabled = false; }); if (msg.textContent === 'Saving') draw1(); }
  })();
  const ok = async () => !dirty() || !!await confirmBox('Leave without saving?', 'Your edits to this picture will be lost.', 'Discard edits');
  const quit = guard(async () => { if (await ok()) { ro.disconnect(); await done(); } });
  const bar = h('div', { class: 'cr-ebar' }, btn('Cancel', quit), btn('Replace original', () => save(true)), btn('Save a copy', () => save(false), { class: 'primary' }));
  const rotL = ibtn('undo', 'Rotate left', () => turn(-1)), rotR = ibtn('redo', 'Rotate right', () => turn(1)), fh = btn('Mirror', () => flip('flipH')), fv = btn('Flip', () => flip('flipV'), { title: 'Upside down' });
  const el = h('div', { class: 'cr-edit' }, pv, h('div', { class: 'cr-tools' }, h('div', { class: 'row' }, rotL, rotR, fh, fv, btn('Reset', () => { o = { ...NOOP, crop: [0, 0, 1, 1] }; asp.value = '0'; ratio = 0; side.value = ''; gray.input.checked = false; [bright, contrast].forEach(s => { s.children[1].value = 0; s.children[2].textContent = '0'; }); draw1(); })), h('div', { class: 'cr-two' }, field('Crop shape', asp), field('Longest side', side)), bright, contrast, gray, h('div', { class: 'cr-two' }, field('Format', type)), ql, msg), bar);
  requestAnimationFrame(draw1); return { el, quit, ok, dirty };
}
