// DOM helpers, icons, dialogs, menus, toasts.

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k === 'data') Object.assign(el.dataset, v);
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== 'list' && k !== 'form') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  add(el, kids);
  return el;
}
export function add(el, kids) {
  for (const c of [kids].flat(9)) if (c != null && c !== false) el.append(c.nodeType ? c : String(c));
  return el;
}
export const fill = (el, ...kids) => { el.replaceChildren(); return add(el, kids); };

// 24-unit stroke icons, drawn for this project.
const I = {
  logo: 'M4 5h16v11H4zM9 20h6M12 16v4M8 9l2 2-2 2M12.5 13H16',
  terminal: 'M3 5h18v14H3zM7 9.5l3 2.5-3 2.5M12.5 15H17', files: 'M3 6h6l2 2.5h10V19H3z', folder: 'M3 6h6l2 2.5h10V19H3z',
  code: 'M8.5 7 3.5 12l5 5M15.5 7l5 5-5 5M13.5 5l-3 14', docs: 'M6 3h8.5L19 7.5V21H6zM14 3v5h5M9 12.5h7M9 16.5h5',
  projects: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10.5h7V20h-7zM4 13.5h7V20H4z', servers: 'M3.5 4.5h17v6h-17zM3.5 13.5h17v6h-17zM7 7.5h.01M7 16.5h.01M11 7.5h6M11 16.5h6',
  git: 'M7 8.5v7M7 8.5a2.25 2.25 0 1 0 0-4.5 2.25 2.25 0 0 0 0 4.5ZM7 20a2.25 2.25 0 1 0 0-4.5A2.25 2.25 0 0 0 7 20ZM17 9.5A2.25 2.25 0 1 0 17 5a2.25 2.25 0 0 0 0 4.5ZM17 9.5c0 4-7 2.5-9.6 6',
  utils: 'M14.5 6.5a4 4 0 0 1 5-3.6l-2.6 2.6 1.6 1.6 2.6-2.6a4 4 0 0 1-5.3 4.9L8 17.2A2.3 2.3 0 1 1 4.8 14l7.8-7.8',
  packages: 'M12 3l8 4.3v9.4L12 21l-8-4.3V7.3zM4 7.3l8 4.4 8-4.4M12 11.7V21', settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 9.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM9 19.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z',
  tasks: 'M4 6.5l1.7 1.7L8.8 5M4 16.5l1.7 1.7L8.8 15M12 7h8M12 17h8', preview: 'M3 5h18v14H3zM3 9h18M6 7h.01M8.5 7h.01', trash: 'M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10 11v5M14 11v5',
  close: 'M6 6l12 12M18 6 6 18', min: 'M6 13h12', max: 'M6 6h12v12H6z', restore: 'M8.5 8.5V5H19v10.5h-3.5M5 8.5h10.5V19H5z', plus: 'M12 5v14M5 12h14', back: 'M14.5 6l-6 6 6 6', fwd: 'M9.5 6l6 6-6 6', up: 'M12 19V6M6.5 11.5 12 6l5.5 5.5',
  down: 'M6 9.5l6 6 6-6', search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM15.3 15.3 20 20', more: 'M5 12a.9.9 0 1 0 1.8 0 .9.9 0 1 0-1.8 0M11.1 12a.9.9 0 1 0 1.8 0 .9.9 0 1 0-1.8 0M17.2 12a.9.9 0 1 0 1.8 0 .9.9 0 1 0-1.8 0', refresh: 'M19 12a7 7 0 1 1-2.2-5.1M19.5 4v4h-4', upload: 'M12 16V5M7 9.5 12 4.5l5 5M4 19.5h16',
  download: 'M12 4.5v11M7 11l5 5 5-5M4 19.5h16', list: 'M4 6h16M4 12h16M4 18h16', grid: 'M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z', save: 'M4 4h12l4 4v12H4zM8 4v5h7V4M8 20v-6h8v6', play: 'M7 4.5v15l12-7.5z', stop: 'M6 6h12v12H6z',
  file: 'M6 3h8.5L19 7.5V21H6zM14 3v5h5', image: 'M4 4h16v16H4zM4 16l4.5-4.5L13 16l2.5-2.5L20 18M15.5 8.5h.01', eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12ZM12 14.7a2.7 2.7 0 1 0 0-5.4 2.7 2.7 0 0 0 0 5.4Z', side: 'M3.5 5h17v14h-17zM9.5 5v14',
  home: 'M4 11l8-7 8 7v9h-5.5v-6h-5v6H4z', phone: 'M7 3h10v18H7zM11 18h2', check: 'M5 12.5l4.5 4.5L19 7', bell: 'M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15zM10 20.5h4', key: 'M8 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 12h9M17.5 12v3.5', undo: 'M8 5 4 9l4 4M4 9h10a5.5 5.5 0 0 1 0 11H9', redo: 'M16 5l4 4-4 4M20 9H10a5.5 5.5 0 0 0 0 11h5',
  dashboard: 'M4 4h7v9H4zM13 4h7v5h-7zM13 11.5h7V20h-7zM4 15.5h7V20H4z', notes: 'M5 4h14v11l-5 5H5zM14 20v-5h5M8.5 8.5h7M8.5 12h4', compare: 'M4 4h6v16H4zM14 4h6v16h-6zM6.2 8.5h1.6M6.2 12h1.6M16.2 12h1.6M16.2 15.5h1.6',
  seclab: 'M12 3l7.5 2.8v5.4c0 4.6-3.1 7.9-7.5 9.8-4.4-1.9-7.5-5.2-7.5-9.8V5.8zM8.8 11.8l2.3 2.3 4.1-4.4', cases: 'M3.5 7.5h17V20h-17zM9 7.5V4h6v3.5M3.5 12.5h17M12 11v3', learn: 'M2.5 9 12 4.5 21.5 9 12 13.5zM6.5 11v5c3 2.4 8 2.4 11 0v-5M21.5 9v5.5',
  media: 'M7 3.5h13.5V17H7zM3.5 7v13.5H17M7 14l4-3.7 3 2.7 2.2-2 4.3 3.8M16.3 7.2h.01', music: 'M9 17.5V5.5l10.5-2v12M9 17.5a2.75 2.75 0 1 1-5.5 0 2.75 2.75 0 0 1 5.5 0ZM19.5 15.5a2.75 2.75 0 1 1-5.5 0 2.75 2.75 0 0 1 5.5 0Z', gamedev: 'M7.5 7h9a5 5 0 0 1 5 5.4l-.3 3.1a2.6 2.6 0 0 1-4.7 1.2L15 15H9l-1.5 1.7a2.6 2.6 0 0 1-4.7-1.2l-.3-3.1A5 5 0 0 1 7.5 7ZM8 9.8v3M6.5 11.3h3M15.5 12.5h.01M17.5 10.3h.01',
  appmgr: 'M4 4h6.5v6.5H4zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5zM16.8 3.5v7M13.3 7h7', monitor: 'M3 12.5h4l2.5-7 4.5 13 2.5-6H21', backup: 'M4 8.5V20h16V8.5M3 4h18v4.5H3zM12 11.5v5M9.7 14.3l2.3 2.3 2.3-2.3',
  sun: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 3v1.8M12 19.2V21M3 12h1.8M19.2 12H21M5.6 5.6l1.3 1.3M17.1 17.1l1.3 1.3M18.4 5.6l-1.3 1.3M6.9 17.1l-1.3 1.3', moon: 'M19.5 14.2A8 8 0 0 1 9.8 4.5a8 8 0 1 0 9.7 9.7Z', half: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 3.5v17M15 5v14M18 7.5v9', dnd: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM8 12h8',
  awake: 'M4 9.5h12.5V14a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM16.5 11H18a2.3 2.3 0 0 1 0 4.6h-1.8M8 3.5v2.8M12 3.5v2.8', type: 'M3.5 19 8.5 6l5 13M5.2 14.8h6.6M15 19l3-8 3 8M16.1 16.3h3.8', dock: 'M3.5 5h17v14h-17zM7 15.7h.01M10.4 15.7h.01M13.7 15.7h.01M17 15.7h.01M3.5 12.6h17', grip: 'M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01', edit: 'M4 20l1-4.5L16 4.5l3.5 3.5-11 11zM13.5 7l3.5 3.5', star: 'M12 3.8l2.5 5.3 5.8.7-4.3 4 1.1 5.7L12 16.7l-5.1 2.8L8 13.8l-4.3-4 5.8-.7z', calendar: 'M4 5.5h16V20H4zM4 10h16M8.5 3.5v4M15.5 3.5v4', spaces: 'M3.5 4.5h8v6.5h-8zM14 4.5h6.5v6.5H14zM3.5 13.5H10V20H3.5zM12.5 13.5h8V20h-8z',
  book: 'M4 4.5h6a2 2 0 0 1 2 2V20a2 2 0 0 0-2-1.5H4zM20 4.5h-6a2 2 0 0 0-2 2V20a2 2 0 0 1 2-1.5h6z', link: 'M10 14a4 4 0 0 0 5.7 0l3.1-3.1a4 4 0 0 0-5.7-5.7L12 6.3M14 10a4 4 0 0 0-5.7 0l-3.1 3.1a4 4 0 0 0 5.7 5.7l1.1-1.1', warn: 'M12 4 2.8 19.5h18.4zM12 10v4.5M12 17.2h.01', clock: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 7.5V12l3 2',
};
export const addIcons = more => Object.assign(I, more);
export function icon(name, size = 20) {
  if (name && name[0] === '/') return h('img', { src: name, width: size, height: size, alt: '', class: 'ic-img', draggable: false });   // an installed app's own icon
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', size); s.setAttribute('height', size); s.setAttribute('class', 'ic'); s.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', I[name] || I.file); s.append(p);
  return s;
}
export const btn = (label, onclick, opts = {}) => h('button', { type: 'button', class: 'btn ' + (opts.class || ''), title: opts.title, disabled: opts.disabled, onclick }, opts.icon && icon(opts.icon, 17), label);
export const ibtn = (name, label, onclick, opts = {}) => h('button', { type: 'button', class: 'ibtn ' + (opts.class || ''), title: label, 'aria-label': label, disabled: opts.disabled, onclick }, icon(name, opts.size || 19));
// Keeps the on-screen keyboard and text focus where they are.
export function keepFocus(el) { el.addEventListener('pointerdown', e => e.preventDefault()); el.addEventListener('mousedown', e => e.preventDefault()); return el; }

