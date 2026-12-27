# iPhone checklist

**None of this has been tried on an iPhone.** 1.1 was tested in the iSH emulator on a computer and in Chrome and WebKit. You confirmed that 1.0.1 installs, stays awake and runs. Everything below is new or behaves differently on a real phone.

Do part 1 first. It takes about ten minutes.

## 1. Is it healthy?

- [ ] Install over 1.0.1. Your projects, documents and settings are still there, and Safari is still paired after a reload.
- [ ] `pos doctor` lists nothing under "Failed on this device".
- [ ] `pos selftest core` ends without FAIL or ERROR. The full `pos selftest` took about 8 minutes in the emulator.
- [ ] Settings, Device check: all green.
- [ ] Switch to Safari for five minutes, lock the phone for one, unlock. The desktop answers.
- [ ] In the Terminal, type `sleep 20 &` and then `exit`. After 20 seconds iSH is still running. (It crashed here in 1.0.1.)

## 2. Touch and keyboard

- [ ] The on-screen keyboard doesn't cover the line you type in: Terminal, Code Studio, Notes, Planner.
- [ ] Scroll with a finger in the Terminal, long lists, the launcher and dialogs.
- [ ] Touch and hold opens menus in Files, on desktop icons, in the dock and on window titles.
- [ ] Drag to reorder: dock, dashboard panels, desktop icons.
- [ ] Turn the phone with windows open. Nothing hides behind the notch or home bar.
- [ ] Bluetooth keyboard: ⌘K, ⌃⌥T, ⌃⌥→, ⌘S, and a shortcut you changed yourself.
- [ ] Add to Home Screen, pair again, and check full screen and text entry.

## 3. New apps

- [ ] App Manager: install Focus Timer and start it. Install Table Viewer and edit a CSV file.
- [ ] Media Library: a photo from the iPhone (HEIC), a video, a long sound file. Sideways swipe and pinch zoom.
- [ ] Music Workspace: metronome and chord sketch make sound, also with the ring switch on silent. Tap tempo feels right.
- [ ] Copy and paste between POCKET OS and other apps. Export and download arrive in the Files app.
- [ ] Printing or saving a document as PDF from the share sheet.
- [ ] Planner: a reminder appears while the desktop is open. It can't when Safari is closed.
- [ ] Light and dark theme follow the phone when set to Match iPhone.

## 4. Things that need the internet or other machines

These could not be tried at all, because the test machine had no route to them.

- [ ] Packages: search, install something small such as `nano`, remove it.
- [ ] Git: clone, push and pull with your own repository.
- [ ] Connections: open your Raspberry Pi, set up a key, copy a file.
- [ ] Security Lab: DNS, domain registration, headers and certificate of a site you know.
- [ ] A Python environment, and `pip install flask` in it. Slow is normal.

## 5. Safety net

- [ ] `pos backup create`, copy the ZIP to Files or iCloud, then `pos backup verify` on it.
- [ ] `pos autostart on`, close iSH, open it again. POCKET OS starts. `pos autostart off` undoes it.

If something fails, `pos log` and the Errors section in App Manager are the first places to look.
