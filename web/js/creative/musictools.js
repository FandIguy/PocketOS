// The tools in Music Workspace: tempo, keys, chords, metronome and A/B comparison.
import { h, fill, icon, ibtn, btn, menu, toast, guard, fail, field, select, check, base, copyText, spinner } from '../ui.js';
import { get } from '../api.js';
import { local } from '../store.js';
import { chooseFolder } from '../apps/files.js';
import * as T from './theory.js';
import * as A from './audio.js';
import { fileUrl } from './images.js';
import { inp, note, say, mmss } from './files.js';

const n2 = v => v >= 1000 ? Math.round(v).toLocaleString() : v >= 100 ? v.toFixed(1) : v.toFixed(2);
const bpmOk = v => { const x = parseFloat(v); return x >= 20 && x <= 400 ? x : null; };
const row = (...c) => h('tr', null, c.map((x, i) => h('td', { class: i ? 'val' : 'dim' }, x)));
const nudge = (input, d, lo, hi) => { const v = parseFloat(input.value); input.value = Math.max(lo, Math.min(hi, Math.round(((isFinite(v) ? v : 120) + d) * 100) / 100)); input.dispatchEvent(new Event('input')); };
const bpmField = (value, on, id = 'bpm') => { const i = inp({ inputMode: 'decimal', value, 'aria-label': 'BPM', class: 'cr-bpm' }); i.addEventListener('input', () => { local.set('mus.' + id, i.value); on(); }); return { input: i, el: h('div', { class: 'row nowrap cr-bpmrow' }, btn('-1', () => nudge(i, -1, 20, 400)), i, btn('+1', () => nudge(i, 1, 20, 400))) }; };

