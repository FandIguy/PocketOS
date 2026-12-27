import { h, fill, icon, ibtn, btn, menu, onContext, toast, guard, fail, dialog, copyText, coarse, base, keepFocus, confirmBox, spinner, check } from '../ui.js';
import { get, post, link, wsKey } from '../api.js';
import { settings, setSettings, onSettings } from '../store.js';
import { openApp, saveSession, wins } from '../wm.js';
import { Terminal, FitAddon } from '../../vendor/xt.js';

export const THEMES = {
  midnight: { name: 'Midnight', background: '#0b111c', foreground: '#dde6f2', cursor: '#5ccbf0', selectionBackground: '#2f5b7c', black: '#223047', red: '#f27d86', green: '#66d3a2', yellow: '#e6bd6a', blue: '#7aa7ff', magenta: '#c79bf2', cyan: '#5ccbf0', white: '#c6d2e2', brightBlack: '#6d809c', brightRed: '#ff9aa1', brightGreen: '#8be8bd', brightYellow: '#f4d48f', brightBlue: '#a1c1ff', brightMagenta: '#dcbcfb', brightCyan: '#8fdef8', brightWhite: '#ffffff' },
  carbon: { name: 'Carbon', background: '#17181a', foreground: '#d8d8d6', cursor: '#d8d8d6', selectionBackground: '#4a4d52', black: '#2b2d30', red: '#e0726f', green: '#93b56a', yellow: '#d9b160', blue: '#7ba3cc', magenta: '#b88bbd', cyan: '#71b5b1', white: '#d0d0cd', brightBlack: '#7b7e83', brightRed: '#f08f8c', brightGreen: '#aece86', brightYellow: '#ecc97e', brightBlue: '#9dbfe2', brightMagenta: '#d1a8d5', brightCyan: '#92cfcb', brightWhite: '#ffffff' },
  paper: { name: 'Paper', background: '#f6f7f9', foreground: '#1d2733', cursor: '#0b6fa4', selectionBackground: '#b9d7ea', black: '#1d2733', red: '#b3261e', green: '#19703c', yellow: '#805600', blue: '#1f58b8', magenta: '#8437a3', cyan: '#0a6b7c', white: '#5c6b7c', brightBlack: '#5c6b7c', brightRed: '#c9362d', brightGreen: '#20854a', brightYellow: '#946500', brightBlue: '#2c6ad3', brightMagenta: '#9a48bb', brightCyan: '#0f7f92', brightWhite: '#1d2733' },
  phosphor: { name: 'Phosphor', background: '#07110b', foreground: '#9af0b0', cursor: '#c6ffd4', selectionBackground: '#1f5a34', black: '#123020', red: '#f0b07a', green: '#7ff09c', yellow: '#dff08a', blue: '#7ad0d6', magenta: '#b8e0a0', cyan: '#8ff0d8', white: '#b8f5c8', brightBlack: '#5a9a6c', brightRed: '#ffc79a', brightGreen: '#a8ffbf', brightYellow: '#f0ffa8', brightBlue: '#a0e8ee', brightMagenta: '#d4f5c0', brightCyan: '#b8ffec', brightWhite: '#eafff0' },
};
const enc = new TextEncoder();

