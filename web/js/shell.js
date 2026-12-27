// The desktop itself: menu bar, dock, desktop icons, opening files, and what the shortcuts do.
import { h, fill, icon, btn, menu, onContext, toast, unread, onNotice, doNotDisturb, guard, fail, dialog, debounce, isMac, coarse, field, select, sortable, promptBox, base } from './ui.js';
import { get, link, ping } from './api.js';
import { settings, setSettings, onSettings, local } from './store.js';
import { registry, openers } from './registry.js';
import { apps, wins, wm, openApp, initWM, cycle, dirtyWins, switchTo, fitWorkspaces } from './wm.js';
import { theme, wallpaper } from './look.js';
import { ACTIONS, addActions, bindings, comboText, keyText, listen } from './keys.js';
import { toggleLauncher as launcherToggle, hooks, remember, launcherOpen, SETTINGS_PAGES } from './launcher.js';
import { togglePanel as panelToggle, panelOpen } from './panel.js';
import { indicator, flash, toggleOverview, closeOverview, overviewOpen } from './overview.js';
export { accents, theme, wallpaper } from './look.js';

// -- opening files with the app that suits them
const MARKDOWN = /^(md|markdown)$/, LOOK = /^(png|jpe?g|gif|webp|svg|bmp|ico|mp3|wav|m4a|ogg|mp4|mov|webm|pdf|zip|gz|tgz|tar|db|sqlite|ttf|woff2?|exe|bin)$/;
const extOf = p => (p.match(/\.(\w+)$/) || [])[1]?.toLowerCase() || '';
// Installed apps open a kind of file only after the person chose that (at install, or in Settings).
export const usualApp = ext => MARKDOWN.test(ext) ? 'docs' : LOOK.test(ext) ? 'files' : 'code';
// Every app that can open this kind of file: [id, name]. "files" stands for the quick preview inside Files.
export function openWith(ext) {
  const text = !LOOK.test(ext) || ext === 'svg';
  return [...openers(ext).map(a => [a.id, a.name]), text && apps.code && ['code', 'Code Studio'], /^(md|markdown|txt|rst)$/.test(ext) && apps.docs && ['docs', 'Documents'], ['files', 'Quick preview']].filter(Boolean);
}
export const openPath = (e, app) => {   // `app` overrides the default for this one time
  if (e.dir) return openApp('files', { path: e.path, fresh: true });
  const ext = extOf(e.path), chosen = app || (settings.defaults || {})[ext], id = chosen && (chosen === 'files' || apps[chosen]) ? chosen : usualApp(ext);
  if (id === 'files' || !apps[id]) return import('./apps/files.js').then(m => m.quickLook(e)).catch(fail);
  return openApp(id, { path: e.path, line: e.line, fresh: apps[id].installed ? apps[id].multi : undefined });
};

let dock, pull, mbTitle, mbLink, mbWs, mbBadge, deskIcons, banner, clockB;

