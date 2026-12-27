// Security Lab: passwords, encoding, tokens, files and logs.
import { h, fill, btn, ibtn, field, select, check, copyText, size, debounce, base, spinner } from '../ui.js';
import { get, post } from '../api.js';
import { openApp } from '../wm.js';
import { inp, area, dim, table, textRows, finding, chip, runner, onEnter, caseButton, utc, when } from './common.js';
import * as L from './logic.js';
import { WORDS } from './words.js';
import { chooseFolder } from '../apps/files.js';

const row = (...k) => h('div', { class: 'row' }, k);
const res = (o = {}) => area({ readOnly: true, ...o });
const LV = ['Very weak', 'Weak', 'Fair', 'Strong', 'Very strong'], LC = ['bad', 'bad', 'warn', 'ok', 'ok'];
const seg = (opts, on) => { const s = h('div', { class: 'seg' }), draw = v => fill(s, opts.map(([k, l]) => h('button', { type: 'button', class: k === v ? 'on' : '', 'aria-pressed': k === v, onclick: () => { draw(k); on(k); } }, l))); draw(opts[0][0]); return s; };

export function password(el) {
  const p = inp({ type: 'password', autocomplete: 'new-password', placeholder: 'Type a password' }), out = h('div', { class: 'lab-out' }), eye = ibtn('eye', 'Show or hide', () => { p.type = p.type === 'password' ? 'text' : 'password'; });
  p.oninput = () => {
    const s = L.strength(p.value); if (!s) return fill(out);
    const tips = [s.exact && 'This exact password is on every list of common passwords.', s.length < 12 && 'Make it longer. Length helps more than symbols.', s.patterns.includes('common word') && s.bits < 60 && 'Words are fine, but use five or more that have nothing to do with each other.', s.patterns.includes('keyboard or alphabet run') && 'Runs like qwerty or 1234 are guessed first.', s.patterns.includes('year') && 'Years are easy to guess.', /repeated/.test(s.patterns.join()) && 'Repeating something adds almost nothing.', s.level >= 3 && 'Use it for one account only. A password manager remembers it for you.'].filter(Boolean);
    fill(out, h('div', { class: 'gauge', role: 'img', 'aria-label': LV[s.level] }, [0, 1, 2, 3, 4].map(i => h('i', { class: i <= s.level ? 'lv-' + LC[s.level] : '' }))), h('b', null, LV[s.level]), table([['Length', `${s.length} characters`], ['Estimate', `about ${s.bits} bits`], ['Patterns', s.patterns.length ? s.patterns.join(', ') : 'none found'], ['Leaked, stored badly', L.crackTime(s.bits, 1e11)], ['Leaked, stored well', L.crackTime(s.bits, 1e4)]]), h('ul', { class: 'bul' }, tips.map(t => h('li', null, t))));
  };
  fill(el, h('div', { class: 'row nowrap end' }, h('div', { class: 'grow' }, field('Password', p)), eye), out, dim('This stays in the browser: it is not sent to the backend and not saved. The times assume 100 billion guesses a second for bad storage and 10,000 for good storage. They are estimates. A password that was leaked before is worthless, however strong it looks here.'));
}