// ---- tempo and time
export function tempoTool(el, s) {
  const out = h('div', null), msg = note('Tap in time with the music, at least four times.'), sig = inp({ value: s.time || '4/4', 'aria-label': 'Time signature' }), bars = inp({ inputMode: 'numeric', value: '16', 'aria-label': 'Bars' });
  let taps = [];
  const draw = () => {
    const b = bpmOk(bp.input.value), sg = T.parseSig(sig.value); if (!b || !sg) return fill(out, note(!b ? 'Enter a BPM from 20 to 400.' : 'Write the time signature like 4/4 or 7/8.', true));
    const q = T.beatMs(b), bar = T.barMs(b, sg), n = Math.max(0, parseFloat(bars.value) || 0);
    fill(out, h('table', { class: 'info' }, row('One bar', `${n2(bar)} ms`), row(`${n} bars`, `${mmss(bar * n / 1000)} (${(bar * n / 1000).toFixed(2)} s)`), row('One beat', `${n2(q)} ms, ${(1000 / q).toFixed(3)} Hz`)),
      h('h3', { class: 'gap' }, 'Delay times in milliseconds'), h('table', { class: 'info cr-delay' }, h('tr', null, ['Note', 'Straight', 'Dotted', 'Triplet'].map(x => h('td', { class: 'dim' }, x))), T.NOTE_LEN.map(([l, k]) => h('tr', null, h('td', { class: 'dim' }, l), [1, 1.5, 2 / 3].map(m => h('td', null, h('button', { type: 'button', class: 'cr-num', title: 'Copy', onclick: () => copyText((q * k * m).toFixed(2)) }, n2(q * k * m))))))),
      h('p', { class: 'dim' }, `Reverb: a pre-delay of ${n2(q / 16)} to ${n2(q / 8)} ms and a decay just under one bar (${(bar / 1000).toFixed(2)} s) stay in time.`));
  };
  const bp = bpmField(s.bpm || local.get('mus.bpm', '120'), draw);
  const tap = h('button', { type: 'button', class: 'cr-tap' }, 'Tap');
  tap.addEventListener('pointerdown', e => { e.preventDefault(); hit(); }); tap.addEventListener('keydown', e => { if (e.repeat) return; if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); hit(); } });
  const hit = () => { const now = performance.now(); if (taps.length && now - taps[taps.length - 1] > 2500) taps = []; taps.push(now); const b = T.tapTempo(taps); tap.classList.add('hit'); setTimeout(() => tap.classList.remove('hit'), 90); if (b && taps.length > 2) { bp.input.value = Math.round(b * 10) / 10; local.set('mus.bpm', bp.input.value); say(msg, `${taps.length} taps. Keep going for a steadier number.`); draw(); } else say(msg, 'Keep tapping.'); };
  const est = h('div', null), detect = guard(async p => {
    p = p || await chooseFolder('Choose an audio file', s.folder || '~/Music', { files: true }); if (!p) return; fill(est, spinner('Listening to ' + base(p)));
    try {
      const m = await get('/api/media/meta', { path: p }); if (m.size > 120e6 || (m.meta.dur || 0) > 900) throw Error('That file is too long to analyse on a phone. Use one under 15 minutes and 120 MB.');
      const b = await A.decode(fileUrl(p), 22050, 1); await new Promise(r => setTimeout(r, 30)); const r = A.tempo(b);
      const use = v => { bp.input.value = v; bp.input.dispatchEvent(new Event('input')); s.setBpm && s.setBpm(v); };
      fill(est, h('div', { class: 'cr-card' }, h('b', null, `Estimate: ${r.bpm} BPM`), h('p', { class: 'dim' }, `${base(p)}, from ${r.seconds} seconds of audio. ${r.clear > 3 ? 'The beat is clear, but it could still be half or double.' : 'The beat is not clear, so treat this as a guess.'} Check it with the tap button or the metronome.`), h('div', { class: 'row' }, [r.bpm, ...r.others].map(v => btn(`Use ${v}`, () => use(v))))));
    } catch (e) { fill(est, note(e.message, true)); }
  });
  sig.oninput = bars.oninput = draw;
  fill(el, h('div', { class: 'cr-tempo' }, tap, h('div', { class: 'grow cr-col' }, field('BPM', bp.el), h('div', { class: 'cr-two' }, field('Time signature', sig), field('Bars', bars)))), msg, out, h('h3', { class: 'gap' }, 'Tempo of an audio file'), h('div', { class: 'row' }, btn('Estimate from a file', () => detect(), { icon: 'note' })), est); draw();
}

