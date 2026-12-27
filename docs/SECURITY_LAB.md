# Security Lab, Investigations and Learning Lab

Three apps for looking after your own systems, keeping a record of what you find, and learning how attacks and defences work. They contain no exploits, no password guessing against real accounts, no stealth and no way to test ranges of hosts.

## Security Lab

Nothing goes out until you press a button. Every network action is listed under Activity (the last 1,000, kept in iSH).

| Tool | What it does | Limits to know |
| --- | --- | --- |
| This device | Addresses iSH can see, and its DNS servers | iSH has no routing table, network mask or Wi-Fi details. Your public address is not looked up. |
| DNS lookup | A, AAAA, MX, TXT, NS, CNAME, SOA, PTR, CAA with its own client | Uses `/etc/resolv.conf`, then the fallback (1.1.1.1, changeable). Unencrypted DNS. No DNSSEC checking. |
| Domain registration | RDAP over HTTPS, using the list from IANA; WHOIS on port 43 if that fails | WHOIS answers have no standard form. If one can’t be read, the tool says so and shows the full text. |
| Connection test | Times four TCP connections | iSH cannot send ICMP, so this is not a normal ping. |
| Port check | Connects to up to 20 listed ports of one host | Plain connections, four at a time. For a public address you must confirm that you own it or have permission. |
| Headers and redirects | Follows up to 8 redirects and explains the security headers | Reads headers only. After a public page, a redirect into your own network is not followed. |
| Certificate | Protocol, names, dates, key, chain and why it is not trusted | Needs Python's `ssl` module. Pasted certificates and files work without it. Trust means: trusted by iSH. |
| Web address | Takes a link apart: lookalike names, mixed alphabets, `@` tricks, tracking | Runs in the browser and never opens the link. A quiet result does not mean the page is safe. |
| Password strength, generator | In the browser only | The strength is an estimate. It knows common passwords, names and places, not leaked lists. |
| Hashes | Text and files, compared with an expected value | |
| Encoding | Base64, URL, hex, HTML entities | |
| Tokens (JWT) | Decodes, warns, checks HS256, HS384 and HS512 | The secret goes to the backend on this phone, is used once and not stored. Public-key signatures are not checked. |
| Encryption | AES-256-GCM with PBKDF2 (600,000 rounds) from the browser; Caesar, Vigenere and XOR for teaching | If the browser does not offer its cryptography on this address, the tool says so. It never falls back to something weaker. |
| File inspector | Real type, permissions, entropy, text, EXIF and XMP with place, PNG text, PDF details, ZIP contents | Looks at the first megabyte. Not a virus scanner. HEIC details come from a search, not a full reading. |
| Log analyser | Web access logs, system and sign-in logs, POCKET OS's own logs | The newest 3 MB, 30,000 lines or 12 seconds. A finding shows an attempt, not a success. |
| System check | Permissions, open servers, SSH keys, saved passwords, Git addresses | Changes nothing. Each fix opens the place, or a terminal with the command that is shown. |

## Investigations

A case is a folder in `~/Investigations` and records in the database.

- **Origin.** Every entry says “Entered by you” or “Collected by” a tool, on screen and in reports. Results sent from Security Lab are recorded as collected. Your remark on them is kept apart.
- **History.** A correction adds a version. The earlier one stays visible, also in reports. Entries are withdrawn with a reason, never removed. The database refuses to change or delete versions and log lines.
- **Evidence.** The file is copied to `evidence/`, read back, and recorded with SHA-256, original place, size and times. The copy is set to read-only. iSH runs as root, so that only prevents accidents. Verify integrity compares each copy with its recorded hash.
- **Times.** An event keeps the time and zone you gave, and UTC.
- **Export.** Markdown, HTML for printing (Open, then Share, Print), and a ZIP with everything, `manifest.json` and `SHA256SUMS`. Check a ZIP elsewhere with `sha256sum -c SHA256SUMS`.

What this is not: a certified forensic tool. Someone with access to iSH can edit the database file directly, and nothing is signed or time-stamped by a third party. For a stronger record, keep the SHA-256 of an exported ZIP somewhere else.

There is no way to delete a case. Archive it to hide it. The folder can be moved to the trash in Files.

## Learning Lab

19 lessons in six tracks. Progress is kept in the database.

- **Terminal exercises** create files in `~/LearningLab/<exercise>` and open a real shell. The checker reads the result and never runs it. Starting again moves the old folder to the trash.
- **Log challenges** are generated anew each time. All addresses in them are reserved for documentation. Answers stay in the backend until you get them right.
- **Simulations** (SQL injection, stored script, broken access control, weak password storage) use made-up data in memory. They open no port. The SQL one runs against a throwaway in-memory database that may only read one toy table, with a one-second limit. Script is shown as text and never placed in a page.

## For developers

- Backend: `pocketd/security.py`, `cases.py`, `learn.py`. Interface: `web/js/apps/seclab.js`, `cases.js`, `learn.js` and `web/js/lab/`.
- A lesson is an entry in `web/js/lab/lessons.js`. Terminal exercises and log challenges need a matching entry in `TERM` or `LOGS` in `learn.py`; a test checks that both sides agree.
- Save a result from another app with `addToCase({ tool, title, target, text, indicators })` from `web/js/lab/common.js`.
- Open a tool with `openApp('seclab', { tool: 'file', path })`, `{ tool: 'log', path }`, `{ tool: 'dns', name, type }`, `{ tool: 'headers', url }` or `{ tool: 'url', url }`.
- In iSH, `Event.wait(timeout)`, `Lock.acquire(timeout=...)` and `threading.Timer` return or fire at once. Use `time.sleep` in a loop.
- Tests are offline: `tests/t_security.py` starts small DNS, HTTP and TLS servers. RDAP and WHOIS are tested with constructed answers.
