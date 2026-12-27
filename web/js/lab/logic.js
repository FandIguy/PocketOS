// Calculations with no page and no network: web address analysis, password estimates, random choice, codecs, teaching ciphers.
import { WORDS } from './words.js';

// -- web addresses ---------------------------------------------------------
export function punyDecode(label) {
  if (!/^xn--/i.test(label)) return label;
  const s = label.slice(4).toLowerCase(), d = s.lastIndexOf('-'), out = d > 0 ? [...s.slice(0, d)].map(c => c.codePointAt(0)) : [];
  let n = 128, i = 0, bias = 72, at = d > 0 ? d + 1 : 0;
  while (at < s.length) {
    const old = i;
    for (let w = 1, k = 36; ; k += 36) {
      const c = s.charCodeAt(at++), v = c >= 48 && c <= 57 ? c - 22 : c >= 97 && c <= 122 ? c - 97 : 99;
      if (v > 35 || i > 0x7ffffff) return null;
      i += v * w; const t = k <= bias ? 1 : k >= bias + 26 ? 26 : k - bias;
      if (v < t) break; w *= 36 - t;
    }
    let x = old === 0 ? Math.floor((i - old) / 700) : Math.floor((i - old) / 2), k = 0; const len = out.length + 1;
    x += Math.floor(x / len); while (x > 455) { x = Math.floor(x / 35); k += 36; }
    bias = k + Math.floor(36 * x / (x + 38)); n += Math.floor(i / len); i %= len;
    if (n > 0x10ffff || out.length > 63) return null;
    out.splice(i++, 0, n);
  }
  return String.fromCodePoint(...out);
}
const LOOKS = { а: 'a', е: 'e', о: 'o', р: 'p', с: 'c', у: 'y', х: 'x', і: 'i', ј: 'j', ѕ: 's', һ: 'h', ԁ: 'd', ԛ: 'q', ԝ: 'w', ӏ: 'l', к: 'k', м: 'm', т: 't', в: 'b', н: 'h', г: 'r', α: 'a', ο: 'o', ρ: 'p', ν: 'v', υ: 'u', ι: 'i', κ: 'k', τ: 't', ε: 'e', η: 'n', ω: 'w', ı: 'i', ł: 'l', ø: 'o', đ: 'd', ɑ: 'a', ɡ: 'g', ß: 'b', 0: 'o', 1: 'l', 3: 'e', 5: 's' };
export const skeleton = s => [...s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '')].map(c => LOOKS[c] || c).join('').replace(/rn/g, 'm').replace(/vv/g, 'w').replace(/i/g, 'l');
const BRANDS = 'google apple icloud microsoft office365 outlook paypal amazon facebook instagram whatsapp netflix linkedin github dropbox chase wellsfargo bankofamerica citibank capitalone americanexpress visa mastercard venmo coinbase binance steam roblox discord twitter tiktok youtube yahoo adobe docusign fedex usps walmart target costco ebay spotify openai anthropic hyundai'.split(' ');
const SUFFIX2 = /\.(?:co|com|org|net|gov|ac|edu|gob|or|ne|go)\.[a-z]{2}$/;
export const registrable = host => { const p = host.split('.'); return p.slice(SUFFIX2.test(host) ? -3 : -2).join('.'); };
const SHORT = /^(?:bit\.ly|t\.co|tinyurl\.com|goo\.gl|ow\.ly|is\.gd|buff\.ly|cutt\.ly|rebrand\.ly|shorturl\.at|rb\.gy|tiny\.cc|lnkd\.in|t\.ly)$/;
const TRACK = /^(?:utm_\w+|fbclid|gclid|gbraid|wbraid|dclid|msclkid|mc_[ce]id|igshid|igsh|ttclid|twclid|yclid|_hs\w+|mkt_tok|vero_id|oly_\w+_id|ref_src|s_cid|si|epik)$/i;
const scripts = s => ['Latin', 'Cyrillic', 'Greek', 'Armenian', 'Hebrew', 'Arabic', 'Cherokee', 'Han'].filter(x => new RegExp(`\\p{Script=${x}}`, 'u').test(s));
export const near = (a, b) => {   // one letter added, missing, wrong or swapped
  if (a === b || Math.abs(a.length - b.length) > 1) return false;
  let i = 0; while (i < a.length && a[i] === b[i]) i++;
  return a.slice(i + 1) === b.slice(i + 1) || a.slice(i) === b.slice(i + 1) || a.slice(i + 1) === b.slice(i) || (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));
};
export const refang = s => s.trim().replace(/^h(?:xx|\*\*)p/i, 'http').replace(/\[\.\]|\(\.\)|\[dot\]|\(dot\)/gi, '.').replace(/\[:\/\/\]/g, '://').replace(/\[:\]/g, ':');

