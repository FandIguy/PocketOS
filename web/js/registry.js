// Every app the desktop knows: built in here, or installed (see apphost.js).
import { apps } from './wm.js';
import { get, link } from './api.js';
import { settings } from './store.js';

// Each app's code loads the first time it opens. The module exports a function named like the file.
const lazy = file => (w, p) => import(`./apps/${file}.js`).then(m => (m[file] || m[file + 'App'] || m.default)(w, p));
const B = (id, name, category, more = {}) => ({ [id]: { id, name, category, icon: id, builtin: true, single: true, launch: lazy(more.file || id), ...more } });
export const CATEGORIES = ['Everyday', 'Development', 'Security', 'Creative', 'System', 'Installed'];
export const BUILTIN = {
  ...B('files', 'Files', 'Everyday', { single: false, multi: true, w: 860, core: true, words: 'explorer folders' }),
  ...B('docs', 'Documents', 'Everyday', { w: 940, h: 620, words: 'markdown writing prompts' }),
  ...B('notes', 'Notes', 'Everyday', { w: 940, h: 620, words: 'knowledge tags links library' }),
  ...B('tasks', 'Planner', 'Everyday', { file: 'planner', w: 900, h: 620, words: 'tasks todo calendar schedule' }),
  ...B('dashboard', 'Dashboard', 'Everyday', { w: 900, h: 600, words: 'widgets home today' }),
  ...B('terminal', 'Terminal', 'Development', { single: false, reuse: true, core: true, words: 'shell command line', w: 780, h: 480 }),
  ...B('code', 'Code Studio', 'Development', { words: 'editor', w: 980, h: 640 }),
  ...B('projects', 'Projects', 'Development'),
  ...B('servers', 'Servers', 'Development', { words: 'localhost port development' }),
  ...B('preview', 'Preview', 'Development', { single: false, multi: true, words: 'browser website', w: 900 }),
  ...B('git', 'Git', 'Development', { single: false, multi: true, words: 'version control commit branch', w: 900, h: 600 }),
  ...B('remote', 'Connections', 'Development', { icon: 'link', words: 'ssh raspberry pi server remote scp', w: 720 }),
  ...B('compare', 'Compare', 'Development', { single: false, multi: true, words: 'diff files difference', w: 980, h: 620 }),
  ...B('utils', 'Utilities', 'Development', { words: 'json base64 url hash regex timestamp http api color size markdown' }),
  ...B('seclab', 'Security Lab', 'Security', { words: 'dns whois headers tls port password jwt log metadata', w: 940, h: 620 }),
  ...B('cases', 'Investigations', 'Security', { words: 'case evidence report forensics', w: 940, h: 620 }),
  ...B('learn', 'Learning Lab', 'Security', { words: 'lessons exercises challenges training', w: 940, h: 620 }),
  ...B('media', 'Media Library', 'Creative', { words: 'photos images pictures', w: 940, h: 620 }),
  ...B('music', 'Music Workspace', 'Creative', { words: 'bpm key songs lyrics album', w: 940, h: 620 }),
  ...B('gamedev', 'Game Workspace', 'Creative', { words: 'godot assets characters dialogue world', w: 980, h: 640 }),
  ...B('appmgr', 'App Manager', 'System', { core: true, words: 'install apps catalog permissions', w: 860, h: 600 }),
  ...B('packages', 'Packages', 'System', { words: 'apk alpine install' }),
  ...B('monitor', 'System Monitor', 'System', { words: 'cpu memory processes health', w: 860, h: 600 }),
  ...B('backup', 'Backups', 'System', { words: 'restore export archive', w: 820 }),
  ...B('settings', 'Settings', 'System', { core: true, words: 'preferences system information appearance' }),
};

export const registry = { installed: [], sdk: '', on: new Set() };
// Rebuild the live app table: enabled built-ins plus enabled installed apps.
export function applyApps() {
  const off = new Set(settings.disabledApps || []);
  for (const k of Object.keys(apps)) delete apps[k];
  for (const [id, d] of Object.entries(BUILTIN)) if (d.core || !off.has(id)) apps[id] = d;
  for (const a of registry.installed) if (a.enabled && !a.broken) apps[a.id] = { id: a.id, name: a.name, category: 'Installed', icon: a.iconUrl || 'packages', installed: a, single: a.window.single, multi: !a.window.single, w: a.window.width, h: a.window.height, words: a.description, launch: (w, p) => import('./apphost.js').then(m => m.launch(w, p, apps[a.id].installed)) };
  registry.on.forEach(f => f());
}
export async function loadApps() {
  if (link.state === 'online') try { const r = await get('/api/apps'); registry.installed = r.items; registry.sdk = r.sdk; } catch (e) { console.error(e); }
  applyApps();
}
// Installed apps that say they can open this kind of file.
export const openers = ext => Object.values(apps).filter(a => a.installed && a.installed.opens.includes(ext));
