// Launcher: apps by category, recent apps, and one search across apps, files, documents, projects, settings and actions.
import { h, fill, icon, base, dir, debounce, menu, onContext, coarse } from './ui.js';
import { get } from './api.js';
import { settings, setSettings, local } from './store.js';
import { CATEGORIES } from './registry.js';
import { apps, wins, wm, openApp } from './wm.js';

export const SETTINGS_PAGES = { look: ['Appearance', 'image', 'theme dark light accent colour color wallpaper background text size'], desk: ['Desktop and dock', 'dock', 'icons order auto-hide workspaces launcher'], keys: ['Keyboard', 'key', 'shortcuts keys hotkeys'], notif: ['Notifications', 'bell', 'do not disturb alerts messages'], edit: ['Editing', 'code', 'font size indent wrap autosave terminal theme'], defaults: ['Default apps', 'file', 'open with file types'], sys: ['System', 'phone', 'storage awake battery stop log'], check: ['Device check', 'check', 'test'], caps: ['Capabilities', 'list', 'what works'], sec: ['Security', 'seclab', 'pin paired browsers'], about: ['About', 'logo', 'version home screen setup'] };
export const hooks = { actions: [], projects: () => [], openPath: () => {}, before: () => {}, addToDesktop: () => {} };   // filled in by shell.js

export const remember = id => { const r = local.get('recentApps', []); local.set('recentApps', [id, ...r.filter(x => x !== id)].slice(0, 12)); };

// How well `text` matches: 0 is no match. A whole name beats its start, which beats the start of a word, which beats the middle.
export function score(text, q, words = '') {
  const t = text.toLowerCase(), stem = t.replace(/\.\w{1,8}$/, '');
  if (t === q || stem === q) return 100;
  if (t.startsWith(q)) return 85 - Math.min(10, (t.length - q.length) / 4);
  const parts = t.split(/[\s\-_./]+/);
  if (parts.some(p => p.startsWith(q))) return 70 - Math.min(10, t.length / 8);
  if (q.includes(' ') && q.split(/\s+/).every(p => parts.some(x => x.startsWith(p)))) return 62;
  if (t.includes(q)) return 50 - Math.min(10, t.length / 8);
  const w = words.toLowerCase();
  if (w && (' ' + w).includes(' ' + q)) return 42;
  const initials = parts.map(p => p[0]).join(''); if (q.length > 1 && initials.startsWith(q)) return 38;
  return 0;
}

