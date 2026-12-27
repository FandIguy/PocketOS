const $ = id => document.getElementById(id);
const today = () => new Date().toLocaleDateString('en-CA');
let cfg, s = { phase: 'work', end: 0, left: 0 }, days = {};

const total = () => Math.max(1, cfg[s.phase]) * 60000;
const left = () => (s.end ? Math.max(0, s.end - Date.now()) : s.left);
const save = () => pocket.storage.set('state', s);

function draw() {
  const l = left(), sec = Math.ceil(l / 1000);
  $('time').textContent = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
  $('ring').style.strokeDashoffset = 1 - l / total();
  $('phase').textContent = s.phase === 'work' ? 'Work' : 'Break';
  document.body.className = s.phase;
  $('go').textContent = s.end ? 'Pause' : 'Start';
  const n = days[today()] || 0;
  $('tally').textContent = n ? `${n} finished today` : 'None finished today';
}
async function next(finished) {
  if (finished && s.phase === 'work') { days[today()] = (days[today()] || 0) + 1; await pocket.storage.set('days', days); }
  const was = s.phase;
  s = { phase: was === 'work' ? 'rest' : 'work', end: 0, left: 0 };
  s.left = total();
  if (finished) {
    pocket.notify(was === 'work' ? 'Time for a break' : 'Break is over');
    if (cfg.auto && was === 'work') { s.end = Date.now() + s.left; }
  }
  await save(); draw();
}
const toggle = () => { if (s.end) { s.left = left(); s.end = 0; } else { s.end = Date.now() + (s.left || total()); } save(); draw(); };

pocket.ready(async () => {
  cfg = await pocket.config.get();
  days = await pocket.storage.get('days') || {};
  s = await pocket.storage.get('state') || { phase: 'work', end: 0, left: total() };
  $('go').onclick = toggle;
  $('skip').onclick = () => next(false);
  $('reset').onclick = () => { s.end = 0; s.left = total(); save(); draw(); };
  pocket.shortcuts.register('Space', toggle);
  pocket.on('config', c => { cfg = c; if (!s.end) { s.left = total(); save(); } draw(); });
  setInterval(() => { if (s.end && left() === 0) next(true); else if (s.end) draw(); }, 500);
  draw();
  for (const id of ['go', 'skip', 'reset']) $(id).disabled = false;      // a tap before this would have been lost
});
