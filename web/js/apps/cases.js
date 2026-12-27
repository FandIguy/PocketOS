import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, dialog, field, select, size, ago, copyText, empty, spinner } from '../ui.js';
import { get, post, rawUrl, download } from '../api.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder } from './files.js';
import { inp, area, dim, table, finding, chip, newCase, when, utc } from '../lab/common.js';

const STATUS = { open: ['Open', 'ok'], paused: ['Paused', 'warn'], closed: ['Closed', ''], archived: ['Archived', ''] };
const TABS = [['all', 'Overview'], ['event', 'Timeline'], ['indicator', 'Indicators'], ['evidence', 'Evidence'], ['note', 'Notes'], ['result', 'Tool results'], ['log', 'Activity']];
const ICON = { note: 'docs', indicator: 'flag', evidence: 'lock', event: 'clock', result: 'shield' };
const TYPE = { ip: 'IP address', url: 'Web address', email: 'Email address', hash: 'File hash', domain: 'Domain' };
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
// Minutes ahead of UTC at a local time in a zone. iSH has no time zone data, so the browser works it out.
export function offsetAt(local, tz) {
  const want = Date.parse(local + 'Z'), at = t => { const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' }).formatToParts(t).map(x => [x.type, +x.value])); return (Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - t) / 60000; };
  const a = at(want); return Math.round(at(want - a * 60000));
}
const localNow = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };

