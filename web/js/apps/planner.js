// Planner: today, upcoming, calendar and finished tasks, over the tasks shared with the terminal app.
import { h, fill, icon, addIcons, ibtn, btn, menu, onContext, toast, guard, fail, dialog, field, select, spinner, empty, coarse, debounce } from '../ui.js';
import { get, post, link } from '../api.js';
import { openApp, saveSession } from '../wm.js';

addIcons({ calendar: 'M4 6h16v14H4zM4 10h16M8 3.5V7M16 3.5V7', sun: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4', drag: 'M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01', repeat: 'M5 11V9a3 3 0 0 1 3-3h10l-3-3M19 13v2a3 3 0 0 1-3 3H6l3 3', flag: 'M6 21V4h11l-2.5 4L17 12H6' });

// -- dates: calendar days as text (2026-12-31), never seconds, so clock changes can't shift them
const two = n => String(n).padStart(2, '0');
export const iso = (d = new Date()) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const D = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d, 12); };
export const addDays = (s, n) => { const d = D(s); d.setDate(d.getDate() + n); return iso(d); };
const span = (a, b) => Math.round((D(b) - D(a)) / 864e5), weekday = s => (D(s).getDay() + 6) % 7;   // Monday is 0
const monthDay = (y, m, day) => iso(new Date(y, m, Math.min(day, new Date(y, m + 1, 0).getDate()), 12));
const localNow = () => { const d = new Date(); return `${iso(d)}T${two(d.getHours())}:${two(d.getMinutes())}`; };
const NAMES = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'], MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
const cap = s => s[0].toUpperCase() + s.slice(1), dayName = (i, w = 'long') => new Date(2024, 0, 1 + i, 12).toLocaleDateString([], { weekday: w });
export const showDay = (s, today = iso()) => { const n = span(today, s), d = D(s); return n === 0 ? 'today' : n === 1 ? 'tomorrow' : n === -1 ? 'yesterday' : n > 1 && n < 7 ? d.toLocaleDateString([], { weekday: 'long' }) : d.toLocaleDateString([], { month: 'short', day: 'numeric', ...(s.slice(0, 4) !== today.slice(0, 4) && { year: 'numeric' }) }); };
const showTime = t => new Date(2024, 0, 1, ...t.split(':').map(Number)).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const showMin = m => m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
const nth = n => n + (n % 10 === 1 && n !== 11 ? 'st' : n % 10 === 2 && n !== 12 ? 'nd' : n % 10 === 3 && n !== 13 ? 'rd' : 'th');
export const showRepeat = r => !r ? '' : r.kind === 'daily' ? 'every day' : r.kind === 'weekdays' ? 'every weekday' : r.kind === 'weekly' ? 'every ' + r.days.map(d => dayName(d, r.days.length > 1 ? 'short' : 'long')).join(', ') : r.kind === 'monthly' ? `monthly on the ${nth(r.day)}` : r.kind === 'yearly' ? 'every year' : r.n % 7 === 0 ? (r.n === 7 ? 'every week' : `every ${r.n / 7} weeks`) : `every ${r.n} days`;
// The first day a new repeating task falls on, today included.
export function firstDay(r, today) {
  if (r.kind === 'monthly' || r.kind === 'yearly') { const d = D(today); for (let i = 0; i < 14; i++) { const m = r.kind === 'yearly' ? r.month - 1 : (d.getMonth() + i) % 12, y = d.getFullYear() + (r.kind === 'yearly' ? i : Math.floor((d.getMonth() + i) / 12)), s = monthDay(y, m, r.day); if (s >= today) return s; } }
  const days = r.kind === 'weekdays' ? [0, 1, 2, 3, 4] : r.kind === 'weekly' ? r.days : null; let s = today; if (days) while (!days.includes(weekday(s))) s = addDays(s, 1); return s;
}

