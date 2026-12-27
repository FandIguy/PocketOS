// How a project runs: command, variables, working folder and Python environment. Shared by Code Studio and Projects.
import { h, fill, btn, ibtn, toast, guard, fail, dialog, promptBox, confirmBox, field, select, shq, base, empty, spinner, icon } from '../ui.js';
import { get, post, link } from '../api.js';
import { openApp } from '../wm.js';
import { chooseFolder } from './files.js';

export const runConfig = (path, full) => get('/api/dev/run', { path, full: full ? 1 : null });
export const workFolder = c => !c.cwd ? c.path : c.cwd.startsWith('/') ? c.cwd : c.path + '/' + c.cwd;
const tick = on => on ? icon('check', 17) : h('i', { class: 'tick0' });
const activate = venv => '. ' + shq(venv + '/bin/activate');
// What to type into a shell so that it has the project's variables and environment. Empty when there is nothing to set.
export const prepare = c => [c.env.length && 'export ' + c.env.map(([k, v]) => k + '=' + shq(v)).join(' '), c.venv && activate(c.venv)].filter(Boolean).join(' && ');
export const line = (c, cmd) => [prepare(c), cmd].filter(Boolean).join(' && ');
export const projectCommand = c => [c.command, c.args].filter(Boolean).join(' ');
// A shell in the project, with its settings applied, optionally running a command there.
export async function projectTerminal(path, name, cmd) { const c = await runConfig(path).catch(() => null), run = c ? line(c, cmd) : cmd; openApp('terminal', { cwd: c ? workFolder(c) : path, run: run || undefined, title: run ? name : undefined }); }
export async function runProject(path, name, open = o => openApp('terminal', o)) {
  let c = await runConfig(path); if (!c.command) { c = await runSettings(path, name); if (!c || !c.command) return; }
  if (c.missing) toast(`The Python environment ${base(c.missing)} is gone, so this uses the system Python.`, 'warn');
  return open({ cwd: workFolder(c), run: line(c, projectCommand(c)), title: name });
}

export async function runSettings(path, name) {
  const c = await runConfig(path, true), T = o => ({ autocapitalize: 'off', autocorrect: 'off', autocomplete: 'off', spellcheck: false, ...o });
  const cmd = h('input', T({ value: c.command, placeholder: 'python3 main.py' })), args = h('input', T({ value: c.args, placeholder: '--verbose' })), cwd = h('input', T({ value: c.cwd, placeholder: 'The project folder' })), env = h('textarea', T({ rows: 3, value: c.env.map(x => x.join('=')).join('\n'), placeholder: 'DEBUG=1' }));
  const venv = select([['', `System Python ${c.system_python}`], ...c.venvs.map(v => [v.path, `${v.name}${v.python ? ', Python ' + v.python : ''}`]), c.venv && !c.venvs.some(v => v.path === c.venv) && [c.venv, c.venv]].filter(Boolean), c.venv);
  const r = await dialog({ title: `Run settings for ${name || base(path)}`, body: [c.missing && h('p', { class: 'warn' }, `The environment at ${c.missing} no longer exists.`), field('Command', cmd, 'Runs in a Terminal, just as you would type it.'), field('Arguments', args), h('div', { class: 'field' }, h('span', null, 'Working folder'), h('div', { class: 'row nowrap' }, cwd, btn('Browse', guard(async () => { const p = await chooseFolder('Working folder', path); if (p) cwd.value = p === path ? '' : p.startsWith(path + '/') ? p.slice(path.length + 1) : p; })))),
    field('Python environment', venv), field('Environment variables, one per line', env), h('p', { class: 'dim' }, 'Don’t put passwords or keys here. These values are stored as plain text and appear in the Terminal.')],
  actions: [{ label: 'Cancel' }, { label: 'Save', class: 'primary', run: () => post('/api/dev/run/save', { path, command: cmd.value, args: args.value, cwd: cwd.value.trim(), venv: venv.value, env: env.value.split('\n').filter(x => x.trim()).map(l => { const i = l.indexOf('='); if (i < 1) throw Error(`“${l}” should look like NAME=value.`); return [l.slice(0, i).trim(), l.slice(i + 1)]; }) }) }] });
  if (r && r.path) { toast('Run settings saved', 'good'); return r; } return null;
}

