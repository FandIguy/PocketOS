# Can code-server run inside iSH?

code-server is VS Code's editor served to a browser by a Node.js program. People ask for it because POCKET OS already runs a server in iSH and shows it in Safari, so it looks like the same idea.

**Verdict: no, not in a way worth installing.** Current code-server versions have no build for iSH's processor type, would have to compile native parts on the phone, and lean on system calls that iSH does not provide. POCKET OS therefore has no installer for it. Running it on a Raspberry Pi or another computer and opening that in Safari works well, and is described below.

Researched in December 2026. Statements about iSH come from its source code (commit 35bf43d). **Nobody ran code-server or Node.js in iSH for this page**: the conclusion rests on the documents, packages, bug reports and source code listed here.

## What it needs and what iSH has

| Topic | code-server | iSH | Problem |
| --- | --- | --- | --- |
| Processor | Ready-made releases for amd64 and arm64 ([install script](https://raw.githubusercontent.com/coder/code-server/main/install.sh)) | Emulates a 32-bit x86 processor | No release fits. The script falls back to building with npm |
| Node.js | Version 24, checked during installation ([npm guide](https://coder.com/docs/code-server/npm), [package](https://registry.npmjs.org/code-server/latest)) | 32-bit Alpine 3.19 has [Node 20](https://pkgs.alpinelinux.org/packages?name=nodejs&branch=v3.19&repo=main&arch=x86); [Alpine 3.23](https://pkgs.alpinelinux.org/packages?name=nodejs&branch=v3.23&repo=main&arch=x86) has Node 24 | The package exists only on a newer Alpine, and Node calls 32-bit x86 Linux [experimental](https://github.com/nodejs/node/blob/main/BUILDING.md) |
| Processor features | V8, the engine in Node, is built by a compiler that uses many vector instructions | Reports SSE2 and nothing newer (`emu/cpuid.h`) | Several past crashes were instructions iSH had not implemented yet ([#1482](https://github.com/ish-app/ish/issues/1482), [#1809](https://github.com/ish-app/ish/issues/1809)). Those two are fixed |
| Memory and cores | At least 1 GB of memory and 2 cores ([requirements](https://coder.com/docs/code-server/requirements)) | Whatever iOS allows one app, shared with emulation | Too tight, and iOS ends apps that use too much |
| Storage | The npm package alone unpacks to about 179 MB, before the parts it then downloads and the compilers to build them | A folder inside the app | Possible, but over half a gigabyte is likely (our estimate) |

## Native parts

The server part of VS Code depends on modules written in C and C++, among them `node-pty` (terminals), `@parcel/watcher` (file changes), `@vscode/spdlog` (logs), `@vscode/sqlite3` (storage) and `kerberos`; code-server itself adds `argon2`. On Alpine they are compiled during installation, which is why the [npm guide](https://coder.com/docs/code-server/npm) asks for a full compiler toolchain there. Under an emulator that is slower than a computer by a factor of tens, that would take hours if it finished.

Search uses ripgrep, a separate program that also has to exist for 32-bit musl Linux.

## Missing system calls

Checked in `kernel/calls.c` and `kernel/fs.c`:

- **File watching:** `inotify_init` and `inotify_init1` are stubs that report "not supported". The editor could not notice files changed by other programs, except by checking them over and over.
- **Copying files:** `copy_file_range` always answers "not permitted". Node's own copy function fails on files that are not empty, which is an [open bug report](https://github.com/ish-app/ish/issues/2146). npm and extension installs copy files.
- **`accept4`** is a stub. Programs can fall back to an older call.
- **Terminals:** iSH can freeze completely when a program reads and writes a pseudo-terminal at the same moment (see [ARCHITECTURE.md](ARCHITECTURE.md)). POCKET OS avoids it by design. VS Code's terminal does not know about it.

## What people report

- npm hanging in the middle of an installation has been [open since 2020](https://github.com/ish-app/ish/issues/874).
- In [a 2023 thread](https://github.com/ish-app/ish/issues/2120) Node 14 started on two phones, but installing a small web server with npm hung or crashed.
- In [code-server's own discussion about iSH](https://github.com/coder/code-server/discussions/2261) someone got an old version to start, and it crashed on the first connection. Nobody there reports a working setup. Version 3.5.0 is named as the last one with 32-bit builds.
- Coder still has a short [page for iOS](https://coder.com/docs/code-server/ios) that uses iSH with Alpine 3.12. That Alpine offers a far older Node than the version 24 that today's code-server insists on, so the steps do not lead to a current version. Old versions no longer get security fixes, and an editor with a terminal is a poor place to accept that.

## Background, port and sign-in

These parts would be fine. code-server listens on 127.0.0.1 port 8080 and creates a password in `~/.config/code-server/config.yaml` ([guide](https://coder.com/docs/code-server/guide)). iSH would need the same trick as POCKET OS to stay awake in the background, and iOS can still stop it at any time. A heavy process makes that more likely.

## What works: run it elsewhere, use it in Safari

A 64-bit Raspberry Pi 4 or 5 with 2 GB of memory or more, an old laptop or a rented server all fit the requirements. Releases for arm64 exist, so a Pi with a 64-bit system does not have to build anything, although Coder's own [Pi section](https://coder.com/docs/code-server/install) suggests installing with npm.

1. On the Pi, install it as described in the [installation guide](https://coder.com/docs/code-server/install). Read the script before you run it.
2. Leave its setting on `127.0.0.1:8080` with a password. Do not open the port to the internet.
3. Reach it through SSH, which Coder also recommends. In a POCKET OS Terminal (`apk add openssh-client` once), with your own names:

   ```sh
   ssh -N -L 127.0.0.1:8080:127.0.0.1:8080 pi@raspberrypi.local
   ```

4. Open `http://127.0.0.1:8080` in a Safari tab, sign in, then use Share and Add to Home Screen for more space.

Keep the Terminal window open while you work. The tunnel stops when iOS suspends iSH, and starting the command again brings it back. The address `127.0.0.1` rather than `localhost` keeps POCKET OS's cookie away from the other server.

If you want to skip the tunnel, use a private network such as WireGuard or Tailscale, and a real certificate. Coder's [iPad page](https://coder.com/docs/code-server/ipad) explains the certificate rules: Safari refuses WebSockets to a self-signed address that is a bare number. It also lists rough edges on touch devices, such as a keyboard that sometimes disappears.

For small edits on the phone itself, Code Studio covers project search, completion, Git, environments and a terminal without any of this.

## When to look again

The answer would change if code-server shipped 32-bit musl builds, or if iSH gained 64-bit support together with working `inotify` and `copy_file_range`.