export const coarse = () => matchMedia('(pointer: coarse)').matches;
export const isMac = /Mac|iPhone|iPad/.test(navigator.platform);
export const mod = e => (isMac ? e.metaKey : e.ctrlKey) && !e.altKey;

export function size(n) {
  if (n == null) return '';
  if (n < 1000) return n + ' B';
  const u = ['KB', 'MB', 'GB', 'TB']; let i = -1;
  do { n /= 1000; i++; } while (n >= 999.5 && i < 3);
  return (n < 10 ? n.toFixed(1) : Math.round(n)) + ' ' + u[i];
}
export function ago(t) {
  const d = new Date(t * 1000), s = Date.now() / 1000 - t;
  if (s < 60 && s > -60) return 'just now';
  if (s < 3600 && s > 0) return Math.floor(s / 60) + ' min ago';
  if (d.toDateString() === new Date().toDateString()) return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', ...(d.getFullYear() !== new Date().getFullYear() && { year: 'numeric' }) });
}
export const base = p => p.slice(p.lastIndexOf('/') + 1) || '/';
export const dir = p => p.slice(0, p.lastIndexOf('/')) || '/';
export const join = (a, ...rest) => rest.reduce((x, y) => (x === '/' ? '' : x) + '/' + y, a);
export const ext = n => { const i = n.lastIndexOf('.'); return i > 0 ? n.slice(i + 1).toLowerCase() : ''; };
export const shq = s => { if (/[\x00-\x1f\x7f]/.test(s)) throw Error('That name contains control characters. Rename the file first.'); return /^[\w@%+=:,./-]+$/.test(s) ? s : "'" + s.replace(/'/g, "'\\''") + "'"; };
// JavaScript numbers hold about 15 digits; longer ones would be silently rounded.
export const longNumber = json => /-?\d[\d.]{15,}/.test(json.replace(/"(?:[^"\\]|\\.)*"/g, '""'));
export const debounce = (fn, ms) => { let t; const f = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; f.cancel = () => clearTimeout(t); return f; };

export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const t = h('textarea', { value: text, readOnly: true, style: { position: 'fixed', top: 0, opacity: 0 } });
    (document.querySelector('dialog[open]') || document.body).append(t); t.select(); t.setSelectionRange(0, text.length);
    const ok = document.execCommand('copy'); t.remove();
    if (!ok) return toast('Could not copy. Select the text and copy it by hand.', 'bad');
  }
  toast('Copied');
}

