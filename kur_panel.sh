#!/bin/bash
# Copies the panel from the repository (home/) to where Home runs from, checks it, restarts Home. "geri" puts the last version back.
set -eu
cd "$(dirname "$0")"; T=~/.local/share/corridor/freefall/home-lib; O=$T/.onceki
files=(home-panel home-panel.css home_agent.py home_agent_context.py home_apps.py home_assistant.py home_browser.py home_canli.py home_doors.py home_settings.py home_voice.py home_yuz.py)
if [ "${1:-}" = geri ]; then cp -p "$O"/* "$T"/; systemctl --user restart corridor-freefall-home; echo "önceki sürüm geri geldi"; exit; fi
for f in "${files[@]}"; do [[ $f == *.css ]] || python3 -B -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' home/$f; done
mkdir -p "$O" "$T/sesler"; for f in "${files[@]}"; do [ -f "$T/$f" ] && cp -p "$T/$f" "$O/" || true; done
for f in "${files[@]}"; do cp home/$f "$T/$f.yeni"; chmod --reference=home/$f "$T/$f.yeni"; mv "$T/$f.yeni" "$T/$f"; done
cp home/sesler/*.wav "$T/sesler/"
systemctl --user restart corridor-freefall-home
for i in $(seq 1 40); do sleep .5; gdbus call --session -d org.corridor.Home -o /org/corridor/Home -m org.gtk.Actions.List 2>/dev/null | grep -q dictate && { echo "panel hazır (${i} yarım sn)"; exit; }; done
echo "panel açılmadı, önceki sürüme dönüyorum"; "$0" geri; exit 1
