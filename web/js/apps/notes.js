// Notes: a library over ordinary Markdown files in Documents/Notes, with tags, links and search.
import { h, fill, icon, addIcons, ibtn, btn, menu, onContext, toast, guard, fail, dialog, confirmBox, promptBox, field, select, check, base, dir, join, ago, empty, spinner, debounce } from '../ui.js';
import { get, post, upload, download, wsKey, link } from '../api.js';
import { openApp, saveSession } from '../wm.js';
import { refreshFiles } from './files.js';
import { mdEditor, embedImages, htmlPage, saveBlob, bodyOf } from './mdedit.js';
import { toHtml, norm } from './md.js';

addIcons({ star: 'M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 1-5.7-4.1-4 5.7-.8z', pin: 'M9 4h6l-1 6 3.5 3.5h-11L10 10zM12 13.5V20', tag: 'M4 4h8l8 8-8 8-8-8zM8 8h.01', calendar: 'M4 6h16v14H4zM4 10h16M8 3.5V7M16 3.5V7', bolt: 'M13 3 5 13.5h6L10 21l8-10.5h-6z' });
const two = n => String(n).padStart(2, '0'), isoDay = (d = new Date()) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const WIKI = /\[\[([^[\]|#\n\\]*)(#[^[\]|\n\\]*)?(?:\\?\|([^[\]\n]*))?\]\]/g, TAG = /(^|[^\p{L}\p{N}_&/#[])#([\p{L}\p{N}][\p{L}\p{N}_/-]{0,60})/gu;
const same = s => s.normalize('NFC').trim().toLowerCase();

// Turns [[links]] and #tags in already sanitised HTML into elements. Code is left as it is.
export function linkify(root, makeLink, makeTag) {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), texts = []; while (w.nextNode()) if (!w.currentNode.parentElement?.closest('a,code,pre')) texts.push(w.currentNode);
  for (const n of texts) {
    const s = n.data, hits = []; let m; if (!s.includes('[[') && !s.includes('#')) continue; WIKI.lastIndex = TAG.lastIndex = 0;
    while ((m = WIKI.exec(s))) if (m[1].trim() || m[2]) hits.push([m.index, m[0].length, makeLink(m[1].trim(), (m[2] || '').slice(1), m[3] || (m[1].trim() || m[2].slice(1)))]);
    while (makeTag && (m = TAG.exec(s))) { const t = m[2].replace(/[/-]+$/, ''), at = m.index + m[1].length; if (!/^\d*$/.test(t) && !hits.some(x => at >= x[0] && at < x[0] + x[1])) hits.push([at, t.length + 1, makeTag(t)]); }
    if (!hits.length) continue; hits.sort((a, b) => a[0] - b[0]); const out = []; let p = 0; for (const [at, len, el] of hits) { out.push(s.slice(p, at), el); p = at + len; } n.replaceWith(...out, s.slice(p));
  }
}

export async function notes(win, params) {
  let lib = { items: [], tags: [], folders: [], root: '' }, mode = params.mode || 'all', folder = '', tag = '', q = '', hits = null, info = null, cap = 200, last = 0;
  const E = mdEditor(win, { view: params.view, where: p => lib.root && p.startsWith(lib.root + '/') ? dir(p).slice(lib.root.length + 1) || 'Notes' : dir(p), complete: [suggest],
    blank: h('div'), panels: [['links', 'Links', drawLinks]], buttons: [['[[ ]]', () => { E.wrap('[[', ']]'); }, 'Link to a note'], ['#', () => { E.wrap('#', ''); }, 'Tag']],
    decorate: el => linkify(el, (t, part, label) => h('a', { href: '#', class: 'wiki' + (known(t) === null ? ' new' : ''), data: { t, part } }, label), t => h('a', { href: '#', class: 'tagl', data: { tag: t } }, '#' + t)),
    onName: d => { const c = d && card(d.path); E.name.textContent = d ? (c ? c.title : base(d.path).replace(/\.\w+$/, '')) : 'Notes'; win.title(E.name.textContent); star.disabled = !d; star.classList.toggle('lit', !!(c && c.fav)); },
    onOpen: (d, again) => { if (!again) info = null; drawList(); win.el.classList.remove('side-on'); look().catch(() => {}); }, onSaved: d => { bump(d.path); look().catch(() => {}); } });
  const star = ibtn('star', 'Favourite', guard(() => mark(E.d.path, 'fav')));
  const side = h('nav', { class: 'side docs-side', 'aria-label': 'Notes' }), search = h('input', { type: 'search', placeholder: 'Search notes, or #tag', 'aria-label': 'Search notes', autocapitalize: 'off', spellcheck: false }), listEl = h('div', { class: 'dl' });
  const pick = h('input', { type: 'file', multiple: true, accept: '.md,.markdown,.txt,.zip,text/plain,application/zip', hidden: true, onchange: () => bring([...pick.files]) });
  fill(side, h('div', { class: 'pad' }, search), listEl);
  fill(win.body, h('div', { class: 'bar' }, ibtn('side', 'Show or hide the list of notes', () => { win.el.classList.toggle('side-off'); win.el.classList.toggle('side-on'); }), E.name, star, E.vb, E.pb, ibtn('bolt', 'Quick capture', () => capture()), ibtn('plus', 'New note', () => create()), ibtn('more', 'Notes menu', e => menu(e.currentTarget, items(e.currentTarget)))), h('div', { class: 'split' }, side, E.col, E.side), pick);

  const card = p => lib.items.find(i => i.path === p), stem = p => base(p).replace(/\.(md|markdown|txt)$/i, '');
  const known = t => { const k = same(t); if (!k) return ''; const x = info && info.links.find(l => same(l.target) === k); if (x) return x.path; const c = lib.items.find(i => same(stem(i.path)) === k || same(i.title) === k); return c ? c.path : info ? undefined : ''; };

  // -- library
  let loading = null;
  const load = () => loading = loading || (async () => { try {
    for (let n = 0; n < 400; n++) {
      const r = await get('/api/notes'); if (win.closed) return; lib = r; last = Date.now(); drawList(); drawBlank(); E.chrome();
      if (!r.left) break; toast(`Reading your notes: ${r.total - r.left} of ${r.total}`);
    }
    if (lib.partial) toast('This folder is very large, so only a part of it is listed.', 'warn');
  } finally { loading = null; } })();
  const refresh = async () => { await load(); if (q) await find(); await E.checkDisk(); await look(); };
  function bump(p) { const c = card(p); if (!c) return load().catch(() => {}); c.mtime = Date.now() / 1000; const t = E.text(), m = bodyOf(t).match(/^#[ \t]+(.+?)[ \t#]*$/m); if (m && !/^---/.test(t)) c.title = m[1]; lib.items.sort((a, b) => b.mtime - a.mtime); drawList(); E.chrome(); }
  async function look() { const d = E.d; if (!d || !lib.root || !d.path.startsWith(lib.root + '/')) { info = null; return; } const r = await get('/api/notes/info', { path: d.path }).catch(e => { if (e.status !== 404) throw e; }); if (E.d !== d || !r) return; info = r; const i = lib.items.findIndex(x => x.path === d.path); if (i >= 0) lib.items[i] = r.card; E.repaint(); if (E.lastPanel === 'links') E.drawPanel(); }
  const find = async () => { const want = q; if (!want) { hits = null; return drawList(); } const r = await get('/api/notes/search', { q: want }); if (want !== q || win.closed) return; hits = r.items; drawList(); };
  search.addEventListener('input', debounce(() => { q = search.value.trim(); cap = 200; find().catch(fail); }, 280));

  const mark = async (p, k) => { const c = card(p); if (!c) return toast('Save this note in Documents/Notes first.'); c[k] = !c[k]; drawList(); E.chrome(); try { await post('/api/notes/mark', { path: p, [k]: c[k] }); } catch (e) { c[k] = !c[k]; drawList(); E.chrome(); throw e; } };
  const row = c => { const b = h('button', { type: 'button', class: 'nt' + (E.d && E.d.path === c.path ? ' on' : ''), onclick: guard(() => E.open(c.path)) }, h('span', null, c.pin && icon('pin', 13), c.fav && icon('star', 13), c.title), h('small', null, q && c.snippet ? c.snippet : [ago(c.mtime), c.preview].filter(Boolean).join('  ')));
    onContext(b, at => menu(at, noteItems(c.path))); return b; };
  const noteItems = p => { const c = card(p) || {}; return [{ label: c.pin ? 'Unpin' : 'Pin to the top', icon: 'pin', run: guard(() => mark(p, 'pin')) }, { label: c.fav ? 'Remove from favourites' : 'Add to favourites', icon: 'star', run: guard(() => mark(p, 'fav')) }, { label: 'Rename', icon: 'docs', run: () => rename(p) }, { label: 'Move to a folder', icon: 'folder', run: () => move(p) }, { label: 'Show in Files', icon: 'files', run: () => openApp('files', { path: dir(p), fresh: true }) }, '-', { label: 'Move to trash', icon: 'trash', danger: true, run: () => trash(p) }]; };
  function drawList() {
    const y = side.scrollTop, seg = h('div', { class: 'seg' }, [['all', 'All'], ['folders', 'Folders'], ['tags', 'Tags'], ['fav', 'Starred']].map(([k, l]) => h('button', { type: 'button', class: mode === k ? 'on' : '', 'aria-pressed': mode === k, onclick: () => { if (mode === k) folder = tag = ''; mode = k; cap = 200; if (q) { q = search.value = ''; hits = null; } drawList(); saveSession(); } }, l)));
    const show = list => [list.slice(0, cap).map(row), list.length > cap && btn(`Show more (${list.length - cap})`, () => { cap += 300; drawList(); }, { class: 'quiet' })], none = t => h('p', { class: 'dim pad' }, t);
    const I = lib.items, pinned = l => [...l.filter(c => c.pin), ...l.filter(c => !c.pin)]; let out;
    if (hits) out = hits.length ? show(hits) : none('No notes contain all of that.');
    else if (mode === 'folders') { const pre = folder ? folder + '/' : '', subs = lib.folders.filter(f => f.startsWith(pre) && !f.slice(pre.length).includes('/')), here = I.filter(c => dir('/' + c.rel) === '/' + folder);
      out = [folder && h('button', { type: 'button', class: 'fl', onclick: () => { folder = folder.includes('/') ? dir(folder) : ''; drawList(); } }, icon('up', 17), h('span', null, folder)), subs.map(f => h('button', { type: 'button', class: 'fl', onclick: () => { folder = f; cap = 200; drawList(); } }, icon('folder', 17), h('span', null, base(f)), h('small', null, I.filter(c => c.rel.startsWith(f + '/')).length))), show(pinned(here)), !subs.length && !here.length && none('This folder is empty. New notes are made here while it is open.'), btn('New folder', newFolder, { class: 'quiet', icon: 'plus' })]; }
    else if (mode === 'tags') { const k = same(tag); out = tag ? [h('button', { type: 'button', class: 'fl', onclick: () => { tag = ''; drawList(); } }, icon('back', 17), h('span', null, '#' + tag)), show(pinned(I.filter(c => c.tags.some(t => same(t) === k || same(t).startsWith(k + '/')))))] : lib.tags.length ? h('div', { class: 'chips' }, lib.tags.map(t => h('button', { type: 'button', class: 'chip', onclick: () => { tag = t.tag; cap = 200; drawList(); } }, '#' + t.tag, h('small', null, t.count)))) : none('Write #something in a note and the tag appears here.'); }
    else { const l = pinned(mode === 'fav' ? I.filter(c => c.fav) : I); out = l.length ? show(l) : none(mode === 'fav' ? 'Tap the star above a note to keep it here.' : 'No notes yet. Start one with the plus button.'); }
    fill(listEl, seg, out); side.scrollTop = y;
  }
  const drawBlank = () => fill(E.blank, empty('docs', lib.items.length ? 'Pick a note, or start one' : 'Your notes live here', 'Notes are ordinary Markdown files in Documents/Notes. Link them with [[double brackets]] and sort them with #tags.', btn('New note', () => create(), { class: 'primary' }), btn('Today’s note', () => daily()), !lib.items.length && btn('Import', () => pick.click()), !lib.items.length && win.legacy > 0 && btn(`Copy ${win.legacy} from the terminal app`, legacy)));
  const legacy = guard(async () => { const r = await post('/api/notes/export', { folder: lib.root }); toast(`${r.made} notes copied`, 'good'); win.legacy = 0; await load(); });

  // -- links
  function drawLinks(el) {
    if (!info) return E.d && lib.root && !E.d.path.startsWith(lib.root + '/') ? fill(el, h('p', { class: 'dim pad' }, 'Links and tags work for notes in Documents/Notes.')) : (look().catch(() => {}), fill(el, spinner()));
    const go = p => guard(() => E.open(p));
    fill(el, h('h4', null, 'Linked from'), info.backlinks.length ? info.backlinks.map(b => h('button', { type: 'button', class: 'bk', onclick: go(b.path) }, b.title, h('small', null, b.text, b.count > 1 && ` (${b.count} links)`))) : h('p', { class: 'dim pad' }, 'No note links here yet.'),
      info.links.length > 0 && [h('h4', null, 'Links to'), info.links.map(l => h('button', { type: 'button', class: 'bk', onclick: l.path ? go(l.path) : guard(() => follow(l.target)) }, l.path && card(l.path) ? card(l.path).title : l.target, !l.path && h('small', null, 'Not written yet. Tap to create it.')))],
      info.card.tags.length > 0 && [h('h4', null, 'Tags'), h('div', { class: 'chips' }, info.card.tags.map(t => h('button', { type: 'button', class: 'chip', onclick: () => showTag(t) }, '#' + t)))]);
  }
  const showTag = t => { mode = 'tags'; tag = t; q = search.value = ''; hits = null; drawList(); win.el.classList.remove('side-off'); win.el.classList.add('side-on'); E.showPanel(''); };
  const follow = async (t, part) => {
    if (!t) return part && E.goHeading(part); const d = E.d, r = await get('/api/notes/resolve', { target: t, from: d.path }); if (E.d !== d) return;
    if (r.path) { if (await E.open(r.path) && part) E.goHeading(part); return; }
    if (await confirmBox(`Create “${t}”?`, 'There is no note with that name yet.', 'Create note', false)) { const at = t.split('/'), c = await post('/api/notes/create', { title: at.pop(), folder: at.join('/') || dir('/' + d.path.slice(lib.root.length + 1)).slice(1) }); await load(); if (await E.open(c.path)) E.focusEnd(); }
  };
  E.pre.addEventListener('click', e => {
    const a = e.target.closest('a'); if (!a) return; const stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (a.dataset.tag) { stop(); showTag(a.dataset.tag); } else if (a.classList.contains('wiki')) { stop(); guard(follow)(a.dataset.t, a.dataset.part); }
    else { let u = a.getAttribute('href') || ''; if (!u || /^([a-z]+:|#|\/)/i.test(u)) return; try { u = decodeURI(u); } catch { /* keep as written */ } const p = norm(dir(E.d.path) + '/' + u.split('#')[0]); if (card(p)) { stop(); guard(() => E.open(p))(); } }
  }, true);
  function suggest(c) {
    const m = c.matchBefore(/\[\[[^[\]|#\n]*/); if (m) {
      const has = {}; lib.items.forEach(i => { const k = same(stem(i.path)); has[k] = (has[k] || 0) + 1; });
      return { from: m.from + 2, validFor: /^[^[\]|#\n]*$/, options: lib.items.slice(0, 2000).map(i => { const s = stem(i.path), name = has[same(s)] > 1 ? i.rel.replace(/\.\w+$/, '') : s; return { label: name, detail: same(i.title) !== same(s) ? i.title.slice(0, 40) : dir('/' + i.rel).slice(1), apply: (v, o, from, to) => { const end = v.state.sliceDoc(to, to + 2) === ']]'; v.dispatch({ changes: { from, to, insert: name + (end ? '' : ']]') }, selection: { anchor: from + name.length + 2 } }); } }; }) }; }
    const t = c.matchBefore(/(?:^|[\s(])#[\p{L}\p{N}_/-]+/u); if (t) return { from: t.from + t.text.indexOf('#') + 1, validFor: /^[\p{L}\p{N}_/-]*$/u, options: lib.tags.map(x => ({ label: x.tag, detail: String(x.count) })) };
    return null;
  }

  // -- making, naming and moving
  const create = guard(async () => { const at = mode === 'folders' ? folder : '', r = await promptBox('New note', { label: 'Title', ok: 'Create', hint: at && `It goes into ${at}.`, run: v => post('/api/notes/create', { title: v, folder: at, text: mode === 'tags' && tag ? `# ${v}\n\n#${tag}\n\n` : undefined }) }); if (r && r.path) { await load(); if (await E.open(r.path)) E.focusEnd(); } });
  const daily = guard(async () => { const r = await post('/api/notes/daily', { date: isoDay() }); await load(); if (await E.open(r.path)) E.focusEnd(); });
  const newFolder = guard(async () => { const r = await promptBox('New folder', { ok: 'Create', run: v => post('/api/notes/folder', { name: (folder ? folder + '/' : '') + v }) }); if (r) { await load(); mode = 'folders'; folder = r.rel; drawList(); } });
  async function capture(text = '') {
    const t = h('textarea', { rows: 6, value: text, placeholder: 'A thought, a link, a list', 'aria-label': 'Text', style: { fontFamily: 'var(--sans)', fontSize: '16px' } }), to = select([['inbox', 'Inbox'], ['daily', 'Today’s note'], ['new', 'A new note']], 'inbox');
    const r = await dialog({ title: 'Quick capture', body: [t, field('Add to', to)], onopen: () => t.focus(), actions: [{ label: 'Cancel' }, { label: 'Save', class: 'primary', run: async () => { if (!await E.settle()) throw Error('Save the open note first.'); const n = new Date(); return post('/api/notes/capture', { text: t.value, to: to.value, date: isoDay(n), time: `${two(n.getHours())}:${two(n.getMinutes())}` }); } }] });
    if (r && r.path) { await load(); await E.checkDisk(); toast('Saved', 'good', { action: 'Open', run: guard(() => E.open(r.path)) }); }
  }
  async function change(p, to, update, title) {   // autosave waits, because this may rewrite the open note too
    const r = await E.exclusive(async () => { const x = await post('/api/notes/rename', { path: p, to, update, title }); if (E.d && E.d.path === p) E.renamed(x.path); return x; }); if (!r) return false;
    await load(); await E.checkDisk(); await look(); refreshFiles(); if (r.skipped.length) toast(`${r.skipped.length} note${r.skipped.length === 1 ? ' was' : 's were'} changed by something else and still use${r.skipped.length === 1 ? 's' : ''} the old name: ${r.skipped.map(stem).join(', ')}`, 'warn', { ms: 12000 }); else if (r.links) toast(`Updated ${r.links} link${r.links === 1 ? '' : 's'} in ${r.files} note${r.files === 1 ? '' : 's'}`, 'good'); return true;
  }
  const rename = guard(async p => {
    if (!await E.settle()) return; const n = await get('/api/notes/incoming', { path: p }), inp = h('input', { value: stem(p), autocomplete: 'off', spellcheck: false }), up = check(`Update ${n.links === 1 ? 'the link' : `all ${n.links} links`} to it, in ${n.items.length} note${n.items.length === 1 ? '' : 's'}`, true);
    await dialog({ title: 'Rename note', body: [field('Name', inp), n.links > 0 && [up, h('p', { class: 'dim' }, n.items.slice(0, 6).map(i => i.title).join(', ') + (n.items.length > 6 ? ` and ${n.items.length - 6} more` : ''))]], onopen: () => { inp.focus(); inp.select(); }, actions: [{ label: 'Cancel' }, { label: 'Rename', class: 'primary', run: async () => { const v = inp.value.trim(); if (!v) throw Error('Enter a name first.'); if (/[/\\[\]|#^]/.test(v)) throw Error('Leave out / \\ [ ] | # and ^, because links could not reach that name.'); const go = n.links > 0 && up.input.checked; await change(p, join(dir(p), v + (p.match(/\.(md|markdown|txt)$/i) || ['.md'])[0]), go, go || !n.links); } }] });
  });
  const move = guard(async p => { if (!await E.settle()) return; const at = dir(p).slice(lib.root.length + 1), s = select([['', 'Notes'], ...lib.folders.map(f => [f, f])], at), n = h('input', { placeholder: 'Optional', autocomplete: 'off' }); await dialog({ title: `Move “${stem(p)}”`, body: [field('Folder', s), field('New folder inside it', n)], actions: [{ label: 'Cancel' }, { label: 'Move', class: 'primary', run: async () => { let to = s.value; if (n.value.trim()) to = (await post('/api/notes/folder', { name: (to ? to + '/' : '') + n.value.trim() })).rel; if (to !== at) await change(p, join(to ? join(lib.root, to) : lib.root, base(p)), true, false); } }] }); });
  const trash = guard(async p => { const n = await get('/api/notes/incoming', { path: p }); if (!await confirmBox(`Move “${stem(p)}” to the trash?`, (n.links ? `${n.links} link${n.links === 1 ? '' : 's'} in other notes will lead nowhere. ` : '') + 'You can restore it from the trash in Files.', 'Move to trash')) return; const open = E.d && E.d.path === p; if (open && !await E.settle()) return; const r = await post('/api/fs/trash', { path: p }); if (open) E.forget(); await load(); refreshFiles(); toast('Moved to trash', '', { action: 'Undo', run: guard(async () => { await post('/api/fs/restore', { id: r.id }); await load(); }) }); });

  // -- in and out
  const bring = guard(async files => { pick.value = ''; let one; for (const f of files) { if (/\.zip$/i.test(f.name)) { toast(`Unpacking ${f.name}`); const r = await fetch('/api/notes/import?name=' + encodeURIComponent(f.name), { method: 'PUT', body: f, headers: { 'X-Pocket': decodeURIComponent(wsKey()) } }), j = await r.json().catch(() => ({})); if (!r.ok) throw Error(j.message || 'The import failed.'); toast(`${j.made} files imported into ${j.rel}${j.skipped ? `, ${j.skipped} left out` : ''}`, 'good', { ms: 8000 }); mode = 'folders'; folder = j.rel; } else if (/\.(md|markdown|txt)$/i.test(f.name)) { await post('/api/fs/mkdir', { path: lib.root, parents: true }); one = await upload(lib.root, f); } else toast(`${f.name} was left out. Import .md, .txt or .zip files.`, 'warn'); } await load(); if (one) { toast('Imported', 'good'); await E.open(one.path); } });
  const oneFile = guard(async () => {
    if (!await E.settle()) return; toast('Collecting your notes'); const all = []; let after = ''; for (;;) { const r = await get('/api/notes/bundle', { after }); all.push(...r.items); if (!r.more) break; after = r.items[r.items.length - 1].rel; }
    const id = new Map(); all.forEach((n, i) => { for (const k of [same(n.title), same(stem(n.path))]) id.set(k, i); }); const esc = s => { const e = document.createElement('i'); e.textContent = s; return e.innerHTML; }; let missed = 0, size = 0, cut = 0; const parts = [];
    for (const [i, n] of all.entries()) { cut += n.cut; let html = toHtml(bodyOf(n.text)); if (size < 40e6) { const r = await embedImages(html, n.path); html = r.html; missed += r.missed; } const t = document.createElement('template'); t.innerHTML = html; linkify(t.content, (to, _, label) => { const k = id.get(same(to.split('/').pop())); return k == null ? label : h('a', { href: '#n' + k }, label); }); size += t.innerHTML.length; parts.push(`<section id="n${i}"><p><small>${esc(n.rel)}</small></p>\n${t.innerHTML}\n</section><hr class="note-end">`); }
    saveBlob(`Notes ${isoDay()}.html`, htmlPage('Notes', `<h1>Notes</h1><ul>${all.map((n, i) => `<li><a href="#n${i}">${esc(n.title)}</a></li>`).join('')}</ul><hr class="note-end">${parts.join('\n')}`), 'text/html'); if (missed || cut) toast([missed && `${missed} pictures could not be included`, cut && `${cut} very long notes were shortened to 1 MB`].filter(Boolean).join(', ') + '.', 'warn');
  });
  const outMenu = at => menu(at, [{ head: 'All notes' }, { label: 'ZIP of all files', icon: 'packages', run: guard(async () => { if (await E.settle()) download('/api/fs/zip?path=' + encodeURIComponent(lib.root)); }) }, { label: 'One web page', icon: 'download', run: oneFile }, E.d && '-', E.d && { head: 'This note' }, E.d && { label: 'Export or print this note', icon: 'docs', run: () => E.exports(at) }]);
  const items = at => { const d = E.d; return [{ label: 'New note', icon: 'file', run: create }, { label: 'Today’s note', icon: 'calendar', run: daily }, { label: 'New folder', icon: 'folder', run: newFolder }, { label: 'Import', icon: 'upload', run: () => pick.click() }, { label: 'Export all notes', icon: 'download', disabled: !lib.items.length, run: () => outMenu(at) }, { label: 'Refresh', icon: 'refresh', run: guard(refresh) }, win.legacy > 0 && { label: `Copy ${win.legacy} notes from the terminal app`, icon: 'download', run: legacy }, '-', ...E.items(at), ...E.views(), ...(d && card(d.path) ? ['-', ...noteItems(d.path)] : [])]; };

  const back = () => { if (!document.hidden && link.state === 'online' && Date.now() - last > 20000) load().catch(() => {}); };   // notice what the terminal did
  document.addEventListener('visibilitychange', back); win.el.addEventListener('focusin', back); win.cleanup.push(() => document.removeEventListener('visibilitychange', back));
  win.save = () => ({ path: E.d && E.d.path, view: E.view, mode });
  win.receive = guard(async p => { if (p.create) create(); if (p.capture != null) capture(p.capture === true ? '' : String(p.capture)); if (p.daily) await daily(); if (p.path) await E.open(p.path); });
  E.lastPanel = 'links'; fill(listEl, spinner()); E.chrome(); get('/api/notes/legacy').then(r => { win.legacy = r.count; drawBlank(); }).catch(() => {});
  if (!params.path) win.el.classList.add('side-on'); await load();
  if (params.path) await E.open(params.path).catch(e => { if (e.status !== 404) fail(e); }); await win.receive({ ...params, path: null });
}
