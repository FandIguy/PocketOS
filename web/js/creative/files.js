// JSON and Markdown files that several people or programs may edit: autosave with an etag,
// conflicts shown instead of overwritten, and damaged files explained instead of replaced.
import { h, fill, btn, icon, dialog, base, dir, join, toast, debounce, guard, longNumber, fail } from '../ui.js';
import { get, post, link } from '../api.js';
import { local } from '../store.js';
import { openApp } from '../wm.js';

// Where JSON stops being valid, in every browser (Safari's own message has no position).
export function jsonProblem(text) {
  let i = 0, msg = null; const dup = [], depthMax = 400;
  const bad = m => { if (msg == null) msg = m; throw 0; }, ws = () => { while (' \t\n\r'.includes(text[i]) && i < text.length) i++; };
  const str = () => { const a = i++; while (text[i] !== '"') { if (i >= text.length || text[i] === '\n') { i = a; bad('This text has no closing quote.'); } if (text[i] === '\\') { if (text[i + 1] === 'u' ? !/^[0-9a-f]{4}$/i.test(text.substr(i + 2, 4)) : !/["\\/bfnrt]/.test(text[i + 1] || '')) bad('Unknown \\ escape.'); i++; } else if (text[i] < ' ') bad('Tabs inside text must be written as \\t.'); i++; } i++; return text.slice(a, i); };
  const val = d => {
    if (d > depthMax) bad('Nested too deeply.');
    ws(); const c = text[i];
    if (c === '{' || c === '[') {
      const end = c === '{' ? '}' : ']', keys = new Set(); i++; ws();
      if (text[i] === end) { i++; return; }
      for (;;) {
        ws(); if (text[i] === end) bad('There is a comma before this closing bracket. Remove the comma.');
        if (c === '{') { if (text[i] !== '"') bad('Expected a name in double quotes.'); const at = i, k = JSON.parse(str()); if (keys.has(k)) dup.push({ key: k, at }); keys.add(k); ws(); if (text[i] !== ':') bad('Expected a colon after the name.'); i++; }
        val(d + 1); ws();
        if (text[i] === ',') { i++; continue; } if (text[i] === end) { i++; return; }
        bad(i >= text.length ? `The file ends before a closing ${end}.` : `Expected a comma or ${end} here.`);
      }
    }
    if (c === '"') return void str();
    const m = /^(-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?|true|false|null)(?![\w.])/.exec(text.slice(i, i + 400));
    if (!m) bad(i >= text.length ? 'The file ends too early.' : 'Expected a value here.');
    i += m[0].length;
  };
  const at = p => { const l = text.slice(0, p).split('\n'); return { line: l.length, col: l[l.length - 1].length + 1, text: text.split('\n')[l.length - 1].slice(0, 160) }; };
  try { val(0); ws(); if (i < text.length) bad('There is extra text after the end.'); } catch (e) { if (msg == null) throw e; return { message: msg, ...at(i) }; }
  return dup.length ? { duplicate: true, message: `“${dup[0].key}” appears twice in the same group. Saving would lose one of them.`, ...at(dup[0].at) } : null;
}
export class Problem extends Error { constructor(path, p) { super(p.message); Object.assign(this, { path, line: p.line, col: p.col, snippet: p.text }); } }
export const problemBox = (e, retry) => e instanceof Problem ? h('div', { class: 'cr-problem', role: 'alert' }, h('h3', null, icon('warn', 19), `${base(e.path)} can’t be used yet`), h('p', null, e.line ? `Line ${e.line}, column ${e.col}: ` : '', e.message), e.snippet && h('pre', { class: 'cmd' }, e.snippet), h('p', { class: 'dim' }, 'The file has not been changed. Fix it in an editor, then try again.'),
  h('div', { class: 'row' }, btn('Open in Code Studio', () => openApp('code', { path: e.path }), { class: 'primary' }), btn('Try again', retry)))
  : h('div', { class: 'cr-problem', role: 'alert' }, h('h3', null, icon('warn', 19), 'This could not be opened'), h('p', null, e.message), h('div', { class: 'row' }, btn('Try again', retry)));

const open = new Set();
// One file being edited. `data` is the parsed JSON, or the text itself with {text:true}.
// Change data, then call touch(). It saves by itself; flush() saves now.
export class Doc {
  constructor(path, o = {}) { this.path = path; this.o = o; this.etag = null; this.state = 'saved'; this.subs = new Set(); this.indent = 2; this.auto = debounce(() => this.flush().catch(() => {}), o.delay || 900); this.draft = debounce(() => { if (this.dirty) local.set('creat.' + path, { text: this.text(), etag: this.etag }); }, 400); }
  text() { return this.o.text ? this.data : JSON.stringify(this.data, null, this.indent) + (this.tail ?? '\n'); }
  set(s) { this.state = s; this.subs.forEach(f => f(s, this)); }
  async load() {
    const r = await get('/api/creative/read', { path: this.path });
    if (r.missing) { if (!this.o.fresh) throw Error(`${base(this.path)} is no longer there.`); this.path = r.path; this.data = this.o.fresh(); this.conflict = false; this.dirty = false; this.etag = null; this.exists = false; this.recover(); open.add(this); return this; }
    this.data = this.parse(r.text); this.raw = r.text; this.exists = true; this.etag = r.etag; this.enc = r.encoding; this.eol = r.eol; this.path = r.path;
    this.writable = r.writable; this.dirty = false; this.conflict = false; this.set(r.writable ? 'saved' : 'readonly'); this.recover(); open.add(this);
    return this;
  }
  parse(text) {
    if (this.o.text) return text;
    const p = jsonProblem(text.replace(/^\ufeff/, '')); if (p) throw new Problem(this.path, p);
    if (longNumber(text)) throw new Problem(this.path, { message: 'It contains numbers with more than 15 digits, which a browser would round when saving. Edit it as text instead.' });
    const m = /\n([ \t]+)\S/.exec(text); this.indent = m ? (m[1][0] === '\t' ? '\t' : Math.min(m[1].length, 8)) : /\n/.test(text.trim()) ? 2 : text.trim().length > 60 ? 0 : 2; this.tail = /\n$/.test(text) || !text ? '\n' : '';
    const d = JSON.parse(text), why = this.o.check && this.o.check(d); if (why) throw new Problem(this.path, { message: why });
    return d;
  }
  recover() {   // text typed just before Safari threw the page away
    const k = 'creat.' + this.path, d = local.get(k); if (!d || typeof d.text !== 'string') return;
    local.del(k); if (d.text === this.raw) return;
    try { const v = this.parse(d.text); if (d.etag === this.etag) { this.data = v; toast(`Recovered unsaved changes to ${base(this.path)}`, 'good'); this.touch(); } else this.kept = d.text; } catch { this.kept = d.text; }
    if (this.kept) { const t = this.kept; toast(`${base(this.path)} changed on disk, and there are older unsaved changes too.`, 'warn', { ms: 20000, action: 'Save them as a copy', run: guard(() => this.copy(t)) }); }
  }
  touch() { this.dirty = true; this.rev = (this.rev || 0) + 1; this.draft(); if (this.conflict) return this.set('conflict'); this.set('waiting'); this.auto(); }
  flush() { this.auto.cancel(); return this.run = (this.run || Promise.resolve()).catch(() => {}).then(() => this.save()); }
  async save(force) {
    if (!this.dirty || (this.conflict && !force)) return;
    const rev = this.rev, text = this.text(), create = !this.exists; this.set('saving');
    try {
      if (create) await post('/api/fs/mkdir', { path: dir(this.path), parents: true });
      const r = await post('/api/fs/write', { path: this.path, text, encoding: this.enc, eol: this.eol, ...(force ? { force: true } : create ? { create: true } : { etag: this.etag }) });
      this.etag = r.etag; this.exists = true; this.raw = text; this.conflict = false;
      if (this.rev === rev) { this.dirty = false; this.draft.cancel(); local.del('creat.' + this.path); this.set('saved'); } else { this.set('waiting'); this.auto(); }
    } catch (e) {
      if (['changed', 'exists', 'gone'].includes(e.code)) { this.conflict = true; this.why = e.code; this.set('conflict'); this.ask(); } else this.set(e.code === 'offline' ? 'offline' : 'failed');
      e.message = `${base(this.path)}: ${e.message}`; if (!this.conflict && e.code !== 'offline') fail(e); throw e;
    }
  }
  async copy(text = this.text()) {
    const n = base(this.path), dot = n.lastIndexOf('.'), stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '');
    const p = join(dir(this.path), `${n.slice(0, dot)} (my copy ${stamp})${n.slice(dot)}`); await post('/api/fs/mkdir', { path: dir(p), parents: true }); await post('/api/fs/write', { path: p, text, create: true }); toast(`Saved ${base(p)}`, 'good'); return p;
  }
  async ask() {
    if (this.asking) return; this.asking = true;
    const gone = this.why === 'gone';
    const r = await dialog({ title: gone ? 'This file was moved or deleted' : 'This file changed on disk', body: [h('p', null, `${base(this.path)} ${gone ? 'is no longer where it was' : 'was changed by another program or window'} while you were editing. Nothing was overwritten.`), h('p', { class: 'dim' }, this.path)],
      actions: [{ label: 'Decide later', value: 'later' }, { label: 'Keep mine as a copy', value: 'copy' }, gone ? { label: 'Create it again', value: 'force', class: 'primary' } : { label: 'Use the version on disk', value: 'theirs', class: 'primary' }] });
    this.asking = false;
    try {
      if (r === 'copy') await this.copy();
      if (r === 'force') return await this.save(true);
      if (r === 'theirs' || (r === 'copy' && !gone)) { this.dirty = false; this.draft.cancel(); local.del('creat.' + this.path); await this.load(); this.o.onreload && this.o.onreload(this); }
    } catch (e) { fail(e); this.o.onreload && this.o.onreload(this, e); }
  }
  async close() { if (this.dirty && !this.conflict) await this.flush().catch(() => {}); open.delete(this); return !this.dirty; }
}
link.on(s => { if (s === 'online') open.forEach(d => { if (d.dirty && !d.conflict) d.flush().catch(() => {}); }); });

const SAY = { saved: 'Saved', waiting: 'Editing', saving: 'Saving', offline: 'Not saved: iSH is not answering', failed: 'Not saved', conflict: 'Changed on disk', readonly: 'Read-only file' };
// A small label showing whether the given documents are saved.
export function saveLabel(...docs) {
  const el = h('button', { type: 'button', class: 'cr-save', role: 'status' }), order = ['conflict', 'failed', 'offline', 'readonly', 'saving', 'waiting', 'saved'];
  const draw = () => { const s = order.find(o => docs.some(d => d.state === o)) || 'saved', d = docs.find(x => x.state === s); el.textContent = SAY[s]; el.dataset.s = s; el.title = s === 'saved' ? 'Every change is saved in iSH' : 'Tap to save now'; el.onclick = () => d && (d.conflict ? d.ask() : d.flush().catch(() => {})); };
  docs.forEach(d => d.subs.add(draw)); draw(); return el;
}
// Hooks a window up to its open documents.
export function bindDocs(win, docs) {
  win.dirty = () => docs().some(d => d.dirty); win.savekey = guard(async () => { for (const d of docs()) if (d.dirty) await d.flush(); toast('Saved', 'good'); });
  win.beforeClose = async () => {
    let ok = true; for (const d of docs()) if (!await d.close()) ok = false; if (ok) return true;
    const r = await dialog({ title: 'Some changes are not saved', body: h('p', null, 'They could not be written to iSH.'), actions: [{ label: 'Keep editing', value: false }, { label: 'Close and lose them', value: true, class: 'danger' }] });
    if (r) docs().forEach(d => { d.draft.cancel(); local.del('creat.' + d.path); }); return !!r;
  };
}
export const uid = () => Math.random().toString(36).slice(2, 8) + Date.now().toString(36).slice(-3);
export const slug = (s, d = 'untitled') => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60) || d;
export const str = v => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v);
export const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v);
export const arr = (o, k) => Array.isArray(o[k]) ? o[k] : o[k] = [];
export const mmss = s => { if (!isFinite(s) || s < 0) return ''; s = Math.round(s); const m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, '0'); return s >= 3600 ? `${Math.floor(s / 3600)}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}`; };
export const secs = t => { t = String(t).trim(); if (/^\d+(\.\d+)?$/.test(t)) return +t; const m = /^(?:(\d+):)?(\d{1,3}):(\d{1,2}(?:\.\d+)?)$/.exec(t); return m && +m[3] < 60 ? (+m[1] || 0) * 3600 + +m[2] * 60 + +m[3] : null; };
export const inp = (o = {}) => h('input', { autocomplete: 'off', spellcheck: false, ...o });
export const area = (o = {}) => h('textarea', { rows: 5, class: 'cr-text', ...o });
export const grow = t => { const f = () => { t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight + 2, 520) + 'px'; }; t.addEventListener('input', f); requestAnimationFrame(f); return t; };
export const note = (t, bad) => h('p', { class: 'note' + (bad ? ' bad' : ''), role: 'status' }, t);
export const say = (el, t, bad) => { el.textContent = t; el.className = 'note' + (bad ? ' bad' : ''); };
// Section buttons on the left (a strip on phones). items: [[id, label, icon, count]]
export function sections(nav, items, cur, go) {
  fill(nav, items.map(i => !i ? h('hr', { class: 'cr-hr' }) : h('button', { type: 'button', class: i[0] === cur ? 'on' : '', 'aria-current': i[0] === cur ? 'page' : null, onclick: () => go(i[0]) }, icon(i[2], 18), h('span', { class: 'grow' }, i[1]), i[3] != null && h('small', null, i[3]))));
  const on = nav.querySelector('.on'); on && on.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
export function autoscroll(page, keep) { if (!keep) page.scrollTop = 0; }
