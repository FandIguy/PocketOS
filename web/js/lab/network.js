// Security Lab: network tools. All values from the network are shown as text.
import { h, fill, btn, field, select, check, confirmBox, copyText, icon } from '../ui.js';
import { get, post } from '../api.js';
import { local } from '../store.js';
import { inp, area, dim, table, textRows, finding, chip, runner, onEnter, caseButton, utc, when } from './common.js';
import { analyseUrl } from './logic.js';
import { chooseFolder } from '../apps/files.js';

const row = (...k) => h('div', { class: 'row' }, k);
const pair = (a, b, w = '116px') => h('div', { class: 'row nowrap end' }, h('div', { class: 'grow' }, a), h('div', { style: { width: w, flex: 'none' } }, b));

export function addresses(el) {
  const r = runner('Look again', async out => {
    const d = await get('/api/sec/addresses');
    fill(out, d.items.length ? table(d.items.map(i => [`IPv${i.version}`, `${i.address}, ${i.scope}. ${i.source}.`, i.address])) : dim('iSH did not report any address. Check that the phone is connected.'),
      table([['Name', d.hostname], d.interfaces.length && ['Interfaces', d.interfaces.join(', ')], ['DNS servers', d.dns.join(', ') || 'None in /etc/resolv.conf']]),
      h('h3', null, 'What iSH cannot show'), h('ul', { class: 'bul' }, d.missing.map(m => h('li', null, m))),
      row(caseButton(() => ({ tool: 'This device', title: 'Network addresses of this device', target: d.hostname, text: [...d.items.map(i => `${i.address} (${i.scope}) ${i.source}`), 'DNS servers: ' + d.dns.join(', ')].join('\n') }))));
  }, { icon: 'refresh' });
  fill(el, row(r.b), r.note, r.out); r.go();
}

export function dns(el) {
  const n = inp({ placeholder: 'example.com', inputMode: 'url' }), t = select(['A', 'AAAA', 'MX', 'TXT', 'NS', 'CNAME', 'SOA', 'PTR', 'CAA'], 'A'), s = inp({ placeholder: 'Automatic', value: local.get('dnsServer', '') }), f = inp({ placeholder: '1.1.1.1', value: local.get('dnsFallback', '') });
  const r = runner('Look up', async out => {
    local.set('dnsServer', s.value.trim()); local.set('dnsFallback', f.value.trim());
    if (/^[\d.]+$|:/.test(n.value.trim())) t.value = 'PTR';
    const d = await post('/api/sec/dns', { name: n.value, type: t.value, server: s.value, fallback: f.value }), rows = d.answers.map(a => [a.type, a.value + (a.name.toLowerCase() !== d.name.toLowerCase() ? ` (for ${a.name})` : ''), a.value]);
    fill(out, finding(d.rcode ? 'bad' : d.answers.length ? 'ok' : 'info', d.rcode || !d.answers.length ? d.meaning : `${d.answers.length} record${d.answers.length > 1 ? 's' : ''} for ${d.asked}`, `Answered by ${d.server}${d.own ? ', the server this phone uses' : ''} in ${d.ms} ms over ${d.via}.`),
      rows.length > 0 && table(rows), d.answers.length > 0 && dim(`The answer may be reused for ${Math.min(...d.answers.map(a => a.ttl))} seconds.`), !d.answers.length && d.authority.length > 0 && dim(`The zone is managed by ${d.authority[0].name}.`),
      d.damaged && finding('warn', 'The answer was damaged', 'Only the readable part is shown.'), d.note && finding('warn', 'Incomplete', d.note), d.tried.length > 0 && dim('No answer from ' + d.tried.map(x => `${x.server} (${x.error})`).join(', ') + '.'),
      row(caseButton(() => ({ tool: 'DNS lookup', title: `DNS ${d.type} records of ${d.asked}`, target: d.asked, text: textRows([['Status', `${d.status}. ${d.meaning}`], ['Server', d.server], ...d.answers.map(a => [`${a.name} ${a.type}`, `${a.value} (TTL ${a.ttl})`])]), indicators: [d.asked, ...d.answers.filter(a => /^A/.test(a.type)).map(a => a.value)] }))));
  }, { icon: 'search', wait: 'Asking the DNS server' });
  onEnter(n, r.go);
  fill(el, pair(field('Name or address', n), field('Record', t)), h('details', null, h('summary', null, 'DNS server'), h('div', { class: 'tool' }, field('Ask this server', s, 'Leave empty to use the servers of this phone (/etc/resolv.conf).'), field('If they do not answer, ask', f, 'The server you ask learns which name you looked up.'))), row(r.b), r.note, r.out);
  return p => { if (p.name) { n.value = p.name; if (p.type) t.value = p.type; r.go(); } };
}

