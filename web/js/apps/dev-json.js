// JSON with positions: exact error places, and an editable tree that keeps every number as it was written.
import { h, fill, icon, ibtn, btn, menu, dialog, field, select } from '../ui.js';

class Bad extends Error { constructor(m, at) { super(m); this.at = at; } }
export const place = (text, at) => { const l = text.slice(0, at).split('\n'); return { line: l.length, col: l[l.length - 1].length + 1 }; };
// { root } or { error: { message, at, line, col } }. Nodes: { t: 'object', items: [{ k, v }] }, { t: 'array', items: [{ v }] }, { t: 'string', v }, { t: 'number', v: raw text }, { t: 'boolean', v }, { t: 'null' }.
export function parse(text) {
  let i = 0, deep = 0;
  const ws = () => { while (i < text.length && ' \t\n\r'.includes(text[i])) i++; if (text[i] === '/' && /[/*]/.test(text[i + 1])) throw new Bad('JSON has no comments. Remove this one.', i); };
  const show = c => c === undefined ? 'the end of the text' : c === '\n' ? 'the end of the line' : `“${c}”`;
  const str = () => {
    const s = i++; for (;; i++) {
      const c = text[i]; if (c === undefined || c === '\n') throw new Bad('This text is missing its closing quote.', s);
      if (c === '"') break; if (c < ' ') throw new Bad('A tab or other control character must be written as an escape, such as \\t.', i);
      if (c === '\\') { if (text[i + 1] === 'u' ? !/^[0-9a-f]{4}$/i.test(text.slice(i + 2, i + 6)) : !/["\\/bfnrt]/.test(text[i + 1] || ' ')) throw new Bad('That is not a valid escape. For a plain backslash write \\\\.', i); i++; }
    } i++; return JSON.parse(text.slice(s, i));
  };
  const val = () => {
    if (++deep > 400) throw new Bad('This is nested more than 400 levels deep.', i);
    ws(); const c = text[i], s = i; let n;
    if (c === '"') n = { t: 'string', v: str() };
    else if (c === '{' || c === '[') {
      const obj = c === '{', end = obj ? '}' : ']'; n = { t: obj ? 'object' : 'array', items: [] }; i++; ws();
      if (text[i] === end) i++; else for (;;) {
        ws(); const it = {};
        if (obj) { if (text[i] !== '"') throw new Bad(text[i] === "'" ? 'Names need double quotes, not single ones.' : /[\w$]/.test(text[i] || '') ? 'Names need double quotes around them.' : `Expected a name in double quotes, not ${show(text[i])}.`, i); it.k = str(); ws(); if (text[i] !== ':') throw new Bad(`Expected a colon after “${it.k.slice(0, 40)}”, not ${show(text[i])}.`, i); i++; }
        it.v = val(); n.items.push(it); ws();
        if (text[i] === end) { i++; break; }
        if (text[i] !== ',') throw new Bad(text[i] === undefined ? `Missing ${end}. The ${n.t} opened on line ${place(text, s).line} is never closed.` : `Expected a comma or ${end}, not ${show(text[i])}.`, i);
        const comma = i++; ws(); if (text[i] === end) throw new Bad('Remove this comma: nothing follows it.', comma);
      }
    } else {
      const m = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.])/.exec(text.slice(i, i + 400)), w = /^(true|false|null)\b/.exec(text.slice(i, i + 6));
      if (m) { i += m[0].length; n = { t: 'number', v: m[0] }; } else if (w) { i += w[0].length; n = w[0] === 'null' ? { t: 'null' } : { t: 'boolean', v: w[0] === 'true' }; }
      else throw new Bad(c === undefined ? 'A value is missing at the end.' : c === "'" ? 'Text needs double quotes, not single ones.' : /[-\d.+]/.test(c) ? 'That is not a valid number.' : /[a-z_$]/i.test(c) ? `“${/^[\w$]+/.exec(text.slice(i, i + 40))[0]}” is not a JSON value. Text needs double quotes.` : `Expected a value, not ${show(c)}.`, i);
    }
    deep--; return n;
  };
  try { const root = val(); ws(); if (i < text.length) throw new Bad('There is something after the end of the JSON.', i); return { root }; }
  catch (e) { if (!(e instanceof Bad)) throw e; return { error: { message: e.message, at: e.at, ...place(text, e.at) } }; }
}
export function write(n, ind = 2, pad = '') {
  const nl = ind ? '\n' : '', p = pad + (typeof ind === 'string' ? ind : ' '.repeat(ind)), sep = ind ? ': ' : ':';
  if (n.t === 'object' || n.t === 'array') { if (!n.items.length) return n.t === 'object' ? '{}' : '[]'; const o = n.t === 'object'; return (o ? '{' : '[') + nl + n.items.map(x => p + (o ? JSON.stringify(x.k) + sep : '') + write(x.v, ind, p)).join(',' + nl) + nl + pad + (o ? '}' : ']'); }
  return n.t === 'string' ? JSON.stringify(n.v) : n.t === 'null' ? 'null' : String(n.v);
}
const TYPES = [['string', 'Text'], ['number', 'Number'], ['boolean', 'True or false'], ['null', 'Null'], ['object', 'Object'], ['array', 'List']];
export const brief = n => n.t === 'object' ? `${n.items.length} name${n.items.length === 1 ? '' : 's'}` : n.t === 'array' ? `${n.items.length} item${n.items.length === 1 ? '' : 's'}` : write(n);

// Draws the tree into el. onchange() runs after every edit, with the nodes already changed.
export function tree(el, root, onchange) {
  const open = new Set([root]), shown = new Map(), box = n => n.t === 'object' || n.t === 'array';
  const redraw = () => { fill(el, row({ v: root }, null, 0)); }, done = () => { redraw(); onchange(); };
  const edit = async (item, parent, add) => {
    const v = item.v, named = parent && parent.t === 'object', k = h('input', { value: item.k ?? '', autocapitalize: 'off', autocomplete: 'off', spellcheck: false }), t = select(TYPES, v.t, () => sync()), txt = h('textarea', { rows: 3, value: v.t === 'string' || v.t === 'number' ? String(v.v) : '', spellcheck: false, autocapitalize: 'off' }), bool = select([['true', 'true'], ['false', 'false']], String(v.t === 'boolean' ? v.v : true)), vf = field('Value', txt), bf = field('Value', bool);
    const sync = () => { vf.hidden = t.value !== 'string' && t.value !== 'number'; bf.hidden = t.value !== 'boolean'; }; sync();
    return dialog({ title: add ? 'Add a value' : 'Edit value', body: [named && field('Name', k), field('Type', t), vf, bf], onopen: () => (named && add ? k : vf.hidden ? t : txt).focus(), actions: [{ label: 'Cancel' }, { label: add ? 'Add' : 'Change', class: 'primary', run: () => {
      if (named && parent.items.some(x => x !== item && x.k === k.value)) throw Error('That name is already used here.');
      let n = v; if (t.value === 'string') n = { t: 'string', v: txt.value }; else if (t.value === 'number') { const p = parse(txt.value.trim()); if (!p.root || p.root.t !== 'number') throw Error('Enter a number such as 12, -0.5 or 1e6.'); n = p.root; } else if (t.value === 'boolean') n = { t: 'boolean', v: bool.value === 'true' }; else if (t.value !== v.t) n = t.value === 'null' ? { t: 'null' } : { t: t.value, items: box(v) ? v.items.map((x, i) => ({ k: x.k ?? String(i), v: x.v })) : [] };
      if (named) item.k = k.value; item.v = n; if (open.has(v)) open.add(n); if (item === top) { root = n; api.root = n; open.add(n); } if (add) parent.items.push(item); done();
    } }] });
  };
  const top = {}, api = { root, all: on => { open.clear(); open.add(api.root); if (on) { let c = 0; const go = n => { if (box(n) && c++ < 500) { open.add(n); n.items.forEach(x => go(x.v)); } }; go(api.root); } redraw(); } };
  const row = (item, parent, d) => {
    const n = item.v, b = box(n), on = open.has(n), lim = shown.get(n) || 200, it = parent ? item : Object.assign(top, item);
    const add = () => { open.add(n); return edit({ k: '', v: { t: 'string', v: '' } }, n, true); };
    const line = h('div', { class: 'jt', style: { paddingLeft: Math.min(d, 12) * 14 + 'px' } }, h('button', { type: 'button', class: 'jt-m', 'aria-expanded': b ? on : null, onclick: () => { if (!b) return edit(it, parent); on ? open.delete(n) : open.add(n); redraw(); } },
      b ? icon(on ? 'down' : 'fwd', 15) : h('i'), parent && h('b', null, parent.t === 'object' ? item.k : parent.items.indexOf(item)), h('span', { class: 'j-' + n.t }, b ? brief(n) : brief(n).slice(0, 300))),
    b && ibtn('plus', 'Add to ' + (parent ? item.k ?? 'this item' : 'the top level'), add, { size: 16 }), ibtn('more', 'Change ' + (parent ? item.k ?? 'item' : 'the top level'), e => { const l = parent && parent.items, i = l && l.indexOf(item); menu(e.currentTarget, [{ label: 'Edit', icon: 'docs', run: () => edit(it, parent) }, b && { label: 'Add a value', icon: 'plus', run: add }, l && { label: 'Duplicate', icon: 'docs', run: () => { const c = { v: parse(write(n)).root }; if (parent.t === 'object') { c.k = item.k + ' copy'; while (l.some(x => x.k === c.k)) c.k += ' copy'; } l.splice(i + 1, 0, c); done(); } }, l && i > 0 && { label: 'Move up', icon: 'up', run: () => { l.splice(i - 1, 0, l.splice(i, 1)[0]); done(); } }, l && i < l.length - 1 && { label: 'Move down', icon: 'down', run: () => { l.splice(i + 1, 0, l.splice(i, 1)[0]); done(); } }, l && '-', l && { label: 'Delete', icon: 'trash', danger: true, run: () => { l.splice(i, 1); done(); } }]); }, { size: 16 }));
    return [line, b && on && n.items.slice(0, lim).map(x => row(x, n, d + 1)), b && on && n.items.length > lim && h('div', { class: 'jt' }, btn(`Show ${Math.min(500, n.items.length - lim)} more of ${n.items.length}`, () => { shown.set(n, lim + 500); redraw(); }, { class: 'quiet' }))];
  };
  redraw(); return api;
}
