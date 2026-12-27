# Development log

## 27 December 2026: 1.1

**First iPhone confirmation.** 1.0.1 runs on a real iPhone, and staying awake works with location set to Always. That settled the biggest open question from 1.0.

**Approach.** The app platform came first: named database steps, a registry, installed apps in sandboxed frames, the SDK. Then six areas were built side by side on separate branches (developer, security, writing and planning, creative, files and system, desktop) and merged.

**code-server.** Researched and rejected: no build for iSH's processor, native parts to compile, missing system calls. Nobody ran it. The reasons and the Raspberry Pi alternative are in docs/CODE_SERVER.md.

**Reviews.** Two independent ones, 29 findings, all addressed. SECURITY_AUDIT.md lists them.

### Problems found while testing

| Problem | Cause | Fix |
| --- | --- | --- |
| iSH crashed during the terminal stress test | iSH follows a null pointer when a session's last process ends after its leader was collected | Keep the ended shell until its session is empty. Two ordinary commands trigger it in 1.0.1 |
| A test-end crash I had called harmless in 1.0 | Often the same bug | The remaining one happens only after iSH's first process has ended |
| Planner lost text on a slow backend | Field cleared after saving instead of before | Clear first, put back on failure |
| Taps on Focus Timer did nothing at first | Buttons worked only after its data had loaded | Disabled until then |
| A file named `term.py` came before the Terminal app in the launcher | Files and apps ranked alike | Apps first |
| Opening a document took the cursor away from the launcher | Editor asked for focus when it had loaded | Not while something else is open |
| Installed apps looked half as wide in phone tests | Chrome's phone emulation scales isolated frames twice | Tests run without frame isolation. WebKit shows the right width |


## 26 December 2026

**First iPhone report.** iSH stopped when switching to Safari. `pos start` had reported ready without checking that iOS was really delivering a location, which is what keeps iSH alive. It now waits for the first delivery and says what to change if none arrives (`pos awake`).

**Audit.** The supplied v0.2.0 is a Textual app that draws in the iSH terminal: about 370 lines, no web layer. Files was read-only and limited to 35 entries, and Developer, Automotive, Creative and AI were placeholder screens. Its SQLite database is sound, so it is kept and shared.

**Test bed.** Built iSH from source, with Alpine 3.19 and Python 3.11 compiled for the same C library Alpine uses. Everything after this was tested there, not only on Linux.

**Backend.** Pairing, request checks, files, terminals, servers, Git, projects, tasks, system report.

**Desktop.** Window manager, dock, launcher, control panel, twelve apps. In landscape the dock becomes a side rail and a maximised window takes over the menu bar, because height is scarce.

### Problems found while testing in iSH

| Problem | Cause | Fix |
| --- | --- | --- |
| iSH froze completely during terminal use | Lock-order deadlock in iSH's terminal code | One thread per terminal does all reading and writing |
| Stray NUL bytes in some terminals | Uninitialised flag in iSH | Set explicitly |
| Python's `time.sleep` failed | Missing system call | Compatibility shim |
| `pos stop` sometimes hung | Signal handler deadlocked on a Python `Event` | Plain flag and a short sleep loop |
| First terminal read failed | Nothing had opened the other end yet | Backend holds it open |

### Problems found in browser tests

Touch and hold opened the desktop's menu instead of the file's. Slow-loading apps stole focus from the launcher. Code Studio's welcome screen was invisible. The backend could send data after closing a WebSocket. ⌘S did nothing right after recovering a draft.

### Independent review

Serious: a second reload erased the recovery draft; closing a window twice removed another window from the manager; serving Home published the pairing PIN; a hostile repository could run commands when staging; one oddly encoded filename made its folder unopenable. Also: control characters in filenames could inject shell commands, cookies leaked between local ports, text typed while another document loaded was lost, servers were killed before they could clean up, JSON formatting rounded long numbers, a `%` in an image link broke Documents, simultaneous saves could overwrite each other, and terminals leaked file handles. All fixed, except that a leaked cookie can still read (not change) files; see Known limits in docs/ARCHITECTURE.md.

The hostile-repository test was run inside iSH with the protection removed, to confirm that it fails without it.