export function domain(el) {
  const n = inp({ placeholder: 'example.com', inputMode: 'url' });
  const r = runner('Look up', async out => {
    const d = await post('/api/sec/domain', { name: n.value });
    if (!d.found && d.unsure) { fill(out, finding('info', 'The registry’s answer could not be read', `${d.server || 'The registry'} answered in a form POCKET OS does not know. Read it below: it says whether ${d.queried} is registered.`), h('pre', { class: 'cmd' }, d.raw)); return; }
    if (!d.found) { fill(out, finding('info', `${d.queried} is not registered`, `${d.server || 'The registry'} has no entry for it.`), d.raw && h('pre', { class: 'cmd' }, d.raw)); return; }
    const E = d.events || {}, day = v => { const x = Date.parse(v); return isNaN(x) ? v : when(x / 1000); }, made = Date.parse(E.registration), age = isNaN(made) ? null : (Date.now() - made) / 864e5, ends = Date.parse(E.expiration);
    const rows = [['Domain', d.domain || d.queried], ['Registrar', d.registrar || 'Not stated'], E.registration && ['Registered', day(E.registration)], E.expiration && ['Expires', day(E.expiration)], E['last changed'] && ['Changed', day(E['last changed'])], d.nameservers.length && ['Name servers', d.nameservers.join(', ')], d.status.length && ['Status', d.status.join(', ')], d.dnssec != null && ['DNSSEC', d.dnssec ? 'Signed' : 'Not signed'], d.abuse && ['Report abuse to', d.abuse]].filter(Boolean);
    fill(out, age != null && age < 60 && finding('warn', `Registered ${Math.max(0, Math.round(age))} days ago`, 'Very new domains are common in phishing. Many honest ones are new too.'), !isNaN(ends) && ends < Date.now() && finding('warn', 'The registration has run out', 'It may soon belong to someone else.'),
      table(rows), dim(`From ${d.server} over ${d.source}. The owner's name is usually hidden for privacy.`), d.notes.map(x => dim(x)), d.raw && h('details', null, h('summary', null, 'Full WHOIS answer'), h('pre', { class: 'cmd' }, d.raw)),
      row(caseButton(() => ({ tool: 'Domain registration', title: `Registration of ${d.queried}`, target: d.queried, text: textRows([...rows, ['Source', `${d.source}, ${d.server}`]]), indicators: [d.queried] }))));
  }, { icon: 'search', wait: 'Asking the registry. This can take a while' });
  onEnter(n, r.go); fill(el, field('Domain', n), row(r.b), r.note, r.out);
  return p => { if (p.name) { n.value = p.name; r.go(); } };
}

