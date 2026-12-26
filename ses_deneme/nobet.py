import datetime,itertools,random,socket
src=open('/tmp/sesli.py').read(); exec(src[:src.index("S=json.load")])
sys.path.insert(0,str(A)); import istemci
END=datetime.datetime.strptime(sys.argv[1],"%Y-%m-%d %H:%M"); LOG=open('/tmp/nobet.log','a')
def log(*a): print(time.strftime('%H:%M:%S'),*a,file=LOG,flush=True)
def away():
    try:
        s=socket.socket(socket.AF_UNIX); s.settimeout(5); s.connect('/run/user/987/corridor-ses.sock'); s.sendall(b'{"op":"durum"}\n'); return json.loads(s.recv(4096)).get("uzakta") is True
    except Exception as e: log('GOZCU CEVAPSIZ',e); return False
S=json.load(open('/tmp/cumleler.json')); T=itertools.cycle([("Saat kaç?","Saat"),("Pil ne kadar?","Pil"),("Zorin açık mı? Tek cümle.","Zorin"),("12 çarpı 12 kaç eder?","144")]); V=itertools.cycle(range(len(S)))
while datetime.datetime.now()<END:
    q,w=next(T); t=time.time()
    try: r=istemci.ask(q,desktop='4',confirm=lambda *_:False); a=r.get('sonuc') or r.get('mesaj'); log('yazı','OK ' if w in str(a) else 'HATA',q,'->',repr(a)[:90],round(time.time()-t,1))
    except Exception as e: log('yazı HATA',q,repr(e))
    if away() and not rec():
        i=next(V); old=sh("pactl","get-default-source"); cfg=CFG.read_text() if CFG.exists() else None
        m1=sh("pactl","load-module","module-null-sink","sink_name=deneme_mik","rate=48000","channels=1"); m2=sh("pactl","load-module","module-null-sink","sink_name=deneme_ses","rate=48000")
        CFG.write_text(json.dumps({**(json.loads(cfg) if cfg else {}),"cihaz":"deneme_ses"}))
        try:
            sh("pactl","set-default-source","deneme_mik.monitor"); time.sleep(.5); n=last()[2]; stamp=time.time(); sh("gapplication","action","org.corridor.Home","talk")
            if not wait(rec,10): log('ses HATA mikrofon açılmadı',S[i])
            else:
                time.sleep(.7); subprocess.run(["paplay","--device=deneme_mik",f"/tmp/ses_{i}.wav"]); e=time.time(); ok=wait(lambda: TALK.exists() and TALK.stat().st_mtime>e and last()[1],45); spoke=wait(play,6)
                log('ses','OK ' if ok and spoke else 'HATA',S[i],'-> duydu',repr(str(last()[0]).split("\n")[-1])[:60],'cevap',repr(ok)[:80],round(time.time()-e,1)); wait(lambda: not play(),30); time.sleep(.6); rec() and sh("gapplication","action","org.corridor.Home","talk"); wait(lambda: not rec(),12) or log('HATA mikrofon açık kaldı')
        finally:
            sh("pactl","set-default-source",old); sh("pactl","unload-module",m1); sh("pactl","unload-module",m2); CFG.write_text(cfg) if cfg else CFG.unlink(missing_ok=True)
    mem=sh("ps","-o","rss=","-p",sh("systemctl","--user","show","-P","MainPID","corridor-asistan")); log('bellek MB',int(mem or 0)//1024,'gözcü',int(sh("ps","-o","rss=","-p",sh("systemctl","--user","show","-P","MainPID","corridor-ses")) or 0)//1024,'home',int(sh("ps","-o","rss=","-p",sh("systemctl","--user","show","-P","MainPID","corridor-freefall-home")) or 0)//1024)
    left=(END-datetime.datetime.now()).total_seconds(); time.sleep(max(0,min(600,left)))
log('bitti')
