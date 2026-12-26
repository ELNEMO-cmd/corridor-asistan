import sys,time,threading,subprocess; sys.path[:0]=['/home/kullanici/.local/share/corridor-local/asistan']
import istemci, yerel_beyin as y
T=y.Tools(); S=time.time(); MOVES=[('d2','d3'),('h2','h3'),('f1','e2'),('e1','g1')]; state={'n':0,'wait':False}; C=threading.Event()
def log(*a): print(f'[{time.time()-S:.0f}]',*a,flush=True)
def demo(n):
    if state['n']!=n or not state['wait'] or C.is_set(): return
    if not MOVES: log('gösteri bitti'); C.set(); return
    a,b=MOVES.pop(0); r=T.call('ekran',{})[0]
    if '8x8 tahta' not in r: log('ekranda tahta yok, dokunmuyorum:',r[:200]); C.set(); return
    log('GÖSTERİ beyaz',a,b,T.call('fare',dict(eylem='surukle',hucre=a,hucre2=b))[0][:160].replace('\n',' '))
def prog(x):
    log(x[:120])
    if ' sn' in x[-8:]: return
    state['n']+=1; state['wait']=x.startswith('Değişiklik bekleniyor')
    if state['wait']: threading.Timer(float(sys.argv[1]),demo,(state['n'],)).start()
def ok(t,d,_):
    yes=any(w in t for w in ('Close','Reject','Reddet','Kapat','New','Ok')); log('ONAY',t[:90],'->',yes); return yes
r=istemci.ask("selam",desktop='3'); log('ısınma',r.get('sonuc'))
subprocess.run(['notify-send','--','Asistan','Satranç açılıyor. Beyaz sensin: hamleni tahtada yap, ben siyahla cevap veririm.'])
r=istemci.ask("Şu an önümde açık olan chess.com tahtasında benimle satranç oyna. Ben beyazım, sen siyahsın. Hamlemi tahtada yapacağım; sen bekle, gör, cevabını tahtada oyna. Böyle devam et.",desktop='4',cancel=C,progress=prog,confirm=ok,question=lambda q,_:(log('SORU',q),'evet')[1])
log(r)