// -- toasts and the notification list
// Kept in the browser so they survive a reload. `quiet` marks confirmations the person has already seen on screen.
const MAX_NOTICES = 60;
const keep = { get(k, d) { try { return JSON.parse(localStorage.getItem('pos.' + k)) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem('pos.' + k, JSON.stringify(v)); } catch { /* kept in memory only */ } } };
const old = keep.get('notices', []);
export const notices = Array.isArray(old) ? old.filter(n => n && typeof n.text === 'string' && n.at > 0).slice(0, MAX_NOTICES) : [];
export const onNotice = new Set();
export const doNotDisturb = { on: false };   // follows settings.dnd; errors still show
let seen = keep.get('noticesSeen', 0);
const noticed = () => { keep.set('notices', notices); onNotice.forEach(f => f()); };
export const unread = () => notices.filter(n => !n.quiet && n.at > seen).length;
export const markSeen = () => { seen = Date.now() / 1000; keep.set('noticesSeen', seen); onNotice.forEach(f => f()); };
export const dropNotice = n => { if (n) { const i = notices.indexOf(n); if (i >= 0) notices.splice(i, 1); } else notices.length = 0; noticed(); };
function record(text, kind, quiet) {
  const now = Date.now() / 1000, same = notices[0];
  if (same && same.text === text && same.kind === kind) { same.count = (same.count || 1) + 1; same.at = now; if (!quiet) delete same.quiet; }
  else notices.unshift({ text, kind, at: now, ...(quiet && { quiet: true }) });
  notices.length = Math.min(notices.length, MAX_NOTICES); noticed();
}
export function toast(text, kind = '', opts = {}) {
  text = String(text);
  // Do not disturb: only errors, and messages that carry a button such as Undo, still appear.
  if (doNotDisturb.on && kind !== 'bad' && !opts.action) return record(text, kind, false);
  let box = document.getElementById('toasts');
  if (!box) document.body.append(box = h('div', { id: 'toasts', role: 'status', 'aria-live': 'polite' }));
  const el = h('div', { class: 'toast ' + kind }, h('span', null, text));
  const done = () => el.remove();
  if (opts.action) el.append(btn(opts.action, () => { done(); opts.run(); }, { class: 'quiet' }));
  el.append(ibtn('close', 'Dismiss', done, { size: 15 }));
  while (box.children.length > 2) box.firstChild.remove();
  box.append(el);
  setTimeout(done, opts.ms || (kind === 'bad' ? 8000 : opts.action ? 7000 : 2600));
  if (kind || opts.keep) record(text, kind, !opts.keep && kind !== 'bad' && kind !== 'warn');
}
export const fail = e => { console.error(e); if (e && !e.quiet) toast(e.message || String(e), 'bad'); };
export const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { fail(e); } };

