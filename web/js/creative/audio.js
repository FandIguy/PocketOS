// Web Audio: one shared context started by a tap, simple synth voices, a look-ahead scheduler,
// and measurements (loudness, tempo) that work on decoded files.
import { freq } from './theory.js';

let ctx = null, out = null;
export async function audio() {        // call from a tap: iOS only starts sound then
  if (!ctx) {
    try { if (navigator.audioSession) navigator.audioSession.type = 'playback'; } catch { /* older Safari: the silent switch mutes sound */ }
    ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
    out = ctx.createDynamicsCompressor(); out.threshold.value = -6; out.connect(ctx.destination);
  }
  if (ctx.state !== 'running') await Promise.race([ctx.resume(), new Promise((_, no) => setTimeout(() => no(Error('Sound did not start. Tap again, and check that no call is active.')), 3000))]);
  return ctx;
}

// -- voices
const VOICES = {
  pad: { type: 'sawtooth', cut: 900, a: .08, r: .5, g: .11, detune: 7 }, keys: { type: 'triangle', cut: 2600, a: .005, r: .35, g: .26, decay: 1.4 },
  pluck: { type: 'square', cut: 1500, a: .003, r: .1, g: .13, decay: .3 }, organ: { type: 'sine', cut: 6000, a: .02, r: .06, g: .2, octave: true },
};
export const VOICE_NAMES = [['keys', 'Soft keys'], ['pad', 'Saw pad'], ['pluck', 'Square pluck'], ['organ', 'Organ']];
export function voice(c, bus, midi, at, len, kind = 'keys', level = 1) {
  const v = VOICES[kind] || VOICES.keys, g = c.createGain(), f = c.createBiquadFilter(), end = at + len; f.type = 'lowpass'; f.frequency.value = Math.min(v.cut * (midi < 48 ? .6 : 1), 16000);
  g.gain.setValueAtTime(0, at); g.gain.linearRampToValueAtTime(v.g * level, at + v.a);
  if (v.decay) g.gain.setTargetAtTime(v.g * level * .12, at + v.a, v.decay / 2);
  g.gain.setTargetAtTime(0, end, v.r / 4); f.connect(g); g.connect(bus);
  for (const [mul, det] of v.detune ? [[1, -v.detune], [1, v.detune]] : v.octave ? [[1, 0], [2, 0]] : [[1, 0]]) { const o = c.createOscillator(); o.type = v.type; o.frequency.value = freq(midi) * mul; o.detune.value = det; o.connect(f); o.start(at); o.stop(end + v.r + .1); }
}
export async function playNotes(notes, len = 1.2, kind = 'keys', gap = 0) { const c = await audio(); notes.forEach((n, i) => voice(c, out, n, c.currentTime + .03 + i * gap, len, kind)); }

// Calls step(time) for each event a little ahead of time. step returns seconds until the next, or null to stop.
export class Clock {
  constructor(step, onstop) { this.step = step; this.onstop = onstop; }
  async start() {
    const c = this.c = await audio(); this.bus = c.createGain(); this.bus.connect(out); this.next = c.currentTime + .08; this.on = true;
    const run = () => { if (!this.on) return; if (c.state !== 'running' || this.next < c.currentTime - .3) return this.stop(c.state !== 'running' ? 'Sound was interrupted.' : 'Paused, because the page was in the background.');
      while (this.next < c.currentTime + .15) { const d = this.step(this.next, c, this.bus); if (d == null) { this.on = false; clearInterval(this.t); setTimeout(() => this.onstop && this.onstop(), 400); return; } this.next += d; } };
    this.t = setInterval(run, 25); run();
  }
  stop(why) { if (!this.on) return; this.on = false; clearInterval(this.t); const n = this.c.currentTime; this.bus.gain.setTargetAtTime(0, n, .015); setTimeout(() => this.bus.disconnect(), 200); this.onstop && this.onstop(why); }
}
export function click(c, bus, at, accent) {
  const o = c.createOscillator(), g = c.createGain(); o.type = 'square'; o.frequency.value = accent === 2 ? 1760 : accent ? 1175 : 880; const v = accent === 2 ? .32 : accent ? .2 : .09;
  g.gain.setValueAtTime(v, at); g.gain.exponentialRampToValueAtTime(.0005, at + .045); o.connect(g); g.connect(bus); o.start(at); o.stop(at + .05);
}
// Runs fn on screen when the sound at `at` is heard, as closely as the browser can tell.
export function whenHeard(c, at, fn) { setTimeout(fn, Math.max(0, (at - c.currentTime + (c.outputLatency || c.baseLatency || 0)) * 1000)); }

