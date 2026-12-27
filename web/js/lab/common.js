// Shared by Security Lab, Investigations and Learning Lab.
import { h, fill, icon, ibtn, btn, dialog, field, select, toast, addIcons, copyText, guard } from '../ui.js';
import { get, post } from '../api.js';
import { openApp } from '../wm.js';

addIcons({
  shield: 'M12 3l8 3v6c0 4.5-3.3 7.7-8 9-4.7-1.3-8-4.5-8-9V6zM8.5 12l2.5 2.5 4.5-5', seclab: 'M12 3l8 3v6c0 4.5-3.3 7.7-8 9-4.7-1.3-8-4.5-8-9V6zM8.5 12l2.5 2.5 4.5-5',
  cases: 'M3 8h18v12H3zM9 8V5h6v3M3 13h18M12 12v3', learn: 'M2.5 9 12 4.5 21.5 9 12 13.5zM6.5 11v5c1.5 1.6 3.4 2.4 5.5 2.4s4-.8 5.5-2.4v-5M21.5 9v5',
  globe: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM3.5 12h17M12 3.5c2.4 2.3 3.6 5.1 3.6 8.5s-1.2 6.2-3.6 8.5c-2.4-2.3-3.6-5.1-3.6-8.5s1.2-6.2 3.6-8.5',
  dial: 'M4 17a8.5 8.5 0 1 1 16 0M12 15l4-5M12 15h.01', cert: 'M4 4h16v11h-5M4 4v11h5M7.5 8h9M7.5 11h5M12 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM10.5 18.5 10 22l2-1 2 1-.5-3.5',
  door: 'M6 21V3h12v18M3.5 21h17M14.5 12h.01', dice: 'M4 4h16v16H4zM8.5 8.5h.01M15.5 15.5h.01M12 12h.01', chip: 'M7 7h10v10H7zM10 4v3M14 4v3M10 17v3M14 17v3M4 10h3M4 14h3M17 10h3M17 14h3',
  lock: 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3', flag: 'M6 21V4h11l-2 4 2 4H6', scan: 'M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M8 12h8', tag: 'M4 4h8l8 8-8 8-8-8zM8 8h.01',
});

export const inp = (o = {}) => h('input', { spellcheck: false, autocapitalize: 'off', autocorrect: 'off', autocomplete: 'off', ...o });
export const area = (o = {}) => h('textarea', { rows: 4, spellcheck: false, autocapitalize: 'off', autocorrect: 'off', ...o });
export const dim = (...t) => h('p', { class: 'dim' }, t);
export const utc = t => new Date(t * 1000).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
export const when = t => new Date(t * 1000).toLocaleString([], { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

const MARK = { ok: 'check', good: 'check', info: 'more', warn: 'warn', weak: 'warn', bad: 'close', missing: 'close' };
const SAY = { ok: 'Good', good: 'Good', info: 'For information', warn: 'Look at this', weak: 'Could be better', bad: 'Problem', missing: 'Missing' };
// A finding: an icon with a shape and a word, never a colour alone.
export const mark = lv => h('span', { class: 'lv lv-' + lv, role: 'img', 'aria-label': SAY[lv] || lv }, icon(MARK[lv] || 'more', 15));
export const finding = (lv, title, ...body) => h('div', { class: 'finding' }, mark(lv), h('div', { class: 'grow' }, h('b', null, title), h('div', { class: 'val' }, body)));
export const chip = (t, kind = '') => h('span', { class: 'chip ' + kind }, t);

export const table = rows => h('table', { class: 'info lab-t' }, rows.filter(Boolean).map(([k, v, copy]) => h('tr', null, h('td', { class: 'dim' }, k), h('td', { class: 'val' }, v), h('td', { class: 'cp' }, copy && ibtn('docs', 'Copy ' + k, () => copyText(copy === true ? String(v) : copy), { size: 16 })))));
export const textRows = rows => rows.filter(Boolean).map(([k, v]) => `${k}: ${v}`).join('\n');

// A form that runs one action and shows either its result or a plain explanation of the failure.
export function runner(label, run, opts = {}) {
  const note = h('p', { class: 'note', role: 'status' }), out = h('div', { class: 'lab-out' });
  const b = btn(label, () => go(), { class: 'primary', icon: opts.icon });
  let busy = false;
  async function go() {
    if (busy) return; busy = b.disabled = true; note.className = 'note'; note.textContent = opts.wait || 'Working'; fill(out);
    try { const r = await run(out); note.textContent = typeof r === 'string' ? r : ''; }
    catch (e) { note.textContent = e.message; note.className = 'note bad'; if (!e.code) console.error(e); }
    finally { busy = b.disabled = false; }
  }
  return { b, note, out, go };
}
export const onEnter = (el, fn) => { el.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); fn(); } }); return el; };