export function generator(el) {
  let kind = 'phrase'; const out = h('output', { class: 'gen val', 'aria-live': 'polite' }), info = h('p', { class: 'dim' }), opts = h('div', { class: 'tool' });
  const len = h('input', { type: 'range', min: 8, max: 64, value: 20, 'aria-label': 'Length' }), ll = h('span', null), n = h('input', { type: 'range', min: 4, max: 10, value: 6, 'aria-label': 'Words' }), nl = h('span', null);
  const c = { lower: check('Small letters', true, run), upper: check('Capital letters', true, run), digits: check('Digits', true, run), symbols: check('Symbols', true, run), clear: check('Leave out characters that look alike', true, run) }, sep = select([['-', 'Hyphen'], [' ', 'Space'], ['.', 'Full stop'], ['', 'Nothing']], '-', run), caps = check('Capital first letters', false, run), num = check('Add a number', false, run);
  len.oninput = n.oninput = run;
  function run() {
    ll.textContent = `${len.value} characters`; nl.textContent = `${n.value} words`; let r;
    try { r = kind === 'phrase' ? L.makePhrase(+n.value, { sep: sep.value, caps: caps.input.checked, number: num.input.checked }) : L.makePassword(+len.value, Object.fromEntries(Object.entries(c).map(([k, v]) => [k, v.input.checked]))); } catch (e) { out.textContent = ''; info.textContent = e.message; return; }
    out.textContent = r.text; info.textContent = `${r.bits} bits of randomness. ${r.bits >= 75 ? 'Enough for anything.' : r.bits >= 60 ? 'Enough for accounts. Add a word or a few characters for a password manager or an encrypted disk.' : 'Too short for important accounts.'}`;
  }
  const draw = k => { kind = k; fill(opts, k === 'phrase' ? [h('label', { class: 'rng' }, nl, n), field('Between the words', sep), caps, num] : [h('label', { class: 'rng' }, ll, len), h('div', { class: 'checks' }, Object.values(c))]); run(); };
  fill(el, seg([['phrase', 'Words'], ['chars', 'Characters']], draw), out, info, row(btn('New one', run, { class: 'primary', icon: 'refresh' }), btn('Copy', () => copyText(out.textContent), { icon: 'docs' })), opts, dim(`Made by the browser's secure random source, never saved or sent. Words come from a list of ${WORDS.length.toLocaleString()}.`)); draw('phrase');
}

const HN = { md5: 'MD5', sha1: 'SHA-1', sha256: 'SHA-256', sha512: 'SHA-512' };
export function hashes(el) {
  const t = area({ rows: 3 }), want = inp({ placeholder: 'Paste the expected hash' }), v = h('div', null); let last = null;
  const show = (out, d, what) => { last = d.hashes; fill(out, dim(what), table(Object.entries(d.hashes).map(([k, x]) => [HN[k], h('span', { class: 'mono' }, x), x])), row(caseButton(() => ({ tool: 'Hash', title: 'Hashes of ' + what, target: d.path || '', text: textRows(Object.entries(d.hashes).map(([k, x]) => [HN[k], x])), indicators: [d.hashes.sha256] })))); test(); };
  const test = () => { const w = want.value.trim().toLowerCase().replace(/^sha\d+[:=-]|\s.*$/g, ''); if (!w) return fill(v); if (!last) return fill(v, dim('Hash a text or a file first.')); const hit = Object.entries(last).find(([, x]) => x === w); fill(v, hit ? finding(/md5|sha1/.test(hit[0]) ? 'warn' : 'ok', `Matches ${HN[hit[0]]}`, /md5|sha1/.test(hit[0]) ? 'It is the same content, unless someone built a collision on purpose. Prefer SHA-256.' : 'The content is identical.') : finding('bad', 'Does not match', /^[0-9a-f]+$/.test(w) && [32, 40, 64, 128].includes(w.length) ? 'The content is different from what the hash was made for. Do not trust the file.' : 'That is not a complete MD5, SHA-1, SHA-256 or SHA-512 hash.')); };
  want.oninput = test;
  const r = runner('Hash text', async out => show(out, await post('/api/hash', { text: t.value }), 'the text above'));
  const f = runner('Choose a file', async () => { const p = await chooseFolder('Choose a file', '~', { files: true }); if (p) show(r.out, await get('/api/fs/hash', { path: p }), p); });
  fill(el, field('Text', t), row(r.b, f.b), r.note, f.note, r.out, field('Compare with', want), v, dim('A hash proves that content did not change, not who made it. MD5 and SHA-1 can be fooled on purpose.')); f.b.className = 'btn';
}

