# spoken requests through a virtual microphone; the assistant's voice goes to a silent sink
import json,os,subprocess,sys,time
from pathlib import Path
A=Path.home()/".local/share/corridor-local/asistan"; EV=A/"ev"; TALK=EV/"konusma.json"; CFG=EV/"gozcu.json"
def sh(*a): return subprocess.run(a,capture_output=True,text=True).stdout.strip()
def wait(f,t,s=.05):
    e=time.time()+t
    while time.time()<e:
        if r:=f(): return r
        time.sleep(s)
rec=lambda: sh("pgrep","-x","parecord"); play=lambda: sh("pgrep","-f","paplay --client-name=Asistan")
def last():
    try: T=json.loads(TALK.read_text())
    except Exception: return 0,None,None
    i=max((n for n,m in enumerate(T) if m["role"]=="user" and str(m["content"]).startswith("[")),default=0)
    return T[i]["content"] if T else "",(T[-1].get("content") if T and T[-1]["role"]=="assistant" and not T[-1].get("tool_calls") else None),len(T)
S=json.load(open('/tmp/cumleler.json')); once="--sohbet" in sys.argv
old=sh("pactl","get-default-source"); cfg=CFG.read_text() if CFG.exists() else None
m1=sh("pactl","load-module","module-null-sink","sink_name=deneme_mik","rate=48000","channels=1"); m2=sh("pactl","load-module","module-null-sink","sink_name=deneme_ses","rate=48000")
CFG.write_text(json.dumps({**(json.loads(cfg) if cfg else {}),"cihaz":"deneme_ses"}))
try:
    sh("pactl","set-default-source","deneme_mik.monitor"); time.sleep(.5)
    for i,t in enumerate(S):
        before=last(); t0=time.time()
        if not (once and i and wait(rec,14)):
            sh("gapplication","action","org.corridor.Home","talk")
            if not wait(rec,8): print("MİKROFON AÇILMADI:",t); continue
        opened=time.time()-t0; time.sleep(.7)
        subprocess.run(["paplay","--device=deneme_mik",f"/tmp/ses_{i}.wav"]); end=time.time()
        got=wait(lambda: (n:=last())[0]!=before[0] and n[1] and n,60) or last(); answered=time.time()-end
        spoke=wait(play,6); begin=time.time()-end
        print(f"{'✓' if got[0]!=before[0] else '✗'} «{t}»\n   duydu: {str(got[0]).splitlines()[1] if got[0]!=before[0] else None!r}\n   cevap ({answered:.1f} sn, mikrofon {opened:.1f}, ses {'%.1f'%begin if spoke else 'YOK'}): {got[1]!r}",flush=True)
        wait(lambda: not play(),25)
        if not once: time.sleep(.4); (rec() or wait(rec,3)) and sh("gapplication","action","org.corridor.Home","talk"); wait(lambda: not rec(),9)
    if once: print("sessizlikte kapandı:",bool(wait(lambda: not rec(),16)))
finally:
    sh("pactl","set-default-source",old); sh("pactl","unload-module",m1); sh("pactl","unload-module",m2)
    CFG.write_text(cfg) if cfg else CFG.unlink(missing_ok=True); print("geri alındı:",sh("pactl","get-default-source"),sh("wpctl","get-volume","@DEFAULT_AUDIO_SINK@"))
