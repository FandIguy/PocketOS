// Markdown to safe HTML. Documents can come from anywhere, so output is always sanitised.
import { marked, DOMPurify } from '../../vendor/md.js';
import { rawUrl } from '../api.js';
import { dir, h } from '../ui.js';
import { openApp } from '../wm.js';
DOMPurify.addHook('afterSanitizeAttributes', n => { if (n.tagName === 'A') { n.setAttribute('rel', 'noopener noreferrer'); if (/^https?:/i.test(n.getAttribute('href') || '')) n.setAttribute('target', '_blank'); } });
export const toHtml = text => DOMPurify.sanitize(marked.parse(text, { gfm: true }), { FORBID_TAGS: ['style', 'form', 'button', 'textarea', 'select', 'iframe'], FORBID_ATTR: ['style', 'id', 'name'] });
const dec = s => { try { return decodeURI(s); } catch { return s; } };
export const norm = p => { const o = []; for (const s of p.split('/')) s === '..' ? o.pop() : s && s !== '.' && o.push(s); return '/' + o.join('/'); };
export function render(el, text, path) {
  const y = el.scrollTop; el.innerHTML = toHtml(text); el.scrollTop = y;
  if (path) el.querySelectorAll('img').forEach(i => { const s = i.getAttribute('src') || ''; if (!/^(https?:|data:|\/)/i.test(s)) i.src = rawUrl(norm(dir(path) + '/' + dec(s))); });
  el.querySelectorAll('table').forEach(t => { const w = h('div', { class: 'md-t' }); t.replaceWith(w); w.append(t); });
  el.onclick = e => { const a = e.target.closest('a'); if (!a) return; const u = a.getAttribute('href') || ''; if (/^https?:/i.test(u)) return; e.preventDefault(); if (path && u && !u.startsWith('#') && !/^[a-z]+:/i.test(u)) { const p = norm(dir(path) + '/' + dec(u.split('#')[0])); /\.md$/i.test(p) ? openApp('docs', { path: p }) : openApp('code', { path: p }); } };
}
