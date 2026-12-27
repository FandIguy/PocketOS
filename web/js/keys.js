// Keyboard shortcuts: one table of actions, the person's own bindings, and the key listener.
// A binding is text such as "ctrl+alt+KeyT". "mod" means Command on Apple devices and Control elsewhere.
import { isMac } from './ui.js';
import { settings } from './store.js';
import { wm } from './wm.js';

export const ACTIONS = [];   // { id, label, keys: [...defaults], run(event), win: needs a focused window }
export const addActions = list => ACTIONS.push(...list);
const MODS = ['mod', 'ctrl', 'alt', 'shift', 'meta'];
const MODKEY = /^(Control|Alt|Shift|Meta|OS|CapsLock|Fn)/;

export const bindings = a => { const own = (settings.keys || {})[a.id]; return Array.isArray(own) ? own : a.keys; };
export const isCustom = a => Array.isArray((settings.keys || {})[a.id]);
const digit = c => /^(Digit|Numpad)[1-9]$/.test(c) ? 'Digit*' : c;
export function comboOf(e, { dock } = {}) {   // what was pressed, as text
  const m = [e.ctrlKey && 'ctrl', e.altKey && 'alt', e.shiftKey && 'shift', e.metaKey && 'meta'].filter(Boolean);
  return [...m, dock ? digit(e.code) : e.code].join('+');
}
// "mod+KeyK" stands for both the Command and the Control version where the system has both.
const expand = k => k.startsWith('mod+') ? ['meta+' + k.slice(4), 'ctrl+' + k.slice(4)] : [k];
export const uses = combo => ACTIONS.filter(a => bindings(a).some(k => expand(k).some(x => expand(combo).includes(x))));

const NAMES = { Space: 'Space', ArrowLeft: '←', ArrowRight: '→', ArrowUp: '↑', ArrowDown: '↓', BracketLeft: '[', BracketRight: ']', Minus: '-', Equal: '=', Comma: ',', Period: '.', Slash: '/', Backslash: '\\', Semicolon: ';', Quote: "'", Backquote: '`', Escape: 'Esc', Enter: 'Return', 'Digit*': '1 to 9' };
const SIGNS = { mod: isMac ? '⌘' : '⌃', ctrl: '⌃', alt: '⌥', shift: '⇧', meta: '⌘' };
export const comboText = k => { const p = k.split('+'), code = p.pop(); return p.map(m => SIGNS[m]).join('') + (NAMES[code] || code.replace(/^(Key|Digit|Numpad)/, '')); };
export const keyText = id => { const a = ACTIONS.find(x => x.id === id); return a ? bindings(a).map(comboText).join(' or ') : ''; };

// Combinations that never reach a web page in Safari, or that people need for text.
export function warningFor(combo) {
  const p = combo.split('+'), code = p.pop(), cmd = p.includes('meta') || p.includes('mod'), only = p.length === 1, c = code.replace(/^(Key|Digit)/, '');
  if (cmd && (/^[TWNLRQHMPDO,]$/.test(c) || /^[0-9*]$/.test(c) || /^(Comma|Bracket|Arrow(Left|Right)|Tab|Space|Minus|Equal)/.test(code)) && !p.includes('alt') && !p.includes('ctrl')) return `Safari or iOS keeps ${comboText(combo)} for itself, so it may never reach POCKET OS.`;
  if (p.includes('ctrl') && code === 'Tab' && !p.includes('alt')) return `Safari uses ${comboText(combo)} to change tabs.`;
  if ((cmd || (!isMac && p.includes('ctrl'))) && only && /^[CVXZAF]$/.test(c)) return `${comboText(combo)} is used for editing text. It would stop working for that.`;
  if (p.includes('ctrl') && only) return `Programs in the Terminal use ${comboText(combo)}. It keeps working there and does nothing for the desktop while a terminal is in front.`;
  if (p.every(m => m === 'alt' || m === 'shift')) return `${comboText(combo)} types a character on many keyboards.`;
  return '';
}
export function problemWith(e) {   // null when the pressed keys can be a shortcut
  if (MODKEY.test(e.key) || !e.code) return 'wait';
  if (!(e.ctrlKey || e.metaKey || e.altKey) && !/^F\d+$/.test(e.code)) return 'Use at least one of Control, Option or Command.';
  return null;
}

let recorder = null;
export function record(fn) { recorder = fn; return () => { if (recorder === fn) recorder = null; }; }

export function match(e) {
  const inTerminal = document.activeElement && document.activeElement.closest('.app-terminal') && e.ctrlKey && !e.altKey && !e.metaKey;
  if (inTerminal) return null;      // plain Control combinations belong to the shell
  const find = want => ACTIONS.find(a => bindings(a).some(k => expand(k).some(x => MODS.every(m => m === 'mod' || x.split('+').includes(m) === want.includes(m)) && x.split('+').pop() === (x.endsWith('*') ? digit(e.code) : e.code))));
  const m = [e.ctrlKey && 'ctrl', e.altKey && 'alt', e.shiftKey && 'shift', e.metaKey && 'meta'].filter(Boolean);
  return find(m) || (e.shiftKey ? find(m.filter(x => x !== 'shift')) : null);
}
export function listen() {
  addEventListener('keydown', e => {
    if (recorder) return recorder(e);
    if (document.querySelector('dialog[open]') || e.repeat && !e.altKey) return;
    const a = match(e); if (!a || (a.win && !wm.focused)) return;
    if (a.when && !a.when(e)) { if (a.block) e.preventDefault(); return; }
    e.preventDefault(); e.stopImmediatePropagation(); a.run(e);
  }, true);
}
