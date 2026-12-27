import { h, fill, icon, ibtn, btn, menu, onContext, toast, guard, fail, dialog, confirmBox, promptBox, base, dir, join, ext, shq, empty, spinner, coarse, mod, debounce, keepFocus, copyText, longNumber, addIcons } from '../ui.js';
import { get, post, link } from '../api.js';
import { settings, setSettings, onSettings, local } from '../store.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder, fileIcon, sortFiles, refreshFiles } from './files.js';
import * as C from './cm.js';
import { helpers, lib, snippetDialog, symbolDialog, guessIndent } from './dev-assist.js';
import { searchPanel } from './dev-search.js';
import { runConfig, runProject, runSettings, environments, prepare, line as shellLine, workFolder } from './dev-run.js';
import { parse as parseJson, write as writeJson } from './dev-json.js';
import { ICONS } from './dev-diff.js';

addIcons(ICONS);
export async function code(win, params) {
  const docs = []; let cur = null, root = params.root || null, open = new Set();
  const tree = h('nav', { class: 'side tree', 'aria-label': 'Files' }), tabs = h('div', { class: 'tabs', role: 'tablist' }), host = h('div', { class: 'ed-host' }), stat = h('div', { class: 'foot' }), kb = keepFocus(h('div', { class: 'keybar' })), closed = []; let term = null, inTerm = false;
  const col = h('div', { class: 'col' }, host, stat);
  const find = searchPanel({ root: () => root, close: () => showFind(false), unsaved: paths => docs.filter(d => d.dirty && paths.includes(d.path)).map(d => d.name), changed: async done => { for (const d of docs) if (done.some(x => x.path === d.path)) await freshen(d); refreshFiles(); },
    go: guard(async (path, line, c, n) => { const narrow = win.el.classList.contains('narrow'); if (narrow) showFind(false); await openFile(path, line, c, narrow ? 0 : n); }) });
  const showFind = (on, text) => { win.el.classList.toggle('find-on', on); find.el.hidden = !on; if (on) find.open(text); };
  const runB = ibtn('play', 'Run', guard(() => run())), saveB = ibtn('save', 'Save', guard(() => save(cur)));
  fill(win.body, h('div', { class: 'bar' }, ibtn('side', 'Show or hide files', () => { win.el.classList.toggle('side-off'); win.el.classList.toggle('side-on'); }), tabs, saveB, runB, ibtn('plus', 'New or open', e => menu(e.currentTarget, newItems())), ibtn('more', 'Editor menu', e => menu(e.currentTarget, items()))), h('div', { class: 'split' }, tree, find.el, col), kb);
  const L = new C.Compartment(), T = new C.Compartment(), W = new C.Compartment(), I = new C.Compartment(), A = new C.Compartment();
  // A file keeps the indentation it already has; new ones use the setting.
  const step = d => (d && d.indent) || { tab: false, size: settings.tabSize }, indent = d => [C.indentUnit.of(step(d).tab ? '\t' : ' '.repeat(step(d).size)), C.EditorState.tabSize.of(step(d).size)];
  const suggest = () => C.autocompletion({ activateOnTyping: settings.suggest ?? !coarse(), maxRenderedOptions: 60 });
  const box = h('div', { class: 'ed-box', hidden: true }), view = new C.EditorView({ parent: box }); host.append(box);
  const welcome = h('div', { class: 'ed-empty' }); host.append(welcome);
  const drafts = debounce(() => docs.forEach(d => d.dirty ? local.set('draft.' + (d.path || d.key), { text: textOf(d), at: Date.now(), name: d.name }) : d.offered || local.del('draft.' + (d.path || d.key))), 700);
  const auto = debounce(() => { if (settings.autosave) docs.filter(d => d.dirty && d.path && !d.conflict).forEach(d => save(d, true).catch(fail)); }, 1500);

  const off = link.on(s => { if (win.closed) off(); else if (s === 'online') auto(); });   // what was typed while iSH was away

  const assist = helpers(() => docs.map(d => (d === cur ? view.state : d.state).doc), () => cur ? cur.lang : 'text'); lib.load().catch(() => {});
  const stateOf = (text, lang) => C.EditorState.create({ doc: text, extensions: [C.lineNumbers(), C.foldGutter(), C.highlightActiveLine(), C.highlightActiveLineGutter(), A.of(suggest()), C.EditorState.languageData.of(() => assist), ...C.baseExt(), C.keymap.of([C.indentWithTab]), L.of(C.langExt(lang)), T.of(C.theme(settings.codeTheme, settings.codeSize)), W.of(settings.wrap ? C.EditorView.lineWrapping : []), I.of(indent()),
    C.EditorView.updateListener.of(u => { if (!cur) return; if (u.docChanged) { cur.dirty = cur.saved == null ? true : !u.state.doc.eq(cur.saved); drafts(); auto(); drawTabs(); } if (u.docChanged || u.selectionSet) drawStat(); })] });
  const textOf = d => (d === cur ? view.state : d.state).doc.toString();

  function show(d) {
    if (cur) { cur.state = view.state; cur.top = view.scrollDOM.scrollTop; }
    cur = d; welcome.hidden = !!d; box.hidden = !d; drawKeys();
    if (d) { view.setState(d.state); view.dispatch({ effects: [T.reconfigure(C.theme(settings.codeTheme, settings.codeSize)), W.reconfigure(settings.wrap ? C.EditorView.lineWrapping : []), I.reconfigure(indent(d)), A.reconfigure(suggest()), L.reconfigure(C.langExt(d.lang))] }); view.scrollDOM.scrollTop = d.top || 0; if (!coarse()) view.focus(); }
    else fill(welcome, empty('code', 'No file open', root ? 'Choose a file on the left, or start a new one.' : 'Open a folder to work on a project, or start with a single file.', btn('New file', () => fresh(), { icon: 'file' }), btn('Open folder', openRoot, { icon: 'folder', class: 'primary' })));
    drawTabs(); drawStat(); markTree(); saveSession();
  }
  function fresh(text = '', name = 'untitled') { const d = { key: 'new' + Date.now(), name, path: null, lang: C.langOf(name, text), saved: null, dirty: !!text, eol: '\n', encoding: 'utf-8' }; d.state = stateOf(text, d.lang); docs.push(d); show(d); return d; }
  async function openFile(path, line, c, n) {
    let d = docs.find(x => x.path === path);
    if (!d) {
      const r = await get('/api/fs/read', { path }); d = docs.find(x => x.path === r.path);
      if (!d) {
        const lang = C.langOf(base(r.path), r.text); d = { path: r.path, name: base(r.path), lang, etag: r.etag, eol: r.eol, mixed: r.mixed && r.eol === '\r\n', encoding: r.encoding, writable: r.writable, dirty: false, indent: guessIndent(r.text) };
        d.state = stateOf(r.text, lang); d.saved = d.state.doc; docs.push(d);
        const dr = local.get('draft.' + r.path); if (dr && dr.text !== r.text) offer(d, dr);
      }
    }
    if (d !== cur) show(d);
    if (line) goLine(line, c, n);
    if (win.el.classList.contains('narrow')) win.el.classList.remove('side-on');
    return d;
  }
  const offer = async (d, dr) => { d.offered = true; const y = await dialog({ title: 'Recover unsaved changes?', body: h('p', null, `“${d.name}” has edits from ${new Date(dr.at).toLocaleString()} that were never saved, probably because Safari reloaded the page.`), actions: [{ label: 'Discard them', value: 'no' }, { label: 'Recover', value: 'yes', class: 'primary' }] }); if (y) d.offered = false; if (y === 'no') return local.del('draft.' + d.path); if (y !== 'yes') return; if (d !== cur) show(d); view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: dr.text } }); };
  const goLine = (n, c = 1, len = 0) => { const l = view.state.doc.line(Math.max(1, Math.min(n, view.state.doc.lines))), a = Math.min(l.to, l.from + c - 1); view.dispatch({ selection: { anchor: a, head: Math.min(l.to, a + len) }, effects: C.EditorView.scrollIntoView(a, { y: 'center' }) }); if (!coarse()) view.focus(); };
  // Put other text into a tab without switching to it. saved: the text is what is on disk now.
  function setText(d, text, saved) { const st = d === cur ? view.state : d.state, tr = { changes: { from: 0, to: st.doc.length, insert: text } }; if (d === cur) view.dispatch(tr); else d.state = st.update(tr).state; const doc = (d === cur ? view.state : d.state).doc; if (saved) d.saved = doc; d.dirty = d.saved == null || !doc.eq(d.saved); drafts(); drawTabs(); drawStat(); }
  async function freshen(d) { if (d.dirty) { d.conflict = true; drawStat(); return; } const r = await get('/api/fs/read', { path: d.path }); setText(d, r.text, true); d.etag = r.etag; d.conflict = false; drawStat(); }

  async function save(d, quiet) {
    if (!d) return false;
    while (d.busy) await d.busy;
    if (d.path && !d.dirty && !d.conflict) return true;
    if (!d.path) return saveAs(d);
    let finish; d.busy = new Promise(r => { finish = r; });
    try {
      const doc = (d === cur ? view.state : d.state).doc, body = { path: d.path, text: doc.toString(), etag: d.etag, eol: d.eol, encoding: d.encoding }; let r;
      try { r = await post('/api/fs/write', body); }
      catch (e) {
        if (e.code !== 'changed' && e.code !== 'gone') throw e;
        d.conflict = true; if (quiet) { toast(`“${d.name}” changed on disk. Autosave is paused for it; save to choose what to keep.`, 'warn'); return false; }
        const c = await dialog({ title: e.code === 'gone' ? 'This file is gone' : 'This file changed on disk', body: h('p', null, e.code === 'gone' ? `“${d.name}” was moved or deleted after you opened it.` : `Something else changed “${d.name}” after you opened it. Saving now would replace that version.`), actions: [{ label: 'Cancel' }, { label: 'Save as copy', value: 'copy' }, e.code !== 'gone' && { label: 'Load disk version', value: 'load' }, { label: e.code === 'gone' ? 'Create it again' : 'Replace', value: 'force', class: 'danger' }].filter(Boolean) });
        if (c === 'load') { await reload(d); return false; } if (c === 'copy') return saveAs(d, true); if (c !== 'force') return false;
        r = await post('/api/fs/write', { ...body, force: true });
      }
      d.etag = r.etag; d.saved = doc; d.conflict = false; d.encoding = r.encoding; d.dirty = !(d === cur ? view.state : d.state).doc.eq(doc);
      if (!d.dirty) { d.offered = false; local.del('draft.' + d.path); } drawTabs(); drawStat(); if (!quiet) toast('Saved'); refreshFiles(dir(d.path)); return true;
    } finally { d.busy = null; finish(); }
  }
  async function saveAs(d) {
    const text = textOf(d), r = await chooseFolder('Save as', d.path ? dir(d.path) : root || '~', { ok: 'Save', name: d.path ? d.name : d.name === 'untitled' ? 'untitled.txt' : d.name, run: async p => { const taken = docs.find(x => x.path === p && x !== d); if (taken) throw Error('That file is open in another tab.'); return post('/api/fs/write', { path: p, text, create: true, eol: d.eol, encoding: d.encoding }); } });
    if (!r) return false;
    local.del('draft.' + (d.path || d.key)); Object.assign(d, { path: r.path, name: base(r.path), etag: r.etag, conflict: false, writable: true, lang: C.langOf(base(r.path), text) });
    if (d === cur) view.dispatch({ effects: L.reconfigure(C.langExt(d.lang)) });
    d.saved = (d === cur ? view.state : d.state).doc; d.dirty = false; drawTabs(); drawStat(); drawTree(); refreshFiles(); toast('Saved'); saveSession(); return true;
  }
  async function reload(d) { const r = await get('/api/fs/read', { path: d.path }); if (d !== cur) show(d); view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: r.text } }); d.saved = view.state.doc; d.etag = r.etag; d.dirty = d.conflict = false; local.del('draft.' + d.path); drawTabs(); drawStat(); }
  async function shut(d) {
    if (d.dirty) { if (d !== cur) show(d); const a = await dialog({ title: `Save changes to “${d.name}”?`, body: h('p', null, 'Your changes will be lost if you don’t save them.'), actions: [{ label: 'Don’t save', value: 'no' }, { label: 'Cancel' }, { label: 'Save', value: 'yes', class: 'primary' }] }); if (!a) return false; if (a === 'yes' && !await save(d)) return false; local.del('draft.' + (d.path || d.key)); }
    const i = docs.indexOf(d); d.dirty = false; docs.splice(i, 1); if (d.path) closed.push(d.path); if (d === cur) { cur = null; show(docs[Math.min(i, docs.length - 1)] || null); } else drawTabs(); return true;
  }

  // -- run
  const openTerm = o => term && term.visible ? term.run(o) : openApp('terminal', o);
  const inRoot = p => !!root && !!p && p.startsWith(root + '/');
  const saveAll = async () => { for (const d of docs) if (d.dirty && d.path && !d.conflict) if (!await save(d, true)) return false; return true; };
  // Runs the project when it has a run command, otherwise the file in front.
  async function run(onlyFile) {
    const c = root ? await runConfig(root).catch(() => null) : null;
    if (!onlyFile && root && !cur || !onlyFile && c && c.command) { if (await saveAll()) await runProject(root, base(root), openTerm); return; }
    if (!cur) return; if (cur.dirty || !cur.path) if (!await save(cur, !!cur.path)) return;
    const f = shq(cur.name), x = ext(cur.name), d = dir(cur.path);
    if (x === 'html' || x === 'htm' || (cur.lang === 'css' && root)) { const m = await import('./servers.js'); const r0 = inRoot(cur.path) ? root : d; return m.previewFolder(r0, base(r0), x.startsWith('htm') ? cur.path.slice(r0.length) : '/'); }
    if (cur.lang === 'markdown') return openApp('docs', { path: cur.path });
    const cmd = { python: 'python3 ' + f, shell: 'sh ' + f, javascript: 'node ' + f, lua: 'lua ' + f, ruby: 'ruby ' + f }[cur.lang];
    if (!cmd) return toast('There is no run command for this kind of file. Use the Terminal.', 'warn');
    await openTerm({ cwd: d, run: c && inRoot(cur.path) ? shellLine(c, cmd) : cmd, title: cur.name });
  }
  // -- terminal panel: its code loads the first time it is opened
  async function terminal() {
    if (!term) { const { termPanel } = await import('./dev-term.js'); if (term) return term; term = termPanel(win, async () => { const c = root ? await runConfig(root).catch(() => null) : null; return { cwd: c ? workFolder(c) : root || (cur && cur.path ? dir(cur.path) : '~'), run: c && prepare(c) || undefined }; }, () => { if (!term || !term.visible) inTerm = false; win.el.classList.toggle('term-on', !!term && term.visible); drawKeys(); }); stat.before(term.el); }
    return term;
  }
  const toggleTerm = guard(async () => { const t = await terminal(), was = t.visible; await t.toggle(); if (was && cur && !coarse()) view.focus(); });
  win.el.addEventListener('focusin', e => { const t = !!term && term.el.contains(e.target); if (t !== inTerm && (t || host.contains(e.target))) { inTerm = t; win.el.classList.toggle('term-focus', t); drawKeys(); } });
  // Only does what is certain to be harmless: JSON, or lines the person picked themselves.
  const format = () => {
    if (cur.lang !== 'json') { if (view.state.selection.main.empty) return toast('Select the lines to re-indent first.', 'warn'); C.indentSelection(view); return; }
    const src = view.state.doc.toString(), sel = view.state.selection.main.head;
    const { root: tree, error: at } = parseJson(src); if (at) { goLine(at.line, at.col); return toast(`Not valid JSON, line ${at.line}: ${at.message}`, 'bad'); }
    const t = writeJson(tree, step(cur).tab ? '\t' : step(cur).size) + '\n';   // keeps order, repeated names, and numbers exactly as written
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: t }, selection: { anchor: Math.min(sel, t.length) } }); toast('Formatted');
  };

  // -- file tree
  const openRoot = guard(async () => { const p = await chooseFolder('Open folder', root || '~', { ok: 'Open' }); if (p) await setRoot(p); });
  async function setRoot(p) { root = p; open = new Set(); await drawTree(); show(cur); }
  const kids = new Map();
  async function drawTree() {
    if (!root) return fill(tree, h('div', { class: 'tree-h' }, h('b', null, 'No folder open')), h('button', { type: 'button', onclick: openRoot }, icon('folder', 18), h('span', null, 'Open folder')));
    const load = async p => { try { const r = await get('/api/fs/list', { path: p }); if (p === root) root = r.path; kids.set(r.path, sortFiles(r.items.filter(i => settings.hidden || !i.name.startsWith('.') || /^\.(gitignore|env\.example|editorconfig)$/.test(i.name)))); } catch (e) { kids.set(p, []); if (p === root) { root = null; throw e; } } };
    await load(root); await Promise.all([...open].map(load));
    const node = (i, n) => { const b = h('button', { type: 'button', class: cur && cur.path === i.path ? 'on' : '', style: { paddingLeft: 10 + n * 14 + 'px' }, title: i.path, data: { p: i.path }, onclick: guard(async () => { if (!i.dir) return openFile(i.path); open.has(i.path) ? open.delete(i.path) : open.add(i.path); await drawTree(); }) }, icon(i.dir ? (open.has(i.path) ? 'down' : 'fwd') : fileIcon(i), 16), h('span', null, i.name)); onContext(b, at => menu(at, treeMenu(i))); return [b, i.dir && open.has(i.path) && (kids.get(i.path) || []).map(k => node(k, n + 1))]; };
    const y = tree.scrollTop;
    fill(tree, h('div', { class: 'tree-h' }, h('b', { title: root }, base(root)), ibtn('plus', 'New file here', () => newIn(root), { size: 16 }), ibtn('refresh', 'Refresh files', guard(drawTree), { size: 16 })), (kids.get(root) || []).map(i => node(i, 0)), !(kids.get(root) || []).length && h('p', { class: 'dim pad' }, 'This folder is empty.')); tree.scrollTop = y; saveSession();
  }
  const markTree = () => tree.querySelectorAll('[data-p]').forEach(b => b.classList.toggle('on', !!cur && b.dataset.p === cur.path));
  const newIn = async p => { const r = await promptBox('New file', { value: '', placeholder: 'main.py', hint: 'Use a slash to create it in a subfolder.', ok: 'Create', run: async v => { const f = join(p, v.replace(/^\/+/, '')); if (v.includes('/')) await post('/api/fs/mkdir', { path: dir(f), parents: true }); return post('/api/fs/write', { path: f, text: '', create: true }); } }); if (r) { if (p !== root) open.add(p); await drawTree(); await openFile(r.path).catch(fail); } };
  const treeMenu = i => [i.dir && { label: 'New file', icon: 'file', run: () => newIn(i.path) }, i.dir && { label: 'New folder', icon: 'folder', run: async () => { if (await promptBox('New folder', { ok: 'Create', run: v => post('/api/fs/mkdir', { path: join(i.path, v) }) })) { open.add(i.path); drawTree().catch(fail); } } },
    { label: 'Rename', icon: 'docs', run: async () => { const r = await promptBox('Rename', { value: i.name, stem: !i.dir, ok: 'Rename', run: v => post('/api/fs/move', { from: i.path, to: join(dir(i.path), v) }) }); if (r) { docs.forEach(d => { if (d.path && (d.path === i.path || d.path.startsWith(i.path + '/'))) { local.del('draft.' + d.path); d.path = r.path + d.path.slice(i.path.length); d.name = base(d.path); } }); drawTree().catch(fail); drawTabs(); drafts(); } } },
    { label: 'Copy path', icon: 'link', run: () => copyText(i.path) }, { label: 'Terminal here', icon: 'terminal', run: () => openApp('terminal', { cwd: i.dir ? i.path : dir(i.path) }) }, '-', { label: 'Move to trash', icon: 'trash', danger: true, run: guard(async () => { if (await confirmBox(`Move “${i.name}” to the trash?`, 'You can restore it from the trash in Files.', 'Move to trash')) { await post('/api/fs/trash', { path: i.path }); await drawTree(); refreshFiles(); } }) }];

  // -- chrome
  const newItems = () => [{ label: 'New file', icon: 'file', run: () => fresh() }, root && { label: 'New file in ' + base(root), icon: 'plus', run: () => newIn(root) }, { label: 'Open file', icon: 'folder', run: guard(async () => { const p = await chooseFolder('Open file', root || '~', { files: true }); if (p) await openFile(p); }) }, { label: 'Open folder', icon: 'folder', run: openRoot }, closed.length && { label: 'Reopen closed file', icon: 'undo', run: reopen }];
  const reopen = guard(async () => { while (closed.length) { const p = closed.pop(); if (!docs.some(d => d.path === p)) { await openFile(p); return; } } });
  const sub = l => menu(win.body.querySelector('.bar').lastChild, l);
  const items = () => [{ label: 'Save', icon: 'save', key: '⌘S', disabled: !cur, run: guard(() => save(cur)) }, { label: 'Save as', icon: 'save', key: '⇧⌘S', disabled: !cur, run: guard(() => saveAs(cur)) }, { label: 'Autosave', icon: 'clock', on: settings.autosave, run: () => setSettings({ autosave: !settings.autosave }) }, '-',
    { label: 'Search in files', icon: 'search', key: '⇧⌘H', disabled: !root, run: () => showFind(true, picked()) }, { label: 'Find and replace', icon: 'search', key: '⌘F', disabled: !cur, run: () => C.openSearchPanel(view) }, { label: 'Go to symbol', icon: 'list', key: '⇧⌘O', disabled: !cur, run: symbols }, { label: 'Go to line', icon: 'fwd', disabled: !cur, run: () => promptBox('Go to line', { label: 'Line number', ok: 'Go', run: v => { if (!+v) throw Error('Enter a number.'); goLine(+v); } }) }, '-',
    { label: 'Insert snippet', icon: 'plus', disabled: !cur, run: guard(() => snippetDialog(view, cur.lang)) }, { label: cur && cur.lang === 'json' ? 'Format JSON' : 'Re-indent selected lines', icon: 'code', key: '⇧⌘F', disabled: !cur, run: format }, { label: 'Comment lines', icon: 'docs', key: '⌘/', disabled: !cur, run: () => C.toggleComment(view) }, { label: 'Fold and indent', icon: 'down', disabled: !cur, run: () => sub(shape()) }, '-',
    { label: 'Compare with saved', icon: 'compare', disabled: !cur || !cur.path || !cur.dirty, run: () => compareSaved(cur) }, { label: 'Compare with a file', icon: 'compare', disabled: !cur || !cur.path, run: guard(async () => { const d = cur, p = await chooseFolder('Compare with', dir(d.path), { files: true }); if (p) openApp('compare', { left: d.path, right: p }); }) }, { label: 'Reload from disk', icon: 'refresh', disabled: !cur || !cur.path, run: guard(async () => { if (!cur.dirty || await confirmBox('Reload from disk?', 'Your unsaved changes will be lost.', 'Reload')) await reload(cur); }) }, '-',
    { label: term && term.visible ? 'Hide terminal' : 'Show terminal', icon: 'terminal', key: '⌃`', run: toggleTerm }, { label: 'Run this file', icon: 'play', disabled: !cur, run: guard(() => run(true)) }, { label: 'Run settings', icon: 'settings', disabled: !root, run: guard(() => runSettings(root)) }, { label: 'Python environments', icon: 'packages', disabled: !root, run: guard(() => environments(root)) }, '-',
    { label: 'Language', icon: 'code', disabled: !cur, run: () => sub(Object.entries(C.LANG_NAMES).map(([k, n]) => ({ label: n, icon: 'code', on: cur.lang === k, run: () => { cur.lang = k; view.dispatch({ effects: L.reconfigure(C.langExt(k)) }); drawStat(); } }))) }, { label: 'Theme', icon: 'image', run: () => sub(C.CODE_THEMES.map(([k, n]) => ({ label: n, icon: 'image', on: settings.codeTheme === k, run: () => setSettings({ codeTheme: k }) }))) },
    { label: 'Suggest while typing', icon: 'list', on: settings.suggest ?? !coarse(), run: () => setSettings({ suggest: !(settings.suggest ?? !coarse()) }) }, { label: 'Wrap long lines', icon: 'list', on: settings.wrap, run: () => setSettings({ wrap: !settings.wrap }) }, { label: 'Larger text', icon: 'plus', run: () => setSettings({ codeSize: Math.min(26, settings.codeSize + 1) }) }, { label: 'Smaller text', icon: 'min', run: () => setSettings({ codeSize: Math.max(9, settings.codeSize - 1) }) }];
  const picked = () => { if (!cur) return ''; const s = view.state.selection.main, t = view.state.sliceDoc(s.from, Math.min(s.to, s.from + 200)); return t.includes('\n') ? '' : t; };
  const symbols = () => symbolDialog(cur.lang, textOf(cur), view.state.doc.lineAt(view.state.selection.main.head).number, n => goLine(n));
  const compareSaved = d => openApp('compare', { left: d.path, right: { name: d.name, text: textOf(d), set: t => { if (!docs.includes(d)) return false; setText(d, t); } }, fresh: true });
  const setIndent = (tab, size) => { cur.indent = { tab, size }; view.dispatch({ effects: I.reconfigure(indent(cur)) }); drawStat(); };
  const convert = () => { const { tab, size } = step(cur), doc = view.state.doc, ch = []; for (let i = 1; i <= doc.lines; i++) { const l = doc.line(i), m = /^[ \t]+/.exec(l.text); if (!m) continue; let w = 0; for (const c of m[0]) w += c === '\t' ? size - w % size : 1; const t = tab ? '\t'.repeat(Math.floor(w / size)) + ' '.repeat(w % size) : ' '.repeat(w); if (t !== m[0]) ch.push({ from: l.from, to: l.from + m[0].length, insert: t }); } if (ch.length) view.dispatch({ changes: ch }); toast(ch.length ? `Changed ${ch.length} line${ch.length === 1 ? '' : 's'}` : 'Every line already uses that'); };
  const shape = () => { const s = step(cur); return [{ label: 'Fold at the cursor', icon: 'fwd', run: () => { if (!C.foldCode(view)) toast('There is nothing to fold on this line.', 'warn'); } }, { label: 'Unfold at the cursor', icon: 'down', run: () => C.unfoldCode(view) }, { label: 'Fold everything', icon: 'fwd', run: () => C.foldAll(view) }, { label: 'Unfold everything', icon: 'down', run: () => C.unfoldAll(view) }, '-', { head: 'Indentation of this file' }, ...[2, 4, 8].map(n => ({ label: `${n} spaces`, icon: 'list', on: !s.tab && s.size === n, run: () => setIndent(false, n) })), { label: 'Tabs', icon: 'list', on: s.tab, run: () => setIndent(true, s.size) }, { label: `Change all lines to ${s.tab ? 'tabs' : 'spaces'}`, icon: 'refresh', run: convert }]; };
  const tabMenu = d => [{ label: 'Close', icon: 'close', run: () => shut(d).catch(fail) }, { label: 'Close others', icon: 'close', disabled: docs.length < 2, run: guard(async () => { for (const x of docs.filter(x => x !== d)) if (!await shut(x)) break; if (docs.includes(d) && cur !== d) show(d); }) }, { label: 'Close all', icon: 'close', run: guard(async () => { for (const x of [...docs]) if (!await shut(x)) break; }) }, { label: 'Reopen closed file', icon: 'undo', disabled: !closed.length, run: reopen }, '-',
    { label: 'Copy path', icon: 'link', disabled: !d.path, run: () => copyText(d.path) }, inRoot(d.path) && { label: 'Copy path in project', icon: 'link', run: () => copyText(d.path.slice(root.length + 1)) }, { label: 'Show in Files', icon: 'files', disabled: !d.path, run: () => openApp('files', { path: dir(d.path), fresh: true }) }, { label: 'Compare with saved', icon: 'compare', disabled: !d.path || !d.dirty, run: () => compareSaved(d) }];
  function drawTabs() {
    fill(tabs, docs.map(d => { const t = h('div', { class: 'tab' + (d === cur ? ' on' : ''), role: 'tab', 'aria-selected': d === cur, title: d.path || 'Not saved yet' }, h('button', { type: 'button', class: 'tab-l', onclick: () => d !== cur && show(d) }, d.dirty && h('i', { class: 'dot dirty', title: 'Unsaved changes' }), d.name), ibtn('close', 'Close ' + d.name, () => shut(d).catch(fail), { size: 14 })); onContext(t, at => menu(at, tabMenu(d))); return t; }));
    const t = tabs.querySelector('.on'); if (t) { if (t.offsetLeft < tabs.scrollLeft || t.offsetLeft + t.offsetWidth > tabs.scrollLeft + tabs.clientWidth) tabs.scrollLeft = t.offsetLeft - 20; }
    saveB.disabled = !cur || !cur.dirty; runB.disabled = !cur && !root; win.title(cur ? (cur.dirty ? '• ' : '') + cur.name : 'Code Studio');
  }
  function drawStat() {
    const tools = [root && ibtn('search', 'Search in files', () => showFind(find.el.hidden, picked()), { size: 16 }), ibtn('terminal', 'Show or hide terminal', toggleTerm, { size: 16 })];
    if (!cur) return fill(stat, h('span', { class: 'grow' }, root ? root : ''), tools);
    const s = view.state.selection.main, l = view.state.doc.lineAt(s.head);
    fill(stat, h('span', null, `Line ${l.number}, column ${s.head - l.from + 1}`), s.from !== s.to && h('span', null, `${s.to - s.from} selected`), h('span', { class: 'grow' }), cur.writable === false && h('span', { class: 'warn' }, 'Read-only'), cur.conflict && h('span', { class: 'warn' }, 'Changed on disk'), cur.eol === '\r\n' && h('span', { class: cur.mixed ? 'warn' : '' }, cur.mixed ? 'Mixed line endings, saves as CRLF' : 'CRLF'), cur.encoding === 'latin-1' && h('span', null, 'Latin-1'), h('span', { class: 'wide-only' }, step(cur).tab ? 'Tabs' : `${step(cur).size} spaces`), h('span', null, C.LANG_NAMES[cur.lang] || cur.lang), h('span', null, cur.dirty ? (settings.autosave && cur.path ? 'Saving soon' : 'Not saved') : 'Saved'), tools);
  }
  const drawKeys = () => { if (inTerm && term && term.visible) { import('./terminal.js').then(m => { if (inTerm) m.touchKeys(kb, term.cur, drawKeys); }); return; } kb.hidden = !cur || !(settings.keybar === 'on' || (settings.keybar === 'auto' && coarse())); const put = (a, b = '') => () => { const s = view.state.selection.main; view.dispatch({ changes: { from: s.from, to: s.to, insert: a + view.state.sliceDoc(s.from, s.to) + b }, selection: { anchor: s.from + a.length, head: s.to + a.length } }); view.focus(); };
    const k = (l, f, n) => h('button', { type: 'button', 'aria-label': n || l, onclick: () => cur && f() }, l), mv = (d, u) => () => { const s = view.state.selection.main, r = view.state.doc; const l = r.lineAt(s.head); let p; if (u) { const t = l.number + d; if (t < 1 || t > r.lines) return; const n = r.line(t); p = Math.min(n.from + s.head - l.from, n.to); } else p = Math.max(0, Math.min(r.length, s.head + d)); view.dispatch({ selection: { anchor: p }, scrollIntoView: true }); };
    fill(kb, k('tab', () => { if (C.hasNextSnippetField(view.state)) return C.nextSnippetField(view); const s = view.state.selection.main; s.empty ? put(step(cur).tab ? '\t' : ' '.repeat(step(cur).size))() : C.indentWithTab.run(view); }, 'Tab'), h('button', { type: 'button', 'aria-label': 'Suggest words', onclick: () => { view.focus(); C.startCompletion(view); } }, icon('list', 17)), k('←', mv(-1), 'Left'), k('→', mv(1), 'Right'), k('↑', mv(-1, 1), 'Up'), k('↓', mv(1, 1), 'Down'), k('{ }', put('{', '}')), k('( )', put('(', ')')), k('[ ]', put('[', ']')), k('< >', put('<', '>')), k('" "', put('"', '"')), k("' '", put("'", "'")), ...['=', ':', ';', '/', '_', '#', '$', '&', '|', '`'].map(c => k(c, put(c))), h('button', { type: 'button', 'aria-label': 'Undo', onclick: () => C.undo(view) }, icon('undo', 17)), h('button', { type: 'button', 'aria-label': 'Redo', onclick: () => C.redo(view) }, icon('redo', 17))); };

  win.el.addEventListener('keydown', e => { if (!(e.metaKey || e.ctrlKey) || e.altKey) return; const k = e.key.toLowerCase(); if (k === 'f' && e.shiftKey && cur) { e.preventDefault(); format(); } else if (k === 'h' && e.shiftKey && root) { e.preventDefault(); showFind(true, picked()); } else if (k === 'o' && e.shiftKey && cur) { e.preventDefault(); symbols(); } else if (e.key === '`' && e.ctrlKey) { e.preventDefault(); e.stopPropagation(); toggleTerm(); } else if (k === 'enter' && (cur || root)) { e.preventDefault(); e.stopPropagation(); run().catch(fail); } }, true);
  win.save = () => ({ root, files: docs.filter(d => d.path).map(d => d.path), at: cur && cur.path, open: [...open], term: term && term.live().length ? { ids: term.live(), on: term.visible } : undefined });
  win.sessionIds = () => term ? term.ids() : [];
  win.savekey = guard(async shift => { if (cur) await (shift ? saveAs(cur) : save(cur)); });
  win.dirty = () => docs.some(d => d.dirty);
  win.tab = d => docs.length && show(docs[(docs.indexOf(cur) + d + docs.length) % docs.length]);
  win.onfocus = () => inTerm && term && term.cur ? term.cur.term.focus() : cur && view.focus();
  win.receive = guard(async p => { if (p.root && p.root !== root) await setRoot(p.root); if (p.path) await openFile(p.path, p.line); if (p.create) fresh(p.text, p.name); });
  win.beforeClose = async () => { for (const d of [...docs]) if (d.dirty && !await shut(d)) return false; return !term || term.shutAll(); };
  win.cleanup.push(() => view.destroy(), onSettings(p => { if (cur) view.dispatch({ effects: [T.reconfigure(C.theme(settings.codeTheme, settings.codeSize)), W.reconfigure(settings.wrap ? C.EditorView.lineWrapping : []), I.reconfigure(indent(cur)), A.reconfigure(suggest())] }); if ('keybar' in p) drawKeys(); if ('hidden' in p) drawTree().catch(fail); if (p.autosave) auto(); drawStat(); }));
  drawKeys(); if (params.open) open = new Set(params.open);
  show(null); await drawTree().catch(e => { drawTree(); fail(e); });
  if (!root) win.el.classList.add('side-off');
  try { for (const k of Object.keys(localStorage).filter(x => x.startsWith('pos.draft.new'))) { const d = local.get(k.slice(4)); local.del(k.slice(4)); if (d && d.text) fresh(d.text, d.name); } drafts(); } catch { /* storage unavailable */ }
  const lost = async () => { try { for (const k of Object.keys(localStorage).filter(x => x.startsWith('pos.draft./')).slice(0, 10)) { const p = k.slice(10); if (docs.some(d => d.path === p)) continue; const gone = await get('/api/fs/stat', { path: p }).then(() => false, e => e.status === 404); const d = gone && local.get(k.slice(4)); if (d && d.text) { fresh(d.text, base(p)); local.del(k.slice(4)); toast(`Recovered unsaved text from ${base(p)}, which was moved or deleted.`, 'warn'); } } } catch { /* storage unavailable */ } };
  for (const f of params.files || []) await openFile(f).catch(() => {});
  if (params.at) await openFile(params.at).catch(() => {}); if (params.path) await openFile(params.path, params.line); if (params.create) fresh(params.text, params.name);
  lost(); if (params.term) (await terminal()).restore(params.term.ids, params.term.on).catch(fail);
}
