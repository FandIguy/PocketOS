// The Markdown editor shared by Documents and Notes: autosave, conflicts, drafts, versions,
// outline, tables, images, export and print. The app around it supplies the list of files.
import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, confirmBox, field, base, dir, join, ago, size, empty, spinner, coarse, debounce, keepFocus, copyText } from '../ui.js';
import { get, post, upload, rawUrl, download, link } from '../api.js';
import { settings, setSettings, onSettings, local } from '../store.js';
import { saveSession } from '../wm.js';
import { chooseFolder } from './files.js';
import * as C from './cm.js';
import { render, toHtml, norm } from './md.js';

// -- text helpers (no DOM, so they are easy to test)
export const bodyOf = text => text.replace(/^---[ \t]*\n(?=[\w-]+[ \t]*:)[\s\S]*?\n(?:---|\.\.\.)[ \t]*(?:\n|$)/, '');   // without the front matter
export function headings(text) {
  const out = [], skip = text.length - bodyOf(text).length, first = text.slice(0, skip).split('\n').length - 1; let fence = '', prev = '';
  text.split('\n').forEach((s, i) => {
    if (i < first) return; const f = s.match(/^ {0,3}(`{3,}|~{3,})/);
    if (fence) { if (f && f[1].startsWith(fence) && !s.trim().replaceAll(fence[0], '')) fence = ''; prev = ''; return; }
    if (f) { fence = f[1]; prev = ''; return; }
    const m = s.match(/^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$/), u = prev.trim() && !/^\s*([-*+>|]|\d+\.|#)/.test(prev) && s.match(/^ {0,3}(=+|-+)[ \t]*$/);
    if (m) out.push({ level: m[1].length, text: m[2], line: i + 1 }); else if (u) out.push({ level: u[1][0] === '=' ? 1 : 2, text: prev.trim(), line: i });
    prev = m || u ? '' : s;
  });
  return out;
}
export const countWords = text => (text.match(/[\p{L}\p{N}’'-]*[\p{L}\p{N}][\p{L}\p{N}’'-]*/gu) || []).length;
export const relPath = (folder, to) => { const a = folder.split('/').filter(Boolean), b = to.split('/').filter(Boolean); let i = 0; while (i < a.length && i < b.length - 1 && a[i] === b[i]) i++; return [...a.slice(i).map(() => '..'), ...b.slice(i)].join('/'); };
export const linkPath = p => encodeURI(p).replace(/[()#?]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase());

// Line differences: [' ' | '-' | '+', line]. Very different long texts are shown as one replaced block.
export function diffLines(from, to) {
  const a = from.split('\n'), b = to.split('\n'); let s = 0, e = 0;
  while (s < a.length && s < b.length && a[s] === b[s]) s++;
  while (e < a.length - s && e < b.length - s && a[a.length - 1 - e] === b[b.length - 1 - e]) e++;
  const x = a.slice(s, a.length - e), y = b.slice(s, b.length - e), n = x.length, m = y.length, out = a.slice(0, s).map(l => [' ', l]);
  if (n * m > 4e6) out.push(...x.map(l => ['-', l]), ...y.map(l => ['+', l]));
  else {
    const w = m + 1, L = new Uint16Array((n + 1) * w);
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i * w + j] = x[i] === y[j] ? L[(i + 1) * w + j + 1] + 1 : Math.max(L[(i + 1) * w + j], L[i * w + j + 1]);
    let i = 0, j = 0;
    while (i < n && j < m) if (x[i] === y[j]) { out.push([' ', x[i++]]); j++; } else if (L[(i + 1) * w + j] >= L[i * w + j + 1]) out.push(['-', x[i++]]); else out.push(['+', y[j++]]);
    while (i < n) out.push(['-', x[i++]]); while (j < m) out.push(['+', y[j++]]);
  }
  return out.concat(a.slice(a.length - e).map(l => [' ', l]));
}
export function diffView(from, to) {
  const d = diffLines(from, to), near = new Set(); d.forEach((x, i) => { if (x[0] !== ' ') for (let k = i - 2; k <= i + 2; k++) near.add(k); });
  if (!near.size) return h('p', { class: 'dim' }, 'No differences.');
  const rows = []; let gap = 0; const flush = () => { if (gap) rows.push(h('span', { class: 'gap-l' }, `${gap} unchanged line${gap === 1 ? '' : 's'}`)); gap = 0; };
  d.forEach((x, i) => { if (!near.has(i)) { gap++; return; } flush(); if (rows.length < 4000) rows.push(h('span', { class: x[0] === '-' ? 'was' : x[0] === '+' ? 'now' : '' }, x[0] + ' ' + x[1])); }); flush();
  return h('div', { class: 'rv-diff', tabIndex: 0 }, rows);
}

// Tables: cells is an array of rows, align one of '', 'l', 'c', 'r' per column.
const splitRow = s => { const t = s.trim().replace(/^\|/, '').replace(/(^|[^\\])\|$/, '$1'), out = ['']; for (let i = 0; i < t.length; i++) { if (t[i] === '\\' && i + 1 < t.length) out[out.length - 1] += t[i] + t[++i]; else if (t[i] === '|') out.push(''); else out[out.length - 1] += t[i]; } return out.map(c => c.trim()); };
const isRule = s => /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(s) && s.includes('-');
export function parseTable(lines) {
  if (lines.length < 2 || !lines[0].includes('|') || !isRule(lines[1])) return null;
  const align = splitRow(lines[1]).map(c => (/^:.*:$/.test(c) ? 'c' : /:$/.test(c) ? 'r' : /^:/.test(c) ? 'l' : '')), w = align.length;
  const fit = r => Array.from({ length: w }, (_, i) => r[i] ?? ''); return { align, cells: [fit(splitRow(lines[0])), ...lines.slice(2).map(l => fit(splitRow(l)))] };
}
export function formatTable({ align, cells }) {
  const len = s => [...s].length, W = align.map((_, i) => Math.max(3, ...cells.map(r => len(r[i])))), row = r => '| ' + r.map((c, i) => c + ' '.repeat(W[i] - len(c))).join(' | ') + ' |';
  return [row(cells[0]), '| ' + align.map((a, i) => (a === 'l' || a === 'c' ? ':' : '-') + '-'.repeat(W[i] - 2) + (a === 'r' || a === 'c' ? ':' : '-')).join(' | ') + ' |', ...cells.slice(1).map(row)];
}

// -- leaving the desktop: files and print
export function saveBlob(name, text, type) { const u = URL.createObjectURL(new Blob([text], { type })), a = h('a', { href: u, download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 20000); }
const PAGE = 'body{font:16px/1.6 system-ui,sans-serif;max-width:44rem;margin:2rem auto;padding:0 1rem;color:#1a2230;background:#fff}pre{background:#f2f4f7;padding:1rem;overflow:auto;border-radius:6px}code{font-family:ui-monospace,monospace;font-size:.9em}table{border-collapse:collapse}td,th{border:1px solid #cfd6df;padding:.4rem .7rem;text-align:left}img{max-width:100%}blockquote{margin:0;padding-left:1rem;border-left:3px solid #cfd6df}.note-end{margin:3rem 0;border:0;border-top:1px solid #cfd6df}';
const esc = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
export const htmlPage = (title, inner) => `<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${esc(title)}</title><style>${PAGE}</style></head><body>\n${inner}\n</body></html>\n`;
// Pictures next to the document go into the file itself, up to 15 MB together.
export async function embedImages(html, path) {
  const box = document.createElement('template'); box.innerHTML = html; let left = 15e6, missed = 0;   // html is already sanitised; a template runs and loads nothing
  for (const i of box.content.querySelectorAll('img')) {
    const s = i.getAttribute('src') || ''; if (!s || /^(https?:|data:)/i.test(s)) continue;
    let p; try { p = decodeURI(s); } catch { p = s; } p = p.startsWith('/') ? p : norm(dir(path) + '/' + p);
    try { const r = await fetch(rawUrl(p)); const b = r.ok && await r.blob(); if (!b || b.size > left || !/^image\//.test(b.type)) throw 0; left -= b.size; i.src = await new Promise((y, n) => { const f = new FileReader(); f.onload = () => y(f.result); f.onerror = n; f.readAsDataURL(b); }); } catch { missed++; i.replaceWith(`[${i.alt || base(p)}]`); }
  }
  return { html: box.innerHTML, missed };
}
export function plainText(html) {
  const box = document.createElement('template'); box.innerHTML = html;
  const inline = n => [...n.childNodes].map(c => c.nodeType === 3 ? c.data.replace(/\s+/g, ' ') : c.tagName === 'BR' ? '\n' : c.tagName === 'IMG' ? (c.alt ? `[${c.alt}]` : '') : c.tagName === 'INPUT' ? (c.checked || c.hasAttribute('checked') ? '[x] ' : '[ ] ') : c.tagName === 'A' && /^https?:/.test(c.getAttribute('href')) && c.textContent !== c.getAttribute('href') ? `${inline(c)} (${c.getAttribute('href')})` : c.nodeType === 1 ? inline(c) : '').join('');
  const BLOCK = /^(P|H\d|UL|OL|LI|PRE|BLOCKQUOTE|TABLE|HR|DIV|DETAILS)$/;
  const block = (n, pad) => { const out = []; let run = [];
    const end = () => { const t = run.map(x => x.nodeType === 3 ? x.data.replace(/\s+/g, ' ') : inline({ childNodes: [x] })).join('').trim(); if (t) out.push(pad + t.replace(/\n\s*/g, '\n' + pad)); run = []; };
    for (const c of n.childNodes) { if (c.nodeType !== 1 || !BLOCK.test(c.tagName)) { run.push(c); continue; } end();
      if (c.tagName === 'PRE') out.push(c.textContent.replace(/\n$/, '').split('\n').map(l => pad + '    ' + l).join('\n'));
      else if (c.tagName === 'HR') out.push(pad + '----------');
      else if (c.tagName === 'TABLE') out.push([...c.querySelectorAll('tr')].map(r => pad + [...r.children].map(x => inline(x).trim()).join('\t')).join('\n'));
      else if (/^[UO]L$/.test(c.tagName)) out.push([...c.children].map((li, i) => { const mark = c.tagName === 'OL' ? `${(+c.getAttribute('start') || 1) + i}. ` : '- ', t = block(li, pad + ' '.repeat(mark.length)); return pad + mark + t.slice(pad.length + mark.length); }).join('\n'));
      else if (/^(BLOCKQUOTE|DIV|DETAILS|LI)$/.test(c.tagName)) out.push(block(c, c.tagName === 'BLOCKQUOTE' ? pad + '  ' : pad));
      else { const t = inline(c).trim(); if (t) out.push(pad + t.replace(/\n\s*/g, '\n' + pad)); } }
    end(); return out.join(n.tagName === 'LI' ? '\n' : '\n\n'); };
  return block(box.content, '') + '\n';
}
// Prints one element on white paper. The page's own rules hide everything else while printing.
export async function printView(title, draw) {
  document.getElementById('print-root')?.remove(); const art = h('article', { class: 'print-md' }), root = h('div', { id: 'print-root', 'aria-hidden': 'true' }, art); draw(art); document.body.append(root);
  await Promise.race([Promise.all([...art.querySelectorAll('img')].map(i => i.decode().catch(() => {}))), new Promise(r => setTimeout(r, 5000))]);
  const was = document.title; document.title = title; document.body.classList.add('printing');
  const done = () => { removeEventListener('afterprint', done); document.title = was; document.body.classList.remove('printing'); };
  addEventListener('afterprint', done); setTimeout(() => document.addEventListener('pointerdown', done, { once: true }), 1500);   // iOS may not send afterprint
  window.print();
}

const KIND = { 'before-restore': 'Before a restore', restored: 'Restored', replaced: 'Replaced by “Keep mine”', outside: 'As found on disk' };
const day = t => { const d = new Date(t * 1000), n = new Date(), y = new Date(n.getFullYear(), n.getMonth(), n.getDate() - 1); return d.toDateString() === n.toDateString() ? 'Today' : d.toDateString() === y.toDateString() ? 'Yesterday' : d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric', ...(d.getFullYear() !== n.getFullYear() && { year: 'numeric' }) }); };
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/* o: view, home() for short paths, noun, blank (element for the empty state), panels [[id, label, draw(el)]],
   complete [CodeMirror sources], decorate(el) after the preview is drawn, onOpen, onSaved, onChange, onName. */
export function mdEditor(win, o = {}) {
  let d = null, view = o.view || (coarse() || innerWidth < 900 ? 'edit' : 'split'), panel = '', turn = 0, busy = null, words = 0;
  const host = h('div', { class: 'ed-host' }), pre = h('article', { class: 'md', tabIndex: 0, 'aria-label': 'Preview' }), pane = h('div', { class: 'panes' }, host, pre), stat = h('div', { class: 'foot' }), blank = h('div', { class: 'ed-empty' }, o.blank);
  const name = h('span', { class: 'doc-name' }), fmt = keepFocus(h('div', { class: 'fmt' })), side = h('aside', { class: 'ed-panel', hidden: true, 'aria-label': 'Outline and versions' });
  const vb = ibtn('eye', 'Edit, split or preview', () => setView(view === 'edit' ? (win.el.classList.contains('narrow') ? 'preview' : 'split') : view === 'split' ? 'preview' : 'edit'));
  const pb = ibtn('list', 'Outline and versions', () => showPanel(panel ? '' : E.lastPanel || PANELS[0][0]));
  const T = new C.Compartment(), ed = new C.EditorView({ parent: host });
  const text = () => ed.state.doc.toString(), narrow = () => win.el.classList.contains('narrow');
  const auto = debounce(() => { if (d && d.dirty && settings.docsAutosave && !d.conflict) save(true).catch(e => { if (e.code !== 'offline') fail(e); }); }, 1200);
  const off = link.on(s => { if (win.closed) off(); else if (s === 'online' && d && d.dirty) auto(); });   // what was typed while iSH was away
  const paint = () => { if (!d) return; render(pre, bodyOf(text()), d.path); o.decorate && o.decorate(pre); };
  const prev = debounce(() => { if (view !== 'edit') paint(); }, 160);
  const keep = () => d && d.dirty && local.set('draft.' + d.path, { text: text(), at: Date.now() }), draft = debounce(keep, 500);
  const late = debounce(() => { if (!d) return; words = countWords(bodyOf(text())); foot(); if (panel && panel !== 'history') drawPanel(); o.onChange && o.onChange(); }, 250);
  const mk = t => C.EditorState.create({ doc: t, extensions: [...(o.complete ? [C.autocompletion({ override: o.complete, icons: false })] : []), ...C.baseExt(), C.langExt('markdown'), C.EditorView.lineWrapping, C.keymap.of([{ key: 'Mod-b', run: () => (wrap('**'), true) }, { key: 'Mod-i', run: () => (wrap('_'), true) }, C.indentWithTab]), C.EditorView.contentAttributes.of({ autocapitalize: 'sentences', autocorrect: 'on', spellcheck: 'true' }), T.of(C.theme(settings.codeTheme, settings.codeSize + 1, 'var(--sans)')), C.EditorView.theme({ '.cm-content': { padding: '14px 16px 60px', maxWidth: '76ch', margin: '0 auto' } }), C.EditorView.updateListener.of(u => { if (!d || !u.docChanged) return; d.dirty = !u.state.doc.eq(d.saved); auto(); prev(); draft(); late(); foot(); })] });
  const show = r => { d = { path: r.path, etag: r.etag, eol: r.eol, encoding: r.encoding }; ed.setState(mk(r.text)); d.saved = ed.state.doc; d.dirty = false; words = countWords(bodyOf(r.text)); };

  async function open(path) {
    if (d && d.path === path) { o.onOpen && o.onOpen(d, true); return true; }
    const me = ++turn; if (!await settle()) return false;
    const r = await get('/api/fs/read', { path }); if (me !== turn) return false;
    if (!await settle() || me !== turn || win.closed) return false;   // anything typed while that loaded
    show(r); blank.hidden = true; pane.hidden = fmt.hidden = false; setView(view); chrome(); panel && drawPanel(); o.onOpen && o.onOpen(d); saveSession();
    if (!coarse() && !document.querySelector('#launcher input, dialog[open]')) ed.focus();   // not away from something opened meanwhile
    const x = d, dr = local.get('draft.' + r.path); if (dr && dr.text !== r.text) { const y = await dialog({ title: 'Recover unsaved changes?', body: h('p', null, `This document has edits from ${new Date(dr.at).toLocaleString()} that were not saved.`), actions: [{ label: 'Discard them', value: 'no' }, { label: 'Recover', value: 'yes', class: 'primary' }] }); if (y === 'yes' && d === x) swap(dr.text); else if (y === 'no') local.del('draft.' + r.path); }
    return true;
  }
  const swap = t => ed.dispatch({ changes: { from: 0, to: ed.state.doc.length, insert: t } });
  async function settle() {   // finish saving before leaving a document
    auto.cancel(); if (!d || !d.dirty) return true;
    if (settings.docsAutosave) return save(true).then(ok => ok || leave(), leave); return leave();
  }
  const leave = async () => { const a = await dialog({ title: `Save changes to “${base(d.path)}”?`, body: h('p', null, 'Your changes will be lost if you don’t save them.'), actions: [{ label: 'Don’t save', value: 'no' }, { label: 'Cancel' }, { label: 'Save', value: 'yes', class: 'primary' }] }); if (a === 'no') { local.del('draft.' + d.path); d.dirty = false; return true; } return a === 'yes' ? save() : false; };
  async function save(quiet) {
    if (!d) return false; while (busy) await busy.catch(() => {}); if (!d) return false; if (!d.dirty && !d.conflict) return true;
    const x = d, doc = ed.state.doc, body = { path: x.path, text: doc.toString(), etag: x.etag, eol: x.eol, encoding: x.encoding };
    const go = async () => {
      let r; try { r = await post('/api/docs/save', body); } catch (e) {
        if (e.code !== 'changed' && e.code !== 'gone') throw e; x.conflict = true; foot(); if (quiet) { toast('This document changed on disk. Autosave is paused; save to choose what to keep.', 'warn'); return false; }
        const compare = async () => { const now = await get('/api/fs/read', { path: x.path }); await dialog({ title: 'Disk version and yours', wide: true, body: [h('p', { class: 'dim' }, 'Lines with a minus are only on disk, lines with a plus only here.'), diffView(now.text, body.text)], actions: [{ label: 'Back', class: 'primary' }] }); return false; };
        const c = await dialog({ title: 'This document changed on disk', body: h('p', null, 'It was changed or moved outside this window after you opened it.'), actions: [{ label: 'Cancel' }, e.code === 'changed' && { label: 'Compare', run: compare }, e.code === 'changed' && { label: 'Load disk version', value: 'load' }, { label: 'Keep mine', value: 'force', class: 'danger' }].filter(Boolean) });
        if (c === 'load') { local.del('draft.' + x.path); x.dirty = false; if (d === x) await reload(); return false; } if (c !== 'force') return false; r = await post('/api/docs/save', { ...body, force: true });
      }
      x.etag = r.etag; x.encoding = r.encoding; x.saved = doc; x.conflict = false; x.dirty = x === d && !ed.state.doc.eq(doc); if (!x.dirty) local.del('draft.' + x.path); if (r.history === false && !x.warned) { x.warned = true; toast('Saved, but no earlier version could be kept. Storage may be full.', 'warn'); }
      foot(); if (panel === 'history') drawPanel(); o.onSaved && o.onSaved(x); if (!quiet) toast('Saved'); return true;
    };
    busy = go(); try { return await busy; } finally { busy = null; }
  }
  // Take the text from disk again, keeping the place in it. Never while there is unsaved text.
  async function reload() {
    const x = d; if (!x) return; const r = await get('/api/fs/read', { path: x.path }); if (d !== x || x.dirty) return;
    const y = ed.scrollDOM.scrollTop, at = Math.min(ed.state.selection.main.head, r.text.replace(/\r/g, '').length); show(r); ed.dispatch({ selection: { anchor: at } }); requestAnimationFrame(() => { ed.scrollDOM.scrollTop = y; }); view !== 'edit' && paint(); chrome(); panel && drawPanel(); o.onOpen && o.onOpen(d, true);
  }
  async function checkDisk() {   // something else, such as the terminal, may have written it
    const x = d; if (!x || busy || x.conflict || link.state !== 'online') return; const tag = x.etag;
    let s; try { s = await get('/api/fs/stat', { path: x.path }); } catch (e) { if (e.status !== 404 || d !== x || busy) return; s = {}; }
    if (d !== x || busy || x.etag !== tag || s.etag === tag) return;
    if (!x.dirty && s.etag) return reload();
    x.conflict = true; x.gone = !s.etag; foot(); toast(s.etag ? 'This document changed on disk while you were editing. Save to choose what to keep.' : 'This document was moved or deleted outside this window. Save to write it again.', 'warn');
  }
  // Runs fn while no save can happen, for example during a rename.
  async function exclusive(fn) { if (!await settle()) return; while (busy) await busy.catch(() => {}); busy = (async () => fn())(); try { return await busy; } finally { busy = null; } }
  const renamed = to => { if (!d) return; local.del('draft.' + d.path); d.path = to; if (d.dirty) keep(); chrome(); saveSession(); };
  const forget = () => { turn++; auto.cancel(); draft.cancel(); d = null; pane.hidden = fmt.hidden = true; blank.hidden = false; showPanel(''); chrome(); saveSession(); };

  function setView(v) { view = v; pane.dataset.view = v; vb.replaceChildren(icon(v === 'preview' ? 'docs' : 'eye', 19)); if (v !== 'edit') paint(); fmt.hidden = v === 'preview' || !d; saveSession(); }
  const editing = () => { if (view === 'preview') setView('edit'); };
  function put(t, from = ed.state.selection.main.from, to = ed.state.selection.main.to, at = from + t.length) { ed.dispatch({ changes: { from, to, insert: t }, selection: { anchor: at }, scrollIntoView: true }); ed.focus(); }
  function wrap(a, b = a) { const s = ed.state.selection.main, t = ed.state.sliceDoc(s.from, s.to); ed.dispatch({ changes: { from: s.from, to: s.to, insert: a + t + b }, selection: { anchor: s.from + a.length, head: s.from + a.length + t.length } }); ed.focus(); }
  function line(pfx) { const s = ed.state.selection.main, D = ed.state.doc, ch = []; for (let n = D.lineAt(s.from).number; n <= D.lineAt(s.to).number; n++) { const l = D.line(n), cur = l.text.match(/^(#{1,6} |- \[[ x]\] |[-*] |\d+\. |> )?/)[0]; ch.push({ from: l.from, to: l.from + cur.length, insert: cur === pfx ? '' : pfx }); } ed.dispatch({ changes: ch }); ed.focus(); }
  const block = t => { const D = ed.state.doc, l = D.lineAt(ed.state.selection.main.head), lead = l.text.trim() ? '\n\n' : l.number > 1 && D.line(l.number - 1).text.trim() ? '\n' : '', at = l.text.trim() ? l.to : l.from; put(lead + t + '\n', at, l.text.trim() ? at : l.to, at + lead.length + 2); };

  // -- tables
  function tableHere() {
    const D = ed.state.doc, here = D.lineAt(ed.state.selection.main.head); if (!here.text.includes('|')) return null; let a = here.number, b = a; while (a > 1 && D.line(a - 1).text.includes('|')) a--; while (b < D.lines && D.line(b + 1).text.includes('|')) b++;
    const lines = []; for (let n = a; n <= b; n++) lines.push(D.line(n).text); const t = parseTable(lines); if (!t) return null;
    const col = Math.max(0, splitRow(here.text.slice(0, ed.state.selection.main.head - here.from) + '\u0001').length - 1), i = here.number - a;
    return { t, from: D.line(a).from, to: D.line(b).to, row: i < 2 ? 0 : i - 1, col: Math.min(col, t.align.length - 1) };
  }
  function tableEdit(change) {
    const x = tableHere(); if (!x) return; const { t } = x; let at = change(t, x) || [x.row, x.col]; if (!t.align.length || !t.cells.length) return put('', x.from, x.to);
    const out = formatTable(t); at = [Math.min(at[0], t.cells.length - 1), Math.min(at[1], t.align.length - 1)]; const li = at[0] ? at[0] + 1 : 0; let p = x.from; for (let i = 0; i < li; i++) p += out[i].length + 1;
    let c = 0, k = 0; const s = out[li]; for (; k < s.length; k++) { if (s[k] === '\\') { k++; continue; } if (s[k] === '|' && c++ === at[1]) break; } put(out.join('\n'), x.from, x.to, p + k + 2);
  }
  const tableMenu = e => { const x = tableHere(); if (!x) return newTable();
    menu(e.currentTarget, [{ head: `Table, ${x.t.cells.length - 1} by ${x.t.align.length}` }, { label: 'Add row below', icon: 'plus', run: () => tableEdit((t, { row }) => { t.cells.splice(row + 1, 0, t.align.map(() => '')); return [row + 1, 0]; }) }, { label: 'Add column to the right', icon: 'plus', run: () => tableEdit((t, { row, col }) => { t.align.splice(col + 1, 0, ''); t.cells.forEach(r => r.splice(col + 1, 0, '')); return [row, col + 1]; }) },
      ...[['l', 'left'], ['c', 'centre'], ['r', 'right']].map(([k, l]) => ({ label: `Align column ${l}`, icon: 'list', on: (x.t.align[x.col] || 'l') === k, run: () => tableEdit((t, { col }) => { t.align[col] = k; }) })), { label: 'Tidy spacing', icon: 'check', run: () => tableEdit(() => {}) }, '-',
      { label: 'Delete row', icon: 'trash', disabled: !x.row, run: () => tableEdit((t, { row }) => { t.cells.splice(row, 1); }) }, { label: 'Delete column', icon: 'trash', disabled: x.t.align.length < 2, run: () => tableEdit((t, { col }) => { t.align.splice(col, 1); t.cells.forEach(r => r.splice(col, 1)); }) }]); };
  const newTable = async () => { const c = h('input', { type: 'number', min: 1, max: 12, value: 3, inputMode: 'numeric' }), r = h('input', { type: 'number', min: 1, max: 50, value: 3, inputMode: 'numeric' });
    const ok = await dialog({ title: 'Insert table', body: h('div', { class: 'row nowrap two' }, field('Columns', c), field('Rows', r)), actions: [{ label: 'Cancel' }, { label: 'Insert', class: 'primary', run: () => { const n = +c.value, m = +r.value; if (!(n >= 1 && n <= 12 && m >= 1 && m <= 50)) throw Error('Use 1 to 12 columns and 1 to 50 rows.'); return { n, m }; } }] });
    if (ok && ok.n) block(formatTable({ align: Array(ok.n).fill(''), cells: Array.from({ length: ok.m + 1 }, (_, i) => Array.from({ length: ok.n }, (_, k) => i ? '' : `Column ${k + 1}`)) }).join('\n')); };

  // -- pictures
  const IMG = /\.(png|jpe?g|gif|webp|svg|bmp)$/i, insertImage = p => { const alt = base(p).replace(/\.\w+$/, '').replace(/[[\]]/g, ''); put(`![${alt}](${linkPath(relPath(dir(d.path), p))})`); };
  const imgIn = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true, onchange: guard(async () => { const fs = [...imgIn.files], x = d; imgIn.value = ''; if (!fs.length || !x) return; const to = join(dir(x.path), 'images'); await post('/api/fs/mkdir', { path: to, parents: true }); for (const f of fs) { const r = await upload(to, f); if (d === x) insertImage(r.path); } }) });
  const imageMenu = e => menu(e.currentTarget, [{ label: 'From Files', icon: 'files', run: guard(async () => { const x = d, p = await chooseFolder('Insert picture', dir(d.path), { files: true }); if (!p || d !== x) return; if (!IMG.test(p)) throw Error('That is not a picture. Choose a PNG, JPEG, GIF, WebP or SVG file.'); insertImage(p); }) }, { label: 'From iPhone', icon: 'phone', run: () => imgIn.click() }]);

  // -- leaving as another format
  const title = () => base(d.path).replace(/\.\w+$/, ''), html = () => toHtml(bodyOf(o.forExport ? o.forExport(text()) : text()));
  const exports = at => menu(at, [{ label: 'Web page (HTML)', icon: 'download', run: guard(async () => { const r = await embedImages(html(), d.path); saveBlob(title() + '.html', htmlPage(title(), r.html), 'text/html'); if (r.missed) toast(`${r.missed} picture${r.missed === 1 ? '' : 's'} could not be included.`, 'warn'); }) }, { label: 'Markdown', icon: 'download', run: guard(async () => { if (d.dirty && !await save(true)) return; download(rawUrl(d.path, 1)); }) }, { label: 'Plain text', icon: 'download', run: () => saveBlob(title() + '.txt', plainText(html()), 'text/plain') }, { label: 'Print or save as PDF', icon: 'docs', run: guard(() => printView(title(), el => { render(el, bodyOf(o.forExport ? o.forExport(text()) : text()), d.path); })) }]);

  // -- side panel
  const PANELS = [...(o.panels || []), ['outline', 'Outline', drawOutline], ['history', 'Versions', drawHistory]];
  function showPanel(p) { panel = p; if (p) E.lastPanel = p; side.hidden = !p; pb.classList.toggle('on', !!p); if (p) drawPanel(); }
  const panelBody = h('div', { class: 'ed-pb' }); let drawn = '';
  function drawPanel() { if (!panel || !d) return; const P = PANELS.find(x => x[0] === panel); if (drawn !== panel || !side.firstChild) { drawn = panel; fill(side, h('div', { class: 'ed-ph' }, h('div', { class: 'seg grow' }, PANELS.map(([k, l]) => h('button', { type: 'button', class: k === panel ? 'on' : '', 'aria-pressed': k === panel, onclick: () => showPanel(k) }, l))), ibtn('close', 'Close panel', () => showPanel(''), { size: 16 })), panelBody); fill(panelBody, spinner()); } Promise.resolve(P[2](panelBody)).catch(e => fill(panelBody, h('p', { class: 'dim pad' }, e.message))); }
  function drawOutline(el) {
    const hs = headings(text()), top = Math.min(6, ...hs.map(x => x.level));
    fill(el, hs.length ? hs.map((x, i) => h('button', { type: 'button', class: 'ol', style: { paddingLeft: 10 + (x.level - top) * 14 + 'px' }, onclick: () => { if (narrow()) showPanel(''); goTo(x, i); } }, x.text.replace(/[*_`~]|\[([^\]]*)\]\([^)]*\)/g, '$1'))) : h('p', { class: 'dim pad' }, 'Headings appear here. Start a line with # to make one.'));
  }
  function goTo(x, i) { if (view !== 'preview') { const l = ed.state.doc.line(Math.min(x.line, ed.state.doc.lines)); ed.dispatch({ selection: { anchor: l.to }, effects: C.EditorView.scrollIntoView(l.from, { y: 'start', yMargin: 12 }) }); if (!coarse()) ed.focus(); } if (view !== 'edit') { const e = pre.querySelectorAll('h1,h2,h3,h4,h5,h6')[i]; if (e) pre.scrollTop += e.getBoundingClientRect().top - pre.getBoundingClientRect().top - 12; } }
  async function drawHistory(el) {
    const x = d, r = await get('/api/revisions', { path: x.path }); if (d !== x || panel !== 'history') return; let last = '';
    fill(el, r.items.length ? r.items.map(v => { const g = day(v.at), head = g !== last && h('h4', null, g); last = g; return [head, h('button', { type: 'button', class: 'rv', onclick: guard(() => showVersion(v)) }, h('span', null, clock(v.at), v.current && h('em', null, 'current')), h('small', null, [KIND[v.kind], size(v.size)].filter(Boolean).join(', ')))]; }) : h('p', { class: 'dim pad' }, 'Earlier versions appear here after the next change is saved.'),
      r.items.length > 0 && h('p', { class: 'dim pad' }, 'About one version per 5 minutes is kept for a day, then one per hour for a month, then one per day.'), r.items.length > 0 && btn('Delete this history', guard(async () => { if (!await confirmBox('Delete all earlier versions?', 'The document itself stays as it is. The stored versions are removed for good.', 'Delete versions')) return; await post('/api/revisions/clear', { path: x.path }); drawPanel(); }), { class: 'quiet' }));
  }
  async function showVersion(v) {
    const x = d, old = (await get('/api/revisions/text', { path: x.path, id: v.id })).text; if (d !== x) return;
    const box = h('div'), seg = h('div', { class: 'seg' }), tab = k => { fill(seg, [['diff', 'Changes since'], ['text', 'Text']].map(([i, l]) => h('button', { type: 'button', class: i === k ? 'on' : '', 'aria-pressed': i === k, onclick: () => tab(i) }, l))); fill(box, k === 'text' ? h('pre', { class: 'rv-text' }, old || 'Empty') : [h('p', { class: 'dim' }, 'Minus: only in this version. Plus: only in the current text.'), diffView(old, text())]); }; tab('diff');
    await dialog({ title: `${day(v.at)}, ${clock(v.at)}`, wide: true, body: [seg, box], actions: [{ label: 'Copy text', run: async () => { await copyText(old); return false; } }, { label: 'Close' }, { label: 'Restore this version', class: 'primary', run: async () => {
      if (!await save(true)) throw Error('Your current text could not be saved first, so nothing was restored. Close this and save.');
      const r = await post('/api/revisions/restore', { path: x.path, id: v.id, etag: x.etag }); if (d !== x) return true; x.etag = r.etag; await reload(); toast('Restored. The text from before is in the version list.', 'good'); } }] });
  }

  function foot() {
    if (!d) return fill(stat); const m = Math.max(1, Math.round(words / 220));
    fill(stat, h('span', { class: 'grow' }, o.where ? o.where(d.path) : dir(d.path)), h('span', null, `${words.toLocaleString()} word${words === 1 ? '' : 's'}${words > 100 ? `, ${m} min read` : ''}`), h('span', { class: 'ed-state' + (d.conflict ? ' warn' : '') }, d.conflict ? 'Changed on disk' : d.dirty ? (settings.docsAutosave ? 'Saving soon' : 'Not saved') : 'Saved'));
  }
  function chrome() { vb.disabled = pb.disabled = !d; o.onName && o.onName(d); foot(); }
  fill(fmt, [['H1', () => line('# '), 'Heading'], ['H2', () => line('## '), 'Subheading'], ['B', () => wrap('**'), 'Bold'], ['I', () => wrap('_'), 'Italic'], ['• List', () => line('- '), 'Bullet list'], ['1. List', () => line('1. '), 'Numbered list'], ['☐ Task', () => line('- [ ] '), 'Checklist'], ['> Quote', () => line('> '), 'Quote'], ...(o.buttons || []), ['Link', () => wrap('[', '](https://)'), 'Link'], ['Picture', imageMenu, 'Insert picture'], ['Table', tableMenu, 'Table'], ['Code', () => ed.state.selection.main.empty || !ed.state.sliceDoc(ed.state.selection.main.from, ed.state.selection.main.to).includes('\n') ? wrap('`') : wrap('```\n', '\n```'), 'Code'], ['Find', () => find(), 'Find and replace']].map(([l, f, n]) => h('button', { type: 'button', 'aria-label': n, title: n, onclick: f }, l)), h('button', { type: 'button', 'aria-label': 'Undo', onclick: () => C.undo(ed) }, icon('undo', 17)), h('button', { type: 'button', 'aria-label': 'Redo', onclick: () => C.redo(ed) }, icon('redo', 17)));
  const find = () => { editing(); C.openSearchPanel(ed); };
  const items = at => [{ label: 'Save', icon: 'save', key: '⌘S', disabled: !d, run: guard(() => save()) }, { label: 'Autosave', icon: 'clock', on: settings.docsAutosave, run: () => setSettings({ docsAutosave: !settings.docsAutosave }) }, { label: 'Find and replace', icon: 'search', key: '⌘F', disabled: !d, run: find }, { label: 'Versions', icon: 'undo', disabled: !d, run: () => showPanel('history') }, { label: 'Copy all text', icon: 'link', disabled: !d, run: () => copyText(text()) }, { label: 'Export or print', icon: 'download', disabled: !d, run: () => exports(at) }];
  const views = () => [['edit', 'Edit'], ['split', 'Side by side'], ['preview', 'Preview']].map(([k, l]) => ({ label: l, icon: 'eye', on: view === k, disabled: !d, run: () => setView(k) }));

  const vis = () => { if (document.hidden) { keep(); if (d && d.dirty && settings.docsAutosave && !d.conflict) save(true).catch(() => {}); } else checkDisk().catch(() => {}); };
  document.addEventListener('visibilitychange', vis); addEventListener('pagehide', keep);
  win.cleanup.push(() => ed.destroy(), () => { document.removeEventListener('visibilitychange', vis); removeEventListener('pagehide', keep); auto.cancel(); prev.cancel(); draft.cancel(); late.cancel(); }, onSettings(() => { ed.dispatch({ effects: T.reconfigure(C.theme(settings.codeTheme, settings.codeSize + 1, 'var(--sans)')) }); foot(); }));
  win.savekey = guard(() => save()); win.dirty = () => !!(d && d.dirty); win.beforeClose = settle; win.onfocus = () => { if (d && view !== 'preview' && (!side.contains(document.activeElement))) ed.focus(); };
  let seen = 0; const awake = () => { if (d && Date.now() - seen > 5000) { seen = Date.now(); checkDisk().catch(() => {}); } }; win.el.addEventListener('focusin', debounce(awake, 400));
  const E = { ed, blank, name, vb, pb, side, pre, col: h('div', { class: 'col' }, fmt, pane, blank, stat, imgIn), get d() { return d; }, get view() { return view; }, text, open, settle, save, reload, checkDisk, exclusive, renamed, forget, setView, wrap, put, insertBlock: block, items, views, exports, showPanel, drawPanel, chrome, goHeading: t => { const hs = headings(text()), i = hs.findIndex(x => x.text.trim().toLowerCase() === t.trim().toLowerCase()); if (i >= 0) goTo(hs[i], i); }, repaint: () => view !== 'edit' && paint(), focusEnd: () => { editing(); ed.dispatch({ selection: { anchor: ed.state.doc.length }, scrollIntoView: true }); ed.focus(); } };
  pane.hidden = fmt.hidden = true; return E;
}
