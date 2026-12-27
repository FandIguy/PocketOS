# Security and data-loss audit, 1.1

27 December 2026

Two reviewers who had not written the code attacked copies of it: one the platform, files, backups and desktop, the other the developer, security, writing and creative apps. They ran a live backend and real Chrome, and reported 29 findings with steps to reproduce. All are fixed, except that the network limit on installed apps can only be described honestly, not closed. Every fix has a regression test unless the table says otherwise.

These were reviews by separate AI agents, not a professional penetration test.

## Findings

| Severity | Finding | Fix |
| --- | --- | --- |
| Critical | An installed app with read access could open a file "with itself" and gain the right to change it | Opening a file from an app never grants anything and always uses a built-in app |
| High | Installed apps became the default for file types, with write access, without saying so | Shown as a permission at install. Built-in apps stay the default until you choose otherwise |
| High | A forged backup could contain database triggers that later give an app permissions | Only triggers and views that POCKET OS itself makes are kept |
| High | A forged backup could place program files in POCKET OS's own folder, or Git hooks in projects | Program folder refused. Hooks, `.ssh` and similar need a separate yes. Sections can't hold files from elsewhere |
| High | "No network" was untrue for apps, because WebRTC works inside the frame | **Reduced.** Dialog and SDK guide now say it. See Remaining risks |
| High | A long unbroken text in a saved HTTP request, or an odd heading in a note, froze the backend for seconds to hours | Patterns have limits; size is checked first |
| High | A hostile Git repository could run commands through a clean-up hook or a submodule's config | Clean-up switched off, submodule contents never inspected, their settings neutralised |
| Medium | An app could trap you in endless dialogs, also after a reload | Offers to close the app; it is not reopened |
| Medium | An app could navigate its frame to another page and keep its connection | Connection closed and app stopped |
| Medium | A crash during batch rename lost the names | Journal, undone at the next start |
| Medium | An app could name itself so that it became another app's "earlier version" | Earlier versions kept apart, id checked |
| Medium | Wrongly typed settings stopped the desktop from starting | Checked on load, bad values ignored |
| Medium | The terminal approval did not show the folder | Shown |
| Medium | Renaming a note could point links at a different note with the same name | Links become exact paths where names clash |
| Medium | Documents did not save after a reconnect | Saves when iSH is back |
| Medium | Photos with a location in XMP form were called clean | Both forms are read. Unclear cases say so |
| Medium | Passwords under names such as `pass` or `pin` were saved with HTTP requests | Those are left out too |
| Medium | Names with a year were rated as strong passwords | Names, places and the "word, year, symbol" shape are recognised |
| Medium | The log analyser counted one failed sign-in up to three times and raised false alarms | One count per attempt |
| Medium | Registered domains could be shown as not registered | Says "could not be read" and shows the answer |
| Medium | Used game assets were marked unused | More kinds of reference are read; no claim when it can't know |
| Low | Overlapping settings saves lost; apps could take the front or press shortcuts; ids with a trailing newline; a raw error for some ZIPs; discard could delete an untracked file; JSON formatting altered data; `frame-ancestors *` rated as safe; the sample log was not understood | Fixed |

Found by my own tests afterwards:

| Severity | Finding | Fix |
| --- | --- | --- |
| High | iSH crashes as a whole when a terminal's last program ends after its shell | See docs/ARCHITECTURE.md. Reproduced with 1.0.1 inside iSH, fixed and tested there |
| Medium | Planner cleared text typed while the previous task was still saving, and tapping Add twice added twice | Field is cleared first |

## What held up

Path checks for files, archives and apps. Pairing, cookies, `Host` and `Origin` checks. Hostile ZIP files. App storage and file limits. Script injection in notes, documents and reports. Damaged media, certificates and DNS answers, about 47,000 variants. Git with hostile hooks, filters and merge drivers in the main repository. SSH host names. Evidence checksums. Autostart. Upgrades.

## Remaining risks

1. An installed app written to do harm can send out what it may read, through WebRTC. It can't read more than you allowed.
2. Commands in the Terminal, including ones you approve for an app, have full access to iSH. iSH has one user, root, inside Apple's sandbox.
3. The `localhost` cookie issue described in KNOWN_LIMITATIONS.md.
4. A program already running in iSH can read everything POCKET OS can.
5. Traffic between Safari and iSH is not encrypted. It never leaves the phone.

## Rules the security model keeps

Listens on 127.0.0.1 only, with no setting to change that. Every request needs a paired browser. Every change needs the separate key. No code is downloaded. No cloud service. No tool here attacks anything: the Security Lab checks up to 20 ports on one host, after you confirm that you may.
