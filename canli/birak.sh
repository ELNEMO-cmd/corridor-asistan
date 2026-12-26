#!/bin/bash
# After the service has ended in any way: Escape belongs to the programs again.
for s in /run/user/$(id -u)/sway-ipc.*.sock; do swaymsg -s "$s" -q 'unbindsym --no-repeat Escape' 2>/dev/null; done; exit 0
