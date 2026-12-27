// Control panel: date, quick settings, system state and the notification centre.
import { h, fill, icon, ibtn, btn, notices, onNotice, dropNotice, markSeen, ago, size, guard, toast, coarse } from './ui.js';
import { get, post, link, ping } from './api.js';
import { settings, setSettings } from './store.js';
import { THEMES, TEXT_SIZES } from './look.js';

let panel = null;
export const panelOpen = () => !!panel;
const dayName = t => { const d = new Date(t * 1000), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5); return days <= 0 ? 'Today' : days === 1 ? 'Yesterday' : d.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }); };

// The list of notices, newest first, one heading per day. Also used in Settings.
export function noticeList(max = 60) {
  const box = h('div', { class: 'cp-list' });
  const draw = () => {
    const days = new Map(); for (const n of notices.slice(0, max)) { const d = dayName(n.at); days.has(d) || days.set(d, []); days.get(d).push(n); }
    fill(box, notices.length ? [...days].map(([d, list]) => h('section', null, h('h4', null, d), list.map(n => h('div', { class: 'cp-n ' + n.kind }, h('span', null, n.text, n.count > 1 && h('b', { class: 'cp-x' }, ` ${n.count} times`), h('time', null, d === 'Today' ? ago(n.at) : new Date(n.at * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }))), ibtn('close', 'Remove notification', () => dropNotice(n), { size: 14 }))))) : h('p', { class: 'dim' }, 'No notifications.'));
  };
  onNotice.add(draw); draw();
  return { el: box, off: () => onNotice.delete(draw) };
}
const nextOf = (list, v) => list[(list.indexOf(v) + 1) % list.length];

let close = null;
export async function togglePanel(show = !panel, act = {}) {
  if (!show) { if (panel) { panel.remove(); panel = null; close(); markSeen(); } return; }
  if (panel) return;
  act.before && act.before();
  const list = noticeList(), sys = h('div', { class: 'cp-sys' }), quick = h('div', { class: 'cp-quick' }), clear = h('button', { type: 'button', class: 'linkish', onclick: () => dropNotice() }, 'Clear all');
  let awake = null;
  const tile = (ic, label, state, on, run, off) => h('button', { type: 'button', class: 'cp-t' + (on ? ' on' : ''), disabled: !!off, 'aria-pressed': !!on, data: { k: label }, onclick: guard(run) }, icon(ic, 19), h('span', null, h('b', null, label), h('small', null, state)));
  const draw = () => {
    const had = quick.contains(document.activeElement) && document.activeElement.dataset.k, sz = TEXT_SIZES.includes(+settings.textSize) ? +settings.textSize : 100, si = TEXT_SIZES.indexOf(sz);
    const KB = { auto: coarse() ? 'On (automatic)' : 'Automatic', on: 'Always', off: 'Never' };
    fill(quick,
      h('div', { class: 'seg wide', role: 'group', 'aria-label': 'Theme' }, THEMES.map(([k, l]) => h('button', { type: 'button', class: settings.theme === k ? 'on' : '', 'aria-pressed': settings.theme === k, data: { k: 'theme-' + k }, onclick: () => setQuick({ theme: k }) }, l))),
      tile('dnd', 'Do not disturb', settings.dnd ? 'Only errors show' : 'Off', settings.dnd, () => setQuick({ dnd: !settings.dnd })),
      tile('awake', 'Stay awake', { on: 'On', waiting: 'Needs location', off: 'Off', unavailable: 'Not available' }[awake] || 'Checking', awake === 'on' || awake === 'waiting', async () => {
        const r = await post('/api/awake', { on: awake === 'off' }); awake = r.awake; draw();
        if (awake === 'waiting') toast('Waiting for iOS to share a location with iSH. Details are in Settings, System.');
      }, !awake || awake === 'unavailable'),
      tile('phone', 'Touch keys', KB[settings.keybar] || KB.auto, settings.keybar === 'on', () => setQuick({ keybar: nextOf(['auto', 'on', 'off'], settings.keybar) })),
      tile('dock', 'Hide the dock', settings.dockHide ? 'When windows are open' : 'Off', settings.dockHide, () => setQuick({ dockHide: !settings.dockHide })),
      h('div', { class: 'cp-t cp-size' }, icon('type', 19), h('span', null, h('b', null, 'Text size'), h('small', null, sz + '%')), ibtn('min', 'Smaller text', () => setQuick({ textSize: TEXT_SIZES[si - 1] }), { disabled: si <= 0, size: 16 }), ibtn('plus', 'Larger text', () => setQuick({ textSize: TEXT_SIZES[si + 1] }), { disabled: si >= TEXT_SIZES.length - 1, size: 16 })));
    clear.hidden = !notices.length;
    if (had) { const b = quick.querySelector(`[data-k="${had}"]`); b && b.focus(); }
  };
  const setQuick = p => { setSettings(p); draw(); };
  onNotice.add(draw);
  close = () => { list.off(); onNotice.delete(draw); };
  const wrap = h('div', { class: 'cp-wrap', onpointerdown: e => { if (e.target === wrap) togglePanel(false); } }, h('aside', { id: 'panel', 'aria-label': 'Control panel' },
    h('div', { class: 'cp-date' }, h('strong', null, new Date().toLocaleDateString([], { weekday: 'long' })), h('span', null, new Date().toLocaleDateString([], { month: 'long', day: 'numeric', year: 'numeric' }))), quick,
    h('div', { class: 'cp-h' }, 'Notifications', clear), list.el, sys,
    h('div', { class: 'row' }, btn('Settings', () => { togglePanel(false); act.settings(); }, { icon: 'settings' }), btn('Shortcuts', () => { togglePanel(false); act.shortcuts(); }, { icon: 'key' }))));
  panel = wrap; draw(); document.body.append(wrap);
  try {
    const s = await get('/api/sys'); await ping(); if (panel !== wrap) return;
    const used = 1 - s.disk.free / s.disk.total; awake = s.awake; draw();
    fill(sys, h('div', null, h('span', null, 'Storage'), h('b', null, size(s.disk.free) + ' free'), h('i', { class: 'meter' }, h('i', { style: { width: Math.round(used * 100) + '%' } }))), h('div', null, h('span', null, s.ish ? 'iSH answers in' : 'Backend answers in'), h('b', null, link.ms + ' ms')));
  } catch { fill(sys, h('p', { class: 'dim' }, 'iSH is not answering.')); }
}
