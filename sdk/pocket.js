/* POCKET OS app SDK 1. Plain script: <script src="../_sdk/pocket.js"></script>
   Everything is a message to the desktop, which checks your app's permissions.
   Calls return promises and reject with an Error that has a .code such as "denied". */
(() => {
  'use strict';
  let port, seq = 0, started = false;
  const waiting = new Map(), queue = [], events = {}, keys = [];
  const readyFns = [];
  const call = (method, args = {}) => new Promise((resolve, reject) => {
    const id = ++seq; waiting.set(id, { resolve, reject });
    const m = { id, method, args }; port ? port.postMessage(m) : queue.push(m);
  });
  const emit = async (name, data) => { for (const f of events[name] || []) { try { await f(data); } catch (e) { report(e); } } };
  const report = e => call('error', { text: String((e && e.stack) || e).slice(0, 2000) }).catch(() => {});
  addEventListener('error', e => report(e.error || e.message));
  addEventListener('unhandledrejection', e => { if (!(e.reason && e.reason.code === 'cancelled')) report(e.reason); });
  const theme = t => { for (const [k, v] of Object.entries(t.vars)) document.documentElement.style.setProperty(k, v); document.documentElement.dataset.theme = t.mode; document.documentElement.style.colorScheme = t.mode; };

  addEventListener('message', e => {
    if (port || e.source !== parent || !e.data || e.data.pocket !== 1 || !e.ports[0]) return;
    port = e.ports[0];
    port.onmessage = ({ data: m }) => {
      if (m.reply) { const w = waiting.get(m.reply); waiting.delete(m.reply); if (!w) return; if (m.error) w.reject(Object.assign(new Error(m.error.message), { code: m.error.code })); else w.resolve(m.result); }
      else if (m.event === 'theme') { theme(m.data); emit('theme', m.data); }
      else if (m.event === 'closing') { emit('closing').then(() => port.postMessage({ closed: true })); }
      else if (m.event) emit(m.event, m.data);
    };
    Object.assign(pocket.app, e.data.app); pocket.launch = e.data.launch; theme(e.data.theme);
    queue.splice(0).forEach(m => port.postMessage(m));
    const go = async () => { started = true; for (const f of readyFns) { try { await f(pocket.launch); } catch (x) { report(x); throw x; } } };
    document.readyState === 'loading' ? addEventListener('DOMContentLoaded', go) : go();
  });

  const combo = e => [e.ctrlKey && 'Ctrl', e.altKey && 'Alt', e.shiftKey && 'Shift', e.metaKey && 'Meta', e.code.replace(/^(Key|Digit)/, '')].filter(Boolean).join('+');
  addEventListener('keydown', e => {
    const c = combo(e), k = keys.find(x => x.combo === c || x.combo === c.replace('Meta+', 'Mod+') || x.combo === c.replace('Ctrl+', 'Mod+'));
    if (k) { e.preventDefault(); k.fn(e); return; }
    // The desktop cannot see keys typed in here, so hand its own shortcuts back to it.
    if (port && ((e.ctrlKey && e.altKey) || ((e.metaKey || e.ctrlKey) && e.code === 'KeyK'))) { e.preventDefault(); port.postMessage({ key: { code: e.code, key: e.key, ctrlKey: e.ctrlKey, altKey: e.altKey, shiftKey: e.shiftKey, metaKey: e.metaKey } }); }
  });
  addEventListener('pointerdown', () => port && port.postMessage({ focus: true }), true);

  window.pocket = {
    sdk: 1, app: {}, launch: {},
    ready(fn) { started ? fn(pocket.launch) : readyFns.push(fn); },
    /** Events: suspend, resume, closing (you have 2 seconds to save), config, open, theme */
    on(name, fn) { (events[name] = events[name] || []).push(fn); return () => { events[name] = events[name].filter(f => f !== fn); }; },
    storage: { get: k => call('storage.get', { key: k }).then(r => r.value), set: (k, value) => call('storage.set', { key: k, value }), remove: k => call('storage.remove', { key: k }), keys: () => call('storage.keys').then(r => r.keys) },
    config: { get: () => call('config.get').then(r => r.values) },
    files: {
      list: path => call('files.list', { path }).then(r => r.items), read: path => call('files.read', { path }),
      readBinary: path => call('files.readBinary', { path }).then(r => Uint8Array.from(atob(r.base64), c => c.charCodeAt(0))),
      create: (path, text) => call('files.write', { path, text, create: true }), save: (file, text) => call('files.write', { path: file.path, text, etag: file.etag, eol: file.eol, encoding: file.encoding }), mkdir: path => call('files.mkdir', { path }),
      /** The person picks; the app gets access to just that. Rejects with code "cancelled". */
      pick: o => call('files.pick', o || {}), pickFolder: o => call('files.pickFolder', o || {}), saveAs: (name, text) => call('files.saveAs', { name, text }),
    },
    projects: { list: () => call('projects.list').then(r => r.items) },
    terminal: { open: (command, cwd) => call('terminal.open', { command, cwd }) },
    window: { title: text => call('window.title', { text }), close: () => call('window.close'), open: launch => call('window.open', { launch }) },
    toast: (text, kind) => call('toast', { text, kind }), notify: (title, text) => call('notify', { title, text }),
    confirm: (title, text, label) => call('confirm', { title, text, label }), openFile: path => call('openFile', { path }),
    clipboard: { write: text => call('clipboard.write', { text }) },
    shortcuts: { register(c, fn) { keys.push({ combo: c, fn }); } },
  };
})();