// -- files
const OAC = () => window.OfflineAudioContext || window.webkitOfflineAudioContext;
export async function decode(url, rate, channels = 2) {      // the offline context resamples, which keeps memory down
  const r = await fetch(url); if (!r.ok) throw Error((await r.json().catch(() => ({}))).message || 'The file could not be read.');
  const b = await r.arrayBuffer();
  try { return await new (OAC())(channels, 1, rate).decodeAudioData(b); } catch { throw Error('This browser can’t decode that audio file.'); }
}
// Integrated loudness after ITU-R BS.1770-4: K-weighting at 48 kHz, 400 ms blocks, two gates.
export async function loudness(buf) {
  let b = buf; if (b.sampleRate !== 48000) { const o = new (OAC())(b.numberOfChannels, Math.ceil(b.duration * 48000), 48000), s = o.createBufferSource(); s.buffer = b; s.connect(o.destination); s.start(); b = await o.startRendering(); }
  const hop = 4800, n = Math.floor(b.length / hop), sums = new Float64Array(n); let peak = 0;
  for (let ch = 0; ch < Math.min(2, b.numberOfChannels); ch++) {
    const x = b.getChannelData(ch); let a1 = 0, a2 = 0, c1 = 0, c2 = 0, d1 = 0, d2 = 0, e1 = 0, e2 = 0;
    for (let k = 0; k < n; k++) {
      if (k % 600 === 599) await new Promise(r => setTimeout(r));
      let s = 0; for (let i = k * hop, z = i + hop; i < z; i++) {
        const v = x[i], w = 1.53512485958697 * v - 2.69169618940638 * a1 + 1.19839281085285 * a2 + 1.69065929318241 * c1 - .73248077421585 * c2; a2 = a1; a1 = v; c2 = c1; c1 = w;
        const y = w - 2 * d1 + d2 + 1.99004745483398 * e1 - .99007225036621 * e2; d2 = d1; d1 = w; e2 = e1; e1 = y; s += y * y; const q = v < 0 ? -v : v; if (q > peak) peak = q;
      }
      sums[k] += s;
    }
  }
  const pw = []; for (let k = 0; k + 4 <= n; k++) pw.push((sums[k] + sums[k + 1] + sums[k + 2] + sums[k + 3]) / (4 * hop));
  const mean = a => a.reduce((p, q) => p + q, 0) / a.length, lk = p => -.691 + 10 * Math.log10(p), g1 = pw.filter(p => p > 0 && lk(p) > -70); if (!g1.length) return { lufs: -Infinity, peak: 20 * Math.log10(peak || 1e-9) };
  const lim = lk(mean(g1)) - 10, g2 = g1.filter(p => lk(p) > lim); return { lufs: lk(mean(g2)), peak: 20 * Math.log10(peak) };
}
// Tempo estimate: how strongly the rhythm of note starts repeats at each speed.
export function tempo(buf, lo = 60, hi = 200) {
  const sr = buf.sampleRate, hop = Math.round(sr / 200), fps = sr / hop, x = buf.getChannelData(0), from = buf.duration > 100 ? Math.floor(buf.length / 2 - sr * 45) : 0, len = Math.min(x.length - from, sr * 90), n = Math.floor(len / hop);
  if (n < fps * 4) throw Error('At least 4 seconds of audio are needed.');
  const on = new Float32Array(n), cuts = [150, 1500], y = [0, 0], prev = [0, 0, 0];
  for (let k = 0; k < n; k++) {
    const e = [0, 0, 0]; for (let i = from + k * hop, z = i + hop; i < z; i++) { const v = x[i]; for (let b = 0; b < 2; b++) y[b] += (v - y[b]) * (1 - Math.exp(-2 * Math.PI * cuts[b] / sr)); const l = y[0], m = y[1] - y[0], h = v - y[1]; e[0] += l * l; e[1] += m * m; e[2] += h * h; }
    for (let b = 0; b < 3; b++) { const g = Math.log1p(1000 * e[b] / hop); if (k) on[k] += Math.max(0, g - prev[b]); prev[b] = g; }
  }
  const w = Math.round(fps * .5); let sum = 0; const flat = new Float32Array(n); for (let k = 0; k < n; k++) { sum += on[k]; if (k >= w) sum -= on[k - w]; flat[k] = Math.max(0, on[k] - sum / Math.min(k + 1, w)); }
  const sm = flat.map((v, k) => v + .6 * ((flat[k - 1] || 0) + (flat[k + 1] || 0))), max = Math.min(n - 1, Math.ceil(fps * 60 / lo * 4) + 2), ac = new Float32Array(max + 1);
  for (let l = 0; l <= max; l++) { let s = 0; for (let k = l; k < n; k++) s += sm[k] * sm[k - l]; ac[l] = s / (n - l); }
  if (!ac[0]) throw Error('This part of the file is silent.');
  const at = l => { const i = Math.floor(l), f = l - i; return i + 1 > max ? 0 : ac[i] * (1 - f) + ac[i + 1] * f; }, score = b => { const l = fps * 60 / b; return (at(l) + .8 * at(2 * l) + .5 * at(3 * l) + .8 * at(4 * l)) / 3.1 * Math.exp(-.5 * (Math.log2(b / 125) / .9) ** 2); };
  const all = []; for (let b = lo; b <= hi; b += .1) all.push([b, score(b)]);
  const best = all.reduce((a, b) => b[1] > a[1] ? b : a), mean = all.reduce((a, b) => a + b[1], 0) / all.length;
  return { bpm: Math.round(best[0] * 10) / 10, clear: mean ? best[1] / mean : 0, others: [best[0] / 2, best[0] * 2].filter(b => b >= 50 && b <= 220).map(b => Math.round(b * 10) / 10), seconds: Math.round(n / fps) };
}
export function peaks(buf, n) { const x = buf.getChannelData(0), out = new Float32Array(n), st = x.length / n, skip = Math.max(1, Math.floor(st / 200)); for (let i = 0; i < n; i++) { let m = 0; for (let j = Math.floor(i * st), z = Math.min(x.length, (i + 1) * st); j < z; j += skip) { const v = Math.abs(x[j]); if (v > m) m = v; } out[i] = m; } return out; }
// Plays two decoded files from the same clock, so switching is instant and loops are exact.
export class Compare {
  constructor(bufs, gains) { this.bufs = bufs; this.gains = gains; this.pos = 0; this.cur = 0; this.loop = null; }
  get length() { return Math.max(...this.bufs.map(b => b ? b.duration : 0)); }
  now() { if (!this.playing) return this.pos; let t = this.pos + ctx.currentTime - this.t0; if (this.loop && t >= this.loop[1]) t = this.loop[0] + (t - this.loop[0]) % (this.loop[1] - this.loop[0]); return Math.min(Math.max(t, 0), this.length); }
  async play() {
    const c = await audio(); this.halt(); this.t0 = c.currentTime + .05; if (this.loop && (this.pos < this.loop[0] || this.pos >= this.loop[1])) this.pos = this.loop[0]; if (this.pos >= this.length - .05) this.pos = 0;
    this.nodes = this.bufs.map((b, i) => { if (!b) return null; const s = c.createBufferSource(), g = c.createGain(); s.buffer = b; g.gain.value = i === this.cur ? this.gains[i] : 0; s.connect(g); g.connect(c.destination); if (this.loop) { s.loop = true; s.loopStart = this.loop[0]; s.loopEnd = this.loop[1]; } if (this.pos < b.duration) s.start(this.t0, this.pos); return { s, g }; });
    const long = this.bufs[1] && (!this.bufs[0] || this.bufs[1].duration > this.bufs[0].duration) ? 1 : 0; this.nodes[long].s.onended = () => { if (this.playing && !this.loop) { this.halt(); this.pos = 0; this.onend && this.onend(); } }; this.playing = true;
  }
  halt() { if (!this.playing) return; const p = this.now(); this.playing = false; this.nodes.forEach(n => { if (n) { n.s.onended = null; try { n.s.stop(); } catch { /* never started */ } n.g.disconnect(); } }); this.pos = p; }
  async seek(t) { const was = this.playing; this.halt(); this.pos = t; if (was) await this.play(); }
  pick(i) { this.cur = i; if (this.playing) this.nodes.forEach((n, j) => n && n.g.gain.setTargetAtTime(j === i ? this.gains[j] : 0, ctx.currentTime, .004)); }
  level(g) { this.gains = g; this.pick(this.cur); }
  async setLoop(l) { const was = this.playing; this.halt(); this.loop = l; if (was) await this.play(); }
}
