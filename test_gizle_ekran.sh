#!/bin/bash
# NEST_SCALE=1.5 NEST_TAIL=80 dbus-run-session -- bash ../night/nest.sh OUT 80 bash test_gizle_ekran.sh   (isolated hidden desktop; no microphone, no assistant)
# Right click on the assistant: it leaves, clicks pass through, a call brings it back, and it stays away after a restart of the panel.
W=$(cd "$(dirname "$0")" && pwd); O=${O:-$(mktemp -d /tmp/corridor-gizle.XXXXXXXX)} || exit 1; mkdir -p "$O"; echo "Output: $O"; export PYTHONDONTWRITEBYTECODE=1
L=$XDG_RUNTIME_DIR/lib; mkdir -p $L; cp ~/.local/share/corridor/freefall/home-lib/*.py $L/; cp $W/home/*.py $W/home/home-panel $W/home/home-panel.css $L/
export XDG_CONFIG_HOME=$XDG_RUNTIME_DIR/config XDG_STATE_HOME=$XDG_RUNTIME_DIR/state ASISTAN_EV=$XDG_RUNTIME_DIR/ev ASISTAN_GUNLUK=$XDG_RUNTIME_DIR/gunluk; mkdir -p $XDG_CONFIG_HOME/corridor $XDG_STATE_HOME $ASISTAN_EV; echo false > $XDG_CONFIG_HOME/corridor/agent-wake
F=$XDG_CONFIG_HOME/corridor/agent-hidden; s(){ grim -s 0.6 $O/$1.png; }; f(){ echo "$1: kayit=$(cat $F 2>/dev/null || echo yok)"; }
sag(){ python3 -B -c "import sys; sys.path.insert(0,'$L'); import freefall_pointer as fp; from types import SimpleNamespace as N
fp.execute(N(verb='click',args=dict(x=$1,y=$2,button='right',count=1)),N(label='HEADLESS-1',width=1920,height=1200))"; }
panel(){ LD_PRELOAD=libgtk4-layer-shell.so.0 python3 -B -c "import sys,runpy; sys.path[:0]=['$L','/usr/lib/corridor']; runpy.run_path('$L/home-panel',run_name='__main__')" >>$O/home.log 2>&1 & P=$!; }
kare(){ for i in $(seq -w 1 $2); do grim -t ppm -g '600,0 220x80' $O/$1-$i.ppm; done; }     # as fast as it goes
# the window manager is needed: it makes Home leave the top 55 points free, otherwise Home lies over the figure and takes the click
swaymsg -q workspace ultra; panel; sleep 3
bash ~/.local/share/corridor-local/ada/apply.sh >$O/wm.log 2>&1 & sleep 5
(python3 -B ~/.local/share/corridor-local/masaustu/ptr.py hover 300 600 60 &) ; sleep 2    # a mouse has to be there before the first click, or GTK misses it
 s 01-basta; f basta
kare git 45 & sleep .12; sag 700 30; wait $!; s 02-gizli; f "sag tik"
gapplication action org.corridor.Home show-agent; kare gel 30; sleep .6; s 03-geldi; f "Ajan dugmesi"
sag 700 30; sleep 1.5; s 04-kart-acikken-sag-tik; f "kart acikken sag tik"
kill $P; sleep 1; panel; kare acilis 60; sleep 2; s 05-yeniden-acilis; f "yeniden acilis"
gapplication action org.corridor.Home talk; sleep 1.5; s 06-konus-tusu; f "konus tusu"
# the real top bar and a maximized window: the bar hides and comes back, and must not end up over the figure
A=~/.local/share/corridor-local/ada
gorun(){ gapplication action org.corridor.Home show-agent; sleep 1.2; python3 -B ~/.local/share/corridor-local/masaustu/ptr.py click 700 700; sleep 1; }   # call it, then click elsewhere: at rest
bash $A/ust.sh >$O/ust.log 2>&1 & sleep 3; gorun; f "cubuk var, once"; sag 700 30; sleep 1; f "1 Home'da, cubuk acik"
swaymsg -q workspace number 1; alacritty & sleep 2; wtype -s 200 -M logo -k Up -m logo; sleep 2; s 10-buyuk-gizli     # while it is hidden the keys reach the window
gorun; s 11-buyuk; f once; sag 700 30; sleep 1; f "2 buyuk pencere"
gorun; (python3 -B ~/.local/share/corridor-local/masaustu/ptr.py hover 750 0 1 &); sleep 1.4; s 12-cubuk-geldi; f once; sag 700 30; sleep 1; f "3 buyuk pencere, cubuk geri geldi"
gapplication action org.corridor.Home show-agent; sleep 1.5; s 13-kart; f once; sag 700 30; sleep 1; f "4 kart acik, buyuk pencere"; s 14-son
gorun; swaymsg -q fullscreen enable; sleep 1.2; s 15-tam-ekran; swaymsg -q fullscreen disable; sleep 1; s 16-tam-ekrandan-sonra; sag 700 30; sleep 1; f "5 tam ekrandan sonra"
gorun; python3 -B ~/.local/share/corridor-local/masaustu/ptr.py click 525 22; sleep 1.2; s 17-sol-tik; python3 -B ~/.local/share/corridor-local/masaustu/ptr.py click 700 700; sleep .5; (python3 -B ~/.local/share/corridor-local/masaustu/ptr.py hover 525 0 1 &); sleep 1.5; s 18-ust-kenar
grep -vE 'portal|a11y|atspi|Deprecat|GLib.unix|if isinst|^$|dbus|\[info\]|popover' $O/home.log | head -20 | cut -c1-250; echo DONE
