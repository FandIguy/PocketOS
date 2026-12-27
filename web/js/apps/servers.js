import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, confirmBox, field, check, base, ago, empty, spinner } from '../ui.js';
import { get, post, link } from '../api.js';
import { openApp, wins } from '../wm.js';
import { chooseFolder } from './files.js';
const ST = { running: ['Running', 'ok'], starting: ['Starting', 'wait'], silent: ['Running, but nothing answers on this port', 'bad'], stopped: ['Stopped', ''], exited: ['Stopped by itself', 'bad'] };
const url = (port, path = '/') => `http://127.0.0.1:${port}${path}`;
const freePort = items => { let p = 8080; while (items.some(s => s.port === p) || p === +location.port) p++; return p; };

export async function waitUp(id, ms = 45000) { const end = Date.now() + ms; for (;;) { const s = (await get('/api/servers')).items.find(x => x.id === id); if (!s || s.state === 'running') return s; if (s.state === 'exited' || Date.now() > end) throw Error(`The server for ${s ? s.name : 'this folder'} did not start. Its output is in Servers.`); await new Promise(r => setTimeout(r, 500)); } }
// Serve a folder with a real server and show it. Reuses a server that already points there.
export async function previewFolder(dir, name, path = '/', cmd = '') {
  const { items } = await get('/api/servers'); let s = items.find(x => x.dir === dir && !x.cmd === !cmd) || (!cmd && items.find(x => x.dir === dir));
  if (!s) s = await post('/api/servers/save', { name: name || base(dir), dir, port: freePort(items), cmd });
  if (s.state !== 'running') { toast(`Starting a server on port ${s.port}`); for (let i = 0; ; i++) try { await post('/api/servers/start', { id: s.id }); break; } catch (e) { if (e.code !== 'port_busy' || i > 5) throw e; items.push({ port: s.port }); s = await post('/api/servers/save', { id: s.id, port: freePort(items) }); } await waitUp(s.id); }
  wins.filter(w => w.app === 'servers' && w.reload).forEach(w => w.reload());
  const u = url(s.port, path.split('/').map(encodeURIComponent).join('/')), w = wins.find(x => x.app === 'preview' && x.port === s.port);
  if (w) { w.focus(true); w.go(u); return w; } return openApp('preview', { url: u, fresh: true });
}
export async function servers(win, params) {
  let items = [], sel = null, logT = '';
  const list = h('div', { class: 'plist' }), log = h('pre', { class: 'log', tabIndex: 0, 'aria-label': 'Server output' }), logH = h('div', { class: 'log-h' });
  fill(win.body, h('div', { class: 'page fixed' }, h('div', { class: 'page-h' }, h('h2', null, 'Servers'), btn('Add server', () => edit(), { icon: 'plus', class: 'primary' })), list, logH, log));
  const act = (what, s) => guard(async () => { const r = await post('/api/servers/' + what, { id: s.id }); sel = s.id; await load(); if (what === 'stop') toast(`${s.name} stopped`); else { await waitUp(s.id); await load(); toast(`${s.name} is running on port ${r.port}`, 'good'); } });
  async function load() {
    const r = await get('/api/servers'); if (win.closed) return; items = r.items; if (!items.some(s => s.id === sel)) sel = (items.find(s => s.pid) || items[0] || {}).id;
    fill(list, items.length ? items.map(s => { const [l, c] = ST[s.state]; return h('div', { class: 'pitem srv' + (s.id === sel ? ' on' : '') }, h('button', { type: 'button', class: 'grow srv-m', onclick: () => { sel = s.id; load().catch(fail); } }, h('b', null, h('i', { class: 'dot ' + c }), s.name), h('small', null, `${s.state === 'exited' ? `${l} with code ${s.code}` : s.foreign ? 'Stopped. Another program is using this port' : l}, port ${s.port}${s.lan ? ', visible on your Wi-Fi' : ''}`), h('small', null, s.cmd || s.dir)),
      h('div', { class: 'row' }, s.pid ? [s.state === 'running' && btn('Open', () => openApp('preview', { url: url(s.port), fresh: true })), ibtn('refresh', 'Restart ' + s.name, act('restart', s)), ibtn('stop', 'Stop ' + s.name, act('stop', s))] : btn('Start', act('start', s), { icon: 'play' }), ibtn('more', 'Server menu', e => menu(e.currentTarget, [{ label: 'Open in new tab', icon: 'preview', disabled: s.state !== 'running', run: () => open(url(s.port), '_blank', 'noopener') }, { label: 'Edit', icon: 'docs', disabled: !!s.pid, run: () => edit(s) }, { label: 'Remove', icon: 'trash', danger: true, run: guard(async () => { if (await confirmBox(`Remove ${s.name}?`, s.pid ? 'It will be stopped first. Your files are not touched.' : 'Your files are not touched.', 'Remove')) { await post('/api/servers/delete', { id: s.id }); load(); } }) }])))); }) : empty('servers', 'No servers yet', 'Add a folder to serve it on localhost and see it in Preview.', btn('Add server', () => edit(), { class: 'primary' })));
    const s = items.find(x => x.id === sel); logH.hidden = log.hidden = !s; if (!s) return;
    const t = (await get('/api/servers/log', { id: s.id })).text; fill(logH, h('b', null, 'Output from ' + s.name), s.since && h('small', null, `process ${s.pid}, started ${ago(s.since)}`));
    if (t !== logT) { const end = log.scrollTop + log.clientHeight > log.scrollHeight - 30; logT = t; log.textContent = t || 'No output yet.'; if (end) log.scrollTop = log.scrollHeight; }
  }
  const edit = async s => {
    const o = s || { name: '', dir: params.dir || '', port: freePort(items), cmd: '' }, d = h('input', { value: o.dir, placeholder: '/root/Projects/site', autocapitalize: 'off', autocorrect: 'off', spellcheck: false }), n = h('input', { value: o.name, placeholder: 'Uses the folder name' }), p = h('input', { type: 'number', inputMode: 'numeric', value: o.port }), c = h('input', { value: o.cmd, placeholder: 'python3 app.py', autocapitalize: 'off', autocorrect: 'off', spellcheck: false }), lan = check('Let other devices on this Wi-Fi open it', !!o.lan);
    const r = await dialog({ title: s ? 'Edit server' : 'Add server', body: [h('div', { class: 'field' }, h('span', null, 'Folder'), h('div', { class: 'row nowrap' }, d, btn('Browse', async () => { const x = await chooseFolder('Folder to serve', d.value || '~'); if (x) d.value = x; }))), field('Name', n), field('Port', p), field('Command', c, 'Leave empty for a plain file server. Your command can read the port from $PORT and the address from $HOST. It gets the variables and Python environment from the project’s run settings.'), lan, h('p', { class: 'dim' }, 'Leave this off on public Wi-Fi: anyone on the network could read the folder.')], actions: [{ label: 'Cancel' }, { label: s ? 'Save' : 'Add server', class: 'primary', run: () => post('/api/servers/save', { id: s && s.id, dir: d.value.trim() || undefined, name: n.value.trim(), port: +p.value, cmd: c.value, lan: lan.input.checked }) }] });
    if (r && r.id) { sel = r.id; await load().catch(fail); }
  };
  win.reload = () => load().catch(() => {});
  const t = setInterval(() => { if (!document.hidden && !win.el.hidden && link.state === 'online') win.reload(); }, 3000); win.cleanup.push(() => clearInterval(t));
  await load();
}
