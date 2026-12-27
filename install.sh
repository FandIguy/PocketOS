#!/bin/sh
# POCKET OS installer for iSH. Safe to run again: it backs up first and never deletes your data.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${1:-$HOME/pocket_os}"
DATA="${POCKETOS_HOME:-$HOME/.pocketos}"
BACKUPS="$HOME/pocketos-backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
say() { printf '%s\n' "$*"; }
version() { sed -n 's/^VERSION = "\(.*\)"/\1/p' "$1/pocketd/__init__.py" 2>/dev/null || true; }

OLD="$(version "$DEST")"; NEW="$(version "$SRC")"
if [ -n "$OLD" ] && [ "$SRC" != "$DEST" ]; then say "POCKET OS installer: $OLD to $NEW"; else say "POCKET OS installer: $NEW"; fi
say ""
case "$(uname -r)" in *ish*) ;; *) say "Note: this does not look like iSH. Continuing anyway." ;; esac

check() { (cd "$HOME" && PYTHONPATH="$1" python3 -c 'from pocketd.__main__ import load_modules; load_modules()'); }

say "[1/5] Checking Python"
if ! command -v python3 >/dev/null 2>&1; then
  command -v apk >/dev/null 2>&1 || { say "Python 3 is missing and apk is not available. See go.ish.app/get-apk"; exit 1; }
  apk add python3 || { apk update && apk add python3; }
fi
python3 - <<'PY' || { say "This needs Python 3.8 or newer with SQLite. Try: apk update && apk add python3"; exit 1; }
import sys, sqlite3, fcntl, termios
assert sys.version_info >= (3, 8)
print("      Python", sys.version.split()[0])
PY

say "[2/5] Backing up"
mkdir -p "$BACKUPS"; chmod 700 "$BACKUPS"
WAS_RUNNING=no
if [ -x "$DEST/pos" ] && "$DEST/pos" status >/dev/null 2>&1; then WAS_RUNNING=yes; "$DEST/pos" stop; fi
N=0
for D in "$HOME/pocket_os_gui" "$HOME/pocketos"; do
  if [ -d "$D" ] && [ "$(cd "$D" && pwd)" != "$SRC" ] && [ ! -L "$D" ] && ! ls "$BACKUPS/$(basename "$D")-"*.tar.gz >/dev/null 2>&1; then
    tar czf "$BACKUPS/$(basename "$D")-$STAMP.tar.gz" -C "$(dirname "$D")" "$(basename "$D")"; say "      saved $D"; N=$((N+1))
  fi
done
if [ -f "$DATA/pocketos.db" ]; then cp -p "$DATA/pocketos.db" "$BACKUPS/pocketos-$STAMP.db"; say "      saved your database"; N=$((N+1)); fi
[ $N -gt 0 ] && say "      in $BACKUPS" || say "      nothing to back up yet"

say "[3/5] Copying files to $DEST"
if [ "$SRC" != "$DEST" ]; then
  # Copy beside the old version, then swap, so an interrupted install never leaves half a program.
  rm -rf "$DEST.new"; mkdir -p "$DEST.new"
  (cd "$SRC" && tar cf - .) | (cd "$DEST.new" && tar xf -)
  # Prove that the new version loads here before the old one is moved away.
  if ! check "$DEST.new"; then
    rm -rf "$DEST.new"; say "The new version does not run here, so nothing was changed."
    if [ "$WAS_RUNNING" = yes ]; then "$DEST/pos" start; fi
    exit 1
  fi
  if [ -d "$DEST" ]; then mv "$DEST" "$BACKUPS/$(basename "$DEST")-$STAMP"; say "      previous version moved to $BACKUPS"; fi
  mv "$DEST.new" "$DEST"
else say "      already in place"; fi
chmod +x "$DEST/pos" "$DEST/install.sh"

say "[4/5] Adding the pos command"
if [ -z "${POCKETOS_NO_LINK:-}" ] && mkdir -p /usr/local/bin 2>/dev/null && ln -sf "$DEST/pos" /usr/local/bin/pos 2>/dev/null; then
  case ":$PATH:" in *:/usr/local/bin:*) CMD=pos ;; *) CMD="$DEST/pos" ;; esac
else CMD="$DEST/pos"; fi

say "[5/5] Checking the program"
python3 -m compileall -q "$DEST/pocketd" >/dev/null 2>&1 || true
check "$DEST"
command -v git >/dev/null 2>&1 || say "      Optional: the Git app needs git. Install it with: apk add git"
say ""; say "Installed."
say "  Start:    $CMD start"
say "  Stop:     $CMD stop"
say "  Restart:  $CMD restart"
say "  PIN:      $CMD pin"
say "  Check:    $CMD doctor"
say "  Backup:   $CMD backup create"
say "  Start it whenever you open iSH:  $CMD autostart on"
if [ "$WAS_RUNNING" = yes ]; then "$DEST/pos" start; fi
