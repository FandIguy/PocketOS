import { h, fill, icon, ibtn, btn, menu, toast, empty } from '../ui.js';
import { openApp, saveSession } from '../wm.js';
export async function preview(win, params) {
  let w = 0;
  const frame = h('iframe', { title: 'Page preview', sandbox: 'allow-scripts allow-same-origin allow-forms allow-modals allow-popups allow-downloads' }), stage = h('div', { class: 'pv' });
  const addr = h('input', { inputMode: 'url', autocapitalize: 'off', autocorrect: 'off', spellcheck: false, 'aria-label': 'Address', placeholder: '127.0.0.1:8080' });
  const sizes = [[0, 'Fill window'], [390, 'iPhone width (390)'], [768, 'Tablet width (768)'], [1280, 'Desktop width (1280)']];
  fill(win.body, h('form', { class: 'bar', onsubmit: e => { e.preventDefault(); win.go(addr.value); addr.blur(); } }, ibtn('refresh', 'Reload', () => win.go(win.url)), addr, ibtn('phone', 'Page width', e => menu(e.currentTarget, sizes.map(([n, l]) => ({ label: l, icon: 'phone', on: w === n, run: () => { w = n; fit(); } })))), ibtn('link', 'Open in a new tab', () => win.url && open(win.url, '_blank', 'noopener')), h('button', { type: 'submit', hidden: true })), stage);
  const fit = () => { if (!w) { Object.assign(frame.style, { width: '100%', height: '100%', transform: '' }); return; } const k = Math.min(1, stage.clientWidth / w); Object.assign(frame.style, { width: w + 'px', height: stage.clientHeight / k + 'px', transform: `translateX(${Math.max(0, (stage.clientWidth - w * k) / 2)}px) scale(${k})` }); };
  win.go = u => {
    u = (u || '').trim(); if (!u) return; if (/^\d+$/.test(u)) u = '127.0.0.1:' + u; if (!/^https?:/i.test(u)) u = 'http://' + u;
    let p; try { p = new URL(u); } catch { return toast('That address is not valid.', 'bad'); }
    if (p.hostname === 'localhost' || p.hostname === '0.0.0.0') p.hostname = '127.0.0.1';   // keeps the desktop's cookie away from the page
    if (p.hostname !== '127.0.0.1' || p.protocol !== 'http:') { toast('Preview shows local servers only. Opening that in a new tab.'); return open(p.href, '_blank', 'noopener'); }
    win.url = addr.value = p.href; win.port = +p.port; win.title('Preview: port ' + (p.port || 80)); if (!frame.isConnected) fill(stage, frame); frame.src = 'about:blank'; setTimeout(() => { frame.src = win.url; }, 30); fit(); saveSession();
  };
  new ResizeObserver(fit).observe(stage); win.save = () => ({ url: win.url });
  if (params.url) win.go(params.url); else fill(stage, empty('preview', 'Nothing to show yet', 'Start a server, or type a local address such as 127.0.0.1:8080.', btn('Open Servers', () => openApp('servers'), { class: 'primary' })));
}
