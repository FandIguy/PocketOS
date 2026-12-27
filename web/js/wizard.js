// First-run setup: five short steps, each one a real setting. People who already use POCKET OS get a notice instead.
import { h, fill, icon, btn, field, select, check, toast, dialog, guard, spinner } from './ui.js';
import { get, post } from './api.js';
import { settings, setSettings } from './store.js';
import { accents, accentColour, WALLS, THEMES } from './look.js';
import { apps, openApp } from './wm.js';

const DONE = '1.1';
export async function firstRun() {
  if (settings.setupDone) return;
  let forced = false; try { forced = !!localStorage.getItem('pos.forceWizard'); } catch { /* storage unavailable */ }
  if (navigator.webdriver && !forced) return;
  const [p, d] = await Promise.all([get('/api/projects'), get('/api/fs/search', { path: '~/Documents', limit: 1 }).catch(e => { if (e.code === 'not_found' || e.status === 404) return { items: [] }; throw e; })]);
  if (!p.items.length && !d.items.length) return wizard();
  setSettings({ setupDone: DONE });
  toast('POCKET OS is now version 1.1.', '', { keep: true, ms: 12000, action: 'What is new', run: whatsNew });
}
export const whatsNew = () => dialog({ title: 'What is new in 1.1', body: h('ul', { class: 'bul' }, [
  'Light and dark themes, more wallpapers, and your own picture as a background.', 'Workspaces: swipe along the menu bar to change, or tap the small marks there to see every window.', 'A launcher that groups apps and searches files, projects, settings and actions.',
  'Notifications stay after a reload. The control panel has quick settings.', 'Your own keyboard shortcuts, desktop icons and default apps, all in Settings.', 'A Dashboard, installable apps, and more built-in tools. They are all in the launcher.'].map(t => h('li', null, t))), actions: [{ label: 'Open Settings', run: () => { openApp('settings'); } }, { label: 'Done', class: 'primary' }] });

// Code Studio, Documents and Terminal have their own colours. Follow the desktop only while they are still on a stock theme.
const matchEditors = t => { const [from, to] = t === 'light' ? ['midnight', 'paper'] : ['paper', 'midnight'], p = {}; for (const k of ['codeTheme', 'termTheme']) if (settings[k] === from) p[k] = to; return p; };