// ---- keys
export function keyTool(el, s) {
  const m = /^([A-G][#b]?)\s*(.*)$/.exec(s.key || local.get('mus.key', 'A minor')) || [0, 'A', 'minor']; let tonic = T.TONICS.includes(m[1]) ? m[1] : 'A', id = Object.keys(T.SCALES).find(k => k === m[2] || T.SCALES[k][0].toLowerCase() === m[2]) || (/^maj/.test(m[2]) ? 'major' : 'minor');
  const out = h('div', { class: 'cr-col' }), P = T.pretty;
  const ts = select(T.TONICS.map(t => [t, P(t)]), tonic, v => { tonic = v; draw(); }), ss = select(Object.entries(T.SCALES).map(([k, v]) => [k, v[0]]), id, v => { id = v; draw(); });
  const go = k => { tonic = k.tonic; id = k.minor ? 'minor' : 'major'; ts.value = tonic; ss.value = id; draw(); };
  const wheel = () => {
    const NS = 'http://www.w3.org/2000/svg', S = (t, a) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); return e; }, svg = S('svg', { viewBox: '-105 -105 210 210', class: 'cr-wheel', role: 'group', 'aria-label': 'Camelot wheel, the circle of fifths with key codes' }), minor = T.isMinorish(id), here = T.camelot(T.pc(tonic), minor), ok = T.compatible(T.pc(tonic), minor).slice(0, 4).map(k => k.code);
    for (let n = 1; n <= 12; n++) for (const [l, r0, r1] of [['B', 66, 102], ['A', 34, 65]]) { const k = T.keyAt(n + l), a = (n * 30 - 90 - 15) * Math.PI / 180, b = a + Math.PI / 6, p = (r, t) => `${(r * Math.cos(t)).toFixed(2)} ${(r * Math.sin(t)).toFixed(2)}`, c = (a + b) / 2, rm = (r0 + r1) / 2;
      const grp = S('g', { class: k.code === here ? 'here' : ok.includes(k.code) ? 'ok' : '', tabindex: 0, role: 'button', 'aria-label': `${k.name}, ${k.code}` }); grp.append(S('path', { d: `M${p(r0, a)}L${p(r1, a)}A${r1} ${r1} 0 0 1 ${p(r1, b)}L${p(r0, b)}A${r0} ${r0} 0 0 0 ${p(r0, a)}Z` }));
      const t1 = S('text', { x: rm * Math.cos(c), y: rm * Math.sin(c) + 1 }), t2 = S('text', { x: rm * Math.cos(c), y: rm * Math.sin(c) + 9.5, class: 'sub' }); t1.textContent = P(k.tonic) + (k.minor ? 'm' : ''); t2.textContent = k.code; grp.append(t1, t2); grp.onclick = () => go(k); grp.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(k); } }; svg.append(grp); }
    return svg;
  };
  function draw() {
    const ns = T.scale(tonic, id), p = T.pc(tonic), minor = T.isMinorish(id), base0 = 48 + p, chords = T.chordsIn(tonic, id), main = id === 'major' || id === 'minor'; local.set('mus.key', `${tonic} ${id}`);
    const rel = T.keyAt(T.camelot(p, minor).replace(/[AB]/, x => x === 'A' ? 'B' : 'A')), par = { tonic: T.bestTonic(p, minor ? 'major' : 'minor'), minor: !minor };
    fill(out, h('div', { class: 'cr-chips' }, ns.map((n, i) => h('button', { type: 'button', class: 'cr-chip', onclick: guard(() => A.playNotes([base0 + T.SCALES[id][1][i]], .7)) }, P(n))), btn('Play scale', guard(() => A.playNotes([...T.SCALES[id][1], 12].map(x => base0 + x), .28, 'keys', .24)), { icon: 'play' })),
      h('div', { class: 'cr-keys' }, h('div', { class: 'cr-col grow' },
        h('table', { class: 'info' }, row('Camelot code', `${T.camelot(p, minor)}${main ? '' : ' (as ' + (minor ? 'minor' : 'major') + ')'}`), row(minor ? 'Relative major' : 'Relative minor', h('button', { type: 'button', class: 'linkish', onclick: () => go(rel) }, P(rel.name))), row(minor ? 'Parallel major' : 'Parallel minor', h('button', { type: 'button', class: 'linkish', onclick: () => go(par) }, P(par.tonic) + (minor ? ' major' : ' minor')))),
        chords.length > 0 && [h('h3', null, 'Chords in this key'), h('div', { class: 'cr-chips' }, chords.map(c => h('button', { type: 'button', class: 'cr-chip', title: c.kind, onclick: guard(() => A.playNotes([T.chord(c.name).bass, ...T.chord(c.name).notes], 1.1)) }, h('b', null, P(c.name)), h('small', null, c.degree))))],
        h('h3', null, 'Keys that mix well'), h('div', { class: 'cr-chips' }, T.compatible(p, minor).slice(1).map(k => h('button', { type: 'button', class: 'cr-chip', title: k.why, onclick: () => go(k) }, `${P(k.name)}`, h('small', null, k.code))))), wheel()));
  }
  fill(el, h('div', { class: 'cr-two' }, field('Root note', ts), field('Scale', ss)), out); draw();
}