export function analyseUrl(raw) {
  const notes = [], say = (lv, title, why) => notes.push({ lv, title, why });
  let text = refang(raw);
  if (!text) throw Error('Paste a web address first.');
  if (/[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/.test(text)) { say('bad', 'Hidden characters', 'The address contains invisible or direction-changing characters. They are used to make an address look different from what it is.'); text = text.replace(/[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g, ''); }
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(text), s = scheme && scheme[1].toLowerCase();
  if (s === 'javascript') return { parts: [['Kind', 'JavaScript, not a web address']], notes: [{ lv: 'bad', title: 'This is program code', why: 'Opening it would run script on the page you are on. Do not open it.' }], params: [], clean: '' };
  if (s === 'data') return { parts: [['Kind', 'A whole document packed into the address']], notes: [{ lv: 'bad', title: 'The page is inside the link', why: 'It comes from no website at all. This is used to show fake sign-in pages.' }], params: [], clean: '' };
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) { text = 'https://' + text; say('info', 'No https:// at the start', 'It was read as if it started with https://'); }
  let u; try { u = new URL(text); } catch { throw Error('This is not a complete web address. It needs at least a name like example.com.'); }
  const host = u.hostname.replace(/^\[|\]$/g, ''), rawHost = (/^[a-z][a-z0-9+.-]*:\/\/([^/?#\\]*)/i.exec(text)[1] || '').replace(/^.*@/, '').replace(/:\d*$/, '').toLowerCase();
  const isIp = /^[0-9.]+$/.test(host) || host.includes(':'), labels = host.split('.'), uni = labels.map(l => punyDecode(l) ?? l), uhost = uni.join('.');
  const reg = isIp ? host : registrable(host), ureg = isIp ? host : registrable(uhost), main = ureg.split('.')[0];
  if (!/^https?:$/.test(u.protocol)) say('warn', `The scheme is ${u.protocol}//`, 'This is not a normal web page. It may open another app.');
  else if (u.protocol === 'http:') say('warn', 'Not encrypted', 'With http:// anyone on the network can read and change the page.');
  if (u.username || u.password) say('bad', 'Text before an @ sign', `“${u.username.slice(0, 60)}” is a user name, not the website. The real website is ${host}. Real links almost never do this.`);
  if (/\\/.test(raw)) say('warn', 'Backslashes', 'Browsers read a backslash as a slash, but other programs do not. That can hide the real website.');
  if (isIp) { say('warn', 'A number instead of a name', 'Public websites use names. A bare address is normal only for your own devices.'); if (rawHost && !host.includes(':') && rawHost !== host) say('bad', 'A disguised address', `“${rawHost}” is another way to write ${host}.`); }
  if (labels.some(l => /^xn--/.test(l))) {
    say('warn', 'International letters in the name', `The name is shown as ${uhost}. In its plain form it is ${host}.`);
    const mixed = uni.find(l => { const x = scripts(l); return x.length > 1 && !(x.includes('Han') && x.length === 2); });
    if (mixed) say('bad', 'Mixed alphabets', `“${mixed}” combines letters from ${scripts(mixed).join(' and ')}. That is a common way to copy a known name.`);
  }
  if (!isIp) {
    const sk = skeleton(main), hit = BRANDS.find(b => main !== b && skeleton(b) === sk), typo = !hit && BRANDS.find(b => b.length > 4 && near(main, b)), sub = uni.slice(0, -reg.split('.').length), part = !hit && !typo && BRANDS.find(b => b.length > 4 && main !== b && (sub.some(l => l === b || l.split('-').includes(b)) || main.split('-').includes(b)));
    if (hit) say('bad', `Looks like ${hit}`, `“${main}” is not “${hit}”, but it is easy to mistake for it.`);
    else if (typo) say('bad', `One letter away from ${typo}`, `“${main}” is not “${typo}”. It may be a typing mistake that someone registered on purpose.`);
    else if (part) say('warn', `Mentions ${part}`, `The name ${part} appears in the address, but the website belongs to whoever owns ${reg}.`);
    if (labels.length > 5) say('info', 'Many parts in the name', `Only the end counts: ${reg}. Anything before it is chosen freely by its owner.`);
    if (SHORT.test(host)) say('warn', 'A short link', 'It hides where it leads. The Headers tool shows the redirects without opening the page.');
  }
  if (u.port) say('info', `Port ${u.port}`, 'Public websites normally use the standard port. Development servers often do this.');
  if (u.href.length > 300) say('info', 'Very long', `${u.href.length} characters. Long addresses can hide the important part.`);
  if (/%25[0-9a-f]{2}/i.test(u.href)) say('info', 'Encoded twice', 'Part of the address is encoded twice, which can get past simple filters.');
  if (/\.(?:exe|scr|bat|cmd|msi|vbs|ps1|dmg|pkg|apk|jar|iso|lnk|hta|mobileconfig)$/i.test(u.pathname)) say('warn', 'Leads to a program or settings file', 'Only download it if you asked for it.');
  const params = [...u.searchParams].map(([k, v]) => ({ k, v, track: TRACK.test(k), url: /^(?:https?:)?\/\/|^https?%3a/i.test(v) }));
  if (params.some(p => p.url)) say('info', 'Another address inside', 'A parameter holds another address, so this link may forward you there.');
  if (params.some(p => /^(?:pass|password|passwd|pwd|token|access_token|api_?key|secret|session|sid|auth)$/i.test(p.k) && p.v)) say('warn', 'A secret in the address', 'Addresses end up in histories, logs and screenshots. If this is yours, do not share the link.');
  const tr = params.filter(p => p.track).length; if (tr) say('info', `${tr} tracking parameter${tr > 1 ? 's' : ''}`, 'They tell the site where you came from. The page works without them.');
  if (!notes.some(n => n.lv === 'bad' || n.lv === 'warn')) say('ok', 'Nothing unusual in the address itself', 'That says nothing about what the page contains.');
  const c = new URL(u.href); params.filter(p => p.track).forEach(p => c.searchParams.delete(p.k));
  return { parts: [['Website', isIp ? host : reg], ureg !== reg && ['Shown as', ureg], ['Full name', host], ['Scheme', u.protocol.replace(':', '')], u.port && ['Port', u.port], (u.username || u.password) && ['User name', u.username + (u.password ? ' with a password' : '')], ['Path', u.pathname], u.hash && ['Fragment', u.hash]].filter(Boolean), notes, params, clean: tr ? c.href : '', host, href: u.href };
}

// -- passwords ---------------------------------------------------------------
const COMMON = '123456 password 123456789 12345678 12345 qwerty 1234567 111111 123123 abc123 1234567890 password1 iloveyou 1234 000000 qwerty123 admin letmein welcome monkey dragon football sunshine master princess login solo passw0rd starwars shadow superman michael ashley bailey mustang baseball access flower hottie loveme zaq1zaq1 trustno1 jordan harley ranger buster hunter soccer batman andrew tigger charlie robert thomas hockey killer george pepper jessica jennifer joshua daniel nicole freedom whatever computer internet cookie summer winter spring autumn secret test test123 guest root toor changeme default pass pokemon naruto samsung iphone google qwertyuiop asdfghjkl zxcvbnm 1q2w3e4r 1qaz2wsx q1w2e3r4 qazwsx asdf asdfgh 654321 666666 121212 112233 696969 777777 888888 999999 555555 7777777 11111111 987654321 159753 147258369 aaaaaa liverpool chelsea arsenal hannah maggie chocolate cheese banana orange purple yellow silver golden diamond matrix phoenix corvette ferrari mercedes hyundai toyota jackson michelle amanda justin matthew andrea lovely family friends forever babygirl blink182 metallica slipknot nirvana eminem hello hello123 welcome1 letmein1 admin123 administrator love lovers jesus angel angels blessed heaven zxcvbn qwer1234 mypassword p@ssw0rd p@ssword'.split(' ');
// Names and places are tried right after the common passwords.
const NAMES = 'james john robert michael william david richard joseph thomas charles christopher daniel matthew anthony mark donald steven paul andrew joshua kenneth kevin brian george timothy ronald jason edward jeffrey ryan jacob gary nicholas eric jonathan stephen larry justin scott brandon benjamin samuel gregory alexander patrick frank raymond jack dennis jerry tyler aaron jose adam nathan henry zachary douglas peter kyle noah ethan jeremy walter christian keith roger terry austin sean gerald carl dylan harold jordan jesse bryan lawrence arthur gabriel bruce logan billy joe alan juan elijah willie albert wayne randy vincent mason roy ralph bobby russell bradley philip eugene liam oliver lucas aiden jackson carter owen luke connor hunter cody corey cory derek travis chad shane trevor mary patricia jennifer linda elizabeth barbara susan jessica sarah karen lisa nancy betty sandra margaret ashley kimberly emily donna michelle carol amanda melissa deborah stephanie rebecca laura sharon cynthia dorothy amy kathleen angela shirley emma brenda pamela nicole anna samantha katherine christine helen debra rachel carolyn janet maria catherine heather diane olivia julie joyce victoria ruth virginia lauren kelly christina joan evelyn judith andrea hannah megan cheryl jacqueline martha madison teresa gloria sara janice ann kathryn abigail sophia frances jean alice judy isabella julia grace amber denise danielle marilyn beverly charlotte natalie theresa diana brittany doris kayla alexis lori marie mia ava chloe zoe lily ella leah molly paige taylor morgan sydney jasmine courtney vanessa erica erin holly tiffany crystal carlos luis miguel ahmed mohammed muhammad ali omar ivan sergei hans pierre marco luca giovanni raj priya wei chen smith johnson williams brown jones garcia miller davis rodriguez martinez hernandez lopez gonzalez wilson anderson moore martin lee perez thompson white harris sanchez clark ramirez lewis robinson walker young allen king wright torres nguyen hill flores green adams nelson baker hall rivera campbell mitchell roberts gomez phillips evans turner diaz parker cruz edwards collins reyes stewart morris morales murphy cook rogers gutierrez ortiz cooper peterson bailey reed howard ramos kim cox ward richardson watson brooks chavez wood bennett gray mendoza ruiz hughes price alvarez castillo sanders patel myers long ross foster jimenez alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho illinois indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana nebraska nevada newjersey newmexico newyork ohio oklahoma oregon pennsylvania tennessee texas utah vermont washington wisconsin wyoming london paris berlin madrid rome tokyo toronto chicago houston phoenix philadelphia dallas boston seattle denver detroit miami atlanta minneapolis stpaul portland lasvegas losangeles sandiego america canada mexico england scotland ireland france germany spain italy india china japan brazil australia russia vikings packers cowboys steelers yankees lakers eagles bears patriots raiders broncos twins hyundai toyota honda chevy mercedes corvette january february march april june july august september october november december monday tuesday wednesday thursday friday saturday sunday'.split(' ');
const ROWS = ['`1234567890-=', 'qwertyuiop[]\\', 'asdfghjkl;\'', 'zxcvbnm,./', 'abcdefghijklmnopqrstuvwxyz', '1qaz2wsx3edc4rfv5tgb6yhn7ujm8ik', 'qazwsxedcrfvtgbyhnujmikolp'];
const LEET = { 0: 'o', 1: 'l', 3: 'e', 4: 'a', 5: 's', 7: 't', '@': 'a', $: 's', '!': 'i' };
let dict = null;
export function strength(pw) {
  const n = Math.min(pw.length, 128); if (!n) return null;
  if (!dict) { dict = new Map(); WORDS.forEach(w => dict.set(w, Math.log2(WORDS.length))); NAMES.forEach(w => dict.set(w, 9)); COMMON.forEach((w, i) => dict.set(w, Math.log2(i + 2))); }
  const pool = (/[a-z]/.test(pw) ? 26 : 0) + (/[A-Z]/.test(pw) ? 26 : 0) + (/\d/.test(pw) ? 10 : 0) + (/[ -/:-@[-`{-~]/.test(pw) ? 33 : 0) + (/[^\x20-\x7e]/.test(pw) ? 100 : 0);
  const each = Math.log2(pool), low = pw.toLowerCase(), leet = [...low].map(c => LEET[c] || c).join('');
  // The cheapest way to build the password out of guessable pieces.
  const cost = [0], from = [];
  const offer = (i, j, bits, why) => { const c = cost[i] + bits; if (cost[j] == null || c < cost[j]) { cost[j] = c; from[j] = { i, why }; } };
  for (let i = 0; i < n; i++) {
    offer(i, i + 1, each, null);
    for (let j = i + 3; j <= n && j - i <= 20; j++) {
      const a = low.slice(i, j), b = leet.slice(i, j), hit = dict.get(a) ?? (b !== a && dict.has(b) ? dict.get(b) + 1 : null);
      if (hit != null) offer(i, j, hit + (/[A-Z]/.test(pw.slice(i, j)) ? 1 : 0) + 1, COMMON.includes(a) || COMMON.includes(b) ? 'common password' : NAMES.includes(a) || NAMES.includes(b) ? 'name or place' : 'common word');
      if (/^(?:19|20)\d\d$/.test(a)) offer(i, j, 6.6, 'year');
      if (ROWS.some(r => r.includes(a) || [...r].reverse().join('').includes(a))) offer(i, j, 5 + Math.log2(j - i), 'keyboard or alphabet run');
      if (/^(.)\1+$/.test(a)) offer(i, j, each + Math.log2(j - i), 'repeated character');
      for (const k of [2, 3, 4, 5, 6]) if ((j - i) % k === 0 && j - i > k && a === a.slice(0, k).repeat((j - i) / k)) offer(i, j, k * each + 2, 'repeated piece');
    }
  }
  // One word, a year or number, a symbol: guessing programs try this shape first, whatever the word is.
  const shape = /^[a-z]{3,16}(?:(?:19|20)\d\d|\d{1,4})[^a-z0-9]{0,2}$/i.test(pw) && /[aeiouy]/i.test(pw) && !/[^aeiouy\d\W]{5}/i.test(pw);
  const bits = shape ? Math.min(cost[n], 42) : cost[n], why = new Set(); for (let j = n; j > 0; j = from[j].i) if (from[j].why) why.add(from[j].why); if (shape) why.add('word and number');
  return { bits: Math.round(bits), length: pw.length, pool, patterns: [...why], level: bits < 30 ? 0 : bits < 45 ? 1 : bits < 60 ? 2 : bits < 78 ? 3 : 4, exact: COMMON.includes(low) };
}
export const crackTime = (bits, rate) => { const s = 2 ** (bits - 1) / rate; return s < 1 ? 'less than a second' : s < 90 ? Math.round(s) + ' seconds' : s < 5400 ? Math.round(s / 60) + ' minutes' : s < 129600 ? Math.round(s / 3600) + ' hours' : s < 5.2e6 ? Math.round(s / 86400) + ' days' : s < 6.3e7 ? Math.round(s / 2.63e6) + ' months' : s < 3.15e10 ? Math.round(s / 3.156e7).toLocaleString('en') + ' years' : s < 3.15e13 ? Math.round(s / 3.156e10).toLocaleString('en') + ' thousand years' : s < 3.15e16 ? Math.round(s / 3.156e13).toLocaleString('en') + ' million years' : 'over a billion years'; };

// Every value equally likely: numbers in the uneven tail are thrown away, not folded back.
export function randomBelow(n) { const lim = Math.floor(2 ** 32 / n) * n, a = new Uint32Array(1); do crypto.getRandomValues(a); while (a[0] >= lim); return a[0] % n; }
export function makePassword(len, { lower = true, upper = true, digits = true, symbols = true, clear = true } = {}) {
  let sets = [lower && 'abcdefghijklmnopqrstuvwxyz', upper && 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', digits && '0123456789', symbols && '!#$%&*+-=?@^_~.,:;'].filter(Boolean);
  if (clear) sets = sets.map(s => s.replace(/[Il1O0o]/g, ''));
  if (!sets.length) throw Error('Choose at least one kind of character.');
  const all = sets.join('');
  for (;;) { let s = ''; for (let i = 0; i < len; i++) s += all[randomBelow(all.length)]; if (sets.every(x => [...s].some(c => x.includes(c)))) return { text: s, bits: Math.floor(len * Math.log2(all.length)) }; }
}
export function makePhrase(count, { sep = '-', caps = false, number = false } = {}) {
  const w = Array.from({ length: count }, () => { const x = WORDS[randomBelow(WORDS.length)]; return caps ? x[0].toUpperCase() + x.slice(1) : x; }); let bits = count * Math.log2(WORDS.length);
  if (number) { const i = randomBelow(count); w[i] += randomBelow(100); bits += Math.log2(100 * count); }
  return { text: w.join(sep), bits: Math.floor(bits) };
}

// -- codecs ----------------------------------------------------------------
export const toBytes = s => new TextEncoder().encode(s);
export const fromBytes = b => new TextDecoder('utf-8', { fatal: true }).decode(b);
export const b64 = b => { let r = ''; for (let i = 0; i < b.length; i += 8192) r += String.fromCharCode(...b.subarray(i, i + 8192)); return btoa(r); };
export const unb64 = s => Uint8Array.from(atob(s.replace(/\s/g, '').replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
export const hex = b => [...b].map(x => x.toString(16).padStart(2, '0')).join('');
export const unhex = s => { const t = s.replace(/0x|[\s:,-]/gi, ''); if (t.length % 2 || /[^0-9a-f]/i.test(t)) throw Error('Hex uses pairs of the digits 0 to 9 and a to f.'); return Uint8Array.from(t.match(/../g) || [], x => parseInt(x, 16)); };

export function decodeJwt(t) {
  const p = t.trim().replace(/^Bearer\s+/i, '').split('.');
  if (p.length === 5) throw Error('This token is encrypted (JWE), so its content cannot be read without the key.');
  if (p.length !== 3) throw Error('A token has three parts separated by dots.');
  const part = (s, n) => { try { const v = JSON.parse(fromBytes(unb64(s))); if (!v || typeof v !== 'object') throw 0; return v; } catch { throw Error(`The ${n} is not readable. Copy the whole token.`); } };
  const head = part(p[0], 'first part (header)'), body = part(p[1], 'second part (content)'), notes = [], say = (lv, title, why) => notes.push({ lv, title, why }), alg = String(head.alg || ''), now = Date.now() / 1000, day = x => new Date(x * 1000).toLocaleString();
  if (/^none$/i.test(alg) || !alg) say('bad', 'No signature', 'The algorithm is “none”, so anyone can change this token. A server must refuse it.');
  else if (!p[2]) say('bad', 'The signature is missing', `The header promises ${alg}, but the third part is empty.`);
  else if (/^HS/.test(alg)) say('info', `Signed with a shared secret (${alg})`, 'Everyone who can check it can also make new ones. Keep the secret long and random.');
  else say('info', `Signed with a private key (${alg})`, 'Checking it needs the public key of the issuer. This tool does not do that.');
  if (head.jku || head.x5u || head.jwk) say('warn', 'The token names its own key', 'A server that trusts this without a list of allowed keys accepts forged tokens.');
  if (typeof head.kid === 'string' && /[/\\'";]|\.\./.test(head.kid)) say('warn', 'Odd key name', 'The kid value contains characters used in attacks on files or databases.');
  if (typeof body.exp === 'number') say(body.exp < now ? 'warn' : 'ok', body.exp < now ? 'Expired' : 'Not expired', `It ${body.exp < now ? 'ran out' : 'is valid until'} ${body.exp < now ? 'on ' : ''}${day(body.exp)}.`); else say('warn', 'No expiry', 'Without exp, a stolen token works for as long as the server accepts the key.');
  if (typeof body.nbf === 'number' && body.nbf > now) say('warn', 'Not valid yet', `It starts on ${day(body.nbf)}.`);
  if (typeof body.exp === 'number' && typeof body.iat === 'number' && body.exp - body.iat > 86400 * 30) say('info', 'Lives longer than a month', 'Short-lived tokens limit the damage when one is stolen.');
  if (Object.keys(body).some(k => /pass|secret|ssn|card/i.test(k))) say('warn', 'Private-looking content', 'The content of a token is only encoded, not encrypted. Anyone who sees it can read it.');
  return { head, body, notes, alg, times: ['iat', 'nbf', 'exp', 'auth_time'].filter(k => typeof body[k] === 'number').map(k => [k, day(body[k])]) };
}

// -- encryption with the browser's own cryptography --------------------------
export const canEncrypt = () => !!(globalThis.crypto && crypto.subtle);
const ITER = 600000;
const aes = async (pw, salt, n) => crypto.subtle.deriveKey({ name: 'PBKDF2', salt, iterations: n, hash: 'SHA-256' }, await crypto.subtle.importKey('raw', toBytes(pw), 'PBKDF2', false, ['deriveKey']), { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
export async function seal(text, pw) {
  const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12)), c = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, await aes(pw, salt, ITER), toBytes(text))), all = new Uint8Array(28 + c.length);
  all.set(salt); all.set(iv, 16); all.set(c, 28); return { text: 'pos1.' + b64(all), salt: hex(salt), iv: hex(iv), size: c.length };
}
export async function unseal(box, pw) {
  const t = box.trim(); let a; try { if (!t.startsWith('pos1.')) throw 0; a = unb64(t.slice(5)); if (a.length < 44) throw 0; } catch { throw Error('That is not text encrypted here. It starts with pos1.'); }
  try { return fromBytes(new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: a.slice(16, 28) }, await aes(pw, a.slice(0, 16), ITER), a.slice(28)))); }
  catch { throw Error('Wrong password, or the text was changed. AES-GCM cannot tell which, and shows nothing in either case.'); }
}

// -- teaching ciphers: all three are broken -----------------------------------
const shift = (c, k) => { const b = c >= 'a' && c <= 'z' ? 97 : c >= 'A' && c <= 'Z' ? 65 : 0; return b ? String.fromCharCode((c.charCodeAt(0) - b + k % 26 + 26) % 26 + b) : c; };
export const caesar = (s, k) => [...s].map(c => shift(c, k)).join('');
export const vigenere = (s, key, dir = 1) => { const k = [...key.toLowerCase().replace(/[^a-z]/g, '')].map(c => c.charCodeAt(0) - 97); if (!k.length) throw Error('The key needs at least one letter.'); let i = 0; return [...s].map(c => /[a-z]/i.test(c) ? shift(c, dir * k[i++ % k.length]) : c).join(''); };
export const xor = (b, key) => { const k = toBytes(key); if (!k.length) throw Error('Enter a key.'); return b.map((x, i) => x ^ k[i % k.length]); };
const FREQ = [8.2, 1.5, 2.8, 4.3, 12.7, 2.2, 2, 6.1, 7, .15, .77, 4, 2.4, 6.7, 7.5, 1.9, .1, 6, 6.3, 9.1, 2.8, 1, 2.4, .15, 2, .07];
export const english = s => { const l = s.toLowerCase().replace(/[^a-z]/g, ''), n = l.length || 1, c = Array(26).fill(0); for (const x of l) c[x.charCodeAt(0) - 97]++; return c.reduce((a, x, i) => a + (x - n * FREQ[i] / 100) ** 2 / (n * FREQ[i] / 100), 0); };
export const breakCaesar = s => Array.from({ length: 26 }, (_, k) => ({ k, text: caesar(s, -k) })).map(x => ({ ...x, score: english(x.text) })).sort((a, b) => a.score - b.score);

export function cidr(v) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\/(\d{1,2})$/.exec(v.trim()); if (!m || m.slice(1, 5).some(x => +x > 255) || +m[5] > 32) throw Error('Write it like 192.168.1.20/24.');
  const ip = m.slice(1, 5).reduce((a, x) => a * 256 + +x, 0), size = 2 ** (32 - m[5]), net = Math.floor(ip / size) * size, s = n => [24, 16, 8, 0].map(k => Math.floor(n / 2 ** k) % 256).join('.');
  return { network: s(net), last: s(net + size - 1), mask: s(2 ** 32 - size), count: size, usable: size > 2 ? size - 2 : size, first: s(size > 2 ? net + 1 : net), end: s(size > 2 ? net + size - 2 : net + size - 1), private: /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(s(ip)), loop: s(ip).startsWith('127.'), bits: +m[5] };
}
