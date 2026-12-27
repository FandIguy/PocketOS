// Shared CodeMirror setup for Code Studio and Documents.
import * as C from '../../vendor/cm.js';
import { settings } from '../store.js';
export * from '../../vendor/cm.js';
const t = C.tags;
const P = {   // bg, text, gutter, line, keyword, string, comment, number, function, type, tag, attr, cursor, dark
  midnight: ['Midnight', '#121a28', '#dde6f2', '#5f7290', '#1a2537', '#c79bf2', '#8fd8a8', '#70839f', '#f0b27a', '#7aa7ff', '#e6bd6a', '#f27d86', '#5ccbf0', '#5ccbf0', true],
  carbon: ['Carbon', '#1b1c1e', '#d8d8d6', '#6e7177', '#242629', '#d08a9a', '#a3c17c', '#7d8086', '#d9a060', '#86aed4', '#d9b160', '#d08a9a', '#71b5b1', '#ffffff', true],
  paper: ['Paper', '#fbfcfd', '#1d2733', '#8593a3', '#eef2f6', '#8437a3', '#19703c', '#66758a', '#a04a00', '#1f58b8', '#805600', '#b3261e', '#0a6b7c', '#0b6fa4', false],
  contrast: ['High contrast', '#000000', '#ffffff', '#a8b4c4', '#1c2430', '#ffb3ff', '#a6ff9e', '#b9c4d2', '#ffc58a', '#9cc7ff', '#ffe27a', '#ff9c9c', '#8ff2ff', '#ffff00', true],
};
export const CODE_THEMES = Object.entries(P).map(([k, v]) => [k, v[0]]);
export function theme(name, size, font = 'var(--mono)') {
  const [, bg, fg, gut, line, kw, str, com, num, fn, ty, tag, attr, cur, dark] = P[name] || P.midnight;
  return [C.EditorView.theme({
    '&': { backgroundColor: bg, color: fg, height: '100%', fontSize: size + 'px' }, '.cm-scroller': { fontFamily: font, lineHeight: '1.55', overflow: 'auto', WebkitOverflowScrolling: 'touch' }, '.cm-content': { caretColor: cur, paddingBottom: '40px' },
    '&.cm-focused': { outline: 'none' }, '.cm-cursor': { borderLeftColor: cur, borderLeftWidth: '2px' }, '.cm-gutters': { backgroundColor: bg, color: gut, border: 'none' }, '.cm-activeLine': { backgroundColor: line + '99' }, '.cm-activeLineGutter': { backgroundColor: line, color: fg },
    '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection': { backgroundColor: dark ? '#2f5b7c !important' : '#b9d7ea !important' }, '.cm-matchingBracket': { backgroundColor: cur + '44 !important', outline: '1px solid ' + cur }, '.cm-nonmatchingBracket': { color: '#ff6b76 !important' },
    '.cm-searchMatch': { backgroundColor: '#e6bd6a44', outline: '1px solid #e6bd6a88' }, '.cm-searchMatch-selected': { backgroundColor: '#e6bd6a99' }, '.cm-panels': { backgroundColor: 'var(--bg2)', color: 'var(--text)', borderColor: 'var(--line)' }, '.cm-tooltip': { backgroundColor: 'var(--bg2)', color: 'var(--text)', border: '1px solid var(--line2)', borderRadius: '7px' }, '.cm-tooltip-autocomplete ul li[aria-selected]': { backgroundColor: 'var(--accent)', color: 'var(--accent-ink)' }, '.cm-foldPlaceholder': { background: line, color: fg, border: 'none', padding: '0 6px' },
  }, { dark }), C.syntaxHighlighting(C.HighlightStyle.define([
    { tag: [t.keyword, t.modifier, t.operatorKeyword, t.controlKeyword], color: kw }, { tag: [t.string, t.special(t.string), t.regexp], color: str }, { tag: [t.comment, t.meta], color: com, fontStyle: 'italic' }, { tag: [t.number, t.bool, t.null, t.atom], color: num },
    { tag: [t.function(t.variableName), t.function(t.propertyName), t.definition(t.function(t.variableName))], color: fn }, { tag: [t.typeName, t.className, t.namespace], color: ty }, { tag: t.tagName, color: tag }, { tag: [t.attributeName, t.propertyName], color: attr }, { tag: t.heading, color: fn, fontWeight: '700' }, { tag: t.strong, fontWeight: '700' }, { tag: t.emphasis, fontStyle: 'italic' }, { tag: [t.link, t.url], color: attr, textDecoration: 'underline' }, { tag: t.monospace, color: str }, { tag: t.strikethrough, textDecoration: 'line-through' }, { tag: t.invalid, color: '#ff6b76' }, { tag: t.inserted, color: str }, { tag: t.deleted, color: tag },
  ]))];
}
export const LANG = { html: 'html', htm: 'html', svg: 'xml', xml: 'xml', css: 'css', js: 'javascript', mjs: 'javascript', cjs: 'javascript', jsx: 'javascript', ts: 'typescript', tsx: 'typescript', py: 'python', pyw: 'python', json: 'json', webmanifest: 'json', md: 'markdown', markdown: 'markdown', sh: 'shell', bash: 'shell', zsh: 'shell', profile: 'shell', yml: 'yaml', yaml: 'yaml', toml: 'toml', sql: 'sql', c: 'c', h: 'c', cc: 'cpp', cpp: 'cpp', hpp: 'cpp', ino: 'cpp', java: 'java', cs: 'csharp', kt: 'kotlin', go: 'go', rs: 'rust', rb: 'ruby', lua: 'lua', gd: 'python', ini: 'ini', cfg: 'ini', conf: 'ini', env: 'ini', diff: 'diff', patch: 'diff' };
export const langOf = (name, text = '') => /^dockerfile$/i.test(name) ? 'docker' : LANG[(name.match(/\.([^.]+)$/) || [])[1]?.toLowerCase()] || (/^#!.*python/.test(text) ? 'python' : /^#!.*sh\b/.test(text) ? 'shell' : 'text');
export const LANG_NAMES = { text: 'Plain text', html: 'HTML', xml: 'XML', css: 'CSS', javascript: 'JavaScript', typescript: 'TypeScript', python: 'Python', json: 'JSON', markdown: 'Markdown', shell: 'Shell', yaml: 'YAML', toml: 'TOML', sql: 'SQL', c: 'C', cpp: 'C++', java: 'Java', csharp: 'C#', kotlin: 'Kotlin', go: 'Go', rust: 'Rust', ruby: 'Ruby', lua: 'Lua', docker: 'Dockerfile', ini: 'INI', diff: 'Diff' };
export const langExt = l => C.langs[l] ? C.langs[l]() : [];
export const baseExt = () => [C.highlightSpecialChars(), C.history(), C.drawSelection(), C.EditorState.allowMultipleSelections.of(true), C.indentOnInput(), C.bracketMatching(), C.closeBrackets(), C.search({ top: true }), C.highlightSelectionMatches(), C.EditorView.contentAttributes.of({ autocapitalize: 'off', autocorrect: 'off', spellcheck: 'false' }),
  C.keymap.of([...C.closeBracketsKeymap, ...C.defaultKeymap, ...C.searchKeymap, ...C.historyKeymap, ...C.foldKeymap, ...C.completionKeymap])];
