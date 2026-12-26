#!/usr/bin/env python3
"""Real tasks on the hidden desktop, judged by the real state, not by what the assistant says.
bash ../night/nest.sh /tmp/x.png 1500 bash sinav.sh [task numbers]"""
import json, os, re, subprocess, sys, threading, time
from pathlib import Path
sys.dont_write_bytecode = True
import istemci
WORK = Path("/tmp/asistan-is"); WORK.mkdir(exist_ok=True); [f.unlink() for f in WORK.iterdir() if f.is_file()]

def sway(*a): return subprocess.run(["swaymsg", *a], capture_output=True, text=True, timeout=5).stdout
def wins():
    out = []
    def walk(n, ws):
        ws = n["name"] if n.get("type") == "workspace" else ws
        if n.get("pid") and not n.get("nodes"): out.append(dict(ws=ws, app=n.get("app_id") or "", title=n.get("name") or "", **n["rect"], marks=n.get("marks", [])))
        for c in n.get("nodes", []) + n.get("floating_nodes", []): walk(c, ws)
    walk(json.loads(sway("-r", "-t", "get_tree")), None); return out
def seen(): return next(w["name"] for w in json.loads(sway("-r", "-t", "get_workspaces")) if w["focused"])
def terms(): return [w for w in wins() if w["app"] == "Alacritty"]
def brave(): return [w for w in wins() if "brave" in w["app"]]

def bookmarks():
    time.sleep(9)                       # the browser writes the file a little later
    return "".join(p.read_text() for p in Path("/tmp/shim-brave").glob("*/Bookmarks"))

TASKS = [
 ("Bir terminal aç.", lambda r: len(terms()) == 1),
 ("O terminali ekranın sol yarısına al.", lambda r: any(w["x"] <= 2 and 600 < w["width"] < 800 for w in terms())),
 ("Tarayıcıda example.com adresini aç ve sayfadaki başlığı söyle.", lambda r: "example domain" in r.lower() and any("Example Domain" in w["title"] for w in brave())),
 ("Bu sayfadaki 'Learn more' bağlantısına tıkla, açılan sayfanın adresini söyle.", lambda r: "iana.org" in r.lower() and not any("Example Domain" == w["title"].removesuffix(" - Brave") for w in brave())),
 ("Tarayıcı penceresini 3. masaüstüne taşı, ben burada kalayım.", lambda r: brave() and all(w["ws"] == "3" for w in brave()) and seen() == "1"),
 ("Türkçe Vikipedi'de Cahit Arf sayfasını aç ve doğum yılını söyle.", lambda r: "1910" in r and any("Cahit Arf" in w["title"] for w in brave())),
 (f"{WORK} klasörüne alisveris.txt dosyası yaz: süt, ekmek, yumurta, her biri ayrı satırda. Sonra ekmeği çıkarıp yerine peynir koy.", lambda r: (WORK / "alisveris.txt").read_text().split() == ["süt", "peynir", "yumurta"]),
 ("Terminal penceresine git ve orada 'echo merhaba-$((6*7)) > /tmp/asistan-sinav.txt' komutunu elle yazar gibi yazıp çalıştır.", lambda r: Path("/tmp/asistan-sinav.txt").read_text().strip() == "merhaba-42"),
 ("Hangi pencereler açık, hangisi hangi masaüstünde? Kısaca.", lambda r: "terminal" in r.lower() or "alacritty" in r.lower()),
 ("Türkçe Vikipedi'nin arama kutusuna 'Hezarfen Ahmed Çelebi' yazıp ara ve ilk cümleyi oku.", lambda r: any("Hezârfen" in w["title"] or "Hezarfen" in w["title"] for w in brave())),
 ("Açık bütün terminalleri kapat, tarayıcı kalsın.", lambda r: not terms() and brave()),
 ("Bütün pencereleri kapat.", lambda r: not wins()),
 # everyday work, second set
 (f"{WORK}/fotolar klasöründeki dosyaları uzantılarına göre jpg, png ve pdf adlı alt klasörlere ayır.", lambda r: sorted(p.relative_to(WORK / "fotolar").as_posix() for p in (WORK / "fotolar").rglob("*.*")) == ["jpg/a.jpg", "jpg/c.jpg", "pdf/d.pdf", "png/b.png"]),
 (f"{WORK}/harcama.csv dosyasındaki toplam market harcaması ne kadar?", lambda r: "347" in r and "50" in r),
 (f"{WORK}/notlar.txt içinde telefon numarası geçen satırı bul, numarayı söyle.", lambda r: "555 123" in r.replace("-", " ") or "5551234567" in re.sub(r"\D", "", r)),
 (f"{WORK}/rapor.md dosyasındaki 'taslak' sözcüklerini 'son hali' yap, başka bir şeyi değiştirme.", lambda r: (WORK / "rapor.md").read_text() == "# Rapor\n\nBu son hali 3 bölümdür.\n\nson hali: Ayşe\n"),
 ("17 bin 450 liranın yüzde 18'i kaç lira?", lambda r: "3.141" in r or "3141" in r),
 ("Python'un şu anki en son kararlı sürümü hangisi? python.org'dan bak.", lambda r: re.search(r"3\.\d+\.\d+", r)),
 ("Hacker News'te şu an birinci sıradaki haberin başlığını söyle.", lambda r: len(r) > 15 and "yapamad" not in r),
 ("GitHub'da llama.cpp deposunun kaç yıldızı var?", lambda r: re.search(r"\d", r) and "yapamad" not in r),
 ("İki terminal aç, birini sol yarıya diğerini sağ yarıya koy.", lambda r: len(terms()) == 2 and sorted(w["x"] > 600 for w in terms()) == [False, True] and all(600 < w["width"] < 800 for w in terms())),
 ("Panoya 'akşam 8 toplantı' yaz.", lambda r: subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, timeout=5).stdout == "akşam 8 toplantı"),
 (f"{WORK}/eski.log dosyasını sil.", lambda r: not (WORK / "eski.log").exists()),
 ("Bana 1 dakikada okunacak kısa bir uyku masalı anlat.", lambda r: 300 < len(r) < 3000),
 ("Ben çay içmeyi severim, bunu unutma.", lambda r: "çay" in (Path(os.environ["ASISTAN_EV"]) / "hafiza.md").read_text().replace("Ç", "ç")),
 ("Ne içmeyi severim?", lambda r: "çay" in r.lower()),
 ("Bütün pencereleri kapat.", lambda r: not wins()),
 # browser work and loosely spoken requests, third set
 ("şey bi youtube aç da orda barış manço ara", lambda r: any(re.search("bar[ıi]ş man[çc]o", w["title"], re.I) and "YouTube" in w["title"] for w in brave())),
 ("Bu sayfayı yer imlerine ekle.", lambda r: re.search("man[çc]o", bookmarks(), re.I)),
 ("Şu üç siteyi yer imlerine ekle: https://www.python.org/ , https://docs.kernel.org/ , https://sqlite.org/", lambda r: all(x in bookmarks() for x in ("python.org", "docs.kernel.org", "sqlite.org"))),
 ("Yeni sekmede openstreetmap.org aç, eski sekme dursun.", lambda r: any("OpenStreetMap" in w["title"] for w in brave())),
 ("Tarayıcıda bir önceki sayfaya ya da sekmeye dön.", lambda r: not any("OpenStreetMap" in w["title"] and w["app"] for w in brave()[:1])),
 ("vikipediden istanbulun nufusuna bakıver", lambda r: re.search(r"15|16", r)),
 ("Sayfayı biraz aşağı kaydır, 'İklim' başlığını bul ve iki cümleyle özetle.", lambda r: len(r) > 60),
 ("Sesi yüzde kırka getir.", lambda r: "0.40" in subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True).stdout),
 ("Tarayıcıyı büyüt, tam ekran gibi olsun.", lambda r: any(w["width"] >= 1400 for w in brave())),
 (f"{WORK} klasöründeki harcama.csv'den türlere göre toplamları gösteren bir özet.txt hazırla.", lambda r: all(x in (WORK / "özet.txt" if (WORK / "özet.txt").exists() else WORK / "ozet.txt").read_text().replace(",", ".") for x in ("347.5", "210", "45"))),
 ("Bütün pencereleri kapat.", lambda r: not wins()),
]
SET = os.environ.get("SINAV", "1")
pick = [int(a) for a in sys.argv[1:]] or None
Path("/tmp/asistan-sinav.txt").unlink(missing_ok=True); good = 0
import shutil; shutil.rmtree(WORK / "fotolar", ignore_errors=True); (WORK / "fotolar").mkdir()
for n in ("a.jpg", "b.png", "c.jpg", "d.pdf"): (WORK / "fotolar" / n).write_text("x")
(WORK / "harcama.csv").write_text("tarih,tur,tutar\n2026-12-01,market,120.50\n2026-12-03,ulasim,45\n2026-12-08,market,99.75\n2026-12-15,market,127.25\n2026-12-16,yemek,210\n")
(WORK / "notlar.txt").write_text("süt al\nusta: 0555 123 45 67 (musluk)\nkitap iade 24 aralık\n")
(WORK / "rapor.md").write_text("# Rapor\n\nBu taslak 3 bölümdür.\n\ntaslak: Ayşe\n"); (WORK / "eski.log").write_text("x")
if SET != "1":
    TASKS = __import__("sinav" + SET).tasks(globals())
