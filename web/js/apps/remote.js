// Connections: saved SSH hosts. Everything interactive happens in a Terminal window.
import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, confirmBox, field, ago, base, empty, shq, copyText, onContext } from '../ui.js';
import { get, post } from '../api.js';
import { openApp } from '../wm.js';
import { chooseFolder } from './files.js';

export async function remote(win, params) {
  let data = { items: [], keys: [] }; const body = h('div', { class: 'page' }); fill(win.body, body);
  const at = p => `${p.user}@${p.host.includes(':') ? '[' + p.host + ']' : p.host}`;
  const term = (p, run) => { post('/api/remote/used', { id: p.id }).catch(() => {}); openApp('terminal', { cwd: '~', run, title: p.name }); setTimeout(() => load().catch(() => {}), 800); };
  // The remote shell reads the folder, so it is quoted once for that shell and once for this one.
  const connect = p => term(p, `ssh -p ${p.port} ${p.folder ? '-t ' : ''}-- ${p.user}@${p.host}${p.folder ? ' ' + shq(`cd ${shq(p.folder)} && exec "$SHELL" -l`) : ''}`);
  const send = guard(async p => { const f = await chooseFolder('Choose a file to send', '~', { files: true }); if (f) term(p, `scp -P ${p.port} -- ${shq(f)} ${shq(`${at(p)}:${p.folder ? p.folder.replace(/\/$/, '') + '/' : ''}`)}`); });
  const fetchFile = guard(async p => { const r = h('input', { placeholder: 'logs/app.log', autocapitalize: 'off', autocorrect: 'off', spellcheck: false }); const v = await dialog({ title: 'Get a file', body: [field(`Path on ${p.name}`, r, p.folder ? `Starts from ${p.folder} unless it begins with a slash.` : 'Starts from your home folder there unless it begins with a slash.')], onopen: () => r.focus(), actions: [{ label: 'Cancel' }, { label: 'Choose where to put it', class: 'primary', run: () => { if (!r.value.trim()) throw Error('Enter the file path.'); return r.value.trim(); } }] }); if (!v) return; const to = await chooseFolder('Save into', '~/Documents').catch(() => null); if (!to) return; const from = v[0] === '/' || !p.folder ? v : p.folder.replace(/\/$/, '') + '/' + v; if ((await get('/api/fs/list', { path: to })).items.some(i => i.name === base(from)) && !await confirmBox('Replace the file here?', `“${base(from)}” already exists in that folder, and the copy would replace it.`, 'Replace')) return; term(p, `scp -P ${p.port} -- ${shq(`${at(p)}:${from}`)} ${shq(to + '/')}`); });
  const edit = async p => {
    const o = p || { port: 22 }, I = (k, a = {}) => h('input', { value: o[k] ?? '', autocapitalize: 'off', autocorrect: 'off', autocomplete: 'off', spellcheck: false, ...a }), n = I('name', { placeholder: 'Workshop Pi', autocapitalize: 'words' }), ho = I('host', { placeholder: '192.168.1.20' }), u = I('user', { placeholder: 'pi' }), po = I('port', { type: 'number', inputMode: 'numeric' }), f = I('folder', { placeholder: 'Optional' }), msg = h('p', { class: 'note', role: 'status' });
    const val = () => ({ id: o.id, name: n.value, host: ho.value.trim(), user: u.value.trim(), port: +po.value, folder: f.value.trim(), note: o.note });
    const r = await dialog({ title: p ? 'Edit connection' : 'Add a connection', body: [field('Name', n), field('Address', ho), h('div', { class: 'row nowrap' }, h('div', { class: 'grow' }, field('User', u)), h('div', { style: { width: '92px' } }, field('Port', po))), field('Start in folder', f), msg], onopen: () => (p ? n : ho).focus(),
      actions: [{ label: 'Check', run: async () => { msg.className = 'note'; msg.textContent = 'Checking'; const c = await post('/api/remote/check', val()); msg.textContent = c.text; msg.className = 'note' + (c.ok ? '' : ' bad'); return false; } }, { label: 'Cancel' }, { label: 'Save', class: 'primary', run: () => post('/api/remote/save', val()) }] });
    if (r && r.host) await load();
  };
  const useKey = guard(async p => {
    if (!data.keys.length) { if (await confirmBox('Make a key first?', 'A key lets you log in without typing the password each time. The Terminal will ask for a passphrase to protect it. Then choose this again.', 'Make a key', false)) openApp('terminal', { cwd: '~', run: 'ssh-keygen -t ed25519', title: 'Make a key' }); return; }
    const k = data.keys.find(x => x.name === 'id_ed25519') || data.keys[0];
    term(p, `ssh-copy-id -i ${shq(k.path)} -p ${p.port} ${p.user}@${p.host} || ssh -p ${p.port} -- ${p.user}@${p.host} 'umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys' < ${shq(k.path)}`);
  });
  const items = p => [{ label: 'Connect', icon: 'terminal', run: () => connect(p) }, { label: 'Send a file', icon: 'upload', run: () => send(p) }, { label: 'Get a file', icon: 'download', run: () => fetchFile(p) }, { label: 'Log in with a key', icon: 'key', run: () => useKey(p) }, '-', { label: 'Edit', icon: 'docs', run: () => edit(p).catch(fail) }, { label: 'Remove', icon: 'trash', danger: true, run: guard(async () => { if (await confirmBox(`Remove ${p.name}?`, 'Only the saved connection is removed. Nothing changes on the other computer.', 'Remove')) { await post('/api/remote/delete', { id: p.id }); await load(); } }) }];
  async function load() {
    data = await get('/api/remote'); if (win.closed) return;
    if (!data.ssh) return fill(body, empty('link', 'SSH is not installed yet', 'It is a small download from Alpine and lets this iPhone open terminals on your other computers.', btn('Install it', () => openApp('terminal', { run: 'apk add openssh-client', title: 'apk' }), { class: 'primary' }), btn('Check again', () => load().catch(fail))));
    fill(body, h('div', { class: 'page-h' }, h('h2', null, 'Connections'), btn('Add', () => edit().catch(fail), { icon: 'plus', class: 'primary' })),
      data.items.length ? h('div', { class: 'plist' }, data.items.map(p => { const el = h('div', { class: 'pitem' }, h('span', { class: 'tile', data: { app: 'remote' } }, icon('link', 22)), h('span', { class: 'grow' }, h('b', null, p.name), h('small', null, `${p.user}@${p.host}${p.port !== 22 ? ' port ' + p.port : ''}${p.used_at ? ', last used ' + ago(p.used_at) : ''}`)), btn('Connect', () => connect(p)), ibtn('more', p.name + ' menu', e => menu(e.currentTarget, items(p)))); onContext(el, at2 => menu(at2, items(p))); return el; })) : empty('link', 'No connections yet', 'Save a Raspberry Pi, a server or a computer that has SSH switched on. Heavy work can run there while this stays the screen.', btn('Add a connection', () => edit().catch(fail), { class: 'primary' })),
      h('h3', { class: 'gap' }, 'Your keys'), data.keys.length ? h('div', { class: 'plist tight' }, data.keys.map(k => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, h('b', null, k.name), h('small', null, k.public.split(' ')[0])), btn('Copy public key', () => copyText(k.public), { class: 'quiet' })))) : h('p', { class: 'dim' }, 'None yet. Without a key, SSH asks for the password each time.'),
      h('p', { class: 'dim' }, 'Passwords are typed into the Terminal and go straight to SSH. POCKET OS never sees or stores them. The first time, SSH shows the computer’s fingerprint and asks you to confirm it.'));
  }
  win.receive = () => load().catch(fail); await load(); if (params.create) edit().catch(fail);
}
