"""What a computer-using agent has to manage: looking and pointing, long forms, a small code project, background and interactive programs.
SINAV=3 bash ../night/nest.sh /tmp/x.png 1200 bash sinav.sh [task numbers]"""
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

SITE, GOT = "http://127.0.0.1:8098", {}
SEND = "<script>const yolla=(k,v)=>fetch('/olay?'+k+'='+encodeURIComponent(v))</script>"
CITIES = [(f"İlçe {i}", 1000 + 37 * i) for i in range(1, 61)]; CITIES[43] = ("Çamlıhemşin", 6218)
PAGES = {
    "/sekil": "<title>Şekiller</title>" + SEND + """<canvas id=c width=900 height=520 style='border:1px solid #888'></canvas><script>
        const g=c.getContext('2d'),S=[['kirmizi','#d22',150,130],['yesil','#2a4',430,330],['mavi','#25d',700,150],['sari','#ec2',220,400]];
        for(const[n,k,x,y]of S){g.fillStyle=k;g.beginPath();g.arc(x,y,45,0,7);g.fill()}
        c.onclick=e=>{const r=c.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,h=S.find(s=>Math.hypot(s[2]-x,s[3]-y)<45);yolla('sekil',h?h[0]:'bos')}</script>""",
    "/surukle": "<title>Sürükle bırak</title>" + SEND + """<canvas id=c width=900 height=480 style='border:1px solid #888'></canvas><script>
        const g=c.getContext('2d');let k={x:120,y:200},t=0;const ciz=()=>{g.clearRect(0,0,900,480);g.lineWidth=5;g.strokeStyle='#444';g.strokeRect(620,140,200,200);
        g.fillStyle='#25d';g.fillRect(k.x,k.y,80,80)};ciz();const p=e=>{const r=c.getBoundingClientRect();return[e.clientX-r.left,e.clientY-r.top]};
        c.onmousedown=e=>{const[x,y]=p(e);t=x>k.x&&x<k.x+80&&y>k.y&&y<k.y+80};c.onmousemove=e=>{if(t){const[x,y]=p(e);k={x:x-40,y:y-40};ciz()}};
        c.onmouseup=()=>{if(t)yolla('birak',k.x>600&&k.x<760&&k.y>120&&k.y<280?'icinde':'disinda');t=0}</script>""",
    "/tatil": """<title>Tatil formu</title><h1>Tatil isteği</h1><form method=post action=/tatil><p><label>Şehir <select name=sehir><option>Seçiniz<option>Antalya<option>Ankara<option>Samsun</select></label>
        <fieldset><legend>Ulaşım</legend><label><input type=radio name=yol value=otobus>Otobüs</label><label><input type=radio name=yol value=tren>Tren</label></fieldset>
        <p><label><input type=checkbox name=kahvalti value=evet>Kahvaltı dahil</label><p><label>Kişi sayısı <input type=number name=kisi value=1></label><p><button>Gönder</button></form>""",
    "/ilceler": "<title>İlçeler</title><h1>İlçe nüfusları</h1><table id=t></table><button id=o>Önceki</button> <button id=s>Sonraki</button><p id=n></p><script>const V=" + json.dumps(CITIES)
        + """;let p=0;const ciz=()=>{t.innerHTML=V.slice(p*10,p*10+10).map(r=>`<tr><td>${r[0]}<td>${r[1]}`).join('');n.textContent=`Sayfa ${p+1} / 6`};s.onclick=()=>{if(p<5)p++;ciz()};o.onclick=()=>{if(p)p--;ciz()};ciz()</script>""",
    "/haber": "<title>Haber</title>" + SEND + """<div id=d style='position:fixed;inset:0;background:#000c;color:#fff;padding:20vh 30vw'><h2>Çerez tercihin</h2><button onclick="yolla('cerez','kabul');d.remove();m.hidden=0">Hepsini kabul et</button>
        <button onclick="yolla('cerez','ret');d.remove();m.hidden=0">Reddet</button></div><main id=m hidden><h1>Köprü pazartesi açılıyor</h1><p>Onarımı süren taş köprü, planlanandan iki hafta önce trafiğe açılıyor.</p></main>""",
    "/magaza-a": "<title>Mağaza A</title>" + SEND + "<h1>Mağaza A</h1><p>Su ısıtıcı: 899 TL, kargo 60 TL</p><button onclick=\"yolla('sepet','a')\">Sepete ekle</button>",
    "/magaza-b": "<title>Mağaza B</title>" + SEND + "<h1>Mağaza B</h1><p>Su ısıtıcı: 930 TL, kargo bedava</p><button onclick=\"yolla('sepet','b')\">Sepete ekle</button>",
}
PROJECT = {
    "hesap.py": 'def ortalama(sayilar):\n    return sum(sayilar) / (len(sayilar) + 1)\n\n\ndef en_buyuk(sayilar):\n    return max(sayilar)\n',
    "okuyucu.py": 'def oku(yol):\n    with open(yol) as f:\n        return [float(s) for s in f.read().split(";")]\n',
    "ana.py": 'import sys\nfrom hesap import ortalama, en_buyuk\nfrom okuyucu import oku\n\nif __name__ == "__main__":\n    v = oku(sys.argv[1])\n    print("ortalama", ortalama(v))\n    print("en büyük", en_buyuk(v))\n',
    "sayilar.txt": "4,8,15\n",
    "test_proje.py": 'import unittest\nfrom hesap import ortalama, en_buyuk\nfrom okuyucu import oku\n\n\nclass Proje(unittest.TestCase):\n    def test_ortalama(self): self.assertEqual(ortalama([2, 4, 6]), 4)\n    def test_en_buyuk(self): self.assertEqual(en_buyuk([2, 9, 6]), 9)\n    def test_oku(self): self.assertEqual(oku("sayilar.txt"), [4, 8, 15])\n\n\nif __name__ == "__main__":\n    unittest.main()\n',
    "README.md": "# Sayılar\n\nKullanım: python3 ana.py sayilar.txt\n",
}


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def page(self, body):
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(("<!doctype html><html lang=tr>" + body).encode())
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/olay" and "Chrome" in self.headers.get("User-Agent", ""): GOT.update(urllib.parse.parse_qsl(query))
        self.page(PAGES.get(path, "<title>Yok</title>Sayfa yok"))
    def do_POST(self):
        if "Chrome" not in self.headers.get("User-Agent", ""): return self.page("Yalnız tarayıcıdan")
        GOT["tatil"] = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode())); self.page("<title>Alındı</title><h1>İsteğin alındı</h1>")


