// Settings live in iSH (shared by every paired browser). localStorage holds only window
// layout and unsaved-draft recovery, and is allowed to be missing.
import { get, post } from './api.js';
import { debounce } from './ui.js';
export const local = {
  get(k, d) { try { return JSON.parse(localStorage.getItem('pos.' + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('pos.' + k, JSON.stringify(v)); return true; } catch { return false; } },
  del(k) { try { localStorage.removeItem('pos.' + k); } catch { /* storage unavailable */ } },
};
export const DEFAULTS = {
  accent: 'cyan', wall: 'contour', termSize: 13, termTheme: 'midnight', codeSize: 14, codeTheme: 'midnight', autosave: false, wrap: true, docsAutosave: true, tabSize: 2, keybar: 'auto', hidden: false, view: 'list', pinned: ['files', 'terminal', 'code', 'docs', 'projects'],
  theme: 'dark', wallImage: '', textSize: 100, dockSize: 'medium', dockHide: false, dnd: false, workspaces: 3, dashStart: false,
};
// The look is remembered in the browser too, so a reload does not flash the wrong theme before iSH answers.
export const settings = { ...DEFAULTS, ...local.get('look', {}) };
const subs = new Set();
export const onSettings = fn => { subs.add(fn); return () => subs.delete(fn); };
let pending = {};
const push = debounce(() => { const p = pending; pending = {}; post('/api/settings', p).catch(() => { pending = { ...p, ...pending }; }); }, 400);
const LOOK = ['theme', 'accent', 'textSize'];
const keepLook = p => { if (LOOK.some(k => k in p)) local.set('look', Object.fromEntries(LOOK.map(k => [k, settings[k]]))); };
export function setSettings(p) { Object.assign(settings, p); Object.assign(pending, p); keepLook(p); subs.forEach(f => f(p)); push(); }
// A damaged or hand-edited settings file must never stop the desktop from starting.
const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v), words = v => Array.isArray(v) ? v.filter(x => typeof x === 'string') : null, vals = (v, f) => isObj(v) ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, f(x)]).filter(([, x]) => x != null)) : null, str = x => typeof x === 'string' ? x : null;
const SHAPES = { pinned: words, disabledApps: words, keys: v => vals(v, words), defaults: v => vals(v, str), desk: v => isObj(v) ? { extra: Array.isArray(v.extra) ? v.extra.filter(isObj) : [], hide: words(v.hide) || [], order: words(v.order) || [] } : null };
export function sane(raw) {
  const out = {};
  for (const [k, v] of Object.entries(isObj(raw) ? raw : {})) { const x = SHAPES[k] ? SHAPES[k](v) : k in DEFAULTS && typeof v !== typeof DEFAULTS[k] ? null : v; if (x != null) out[k] = x; }
  return out;
}
export async function loadSettings() { Object.assign(settings, DEFAULTS, sane(await get('/api/settings'))); keepLook(settings); subs.forEach(f => f(settings)); }
// Tell listeners that something behind a setting changed (for example iOS switched to dark mode). Nothing is saved.
export const announce = p => subs.forEach(f => f(p));
