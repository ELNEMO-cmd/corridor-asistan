import sys,time,subprocess,os,signal,threading; sys.path.insert(0,'/home/kullanici/.local/share/corridor-local/asistan'); import istemci
def sh(c): return subprocess.run(c,shell=True,capture_output=True,text=True).stdout.strip()
def ask(t,limit=200):
    s=time.time()
    try: r=istemci.ask(t,desktop='4',confirm=lambda *_:False)
    except Exception as e: r={'mesaj':repr(e)}
    return f"{(r.get('sonuc') or r.get('mesaj'))[:170]!r} ({time.time()-s:.1f} sn)"
pid=lambda n: sh(f"pgrep -f 'corridor-local/asistan/{n}' | head -1")
print('1 normal:',ask('Sadece "tamam" yaz.'))
p=pid('yerel_beyin.py'); os.kill(int(p),9); print('2 beyin öldürüldü:',ask('Sadece "tamam" yaz.'))
p=pid('masaustu_mcp.py'); os.kill(int(p),9); print('3 eller öldürüldü:',ask('Hangi pencereler açık? Kısaca.'))
p=pid('masaustu_mcp.py'); os.kill(int(p),signal.SIGSTOP); print('4 eller dondu (net komut):',ask('4. masaüstüne geç')); 
try: os.kill(int(p),signal.SIGCONT)
except OSError: pass
print('   sonra:',ask('4. masaüstüne geç'))
p=pid('yerel_beyin.py'); os.kill(int(p),signal.SIGSTOP); print('5 beyin dondu:',ask('Saat kaç?'))
try: os.kill(int(p),signal.SIGCONT)
except OSError: pass
print('   sonra:',ask('Saat kaç?'))
threading.Timer(1.2,lambda: sh('systemctl --user restart corridor-asistan')).start(); print('6 iş ortasında yeniden başladı:',ask('Bana dört cümlelik bir masal anlat.')); time.sleep(4); print('   sonra:',ask('Saat kaç?'))
ips=set(sh("getent ahosts api.example.com | awk '{print $1}'").split()); 
try:
    for i in ips: sh(f"sudo -n ip route add unreachable {i} 2>/dev/null || sudo -n ip -6 route add unreachable {i}")
    print('7 internet yok:',ask('Bana bir fıkra anlat.')); print('   net komut:',ask('4. masaüstüne geç'))
finally:
    for i in ips: sh(f"sudo -n ip route del unreachable {i} 2>/dev/null; sudo -n ip -6 route del unreachable {i} 2>/dev/null")
print('   geri geldi:',ask('Sadece "tamam" yaz.')); print(sh("ip route show type unreachable; ip -6 route show type unreachable | grep -v 'lo '"))