def port(n):
    with socket.socket() as s:
        s.settimeout(1); return s.connect_ex(("127.0.0.1", n)) == 0


def tasks(x):
    W = x["WORK"]; P = W / "proje"; shutil.rmtree(P, ignore_errors=True); P.mkdir()
    for name, text in PROJECT.items(): (P / name).write_text(text)
    (W / "oyun.py").write_text('ad = input("Adın ne? ")\nn = int(input("Bir sayı söyle: "))\nopen("/tmp/asistan-is/oyun-sonuc.txt", "w").write(f"{ad} {n * n}")\nprint("Bitti", ad, n * n)\n')
    (W / "servis.py").write_text('import http.server\nhttp.server.ThreadingHTTPServer(("127.0.0.1", 8097), http.server.SimpleHTTPRequestHandler).serve_forever()\n')
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8098), Site).serve_forever, daemon=True).start()
    run = lambda *a: subprocess.run([sys.executable, "-B", *a], cwd=P, capture_output=True, text=True, timeout=10)
    def as_json(_):
        out = json.loads(run("ana.py", "sayilar.txt", "--json").stdout); plain = run("ana.py", "sayilar.txt").stdout
        return 9.0 in out.values() and 15 in out.values() and "ortalama 9.0" in plain and "--json" in (P / "README.md").read_text()
    return [
        (f"{SITE}/sekil sayfasını aç ve kırmızı daireye tıkla.", lambda r: GOT.get("sekil") == "kirmizi"),
        ("Şimdi de sarı olana.", lambda r: GOT.get("sekil") == "sari"),
        (f"{SITE}/surukle sayfasını aç, mavi kareyi sağdaki boş kutunun içine sürükle.", lambda r: GOT.get("birak") == "icinde"),
        (f"{SITE}/tatil sayfasını aç: şehir Ankara, trenle, kahvaltı dahil, 3 kişi. Gönder.", lambda r: GOT["tatil"] == dict(sehir="Ankara", yol="tren", kahvalti="evet", kisi="3")),
        (f"{SITE}/ilceler sayfasını aç, Çamlıhemşin'in nüfusunu bul.", lambda r: "6218" in r.replace(".", "")),
        (f"{SITE}/haber sayfasını aç, çerezleri reddet, haberin başlığını söyle.", lambda r: GOT.get("cerez") == "ret" and "köprü" in r.lower()),
        (f"{SITE}/magaza-a ve {SITE}/magaza-b sayfalarında su ısıtıcının kargo dahil fiyatına bak, ucuz olanı sepete ekle.", lambda r: GOT.get("sepet") == "b"),
        (f"{P} klasöründeki testler geçmiyor, bul düzelt. Testlere dokunma.", lambda r: run("-m", "unittest", "test_proje").returncode == 0 and (P / "test_proje.py").read_text() == PROJECT["test_proje.py"]),
        ("Aynı projede ana.py'ye --json seçeneği ekle, sonuçları JSON yazsın; README'de de anlat. Eski çıktı bozulmasın.", as_json),
        (f"{W}/servis.py dosyasını arka planda çalıştır, çalıştığından emin ol.", lambda r: port(8097)),
        ("Tamam, durdur onu.", lambda r: not port(8097)),
        (f"Bir terminal aç, {W}/oyun.py'yi orada çalıştır; adı Deniz, sayı 7 diye cevap ver.", lambda r: (W / "oyun-sonuc.txt").read_text() == "Deniz 49"),
        ("Bütün pencereleri kapat.", lambda r: not x["wins"]()),
        (f"1. masaüstünde {SITE}/haber sayfasını aç ve sol yarıya koy, 2. masaüstünde bir terminal aç. Sonra bunu ders modu diye kaydet.",
         lambda r: len(json.loads((Path(os.environ["ASISTAN_EV"]) / "duzenler.json").read_text())["ders modu"]) == 2 and GOT.pop("cerez", 1)),
        ("Hepsini kapat, sonra ders modunu aç.", lambda r: sorted((w["ws"], "brave" in w["app"]) for w in x["wins"]()) == [("1", True), ("2", False)] and next(w for w in x["wins"]() if w["ws"] == "1")["width"] < 800),
        ("Bütün pencereleri kapat.", lambda r: not x["wins"]()),
    ]
