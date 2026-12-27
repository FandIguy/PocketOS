import { h, fill } from '../ui.js';
import { frame, tiles, dim } from '../lab/common.js';
import * as N from '../lab/network.js';
import * as D from '../lab/data.js';

const GROUPS = [
  { name: 'Network', items: {
    device: { name: 'This device', icon: 'phone', build: N.addresses },
    dns: { name: 'DNS lookup', icon: 'globe', build: N.dns },
    domain: { name: 'Domain registration', icon: 'tag', build: N.domain },
    connection: { name: 'Connection test', icon: 'dial', build: N.connection },
    ports: { name: 'Port check', icon: 'door', about: 'See what is listening on your own devices.', build: N.ports },
    headers: { name: 'Headers and redirects', icon: 'servers', build: N.headers },
    cert: { name: 'Certificate', icon: 'cert', build: N.certificate },
    url: { name: 'Web address', icon: 'link', about: 'Take a suspicious link apart without opening it.', build: N.url } } },
  { name: 'Secrets and data', items: {
    password: { name: 'Password strength', icon: 'dial', build: D.password },
    generate: { name: 'Password generator', icon: 'dice', build: D.generator },
    hash: { name: 'Hashes', icon: 'key', build: D.hashes },
    encode: { name: 'Encoding', icon: 'code', build: D.encoding },
    jwt: { name: 'Tokens (JWT)', icon: 'cert', build: D.jwt },
    encrypt: { name: 'Encryption', icon: 'lock', build: D.encryption } } },
  { name: 'Files and logs', items: {
    file: { name: 'File inspector', icon: 'scan', about: 'What a file really is, and what it says about you.', build: D.fileInfo },
    log: { name: 'Log analyser', icon: 'list', build: D.logs },
    check: { name: 'System check', icon: 'shield', about: 'Looks at the settings of this very system.', build: D.system },
    activity: { name: 'Activity', icon: 'clock', about: 'Every lookup and connection you made here.', build: N.activity, fresh: true } } },
];

export async function seclab(win, params) {
  const f = frame(win, { groups: GROUPS, menuName: 'All tools', home: (page, open) => fill(page, h('h2', null, 'Security Lab'), dim('Tools to look at your own systems, files and suspicious links. Requests go out only when you press a button.'), tiles(GROUPS, open)) });
  const url = GROUPS[0].items.url; url.build = (el, p) => N.url(el, p, f.open);
  win.save = () => ({ tool: f.cur });
  win.receive = p => { if (p.tool) f.open(p.tool, p); };
  await f.open(params.tool || null, params);
}