export function buildShell(root) {
  const desk = h('main', { id: 'desk', 'aria-label': 'Desktop' });
  mbTitle = h('span', { class: 'mb-app' });
  mbLink = h('span', { class: 'mb-link', role: 'img' });
  mbBadge = h('span', { class: 'mb-badge', hidden: true });
  mbWs = h('button', { type: 'button', class: 'mb-ws', onclick: () => toggleOverview() });
  clockB = h('button', { type: 'button', class: 'mb-clock', 'aria-label': 'Control panel', onclick: () => togglePanel() }, mbLink, h('span', { class: 'mb-time' }), mbBadge);
  const bar = h('header', { id: 'menubar' }, h('button', { type: 'button', class: 'mb-logo', 'aria-label': 'Open launcher', onclick: () => toggleLauncher() }, icon('logo', 18), h('b', null, 'POCKET OS')), mbTitle, mbWs, clockB);
  dock = h('nav', { id: 'dock', 'aria-label': 'Dock' });
  pull = h('button', { type: 'button', id: 'dockpull', 'aria-label': 'Show the dock', onclick: () => { if (Date.now() - dockAt > 400) showDock(!document.body.classList.contains('dock-show')); } }, h('i'));
  banner = h('div', { id: 'offline', role: 'alert', hidden: true }, icon('warn', 18), h('div', null, h('b', null, 'iSH is not answering'), h('span', null, 'Open iSH, wait a second, then come back. Your windows and unsaved text stay here.')), btn('Try again', () => ping(), { class: 'quiet' }));
  deskIcons = h('div', { id: 'icons' });
  desk.append(deskIcons);
  fill(root, h('div', { id: 'os' }, bar, desk, pull, dock), banner);
  wm.keyOf = keyText; wm.onOpen = remember; wm.onSwitch = flash;
  initWM(desk);
  onContext(desk, at => arranging ? endArrange() : menu(at, [
    { label: 'New terminal', icon: 'terminal', run: () => openApp('terminal', { cwd: '~' }) }, { label: 'New document', icon: 'docs', run: () => openApp('docs', { create: true }) },
    { label: 'Browse files', icon: 'files', run: () => openApp('files', { fresh: true }) }, '-', { label: 'Add to desktop', icon: 'plus', run: () => addMenu(at) }, { label: 'Arrange icons', icon: 'grip', run: arrange },
    { label: 'Change wallpaper', icon: 'image', run: () => openApp('settings', { tab: 'look' }) }, { label: 'Refresh desktop', icon: 'refresh', run: drawIcons }]), e => !e.target.closest('.win'));
  desk.addEventListener('pointerdown', e => { if (e.target === desk || e.target === deskIcons) { document.activeElement && document.activeElement.blur(); deskIcons.querySelectorAll('.sel').forEach(x => x.classList.remove('sel')); endArrange(); } showDock(false); }, true);
  const tick = () => { const d = new Date(), t = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }), day = d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }); bar.querySelector('.mb-time').replaceChildren(h('span', { class: 'd' }, day), ' ' + t); document.documentElement.style.setProperty('--clock', JSON.stringify(t)); setTimeout(tick, 60000 - d % 60000 + 50); };
  tick(); swipe(bar); hoverDock();
  registry.on.add(() => { refresh(); putIcons(); });
  wm.onChange.add(refresh); onNotice.add(badge); badge();
  onSettings(p => {
    if ('pinned' in p) refresh();
    if ('theme' in p || 'accent' in p || 'textSize' in p) theme(); else if ('wall' in p || 'wallImage' in p) wallpaper();
    if ('desk' in p) putIcons();
    if ('workspaces' in p) fitWorkspaces();
    layout();
  });
  link.on(showLink); showLink(link.state);
  hooks.projects = () => projects; hooks.openPath = openPath; hooks.before = () => { togglePanel(false); closeOverview(); }; hooks.addToDesktop = addDesktopShortcut; hooks.actions = launcherActions();
  layout(); theme(); refresh(); drawIcons(); keys(); viewport();
  addEventListener('resize', debounce(wallpaper, 250));
  addEventListener('beforeunload', e => { if (dirtyWins().length) { e.preventDefault(); e.returnValue = ''; } });
}
function layout() {
  const c = document.body.classList; document.body.dataset.dock = ['small', 'large'].includes(settings.dockSize) ? settings.dockSize : 'medium';
  c.toggle('dock-auto', !!settings.dockHide); doNotDisturb.on = !!settings.dnd; clockB.classList.toggle('quiet', !!settings.dnd);
  if (mbWs) indicator(mbWs);
}
function badge() {
  const n = unread(); mbBadge.hidden = !n; mbBadge.textContent = n > 9 ? '9+' : n;
  clockB.setAttribute('aria-label', 'Control panel' + (n ? `, ${n} new notification${n === 1 ? '' : 's'}` : ''));
}
function showLink(s) {
  mbLink.className = 'mb-link ' + s; mbLink.setAttribute('aria-label', s === 'online' ? 'iSH connected' : 'iSH not answering');
  document.body.dataset.link = s; banner.hidden = s !== 'offline';
}
export const toggleLauncher = show => launcherToggle(show);
export const togglePanel = show => panelToggle(show, { before: () => { toggleLauncher(false); closeOverview(); }, settings: () => openApp('settings'), shortcuts: shortcutsBox });