// -- the frame: a list of sections beside the page, or a menu page on a phone
export function frame(win, { groups, home, menuName }) {
  const nav = h('nav', { class: 'side', 'aria-label': menuName }), page = h('div', { class: 'page' }), name = h('b', null);
  const bar = h('div', { class: 'bar lab-bar' }, btn(menuName, () => open(null), { icon: 'back', class: 'quiet' }), name);
  fill(win.body, h('div', { class: 'split lab' }, nav, h('div', { class: 'col' }, bar, page)));
  const made = {}, all = Object.assign({}, ...groups.map(g => g.items));
  let cur = null;
  async function open(id, params) {
    const it = all[id]; cur = it ? id : null; bar.classList.toggle('home', !it); name.textContent = it ? it.name : '';
    fill(nav, home && h('button', { type: 'button', class: it ? '' : 'on', onclick: guard(() => open(null)) }, icon('home', 18), h('span', null, menuName)), groups.map(g => [h('h4', null, g.name), Object.entries(g.items).map(([k, x]) => h('button', { type: 'button', class: k === cur ? 'on' : '', onclick: guard(() => open(k)) }, icon(x.icon, 18), h('span', null, x.name), x.done && x.done() && icon('check', 15)))]));
    const on = nav.querySelector('.on'); if (on) on.scrollIntoView({ block: 'nearest' });
    win.title(it ? it.name : win.def.name);
    if (!it) { fill(page); await home(page, open); page.scrollTop = 0; return; }
    let m = made[id];
    if (!m || it.fresh) { m = made[id] = { el: h('div', { class: 'tool' }) }; m.set = await it.build(m.el, params || {}); }
    if (win.closed || cur !== id) return;
    fill(page, h('h2', { class: 'lab-h' }, it.name), it.about && dim(it.about), m.el); page.scrollTop = 0;
    if (params && m.set) m.set(params);
  }
  return { open, page, get cur() { return cur; } };
}
export const tiles = (groups, open) => groups.map(g => [h('h3', { class: 'gap' }, g.name), h('div', { class: 'acts' }, Object.entries(g.items).map(([k, x]) => h('button', { type: 'button', class: 'act', onclick: guard(() => open(k)) }, icon(x.icon, 21), x.name)))]);

// -- saving a result to a case
let lastCase = null;
export async function newCase() {
  const t = inp({ placeholder: 'Suspicious email, March' }), d = area({ rows: 3, placeholder: 'What happened, and what do you want to find out?' }), g = inp({ placeholder: 'phishing, email' });
  const r = await dialog({ title: 'New case', body: [field('Title', t), field('Description', d), field('Tags', g, 'Separate tags with commas.')], onopen: () => t.focus(), actions: [{ label: 'Cancel' }, { label: 'Create case', class: 'primary', run: () => post('/api/cases/create', { title: t.value, description: d.value, tags: g.value }) }] });
  if (r && r.id) lastCase = r.id;
  return r && r.id ? r : null;
}
export const caseButton = make => btn('Add to case', guard(() => addToCase(make())), { icon: 'plus' });
// item: { tool, title, target, text, at, indicators: ['example.com'] }
export async function addToCase(item) {
  let items = (await get('/api/cases')).items.filter(c => c.status !== 'archived' && c.status !== 'closed');
  if (!items.length) { const c = await newCase(); if (!c) return; items = [c]; }
  const sel = select([...items.map(c => [String(c.id), c.title]), ['new', 'New case']], String(items.some(c => c.id === lastCase) ? lastCase : items[0].id));
  const note = area({ rows: 2, placeholder: 'Why does this matter?' }), marks = (item.indicators || []).slice(0, 8).map(v => { const c = h('input', { type: 'checkbox' }); return { v, c, el: h('label', { class: 'check' }, c, h('span', { class: 'mono' }, v)) }; });
  const done = await dialog({
    title: 'Add to case', body: [field('Case', sel), h('div', null, h('p', { class: 'dim' }, `Saved as collected automatically by ${item.tool}:`), h('pre', { class: 'cmd lab-pre' }, `${item.title}\n${item.text}`.slice(0, 1500))), field('Your remark', note), marks.length > 0 && h('div', null, h('p', { class: 'dim' }, 'Also add as an indicator'), marks.map(m => m.el))],
    actions: [{ label: 'Cancel' }, { label: 'Add', class: 'primary', run: async () => {
      let id = +sel.value;
      if (sel.value === 'new') { const c = await newCase(); if (!c) return false; id = c.id; }
      await post('/api/cases/add', { case: id, kind: 'result', tool: item.tool, data: { title: item.title, target: item.target || '', text: item.text, at: item.at || Date.now() / 1000, note: note.value } });
      for (const m of marks) if (m.c.checked) await post('/api/cases/add', { case: id, kind: 'indicator', tool: item.tool, data: { value: m.v } }).catch(e => { if (e.code !== 'duplicate') throw e; });
      lastCase = id; return { id };
    } }],
  });
  if (done && done.id) toast('Added to the case', 'good', { action: 'Open case', run: () => openApp('cases', { id: done.id }) });
}
