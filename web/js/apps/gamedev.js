import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, promptBox, base, join, empty, spinner, confirmBox } from '../ui.js';
import { get, post } from '../api.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder } from './files.js';
import '../creative/icons.js';
import { Doc, Problem, problemBox, bindDocs, sections } from '../creative/files.js';
import * as M from '../creative/gamemods.js';

const S = { overview: ['Overview', 'home', overview], design: ['Design', 'docs', M.design], assets: ['Assets', 'image', M.assets], characters: ['Characters', 'person', M.characters], world: ['World', 'world', M.world], board: ['Plan', 'board', M.board], dialogue: ['Dialogue', 'talk', M.dialogue], tables: ['Tables', 'table', M.tables], settings: ['Settings files', 'settings', M.settings], export: ['Export', 'download', M.exportAll] };

async function overview(ctx) {
  const p = ctx.project, g = ctx.godot; let title = '', version = '';
  if (g) try { const r = await get('/api/game/settings', { path: join(ctx.root, 'project.godot') }), v = k => (r.items.find(i => i.key === k) || {}).value || ''; title = v('config/name').replace(/^"|"$/g, ''); version = (/"(\d+\.\d+)"/.exec(v('config/features')) || [])[1] || ''; } catch (e) { fail(e); }
  const count = async (f, k) => { const r = await get('/api/creative/read', { path: join(ctx.root, 'design', f) }).catch(() => null); if (!r || r.missing) return 0; try { const d = JSON.parse(r.text); return Array.isArray(d[k]) ? d[k].length : 0; } catch { return -1; } };
  const [c, w, b] = await Promise.all([count('characters.json', 'items'), count('world.json', 'entries'), count('board.json', 'items')]); if (ctx.gone()) return; const say = (n, one, many) => n < 0 ? 'the file needs fixing' : n ? `${n} ${n === 1 ? one : many}` : 'nothing yet';
  const card = (k, t) => h('button', { type: 'button', class: 'pitem', onclick: () => ctx.go(k) }, h('span', { class: 'tile', data: { app: 'gamedev' } }, icon(S[k][1], 21)), h('span', { class: 'grow' }, h('b', null, S[k][0]), h('small', null, t)));
  fill(ctx.page, h('div', { class: 'cr-hd' }, h('h2', null, p.name), btn('Open code', () => openApp('code', { root: ctx.root }), { icon: 'code' }), btn('Files', () => openApp('files', { path: ctx.root, fresh: true }), { icon: 'folder' })),
    h('div', { class: 'cr-card' }, g ? [h('p', null, `Godot project${title && title !== p.name ? ` “${title}”` : ''}${version ? `, made for Godot ${version}` : ''}.`), h('p', { class: 'dim' }, 'Godot can’t run in iSH, so the game can’t be opened, played or exported here. You can plan it and edit its scripts, scenes and settings as text, then run it in Godot on a computer.')] : [h('p', null, 'This folder has no project.godot file.'), h('p', { class: 'dim' }, 'Planning works for any game. Checking which assets are used needs a Godot project.')], h('p', { class: 'dim' }, 'Everything you add is saved as JSON and Markdown in the design folder of the game, so it can go into Git with the rest.')),
    h('div', { class: 'plist' }, card('design', 'The document that says what the game is'), card('assets', 'What is there, what is missing, and where it came from'), card('characters', say(c, 'entry', 'entries')), card('world', say(w, 'entry', 'entries')), card('board', say(b, 'feature', 'features')), card('dialogue', 'Branching conversations you can play'), card('tables', 'Weapons, loot, waves and other lists'), card('settings', 'project.godot, .cfg and .ini files'), card('export', 'A game bible, or everything as a ZIP')));
}