// -- dock
const dockOrder = a => wins.filter(w => w.app === a).sort((x, y) => (y.ws === wm.ws) - (x.ws === wm.ws) || y.z - x.z);
function refresh() {
  mbTitle.textContent = wm.focused ? wm.focused.label : '';
  const shown = wins.some(w => !w.el.hidden);
  document.body.classList.toggle('maxed', !!wm.focused && wm.focused.state === 'max');
  document.body.classList.toggle('desk-clear', !shown);
  if (mbWs) indicator(mbWs);
  const pinned = settings.pinned.filter(a => apps[a]), running = [...new Set(wins.map(w => w.app))].filter(a => !pinned.includes(a) && apps[a]);
  const item = a => {
    const mine = wins.filter(w => w.app === a);
    const b = h('button', { type: 'button', class: 'dk' + (mine.length ? ' run' : '') + (wm.focused && wm.focused.app === a ? ' on' : ''), title: apps[a].name, 'aria-label': apps[a].name + (mine.length ? ', open' : ''), onclick: () => { dockTap(a); showDock(false); } }, h('span', { class: 'tile', data: { app: a } }, icon(apps[a].icon, 22)));
    onContext(b, at => menu(at, [...mine.map(w => ({ label: w.label + (w.ws === wm.ws ? '' : `, workspace ${w.ws + 1}`), icon: apps[a].icon, on: w === wm.focused, run: () => w.focus(true) })), mine.length && '-',
      !apps[a].single && { label: 'New window', icon: 'plus', run: () => openApp(a, { fresh: true }) },
      { label: pinned.includes(a) ? 'Remove from dock' : 'Keep in dock', icon: 'side', run: () => setSettings({ pinned: pinned.includes(a) ? pinned.filter(x => x !== a) : [...pinned, a] }) },
      { label: 'Dock settings', icon: 'dock', run: () => openApp('settings', { tab: 'desk' }) },
      mine.length && { label: mine.length > 1 ? 'Close all' : 'Close', icon: 'close', run: async () => { for (const w of mine) if (!await w.close()) break; } }]));
    return b;
  };
  fill(dock, h('button', { type: 'button', class: 'dk', title: 'Launcher', 'aria-label': 'Launcher', onclick: () => { toggleLauncher(); showDock(false); } }, h('span', { class: 'tile launch' }, icon('grid', 20))), h('i', { class: 'sep' }), pinned.map(item), running.length > 0 && h('i', { class: 'sep' }), running.map(item));
  const on = dock.querySelector('.on');   // keep the current app in sight when the dock is longer than the screen
  if (on && on !== shownInDock) { shownInDock = on; if (dock.scrollWidth > dock.clientWidth) dock.scrollLeft = on.offsetLeft - dock.offsetLeft - (dock.clientWidth - on.offsetWidth) / 2; if (dock.scrollHeight > dock.clientHeight) dock.scrollTop = on.offsetTop - dock.offsetTop - (dock.clientHeight - on.offsetHeight) / 2; }
}
let shownInDock = null;
function dockTap(a) {
  const mine = dockOrder(a);
  if (!mine.length) return openApp(a);
  if (wm.focused && wm.focused.app === a) { const here = mine.filter(w => w.ws === wm.ws); return here.length > 1 ? here[here.length - 1].focus(true) : mine[0].minimise(); }
  mine[0].focus(true);
}
// Auto-hide: the dock waits behind a thin handle while a window is open.
let dockAt = 0;   // pointing with a mouse opens it first; the click that follows must not close it again
const showDock = on => { if (on) dockAt = Date.now(); document.body.classList.toggle('dock-show', on); pull.setAttribute('aria-expanded', on); };
function hoverDock() {
  let t; const mouse = f => e => { if (e.pointerType === 'mouse') f(); };
  pull.addEventListener('pointerenter', mouse(() => { clearTimeout(t); showDock(true); }));
  for (const el of [dock, pull]) { el.addEventListener('pointerleave', mouse(() => { clearTimeout(t); t = setTimeout(() => { if (!document.querySelector('.menu')) showDock(false); }, 450); })); el.addEventListener('pointerenter', () => clearTimeout(t)); }
  dock.addEventListener('focusin', () => showDock(true)); dock.addEventListener('focusout', e => { if (!dock.contains(e.relatedTarget)) showDock(false); });
}
// Swipe left or right along the menu bar to change workspace.
function swipe(bar) {
  let s = null, eat = false;
  bar.addEventListener('pointerdown', e => { s = { x: e.clientX, y: e.clientY }; eat = false; });
  const move = e => { if (!s || eat) return; const dx = e.clientX - s.x; if (Math.abs(dx) > 48 && Math.abs(dx) > 2 * Math.abs(e.clientY - s.y)) { eat = true; s = null; switchTo(wm.ws + (dx < 0 ? 1 : -1)); } };
  bar.addEventListener('pointermove', move); bar.addEventListener('pointerup', () => { s = null; }); bar.addEventListener('pointercancel', () => { s = null; });
  bar.addEventListener('click', e => { if (eat) { eat = false; e.stopPropagation(); e.preventDefault(); } }, true);
}

