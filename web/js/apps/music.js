import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, confirmBox, promptBox, field, select, check, base, dir, join, ago, empty, spinner, keepFocus } from '../ui.js';
import { get, post } from '../api.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder } from './files.js';
import '../creative/icons.js';
import { Doc, Problem, problemBox, saveLabel, bindDocs, sections, mmss, secs, slug, uid, arr, isObj, str, inp, area, grow, note, say } from '../creative/files.js';
import { fileUrl } from '../creative/images.js';
import { lyricLines, pretty, TONICS, parseSig } from '../creative/theory.js';
import * as Tools from '../creative/musictools.js';

const KIND = { single: 'Single', ep: 'EP', album: 'Album' }, STATUS = ['Idea', 'Writing', 'Recording', 'Mixing', 'Mastering', 'Finished'];
const BASIC = `## Writing
- Main idea recorded
- Structure decided
- Lyrics finished or left out on purpose
## Arrangement
- Intro, transitions and ending
- Every part earns its place
## Sound design
- Main sounds chosen
- Drums chosen and layered
## Recording
- Final takes recorded
- Edits and tuning done
## Mix
- Levels and panning
- Low end checked on small speakers and headphones
- Compared with a reference track
## Master
- Loudness and peaks checked
- Listened from start to end without stopping
## Release
- Title, credits and artwork
- Final files exported and backed up`;
const HEAVY = `## Writing
- Riffs recorded with a click
- Structure decided
- Lyrics written and timed
## Arrangement
- Tempo map and tuning written down
- Breakdown and transitions rehearsed
## Sound design
- Guitar and bass tones chosen
- Drum samples or kit chosen
## Recording
- Drums
- Rhythm guitars, double tracked and in tune
- Bass
- Leads
- Vocals and gang vocals
## Mix
- Kick and bass leave room for each other
- Guitars tight below 100 Hz
- Vocals clear over the wall of sound
## Master
- Loudness and peaks checked
- Gaps and order checked in one listen
## Release
- Title, credits and artwork
- Final files exported and backed up`;
const parseList = t => { let g = 'General'; return t.split('\n').flatMap(l => { const a = /^#+\s*(.+)/.exec(l); if (a) { g = a[1].trim(); return []; } const b = l.replace(/^\s*[-*]\s*(\[.\]\s*)?/, '').trim(); return b ? [{ group: g, text: b, done: false }] : []; }); };
const showList = items => { let g; return items.map(i => (i.group !== g ? `## ${g = i.group}\n` : '') + '- ' + i.text).join('\n'); };
const checkProject = d => !isObj(d) ? 'It should contain one project, inside { and }.' : d.tracks != null && !Array.isArray(d.tracks) ? '“tracks” should be a list.' : (d.tracks || []).some(t => !isObj(t)) ? 'One of the tracks is not a group of values.' : null;
const TOOL = { tempo: ['Tempo and time', 'clock', Tools.tempoTool], keys: ['Keys and scales', 'wheel', Tools.keyTool], tunings: ['Tunings', 'key', Tools.tuningTool], chords: ['Chord sketch', 'chords', Tools.chordTool], metro: ['Metronome', 'metro', Tools.metronome], ab: ['Compare bounces', 'ab', Tools.compareTool] };

export async function music(win, params) {
  let list = null, P = null, trackId = null, part = 'track', view = params.view || 'home', stop = null, docs = [], seq = 0, seed = {};
  const nav = h('nav', { class: 'side', 'aria-label': 'Music' }), page = h('div', { class: 'page' }); fill(win.body, h('div', { class: 'split nav-split' }, nav, page));
  bindDocs(win, () => [P, ...docs].filter(Boolean));
  const track = () => P && P.data.tracks.find(t => t.id === trackId);
  const abs = p => p.startsWith('/') || p.startsWith('~') ? p : join(P.dir, p), rel = p => p.startsWith(P.dir + '/') ? p.slice(P.dir.length + 1) : win.home && p.startsWith(win.home + '/') ? '~' + p.slice(win.home.length) : p;
  const go = guard(async (v, o = {}) => {
    const n = ++seq; if (stop) { stop(); stop = null; }
    for (const d of docs) if (!await d.close() && !d.conflict) throw Error(`${base(d.path)} is not saved yet. Try again when iSH answers.`);
    docs = []; view = v; seed = o.seed || {}; if ('track' in o) trackId = o.track; part = o.part || 'track';
    if (v === 'home' && P) { if (!await P.close() && !P.conflict) throw Error('The project is not saved yet.'); P = null; }
    if (n !== seq) return; drawNav(); page.scrollTop = 0;
    if (v === 'home') await home(); else if (v === 'project') { const t = track(); part === 'lyrics' && t ? await lyrics(t) : t ? await trackPage(t) : projectPage(); } else tool(v);
    if (!win.closed) saveSession();
  });
  const drawNav = () => sections(nav, [['home', 'Projects', 'projects'], P && ['project', P.data.name ? str(P.data.name) : 'Project', 'music'], null, ...Object.entries(TOOL).map(([k, t]) => [k, t[0], t[1]])].filter((x, i, a) => x || i === a.indexOf(null)), view, v => go(v, v === 'project' ? { track: null } : {}));
  function tool(v) { const [n, , f] = TOOL[v]; win.title(n); const el = h('div', { class: 'tool' }); const t = seed.from; fill(page, h('div', { class: 'cr-hd' }, t && ibtn('back', 'Back to the track', () => go('project', { track: t })), h('h2', null, n)), el); stop = f(el, seed) || null; }

  // -- all projects
  async function home() {
    win.title('Music Workspace'); if (!list) fill(page, spinner()); const r = list = await get('/api/music/projects'); if (view !== 'home' || win.closed) return; win.home = r.root.replace(/\/Music\/Projects$/, '');
    fill(page, h('div', { class: 'page-h' }, h('h2', null, 'Music projects'), btn('New project', create, { icon: 'plus', class: 'primary' })),
      r.items.length ? h('div', { class: 'plist' }, r.items.map(p => h('button', { type: 'button', class: 'pitem', onclick: () => open(p.path) }, h('span', { class: 'tile', data: { app: 'music' } }, icon(p.problem ? 'warn' : 'music', 22)), h('span', { class: 'grow' }, h('b', null, p.name), h('small', { class: p.problem ? 'warn' : '' }, p.problem ? 'Its project file has a problem. Open it to see where.' : `${KIND[p.kind] || 'Project'}, ${p.tracks} track${p.tracks === 1 ? '' : 's'}${p.length ? ', ' + mmss(p.length) : ''}${p.tracks ? `, ${p.done} finished` : ''}`)), h('small', null, p.mtime ? ago(p.mtime) : ''))))
        : empty('music', 'No music projects yet', 'A project keeps tracks, lyrics, checklists and links to your bounces together, as ordinary files in Music/Projects.', btn('New project', create, { icon: 'plus', class: 'primary' })),
      r.partial && note('Only some projects are listed.'), h('p', { class: 'dim' }, 'This is a notebook and toolbox for songs, not a recording studio: it does not record, edit or mix audio. Make the music in your own software and link the bounces here.'));
  }
  const create = guard(async () => { const n = inp({ placeholder: 'Night shift' }), k = select(Object.entries(KIND), 'single'); const r = await dialog({ title: 'New music project', body: [field('Name', n), field('Kind', k), h('p', { class: 'dim' }, 'Saved as a folder in Music/Projects.')], onopen: () => n.focus(), actions: [{ label: 'Cancel' }, { label: 'Create project', class: 'primary', run: async () => { if (!n.value.trim()) throw Error('Enter a name first.'); return post('/api/music/create', { name: n.value, kind: k.value }); } }] }); if (r) await open(r.path); });
  const open = guard(async (path, o = {}) => {
    const d = new Doc(join(path, 'project.json'), { check: checkProject, onreload: (x, e) => { if (P !== x) return; if (e) return fail(e); fix(); go('project', { track: track() ? trackId : null }); } });
    try { await d.load(); } catch (e) { view = 'home'; drawNav(); fill(page, h('div', { class: 'cr-hd' }, ibtn('back', 'All projects', () => go('home')), h('h2', null, base(path))), problemBox(e, () => open(path, o))); return; }
    if (P && P !== d) await P.close(); P = d; P.dir = dir(d.path); fix(); win.home = win.home || (await get('/api/music/projects')).root.replace(/\/Music\/Projects$/, ''); await go('project', { track: o.track || null, part: o.part });
  });
  const fix = () => { const seen = new Set(); for (const t of arr(P.data, 'tracks')) if (!t.id || seen.has(t.id)) { t.id = uid(); seen.add(t.id); } else seen.add(t.id); };      // hand-written files may leave ids out
  const touch = () => P.touch();

  // -- one project
  function projectPage() {
    const d = P.data; win.title(str(d.name) || base(P.dir));
    const total = d.tracks.reduce((a, t) => a + (typeof t.length === 'number' ? t.length : 0), 0), open0 = d.tracks.filter(t => typeof t.length !== 'number').length, done = d.tracks.filter(t => t.status === 'Finished').length;
    const move = (i, by) => { const j = i + by; if (j < 0 || j >= d.tracks.length) return; const [t] = d.tracks.splice(i, 1); d.tracks.splice(j, 0, t); touch(); projectPage(); const b = page.querySelectorAll('.cr-trk')[j]; b && b.querySelector(by < 0 ? '.mv-up' : '.mv-dn').focus(); };
    fill(page, h('div', { class: 'cr-hd' }, ibtn('back', 'All projects', () => go('home')), h('h2', null, str(d.name) || base(P.dir)), saveLabel(P), ibtn('more', 'Project menu', e => menu(e.currentTarget, [{ label: 'Name and kind', icon: 'docs', run: edit }, { label: 'Project notes', icon: 'docs', run: () => openNotes() }, { label: 'Checklist templates', icon: 'check', run: templates }, { label: 'Show in Files', icon: 'files', run: () => openApp('files', { path: P.dir, fresh: true }) }, '-', { label: 'Move project to trash', icon: 'trash', danger: true, run: remove }]))),
      h('p', { class: 'dim' }, [KIND[d.kind] || 'Project', `${d.tracks.length} track${d.tracks.length === 1 ? '' : 's'}`, total ? `${mmss(total)} total${open0 ? ` (${open0} without a length)` : ''}` : null, d.tracks.length ? `${done} finished` : null].filter(Boolean).join(', ')),
      d.tracks.length ? h('div', { class: 'plist' }, d.tracks.map((t, i) => { const c = Array.isArray(t.checklist) ? t.checklist : [], k = c.filter(x => x && x.done).length; return h('div', { class: 'pitem cr-trk' }, h('button', { type: 'button', class: 'cr-trkmain', onclick: () => go('project', { track: t.id }) }, h('span', { class: 'cr-no' }, i + 1), h('span', { class: 'grow' }, h('b', null, str(t.title) || 'Untitled'), h('small', null, [str(t.status), t.bpm && `${t.bpm} BPM`, t.key && pretty(str(t.key)), typeof t.length === 'number' && mmss(t.length), c.length && `${k} of ${c.length} steps`].filter(Boolean).join(', ')), c.length > 0 && h('span', { class: 'cr-meter', style: { display: 'block', marginTop: '6px' } }, h('i', { style: { width: k / c.length * 100 + '%' } })))),
        d.tracks.length > 1 && h('span', { class: 'row nowrap' }, ibtn('up', `Move ${str(t.title)} up`, () => move(i, -1), { size: 17, class: 'mv-up', disabled: !i }), ibtn('down', `Move ${str(t.title)} down`, () => move(i, 1), { size: 17, class: 'mv-dn', disabled: i === d.tracks.length - 1 }))); })) : empty('note', 'No tracks yet', 'Add the first song to this project.', btn('Add track', addTrack, { icon: 'plus', class: 'primary' })),
      d.tracks.length > 0 && h('div', { class: 'row' }, btn('Add track', addTrack, { icon: 'plus', class: 'primary' })));
  }
  const edit = guard(async () => { const n = inp({ value: str(P.data.name) }), a = inp({ value: str(P.data.artist) }), k = select(Object.entries(KIND), P.data.kind in KIND ? P.data.kind : 'single'); if (await dialog({ title: 'Project details', body: [field('Name', n), field('Artist', a), field('Kind', k), h('p', { class: 'dim' }, 'The folder keeps its name.')], actions: [{ label: 'Cancel' }, { label: 'Save', class: 'primary', run: () => { if (!n.value.trim()) throw Error('Enter a name first.'); Object.assign(P.data, { name: n.value.trim(), artist: a.value.trim() || undefined, kind: k.value }); touch(); } }] })) { projectPage(); drawNav(); } });
  const remove = guard(async () => { if (!await confirmBox('Move this project to the trash?', `The folder ${base(P.dir)} with its lyrics and notes goes to the trash in Files. Audio files that live elsewhere are not touched.`, 'Move to trash')) return; const d = P; await d.close(); await post('/api/fs/trash', { path: d.dir }); P = null; await go('home'); toast('Project moved to trash', 'good'); });
  const loadTemplates = async () => { const d = new Doc(join(dir(P.dir), 'checklists.json'), { fresh: () => ({ templates: [{ name: 'Song', text: BASIC }, { name: 'Band', text: HEAVY }] }), check: x => isObj(x) && Array.isArray(x.templates) && x.templates.every(t => isObj(t) && typeof t.name === 'string' && typeof t.text === 'string') ? null : 'It should hold a list called “templates”, each with a name and text.' }); await d.load(); return d; };
  const addTrack = guard(async () => {
    const T = await loadTemplates().catch(e => { fail(e); return { data: { templates: [] } }; }), n = inp({ placeholder: 'Track title' }), k = select([...T.data.templates.map((t, i) => [String(i), t.name]), ['', 'None']], T.data.templates.length ? '0' : '');
    const r = await dialog({ title: 'New track', body: [field('Title', n), field('Checklist', k)], onopen: () => n.focus(), actions: [{ label: 'Cancel' }, { label: 'Add track', class: 'primary', run: () => { const title = n.value.trim(); if (!title) throw Error('Enter a title first.'); const t = { id: uid(), title, status: 'Idea', bpm: null, key: '', time: '4/4', length: null, files: [], checklist: k.value ? parseList(T.data.templates[+k.value].text) : [] }; P.data.tracks.push(t); touch(); return t; } }] });
    if (T.close) await T.close(); if (r) await go('project', { track: r.id });
  });
  const templates = guard(async () => {
    const T = await loadTemplates(), t = T.data.templates; let i = 0; const body = area({ rows: 12, class: '' }), pick = select([], '', v => { i = +v; draw(); }), name = inp();
    const draw = () => { fill(pick, t.map((x, j) => h('option', { value: j }, x.name))); pick.value = i; body.value = t[i] ? t[i].text : ''; name.value = t[i] ? t[i].name : ''; body.disabled = name.disabled = !t[i]; }; draw();
    const ch = () => { if (t[i]) { t[i].text = body.value; t[i].name = name.value; T.touch(); } }; body.oninput = ch; name.oninput = () => { ch(); if (pick.options[i]) pick.options[i].textContent = name.value; };
    await dialog({ title: 'Checklist templates', wide: true, body: [h('div', { class: 'row nowrap' }, h('div', { class: 'grow' }, pick), ibtn('plus', 'New template', () => { t.push({ name: 'New template', text: '## Writing\n- First step' }); i = t.length - 1; T.touch(); draw(); }), ibtn('trash', 'Delete this template', () => { if (t[i]) { t.splice(i, 1); i = 0; T.touch(); draw(); } })), field('Name', name), field('Steps', body, 'Start a stage with ## and each step with a dash. New tracks use the changes; existing tracks keep their own list.')], actions: [{ label: 'Done', class: 'primary' }] }); await T.close();
  });

  // -- one track
  const fileFor = (t, k) => { if (typeof t[k] === 'string' && t[k] && !t[k].startsWith('/') && !t[k].split('/').includes('..')) return t[k]; const used = new Set(P.data.tracks.map(x => x[k])); let s = slug(str(t.title)), n = 1; while (used.has(`${k}/${s}${n > 1 ? '-' + n : ''}.md`)) n++; t[k] = `${k}/${s}${n > 1 ? '-' + n : ''}.md`; touch(); return t[k]; };
  const textDoc = async (path, re) => { const d = new Doc(path, { text: true, fresh: () => '', onreload: (x, e) => { if (e) fail(e); else re(); } }); await d.load(); docs.push(d); return d; };
  const openNotes = guard(async () => { await openApp('docs', { path: join(P.dir, 'notes.md') }); });
  async function trackPage(t) {
    win.title(str(t.title) || 'Track'); const again = () => go('project', { track: t.id }), N = await textDoc(join(P.dir, fileFor(t, 'notes')), again); if (track() !== t) return;
    const F = (label, k, o = {}) => { const i = inp({ value: str(t[k]), ...o.attrs }), er = h('small', { class: 'warn', hidden: true }); i.addEventListener('input', () => { const v = o.parse ? o.parse(i.value.trim()) : i.value; er.hidden = v !== undefined; if (v === undefined) { er.textContent = o.bad; return; } t[k] = v; touch(); }); const f = field(label, i); f.append(er); return f; };
    const len = inp({ value: typeof t.length === 'number' ? mmss(t.length) : '', placeholder: '3:45' }), lenE = h('small', { class: 'warn', hidden: true }, 'Write it like 3:45'); len.oninput = () => { const v = len.value.trim() ? secs(len.value) : null; lenE.hidden = !(len.value.trim() && v == null); if (lenE.hidden) { t.length = v; touch(); } }; const lenF = field('Length', len); lenF.append(lenE);
    const keyI = inp({ value: str(t.key), placeholder: 'F# minor', autocapitalize: 'off' }); keyI.setAttribute('list', 'cr-keys'); keyI.oninput = () => { t.key = keyI.value; touch(); };
    const nt = grow(area({ value: N.data, rows: 4, placeholder: 'References, ideas, what to fix next' })); nt.addEventListener('input', () => { N.data = nt.value; N.touch(); });
    const filesEl = h('div', { class: 'cr-col' }), checksEl = h('div', { class: 'cr-col' });
    const files = () => { const fs = arr(t, 'files').filter(f => f && (typeof f === 'string' || isObj(f))); fill(filesEl, fs.map(f => { const p = typeof f === 'string' ? f : str(f.path), a = h('audio', { controls: true, preload: 'none', src: fileUrl(abs(p)) }), er = note('', true); a.onerror = () => say(er, 'This file can’t be played here. It may have been moved, or Safari doesn’t know the format.', true); return h('div', { class: 'cr-file' }, h('div', { class: 'cr-hd' }, h('b', { class: 'grow val' }, base(p)), isObj(f) && f.label && h('span', { class: 'cr-tag' }, str(f.label)), ibtn('more', `Actions for ${base(p)}`, e => menu(e.currentTarget, [{ label: 'Label this version', icon: 'docs', run: async () => { const v = await promptBox('Label', { value: isObj(f) ? str(f.label) : '', ok: 'Save', placeholder: 'Rough mix, master 2' }); if (v) { const n = { ...(isObj(f) ? f : { path: p }), label: v }; t.files[t.files.indexOf(f)] = n; touch(); files(); } } }, { label: 'Estimate tempo', icon: 'clock', run: () => go('tempo', { seed: { ...ctx(), from: t.id } }) }, { label: 'Show in Files', icon: 'files', run: () => openApp('files', { path: dir(abs(p)), fresh: true }) }, { label: 'Unlink', icon: 'close', run: () => { t.files.splice(t.files.indexOf(f), 1); touch(); files(); } }]))), a, er); }),
      h('div', { class: 'row' }, btn('Link an audio file', link, { icon: 'plus' }), fs.length > 1 && btn('Compare versions', () => go('ab', { seed: { from: t.id, folder: P.dir, compare: fs.slice(-2).map(f => abs(typeof f === 'string' ? f : str(f.path))) } }), { icon: 'ab' }))); };
    const link = guard(async () => { const p = await chooseFolder('Choose an audio file', arr(t, 'files').length ? dir(abs(str(t.files[0].path || t.files[0]))) : '~/Music', { files: true }); if (!p) return; const m = await get('/api/media/meta', { path: p }); if (!/\.(mp3|wav|m4a|aac|ogg|oga|opus|flac|aiff?)$/i.test(p)) throw Error('Choose an audio file.'); t.files.push({ path: rel(p), added: new Date().toISOString().slice(0, 10) }); const got = []; if (typeof t.length !== 'number' && m.meta.dur) { t.length = Math.round(m.meta.dur); got.push('length'); } const g = m.meta.tags || {}; if (!t.bpm && +g.bpm > 0) { t.bpm = +g.bpm; got.push('BPM'); } touch(); if (got.length) { toast(`Took the ${got.join(' and ')} from the file`, 'good'); go('project', { track: t.id }); } else files(); });
    const checks = () => { const c = arr(t, 'checklist').filter(isObj), groups = [...new Set(c.map(x => str(x.group) || 'General'))], k = c.filter(x => x.done).length;
      fill(checksEl, c.length > 0 && [h('p', { class: 'dim' }, `${k} of ${c.length} steps done`), h('div', { class: 'cr-meter' }, h('i', { style: { width: k / c.length * 100 + '%' } }))], h('div', { class: 'cr-groups' }, groups.map(g => { const its = c.filter(x => (str(x.group) || 'General') === g), dn = its.filter(x => x.done).length; return h('div', null, h('h4', { class: 'cr-h4' }, g, h('small', null, dn === its.length ? 'done' : `${dn} of ${its.length}`)), its.map(x => check(str(x.text), !!x.done, v => { x.done = v; touch(); checks(); }))); })), h('div', { class: 'row' }, btn(c.length ? 'Edit steps' : 'Write a checklist', editChecks, { icon: 'docs' }), !c.length && btn('Use a template', async e => { const T = await loadTemplates(); menu(e.target, T.data.templates.map(x => ({ label: x.name, icon: 'check', run: () => { t.checklist = parseList(x.text); touch(); checks(); } }))); T.close(); }))); };
    const editChecks = guard(async () => { const a = area({ rows: 14, class: '', value: showList(arr(t, 'checklist').filter(isObj).map(x => ({ ...x, group: str(x.group) || 'General', text: str(x.text) }))) || '## Writing\n- ' }); await dialog({ title: 'Steps for this track', wide: true, body: [a, h('p', { class: 'dim' }, 'Start a stage with ## and each step with a dash. Steps you keep stay ticked.')], actions: [{ label: 'Cancel' }, { label: 'Save steps', class: 'primary', run: () => { const old = arr(t, 'checklist').filter(isObj); t.checklist = parseList(a.value).map(x => ({ ...x, done: old.some(o => o.text === x.text && (str(o.group) || 'General') === x.group && o.done) })); touch(); checks(); } }] }); });
    const ctx = () => ({ bpm: t.bpm || undefined, time: parseSig(t.time) ? t.time : undefined, key: str(t.key).replace(/♯/g, '#') || undefined, folder: P.dir, setBpm: v => { t.bpm = v; touch(); } });
    const i = P.data.tracks.indexOf(t);
    fill(page, h('div', { class: 'cr-hd' }, ibtn('back', 'All tracks', () => go('project', { track: null })), h('h2', null, `${i + 1}. ${str(t.title) || 'Untitled'}`), saveLabel(P, N), ibtn('more', 'Track menu', e => menu(e.currentTarget, [{ label: 'Rename', icon: 'docs', run: async () => { const v = await promptBox('Rename track', { value: str(t.title), ok: 'Rename' }); if (v) { t.title = v; touch(); go('project', { track: t.id }); } } }, { label: 'Remove track', icon: 'trash', danger: true, run: guard(async () => { if (await confirmBox(`Remove “${str(t.title)}”?`, 'It leaves the track list with its checklist. Its lyrics and notes stay as files in the project folder, and audio files are not touched.', 'Remove track')) { P.data.tracks.splice(P.data.tracks.indexOf(t), 1); touch(); go('project', { track: null }); } }) }]))),
      h('datalist', { id: 'cr-keys' }, TONICS.flatMap(k => [k + ' minor', k + ' major']).map(k => h('option', { value: k }))),
      h('div', { class: 'cr-fields' }, field('Status', (() => { const v = str(t.status) || 'Idea'; return select(STATUS.includes(v) ? STATUS : [v, ...STATUS], v, x => { t.status = x; touch(); }); })()), F('BPM', 'bpm', { attrs: { inputMode: 'decimal', placeholder: '149' }, parse: v => v === '' ? null : +v >= 20 && +v <= 400 ? +v : undefined, bad: 'From 20 to 400' }), field('Key', keyI), F('Time signature', 'time', { attrs: { placeholder: '4/4' }, parse: v => v === '' || parseSig(v) ? v : undefined, bad: 'Like 4/4 or 7/8' }), lenF),
      h('div', { class: 'row' }, btn('Lyrics', () => go('project', { track: t.id, part: 'lyrics' }), { icon: 'docs', class: 'primary' }), btn('Chords', () => go('chords', { seed: { ...ctx(), from: t.id, chords: str(t.chords), change: v => { t.chords = v; touch(); } } }), { icon: 'chords' }), btn('Metronome', () => go('metro', { seed: { ...ctx(), from: t.id } }), { icon: 'metro' }), btn('Key', () => go('keys', { seed: { ...ctx(), from: t.id } }), { icon: 'wheel' })),
      h('section', { class: 'cr-card' }, h('h3', null, 'Audio files'), filesEl), h('section', { class: 'cr-card' }, h('h3', null, 'Production checklist'), checksEl), h('section', { class: 'cr-card' }, h('h3', null, 'Notes'), nt)); files(); checks();
  }

  // -- lyrics
  async function lyrics(t) {
    win.title(`${str(t.title)}: lyrics`); const L = await textDoc(join(P.dir, fileFor(t, 'lyrics')), () => go('project', { track: t.id, part: 'lyrics' })); if (track() !== t) return;
    const ta = h('textarea', { class: 'cr-lyr', value: L.data, wrap: 'off', spellcheck: true, autocapitalize: 'sentences', 'aria-label': 'Lyrics', placeholder: '[Verse 1]\nWrite one line of the song per line' }), gut = h('div', { class: 'cr-gut', 'aria-hidden': true }), sum = h('div', { class: 'foot' });
    const count = () => { const ls = lyricLines(ta.value), by = new Map(); fill(gut, ls.map(l => h('div', { class: l.head ? 'hd' : '' }, l.head || l.blank ? '\u00a0' : l.n))); gut.scrollTop = ta.scrollTop; for (const l of ls) if (!l.head && !l.blank) { const k = l.section || 'No section', c = by.get(k) || [0, 0]; by.set(k, [c[0] + 1, c[1] + l.n]); } const n = ls.filter(l => !l.head && !l.blank).length; fill(sum, h('span', { class: 'grow' }, n ? `${n} lines. ${[...by].map(([k, c]) => `${k}: ${c[1]} syllables in ${c[0]} line${c[0] === 1 ? '' : 's'}`).join('. ')}` : 'Numbers show syllables per line, estimated for English.')); };
    ta.addEventListener('input', () => { L.data = ta.value; L.touch(); count(); }); ta.addEventListener('scroll', () => { gut.scrollTop = ta.scrollTop; });
    const label = n => { const s = ta.selectionStart, v = ta.value, a = v.lastIndexOf('\n', s - 1) + 1, nth = n === 'Verse' ? ' ' + ((v.match(/^\[Verse/gm) || []).length + 1) : '', before = v.slice(0, a), pad = before && !before.endsWith('\n\n') ? '\n' : ''; ta.focus(); ta.setSelectionRange(a, a); const ins = `${pad}[${n}${nth}]\n`; if (!document.execCommand('insertText', false, ins)) ta.setRangeText(ins, a, a, 'end'); L.data = ta.value; L.touch(); count(); };
    fill(page, h('div', { class: 'cr-hd' }, ibtn('back', 'Back to the track', () => go('project', { track: t.id })), h('h2', null, `Lyrics: ${str(t.title)}`), saveLabel(L), ibtn('docs', 'Open in Documents', () => L.flush().then(() => openApp('docs', { path: L.path })).catch(fail))), keepFocus(h('div', { class: 'fmt' }, ['Verse', 'Pre-chorus', 'Chorus', 'Bridge', 'Breakdown', 'Drop', 'Hook', 'Outro'].map(n => h('button', { type: 'button', onclick: () => label(n) }, n)))), h('div', { class: 'cr-lyrbox' }, gut, ta), sum); count();
  }
  win.save = () => ({ view: view === 'project' ? 'home' : view, project: P && P.dir, track: trackId, part }); win.receive = p => { if (p.project) open(p.project, p); else if (TOOL[p.view]) go(p.view); };
  win.cleanup.push(() => { stop && stop(); });
  const again = params.project; if (TOOL[params.view] && !again) return go(params.view); drawNav();
  if (again) { await open(again, params); if (TOOL[params.view]) await go(params.view); } else await go('home');
}
