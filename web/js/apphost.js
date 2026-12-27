// Runs an installed app in a sandboxed frame and answers its requests.
// File, storage and project requests are checked again by the backend (pocketd/apps.py).
import { h, fill, btn, empty, toast, fail, dialog, confirmBox, copyText, base } from './ui.js';
import { post } from './api.js';
import { openApp, wins, saveSession, wm } from './wm.js';
import { onSettings, local } from './store.js';

const VARS = ['--bg0', '--bg1', '--bg2', '--bg3', '--line', '--line2', '--text', '--dim', '--accent', '--accent-ink', '--ok', '--warn', '--bad'];
const themeNow = () => { const s = getComputedStyle(document.documentElement); return { mode: document.documentElement.dataset.theme === 'light' ? 'light' : 'dark', vars: Object.fromEntries(VARS.map(v => [v, s.getPropertyValue(v).trim()])) }; };
const err = (message, code) => Object.assign(Error(message), { code });

export async function launch(win, params, app) {
  const canOpen = p => app.opens.includes((/\.(\w+)$/.exec(p) || [])[1]?.toLowerCase());
  const openedByPerson = p => post('/api/apps/grant', { id: app.id, path: p, mode: canOpen(p) ? 'write' : 'read' });   // "opens" was approved at install
  if (params.path) await openedByPerson(params.path);
  const frame = h('iframe', { title: app.name, class: 'app-frame', src: app.url }); frame.setAttribute('sandbox', 'allow-scripts allow-forms allow-modals allow-downloads');
  const has = p => { if (!app.granted.some(g => g.id === p)) throw err('This app does not have that permission.', 'denied'); };
  let port, beat = 0, closed;
  const send = m => port && port.postMessage(m), event = (name, data) => send({ event: name, data });
  const rpc = (method, args) => post('/api/apps/rpc', { id: app.id, method, args });
  let busy = false, recent = [];
  // One dialog at a time, and an app that keeps asking can be closed from the dialog itself.
  const oneAtATime = f => async a => {
    if (busy) throw err('Another dialog from this app is already open.', 'busy'); busy = true; local.set('asking', app.id);
    try {
      recent = recent.filter(t => Date.now() - t < 20000); recent.push(Date.now());
      if (recent.length > 3) { recent = []; if (await dialog({ title: `${app.name} keeps opening dialogs`, body: h('p', null, 'You can let it go on, or close it.'), actions: [{ label: 'Let it go on', value: 'go' }, { label: 'Close the app', value: 'close', class: 'danger' }] }) !== 'go') { win.close(true); throw err('Closed.', 'cancelled'); } }
      if (win.closed) throw err('Closed.', 'cancelled'); return await f(a);
    } finally { busy = false; local.del('asking'); }
  };
  const said = `${app.name} asks: `;
  const chooser = () => import('./apps/files.js');
  const API = Object.assign(Object.create(null), {
    'files.pick': oneAtATime(async a => { const p = await (await chooser()).chooseFolder(`${app.name}: choose a file`, '~', { files: true }); if (!p) throw err('Nothing was chosen.', 'cancelled'); await post('/api/apps/grant', { id: app.id, path: p, mode: a.write ? 'write' : 'read' }); return { path: p, name: base(p) }; }),
    'files.pickFolder': oneAtATime(async a => { const p = await (await chooser()).chooseFolder(`${app.name}: choose a folder to share with it`, '~'); if (!p) throw err('Nothing was chosen.', 'cancelled'); await post('/api/apps/grant', { id: app.id, path: p, mode: a.write ? 'write' : 'read' }); return { path: p, name: base(p) }; }),
    'files.saveAs': oneAtATime(async a => { const r = await (await chooser()).chooseFolder(`${app.name}: save`, '~/Documents', { ok: 'Save', name: String(a.name || 'untitled.txt').replace(/[/\0]/g, '-').slice(0, 200), run: p => post('/api/fs/write', { path: p, text: String(a.text), create: true }) }); if (!r) throw err('Not saved.', 'cancelled'); await post('/api/apps/grant', { id: app.id, path: r.path, mode: 'write' }); return { path: r.path, etag: r.etag, name: base(r.path) }; }),
    'terminal.open': oneAtATime(async a => { has('terminal'); const c = String(a.command || ''); if (/[\x00-\x1f\x7f]/.test(c)) throw err('Commands must be a single line.', 'bad_value'); const cwd = String(a.cwd || '~'); if (/[\x00-\x1f\x7f]/.test(cwd)) throw err('That is not a folder.', 'bad_value'); const ok = await dialog({ title: 'Run this in the Terminal?', body: [h('p', null, `${app.name} wants to run:`), h('pre', { class: 'cmd' }, c || '(just open a terminal)'), h('p', null, 'In the folder ', h('b', { class: 'mono' }, cwd)), h('p', { class: 'dim' }, 'It runs with full access to iSH. Only continue if you understand it.')], actions: [{ label: 'Cancel', value: false }, { label: 'Run', value: true, class: 'danger' }] }); if (!ok) throw err('You declined.', 'cancelled'); openApp('terminal', { cwd, run: c || undefined, title: app.name }); return true; }),
    'window.title': a => { win.title(String(a.text).slice(0, 80)); }, 'window.close': () => { win.close(); }, 'window.open': a => { if (app.window.single) throw err('This app is limited to one window.', 'single'); if (wins.filter(w => w.app === app.id).length > 4) throw err('Too many windows.', 'busy'); openApp(app.id, { launch: a.launch, fresh: true }); },
    toast: a => { if (Date.now() - beat < 400) return; beat = Date.now(); toast(`${app.name}: ${String(a.text).slice(0, 200)}`, ['good', 'warn', 'bad'].includes(a.kind) ? a.kind : ''); },
    notify: a => { has('notifications'); const t = `${app.name}: ${String(a.title).slice(0, 100)}${a.text ? '. ' + String(a.text).slice(0, 200) : ''}`; toast(t, '', { keep: true, ms: 9000 }); },
    openFile: async a => { await rpc('files.read', { path: a.path }).catch(e => { if (e.code !== 'binary' && e.code !== 'too_large') throw e; }); const { openPath, usualApp } = await import('./shell.js'), p = String(a.path); openPath({ path: p }, usualApp((/\.(\w+)$/.exec(p) || [])[1]?.toLowerCase() || '')); },   // built-in apps only: opening a file must never hand an app more access
    'clipboard.write': a => { has('clipboard.write'); return copyText(String(a.text)); },
    error: a => post('/api/apps/error', { id: app.id, text: String(a.text).slice(0, 2000) }),
  });
  API.confirm = oneAtATime(async a => !!await confirmBox(said + String(a.title).slice(0, 100), String(a.text || '').slice(0, 600), String(a.label || 'Continue').slice(0, 30), false));
  const onmessage = async ({ data: m }) => {
    if (!m || typeof m !== 'object') return;
    if (m.closed) return closed && closed();
    // Taps and keys inside the frame count as activity of this page too, so without any of it these messages are made up.
    const real = document.activeElement === frame && (!navigator.userActivation || navigator.userActivation.isActive);
    if (m.focus) return real && win.focus();
    if (m.key) { if (real && wm.focused === win) dispatchEvent(new KeyboardEvent('keydown', { ...m.key, bubbles: true, cancelable: true })); return; }
    if (typeof m.method !== 'string' || typeof m.id !== 'number') return;
    try {
      const args = m.args && typeof m.args === 'object' ? m.args : {};
      const result = API[m.method] ? await API[m.method](args) : await rpc(m.method, args);
      send({ reply: m.id, result: result === undefined ? true : result });
    } catch (e) { send({ reply: m.id, error: { message: e.message, code: e.code || 'failed' } }); }
  };
  let loaded = false;
  frame.addEventListener('load', () => {
    if (loaded) {   // it left its own page; whatever is there now gets nothing
      port && port.close(); port = null;
      return fill(win.body, empty('warn', `${app.name} was stopped`, 'It tried to leave its own page.', btn('Start again', () => { win.close(true); openApp(app.id); })));
    }
    loaded = true;
    const c = new MessageChannel(); port = c.port1; port.onmessage = onmessage;
    // "*" is required because the frame has no origin. Only its own document can be listening.
    frame.contentWindow.postMessage({ pocket: 1, app: { id: app.id, name: app.name, version: app.version, permissions: app.granted.map(g => g.id) }, launch: params.launch || (params.path ? { path: params.path } : {}), theme: themeNow() }, '*', [c.port2]);
  });
  fill(win.body, frame);
  win.title(app.name);
  win.onfocus = () => frame.focus();
  win.save = () => ({ launch: params.launch });
  win.receive = async p => { if (p.path) { await openedByPerson(p.path).catch(fail); event('open', { path: p.path }); } else if (p.launch) event('open', p.launch); };
  const seen = new IntersectionObserver(e => event(e[0].isIntersecting ? 'resume' : 'suspend')); seen.observe(frame);
  win.beforeClose = () => new Promise(r => { if (!port) return r(true); closed = () => r(true); event('closing'); setTimeout(() => r(true), 2000); });
  win.cleanup.push(() => { seen.disconnect(); port && port.close(); }, onSettings(p => { if ('accent' in p || 'theme' in p) setTimeout(() => event('theme', themeNow()), 50); }));
  win.configChanged = values => event('config', values);
  saveSession();
}
