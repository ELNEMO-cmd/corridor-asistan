src=open('/tmp/sesli.py').read(); exec(src[:src.index("S=json.load")])
def nft(v): sh("sudo","-n","nft","add","table","inet","deneme"); sh("sudo","-n","nft","add","chain","inet","deneme","o","{ type filter hook output priority 0 ; }"); sh("sudo","-n","nft","add","rule","inet","deneme","o","ip","daddr","192.0.2.10","tcp","dport","8766",*v)
clean=lambda: sh("sudo","-n","nft","delete","table","inet","deneme")
talk=lambda: sh("gapplication","action","org.corridor.Home","talk")
old=sh("pactl","get-default-source"); cfg=CFG.read_text() if CFG.exists() else None
m1=sh("pactl","load-module","module-null-sink","sink_name=deneme_mik","rate=48000","channels=1"); m2=sh("pactl","load-module","module-null-sink","sink_name=deneme_ses","rate=48000")
CFG.write_text(json.dumps({**(json.loads(cfg) if cfg else {}),"cihaz":"deneme_ses"}))
pic=lambda n: sh("grim","-s","1","-g","1200,0 720x330",f"/tmp/sb{n}.png")
try:
    sh("pactl","set-default-source","deneme_mik.monitor"); time.sleep(.5)
    nft(["reject","with","tcp","reset"]); talk(); time.sleep(4); pic(1); print("reddedildi, mikrofon:",bool(rec())); clean(); time.sleep(1)
    nft(["drop"]); talk(); t=time.time(); time.sleep(8); pic(2); print("cevap yok, mikrofon:",bool(rec())); time.sleep(4); clean(); time.sleep(1)
    b=last(); talk(); print("geri geldi, açıldı:",bool(wait(rec,8))); time.sleep(.7); subprocess.run(["paplay","--device=deneme_mik","/tmp/ses_0.wav"]); print("cevap:",(wait(lambda: (n:=last())[0]!=b[0] and n[1],25)))
    wait(play,5); wait(lambda: not play(),20); time.sleep(1); rec() and talk(); time.sleep(1)
    talk(); wait(rec,8); time.sleep(1); nft(["drop"]); subprocess.run(["paplay","--device=deneme_mik","/tmp/ses_1.wav"]); t=time.time(); wait(lambda: not rec(),40); print("konuşurken koptu, bırakma süresi",round(time.time()-t,1)); time.sleep(1); pic(3); clean()
finally:
    clean(); sh("pactl","set-default-source",old); sh("pactl","unload-module",m1); sh("pactl","unload-module",m2); CFG.write_text(cfg) if cfg else CFG.unlink(missing_ok=True); print(sh("sudo","-n","nft","list","tables"))
