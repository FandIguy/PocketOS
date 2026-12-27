// App Manager: installed apps, catalog, permissions, settings, errors.
import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, confirmBox, field, select, check, size, ago, empty, spinner } from '../ui.js';
import { get, post } from '../api.js';
import { settings, setSettings } from '../store.js';
import { apps, openApp, wins, saveSession } from '../wm.js';
import { registry, loadApps, applyApps, BUILTIN, CATEGORIES } from '../registry.js';
import { chooseFolder } from './files.js';

export async function appmgr(win, params) {
  let tab = params.tab || 'installed', cur = params.id || null; const body = h('div', { class: 'page' });
  const seg = h('div', { class: 'seg' }); fill(win.body, h('div', { class: 'bar' }, h('div', { class: 'grow' }, seg)), body);
  const tile = (ic, id, n = 22) => h('span', { class: 'tile', data: { app: id } }, icon(ic || 'packages', n));
  const changed = async () => { await loadApps(); await draw(); };
  // Close windows of an app before its code is replaced, disabled or removed.
  const shut = async id => { for (const w of wins.filter(x => x.app === id)) if (!await w.close()) return false; return true; };

  async function install(source) {
    const p = await post('/api/apps/install', { source });
    const same = p.installed === p.version, fresh = p.asks.filter(a => a.new);
    const exts = p.asks.flatMap(a => a.id.startsWith('opens:') ? a.id.slice(6).split(',') : []), useFor = exts.length > 0 && !p.installed && check(`Use it for ${exts.map(e => '.' + e).join(', ')} files from now on`, false);
    const ok = await dialog({ title: p.installed ? `Update ${p.name}?` : `Install ${p.name}?`, body: [h('p', null, p.description), h('p', { class: 'dim' }, `Version ${p.version}${p.author ? ' by ' + p.author : ''}${p.installed ? (same ? ', the same version you have' : `, replacing ${p.installed}`) : ''}.`), p.older && h('p', { class: 'warn' }, 'This is older than the version you have.'),
      h('b', null, p.asks.length ? 'This app will be able to:' : 'This app asks for no special access.'), p.asks.length > 0 && h('ul', { class: 'bul' }, p.asks.map(a => h('li', null, a.text, p.installed && a.new && h('b', { class: 'warn' }, ' (new)')))), h('p', { class: 'dim' }, 'It runs in a sandbox: it can’t see your files or use the Terminal beyond what is listed. Browsers can’t cut a page off from the network completely, so give files only to apps you trust.'), useFor],
      actions: [{ label: 'Cancel' }, { label: p.installed ? (fresh.length ? 'Allow and update' : 'Update') : p.asks.length ? 'Allow and install' : 'Install', value: true, class: 'primary' }] });
    if (!ok || (p.installed && !await shut(p.id))) return;
    await post('/api/apps/install', { source, approved: p.asks.map(a => a.id) }); await loadApps(); if (useFor && useFor.input.checked) setSettings({ defaults: { ...settings.defaults, ...Object.fromEntries(exts.map(e => [e, p.id])) } }); cur = p.id; tab = 'installed'; await draw(); toast(`${p.name} is ready`, 'good', { action: 'Open', run: () => openApp(p.id) });
  }
  const fromFile = guard(async () => { const p = await chooseFolder('Choose an app ZIP', '~', { files: true }); if (p) await install(p); });
  const fromFolder = guard(async () => { const p = await chooseFolder('Choose an app folder', '~/Apps').catch(() => null); if (p) await install(p); });

  async function draw() {
    if (win.closed) return;
    fill(seg, [['installed', 'Apps'], ['catalog', 'Catalog'], ['make', 'Make your own']].map(([k, l]) => h('button', { type: 'button', class: tab === k ? 'on' : '', 'aria-pressed': tab === k, onclick: () => { tab = k; cur = null; draw().catch(fail); } }, l)));
    win.title(cur ? (BUILTIN[cur] || registry.installed.find(a => a.id === cur) || {}).name || 'App Manager' : 'App Manager'); saveSession();
    if (tab === 'catalog') return catalog(); if (tab === 'make') return make(); if (cur && !BUILTIN[cur]) return detail(cur);
    const off = new Set(settings.disabledApps || []);
    fill(body, h('div', { class: 'page-h' }, h('h2', null, 'Installed apps'), btn('Install from file', e => menu(e.currentTarget, [{ label: 'App ZIP', icon: 'packages', run: fromFile }, { label: 'App folder', icon: 'folder', run: fromFolder }]), { icon: 'plus' })),
      registry.installed.length ? h('div', { class: 'plist' }, registry.installed.map(a => h('button', { type: 'button', class: 'pitem' + (a.enabled ? '' : ' gone'), onclick: () => { cur = a.id; draw().catch(fail); } }, tile(a.iconUrl, a.id), h('span', { class: 'grow' }, h('b', null, a.name), h('small', null, a.broken ? 'Problem: ' + a.broken : a.description)), h('small', null, a.enabled ? a.version : 'Off')))) : h('p', { class: 'dim' }, 'None yet. The catalog has some to start with.'),
      h('h3', { class: 'gap' }, 'Built in'), h('p', { class: 'dim' }, 'Turn off the ones you don’t use. Their data is kept.'),
      CATEGORIES.map(c => Object.values(BUILTIN).filter(a => a.category === c)).filter(l => l.length).map(l => h('div', { class: 'plist tight' }, h('small', { class: 'cat' }, l[0].category), l.map(a => h('div', { class: 'pitem' }, tile(a.icon, a.id, 19), h('b', { class: 'grow' }, a.name), a.core ? h('small', null, 'Always on') : check('', !off.has(a.id), async v => { if (!v && !await shut(a.id)) return draw(); v ? off.delete(a.id) : off.add(a.id); setSettings({ disabledApps: [...off] }); applyApps(); }))))));
  }
  async function catalog() {
    fill(body, spinner('Reading the catalog')); const r = await get('/api/apps/catalog'); if (tab !== 'catalog') return;
    fill(body, h('div', { class: 'page-h' }, h('h2', null, 'Catalog'), btn('Refresh', () => catalog().catch(fail), { icon: 'refresh' })), h('p', { class: 'dim' }, `Apps that came with POCKET OS, plus any app folder you put in ${r.folder}. Nothing is downloaded.`), r.items.length ? h('div', { class: 'plist' }, r.items.map(a => { const have = registry.installed.find(x => x.id === a.id); return h('div', { class: 'pitem' }, tile('packages', a.id), h('span', { class: 'grow' }, h('b', null, a.name, ' ', h('small', null, a.version || '')), h('small', null, a.broken ? 'Can’t be installed: ' + a.broken : a.description), !a.bundled && h('small', null, 'From your Apps folder')), !a.broken && (have && have.version === a.version ? (a.bundled ? h('small', null, 'Installed') : btn('Reinstall', guard(() => install(a.source)))) : btn(have ? 'Update' : 'Install', guard(() => install(a.source)), { class: 'primary' }))); })) : h('p', { class: 'dim' }, 'The catalog is empty.'));
  }
  function make() {
    const n = h('input', { placeholder: 'My app' });
    fill(body, h('h2', null, 'Make your own app'), h('p', null, 'An app is a folder with a manifest and a web page. Edit it here in Code Studio, then install it. No build step.'), field('Name', n), h('div', { class: 'row' }, btn('Create it', guard(async () => { const name = n.value.trim(); if (!name) return n.focus(); const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'app'; const r = await post('/api/apps/new', { name }); await openApp('code', { root: r.path, path: r.path + '/index.html' }); toast(`Created ${slug} in your Apps folder. Install it from the Catalog.`, 'good'); }), { class: 'primary' }), btn('Read the SDK guide', guard(async () => { const r = await get('/api/apps/guide'); const { render } = await import('./md.js'); const el = h('article', { class: 'md' }); render(el, r.text); dialog({ title: 'App SDK', wide: true, body: el, actions: [{ label: 'Done', class: 'primary' }] }); }), { icon: 'book' })));
  }
  async function detail(id) {
    let a; try { a = await get('/api/apps/details', { id }); } catch (e) { if (e.status === 404) { cur = null; return draw(); } throw e; }
    const v = { ...a.values }, saveV = guard(async () => { await post('/api/apps/update', { id, values: v }); wins.filter(w => w.app === id && w.configChanged).forEach(w => w.configChanged(v)); });
    const setting = s => s.type === 'boolean' ? check(s.label, !!v[s.key], x => { v[s.key] = x; saveV(); }) : s.type === 'choice' ? field(s.label, select(s.options, v[s.key], x => { v[s.key] = x; saveV(); })) : field(s.label, h('input', { type: s.type === 'number' ? 'number' : 'text', value: v[s.key] ?? '', onchange: e => { const x = s.type === 'number' ? parseFloat(e.target.value) : e.target.value; if (s.type === 'number' && !isFinite(x)) return toast('Enter a number.', 'warn'); v[s.key] = x; saveV(); } }));
    fill(body, h('div', { class: 'page-h' }, h('div', { class: 'row nowrap' }, ibtn('back', 'All apps', () => { cur = null; draw().catch(fail); }), tile(a.iconUrl, id, 26), h('div', null, h('h2', null, a.name), h('small', null, `${a.version}${a.author ? ' by ' + a.author : ''}`))), h('div', { class: 'row' }, a.enabled && !a.broken && btn('Open', () => openApp(id), { class: 'primary' }), ibtn('more', 'App menu', e => menu(e.currentTarget, [a.rollback && { label: 'Go back to the previous version', icon: 'undo', run: guard(async () => { if (await shut(id)) { await post('/api/apps/rollback', { id }); await changed(); } }) }, { label: 'Uninstall', icon: 'trash', danger: true, run: guard(async () => { const c = await dialog({ title: `Uninstall ${a.name}?`, body: h('p', null, `Its saved data is ${size(a.data)}. Documents it created stay where they are.`), actions: [{ label: 'Cancel' }, { label: 'Uninstall, keep data', value: 'keep' }, { label: 'Uninstall and delete data', value: 'all', class: 'danger' }] }); if (!c || !await shut(id)) return; await post('/api/apps/remove', { id, keepData: c === 'keep' }); cur = null; await changed(); toast('Uninstalled'); }) }])))),
      a.broken && h('p', { class: 'note bad' }, a.broken), h('p', null, a.description), check('App is on', a.enabled, guard(async x => { if (!x && !await shut(id)) return draw(); await post('/api/apps/update', { id, enabled: x }); await changed(); })),
      a.settings.length > 0 && [h('h3', { class: 'gap' }, 'Settings'), a.settings.map(setting)],
      h('h3', { class: 'gap' }, 'Permissions'), a.granted.length ? h('div', { class: 'plist tight' }, a.granted.map(g => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, g.text), btn('Take back', guard(async () => { if (!await confirmBox('Take back this permission?', `${a.name} may stop working properly. Reinstall it to grant this again.`, 'Take back')) return; await post('/api/apps/update', { id, revoke: g.id }); if (await shut(id)) await changed(); }), { class: 'quiet' })))) : h('p', { class: 'dim' }, 'No special access. It can only use its own storage and files you pick for it.'),
      h('h3', { class: 'gap' }, 'Errors'), a.errors.length ? h('div', { class: 'plist tight' }, a.errors.slice(0, 8).map(e => h('div', { class: 'ev' }, h('span', { class: 'grow val mono' }, e.text.slice(0, 400)), h('small', null, ago(e.at))))) : h('p', { class: 'dim' }, 'None reported.'), h('p', { class: 'dim' }, `Uses ${size(a.data)} of storage. Installed ${ago(a.installed)}.`));
    if (a.readme) { const { render } = await import('./md.js'); const el = h('article', { class: 'md box' }); render(el, a.readme); body.append(h('h3', { class: 'gap' }, 'About'), el); }
  }
  win.save = () => ({ tab, id: cur }); win.receive = p => { if (p.tab) tab = p.tab; cur = p.id || null; draw().catch(fail); };
  await draw(); if (params.install) await install(params.install);
}