export function connection(el) {
  const n = inp({ placeholder: 'example.com', inputMode: 'url' }), p = inp({ value: '443', inputMode: 'numeric' });
  const r = runner('Test', async out => {
    const d = await post('/api/sec/connect', { host: n.value, port: p.value }), most = Math.max(...d.tries.map(t => t.ms), 1), bad = d.tries.find(t => !t.ok);
    fill(out, finding(d.ok ? 'ok' : bad.state === 'refused' ? 'info' : 'bad', d.ok ? `Connected, ${d.average} ms on average` : bad.state === 'refused' ? 'The host answers, but not on this port' : 'No connection', d.ok ? `${d.host} (${d.ip}, ${d.scope}) port ${d.port}. Fastest ${d.best} ms.` : bad.why),
      h('div', { class: 'bars' }, d.tries.map((t, i) => h('div', null, h('small', null, `Try ${i + 1}`), h('i', { class: t.ok ? '' : 'bad', style: { width: Math.max(2, t.ms / most * 100) + '%' } }), h('small', null, t.ok ? t.ms + ' ms' : t.state === 'refused' ? 'refused' : t.state)))),
      row(caseButton(() => ({ tool: 'Connection test', title: `Connection to ${d.host} port ${d.port}`, target: `${d.host}:${d.port}`, text: textRows([['Address', d.ip], ...d.tries.map((t, i) => [`Try ${i + 1}`, t.ok ? t.ms + ' ms' : t.why])]), indicators: [d.host, d.ip] }))));
  }, { wait: 'Connecting' });
  onEnter(n, r.go); onEnter(p, r.go);
  fill(el, pair(field('Host', n), field('Port', p), '84px'), row(r.b), r.note, r.out, dim('This opens and closes a TCP connection. A normal ping uses ICMP, which iSH cannot send, so a host may be up even though this test fails.'));
}

export function ports(el) {
  const n = inp({ placeholder: '192.168.1.1' }), p = inp({ value: '22, 80, 443', inputMode: 'numbers-and-punctuation' });
  const run = mine => post('/api/sec/ports', { host: n.value, ports: p.value, mine });
  const r = runner('Check ports', async out => {
    let d; try { d = await run(false); }
    catch (e) {
      if (e.code !== 'confirm_own') throw e;
      if (!await confirmBox('Is this your own server?', `${e.message} Checking other people's systems can be against the law. Your answer is kept in the activity list.`, 'I own it or have permission', false)) return 'Nothing was checked.';
      d = await run(true);
    }
    const S = { open: ['Open', 'warn'], refused: ['Closed', ''], timeout: ['No answer', ''], error: ['Error', 'bad'] };
    fill(out, dim(`${d.host} (${d.ip}, ${d.scope})`), h('div', { class: 'plist tight' }, d.items.map(i => h('div', { class: 'pitem' }, h('b', { class: 'port' }, i.port), h('span', { class: 'grow' }, i.name || 'No usual service', h('small', null, i.risk || i.why)), chip(S[i.state][0], S[i.state][1])))),
      dim('Open means something accepts connections. It is not a problem by itself. Close what you do not use.'),
      row(caseButton(() => ({ tool: 'Port check', title: `Ports of ${d.host}`, target: d.host, text: textRows([['Address', d.ip], ...d.items.map(i => [`${i.port} ${i.name}`, i.state])]), indicators: [d.host] }))));
  }, { wait: 'Connecting to each port' });
  onEnter(n, r.go); onEnter(p, r.go);
  fill(el, field('Host', n), field('Ports', p, 'Up to 20, separated by commas. One host at a time.'), row(r.b), r.note, r.out);
}