export function wizard() {
  document.getElementById('wizard')?.remove();
  let step = 0;
  const body = h('div', { class: 'wz-body' }), dots = h('span', { class: 'pips' }), title = h('h2', { id: 'wz-title', tabIndex: -1 }), foot = h('div', { class: 'wz-foot' });
  const box = h('div', { id: 'wizard', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'wz-title' }, h('div', { class: 'wz-card' }, h('header', null, title, dots), body, foot));
  const end = () => { box.remove(); setSettings({ setupDone: DONE }); };
  const seg = (list, value, pick, label) => h('div', { class: 'seg wide', role: 'group', 'aria-label': label }, list.map(([k, l]) => h('button', { type: 'button', class: k === value ? 'on' : '', 'aria-pressed': k === value, onclick: () => pick(k) }, l)));

  const STEPS = [
    ['Choose a look', () => [h('p', { class: 'dim' }, 'The desktop behind this card changes as you choose.'),
      seg(THEMES, settings.theme, v => { setSettings({ theme: v, ...(v !== 'auto' && matchEditors(v)) }); draw(); }, 'Theme'),
      h('div', { class: 'row acc-row', role: 'group', 'aria-label': 'Accent colour' }, accents.map(a => h('button', { type: 'button', class: 'acc' + (settings.accent === a ? ' on' : ''), style: { background: accentColour(a) }, 'aria-label': a, 'aria-pressed': settings.accent === a, onclick: () => { setSettings({ accent: a }); draw(); } }))),
      seg(WALLS.filter(w => w[0] !== 'image'), settings.wall, v => { setSettings({ wall: v }); draw(); }, 'Wallpaper')]],
    ['Pick the apps in your dock', () => { const list = Object.entries(apps).filter(([, a]) => !a.hide && a.builtin); return [h('p', { class: 'dim' }, 'Everything else stays in the launcher. You can change this at any time.'), h('div', { class: 'wz-apps' }, list.map(([id, a]) => { const on = settings.pinned.includes(id); return h('button', { type: 'button', class: 'wz-app' + (on ? ' on' : ''), 'aria-pressed': on, onclick: () => { setSettings({ pinned: on ? settings.pinned.filter(x => x !== id) : [...settings.pinned, id] }); const t = body.scrollTop; draw(); body.scrollTop = t; } }, h('span', { class: 'tile', data: { app: id } }, icon(a.icon, 22)), h('span', null, a.name), on && icon('check', 15)); }))]; }],
    ['Set up the editor', () => { const sample = h('pre', { class: 'wz-code', style: { fontSize: settings.codeSize + 'px', whiteSpace: settings.wrap ? 'pre-wrap' : 'pre' } }, 'def greet(name):\n' + ' '.repeat(settings.tabSize) + 'return "Hello, " + name + ". This longer line shows what wrapping does."'); const set = p => { setSettings(p); draw(); };
      return [field('Text size', select([11, 12, 13, 14, 15, 16, 18, 20].map(n => [String(n), n + ' px']), String(settings.codeSize), v => set({ codeSize: +v }))), field('Indent width', select([['2', '2 spaces'], ['4', '4 spaces'], ['8', '8 spaces']], String(settings.tabSize), v => set({ tabSize: +v }))), check('Wrap long lines', settings.wrap, v => set({ wrap: v })), sample]; }],
    ['Bring in your projects', async () => {
      const items = (await get('/api/projects')).items;
      const addOne = guard(async () => { const p = await (await import('./apps/files.js')).chooseFolder('Choose a project folder', '~', { ok: 'Add this folder' }); if (!p) return; const r = await post('/api/projects/add', { path: p }); toast(`Added ${r.name}`, 'good'); (await import('./shell.js')).drawIcons(); draw(); });
      return [h('p', null, 'New projects are created in Home/Projects, as normal folders.'), h('p', { class: 'dim' }, 'If you already have code in iSH, add its folder. Nothing is moved or copied.'), h('div', { class: 'row' }, btn('Add a folder', addOne, { icon: 'folder' })), items.length > 0 && h('div', { class: 'plist tight' }, items.slice(0, 6).map(p => h('div', { class: 'pitem' }, icon('projects', 19), h('span', { class: 'grow' }, h('b', null, p.name), h('small', null, p.path)))))]; }],
    ['Optional tools', async () => {
      const intro = h('p', { class: 'dim' }, 'These come from Alpine Linux and need internet. Installing runs in a Terminal window, where you can watch and stop it.');
      let have; try { have = new Set((await get('/api/packages')).items.map(i => i.name)); } catch (e) { return [intro, h('p', { class: 'note bad' }, e.message)]; }
      const list = [['git', 'Version control, used by the Git app'], ['py3-pip', 'Installs Python packages'], ['nano', 'A small text editor for the terminal']], pick = new Set(list.map(x => x[0]).filter(n => !have.has(n)));
      const go = btn('Install in Terminal', () => { end(); openApp('terminal', { cwd: '~', run: 'apk add ' + [...pick].join(' '), title: 'Install', fresh: true }); }, { icon: 'terminal' });
      return [intro, h('div', { class: 'plist tight' }, list.map(([n, why]) => h('div', { class: 'pitem' }, have.has(n) ? icon('check', 19) : h('input', { type: 'checkbox', checked: true, 'aria-label': 'Install ' + n, onchange: e => { e.target.checked ? pick.add(n) : pick.delete(n); go.disabled = !pick.size; } }), h('span', { class: 'grow' }, h('b', null, n), h('small', null, have.has(n) ? 'Already installed' : why))))), pick.size > 0 && h('div', { class: 'row' }, go)]; }],
  ];
  let turn = 0;
  async function draw(moved) {
    const me = ++turn, [t, make] = STEPS[step], last = step === STEPS.length - 1;
    title.textContent = t; fill(dots, STEPS.map((_, i) => h('i', { class: i === step ? 'on' : i < step ? 'used' : '' }))); dots.setAttribute('aria-label', `Step ${step + 1} of ${STEPS.length}`);
    fill(foot, btn('Skip setup', () => { end(); toast('You can run setup again from Settings, About.'); }, { class: 'quiet' }), h('span', { class: 'grow' }), step > 0 && btn('Back', () => { step--; draw(true); }), btn(last ? 'Finish' : 'Next', () => { if (last) { end(); toast('Setup is finished. Tap the logo in the corner to open an app.', 'good'); } else { step++; draw(true); } }, { class: 'primary' }));
    const at = !moved && document.activeElement && body.contains(document.activeElement) ? [...body.querySelectorAll('button,input,select')].indexOf(document.activeElement) : -1;
    let v = make(); if (v && v.then) { fill(body, spinner()); v = await v.catch(e => h('p', { class: 'note bad' }, e.message)); if (me !== turn) return; }
    fill(body, v); if (moved) { body.scrollTop = 0; title.focus({ preventScroll: true }); } else if (at >= 0) body.querySelectorAll('button,input,select')[at]?.focus({ preventScroll: true });
  }
  document.body.append(box); return draw(true);
}
