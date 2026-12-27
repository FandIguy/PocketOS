import { h, fill, icon, btn, ibtn, toast, guard, fail, confirmBox, dialog, size, ago, empty, spinner, addIcons, copyText } from '../ui.js';
import { get, post, link } from '../api.js';
import { openApp } from '../wm.js';
addIcons({ monitor: 'M3 12h4l2.5-7 5 14 2.5-7h4', db: 'M5 6c0-3.3 14-3.3 14 0v12c0 3.3-14 3.3-14 0zM5 6c0 3.3 14 3.3 14 0M5 12c0 3.3 14 3.3 14 0', info: 'M12 20.500a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 11v5.500M12 7.700h.01' });
const TABS = { now: ['Overview', 'monitor'], procs: ['Processes', 'list'], apps: ['Apps', 'grid'], db: ['Database', 'db'], room: ['Clean up', 'trash'], logs: ['Logs', 'docs'], none: ['Not available', 'info'] };
const EVERY = 4000, KEEP = 90;
const span = s => s < 90 ? Math.round(s) + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : s < 172800 ? (s / 3600).toFixed(1) + ' h' : Math.round(s / 86400) + ' days';
const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? '' : 's'}`;

// One quantity over time. The value is always written out; the line only shows its shape.
function graph(name, show, top) {
  const NS = 'http://www.w3.org/2000/svg', S = (t, a) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const svg = S('svg', { viewBox: '0 0 100 40', preserveAspectRatio: 'none', 'aria-hidden': 'true' }), fillP = S('path', { class: 'g-fill' }), line = S('path', { class: 'g-line' }), cur = S('path', { class: 'g-cur' }); svg.append(fillP, line, cur);
  const val = h('b'), sub = h('small'), plot = h('div', { class: 'g-plot' }, svg), el = h('div', { class: 'tgraph', role: 'group', 'aria-label': name }, h('span', null, name), val, plot, sub); let data = [], at = null;
  const draw = () => {
    const good = data.filter(d => d.v != null), max = top || Math.max(1e-9, ...good.map(d => d.v)) * 1.15, n = Math.max(20, data.length) - 1, x = i => 100 - (data.length - 1 - i) / n * 100, y = v => 38 - Math.min(1, v / max) * 34; let d = '', first = null, last = null;
    data.forEach((p, i) => { if (p.v == null) { first = null; return; } d += (first == null ? 'M' : 'L') + x(i).toFixed(2) + ' ' + y(p.v).toFixed(2); if (first == null) first = i; last = i; });
    line.setAttribute('d', d); fillP.setAttribute('d', first != null && first !== last ? d.slice(d.lastIndexOf('M')) + `L${x(last)} 38L${x(first)} 38Z` : '');
    const p = at != null && data[at] || data[data.length - 1]; cur.setAttribute('d', at != null && data[at] && data[at].v != null ? `M${x(at)} 2V38` : '');
    val.textContent = p && p.v != null ? show(p.v) : 'Measuring'; sub.textContent = at != null && p ? new Date(p.t * 1000).toLocaleTimeString() : good.length > 1 ? `highest ${show(Math.max(...good.map(g => g.v)))} in ${span(data[data.length - 1].t - data[0].t)}` : '';
  };
  const hover = e => { const r = plot.getBoundingClientRect(), i = Math.round(data.length - 1 - (1 - (e.clientX - r.left) / r.width) * (Math.max(20, data.length) - 1)); at = i >= 0 && i < data.length ? i : null; draw(); };
  plot.addEventListener('pointermove', hover); plot.addEventListener('pointerdown', hover); plot.addEventListener('pointerleave', () => { at = null; draw(); }); plot.addEventListener('pointercancel', () => { at = null; draw(); });
  return { el, set: d => { data = d; draw(); } };
}

export async function monitor(win, params) {
  let tab = TABS[params.tab] ? params.tab : 'now', timer = 0, tick = null, last = null; const hist = [];
  const nav = h('nav', { class: 'side', 'aria-label': 'Sections' }), main = h('div', { class: 'page mon' }); fill(win.body, h('div', { class: 'split nav-split' }, nav, main));
  const R = (a, b) => b != null && b !== '' && h('tr', null, h('td', { class: 'dim' }, a), h('td', { class: 'val' }, b)), head = (t, ...acts) => h('div', { class: 'page-h' }, h('h2', null, t), acts.length > 0 && h('div', { class: 'row' }, acts));
  const none = t => h('span', { class: 'dim' }, t);

  async function sample() {   // runs only while this window can be seen
    const t0 = performance.now(), r = await get('/api/monitor'), ms = Math.round(performance.now() - t0), p = last && last.cpu, c = r.cpu;
    const gap = last && r.at - last.at > 60; hist.push(...(gap ? [{ t: r.at - 1, cpu: null, mem: null, ms: null }] : []), { t: r.at, cpu: !gap && c && p && c[1] > p[1] ? Math.max(0, Math.min(100, (c[0] - p[0]) / (c[1] - p[1]) * 100)) : null, mem: r.memory ? r.memory.total - r.memory.free : null, ms, load: r.load ? r.load[0] : null });
    hist.splice(0, Math.max(0, hist.length - KEEP)); last = r; return r;
  }
  const V = {
    async now() {
      const r = last || await sample(), G = [], cards = h('div', { class: 'graphs' }), table = h('div'), add = (name, k, show, top) => { const g = graph(name, show, top); G.push([g, k]); cards.append(g.el); };
      if (r.cpu) add('Processor, whole device', 'cpu', v => Math.round(v) + '%', 100); if (r.memory) add('Memory in use, whole device', 'mem', size, r.memory.total); if (r.load) add('Load', 'load', v => v.toFixed(2)); add('Answer time of POCKET OS', 'ms', v => Math.round(v) + ' ms');
      const show = r => { G.forEach(([g, k]) => g.set(hist.map(x => ({ t: x.t, v: x[k] })))); const b = r.backend, d = r.disk;
        fill(table, h('table', { class: 'info' }, R('Storage', h('span', null, `${size(d.free)} free of ${size(d.total)}`, h('i', { class: 'smeter' }, h('i', { style: { width: (1 - d.free / d.total) * 100 + '%' } })))), R('POCKET OS has run for', span(b.uptime)), R('iSH has run for', r.uptime != null && span(r.uptime)), R('Process number', b.pid), R('Threads', b.threads), R('Open files', b.files ?? none('Not provided')), R('Memory of POCKET OS', b.memory ? size(b.memory) : none('Not provided by iSH')), R('Terminals', r.terminals), R('Servers', r.servers), R('Background jobs', r.jobs))); };
      show(r); tick = async () => show(await sample());
      return [head('Overview'), cards, table, h('p', { class: 'dim' }, 'Measured every 4 seconds while this window is visible. The history is kept only until you close it.')];
    },
    async procs() {
      const list = h('div', { class: 'plist' }), note = h('p', { class: 'dim' }); let open = null, seen = '';
      const load = async () => {
        const r = await get('/api/monitor/processes'); if (r.missing) { fill(list, empty('list', 'Processes can’t be listed', r.missing)); return; }
        const key = JSON.stringify([r.items, open]); if (key === seen) return; seen = key;
        const rank = p => p.owner ? 0 : 1, items = r.items.sort((a, b) => rank(a) - rank(b) || a.pid - b.pid), ST = { R: r.items.every(p => p.state === 'R' || p.state === 'Z' || p.state === 'T') ? 'active' : 'running', S: 'sleeping', D: 'waiting for storage', T: 'paused', Z: 'finished', I: 'idle', t: 'paused' };
        note.textContent = `${plural(items.length, 'process').replace('processs', 'processes')}. ${items.some(p => p.memory) ? '' : 'iSH does not say how much memory or processor time each one uses.'}`;
        fill(list, items.map(p => h('div', { class: 'pitem proc' + (open === p.pid ? ' srv on' : '') }, h('button', { type: 'button', class: 'grow srv-m', 'aria-expanded': open === p.pid, onclick: guard(() => { open = open === p.pid ? null : p.pid; return load(); }) }, h('b', null, p.name, h('small', { class: 'inl' }, ` ${p.pid}`)), h('small', null, [p.owner || 'Not started by POCKET OS', ST[p.state] || p.state, p.memory && size(p.memory), p.threads > 1 && plural(p.threads, 'thread')].filter(Boolean).join(', ')), open === p.pid && h('small', { class: 'mono val' }, p.cmd || 'No command line')),
          p.state !== 'Z' && !p.locked && btn('Stop', () => stop(p), { class: 'quiet', title: `Stop ${p.name} (${p.pid})` }))));
      };
      const stop = guard(async p => {
        if (!await confirmBox(`Stop ${p.name}?`, `${p.cmd || p.name} (process ${p.pid}). ${p.child ? 'Work it has not saved may be lost.' : 'POCKET OS did not start this one, so make sure you know what it is.'}`, 'Stop')) return;
        let r = await post('/api/monitor/kill', { pid: p.pid, cmd: p.cmd, confirm: true });
        if (!r.stopped && await confirmBox(`${p.name} is still running`, 'It ignored the request. Forcing it gives it no chance to save or tidy up.', 'Force stop')) r = await post('/api/monitor/kill', { pid: p.pid, cmd: p.cmd, confirm: true, force: true });
        toast(r.stopped ? `${p.name} stopped` : `${p.name} is still running`, r.stopped ? 'good' : 'warn'); await load();
      });
      const T = h('div', { class: 'plist tight' }), own = async () => {
        const [a, b] = await Promise.all([get('/api/term/list'), get('/api/servers')]), t = a.items.filter(x => x.exit == null), s = b.items.filter(x => x.pid);
        fill(T, t.map(x => h('div', { class: 'pitem' }, icon('terminal', 18), h('span', { class: 'grow' }, h('b', null, x.title || 'Terminal'), h('small', null, `${x.busy ? 'Running a program' : 'Waiting for a command'}${x.cwd ? ', in ' + x.cwd : ''}`)), btn('End', guard(async () => { if (!await confirmBox('End this terminal?', x.busy ? 'The program in it is stopped too.' : 'Its window stays open but the session is over.', 'End terminal')) return; await post('/api/term/close', { id: x.id }); await all(); }), { class: 'quiet' }))),
          s.map(x => h('div', { class: 'pitem' }, icon('servers', 18), h('span', { class: 'grow' }, h('b', null, x.name), h('small', null, `Port ${x.port}, ${x.state === 'running' ? 'running' : x.state === 'starting' ? 'starting' : 'nothing answers'}${x.lan ? ', visible on your Wi-Fi' : ''}`)), btn('Stop', guard(async () => { if (!await confirmBox(`Stop ${x.name}?`, 'You can start it again in Servers.', 'Stop server')) return; await post('/api/servers/stop', { id: x.id }); await all(); }), { class: 'quiet' }))), !t.length && !s.length && h('p', { class: 'dim' }, 'No terminals or servers are running.'));
      };
      const all = async () => { await Promise.all([load(), own()]); }; await all(); tick = all;
      return [head('Processes'), h('h3', null, 'Terminals and servers'), T, h('h3', null, 'All processes'), note, list];
    },
    async apps() {
      const { items } = await get('/api/monitor/apps');
      return [head('Installed apps', btn('App Manager', () => openApp('appmgr'))), items.length ? h('div', { class: 'plist' }, items.map(a => h('div', { class: 'pitem' }, h('i', { class: 'dot ' + (a.broken || a.errors ? 'bad' : a.enabled ? 'ok' : '') }), h('span', { class: 'grow' }, h('b', null, a.name, h('small', { class: 'inl' }, ' ' + a.version)), h('small', null, a.broken ? 'Does not load: ' + a.broken : a.enabled ? 'On' : 'Switched off', a.data ? `, ${size(a.data)} of data` : ''), a.errors && h('small', { class: 'warn' }, `${plural(a.errors.count, 'error')}, latest ${ago(a.errors.at)}: ${a.errors.text.split('\n')[0].slice(0, 160)}`))))) : empty('packages', 'No apps installed', 'Apps from App Manager show up here with their errors and data.')];
    },
    async db() {
      const d = await get('/api/monitor/database'), out = h('p', { class: 'note', role: 'status' });
      const check = btn('Check now', guard(async () => { check.disabled = true; out.textContent = 'Reading the whole database'; try { const r = await post('/api/monitor/database/check'); out.className = 'note' + (r.ok ? '' : ' bad'); out.textContent = r.ok ? `No problems found (${r.ms} ms).` : 'SQLite found problems: ' + r.messages.join('; ') + '. Restore a copy from Backups.'; } finally { check.disabled = false; } }), { class: 'primary' });
      return [head('Database', btn('Backups', () => openApp('backup')), check), out, h('table', { class: 'info' }, R('Size', size(d.size)), R('Free inside it', size(d.unused)), R('Schema', d.migrations.join(', '))), h('h3', null, 'Tables'), h('table', { class: 'info' }, d.tables.map(t => R(t.name, plural(t.rows, 'row'))))];
    },
    async room() {
      const r = await get('/api/monitor/storage');
      return [head('Clean up', btn('Measure my files', () => openApp('files', { path: '~', fresh: true, view: 'storage' }), { icon: 'folder' })), r.actions.length ? h('div', { class: 'plist' }, r.actions.map(a => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, h('b', null, a.label), h('small', null, a.text)), btn(size(a.size), guard(async () => { if (!await confirmBox(a.label + '?', `${a.text} ${plural(a.count, 'item')}, ${size(a.size)}. This can’t be undone.`, 'Delete permanently')) return; const x = await post('/api/monitor/clean', { what: a.id, confirm: true }); toast(`${size(x.freed)} freed`, 'good'); show(); }), { title: a.label })))) : h('p', { class: 'dim' }, 'There is nothing to clean up.'),
        h('h3', { class: 'gap' }, 'Folders POCKET OS uses'), h('table', { class: 'info' }, r.folders.map(f => R(f.name, `${size(f.size)}${f.partial ? ' or more' : ''}, ${plural(f.files, 'file')}`)))];
    },
    async logs() {
      const { items } = await get('/api/monitor/logs'); if (!items.length) return [head('Logs'), h('p', { class: 'dim' }, 'There are no logs yet.')];
      let cur = params.log && items.some(i => i.id === params.log) ? params.log : items[0].id, text = ''; const pre = h('pre', { class: 'log', tabIndex: 0, 'aria-label': 'Log' }), about = h('small'), pick = h('select', { 'aria-label': 'Log', onchange: guard(() => { cur = pick.value; return load(true); }) }, items.map(i => h('option', { value: i.id }, `${i.name} (${size(i.size)})`))); pick.value = cur;
      const load = async jump => { const r = await get('/api/monitor/log', { id: cur }); if (r.text === text && !jump) return; const end = jump || pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40; text = r.text; pre.textContent = text || 'This log is empty.'; about.textContent = r.cut ? 'The last 96 KB are shown.' : ''; if (end) pre.scrollTop = pre.scrollHeight; };
      await load(true); tick = load; requestAnimationFrame(() => { pre.scrollTop = pre.scrollHeight; });
      return [head('Logs', btn('Copy', () => copyText(text))), pick, pre, about];
    },
    none: () => [head('What iSH does not provide'), h('p', null, 'iSH imitates Linux inside an app. Some numbers that other systems show do not exist here, so this app leaves them out instead of guessing.'), h('div', { class: 'plist' }, [
      ['Processor use of each process or core', 'iSH reports zero for every process. The graph in Overview is the whole iPhone, as iOS tells it to iSH.'], ['Memory of each process', 'Also reported as zero. The total in Overview is the whole iPhone, not iSH alone.'], ['Sleeping or busy', 'iSH calls every living process running, even when it only waits.'], ['When a process started', 'Not recorded by iSH.'], ['Threads', 'Only the main thread of a program is listed.'],
      ['Network traffic and connections', 'There is no /proc/net, so nothing inside iSH can count traffic or list connections.'], ['Temperature, battery and Wi-Fi strength', 'iOS does not share these with iSH or with a web page.'], ['Other iPhone apps', 'iOS keeps apps apart. They can’t be seen or stopped from here.'], ['Disk speed and health', 'The storage is a folder that iOS manages. Only its size and free space are known.']].map(([a, b]) => h('div', { class: 'pitem' }, h('span', { class: 'grow' }, h('b', null, a), h('small', null, b)))))],
  };
  let n = 0;
  async function show(t) {
    if (t) { tab = t; win.save = () => ({ tab }); } tick = null; const me = ++n;
    fill(nav, Object.entries(TABS).map(([k, [l, ic]]) => { const b = h('button', { type: 'button', class: k === tab ? 'on' : '', 'aria-current': k === tab ? 'page' : null, onclick: () => show(k) }, icon(ic, 18), h('span', null, l)); return b; })); nav.querySelector('.on').scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (t) fill(main, spinner()); main.classList.toggle('fixed', tab === 'logs');
    let v, k = null; try { v = await V[tab](); k = tick; } catch (e) { v = empty('warn', 'This could not be read', e.message, btn('Try again', () => show(tab))); }
    if (me !== n) { return; } if (!win.closed) { fill(main, v); tick = k; }
  }
  const loop = () => { clearTimeout(timer); timer = setTimeout(async () => { const f = tick; if (f && !document.hidden && !win.el.hidden && link.state === 'online' && !document.querySelector('dialog[open]')) try { await f(); } catch (e) { if (e.code !== 'offline') console.warn(e); } if (!win.closed) loop(); }, EVERY); };
  win.cleanup.push(() => clearTimeout(timer)); win.receive = p => TABS[p.tab] && show(p.tab);
  await show(tab); loop();
}