// -- desktop icons: real places, real project folders and the person's own shortcuts
// settings.desk = { extra: [{ id, kind, target, label, icon }], hide: [ids], order: [ids] }; everything else is worked out here.
let projects = [], arranging = false;
const deskOf = () => { const d = settings.desk || {}; return { extra: Array.isArray(d.extra) ? d.extra : [], hide: Array.isArray(d.hide) ? d.hide : [], order: Array.isArray(d.order) ? d.order : [] }; };
const setDesk = p => setSettings({ desk: { ...deskOf(), ...p } });
const openShortcut = i => i.kind === 'app' ? (apps[i.target] ? openApp(i.target) : toast('That app is turned off or not installed. App Manager can bring it back.', 'warn')) : i.kind === 'folder' ? openApp('files', { path: i.target, fresh: true }) : openPath({ path: i.target });
function deskItems() {
  const { extra, hide, order } = deskOf();
  const all = [{ id: 'home', label: 'Home', icon: 'home', tint: 'files', run: () => openApp('files', { path: '~', fresh: true }) }, { id: 'documents', label: 'Documents', icon: 'docs', tint: 'docs', run: () => openApp('docs') },
    ...projects.filter(p => p.exists && !hide.includes('project:' + p.path)).slice(0, 5).map(p => ({ id: 'project:' + p.path, label: p.name, title: p.path, icon: 'projects', tint: 'projects', run: () => openApp('projects', { id: p.id }), menu: projectMenu(p) })),
    ...extra.map(i => ({ ...i, title: i.kind === 'app' ? i.label : i.target, icon: i.kind === 'app' && apps[i.target] ? apps[i.target].icon : i.icon, tint: i.kind === 'app' ? i.target : i.kind === 'folder' ? 'files' : 'docs', run: () => openShortcut(i) })),
    { id: 'trash', label: 'Trash', icon: 'trash', tint: 'settings', run: () => openApp('files', { path: 'trash:', fresh: true }) }].filter(i => !hide.includes(i.id));
  const rank = i => { const n = order.indexOf(i.id); return n >= 0 ? n : i.id === 'trash' ? 1e4 : 1e3; };
  return all.map((i, n) => [i, n]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(x => x[0]);
}
const iconOff = i => { const d = deskOf(); d.extra.some(x => x.id === i.id) ? setDesk({ extra: d.extra.filter(x => x.id !== i.id), order: d.order.filter(x => x !== i.id) }) : setDesk({ hide: [...d.hide, i.id] }); toast(`${i.label} removed from the desktop`, '', { action: 'Undo', run: () => setDesk(d) }); };
const iconMove = (i, by) => { const ids = deskItems().map(x => x.id), n = ids.indexOf(i.id), to = Math.max(0, Math.min(ids.length - 1, n + by)); ids.splice(n, 1); ids.splice(to, 0, i.id); setDesk({ order: ids }); };
function putIcons() {
  const list = deskItems(), old = deskIcons.scrollLeft;
  fill(deskIcons, list.map((i, n) => {
    const b = h('button', { type: 'button', class: 'di', title: i.title || i.label, data: { id: i.id }, onclick: e => { if (arranging) return; if (!coarse() && e.detail === 1) { deskIcons.querySelectorAll('.sel').forEach(x => x.classList.remove('sel')); b.classList.add('sel'); } else i.run(); }, ondblclick: e => e.preventDefault(), onkeydown: e => { if (e.key === 'Enter' && !arranging) { e.preventDefault(); i.run(); } } }, h('span', { class: 'tile', data: { app: i.tint } }, icon(i.icon, 26)), h('span', null, i.label));
    onContext(b, at => { if (arranging) return; menu(at, [...(i.menu || [{ head: i.label }, { label: 'Open', icon: i.icon[0] === '/' ? 'max' : i.icon, run: i.run }]), '-',
      i.kind && { label: 'Rename shortcut', icon: 'edit', run: () => promptBox('Rename shortcut', { value: i.label, ok: 'Rename', hint: 'Only the name on the desktop changes.', run: v => { setDesk({ extra: deskOf().extra.map(x => x.id === i.id ? { ...x, label: v.slice(0, 60) } : x) }); } }) },
      n > 0 && { label: 'Move earlier', icon: 'up', run: () => iconMove(i, -1) }, n < list.length - 1 && { label: 'Move later', icon: 'down', run: () => iconMove(i, 1) }, { label: 'Arrange icons', icon: 'grip', run: arrange }, { label: 'Remove from desktop', icon: 'close', run: () => iconOff(i) }]); });
    return b;
  }));
  deskIcons.scrollLeft = old;
}
export const drawIcons = guard(async () => {
  putIcons();
  if (link.state !== 'online') return;
  projects = (await get('/api/projects')).items; putIcons();
});
function arrange() {
  if (arranging) return; arranging = true; wins.filter(w => !w.el.hidden).forEach(w => w.minimise());
  deskIcons.classList.add('arranging');
  deskIcons.parentNode.append(h('div', { id: 'arrange' }, h('span', null, 'Drag the icons into place.'), btn('Done', endArrange, { class: 'primary' })));
}
function endArrange() { if (!arranging) return; arranging = false; deskIcons.classList.remove('arranging'); document.getElementById('arrange')?.remove(); }
// Other apps can put a shortcut on the desktop. kind: 'app' (target is the app id), 'file' or 'folder' (target is a full path).
export function addDesktopShortcut({ label, icon: ic, kind, target }) {
  if (!['app', 'file', 'folder'].includes(kind) || !target || typeof target !== 'string') throw Error('A desktop shortcut needs a kind (app, file or folder) and a target.');
  const id = kind + ':' + target, d = deskOf(); label = String(label || (kind === 'app' ? (apps[target] || {}).name || target : base(target))).slice(0, 60);
  if (d.extra.some(x => x.id === id)) { toast(`${label} is already on the desktop`); return false; }
  if (d.extra.length >= 60) { toast('The desktop is full. Remove a shortcut first.', 'warn'); return false; }
  setDesk({ extra: [...d.extra, { id, kind, target, label, icon: ic || (kind === 'folder' ? 'folder' : kind === 'app' ? (apps[target] || {}).icon || 'packages' : 'file') }] });
  toast(`${label} added to the desktop`, 'good'); return true;
}
const pickPath = files => guard(async () => { const p = await (await import('./apps/files.js')).chooseFolder(files ? 'Choose a file' : 'Choose a folder', '~', { files }); if (p) addDesktopShortcut({ kind: files ? 'file' : 'folder', target: p }); });
async function pickApp() { const s = select(Object.entries(apps).filter(([, a]) => !a.hide).map(([id, a]) => [id, a.name]), 'files'); if (await dialog({ title: 'Add an app to the desktop', body: field('App', s), actions: [{ label: 'Cancel' }, { label: 'Add', value: true, class: 'primary' }] })) addDesktopShortcut({ kind: 'app', target: s.value }); }
const addMenu = at => menu(at, [{ head: 'Add to desktop' }, { label: 'An app', icon: 'grid', run: pickApp }, { label: 'A file', icon: 'file', run: pickPath(true) }, { label: 'A folder', icon: 'folder', run: pickPath(false) }, deskOf().hide.length > 0 && '-', deskOf().hide.length > 0 && { label: 'Bring back removed icons', icon: 'undo', run: () => setDesk({ hide: [] }) }]);
export const resetDesktop = () => setSettings({ desk: null });
export const projectMenu = p => [{ head: p.name }, { label: 'Open in Code Studio', icon: 'code', run: () => openApp('code', { root: p.path }) }, { label: 'Terminal here', icon: 'terminal', run: () => openApp('terminal', { cwd: p.path }) },
  { label: 'Browse files', icon: 'files', run: () => openApp('files', { path: p.path, fresh: true }) }, p.kinds && p.kinds.includes('web') && { label: 'Preview', icon: 'play', run: () => import('./apps/servers.js').then(m => m.previewFolder(p.path, p.name)).catch(fail) }, p.git && { label: 'Git', icon: 'git', run: () => openApp('git', { path: p.path, fresh: true }) }];

// -- shortcuts and launcher actions
const closeAll = async () => { for (const w of [...wins]) if (!await w.close()) break; };
const launcherActions = () => [['New terminal', 'terminal', () => openApp('terminal', { cwd: '~' })], ['New document', 'docs', () => openApp('docs', { create: true })], ['New project', 'projects', () => openApp('projects', { create: true })], ['New file in Code Studio', 'code', () => openApp('code', { create: true })],
  ['Check this device', 'settings', () => openApp('settings', { tab: 'check' })], ['Capability report', 'settings', () => openApp('settings', { tab: 'caps' })], ['Keyboard shortcuts', 'key', shortcutsBox], ['Show all windows', 'spaces', () => toggleOverview(true), 'overview expose workspace'], ['Show the desktop', 'home', showDesktop], ['Switch to the light theme', 'sun', () => setSettings({ theme: 'light' }), 'day'], ['Switch to the dark theme', 'moon', () => setSettings({ theme: 'dark' }), 'night'],
  ['Do not disturb', 'dnd', () => { setSettings({ dnd: !settings.dnd }); document.querySelector('.mb-clock').focus({ preventScroll: true }); }], ['Arrange desktop icons', 'grip', arrange], ['Close all windows', 'close', closeAll]];
let put = null;
function showDesktop() {
  const vis = wins.filter(x => !x.el.hidden).sort((a, b) => a.z - b.z);
  if (vis.length) { put = vis; vis.forEach(x => { x.min = true; x.sync(); }); vis[vis.length - 1].blur(); }
  else if (put) { put.filter(x => !x.closed && x.ws === wm.ws).forEach(x => x.focus()); put = null; }
}
function keys() {
  const L = () => { const i = toggleLauncher(); i && i.focus(); }, W = f => () => f(wm.focused);
  if (!ACTIONS.length) addActions([
    { id: 'launcher', label: 'Open the launcher', keys: ['mod+KeyK', 'ctrl+alt+Space'], run: L },
    { id: 'terminal', label: 'New terminal', keys: ['ctrl+alt+KeyT'], run: () => openApp('terminal', { cwd: '~' }).focus(true) },
    { id: 'dock', label: 'Open an app from the dock', keys: ['ctrl+alt+Digit*'], run: e => { const a = settings.pinned.filter(x => apps[x])[e.code.slice(-1) - 1]; a && dockTap(a); } },
    { id: 'panel', label: 'Open the control panel', keys: ['ctrl+alt+KeyP'], run: () => togglePanel() },
    { id: 'next', label: 'Next window', keys: ['ctrl+alt+Tab'], run: () => cycle(1) },
    { id: 'prev', label: 'Previous window', keys: ['ctrl+alt+shift+Tab'], run: () => cycle(-1) },
    { id: 'overview', label: 'Show all windows', keys: ['ctrl+alt+KeyE'], run: () => { toggleLauncher(false); togglePanel(false); toggleOverview(); } },
    { id: 'wsprev', label: 'Previous workspace', keys: ['ctrl+alt+ArrowUp'], run: () => switchTo(wm.ws - 1) },
    { id: 'wsnext', label: 'Next workspace', keys: ['ctrl+alt+ArrowDown'], run: () => switchTo(wm.ws + 1) },
    { id: 'desktop', label: 'Show the desktop', keys: ['ctrl+alt+KeyD'], run: showDesktop },
    { id: 'max', label: 'Maximise or restore', keys: ['ctrl+alt+KeyF'], win: true, run: W(w => w.toggleMax()) },
    { id: 'left', label: 'Left (or top) half', keys: ['ctrl+alt+ArrowLeft'], win: true, run: W(w => w.set('left')) },
    { id: 'right', label: 'Right (or bottom) half', keys: ['ctrl+alt+ArrowRight'], win: true, run: W(w => w.set('right')) },
    ...[['tl', 'Top left quarter', 'KeyU'], ['tr', 'Top right quarter', 'KeyI'], ['bl', 'Bottom left quarter', 'KeyJ'], ['br', 'Bottom right quarter', 'KeyK']].map(([id, label, k]) => ({ id, label, keys: ['ctrl+alt+' + k], win: true, run: W(w => w.set(id)) })),
    { id: 'min', label: 'Minimise', keys: ['ctrl+alt+KeyM'], win: true, run: W(w => w.minimise()) },
    { id: 'close', label: 'Close window', keys: ['ctrl+alt+KeyW'], win: true, run: W(w => w.close()) },
    { id: 'tabprev', label: 'Previous tab', keys: ['ctrl+alt+BracketLeft'], win: true, when: () => wm.focused.tab, run: W(w => w.tab(-1)) },
    { id: 'tabnext', label: 'Next tab', keys: ['ctrl+alt+BracketRight'], win: true, when: () => wm.focused.tab, run: W(w => w.tab(1)) },
    { id: 'save', label: 'Save', keys: [isMac ? 'meta+KeyS' : 'mod+KeyS'], block: true, when: () => wm.focused && wm.focused.savekey, run: e => wm.focused.savekey(e.shiftKey) },
  ]);
  listen();
  addEventListener('keydown', e => {
    if (e.key !== 'Escape' || document.querySelector('dialog[open],.menu')) return;
    if (panelOpen()) togglePanel(false); else if (arranging) endArrange(); else if (overviewOpen() || launcherOpen()) { closeOverview(); toggleLauncher(false); wm.focused && wm.focused.focus(true); } else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }, true);
  sortable(deskIcons, els => { setDesk({ order: els.map(x => x.dataset.id) }); }, '.arranging .di');
}
export const shortcutsBox = () => dialog({ title: 'Keyboard shortcuts', body: [h('table', { class: 'keys' }, ACTIONS.map(a => h('tr', null, h('td', null, bindings(a).length ? bindings(a).map((k, i) => [i > 0 && ' or ', h('kbd', null, comboText(k))]) : h('span', { class: 'dim' }, 'None')), h('td', null, a.label))), h('tr', null, h('td', null, h('kbd', null, (isMac ? '⌘' : '⌃') + 'F')), h('td', null, 'Find in Code Studio'))), h('p', { class: 'dim' }, 'On a non-Apple keyboard, use Ctrl for ⌃, Alt for ⌥ and the Windows key for ⌘. Safari keeps ⌘T, ⌘W, ⌘N and ⌘L for itself.')], actions: [{ label: 'Change shortcuts', run: () => { openApp('settings', { tab: 'keys' }); } }, { label: 'Done', class: 'primary' }] });

// The visible area shrinks when the iOS keyboard opens; follow it so nothing hides behind the keys.
function viewport() {
  const vv = visualViewport; if (!vv) return;
  const full = { p: 0, l: 0 };
  const f = () => {
    const k = innerWidth > innerHeight ? 'l' : 'p';
    full[k] = Math.max(full[k], innerHeight);
    if (vv.scale > 1.01) return;
    document.documentElement.style.setProperty('--vh', Math.round(vv.height) + 'px');
    document.body.classList.toggle('kb', innerHeight - vv.height > 120 || full[k] - vv.height > 220);
    if (scrollY || vv.offsetTop) scrollTo(0, 0);
  };
  vv.addEventListener('resize', f); vv.addEventListener('scroll', f); addEventListener('orientationchange', () => setTimeout(f, 300)); f();
}