export async function gamedev(win, params) {
  let project = null, view = params.view || 'overview', docs = [], seq = 0, ctx = null, cache = {}; const nav = h('nav', { class: 'side', 'aria-label': 'Game' }), page = h('div', { class: 'page' });
  fill(win.body, h('div', { class: 'split nav-split' }, nav, page)); bindDocs(win, () => docs);
  const closeDocs = win.beforeClose; win.beforeClose = async () => (!ctx || !ctx.guard || await ctx.guard()) && closeDocs(); const docsDirty = win.dirty; win.dirty = () => docsDirty() || !!(ctx && ctx.dirty && ctx.dirty()); const docsSave = win.savekey; win.savekey = () => ctx && ctx.savekey ? ctx.savekey() : docsSave();
  const leave = async () => { if (ctx && ctx.guard && !await ctx.guard()) return false; for (const d of docs) if (!await d.close() && !d.conflict) throw Error(`${base(d.path)} is not saved yet. Try again when iSH answers.`); docs = []; return true; };
  const drawNav = () => sections(nav, project ? [['projects', 'All games', 'back'], null, ...Object.entries(S).map(([k, s]) => [k, s[0], s[1]])] : [['projects', 'All games', 'gamedev']], project ? view : 'projects', v => v === 'projects' ? home() : go(v));
  const go = guard(async (v, arg = null) => {
    if (!await leave()) return; const n = ++seq; view = v; page.className = 'page'; page.scrollTop = 0; drawNav(); win.title(`${project.name}: ${S[v][0].toLowerCase()}`); saveSession();
    ctx = { root: project.path, name: project.name, project, godot: project.kinds.includes('godot'), page, go, arg, cache, gone: () => n !== seq || win.closed, open: async (f, o) => { const d = new Doc(f.startsWith('/') ? f : join(project.path, 'design', f), { ...o, onreload: (x, e) => { if (n !== seq) return; if (e) return trouble(e); go(v, arg); } }); docs.push(d); try { await d.load(); } catch (e) { docs = docs.filter(x => x !== d); throw e; } return d; } };
    const trouble = e => fill(page, h('div', { class: 'cr-hd' }, arg && ibtn('back', 'Back', () => go(v)), h('h2', null, S[v][0])), problemBox(e, () => go(v, arg)));
    fill(page, spinner()); try { await S[v][2](ctx); } catch (e) { if (n === seq) { console.warn(e); trouble(e); } }
  });
  const open = guard(async p => { if (!p.exists) throw Error('That folder is missing. Fix it in Projects first.'); project = p; cache = {}; post('/api/projects/update', { id: p.id, touch: true }).catch(() => {}); await go(S[view] ? view : 'overview'); });
  async function home() {
    if (!await leave()) return; seq++; ctx = null; project = null; view = 'overview'; const r = await get('/api/projects'); if (win.closed) return; drawNav(); win.title('Game Workspace'); page.className = 'page'; saveSession(); const games = r.items.filter(p => p.exists).sort((a, b) => b.kinds.includes('godot') - a.kinds.includes('godot'));
    const add = guard(async () => { const p = await chooseFolder('Choose the folder of a game', '~/Projects', { ok: 'Use this folder' }); if (!p) return; const x = r.items.find(i => i.path === p) || await post('/api/projects/add', { path: p }); await open(x); }), create = guard(async () => { const x = await promptBox('New game', { ok: 'Create', hint: 'Makes a folder in Projects for planning. Create the Godot project in it later, or copy it over with Git.', run: v => post('/api/projects/create', { name: v, template: 'general', description: 'Game' }) }); if (x) await open(x); });
    fill(page, h('div', { class: 'page-h' }, h('h2', null, 'Games'), games.length > 0 && h('div', { class: 'row' }, btn('Add folder', add, { icon: 'folder' }), btn('New game', create, { icon: 'plus', class: 'primary' }))), games.length ? h('div', { class: 'plist' }, games.map(p => h('button', { type: 'button', class: 'pitem', onclick: () => open(p) }, h('span', { class: 'tile', data: { app: 'gamedev' } }, icon(p.kinds.includes('godot') ? 'gamedev' : 'projects', 22)), h('span', { class: 'grow' }, h('b', null, p.name), h('small', null, p.path)), p.kinds.includes('godot') && h('span', { class: 'cr-tag' }, 'Godot')))) : empty('gamedev', 'No projects yet', 'Choose the folder of a game you are making, or start planning a new one.', btn('Add folder', add, { icon: 'folder' }), btn('New game', create, { icon: 'plus', class: 'primary' })),
      h('p', { class: 'dim' }, 'Plan a game next to its code: design document, assets, characters, world, dialogue and data. The Godot editor can’t run in iSH, but its project files can be edited here.'));
  }
  win.save = () => ({ project: project && project.path, view }); win.receive = p => { if (p.project) find(p); };
  const find = guard(async p => { const x = (await get('/api/projects')).items.find(i => i.path === p.project); if (!x || !x.exists) { toast('That project is no longer in the list.', 'warn'); return home(); } if (!await leave()) return; view = p.view || 'overview'; await open(x); });
  if (params.project) await find(params); else await home();
}