export function headers(el) {
  const u = inp({ placeholder: 'https://example.com', inputMode: 'url' });
  const r = runner('Inspect', async out => {
    const d = await post('/api/sec/headers', { url: u.value }), last = d.hops[d.hops.length - 1], n = k => d.review.filter(x => k.includes(x.state)).length;
    fill(out, h('h3', null, d.hops.length > 1 ? `Redirects: ${d.hops.length - 1}` : 'Answer'), h('ol', { class: 'hops' }, d.hops.map(x => h('li', null, h('div', { class: 'row' }, chip(x.status, x.status >= 400 ? 'bad' : x.status >= 300 ? 'warn' : 'ok'), h('small', null, `${x.ip}, ${x.ms} ms`)), h('div', { class: 'val mono' }, x.url), x.tls_problem && finding('bad', 'Certificate problem', x.tls_problem.why + ' The headers were read anyway, without sending anything private.')))),
      d.stopped && finding('warn', 'Stopped', d.stopped), h('h3', { class: 'gap' }, 'Security headers'), dim(`${n(['good'])} good, ${n(['weak'])} could be better, ${n(['missing'])} missing. Which ones matter depends on the site: a page without sign-in needs fewer.`),
      d.review.map(x => finding(x.state, x.name, h('p', null, x.why), x.value && h('code', { class: 'hv' }, x.value), x.fix && x.state !== 'good' && h('small', null, 'Suggestion: ' + x.fix))),
      h('details', null, h('summary', null, `All ${last.headers.length} headers`), table(last.headers)),
      row(caseButton(() => ({ tool: 'HTTP headers', title: `Headers of ${d.final}`, target: d.final, text: d.hops.map(x => `${x.status} ${x.url} (${x.ip})`).join('\n') + '\n\n' + last.headers.map(x => x.join(': ')).join('\n') + '\n\nReview\n' + d.review.map(x => `${x.name}: ${x.state}. ${x.why}`).join('\n'), indicators: [d.final, last.ip] }))));
  }, { wait: 'Requesting the page' });
  onEnter(u, r.go); fill(el, field('Web address', u, 'iSH requests the page and reads only the headers. No script runs.'), row(r.b), r.note, r.out);
  return p => { if (p.url) { u.value = p.url; r.go(); } };
}

export function certificate(el) {
  const n = inp({ placeholder: 'example.com', inputMode: 'url' }), p = inp({ value: '443', inputMode: 'numeric' }), pem = area({ rows: 5, placeholder: '-----BEGIN CERTIFICATE-----' });
  const name = x => x.map(([k, v]) => `${k}=${v}`).join(', ') || '(empty)', days = c => Math.round((c.to - Date.now() / 1000) / 86400);
  const show = c => [table([['Issued to', name(c.subject)], ['Names', c.sans.slice(0, 40).join(', ') + (c.sans.length > 40 ? ` and ${c.sans.length - 40} more` : '') || 'None. Browsers need at least one.'], ['Issued by', name(c.issuer)], ['Valid from', utc(c.from)], ['Valid until', `${utc(c.to)} (${days(c) < 0 ? `${-days(c)} days ago` : `${days(c)} days left`})`], ['Key', [c.key.type, c.key.bits && c.key.bits + ' bits', c.key.curve].filter(Boolean).join(', ')], ['Signature', c.signature], c.usage.length && ['For', c.usage.join(', ')], ['Authority', c.ca ? 'Yes, it may sign other certificates' : 'No'], ['Serial', c.serial], ['SHA-256', c.sha256, true]]), c.notes.map(x => finding('warn', x))];
  const text = c => textRows([['Issued to', name(c.subject)], ['Names', c.sans.join(', ')], ['Issued by', name(c.issuer)], ['Valid from', utc(c.from)], ['Valid until', utc(c.to)], ['Key', [c.key.type, c.key.bits, c.key.curve].filter(Boolean).join(' ')], ['Signature', c.signature], ['Serial', c.serial], ['SHA-256', c.sha256]]);
  const r = runner('Inspect', async out => {
    const d = await post('/api/sec/tls', { host: n.value, port: p.value });
    fill(out, finding(d.trusted ? 'ok' : 'bad', d.trusted ? 'Trusted, and valid for this name' : 'Not trusted', d.trusted ? `The chain ends in an authority that iSH trusts. Your browser may trust a different list.` : `${d.problem.why} (${d.problem.reason})`), d.covers === false && finding('bad', 'Wrong name', `${d.host} is not among the names in the certificate.`), d.protocol_note && finding('warn', 'Old protocol', d.protocol_note),
      table([['Server', `${d.host} (${d.ip}) port ${d.port}`], ['Protocol', d.protocol], ['Cipher', d.cipher]]), d.unreadable && dim(d.unreadable), d.cert && show(d.cert), d.chain.length > 0 && h('details', null, h('summary', null, `${d.chain.length} more in the chain`), d.chain.map(c => table([['Issued to', name(c.subject)], ['Issued by', name(c.issuer)], ['Until', utc(c.to)]]))),
      d.cert && row(caseButton(() => ({ tool: 'Certificate check', title: `Certificate of ${d.host}`, target: `${d.host}:${d.port}`, text: textRows([['Trusted', d.trusted ? 'yes' : 'no, ' + d.problem.why], ['Protocol', d.protocol]]) + '\n' + text(d.cert), indicators: [d.host, d.ip, d.cert.sha256] }))));
  }, { wait: 'Connecting' });
  const q = runner('Read it', async out => { const d = await post('/api/sec/cert', { pem: pem.value }); fill(out, show(d.cert), row(caseButton(() => ({ tool: 'Certificate check', title: 'Pasted certificate', text: text(d.cert), indicators: [d.cert.sha256] })))); });
  const file = async () => { const f = await chooseFolder('Choose a certificate file', '~', { files: true }); if (f) { q.note.textContent = ''; const d = await post('/api/sec/cert', { path: f }); fill(q.out, dim(f), show(d.cert), row(caseButton(() => ({ tool: 'Certificate check', title: 'Certificate file', target: f, text: text(d.cert) })))); } };
  onEnter(n, r.go); onEnter(p, r.go);
  fill(el, pair(field('Host', n), field('Port', p), '84px'), row(r.b), r.note, r.out, h('details', null, h('summary', null, 'Read a certificate you already have'), h('div', { class: 'tool' }, field('Certificate', pem), row(q.b, btn('Choose a file', () => file().catch(e => { q.note.textContent = e.message; q.note.className = 'note bad'; }))), q.note, q.out)));
  return x => { if (x.name) { n.value = x.name; r.go(); } };
}

