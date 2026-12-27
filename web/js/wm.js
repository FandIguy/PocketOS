// Window manager: drag, resize, snap, minimise, maximise, focus, workspaces, restore after reload.
import { h, icon, ibtn, menu, onContext, debounce, confirmBox, fail } from './ui.js';
import { local, settings } from './store.js';

export const wins = [];
export const apps = {};
// keyOf(action) gives the text of a shortcut for menus; keys.js provides the real one.
export const wm = { focused: null, ws: 0, onChange: new Set(), keyOf: () => '' };
let desk, z = 10, seq = 0;
const changed = () => { wm.onChange.forEach(f => f()); save(); };
export const wsCount = () => settings.workspaces === 4 ? 4 : 3;
const save = debounce(() => { if (wm.ready) local.set('session', wins.slice().sort((a, b) => a.z - b.z).map(w => ({ app: w.app, params: w.save ? w.save() : w.params, state: w.state, prev: w.prev, rect: w.rect, ws: w.ws, min: w.min, name: w.name, front: w === wm.focused }))); }, 300);
export const saveSession = save;

export function initWM(el) {
  desk = el;
  new ResizeObserver(() => { document.body.classList.toggle('short', desk.parentNode.clientHeight < 520 && desk.clientWidth > 520); wins.forEach(w => w.place()); }).observe(desk);
}
export const area = () => ({ w: desk.clientWidth, h: desk.clientHeight });
const compact = () => { const a = area(); return a.w < 760 || a.h < 520; };
export const roomy = () => { const a = area(); return a.w >= 900 && a.h >= 560; };   // big enough for quarters
const HALF = { tl: 'left', bl: 'left', tr: 'right', br: 'right' };

