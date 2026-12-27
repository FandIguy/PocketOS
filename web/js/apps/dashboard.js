// Dashboard: small live panels that can be added, removed, reordered and set up.
import { h, fill, icon, ibtn, btn, menu, guard, fail, dialog, field, select, check, size, ago, empty, spinner, debounce, sortable, toast } from '../ui.js';
import { get, post, link } from '../api.js';
import { settings, setSettings, onSettings } from '../store.js';
import { openApp, apps, saveSession } from '../wm.js';
import { openPath, projectMenu } from '../shell.js';
import { fileIcon } from './files.js';

const FILES = '.md,.txt,.py,.js,.ts,.html,.css,.json,.sh,.csv,.gd,.toml,.yml,.yaml,.sql,.c,.h,.cpp,.rs,.go,.png,.jpg,.jpeg,.gif,.webp,.svg,.pdf,.mp3,.wav';
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const counts = [3, 5, 8, 12].map(n => [String(n), String(n)]);
const row = (ic, title, sub, run, tint) => h('button', { type: 'button', class: 'dw-row', onclick: run }, h('span', { class: 'ln-ic', data: tint && { app: tint } }, icon(ic, 18)), h('span', { class: 'grow' }, title), sub && h('small', null, sub));
const none = text => h('p', { class: 'dim' }, text);