// -- dialogs
export function dialog({ title, body, actions, wide, onopen }) {
  return new Promise(res => {
    const d = h('dialog', { class: 'dlg' + (wide ? ' wide' : ''), 'aria-label': title });
    let val = null;
    const close = v => { val = v; d.close(); };
    const form = h('form', { method: 'dialog', onsubmit: e => { e.preventDefault(); const p = d.querySelector('.btn.primary,.btn.danger'); if (p && !p.disabled) p.click(); } },
      h('h2', null, title), h('div', { class: 'dlg-body' }, typeof body === 'function' ? body(close) : body),
      actions && h('div', { class: 'dlg-actions' }, actions.map(a => {
        const b = h('button', { type: 'button', class: 'btn ' + (a.class || ''), onclick: async () => {
          if (!a.run) return close(a.value ?? null);
          b.disabled = true;
          try { const r = await a.run(); if (r !== false) close(r ?? a.value ?? true); }
          catch (e) { let m = d.querySelector('.dlg-err'); if (!m) d.querySelector('.dlg-actions').before(m = h('p', { class: 'dlg-err', role: 'alert' })); m.textContent = e.message; }
          b.disabled = false;
        } }, a.label);
        return b;
      })));
    d.append(form);
    d.addEventListener('close', () => { d.remove(); res(val); });
    d.addEventListener('pointerdown', e => { if (e.target === d) d.dataset.out = 1; else delete d.dataset.out; });
    d.addEventListener('click', e => { if (e.target === d && d.dataset.out) close(null); });
    d.addEventListener('keydown', e => e.stopPropagation());
    document.body.append(d); d.showModal(); onopen && onopen(d, close);
  });
}
export const confirmBox = (title, text, label = 'Continue', danger = true) =>
  dialog({ title, body: h('p', null, text), actions: [{ label: 'Cancel', value: false }, { label, value: true, class: danger ? 'danger' : 'primary' }] });