export class Win {
  constructor(app, params) {
    const def = apps[app];
    this.app = app; this.id = ++seq; this.params = params || {}; this.cleanup = []; this.def = def; this.ws = wm.ws; this.min = false;
    this.titleEl = h('span', { class: 'tb-title' }, def.name);
    this.maxBtn = ibtn('restore', 'Restore size', () => this.toggleMax(), { size: 16 });
    this.bar = h('header', { class: 'tb' }, h('span', { class: 'tb-ic', data: { app } }, icon(def.icon, 15)), this.titleEl, h('span', { class: 'tb-status' }),
      h('div', { class: 'tb-btns' }, ibtn('min', 'Minimise', () => this.minimise(), { size: 16 }), this.maxBtn, ibtn('close', 'Close', () => this.close(), { size: 16, class: 'x' })));
    this.body = h('div', { class: 'win-body app-' + app });
    this.el = h('section', { class: 'win', role: 'group', 'aria-label': def.name, tabIndex: -1 }, this.bar, this.body, ['e', 's', 'se', 'w', 'sw'].map(d => h('i', { class: 'rz ' + d, data: { d } })));
    const a = area(), n = wins.filter(w => w.state === 'float').length % 5;
    const w = Math.min(def.w || 820, a.w - 24), ht = Math.min(def.h || 560, a.h - 20);
    this.rect = { x: Math.max(8, (a.w - w) / 2 + n * 22 - 40), y: Math.max(6, (a.h - ht) / 2 + n * 20 - 36), w, h: ht };
    this.state = this.prev = compact() ? 'max' : 'float';
    this.el.addEventListener('pointerdown', () => this.focus(), true);
    this.el.addEventListener('focusin', () => this.focus());
    this.bindDrag(); this.bindResize();
    new ResizeObserver(() => { const bw = this.body.clientWidth; if (!bw) return; this.el.classList.toggle('narrow', bw < 600); this.el.classList.toggle('tiny', bw < 420); }).observe(this.body);
    onContext(this.bar, at => menu(at, this.menuItems()));
    wins.push(this); desk.append(this.el);
  }
  menuItems() {
    const on = this.state, K = wm.keyOf, S = (label, st, key, ic = 'side') => ({ label, icon: ic, run: () => this.set(st), on: on === st, key: K(key) }), tall = area().h > area().w;
    return [S('Maximise', 'max', 'max', 'max'), S(tall ? 'Top half' : 'Left half', 'left', 'left'), S(tall ? 'Bottom half' : 'Right half', 'right', 'right'),
      ...(roomy() ? [S('Top left quarter', 'tl', 'tl', 'grid'), S('Top right quarter', 'tr', 'tr', 'grid'), S('Bottom left quarter', 'bl', 'bl', 'grid'), S('Bottom right quarter', 'br', 'br', 'grid')] : []), S('Floating', 'float', '', 'restore'), '-',
      { label: 'Move to workspace', icon: 'spaces', run: () => { const r = this.bar.getBoundingClientRect(); menu({ x: r.left + 8, y: r.bottom, keyboard: true }, moveItems(this)); } }, { label: 'Show all windows', icon: 'grid', key: K('overview'), run: () => wm.overview && wm.overview() }, '-',
      { label: 'Minimise', icon: 'min', run: () => this.minimise(), key: K('min') }, { label: 'Close', icon: 'close', run: () => this.close(), key: K('close') }];
  }
  title(t) { this.titleEl.textContent = t; this.el.setAttribute('aria-label', t); this.name = t; changed(); }
  get label() { return this.name || this.def.name; }
  place() {
    const a = area(), r = this.rect, s = this.el.style, tall = a.h > a.w;   // halves stack in portrait
    const st = HALF[this.state] && !roomy() ? HALF[this.state] : this.state;   // quarters become halves on a small screen
    this.el.dataset.state = st; this.el.classList.toggle('tall', tall);
    const fill = { max: ['100%', '100%', ''], left: tall ? ['100%', '50%', ''] : ['50%', '100%', ''], right: tall ? ['100%', '50%', 'translate(0,100%)'] : ['50%', '100%', 'translate(100%,0)'], tl: ['50%', '50%', ''], tr: ['50%', '50%', 'translate(100%,0)'], bl: ['50%', '50%', 'translate(0,100%)'], br: ['50%', '50%', 'translate(100%,100%)'] }[st];
    if (fill) [s.width, s.height, s.transform] = fill; else {
      const w = Math.max(240, Math.min(r.w, a.w)), ht = Math.max(160, Math.min(r.h, a.h)), x = Math.max(60 - w, Math.min(r.x, a.w - 60)), y = Math.max(0, Math.min(r.y, a.h - 36));
      s.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`; s.width = Math.round(w) + 'px'; s.height = Math.round(ht) + 'px';
    }
    const m = this.state === 'float' ? ['max', 'Maximise'] : ['restore', 'Restore size'];
    this.maxBtn.replaceChildren(icon(m[0], 16)); this.maxBtn.title = m[1]; this.maxBtn.setAttribute('aria-label', m[1]);
  }
  set(state) { if (state !== 'float' || this.state !== 'float') this.prev = this.state; this.state = state; this.min = false; this.place(); this.focus(); changed(); }
  toggleMax() { this.set(this.state === 'float' ? 'max' : 'float'); }
  sync() { this.el.hidden = this.min || this.ws !== wm.ws; if (!this.el.hidden && this.lazyStart) { const f = this.lazyStart; this.lazyStart = null; f(); } }
  focus(grab) {
    if (this.closed) return;
    if (this.ws !== wm.ws) { switchTo(this.ws, this); }
    if (this.min || this.el.hidden) { this.min = false; this.sync(); this.place(); }
    if (wm.focused !== this) {
      wm.focused && wm.focused.el.classList.remove('on');
      wm.focused = this; this.el.classList.add('on'); this.z = ++z; this.el.style.zIndex = z; changed();
    }
    if (grab) (this.onfocus ? this.onfocus() : this.el.focus({ preventScroll: true }));
  }
  minimise() { this.min = true; this.sync(); this.blur(); }
  blur() {
    this.el.classList.remove('on'); if (this.el.contains(document.activeElement)) document.activeElement.blur();
    if (wm.focused === this) wm.focused = null;
    front(this) || changed();
  }
  async close(force) {
    if (this.closed || this.shutting) return false;
    this.shutting = true;
    try { if (!force && this.beforeClose && !await this.beforeClose()) return false; } finally { this.shutting = false; }
    if (this.closed) return true;
    this.cleanup.forEach(f => { try { f(); } catch (e) { console.error(e); } });
    if (wins.includes(this)) wins.splice(wins.indexOf(this), 1); this.closed = true; this.el.hidden = true; this.blur(); this.el.remove(); changed();
    return true;
  }
  bindDrag() {
    let s = null, last = 0;
    const hint = h('div', { class: 'snap' });
    const zone = (x, y) => { const a = desk.getBoundingClientRect(), tall = a.height > a.width;
      if (roomy() && !tall) { const L = x - a.left, R = a.right - x, T = y - a.top, B = a.bottom - y, side = L < 14 || (T < 6 && L < 110) ? 'l' : R < 14 || (T < 6 && R < 110) ? 'r' : ''; if (side && T < a.height * .22) return 't' + side; if (side && B < a.height * .22) return 'b' + side; }
      if (y - a.top < 6) return tall ? 'left' : 'max'; if (tall) return a.bottom - y < 24 ? 'right' : null; return x - a.left < 14 ? 'left' : a.right - x < 14 ? 'right' : null; };
    this.bar.addEventListener('pointerdown', e => {
      if (e.button || e.target.closest('button')) return;
      const t = Date.now(); if (t - last < 320) { last = 0; this.toggleMax(); return; } last = t;
      s = { x: e.clientX, y: e.clientY, r: { ...this.rect }, live: false }; this.bar.setPointerCapture(e.pointerId);
    });
    this.bar.addEventListener('pointermove', e => {
      if (!s) return;
      const dx = e.clientX - s.x, dy = e.clientY - s.y;
      if (!s.live) {
        if (Math.hypot(dx, dy) < 7) return;
        s.live = true; last = 0;
        if (this.state !== 'float') { const a = desk.getBoundingClientRect(); const w = Math.min(this.rect.w, a.width * .9); s.r = { w, h: Math.min(this.rect.h, a.height * .9), x: e.clientX - a.left - w / 2, y: e.clientY - a.top - 16 }; s.x = e.clientX; s.y = e.clientY; this.state = 'float'; this.rect = { ...s.r }; this.place(); return; }
        this.el.classList.add('moving');
      }
      this.rect.x = s.r.x + e.clientX - s.x; this.rect.y = s.r.y + e.clientY - s.y; this.place();
      const zn = zone(e.clientX, e.clientY); s.zone = zn;
      if (zn) { hint.dataset.z = zn; if (!hint.parentNode) desk.append(hint); } else hint.remove();
    });
    const end = () => { if (!s) return; this.el.classList.remove('moving'); hint.remove(); if (s.live) { if (s.zone) { this.rect = { ...s.r }; this.set(s.zone); } else changed(); } s = null; };
    this.bar.addEventListener('pointerup', end); this.bar.addEventListener('pointercancel', end);
  }
  bindResize() {
    this.el.querySelectorAll('.rz').forEach(g => {
      let s = null;
      g.addEventListener('pointerdown', e => { if (e.button) return; e.preventDefault(); s = { x: e.clientX, y: e.clientY, r: { ...this.rect } }; g.setPointerCapture(e.pointerId); this.el.classList.add('moving'); });
      g.addEventListener('pointermove', e => {
        if (!s) return; const d = g.dataset.d, dx = e.clientX - s.x, dy = e.clientY - s.y, r = this.rect;
        if (d.includes('e')) r.w = Math.max(260, s.r.w + dx);
        if (d.includes('w')) { r.w = Math.max(260, s.r.w - dx); r.x = s.r.x + s.r.w - r.w; }
        if (d.includes('s')) r.h = Math.max(170, s.r.h + dy);
        this.place();
      });
      const end = () => { if (s) { s = null; this.el.classList.remove('moving'); changed(); } };
      g.addEventListener('pointerup', end); g.addEventListener('pointercancel', end);
    });
  }
}

export function openApp(app, params = {}, layout) {
  const def = apps[app];
  if (def.single || (def.reuse && !params.fresh && !layout)) {
    const w = wins.filter(x => x.app === app).sort((a, b) => b.z - a.z)[0];
    if (w) { w.focus(!layout); if (Object.keys(params).length) { if (w.receive) w.receive(params); else w.queued = params; } return w; }
  }
  const w = new Win(app, params);
  if (layout) { w.state = layout.state || w.state; w.rect = layout.rect || w.rect; w.ws = Math.min(Math.max(0, layout.ws | 0), wsCount() - 1); w.min = !!layout.min; if (layout.name) { w.name = layout.name; w.titleEl.textContent = w.name; } }
  const start = () => Promise.resolve().then(() => def.launch(w, w.params)).then(() => { if (w.queued && w.receive && !w.closed) { const q = w.queued; w.queued = null; w.receive(q); }
    if (!layout && !w.closed && wm.focused === w && !document.querySelector('#launcher,dialog[open]') && (document.activeElement === document.body || w.el.contains(document.activeElement))) w.onfocus && !matchMedia('(pointer: coarse)').matches && w.onfocus(); }).catch(fail);
  wm.onOpen && !layout && wm.onOpen(app);
  // A restored window that is out of sight loads its app the first time it is shown.
  if (layout && (w.min || w.ws !== wm.ws)) { w.z = ++z; w.lazyStart = start; w.sync(); w.place(); return w; }
  w.place(); w.focus(); start();
  return w;
}
export function restoreSession() {
  const list = local.get('session', []); wm.ws = Math.min(Math.max(0, local.get('ws', 0) | 0), wsCount() - 1);
  if (Array.isArray(list)) for (const s of list) if (s && apps[s.app] && !(apps[s.app].installed && s.app === local.get('asking', ''))) { const w = openApp(s.app, s.params || {}, s); w.place(); }
  wm.ready = true; wm.onChange.forEach(f => f());
}
// The window on top of the current workspace, other than `not`, gets the focus.
function front(not) {
  const next = wins.filter(w => !w.el.hidden && w !== not).sort((a, b) => b.z - a.z)[0];
  if (next) next.focus(!matchMedia('(pointer: coarse)').matches);
  return !!next;
}
export function switchTo(n, target) {
  n = (n + wsCount()) % wsCount(); if (n === wm.ws) return;
  if (wm.focused) { const f = wm.focused; f.el.classList.remove('on'); if (f.el.contains(document.activeElement)) document.activeElement.blur(); wm.focused = null; }
  wm.ws = n; local.set('ws', n); wins.forEach(w => { w.sync(); if (!w.el.hidden) w.place(); });
  wm.onSwitch && wm.onSwitch(n);
  if (!target && !front()) changed();
}
export function moveTo(w, n) {
  if (w.ws === n) return;
  w.ws = n; w.sync(); if (w.el.hidden && wm.focused === w) w.blur(); else changed();
}
export const moveItems = (w, then) => [{ head: 'Move to workspace' }, ...Array.from({ length: wsCount() }, (_, i) => ({ label: 'Workspace ' + (i + 1), icon: 'spaces', on: w.ws === i, run: () => { moveTo(w, i); then && then(); } }))];
export function cycle(dir) {
  const v = wins.filter(w => w.ws === wm.ws).sort((a, b) => a.id - b.id); if (!v.length) return;
  const i = v.indexOf(wm.focused); v[(i + dir + v.length) % v.length].focus(true);
}
// Fewer workspaces than before: bring their windows along.
export function fitWorkspaces() { const max = wsCount() - 1; wins.forEach(w => { if (w.ws > max) w.ws = max; }); if (wm.ws > max) switchTo(max); else { wins.forEach(w => w.sync()); changed(); } }
export const dirtyWins = () => wins.filter(w => w.dirty && w.dirty());
export async function confirmDiscard(names) { return confirmBox('Close without saving?', `Unsaved changes in ${names} will be lost.`, 'Discard changes'); }
