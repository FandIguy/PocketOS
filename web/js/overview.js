// All open windows as cards, grouped by workspace, and the workspace indicator in the menu bar.
import { h, fill, icon, btn, menu, empty } from './ui.js';
import { wins, wm, wsCount, switchTo, moveItems, area } from './wm.js';

let box = null;
export const pips = () => h('span', { class: 'pips', 'aria-hidden': 'true' }, Array.from({ length: wsCount() }, (_, i) => h('i', { class: (i === wm.ws ? 'on' : '') + (wins.some(w => w.ws === i) ? ' used' : '') })));
export function indicator(el) { fill(el, pips()); el.setAttribute('aria-label', `Workspace ${wm.ws + 1} of ${wsCount()}. Show all windows`); el.title = 'Workspace ' + (wm.ws + 1); }

let flashT;
export function flash() {
  clearTimeout(flashT); document.getElementById('wsflash')?.remove();
  const el = h('div', { id: 'wsflash', role: 'status' }, pips(), h('span', null, 'Workspace ' + (wm.ws + 1))); document.body.append(el);
  flashT = setTimeout(() => el.remove(), 900);
}

const act = (label, w, f) => { const b = btn(label, f, { class: 'quiet', title: `${label} ${w.label}` }); b.setAttribute('aria-label', `${label} ${w.label}`); return b; };
// A small plan of the desk that shows where the window sits.
function plan(w) {
  const a = area(), s = w.el.dataset.state || w.state, tall = a.h > a.w, r = w.rect;
  const P = { max: [0, 0, 1, 1], left: tall ? [0, 0, 1, .5] : [0, 0, .5, 1], right: tall ? [0, .5, 1, .5] : [.5, 0, .5, 1], tl: [0, 0, .5, .5], tr: [.5, 0, .5, .5], bl: [0, .5, .5, .5], br: [.5, .5, .5, .5] }[s];
  const lim = (v, m) => Math.max(0, Math.min(v, m)), [x, y, wd, ht] = P || [lim(r.x / a.w, .8), lim(r.y / a.h, .8), 0, 0];
  const W = P ? wd : lim(r.w / a.w, 1 - x), H = P ? ht : lim(r.h / a.h, 1 - y), pc = v => v * 100 + '%';
  return h('span', { class: 'ov-plan' + (w.min ? ' min' : ''), data: { app: w.app } }, h('i', { style: { left: pc(x), top: pc(y), width: pc(W), height: pc(H) } }), h('span', { class: 'ov-ic' }, icon(w.def.icon, 24)));
}

export function closeOverview() { if (box) { box.remove(); box = null; wm.onChange.delete(draw); } }
export const overviewOpen = () => !!box;
let body, foot;
function draw() {
  if (!box) return;
  const all = wins.slice().sort((a, b) => b.z - a.z), had = document.activeElement && box.contains(document.activeElement) && document.activeElement.dataset.k;
  const card = w => h('div', { class: 'ov-card' + (w === wm.focused ? ' on' : '') }, h('button', { type: 'button', class: 'ov-main', data: { k: 'w' + w.id }, 'aria-label': `${w.label}${w.label === w.def.name ? '' : ', ' + w.def.name}${w.min ? ', minimised' : ''}`, onclick: () => { closeOverview(); w.focus(true); } }, plan(w), h('b', null, w.label), h('small', null, w.min ? 'Minimised' : w.def.name)),
    h('div', { class: 'ov-acts' }, act('Move', w, e => menu(e.currentTarget, moveItems(w))), act('Close', w, async () => { await w.close(); if (box) { draw(); (box.querySelector('.ov-main') || box.querySelector('.ov-done')).focus({ preventScroll: true }); } })));
  fill(body, all.length ? Array.from({ length: wsCount() }, (_, i) => { const mine = all.filter(w => w.ws === i); return mine.length > 0 && h('section', { class: i === wm.ws ? 'here' : '' }, h('h3', null, 'Workspace ' + (i + 1), i === wm.ws && h('small', null, 'Showing now')), h('div', { class: 'ov-grid' }, mine.map(card))); })
    : empty('spaces', 'No windows are open', 'Open an app from the dock or the launcher. Windows can live on any of the workspaces below.'));
  fill(foot, h('div', { class: 'ov-ws', role: 'group', 'aria-label': 'Workspaces' }, Array.from({ length: wsCount() }, (_, i) => { const n = all.filter(w => w.ws === i).length; return h('button', { type: 'button', data: { k: 's' + i }, class: i === wm.ws ? 'on' : '', 'aria-pressed': i === wm.ws, 'aria-label': `Workspace ${i + 1}, ${n} window${n === 1 ? '' : 's'}`, onclick: () => { switchTo(i); closeOverview(); } }, h('b', null, String(i + 1)), h('small', null, n ? `${n} open` : 'Empty')); })), btn('Done', closeOverview, { class: 'ov-done' }));
  if (had) { const b = box.querySelector(`[data-k="${had}"]`); b && b.focus({ preventScroll: true }); }
}
export function toggleOverview(show = !box) {
  if (!show) return closeOverview();
  if (box) return;
  body = h('div', { class: 'ov-body' }); foot = h('div', { class: 'ov-foot' });
  box = h('div', { id: 'overview', role: 'dialog', 'aria-label': 'All windows', onclick: e => { if (e.target === body || e.target.classList.contains('ov-grid') || e.target.tagName === 'SECTION') closeOverview(); } }, body, foot);
  box.addEventListener('keydown', e => {
    const b = [...box.querySelectorAll('.ov-main')], i = b.indexOf(document.activeElement), cols = b.length ? Math.max(1, b.filter(x => x.getBoundingClientRect().top === b[0].getBoundingClientRect().top).length) : 1;
    const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols }[e.key];
    if (e.key === 'Escape') { closeOverview(); wm.focused && wm.focused.focus(true); }
    else if (step && b.length) b[Math.max(0, Math.min(b.length - 1, i + step))].focus();
    else if (/^[1-4]$/.test(e.key) && +e.key <= wsCount()) { switchTo(e.key - 1); closeOverview(); }
    else if ((e.key === 'Delete' || e.key === 'Backspace') && i >= 0) b[i].parentNode.querySelector('[aria-label^=Close]').click();
    else return;
    e.preventDefault(); e.stopPropagation();
  });
  document.body.append(box); wm.onChange.add(draw); draw();
  (box.querySelector('.ov-card.on .ov-main') || box.querySelector('.ov-main') || box.querySelector('.ov-done')).focus({ preventScroll: true });
}
wm.overview = () => toggleOverview(true);
