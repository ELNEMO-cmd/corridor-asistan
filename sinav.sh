#!/bin/bash
A=$(cd "$(dirname "$0")" && pwd); bash ~/.local/share/corridor-local/night/shim.sh; rm -f /tmp/shim/{sudo,systemctl}; rm -rf /tmp/shim-brave; mkdir -p /tmp/shim-brave; echo '{"brave":{"p3a":{"notice_acknowledged":true}}}' > '/tmp/shim-brave/Local State'
rm -f /tmp/iz.jsonl; export ASISTAN_IZ=/tmp/iz.jsonl ASISTAN_TARAYICI=/tmp/shim/brave-browser PATH=/tmp/shim:$PATH PYTHONDONTWRITEBYTECODE=1 ASISTAN_EV=$XDG_RUNTIME_DIR/ev; mkdir -p $ASISTAN_EV
busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true 2>/dev/null
swaymsg -q workspace number 1; bash ~/.local/share/corridor-local/dock/apply.sh > $ASISTAN_EV/wm.log 2>&1 & python3 -B $A/asistand.py > $ASISTAN_EV/asd.log 2>&1 & D=$!
# Never leave an assistant behind: without its hidden desktop it would look for the real one.
V=$(wpctl get-volume @DEFAULT_AUDIO_SINK@ | cut -d' ' -f2); M=$(wpctl get-volume @DEFAULT_AUDIO_SINK@ | grep -c MUTED)      # the sound task changes the real volume
trap 'wpctl set-volume @DEFAULT_AUDIO_SINK@ ${V:-0.5}; wpctl set-mute @DEFAULT_AUDIO_SINK@ ${M:-1}; kill $D 2>/dev/null; pkill -f "user-data-dir=/tmp/shim-brav[e]"' EXIT; trap 'exit 1' TERM INT HUP; sleep 4
cd $A; python3 -B ${SINAV_BETIK:-sinav.py} "$@"; ls -la $ASISTAN_EV; cp $ASISTAN_EV/.claude-hata.log /tmp/beyin.log; echo DONE
