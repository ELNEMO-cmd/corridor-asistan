#!/bin/bash
# Waits for the desktop session, then runs the shared session service. systemd restarts it.
export XDG_RUNTIME_DIR=/run/user/$(id -u); export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
while :; do
  for s in $(ls -t $XDG_RUNTIME_DIR/sway-ipc.*.sock 2>/dev/null); do export SWAYSOCK=$s; swaymsg -t get_version >/dev/null 2>&1 && break; SWAYSOCK=; done
  if [ -n "$SWAYSOCK" ]; then
    WAYLAND_DISPLAY=$(python3 -I -c '
import glob, os, socket
for p in sorted(glob.glob(os.environ["XDG_RUNTIME_DIR"] + "/wayland-[0-9]")):
    s = socket.socket(socket.AF_UNIX)
    try: s.connect(p); print(os.path.basename(p)); break
    except OSError: pass')
    export WAYLAND_DISPLAY; [ -n "$WAYLAND_DISPLAY" ] && break
  fi
  sleep 2
done
LD_PRELOAD=libgtk4-layer-shell.so.0 exec python3 -B "$(dirname "$0")/canli.py"
