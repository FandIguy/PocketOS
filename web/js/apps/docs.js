// Documents: Markdown and text files anywhere in the home folder, written in the shared editor.
import { h, fill, ibtn, btn, menu, onContext, toast, guard, fail, dialog, confirmBox, promptBox, field, select, base, dir, join, ext, ago, empty, debounce } from '../ui.js';
import { get, post, upload, rawUrl, download } from '../api.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder, refreshFiles } from './files.js';
import { mdEditor } from './mdedit.js';

const today = () => new Date().toLocaleDateString([], { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
const TPL = {
  note: ['Note', 'Notes', t => `# ${t}\n\n`], doc: ['Technical document', 'Technical', t => `# ${t}\n\n## Purpose\n\n\n## How it works\n\n\n## Usage\n\n\n## Limits and known issues\n\n`],
  plan: ['Plan', 'Plans', t => `# ${t}\n\n**Goal:** \n\n## Steps\n\n- [ ] \n\n## Risks\n\n\n## Done when\n\n`], prompt: ['Prompt', 'Prompts', t => `# ${t}\n\n## Role\n\n\n## Context\n\n\n## Task\n\n\n## Output format\n\n\n## Notes on what worked\n\n`],
  letter: ['Letter', 'Letters', t => `${today()}\n\nName  \nStreet  \nTown\n\n**${t}**\n\nDear \n\n\n\nYours sincerely,\n\n\n`],
  meeting: ['Meeting notes', 'Meetings', t => `# ${t}\n\n**When:** ${today()}  \n**Who:** \n\n## Topics\n\n- \n\n## Decisions\n\n- \n\n## To do\n\n| What | Who | By |\n| ---- | --- | --- |\n|      |     |     |\n`],
  report: ['Report', 'Reports', t => `# ${t}\n\n${today()}\n\n## Summary\n\n\n## Background\n\n\n## Findings\n\n1. \n\n## Recommendations\n\n\n## Sources\n\n- \n`],
  checklist: ['Checklist', 'Checklists', t => `# ${t}\n\n- [ ] \n- [ ] \n- [ ] \n`], journal: ['Journal entry', 'Journal', t => `# ${t}\n\n*${today()}*\n\n## What happened\n\n\n## What I noticed\n\n\n## Tomorrow\n\n`],
  readme: ['README', 'Technical', t => `# ${t}\n\nOne sentence that says what this is and who it is for.\n\n## Install\n\n\`\`\`sh\n\n\`\`\`\n\n## Use\n\n\`\`\`sh\n\n\`\`\`\n\n## Settings\n\n\n## Licence\n\n`],
  snippet: ['Code snippet', 'Snippets', t => `# ${t}\n\nWhat it does and when to use it.\n\n\`\`\`python\n\n\`\`\`\n`], text: ['Plain text', 'Notes', () => ''],
};
const EXTS = '.md,.markdown,.txt,.rst', named = (v, p) => /\.(md|markdown|txt|rst)$/i.test(v) ? v : v + '.' + (ext(p) || 'md');
export async function docs(win, params) {
  let home = null, filter = '', scope = 'all', list = [];
  const E = mdEditor(win, { view: params.view, where: p => dir(p).replace(dir(home || p), 'Home'), blank: empty('docs', 'Pick a document, or start one', 'Documents are ordinary files in Home/Documents, so the terminal and Git can use them too.', btn('New document', () => create(), { class: 'primary' }), btn('Import', () => pick.click())),
    onName: d => { E.name.textContent = d ? base(d.path) : 'Documents'; win.title(d ? base(d.path).replace(/\.md$/, '') : 'Documents'); }, onOpen: () => { drawList(); win.el.classList.remove('side-on'); } });
  const side = h('nav', { class: 'side docs-side', 'aria-label': 'Documents' });
  fill(win.body, h('div', { class: 'bar' }, ibtn('side', 'Show or hide the document list', () => { win.el.classList.toggle('side-off'); win.el.classList.toggle('side-on'); }), E.name, E.vb, E.pb, ibtn('plus', 'New document', () => create()), ibtn('more', 'Document menu', e => menu(e.currentTarget, items(e.currentTarget)))), h('div', { class: 'split' }, side, E.col, E.side));
  const search = h('input', { type: 'search', placeholder: 'Search documents', 'aria-label': 'Search documents', autocapitalize: 'off', spellcheck: false }), listEl = h('div', { class: 'dl' });
  fill(side, h('div', { class: 'pad' }, search), listEl);

  async function load() {
    if (!home) { home = (await post('/api/fs/mkdir', { path: '~/Documents', parents: true })).path; }
    const q = filter, path = scope === 'all' ? home : '~';
    const r = await get('/api/fs/search', q ? { path, q, content: 1, ext: EXTS, limit: 150 } : { path, ext: EXTS, limit: 300 }); if (q !== filter || win.closed) return;
    list = r.items; list.partial = r.partial; drawList();
  }
  function drawList() {
    const groups = new Map(); for (const f of list) { const g = scope === 'all' ? dir(f.path).slice(home.length + 1) || 'Documents' : dir(f.path).replace(dir(home), 'Home'); groups.has(g) || groups.set(g, []); groups.get(g).push(f); }
    fill(listEl, h('div', { class: 'seg' }, [['all', 'Documents'], ['home', 'Everywhere']].map(([k, l]) => h('button', { type: 'button', class: scope === k ? 'on' : '', 'aria-pressed': scope === k, onclick: () => { scope = k; load().catch(fail); } }, l))),
      !list.length && h('p', { class: 'dim pad' }, filter ? 'No documents contain that.' : 'No documents yet. Start one with the plus button.'),
      [...groups].map(([g, fs]) => [h('h4', null, g), fs.map(f => { const b = h('button', { type: 'button', class: E.d && E.d.path === f.path ? 'on' : '', onclick: guard(() => E.open(f.path)) }, h('span', null, f.name.replace(/\.md$/, '')), h('small', null, f.text || ago(f.mtime))); onContext(b, at => menu(at, [{ label: 'Rename', icon: 'docs', run: () => rename(f.path) }, { label: 'Move to another folder', icon: 'fwd', run: () => move(f.path) }, { label: 'Download', icon: 'download', run: () => download(rawUrl(f.path, 1)) }, { label: 'Show in Files', icon: 'files', run: () => openApp('files', { path: dir(f.path), fresh: true }) }, '-', { label: 'Move to trash', icon: 'trash', danger: true, run: () => trash(f.path) }])); return b; })]),
      list.partial && h('p', { class: 'dim pad' }, 'Only the first part of the list is shown. Search to find the rest.'));
  }
  const create = async () => {
    const t = h('input', { placeholder: 'Untitled', autocomplete: 'off' }), k = select(Object.entries(TPL).map(([id, x]) => [id, x[0]]), 'note');
    const r = await dialog({ title: 'New document', body: [field('Title', t), field('Type', k)], onopen: () => t.focus(), actions: [{ label: 'Cancel' }, { label: 'Create', class: 'primary', run: async () => { const title = t.value.trim() || 'Untitled', [, folder, f] = TPL[k.value], file = title.replace(/[/\\:*?"<>|]+/g, '-').slice(0, 80) + (k.value === 'text' ? '.txt' : '.md'), p = join(home, folder); await post('/api/fs/mkdir', { path: p, parents: true }); return post('/api/fs/write', { path: join(p, file), text: f(title), create: true }); } }] });
    if (r && r.path) { await load(); if (await E.open(r.path).catch(fail)) E.focusEnd(); }
  };
  // Renaming and moving hold back autosave, so a save can't recreate the old name.
  const shift = async (p, ask) => { const mine = E.d && E.d.path === p, go = async () => { const r = await ask(); if (r && r.path && mine) E.renamed(r.path); return r; }; const r = mine ? await E.exclusive(go) : await go(); if (r) { await load(); refreshFiles(); } };
  const rename = guard(p => shift(p, () => promptBox('Rename', { value: base(p), stem: true, ok: 'Rename', run: v => { if (v.includes('/')) throw Error('Names can’t contain a slash.'); return post('/api/docs/move', { from: p, to: join(dir(p), named(v, p)) }); } })));
  const move = guard(p => shift(p, () => chooseFolder('Move to', dir(p), { ok: 'Move here', run: f => post('/api/docs/move', { from: p, to: join(f, base(p)) }) })));
  const trash = guard(async p => { if (!await confirmBox(`Move “${base(p)}” to the trash?`, 'You can restore it from the trash in Files.', 'Move to trash')) return; if (E.d && E.d.path === p && !await E.settle()) return; const r = await post('/api/fs/trash', { path: p }); if (E.d && E.d.path === p) E.forget(); await load(); refreshFiles(); toast('Moved to trash', '', { action: 'Undo', run: guard(async () => { await post('/api/fs/restore', { id: r.id }); load(); }) }); });
  const pick = h('input', { type: 'file', multiple: true, accept: '.md,.markdown,.txt,.html,.csv,.json,text/*', hidden: true, onchange: guard(async () => { let last; await post('/api/fs/mkdir', { path: join(home, 'Imported'), parents: true }); for (const f of pick.files) last = await upload(join(home, 'Imported'), f); pick.value = ''; await load(); if (last) { toast('Imported', 'good'); await E.open(last.path); } }) }); win.body.append(pick);
  const items = at => { const d = E.d; return [{ label: 'New document', icon: 'file', run: create }, { label: 'Import from iPhone', icon: 'upload', run: () => pick.click() }, '-', ...E.items(at), { label: 'Rename', icon: 'docs', disabled: !d, run: () => rename(d.path) }, { label: 'Move to another folder', icon: 'fwd', disabled: !d, run: () => move(d.path) }, { label: 'Refresh list', icon: 'refresh', run: guard(async () => { await load(); await E.checkDisk(); }) }, '-', ...E.views(),
    win.legacy > 0 && { label: `Copy ${win.legacy} notes from the terminal app`, icon: 'download', run: guard(async () => { const r = await post('/api/notes/export', { folder: join(home, 'Notes') }); toast(`${r.made} notes copied into Documents/Notes`, 'good'); win.legacy = 0; load(); }) }, d && { label: 'Move to trash', icon: 'trash', danger: true, run: () => trash(d.path) }]; };
  const find = debounce(() => { filter = search.value.trim(); load().catch(fail); }, 280); search.addEventListener('input', find);
  win.save = () => ({ path: E.d && E.d.path, view: E.view });
  win.receive = guard(async p => { if (p.create) create(); if (p.path) await E.open(p.path); });
  E.chrome(); await load(); get('/api/notes/legacy').then(r => { win.legacy = r.count; }).catch(() => {});
  if (params.path) await E.open(params.path).catch(e => { if (e.status !== 404) fail(e); }); else win.el.classList.add('side-on'); if (params.create) create(); saveSession();
}