export function url(el, params, open) {
  const u = area({ rows: 3, placeholder: 'Paste a link from an email or message' });
  const r = runner('Analyse', async out => {
    const d = analyseUrl(u.value);
    fill(out, d.notes.map(n => finding(n.lv, n.title, n.why)), table(d.parts), d.params.length > 0 && [h('h3', null, 'Parameters'), table(d.params.map(p => [p.k, h('span', null, p.v || '(empty)', ' ', p.track && chip('tracking', 'warn'), p.url && chip('address')), p.v]))],
      row(d.clean && btn('Copy without tracking', () => copyText(d.clean), { icon: 'docs' }), d.host && btn('Look up the domain', () => open('domain', { name: d.host })), /^https?:/.test(d.href || '') && btn('Show redirects', () => open('headers', { url: d.href })), caseButton(() => ({ tool: 'URL analysis', title: 'Analysis of a web address', target: u.value.trim().slice(0, 500), text: textRows(d.parts) + '\n\n' + d.notes.map(n => `${n.title}. ${n.why}`).join('\n'), indicators: [d.href, d.host].filter(Boolean) }))));
  });
  fill(el, field('Web address', u, 'It is taken apart here in the browser and never opened. Forms like hxxp and example[.]com work too.'), row(r.b), r.note, r.out);
  return p => { if (p.url) { u.value = p.url; r.go(); } };
}

export function activity(el) {
  const load = async () => {
    const { items } = await get('/api/sec/activity');
    fill(el, items.length ? h('div', { class: 'plist tight' }, items.map(i => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, h('b', null, `${i.tool}: ${i.target}`), h('small', null, i.detail)), h('small', { class: 'nw' }, when(i.at))))) : dim('Nothing yet. Lookups, connection tests and port checks appear here.'),
      items.length > 0 && row(btn('Clear the list', async () => { if (await confirmBox('Clear the activity list?', 'The record of your lookups and checks is removed. Cases are not affected.', 'Clear')) { await post('/api/sec/activity/clear', { confirm: true }); load(); } })));
  };
  return load();
}
