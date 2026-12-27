// Music theory as plain functions: spelling, scales, chords, tunings, tempo arithmetic, syllables.
const L = 'CDEFGAB', PC = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
export const mod12 = n => ((n % 12) + 12) % 12;
export const SHARP = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
export const TONICS = ['C', 'Db', 'C#', 'D', 'Eb', 'D#', 'E', 'F', 'F#', 'Gb', 'G', 'Ab', 'G#', 'A', 'Bb', 'A#', 'B'];
export const pc = name => { const m = /^([A-G])([#b]*)$/.exec(name); return m ? mod12(PC[m[1]] + [...m[2]].reduce((a, c) => a + (c === '#' ? 1 : -1), 0)) : null; };
export const pretty = s => s.replace(/#/g, '♯').replace(/(^|[^A-Za-z])([A-G])(b+)/g, (m, x, l, f) => x + l + '♭'.repeat(f.length)).replace(/b5/g, '♭5');
export const freq = (midi, a4 = 440) => a4 * 2 ** ((midi - 69) / 12);
export const noteName = midi => SHARP[mod12(midi)] + (Math.floor(midi / 12) - 1);
export const midi = name => { const m = /^([A-G][#b]*)(-?\d+)$/.exec(name); if (!m) return null; const base = 12 * (+m[2] + 1); return base + PC[m[1][0]] + [...m[1].slice(1)].reduce((a, c) => a + (c === '#' ? 1 : -1), 0); };

export const SCALES = {
  major: ['Major', [0, 2, 4, 5, 7, 9, 11]], minor: ['Natural minor', [0, 2, 3, 5, 7, 8, 10]], harmonic: ['Harmonic minor', [0, 2, 3, 5, 7, 8, 11]], melodic: ['Melodic minor (rising)', [0, 2, 3, 5, 7, 9, 11]],
  dorian: ['Dorian', [0, 2, 3, 5, 7, 9, 10]], phrygian: ['Phrygian', [0, 1, 3, 5, 7, 8, 10]], phrygdom: ['Phrygian dominant', [0, 1, 4, 5, 7, 8, 10]], lydian: ['Lydian', [0, 2, 4, 6, 7, 9, 11]], mixolydian: ['Mixolydian', [0, 2, 4, 5, 7, 9, 10]], locrian: ['Locrian', [0, 1, 3, 5, 6, 8, 10]],
  minpent: ['Minor pentatonic', [0, 3, 5, 7, 10]], majpent: ['Major pentatonic', [0, 2, 4, 7, 9]], blues: ['Blues', [0, 3, 5, 6, 7, 10]], hungarian: ['Hungarian minor', [0, 2, 3, 6, 7, 8, 11]], dim: ['Diminished (half-whole)', [0, 1, 3, 4, 6, 7, 9, 10]],
};
// Letters each step of a scale uses, so F# minor is spelled F# G# A and not Gb Ab A.
const STEPS = { minpent: [0, 2, 3, 4, 6], majpent: [0, 1, 2, 4, 5], blues: [0, 2, 3, 4, 4, 6], dim: [0, 1, 2, 2, 3, 4, 5, 6] };
export function scale(tonic, id) {
  const iv = SCALES[id][1], st = STEPS[id] || iv.map((_, i) => i), at = L.indexOf(tonic[0]), root = pc(tonic);
  return iv.map((n, i) => { const l = L[(at + st[i]) % 7]; let d = mod12(root + n - PC[l]); if (d > 6) d -= 12; return Math.abs(d) > 2 ? SHARP[mod12(root + n)] : l + (d > 0 ? '#' : 'b').repeat(Math.abs(d)); });
}
const accidentals = ns => ns.reduce((a, n) => a + n.length - 1, 0);
// The tonic name with the fewest sharps or flats for a pitch class.
export const bestTonic = (p, id) => TONICS.filter(t => pc(t) === mod12(p)).sort((a, b) => accidentals(scale(a, id)) - accidentals(scale(b, id)))[0];
const TRI = { '4,7': ['', 'major'], '3,7': ['m', 'minor'], '3,6': ['dim', 'diminished'], '4,8': ['aug', 'augmented'], '4,6': ['(b5)', 'major flat five'], '2,6': ['?', '']};
const ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII'];
export function chordsIn(tonic, id) {
  const iv = SCALES[id][1], ns = scale(tonic, id); if (iv.length !== 7) return [];
  return iv.map((n, i) => { const a = mod12(iv[(i + 2) % 7] - n), b = mod12(iv[(i + 4) % 7] - n), t = TRI[a + ',' + b]; if (!t || t[0] === '?' || t[0] === '(b5)') return null; const minor = a === 3; return { name: ns[i] + t[0], degree: (minor ? ROMAN[i].toLowerCase() : ROMAN[i]) + (t[0] === 'dim' ? '°' : t[0] === 'aug' ? '+' : ''), kind: t[1] }; }).filter(Boolean);
}
// Camelot wheel: 8B is C major, 8A is A minor; one step round is a fifth.
export const camelot = (p, minor) => { const maj = minor ? p + 3 : p, n = mod12(mod12(maj * 7) + 7) + 1; return n + (minor ? 'A' : 'B'); };
export const keyAt = code => { const m = /^(\d+)([AB])$/.exec(code), minor = m[2] === 'A', maj = mod12((+m[1] - 8) * 7), p = minor ? mod12(maj + 9) : maj; return { code, minor, tonic: bestTonic(p, minor ? 'minor' : 'major'), name: bestTonic(p, minor ? 'minor' : 'major') + (minor ? ' minor' : ' major') }; };
export function compatible(p, minor) {
  const c = camelot(p, minor), n = parseInt(c), s = c.slice(-1), w = k => (k + 11) % 12 + 1;
  return [['Same key', c], ['One fifth up', w(n + 1) + s], ['One fifth down', w(n - 1) + s], [minor ? 'Relative major' : 'Relative minor', n + (s === 'A' ? 'B' : 'A')], ['Energy lift: a whole tone up', w(n + 2) + s], ['One semitone up', w(n + 7) + s]].map(([why, k]) => ({ why, ...keyAt(k) }));
}
export const isMinorish = id => SCALES[id][1].includes(3) && !SCALES[id][1].includes(4);

const Q = { '': [0, 4, 7], maj: [0, 4, 7], M: [0, 4, 7], m: [0, 3, 7], min: [0, 3, 7], '-': [0, 3, 7], dim: [0, 3, 6], '°': [0, 3, 6], aug: [0, 4, 8], '+': [0, 4, 8], 5: [0, 7, 12], sus2: [0, 2, 7], sus4: [0, 5, 7], sus: [0, 5, 7], 6: [0, 4, 7, 9], m6: [0, 3, 7, 9], 7: [0, 4, 7, 10], maj7: [0, 4, 7, 11], M7: [0, 4, 7, 11], m7: [0, 3, 7, 10], min7: [0, 3, 7, 10], dim7: [0, 3, 6, 9], m7b5: [0, 3, 6, 10], add9: [0, 4, 7, 14], madd9: [0, 3, 7, 14], 9: [0, 4, 7, 10, 14], m9: [0, 3, 7, 10, 14], maj9: [0, 4, 7, 11, 14], mmaj7: [0, 3, 7, 11] };
export function chord(name) {
  const m = /^([A-G](?:#|b)?)(.*?)(?:\/([A-G](?:#|b)?))?$/.exec(name.replace(/♯/g, '#').replace(/♭/g, 'b')); if (!m || !(m[2] in Q)) return null;
  const root = pc(m[1]), low = 48 + root > 55 ? 36 + root : 48 + root, notes = Q[m[2]].map(n => low + n), bass = (m[3] ? pc(m[3]) : root) + 36;
  return { name, bass, notes };
}
// "Am F | C G/B" : bars are split by |, chords inside a bar share it evenly.
export function progression(text, beats = 4) {
  const out = [], bad = [];
  const bars = text.split(/[|\n]/).map(b => b.trim().split(/\s+/).filter(Boolean)).filter(b => b.length);
  bars.forEach((b, i) => b.forEach(n => { const c = n === '%' ? out.length && { ...out[out.length - 1] } : /^(-|N\.?C\.?)$/i.test(n) ? { name: 'rest', notes: [], bass: null } : chord(n); if (c) out.push({ ...c, bar: i, beats: beats / b.length }); else bad.push(n); }));
  return { bars: bars.length, chords: out, bad };
}

export const TUNINGS = {
  '6 string guitar': { Standard: 'E2 A2 D3 G3 B3 E4', 'Half step down': 'Eb2 Ab2 Db3 Gb3 Bb3 Eb4', 'D standard': 'D2 G2 C3 F3 A3 D4', 'C standard': 'C2 F2 Bb2 Eb3 G3 C4', 'B standard (baritone)': 'B1 E2 A2 D3 F#3 B3', 'Drop D': 'D2 A2 D3 G3 B3 E4', 'Drop C#': 'C#2 G#2 C#3 F#3 A#3 D#4', 'Drop C': 'C2 G2 C3 F3 A3 D4', 'Drop B': 'B1 F#2 B2 E3 G#3 C#4', 'Drop A#': 'A#1 F2 A#2 D#3 G3 C4', 'Drop A': 'A1 E2 A2 D3 F#3 B3', 'Open D': 'D2 A2 D3 F#3 A3 D4', 'Open G': 'D2 G2 D3 G3 B3 D4', DADGAD: 'D2 A2 D3 G3 A3 D4' },
  '7 string guitar': { Standard: 'B1 E2 A2 D3 G3 B3 E4', 'Drop A': 'A1 E2 A2 D3 G3 B3 E4', 'A standard': 'A1 D2 G2 C3 F3 A3 D4', 'Drop G': 'G1 D2 G2 C3 F3 A3 D4' },
  '8 string guitar': { Standard: 'F#1 B1 E2 A2 D3 G3 B3 E4', 'Drop E': 'E1 B1 E2 A2 D3 G3 B3 E4' },
  '4 string bass': { Standard: 'E1 A1 D2 G2', 'Drop D': 'D1 A1 D2 G2', 'D standard': 'D1 G1 C2 F2', 'Drop C': 'C1 G1 C2 F2', 'C standard': 'C1 F1 Bb1 Eb2', 'B standard': 'B0 E1 A1 D2' },
  '5 string bass': { Standard: 'B0 E1 A1 D2 G2', 'Drop A': 'A0 E1 A1 D2 G2' },
};

export const beatMs = bpm => 60000 / bpm;
export const NOTE_LEN = [['Whole', 4], ['Half', 2], ['Quarter', 1], ['Eighth', .5], ['Sixteenth', .25], ['Thirty-second', .125], ['Sixty-fourth', .0625]];
export const parseSig = s => { const m = /^(\d{1,2})\/(1|2|4|8|16|32)$/.exec(String(s).trim()); return m && +m[1] > 0 ? { n: +m[1], d: +m[2] } : null; };
// BPM counts quarter notes, as in most software, so a bar of 7/8 is 3.5 beats.
export const barMs = (bpm, sig) => beatMs(bpm) * 4 / sig.d * sig.n;
export function tapTempo(times) {      // middle interval, so one bad tap does little harm
  const t = times.slice(-16); if (t.length < 2) return null;
  const d = t.slice(1).map((x, i) => x - t[i]), s = d.slice().sort((a, b) => a - b), m = s[s.length >> 1], ok = d.filter(x => Math.abs(x - m) < m * .2);
  return 60000 / (ok.reduce((a, b) => a + b, 0) / ok.length);
}

const ODD = { the: 1, every: 2, everything: 3, different: 2, evening: 2, fire: 1, hour: 1, our: 1, being: 2, seeing: 2, going: 2, doing: 2, dying: 2, lying: 2, trying: 2, crying: 2, poem: 2, idea: 3, real: 1, create: 2, created: 3, science: 2, quiet: 2, violence: 3, violent: 3, lion: 2, area: 3, people: 2, business: 2, something: 2, sometimes: 2, somewhere: 2, someone: 2, heaven: 2, eyes: 1, inside: 2, outside: 2, forever: 3, whatever: 3, once: 1, ruin: 2, ruins: 2, chaos: 2, giant: 2, dial: 2, trial: 2, diary: 3, riot: 2, radio: 3, video: 3, studio: 3 };
export function syllables(word) {       // English only, and only an estimate
  let w = word.toLowerCase().replace(/[’']/g, "'").replace(/^[^a-z]+|[^a-z]+$/g, ''); if (!w) return /\d/.test(word) ? 1 : 0;
  w = w.replace(/'(s|d|m|t|re|ve|ll)$/, (m, x) => x === 't' && /n$/.test(w.slice(0, -2)) && !/(ca|do|wo|is|are|ai|were)n$/.test(w.slice(0, -2)) ? 'ent' : ''); w = w.replace(/'/g, '');
  if (w in ODD) return ODD[w]; if (w.length <= 3) return 1;
  const x = w.replace(/eau/g, 'o').replace(/([sxzcg]|sh|ch)es$/, '$1as').replace(/([^aeiouy])es$/, '$1s').replace(/([^dtaeiouy])ed$/, '$1d').replace(/([^aeiouyl])e(ly|ful|less|ness|ment)?$/, '$1$2').replace(/([aeiouy]l)e(ly|ful|less|ness|ment)?$/, '$1$2').replace(/^y/, 'j');
  return Math.max(1, (x.match(/[aeiouy]{1,2}/g) || []).length + (/[^tcsgl]i[ao](?!u)/.test(x) ? 1 : 0) + (/sm$/.test(x) ? 1 : 0));
}
export function lyricLines(text) {
  let section = null; return text.split('\n').map(l => { const m = /^\s*\[(.+)\]\s*$/.exec(l) || /^#+\s+(.+)$/.exec(l); if (m) { section = m[1]; return { section: m[1], head: true, n: 0 }; } return { section, n: l.trim() ? l.split(/[\s\-–—]+/).reduce((a, w) => a + syllables(w), 0) : 0, blank: !l.trim() }; });
}
