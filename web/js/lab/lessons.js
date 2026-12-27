// Lessons as data. Blocks: 'text', {code}, {list}, {demo}, {ask}, {type}, {term}, {log}, {sim}, {tool}.
// `code` spans inside text are written between backticks.
import { caesar } from './logic.js';

export const LESSONS = [
  { id: 'addresses', track: 'Networking', title: 'Addresses and networks', body: [
    'Every device on a network has an address. An IPv4 address is four numbers from 0 to 255, like `192.168.1.20`.',
    'The part after a slash says how much of the address names the network. In `192.168.1.20/24` the first 24 bits, `192.168.1`, are the network. The rest is the device.',
    'Three ranges are private and never appear on the internet: `10.x.x.x`, `172.16.x.x` to `172.31.x.x`, and `192.168.x.x`. `127.0.0.1` always means this device itself.',
    { demo: 'cidr' },
    { ask: { id: 'private', q: 'Your phone shows 192.168.1.20. Can a stranger on the internet use this address to reach it?', options: ['Yes, addresses are unique worldwide', 'No, it only has a meaning inside your network', 'Only if the phone is unlocked'], right: 1, hint: 'How many homes use 192.168.1.x?', why: 'Millions of homes use the same private range. Your router swaps it for a public address when you go online (NAT).' } },
    { type: { id: 'size', q: 'How many addresses does a /24 network have, counting all of them?', ok: v => v === '256', hint: '32 minus 24 leaves 8 bits for devices. What is 2 to the power of 8?', why: '8 free bits give 256 addresses. The first names the network and the last reaches everyone, so 254 are left for devices.' } } ] },
  { id: 'ports', track: 'Networking', title: 'Ports and connections', body: [
    'One device can run many services. A port number says which one you mean. Web servers use 443 (HTTPS) and 80 (HTTP), SSH uses 22.',
    'A TCP connection starts with three short messages: “may I?” (SYN), “yes, may I too?” (SYN-ACK), “yes” (ACK). If nothing listens, the device answers “no” at once (refused). If a firewall drops the message, no answer comes at all (timeout).',
    { list: ['Open: something accepted the connection', 'Refused: the device is there, but nothing listens on that port', 'No answer: the device is off, or a firewall is silent'] },
    'Every open port is a door that needs a reason. Services meant only for you should listen on `127.0.0.1`, not on `0.0.0.0`, which means every network.',
    { tool: ['ports', 'Check ports on your own device'], note: 'Try 127.0.0.1 with port 8787. That is POCKET OS itself.' },
    { ask: { id: 'refused', q: 'A connection is refused immediately. What do you know?', options: ['The device is switched off', 'The device is reachable, but nothing listens there', 'A firewall silently dropped the message'], right: 1, hint: 'Somebody must have said no.', why: 'A refusal is an answer, so the device is reachable. Silence would mean it is off or filtered.' } },
    { ask: { id: 'bind', q: 'A test database should be used only by programs on the same machine. Which address should it listen on?', options: ['0.0.0.0', '127.0.0.1', '192.168.1.255'], right: 1, hint: 'Which address never leaves the device?', why: '127.0.0.1 is only reachable from the device itself. No firewall rule can be forgotten.' } } ] },
  { id: 'tls', track: 'Networking', title: 'What a certificate proves', body: [
    'HTTPS does two things: it encrypts the connection, and it shows a certificate, so you know whose server is at the other end.',
    'A certificate lists the names it is good for, a public key and an end date. An authority signs it after checking that the owner controls the name. Your device trusts a list of authorities.',
    'The lock does not say that a site is honest. A phishing site at `paypa1.example` can have a perfect certificate for its own name.',
    { tool: ['cert', 'Look at a certificate'] },
    { ask: { id: 'lock', q: 'What does a valid certificate for shop-login.example prove?', options: ['The shop is trustworthy', 'You are connected to whoever controls shop-login.example', 'The site has no malware'], right: 1, hint: 'What did the authority check?', why: 'The authority checks control over the name, nothing else. Reading the name carefully is still your job.' } },
    { ask: { id: 'self', q: 'Your new router shows a certificate warning when you open its settings page. The most likely reason?', options: ['Its certificate is self-signed', 'Someone is attacking you', 'The router is broken'], right: 0, hint: 'Which authority could check the name of a box in your home?', why: 'Home devices sign their own certificates, because no authority can check a private address. On a public website the same warning is a reason to leave.' } } ] },
  { id: 'files', track: 'Linux command line', title: 'Finding your way', body: [
    'The shell always stands in one folder. `pwd` prints it, `ls` lists it and `cd name` enters another one. `cd ..` goes up.',
    'Names that start with a dot are hidden. `ls -a` shows them. `find . -name "*.txt"` searches this folder and everything below it.',
    { code: 'mkdir backup        make a folder\ncp a.txt backup/    copy a file into it\nmv a.txt b.txt      rename or move\ncat b.txt           print a file' },
    { term: 'find-the-note', task: 'A hidden note lies somewhere in the exercise folder. Make a folder called reports, and copy the note into it as found.txt.' },
    { ask: { id: 'dot', q: 'What does the dot mean in: find . -name "*.log"', options: ['Hidden files', 'Start in the current folder', 'Any character'], right: 1, hint: 'cd .. goes one folder up. What would a single dot be?', why: 'A single dot is the folder you are in. find starts there and goes down.' } } ] },
  { id: 'permissions', track: 'Linux command line', title: 'Who may do what', body: [
    'Every file has three sets of rights: for its owner, for its group and for everyone else. Each set can allow reading (r), writing (w) and running (x).',
    'As numbers, read is 4, write is 2 and run is 1. Add them for each set: `chmod 640 file` lets the owner read and write, the group read, and nobody else anything.',
    { demo: 'mode' },
    'Private keys and passwords should be 600. SSH even refuses keys that others can read.',
    { term: 'file-permissions', task: 'Close secret.txt so that only you can read and write it. Then make run.sh runnable and start it with ./run.sh.' },
    { type: { id: 'octal', q: 'Which number gives rwx to the owner and r-x to everyone else?', ok: v => v === '755' || v === '0755', hint: 'r is 4, w is 2, x is 1. Add them up three times.', why: 'rwx is 4+2+1 = 7 and r-x is 4+1 = 5, so 755. It is the usual choice for programs.' } } ] },
  { id: 'pipes', track: 'Linux command line', title: 'Searching and counting', body: [
    'Small programs do one job each. The pipe `|` hands the output of one to the next, and `>` writes it to a file.',
    { code: 'grep ERROR app.log              lines that contain ERROR\ngrep -c ERROR app.log           only count them\ncut -d" " -f1 access.log        the first column\nsort | uniq -c | sort -rn       count equal lines, most first' },
    'Together they answer real questions. This prints the ten busiest addresses of a web log:',
    { code: 'cut -d" " -f1 access.log | sort | uniq -c | sort -rn | head' },
    { term: 'search-a-log', task: 'In events.log, write every ERROR line to errors.txt. Then write each user name once to users.txt, one per line.' },
    { ask: { id: 'sort', q: 'Why does sort come before uniq?', options: ['uniq only compares neighbouring lines', 'sort removes duplicates', 'It is faster'], right: 0, hint: 'What would uniq make of a, b, a?', why: 'uniq only joins equal lines that stand next to each other. Sorting brings them together.' } } ] },
  { id: 'verify', track: 'Linux command line', title: 'Checking downloads', body: [
    'A hash is a fingerprint of a file. Change one letter and it looks completely different. Many projects publish a list of SHA-256 hashes next to their downloads.',
    { code: 'sha256sum file.txt              print the fingerprint\nsha256sum -c SHA256SUMS         check all files in a list' },
    { demo: 'avalanche' },
    { term: 'check-downloads', task: 'One of five downloads was changed. Find it with the SHA256SUMS list, and write its file name to changed.txt.' },
    { ask: { id: 'same', q: 'A download site was broken into. File and hash are on the same page and match. Is the file safe?', options: ['Yes, the hash matches', 'Not necessarily: the attacker could have changed both', 'Only if it is SHA-512'], right: 1, hint: 'Who could edit that page?', why: 'A hash proves that two things are equal, not who made them. Get the hash from another place, or check a signature.' } } ] },
  { id: 'http', track: 'HTTP and DNS', title: 'Anatomy of a request', body: [
    'A browser sends a few lines of text: what it wants, from which site, and some headers. The server answers with a status, more headers and the content.',
    { demo: 'request' },
    { list: ['2xx: it worked', '3xx: look somewhere else', '4xx: the request was wrong, such as 404 (not found) or 403 (not allowed)', '5xx: the server failed'] },
    'HTTP forgets everything between requests. A cookie is how a site recognises you, so whoever has your session cookie is you.',
    { ask: { id: 'cookie', q: 'Which cookie attribute keeps scripts on the page from reading it?', options: ['Secure', 'HttpOnly', 'SameSite'], right: 1, hint: 'The name says who else may use it: only the protocol.', why: 'HttpOnly hides the cookie from scripts, so injected script cannot copy it. Secure means only over HTTPS, and SameSite limits requests from other sites.' } },
    { ask: { id: 'status', q: 'A log shows 403 for /admin. What happened?', options: ['The page does not exist', 'The server refused to show it', 'The server crashed'], right: 1, hint: '4xx is about the request, and 404 is the one for “not found”.', why: '403 means the server understood and refused. It also tells the visitor that something is there.' } } ] },
  { id: 'headers', track: 'HTTP and DNS', title: 'Headers that protect visitors', body: [
    'With a few headers, a site tells the browser to be stricter. They do not repair a hole, but they limit the damage.',
    { list: ['Strict-Transport-Security: only ever use HTTPS here', 'Content-Security-Policy: only load and run what is on this list', 'X-Content-Type-Options: do not guess file types', 'frame-ancestors: who may show this page in a frame'] },
    { code: "Content-Security-Policy: default-src 'self'; img-src 'self' data:" },
    'This policy allows files from the site itself. A script written into the page by an attacker does not run, because inline script is not on the list.',
    { tool: ['headers', 'Review the headers of your own site'] },
    { ask: { id: 'inline', q: "What happens when 'unsafe-inline' is added to script-src?", options: ['Images load faster', 'Injected script can run again', 'HTTPS is switched off'], right: 1, hint: 'Injected script is inline script.', why: 'It allows every script that is written into the page, including one that an attacker placed there. That gives up most of the protection.' } } ] },
  { id: 'dns', track: 'HTTP and DNS', title: 'How a name becomes an address', body: [
    'Computers use numbers, people use names. DNS connects them. Your phone asks a resolver, and the resolver asks its way down: the root, then `.com`, then the server of `example.com`.',
    { demo: 'dnspath' },
    { list: ['A and AAAA: the address of a name', 'MX: where its email goes', 'TXT: notes, often rules for email such as SPF', 'NS: which servers are in charge', 'CAA: who may issue certificates'] },
    'Plain DNS is not encrypted. The resolver, and anyone on the way, sees every name you look up. Malware must look up names too, which makes DNS logs useful for defenders.',
    { tool: ['dns', 'Ask DNS yourself'] },
    { ask: { id: 'mx', q: 'You want to know who handles email for a domain. Which record?', options: ['A', 'MX', 'CNAME'], right: 1, hint: 'M is for mail.', why: 'MX records name the mail servers. The number in front is the priority: the lowest is tried first.' } },
    { ask: { id: 'ttl', q: 'You changed an A record, but some visitors still reach the old server. Why?', options: ['Resolvers remember the old answer until its TTL ends', 'DNS is updated once a day', 'Their browser is broken'], right: 0, hint: 'Every answer carries a number of seconds.', why: 'Each record has a time to live. Until it runs out, resolvers repeat the old answer. Lower it before a planned move.' } } ] },
  { id: 'hashing', track: 'Cryptography', title: 'Encoding, hashing, encrypting', body: [
    'These three are often mixed up.',
    { list: ['Encoding (Base64, hex) changes the form. Anyone can turn it back. It protects nothing.', 'Hashing makes a fingerprint. Nobody can turn it back, and there is no key.', 'Encryption hides content with a key. Whoever has the key can turn it back.'] },
    { demo: 'three' },
    { ask: { id: 'b64', q: 'You find this in a settings file: cGFzc3dvcmQ6IGh1bnRlcjI= . What is it?', options: ['An encrypted password', 'A hash', 'Base64, readable by anyone'], right: 2, hint: 'Look at the last character. Try it in the box above, or in Encoding in Security Lab.', why: 'It decodes to “password: hunter2”. The equals sign at the end is a typical sign of Base64.' } },
    { ask: { id: 'which', q: 'You want to notice whether a backup was changed. Hiding it is not needed. What do you use?', options: ['Encoding', 'A hash', 'Encryption'], right: 1, hint: 'You need a fingerprint.', why: 'Store the hash in a safe place. If one byte of the backup changes, the hash changes.' } } ] },
  { id: 'caesar', track: 'Cryptography', title: 'Why old ciphers fall', body: [
    'Caesar shifted each letter by a fixed number. There are only 25 useful keys, so trying them all takes a computer no time.',
    'Even a cipher with more keys fails if it keeps patterns. In English, E, T and A are the most common letters. If Q is the most common letter in a secret text, Q is probably E.',
    { type: { id: 'break', make: () => { const w = ['the old lighthouse keeper counts seven ships', 'every secret becomes easy with enough patience', 'the green door opens only after the evening bell', 'never write the key beside the locked letter'], t = w[Math.floor(Math.random() * w.length)], k = 3 + Math.floor(Math.random() * 20); return { show: caesar(t, k).toUpperCase(), answer: t }; }, q: 'Break this Caesar cipher and type the sentence.', wide: true, hint: 'Paste it into Teaching ciphers in Security Lab (Encryption) and choose “Break a Caesar cipher”. By hand: the three-letter word at the start or in the middle is often THE.', why: 'With so few keys, trying all of them is enough. Modern ciphers have more keys than there are atoms in the Earth, and leave no pattern to count.' } },
    { tool: ['encrypt', 'Open the teaching ciphers'] },
    { ask: { id: 'own', q: 'A colleague invented a cipher and keeps the method secret. Good idea?', options: ['Yes, nobody knows how it works', 'No, use a published method and keep only the key secret'], right: 1, hint: 'What happens when someone reads the program?', why: 'Methods leak, and a home-made one has not been tested by experts. Good encryption stays safe even if everything except the key is known.' } } ] },
  { id: 'passwords', track: 'Cryptography', title: 'Storing passwords', body: [
    'A site should never store passwords, only something to check them against. A plain hash is not enough: it is fast, and equal passwords have equal hashes.',
    { sim: 'hash' },
    'Two things fix it. A salt is a random value for each account, so equal passwords look different and prepared tables are useless. A slow function (Argon2, scrypt, bcrypt, or PBKDF2 with many rounds) makes each guess expensive.',
    { ask: { id: 'salt', q: 'Does the salt have to be secret?', options: ['Yes', 'No, it is stored next to the hash'], right: 1, hint: 'What does the server need to check a password?', why: 'Its job is to make every account different, not to be hidden. A separate secret kept outside the database is called a pepper.' } } ] },
  { id: 'weblog', track: 'Log investigation', title: 'A scanner in the web log', body: [
    'A web server writes one line for each request: address, time, request, status and size.',
    { code: '203.0.113.9 - - [07/Mar/2026:10:15:32 +0000] "GET /login HTTP/1.1" 200 4312' },
    'Automated scanners visit every site. They ask for files that should not be there. Most answers are 404. The interesting line is the one that is not.',
    { log: 'scanner-in-the-web-log' } ] },
  { id: 'authlog', track: 'Log investigation', title: 'Break-in over SSH', body: [
    'Servers note each sign-in attempt. One failure is a typing mistake. Dozens with different names from one address are somebody guessing.',
    'The question that matters: did one of the guesses work? Look for an “Accepted” line from the same address.',
    { log: 'break-in-over-ssh' },
    { ask: { id: 'next', q: 'You found the account that was taken over. What comes first?', options: ['Delete the log', 'End its sessions, lock the account and keep a copy of the logs', 'Wait and watch for a week'], right: 1, hint: 'Stop the damage, but keep the evidence.', why: 'Contain first, and preserve evidence before you clean up. An Investigations case keeps a copy with its hash and a timeline.' } } ] },
  { id: 'dnslog', track: 'Log investigation', title: 'Odd questions to DNS', body: [
    'Data can leave a network inside DNS questions, because almost every firewall lets DNS through. The stolen data is written into the name: `nb2gk3dp.example.org`.',
    'Signs are long random names, many names below one domain, unusual record types and a regular rhythm.',
    { log: 'odd-dns-questions' } ] },
  { id: 'sqli', track: 'Web security', title: 'SQL injection', body: [
    'A program that builds a database question by gluing text together cannot tell your data from its own commands.',
    { sim: 'sql' },
    'The repair is to send the question and the values separately. The database then never reads a value as a command. Removing quotes by hand is not a repair: there are too many ways around it.',
    { ask: { id: 'fix', q: 'Which one is safe?', options: ['"... WHERE name = \'" + name.replace("\'", "") + "\'"', 'execute("... WHERE name = ?", (name,))', '"... WHERE name = \'" + name[:20] + "\'"'], right: 1, hint: 'In which one does the name never become part of the SQL text?', why: 'With a placeholder, the value travels separately. The other two still build SQL from text.' } } ] },
  { id: 'xss', track: 'Web security', title: 'Stored script (XSS)', body: [
    'If a site puts text from visitors into its pages unchanged, a visitor can write script. It then runs in the browser of everyone who opens the page, with their rights.',
    { sim: 'xss' },
    'The repair is to write text as text: `<` becomes `&lt;`, and the browser shows it instead of obeying it. A content policy is the second line of defence.',
    { ask: { id: 'who', q: 'In whose browser does a stored script run?', options: ['Only in the attacker’s', 'In that of everyone who opens the page', 'On the server'], right: 1, hint: 'Where is the page built, and who reads it?', why: 'The server only stores it. The script runs for every reader, as if the site itself had written it.' } } ] },
  { id: 'access', track: 'Web security', title: 'Broken access control', body: [
    'Signing in answers “who are you?”. Every single request must also answer “may you see this?”. Forgetting the second question is one of the most common holes on the web.',
    { sim: 'idor' },
    'Hiding a button or using long random numbers does not replace the check. The server has to compare the owner with the signed-in user each time.',
    { ask: { id: 'code', q: 'Why does the repaired version answer “not found” instead of “forbidden”?', options: ['It is shorter', 'So that nobody learns which numbers exist', 'Browsers require it'], right: 1, hint: 'What does “forbidden” tell a curious visitor?', why: '“Forbidden” confirms that the order exists. The same answer for both cases gives nothing away.' } } ] },
];
export const itemsOf = l => l.body.flatMap(b => b.ask ? [`${l.id}/${b.ask.id}`] : b.type ? [`${l.id}/${b.type.id}`] : b.term ? ['term/' + b.term] : b.log ? ['log/' + b.log] : b.sim ? ['sim/' + b.sim] : []);