// Each kind: name, icon, defaults for its options, options(form) and draw(body, options, refresh). `every` is in seconds.
const KINDS = {
  clock: { name: 'Clock', icon: 'clock', def: { h24: false, seconds: false }, form: o => [check('24-hour clock', o.h24, v => { o.h24 = v; }), check('Show seconds', o.seconds, v => { o.seconds = v; })], every: 1, quiet: true,
    draw(b, o) { const d = new Date(), t = d.toLocaleTimeString([], { hour: o.h24 ? '2-digit' : 'numeric', minute: '2-digit', ...(o.seconds && { second: '2-digit' }), hour12: !o.h24 }); const old = b.querySelector('.dw-time'); if (old) { if (old.textContent !== t) old.textContent = t; if (old.dataset.day === iso(d)) return; }
      fill(b, h('div', { class: 'dw-time', data: { day: iso(d) } }, t), h('div', { class: 'dim' }, d.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }))); } },
  calendar: { name: 'Calendar', icon: 'calendar', def: { monday: false }, form: o => [check('Weeks start on Monday', o.monday, v => { o.monday = v; })],
    async draw(b, o, w) {
      const now = new Date(), m = w.month = w.month || new Date(now.getFullYear(), now.getMonth(), 1), first = o.monday ? (m.getDay() + 6) % 7 : m.getDay(), n = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate(), due = w.due || {};
      const go = by => () => { w.month = new Date(m.getFullYear(), m.getMonth() + by, 1); KINDS.calendar.draw(b, o, w).catch(fail); };
      fill(b, h('div', { class: 'dw-mon' }, h('b', { class: 'grow' }, m.toLocaleDateString([], { month: 'long', year: 'numeric' })), ibtn('back', 'Previous month', go(-1), { size: 16 }), ibtn('fwd', 'Next month', go(1), { size: 16 })),
        h('div', { class: 'dw-cal' }, Array.from({ length: 7 }, (_, i) => h('small', { 'aria-hidden': 'true' }, new Date(2023, 0, 1 + i + (o.monday ? 1 : 0)).toLocaleDateString([], { weekday: 'narrow' }))), Array.from({ length: first }, () => h('span')), Array.from({ length: n }, (_, i) => { const d = iso(new Date(m.getFullYear(), m.getMonth(), i + 1)), k = due[d]; return h('span', { class: (d === iso(now) ? 'today' : '') + (k ? ' due' : ''), title: k ? k.join(', ') : null, 'aria-label': k ? `${i + 1}, due: ${k.join(', ')}` : null }, String(i + 1)); })));
      if (!w.asked) { w.asked = true; let items = []; try { items = (await get('/api/tasks')).items; } catch { return; /* the calendar works without tasks */ } w.due = {}; for (const t of items) if (!t.done && t.due) (w.due[t.due] = w.due[t.due] || []).push(t.title); if (Object.keys(w.due).length) await KINDS.calendar.draw(b, o, w); }
    }, reset: w => { w.asked = false; } },
  tasks: { name: 'Tasks', icon: 'tasks', def: { n: 5, due: false }, form: o => [field('How many', select(counts, String(o.n), v => { o.n = +v; })), check('Only tasks with a date', o.due, v => { o.due = v; })], open: () => openApp('tasks'),
    async draw(b, o, w) {
      const R = { high: 0, normal: 1, low: 2 }, today = iso(new Date()), all = (await get('/api/tasks')).items.filter(t => !t.done && (!o.due || t.due)).sort((x, y) => (x.due || '9').localeCompare(y.due || '9') || R[x.priority] - R[y.priority]);
      fill(b, all.length ? all.slice(0, o.n).map(t => h('label', { class: 'dw-row' }, h('input', { type: 'checkbox', 'aria-label': 'Done: ' + t.title, onchange: guard(async () => { await post('/api/tasks/save', { id: t.id, done: true }); toast('Task finished', '', { action: 'Undo', run: guard(async () => { await post('/api/tasks/save', { id: t.id, done: false }); w.refresh(); }) }); w.refresh(); }) }), h('span', { class: 'grow' }, t.title), t.due && h('small', { class: t.due < today ? 'warn' : '' }, t.due === today ? 'Today' : t.due < today ? 'Overdue' : new Date(t.due + 'T12:00').toLocaleDateString([], { month: 'short', day: 'numeric' })))) : none(o.due ? 'Nothing with a date is waiting.' : 'Nothing to do. Add tasks in Planner.'), all.length > o.n && h('small', null, `${all.length - o.n} more in Planner`));
    } },
  files: { name: 'Recent files', icon: 'files', def: { n: 5, path: '~' }, form: o => { const t = h('input', { value: o.path, readOnly: true, 'aria-label': 'Folder' }); return [field('How many', select(counts, String(o.n), v => { o.n = +v; })), h('div', { class: 'field' }, h('span', null, 'Folder to look in'), h('div', { class: 'row nowrap' }, t, btn('Browse', guard(async () => { const p = await (await import('./files.js')).chooseFolder('Folder to look in', o.path); if (p) t.value = o.path = p; }))))]; }, open: () => openApp('files', { path: '~', fresh: true }),
    async draw(b, o) { const r = await get('/api/fs/search', { path: o.path, ext: FILES, limit: 500 }); const l = r.items.filter(f => !f.dir).slice(0, o.n); fill(b, l.length ? l.map(f => row(fileIcon(f), f.name, ago(f.mtime), () => openPath(f), 'files')) : none('No files here yet.'), r.partial && l.length > 0 && h('small', null, 'There are many files here, so some newer ones may be missing. Choosing a smaller folder helps.')); } },
  projects: { name: 'Projects', icon: 'projects', def: { n: 5 }, form: o => [field('How many', select(counts, String(o.n), v => { o.n = +v; }))], open: () => openApp('projects'),
    async draw(b, o) { const l = (await get('/api/projects')).items.filter(p => p.exists).slice(0, o.n); fill(b, l.length ? l.map(p => { const r = row(p.git ? 'git' : 'projects', p.name, ago(p.opened_at), () => openApp('projects', { id: p.id }), 'projects'); return h('div', { class: 'dw-pair' }, r, ibtn('more', 'Open ' + p.name + ' with', e => menu(e.currentTarget, projectMenu(p)), { size: 17 })); }) : none('No projects yet. Create one in Projects.')); } },
  servers: { name: 'Running servers', icon: 'servers', def: {}, open: () => openApp('servers'), every: 10,
    async draw(b, o, w) { const l = (await get('/api/servers')).items.filter(s => s.pid); fill(b, l.length ? l.map(s => h('div', { class: 'dw-pair' }, row('servers', s.name, 'Port ' + s.port, () => openApp('preview', { url: `http://127.0.0.1:${s.port}/`, fresh: true }), 'servers'), ibtn('stop', 'Stop ' + s.name, guard(async () => { await post('/api/servers/stop', { id: s.id }); toast(`${s.name} stopped`); w.refresh(); }), { size: 16 }))) : none('No servers are running.')); } },
  system: { name: 'System', icon: 'monitor', def: {}, open: () => openApp('settings', { tab: 'sys' }), every: 15,
    async draw(b) {
      const s = await get('/api/sys'), mt = (l, v, part) => h('div', { class: 'dw-stat' }, h('span', null, l), h('b', null, v), part != null && h('i', { class: 'meter' }, h('i', { style: { width: Math.round(Math.max(0, Math.min(1, part)) * 100) + '%' } }))), up = s.uptime;
      fill(b, mt('Storage', size(s.disk.free) + ' free', 1 - s.disk.free / s.disk.total), s.mem.total > 0 && s.mem.free != null && mt('Memory', size(s.mem.free) + ' free', 1 - s.mem.free / s.mem.total), s.load != null && mt('Load', s.load.toFixed(2)), mt('Backend running for', up < 3600 ? Math.floor(up / 60) + ' min' : up < 172800 ? Math.floor(up / 3600) + ' h' : Math.floor(up / 86400) + ' days'), mt('Stay awake', { on: 'On', waiting: 'Needs location', off: 'Off', unavailable: 'Not available' }[s.awake]));
    } },
  note: { name: 'Quick note', icon: 'notes', def: { text: '' }, bare: true,
    draw(b, o, w) { if (b.querySelector('textarea')) return; const st = h('small', { role: 'status' }), save = debounce(() => { w.item.o = { ...w.item.o, text: t.value }; w.store(); st.textContent = 'Saved'; }, 700), t = h('textarea', { rows: 5, value: o.text || '', maxLength: 8000, placeholder: 'Write something to remember', 'aria-label': 'Quick note', oninput: () => { st.textContent = ''; save(); } }); w.flush = () => { save.cancel(); if (t.value !== (w.item.o.text || '')) { w.item.o = { ...w.item.o, text: t.value }; w.store(); } }; t.addEventListener('blur', () => w.flush()); fill(b, t, st); } },
  apps: { name: 'Favourite apps', icon: 'star', def: { ids: ['files', 'terminal', 'code', 'docs', 'projects', 'settings'] },
    form: o => [h('div', { class: 'wz-apps' }, Object.entries(apps).filter(([, a]) => !a.hide).map(([id, a]) => check(a.name, o.ids.includes(id), v => { o.ids = v ? [...o.ids, id] : o.ids.filter(x => x !== id); })))],
    draw(b, o) { const l = o.ids.filter(id => apps[id]); fill(b, l.length ? h('div', { class: 'dw-apps' }, l.map(id => h('button', { type: 'button', class: 'ln-app', onclick: () => openApp(id) }, h('span', { class: 'tile', data: { app: id } }, icon(apps[id].icon, 22)), h('span', null, apps[id].name)))) : none('Choose Set up while editing to pick apps.')); } },
};
const START = [['clock'], ['calendar'], ['tasks'], ['apps'], ['files'], ['projects'], ['system'], ['note']];
const fresh = kind => ({ id: Math.random().toString(36).slice(2, 9), kind, o: JSON.parse(JSON.stringify(KINDS[kind].def)) });

