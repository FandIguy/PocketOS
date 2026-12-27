// Writing help for Code Studio: words, symbols, snippets.
import { h, fill, btn, ibtn, menu, toast, guard, fail, dialog, confirmBox, field, select } from '../ui.js';
import { get, post } from '../api.js';
import * as C from './cm.js';

// -- words from every open file. words() gives [{ doc }], where doc is a CodeMirror text.
const cache = new WeakMap();
const count = doc => { let m = cache.get(doc); if (!m) { m = new Map(); const t = doc.length > 1e6 ? doc.sliceString(0, 1e6) : doc.toString(); for (const [w] of t.matchAll(/[\p{L}_$][\p{L}\p{N}_$]{2,59}/gu)) if (m.size < 6000 || m.has(w)) m.set(w, (m.get(w) || 0) + 1); cache.set(doc, m); } return m; };
const SHELL = 'alias basename break case cat cd chmod chown command continue cp curl cut date dirname do done echo elif else esac eval exec exit export false find for function getopts grep head if in kill local ls mkdir mv printf pwd read return rm sed set shift sleep sort source sudo tail tar tee test then touch tr trap true umask uniq unset until wait wc while xargs apk pip python3 git'.split(' ');
const wordSource = docs => ctx => {
  const at = ctx.matchBefore(/[\p{L}\p{N}_$]*/u); if (!at || (at.from === at.to && !ctx.explicit) || (at.to - at.from < 2 && !ctx.explicit) || /^\d/.test(at.text)) return null;
  const all = new Map(); for (const d of docs()) for (const [w, n] of count(d)) all.set(w, (all.get(w) || 0) + n);
  if ((all.get(at.text) || 0) < 2) all.delete(at.text);
  return { from: at.from, options: [...all.keys()].map(label => ({ label, type: 'text', boost: -2 })), validFor: /^[\p{L}\p{N}_$]*$/u };
};

// -- snippets
export const lib = { items: [], loaded: null, load(again) { if (!this.loaded || again) this.loaded = get('/api/dev/snippets').then(r => { this.items = r.items; }, e => { this.loaded = null; throw e; }); return this.loaded; } };
const fits = (s, lang) => !s.lang || s.lang === lang || (lang === 'html' && ['css', 'javascript'].includes(s.lang)) || (lang === 'typescript' && s.lang === 'javascript');
const snipSource = lang => ctx => {
  const at = ctx.matchBefore(/[\w-]+/); if (!at || (at.text.length < 2 && !ctx.explicit)) return null;
  const options = lib.items.filter(s => s.prefix && fits(s, lang())).map(s => ({ label: s.prefix, detail: s.name, type: 'keyword', boost: 2, apply: C.snippet(s.body) }));
  if (lang() === 'shell') options.push(...SHELL.map(label => ({ label, type: 'keyword' })));
  return { from: at.from, options, validFor: /^[\w-]*$/ };
};
export const helpers = (docs, lang) => [{ autocomplete: snipSource(lang) }, { autocomplete: wordSource(docs) }];
export function insertSnippet(view, s) { const r = view.state.selection.main; C.snippet(s.body)(view, null, r.from, r.to); view.focus(); }

