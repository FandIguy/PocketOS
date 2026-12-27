import { h, fill, icon, ibtn, btn, toast, guard, fail, field, select, check, copyText, size, debounce, base, ago, dialog, confirmBox } from '../ui.js';
import { get, post } from '../api.js';
import { local } from '../store.js';
import { openApp, saveSession } from '../wm.js';
import { chooseFolder } from './files.js';
import { parse, write, tree, brief } from './dev-json.js';
const ta = (o = {}) => h('textarea', { rows: 7, spellcheck: false, autocapitalize: 'off', autocorrect: 'off', ...o });
const inp = (o = {}) => h('input', { spellcheck: false, autocapitalize: 'off', autocorrect: 'off', autocomplete: 'off', ...o });
const note = () => h('p', { class: 'note', role: 'status' });
const say = (el, t, bad) => { el.textContent = t; el.className = 'note' + (bad ? ' bad' : ''); };
const out = o => ta({ readOnly: true, ...o });
const b64e = s => { const b = new TextEncoder().encode(s); let r = ''; for (let i = 0; i < b.length; i += 8192) r += String.fromCharCode(...b.subarray(i, i + 8192)); return btoa(r); };
const b64d = s => new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(atob(s.replace(/\s/g, '').replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0)));

const TOOLS = {
  json: ['JSON', 'code', el => {
    const i = ta({ rows: 9, placeholder: '{"paste": "JSON here"}' }), o = out({ rows: 9 }), n = note(), res = field('Result', o), box = h('div', { class: 'jtree', hidden: true }), jump = btn('Show the error', () => { i.focus(); i.setSelectionRange(err.at, Math.min(i.value.length, err.at + 1)); i.scrollTop = Math.max(0, i.scrollHeight * (err.line - 3) / i.value.split('\n').length); }, { class: 'quiet' }); let err = null, T = null, ind = 2; jump.hidden = true;
    const read = () => { err = null; jump.hidden = true; if (!i.value.trim()) { say(n, 'Paste some JSON first.'); return null; } const r = parse(i.value); if (r.root) return r.root; err = r.error; o.value = ''; jump.hidden = false; say(n, `Not valid, line ${err.line}, column ${err.col}: ${err.message}`, true); return null; };
    const show = (root, k) => { ind = k; o.value = write(root, k); say(n, `Valid JSON: ${root.t === 'object' ? 'object' : root.t === 'array' ? 'array' : root.t} with ${root.items ? brief(root) : 'one value'}, ${size(new Blob([o.value]).size)}.`); };
    const run = k => { const r = read(); if (!r) return; box.hidden = true; bar.hidden = true; res.hidden = false; show(r, k); };
    const asTree = () => { const r = read(); if (!r) return; res.hidden = true; box.hidden = false; bar.hidden = false; show(r, 2); T = tree(box, r, () => { i.value = write(T.root, 2); show(T.root, 2); }); };
    const bar = h('div', { class: 'row', hidden: true }, h('small', { class: 'grow' }, 'Tap a value to change it. The input above follows.'), btn('Open all', () => T.all(true)), btn('Close all', () => T.all(false)));
    fill(el, field('Input', i), h('div', { class: 'row' }, btn('Format', () => run(2), { class: 'primary' }), btn('Minify', () => run(0)), btn('Tree', asTree), btn('Copy result', () => copyText(o.value)), btn('Open a file', guard(async () => { const p = await chooseFolder('Choose a JSON file', '~', { files: true }); if (p) { i.value = (await get('/api/fs/read', { path: p })).text; asTree(); } }))), h('div', { class: 'row nowrap' }, h('div', { class: 'grow' }, n), jump), bar, box, res);
  }],
  base64: ['Base64', 'link', el => {
    const i = ta({ rows: 5 }), o = out({ rows: 5 }), n = note(), url = check('URL-safe alphabet', false);
    const run = f => { try { let r = f(i.value); if (f === b64e && url.input.checked) r = r.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); o.value = r; say(n, ''); } catch { o.value = ''; say(n, 'That is not Base64 text. If it encodes a file, decode it in the Terminal with base64 -d.', true); } };
    fill(el, field('Text or Base64', i), url, h('div', { class: 'row' }, btn('Encode', () => run(b64e), { class: 'primary' }), btn('Decode', () => run(b64d)), btn('Copy result', () => copyText(o.value))), n, field('Result', o));
  }],
  url: ['URL encoder', 'link', el => {
    const i = ta({ rows: 4 }), o = out({ rows: 4 }), n = note(), q = h('div', { class: 'val' });
    const run = f => { fill(q); try { o.value = f(i.value); say(n, ''); } catch { o.value = ''; say(n, 'There is a stray % in that text, so it can’t be decoded.', true); } try { const u = new URL(i.value.trim()); if (u.search) fill(q, h('table', { class: 'info' }, [...u.searchParams].map(([k, v]) => h('tr', null, h('td', { class: 'dim' }, k), h('td', null, v))))); } catch { /* not a full address */ } };
    fill(el, field('Text or address', i), h('div', { class: 'row' }, btn('Encode', () => run(encodeURIComponent), { class: 'primary' }), btn('Decode', () => run(s => decodeURIComponent(s.replace(/\+/g, ' ')))), btn('Encode whole address', () => run(encodeURI)), btn('Copy result', () => copyText(o.value))), n, field('Result', o), q);
  }],
  hash: ['Hashes', 'key', el => {
    const i = ta({ rows: 4 }), r = h('div', null), cmp = inp({ placeholder: 'Paste a known hash to compare' }), n = note(); let last = {};
    const show = (x, t) => { last = x.hashes; fill(r, h('p', { class: 'dim' }, t), h('table', { class: 'info' }, Object.entries(x.hashes).map(([k, v]) => h('tr', null, h('td', { class: 'dim' }, { md5: 'MD5', sha1: 'SHA-1', sha256: 'SHA-256', sha512: 'SHA-512' }[k]), h('td', { class: 'val mono' }, v), h('td', null, ibtn('docs', 'Copy ' + k, () => copyText(v), { size: 16 })))))); match(); };
    const match = () => { const c = cmp.value.trim().toLowerCase(); if (!c || !last.md5) return say(n, ''); const hit = Object.entries(last).find(([, v]) => v === c); say(n, hit ? `Matches ${hit[0].toUpperCase()}.` : 'Does not match any of these.', !hit); }; cmp.oninput = match;
    fill(el, field('Text', i), h('div', { class: 'row' }, btn('Hash text', guard(async () => show(await post('/api/hash', { text: i.value }), 'Hash of the text above')), { class: 'primary' }), btn('Hash a file', guard(async () => { const p = await chooseFolder('Choose a file', '~', { files: true }); if (p) { const x = await get('/api/fs/hash', { path: p }); show(x, `${x.path}, ${size(x.size)}`); } }))), r, field('Compare', cmp), n, h('p', { class: 'dim' }, 'MD5 and SHA-1 are for checking old files only. They are not secure.'));
  }],
  regex: ['Regex tester', 'search', el => {
    const p = inp({ placeholder: '(\\w+)@(\\w+)\\.com', value: local.get('rx', '') }), f = inp({ value: 'g', maxLength: 6 }), t = ta({ rows: 5, placeholder: 'Text to search' }), r = h('div', { class: 'rx val' }), n = note(); let w, k;
    const run = debounce(() => {
      local.set('rx', p.value); if (w) w.terminate(); clearTimeout(k); if (!p.value) { fill(r); return say(n, ''); }
      w = new Worker(new URL('../regex-worker.js', import.meta.url)); k = setTimeout(() => { w.terminate(); say(n, 'Stopped after 1.5 seconds. This pattern backtracks too much on this text.', true); }, 1500);
      w.onmessage = e => { clearTimeout(k); if (e.data.error) { fill(r); return say(n, e.data.error, true); } const m = e.data.out; say(n, m.length ? `${m.length} match${m.length === 1 ? '' : 'es'}` : 'No matches'); let at = 0; const mk = []; for (const x of m) { mk.push(t.value.slice(at, x.i), h('mark', null, x.m)); at = x.i + x.m.length; } fill(r, h('pre', null, mk, t.value.slice(at)), m.some(x => x.g.length) && h('table', { class: 'info' }, m.slice(0, 50).map((x, j) => h('tr', null, h('td', { class: 'dim' }, j + 1), h('td', null, x.g.map((g, q) => h('div', null, h('span', { class: 'dim' }, q + 1 + ': '), g ?? '(no value)'))))))); };
      w.postMessage({ source: p.value, flags: f.value, text: t.value });
    }, 200); [p, f, t].forEach(x => x.addEventListener('input', run));
    fill(el, h('div', { class: 'row nowrap' }, h('div', { class: 'grow' }, field('Pattern', p)), h('div', { style: { width: '84px' } }, field('Flags', f))), field('Text', t), n, r);
  }],
  time: ['Timestamps', 'clock', el => {
    const i = inp({ inputMode: 'text', placeholder: '1767225600 or 2026-12-31 09:00' }), r = h('div', null);
    const run = () => { const v = i.value.trim(); let d; if (!v) d = new Date(); else if (/^-?\d+(\.\d+)?$/.test(v)) { const x = +v; d = new Date(Math.abs(x) > 1e14 ? x / 1000 : Math.abs(x) > 1e11 ? x : x * 1000); } else d = new Date(/^\d{4}-\d\d-\d\d \d/.test(v) ? v.replace(' ', 'T') : v); if (isNaN(d)) return fill(r, h('p', { class: 'note bad' }, 'That is not a date or a timestamp.'));
      const s = Math.round((d - Date.now()) / 1000), a = Math.abs(s), u = a < 90 ? [s, 'second'] : a < 5400 ? [s / 60, 'minute'] : a < 129600 ? [s / 3600, 'hour'] : a < 63e6 ? [s / 86400, 'day'] : [s / 31557600, 'year'];
      fill(r, h('table', { class: 'info' }, [['Seconds', Math.floor(d / 1000)], ['Milliseconds', +d], ['UTC', d.toISOString()], ['Local', d.toLocaleString([], { dateStyle: 'full', timeStyle: 'medium' })], ['Relative', new Intl.RelativeTimeFormat([], { numeric: 'auto' }).format(Math.round(u[0]), u[1])]].map(([k, x]) => h('tr', null, h('td', { class: 'dim' }, k), h('td', { class: 'val mono' }, String(x)), h('td', null, ibtn('docs', 'Copy', () => copyText(String(x)), { size: 16 })))))); };
    i.oninput = run; run(); fill(el, field('Timestamp or date', i, 'Seconds, milliseconds and microseconds are recognised. Dates use your time zone.'), h('div', { class: 'row' }, btn('Now', () => { i.value = Math.floor(Date.now() / 1000); run(); })), r);
  }],
  http: ['HTTP requests', 'servers', el => {
    const m = select(['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'], 'GET'), u = inp({ inputMode: 'url', placeholder: 'https://api.example.com/items' }), hd = ta({ rows: 3, placeholder: 'Accept: application/json' }), b = ta({ rows: 4, placeholder: '{"name": "value"}' }), fo = check('Follow redirects', true), n = note(), r = h('div', null), book = h('div', { class: 'httpb' }); let res, cur = null, data = { saved: [], log: [] }, tab = 'saved';
    const send = guard(async () => { say(n, 'Sending'); fill(r); const headers = hd.value.split('\n').filter(x => x.trim()).map(l => { const c = l.indexOf(':'); if (c < 1) throw Error(`“${l}” needs a colon, like Accept: text/html`); return [l.slice(0, c), l.slice(c + 1).trim()]; });
      if (b.value && !headers.some(x => x[0].toLowerCase() === 'content-type') && /^\s*[[{]/.test(b.value)) headers.push(['Content-Type', 'application/json']);
      const keep = (status, ms) => post('/api/dev/http/log', { method: m.value, url: u.value, status, ms }).then(load, () => {});
      try { res = await post('/api/http', { method: m.value, url: u.value, headers, body: b.value, follow: fo.input.checked }); } catch (e) { if (e.code === 'request_failed') keep(null, null); return say(n, e.message, true); }
      keep(res.status, res.ms);
      let body = res.body; const json = /json/.test((res.headers.find(x => x[0].toLowerCase() === 'content-type') || [])[1] || ''); if (json) try { body = JSON.stringify(JSON.parse(body), null, 2); } catch { /* show as sent */ }
      say(n, `Status ${res.status} in ${res.ms} ms, ${size(res.size)}${res.cut ? ' (cut at 2 MB)' : ''}`, res.status >= 400); fill(r, field('Response', out({ rows: 12, value: res.binary ? '(binary data)' : body })), h('div', { class: 'row' }, btn('Copy', () => copyText(body)), btn('Open in Code Studio', () => openApp('code', { create: true, text: body, name: json ? 'response.json' : 'response.txt' }))), h('details', null, h('summary', null, `${res.headers.length} response headers`), h('table', { class: 'info' }, res.headers.map(([k, v]) => h('tr', null, h('td', { class: 'dim' }, k), h('td', { class: 'val' }, v)))))); });
    const use = x => { cur = x.id ? x : null; m.value = x.method; u.value = x.url; if (x.id) { hd.value = x.headers; b.value = x.body; } say(n, x.id ? `Loaded “${x.name}”` : /REMOVED/.test(x.url) ? 'Secret values in the address were not kept. Fill them in again.' : ''); el.closest('.page').scrollTop = 0; };
    // The backend leaves out anything that looks like a secret, and says what.
    const store = guard(async () => {
      const nm = inp({ value: cur ? cur.name : '' }), names = [...new Set(data.saved.map(x => x.collection).filter(Boolean))], co = inp({ value: cur ? cur.collection : '', placeholder: 'Optional' }), chips = names.length > 0 && h('div', { class: 'row' }, names.slice(0, 8).map(c => btn(c, () => { co.value = c; }, { class: 'mini' })));
      const send1 = id => post('/api/dev/http/save', { id, name: nm.value, collection: co.value, method: m.value, url: u.value, headers: hd.value, body: b.value });
      const x = await dialog({ title: 'Save request', body: [field('Name', nm), field('Collection', co), chips, h('p', { class: 'dim' }, 'Sign-in headers, cookies, keys and bodies with passwords are never saved.')], onopen: () => nm.focus(), actions: [{ label: 'Cancel' }, cur && { label: 'Save as new', run: () => send1() }, { label: 'Save request', class: 'primary', run: () => send1(cur ? cur.id : undefined) }].filter(Boolean) });
      if (!x || !x.id) return; await load(); cur = data.saved.find(s => s.id === x.id) || null; x.left_out.length ? toast(`Saved without ${x.left_out.join(', ')}, because it looks secret.`, 'warn', { ms: 7000 }) : toast('Request saved', 'good');
    });
    const q1 = s => "'" + s.replace(/'/g, "'\\''") + "'";
    const curl = () => { const heads = hd.value.split('\n').filter(x => x.trim()), t = ['curl', m.value === 'HEAD' ? '-I' : m.value !== 'GET' && '-X ' + m.value, fo.input.checked && '-L', q1(u.value.trim()), ...heads.map(x => '-H ' + q1(x.trim())), b.value && !['GET', 'HEAD'].includes(m.value) && (!heads.some(x => /^content-type\s*:/i.test(x)) && /^\s*[[{]/.test(b.value) ? "-H 'Content-Type: application/json' " : '') + '--data-raw ' + q1(b.value)].filter(Boolean).join(' '); copyText(t); if (heads.some(x => /^(authorization|cookie|.*(token|key|secret).*)\s*:/i.test(x))) toast('The copied command contains your sign-in header.', 'warn'); };
    const load = async () => { data = await get('/api/dev/http'); draw(); };
    const draw = () => {
      const line = (x, title, sub) => h('button', { type: 'button', class: 'grow env-m', onclick: () => use(x) }, h('b', { class: 'mth' }, x.method), h('span', { class: 'grow' }, title, h('small', null, sub)));
      const groups = [...new Set(data.saved.map(x => x.collection))];
      fill(book, h('div', { class: 'seg' }, [['saved', 'Saved'], ['log', 'History']].map(([k, l]) => h('button', { type: 'button', class: tab === k ? 'on' : '', 'aria-pressed': tab === k, onclick: () => { tab = k; draw(); } }, l))),
        tab === 'saved' ? (data.saved.length ? groups.map(g => [(g || groups.length > 1) && h('h3', { class: 'gap' }, g || 'Not in a collection'), h('div', { class: 'plist tight' }, data.saved.filter(x => x.collection === g).map(x => h('div', { class: 'pitem' }, line(x, x.name, x.url), ibtn('trash', 'Delete ' + x.name, guard(async () => { if (await confirmBox(`Delete “${x.name}”?`, 'This can’t be undone.', 'Delete')) { await post('/api/dev/http/delete', { id: x.id }); if (cur && cur.id === x.id) cur = null; await load(); } }), { size: 16 }))))]) : h('p', { class: 'dim' }, 'Save a request to use it again. Collections keep related ones together.'))
          : data.log.length ? [h('div', { class: 'plist tight' }, data.log.map(x => h('div', { class: 'pitem' }, line(x, x.url, `${x.status ? 'Status ' + x.status : 'Failed'}${x.ms != null ? ` in ${x.ms} ms` : ''}, ${ago(x.at)}`)))), h('div', { class: 'row' }, btn('Clear history', guard(async () => { if (await confirmBox('Clear the history?', 'Saved requests stay.', 'Clear')) { await post('/api/dev/http/log', { clear: true }); await load(); } })))] : h('p', { class: 'dim' }, 'Requests you send are listed here: only the method, address, status and time.'));
    };
    load().catch(fail);
    fill(el, h('div', { class: 'row nowrap' }, h('div', { style: { width: '108px', flex: 'none' } }, m), u), field('Headers, one per line', hd), field('Body', b), fo, h('div', { class: 'row' }, btn('Send request', send, { class: 'primary' }), btn('Save', store), btn('Copy as curl', curl)), n, r, book, h('p', { class: 'dim' }, 'Requests go out from iSH, so browser cross-site rules don’t apply. The history never keeps headers or bodies.')); u.addEventListener('keydown', e => { if (e.key === 'Enter') send(); });
  }],
  color: ['Colors', 'image', el => {
    const c = h('input', { type: 'color', value: local.get('color', '#5ccbf0'), 'aria-label': 'Pick a color' }), t = inp({ value: c.value }), bg = inp({ value: '#0b111c' }), r = h('div', null);
    const rgb = s => { const x = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(s.trim()); if (x) { const q = x[1].length === 3 ? [...x[1]].map(y => y + y).join('') : x[1]; return [0, 2, 4].map(i => parseInt(q.slice(i, i + 2), 16)); } const y = /^rgba?\((\d+)[, ]+(\d+)[, ]+(\d+)/.exec(s); return y && y.slice(1, 4).map(Number); }, hex = a => '#' + a.map(x => x.toString(16).padStart(2, '0')).join('');
    const hsl = ([a, b, g]) => { a /= 255; b /= 255; g /= 255; const M = Math.max(a, b, g), m = Math.min(a, b, g), l = (M + m) / 2, d = M - m, s = d ? d / (1 - Math.abs(2 * l - 1)) : 0, k = !d ? 0 : M === a ? ((b - g) / d) % 6 : M === b ? (g - a) / d + 2 : (a - b) / d + 4; return `hsl(${Math.round((k * 60 + 360) % 360)} ${Math.round(s * 100)}% ${Math.round(l * 100)}%)`; }, lum = a => { const [x, y, z] = a.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * x + .7152 * y + .0722 * z; };
    const run = () => { const a = rgb(t.value), b = rgb(bg.value); if (!a) return fill(r, h('p', { class: 'note bad' }, 'Use a value like #5ccbf0 or rgb(92, 203, 240).')); c.value = hex(a); local.set('color', c.value); const L = b && [lum(a), lum(b)].sort((x, y) => y - x), k = L && (L[0] + .05) / (L[1] + .05); fill(r, h('div', { class: 'swatch', style: { background: b ? hex(b) : '', color: hex(a) } }, 'Sample text'), h('table', { class: 'info' }, [['Hex', hex(a)], ['RGB', `rgb(${a.join(', ')})`], ['HSL', hsl(a)], k && ['Contrast', `${k.toFixed(2)} to 1: ${k >= 7 ? 'passes AAA' : k >= 4.5 ? 'passes AA' : k >= 3 ? 'large text only' : 'too low for text'}`]].filter(Boolean).map(([x, y]) => h('tr', null, h('td', { class: 'dim' }, x), h('td', { class: 'val mono' }, y), h('td', null, ibtn('docs', 'Copy ' + x, () => copyText(y), { size: 16 })))))); };
    c.oninput = () => { t.value = c.value; run(); }; t.oninput = bg.oninput = run; run(); fill(el, h('div', { class: 'row nowrap' }, c, h('div', { class: 'grow' }, field('Color', t)), h('div', { class: 'grow' }, field('Background', bg))), r);
  }],
  size: ['File sizes', 'list', el => {
    const n = inp({ inputMode: 'decimal', value: '250' }), u = select([['1', 'bytes'], ['1e3', 'KB'], ['1e6', 'MB'], ['1e9', 'GB'], ['1024', 'KiB'], ['1048576', 'MiB'], ['1073741824', 'GiB']], '1e6'), sp = inp({ inputMode: 'decimal', value: '50' }), r = h('div', null);
    const run = () => { const b = parseFloat(n.value) * +u.value, s = b * 8 / (parseFloat(sp.value) * 1e6); if (!isFinite(b)) return fill(r, h('p', { class: 'note bad' }, 'Enter a number.')); fill(r, h('table', { class: 'info' }, [['Bytes', Math.round(b).toLocaleString()], ['MB', (b / 1e6).toLocaleString([], { maximumFractionDigits: 3 })], ['MiB', (b / 1048576).toLocaleString([], { maximumFractionDigits: 3 })], ['GB', (b / 1e9).toLocaleString([], { maximumFractionDigits: 4 })], isFinite(s) && ['Transfer time', s < 60 ? s.toFixed(1) + ' seconds' : s < 3600 ? (s / 60).toFixed(1) + ' minutes' : (s / 3600).toFixed(1) + ' hours']].filter(Boolean).map(([k, v]) => h('tr', null, h('td', { class: 'dim' }, k), h('td', { class: 'val mono' }, v))))); };
    n.oninput = u.onchange = sp.oninput = run; run(); fill(el, h('div', { class: 'row nowrap' }, h('div', { class: 'grow' }, field('Size', n)), h('div', { style: { width: '110px' } }, field('Unit', u))), field('Connection speed in Mbit/s', sp), r, h('div', { class: 'row' }, btn('Measure a folder', guard(async () => { const p = await chooseFolder('Folder to measure'); if (p) { const s = await get('/api/fs/stat', { path: p, deep: 1 }); n.value = s.total; u.value = '1'; run(); toast(`${base(p)}: ${size(s.total)} in ${s.files} files`); } }))));
  }],
  md: ['Markdown', 'docs', async el => {
    const { render } = await import('./md.js'), i = ta({ rows: 8, value: '# Title\n\nType **Markdown** here.' }), o = h('article', { class: 'md box' }), run = () => render(o, i.value); i.oninput = debounce(run, 120); fill(el, field('Markdown', i), o, h('p', { class: 'dim' }, 'To keep what you write, use Documents.')); run();
  }],
};
export async function utils(win, params) {
  let cur = TOOLS[params.tool] ? params.tool : 'json'; const made = {}, nav = h('nav', { class: 'side', 'aria-label': 'Tools' }), main = h('div', { class: 'page' }); fill(win.body, h('div', { class: 'split nav-split' }, nav, main));
  const show = async k => { cur = k; const [n, , f] = TOOLS[k]; if (!made[k]) { made[k] = h('div', { class: 'tool' }); await f(made[k]); } fill(main, h('h2', null, n), made[k]); main.scrollTop = 0; fill(nav, Object.entries(TOOLS).map(([id, [l, ic]]) => h('button', { type: 'button', class: id === cur ? 'on' : '', onclick: () => show(id).catch(fail) }, icon(ic, 18), h('span', null, l)))); const on = nav.querySelector('.on'); on.scrollIntoView({ block: 'nearest', inline: 'nearest' }); win.title(n); saveSession(); };
  win.save = () => ({ tool: cur }); await show(cur);
}