// "Call Sam tomorrow 3pm !high #home" to fields. Returns { title, fields, parts: [{ text, label }] }.
// skip holds pieces of text (lower case) the person wants left in the title.
export function parseQuick(input, { today = iso(), now = localNow().slice(11), projects = [], skip = new Set() } = {}) {
  let s = ' ' + input.replace(/\s+/g, ' ') + ' '; const f = {}, parts = [];
  const take = (re, use) => { const r = new RegExp('\\s(?:' + re + ')(?=\\s|[,.;]\\s)', 'gi'); let m; while ((m = r.exec(s))) { const text = m[0].trim(); if (skip.has(text.toLowerCase())) { r.lastIndex = m.index + 1; continue; } const label = use(m); if (!label) { r.lastIndex = m.index + 1; continue; } parts.push({ text, label }); s = s.slice(0, m.index) + ' ' + s.slice(m.index + m[0].length); r.lastIndex = m.index; } };
  const ND = 'mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?', NM = 'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?';
  const wd = x => NAMES.findIndex(n => n.startsWith(x.toLowerCase().slice(0, 3))), mo = x => MONTHS.findIndex(n => n.startsWith(x.toLowerCase().slice(0, 3)));
  const date = v => { if (f.due) return ''; f.due = v; return cap(showDay(v, today)); };
  let rep = null; const again = r => { if (rep) return ''; rep = r; return () => cap(showRepeat(f.repeat)); };
  take('every ?day|daily', () => again({ kind: 'daily' })); take('(?:every|on) weekdays?|weekdays', () => again({ kind: 'weekdays' })); take('every other day', () => again({ kind: 'every', n: 2 }));
  take('every (\\d{1,3}) (day|week)s?', m => +m[1] > 0 && again({ kind: 'every', n: m[1] * (m[2].toLowerCase() === 'week' ? 7 : 1) }));
  take(`every ((?:${ND})(?:(?:,| and|, and| &)? (?:${ND}))*)`, m => again({ kind: 'weekly', days: [...new Set(m[1].match(new RegExp(ND, 'gi')).map(wd))].sort() }));
  take('(?:every month|monthly) on (?:the )?(\\d{1,2})(?:st|nd|rd|th)?', m => m[1] >= 1 && m[1] <= 31 && again({ kind: 'monthly', day: +m[1] })); take('every (\\d{1,2})(?:st|nd|rd|th)', m => m[1] >= 1 && m[1] <= 31 && again({ kind: 'monthly', day: +m[1] }));
  take('every week|weekly', () => again({ kind: 'weekly' })); take('every month|monthly', () => again({ kind: 'monthly' })); take('every year|yearly', () => again({ kind: 'yearly' }));
  take('(?:on )?(\\d{4}-\\d\\d-\\d\\d)', m => !isNaN(D(m[1])) && iso(D(m[1])) === m[1] && date(m[1]));
  const inYear = (d, m, y) => { d = +d; if (y) return d >= 1 && monthDay(+y, m, d).slice(8) === two(d) && date(monthDay(+y, m, d)); for (let k = 0; k < 9; k++) { const v = monthDay(+today.slice(0, 4) + k, m, d); if (v >= today && v.slice(8) === two(d)) return date(v); } return ''; };
  take(`(?:on )?(?:the )?(\\d{1,2})(?:st|nd|rd|th)?(?: of)? (${NM})(?:,? (\\d{4}))?`, m => inYear(m[1], mo(m[2]), m[3])); take(`(?:on )?(${NM}) (\\d{1,2})(?:st|nd|rd|th)?(?:,? (\\d{4}))?`, m => inYear(m[2], mo(m[1]), m[3]));
  take('day after tomorrow', () => date(addDays(today, 2))); take('tomorrow|tmrw|tmr', () => date(addDays(today, 1))); take('today|tonight', () => date(today));
  take('in (\\d{1,3}|a|one|two|three) (day|week|month)s?', m => { const n = { a: 1, one: 1, two: 2, three: 3 }[m[1].toLowerCase()] || +m[1], u = m[2].toLowerCase(), d = D(today); return date(u === 'month' ? monthDay(d.getFullYear(), d.getMonth() + n, d.getDate()) : addDays(today, n * (u === 'week' ? 7 : 1))); });
  take('next week', () => date(addDays(today, 7 - weekday(today))));
  take(`(?:(on|by|this|next) )(${ND})|(${NAMES.join('|')})`, m => { const n = wd(m[2] || m[3]); let k = (n - weekday(today) + 7) % 7 || 7; if ((m[1] || '').toLowerCase() === 'next' && weekday(today) + k < 7) k += 7; return date(addDays(today, k)); });
  take(`(${ND})(?= $)`, m => date(addDays(today, (wd(m[1]) - weekday(today) + 7) % 7 || 7)));
  const time = (H, M) => { if (f.time || H > 23 || M > 59) return ''; f.time = `${two(H)}:${two(M)}`; return showTime(f.time); };
  take('(?:at )?(\\d{1,2})(?::(\\d\\d))? ?(am|pm|a\\.m\\.?|p\\.m\\.?)', m => m[1] >= 1 && m[1] <= 12 && time(m[1] % 12 + (/^p/i.test(m[3]) ? 12 : 0), +(m[2] || 0)));
  take('(?:at )?(\\d{1,2}):(\\d\\d)', m => time(+m[1], +m[2])); take('at (\\d{1,2})', m => time(+m[1], 0)); take('(?:at )?(noon|midday)', () => time(12, 0));
  const dur = n => { if (f.minutes || !(n > 0) || n > 100000) return ''; f.minutes = Math.round(n); return 'Takes ' + showMin(f.minutes); };
  take('(?:for )?(\\d{1,3}) ?h(?:ours?|rs?)? ?(\\d{1,2}) ?(?:m|mins?|minutes?)?', m => dur(m[1] * 60 + +m[2])); take('(?:for )?(\\d{1,3}(?:[.,]\\d{1,2})?) ?(?:h|hrs?|hours?)', m => dur(parseFloat(m[1].replace(',', '.')) * 60)); take('(?:for )?(\\d{1,4}) ?(?:m|mins?|minutes?)', m => dur(+m[1]));
  take('!(high|normal|low|h|l|1|2|3)', m => { if (f.priority) return ''; f.priority = { h: 'high', 1: 'high', 2: 'normal', l: 'low', 3: 'low' }[m[1].toLowerCase()] || m[1].toLowerCase(); return cap(f.priority) + ' priority'; });
  const key = x => x.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  take('#([\\p{L}\\p{N}_][\\p{L}\\p{N}_/-]*)'.replaceAll('\\p{L}\\p{N}', 'A-Za-z0-9\\u00C0-\\uFFFF'), m => { const p = !f.project && projects.find(x => key(x.name) === key(m[1])); if (p) { f.project = p.id; return 'Project ' + p.name; } (f.tags = f.tags || []).push(m[1]); return 'Tag ' + m[1]; });
  if (rep) { if (rep.kind === 'weekly' && !rep.days) rep.days = [weekday(f.due || today)]; const b = D(f.due || today); if (rep.kind === 'monthly' && !rep.day) rep.day = b.getDate(); if (rep.kind === 'yearly') { rep.month = b.getMonth() + 1; rep.day = b.getDate(); } f.repeat = rep; if (!f.due) { f.due = firstDay(rep, today); parts.push({ text: '', label: 'From ' + showDay(f.due, today) }); } }
  if (f.time && !f.due) { f.due = f.time > now ? today : addDays(today, 1); parts.push({ text: '', label: cap(showDay(f.due, today)) }); }
  for (const p of parts) if (typeof p.label === 'function') p.label = p.label();
  return { title: s.replace(/\s+/g, ' ').replace(/ ([,.;])/g, '$1').trim().replace(/^[,;]\s*|\s*[,;]$/g, ''), fields: f, parts };
}

