// Compare two texts: side by side when there is room, one column on a phone.
import { h, fill, icon, ibtn, btn, menu, toast, guard, dialog, base, dir, empty, spinner, confirmBox, addIcons } from '../ui.js';
import { get, post } from '../api.js';
import { settings } from '../store.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder, refreshFiles } from './files.js';
import { diffLines, diffWords, ICONS } from './dev-diff.js';
addIcons(ICONS);
const KEEP = 3, FOLD = 9, MAX_ROWS = 4000, MAX_LINES = 40000;

// left and right are paths, or { name, text, set(text) } for text that is open in an editor.
export async function compare(win, params) {
  const S = { left: null, right: null }; let hunks = [], cur = -1, space = !!params.space, open = new Set(), undo = [];
  const heads = h('div', { class: 'cmp-h' }), body = h('div', { class: 'cmp', tabIndex: 0, role: 'region', 'aria-label': 'Differences' }), count = h('span', { class: 'grow', role: 'status' });
  const prevB = ibtn('up', 'Previous change', () => step(-1)), nextB = ibtn('down', 'Next change', () => step(1)), undoB = ibtn('undo', 'Undo copy', () => back());
  fill(win.body, h('div', { class: 'bar' }, count, prevB, nextB, undoB, ibtn('more', 'Compare menu', e => menu(e.currentTarget, items()))), heads, body);
  const other = s => s === 'left' ? 'right' : 'left', word = { left: 'left', right: 'right' };

  async function load(side, src) {
    if (typeof src !== 'string') { const t = src.text; return { name: src.name, lines: t.split('\n'), set: src.set, path: null, dirty: false, note: 'open in Code Studio' }; }
    const r = await get('/api/fs/read', { path: src });
    return { path: r.path, name: base(r.path), lines: r.text.split('\n'), etag: r.etag, eol: r.eol, encoding: r.encoding, writable: r.writable, dirty: false };
  }
  const pick = side => guard(async () => { const o = S[other(side)], p = await chooseFolder(`Choose the ${word[side]} file`, o && o.path ? dir(o.path) : '~', { files: true }); if (p) await put(side, p); })();
  async function put(side, src) { if (S[side] && S[side].dirty && !await confirmBox('Close this file without saving?', `The changes copied into “${S[side].name}” will be lost.`, 'Discard changes')) return; S[side] = await load(side, src); undo = []; open.clear(); cur = -1; work(); saveSession(); }
  function work() {
    const { left: l, right: r } = S;
    win.title(l && r ? `${l.name} and ${r.name}` : 'Compare'); hunks = [];
    if (l && r) { if (l.lines.length > MAX_LINES || r.lines.length > MAX_LINES) { draw(); return fill(body, empty('warn', 'These files are too long to compare here', `The limit is ${MAX_LINES.toLocaleString()} lines. In the Terminal, use: diff -u first second`)); } hunks = diffLines(l.lines, r.lines, space); }
    draw();
  }
  function draw() {
    const { left: l, right: r } = S, both = l && r;
    fill(heads, ['left', 'right'].map(side => { const s = S[side]; return h('div', { class: 'cmp-f ' + side }, h('button', { type: 'button', class: 'grow', title: s && s.path || '', onclick: () => pick(side) }, h('b', null, s ? (s.dirty ? '• ' : '') + s.name : `Choose the ${word[side]} file`), h('small', null, s ? s.note || dir(s.path) : 'Tap to browse')), s && s.dirty && btn(s.set ? 'Use in editor' : 'Save', () => save(side), { class: 'primary' })); }));
    prevB.disabled = nextB.disabled = !hunks.length; undoB.disabled = !undo.length;
    count.textContent = !both ? 'Choose two files' : hunks.length ? `${hunks.length} change${hunks.length === 1 ? '' : 's'}` : space ? 'Same, apart from spaces' : 'No differences';
    if (!both) return fill(body, empty('compare', 'Compare two files', 'Choose a file for each side. You can then copy single changes from one to the other.', btn('Left file', () => pick('left'), { class: l ? '' : 'primary' }), btn('Right file', () => pick('right'), { class: r || !l ? '' : 'primary' })));
    if (!hunks.length) return fill(body, empty('check', space ? 'Only spaces differ, if anything' : 'These are identical', `${l.lines.length.toLocaleString()} lines on each side.`));
    const out = [], wide = !win.el.classList.contains('narrow'), y = body.scrollTop; let rows = 0, i = 0, j = 0;
    const num = n => h('i', null, n == null ? '' : n + 1), cell = (n, t, c) => [num(n), h('span', { class: c }, t)];
    const same = (a, b) => { rows++; return wide ? h('div', { class: 'cr' }, cell(a, l.lines[a]), cell(b, r.lines[b])) : h('div', { class: 'cr' }, num(a), num(b), h('span', null, l.lines[a])); };
    const gap = (a1, first, last, key) => {
      const n = a1 - i, top = first ? 0 : KEEP, end = last ? 0 : KEEP;
      if (n <= FOLD || open.has(key)) { for (; i < a1 && rows < MAX_ROWS; i++, j++) out.push(same(i, j)); i = a1; return; }
      const a0 = i, b0 = j; for (; i < a0 + top; i++, j++) out.push(same(i, j));
      const hide = n - top - end; out.push(h('button', { type: 'button', class: 'cmp-more', onclick: () => { open.add(key); draw(); } }, `Show ${hide} unchanged line${hide === 1 ? '' : 's'}`));
      for (i = a1 - end, j = b0 + n - end; i < a1; i++, j++) out.push(same(i, j));
    };
    const marks = (p, c) => p ? p.map(([t, on]) => on ? h('mark', { class: c }, t) : t) : null;
    for (const [k, x] of hunks.entries()) {
      if (rows > MAX_ROWS) break;
      gap(x.a0, k === 0, false, k); j = x.b0;
      const n = Math.max(x.a1 - x.a0, x.b1 - x.b0), A = [], B = [];
      const side = to => btn(to === 'right' ? 'Copy to right' : 'Copy to left', () => copy(k, to), { class: 'mini', icon: to === 'right' ? 'fwd' : 'back' });
      out.push(h('div', { class: 'cmp-k', data: { k } }, h('b', null, `Change ${k + 1}`), side('left'), side('right')));
      for (let q = 0; q < n && rows < MAX_ROWS; q++) {
        const a = x.a0 + q < x.a1 ? x.a0 + q : null, b = x.b0 + q < x.b1 ? x.b0 + q : null, w = a != null && b != null && q < 400 ? diffWords(l.lines[a], r.lines[b]) : null; rows++;
        const L = a != null && (marks(w && w[0], 'x-del') || l.lines[a]), R = b != null && (marks(w && w[1], 'x-add') || r.lines[b]);
        if (wide) out.push(h('div', { class: 'cr' }, a != null ? cell(a, L, 'c-del') : cell(null, '', 'c-none'), b != null ? cell(b, R, 'c-add') : cell(null, '', 'c-none')));
        else { if (a != null) A.push(h('div', { class: 'cr c-del' }, num(a), num(null), h('span', { 'aria-label': 'Left: ' + l.lines[a] }, L))); if (b != null) B.push(h('div', { class: 'cr c-add' }, num(null), num(b), h('span', { 'aria-label': 'Right: ' + r.lines[b] }, R))); }
      }
      out.push(A, B); i = x.a1; j = x.b1;
    }
    if (rows < MAX_ROWS) gap(l.lines.length, false, true, 'end'); else out.push(h('p', { class: 'dim pad' }, 'Only the first part is shown. Copy or fix some of the changes above to see more.'));
    body.classList.toggle('wide', wide); body.style.fontSize = settings.codeSize - 1 + 'px'; fill(body, out); body.scrollTop = y; mark();
  }
  const mark = () => body.querySelectorAll('.cmp-k').forEach(e => e.classList.toggle('on', +e.dataset.k === cur));
  function step(d) { cur = cur < 0 && d < 0 ? hunks.length - 1 : (cur + d + hunks.length) % hunks.length; mark(); const e = body.querySelector(`.cmp-k[data-k="${cur}"]`); if (e) e.scrollIntoView({ block: 'start' }); count.textContent = `Change ${cur + 1} of ${hunks.length}`; }
  function copy(k, to) {
    const x = hunks[k], t = S[to]; if (t.writable === false) return toast(`“${t.name}” is read-only.`, 'warn');
    undo.push({ to, lines: t.lines, dirty: t.dirty }); if (undo.length > 100) undo.shift();
    t.lines = to === 'right' ? [...t.lines.slice(0, x.b0), ...S.left.lines.slice(x.a0, x.a1), ...t.lines.slice(x.b1)] : [...t.lines.slice(0, x.a0), ...S.right.lines.slice(x.b0, x.b1), ...t.lines.slice(x.a1)];
    t.dirty = true; cur = -1; open.clear(); work();
  }
  function back() { const u = undo.pop(); if (!u) return; Object.assign(S[u.to], { lines: u.lines, dirty: u.dirty }); work(); }
  const save = guard(async side => {
    const s = S[side], text = s.lines.join('\n'); if (!s.dirty) return true;
    if (s.set) { if (s.set(text) === false) throw Error('That tab is no longer open in Code Studio. Copy the change by hand.'); s.dirty = false; undo = []; draw(); toast('Changed in Code Studio, not saved yet'); return true; }
    try { const r = await post('/api/fs/write', { path: s.path, text, etag: s.etag, eol: s.eol, encoding: s.encoding }); s.etag = r.etag; s.encoding = r.encoding; }
    catch (e) {
      if (e.code !== 'changed' && e.code !== 'gone') throw e;
      const a = await dialog({ title: e.code === 'gone' ? 'This file is gone' : 'This file changed on disk', body: h('p', null, e.code === 'gone' ? `“${s.name}” was moved or deleted. Nothing was saved.` : `Something else changed “${s.name}” after it was opened here. Load it again to compare with the current version; the changes you copied will be lost.`), actions: [{ label: 'Cancel' }, e.code !== 'gone' && { label: 'Load it again', value: 'load', class: 'primary' }].filter(Boolean) });
      if (a === 'load') { s.dirty = false; await put(side, s.path); } return false;
    }
    s.dirty = false; undo = []; draw(); refreshFiles(dir(s.path)); toast(`Saved ${s.name}`, 'good'); return true;
  });
  const items = () => [{ label: 'Swap sides', icon: 'refresh', disabled: !S.left || !S.right, run: () => { [S.left, S.right] = [S.right, S.left]; undo = []; cur = -1; open.clear(); work(); saveSession(); } }, { label: 'Ignore spaces', icon: 'check', on: space, run: () => { space = !space; cur = -1; open.clear(); work(); } }, { label: 'Read both files again', icon: 'refresh', disabled: !S.left || !S.right, run: guard(async () => { for (const k of ['left', 'right']) if (S[k].path) await put(k, S[k].path); }) }, '-',
    ...['left', 'right'].flatMap(k => S[k] && S[k].path ? [{ label: `Edit ${S[k].name}`, icon: 'code', run: () => openApp('code', { path: S[k].path }) }] : [])];

  win.save = () => ({ left: S.left && S.left.path || undefined, right: S.right && S.right.path || undefined, space });
  win.dirty = () => ['left', 'right'].some(k => S[k] && S[k].dirty);
  win.savekey = async () => { for (const k of ['left', 'right']) if (S[k] && S[k].dirty) await save(k); };
  win.beforeClose = async () => { if (!win.dirty()) return true; const a = await dialog({ title: 'Save the copied changes?', body: h('p', null, ['left', 'right'].filter(k => S[k] && S[k].dirty).map(k => S[k].name).join(' and ') + ' changed.'), actions: [{ label: 'Don’t save', value: 'no' }, { label: 'Cancel' }, { label: 'Save', value: 'yes', class: 'primary' }] }); if (a === 'yes') { await win.savekey(); return !win.dirty(); } return a === 'no'; };
  win.onfocus = () => body.focus({ preventScroll: true });
  body.addEventListener('keydown', e => { if (e.key === 'n' || e.key === 'p') { e.preventDefault(); if (hunks.length) step(e.key === 'n' ? 1 : -1); } });
  let was = null; const ro = new ResizeObserver(() => { const n = win.body.clientWidth < 600; if (n !== was) { was = n; if (S.left && S.right) requestAnimationFrame(() => !win.closed && draw()); } }); ro.observe(win.body); win.cleanup.push(() => ro.disconnect());
  fill(body, spinner());
  for (const k of ['left', 'right']) if (params[k]) try { S[k] = await load(k, params[k]); } catch (e) { toast(e.message, 'bad'); }
  if (!win.closed) work();
}
