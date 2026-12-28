# POCKET OS 1.1

**Run a GUI OS right on your iPhone, and connect to it from your computer. No jailbreak.**

![POCKET OS open on a laptop and a phone](docs/images/computer-and-phone.jpg)

A desktop in Safari for the real Alpine Linux environment in iSH. Terminal, files, code, documents, notes, planner, projects, local servers, Git, a security lab, media, music and game tools, and apps you can add yourself. The desktop is a web page. Everything it shows comes from a small Python backend running in iSH on the same iPhone.

New here from 1.0? See [FEATURES.md](FEATURES.md) and [CHANGELOG.md](CHANGELOG.md).

| Desktop | Apps | Code Studio | Learning Lab |
| --- | --- | --- | --- |
| ![The desktop on a phone](docs/images/phone-desktop.jpg) | ![The app launcher](docs/images/phone-launcher.jpg) | ![Python code in Code Studio](docs/images/phone-code.jpg) | ![The list of lessons](docs/images/phone-lessons.jpg) |

Screenshots were taken on a computer at phone and laptop sizes, with demo projects.

**New to this?** You need an iPhone and [iSH](https://ish.app), a free App Store app that gives you a Linux command line. A GUI is a screen with windows and icons, instead of only typed commands. Install iSH, open it, and paste in the commands below.

## Install or update

The steps are the same. An update keeps your files, projects, settings and paired browsers, and copies the earlier program and database to `~/pocketos-backups` first.

In iSH:

```sh
apk add git
git clone https://github.com/FandIguy/PocketOS.git pos-install
sh pos-install/install.sh
pos start
```

To update later:

```sh
cd ~/pos-install
git pull
sh install.sh
pos restart
```

Without Git, download the ZIP from GitHub (Code, then Download ZIP), copy it into iSH inside `root`, then run `unzip PocketOS-main.zip && sh PocketOS-main/install.sh && pos start`.

Then:

1. If iOS asks, allow location for iSH, choosing Always if offered. This keeps iSH running while Safari is open. The coordinates are thrown away. Wait for "You can switch to Safari now".
2. In Safari, open `http://localhost:8787`. A new browser asks for the PIN shown in iSH. After an update, reload the page.

For a full-screen desktop, use Share, then Add to Home Screen. The Home Screen version pairs separately: run `pos pin` for another PIN.

If you have 1.0.1 and want to go back to it, run its installer again. Your data keeps working in both directions. Apps and records that only 1.1 knows are left alone.

## Connect from your computer

Use the same desktop, files and terminals in a browser on your Windows PC, Mac or Linux computer. The phone and the computer must be on the same Wi-Fi.

![POCKET OS in a computer's browser, with code on the left and a terminal on the right](docs/images/computer.jpg)

The connection goes through SSH, an encrypted link between the two. Typing the phone's address into the computer's browser won't work, because POCKET OS refuses it on purpose.

### 1. Set up the phone (once)

In iSH:

```sh
apk add openssh
ssh-keygen -A
passwd
```

`passwd` asks you to make up a password. Pick a strong one that you don't use anywhere else. Nothing shows while you type it.

### 2. Start the connection on the phone (each time)

In iSH:

```sh
pos start
/usr/sbin/sshd -p 2222 -o PermitRootLogin=yes -o AllowTcpForwarding=local -o PermitOpen=127.0.0.1:8787
pos pin
```

Keep the PIN for step 4. You also need the phone's IP address: iPhone Settings, Wi-Fi, then the ⓘ next to your network. It looks like `192.168.1.23`.

### 3. Connect the computer

Open PowerShell on Windows, or Terminal on a Mac or Linux. Replace `IPHONE_IP` with the phone's address and change nothing else:

```sh
ssh -L 8787:127.0.0.1:8787 -p 2222 root@IPHONE_IP
```

The first time, type `yes` when it asks whether to continue. Then enter the password from step 1. **Leave this window open.** Closing it ends the connection.

### 4. Open the desktop

In the computer's browser, go to `http://localhost:8787` and enter the PIN. Type `localhost`, not the phone's address.

### When you're done

Close the window on the computer, then run this in iSH:

```sh
pkill sshd
```

**Stay safe:** while `sshd` is running, anyone on the same Wi-Fi who guesses your password can control everything in iSH. Use this at home, not on public Wi-Fi, and turn it off afterward.

### If it doesn't connect

| What you see | Try |
| --- | --- |
| `Bad local forwarding specification` | Part of the command is missing. It must say `8787:127.0.0.1:8787`, and the phone's address goes only after `root@`. |
| `Connection refused` | `sshd` isn't running. Repeat step 2. It stops when iSH closes, even with `pos autostart on`. |
| `Connection timed out` | Check that both devices are on the same Wi-Fi and that the phone's address hasn't changed. Guest networks often keep devices apart. |
| `Permission denied` | Wrong password. Run `passwd` in iSH to set a new one. |
| `Address already in use` | Something on the computer is using port 8787, often an earlier connection. Close that window and try again. |
| PIN rejected | PINs last 10 minutes and work once. Run `pos pin` for another. |
| It stops responding | Bring iSH to the front on the phone, then run `pos awake`. |

## Commands

| Command | What it does |
| --- | --- |
| `pos start`, `pos stop`, `pos restart` | Run or stop the desktop. Stopping also ends every terminal and local server |
| `pos status` | Whether it is running. `--json` and `-q` are for scripts |
| `pos pin` | A new pairing PIN (works once, for 10 minutes) |
| `pos autostart on` | Start POCKET OS whenever you open iSH. `off` undoes it |
| `pos awake` | Check that iOS lets iSH keep running in the background |
| `pos backup create` | Back up to `~/Backups`. Also `list`, `verify`, `restore` |
| `pos app list` | Installed and available apps. Also `install`, `remove`, `enable`, `disable`, `new` |
| `pos doctor` | Capability report for this device |
| `pos selftest` | The backend tests, in a temporary folder. Expect it to take a while. `pos selftest core` runs one area |
| `pos log` | Last lines of the backend log |
| `pos tui` | The original v0.2 terminal app (needs `pip install -r requirements-tui.txt`) |

If `pos` is not found, use `~/pocket_os/pos`.

## Adding apps

Open App Manager, then Catalog. Three example apps come with POCKET OS: Focus Timer, Table Viewer and Project Stats. Nothing is downloaded.

- **From a ZIP or a folder:** App Manager, Install from file. Or put the app's folder in `~/Apps`, and it appears in the catalog.
- **From iSH:** `pos app install ~/Downloads/some-app.zip`
- **Your own:** App Manager, Make your own. It creates a working app you can edit in Code Studio.

Before installing, you see what the app asks for. You can take a permission back later. Apps run in a sandbox, but that is not a guarantee against a malicious one, so give files only to apps you trust. How to write one: [docs/SDK.md](docs/SDK.md).

## Backups

The Backups app, or `pos backup create`, makes one ZIP with your settings, database, documents, notes, projects and apps. Pairing keys and secrets are left out. Restoring shows what would change first, never replaces a file without asking, and makes a safety copy. Copy the ZIP out of iSH from time to time: if iSH is deleted, `~/Backups` goes with it.

## Packages

Required: `python3` 3.8 or newer. The installer adds it if missing. Nothing from pip.
Optional: `git` for the Git app, `openssh-client` for Connections and Git over SSH, `openssh` to [connect from your computer](#connect-from-your-computer), `py3-pip` for Python environments. The Packages app says which others run well in iSH.

## Your data

- Files stay ordinary files. New documents go to `~/Documents`, notes to `~/Documents/Notes`, projects to `~/Projects`, cases to `~/Investigations`, music projects to `~/Music/Projects`.
- `~/.pocketos` holds settings, the database, the trash, installed apps and paired browsers.
- To reach a folder from the Files app, run `mount -t ios . /mnt` in iSH and pick it. It appears in Files as "iOS folder".

## Keyboard

⌘K opens the launcher, ⌃⌥T a terminal, ⌃⌥← and ⌃⌥→ split the screen, ⌃⌥W closes a window, ⌘S saves. Every shortcut can be changed in Settings, Shortcuts.

## Troubleshooting

| Problem | Try |
| --- | --- |
| "iSH is not answering", or iSH stops when you leave it | Run `pos awake`. If it reports a problem: iPhone Settings, Privacy & Security, Location Services, iSH, Always. Do not swipe iSH away in the app switcher, because that closes it. |
| The page never loads | In iSH: `pos status`, then `pos log`. Type the full address, with `http://`. |
| The desktop looks half old after an update | Reload the page. For the Home Screen version, close and reopen it. |
| PIN rejected | PINs last 10 minutes and work once. Run `pos pin`. Five wrong tries cause a 30-second wait. |
| "Port 8787 is in use" | Put `{"port": 8790}` in `~/.pocketos/config.json` and run `pos start`. |
| iSH was closed by iOS | Open it and run `pos start`. Files and drafts are kept; running programs are not. |
| `time.sleep` fails: "Function not implemented" | iSH lacks a system call that Python 3.11 and newer use. POCKET OS repairs it for anything started from the desktop. For scripts run directly in iSH: `export PYTHONPATH=~/pocket_os/shim` |
| `git push` asks for a password | Git hosts want an access token instead. Type it in the Terminal window; it goes to Git only. |
| "dubious ownership" in Git | Common on mounted iOS folders. Press "Trust this folder" if it is yours. |
| Uninstall | `pos autostart off; pos stop; rm -rf ~/pocket_os /usr/local/bin/pos`. Settings and trash are in `~/.pocketos`. |

`python3 -m http.server 8080 --bind 0.0.0.0` still works in the Terminal or as a server's command. `0.0.0.0` lets anyone on the same Wi-Fi read that folder, so use `127.0.0.1` unless you want that.

## Documents

| File | What is in it |
| --- | --- |
| [FEATURES.md](FEATURES.md) | What is new in 1.1 |
| [CHANGELOG.md](CHANGELOG.md) | Changes by version |
| [IPHONE_CHECKLIST.md](IPHONE_CHECKLIST.md) | What to try on the phone, because I couldn't |
| [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) | What it can't do, and why |
| [QA_REPORT.md](QA_REPORT.md) | What was tested, where, with results |
| [SECURITY_AUDIT.md](SECURITY_AUDIT.md) | Findings, fixes and remaining risks |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md), [ROADMAP.md](ROADMAP.md) | How it got here, and what is next |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built |
| [docs/SDK.md](docs/SDK.md), [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) | Writing apps, and changing POCKET OS itself |
| [docs/SECURITY_LAB.md](docs/SECURITY_LAB.md), [docs/CODE_SERVER.md](docs/CODE_SERVER.md) | The security apps, and why code-server doesn't run here |

## License

[MIT](LICENSE). Bundled libraries keep their own licenses: see [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
