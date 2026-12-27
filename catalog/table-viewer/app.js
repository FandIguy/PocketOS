const $ = id => document.getElementById(id);
let file, head = [], rows = [], sep = ',', sort = null, dirty = false, tail = true;

function parse(text, d) {              // RFC 4180: quotes, doubled quotes, line breaks inside quotes
  const out = []; let row = [], cell = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += c; }
    else if (c === '"' && cell === '') q = true;
    else if (c === d) { row.push(cell); cell = ''; }
    else if (c === '\n') { row.push(cell); out.push(row); row = []; cell = ''; }
    else cell += c;
  }
  if (cell !== '' || row.length) { row.push(cell); out.push(row); }
  return out;
}
const quote = v => (v.includes(sep) || /["\n\r]/.test(v) || v !== v.trim() ? `"${v.replace(/"/g, '""')}"` : v);
const build = () => [head, ...rows].map(r => r.map(quote).join(sep)).join('\n') + (tail ? '\n' : '');
const mark = v => { dirty = v; $('save').disabled = !v; pocket.window.title((v ? '• ' : '') + (file ? file.name : 'Table Viewer')); };

function draw() {
  const q = $('q').value.trim().toLowerCase();
  let view = rows.map((r, i) => [r, i]).filter(([r]) => !q || r.some(c => c.toLowerCase().includes(q)));
  if (sort) {
    const { col, dir } = sort, cmp = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare;
    view.sort(([a], [b]) => dir * cmp(a[col] || '', b[col] || ''));
  }
  const t = document.createElement('table'), tr = t.createTHead().insertRow();
  tr.append(document.createElement('th'));
  head.forEach((name, col) => { const th = document.createElement('th'); th.textContent = (name || `Column ${col + 1}`) + (sort && sort.col === col ? (sort.dir > 0 ? ' ▲' : ' ▼') : ''); th.tabIndex = 0; th.onclick = () => { sort = { col, dir: sort && sort.col === col ? -sort.dir : 1 }; draw(); }; tr.append(th); });
  const b = t.createTBody();
  for (const [r, i] of view.slice(0, 2000)) {
    const x = b.insertRow(); const n = x.insertCell(); n.className = 'n'; n.textContent = i + 1;
    for (let c = 0; c < head.length; c++) { const td = x.insertCell(); td.textContent = r[c] ?? ''; td.contentEditable = 'plaintext-only'; if (td.contentEditable !== 'plaintext-only') td.contentEditable = 'true'; td.oninput = () => mark(true); td.onblur = () => { const v = td.innerText.replace(/\n$/, ''); if (v !== (r[c] ?? '')) { while (r.length <= c) r.push(''); r[c] = v; mark(true); } }; }
  }
  $('main').replaceChildren(t);
  $('foot').textContent = `${view.length.toLocaleString()} of ${rows.length.toLocaleString()} rows, ${head.length} columns${view.length > 2000 ? '. Showing the first 2,000.' : ''}`;
}
async function load(path) {
  if (dirty && !await pocket.confirm('Open another table?', 'Your unsaved changes will be lost.', 'Discard changes')) return;
  const f = await pocket.files.read(path);
  file = { ...f, name: path.split('/').pop() };
  const first = f.text.split('\n', 1)[0];
  sep = ['\t', ';', ','].sort((a, b) => first.split(b).length - first.split(a).length)[0];
  tail = f.text.endsWith('\n'); [head = [], ...rows] = parse(f.text, sep); sort = null; $('q').value = '';
  mark(false); draw();
}
async function save() {
  if (document.activeElement) document.activeElement.blur();
  if (!dirty) return;
  try { const r = await pocket.files.save(file, build()); file.etag = r.etag; mark(false); pocket.toast('Saved', 'good'); }
  catch (e) { pocket.toast(e.message, 'bad'); }
}
pocket.ready(async launch => {
  $('open').onclick = async () => { try { await load((await pocket.files.pick({ write: true })).path); } catch (e) { if (e.code !== 'cancelled') pocket.toast(e.message, 'bad'); } };
  $('save').onclick = save; $('q').oninput = draw; pocket.shortcuts.register('Mod+S', save);
  pocket.on('open', o => load(o.path));
  if (launch.path) await load(launch.path);
});