export async function snippetDialog(view, lang) {
  await lib.load(true); const q = h('input', { type: 'search', placeholder: 'Find a snippet', 'aria-label': 'Find a snippet', autocapitalize: 'off', autocomplete: 'off' }), list = h('div', { class: 'plist tight pickl' }); let close;
  const draw = () => {
    const t = q.value.toLowerCase(), l = lib.items.filter(s => !t || `${s.name} ${s.prefix} ${s.lang}`.toLowerCase().includes(t)), mine = view ? l.filter(s => fits(s, lang)) : l, rest = view ? l.filter(s => !fits(s, lang)) : [];
    const row = s => h('div', { class: 'pitem' }, h('button', { type: 'button', class: 'grow env-m', onclick: () => { if (!view) return edit(s); close(); insertSnippet(view, s); } }, h('span', null, h('b', null, s.name), h('small', null, [C.LANG_NAMES[s.lang] || 'Any language', s.prefix && `type ${s.prefix}`].filter(Boolean).join(', ')))), ibtn('more', 'Change ' + s.name, e => menu(e.currentTarget, [{ label: 'Edit', icon: 'docs', run: () => edit(s) }, { label: 'Duplicate', icon: 'plus', run: () => edit({ ...s, id: null, name: s.name + ' copy' }) }, { label: 'Delete', icon: 'trash', danger: true, run: guard(async () => { if (await confirmBox(`Delete “${s.name}”?`, 'This can’t be undone.', 'Delete')) { await post('/api/dev/snippets/delete', { id: s.id }); await lib.load(true); draw(); } }) }])));
    fill(list, mine.map(row), rest.length > 0 && [h('h3', { class: 'gap' }, 'For other languages'), rest.map(row)], !l.length && h('p', { class: 'dim pad' }, 'No snippet matches.'));
  };
  const edit = async s => { if (await editSnippet(s)) { await lib.load(true).catch(fail); draw(); } };
  q.oninput = draw; draw();
  return dialog({ title: view ? 'Insert a snippet' : 'Snippets', wide: true, body: c => { close = c; return [q, list]; }, actions: [{ label: 'New snippet', run: async () => { const sel = view && view.state.sliceDoc(view.state.selection.main.from, view.state.selection.main.to); await edit({ name: '', prefix: '', lang: view ? lang : '', body: sel || '' }); return false; } }, { label: 'Close' }] });
}
export function editSnippet(s) {
  const n = h('input', { value: s.name, autocomplete: 'off' }), p = h('input', { value: s.prefix, autocapitalize: 'off', autocomplete: 'off', spellcheck: false }), l = select([['', 'Any language'], ...Object.entries(C.LANG_NAMES).filter(([k]) => k !== 'text')], s.lang), b = h('textarea', { rows: 9, value: s.body, spellcheck: false, autocapitalize: 'off', autocorrect: 'off' });
  b.addEventListener('keydown', e => { if (e.key === 'Tab') { e.preventDefault(); b.setRangeText('\t', b.selectionStart, b.selectionEnd, 'end'); } });
  return dialog({ title: s.id ? 'Edit snippet' : 'New snippet', wide: true, body: [field('Name', n), h('div', { class: 'row nowrap' }, h('div', { class: 'grow' }, field('Short name to type', p)), h('div', { class: 'grow' }, field('Language', l))), field('Text', b, 'Mark places to fill in as ${1:name}, ${2:value}. Tab moves to the next one. A tab at the start of a line becomes one step of indentation.')],
    onopen: () => n.focus(), actions: [{ label: 'Cancel' }, { label: 'Save snippet', class: 'primary', run: () => post('/api/dev/snippets/save', { id: s.id || undefined, name: n.value, prefix: p.value, lang: l.value, body: b.value }) }] });
}

