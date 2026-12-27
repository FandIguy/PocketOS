import { h, fill, icon, ibtn, btn, menu, onContext, toast, guard, fail, dialog, confirmBox, promptBox, field, select, size, ago, base, dir, join, ext, empty, spinner, debounce } from '../ui.js';
import { get, post, upload, link } from '../api.js';
import { saveSession } from '../wm.js';
import { chooseFolder } from './files.js';
import '../creative/icons.js';
import { sections, mmss, inp, note, say } from '../creative/files.js';
import { makeThumb, loadImage, render, fileUrl, formatFor, NOOP } from '../creative/images.js';

export const KIND_ICON = { image: 'image', audio: 'note', video: 'film' };
const PAGE = 120;
const thumbs = new Map();       // path + mtime -> object URL, the most recent 400
const keep = (k, url) => { thumbs.delete(k); thumbs.set(k, url); if (thumbs.size > 400) { const [old, u] = thumbs.entries().next().value; thumbs.delete(old); URL.revokeObjectURL(u); } return url; };

export async function media(win, params) {
  let info = null, items = [], total = 0, view = params.view || 'all', sort = 'new', q = '', sel = new Set(), selecting = false, viewer = null, seq = 0, scanning = null, more = false;
  const nav = h('nav', { class: 'side', 'aria-label': 'Library' }), grid = h('div', { class: 'cr-grid', role: 'list' }), foot = h('div', { class: 'foot' }), status = h('div', { class: 'cr-strip', role: 'status', hidden: true });
  const search = inp({ type: 'search', placeholder: 'Search names and folders', 'aria-label': 'Search media', autocapitalize: 'off' });
  fill(win.body, h('div', { class: 'bar' }, h('div', { class: 'grow' }, search), ibtn('check', 'Select items', () => { selecting = !selecting; sel.clear(); paint(); }), ibtn('more', 'More', e => menu(e.currentTarget, moreItems()))), h('div', { class: 'split nav-split' }, nav, h('div', { class: 'col' }, status, grid, foot)));
  const album = () => view.startsWith('album:') ? info.albums.find(a => a.id === +view.slice(6)) : null;
  const name = () => album() ? album().name : { all: 'Media Library', image: 'Images', audio: 'Audio', video: 'Video', fav: 'Favourites' }[view];
  const loadInfo = async () => { info = await get('/api/media/info'); if (view.startsWith('album:') && !album()) view = 'all'; };
  const drawNav = () => sections(nav, [['all', 'Everything', 'grid', Object.values(info.counts).reduce((a, b) => a + b, 0)], ['image', 'Images', 'image', info.counts.image || 0], ['audio', 'Audio', 'note', info.counts.audio || 0], ['video', 'Video', 'film', info.counts.video || 0], ['fav', 'Favourites', 'star', info.favs], ...info.albums.map(a => ['album:' + a.id, a.name, 'folder', a.n]), ['new', 'New album', 'plus']],
    view, v => { if (v === 'new') return newAlbum(); view = v; sel.clear(); selecting = false; load(); });

  const load = guard(async (add) => {
    const n = ++seq; if (!add) more = false;
    const r = await get('/api/media/list', { kind: ['image', 'audio', 'video'].includes(view) ? view : null, fav: view === 'fav' ? 1 : null, album: view.startsWith('album:') ? view.slice(6) : null, q, sort, limit: PAGE, offset: add ? items.length : 0 });
    if (n !== seq || win.closed) return;
    items = add ? items.concat(r.items.filter(i => !items.some(x => x.path === i.path))) : r.items; total = r.total; more = false;
    if (!add) grid.scrollTop = 0; win.title(name()); saveSession(); drawNav(); paint();
  });
  const refresh = async () => { await loadInfo(); await load(); };

  // Previews are made here in the browser, one at a time, only for tiles on screen.
  let queue = [], busy = false;
  const seen = new IntersectionObserver(es => { for (const e of es) { const el = e.target; if (e.isIntersecting) { queue.push(el); pump(); } else queue = queue.filter(x => x !== el); } }, { root: grid, rootMargin: '150px' });
  const tail = new IntersectionObserver(es => { if (es[0].isIntersecting && items.length < total && !more) { more = true; load(true); } }, { root: grid, rootMargin: '400px' });
  async function pump() {
    if (busy) return; busy = true;
    while (queue.length && !win.closed && link.state === 'online') {
      const el = queue.shift(), it = el.item, k = it.path + it.mtime; if (!el.isConnected || el.done) continue; el.done = true; seen.unobserve(el);
      try {
        let url = thumbs.get(k);
        if (!url) { const blob = it.thumb ? await fetch('/api/media/thumb?path=' + encodeURIComponent(it.path)).then(r => r.ok ? r.blob() : null) : it.size > 60e6 && it.kind === 'image' ? null : await makeThumb(it); if (!blob) continue; it.thumb = true; url = URL.createObjectURL(blob); }
        keep(k, url); el.querySelector('.cr-pic').replaceChildren(h('img', { src: url, alt: '', draggable: false }));
      } catch { el.classList.add('nothumb'); }
    }
    busy = false;
  }
  function tile(it) {
    const el = h('button', { type: 'button', class: 'cr-tile' + (sel.has(it.path) ? ' sel' : ''), role: 'listitem', title: it.path, 'aria-label': it.name + (sel.has(it.path) ? ', selected' : '') },
      h('span', { class: 'cr-pic' }, icon(KIND_ICON[it.kind], 30)), h('span', { class: 'cr-name' }, it.name), it.fav && h('span', { class: 'cr-star', 'aria-label': 'Favourite' }, icon('star', 14)), it.kind !== 'image' && h('span', { class: 'cr-badge' }, it.meta && it.meta.dur ? mmss(it.meta.dur) : ext(it.name).toUpperCase()), selecting && h('span', { class: 'cr-tick' }, sel.has(it.path) && icon('check', 14)));
    el.item = it;
    const k = thumbs.get(it.path + it.mtime); if (k) { el.done = true; el.querySelector('.cr-pic').replaceChildren(h('img', { src: k, alt: '', draggable: false })); } else if (it.kind !== 'audio') seen.observe(el);
    el.addEventListener('click', e => { if (selecting || e.metaKey || e.ctrlKey) { selecting = true; sel.has(it.path) ? sel.delete(it.path) : sel.add(it.path); paint(); } else show(it.path); });
    onContext(el, at => { if (!sel.has(it.path)) sel = new Set([it.path]); selecting = sel.size > 1 || selecting; paint(); menu(at, actions([...sel])); });
    return el;
  }
  function paint() {
    const y = grid.scrollTop; seen.disconnect(); tail.disconnect(); queue = [];
    if (!items.length) fill(grid, q ? empty('search', 'No matches', 'No file or folder name contains that.') : view === 'fav' ? empty('star', 'No favourites yet', 'Open something and tap the star.') : album() ? empty('folder', 'This album is empty', 'Select items in the library, then choose Add to album. Files stay where they are.', btn('Show everything', () => { view = 'all'; load(); }))
      : scanning ? spinner('Looking for media') : empty('image', info.folders.length ? 'No media found' : 'No folders to look in', info.folders.length ? `Looked in ${info.folders.map(short).join(', ')}. Upload something, or choose other folders.` : 'Upload pictures or audio to start a Pictures folder, or choose folders you already have.', btn('Upload', () => picker.click(), { icon: 'upload', class: 'primary' }), btn('Choose folders', folders, { icon: 'folder' })));
    else { const end = h('div', { class: 'cr-tail' }); fill(grid, items.map(tile), end); tail.observe(end); }
    grid.scrollTop = y; const n = sel.size;
    fill(foot, h('span', { class: 'grow' }, selecting ? `${n} selected` : `${total} item${total === 1 ? '' : 's'}${info.partial ? ' (library is incomplete: over 30,000 files)' : ''}`), selecting ? [ibtn('star', 'Add to favourites', () => fav([...sel], true), { size: 17, disabled: !n }), ibtn('trash', 'Move to trash', () => trash([...sel]), { size: 17, disabled: !n }), btn('Actions', e => menu(e.currentTarget, actions([...sel])), { class: 'quiet', disabled: !n }), btn('Done', () => { selecting = false; sel.clear(); paint(); }, { class: 'quiet' })]
      : album() && album().missing > 0 && btn(`${album().missing} not found`, tidy, { class: 'quiet', title: 'Files that were moved, deleted, or are outside the library folders' }));
  }
  const short = p => p.startsWith(info.home) ? 'Home' + p.slice(info.home.length) : p;

  // -- scanning
  const scan = guard(async quiet => {
    if (scanning) return; scanning = {}; status.hidden = false; const me = scanning;
    try {
      let r = null; const t0 = Date.now();
      do { fill(status, h('i', { class: 'cr-spin' }), h('span', { class: 'grow' }, r ? `Looking for media: ${r.count} found so far` : 'Looking for media'), btn('Stop', () => { me.stop = true; }, { class: 'quiet' })); r = await post('/api/media/scan', { job: r && r.job }); if (win.closed) return; } while (!r.done && !me.stop && Date.now() - t0 < 9e5);
      scanning = null; await loadInfo(); await load();
      if (!r.done) { status.hidden = false; fill(status, h('span', { class: 'grow' }, 'Stopped early, so some files may be missing.'), btn('Scan again', () => scan(), { class: 'quiet' })); }
      else if (r.partial) { status.hidden = false; fill(status, h('span', { class: 'grow' }, `Only the first ${r.limit.toLocaleString()} files are listed. Choose smaller folders to see the rest.`), btn('Choose folders', folders, { class: 'quiet' })); }
      else { status.hidden = true; if (!quiet) toast(`${r.count} media files found`, 'good'); }
    } catch (e) { status.hidden = true; throw e; } finally { scanning = null; }
  });
  const folders = guard(async () => {
    let list = info.default ? null : [...info.folders, ...info.missing];
    const box = h('div', { class: 'plist tight' }), msg = note(''), draw = () => { fill(box, (list || info.folders).map(p => h('div', { class: 'pitem' }, h('span', { class: 'grow val' }, short(p), info.missing.includes(p) && h('small', { class: 'warn' }, 'Not found')), list && ibtn('close', 'Remove ' + base(p) + ' from the library', () => { list = list.filter(x => x !== p); draw(); }, { size: 16 }))), !(list || info.folders).length && h('p', { class: 'dim' }, 'None yet.')); say(msg, list ? 'Subfolders are included. Hidden folders and links are skipped.' : 'Using the defaults: Pictures, Music, Documents and every folder in Projects.'); }; draw();
    const r = await dialog({ title: 'Library folders', body: [box, h('div', { class: 'row' }, btn('Add a folder', guard(async () => { const p = await chooseFolder('Add a folder to the library', '~'); if (p) { list = [...new Set([...(list || info.folders), p])]; draw(); } }), { icon: 'plus' }), btn('Use the defaults', () => { list = null; draw(); })), msg], actions: [{ label: 'Cancel' }, { label: 'Save and scan', class: 'primary', run: () => post('/api/media/folders', { folders: list }) }] });
    if (r) { await loadInfo(); scan(); }
  });

  // -- organise
  const newAlbum = async paths => { const r = await promptBox('New album', { ok: 'Create', hint: 'An album is only a list. Files stay in their folders.', run: v => post('/api/media/album', { op: 'create', name: v }) }); if (!r) return; if (Array.isArray(paths)) await post('/api/media/album', { op: 'add', id: r.id, paths }); else view = 'album:' + r.id; await refresh(); if (Array.isArray(paths)) toast(`Added to ${r.name}`, 'good'); };
  const tidy = guard(async () => { const a = album(); if (await confirmBox('Remove missing files from this album?', `${a.missing} of its files were moved, are in the trash, or are outside the library folders. Only the album entries are removed.`, 'Remove entries', false)) { await post('/api/media/album', { op: 'tidy', id: a.id }); await refresh(); } });
  const fav = guard(async (paths, on) => { await post('/api/media/fav', { paths, on }); items.forEach(i => { if (paths.includes(i.path)) i.fav = on; }); await loadInfo(); drawNav(); paint(); });
  const rename = guard(async p => { const r = await promptBox('Rename', { value: base(p), stem: true, ok: 'Rename', run: v => { if (v.includes('/')) throw Error('Names can’t contain a slash.'); return post('/api/media/move', { from: p, to: join(dir(p), v) }); } }); if (r) { sel.clear(); await refresh(); return r.path; } });
  const renameMany = guard(async paths => {
    const stem = inp({ value: 'photo' }), from = inp({ inputMode: 'numeric', value: '1' }), ex = note(''), plan = () => { const n = parseInt(from.value) || 1, w = String(n + paths.length - 1).length, s = stem.value.trim(); if (!s || s.includes('/')) throw Error('Enter a name without a slash.'); return paths.map((p, i) => [p, `${s}-${String(n + i).padStart(Math.max(2, w), '0')}.${ext(p)}`]); };
    const draw = () => { try { say(ex, plan().slice(0, 3).map(x => x[1]).join(', ') + (paths.length > 3 ? ' and so on' : '')); } catch (e) { say(ex, e.message, true); } }; stem.oninput = from.oninput = draw; draw();
    const r = await dialog({ title: `Rename ${paths.length} files`, body: [field('Name', stem), field('Start at', from), ex], actions: [{ label: 'Cancel' }, { label: 'Rename', class: 'primary', run: async () => { const done = []; for (const [p, n] of plan()) { try { await post('/api/media/move', { from: p, to: join(dir(p), n) }); done.push(n); } catch (e) { await refresh(); throw Error(`${done.length} renamed, then stopped. ${e.message}`); } } return done.length; } }] });
    if (r) { sel.clear(); selecting = false; await refresh(); toast(`${r} files renamed`, 'good'); }
  });
  const moveTo = guard(async paths => { const to = await chooseFolder(paths.length > 1 ? `Move ${paths.length} files to` : 'Move to', dir(paths[0]), { ok: 'Move here' }); if (!to) return; let n = 0; try { for (const p of paths) if (dir(p) !== to) { await post('/api/media/move', { from: p, to: join(to, base(p)) }); n++; } toast(`${n} moved to ${base(to)}`, 'good'); } finally { sel.clear(); selecting = false; await refresh(); } if (!info.folders.some(f => to === f || to.startsWith(f + '/'))) toast('That folder is outside the library, so the files are no longer listed after the next scan.', 'warn'); });
  const trash = guard(async paths => {
    if (!await confirmBox(paths.length > 1 ? `Move ${paths.length} files to the trash?` : `Move “${base(paths[0])}” to the trash?`, 'You can restore them from the trash in Files.', 'Move to trash')) return false;
    const ids = []; try { for (const p of paths) ids.push((await post('/api/media/trash', { path: p })).id); } finally { sel.clear(); selecting = false; await refresh(); }
    toast(ids.length > 1 ? `${ids.length} files moved to trash` : 'Moved to trash', '', { action: 'Undo', run: guard(async () => { const back = []; for (const id of ids) back.push((await post('/api/fs/restore', { id })).path); await post('/api/media/added', { paths: back }); await refresh(); }) }); return true;
  });
  const cleanCopies = guard(async paths => {
    const pics = paths.filter(p => /\.(jpe?g|png|webp|heic|heif|avif|bmp)$/i.test(p)), side = select([['0', 'Same size'], ['3000', '3000 pixels'], ['2048', '2048 pixels'], ['1280', '1280 pixels'], ['800', '800 pixels']], '0'), msg = note('Location, camera details and every other hidden tag are left out. The originals are not changed.');
    const r = await dialog({ title: `Clean copies of ${pics.length} picture${pics.length === 1 ? '' : 's'}`, body: [field('Longest side', side), msg], actions: [{ label: 'Cancel' }, { label: 'Make copies', class: 'primary', run: async () => { const made = []; let cut = 0; for (const p of pics) { say(msg, `${made.length + 1} of ${pics.length}: ${base(p)}`); const img = await loadImage(fileUrl(p)), type = formatFor(p), x = await render(img, { ...NOOP, side: +side.value }, type, .9); if (!+side.value && x.w * x.h < img.naturalWidth * img.naturalHeight) cut++; img.src = ''; const e = await upload(dir(p), x.blob, `${base(p).replace(/\.\w+$/, '')} clean.${x.ext}`); made.push(e.path); } await post('/api/media/added', { paths: made }); return { n: made.length, cut }; } }] });
    if (r) { selecting = false; sel.clear(); await refresh(); toast(`${r.n} copies saved next to the originals${r.cut ? `. ${r.cut} were made smaller, because iOS limits pictures here to 16 megapixels` : ''}`, 'good'); }
  });
  const actions = paths => { const one = paths.length === 1 && items.find(i => i.path === paths[0]), all = paths.every(p => (items.find(i => i.path === p) || {}).fav);
    return [one && { label: 'Open', icon: 'eye', run: () => show(one.path) }, { label: all ? 'Remove from favourites' : 'Add to favourites', icon: 'star', run: () => fav(paths, !all) }, { label: 'Add to album', icon: 'plus', run: () => addTo(paths) }, album() && { label: 'Remove from this album', icon: 'close', run: guard(async () => { await post('/api/media/album', { op: 'remove', id: album().id, paths }); sel.clear(); await refresh(); }) }, '-',
      one ? { label: 'Rename', icon: 'docs', run: () => rename(one.path) } : { label: 'Rename in sequence', icon: 'docs', run: () => renameMany(paths) }, { label: 'Move to folder', icon: 'folder', run: () => moveTo(paths) }, paths.some(p => (items.find(i => i.path === p) || {}).kind === 'image') && { label: 'Copies without metadata', icon: 'image', run: () => cleanCopies(paths) }, '-', { label: 'Move to trash', icon: 'trash', danger: true, run: () => trash(paths) }]; };
  const addTo = paths => { const box = foot.getBoundingClientRect(); menu({ x: box.left + 20, y: box.top - 200 }, [{ head: 'Add to album' }, ...info.albums.map(a => ({ label: a.name, icon: 'folder', run: guard(async () => { await post('/api/media/album', { op: 'add', id: a.id, paths }); selecting = false; sel.clear(); await refresh(); toast(`Added to ${a.name}`, 'good'); }) })), { label: 'New album', icon: 'plus', run: () => newAlbum(paths) }]); };
  const moreItems = () => [{ label: 'Upload from iPhone', icon: 'upload', run: () => picker.click() }, { label: 'Scan again', icon: 'refresh', run: () => scan() }, { label: 'Library folders', icon: 'folder', run: folders }, '-', ...[['new', 'Newest first'], ['old', 'Oldest first'], ['name', 'By name'], ['size', 'Largest first']].map(([k, l]) => ({ label: l, icon: 'list', on: sort === k, run: () => { sort = k; load(); } })),
    ...(album() ? ['-', { label: 'Rename album', icon: 'docs', run: async () => { const a = album(); if (await promptBox('Rename album', { value: a.name, ok: 'Rename', run: v => post('/api/media/album', { op: 'rename', id: a.id, name: v }) })) refresh().catch(fail); } }, { label: 'Delete album', icon: 'trash', danger: true, run: guard(async () => { const a = album(); if (await confirmBox(`Delete the album “${a.name}”?`, 'The files in it are not touched.', 'Delete album')) { await post('/api/media/album', { op: 'delete', id: a.id }); view = 'all'; await refresh(); } }) }] : []), '-', { label: 'Clear cached previews', icon: 'trash', run: guard(async () => { const r = await post('/api/media/thumbs/clear'); items.forEach(i => { i.thumb = false; }); toast(`Freed ${size(r.freed)}. Previews are made again when needed.`); }) }];
  const picker = h('input', { type: 'file', multiple: true, accept: 'image/*,audio/*,video/*,.flac,.wav,.aiff', hidden: true, onchange: guard(async () => {
    const list = [...picker.files]; picker.value = ''; const made = [];
    try { for (const f of list) { const to = info.home + (/^audio/.test(f.type) || /\.(flac|wav|aiff?|mp3|ogg|opus|m4a)$/i.test(f.name) ? '/Music' : '/Pictures'); await post('/api/fs/mkdir', { path: to, parents: true }); toast(`Uploading ${f.name}`); made.push((await upload(to, f)).path); } }
    finally { if (made.length) { await post('/api/media/added', { paths: made }); await refresh(); toast(`${made.length} saved in ${[...new Set(made.map(p => short(dir(p))))].join(' and ')}`, 'good'); } }
  }) }); win.body.append(picker);

  const show = guard(async path => {
    const { openViewer } = await import('../creative/viewer.js'); if (viewer) viewer.close();
    viewer = openViewer(win, { get items() { return items; }, path, fav, rename, trash, addTo, moveTo, reload: refresh, loadMore: async () => { if (items.length < total) await load(true); }, onclose: p => { viewer = null; win.title(name()); const el = [...grid.children].find(x => x.item && x.item.path === p); if (el) { el.scrollIntoView({ block: 'nearest' }); el.focus({ preventScroll: true }); } } });
  });
  const later = debounce(() => load(), 250); search.addEventListener('input', () => { q = search.value.trim(); later(); });
  grid.addEventListener('keydown', e => {
    const t = [...grid.querySelectorAll('.cr-tile')], i = t.indexOf(document.activeElement); if (i < 0 || e.metaKey || e.ctrlKey || e.altKey) return; const per = Math.max(1, Math.round(grid.clientWidth / (t[0].offsetWidth + 6)));
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, ArrowDown: i + per, ArrowUp: i - per, Home: 0, End: t.length - 1 }[e.key]; if (to == null) { if (e.key === 'Delete' || e.key === 'Backspace') trash([t[i].item.path]); else if (e.key === 'F2') rename(t[i].item.path); else return; } else { const x = t[Math.max(0, Math.min(t.length - 1, to))]; x.focus(); } e.preventDefault();
  });
  win.save = () => ({ view }); win.receive = p => { if (p.path) show1(p.path); };
  win.beforeClose = async () => !viewer || await viewer.leave(); win.dirty = () => !!viewer && viewer.dirty();
  const show1 = guard(async p => { if (!items.some(i => i.path === p)) { const st = await get('/api/media/meta', { path: p }); items = [{ path: st.path, name: st.name, kind: KIND_ICON && (/\.(mp3|wav|m4a|aac|ogg|oga|opus|flac|aiff?)$/i.test(p) ? 'audio' : /\.(mp4|m4v|mov|webm)$/i.test(p) ? 'video' : 'image'), size: st.size, mtime: st.mtime, meta: st.meta, fav: false }, ...items]; p = st.path; } await show(p); });
  win.cleanup.push(() => { seen.disconnect(); tail.disconnect(); });
  fill(grid, spinner()); await loadInfo(); await load(); if (win.closed) return;
  if (params.path) await show1(params.path);
  if (!info.scanned || Date.now() / 1000 - info.scanned > 600) scan(true);
}
