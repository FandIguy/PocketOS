// Line and word differences. Myers' algorithm, with rare lines as fixed points when two texts differ a lot.
const LIMIT = 700;      // edits searched exactly before falling back: memory grows with the square of this

// For every element of A, the index of its partner in B, or -1.
export function align(A, B) {
  const M = new Int32Array(A.length).fill(-1), jobs = [[0, A.length, 0, B.length, 0]];
  while (jobs.length) {
    let [a0, a1, b0, b1, deep] = jobs.pop();
    while (a0 < a1 && b0 < b1 && A[a0] === B[b0]) M[a0++] = b0++;
    while (a0 < a1 && b0 < b1 && A[a1 - 1] === B[b1 - 1]) M[--a1] = --b1;
    if (a0 === a1 || b0 === b1) continue;
    const pins = (a1 - a0) + (b1 - b0) > 2 * LIMIT && deep < 20 ? anchors(A, B, a0, a1, b0, b1) : [];
    if (!pins.length) {      // no fixed points: go as far as the exact search gets, then start again from there
      const [i, j] = walk(A, B, a0, a1, b0, b1, M);
      if (i < a1 && j < b1) jobs.push([i, a1, j, b1, deep]);
      continue;
    }
    let x = a0, y = b0;
    for (const [i, j] of pins) { jobs.push([x, i, y, j, deep + 1]); M[i] = j; x = i + 1; y = j + 1; }
    jobs.push([x, a1, y, b1, deep + 1]);
  }
  return M;
}
function walk(A, B, a0, a1, b0, b1, M) {
  const n = a1 - a0, m = b1 - b0, max = Math.min(n + m, LIMIT), V = new Int32Array(2 * max + 3), trace = [], z = max + 1;
  for (let d = 0; d <= max; d++) {
    trace.push(V.slice(z - d - 1, z + d + 2));
    for (let k = -d; k <= d; k += 2) {
      let x = k === -d || (k !== d && V[z + k - 1] < V[z + k + 1]) ? V[z + k + 1] : V[z + k - 1] + 1, y = x - k;
      while (x < n && y < m && A[a0 + x] === B[b0 + y]) { x++; y++; }
      V[z + k] = x;
      if ((x < n || y < m) && d < max) continue;
      if (d === max && (x < n || y < m)) {      // out of budget: keep the path that covered the most
        if (k < d) continue;
        let best = -1; for (let q = -d; q <= d; q += 2) { const s = Math.min(V[z + q], n), t = s - q; if (t >= 0 && t <= m && s + t > best) { best = s + t; x = s; y = t; } }
      }
      const at = [a0 + x, b0 + y];
      for (let e = d; e >= 0; e--) {      // walk back along the path that was found
        const T = trace[e], c = e + 1, q = x - y, p = q === -e || (q !== e && T[c + q - 1] < T[c + q + 1]) ? q + 1 : q - 1, px = e ? T[c + p] : 0, py = px - (e ? p : 0);
        while (x > px && y > py && x > 0 && y > 0 && A[a0 + x - 1] === B[b0 + y - 1]) M[a0 + --x] = b0 + --y;
        x = px; y = py;
      }
      return at;
    }
  }
}
// Lines that appear exactly once on both sides, in the longest order both agree on.
function anchors(A, B, a0, a1, b0, b1) {
  const seen = new Map();
  for (let i = a0; i < a1; i++) { const s = seen.get(A[i]); s ? s.n++ : seen.set(A[i], { n: 1, i, m: 0, j: 0 }); }
  for (let j = b0; j < b1; j++) { const s = seen.get(B[j]); if (s) { s.m++; s.j = j; } }
  const u = [...seen.values()].filter(s => s.n === 1 && s.m === 1).sort((x, y) => x.i - y.i), ends = [], prev = [];
  u.forEach((s, k) => { let l = 0, r = ends.length; while (l < r) { const c = (l + r) >> 1; u[ends[c]].j < s.j ? l = c + 1 : r = c; } prev[k] = l ? ends[l - 1] : -1; ends[l] = k; });
  const out = []; for (let k = ends.length ? ends[ends.length - 1] : -1; k >= 0; k = prev[k]) out.push([u[k].i, u[k].j]);
  return out.reverse();
}
const intern = (lists, key) => { const ids = new Map(); return lists.map(l => Int32Array.from(l, s => { const k = key ? key(s) : s; let v = ids.get(k); if (v === undefined) ids.set(k, v = ids.size); return v; })); };

// The places where two lists of lines differ: [{ a0, a1, b0, b1 }], ends not included.
export function diffLines(a, b, ignoreSpace) {
  const [A, B] = intern([a, b], ignoreSpace && (s => s.replace(/\s+/g, ' ').trim())), M = align(A, B), out = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && M[i] === j) { i++; j++; continue; }
    const h = { a0: i, b0: j };
    while (i < a.length && M[i] < 0) i++;
    j = i < a.length ? M[i] : b.length;
    h.a1 = i; h.b1 = j; out.push(h);
  }
  return out;
}
// Two versions of one line, as pieces [text, changed]. Null when they have too little in common to be worth marking.
export function diffWords(a, b) {
  if (a.length > 2000 || b.length > 2000) return null;
  const cut = s => s.match(/\w+|\s+|[^\w\s]/g) || [], x = cut(a), y = cut(b), [A, B] = intern([x, y]), M = align(A, B), hit = new Set(M);
  let same = 0; M.forEach((m, i) => { if (m >= 0 && x[i].trim()) same += x[i].length; });
  if (same * 4 < Math.max(a.trim().length, b.trim().length)) return null;
  const join = (t, on) => { const o = []; t.forEach((s, i) => { const c = on(i), l = o[o.length - 1]; l && l[1] === c ? l[0] += s : o.push([s, c]); }); return o; };
  return [join(x, i => M[i] < 0), join(y, j => !hit.has(j))];
}
export const ICONS = { compare: 'M4 5h6v14H4zM14 5h6v14h-6zM6 9h2M6 12h2M16 12h2M16 15h2' };