export async function cases(win, params) {
  let cur = params.id || null, tab = 'all', data = null, state = null, filter = 'active';
  const page = h('div', { class: 'page cases' }); fill(win.body, page, spinner());
  const origin = e => chip(e.origin === 'tool' ? `Collected by ${e.tool}` : 'Entered by you', e.origin === 'tool' ? 'tool' : '');

  async function list() {
    cur = data = null; win.title('Investigations'); saveSession();
    const { items } = await get('/api/cases'); if (win.closed) return; win.body.querySelector('.loading')?.remove();
    const show = items.filter(c => filter === 'all' || (filter === 'archived') === (c.status === 'archived')), old = items.some(c => c.status === 'archived');
    const add = guard(async () => { const c = await newCase(); if (c) open(c.id); });
    if (!items.length) return fill(page, empty('cases', 'No cases yet', 'A case keeps your notes, evidence, addresses and tool results for one question together, and turns them into a report.', btn('New case', add, { icon: 'plus', class: 'primary' })));
    fill(page, h('div', { class: 'page-h' }, h('h2', null, 'Investigations'), h('div', { class: 'row' }, old && select([['active', 'Current'], ['archived', 'Archived'], ['all', 'All']], filter, v => { filter = v; list().catch(fail); }), btn('New case', add, { icon: 'plus', class: 'primary' }))),
      h('div', { class: 'plist' }, show.map(c => { const n = Object.values(c.counts).reduce((a, x) => a + x, 0); return h('button', { type: 'button', class: 'pitem', onclick: () => open(c.id) }, h('span', { class: 'grow' }, h('b', null, c.title), h('small', null, `${n} entr${n === 1 ? 'y' : 'ies'}, changed ${ago(c.updated_at)}${c.tags ? '. ' + c.tags : ''}`)), chip(...STATUS[c.status])); })), !show.length && dim('No cases here.'));
  }
  const open = guard(async (id, t) => { cur = id; tab = t || 'all'; state = null; await load(); });
  async function load() { let d; try { d = await get('/api/cases/get', { id: cur }); } catch (e) { if (e.code === 'not_found') { toast(e.message, 'bad'); return list(); } throw e; } if (win.closed) return; win.body.querySelector('.loading')?.remove(); data = d; draw(); saveSession(); }

  // -- entries
  const head = e => { const d = e.data; return e.kind === 'event' ? when(d.utc) : e.kind === 'note' ? 'Note' : d.title || d.value || d.name; };
  const lines = (kind, d) => kind === 'event' ? `${d.local.replace('T', ' ')} ${d.zone}\n${d.text}` : kind === 'indicator' ? d.value + (d.note ? '\n' + d.note : '') : kind === 'note' ? d.text : d.note || '(no remark)';
  function card(e) {
    const d = e.data, ok = state && state[e.id];
    return h('article', { class: 'entry ' + e.origin + (e.withdrawn ? ' gone' : '') }, h('header', null, icon(ICON[e.kind], 18), h('b', { class: 'grow val' + (e.kind === 'indicator' ? ' mono' : '') }, head(e)), ibtn('more', 'Entry menu', ev => menu(ev.currentTarget, items(e)), { size: 17 })),
      h('div', { class: 'row meta-r' }, origin(e), h('small', null, `recorded ${when(e.created_at)}`), e.edited && h('small', null, e.withdrawn ? '' : 'corrected'), e.withdrawn && chip('Withdrawn', 'bad')),
      e.kind === 'event' && h('small', { class: 'val' }, `Entered as ${d.local.replace('T', ' ')}, ${d.zone}. ${utc(d.utc)}`), e.kind === 'indicator' && h('small', null, TYPE[d.type] + (d.detail ? `, ${d.detail}` : '')),
      e.kind === 'evidence' && h('div', { class: 'val small' }, h('div', null, `From ${d.original}`), h('div', null, `${size(d.size)}, changed ${when(d.mtime)}, copied ${when(d.copied_at)}`), h('div', { class: 'mono' }, `SHA-256 ${d.sha256}`), d.changed_during && h('div', { class: 'warn' }, 'The original changed while it was being copied.')),
      ok && finding(ok.state === 'ok' ? 'ok' : 'bad', { ok: 'Unchanged since it was collected', changed: 'The copy was changed', missing: 'The copy is missing', unreadable: 'The copy cannot be read' }[ok.state], ok.state === 'changed' && h('span', { class: 'mono' }, 'Now ' + ok.found)),
      d.text && (e.kind === 'result' ? h('pre', { class: 'log short-log' }, d.text) : h('p', { class: 'val pre' }, d.text)), d.note && h('p', { class: 'val pre' }, e.kind === 'indicator' ? d.note : `Your remark: ${d.note}`),
      e.history.length > 0 && h('details', null, h('summary', null, `${e.history.length} earlier version${e.history.length > 1 ? 's' : ''}`), e.history.map(x => h('div', { class: 'old val' }, h('small', null, utc(x.at) + (x.withdrawn ? ', withdrawn' : '')), h('div', { class: 'pre' }, lines(e.kind, x.data)), x.reason && h('small', null, 'Reason: ' + x.reason)))));
  }
  const items = e => [{ label: e.kind === 'evidence' || e.kind === 'result' ? 'Change your remark' : 'Correct', icon: 'docs', run: guard(() => edit(e.kind, e)) }, e.kind === 'indicator' && { label: 'Copy', icon: 'docs', run: () => copyText(e.data.value) }, ...(e.kind === 'indicator' ? look(e.data) : []),
    e.kind === 'evidence' && { label: 'Inspect the copy', icon: 'scan', run: () => openApp('seclab', { tool: 'file', path: data.folder + '/evidence/' + e.data.name }) }, e.kind === 'evidence' && { label: 'Download the copy', icon: 'download', run: () => download(rawUrl(data.folder + '/evidence/' + e.data.name, 1)) },
    e.withdrawn ? { label: 'Reinstate', icon: 'undo', run: guard(async () => { await post('/api/cases/correct', { id: e.id, withdrawn: false }); await load(); }) } : { label: 'Withdraw', icon: 'close', danger: true, run: guard(async () => { const r = area({ rows: 2, placeholder: 'Added by mistake' }); if (await dialog({ title: 'Withdraw this entry?', body: [dim('It stays in the case and in the report, marked as withdrawn.'), field('Reason', r)], onopen: () => r.focus(), actions: [{ label: 'Cancel' }, { label: 'Withdraw', class: 'danger', run: () => post('/api/cases/correct', { id: e.id, withdrawn: true, reason: r.value }) }] })) await load(); }) }].filter(Boolean);
  const look = d => [d.type === 'domain' && ['DNS lookup', 'dns', { name: d.value }], d.type === 'domain' && ['Domain registration', 'domain', { name: d.value }], d.type === 'ip' && ['Find the name (PTR)', 'dns', { name: d.value, type: 'PTR' }], d.type === 'url' && ['Analyse the address', 'url', { url: d.value }]].filter(Boolean).map(([label, tool, p]) => ({ label, icon: 'shield', run: () => openApp('seclab', { tool, ...p }) }));

  async function edit(kind, e) {
    const d = e ? e.data : {}, why = inp({ placeholder: 'Optional' }), note = area({ rows: 3, value: d.note || '' }); let body, make;
    if (kind === 'note') { const t = area({ rows: 8, value: d.text || '' }); body = [field('Note', t)]; make = () => ({ text: t.value }); }
    else if (kind === 'indicator') { const v = inp({ value: d.value || '', placeholder: 'example.com, 203.0.113.9, a hash' }), t = select([['auto', 'Recognise it'], ...Object.entries(TYPE)], 'auto'); body = [field('Indicator', v, 'Safe forms like hxxp and example[.]com are converted.'), field('Type', t), field('Remark', note)]; make = () => ({ value: v.value, type: t.value, note: note.value }); }
    else if (kind === 'event') {
      const at = h('input', { type: 'datetime-local', step: 1, value: (d.local || localNow()).slice(0, 19) }), z = inp({ value: d.zone || zone(), placeholder: 'America/Chicago' }), t = area({ rows: 3, value: d.text || '' }); z.setAttribute('list', 'tz-list');
      body = [field('What happened', t), field('When', at), field('Time zone of that time', z, 'Such as America/Chicago or UTC.'), h('datalist', { id: 'tz-list' }, ['UTC', ...(Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : [])].map(x => h('option', { value: x })))];
      make = () => { if (!at.value) throw Error('Enter the date and time.'); let o; try { o = offsetAt(at.value.length === 16 ? at.value + ':00' : at.value, z.value.trim()); } catch { throw Error('That time zone is not known. Use a name like America/Chicago or UTC.'); } return { local: at.value, zone: z.value.trim(), offset: o, text: t.value }; };
    } else { body = [field('Your remark', note)]; make = () => ({ note: note.value }); }
    if (e) body.push(field('Reason for the change', why), dim('The earlier version stays in the history.'));
    const T = { note: 'note', indicator: 'indicator', event: 'timeline event', evidence: 'remark', result: 'remark' }[kind];
    const r = await dialog({ title: e ? `Correct ${T}` : `Add ${T}`, body, onopen: x => { const f = x.querySelector('textarea,input'); f && f.focus(); }, actions: [{ label: 'Cancel' }, { label: e ? 'Save correction' : 'Add', class: 'primary', run: () => e ? post('/api/cases/correct', { id: e.id, data: make(), reason: why.value }) : post('/api/cases/add', { case: cur, kind, data: make() }) }] });
    if (r && r.id) { if (!e && tab !== 'all') tab = kind; await load(); }
  }
  const evidence = guard(async () => { const p = await chooseFolder('Choose a file to copy into the case', '~', { files: true }); if (!p) return; const n = area({ rows: 3, placeholder: 'Where did it come from?' }); const r = await dialog({ title: 'Add evidence', body: [h('p', { class: 'mono val' }, p), dim('A copy goes into the case folder. Its SHA-256, original place and time are recorded, and the copy is set to read-only. The original stays untouched.'), field('Your remark', n)], actions: [{ label: 'Cancel' }, { label: 'Copy into the case', class: 'primary', run: () => post('/api/cases/evidence', { case: cur, path: p, note: n.value }) }] }); if (r && r.id) { tab = tab === 'all' ? 'all' : 'evidence'; toast('Copied and recorded', 'good'); await load(); } });
  const verify = guard(async () => { const r = await post('/api/cases/verify', { id: cur }); state = Object.fromEntries(r.items.map(i => [i.id, i])); toast(r.ok ? `All ${r.items.length} files match their recorded SHA-256` : 'Some evidence does not match', r.ok ? 'good' : 'bad'); tab = 'evidence'; await load(); });
  const edits = guard(async () => { const t = inp({ value: data.title }), d = area({ rows: 4, value: data.description }), g = inp({ value: data.tags }), s = select(Object.entries(STATUS).map(([k, v]) => [k, v[0]]), data.status); if (await dialog({ title: 'Edit case', body: [field('Title', t), field('Status', s), field('Description', d), field('Tags', g), dim('Changes are written to the activity list.')], actions: [{ label: 'Cancel' }, { label: 'Save', class: 'primary', run: () => post('/api/cases/update', { id: cur, title: t.value, status: s.value, description: d.value, tags: g.value }) }] })) await load(); });
  const exportAs = f => guard(async () => { const r = await post('/api/cases/export', { id: cur, format: f }); toast(r.problems.length ? `Saved ${r.name}, but some evidence does not match its record` : `Saved ${r.name}`, r.problems.length ? 'warn' : 'good'); tab = 'all'; await load(); });
  const addMenu = e => menu(e.currentTarget, [{ label: 'Note', icon: ICON.note, run: guard(() => edit('note')) }, { label: 'Indicator', icon: ICON.indicator, run: guard(() => edit('indicator')) }, { label: 'Timeline event', icon: ICON.event, run: guard(() => edit('event')) }, { label: 'Evidence file', icon: ICON.evidence, run: evidence }, { label: 'Result from Security Lab', icon: ICON.result, run: () => openApp('seclab') }]);

  function draw() {
    const c = data, by = k => c.entries.filter(e => e.kind === k), n = k => by(k).length, y = page.scrollTop; win.title(c.title);
    const tabs = h('div', { class: 'tabs ctabs', role: 'tablist' }, TABS.map(([k, l]) => h('button', { type: 'button', role: 'tab', 'aria-selected': k === tab, class: 'tab' + (k === tab ? ' on' : ''), onclick: () => { tab = k; draw(); page.scrollTop = 0; } }, h('span', { class: 'tab-l' }, l, k !== 'all' && k !== 'log' && n(k) > 0 && h('small', null, n(k))))));
    const intro = { event: ['clock', 'No events yet', 'Add what happened and when. Times are kept as you give them and in UTC.', ['Add event', () => edit('event')]], indicator: ['flag', 'No indicators yet', 'Domains, addresses, links, email addresses and file hashes that belong to this case.', ['Add indicator', () => edit('indicator')]], evidence: ['lock', 'No evidence yet', 'Files are copied, fingerprinted and set to read-only.', ['Add file', evidence]], note: ['docs', 'No notes yet', 'What you saw, what you think, and what to check next.', ['Add note', () => edit('note')]], result: ['shield', 'No tool results yet', 'Security Lab results have an “Add to case” button.', ['Open Security Lab', () => openApp('seclab')]] }[tab];
    let main;
    if (tab === 'all') main = [c.description ? h('p', { class: 'val pre' }, c.description) : dim('No description yet.'), table([['Folder', c.folder], ['Opened', when(c.created_at)], c.tags && ['Tags', c.tags]]), h('div', { class: 'acts' }, [['Report to print', 'html', 'docs'], ['Report as Markdown', 'md', 'docs'], ['ZIP of everything', 'zip', 'packages']].map(([l, f, ic]) => h('button', { type: 'button', class: 'act', onclick: exportAs(f) }, icon(ic, 21), l)), h('button', { type: 'button', class: 'act', onclick: verify, disabled: !n('evidence') }, icon('check', 21), 'Verify integrity')),
      c.exports.length > 0 && [h('h3', { class: 'gap' }, 'Exports'), h('div', { class: 'plist tight' }, c.exports.map(x => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, h('b', { class: 'fn' }, x.name), h('small', null, `${size(x.size)}, ${ago(x.at)}`)), /html$/.test(x.name) ? btn('Open', () => window.open(`/api/cases/view?id=${c.id}&name=${encodeURIComponent(x.name)}`, '_blank', 'noopener')) : /md$/.test(x.name) && btn('Open', () => openApp('docs', { path: x.path })), ibtn('download', 'Download ' + x.name, () => download(rawUrl(x.path, 1))))))],
      h('h3', { class: 'gap' }, 'Latest entries'), c.entries.length ? c.entries.slice(-5).reverse().map(card) : dim('Nothing yet. Use Add to start.')];
    else if (tab === 'log') main = h('div', { class: 'plist tight' }, c.log.map(l => h('div', { class: 'ev' }, h('span', { class: 'grow val' }, l.text), h('small', { class: 'nw' }, when(l.at)))));
    else { let l = by(tab); if (tab === 'event') l = l.slice().sort((a, b) => a.data.utc - b.data.utc); main = l.length ? [tab === 'evidence' && [h('div', { class: 'row' }, btn('Verify integrity', verify, { icon: 'check' })), dim('Read-only guards against accidents. iSH runs as root and could still change a file, which is why the recorded SHA-256 is what counts.')], l.map(card)] : empty(intro[0], intro[1], intro[2], btn(intro[3][0], guard(intro[3][1]), { class: 'primary' })); }
    fill(page, h('div', { class: 'case-h' }, ibtn('back', 'All cases', guard(list)), h('h2', { class: 'grow' }, c.title), chip(...STATUS[c.status]), ibtn('settings', 'Edit case', edits), btn('Add', addMenu, { icon: 'plus', class: 'primary' })), tabs, main); page.scrollTop = y;
    const on = tabs.querySelector('.on'); if (on) on.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  win.save = () => ({ id: cur }); win.receive = p => { if (p.id) open(p.id, p.tab); }; win.onfocus = () => { if (cur && data) get('/api/cases/get', { id: cur }).then(d => { if (d.updated_at !== data.updated_at && d.id === cur) { data = d; draw(); } }).catch(() => {}); };
  if (cur) await load(); else await list();
}