// ---- tunings
export function tuningTool(el) {
  let inst = local.get('mus.inst', '6 string guitar'), a4 = 440; if (!T.TUNINGS[inst]) inst = '6 string guitar'; let tun = local.get('mus.tuning', 'Drop C');
  const out = h('div', { class: 'cr-col' }), is = select(Object.keys(T.TUNINGS), inst, v => { inst = v; draw(); }), ts = select([], '', v => { tun = v; draw(); }), ref = inp({ inputMode: 'decimal', value: '440' }), oct = select([1, 2, 3, 4, 5, 6].map(n => [String(n), `Octave ${n}`]), '3', () => draw());
  ref.oninput = () => { const v = parseFloat(ref.value); if (v >= 400 && v <= 480) { a4 = v; draw(); } };
  const tone = m => guard(async () => { const c = await A.audio(), o = c.createOscillator(), g = c.createGain(), t = c.currentTime + .02; o.type = 'triangle'; o.frequency.value = T.freq(m, a4); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(.4, t + .02); g.gain.setTargetAtTime(0, t + 1.6, .25); o.connect(g); g.connect(c.destination); o.start(t); o.stop(t + 3.2); });
  function draw() {
    const set = T.TUNINGS[inst]; if (!set[tun]) tun = Object.keys(set)[0]; fill(ts, Object.keys(set).map(k => h('option', { value: k }, k))); ts.value = tun; local.set('mus.inst', inst); local.set('mus.tuning', tun);
    const ns = set[tun].split(' '), std = set.Standard.split(' '), n0 = 12 * (+oct.value + 1);
    fill(out, h('table', { class: 'info' }, h('tr', null, ['String', 'Note', 'Frequency', 'From standard', ''].map(x => h('td', { class: 'dim' }, x))), ns.map((n, i) => { const m = T.midi(n), d = m - T.midi(std[i]); return h('tr', null, h('td', { class: 'dim' }, ns.length - i), h('td', null, h('b', null, T.pretty(n))), h('td', { class: 'val mono' }, T.freq(m, a4).toFixed(2) + ' Hz'), h('td', { class: 'dim' }, d ? `${d > 0 ? '+' : ''}${d}` : 'same'), h('td', null, ibtn('play', `Play ${n}`, tone(m), { size: 17 }))); })),
      h('p', { class: 'dim' }, 'The last column counts semitones. Low notes are hard to hear on a phone speaker, so use headphones.'), h('div', { class: 'cr-hd gap' }, h('h3', null, 'Note frequencies'), h('div', { style: { width: '130px' } }, oct)), h('div', { class: 'cr-freq' }, [...Array(12)].map((_, i) => h('button', { type: 'button', class: 'cr-chip', onclick: tone(n0 + i) }, h('b', null, T.pretty(T.SHARP[i])), h('small', null, T.freq(n0 + i, a4).toFixed(1))))));
  }
  fill(el, h('div', { class: 'cr-two' }, field('Instrument', is), field('Tuning', ts), field('A4 in Hz', ref)), out); draw();
}

