// Talks to the backend in iSH and tracks whether it is reachable.
let key = '';
try { key = localStorage.getItem('pos.key') || ''; } catch { /* storage unavailable */ }
export const hasKey = () => !!key;
export const wsKey = () => encodeURIComponent(key);
export function setKey(k) { key = k; try { localStorage.setItem('pos.key', k); } catch { /* kept in memory until the page closes */ } }
const listeners = new Set();
export const link = { state: 'online', on: fn => { listeners.add(fn); return () => listeners.delete(fn); }, ms: null };
function setState(s) { if (link.state !== s) { const was = link.state; link.state = s; listeners.forEach(f => f(s, was)); } }

export class ApiError extends Error { constructor(m, code, status, data) { super(m); Object.assign(this, { code, status, data }); } }

let retry = null;
export async function ping() {
  const c = new AbortController(), t = setTimeout(() => c.abort(), 6000), t0 = performance.now();
  try {
    const r = await fetch('/api/ping', { signal: c.signal, cache: 'no-store' });
    if (r.status === 401) { setState('unpaired'); return true; }
    if (!r.ok) throw 0;
    link.ms = Math.round(performance.now() - t0); clearTimeout(retry); retry = null; setState('online'); return true;
  } catch { setState('offline'); if (!retry) { const loop = async () => { retry = setTimeout(async () => { if (!await ping()) loop(); }, 1500); }; loop(); } return false; }
  finally { clearTimeout(t); }
}

async function call(method, path, { params, body, raw, signal } = {}) {
  const q = params ? '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== false)) : '';
  const headers = { 'X-Pocket': key || 'none' };
  if (body && !raw) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
  // When iOS pauses iSH the connection opens but nothing answers, so check on slow calls.
  const slow = setTimeout(ping, 7000);
  let r;
  try { r = await fetch(path + q, { method, headers, body, signal, cache: 'no-store' }); }
  catch (e) {
    if (e.name === 'AbortError') { e.quiet = true; throw e; }
    ping(); throw new ApiError('iSH is not answering. Open iSH, then come back here.', 'offline', 0);
  } finally { clearTimeout(slow); }
  const data = await r.json().catch(() => ({}));
  if (r.ok) return data;
  if (r.status === 401) { setState('unpaired'); }
  throw new ApiError(data.message || 'The backend returned an error (' + r.status + ').', data.error, r.status, data);
}
export const get = (path, params, o) => call('GET', path, { params, ...o });
export const post = (path, body = {}) => call('POST', path, { body });
export const upload = (folder, file, name = file.name) => call('PUT', '/api/fs/upload', { params: { folder, name }, body: file.size ? file : new Blob(['']), raw: true });
export const rawUrl = (path, dl) => '/api/fs/raw?path=' + encodeURIComponent(path) + (dl ? '&dl=1' : '');
export function download(url) { const a = document.createElement('a'); a.href = url; a.download = ''; a.style.display = 'none'; document.body.append(a); a.click(); a.remove(); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) ping(); });
