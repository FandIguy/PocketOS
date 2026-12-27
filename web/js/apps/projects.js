import { h, fill, icon, ibtn, btn, menu, onContext, toast, guard, fail, dialog, confirmBox, field, select, check, ago, base, empty, spinner } from '../ui.js';
import { get, post } from '../api.js';
import { openApp } from '../wm.js';
import { chooseFolder } from './files.js';
import { drawIcons, projectMenu } from '../shell.js';
import { runProject, runSettings, environments, projectTerminal, offerFlask } from './dev-run.js';
const KN = { web: 'Website', flask: 'Flask', python: 'Python', node: 'Node.js', godot: 'Godot', docs: 'Documentation' };
const TP = [['web', 'Website with HTML, CSS and JavaScript'], ['static', 'Static pages'], ['python', 'Python project with a test'], ['flask', 'Flask web app (downloads Flask once)'], ['scripting', 'Shell and Python command line tools'], ['game', 'Small game for the browser'], ['security-learning', 'Security exercise: read a login log'], ['docs', 'Markdown documentation'], ['general', 'Empty project']];

export async function projects(win, params) {
  let data = { items: [], suggested: [] }, cur = params.id || null;
  const body = h('div', { class: 'page' }); fill(win.body, body, spinner());
  const load = async () => { const r = await get('/api/projects'); if (win.closed) return; data = r; win.body.querySelector('.loading')?.remove(); draw(); };
  const touch = p => post('/api/projects/update', { id: p.id, touch: true }).catch(() => {});
  const go = (p, f) => () => { touch(p); f(); };
  const create = async () => {
    const n = h('input', { autocomplete: 'off', placeholder: 'My project' }), d = h('input', { autocomplete: 'off', placeholder: 'Optional' }), t = select(TP, 'web'), g = check('Start a Git repository', false);
    const r = await dialog({ title: 'New project', body: [field('Name', n), field('Description', d), field('Template', t), g, h('p', { class: 'dim' }, 'Created as a real folder in Home/Projects.')], onopen: () => n.focus(), actions: [{ label: 'Cancel' }, { label: 'Create project', class: 'primary', run: async () => { const p = await post('/api/projects/create', { name: n.value, description: d.value, template: t.value }); if (g.input.checked) await post('/api/git/init', { path: p.path }).catch(fail); return p; } }] });
    if (r && r.id) { cur = r.id; await load(); drawIcons(); toast(`Created ${r.name}`, 'good'); if ((r.kinds || []).includes('flask')) await offerFlask(r.path, r.name); }
  };
  const addAt = guard(async (path, name) => { const p = await post('/api/projects/add', { path, name }); cur = p.id; await load(); drawIcons(); toast(`Added ${p.name}`, 'good'); });
  const existing = guard(async (name) => { const p = await chooseFolder(name ? `Choose the ${name} folder` : 'Add an existing folder', '~', { ok: 'Use this folder' }); if (p) await addAt(p, name); });
  const edit = async p => { const n = h('input', { value: p.name }), d = h('input', { value: p.description }); if (await dialog({ title: 'Edit project', body: [field('Name', n), field('Description', d)], actions: [{ label: 'Cancel' }, { label: 'Save', class: 'primary', run: () => post('/api/projects/update', { id: p.id, name: n.value, description: d.value }) }] })) { load().catch(fail); drawIcons(); } };
  const drop = guard(async p => { if (await confirmBox(`Remove “${p.name}” from Projects?`, 'The folder and its files stay where they are.', 'Remove', false)) { await post('/api/projects/remove', { id: p.id }); cur = null; await load(); drawIcons(); } });

  function draw() {
    const p = data.items.find(x => x.id === cur); win.title(p ? p.name : 'Projects'); if (p) return detail(p);
    fill(body, h('div', { class: 'page-h' }, h('h2', null, 'Projects'), h('div', { class: 'row' }, btn('Add folder', () => existing(), { icon: 'folder' }), btn('New project', create, { icon: 'plus', class: 'primary' }))),
      data.items.length ? h('div', { class: 'plist' }, data.items.map(p => { const el = h('button', { type: 'button', class: 'pitem' + (p.exists ? '' : ' gone'), onclick: () => { cur = p.id; draw(); } }, h('span', { class: 'tile', data: { app: 'projects' } }, icon(p.git ? 'git' : 'projects', 22)), h('span', { class: 'grow' }, h('b', null, p.name), h('small', null, p.exists ? p.description || p.path : 'Folder missing: ' + p.path)), h('small', null, (p.kinds || []).map(k => KN[k]).join(', '))); onContext(el, at => menu(at, p.exists ? projectMenu(p) : [{ label: 'Remove from list', icon: 'close', run: () => drop(p) }])); return el; })) : h('p', { class: 'dim' }, 'No projects yet. Create one from a template, or add a folder you already have.'),
      data.suggested.length > 0 && [h('h3', { class: 'gap' }, 'Not set up yet'), h('div', { class: 'plist' }, data.suggested.map(s => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, h('b', null, s.name), h('small', null, s.path ? 'Found at ' + s.path : 'No folder with this name was found in iSH.')), s.path ? btn('Add', () => addAt(s.path, s.name), { class: 'primary' }) : btn('Choose folder', () => existing(s.name)))))]);
  }
  // A project with its own server: Servers starts it with the project's environment, and Preview shows it.
  const serveCommand = async p => { const m = await import('./servers.js'); await m.previewFolder(p.path, p.name, '/', p.command || 'python3 app.py'); };
  async function detail(p) {
    const act = h('div', null, spinner('Looking at the folder'));
    const A = (l, ic, f, on = true) => on && h('button', { type: 'button', class: 'act', onclick: go(p, f) }, icon(ic, 21), l);
    fill(body, h('div', { class: 'page-h' }, h('div', { class: 'row' }, ibtn('back', 'All projects', () => { cur = null; load().catch(fail); }), h('div', null, h('h2', null, p.name), p.description && h('p', { class: 'dim' }, p.description))), ibtn('more', 'Project menu', e => menu(e.currentTarget, [{ label: 'Edit name and description', icon: 'docs', run: () => edit(p) }, p.exists && { label: 'Run settings', icon: 'settings', run: guard(async () => { if (await runSettings(p.path, p.name)) await load(); }) }, p.exists && { label: 'Python environments', icon: 'packages', run: guard(() => environments(p.path, p.name)) }, !p.git && p.exists && { label: 'Start a Git repository', icon: 'git', run: guard(async () => { await post('/api/git/init', { path: p.path }); await load(); }) }, { label: 'Remove from Projects', icon: 'close', run: () => drop(p) }]))),
      h('p', { class: 'val mono' }, p.path));
    if (!p.exists) { body.append(empty('warn', 'This folder is missing', 'It was moved, renamed or deleted. Remove the project, or put the folder back.', btn('Remove from Projects', () => drop(p)))); return; }
    body.append(h('div', { class: 'acts' }, A('Code', 'code', () => openApp('code', { root: p.path })), A('Terminal', 'terminal', () => projectTerminal(p.path, p.name)), A('Files', 'files', () => openApp('files', { path: p.path, fresh: true })), A('Preview', 'play', () => import('./servers.js').then(m => m.previewFolder(p.path, p.name)).catch(fail), p.kinds.includes('web')), A('Serve', 'servers', () => serveCommand(p).catch(fail), p.kinds.includes('flask')), A(p.command || !p.main ? 'Run' : 'Run ' + p.main, 'play', () => (p.command ? runProject(p.path, p.name) : projectTerminal(p.path, p.name, 'python3 ' + p.main)).catch(fail), !!(p.command || p.main)), A('Git', 'git', () => openApp('git', { path: p.path, fresh: true }), p.git), A('Read me', 'docs', () => openApp('docs', { path: p.path + '/' + p.readme }), /\.md$/i.test(p.readme || ''))), act);
    try { const r = await get('/api/projects/activity', { path: p.path }); fill(act, h('h3', { class: 'gap' }, 'Recently changed files'), r.files.length ? h('div', { class: 'plist tight' }, r.files.map(f => h('button', { type: 'button', class: 'pitem', onclick: go(p, () => { openApp('code', { root: p.path, path: f.path }); }) }, h('span', { class: 'grow mono' }, f.name), h('small', null, ago(f.mtime))))) : h('p', { class: 'dim' }, 'This folder has no files yet.'), r.events.length > 0 && [h('h3', { class: 'gap' }, 'Activity'), r.events.map(e => h('div', { class: 'ev' }, h('span', { class: 'grow' }, e.text), h('small', null, ago(e.at))))]); } catch (e) { fill(act, h('p', { class: 'dim' }, e.message)); }
  }
  win.save = () => ({ id: cur }); win.receive = p => { if (p.id) { cur = p.id; load().catch(fail); } if (p.create) create(); };
  await load(); if (params.create) create();
}
