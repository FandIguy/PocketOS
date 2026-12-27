"""Starting files for new projects. {{name}} and {{desc}} are filled in when a project is created."""
GITIGNORE = "__pycache__/\n*.pyc\n.venv/\nvenv/\nnode_modules/\n.env\n.DS_Store\n"
HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{name}}</title>
  <link rel="stylesheet" href="css/style.css">
</head>
<body>
  <main>
    <h1>{{name}}</h1>
    <p>Edit <code>index.html</code> and reload to see changes.</p>
%s  </main>
%s</body>
</html>
"""
CSS = """:root { color-scheme: light dark; font-family: system-ui, sans-serif; line-height: 1.5; }
body { margin: 0; }
main { max-width: 42rem; margin: 0 auto; padding: 3rem 1.25rem; }
"""
README = "# {{name}}\n\n{{desc}}\n"
TEMPLATES = {
    "web": {"index.html": HTML % ('    <button id="hello">Say hello</button>\n    <p id="out"></p>\n', '  <script src="js/app.js"></script>\n'),
            "css/style.css": CSS, "README.md": README, ".gitignore": GITIGNORE,
            "js/app.js": "const out = document.querySelector('#out');\n\ndocument.querySelector('#hello').addEventListener('click', () => {\n  out.textContent = `Hello, it is ${new Date().toLocaleTimeString()}`;\n});\n"},
    "static": {"index.html": HTML % ('    <p><a href="about.html">About</a></p>\n', ""), "about.html": HTML % ('    <p><a href="index.html">Home</a></p>\n', ""),
               "css/style.css": CSS, "README.md": README, ".gitignore": GITIGNORE},
    "python": {"main.py": '# {{name}}\n\n\ndef greet(who):\n    return f"Hello, {who}!"\n\n\nif __name__ == "__main__":\n    print(greet("world"))\n',
               "test_main.py": "import unittest\n\nfrom main import greet\n\n\nclass GreetTest(unittest.TestCase):\n    def test_greet(self):\n        self.assertEqual(greet(\"Ada\"), \"Hello, Ada!\")\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n",
               "requirements.txt": "", "README.md": README + "\n## Run\n\n```sh\npython3 main.py\npython3 -m unittest\n```\n", ".gitignore": GITIGNORE},
    "docs": {"README.md": README + "\n## Contents\n\n- [Overview](docs/overview.md)\n- [Decisions](docs/decisions.md)\n",
             "docs/overview.md": "# Overview\n\nWhat this is, who it is for, and how the parts fit together.\n",
             "docs/decisions.md": "# Decisions\n\n| Date | Decision | Why |\n| --- | --- | --- |\n"},
    "general": {"README.md": README, ".gitignore": GITIGNORE},
}

TEMPLATES["flask"] = {
    "app.py": """# {{name}}
import os

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
notes = []      # kept in memory only: they are gone when the server stops


@app.get("/")
def index():
    return render_template("index.html", notes=notes)


@app.post("/api/notes")
def add_note():
    text = str((request.get_json(silent=True) or {}).get("text", "")).strip()
    if not text:
        return jsonify(error="Write something first."), 400
    notes.append(text[:500])
    return jsonify(notes=notes), 201


if __name__ == "__main__":
    # The Servers app sets PORT and HOST. 127.0.0.1 means only this device can open it.
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")))
""",
    "templates/index.html": """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{name}}</title>
  <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body>
  <main>
    <h1>{{name}}</h1>
    <form id="add"><input name="text" aria-label="Note" placeholder="Write a note" required> <button>Add</button></form>
    <p id="error" role="alert"></p>
    <ul id="notes">{% for note in notes %}<li>{{ note }}</li>{% endfor %}</ul>
  </main>
  <script src="{{ url_for('static', filename='app.js') }}"></script>
</body>
</html>
""",
    "static/app.js": """const form = document.querySelector('#add');

form.addEventListener('submit', async event => {
  event.preventDefault();
  const response = await fetch('/api/notes', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: form.text.value }),
  });
  const data = await response.json();
  document.querySelector('#error').textContent = data.error || '';
  if (!response.ok) return;
  document.querySelector('#notes').replaceChildren(...data.notes.map(note => {
    const item = document.createElement('li');
    item.textContent = note;
    return item;
  }));
  form.reset();
});
""",
    "static/style.css": CSS,
    "requirements.txt": "flask>=3.0,<4\n",
    "README.md": README + """
## Set up, once

Flask is not part of Python. Installing it needs a network connection this one time.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

If `python3 -m venv` complains about `ensurepip`, run `apk add py3-pip` first.