// -- symbols
const each = (text, f) => { const out = []; text.split('\n').forEach((l, i) => { const r = l.length < 2000 && f(l, i); if (r) out.push({ line: i + 1, ...r }); }); return out; };
const pad = l => Math.min(6, Math.floor(/^\s*/.exec(l)[0].replace(/\t/g, '    ').length / 2));
const JSWORD = /^(if|for|while|switch|catch|function|return|with|do|else|new|await|typeof)$/;
const by = (re, kind) => l => { const m = re.exec(l); return m && { name: m[2] || m[1], kind: typeof kind === 'function' ? kind(m) : kind, d: pad(l) }; };
const js = l => { let m; if ((m = /^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?(class|interface|enum|type)\s+([\w$]+)/.exec(l))) return { name: m[2], kind: m[1], d: pad(l) }; if ((m = /^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([\w$]+)/.exec(l)) || (m = /^\s*(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*=\s*(?:guard\()?(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[\w$]+\s*=>)/.exec(l))) return { name: m[1], kind: 'function', d: pad(l) }; if ((m = /^\s+(?:(?:static|async|get|set|public|private|protected|readonly)\s+)*[*#]?([\w$]+)\s*\([^;]*\)\s*(?::[^{]+)?\{/.exec(l)) && !JSWORD.test(m[1])) return { name: m[1], kind: 'method', d: pad(l) }; return null; };
const RULES = {
  python: by(/^\s*(?:async\s+)?(def|class)\s+(\w+)/, m => m[1] === 'def' ? 'function' : 'class'), javascript: js, typescript: js,
  css: l => { const m = /^\s*([^{}/*][^{}]*?)\s*\{/.exec(l); return m && { name: m[1].slice(0, 90), kind: m[1][0] === '@' ? 'block' : 'rule', d: pad(l) }; },
  html: l => { const m = /<(h[1-6])\b[^>]*>(.*?)(?:<\/h|$)/i.exec(l); if (m) return { name: m[2].replace(/<[^>]*>/g, '').trim() || m[1], kind: 'heading', d: +m[1][1] - 1 }; const i = /<([\w-]+)\b[^>]*\bid=["']?([\w:-]+)/i.exec(l) || /<(header|nav|main|section|footer|form|script|style|template)\b/i.exec(l); return i && { name: i[2] ? `#${i[2]}` : i[1].toLowerCase(), kind: i[1].toLowerCase(), d: pad(l) }; },
  shell: by(/^\s*(?:function\s+)?([\w-]+)\s*\(\)/, 'function'), go: by(/^(?:func\s+(?:\([^)]*\)\s*)?|type\s+)(\w+)/, 'function'), rust: by(/^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(fn|struct|enum|trait|mod)\s+(\w+)/, m => m[1]), ruby: by(/^\s*(def|class|module)\s+([\w.?!:]+)/, m => m[1]), lua: by(/^\s*(?:local\s+)?function\s+([\w.:]+)/, 'function'),
  sql: by(/^\s*create\s+(?:or\s+replace\s+)?(?:temp\s+)?(table|view|index|trigger)\s+(?:if\s+not\s+exists\s+)?["`[]?([\w.]+)/i, m => m[1].toLowerCase()), ini: by(/^\s*\[([^\]]+)\]/, 'section'), toml: by(/^\s*\[+([^\]]+)\]/, 'table'), yaml: by(/^([\w.-]+)\s*:/, 'key'), json: by(/^ {0,4}\t?"([^"]+)"\s*:/, 'name'), docker: by(/^\s*(FROM\s+\S+(?:\s+AS\s+\S+)?)/i, 'stage'),
};
const clike = l => { let m; if ((m = /^\s*(?:[\w<>]+\s+)*(class|struct|enum|interface|namespace)\s+(\w+)/.exec(l))) return { name: m[2], kind: m[1], d: pad(l) }; m = /^\s*[\w<>:*&,[\]\s]+?[\s*&]([\w:~]+)\s*\([^;]*$/.exec(l); return m && !/^\s*(return|else|if|for|while|switch|new)\b/.test(l) && !JSWORD.test(m[1]) ? { name: m[1], kind: 'function', d: pad(l) } : null; };
for (const k of ['c', 'cpp', 'java', 'csharp', 'kotlin']) RULES[k] = clike;
export function outline(lang, text) {
  if (lang === 'markdown') { let code = false; return each(text, l => { if (/^\s*(```|~~~)/.test(l)) code = !code; const m = !code && /^(#{1,6})\s+(.+?)\s*#*$/.exec(l); return m && { name: m[2], kind: 'heading', d: m[1].length - 1 }; }); }
  if (lang === 'html') { let inner = ''; return each(text, l => { const r = inner ? RULES[inner](l) : RULES.html(l); const o = /<(script|style)\b(?![^>]*\/>)(?!.*<\/\1)/i.exec(l); if (o) inner = o[1].toLowerCase() === 'style' ? 'css' : 'javascript'; if (/<\/(script|style)/i.test(l)) inner = ''; return r; }); }
  return RULES[lang] ? each(text, RULES[lang]) : [];
}
export function symbolDialog(lang, text, at, go) {
  const all = outline(lang, text); if (!all.length) return toast(RULES[lang] || lang === 'markdown' ? 'No functions, classes or headings were found in this file.' : 'This kind of file has no outline.', 'warn');
  const q = h('input', { type: 'search', placeholder: 'Type part of a name', 'aria-label': 'Find a symbol', autocapitalize: 'off', autocomplete: 'off', spellcheck: false }), list = h('div', { class: 'pickl sym' }); let close, hits = [];
  const here = all.filter(s => s.line <= at).pop();
  const draw = () => { const t = q.value.trim().toLowerCase(); hits = all.filter(s => s.name.toLowerCase().includes(t)); fill(list, hits.slice(0, 500).map(s => h('button', { type: 'button', class: s === here ? 'on' : '', style: { paddingLeft: 10 + (t ? 0 : s.d * 12) + 'px' }, onclick: () => { close(); go(s.line); } }, h('span', { class: 'grow mono' }, s.name), h('small', null, `${s.kind}, line ${s.line}`))), !hits.length && h('p', { class: 'dim pad' }, 'No match.')); };
  q.oninput = draw; q.onkeydown = e => { if (e.key === 'Enter' && hits[0]) { e.preventDefault(); e.stopPropagation(); close(); go(hits[0].line); } }; draw();
  return dialog({ title: 'Go to symbol', body: c => { close = c; return [q, list]; }, actions: [{ label: 'Close' }], onopen: () => { q.focus(); const on = list.querySelector('.on'); if (on) on.scrollIntoView({ block: 'center' }); } });
}

// How a file indents itself: { tab, size }, or null when it has no indented lines.
export function guessIndent(text) {
  let tabs = 0, n = 0, prev = 0; const sizes = {};
  for (const l of text.slice(0, 60000).split('\n')) { if (!l.trim()) continue; if (l[0] === '\t') { tabs++; continue; } const w = /^ */.exec(l)[0].length; if (w) n++; const d = w - prev; if (d > 1 && d <= 8) sizes[d] = (sizes[d] || 0) + 1; prev = w; }
  if (tabs > n) return { tab: true, size: 4 }; const s = Object.entries(sizes).sort((a, b) => b[1] - a[1])[0]; return s && [2, 3, 4, 8].includes(+s[0]) ? { tab: false, size: +s[0] } : null;
}