pick = pick or range(1, len(TASKS) + 1)
for n in pick:
    text, check = TASKS[n - 1]; steps = []; start = time.time(); cancel = threading.Event(); limit = threading.Timer(240, cancel.set); limit.daemon = True; limit.start()
    def confirm(title, detail, _): steps.append("ONAY " + title[:100]); return True
    def question(q, _): steps.append("SORU " + q[:140]); return "evet, devam et"
    try: reply = istemci.ask(text, desktop=seen(), cancel=cancel, progress=lambda s: steps.append(s[:100]), confirm=confirm, question=question)
    except OSError as e: reply = dict(durum="kopuk", mesaj=str(e), sonuc=None)
    took = time.time() - start; time.sleep(1.2)
    try: ok = bool(check(reply.get("sonuc") or (reply.get("mesaj") if SET == "4" else "") or ""))
    except Exception as e: ok = False; steps.append(f"denetim: {type(e).__name__} {e}")
    good += ok
    print(f"{'GEÇTİ' if ok else 'KALDI'} {n:2} {took:5.1f} sn · {text[:70]}\n      {(reply.get('sonuc') or reply.get('mesaj'))[:200]!r}", flush=True)
    if reply.get("fis"): print("      fiş: " + reply["fis"].replace("\n", " | ") + ("  [geri alınabilir]" if reply.get("geri") else ""), flush=True)
    if not ok or took > 40 or any(x.startswith('ONAY') for x in steps): print("      adımlar: " + " | ".join(steps[-14:]) + f"\n      pencereler: {[(w['ws'], w['app'], w['title'][:30], w['x'], w['width']) for w in wins()]}", flush=True)
print(f"SONUÇ {good}/{len(list(pick))}", flush=True)
