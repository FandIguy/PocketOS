// Runs in a worker so a runaway pattern can be stopped.
self.onmessage = e => {
  const { source, flags, text } = e.data;
  try {
    const r = new RegExp(source, flags.includes('g') ? flags : flags + 'g'), out = []; let m;
    while ((m = r.exec(text)) && out.length < 500) { out.push({ i: m.index, m: m[0], g: m.slice(1), n: m.groups ? { ...m.groups } : null }); if (!m[0]) r.lastIndex++; if (!flags.includes('g')) break; }
    self.postMessage({ out });
  } catch (err) { self.postMessage({ error: err.message }); }
};