// -- reminders: at most one look a minute, each announced once, also after a pause
let watching = false, looked = -1e9, asking = false;
export function startReminders() {
  if (watching) return; watching = true;
  const look = async () => {
    if (asking || document.hidden || link.state !== 'online' || performance.now() - looked < 59000) return; asking = true; looked = performance.now();
    try {
      const now = localNow(), due = (await get('/api/planner/reminders')).items.filter(i => i.at <= now); if (!due.length) return;
      const mine = new Set((await post('/api/planner/reminded', { items: due.map(i => ({ id: i.id, at: i.at })) })).items), got = due.filter(i => mine.has(i.id)); if (!got.length) return;
      const when = i => i.due === iso() ? `at ${showTime(i.time)}` : `${showDay(i.due)} at ${showTime(i.time)}`, late = i => new Date(now) - new Date(i.at) > 5 * 6e4, open = id => ({ keep: true, ms: 60000, action: 'Open', run: () => openApp('tasks', id ? { id } : { view: 'today' }) });
      if (got.length > 2) toast(`${got.length} reminders${got.some(late) ? ' came up while you were away' : ''}: ${got.slice(0, 3).map(i => i.title).join(', ')}${got.length > 3 ? ` and ${got.length - 3} more` : ''}`, 'warn', open());
      else got.forEach(i => toast(`${late(i) ? 'Missed: ' : ''}${i.title}, ${when(i)}`, 'warn', open(i.id)));
      refreshers.forEach(f => f());
    } catch (e) { console.warn('Reminders:', e.message); } finally { asking = false; }
  };
  setInterval(look, 15000); document.addEventListener('visibilitychange', look); link.on(s => s === 'online' && look()); look();
}
const refreshers = new Set();

const RANK = { high: 0, normal: 1, low: 2 }, PRI = [['high', 'High'], ['normal', 'Normal'], ['low', 'Low']];
const VIEWS = [['today', 'Today', 'sun'], ['upcoming', 'Upcoming', 'fwd'], ['calendar', 'Calendar', 'calendar'], ['all', 'All', 'list'], ['finished', 'Finished', 'check']];
const weekStart = () => { try { const l = new Intl.Locale(navigator.language), w = l.getWeekInfo ? l.getWeekInfo() : l.weekInfo; if (w) return w.firstDay % 7 === 0 ? 6 : w.firstDay - 1; } catch { /* older Safari */ } return /-(US|CA|MX|JP|IL|BR|IN|AU)$/.test(navigator.language) ? 6 : 0; };