let box = null;
export const launcherOpen = () => !!box;
export function toggleLauncher(show = !box) {
  if (!show) { if (box) { box.remove(); box = null; } return; }
  if (box) return;
  hooks.before();
  const inp = h('input', { type: 'search', placeholder: 'Search apps, files and settings', 'aria-label': 'Search', autocomplete: 'off', autocapitalize: 'off', autocorrect: 'off', spellcheck: false, enterKeyHint: 'go' });
  const out = h('div', { class: 'ln-out' });
  const me = box = h('div', { id: 'launcher', role: 'dialog', 'aria-label': 'Launcher', onpointerdown: e => { if (e.target === me || e.target === out || /ln-(grid|group)/.test(e.target.className)) { e.preventDefault(); toggleLauncher(false); } } }, h('div', { class: 'ln-box' }, h('div', { class: 'ln-search' }, icon('search', 18), inp), out));
  const go = f => () => { toggleLauncher(false); f(); };
  const openOrShow = id => { const a = apps[id], w = wins.filter(x => x.app === id).sort((x, y) => (y.ws === wm.ws) - (x.ws === wm.ws) || y.z - x.z)[0]; w && !a.multi ? w.focus(true) : openApp(id); };
  const appMenu = id => at => { const pin = settings.pinned.includes(id); menu(at, [{ head: apps[id].name }, { label: 'Open', icon: apps[id].icon, run: go(() => openOrShow(id)) }, !apps[id].single && { label: 'New window', icon: 'plus', run: go(() => openApp(id, { fresh: true })) }, { label: pin ? 'Remove from dock' : 'Keep in dock', icon: 'dock', run: () => setSettings({ pinned: pin ? settings.pinned.filter(x => x !== id) : [...settings.pinned, id] }) }, { label: 'Add to desktop', icon: 'home', run: () => hooks.addToDesktop({ kind: 'app', target: id }) }]); };
  const tile = id => { const a = apps[id], b = h('button', { type: 'button', class: 'ln-app', title: a.name, onclick: go(() => openOrShow(id)) }, h('span', { class: 'tile big', data: { app: id } }, icon(a.icon, 28)), h('span', null, a.name)); onContext(b, appMenu(id)); return b; };

  let ctl, found = { q: '', items: [] }, settled = 0;
  const local1 = q => {
    const all = [];
    for (const [id, a] of Object.entries(apps)) if (!a.hide) all.push({ s: score(a.name, q, a.words || '') * 1.06, label: a.name, icon: a.icon, app: id, sub: 'App', run: () => openOrShow(id) });
    for (const a of hooks.actions) all.push({ s: score(a[0], q, a[3] || ''), label: a[0], icon: a[1], sub: 'Action', run: a[2] });
    for (const [k, [l, ic, words]] of Object.entries(SETTINGS_PAGES)) all.push({ s: score(l, q, words) * .98, label: l, icon: ic, sub: 'Settings', run: () => openApp('settings', { tab: k }) });
    for (const p of hooks.projects()) all.push({ s: score(p.name, q, p.description || '') * 1.02, label: p.name, icon: 'projects', sub: 'Project', run: () => openApp('projects', { id: p.id }) });
    return all.filter(x => x.s > 0);
  };
  const draw = q => {
    const list = [...local1(q), ...(found.q && q.startsWith(found.q) ? found.items.map(f => ({ s: score(f.name, q) * .8, label: f.name.replace(/\.(md|markdown)$/i, ''), icon: f.dir ? 'folder' : /\.(md|markdown|txt)$/i.test(f.name) ? 'docs' : 'file', sub: (f.dir ? 'Folder in ' : /\/Documents\//.test(f.path) ? 'Document in ' : 'File in ') + (base(dir(f.path)) || '/'), run: () => hooks.openPath(f) })).filter(x => x.s > 0) : [])].sort((a, b) => b.s - a.s).slice(0, 40);
    settled = performance.now();
    // A finger that is already on its way down must not hit a row that has just moved there.
    const row = x => h('button', { type: 'button', class: 'ln-row', onclick: e => { if (e.detail && coarse() && performance.now() - settled < 200) return; go(x.run)(); } }, h('span', { class: 'ln-ic', data: x.app && { app: x.app } }, icon(x.icon, 19)), h('span', null, x.label), h('small', null, x.sub));
    fill(out, h('div', { class: 'ln-list' }, list.map(row)), !list.length && found.q === q && h('p', { class: 'dim pad' }, `Nothing matches “${inp.value.trim()}”.`));
  };
  const render = async () => {
    const q = inp.value.trim().toLowerCase(); ctl && ctl.abort();
    if (!q) {
      found = { q: '', items: [] };
      const ids = Object.keys(apps).filter(id => !apps[id].hide), recent = local.get('recentApps', []).filter(id => apps[id]).slice(0, coarse() ? 4 : 6);
      const group = (t, list) => list.length > 0 && h('section', { class: 'ln-group' }, h('h3', null, t), h('div', { class: 'ln-grid' }, list.map(tile)));
      return fill(out, group('Recent', recent), CATEGORIES.map(c => group(c, ids.filter(id => (apps[id].category || 'Installed') === c))), group('Other', ids.filter(id => !CATEGORIES.includes(apps[id].category || 'Installed'))));
    }
    draw(q); if (q.length < 2) return;
    ctl = new AbortController(); const mine = ctl;
    try {
      const r = await get('/api/fs/search', { path: '~', q, limit: 60 }, { signal: mine.signal });
      if (mine !== ctl || box !== me) return;
      found = { q, items: r.items.filter(f => !/\/\./.test(f.path)) };
      const at = out.contains(document.activeElement) ? [...out.querySelectorAll('button')].indexOf(document.activeElement) : -1;
      draw(q); if (at >= 0) out.querySelectorAll('button')[at]?.focus();
    } catch { /* superseded or offline */ }
  };
  const lazy = debounce(render, 160);
  inp.addEventListener('input', () => { const q = inp.value.trim().toLowerCase(); if (q) draw(q); lazy(); });
  me.addEventListener('keydown', e => {
    const b = [...out.querySelectorAll('button')], cur = document.activeElement, i = b.indexOf(cur); let n = null;
    if (e.key === 'Escape') { toggleLauncher(false); wm.focused && wm.focused.focus(true); }
    else if (e.key === 'Enter' && cur === inp) { lazy.cancel(); const q = inp.value.trim().toLowerCase(); if (q) draw(q); const f = out.querySelector('button'); f && f.click(); }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const down = e.key === 'ArrowDown';
      if (i < 0) n = down ? b[0] : null; else {   // the nearest button in the next row, also across groups
        const r = cur.getBoundingClientRect(), rows = b.map(x => [x, x.getBoundingClientRect()]).filter(([, q]) => down ? q.top > r.top + 4 : q.top < r.top - 4), edge = rows.length && (down ? Math.min : Math.max)(...rows.map(([, q]) => q.top));
        n = rows.length ? rows.filter(([, q]) => Math.abs(q.top - edge) < 4).sort((x, y) => Math.abs(x[1].left - r.left) - Math.abs(y[1].left - r.left))[0][0] : down ? null : inp;
      }
      n && n.focus();
    } else if (i >= 0 && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) (b[i + (e.key === 'ArrowRight' ? 1 : -1)] || inp).focus();
    else if (i >= 0 && e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey && e.key !== ' ') return inp.focus();
    else return;
    e.preventDefault(); e.stopPropagation();
  });
  document.body.append(me); render(); if (!coarse()) inp.focus();
  return inp;
}