// One live shell and its screen. host is the element it fills; onstate runs when its title or connection changes.
export class Session {
  constructor(info, host, isNew, onstate) {
    Object.assign(this, { id: info.id, title: info.title || info.shell, host, onstate, pos: 0, dead: info.exit != null, fresh: isNew, fails: 0 });
    this.el = h('div', { class: 'xt' });
    this.term = new Terminal({ fontFamily: getComputedStyle(document.documentElement).getPropertyValue('--mono'), fontSize: settings.termSize, theme: THEMES[settings.termTheme] || THEMES.midnight, cursorBlink: true, scrollback: 4000, macOptionIsMeta: true, allowProposedApi: false, convertEol: false });
    this.fit = new FitAddon(); this.term.loadAddon(this.fit);
    host.append(this.el); this.term.open(this.el);
    const ta = this.term.textarea; ta.setAttribute('autocomplete', 'off'); ta.setAttribute('inputmode', 'text'); ta.setAttribute('aria-label', 'Terminal input');
    this.term.attachCustomKeyEventHandler(e => !(e.ctrlKey && e.altKey) && !(e.metaKey && e.key.toLowerCase() === 'k'));
    this.term.onData(d => { if (!this.replaying) this.send(this.applyCtrl(d)); });
    this.term.onBinary(d => this.raw(Uint8Array.from(d, c => c.charCodeAt(0))));
    this.term.onResize(s => this.sendSize(s));
    this.term.onTitleChange(t => { if (t) { this.title = t; onstate(); } });
    this.connect();
  }
  applyCtrl(d) {
    if (!this.ctrl || d.length !== 1) return d;
    this.ctrl = false; this.onstate();
    const c = d.toUpperCase().charCodeAt(0);
    return c >= 64 && c < 96 ? String.fromCharCode(c - 64) : d === ' ' ? '\0' : d;
  }
  connect() {
    if (this.closed || this.dead) return;
    if (this.fails >= 3 && link.state === 'online') return this.poll();
    const ws = this.ws = new WebSocket(`ws://${location.host}/api/term/ws?id=${this.id}&from=${this.pos}&k=${wsKey()}`);
    ws.binaryType = 'arraybuffer';
    // Output that is being replayed can contain terminal queries; answering them again would type junk into the shell.
    let first = !this.fresh; this.fresh = false;
    ws.onopen = () => { this.fails = 0; this.up = true; this.onstate(); this.sendSize(this.term); };
    ws.onmessage = m => {
      if (typeof m.data === 'string') return this.ended(JSON.parse(m.data).exit);
      const at = Number(new DataView(m.data).getBigUint64(0)), data = new Uint8Array(m.data, 8);
      this.feed(at, data, first); first = false;
    };
    ws.onclose = () => { if (ws !== this.ws) return; const was = this.up; this.up = false; this.onstate(); if (!was) this.fails++; this.again(); };
  }
  feed(at, data, replay) {
    if (at !== this.pos) this.term.reset();
    this.pos = at + data.length;
    if (replay) { this.replaying = true; this.term.write(data, () => { this.replaying = false; }); } else this.term.write(data);
  }
  again() { if (this.closed || this.dead) return; clearTimeout(this.t); this.t = setTimeout(() => this.check(), link.state === 'online' ? 400 : 1500); }
  async check() {
    if (link.state !== 'online') return this.again();
    try { const { items } = await get('/api/term/list'); if (!items.some(i => i.id === this.id)) return this.ended(null); } catch { return this.again(); }
    this.connect();
  }
  async poll() {   // plain-HTTP fallback
    this.polling = true; this.up = true; this.onstate();
    while (!this.closed && !this.dead) {
      try {
        const r = await get('/api/term/poll', { id: this.id, from: this.pos }), data = Uint8Array.from(atob(r.data), c => c.charCodeAt(0));
        if (data.length || r.at !== this.pos) this.feed(r.at, data, false); if (r.exit != null) return this.ended(r.exit);
      } catch (e) { if (e.code === 'no_term') return this.ended(null); await new Promise(f => setTimeout(f, 1500)); }
    }
  }
  raw(bytes) { if (this.ws && this.ws.readyState === 1) this.ws.send(bytes); }
  send(text) {
    if (this.dead) return;
    if (this.polling) { this.q = (this.q || Promise.resolve()).then(() => post('/api/term/input', { id: this.id, data: text })).catch(fail); return; }
    if (this.ws && this.ws.readyState === 1) for (let b = enc.encode(text), i = 0; i < b.length; i += 32768) this.ws.send(b.subarray(i, i + 32768));
    else toast('The terminal is reconnecting. That key was not sent.', 'warn');
  }
  sendSize({ cols, rows }) { if (this.polling) post('/api/term/input', { id: this.id, cols, rows }).catch(() => {}); else if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify({ cols, rows })); }
  ended(code) { if (this.dead) return; this.dead = true; this.code = code; this.term.write(`\r\n\x1b[2m${code == null ? 'This session ended when the backend restarted.' : 'Session ended (exit code ' + code + ').'} Open a new tab to continue.\x1b[0m\r\n`); this.onstate(); }
  resize() { if (this.el.clientWidth > 20 && this.el.clientHeight > 20) try { this.fit.fit(); } catch { /* not laid out yet */ } }
  text() { const b = this.term.buffer.active, out = []; for (let i = 0; i < b.length; i++) { const l = b.getLine(i), s = l.translateToString(true); if (l.isWrapped && out.length) out[out.length - 1] += s; else out.push(s); } return out.join('\n').trimEnd(); }
  dispose() { this.closed = true; clearTimeout(this.t); this.ws && this.ws.close(); this.term.dispose(); this.el.remove(); }
}

