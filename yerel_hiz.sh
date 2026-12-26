#!/bin/bash
# Runs on ev-sunucu. yerel_hiz.sh ac: miner off, the local Qwen's eyes on the GPU (pictures in ~2 s instead of ~50). kapat: as before.
# The change lives in /run, so a reboot also ends it. "ac" arranges its own "kapat" after 6 hours.
D=/run/systemd/system/qwen4-llm.service.d; ME=$(readlink -f "$0")
wait_model(){ for i in $(seq 90); do curl -sf -m 2 http://127.0.0.1:8003/health >/dev/null && return 0; sleep 2; done; return 1; }
case "$1" in
ac)
  sudo -n systemctl stop srbminer
  OLD=$(systemctl cat qwen4-llm.service | grep '^ExecStart=/' | tail -1); NEW=${OLD/ --no-mmproj-offload/}
  [ "$OLD" != "$NEW" ] && { sudo -n mkdir -p $D; printf '[Service]\nExecStart=\n%s\n' "$NEW" | sudo -n tee $D/zz-goz.conf >/dev/null; sudo -n systemctl daemon-reload; sudo -n systemctl restart qwen4-llm; }
  sudo -n systemctl stop yerel-hiz-kapat.timer 2>/dev/null; sudo -n systemd-run --quiet --unit=yerel-hiz-kapat --on-active=6h --uid=os bash "$ME" kapat
  wait_model && echo "açık" || { echo "model açılmadı, geri alıyorum"; bash "$ME" kapat; exit 1; } ;;
kapat)
  sudo -n rm -f $D/zz-goz.conf; sudo -n systemctl daemon-reload
  systemctl show qwen4-llm -p NRestarts >/dev/null; tr '\0' ' ' < /proc/$(systemctl show -P MainPID qwen4-llm)/cmdline | grep -q -- --no-mmproj-offload || sudo -n systemctl restart qwen4-llm
  sudo -n systemctl start srbminer; [ "$2" = zaman ] || sudo -n systemctl stop yerel-hiz-kapat.timer 2>/dev/null; wait_model; echo "eski hal: $(systemctl is-active qwen4-llm srbminer | tr '\n' ' ')" ;;
*) systemctl is-active qwen4-llm srbminer; ls $D/zz-goz.conf 2>/dev/null; systemctl list-timers yerel-hiz-kapat.timer --no-legend; nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader ;;
esac