## Run

```sh
. .venv/bin/activate
python3 app.py
```

Then open http://127.0.0.1:5000. Set `PORT` to use another port.

`app.run` is Flask's development server. It is right for trying things out, not for the public internet.
""", ".gitignore": GITIGNORE}

TEMPLATES["scripting"] = {
    "run.sh": """#!/bin/sh
# {{name}}: run it with  sh run.sh  or  sh run.sh words FILE
set -eu
cd "$(dirname "$0")"

usage() {
  echo "Usage: sh run.sh [words FILE | tidy FOLDER | help]"
}

case "${1:-demo}" in
  demo)
    echo "Word count of the sample file:"
    python3 tool.py words sample.txt --top 5
    ;;
  words | tidy) exec python3 tool.py "$@" ;;
  help | -h | --help) usage ;;
  *) usage >&2; exit 2 ;;
esac
""",
    "tool.py": """#!/usr/bin/env python3
\"\"\"{{name}}: small command line tools. Try  python3 tool.py --help\"\"\"
import argparse
import re
import sys
from collections import Counter
from pathlib import Path


def count_words(text):
    return Counter(re.findall(r"[a-z']+", text.lower()))


def tidy_name(name):
    \"\"\"'My File (1).TXT' becomes 'my-file-1.txt'.\"\"\"
    stem, dot, end = name.rpartition(".")
    if not stem:
        stem, dot, end = name, "", ""
    return (re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "file") + dot + end.lower()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Small command line tools")
    commands = parser.add_subparsers(dest="command", required=True)
    words = commands.add_parser("words", help="most common words in a text file")
    words.add_argument("file", type=Path)
    words.add_argument("--top", type=int, default=10)
    tidy = commands.add_parser("tidy", help="show simpler names for the files in a folder")
    tidy.add_argument("folder", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "words":
            for word, n in count_words(args.file.read_text(encoding="utf-8")).most_common(args.top):
                print(f"{n:5} {word}")
        else:       # only prints: add path.rename(...) here once you trust it
            for path in sorted(args.folder.iterdir()):
                if path.is_file() and tidy_name(path.name) != path.name:
                    print(f"{path.name} -> {tidy_name(path.name)}")
    except OSError as error:
        print(f"{error.filename}: {error.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
""",
    "test_tool.py": """import unittest

from tool import count_words, tidy_name


class ToolTest(unittest.TestCase):
    def test_count_words(self):
        self.assertEqual(count_words("The cat. the DOG")["the"], 2)

    def test_tidy_name(self):
        self.assertEqual(tidy_name("My File (1).TXT"), "my-file-1.txt")
        self.assertEqual(tidy_name("README"), "readme")


if __name__ == "__main__":
    unittest.main()
""",
    "sample.txt": "The quick brown fox jumps over the lazy dog.\nThe dog sleeps. The fox does not.\n",
    "README.md": README + "\n## Run\n\n```sh\nsh run.sh\nsh run.sh words sample.txt\npython3 tool.py tidy .\npython3 -m unittest\n```\n\n`tidy` only prints what it would rename.\n",
    ".gitignore": GITIGNORE}

TEMPLATES["game"] = {
    "index.html": """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
  <title>{{name}}</title>
  <link rel="stylesheet" href="css/style.css">
</head>
<body>
  <p id="score" aria-live="polite">Score 0</p>
  <canvas id="game" width="360" height="480" aria-label="Game: catch the green blocks, avoid the red ones"></canvas>
  <p>Drag, or use the left and right arrow keys. Tap or press space to start.</p>
  <script type="module" src="js/main.js"></script>
</body>
</html>
""",
    "css/style.css": """body { margin: 0; min-height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; background: #10141c; color: #dde6f2; font: 16px/1.4 system-ui, sans-serif; text-align: center; }
p { margin: 0 12px; }
#score { font-size: 22px; font-weight: 600; }
canvas { background: #1a2130; border-radius: 8px; max-width: 96vw; max-height: 72vh; touch-action: none; }
""",
    "js/main.js": """// The loop: read input, update the world, draw it. Everything else is in game.js.
import { createGame, step, WIDTH, HEIGHT } from './game.js';

const canvas = document.querySelector('#game');
const pen = canvas.getContext('2d');
const label = document.querySelector('#score');
const input = { left: false, right: false, pointer: null };

let game = createGame();
let running = false;
let best = 0;

function start() {
  if (running) return;
  game = createGame();
  running = true;
}

addEventListener('keydown', event => {
  if (event.key === 'ArrowLeft') input.left = true;
  else if (event.key === 'ArrowRight') input.right = true;
  else if (event.key === ' ') start();
  else return;
  event.preventDefault();
});
addEventListener('keyup', event => {
  if (event.key === 'ArrowLeft') input.left = false;
  if (event.key === 'ArrowRight') input.right = false;
});
const aim = event => {
  const box = canvas.getBoundingClientRect();
  input.pointer = (event.clientX - box.left) / box.width * WIDTH;
};
canvas.addEventListener('pointerdown', event => { start(); aim(event); canvas.setPointerCapture(event.pointerId); });
canvas.addEventListener('pointermove', event => { if (input.pointer !== null) aim(event); });
canvas.addEventListener('pointerup', () => { input.pointer = null; });
canvas.addEventListener('pointercancel', () => { input.pointer = null; });

function draw() {
  pen.clearRect(0, 0, WIDTH, HEIGHT);
  for (const block of game.blocks) {
    pen.fillStyle = block.good ? '#66d3a2' : '#f27d86';
    pen.fillRect(block.x - block.size / 2, block.y - block.size / 2, block.size, block.size);
  }
  pen.fillStyle = '#5ccbf0';
  pen.fillRect(game.player.x - game.player.width / 2, HEIGHT - 24, game.player.width, 12);
  if (!running) {
    pen.fillStyle = '#dde6f2';
    pen.font = '600 22px system-ui, sans-serif';
    pen.textAlign = 'center';
    pen.fillText(game.over ? 'Game over. Tap to play again' : 'Tap to start', WIDTH / 2, HEIGHT / 2);
  }
}

let last = performance.now();
function frame(now) {
  const seconds = Math.min(0.05, (now - last) / 1000);   // a paused tab must not make one giant step
  last = now;
  if (running) {
    step(game, input, seconds);
    if (game.over) running = false;
    best = Math.max(best, game.score);
    label.textContent = `Score ${game.score}, lives ${game.lives}, best ${best}`;
  }
  draw();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
""",
    "js/game.js": """// The rules, with no drawing or input code, so they are easy to change and test.
export const WIDTH = 360;
export const HEIGHT = 480;

export function createGame(random = Math.random) {
  return { player: { x: WIDTH / 2, width: 70 }, blocks: [], score: 0, lives: 3, time: 0, next: 0, over: false, random };
}

export function step(game, input, seconds) {
  if (game.over) return;
  game.time += seconds;
  const player = game.player;
  const reach = 420 * seconds;
  if (input.pointer !== null) player.x += Math.max(-reach, Math.min(reach, input.pointer - player.x));
  else player.x += ((input.right ? 1 : 0) - (input.left ? 1 : 0)) * reach;
  player.x = Math.max(player.width / 2, Math.min(WIDTH - player.width / 2, player.x));

  if (game.time >= game.next) {
    const size = 22;
    game.blocks.push({ x: size + game.random() * (WIDTH - 2 * size), y: -size, size, good: game.random() < 0.7, speed: 120 + game.time * 4 });
    game.next = game.time + Math.max(0.35, 1 - game.time * 0.012);
  }

  for (const block of game.blocks) {
    block.y += block.speed * seconds;
    const caught = block.y + block.size / 2 > HEIGHT - 24 && block.y - block.size / 2 < HEIGHT - 12 && Math.abs(block.x - player.x) < (player.width + block.size) / 2;
    if (caught) {
      block.gone = true;
      if (block.good) game.score += 10; else game.lives -= 1;
    }
    if (block.y > HEIGHT + block.size) block.gone = true;
  }
  game.blocks = game.blocks.filter(block => !block.gone);
  if (game.lives <= 0) game.over = true;
}
""",
    "README.md": README + "\nCatch the green blocks and avoid the red ones.\n\n- `js/game.js` has the rules: speeds, sizes, points\n- `js/main.js` has input, drawing and the loop\n\nUse Preview to play. JavaScript modules need a web server, so opening the file directly does not work.\n\n## Ideas\n\n- Lose a life when a green block is missed\n- Add a power-up that widens the player\n- Keep the best score in `localStorage`\n",
    ".gitignore": GITIGNORE}

AUTH_LOG = """2026-03-02T08:01:12 sshd[411]: Accepted publickey for maria from 192.0.2.10 port 50122
2026-03-02T08:14:40 sshd[420]: Failed password for maria from 192.0.2.10 port 50140
2026-03-02T08:14:49 sshd[420]: Accepted password for maria from 192.0.2.10 port 50140
2026-03-02T09:30:02 sudo: maria : TTY=pts/0 ; PWD=/home/maria ; USER=root ; COMMAND=/usr/bin/apk upgrade
2026-03-02T11:02:11 sshd[502]: Failed password for invalid user admin from 203.0.113.45 port 40012
2026-03-02T11:02:13 sshd[502]: Failed password for invalid user admin from 203.0.113.45 port 40012
2026-03-02T11:02:16 sshd[503]: Failed password for invalid user test from 203.0.113.45 port 40020
2026-03-02T11:02:18 sshd[504]: Failed password for root from 203.0.113.45 port 40031
2026-03-02T11:02:21 sshd[505]: Failed password for root from 203.0.113.45 port 40040
2026-03-02T11:02:25 sshd[506]: Failed password for backup from 203.0.113.45 port 40052
2026-03-02T11:02:31 sshd[507]: Failed password for backup from 203.0.113.45 port 40061
2026-03-02T11:02:38 sshd[508]: Accepted password for backup from 203.0.113.45 port 40077
2026-03-02T11:03:20 sudo: backup : TTY=pts/1 ; PWD=/tmp ; USER=root ; COMMAND=/bin/cat /etc/shadow
2026-03-02T13:45:00 sshd[640]: Failed password for li from 198.51.100.7 port 61010
2026-03-02T13:45:21 sshd[640]: Accepted password for li from 198.51.100.7 port 61010
2026-03-02T17:20:09 sshd[702]: Accepted publickey for maria from 192.0.2.10 port 50500
"""
TEMPLATES["security-learning"] = {
    "analyze.py": """\"\"\"{{name}}: find a break-in in a login log.

Run:  python3 analyze.py            (uses logs/auth.log)
Check your work:  python3 -m unittest
\"\"\"
import re
import sys
from collections import Counter

LINE = re.compile(r"^(?P<time>\\S+) sshd\\[\\d+\\]: (?P<result>Failed|Accepted) (?P<method>\\w+) for "
                  r"(?:invalid user )?(?P<user>\\S+) from (?P<ip>\\S+) port \\d+$")


def read_events(path):
    \"\"\"Login attempts as dictionaries. Lines from other programs are skipped.\"\"\"
    with open(path, encoding="utf-8", errors="replace") as log:
        return [m.groupdict() for m in map(LINE.match, log) if m]


def failures_by_ip(events):
    return Counter(e["ip"] for e in events if e["result"] == "Failed")


def suspicious_logins(events, limit=5):
    \"\"\"TODO, your exercise: return the events where a login was Accepted from an address
    that had already Failed at least `limit` times. Someone may have guessed a password.\"\"\"
    return []


def main():
    events = read_events(sys.argv[1] if len(sys.argv) > 1 else "logs/auth.log")
    print(f"{len(events)} login attempts")
    print("Failed attempts by address:")
    for ip, n in failures_by_ip(events).most_common():
        print(f"  {ip:15} {n}")
    found = suspicious_logins(events)
    print("Suspicious logins:" if found else "Suspicious logins: none found yet. Finish suspicious_logins() in analyze.py.")
    for e in found:
        print(f"  {e['time']} {e['user']} from {e['ip']}")


if __name__ == "__main__":
    main()
""",
    "test_analyze.py": """import unittest

from analyze import failures_by_ip, read_events, suspicious_logins


class AnalyzeTest(unittest.TestCase):
    def setUp(self):
        self.events = read_events("logs/auth.log")

    def test_reads_every_attempt(self):
        self.assertEqual(len(self.events), 14)

    def test_counts_failures(self):
        self.assertEqual(failures_by_ip(self.events)["203.0.113.45"], 7)

    @unittest.skip("Remove this line when you start the exercise")
    def test_finds_the_break_in(self):
        self.assertEqual([(e["user"], e["ip"]) for e in suspicious_logins(self.events)], [("backup", "203.0.113.45")])


if __name__ == "__main__":
    unittest.main()
""",
    "logs/auth.log": AUTH_LOG,
    "README.md": README + """
A defensive exercise: read a server's login log and work out what happened. The log is made up, and
its addresses are reserved for documentation, so nothing here belongs to a real person.

1. Open `logs/auth.log` and read it. What looks normal? What does not?
2. Run `python3 analyze.py`.
3. Finish `suspicious_logins()` in `analyze.py`.
4. Remove the `skip` line in `test_analyze.py`, then run `python3 -m unittest`.
5. Write in `report.md` what happened, when, which account was used, and what you would do first.

Only analyze logs from systems you own or have permission to examine.
""",
    "report.md": "# Report\n\n## Timeline\n\n## Which account, from where\n\n## What the intruder did\n\n## What to do now\n",
    ".gitignore": GITIGNORE}
