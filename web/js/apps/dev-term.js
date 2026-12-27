// The terminal panel at the bottom of Code Studio: the same live shells as the Terminal app.
import { h, fill, ibtn, menu, guard, confirmBox, toast, base, empty, btn, coarse, spinner } from '../ui.js';
import { get, post, link } from '../api.js';
import { settings, onSettings, local } from '../store.js';
import { openApp, saveSession } from '../wm.js';
import { Session, THEMES, pasteInto, showOutput } from './terminal.js';

// start() gives { cwd, run, title } for a new shell, now or as a promise. onchange runs when the panel or its sessions change.
export function termPanel(win, start, onchange) {
  const all = []; let cur = null;
  const tabs = h('div', { class: 'tabs' }), host = h('div', { class: 'term-host' }), grip = h('div', { class: 'tp-grip', role: 'separator', 'aria-orientation': 'horizontal', 'aria-label': 'Resize the terminal', tabIndex: 0 });
  const el = h('section', { class: 'tp', hidden: true, 'aria-label': 'Terminal' }, grip, h('div', { class: 'tp-b' }, tabs, ibtn('plus', 'New terminal tab', guard(() => open()), { size: 17 }), ibtn('more', 'Terminal menu', e => menu(e.currentTarget, [{ label: 'Copy output', icon: 'docs', disabled: !cur, run: () => showOutput(cur) }, { label: 'Paste', icon: 'download', disabled: !cur, run: () => pasteInto(cur) }, { label: 'Stop running program', icon: 'stop', disabled: !cur || cur.dead, run: guard(async () => { const r = await post('/api/term/kill', { id: cur.id }); toast(r.killed ? 'Stopping it' : 'Nothing is running'); }) }, { label: 'Clear screen', icon: 'refresh', disabled: !cur || cur.dead, run: () => { cur.term.clear(); cur.send('\x0c'); } }, '-', { label: 'Taller', icon: 'up', run: () => size(ratio + .12) }, { label: 'Shorter', icon: 'down', run: () => size(ratio - .12) }]), { size: 17 }), ibtn('down', 'Hide terminal', () => show(false), { size: 17 }), ibtn('close', 'Close terminal', guard(() => shutAll()), { size: 17 })), host);
  let ratio = local.get('devterm', .42);
  const size = r => { ratio = Math.max(.18, Math.min(.8, r)); el.style.setProperty('--tp', Math.round(ratio * 100) + '%'); local.set('devterm', ratio); };
  size(ratio);
  let s0 = null;
  grip.addEventListener('pointerdown', e => { e.preventDefault(); s0 = { y: e.clientY, r: ratio, h: el.parentNode.clientHeight }; grip.setPointerCapture(e.pointerId); });
  grip.addEventListener('pointermove', e => { if (s0) size(s0.r + (s0.y - e.clientY) / s0.h); });
  for (const n of ['pointerup', 'pointercancel']) grip.addEventListener(n, () => { s0 = null; });
  grip.addEventListener('keydown', e => { const d = { ArrowUp: .05, ArrowDown: -.05 }[e.key]; if (d) { e.preventDefault(); size(ratio + d); } });
  const paint = () => { host.style.background = (THEMES[settings.termTheme] || THEMES.midnight).background; }; paint();
  const draw = () => { if (win.closed) return; fill(tabs, all.map(s => h('div', { class: 'tab' + (s === cur ? ' on' : '') }, h('button', { type: 'button', class: 'tab-l', 'aria-pressed': s === cur, onclick: () => pick(s) }, h('i', { class: 'dot ' + (s.dead ? 'bad' : s.up ? 'ok' : 'wait') }), s.title), all.length > 1 && ibtn('close', 'Close tab', guard(() => shut(s)), { size: 14 })))); onchange(); };
  const pick = (s, focus = true) => { cur = s; all.forEach(x => { x.el.style.display = x === s ? '' : 'none'; }); draw(); if (s) { s.resize(); if (focus && !coarse()) s.term.focus(); } saveSession(); };
  const attach = (info, isNew, focus) => { host.querySelector('.empty,.loading')?.remove(); if (!info.title) info.title = base(info.cwd || info.shell); const s = new Session(info, host, isNew, draw); all.push(s); pick(s, focus); return s; };
  async function open(o) {
    if (!all.length) fill(host, spinner('Starting a shell'));
    try { o = o || await start(); const t = cur ? cur.term : { cols: 80, rows: 12 }, info = await post('/api/term/open', { cwd: o.cwd || '~', run: o.run, title: o.title || '', cols: t.cols, rows: t.rows }); if (win.closed) return post('/api/term/close', { id: info.id }); attach(info, true); }
    catch (e) { if (!all.length) fill(host, empty('terminal', 'No terminal open', e.message, btn('Try again', guard(() => open())))); throw e; }
  }
  async function shut(s) {
    if (!s.dead && link.state === 'online') {
      const i = (await get('/api/term/list').catch(() => ({ items: [] }))).items.find(x => x.id === s.id);
      if (i && i.busy && !await confirmBox('Close this terminal?', 'A program is still running in it and will be stopped.', 'Close terminal')) return false;
      post('/api/term/close', { id: s.id }).catch(() => {});
    }
    s.dispose(); all.splice(all.indexOf(s), 1); if (s === cur) pick(all[all.length - 1] || null, false); else draw(); return true;
  }
  async function shutAll() { for (const s of [...all]) if (!await shut(s)) return false; show(false); return true; }
  function show(on) { el.hidden = !on; onchange(); saveSession(); if (on && cur) { cur.resize(); if (!coarse()) cur.term.focus(); } }
  const ro = new ResizeObserver(() => cur && cur.resize()); ro.observe(host);
  win.cleanup.push(() => { ro.disconnect(); all.forEach(s => s.dispose()); }, onSettings(p => { for (const s of all) { if ('termSize' in p) s.term.options.fontSize = settings.termSize; if ('termTheme' in p) s.term.options.theme = THEMES[settings.termTheme]; s.resize(); } paint(); }));
  return {
    el, shutAll, show, get visible() { return !el.hidden; }, get cur() { return cur; }, ids: () => all.map(s => s.id), live: () => all.filter(s => !s.dead).map(s => s.id),
    async toggle() { if (!el.hidden) return show(false); show(true); if (!all.length) await open(); },
    async run(o) { show(true); await open(o); },
    // After a page reload the shells are still running in iSH.
    async restore(ids, visible) { const { items } = await get('/api/term/list'); for (const id of ids) { const i = items.find(x => x.id === id); if (i && i.exit == null) attach(i, false, false); } if (visible && all.length) show(true); },
  };
}
