import { h, fill, icon, btn, confirmBox, guard, fail, spinner } from '../ui.js';
import { get, post } from '../api.js';
import { openApp } from '../wm.js';
import { frame, dim } from '../lab/common.js';
import { LESSONS, itemsOf } from '../lab/lessons.js';
import { DEMOS, SIMS, ask, typed, term, logs, rich } from '../lab/exercises.js';

const TRACK = { Networking: 'globe', 'Linux command line': 'terminal', 'HTTP and DNS': 'servers', Cryptography: 'lock', 'Log investigation': 'search', 'Web security': 'shield' };

export async function learn(win, params) {
  fill(win.body, spinner());
  let prog = await get('/api/learn/progress'); if (win.closed) return;
  const st = id => prog.items[id] || (prog.items[id] = { tries: 0, solved: false });
  const left = l => itemsOf(l).filter(i => !st(i).solved).length, done = l => !left(l);
  const refresh = () => get('/api/learn/progress').then(p => { const old = prog.items; prog = p; for (const k in old) p.items[k] = Object.assign(old[k], p.items[k]); marks(); }).catch(fail);
  const solved = async (item, ok) => { await post('/api/learn/answer', { item, solved: ok }); await refresh(); };
  let status = null, f;
  const marks = () => { if (!status) return; const { l, el } = status, n = left(l), next = LESSONS[LESSONS.indexOf(l) + 1]; fill(el, h('span', { class: 'grow' }, n ? `${n} exercise${n > 1 ? 's' : ''} left in this lesson` : 'Lesson complete'), next ? btn('Next lesson', () => f.open(next.id), { class: n ? '' : 'primary' }) : btn('All lessons', () => f.open(null))); };

  const build = l => async el => {
    const foot = h('div', { class: 'row lesson-end' });
    fill(el, l.body.map(b => typeof b === 'string' ? h('p', { class: 'val' }, rich(b)) : b.code ? h('pre', { class: 'cmd' }, b.code) : b.list ? h('ul', { class: 'bul val' }, b.list.map(x => h('li', null, rich(x)))) : b.demo ? DEMOS[b.demo]() : b.ask ? ask(`${l.id}/${b.ask.id}`, b.ask, st(`${l.id}/${b.ask.id}`), solved) : b.type ? typed(`${l.id}/${b.type.id}`, b.type, st(`${l.id}/${b.type.id}`), solved) : b.term ? term(b, prog.active, refresh) : b.log ? logs(b, prog.active, refresh) : b.sim ? SIMS[b.sim](refresh) : b.tool ? h('div', { class: 'row' }, btn(b.tool[1], () => openApp('seclab', { tool: b.tool[0] }), { icon: 'shield' }), b.note && h('small', null, b.note)) : null), foot);
    status = { l, el: foot }; marks();
  };
  const groups = Object.entries(TRACK).map(([name, ic]) => ({ name, items: Object.fromEntries(LESSONS.filter(l => l.track === name).map(l => [l.id, { name: l.title, icon: ic, build: build(l), fresh: true, done: () => done(l) }])) }));
  const home = (page, open) => {
    status = null; const all = LESSONS.flatMap(itemsOf), ok = all.filter(i => st(i).solved).length, next = LESSONS.find(l => !done(l));
    fill(page, h('div', { class: 'page-h' }, h('h2', null, 'Learning Lab'), ok > 0 && btn('Clear progress', guard(async () => { if (await confirmBox('Clear your progress?', 'All exercises count as unsolved again. Your files in ~/LearningLab stay.', 'Clear')) { await post('/api/learn/reset', { confirm: true }); prog = await get('/api/learn/progress'); f.open(null); } }), { class: 'quiet' })),
      dim(ok ? `${ok} of ${all.length} exercises solved.` : `${LESSONS.length} short lessons with exercises in a real terminal, invented logs and simulated weak programs.`), h('div', { class: 'meter', role: 'progressbar', 'aria-valuenow': ok, 'aria-valuemax': all.length, 'aria-label': 'Exercises solved' }, h('i', { style: { width: ok / all.length * 100 + '%' } })),
      next && h('div', { class: 'row' }, btn(ok ? `Continue: ${next.title}` : `Start: ${next.title}`, () => open(next.id), { class: 'primary', icon: 'play' })),
      groups.map(g => [h('h3', { class: 'gap' }, g.name), h('div', { class: 'plist tight' }, Object.entries(g.items).map(([id, x]) => { const l = LESSONS.find(y => y.id === id), n = left(l), t = itemsOf(l).length; return h('button', { type: 'button', class: 'pitem', onclick: () => open(id) }, h('span', { class: 'lv lv-' + (n ? 'info' : 'ok') }, icon(n ? x.icon : 'check', 15)), h('span', { class: 'grow' }, x.name), h('small', null, n === 0 ? 'Done' : n === t ? `${t} exercise${t > 1 ? 's' : ''}` : `${t - n} of ${t}`)); }))]));
  };
  f = frame(win, { groups, home, menuName: 'All lessons' });
  win.save = () => ({ lesson: f.cur }); win.receive = p => { if (p.lesson) f.open(p.lesson); };
  await f.open(params.lesson || null);
}
