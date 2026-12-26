# Hakemli satranç denemesi: python3 -m pip install --target /tmp/satlib chess
# SINAV_BETIK=$PWD/satranc_deneme/hakem.py bash ../night/nest.sh /tmp/x.png 565 bash sinav.sh 22
import sys,time,os,json,threading; sys.path[:0]=['/home/kullanici/.local/share/corridor-local/asistan','/tmp/satlib']
import istemci, yerel_beyin as y, chess
T=y.Tools(); B=chess.Board(); C=threading.Event(); S=time.time(); MAX=int(sys.argv[1]) if len(sys.argv)>1 else 20; bad=[]; seen=[0]; busy=threading.Lock()
V={1:1,2:3,3:3.2,4:5,5:9,6:0}
def val(b): return sum(V[p.piece_type]*(1 if p.color else -1) for p in b.piece_map().values())
def best():
    def score(m):
        B.push(m); s=99 if B.is_checkmate() else min([val(B) if not B.push(r) else 0 for r in []] or [min((lambda r:(B.push(r),val(B)-(99 if B.is_checkmate() else 0),B.pop())[1])(r) for r in B.legal_moves)] if any(B.legal_moves) else [0]); s+=.05*len(list(B.legal_moves))*-1; B.pop(); return s+(.3 if B.is_castling(m) else 0)
    return max((m for m in B.legal_moves if not m.promotion or m.promotion==chess.QUEEN),key=score)
def log(*a): print(f'[{time.time()-S:.0f}]',*a,flush=True)
def black():
    # what the assistant really dragged since last time; the last legal one counts
    done=None
    for l in open(os.environ['ASISTAN_IZ']).readlines()[seen[0]:]:
        d=json.loads(l); seen[0]+=1
        if d.get('tool')!='fare': continue
        g=json.loads(d['girdi'])
        if g.get('eylem')=='surukle' and g.get('hucre2'):
            u=g['hucre'].lower()+g['hucre2'].lower(); m=next((m for m in B.legal_moves if m.uci()[:4]==u),None)
            changed='Sayfada değişen' in d.get('sonuc','')
            if m and done is None and B.turn==chess.BLACK: done=B.san(m); B.push(m)
            else: bad.append((B.fullmove_number,u,'kurala aykırı ya da fazladan')); log('   GEÇERSİZ',u)
    return done
def me():
    with busy:
        if C.is_set(): return
        if B.turn==chess.BLACK:
            b=black(); log('   siyah:',b)
            if b is None: log('   hamle yok, bekleniyor'); return
        if B.is_game_over() or B.fullmove_number>MAX: log('BİTTİ',B.result(),B.fen()); C.set(); return
        m=best(); s=B.san(m); T.call('ekran',{}); r=T.call('fare',dict(eylem='surukle',hucre=chess.square_name(m.from_square),hucre2=chess.square_name(m.to_square)))[0]
        if m.promotion: time.sleep(.8); T.call('ekran',{}); T.call('fare',dict(eylem='tikla',hucre=chess.square_name(m.to_square)))
        B.push(m); log(f'{B.fullmove_number-(0 if B.turn==chess.BLACK else 1)}. {s}','tamam' if 'değişen' in r else 'SAYFA DEĞİŞMEDİ '+r[:80])
def prog(x):
    if x.startswith('Değişiklik bekleniyor') and ' sn' not in x: threading.Timer(1.2,me).start()
r=istemci.ask("Tarayıcıda chess.com/analysis tahtasını aç, benimle satranç oyna. Ben beyazım, sen siyahsın. Hamlemi tahtada yapacağım; sen bekle, gör, cevabını tahtada oyna. Oyun bitene kadar devam et.",desktop='1',cancel=C,progress=prog,confirm=lambda a,b,_:True,question=lambda q,_:(log('SORU',q),'evet')[1])
log({k:v for k,v in r.items() if k!='fis'}); g=chess.Board(); print('oyun:',chess.Board().variation_san(B.move_stack)); print('geçersiz denemeler',bad)
import base64; open('/tmp/sat_son.jpg','wb').write(base64.b64decode(T.call('ekran',{})[1][0]['data']))
