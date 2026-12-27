# QA report, 1.1.0

27 December 2026

## Where this was tested

| Environment | What it proves |
| --- | --- |
| **iSH, built from its source** (Alpine 3.19, Python 3.11, git 2.43) on a Linux computer | The backend works on iSH's real system-call layer |
| **Chrome** at iPhone portrait (390 by 760), landscape (844 by 370) and computer size, with touch | The desktop and its connection to the backend work |
| **WebKitGTK 2.52**, the engine family Safari uses, connected to iSH | It does not depend on Chrome |
| **A physical iPhone** | **1.1 has not been on one.** 1.0.1 has: install, staying awake and daily use were confirmed by the user |

Python was compiled for this test because Alpine's package servers were not reachable. It has no `ssl` module; Alpine's does.

## Results

| Suite | Result |
| --- | --- |
| Backend tests in iSH (`pos selftest`) | 221 run, 219 passed, 2 skipped (no `/proc/net` in iSH, no `ssl` in this Python). 7.5 minutes |
| Backend tests on Linux | 221 run, 220 passed, 1 skipped |
| Browser steps, portrait | 120 of 120 |
| Browser steps, landscape | 120 of 120 |
| Browser steps, computer size | 121 of 121 |
| The same against the backend in iSH, computer size | 120 of 121. The other one was a question asked twice after a quick second tap on Save. Fixed, and the 17 steps of that area then passed |
| The same against the backend in iSH, portrait, a few fixes earlier | 119 of 120. The other one was the missing `ssl` module |
| All 25 built-in apps opened in WebKit, plus one installed app | No errors |
| Terminal stress in iSH (`tests/hammer.py`) | 1,840 lines in 3 minutes over four terminals, no loss. **1.0.1 crashes iSH in this test within 10 seconds** |
| iSH frozen for 20 seconds while typing | Banner after 13.5 s, text kept and saved, connected again after 0.8 s |
| Start and stop in iSH, 10 times | 10 of 10 |
| 1.0.1 to 1.1.0 while running, back to 1.0.1, and to 1.1.0 again, in iSH | Pairing, projects, tasks, settings, documents, trash and servers kept each time |
| A database step that fails halfway | Database unchanged, copy made, starts again |
| Release ZIP unpacked and installed in a clean iSH, and over 1.0.1 | Works |

## Never tried

No simulated result is counted as a pass. These parts were built but have not met the real thing:

- Anything that needs iOS: touch feel, the on-screen keyboard, Safari's own behaviour, sound, sharing, Home Screen mode, memory pressure.
- Package installs, Git over the network, SSH to another machine, `pip install`, live DNS, WHOIS, RDAP and HTTPS. They were tested against small servers on the same machine or with constructed answers.
- The dialogue loader for Godot. Godot was not available.
- BPM and sound tools on real recordings. Generated tones were used.
- Databases from your v0.3 and v0.4 apps. Only v0.2 was available. Their tables are never altered, and a copy is made first.

IPHONE_CHECKLIST.md turns this into steps.

## Run the tests yourself

`pos selftest` needs nothing extra. The browser tests need a computer with Playwright: `python3 tests/e2e.py URL PIN_FILE portrait`.