export function promptBox(title, { value = '', label = 'Name', ok = 'OK', run, hint, placeholder, stem } = {}) {
  const inp = h('input', { value, placeholder, autocomplete: 'off', autocapitalize: 'off', spellcheck: false });
  return dialog({
    title, body: [field(label, inp), hint && h('p', { class: 'dim' }, hint)],
    actions: [{ label: 'Cancel' }, { label: ok, class: 'primary', run: async () => { const v = inp.value.trim(); if (!v) throw Error('Enter a value first.'); return (run && await run(v)) || v; } }],
    onopen: () => { inp.focus(); const n = stem && value.lastIndexOf('.') > 0 ? value.lastIndexOf('.') : value.length; inp.setSelectionRange(0, n); },
  });
}
export const field = (label, input, hint) => h('label', { class: 'field' }, h('span', null, label), input, hint && h('small', null, hint));
export const check = (label, checked, onchange) => { const i = h('input', { type: 'checkbox', checked, onchange: e => onchange && onchange(e.target.checked) }); const l = h('label', { class: 'check' }, i, h('span', null, label)); l.input = i; return l; };
export const select = (opts, value, onchange) => { const s = h('select', { onchange: e => onchange && onchange(e.target.value) }, opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return h('option', { value: v }, l); })); s.value = value; return s; };

