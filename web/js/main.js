import { h, fill, icon, fail, toast } from './ui.js';
import { get, post, link, ping, hasKey, setKey } from './api.js';
import { loadSettings, settings, setSettings } from './store.js';
import { apps, wins, wm, restoreSession, openApp } from './wm.js';
import { loadApps, registry } from './registry.js';
import { buildShell, wallpaper, theme, addDesktopShortcut } from './shell.js';
import { firstRun, wizard } from './wizard.js';

const root = document.getElementById('root');
function pairing() {
  const inp = h('input', { type: 'text', inputMode: 'numeric', autocomplete: 'one-time-code', maxLength: 6, pattern: '[0-9]*', 'aria-label': 'Pairing PIN', placeholder: '000000' });
  const msg = h('p', { class: 'pair-msg', role: 'alert' });
  const go = async () => { msg.textContent = ''; try { setKey((await post('/api/pair', { pin: inp.value })).key); await boot(); } catch (e) { msg.textContent = e.message; inp.value = ''; inp.focus(); } };
  inp.addEventListener('input', () => { inp.value = inp.value.replace(/\D/g, ''); if (inp.value.length === 6) go(); });
  fill(root, h('div', { class: 'pair' }, h('form', { onsubmit: e => { e.preventDefault(); go(); } }, icon('logo', 44), h('h1', null, 'Pair this browser'), h('p', null, 'Type the 6-digit PIN shown in iSH. For a new one, run ', h('code', null, 'pos pin'), ' there.'), inp, msg)));
  inp.focus();
}

async function boot() {
  theme();
  let hello;
  try { hello = await get('/api/hello'); } catch { fill(root, h('div', { class: 'pair' }, h('form', null, icon('logo', 44), h('h1', null, 'iSH is not answering'), h('p', null, 'Open iSH, run ', h('code', null, 'pos start'), ', then come back.')))); const t = setInterval(async () => { try { await get('/api/hello'); clearInterval(t); location.reload(); } catch { /* keep waiting */ } }, 3000); return; }
  if (!hello.paired || !hasKey()) return pairing();
  await loadSettings().catch(fail);
  await loadApps();
  buildShell(root); restoreSession();
  if (settings.dashStart && apps.dashboard && !wins.some(w => w.app === 'dashboard')) openApp('dashboard');
  firstRun().catch(console.error);
  link.on((s, was) => { if (s === 'unpaired') location.reload(); if (s === 'online' && was === 'offline') toast('Reconnected to iSH'); });
  ping(); setInterval(() => { if (!document.hidden) ping(); }, 15000);
}
window.addEventListener('unhandledrejection', e => { if (e.reason && e.reason.quiet) e.preventDefault(); });
window.pocket = { wins, apps, wm, openApp, wallpaper, registry, loadApps, settings, setSettings, addDesktopShortcut, wizard };   // for tests and tinkering
boot().catch(e => { console.error(e); root.textContent = 'POCKET OS could not start: ' + e.message; });