export function encoding(el) {
  const i = area({ rows: 4 }), o = res({ rows: 4 }), n = h('p', { class: 'note', role: 'status' }), k = select([['b64', 'Base64'], ['b64u', 'Base64 for URLs'], ['url', 'URL (percent)'], ['hex', 'Hex'], ['html', 'HTML entities']], 'b64');
  const E = { b64: s => L.b64(L.toBytes(s)), b64u: s => L.b64(L.toBytes(s)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''), url: encodeURIComponent, hex: s => L.hex(L.toBytes(s)), html: s => s.replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`) };
  const T = b => { try { return L.fromBytes(b); } catch { return null; } }, D = { b64: s => L.unb64(s), b64u: s => L.unb64(s), url: s => L.toBytes(decodeURIComponent(s.replace(/\+/g, ' '))), hex: s => L.unhex(s), html: s => L.toBytes(new DOMParser().parseFromString(s.replace(/</g, '&lt;'), 'text/html').documentElement.textContent) };
  const go = d => { n.className = 'note'; n.textContent = ''; try { if (!d) o.value = E[k.value](i.value); else { const b = D[k.value](i.value), t = T(b); o.value = t ?? L.hex(b); if (t == null) n.textContent = 'The result is not text, so it is shown as hex.'; } } catch (e) { o.value = ''; n.className = 'note bad'; n.textContent = /^Hex/.test(e.message) ? e.message : 'That is not valid ' + k.selectedOptions[0].textContent + '.'; } };
  fill(el, field('Kind', k), field('Input', i), row(btn('Encode', () => go(0), { class: 'primary' }), btn('Decode', () => go(1)), btn('Use result as input', () => { i.value = o.value; }), btn('Copy result', () => copyText(o.value))), n, field('Result', o), dim('Encoding hides nothing: anyone can decode it without a key.'));
}

export function jwt(el) {
  const t = area({ rows: 5, placeholder: 'eyJhbGciOi...' }), s = inp({ type: 'password', autocomplete: 'off', placeholder: 'Shared secret' }), out = h('div', { class: 'lab-out' }), v = h('div', null);
  t.oninput = debounce(() => {
    fill(v); if (!t.value.trim()) return fill(out);
    let d; try { d = L.decodeJwt(t.value); } catch (e) { return fill(out, h('p', { class: 'note bad' }, e.message)); }
    fill(out, d.notes.map(n => finding(n.lv, n.title, n.why)), h('h3', null, 'Header'), h('pre', { class: 'cmd' }, JSON.stringify(d.head, null, 2)), h('h3', null, 'Content'), h('pre', { class: 'cmd' }, JSON.stringify(d.body, null, 2)), d.times.length > 0 && table(d.times),
      row(caseButton(() => ({ tool: 'JWT decoder', title: 'Decoded token', target: String(d.body.iss || ''), text: JSON.stringify({ header: d.head, content: d.body }, null, 2) + '\n\n' + d.notes.map(n => `${n.title}. ${n.why}`).join('\n') }))));
  }, 200);
  const r = runner('Check signature', async () => { const d = await post('/api/sec/jwt', { token: t.value.trim().replace(/^Bearer\s+/i, ''), secret: s.value }); fill(v, finding(d.valid ? 'ok' : 'bad', d.valid ? 'The signature fits this secret' : 'The signature does not fit', d.valid ? `Checked with ${d.alg}. Nobody changed the token since it was signed.` : 'The secret is wrong, or the token was changed.')); });
  fill(el, field('Token', t, 'Decoded in the browser. A valid token is as good as a password, so treat it like one.'), out, h('h3', { class: 'gap' }, 'Check an HS256, HS384 or HS512 signature'), field('Secret', s, 'Sent only to the backend on this phone, used once and not saved.'), row(r.b), r.note, v);
}

export function encryption(el) {
  const ok = L.canEncrypt(), t = area({ rows: 4 }), p = inp({ type: 'password', autocomplete: 'new-password' }), o = res({ rows: 5 }), n = h('div', null);
  const a = runner('Encrypt', async () => { if (!t.value || !p.value) throw Object.assign(Error('Enter a text and a password.'), { code: 1 }); const x = await L.seal(t.value, p.value); o.value = x.text; fill(n, table([['Salt', h('span', { class: 'mono' }, x.salt)], ['Nonce', h('span', { class: 'mono' }, x.iv)], ['Key', 'PBKDF2, SHA-256, 600,000 rounds, 256 bits'], ['Result', `${x.size} bytes, 16 of them to detect changes`]]), dim('Encrypt again: salt and nonce are new each time, so the same text looks completely different.')); }, { wait: 'Deriving the key' });
  const b = runner('Decrypt', async () => { try { o.value = await L.unseal(t.value, p.value); fill(n, finding('ok', 'Decrypted', 'The password fits and the text was not changed.')); } catch (e) { e.code = 1; throw e; } }, { wait: 'Deriving the key' }); b.b.className = 'btn';
  const kt = area({ rows: 3, value: 'Meet me at the harbor before the evening tide' }), kk = select([['caesar', 'Caesar'], ['vigenere', 'Vigenere'], ['xor', 'Repeating XOR']], 'caesar', () => run()), key = inp({ value: '3' }), ko = res({ rows: 3 }), kn = h('div', { class: 'lab-out' });
  const run = d => { fill(kn); try { if (kk.value === 'caesar') { const s = parseInt(key.value, 10); if (isNaN(s)) throw Error('Caesar uses a number as its key.'); ko.value = L.caesar(kt.value, d === -1 ? -s : s); } else if (kk.value === 'vigenere') ko.value = L.vigenere(kt.value, key.value, d === -1 ? -1 : 1); else ko.value = d === -1 ? L.fromBytes(L.xor(L.unhex(kt.value), key.value)) : L.hex(L.xor(L.toBytes(kt.value), key.value)); } catch (e) { ko.value = ''; fill(kn, h('p', { class: 'note bad' }, e instanceof TypeError ? 'The result is not text. The key is probably wrong.' : e.message)); } };
  const crack = () => { const c = L.breakCaesar(ko.value || kt.value).slice(0, 3); fill(kn, dim('The three most likely of all 26 keys, found by comparing letter frequencies with English:'), table(c.map(x => ['Key ' + x.k, x.text.slice(0, 200)]))); };
  fill(el, h('h3', null, 'Real encryption: AES-GCM'), ok ? [field('Text, or text encrypted here', t), field('Password', p), row(a.b, b.b, btn('Copy result', () => copyText(o.value))), a.note, b.note, field('Result', o), n, dim('Everything happens in the browser and nothing is saved. If you forget the password, the text is gone. For files, use an established program such as age or gpg.')]
    : finding('warn', 'Not available here', 'This browser offers its cryptography only on secure pages, and does not count this address as one. Nothing was replaced with a weaker method. In the Terminal, openssl or gpg can encrypt instead.'),
    h('h3', { class: 'gap' }, 'Teaching ciphers'), finding('bad', 'Not secure', 'These are broken and here only to show why. Never protect anything with them.'), field('Text', kt), h('div', { class: 'row nowrap end' }, h('div', { class: 'grow' }, field('Cipher', kk)), h('div', { class: 'grow' }, field('Key', key))), row(btn('Encrypt', () => run(1)), btn('Decrypt', () => run(-1)), btn('Break a Caesar cipher', crack)), field('Result', ko), kn);
}

// -- files and logs ----------------------------------------------------------
const rwx = m => ['owner', 'group', 'others'].map((w, i) => { const b = m >> (6 - i * 3) & 7; return `${w}: ${[b & 4 && 'read', b & 2 && 'write', b & 1 && 'run'].filter(Boolean).join(', ') || 'nothing'}`; }).join('; ');
export function fileInfo(el) {
  const show = async (out, p) => {
    fill(out, spinner('Reading the file')); const d = await get('/api/sec/file', { path: p }), x = d.exif, g = x.gps;
    const rows = [['Name', d.name], ['Folder', d.path.slice(0, d.path.lastIndexOf('/')) || '/'], ['Content', d.kind], ['Size', `${size(d.size)} (${d.size.toLocaleString()} bytes)`], ['Changed', when(d.mtime)], ['Read', when(d.atime)], ['Permissions', `${d.modestr} (${d.mode.toString(8)}). ${rwx(d.mode)}`], ['Owner', `user ${d.uid}, group ${d.gid}`], ['Entropy', `${d.entropy} of 8. ${d.entropy_note}`], ...d.rows];
    fill(out, d.warnings.length ? d.warnings.map(w => finding('warn', w)) : finding('ok', 'Nothing unusual found', 'This looks only at the outside of the file. It is not a virus scanner.'), table(rows), g && [h('h3', null, 'Place'), table([['Coordinates', `${g.lat}, ${g.lon}`, `${g.lat}, ${g.lon}`], g.alt != null && ['Height', g.alt + ' m'], g.date && ['Date (UTC)', g.date]]), dim('Shown as numbers only. No map service is contacted.')],
      Object.keys(x.rows).length > 0 && [h('h3', null, 'Photo details (EXIF)'), table(Object.entries(x.rows))], d.zip && [h('h3', null, `${d.zip.count} files, ${size(d.zip.total)} unpacked`), h('div', { class: 'plist tight' }, d.zip.items.map(i => h('div', { class: 'ev' }, h('span', { class: 'grow mono val' }, i.name), i.encrypted && chip('locked'), h('small', { class: 'nw' }, size(i.size))))), d.zip.count > d.zip.items.length && dim(`Only the first ${d.zip.items.length} are listed.`)],
      d.strings.length > 0 && h('details', null, h('summary', null, `Readable text inside (first ${d.strings.length} pieces)`), h('pre', { class: 'log short-log' }, d.strings.join('\n'))), d.sampled && dim('This file is large. Content, entropy and text come from its first megabyte.'),
      row(btn('Show in Files', () => openApp('files', { path: d.path.slice(0, d.path.lastIndexOf('/')) || '/', fresh: true })), caseButton(() => ({ tool: 'File inspector', title: `Inspection of ${d.name}`, target: d.path, text: [...d.warnings, textRows([...rows, ...Object.entries(x.rows), g && ['Coordinates', `${g.lat}, ${g.lon}`]])].join('\n') }))));
  };
  const r = runner('Choose a file', async out => { const p = await chooseFolder('Choose a file', '~', { files: true }); if (p) await show(out, p); }, { icon: 'files' });
  fill(el, row(r.b), r.note, r.out);
  return p => { if (p.path) show(r.out, p.path).catch(e => fill(r.out, h('p', { class: 'note bad' }, e.message))); };
}

function timeline(t) {
  const top = Math.max(...t.bins.map(b => b[0]), 1), f = x => { const d = new Date(x * 1000).toISOString(); return t.clock_only ? d.slice(11, 16) : t.step >= 86400 ? d.slice(0, 10) : d.slice(5, 16).replace('T', ' '); }, step = t.step < 3600 ? t.step / 60 + ' min' : t.step < 86400 ? t.step / 3600 + ' h' : t.step / 86400 + ' days', say = h('p', { class: 'dim tl-say' }, `Each bar is ${step}. The busiest has ${top}. Touch a bar for details.`);
  return h('div', null, h('div', { class: 'tl', role: 'img', 'aria-label': `Activity from ${f(t.first)} to ${f(t.last)}` }, t.bins.map(([n, bad], i) => h('button', { type: 'button', 'aria-label': `${f(t.start + i * t.step)}: ${n}`, onclick: () => { say.textContent = `${f(t.start + i * t.step)}${t.clock_only ? '' : ' UTC'}: ${n} entries${bad ? `, ${bad} of them errors (status 400 or higher)` : ''}`; } }, h('i', { style: { height: n ? Math.max(3, n / top * 100) + '%' : 0 } }, bad > 0 && h('b', { style: { height: bad / n * 100 + '%' } }))))), h('div', { class: 'tl-x' }, h('small', null, f(t.first)), h('small', null, f(t.last))), say);
}
export function logs(el, params) {
  const src = select([['', 'Loading']], ''), text = area({ rows: 5, placeholder: 'Paste log lines here' }), box = h('div', null, field('Log lines', text)), out = h('div', { class: 'lab-out' }), note = h('p', { class: 'note', role: 'status' });
  const ip = inp({ placeholder: 'Any address' }), st = inp({ placeholder: 'Any, or 4xx', inputMode: 'numeric' }), has = inp({ placeholder: 'Contains' }); let body = null, finding_ = '', seq = 0;
  get('/api/sec/logs').then(({ items }) => { const v = src.value; fill(src, h('option', { value: '' }, 'Pasted text'), h('option', { value: 'file' }, 'Choose a file'), items.map(i => h('option', { value: i.id }, `${i.name} (${size(i.size)})`)), body && body.path && h('option', { value: 'open' }, base(body.path))); src.value = body && body.path ? 'open' : v; }).catch(() => {});
  src.onchange = async () => { box.hidden = !!src.value; if (src.value === 'file') { const p = await chooseFolder('Choose a log file', '~', { files: true }).catch(() => null); if (!p) { src.value = ''; box.hidden = false; return; } load({ path: p }); } else if (src.value && src.value !== 'open') load({ source: src.value }); };
  const bars = (rows, f) => { const top = Math.max(...rows.map(r => r[1]), 1); return h('div', { class: 'bars tap' }, rows.map(([k, n]) => h('button', { type: 'button', onclick: () => f && f(k), disabled: !f }, h('span', { class: 'mono bl' }, String(k) || '(none)'), h('span', { class: 'bt' }, h('i', { style: { width: Math.max(1, n / top * 100) + '%' } })), h('small', null, n)))); };
  const load = b => { body = b; finding_ = ''; ip.value = st.value = has.value = ''; run(); };
  async function run() {
    const n = ++seq; note.className = 'note'; note.textContent = 'Reading the log';
    let d; try { d = await post('/api/sec/log', { ...body, ip: ip.value.trim(), status: st.value.trim(), contains: has.value, finding: finding_ }); } catch (e) { if (n === seq) { note.textContent = e.message; note.className = 'note bad'; } return; }
    if (n !== seq) return; note.textContent = '';
    const filt = ip.value || st.value || has.value || finding_, name = d.path ? base(d.path) : body.source || 'pasted text';
    fill(out, h('p', null, h('b', null, d.format), `, ${name}: ${d.parsed.toLocaleString()} of ${d.read.toLocaleString()} lines understood.`, (d.partial || d.cut) && ' Only the newest part was read, because the log is large.'), d.year_guess && dim('This log does not state the year, so the current one is assumed.'),
      filt && h('div', { class: 'filt' }, h('div', { class: 'row' }, h('b', { class: 'grow' }, `${d.matched.toLocaleString()} matching line${d.matched === 1 ? '' : 's'}`), btn('Clear filters', () => { ip.value = st.value = has.value = finding_ = ''; run(); })), h('pre', { class: 'log short-log' }, d.matches.map(m => m.text).join('\n') || 'No lines match.'), d.matched > d.matches.length && dim(`Showing the first ${d.matches.length}.`)),
      h('h3', { class: 'gap' }, 'Worth a look'), d.findings.length ? d.findings.map(f => finding(f.level, `${f.title}: ${f.count}`, h('p', null, f.why), f.ok > 0 && h('p', { class: 'warn' }, `${f.ok} of these got a successful answer.`), f.ips.length > 0 && h('p', { class: 'mono' }, f.ips.map(([a, c]) => `${a} (${c})`).join(', ')), btn('Show the lines', () => { finding_ = f.id; run().then(() => out.scrollIntoView({ block: 'start' })); }, { class: 'quiet slim' }))) : dim('Nothing suspicious was recognised. Only well-known patterns are checked.'),
      d.timeline && [h('h3', { class: 'gap' }, 'Timeline'), timeline(d.timeline)], d.ips.length > 0 && [h('h3', { class: 'gap' }, `Addresses (${d.distinct})`), bars(d.ips, k => { ip.value = k; run(); })], d.status.length > 0 && [h('h3', { class: 'gap' }, 'Status codes'), bars(d.status, k => { st.value = k; run(); })], d.paths.length > 0 && [h('h3', { class: 'gap' }, 'Pages'), bars(d.paths, k => { has.value = k; run(); })], d.users.length > 0 && [h('h3', { class: 'gap' }, 'Names in failed sign-ins'), bars(d.users, k => { has.value = k; run(); })], d.programs.length > 0 && [h('h3', { class: 'gap' }, 'Programs'), bars(d.programs)],
      h('h3', { class: 'gap' }, 'Filter'), h('div', { class: 'row nowrap end' }, h('div', { class: 'grow' }, field('Address', ip)), h('div', { class: 'grow' }, field('Status', st))), field('Text', has), row(btn('Apply', run, { class: 'primary' }), caseButton(() => ({ tool: 'Log analyser', title: `Analysis of ${name}`, target: d.path || name, text: [`${d.format}, ${d.parsed} of ${d.read} lines understood`, d.timeline && !d.timeline.clock_only && `From ${utc(d.timeline.first)} to ${utc(d.timeline.last)}`, ...d.findings.map(f => `${f.title}: ${f.count}${f.ips.length ? ' from ' + f.ips.map(x => x[0]).join(', ') : ''}. ${f.why}`), 'Top addresses: ' + d.ips.slice(0, 5).map(x => `${x[0]} (${x[1]})`).join(', '), filt && `\nFiltered lines (${d.matched})\n` + d.matches.slice(0, 40).map(m => m.text).join('\n')].filter(Boolean).join('\n'), indicators: [...new Set(d.findings.flatMap(f => f.ips.map(x => x[0])))] }))));
  }
  for (const x of [ip, st, has]) onEnter(x, run);
  fill(el, field('Log', src), box, row(btn('Analyse', () => { if (!src.value) { if (!text.value.trim()) { note.textContent = 'Paste some lines, or choose a log above.'; return; } load({ text: text.value }); } else if (body) run(); }, { class: 'primary', icon: 'search' })), note, out);
  return p => { if (p.path) { box.hidden = true; load({ path: p.path }); } };
}

export function system(el) {
  const r = runner('Check again', async out => {
    const d = await get('/api/sec/check'), n = d.items.filter(i => i.level === 'bad' || i.level === 'warn').length;
    fill(out, dim(n ? `${n} thing${n > 1 ? 's' : ''} to look at. Nothing was changed.` : 'No problems found. Nothing was changed.'), d.items.map(i => finding(i.level, i.title, h('p', null, i.detail), i.fix && btn(i.fix.label, () => openApp(i.fix.app, i.fix.params), { class: 'quiet slim' }), i.fix && i.fix.app === 'terminal' && i.fix.params.run && h('small', { class: 'mono' }, 'Runs: ' + i.fix.params.run))),
      row(caseButton(() => ({ tool: 'System check', title: 'Check of this POCKET OS system', target: 'this device', text: d.items.map(i => `${{ ok: 'Good', info: 'Information', warn: 'Look at this', bad: 'Problem' }[i.level]}: ${i.title}. ${i.detail}`).join('\n') }))));
  }, { icon: 'refresh', wait: 'Looking through settings and your home folder' });
  fill(el, row(r.b), r.note, r.out); r.go();
}
