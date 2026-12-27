import { h, fill, icon, ibtn, btn, menu, onContext, toast, guard, fail, dialog, confirmBox, promptBox, size, ago, base, dir, join, ext, shq, copyText, empty, spinner, coarse, mod, check, select, field, addIcons, debounce } from '../ui.js';
import { get, post, wsKey, ApiError, rawUrl, download, link } from '../api.js';
import { settings, setSettings, onSettings, local } from '../store.js';
import { openApp, saveSession, wins, apps } from '../wm.js';
import { openers } from '../registry.js';
import { openPath, drawIcons } from '../shell.js';

addIcons({ star: 'M12 4l2.4 5.2 5.6.7-4.1 3.9 1.1 5.6-5-2.8-5 2.8 1.1-5.6L4 9.900l5.6-.700z', filter: 'M4 6h16M7 12h10M10 18h4', chart: 'M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6', box: 'M4 8h16v12H4zM3 4h18v4H3zM10 12h4' });
let clip = null;   // {op, paths}
const KIND = { folder: 'Folder', md: 'Markdown', txt: 'Text', html: 'HTML', css: 'CSS', js: 'JavaScript', json: 'JSON', py: 'Python', csv: 'CSV', xml: 'XML', log: 'Log', sh: 'Shell script', png: 'Image', jpg: 'Image', jpeg: 'Image', gif: 'Image', webp: 'Image', svg: 'SVG image', pdf: 'PDF', zip: 'Archive', gz: 'Archive', db: 'Database', mp3: 'Audio', wav: 'Audio', mp4: 'Video' };
const IC = { md: 'docs', txt: 'docs', html: 'code', css: 'code', js: 'code', mjs: 'code', ts: 'code', json: 'code', py: 'code', sh: 'terminal', png: 'image', jpg: 'image', jpeg: 'image', gif: 'image', webp: 'image', svg: 'image', zip: 'packages', gz: 'packages', tgz: 'packages' };
export const kind = f => f.dir ? 'Folder' : KIND[ext(f.name)] || (ext(f.name) ? ext(f.name).toUpperCase() + ' file' : 'File');
export const fileIcon = f => f.dir ? 'folder' : IC[ext(f.name)] || 'file';
export const refreshFiles = d => wins.filter(w => w.app === 'files' && w.reload && (!d || w.path === d)).forEach(w => w.reload());

// Wait for a background job in iSH. The backend holds each request until something changes, so this is not a tight loop.
export async function waitJob(id, onstep, stopped = () => false) {
  for (let miss = 0; ;) {
    if (stopped()) return null;
    let j; try { j = await get('/api/files/job', { id, wait: 1 }); miss = 0; } catch (e) { if (e.code !== 'offline' || miss++ > 40) throw e; await new Promise(r => setTimeout(r, 3000)); continue; }
    onstep && onstep(j); if (j.state === 'done') return j; if (j.state !== 'running') throw Object.assign(Error(j.error || 'It did not finish.'), { quiet: j.state === 'cancelled', job: j });
  }
}
export function jobView(start, title) {   // progress with a Cancel button, for inside a page or dialog
  const bar = h('i'), note = h('small', { class: 'jnote' }), stop = btn('Cancel', guard(async () => { stop.disabled = true; note.textContent = 'Stopping'; await post('/api/files/cancel', { id: start.id }); }));
  const el = h('div', { class: 'tjob', role: 'status' }, h('div', { class: 'row nowrap' }, h('b', { class: 'grow' }, title || start.title), stop), h('div', { class: 'jbar' }, bar), note);
  return { el, step: j => { const p = j.total ? Math.min(100, j.done / j.total * 100) : 0; bar.style.width = p + '%'; el.classList.toggle('unsure', !j.total); if (!stop.disabled) note.textContent = (j.total ? Math.floor(p) + '% ' : j.done ? j.done.toLocaleString() + ' items ' : '') + (j.note || ''); } };
}
// Start a job, show it in a dialog until it ends, and give back its result (null when it was cancelled).
export async function runJob(path, body, title) {
  const start = await post(path, body); let end, bad;
  await dialog({ title: title || start.title, body: close => { const v = jobView(start, ''); waitJob(start.id, v.step).then(j => { end = j; }, e => { bad = e; }).finally(() => close(true)); return v.el; }, onopen: d => { d.addEventListener('cancel', e => { if (!end && !bad) e.preventDefault(); }); d.addEventListener('pointerdown', e => { if (e.target === d) e.stopImmediatePropagation(); }, true); } });
  if (!end && !bad) end = await waitJob(start.id).catch(e => { bad = e; });
  if (bad) { if (bad.quiet) { toast(bad.message); return null; } throw bad; }
  return end.result;
}