export async function planner(win, params) {
  let data = { items: [], projects: [], finished: 0 }, view = params.view || 'today', day = iso(), month = day.slice(0, 7), week = params.week === true, flt = { q: '', project: '', tag: '', priority: '', sort: 'due' }, more = 200, reps = [], skip = new Set(), noDay = false;
  const nav = h('nav', { class: 'side', 'aria-label': 'Planner views' }), body = h('div', { class: 'pl-body' }, spinner()), t = h('input', { placeholder: 'Call Sam tomorrow 3pm !high #home', 'aria-label': 'New task', autocomplete: 'off', enterKeyHint: 'done' }), hint = h('div', { class: 'pl-hint', 'aria-live': 'polite' });
  const add = guard(async e => { e.preventDefault(); const r = read(); if (!r.title) return t.focus(); // Cleared first: saving can take a second in iSH, and the next task may be typed (or Add tapped twice) meanwhile.
    const was = t.value; t.value = ''; skip.clear(); noDay = false; preview(); if (!coarse()) t.focus();
    try { await save({ ...r.fields, title: r.title }); } catch (x) { if (!t.value) { t.value = was; preview(); } throw x; }
  });
  const form = h('form', { class: 'taskadd', onsubmit: add }, h('div', { class: 'row nowrap' }, t, btn('Add', add, { class: 'primary' })), hint), page = h('div', { class: 'page' }, form, body);
  fill(win.body, h('div', { class: 'split nav-split' }, nav, page));
  const byId = id => data.items.find(i => i.id === id), project = id => data.projects.find(p => p.id === id);

  // -- quick add with a preview of how it was understood
  function read() { const r = parseQuick(t.value, { today: iso(), projects: data.projects, skip }); if (r.title && !r.fields.due && !noDay) { if (view === 'today') { r.fields.plan = iso(); r.day = 'On today’s plan'; } if (view === 'calendar') { r.fields.due = day; r.day = cap(showDay(day)); } } return r; }
  function preview() {
    if (!t.value.trim()) return fill(hint, h('small', null, 'Add a day, a time, !high, #tag, 30min or “every monday”.')); const r = read();
    fill(hint, h('b', null, r.title || 'No title yet'), r.parts.map(p => h('span', { class: 'pl-chip' }, p.label, p.text && ibtn('close', `Keep “${p.text}” as text`, () => { skip.add(p.text.toLowerCase()); preview(); t.focus(); }, { size: 13 }))), r.day && h('span', { class: 'pl-chip' }, r.day, ibtn('close', 'No day', () => { noDay = true; preview(); t.focus(); }, { size: 13 })));
  }
  t.addEventListener('input', () => { if (!t.value) { skip.clear(); noDay = false; } preview(); });

  // -- talking to iSH
  let turn = 0; const load = async () => { const me = ++turn, r = await get('/api/planner', { today: iso() }); if (me !== turn || win.closed) return; data = r; if (view === 'calendar') await loadRepeats(); draw(); };
  const save = async b => { const r = await post('/api/planner/save', { ...b, today: iso(), now: localNow() }); await load(); return r; };
  const finish = guard(async (i, done, box) => { if (box) box.disabled = true; try { const r = await post('/api/planner/done', { id: i.id, done, today: iso() }); if (r.next) toast(`Done. Next one ${showDay(r.next.due)}`, '', { action: 'Undo', run: guard(async () => { await post('/api/planner/done', { id: i.id, done: false, today: iso() }); await load(); }) }); } finally { await load(); } });
  const remove = guard(async i => { const r = await post('/api/planner/delete', { id: i.id }); await load(); toast('Task deleted', '', { action: 'Undo', run: guard(async () => { await post('/api/planner/undelete', { undo: r.undo }); await load(); }) }); });
  const setPlan = async (order, off = []) => { await post('/api/planner/plan', { date: iso(), order, remove: off }); await load(); };

  // -- one task
  const late = i => !i.done && i.due && (i.due < iso() || (i.due === iso() && i.time && i.time < localNow().slice(11)));
  function meta(i, hideDay) {
    const p = project(i.project), n = i.items.filter(x => x.done).length, w = i.due && !hideDay ? (i.due < iso() && !i.done ? 'was due ' : 'due ') + showDay(i.due) : '';
    const s = [i.done && i.doneOn && !hideDay && 'finished ' + showDay(i.doneOn), !i.done && w, i.dueText && 'due ' + i.dueText, i.time && showTime(i.time), i.minutes > 0 && showMin(i.minutes), p && p.name, i.items.length > 0 && `${n} of ${i.items.length} steps`, i.repeat && showRepeat(i.repeat), ...i.tags.map(x => '#' + x)].filter(Boolean).join(', ');
    return s && h('small', { class: late(i) ? 'warn' : '' }, s[0].toUpperCase() + s.slice(1));
  }
  function row(i, o = {}) {
    const el = h('div', { class: 'pitem task' + (i.done ? ' done' : ''), data: { id: i.id } }, o.drag && h('span', { class: 'pl-grab', 'aria-hidden': true }, icon('drag', 18)), h('label', { class: 'pl-tick' }, h('input', { type: 'checkbox', checked: i.done, 'aria-label': 'Done: ' + i.title, onchange: e => finish(i, e.target.checked, e.target) })),
      h('button', { type: 'button', class: 'grow pl-t', 'aria-label': 'Edit: ' + i.title, onclick: () => edit(i) }, h('b', null, i.priority === 'high' && h('i', { class: 'pl-hi', title: 'High priority' }), i.title), meta(i, o.hideDay)), o.extra, ibtn('more', 'Task menu', e => menu(e.currentTarget, taskMenu(i, o))));
    onContext(el, at => menu(at, taskMenu(i, o))); if (o.drag) dragging(el, i); return el;
  }
  const inPlan = i => i.plan === iso() || (!i.plan && i.due === iso());
  const taskMenu = (i, o) => { const ids = o.order || [], k = ids.indexOf(i.id), swap = n => guard(() => { const a = ids.slice(); a.splice(k, 1); a.splice(k + n, 0, i.id); return setPlan(a); })(); return [{ label: 'Edit', icon: 'docs', run: () => edit(i) }, !i.done && k >= 0 && { label: 'Move up', icon: 'up', disabled: k < 1, run: () => swap(-1) }, !i.done && k >= 0 && { label: 'Move down', icon: 'down', disabled: k > ids.length - 2, run: () => swap(1) },
    !i.done && (i.plan === iso() ? { label: 'Take off today’s plan', icon: 'min', run: guard(() => setPlan([], [i.id])) } : { label: 'Plan for today', icon: 'sun', run: guard(() => setPlan([...planned().map(x => x.id).filter(x => x !== i.id), i.id])) }),
    ...(i.done ? [] : [['Due today', iso()], ['Due tomorrow', addDays(iso(), 1)], ['Due next week', addDays(iso(), 7 - weekday(iso()))]].filter(x => x[1] !== i.due).map(([l, v]) => ({ label: l, icon: 'calendar', run: guard(() => save({ id: i.id, due: v })) }))), '-', ...PRI.map(([v, l]) => ({ label: l + ' priority', icon: 'flag', on: i.priority === v, run: guard(() => save({ id: i.id, priority: v })) })), '-', { label: 'Delete', icon: 'trash', danger: true, run: () => remove(i) }]; };

  async function edit(i) {
    const f = { title: h('input', { value: i.title }), notes: h('textarea', { rows: 3, value: i.notes, style: { fontFamily: 'var(--sans)', fontSize: '15px' } }), due: h('input', { type: 'date', value: i.due }), time: h('input', { type: 'time', value: i.time }), priority: select(PRI, i.priority), project: select([['', 'None'], ...data.projects.map(p => [p.id, p.name])], i.project ?? ''), tags: h('input', { value: i.tags.join(' '), placeholder: 'home errands', autocapitalize: 'off', autocomplete: 'off' }), minutes: h('input', { type: 'number', min: 0, inputMode: 'numeric', value: i.minutes || '', placeholder: 'Minutes' }),
      remind: select([[0, 'At the time'], [10, '10 minutes before'], [30, '30 minutes before'], [60, '1 hour before'], [1440, '1 day before'], [-1, 'No reminder']].concat([0, 10, 30, 60, 1440, -1].includes(i.remind) ? [] : [[i.remind, showMin(i.remind) + ' before']]), i.remind) };
    const kinds = [['', 'Never'], ['daily', 'Every day'], ['weekdays', 'Every weekday'], ['weekly', 'Every week on'], ['monthly', 'Every month on day'], ['every', 'Every few days'], ['yearly', 'Every year']], r = i.repeat || {}, days = new Set(r.days || [weekday(i.due || iso())]), num = h('input', { type: 'number', inputMode: 'numeric', min: 1 }), extra = h('div');
    const kind = select(kinds, r.kind || '', () => drawKind()), first = weekStart(), drawKind = () => { const k = kind.value, base = D(f.due.value || iso()); if (k === 'monthly') num.value = r.day || base.getDate(); if (k === 'every') num.value = r.n || 3;
      fill(extra, k === 'weekly' ? h('div', { class: 'pl-days', role: 'group', 'aria-label': 'Days' }, Array.from({ length: 7 }, (_, n) => (n + first) % 7).map(n => h('button', { type: 'button', class: 'chip' + (days.has(n) ? ' on' : ''), 'aria-pressed': days.has(n), 'aria-label': dayName(n), onclick: () => { days.has(n) ? days.delete(n) : days.add(n); drawKind(); } }, dayName(n, 'short').slice(0, 2)))) : k === 'monthly' ? field('Day of the month', num, 'In shorter months it falls on the last day.') : k === 'every' ? field('Days between', num) : null); }; drawKind();
    const rule = () => { const k = kind.value, n = +num.value, base = D(f.due.value || iso()); if (!k) return null; if (k === 'weekly') { if (!days.size) throw Error('Choose at least one day of the week.'); return { kind: k, days: [...days].sort() }; } if (k === 'monthly') { if (!(n >= 1 && n <= 31)) throw Error('Choose a day from 1 to 31.'); return { kind: k, day: n }; } if (k === 'every') { if (!(n >= 1 && n <= 3650)) throw Error('Choose 1 day or more.'); return { kind: k, n }; } if (k === 'yearly') return r.kind === 'yearly' && f.due.value === i.due ? r : { kind: k, month: base.getMonth() + 1, day: base.getDate() }; return { kind: k }; };
    let steps = i.items.map(x => ({ ...x })); const list = h('div', { class: 'pl-steps' }), step = h('input', { placeholder: 'Add a step', 'aria-label': 'Add a step', enterKeyHint: 'done', onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); push(); } } }), push = () => { const v = step.value.trim(); if (!v) return; steps.push({ title: v, done: false }); step.value = ''; drawSteps(); step.focus(); };
    const drawSteps = () => fill(list, steps.map((x, n) => h('div', { class: 'row nowrap' }, h('label', { class: 'pl-tick' }, h('input', { type: 'checkbox', checked: x.done, 'aria-label': 'Step done: ' + x.title, onchange: e => { x.done = e.target.checked; } })), h('input', { value: x.title, 'aria-label': 'Step ' + (n + 1), oninput: e => { x.title = e.target.value; } }), ibtn('close', 'Remove step', () => { steps.splice(n, 1); drawSteps(); }, { size: 16 }))), h('div', { class: 'row nowrap' }, step, btn('Add step', push))); drawSteps();
    const r2 = await dialog({ title: 'Edit task', wide: true, body: [field('Task', f.title), h('div', { class: 'pl-form' }, field('Due', f.due), field('Time', f.time), field('Priority', f.priority), field('Reminder', f.remind), field('Project', f.project), field('Estimate', f.minutes), field('Tags', f.tags), field('Repeats', kind)), extra, h('div', { class: 'field' }, h('span', null, 'Steps'), list), field('Notes', f.notes), h('p', { class: 'dim' }, 'Reminders appear while POCKET OS is open in Safari.')],
      actions: [{ label: 'Delete', value: 'delete' }, { label: 'Cancel' }, { label: 'Save', class: 'primary', run: async () => {
        push(); const v = { title: f.title.value.trim(), notes: f.notes.value, due: f.due.value, time: f.time.value, priority: f.priority.value, project: f.project.value ? +f.project.value : null, tags: f.tags.value.split(/[\s,]+/).map(x => x.replace(/^#+/, '')).filter(Boolean), minutes: Math.round(+f.minutes.value || 0), remind: +f.remind.value, repeat: rule(), items: steps.filter(x => x.title.trim()).map(x => ({ title: x.title.trim(), done: x.done })) };
        if (!v.title) throw Error('Enter a task first.'); if (v.time && !v.due) v.due = iso(); if (v.repeat && !v.due) v.due = firstDay(v.repeat, iso());
        const was = { ...i, items: i.items.map(x => ({ title: x.title, done: x.done })) }, ch = Object.fromEntries(Object.entries(v).filter(([k, x]) => JSON.stringify(x) !== JSON.stringify(was[k] ?? null))); if (Object.keys(ch).length) await save({ ...ch, id: i.id }); return true; } }] });
    if (r2 === 'delete') remove(i);
  }

  // -- drag by the handle: into the plan, within it, or out of it
  function dragging(el, i) {
    const g = el.querySelector('.pl-grab'), mark = h('div', { class: 'pl-line' }); let s = null;
    g.addEventListener('pointerdown', e => { if (e.button) return; e.preventDefault(); e.stopPropagation(); g.setPointerCapture(e.pointerId); s = { y: e.clientY, x: e.clientX, top: page.scrollTop, zone: null }; el.classList.add('drag'); });
    g.addEventListener('pointermove', e => { if (!s) return; const pr = page.getBoundingClientRect(); if (e.clientY < pr.top + 40) page.scrollTop -= 10; else if (e.clientY > pr.bottom - 40) page.scrollTop += 10;
      el.style.transform = `translate(${e.clientX - s.x}px,${e.clientY - s.y + page.scrollTop - s.top}px)`; mark.remove(); s.zone = null;
      for (const z of body.querySelectorAll('[data-zone]')) { const r = z.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) continue; s.zone = z.dataset.zone; if (s.zone === 'plan') { const rows = [...z.querySelectorAll('.task:not(.done):not(.drag)')], b = rows.find(x => { const q = x.getBoundingClientRect(); return e.clientY < q.top + q.height / 2; }); s.before = b ? +b.dataset.id : null; const list = z.querySelector('.plist') || z; b ? b.before(mark) : rows.length ? rows[rows.length - 1].after(mark) : list.prepend(mark); } } });
    const end = ok => () => { if (!s) return; const { zone, before } = s; s = null; mark.remove(); el.classList.remove('drag'); el.style.transform = ''; if (!ok || !zone) return;
      const ids = planned().map(x => x.id), now = ids.join(); if (zone === 'plan') { const a = ids.filter(x => x !== i.id), k = before == null ? a.length : a.indexOf(before); a.splice(k, 0, i.id); if (a.join() !== now) guard(setPlan)(a); } else if (i.plan === iso()) guard(setPlan)([], [i.id]); };
    g.addEventListener('pointerup', end(true)); g.addEventListener('pointercancel', end(false)); g.addEventListener('touchstart', e => { e.held = true; }, { passive: true });
  }

  // -- views
  const order = (a, b) => (a.due || '9').localeCompare(b.due || '9') || (a.time || '99').localeCompare(b.time || '99') || RANK[a.priority] - RANK[b.priority] || a.id - b.id;
  const planned = () => data.items.filter(i => !i.done && inPlan(i)).sort((a, b) => (a.plan ? 0 : 1) - (b.plan ? 0 : 1) || a.pos - b.pos || order(a, b));
  const meter = (n, all) => h('i', { class: 'meter', role: 'img', 'aria-label': `${n} of ${all} done` }, h('i', { style: { width: (all ? Math.round(n / all * 100) : 0) + '%' } }));
  const group = (title, list, o) => list.length > 0 && h('section', null, h('h3', { class: 'pl-h' }, title), h('div', { class: 'plist tight' }, list.map(i => row(i, o))));
  const today = () => {
    const n = iso(), plan = planned(), ids = plan.map(i => i.id), done = data.items.filter(i => i.done && i.doneOn === n), open = data.items.filter(i => !i.done && !inPlan(i)).sort(order), left = plan.reduce((a, i) => a + i.minutes, 0);
    const up = i => ibtn('sun', 'Plan for today', guard(() => setPlan([...ids, i.id]))), pool = (l, list, max = 30) => list.length > 0 && h('section', null, h('h3', { class: 'pl-h' }, l), h('div', { class: 'plist tight' }, list.slice(0, max).map(i => row(i, { drag: true, extra: up(i) }))), list.length > max && h('p', { class: 'dim' }, `${list.length - max} more under All.`));
    const old = open.filter(i => i.due && i.due < n), rest = open.filter(i => i.plan && i.plan < n && !old.includes(i)), soon = open.filter(i => i.due > n && i.due <= addDays(n, 7) && !rest.includes(i)), free = open.filter(i => !i.due && !rest.includes(i) && !(i.plan > n));
    return [h('div', { class: 'pl-top' }, h('h2', null, new Date().toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' })), h('p', { class: 'dim' }, plan.length + done.length ? `${done.length} of ${plan.length + done.length} done${left ? `, about ${showMin(left)} left` : ''}` : 'Nothing planned yet'), meter(done.length, plan.length + done.length)),
      h('div', { class: 'pl-cols' }, h('div', { data: { zone: 'plan' } }, h('h3', { class: 'pl-h' }, 'Today’s plan'), h('div', { class: 'plist tight' }, plan.map(i => row(i, { drag: true, order: ids })), !plan.length && h('p', { class: 'dim pl-empty' }, done.length ? 'Everything on today’s plan is done.' : 'Tap the sun next to a task, or drag it here by its dots.'), done.map(i => row(i)))),
        h('div', { data: { zone: 'pool' } }, pool('Overdue', old), pool('Left from earlier plans', rest), pool('Next 7 days', soon), pool('No date', free), !old.length && !rest.length && !soon.length && !free.length && h('p', { class: 'dim pl-empty' }, 'Nothing else is waiting.')))];
  };
  const upcoming = () => {
    const n = iso(), open = data.items.filter(i => !i.done && i.due).sort(order), late = open.filter(i => i.due < n), days = [...new Set(open.filter(i => i.due >= n).map(i => i.due))];
    return open.length ? [group('Overdue', late), days.map(d => group(cap(showDay(d)) + (Math.abs(span(n, d)) < 7 ? ', ' + D(d).toLocaleDateString([], { month: 'short', day: 'numeric' }) : ', ' + D(d).toLocaleDateString([], { weekday: 'long' })), open.filter(i => i.due === d), { hideDay: true }))] : empty('calendar', 'Nothing has a date yet', 'Type a task with a day above, such as “Dentist friday 10:30”.');
  };
  const range = () => { const first = weekStart(), back = s => addDays(s, -((weekday(s) - first + 7) % 7)); if (week) { const a = back(day); return Array.from({ length: 7 }, (_, i) => addDays(a, i)); } const a = back(month + '-01'), last = monthDay(+month.slice(0, 4), +month.slice(5) - 1, 31), n = Math.ceil((span(a, last) + 1) / 7) * 7; return Array.from({ length: n }, (_, i) => addDays(a, i)); };
  const loadRepeats = async () => { const r = range(); reps = (await get('/api/planner/repeats', { from: r[0], to: r[r.length - 1] })).items; };
  const go = guard(async () => { month = day.slice(0, 7); await loadRepeats(); draw(); saveSession(); });
  const calendar = () => {
    const n = iso(), cells = range(), on = d => data.items.filter(i => (i.done ? i.due === d && i.doneOn : i.due === d || (i.plan === d && !i.due))).sort((a, b) => a.done - b.done || order(a, b)), ghost = d => reps.filter(x => x.date === d).map(x => byId(x.id)).filter(Boolean);
    const step = k => { if (week) day = addDays(day, k * 7); else { const [y, m] = month.split('-').map(Number); day = monthDay(y, m - 1 + k, month === n.slice(0, 7) ? 1 : +day.slice(8)); if (day.slice(0, 7) === n.slice(0, 7)) day = n; } go(); };
    const mid = week ? `${D(cells[0]).toLocaleDateString([], { month: 'short', day: 'numeric' })} to ${D(cells[6]).toLocaleDateString([], { month: 'short', day: 'numeric' })}` : D(month + '-01').toLocaleDateString([], { month: 'long', year: 'numeric' });
    const cell = d => { const T = on(d), G = ghost(d), open = T.filter(i => !i.done).length + G.length; return h('button', { type: 'button', class: 'pl-c' + (d === day ? ' on' : '') + (d === n ? ' now' : '') + (!week && d.slice(0, 7) !== month ? ' out' : ''), 'aria-pressed': d === day, 'aria-label': D(d).toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }) + (open ? `, ${open} task${open === 1 ? '' : 's'}` : ''), data: { day: d }, onclick: () => { day = d; if (!week && d.slice(0, 7) !== month) return go(); draw(); saveSession(); } }, h('span', { class: 'pl-n' }, week && h('em', null, dayName(weekday(d), 'short')), +d.slice(8)), h('span', { class: 'pl-ev' }, T.slice(0, week ? 8 : 3).map(i => h('i', { class: (i.done ? 'done ' : '') + i.priority }, i.time && week ? showTime(i.time) + ' ' + i.title : i.title)), G.slice(0, week ? 8 : Math.max(0, 3 - T.length)).map(i => h('i', { class: 'ghost' }, i.title)), T.length + G.length > (week ? 8 : 3) && h('small', null, `${T.length + G.length - (week ? 8 : 3)} more`))); };
    const T = on(day), G = ghost(day);
    return h('div', { class: 'pl-cal' + (week ? ' week' : '') }, h('div', null, h('div', { class: 'pl-cb' }, h('h2', null, mid), ibtn('back', week ? 'Previous week' : 'Previous month', () => step(-1)), btn('Today', () => { day = iso(); go(); }, { class: 'quiet' }), ibtn('fwd', week ? 'Next week' : 'Next month', () => step(1)), h('div', { class: 'seg' }, [[false, 'Month'], [true, 'Week']].map(([v, l]) => h('button', { type: 'button', class: week === v ? 'on' : '', 'aria-pressed': week === v, onclick: () => { week = v; go(); } }, l)))),
      !week && h('div', { class: 'pl-w', 'aria-hidden': true }, cells.slice(0, 7).map(d => h('span', null, dayName(weekday(d), 'short')))), h('div', { class: 'pl-g' }, cells.map(cell))),
      h('div', { class: 'pl-day' }, h('h3', { class: 'pl-h' }, D(day).toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' })), h('div', { class: 'plist tight' }, T.map(i => row(i, { hideDay: true })), G.map(i => h('div', { class: 'pitem pl-later' }, icon('repeat', 18), h('span', { class: 'grow' }, h('b', null, i.title), h('small', null, 'Repeats, ' + showRepeat(i.repeat)))))), !T.length && !G.length && h('p', { class: 'dim' }, 'Nothing on this day. Type a task above to add it here.')));
  };
  const all = () => {
    const tags = [...new Set(data.items.flatMap(i => i.tags))].sort(), out = h('div'), P = data.projects.filter(p => p.open + p.done), more$ = () => {
      const q = flt.q.toLowerCase(), S = { due: order, priority: (a, b) => RANK[a.priority] - RANK[b.priority] || order(a, b), title: (a, b) => a.title.localeCompare(b.title), added: (a, b) => b.id - a.id }[flt.sort], L = data.items.filter(i => !i.done && (!q || (i.title + ' ' + i.notes + ' ' + i.items.map(x => x.title).join(' ')).toLowerCase().includes(q)) && (!flt.project || String(i.project) === flt.project) && (!flt.tag || i.tags.includes(flt.tag)) && (!flt.priority || i.priority === flt.priority)).sort(S);
      const filtered = q || flt.project || flt.tag || flt.priority;
      fill(out, L.length ? h('div', { class: 'plist tight' }, L.slice(0, more).map(i => row(i))) : filtered ? h('p', { class: 'dim' }, 'No open tasks match these filters.') : h('p', { class: 'dim' }, data.finished ? 'Everything is done.' : 'No tasks yet.'), L.length > more && btn(`Show more (${L.length - more})`, () => { more += 300; more$(); }, { class: 'quiet' }), filtered && btn('Clear filters', () => { Object.assign(flt, { q: '', project: '', tag: '', priority: '' }); draw(); }, { class: 'quiet' }), data.hidden > 0 && h('p', { class: 'dim' }, `${data.hidden} older open tasks are not shown.`)); };
    const sel = (k, l, o) => { const s = select(o, flt[k], v => { flt[k] = v; more = 200; more$(); }); s.setAttribute('aria-label', l); return s; }; more$();
    return [P.length > 0 && h('div', { class: 'pl-proj' }, P.slice(0, 12).map(p => h('button', { type: 'button', class: flt.project === String(p.id) ? 'on' : '', 'aria-pressed': flt.project === String(p.id), onclick: () => { flt.project = flt.project === String(p.id) ? '' : String(p.id); draw(); } }, h('b', null, p.name), h('small', null, `${p.done} of ${p.open + p.done} done`), meter(p.done, p.open + p.done)))),
      h('div', { class: 'pl-flt' }, h('input', { type: 'search', placeholder: 'Find a task', 'aria-label': 'Find a task', value: flt.q, oninput: debounce(e => { flt.q = e.target.value.trim(); more$(); }, 200) }), sel('project', 'Project', [['', 'Any project'], ...data.projects.map(p => [String(p.id), p.name])]), sel('tag', 'Tag', [['', 'Any tag'], ...tags.map(x => [x, '#' + x])]), sel('priority', 'Priority', [['', 'Any priority'], ...PRI]), sel('sort', 'Sort by', [['due', 'By date'], ['priority', 'By priority'], ['title', 'By name'], ['added', 'Newest first']])), out];
  };
  const finished = () => { const L = data.items.filter(i => i.done), days = [...new Set(L.map(i => i.doneOn))]; return L.length ? [days.map(d => group(d ? cap(showDay(d)) : 'Earlier', L.filter(i => i.doneOn === d), { hideDay: true })), data.finished > L.length && h('p', { class: 'dim' }, `The ${L.length} most recent of ${data.finished} finished tasks.`)] : empty('check', 'Nothing finished yet', 'Tasks you tick off are kept here.'); };
  const DRAW = { today, upcoming, calendar, all, finished }; if (!DRAW[view]) view = 'today';
  function draw() {
    const y = page.scrollTop, f = document.activeElement, keep = f && body.contains(f) && f.getAttribute('aria-label');
    fill(nav, VIEWS.map(([k, l, ic]) => { const n = k === 'today' ? planned().length : 0; return h('button', { type: 'button', class: k === view ? 'on' : '', 'aria-current': k === view ? 'page' : null, onclick: () => show(k) }, icon(ic, 18), h('span', null, l), n > 0 && h('small', null, n)); }));
    form.hidden = view === 'finished'; fill(body, DRAW[view]()); page.scrollTop = y; preview();
    if (keep) { const e = [...body.querySelectorAll('[aria-label]')].find(x => x.getAttribute('aria-label') === keep); e && e.focus({ preventScroll: true }); }
  }
  const show = guard(async k => { view = k; page.scrollTop = 0; if (k === 'calendar') await loadRepeats(); draw(); nav.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); saveSession(); });

  win.save = () => ({ view, week }); win.onfocus = () => t.focus(); win.tab = n => show(VIEWS[(VIEWS.findIndex(v => v[0] === view) + n + VIEWS.length) % VIEWS.length][0]);
  win.receive = guard(async p => { await load(); if (p.view && DRAW[p.view]) await show(p.view); if (p.add) { t.value = p.add; preview(); t.focus(); } if (p.id) { const i = byId(p.id); i ? edit(i) : toast('That task is no longer open.'); } });
  let last = Date.now(), lastDay = iso(); const back = () => { if (document.hidden || link.state !== 'online' || win.closed || document.querySelector('dialog[open]')) return; if (Date.now() - last > 20000 || lastDay !== iso()) { last = Date.now(); if (day === lastDay) day = iso(); lastDay = iso(); load().catch(() => {}); } };
  document.addEventListener('visibilitychange', back); win.el.addEventListener('focusin', back); const every = setInterval(back, 60000), again = () => load().catch(() => {}); refreshers.add(again);
  win.cleanup.push(() => { document.removeEventListener('visibilitychange', back); clearInterval(every); refreshers.delete(again); });
  preview(); await load(); startReminders(); if (params.id || params.add) win.receive({ id: params.id, add: params.add });
}