export const keysOn = () => settings.keybar === 'on' || (settings.keybar === 'auto' && coarse());
// The row of keys an on-screen keyboard lacks, sending to session s.
export function touchKeys(kb, s, redraw) {
  kb.hidden = !keysOn();
  const k = (label, seq, name) => h('button', { type: 'button', 'aria-label': name || label, onclick: () => { s && s.send(typeof seq === 'function' ? seq() : seq); } }, label);
  const arrow = c => () => '\x1b' + (s.term.modes.applicationCursorKeysMode ? 'O' : '[') + c;
  fill(kb, k('esc', '\x1b', 'Escape'), k('tab', '\t', 'Tab'), h('button', { type: 'button', class: s && s.ctrl ? 'on' : '', 'aria-pressed': !!(s && s.ctrl), onclick: () => { if (!s) return; s.ctrl = !s.ctrl; redraw(); s.term.focus(); } }, 'ctrl'), k('^C', '\x03', 'Control C'),
    k('↑', arrow('A'), 'Up'), k('↓', arrow('B'), 'Down'), k('←', arrow('D'), 'Left'), k('→', arrow('C'), 'Right'), ...['/', '-', '|', '~', '.', '*', '$', '&', '>', '"', "'"].map(c => k(c, c)), h('button', { type: 'button', onclick: () => s && pasteInto(s) }, 'paste'), k('^D', '\x04', 'Control D'), k('^Z', '\x1a', 'Control Z'));
}
export const pasteInto = guard(async s => { let t; try { t = await navigator.clipboard.readText(); } catch { const ta = h('textarea', { rows: 5, placeholder: 'Paste here' }); t = await dialog({ title: 'Paste into the terminal', body: ta, actions: [{ label: 'Cancel' }, { label: 'Paste', class: 'primary', run: () => ta.value }], onopen: () => ta.focus() }); } if (!t || t === true) return; if (/\n./.test(t.trim()) && !await confirmBox('Paste several lines?', 'Each line runs as soon as it is pasted, unless the program supports bracketed paste.', 'Paste', false)) return; s.term.paste(t); });
export const showOutput = s => { const sel = s.term.getSelection(), t = sel || s.text(); const ta = h('textarea', { rows: 12, readOnly: true, value: t }); dialog({ title: sel ? 'Selected text' : 'Terminal output', wide: true, body: ta, actions: [{ label: 'Close' }, { label: 'Copy all', class: 'primary', run: () => copyText(ta.value) }], onopen: () => { ta.scrollTop = ta.scrollHeight; } }); };