const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? '' : 's'}`;
function csvRows(text, most = 200) {   // enough of CSV for a preview: quotes, and the separator that fits best
  const first = text.split('\n', 1)[0], sep = [',', ';', '\t'].sort((a, b) => first.split(b).length - first.split(a).length)[0], rows = [[]]; let cell = '', q = false;
  for (let i = 0; i < text.length && rows.length <= most; i++) { const c = text[i]; if (q) { if (c === '"') { if (text[i + 1] === '"') { cell += c; i++; } else q = false; } else cell += c; } else if (c === '"' && !cell) q = true; else if (c === sep) { rows[rows.length - 1].push(cell); cell = ''; } else if (c === '\n') { rows[rows.length - 1].push(cell.replace(/\r$/, '')); cell = ''; rows.push([]); } else cell += c; }
  if (cell || rows[rows.length - 1].length) rows[rows.length - 1].push(cell); return rows.filter(r => r.length > 1 || r[0]);
}
// What a file contains, by looking at the content. Used by the preview pane and Quick Look.
export async function previewBody(p) {
  const f = await get('/api/files/peek', { path: p }), x = ext(f.name), url = rawUrl(p), out = [], T = rows => h('table', { class: 'info' }, rows.filter(r => r && r[1] != null && r[1] !== '').map(r => h('tr', null, h('td', { class: 'dim' }, r[0]), h('td', { class: 'val' }, r[1]))));
  if (f.note) out.push(h('p', { class: 'pv-note warn' }, icon('warn', 17), h('span', null, f.note)));
  const more = t => out.push(h('p', { class: 'dim' }, t));
  if (f.kind === 'folder') { const d = f.folder; out.push(T([['Contains', `${plural(d.files, 'file')}, ${plural(d.folders, 'folder')}`], ['Size', size(d.size) + (d.partial ? ' or more' : '')], ['Kinds', d.kinds.map(([k, n]) => `${k === 'none' ? 'no ending' : k} (${n})`).join(', ')], d.newest && ['Last changed', `${base(d.newest.path)}, ${ago(d.newest.mtime)}`]])); if (d.partial) more('Counting stopped after 3 seconds. Storage in the More menu counts everything.'); }
  else if (/PNG|JPEG|GIF|WebP|BMP|Icon/.test(f.label) || f.label === 'SVG image' && x === 'svg') { const i = h('img', { src: url, alt: f.name, class: 'ql', onerror: () => i.replaceWith(h('p', { class: 'dim' }, 'Safari could not show this image. It may be damaged, or named with the wrong ending.')) }); out.push(i); }
  else if (f.kind === 'audio' || f.kind === 'video') { const v = h(f.kind, { src: url, controls: true, preload: 'metadata', playsInline: true, class: 'ql', onerror: () => v.replaceWith(h('p', { class: 'dim' }, 'Safari can’t play this format. Download it to use another app.')) }); out.push(v); }
  else if (f.kind === 'pdf') { const d = f.pdf; out.push(T([['Title', d.title], ['Pages', d.pages || 'Not readable without opening it'], ['PDF version', d.version], d.encrypted && ['Protected', 'Yes, with a password or restrictions']])); }
  else if (f.archive) { const a = f.archive; if (a.error) out.push(h('p', { class: 'warn' }, a.error)); else { out.push(h('p', null, a.format === 'single' ? 'One compressed file.' : `${plural(a.files, 'file')}, ${size(a.size)} when extracted${a.partial ? ' (counted for 3 seconds, there is more)' : ''}`)); if (a.items.length) out.push(h('div', { class: 'zl' }, a.items.map(i => h('div', null, icon(i.dir ? 'folder' : 'file', 15), h('span', { class: 'grow' }, i.name), h('small', null, i.dir ? '' : i.link ? 'link' : size(i.size)))))); if (a.items.length < a.files) more(`The first ${a.items.length} entries are shown.`); } }
  else if (f.kind === 'text') {
    if (/^(md|markdown)$/.test(x)) { const m = h('div', { class: 'md box' }); (await import('./md.js')).render(m, f.text, p); out.push(m); }
    else if (/^(csv|tsv)$/.test(x)) { const r = csvRows(f.text); out.push(h('div', { class: 'md-t' }, h('table', { class: 'csv' }, r.map((c, i) => h('tr', null, c.slice(0, 40).map(v => h(i ? 'td' : 'th', null, v))))))); if (r.length >= 200) more('The first 200 rows are shown.'); }
    else { let t = f.text; if (f.label === 'JSON data' && !f.cut && t.length < 60000 && !/\d{16}/.test(t)) try { t = JSON.stringify(JSON.parse(t), null, 2); } catch { /* shown as it is */ } out.push(h('pre', { class: 'pv-text', tabIndex: 0 }, t || 'This file is empty.')); }
    if (f.cut) more('Only the beginning is shown. Open the file to see all of it.');
  } else if (f.hex) out.push(h('pre', { class: 'pv-text' }, f.hex.match(/.{1,32}/g).map((l, i) => (i * 16).toString(16).padStart(4, '0') + '  ' + l.match(/../g).join(' ')).join('\n')), h('p', { class: 'dim' }, 'The first 256 bytes. There is no preview for this kind of file.'));
  else more(f.kind === 'empty' ? 'This file is empty.' : f.kind === 'special' || f.kind === 'gone' ? '' : 'There is no preview for this kind of file.');
  return { info: f, body: out, line: f.kind === 'gone' ? '' : f.kind === 'folder' ? 'Folder' : [f.label, size(f.size), f.dims && `${f.dims[0]} × ${f.dims[1]}`, 'changed ' + ago(f.mtime)].filter(Boolean).join(', ') };
}
export async function quickLook(f) {
  const p = f.path || f, name = base(p), v = await previewBody(p), i = v.info;
  await dialog({ title: name, wide: true, body: [v.body, h('p', { class: 'dim' }, v.line)], actions: [i.kind !== 'folder' && i.kind !== 'special' && { label: 'Download', run: () => { download(rawUrl(p, 1)); return false; } }, i.kind === 'pdf' && { label: 'Open', run: () => { open(rawUrl(p), '_blank', 'noopener'); return false; } }, i.archive && !i.archive.error && { label: 'Extract', run: () => { setTimeout(() => extractFile(p).catch(fail)); } }, i.kind === 'text' && { label: 'Edit', run: () => { openApp('code', { path: p }); } }, { label: 'Done', class: 'primary' }].filter(Boolean) });
}
export async function extractFile(p) {
  const r = await runJob('/api/files/extract', { path: p }); if (!r) return; refreshFiles();
  if (r.nskipped) dialog({ title: 'Extracted, with some left out', body: [h('p', null, `${plural(r.files, 'file')} went into “${base(r.path)}”. ${plural(r.nskipped, 'entry').replace('entrys', 'entries')} could not be extracted safely:`), h('div', { class: 'zl' }, r.skipped.map(s => h('div', null, h('span', { class: 'grow' }, s.name), h('small', null, s.why))))], actions: [{ label: 'Done', class: 'primary' }] });
  else toast(`Extracted ${plural(r.files, 'file')} into ${base(r.path)}`, 'good', { action: 'Show', run: () => openApp('files', { path: dir(r.path), fresh: true, select: r.path }) });
}

// Folder or save-location chooser used by other apps.
export function chooseFolder(title, start = '~', { ok = 'Choose', name, files, run } = {}) {
  let here = start; const list = h('div', { class: 'pick' }), crumb = h('div', { class: 'dim val' }), inp = name != null && h('input', { value: name, autocapitalize: 'off', autocomplete: 'off', spellcheck: false });
  const load = async p => { const r = await get('/api/fs/list', { path: p }); here = r.path; crumb.textContent = here;
    fill(list, r.parent && h('button', { type: 'button', onclick: guard(() => load(r.parent)) }, icon('up', 17), 'Up one folder'), sortFiles(r.items.filter(i => (i.dir || files) && (settings.hidden || !i.name.startsWith('.')))).map(i => h('button', { type: 'button', onclick: guard(() => i.dir ? load(i.path) : files && done(i.path)) }, icon(fileIcon(i), 17), i.name)), !r.items.some(i => i.dir || files) && h('p', { class: 'dim' }, 'No folders here.')); };
  let done;
  return dialog({ title, body: close => { done = close; load(start).catch(() => load('~')).catch(fail); return [inp && h('label', { class: 'field' }, h('span', null, 'Name'), inp), crumb, list]; },
    actions: [{ label: 'New folder', run: async () => { await promptBox('New folder', { ok: 'Create', run: v => post('/api/fs/mkdir', { path: join(here, v) }) }); await load(here); return false; } }, { label: 'Cancel' }, !files && { label: ok, class: 'primary', run: async () => { if (!inp) return run ? (await run(here)) || here : here; const n = inp.value.trim(); if (!n) throw Error('Enter a name.'); if (n.includes('/')) throw Error('Names can’t contain a slash.'); const p = join(here, n); return run ? (await run(p)) || p : p; } }].filter(Boolean),
    onopen: () => { if (inp) { inp.focus(); inp.setSelectionRange(0, inp.value.lastIndexOf('.') > 0 ? inp.value.lastIndexOf('.') : inp.value.length); } } });
}
const cmp = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare;
export const sortFiles = (a, by = 'name', desc = false) => a.slice().sort((x, y) => (y.dir - x.dir) || (desc ? -1 : 1) * ({ name: 0, size: x.size - y.size, mtime: x.mtime - y.mtime, kind: cmp(kind(x), kind(y)) }[by] || cmp(x.name, y.name)));

export async function files(win, params) {
  let data = null, sel = new Set(), hist = [], fut = [], by = 'name', desc = false, query = '', content = false, results = null, selecting = false, anchor = null, seqn = 0, partial = null, filters = false, paneFor = null, ups = null, shell = {};
  const F = { kind: '', size: '', when: '' }; import('../shell.js').then(m => { shell = m; });
  const side = h('nav', { class: 'side', 'aria-label': 'Places' }), crumbs = h('div', { class: 'crumbs' }), list = h('div', { class: 'flist', tabIndex: 0, role: 'listbox', 'aria-multiselectable': true, 'aria-label': 'Files' }), foot = h('div', { class: 'foot' });
  const back = ibtn('back', 'Back', () => { fut.push(win.path); go(hist.pop(), true); }), fwd = ibtn('fwd', 'Forward', () => { hist.push(win.path); go(fut.pop(), true); }), upb = ibtn('up', 'Up one folder', () => data.parent && go(data.parent));
  const search = h('input', { type: 'search', placeholder: 'Search', 'aria-label': 'Search files', autocapitalize: 'off', autocomplete: 'off', spellcheck: false });
  const viewB = ibtn('grid', 'Change view', () => setSettings({ view: settings.view === 'list' ? 'grid' : 'list' }));
  const picker = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { send([...picker.files]); picker.value = ''; } });
  const pane = h('aside', { class: 'fpane', 'aria-label': 'Preview' }), frow = h('div', { class: 'frow', hidden: true }), upBox = h('div', { class: 'upbox', hidden: true }), panel = h('div', { class: 'fpanel page', hidden: true }), col = h('div', { class: 'col' }, frow, list, upBox, foot);
  fill(win.body, h('div', { class: 'bar' }, back, fwd, upb, crumbs, h('div', { class: 'fsearch' }, search), viewB, ibtn('plus', 'New', e => menu(e.currentTarget, newItems())), ibtn('more', 'More', e => menu(e.currentTarget, moreItems()))), h('div', { class: 'split' }, side, col, panel, pane), picker);

  const inTrash = () => win.path === 'trash:';
  const newItems = () => [{ label: 'New folder', icon: 'folder', run: mk('folder'), disabled: inTrash() }, { label: 'New file', icon: 'file', run: mk('file'), disabled: inTrash() }, { label: 'Upload files', icon: 'upload', run: () => picker.click(), disabled: inTrash() }];
  const mk = t => async () => { const r = await promptBox(t === 'folder' ? 'New folder' : 'New file', { value: t === 'folder' ? '' : 'untitled.txt', stem: true, ok: 'Create', run: v => t === 'folder' ? post('/api/fs/mkdir', { path: join(win.path, v) }) : post('/api/fs/write', { path: join(win.path, v), text: '', create: true }) }); if (r) { await load(); if (r.path) { sel = new Set([r.path]); draw(); } } };
  const moreItems = () => inTrash() ? [{ label: 'Empty trash', icon: 'trash', danger: true, disabled: !data.items.length, run: guard(async () => { if (await confirmBox('Empty the trash?', `${data.items.length} item${data.items.length === 1 ? '' : 's'} will be deleted permanently. This can't be undone.`, 'Delete permanently')) { await post('/api/fs/purge', { all: true, confirm: true }); load(); } }) }] : [
    { label: selecting ? 'Done selecting' : 'Select items', icon: 'check', run: () => setSelecting(!selecting) }, { label: 'Paste', icon: 'docs', disabled: !clip, run: paste, key: '⌘V' }, '-',
    ...[['name', 'Name'], ['kind', 'Type'], ['mtime', 'Date changed'], ['size', 'Size']].map(([k, l]) => ({ label: 'Sort by ' + l.toLowerCase(), icon: 'list', on: by === k, run: () => sort(k) })), '-',
    { label: 'Show hidden files', icon: 'eye', on: settings.hidden, run: () => setSettings({ hidden: !settings.hidden }) }, { label: 'Search filters', icon: 'filter', on: filters, run: () => setFilters(!filters) }, { label: 'Preview pane', icon: 'side', on: settings.filePane !== false, disabled: !roomy(), run: () => { setSettings({ filePane: settings.filePane === false }); showPane(); } }, '-',
    { label: 'What takes up space', icon: 'chart', run: storage }, { label: 'Find duplicates', icon: 'docs', run: duplicates }, { label: isFav(win.path) ? 'Remove from favourites' : 'Add to favourites', icon: 'star', run: () => fav(win.path) }, '-',
    { label: 'Terminal here', icon: 'terminal', run: () => openApp('terminal', { cwd: win.path }) }, { label: 'Open folder in Code Studio', icon: 'code', run: () => openApp('code', { root: win.path }) }, { label: 'Make this a project', icon: 'projects', run: guard(async () => { await post('/api/projects/add', { path: win.path }); toast('Added to Projects', 'good'); drawIcons(); }) }, { label: 'Refresh', icon: 'refresh', run: () => load() }];
  const roomy = () => win.body.clientWidth >= 720;
  const setSelecting = on => { selecting = on; sel.clear(); draw(); };
  const favs = () => Array.isArray(settings.favorites) ? settings.favorites.filter(p => typeof p === 'string') : [], isFav = p => favs().includes(p);
  const fav = p => { const on = isFav(p); setSettings({ favorites: on ? favs().filter(x => x !== p) : [...favs(), p].slice(-30) }); toast(on ? 'Removed from favourites' : 'Added to favourites'); };
  const DAY = 86400, sizes = { small: [null, 1e6], mid: [1e6, 1e8], big: [1e8, null] };
  const setFilters = on => { filters = on; if (!on) { Object.assign(F, { kind: '', size: '', when: '' }); content = false; } drawFilters(); searching() ? find() : (results = null, seqn++, draw()); };
  const searching = () => query.length > 1 || F.kind || F.size || F.when;
  const drawFilters = () => { frow.hidden = !filters; if (!filters) return; const pick = (label, k, o) => { const x = select(o, F[k], v => { F[k] = v; searching() ? find() : (results = null, seqn++, draw()); }); x.setAttribute('aria-label', label); return x; };
    fill(frow, pick('Kind', 'kind', [['', 'Any kind'], ['image', 'Images'], ['audio', 'Audio'], ['video', 'Video'], ['document', 'Documents'], ['code', 'Code'], ['archive', 'Archives'], ['folder', 'Folders']]), pick('Size', 'size', [['', 'Any size'], ['small', 'Under 1 MB'], ['mid', '1 to 100 MB'], ['big', 'Over 100 MB']]), pick('Changed', 'when', [['', 'Any date'], ['1', 'Last 24 hours'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['365', 'Last year'], ['old', 'Over a year ago']]), check('Inside files', content, v => { content = v; if (query.length > 1) find(); }), ibtn('close', 'Close filters', () => setFilters(false), { size: 16 })); };
  const sort = k => { if (by === k) desc = !desc; else { by = k; desc = k === 'mtime' || k === 'size'; } draw(); };

  async function go(p, keep) { if (!p) return; if (!keep && win.path && p !== win.path) { hist.push(win.path); fut = []; } win.path = p; sel.clear(); query = search.value = ''; Object.assign(F, { kind: '', size: '', when: '' }); drawFilters(); results = null; closePanel(); await load(); if (win.path[0] === '/' && win.path !== win.home) local.set('recentFolders', [win.path, ...local.get('recentFolders', []).filter(x => x !== win.path)].slice(0, 6)); }
  const load = win.reload = guard(async () => {
    const n = ++seqn; if (!data) fill(list, spinner());
    let r; try { r = inTrash() ? { ...(await get('/api/fs/trash')), path: 'trash:' } : await get('/api/fs/list', { path: win.path }); } catch (e) { if (n === seqn) { data = data || { items: [] }; fill(list, empty('warn', 'This folder can’t be opened', e.message, btn('Go to Home', () => go('~')))); } return; }
    if (n !== seqn || win.closed) return;
    data = r; win.path = r.path; win.home = r.home || win.home; sel = new Set([...sel].filter(p => r.items.some(i => id(i) === p)));
    win.title(inTrash() ? 'Trash' : r.path === r.home ? 'Home' : base(r.path)); saveSession(); drawSide(r); draw(); if (searching()) find();
  });
  const id = i => inTrash() ? i.id : i.path;
  const drawSide = r => { const roots = r.roots || win.roots || []; win.roots = roots; const P = [['Home', 'home', win.home || '~'], ['Documents', 'docs', join(win.home || '~', 'Documents')], ['Projects', 'projects', join(win.home || '~', 'Projects')], ...roots.slice(1).map(x => [x === '/mnt' ? 'iOS folder' : base(x), x === '/mnt' ? 'phone' : 'folder', x]), ['Trash', 'trash', 'trash:']];
    fill(side, P.map(([l, ic, p]) => h('button', { type: 'button', class: p === win.path ? 'on' : '', onclick: guard(async () => { if (/\/(Documents|Projects)$/.test(p)) await post('/api/fs/mkdir', { path: p, parents: true }); await go(p); }) }, icon(ic, 18), h('span', null, l))),
      favs().length > 0 && [h('h4', null, 'Favourites'), favs().map(p => { const b = h('button', { type: 'button', title: p, class: p === win.path ? 'on' : '', onclick: guard(async () => { const st = await get('/api/fs/stat', { path: p }); st.dir ? await go(p) : openPath(st); }) }, icon('star', 18), h('span', null, base(p))); onContext(b, at => menu(at, [{ head: p }, { label: 'Remove from favourites', icon: 'star', run: () => fav(p) }])); return b; })],
      recent().length > 0 && [h('h4', null, 'Recent'), recent().map(p => h('button', { type: 'button', title: p, onclick: () => go(p) }, icon('clock', 18), h('span', null, base(p))))]); };
  const recent = () => local.get('recentFolders', []).filter(p => typeof p === 'string' && p !== win.path && !favs().includes(p) && !/^\/[^/]*$|\/(Documents|Projects)$/.test(p)).slice(0, 4);
  const shown = () => results || (inTrash() ? data.items : sortFiles(data.items.filter(i => settings.hidden || !i.name.startsWith('.')), by, desc));

  function draw() {
    if (!data) return;
    back.disabled = !hist.length; fwd.disabled = !fut.length; upb.disabled = !data.parent;
    viewB.replaceChildren(icon(settings.view === 'list' ? 'grid' : 'list', 19));
    if (inTrash()) fill(crumbs, h('b', null, 'Trash'));
    else { const h0 = win.home, inside = data.path === h0 || data.path.startsWith(h0 + '/'), root = inside ? h0 : (win.roots || []).find(r => data.path === r || data.path.startsWith(r + '/')) || '/', rest = data.path.slice(root.length).split('/').filter(Boolean); let acc = root;
      fill(crumbs, h('button', { type: 'button', onclick: () => go(root) }, inside ? 'Home' : base(root)), rest.map(s => { const p = acc = join(acc, s); return [h('i', null, '/'), h('button', { type: 'button', onclick: () => go(p) }, s)]; })); crumbs.scrollLeft = 9999; }
    const items = shown(), grid = settings.view === 'grid' && !results;
    list.className = 'flist' + (grid ? ' grid' : '') + (selecting ? ' picking' : '');
    const head = !grid && h('div', { class: 'fr fh' }, [['name', 'Name'], ['mtime', inTrash() ? 'Deleted' : 'Changed'], ['size', 'Size']].map(([k, l]) => h('button', { type: 'button', class: 'f-' + k, onclick: () => sort(k) }, l, by === k && !inTrash() && h('i', { class: desc ? 'dn' : 'upp' }))));
    if (!items.length) fill(list, results ? empty('search', partial ? 'Nothing found so far' : 'No matches', partial ? 'The search stopped before it had looked everywhere. Open a smaller folder.' : content ? 'Nothing in this folder contains that text.' : 'Nothing matches. To look inside files, turn on Search filters.', !filters && btn('Search filters', () => setFilters(true), { icon: 'filter' })) : inTrash() ? empty('trash', 'Trash is empty', 'Deleted files wait here until you empty the trash.') : empty('folder', 'This folder is empty', null, btn('New file', mk('file'), { icon: 'file' }), btn('Upload', () => picker.click(), { icon: 'upload' })));
    else fill(list, head, items.map(i => row(i, grid)));
    const n = sel.size, bytes = [...sel].reduce((a, p) => a + ((items.find(i => id(i) === p && !i.dir) || {}).size || 0), 0), all = items.length > 0 && items.every(i => sel.has(id(i)));
    const state = n ? `${n} selected${bytes ? ', ' + size(bytes) : ''}` : results ? `${plural(items.length, 'result')}${partial || ''}` : `${plural(items.length, 'item')}${data.truncated ? ' (first 5,000 shown)' : ''}${clip ? `. ${clip.paths.length} ready to paste` : ''}`;
    foot.classList.toggle('selbar', selecting);
    const pasteB = clip && !inTrash() && !(selecting && n) && btn('Paste', paste, { class: 'quiet' });
    if (selecting) fill(foot, h('div', { class: 'row nowrap' }, h('span', { class: 'grow' }, state), btn(all ? 'Select none' : 'Select all', () => { sel = all ? new Set() : new Set(items.map(id)); paint(); }, { class: 'quiet' }), btn('Done', () => setSelecting(false), { class: 'quiet' })),
      h('div', { class: 'row nowrap acts2' }, inTrash() ? [btn('Restore', () => restore(), { disabled: !n }), btn('Delete', () => purge(), { disabled: !n })] : [btn('Copy to', () => transfer('copy'), { disabled: !n }), btn('Move to', () => transfer('move'), { disabled: !n }), btn('Trash', () => trash(), { disabled: !n }), btn('More', e => menu(e.currentTarget, ctx(items.find(i => sel.has(id(i))))), { disabled: !n })]));
    else fill(foot, h('span', { class: 'grow' }, state),
      n > 0 && (inTrash() ? [btn('Restore', () => restore(), { class: 'quiet' }), btn('Delete', () => purge(), { class: 'quiet' })] : [ibtn('docs', 'Copy', () => cut('copy'), { size: 17 }), ibtn('trash', 'Move to trash', () => trash(), { size: 17 }), ibtn('more', 'Actions for selection', e => menu(e.currentTarget, ctx(items.find(i => sel.has(id(i))))), { size: 17 })]), pasteB);
    showPane();
  }
  // The preview pane follows a single selected item, a moment after the selection rests.
  const paneOn = () => roomy() && settings.filePane !== false && !inTrash() && panel.hidden;
  const later2 = debounce(async p => { const me = paneFor; let v; try { v = await previewBody(p); } catch (e) { v = { body: h('p', { class: 'dim' }, e.message), line: '' }; } if (me === paneFor && !win.closed) fill(pane, h('div', { class: 'fp-h' }, h('b', null, base(p)), ibtn('eye', 'Quick look', () => quickLook(p).catch(fail), { size: 17 }), ibtn('close', 'Close preview pane', () => { setSettings({ filePane: false }); showPane(); toast('Turn it on again from the More menu'); }, { size: 16 })), h('div', { class: 'fp-b' }, v.body, h('p', { class: 'dim' }, v.line))); }, 220);
  function showPane() {
    const p = sel.size === 1 && paneOn() ? [...sel][0] : null; pane.hidden = !p; if (p === paneFor) return; paneFor = p; later2.cancel();
    if (p) { fill(pane, spinner()); later2(p); } else fill(pane);
  }
  function row(i, grid) {
    const pic = grid && !i.dir && /^(png|jpe?g|gif|webp|svg)$/.test(ext(i.name)) && i.size < 4e6;
    const el = h('div', { class: (grid ? 'fg' : 'fr') + (sel.has(id(i)) ? ' sel' : '') + (clip && clip.op === 'move' && clip.paths.includes(i.path) ? ' cut' : ''), role: 'option', 'aria-selected': sel.has(id(i)), data: { p: id(i) } },
      h('span', { class: 'f-name' }, pic ? h('img', { src: rawUrl(i.path), loading: 'lazy', alt: '' }) : icon(fileIcon(i), grid ? 34 : 19), h('span', null, i.name, i.link && h('small', null, i.broken ? ' (broken link)' : ' (link)'), results && h('small', { class: 'where' }, i.text ? `line ${i.line}: ${i.text}` : dir(i.path).replace(win.home, 'Home')))),
      !grid && h('span', { class: 'f-mtime' }, ago(inTrash() ? i.at : i.mtime)), !grid && h('span', { class: 'f-size' }, i.dir ? '' : size(i.size)));
    let touch = false;
    el.addEventListener('pointerdown', e => { touch = e.pointerType !== 'mouse'; });
    el.addEventListener('click', e => {
      const k = id(i), items = shown();
      if (selecting || e.metaKey || e.ctrlKey) { sel.has(k) ? sel.delete(k) : sel.add(k); }
      else if (e.shiftKey && anchor) { const a = items.findIndex(x => id(x) === anchor), b = items.indexOf(i); sel = new Set(items.slice(Math.min(a, b), Math.max(a, b) + 1).map(id)); }
      else if (touch && !inTrash()) return act(i);
      else sel = new Set([k]);
      if (!e.shiftKey) anchor = k; paint();
    });
    el.addEventListener('dblclick', () => { if (!touch && !inTrash()) act(i); });
    onContext(el, at => { if (!sel.has(id(i))) { sel = new Set([id(i)]); anchor = id(i); paint(); } menu(at, ctx(i, at)); });
    return el;
  }
  const paint = () => { const t = list.scrollTop, had = list.contains(document.activeElement) || document.activeElement === list; draw(); list.scrollTop = t; if (had) list.focus({ preventScroll: true }); };
  const act = i => i.dir ? go(i.path) : openPath(i);
  const openWith = (at, i) => { const x = ext(i.name), O = (label, ic, run) => ({ label, icon: ic, run: () => { try { run(); } catch (e) { fail(e); } } });
    menu(at, [{ head: i.name }, O('Code Studio', 'code', () => openApp('code', { path: i.path })), /^(md|markdown|txt|)$/.test(x) && O('Documents', 'docs', () => openApp('docs', { path: i.path })), /^html?$/.test(x) && O('Preview', 'preview', () => import('./servers.js').then(m => m.previewFolder(dir(i.path), base(dir(i.path)), '/' + i.name)).catch(fail)), O('Quick look', 'eye', () => quickLook(i).catch(fail)), x === 'pdf' && O('New Safari tab', 'link', () => open(rawUrl(i.path), '_blank', 'noopener')), ...openers(x).map(a => O(a.name, a.icon, () => openApp(a.id, { path: i.path, fresh: a.multi })))]); };
  const ctx = (i, at = foot.lastChild || foot) => {
    if (inTrash()) return [{ label: 'Restore', icon: 'undo', run: () => restore() }, { label: 'Delete permanently', icon: 'trash', danger: true, run: () => purge() }];
    const many = sel.size > 1, text = !i.dir, two = sel.size === 2 && apps.compare && [...sel].map(p => shown().find(x => id(x) === p)), pack = /\.(zip|tar|gz|tgz|bz2|tbz2|xz|txz|jar|cbz)$/i.test(i.name);
    return [!many && { label: 'Open', icon: 'folder', run: () => act(i) }, !many && text && { label: 'Open with', icon: 'grid', run: () => openWith(at, i) }, !many && { label: i.dir ? 'Summary' : 'Preview', icon: 'eye', run: () => quickLook(i).catch(fail), key: 'Space' }, !many && i.dir && { label: 'Open in new window', icon: 'plus', run: () => openApp('files', { path: i.path, fresh: true }) }, !many && i.dir && { label: 'Terminal here', icon: 'terminal', run: () => openApp('terminal', { cwd: i.path }) }, '-',
      { label: many ? `Copy ${sel.size} items` : 'Copy', icon: 'docs', run: () => cut('copy'), key: '⌘C' }, { label: 'Move', icon: 'fwd', run: () => cut('move'), key: '⌘X' }, { label: 'Copy to', icon: 'docs', run: () => transfer('copy') }, { label: 'Move to', icon: 'fwd', run: () => transfer('move') }, i.dir && clip && !many && { label: 'Paste into folder', icon: 'download', run: () => paste(i.path) }, many ? { label: `Rename ${sel.size} items`, icon: 'docs', run: batchRename } : { label: 'Rename', icon: 'docs', run: () => rename(i), key: 'F2' },
      two && two.every(x => x && !x.dir) && { label: 'Compare these files', icon: 'side', run: () => openApp('compare', { left: two[0].path, right: two[1].path, fresh: true }) }, '-', !many && pack && !i.dir && { label: 'Extract', icon: 'box', run: () => extractFile(i.path).catch(fail) }, { label: 'Compress', icon: 'box', run: compress }, !many && { label: 'Copy path', icon: 'link', run: () => copyText(i.path) },
      !many && { label: 'Copy name', icon: 'link', run: () => copyText(i.name) }, { label: many || i.dir ? 'Download as ZIP' : 'Download', icon: 'download', run: () => many || i.dir ? zipDown() : download(rawUrl(i.path, 1)) }, !many && { label: isFav(i.path) ? 'Remove from favourites' : 'Add to favourites', icon: 'star', run: () => fav(i.path) },
      !many && shell.addDesktopShortcut && { label: 'Put on desktop', icon: 'home', run: () => shell.addDesktopShortcut({ kind: i.dir ? 'folder' : 'file', target: i.path, label: i.name }) }, !many && i.dir && { label: 'What takes up space', icon: 'chart', run: () => go(i.path).then(storage) }, !many && { label: 'Get info', icon: 'list', run: () => info(i) }, '-', { label: many ? `Move ${sel.size} items to trash` : 'Move to trash', icon: 'trash', danger: true, run: () => trash() }];
  };
  const cut = op => { clip = { op, paths: [...sel] }; selecting = false; toast(op === 'copy' ? 'Copied. Open a folder and paste.' : 'Ready to move. Open a folder and paste.'); draw(); };
  const paste = guard(async to => { to = typeof to === 'string' ? to : win.path; const c = clip; if (!c) return; let bad = 0; for (const p of c.paths) try { c.op === 'copy' ? await post('/api/fs/copy', { from: p, folder: to }) : await post('/api/fs/move', { from: p, to: join(to, base(p)) }); } catch (e) { bad++; fail(e); } if (c.op === 'move' && !bad) clip = null; if (!bad) toast(c.op === 'copy' ? 'Pasted' : 'Moved', 'good'); refreshFiles(); });
  const rename = async i => { const r = await promptBox('Rename', { value: i.name, stem: !i.dir, ok: 'Rename', run: v => { if (v.includes('/')) throw Error('Names can’t contain a slash.'); return post('/api/fs/move', { from: i.path, to: join(dir(i.path), v) }); } }); if (r) { sel = new Set([r.path]); refreshFiles(); } };
  const trash = guard(async () => { const p = [...sel]; if (!p.length || !await confirmBox(p.length > 1 ? `Move ${p.length} items to the trash?` : `Move “${base(p[0])}” to the trash?`, 'You can restore from the trash until you empty it.', 'Move to trash')) return; const ids = []; for (const x of p) ids.push((await post('/api/fs/trash', { path: x })).id); sel.clear(); selecting = false; refreshFiles(); toast(p.length > 1 ? `${p.length} items moved to trash` : 'Moved to trash', '', { action: 'Undo', run: guard(async () => { for (const t of ids) await post('/api/fs/restore', { id: t }); refreshFiles(); }) }); });
  const restore = guard(async () => { for (const t of sel) await post('/api/fs/restore', { id: t }); sel.clear(); toast('Restored', 'good'); refreshFiles(); });
  const purge = guard(async () => { if (!await confirmBox('Delete permanently?', `${sel.size} item${sel.size === 1 ? '' : 's'} will be gone for good.`, 'Delete permanently')) return; for (const t of sel) await post('/api/fs/purge', { id: t, confirm: true }); sel.clear(); load(); });
  const info = guard(async i => { const s = await get('/api/fs/stat', { path: i.path, deep: 1 }), R = (a, b) => b && h('tr', null, h('td', { class: 'dim' }, a), h('td', { class: 'val' }, b)), hash = h('div', { class: 'val' });
    dialog({ title: i.name, body: [h('table', { class: 'info' }, R('Type', kind(i)), R('Folder', dir(i.path)), R('Size', i.dir ? `${size(s.total)} in ${s.files} files${s.partial ? ' or more' : ''}` : `${size(s.size)} (${s.size.toLocaleString()} bytes)`), R('Changed', new Date(s.mtime * 1000).toLocaleString()), R('Permissions', s.mode.toString(8).padStart(3, '0')), R('Links to', s.target)), hash], actions: [!i.dir && { label: 'SHA-256', run: async () => { const r = await get('/api/fs/hash', { path: i.path }); fill(hash, h('code', null, r.hashes.sha256)); return false; } }, !i.dir && /^(sh|py|)$/.test(ext(i.name)) && { label: s.mode & 0o100 ? 'Executable' : 'Make executable', run: () => { if (!(s.mode & 0o100)) openApp('terminal', { cwd: dir(i.path), run: 'chmod +x ' + shq(i.name) }); } }, { label: 'Done', class: 'primary' }].filter(Boolean) }); });
  // Several things at once. One failure does not stop the rest, and every failure is told.
  async function transfer(op, to) {
    const paths = [...sel]; to = to || await chooseFolder(op === 'copy' ? `Copy ${plural(paths.length, 'item')} to` : `Move ${plural(paths.length, 'item')} to`, win.path, { ok: op === 'copy' ? 'Copy here' : 'Move here' }); if (!to) return;
    const bad = []; for (const p of paths) try { op === 'copy' ? await post('/api/fs/copy', { from: p, folder: to }) : dir(p) !== to && await post('/api/fs/move', { from: p, to: join(to, base(p)) }); } catch (e) { bad.push([base(p), e.message]); }
    setSelecting(false); refreshFiles(); if (bad.length) problems(`${plural(bad.length, 'item')} could not be ${op === 'copy' ? 'copied' : 'moved'}`, bad); else toast(`${plural(paths.length, 'item')} ${op === 'copy' ? 'copied' : 'moved'} to ${to === win.home ? 'Home' : base(to)}`, 'good', { action: 'Show', run: () => go(to) });
  }
  const problems = (title, rows) => dialog({ title, body: h('div', { class: 'zl' }, rows.map(([n, w]) => h('div', { class: 'col2' }, h('b', null, n), h('small', null, w)))), actions: [{ label: 'Done', class: 'primary' }] });
  const compress = guard(async () => {
    const paths = [...sel], name = h('input', { value: paths.length > 1 ? 'Archive' : base(paths[0]), autocapitalize: 'off', autocomplete: 'off', spellcheck: false }), kind = select([['zip', 'ZIP, opens everywhere'], ['tar.gz', 'TAR.GZ, keeps links and permissions']], 'zip');
    const v = await dialog({ title: `Compress ${paths.length > 1 ? plural(paths.length, 'item') : base(paths[0])}`, body: [field('Name', name), field('Format', kind), h('p', { class: 'dim' }, 'The archive is saved in this folder. Nothing is removed.')], actions: [{ label: 'Cancel' }, { label: 'Compress', class: 'primary', run: () => { if (!name.value.trim()) throw Error('Enter a name.'); return { name: name.value.trim(), format: kind.value }; } }] });
    if (!v) return; const r = await runJob('/api/files/compress', { ...v, paths, folder: results ? dir(paths[0]) : win.path }); if (!r) return; setSelecting(false); sel = new Set([r.path]); refreshFiles();
    if (r.nskipped) problems(`Created ${base(r.path)}, without ${plural(r.nskipped, 'item')}`, r.skipped.map(s => [s.name, s.why])); else toast(`Created ${base(r.path)}, ${size(r.size)}`, 'good');
  });
  const zipDown = guard(async () => { const start = { paths: [...sel], download: true }; const s0 = await post('/api/files/compress', start); let r, bad; await dialog({ title: 'Preparing the download', body: close => { const v = jobView(s0, s0.title); waitJob(s0.id, v.step).then(j => { r = j.result; }, e => { bad = e; }).finally(() => close(true)); return v.el; } }); if (!r && !bad) r = (await waitJob(s0.id)).result; if (bad) { if (bad.quiet) return toast('Cancelled'); throw bad; } download('/api/files/result?id=' + s0.id); if (r.nskipped) toast(`${plural(r.nskipped, 'link')} or special files were left out of the ZIP`, 'warn'); });
  function batchRename() {
    const items = shown().filter(i => sel.has(id(i))), out = h('div', { class: 'zl ren' }), box = h('div', { class: 'tool' }), I = (v, o = {}) => h('input', { value: v, autocapitalize: 'off', autocomplete: 'off', spellcheck: false, oninput: () => show(), ...o });
    const pat = I('{name} {n}'), from = I('1', { inputMode: 'numeric' }), dig = I('2', { inputMode: 'numeric' }), a = I(''), b = I(''), cs = check('Match upper and lower case', false, () => show()), all = check('Also change the ending, such as .txt', false, () => show());
    const how = select([['find', 'Find and replace'], ['number', 'Number them'], ['pattern', 'Pattern']], 'find', () => { form(); show(); }), stem = n => { const e = n.lastIndexOf('.'); return e > 0 ? [n.slice(0, e), n.slice(e)] : [n, '']; }, word = I('Photo');
    const form = () => fill(box, how.value === 'find' ? [field('Find', a), field('Replace with', b), cs, all] : [how.value === 'pattern' ? field('Pattern', pat, '{name} is the old name, {n} the number, {date} the date it was changed. The ending stays.') : field('Name', word), h('div', { class: 'row nowrap' }, field('First number', from), field('Digits', dig))]);
    const make = () => items.map((i, k) => { const [s, e] = i.dir ? [i.name, ''] : stem(i.name), n = String((parseInt(from.value) || 0) + k).padStart(Math.min(9, parseInt(dig.value) || 1), '0');
      if (how.value === 'find') { if (!a.value) return i.name; const re = new RegExp(a.value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), cs.input.checked ? 'g' : 'gi'), f = t => t.replace(re, () => b.value); return all.input.checked ? f(i.name) : f(s) + e; }
      return (how.value === 'number' ? word.value + ' ' + n : pat.value.replace(/\{(name|n|date)\}/g, (m, w) => w === 'name' ? s : w === 'n' ? n : new Date(i.mtime * 1000).toISOString().slice(0, 10))) + e; });
    const show = () => { const n = make(), dup = new Set(n.map((x, k) => dir(items[k].path) + '/' + x).filter((x, k, l) => l.indexOf(x) !== k)); fill(out, items.slice(0, 100).map((i, k) => h('div', { class: 'col2' + (dup.has(dir(i.path) + '/' + n[k]) || !n[k] || n[k].includes('/') ? ' bad' : n[k] === i.name ? ' same' : '') }, h('small', null, i.name), h('b', null, n[k] || 'No name'))), items.length > 100 && h('p', { class: 'dim' }, `and ${items.length - 100} more`)); };
    form(); show();
    return dialog({ title: `Rename ${items.length} items`, wide: true, body: [field('Method', how), box, h('h3', null, 'Preview'), out], actions: [{ label: 'Cancel' }, { label: 'Rename', class: 'primary', run: async () => { const n = make(), list = items.map((i, k) => ({ from: i.path, name: n[k] })); if (n.every((x, k) => x === items[k].name)) throw Error('No name would change.'); const r = await post('/api/files/rename', { items: list }); sel = new Set(r.items.map(x => x.to)); refreshFiles(); toast(`${plural(r.renamed, 'item')} renamed`, 'good', { action: 'Undo', run: guard(async () => { await post('/api/files/rename', { items: r.items.map(x => ({ from: x.to, name: base(x.from) })) }); refreshFiles(); }) }); } }] });
  }

  // Uploads run one after another, with progress. Fetch can't report it, so this uses XMLHttpRequest.
  const send = guard(async fs => {
    if (ups) { ups.queue.push(...fs); ups.total += fs.length; return; }
    const u = ups = { queue: [...fs], total: fs.length, n: 0, stop: false, x: null }, to = win.path, bad = [], bar = h('i'), text = h('span', { class: 'grow' }); upBox.hidden = false;
    fill(upBox, h('div', { class: 'row nowrap' }, text, btn('Cancel', () => { u.stop = true; u.x && u.x.abort(); }, { class: 'quiet' })), h('div', { class: 'jbar' }, bar));
    while (u.queue.length && !u.stop) { const f = u.queue.shift(); u.n++; text.textContent = `Uploading ${u.n} of ${u.total}: ${f.name} (${size(f.size)})`; bar.style.width = 0;
      try { await new Promise((ok, no) => { const x = u.x = new XMLHttpRequest(); x.open('PUT', '/api/fs/upload?' + new URLSearchParams({ folder: to, name: f.name })); x.setRequestHeader('X-Pocket', decodeURIComponent(wsKey())); x.upload.onprogress = e => { if (e.lengthComputable) bar.style.width = e.loaded / e.total * 100 + '%'; }; x.onload = () => { let r = {}; try { r = JSON.parse(x.responseText); } catch { /* handled below */ } x.status === 200 ? ok(r) : no(new ApiError(r.message || 'The upload failed.', r.error, x.status)); }; x.onerror = () => no(Error('The connection to iSH was lost. This file was not saved.')); x.onabort = () => no(Object.assign(Error('Cancelled'), { quiet: true })); x.send(f); }); } catch (e) { if (!e.quiet) bad.push([f.name, e.message]); else u.n--; } }
    ups = null; upBox.hidden = true; refreshFiles(to); const good = u.n - bad.length;
    if (bad.length) problems(`${plural(bad.length, 'file')} not uploaded`, bad); else toast(u.stop ? `Stopped. ${plural(good, 'file')} uploaded` : `${plural(good, 'file')} uploaded`, u.stop ? '' : 'good');
  });

  const find = guard(async () => { const q = query.length > 1 ? query : '', n = ++seqn, now = Date.now() / 1000, [lo, hi] = sizes[F.size] || []; if (!results) fill(list, spinner('Searching'));
    const r = await get('/api/fs/search', { path: win.path, q, content: content && q ? 1 : null, kind: F.kind || null, min: lo, max: hi, after: F.when && F.when !== 'old' ? now - F.when * DAY : null, before: F.when === 'old' ? now - 365 * DAY : null }); if (n !== seqn) return; results = r.items;
    partial = r.why === 'time' ? `. Stopped after 8 seconds and ${r.scanned.toLocaleString()} files, there may be more` : r.why === 'limit' ? '. There are more; narrow the search' : r.large ? `. ${plural(r.large, 'file')} over 1 MB not searched inside` : ''; draw(); });

  // Panels replace the list for a while: storage and duplicates.
  const closePanel = () => { panel.hidden = true; col.hidden = false; panel.job && post('/api/files/cancel', { id: panel.job }).catch(() => {}); panel.job = null; };
  async function openPanel(title, path, body, drawIt) {
    closePanel(); panel.hidden = false; col.hidden = true; showPane(); const head = h('div', { class: 'page-h' }, h('h2', null, title), btn('Close', () => { closePanel(); draw(); })), box = h('div', { class: 'pbox' }); fill(panel, head, box); panel.scrollTop = 0;
    const start = await post(path, body), v = jobView(start); panel.job = start.id; fill(box, v.el);
    try { const j = await waitJob(start.id, v.step, () => win.closed || panel.job !== start.id); if (j && !win.closed) { panel.job = null; fill(box, drawIt(j.result)); } } catch (e) { if (panel.job === start.id) { panel.job = null; fill(box, h('p', { class: e.quiet ? 'dim' : 'warn' }, e.message)); } }
  }
  const short = p => p === win.home ? 'Home' : p.startsWith(win.home + '/') ? p.slice(win.home.length + 1) : p;
  const storage = guard(() => openPanel(`Storage: ${short(win.path)}`, '/api/files/usage', { path: win.path }, r => {
    const T = r.tree, own = n => n.size - (n.items || []).reduce((a, k) => a + k.size, 0), meter = (n, of) => h('i', { class: 'smeter' }, h('i', { style: { width: Math.max(1, n / Math.max(1, of) * 100) + '%' } }));
    const node = (n, of, depth) => { const kids = h('div', { class: 'skids', hidden: true }), open = () => { kids.hidden = !kids.hidden; b.setAttribute('aria-expanded', !kids.hidden); if (!kids.hidden && !kids.firstChild) fill(kids, (n.items || []).map(k => node(k, of, depth + 1)), own(n) > 0 && (n.items || []).length > 0 && h('div', { class: 'srow leaf' }, h('span', null, 'Files here and smaller folders'), h('small', null, size(own(n)))), h('button', { type: 'button', class: 'linkish', onclick: () => go(n.path) }, 'Open this folder')); };
      const b = h('button', { type: 'button', class: 'srow', 'aria-expanded': false, onclick: open }, h('span', null, n.name), h('small', null, `${size(n.size)}, ${plural(n.files, 'file')}`), meter(n.size, of)); return h('div', null, b, kids); };
    const files = r.largest.map(f => h('div', { class: 'pitem' }, h('button', { type: 'button', class: 'grow srv-m', onclick: () => go(dir(f.path)).then(() => { sel = new Set([f.path]); paint(); }) }, h('b', null, base(f.path)), h('small', null, `${short(dir(f.path))}, ${ago(f.mtime)}`)), h('small', null, size(f.size)), ibtn('trash', 'Move ' + base(f.path) + ' to the trash', guard(async e => { const row = e.currentTarget.parentNode; if (!await confirmBox(`Move “${base(f.path)}” to the trash?`, 'The space is free once you empty the trash.', 'Move to trash')) return; await post('/api/fs/trash', { path: f.path }); row.remove(); refreshFiles(); }))));
    const tabs = { folders: ['Folders', () => (T.items || []).length ? h('div', { class: 'stree' }, (T.items || []).map(k => node(k, T.size, 0)), own(T) > 0 && h('div', { class: 'srow leaf' }, h('span', null, 'Files here'), h('small', null, size(own(T))))) : h('p', { class: 'dim' }, 'There are no folders in here.')], files: ['Largest files', () => files.length ? h('div', { class: 'plist tight' }, files) : h('p', { class: 'dim' }, 'There are no files in here.')], types: ['Types', () => h('div', { class: 'stree' }, r.types.map(t => h('div', { class: 'srow leaf' }, h('span', null, t.ext === 'none' ? 'No ending' : t.ext), h('small', null, `${size(t.size)}, ${plural(t.files, 'file')}`), meter(t.size, T.size))))] };
    const seg = h('div', { class: 'seg' }), out = h('div'), show = k => { fill(seg, Object.entries(tabs).map(([i, [l]]) => h('button', { type: 'button', class: i === k ? 'on' : '', 'aria-pressed': i === k, onclick: () => show(i) }, l))); fill(out, tabs[k][1]()); }; show('folders');
    return [h('p', null, h('b', null, size(T.size)), ` in ${plural(r.files, 'file')}.`, r.partial && h('span', { class: 'warn' }, r.partial === 'time' ? ' Stopped after 5 minutes, so this is not everything.' : ' Stopped after 400,000 items, so this is not everything.')), h('p', { class: 'dim' }, 'Sizes of the files themselves. POCKET OS’s own data is in System Monitor.'), seg, out];
  }));
  const duplicates = guard(() => openPanel(`Duplicates: ${short(win.path)}`, '/api/files/duplicates', { path: win.path }, r => {
    if (!r.groups.length) return [h('p', null, `No duplicates among ${plural(r.scanned, 'file')}.`), r.partial && h('p', { class: 'warn' }, 'The search stopped early, so there may be some.'), h('p', { class: 'dim' }, 'Files under 1 KB, node_modules, .git and similar folders are not checked.')];
    const gone = new Map(), sum = h('span', { class: 'grow' }), go2 = btn('Move to trash', guard(async () => { const g = r.groups.filter(x => gone.get(x).size).map(x => ({ sha256: x.sha256, remove: [...gone.get(x)], keep: x.files.map(f => f.path).filter(p => !gone.get(x).has(p)) })), n = g.reduce((a, x) => a + x.remove.length, 0); if (!await confirmBox(`Move ${plural(n, 'copy').replace('copys', 'copies')} to the trash?`, 'Each kept file is read once more first. If it changed, its copies stay.', 'Move to trash')) return; const res = await runJob('/api/files/trash-duplicates', { groups: g }, 'Checking and moving'); if (!res) return; const m = new Set(res.moved.map(x => x.path)); r.groups = r.groups.map(x => ({ ...x, files: x.files.filter(f => !m.has(f.path)) })).filter(x => x.files.length > 1); refreshFiles(); fill(box, list2()); if (res.refused.length) problems(`${plural(res.refused.length, 'file')} left alone`, res.refused.map(x => [base(x.path), x.why])); else toast(`${plural(res.moved.length, 'file')} moved to the trash`, 'good', { action: 'Undo', run: guard(async () => { for (const x of res.moved) await post('/api/fs/restore', { id: x.id }); refreshFiles(); toast('Restored', 'good'); }) }); }), { class: 'primary' });
    const count = () => { let n = 0, b = 0; for (const [g, s] of gone) { n += s.size; b += s.size * g.size; } sum.textContent = n ? `${n} chosen, ${size(b)}` : 'Tick the copies you don’t need'; go2.disabled = !n; };
    const list2 = () => { gone.clear(); r.groups.forEach(g => gone.set(g, new Set())); count(); return r.groups.length ? r.groups.slice(0, 200).map(g => { const s = gone.get(g), el = h('div', { class: 'dgroup' }, h('div', { class: 'row nowrap' }, h('b', { class: 'grow' }, `${g.files.length} copies, ${size(g.size)} each`), btn('Keep oldest', () => { s.clear(); boxes.forEach((c, i) => { c.input.checked = i > 0; if (i) s.add(g.files[i].path); }); count(); }, { class: 'quiet' }))), boxes = g.files.map(f => { const c = check([short(f.path), h('small', null, ago(f.mtime))], false, on => { if (on && s.size === g.files.length - 1) { c.input.checked = false; return toast('At least one copy has to stay', 'warn'); } on ? s.add(f.path) : s.delete(f.path); count(); }); return c; }); el.append(...boxes); return el; }) : h('p', null, 'No duplicates are left.'); };
    const box = h('div'); fill(box, list2());
    return [h('p', null, `${plural(r.groups.length, 'group')} of identical files. Removing the extra copies would free ${size(r.wasted)}.`), r.partial && h('p', { class: 'warn' }, 'The search stopped early, so there may be more.'), h('p', { class: 'dim' }, 'Compared by the SHA-256 of their whole content. Hard links are not listed, because they take no extra space.'), box, h('div', { class: 'dbar' }, sum, go2)];
  }));
  const later = debounce(() => find(), 300);
  search.addEventListener('input', () => { query = search.value.trim(); if (inTrash()) return; if (searching()) later(); else { later.cancel(); results = null; seqn++; draw(); } });
  list.addEventListener('keydown', e => {
    const items = shown(), i = items.findIndex(x => id(x) === anchor), cur = items[i], per = settings.view === 'grid' && !results ? Math.max(1, Math.floor(list.clientWidth / 104)) : 1;
    const to = { ArrowDown: i + per, ArrowUp: i - per, ArrowRight: per > 1 ? i + 1 : null, ArrowLeft: per > 1 ? i - 1 : null, Home: 0, End: items.length - 1 }[e.key];
    if (e.altKey || (e.ctrlKey && !mod(e))) return;
    if (mod(e)) { const f = { c: () => sel.size && cut('copy'), x: () => sel.size && cut('move'), v: () => clip && paste(), a: () => { sel = new Set(items.map(id)); paint(); }, ArrowUp: () => data.parent && go(data.parent), ArrowDown: () => cur && act(cur), Backspace: () => sel.size && trash(), f: () => search.focus() }[e.key]; if (!f) return; f(); }
    else if (to != null) { const t = items[Math.max(0, Math.min(items.length - 1, to))]; if (t) { anchor = id(t); sel = new Set([anchor]); paint(); const el = list.querySelector('.sel'); el && el.scrollIntoView({ block: 'nearest' }); } }
    else if (e.key === 'Enter' && cur && !inTrash()) act(cur); else if (e.key === 'F2' && cur) rename(cur); else if (e.key === 'Delete' && sel.size && !inTrash()) trash(); else if (e.key === 'Backspace' && data.parent) go(data.parent); else if (e.key === 'Escape') { sel.clear(); selecting = false; draw(); } else if (e.key === ' ' && cur && !inTrash()) quickLook(cur).catch(fail); else return;
    e.preventDefault(); e.stopPropagation();
  });
  onContext(list, at => menu(at, [...newItems(), '-', { label: 'Paste', icon: 'docs', disabled: !clip || inTrash(), run: paste }, { label: 'Terminal here', icon: 'terminal', disabled: inTrash(), run: () => openApp('terminal', { cwd: win.path }) }, { label: 'Refresh', icon: 'refresh', run: () => load() }]));
  list.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); list.classList.add('drop'); } }); list.addEventListener('dragleave', () => list.classList.remove('drop'));
  list.addEventListener('drop', e => { e.preventDefault(); list.classList.remove('drop'); if (!inTrash()) send([...e.dataTransfer.files]); });
  new ResizeObserver(() => { win.body.classList.toggle('roomy', roomy()); if (data) showPane(); }).observe(win.body);
  win.save = () => ({ path: win.path }); win.onfocus = () => list.focus({ preventScroll: true });
  win.cleanup.push(onSettings(p => { if (!data) return; if ('view' in p || 'hidden' in p) draw(); if ('favorites' in p) drawSide(data); }), () => { panel.job && post('/api/files/cancel', { id: panel.job }).catch(() => {}); ups && ups.x && (ups.stop = true, ups.x.abort()); });
  win.beforeClose = async () => !ups || confirmBox('Stop the upload?', 'Files that have not finished uploading are not saved.', 'Stop and close');
  await go(params.path || '~', true);
  if (params.select) { sel = new Set([params.select]); draw(); const el = list.querySelector('.sel'); el && el.scrollIntoView({ block: 'center' }); }
  if (params.view === 'storage') storage();
}