export async function dashboard(win) {
  const saved = settings.dashboard; let list = Array.isArray(saved) ? saved.filter(x => x && KINDS[x.kind]).map(x => ({ ...x, o: { ...KINDS[x.kind].def, ...x.o } })) : START.map(([k]) => fresh(k)), editing = false, live = [];
  const grid = h('div', { class: 'dash' }), bar = h('div', { class: 'page-h' }); fill(win.body, h('div', { class: 'page' }, bar, grid));
  let mine = false; const store = () => { mine = true; setSettings({ dashboard: list }); mine = false; };
  const seen = K => !document.hidden && !win.el.hidden && (K.quiet || link.state === 'online');

  function mount(item) {
    const K = KINDS[item.kind], body = h('div', { class: 'dw-body' }), w = { item, store, last: 0 };
    w.refresh = async () => { w.last = Date.now(); try { K.reset && K.reset(w); await K.draw(body, item.o, w); } catch (e) { if (!e.quiet) fill(body, h('p', { class: 'dim' }, e.message)); } };
    w.kind = K; w.flush = () => {};
    const setup = async () => { const o = JSON.parse(JSON.stringify(item.o)); if (await dialog({ title: K.name, body: K.form(o), actions: [{ label: 'Cancel' }, { label: 'Save', value: true, class: 'primary' }] })) { item.o = o; store(); draw(); } };
    const shift = by => { const i = list.indexOf(item), j = i + by; if (j < 0 || j >= list.length) return; list.splice(i, 1); list.splice(j, 0, item); store(); draw(); };
    w.el = h('section', { class: 'dw' + (item.wide ? ' wide' : '') + (K.bare || item.kind === 'clock' ? ' plain' : ''), 'aria-label': K.name, data: { id: item.id, kind: item.kind } },
      h('header', null, editing && h('span', { class: 'grip', 'aria-hidden': 'true' }, icon('grip', 18)), h('h3', null, K.open && !editing ? h('button', { type: 'button', class: 'dw-open', title: 'Open ' + K.name, onclick: K.open }, K.name, icon('fwd', 13)) : K.name),
        editing && h('span', { class: 'dw-ed' }, ibtn('up', `Move ${K.name} earlier`, () => shift(-1), { size: 17, disabled: list[0] === item }), ibtn('more', `Set up ${K.name}`, e => menu(e.currentTarget, [K.form && { label: 'Set up', icon: 'settings', run: guard(setup) }, { label: 'Wide', icon: 'side', on: !!item.wide, run: () => { item.wide = !item.wide; store(); draw(); } }, { label: 'Move later', icon: 'down', disabled: list[list.length - 1] === item, run: () => shift(1) }, { label: 'Remove', icon: 'close', danger: true, run: () => { const i = list.indexOf(item); list.splice(i, 1); store(); draw(); toast(`${K.name} removed`, '', { action: 'Undo', run: () => { list.splice(i, 0, item); store(); draw(); } }); } }]), { size: 17 }))), body);
    if (!K.quiet && !K.bare) fill(body, spinner());
    return w;
  }
  function draw() {
    live.forEach(w => w.flush());
    fill(bar, h('h2', null, 'Dashboard'), h('div', { class: 'row' }, editing && btn('Add', e => menu(e.currentTarget, Object.entries(KINDS).map(([k, K]) => ({ label: K.name, icon: K.icon, run: () => { list.push(fresh(k)); store(); draw(); grid.lastChild.scrollIntoView({ block: 'nearest' }); } }))), { icon: 'plus' }), !editing && ibtn('refresh', 'Refresh', () => live.forEach(w => w.refresh())), btn(editing ? 'Done' : 'Edit', () => { editing = !editing; draw(); }, editing ? { class: 'primary' } : { icon: 'edit' })));
    live = list.map(mount); grid.classList.toggle('editing', editing);
    fill(grid, live.length ? live.map(w => w.el) : empty('dashboard', 'Nothing here yet', 'Choose Edit, then Add, to put panels on the dashboard.'));
    live.forEach(w => w.refresh());
  }
  sortable(grid, els => { list = els.map(e => list.find(x => x.id === e.dataset.id)); store(); draw(); });
  const t = setInterval(() => { const now = Date.now(); for (const w of live) if (w.kind.every && seen(w.kind) && now - w.last >= w.kind.every * 1000 - 50) w.refresh(); }, 1000);
  let left = 0; const back = new IntersectionObserver(e => { if (e[0].isIntersecting) { if (left && Date.now() - left > 20000) live.forEach(w => w.refresh()); left = 0; } else left = Date.now(); }); back.observe(grid);
  win.cleanup.push(() => { clearInterval(t); back.disconnect(); live.forEach(w => w.flush()); }, onSettings(p => { if ('dashboard' in p && !mine && p.dashboard !== list && !Array.isArray(p.dashboard)) { list = START.map(([k]) => fresh(k)); draw(); } }));
  win.title('Dashboard'); draw(); saveSession();
}