// Creating an environment happens in a Terminal, where it can be watched and stopped. When it is there, the project starts using it.
function adopt(path, venv) {
  const end = Date.now() + 15 * 60000, look = async () => {
    if (Date.now() > end) return;
    if (!document.hidden && link.state === 'online') try { const c = await runConfig(path, true), v = c.venvs.find(x => x.path === venv && x.works); if (v) { if (!c.venv) { await post('/api/dev/run/save', { path, venv }); toast(`${base(path)} now uses the environment ${v.name}`, 'good'); listeners.forEach(f => f(path)); } return; } } catch { /* asked again below */ }
    setTimeout(look, 4000);
  }; setTimeout(look, 4000);
}
const listeners = new Set();
export async function createEnv(path, then) {
  const c = await runConfig(path, true), req = then || '', free = n => !c.venvs.some(v => v.name === n);
  const n = h('input', { value: free('.venv') ? '.venv' : 'venv2', autocapitalize: 'off', spellcheck: false }), pip = select(c.can_make_pip ? [['yes', 'With pip, to install packages'], ['no', 'Without pip, faster']] : [['no', 'Without pip']], c.can_make_pip ? 'yes' : 'no');
  return dialog({ title: 'Create a Python environment', body: [h('p', null, 'An environment is a folder with its own packages, so projects don’t affect each other. It starts in a Terminal and can take a few minutes in iSH.'), field('Folder name', n), field('Contents', pip), !c.can_make_pip && h('p', { class: 'note bad' }, 'This Python cannot add pip to an environment: the ensurepip part is missing. Install it with the button below, then try again.'), req && h('p', { class: 'dim' }, `Afterwards it installs ${req}. That needs a network connection once.`)],
    actions: [{ label: 'Cancel' }, !c.can_make_pip && { label: 'Install pip', run: () => { openApp('terminal', { run: 'apk add py3-pip', title: 'apk' }); } }, { label: 'Create', class: 'primary', run: () => {
      const v = n.value.trim(); if (!/^[\w.-]+$/.test(v) || v === '.' || v === '..') throw Error('Use letters, digits, dots and dashes.'); if (!free(v)) throw Error('That environment already exists.');
      const run = `python3 -m venv ${pip.value === 'yes' ? '' : '--without-pip '}${shq(v)}` + (req && pip.value === 'yes' ? ` && ${activate(path + '/' + v)} && pip install -r ${shq(req)}` : '');
      openApp('terminal', { cwd: path, run, title: 'venv' }); adopt(path, path + '/' + v);
    } }].filter(Boolean) });
}

export async function environments(path, name) {
  const box = h('div', null, spinner());
  const load = async () => {
    const c = await runConfig(path, true), use = v => guard(async () => { await post('/api/dev/run/save', { path, venv: v }); await load(); });
    const card = v => h('div', { class: 'pitem env' }, h('button', { type: 'button', class: 'grow env-m', 'aria-pressed': c.venv === v.path, onclick: use(v.path) }, tick(c.venv === v.path), h('span', null, h('b', null, v.name), h('small', null, `${v.python ? 'Python ' + v.python : 'Unknown version'}${v.works ? '' : ', broken: its Python is missing'}${v.pip ? '' : ', no pip'}`))),
      h('div', { class: 'row' }, btn('Packages', guard(() => packages(v))), v.pip && c.requirements.length > 0 && btn('Install', guard(() => install(v, c.requirements)), { title: 'Install from ' + c.requirements[0] }), ibtn('trash', `Move ${v.name} to the trash`, guard(async () => { if (!await confirmBox(`Move the environment “${v.name}” to the trash?`, 'Its installed packages go with it. Your own code is not touched.', 'Move to trash')) return; await post('/api/fs/trash', { path: v.path }); if (c.venv === v.path) await post('/api/dev/run/save', { path, venv: '' }); await load(); }))));
    fill(box, h('div', { class: 'plist' }, h('div', { class: 'pitem env' }, h('button', { type: 'button', class: 'grow env-m', 'aria-pressed': !c.venv, onclick: use('') }, tick(!c.venv), h('span', null, h('b', null, 'System Python'), h('small', null, `Python ${c.system_python}, shared by everything in iSH`)))), c.venvs.map(card)), !c.venvs.length && h('p', { class: 'dim' }, 'This project has no environment of its own yet.'));
  };
  const install = async (v, reqs) => { const r = reqs.length === 1 ? reqs[0] : await dialog({ title: 'Install from which file?', body: null, actions: reqs.slice(0, 5).map(x => ({ label: x, value: x })) }); if (r) openApp('terminal', { cwd: path, run: `${activate(v.path)} && pip install -r ${shq(r)}`, title: 'pip' }); };
  const packages = async v => { const { items } = await get('/api/dev/packages', { path: v.path }); return dialog({ title: `Packages in ${v.name}`, body: items.length ? h('table', { class: 'info' }, items.map(p => h('tr', null, h('td', null, p.name), h('td', { class: 'val mono' }, p.version)))) : h('p', { class: 'dim' }, 'Nothing is installed in it yet.'), actions: [{ label: 'Close' }] }); };
  const again = p => { if (p === path) load().catch(fail); }; listeners.add(again);
  load().catch(e => fill(box, empty('warn', 'Could not read the environments', e.message)));
  await dialog({ title: `Python for ${name || base(path)}`, wide: true, body: box, actions: [{ label: 'Create environment', run: async () => { const made = await createEnv(path); return made ? undefined : false; } }, { label: 'Done', class: 'primary' }] }); listeners.delete(again);
}
export const offerFlask = async (path, name) => { const y = await dialog({ title: 'Set up Flask now?', body: [h('p', null, 'Flask is not part of Python, so this project needs its own environment with Flask installed. That takes a network connection once, and a few minutes in iSH.'), h('p', { class: 'dim' }, 'You can also do it later: the steps are in README.md.')], actions: [{ label: 'Later' }, { label: 'Set up', value: true, class: 'primary' }] }); if (y) await createEnv(path, 'requirements.txt'); };
