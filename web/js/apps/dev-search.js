// Search and replace across a folder.
import { h, fill, btn, ibtn, toast, guard, fail, icon, base, dir, spinner } from '../ui.js';
import { get, post } from '../api.js';
import { local } from '../store.js';
const WHY = { matches: 'Showing the first 2,000 matches. Narrow the search to see the rest.', files: 'Only the first 8,000 files were searched.', time: 'This took too long, so only part of the folder was searched. Narrow the search, or choose a smaller folder.', stopped: 'This pattern takes far too long on one of the files, so the search was stopped.' };

// o: root(), go(path, line, col, length), unsaved(paths) names of files with unsaved edits, changed(list) after files were rewritten, close()
export function searchPanel(o) {
  let res = null, off = new Set(), shut = new Set(), stale = false, ctl = null, undo = null, replacing = false, seq = 0; const was = local.get('find', {});
  const T = x => ({ autocapitalize: 'off', autocorrect: 'off', autocomplete: 'off', spellcheck: false, enterKeyHint: 'search', ...x });
  const q = h('input', T({ type: 'search', placeholder: 'Search in all files', 'aria-label': 'Search in all files', value: was.q || '' })), r = h('input', T({ placeholder: 'Replace with', 'aria-label': 'Replace with' }));
  const inc = h('input', T({ placeholder: 'All files', value: was.inc || '' })), exc = h('input', T({ placeholder: 'None', value: was.exc || '' }));
  const tog = (label, name, on) => { const b = h('button', { type: 'button', class: 'tgl' + (on ? ' on' : ''), title: name, 'aria-label': name, 'aria-pressed': !!on, onclick: () => { const v = !b.classList.contains('on'); b.classList.toggle('on', v); b.setAttribute('aria-pressed', v); old(); } }, label); return b; };
  const cs = tog('Aa', 'Match upper and lower case', was.cs), wd = tog('Word', 'Whole words only', was.wd), rx = tog('.*', 'Regular expression', was.rx), on = b => b.classList.contains('on');
  const goB = btn('Search', guard(() => find()), { class: 'primary' }), repB = btn('Replace', guard(() => replace())), undoB = btn('Undo replace', guard(() => back()), { icon: 'undo' }), status = h('p', { class: 'dim fs-s', role: 'status' }), out = h('div', { class: 'fs-o' });
  const mode = h('button', { type: 'button', class: 'tgl', 'aria-pressed': false, onclick: () => { replacing = !replacing; mode.classList.toggle('on', replacing); mode.setAttribute('aria-pressed', replacing); rRow.hidden = !replacing; old(replacing && on(rx)); draw(); if (replacing) r.focus(); } }, 'Replace');
  const rRow = h('div', { class: 'row nowrap', hidden: true }, r, repB);
  const el = h('section', { class: 'fs', hidden: true, 'aria-label': 'Search in files' }, h('div', { class: 'fs-h' }, h('div', { class: 'row nowrap' }, h('b', { class: 'grow' }, 'Search in files'), undoB, ibtn('close', 'Close search', () => o.close())), h('div', { class: 'row nowrap' }, q, goB), h('div', { class: 'row nowrap fs-t' }, cs, wd, rx, h('span', { class: 'grow' }), mode), rRow,
    h('details', { open: !!(was.inc || was.exc) }, h('summary', null, 'Choose files'), h('label', { class: 'field' }, h('span', null, 'Only in'), inc), h('label', { class: 'field' }, h('span', null, 'Leave out'), exc, h('small', null, 'Names, folders or patterns with commas between, such as *.py, src'))), status), out);
  undoB.hidden = true; status.textContent = 'Folders such as .git, node_modules and .venv are skipped.';
  for (const i of [q, r, inc, exc]) i.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); find().catch(fail); } });
  for (const i of [q, inc, exc]) i.addEventListener('input', () => old());
  r.addEventListener('input', () => { if (on(rx)) return old(); if (res) { for (const f of res.files) for (const m of f.matches) m[5] = r.value; draw(); } });
  const old = (y = true) => { if (y && res) { stale = true; buttons(); status.textContent = 'Search again to update these results.'; } };
  const params = () => ({ q: q.value, case: on(cs) ? 1 : null, word: on(wd) ? 1 : null, regex: on(rx) ? 1 : null });
  const key = (f, i) => f.path + '\0' + i, chosen = () => res ? res.files.map(f => ({ path: f.path, etag: f.etag, take: f.matches.map((_, i) => i).filter(i => !off.has(key(f, i))) })).filter(f => f.take.length) : [];
  function buttons() { const c = chosen(), n = c.reduce((a, f) => a + f.take.length, 0); repB.textContent = n ? `Replace ${n}` : 'Replace'; repB.disabled = !n || stale; }

  async function find() {
    const root = o.root(); if (!root) throw Error('Open a folder first.'); if (!q.value) { q.focus(); return; }
    local.set('find', { q: q.value, inc: inc.value, exc: exc.value, cs: on(cs), wd: on(wd), rx: on(rx) });
    if (ctl) ctl.abort(); ctl = new AbortController(); const me = ++seq; status.textContent = ''; fill(out, spinner('Searching')); repB.disabled = true;
    try { const x = await get('/api/dev/search', { path: root, ...params(), include: inc.value || null, exclude: exc.value || null, repl: replacing ? r.value : null }, { signal: ctl.signal }); if (me !== seq) return; res = x; res.q = params(); res.repl = r.value; off = new Set(); stale = false; shut = new Set(x.files.slice(30).map(f => f.path)); if (document.activeElement === q && matchMedia('(pointer: coarse)').matches) q.blur(); draw(); }
    catch (e) { if (me !== seq) return; res = null; fill(out); status.textContent = e.quiet ? '' : e.message; }
  }
  function draw() {
    buttons(); if (!res) return; const n = res.total, dirty = o.unsaved(res.files.map(f => f.path)), y = out.scrollTop;
    fill(status, n ? `${n.toLocaleString()} match${n === 1 ? '' : 'es'} in ${res.files.length} file${res.files.length === 1 ? '' : 's'}.` : `No matches${res.scanned != null ? ` in ${res.scanned.toLocaleString()} files` : ''}.`, res.partial && h('span', { class: 'warn' }, ' ' + WHY[res.partial]), res.big > 0 && ` ${res.big} file${res.big === 1 ? '' : 's'} over 1 MB skipped.`, dirty.length > 0 && h('span', { class: 'warn' }, ` Unsaved edits in ${dirty.slice(0, 3).join(', ')} are not searched.`));
    fill(out, res.files.map(f => {
      const c = shut.has(f.path), d = dir(f.rel), all = f.matches.every((_, i) => !off.has(key(f, i)));
      const box = replacing && h('input', { type: 'checkbox', checked: all, 'aria-label': 'Replace in ' + f.rel, onchange: e => { f.matches.forEach((_, i) => e.target.checked ? off.delete(key(f, i)) : off.add(key(f, i))); draw(); } });
      if (box && !all) box.indeterminate = f.matches.some((_, i) => !off.has(key(f, i)));
      return h('div', { class: 'fs-f' }, h('div', { class: 'fs-n' }, box, h('button', { type: 'button', class: 'grow', 'aria-expanded': !c, onclick: () => { c ? shut.delete(f.path) : shut.add(f.path); draw(); } }, icon(c ? 'fwd' : 'down', 15), h('b', null, base(f.rel)), h('small', { class: 'grow' }, d === '/' || !f.rel.includes('/') ? '' : d), h('small', null, f.matches.length + (f.more ? '+' : '')))),
        !c && f.matches.map((m, i) => h('div', { class: 'fs-m' }, replacing && h('input', { type: 'checkbox', checked: !off.has(key(f, i)), 'aria-label': `Replace on line ${m[0]}`, onchange: e => { e.target.checked ? off.delete(key(f, i)) : off.add(key(f, i)); draw(); } }),
          h('button', { type: 'button', class: 'grow', onclick: () => o.go(f.path, m[0], m[1], m[3].length) }, h('i', null, m[0]), h('span', null, m[2].trimStart(), replacing ? [h('del', null, m[3]), h('ins', null, m[5] ?? '')] : h('mark', null, m[3]), m[4])))));
    })); out.scrollTop = y;
  }
  async function replace() {
    const files = chosen(), dirty = o.unsaved(files.map(f => f.path)); if (!files.length) return;
    if (dirty.length) throw Error(`Save or close ${dirty.join(', ')} first, then search again.`);
    repB.disabled = true; let x;
    try { x = await post('/api/dev/replace', { path: res.root, ...res.q, case: !!res.q.case, word: !!res.q.word, regex: !!res.q.regex, repl: r.value, files }); } catch (e) { buttons(); throw e; }
    undo = x.undo; undoB.hidden = !undo; res = null; fill(out); await o.changed(x.done);
    status.textContent = `Replaced ${x.total} match${x.total === 1 ? '' : 'es'} in ${x.done.length} file${x.done.length === 1 ? '' : 's'}.`;
    if (x.skipped.length) fill(out, h('div', { class: 'pad' }, h('p', { class: 'warn' }, 'Not changed:'), h('ul', { class: 'bul' }, x.skipped.map(s => h('li', null, `${s.rel}: ${s.why}`)))));
    if (undo) toast(`Replaced ${x.total} in ${x.done.length} file${x.done.length === 1 ? '' : 's'}`, 'good', { action: 'Undo replace', run: guard(() => back()) });
  }
  async function back() {
    if (!undo) return; const x = await post('/api/dev/replace/undo', { id: undo }); if (!x.skipped.length) undo = null; undoB.hidden = !undo; res = null; fill(out); await o.changed(x.done);
    status.textContent = `Put back ${x.done.length} file${x.done.length === 1 ? '' : 's'}.` + (x.skipped.length ? ` Left alone: ${x.skipped.map(s => `${s.rel} (${s.why.toLowerCase().replace(/\.$/, '')})`).join(', ')}.` : '');
  }
  return { el, open(text) { el.hidden = false; if (text) { q.value = text; old(); } q.focus(); q.select(); }, find };
}