export async function terminal(win, params) {
  const sessions = []; let cur = null;
  const tabs = h('div', { class: 'tabs', role: 'tablist' }), host = h('div', { class: 'term-host' }, spinner('Starting a shell'));
  const bar = h('div', { class: 'bar' }, tabs, ibtn('plus', 'New terminal tab', guard(() => open({ cwd: '~' }))), ibtn('more', 'Terminal menu', guard(async e => { const b = e.currentTarget, l = link.state === 'online' ? (await get('/api/term/list')).items : []; menu(b, [...items(), ...others(l)]); })));
  const kb = keepFocus(h('div', { class: 'keybar' }));
  fill(win.body, bar, host, kb);

  const items = () => [
    { label: 'Copy output', icon: 'docs', run: copyBox }, { label: 'Paste', icon: 'download', run: paste }, '-',
    { label: 'Stop running program', icon: 'stop', run: guard(async () => { const r = await post('/api/term/kill', { id: cur.id }); toast(r.killed ? 'Stopping it' : 'Nothing is running'); }), disabled: !cur || cur.dead },
    { label: 'Clear screen', icon: 'refresh', run: () => { cur.term.clear(); cur.send('\x0c'); } }, { label: 'Reset terminal', icon: 'undo', run: () => { cur.term.reset(); cur.send('stty sane; clear\n'); } }, '-',
    { label: 'Show this folder in Files', icon: 'files', run: guard(async () => { const i = (await get('/api/term/list')).items.find(x => x.id === cur.id); if (!i || !i.cwd) throw Error('The current folder is not known.'); openApp('files', { path: i.cwd, fresh: true }); }) },
    { label: 'Larger text', icon: 'plus', run: () => setSettings({ termSize: Math.min(26, settings.termSize + 1) }) }, { label: 'Smaller text', icon: 'min', run: () => setSettings({ termSize: Math.max(8, settings.termSize - 1) }) },
    { label: 'Theme', icon: 'image', run: () => menu(bar.lastChild, Object.entries(THEMES).map(([id, t]) => ({ label: t.name, icon: 'image', on: settings.termTheme === id, run: () => setSettings({ termTheme: id }) }))) },
    { label: 'Touch keys', icon: 'phone', on: keysOn(), run: () => setSettings({ keybar: keysOn() ? 'off' : 'on' }) }];
  // Shells left running by a tab that Safari threw away can be picked up again.
  const others = l => { const mine = new Set(wins.filter(w => w.sessionIds).flatMap(w => w.sessionIds())), o = l.filter(i => i.exit == null && !mine.has(i.id)); return o.length ? ['-', { head: 'Running in the background' }, ...o.map(i => ({ label: (i.title || base(i.cwd || i.shell)) + (i.busy ? ' (busy)' : ''), icon: 'terminal', run: () => { if (!i.title) i.title = base(i.cwd || i.shell); attach(i, false); } })), { label: 'Close all of these', icon: 'close', danger: true, run: guard(async () => { for (const i of o) await post('/api/term/close', { id: i.id }); toast('Closed'); }) }] : []; };
  win.sessionIds = () => sessions.map(s => s.id);
  const paste = () => pasteInto(cur);
  const copyBox = () => showOutput(cur);

  const drawKeys = () => touchKeys(kb, cur, drawKeys);
  const draw = () => {
    if (win.closed) return;
    fill(tabs, sessions.map(s => { const t = h('div', { class: 'tab' + (s === cur ? ' on' : ''), role: 'tab', 'aria-selected': s === cur }, h('button', { type: 'button', class: 'tab-l', onclick: () => pick(s) }, h('i', { class: 'dot ' + (s.dead ? 'bad' : s.up ? 'ok' : 'wait') }), s.title), ibtn('close', 'Close tab', () => shut(s), { size: 14 })); return t; }));
    win.title(cur ? (sessions.length > 1 ? `Terminal (${sessions.length})` : 'Terminal: ' + cur.title) : 'Terminal'); drawKeys();
  };
  const pick = (s, focus = true) => { cur = s; sessions.forEach(x => { x.el.style.display = x === s ? '' : 'none'; }); draw(); if (s) { s.resize(); if (focus && !coarse()) s.term.focus(); } saveSession(); };
  const attach = (info, isNew) => { host.querySelector('.loading,.empty')?.remove(); const s = new Session(info, host, isNew, draw); sessions.push(s); pick(s); return s; };
  const open = async ({ cwd = '~', run, title } = {}) => {
    const probe = cur || { term: { cols: 80, rows: 24 } };
    const info = await post('/api/term/open', { cwd, run, title: title || (run ? run.split(/\s/)[0] : ''), cols: probe.term.cols, rows: probe.term.rows });
    if (win.closed) return post('/api/term/close', { id: info.id });
    if (!info.title) info.title = base(info.cwd || info.shell);
    return attach(info, true);
  };
  const none = () => { if (!sessions.length) fill(host, empty0()); };
  const empty0 = () => h('div', { class: 'empty' }, icon('terminal', 34), h('h3', null, 'No terminal open'), btn('New terminal', guard(() => open()), { class: 'primary' }));
  async function shut(s) {
    if (!s.dead && link.state === 'online') {
      const i = (await get('/api/term/list').catch(() => ({ items: [] }))).items.find(x => x.id === s.id);
      if (i && i.busy && !await confirmBox('Close this terminal?', 'A program is still running in it and will be stopped.', 'Close terminal')) return false;
      post('/api/term/close', { id: s.id }).catch(() => {});
    }
    s.dispose(); sessions.splice(sessions.indexOf(s), 1);
    if (s === cur) sessions.length ? pick(sessions[sessions.length - 1]) : (cur = null, draw(), win.closing || win.close(true)); else draw();
    return true;
  }
  win.save = () => ({ ids: sessions.filter(s => !s.dead).map(s => s.id), cur: cur && cur.id });
  win.receive = guard(p => open(p));
  win.tab = d => sessions.length && pick(sessions[(sessions.indexOf(cur) + d + sessions.length) % sessions.length]);
  win.onfocus = () => cur && cur.term.focus();
  win.beforeClose = async () => { win.closing = true; for (const s of [...sessions]) if (!await shut(s)) { win.closing = false; return false; } return true; };
  win.cleanup.push(() => sessions.forEach(s => s.dispose()), onSettings(p => { for (const s of sessions) { if ('termSize' in p) s.term.options.fontSize = settings.termSize; if ('termTheme' in p) s.term.options.theme = THEMES[settings.termTheme]; s.resize(); } if ('keybar' in p) drawKeys(); host.style.background = THEMES[settings.termTheme].background; }));
  host.style.background = (THEMES[settings.termTheme] || THEMES.midnight).background;
  new ResizeObserver(() => cur && cur.resize()).observe(host);
  onContext(host, at => cur && menu(at, items()));
  host.addEventListener('dragover', e => e.preventDefault());

  if (params.ids && params.ids.length) {
    const { items: live } = await get('/api/term/list');
    for (const id of params.ids) { const i = live.find(x => x.id === id); if (i && i.exit == null) { if (!i.title) i.title = base(i.cwd || i.shell); attach(i, false); } }
    const c = sessions.find(s => s.id === params.cur); if (c) pick(c, false);
    if (sessions.length) return;
  }
  try { await open(params.ids ? {} : params); } catch (e) { none(); throw e; }
}