// -- menus
let openMenu = null;
export function closeMenu() { if (openMenu) { openMenu.remove(); openMenu = null; } }
export function menu(at, items) {
  closeMenu();
  items = items.filter(Boolean);
  const prev = document.activeElement;
  const m = h('div', { class: 'menu', role: 'menu' }, items.map(it => it === '-' ? h('hr') : it.head ? h('div', { class: 'menu-head' }, it.head) :
    h('button', { type: 'button', role: 'menuitem', class: it.danger ? 'danger' : '', disabled: it.disabled, onclick: () => { closeMenu(); it.run(); } },
      icon(it.icon || 'none', 17), h('span', null, it.label), it.on && icon('check', 15), it.key && h('kbd', null, it.key))));
  const wrap = h('div', { class: 'menu-wrap', onpointerdown: e => { if (e.target === wrap) { e.preventDefault(); closeMenu(); } }, oncontextmenu: e => e.preventDefault() }, m);
  m.addEventListener('keydown', e => {
    const b = [...m.querySelectorAll('button:not(:disabled)')], i = b.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') b[(i + 1) % b.length].focus(); else if (e.key === 'ArrowUp') b[(i - 1 + b.length) % b.length].focus();
    else if (e.key === 'Escape') { closeMenu(); prev && prev.focus && prev.focus(); } else return;
    e.preventDefault(); e.stopPropagation();
  });
  document.body.append(wrap); openMenu = wrap;
  const vv = visualViewport || { width: innerWidth, height: innerHeight, offsetTop: 0 };
  let x, y; const r = m.getBoundingClientRect();
  if (at.getBoundingClientRect) { const b = at.getBoundingClientRect(); x = b.right - r.width > 6 ? b.right - r.width : b.left; y = b.bottom + 4; if (y + r.height > vv.height - 6) y = b.top - r.height - 4; }
  else { x = at.x; y = at.y; }
  m.style.left = Math.max(6, Math.min(x, vv.width - r.width - 6)) + 'px';
  m.style.top = Math.max(6, Math.min(y, vv.height - r.height - 6)) + 'px';
  if (at.keyboard || !coarse()) m.querySelector('button') && m.querySelector('button').focus({ preventScroll: true });
}
// Right-click with a mouse, touch-and-hold with a finger.
// The innermost element wins; `when` lets a container ignore events from inside its windows.
export function onContext(el, fn, when = () => true) {
  let t, sx, sy, fired;
  el.addEventListener('contextmenu', e => { if (!when(e)) return; e.preventDefault(); e.stopPropagation(); if (!fired) fn({ x: e.clientX, y: e.clientY }, e); });
  el.addEventListener('touchstart', e => { fired = false; if (e.held || !when(e)) return; e.held = true; if (e.touches.length > 1) return clearTimeout(t); sx = e.touches[0].clientX; sy = e.touches[0].clientY; clearTimeout(t); t = setTimeout(() => { fired = true; fn({ x: sx, y: sy }, e); }, 480); }, { passive: true });
  el.addEventListener('touchmove', e => { const p = e.touches[0]; if (Math.hypot(p.clientX - sx, p.clientY - sy) > 9) clearTimeout(t); }, { passive: true });
  el.addEventListener('touchend', e => { clearTimeout(t); if (fired) { e.preventDefault(); setTimeout(() => { fired = false; }, 400); } });
  el.addEventListener('touchcancel', () => clearTimeout(t));
}
export const empty = (ic, title, text, ...actions) => h('div', { class: 'empty' }, icon(ic, 34), h('h3', null, title), text && h('p', null, text), actions.length > 0 && h('div', { class: 'row' }, actions));
export const spinner = text => h('div', { class: 'loading', role: 'status' }, h('i'), text || 'Loading');

// Reorder the children of `box` by dragging their `.grip` (or anything matching `handle`) with a finger or a mouse.
// Neighbours move around the dragged element, because moving the element itself would drop its pointer capture.
export function sortable(box, onend, handle = '.grip') {
  box.addEventListener('pointerdown', e => {
    const grip = e.target.closest(handle), el = grip && [...box.children].find(c => c.contains(grip));
    if (!el || e.button) return;
    if (e.pointerType === 'mouse') e.preventDefault();
    let x = e.clientX, y = e.clientY, moved = false, last = null;
    grip.setPointerCapture(e.pointerId);
    const place = () => { el.style.transform = ''; const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; };
    const c0 = place(), dx = c0.x - x, dy = c0.y - y;
    const move = m => {
      if (!moved && Math.hypot(m.clientX - x, m.clientY - y) < 5) return;
      if (!moved) { moved = true; el.classList.add('dragging'); }
      el.style.pointerEvents = 'none';
      const kids = [...box.children], over = kids.find(k => { if (k === el) return false; const r = k.getBoundingClientRect(); return m.clientX >= r.left && m.clientX <= r.right && m.clientY >= r.top && m.clientY <= r.bottom; });
      el.style.pointerEvents = '';
      if (!over) last = null;
      else if (over !== last) {
        last = over; const a = kids.indexOf(el), b = kids.indexOf(over);
        if (b > a) kids.slice(a + 1, b + 1).forEach(k => box.insertBefore(k, el)); else kids.slice(b, a).reverse().forEach(k => el.after(k));
      }
      const c = place(); el.style.transform = `translate(${m.clientX + dx - c.x}px,${m.clientY + dy - c.y}px)`;
    };
    const end = () => { grip.removeEventListener('pointermove', move); el.style.transform = ''; el.classList.remove('dragging'); if (!moved) return; const eat = s => { s.stopPropagation(); s.preventDefault(); }; el.addEventListener('click', eat, true); setTimeout(() => el.removeEventListener('click', eat, true), 60); onend([...box.children]); };
    grip.addEventListener('pointermove', move); grip.addEventListener('pointerup', end, { once: true }); grip.addEventListener('pointercancel', end, { once: true });
  });
}