// ---- chord sketch. ctx: { text, bpm, time, key, change(text) } when it belongs to a track
export function chordTool(el, s) {
  const area = h('textarea', { rows: 3, value: s.chords ?? local.get('mus.chords', 'Am | F | C | G'), spellcheck: false, autocapitalize: 'off', autocorrect: 'off', 'aria-label': 'Chords' }), msg = note(''), now = h('div', { class: 'cr-prog' }), pal = h('div', { class: 'cr-chips' });
  let vk = local.get('mus.voice', 'keys'), bassOn = true, clickOn = false, loop = true, clock = null, i = 0, plan = null, key = s.key || local.get('mus.key', 'A minor'), km = /^([A-G][#b]?)\s*(\w*)/.exec(key) || [0, 'A', 'minor'], root = km[1], mode = T.SCALES[km[2]] && T.SCALES[km[2]][1].length === 7 ? km[2] : /^maj/.test(km[2]) ? 'major' : 'minor';
  const bp = bpmField(s.bpm || local.get('mus.bpm', '120'), () => {}), play = btn('Play', () => clock ? stop() : start(), { icon: 'play', class: 'primary' }), sig = () => T.parseSig(s.time || '4/4') || { n: 4, d: 4 };
  const read = () => { const g = sig(); plan = T.progression(area.value, g.n * 4 / g.d); const b = T.barMs(bpmOk(bp.input.value) || 120, g) * plan.bars / 1000; say(msg, plan.bad.length ? `Not understood: ${plan.bad.join(', ')}. Try names like Am, F#m7, Bb, D5, Csus2 or G/B.` : plan.chords.length ? `${plan.bars} bar${plan.bars === 1 ? '' : 's'}, ${b.toFixed(1)} seconds` : 'Write chord names, with | between bars.', plan.bad.length > 0); fill(now, plan.chords.map((c, j) => h('button', { type: 'button', class: 'cr-chip' + (j && plan.chords[j - 1].bar !== c.bar ? ' bar-start' : ''), onclick: guard(() => c.notes.length && A.playNotes([c.bass, ...c.notes], 1.1, vk)) }, T.pretty(c.name)))); };
  const changed = () => { read(); s.change ? s.change(area.value) : local.set('mus.chords', area.value); };
  const start = guard(async () => {
    read(); if (!plan.chords.length) return; i = 0; const my = plan.chords, g = sig(); let left = 0, t;
    clock = new A.Clock((at, c, bus) => {
      const bpm = bpmOk(bp.input.value) || 120, q = 60 / bpm; if (left <= 1e-6) { if (i >= my.length) { if (!loop) return null; i = 0; } t = my[i]; left = t.beats; const j = i++; const len = t.beats * q; for (const n of t.notes) A.voice(c, bus, n, at, len * .94, vk); if (bassOn && t.bass != null) A.voice(c, bus, t.bass, at, len * .94, 'keys', .9); A.whenHeard(c, at, () => { [...now.children].forEach((b, k) => b.classList.toggle('on', k === j && !!clock)); }); clock && (clock.beat = i && my[j - 1] && my[j - 1].bar === t.bar ? clock.beat : 0); }
      const d = Math.min(left, 4 / g.d); if (clickOn) A.click(c, bus, at, clock && !clock.beat ? 2 : 0); if (clock) clock.beat = (clock.beat || 0) + 1; left -= d; return d * q; }, why => { clock = null; play.replaceChildren(icon('play', 17), 'Play'); [...now.children].forEach(b => b.classList.remove('on')); if (why) toast(why, 'warn'); });
    try { await clock.start(); play.replaceChildren(icon('stop', 17), 'Stop'); } catch (e) { clock = null; throw e; }
  });
  const stop = () => clock && clock.stop();
  const add = n => { const v = area.value.replace(/\s+$/, ''); area.value = v + (v ? (/\|$/.test(v) ? ' ' : ' | ') : '') + n; changed(); };
  const palette = () => fill(pal, T.chordsIn(root, mode).flatMap(c => [c, /^[A-G][#b]?m?$/.test(c.name) && { name: c.name.replace('m', '') + '5', degree: 'power' }]).filter(Boolean).filter((c, j, a) => a.findIndex(x => x.name === c.name) === j).sort((a, b) => (a.degree === 'power') - (b.degree === 'power')).map(c => h('button', { type: 'button', class: 'cr-chip', title: `Add ${c.name}`, onclick: guard(() => { add(c.name); return A.playNotes([T.chord(c.name).bass, ...T.chord(c.name).notes], .8, vk); }) }, h('b', null, T.pretty(c.name)), c.degree !== 'power' && h('small', null, c.degree))));
  area.addEventListener('input', changed); bp.input.addEventListener('input', read);
  fill(el, field(s.change ? 'Chords for this track, saved with it' : 'Chords', area), msg, now, h('div', { class: 'row' }, play, btn('Clear', () => { area.value = ''; changed(); })), h('div', { class: 'cr-two' }, field('BPM', bp.el), field('Sound', select(A.VOICE_NAMES, vk, v => { vk = v; local.set('mus.voice', v); }))), h('div', { class: 'row' }, check('Repeat', loop, v => { loop = v; }), check('Bass note', bassOn, v => { bassOn = v; }), check('Click', clickOn, v => { clickOn = v; })),
    h('h3', { class: 'gap' }, 'Add a chord from a key'), h('div', { class: 'cr-two' }, field('Root note', select(T.TONICS.map(t => [t, T.pretty(t)]), root, v => { root = v; palette(); })), field('Scale', select(Object.entries(T.SCALES).filter(([, v]) => v[1].length === 7).map(([k, v]) => [k, v[0]]), mode, v => { mode = v; palette(); }))), pal, h('p', { class: 'dim' }, 'A sketch pad for ideas with simple built-in sounds. Use | between bars, % to repeat a chord and - for a rest.'));
  read(); palette(); return stop;
}

// ---- metronome
export function metronome(el, s) {
  let clock = null, n = 0; const sig = inp({ value: s.time || local.get('mus.sig', '4/4'), 'aria-label': 'Time signature' }), sub = select([['1', 'Beats only'], ['2', 'Two per beat'], ['3', 'Triplets'], ['4', 'Four per beat']], '1'), dots = h('div', { class: 'cr-dots', 'aria-hidden': true }), msg = note('');
  const bp = bpmField(s.bpm || local.get('mus.bpm', '120'), () => say(msg, bpmOk(bp.input.value) ? '' : 'Enter a BPM from 20 to 400.', true)), go = h('button', { type: 'button', class: 'cr-tap' }, 'Start');
  const lights = () => { const g = T.parseSig(sig.value); fill(dots, [...Array(Math.min(16, g ? g.n : 4))].map(() => h('i'))); };
  sig.oninput = () => { const g = T.parseSig(sig.value); say(msg, g ? '' : 'Write it like 4/4 or 7/8.', true); if (g) { local.set('mus.sig', sig.value); lights(); n = 0; } };
  const start = guard(async () => {
    n = 0; clock = new A.Clock((at, c, bus) => { const g = T.parseSig(sig.value) || { n: 4, d: 4 }, k = +sub.value, b = Math.floor(n / k) % g.n, first = n % k === 0, d = 60 / (bpmOk(bp.input.value) || 120) * 4 / g.d / k; A.click(c, bus, at, first ? (b === 0 ? 2 : 1) : 0); if (first) A.whenHeard(c, at, () => [...dots.children].forEach((x, j) => x.classList.toggle('on', !!clock && j === b))); n = (n + 1) % (g.n * k); return d; }, why => { clock = null; go.textContent = 'Start'; [...dots.children].forEach(x => x.classList.remove('on')); if (why) say(msg, why, true); });
    try { await clock.start(); go.textContent = 'Stop'; say(msg, ''); } catch (e) { clock = null; throw e; }
  });
  go.onclick = () => clock ? clock.stop() : start(); lights();
  fill(el, h('div', { class: 'cr-tempo' }, go, h('div', { class: 'grow cr-col' }, field('BPM, counted in quarter notes', bp.el), h('div', { class: 'cr-two' }, field('Time signature', sig), field('Clicks', sub)))), dots, msg, h('p', { class: 'dim' }, 'Clicks are timed by the audio hardware, not by the page. It stops when this page goes to the background or the phone locks.'));
  return () => clock && clock.stop();
}

// ---- A/B comparison
const MAX_AB = 720;
export function compareTool(el, s) {
  const st = [{ path: null }, { path: null }], cv = h('canvas', { class: 'cr-wave', role: 'slider', 'aria-label': 'Position', tabIndex: 0 }), msg = note('Choose two versions of the same track.'), time = h('span', { class: 'mono' }, '0:00'), cards = [h('div', { class: 'cr-card' }), h('div', { class: 'cr-card' })];
  let ab = null, match = true, raf = 0, loop = null, dead = false; const play = btn('Play', guard(async () => { if (!ab) throw Error('Choose a file first.'); if (ab.playing) ab.halt(); else await ab.play(); ui(); }), { icon: 'play', class: 'primary' }), swap = btn('Switch to B', () => pick(1 - ab.cur)), loopB = check('Loop', false, v => { if (!ab) return; if (v && !loop) loop = [0, Math.min(ab.length, 10)]; ab.setLoop(v ? loop : null).then(ui).catch(fail); }), from = btn('Loop from here', () => mark(0)), to = btn('Loop to here', () => mark(1));
  const gains = () => { const l = st.map(x => x.info ? x.info.lufs : null); if (!match || l.some(x => x == null || !isFinite(x))) return [1, 1]; const low = Math.min(...l); return l.map(x => 10 ** ((low - x) / 20)); };
  const pick = i => { if (!ab || !st[i].buf) return; ab.pick(i); ui(); };
  const mark = k => { if (!ab) return; const t = ab.now(), e = ab.length; loop = loop || [0, e]; loop[k] = t; if (loop[1] - loop[0] < .1) loop = k ? [Math.max(0, t - 4), t] : [t, Math.min(e, t + 4)]; if (loop[1] - loop[0] < .1) loop = [0, e]; loop = [...loop]; loopB.input.checked = true; ab.setLoop(loop).then(ui).catch(fail); };
  function ui() {
    if (dead) return; const g = gains(); play.replaceChildren(icon(ab && ab.playing ? 'stop' : 'play', 17), ab && ab.playing ? 'Pause' : 'Play'); swap.textContent = ab && ab.cur ? 'Switch to A' : 'Switch to B'; swap.disabled = !(st[0].buf && st[1].buf);
    cards.forEach((c, i) => { const x = st[i], on = ab && ab.cur === i && x.buf; c.classList.toggle('live', !!on); fill(c, h('div', { class: 'cr-hd' }, h('h3', null, `${'AB'[i]}: ${x.path ? base(x.path) : 'nothing chosen'}`), on && h('span', { class: 'cr-tag ok' }, 'You hear this')), x.busy ? spinner(x.busy) : x.info && h('p', { class: 'dim' }, `${mmss(x.buf.duration)}, about ${isFinite(x.info.lufs) ? x.info.lufs.toFixed(1) : '-inf'} LUFS, peak ${x.info.peak.toFixed(1)} dB${match && g[i] < .995 ? `. Turned down ${(-20 * Math.log10(g[i])).toFixed(1)} dB to match` : ''}`), h('div', { class: 'row' }, btn(x.path ? 'Change file' : 'Choose file', () => choose(i), { icon: 'folder' }), x.buf && !on && btn('Listen', () => pick(i)))); });
    from.disabled = to.disabled = !ab; if (ab && ab.playing && !raf) raf = requestAnimationFrame(tick); wave();
  }
  const tick = () => { raf = 0; if (dead || !ab) return; wave(); if (ab.playing) raf = requestAnimationFrame(tick); };
  function wave() {
    const w = cv.clientWidth, H = 96, r = Math.min(2, devicePixelRatio || 1); if (!w) return; if (cv.width !== Math.round(w * r)) { cv.width = Math.round(w * r); cv.height = H * r; } const x = cv.getContext('2d'), css = getComputedStyle(el), C = n => css.getPropertyValue(n).trim(), L = ab ? ab.length : 1; x.setTransform(r, 0, 0, r, 0, 0); x.clearRect(0, 0, w, H);
    if (loop && loopB.input.checked) { x.fillStyle = C('--accent'); x.globalAlpha = .16; x.fillRect(loop[0] / L * w, 0, (loop[1] - loop[0]) / L * w, H); x.globalAlpha = 1; }
    const cur = ab ? st[ab.cur] : null; if (cur && cur.peaks) { x.fillStyle = C('--dim'); const n = cur.peaks.length, k = cur.buf.duration / L * w, g = gains()[ab.cur]; for (let i = 0; i < n; i++) { const v = Math.max(1, cur.peaks[i] * g * (H - 8)); x.fillRect(i / n * k, (H - v) / 2, Math.max(.8, k / n - .4), v); } }
    if (ab) { const t = ab.now(); x.fillStyle = C('--accent'); x.fillRect(t / L * w - 1, 0, 2, H); time.textContent = `${mmss(t)} of ${mmss(L)}`; cv.setAttribute('aria-valuetext', time.textContent); }
  }
  const seekTo = e => { if (!ab) return; const r = cv.getBoundingClientRect(); ab.seek(Math.max(0, Math.min(ab.length - .05, (e.clientX - r.left) / r.width * ab.length))).then(ui).catch(fail); };
  cv.addEventListener('pointerdown', seekTo); cv.addEventListener('keydown', e => { if (!ab) return; const d = { ArrowLeft: -2, ArrowRight: 2 }[e.key]; if (d) { ab.seek(Math.max(0, Math.min(ab.length - .1, ab.now() + d))).then(ui).catch(fail); e.preventDefault(); } });
  const load = guard(async (i, p) => {
    const x = st[i]; if (ab) ab.halt(); Object.assign(x, { path: p, buf: null, info: null, peaks: null, busy: 'Reading' }); ab = null; ui();
    try {
      const m = await get('/api/media/meta', { path: p }), other = st[1 - i]; if (m.size > 250e6 || (m.meta.dur || 0) + (other.buf ? other.buf.duration : 0) > MAX_AB) throw Error('Both files together can be up to 12 minutes long. Longer ones would use more memory than Safari allows.');
      const c = await A.audio().catch(() => null); x.busy = 'Decoding'; ui(); const buf = await A.decode(fileUrl(p), c ? c.sampleRate : 44100); if (dead || x.path !== p) return; if (buf.duration + (other.buf ? other.buf.duration : 0) > MAX_AB) throw Error('Both files together can be up to 12 minutes long.');
      x.busy = 'Measuring loudness'; ui(); await new Promise(r => setTimeout(r, 30)); x.info = await A.loudness(buf); x.peaks = A.peaks(buf, 300); x.buf = buf; x.busy = null; if (dead) return;
      ab = new A.Compare(st.map(y => y.buf), gains()); ab.onend = ui; ab.cur = st[0].buf ? 0 : 1; loop = null; loopB.input.checked = false; say(msg, st[0].buf && st[1].buf ? (Math.abs(st[0].buf.duration - st[1].buf.duration) > 1 ? 'The two files have different lengths, so they may not line up.' : 'Both files play from the same clock, so switching keeps your place.') : 'Now choose the other version.');
    } catch (e) { x.busy = null; x.path = null; say(msg, e.message, true); ab = st.some(y => y.buf) ? new A.Compare(st.map(y => y.buf), gains()) : null; if (ab) ab.cur = st[0].buf ? 0 : 1; } ui();
  });
  const choose = guard(async i => { const p = await chooseFolder(`Choose version ${'AB'[i]}`, s.folder || '~/Music', { files: true }); if (p) await load(i, p); });
  const ro = new ResizeObserver(wave); ro.observe(cv);
  fill(el, h('div', { class: 'cr-ab' }, cards), msg, cv, h('div', { class: 'row' }, play, swap, time), h('div', { class: 'row' }, from, to, loopB, check('Match loudness', match, v => { match = v; if (ab) ab.level(gains()); ui(); })), h('p', { class: 'dim' }, 'Louder usually sounds better, so the louder file is turned down to the level of the quieter one. Levels follow the BS.1770 loudness method and are close to, not the same as, a mastering meter.')); ui();
  (async () => { for (const [i, p] of (s.compare || []).slice(0, 2).entries()) if (!dead) await load(i, p); })();
  return () => { dead = true; ro.disconnect(); if (ab) ab.halt(); st.forEach(x => { x.buf = null; }); };
}
