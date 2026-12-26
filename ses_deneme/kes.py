import runpy,sys,json,time,subprocess,os
from pathlib import Path
src=open('/tmp/sesli.py').read(); head=src[:src.index("S=json.load")]; exec(head)
old=sh("pactl","get-default-source"); cfg=CFG.read_text() if CFG.exists() else None
m1=sh("pactl","load-module","module-null-sink","sink_name=deneme_mik","rate=48000","channels=1"); m2=sh("pactl","load-module","module-null-sink","sink_name=deneme_ses","rate=48000")
CFG.write_text(json.dumps({**(json.loads(cfg) if cfg else {}),"cihaz":"deneme_ses"})); talk=lambda: sh("gapplication","action","org.corridor.Home","talk")
try:
    sh("pactl","set-default-source","deneme_mik.monitor"); time.sleep(.5)
    talk(); wait(rec,8); time.sleep(.6); subprocess.run(["paplay","--device=deneme_mik","/tmp/ses_1.wav"]); print("uzun cevap başladı:",bool(wait(play,30))); time.sleep(1.5)
    t=time.time(); talk(); print("sustu:",bool(wait(lambda: not play(),3)),round(time.time()-t,2),"sn; mikrofon açıldı:",bool(wait(rec,4)))
    time.sleep(.6); subprocess.run(["paplay","--device=deneme_mik","/tmp/ses_0.wav"]); b=last(); print("yeni cevap:",(wait(lambda: (n:=last())[1] and n[2]>b[2] and n[1],20)))
    wait(play,5); wait(lambda: not play(),20); wait(rec,3); talk(); print("tuşla kapandı:",bool(wait(lambda: not rec(),4)))
    talk(); print("açıldı:",bool(wait(rec,4))); sh("grim","-s","0.6","/tmp/dinliyor.png"); print("hiç konuşmayınca kapandı:",bool(wait(lambda: not rec(),25)),)
finally:
    sh("pactl","set-default-source",old); sh("pactl","unload-module",m1); sh("pactl","unload-module",m2); CFG.write_text(cfg) if cfg else CFG.unlink(missing_ok=True)
