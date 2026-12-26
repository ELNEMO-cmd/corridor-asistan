#!/usr/bin/env python3
"""Corridor masaüstü için satır tabanlı MCP sunucusu."""
import base64
from contextlib import ExitStack, chdir, suppress
from difflib import SequenceMatcher
import errno
import fcntl
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import signal
import struct
import subprocess as sp
import sys
import threading
import time
from types import SimpleNamespace
import unicodedata
from urllib.parse import urlsplit
import uuid

from ortak import Hata, keyboard_timeout, store, web_address

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "ref"))
import core
import home_tools
import pencere as wm


def integer(lo, hi):
    return dict(type="integer", minimum=lo, maximum=hi)


def string(limit, minimum=1):
    return dict(type="string", minLength=minimum, maxLength=limit)


def choice(values):
    return dict(type="string", enum=values.split())


ID = integer(1, 2**63 - 1)
DESK = integer(1, 999999)
PCT = integer(0, 100)
PIXEL = integer(0, 1499)
BOOL = dict(type="boolean")
REGION = dict(type="array", minItems=4, maxItems=4, items=integer(0, 65535),
              description="[x,y,genişlik,yükseklik] mantıksal birim, pencere içi veya ekranın sol üstünden.")
TOOLS = {}
NOTE = {}               # beside the answer: fis = what was seen to have happened, geri = the call that puts it back


def tool(name, description, required="", *, read=False, risk=False, **props):
    schema = dict(type="object", properties=props, required=required.split(), additionalProperties=False)
    TOOLS[name] = dict(name=name, description=description, inputSchema=schema,
                       annotations=dict(readOnlyHint=read, destructiveHint=risk))


tool("durum", "Açık pencereler ve kimlikleri, masaüstleri, sanal makineler, pil, disk, bellek, ses, saat: hepsini birden öğren.", read=True)
tool("ekran", "Görmek veya fareyi konumlamak için ekranı ya da gizli de olsa pencere içini al.",
     read=True, pencere=ID, bolge=REGION, isaret=dict(type="array", minItems=2, maxItems=2, items=PIXEL))
tool("fare", "Son ekran görüntüsündeki piksele (x,y) ya da düzenli bir alanın hücresine git veya tıkla. hucre: 'sütun,satır' (sol üst 1,1) ya da satranç karesi (e7; yalnız tahta 180° dönük çizilmişse ters=true, senin taşının rengi fark etmez). surukle: hucre2 hedef. Sürükleme x2,y2 ister. Kaydırmada artı aşağıdır.",
     "eylem", risk=True, eylem=choice("tikla cift sag orta surukle kaydir git"),
     x=PIXEL, y=PIXEL, x2=PIXEL, y2=PIXEL, miktar=integer(-800, 800), pencere=ID,
     izgara=dict(type="array", minItems=6, maxItems=6, items=integer(0, 1499),
                 description="Tahta, tablo, takvim gibi düzenli alan: [sol, üst, sağ, alt, sütun sayısı, satır sayısı], son görüntünün pikseli. x,y yerine hucre ile kullan."),
     hucre=string(8), hucre2=string(8), ters=BOOL)
tool("bekle", "Ekranda (ya da pencere/bolge içinde) bir şey değişene kadar bekle: rakibin hamlesi, indirme, yükleme. Değişince yeni görüntüyü verir.",
     read=True, sure=integer(1, 280), pencere=ID, bolge=REGION)
tool("klavye", "Hedefe metin (enter=true ise ardından Enter) ya da tek kısayol (ctrl+l gibi) gönder. Kimlik yoksa mevcut odağı koru.",
     risk=True, metin=string(16000), tuslar=string(64), pencere=ID, enter=BOOL, aynen=BOOL)
tool("pencere", "Kimliği (ya da tek olan başlığı; öndeki pencere için odak, kullanıcının işaret ettiği için secili) verilen pencereyi yönet. hepsini_kapat kimliksizdir, bütün pencereleri kapatır. Taşımada masaustu ver. Kapatma kaydedilmemiş işi silebilir.",
     "eylem", risk=True, eylem=choice("odakla kapat hepsini_kapat kucult buyut geri sol sag tasi"), id=dict(anyOf=[ID, string(200)]), masaustu=DESK)
tool("masaustu", "Numaralı masaüstüne veya home'a git. Yeni için boş numara otomatik seçilebilir.",
     "eylem", eylem=choice("git yeni"), numara=dict(anyOf=[DESK, choice("home")]))
tool("ac", "Uygulama adını, site adresini (https) veya mutlak dosya yolunu aç ve pencere kimliğini al.",
     "ne", ne=string(4096))
tool("sayfa", "Odaktaki Brave sayfasını oku (ara isteğe bağlı), oge tıkla (düğme, bağlantı, kutu, seçenek), alan içine yazi yaz (listede yazi = seçilecek değer) veya islem yap. Sonuç sayfadaki değişikliği de verir. yeni_sekme adres alabilir.",
     "eylem", risk=True, eylem=choice("oku tikla yaz islem"), ara=string(60, 2), oge=string(120),
     alan=string(120), yazi=string(1000), enter=BOOL, adres=string(2000),
     islem=choice("geri ileri yenile yer_imi yeni_sekme onceki_sekme sonraki_sekme"))
tool("arayuz", "Pencerenin erişilebilir öğelerini oku. Ad veya liste sıra numarasıyla bas ya da metin yaz.",
     "eylem pencere", risk=True, eylem=choice("oku bas yaz"), pencere=ID, ad=string(160), rol=string(64),
     sira=integer(1, 120), metin=string(16000, 0))
tool("pano", "Panodaki metni oku veya değiştir.", "eylem", risk=True, eylem=choice("oku yaz"), metin=string(1_000_000, 0))
tool("ses", "Çıkış sesini öğren veya düzeyini ve sessiz kipi ayarla. fark: şimdikine göre artır ya da azalt.", yuzde=PCT, fark=integer(-100, 100), sessiz=BOOL)
tool("parlaklik", "Ekran parlaklığını öğren ya da yüzde olarak ayarla. fark: şimdikine göre.", yuzde=PCT, fark=integer(-100, 100))
tool("bildirim", "Masaüstünde kısa bir bildirim göster.", "metin", metin=string(1000))
tool("kapi", "Sanal makine ekranları (Zorin, Windows). goster ya da ac: o ekrana geçer; kapalıysa açar, öbürü açıksa önce onu kapatır, hepsi tek adımda. kapat: durdurur.",
     "ad eylem", risk=True, ad=choice("zorin windows"), eylem=choice("durum ac goster kapat"))
tool("zorin", "Zorin sanal makinesinin İÇİNDE doğrudan çalış; ekrana geçmek gerekmez. ac: uygulama, dosya veya adres. oku: pencerenin öğeleri. "
     "bas: öğe adı ya da sırayla basılacak ad listesi. yaz: dolu belgeye ekler, yalnız tamamını değiştirme isteğinde degistir=true. komut: Zorin'de bash komutu. getir: Zorin'deki dosyayı (ne: yolu) bu laptopun Downloads klasörüne kopyalar; “buraya, laptopa, Corridor'a al/kopyala” budur. kapat: zorla=true uygulamayı sonlandırabilir, onay gerekir.",
     "eylem", risk=True, eylem=choice("durum ac oku bas yaz kapat komut getir"), ne=string(2000), pencere=string(200),
     oge=dict(anyOf=[string(120), dict(type="array", minItems=1, maxItems=60, items=string(60))]), alan=string(120), yazi=string(8000), enter=BOOL,
     komut=string(16000), sure=integer(1, 300), zorla=BOOL, degistir=BOOL)
tool("windows", "Windows sanal makinesinin İÇİNDE doğrudan çalış (açıksa; Zorin ile aynı anda açık olamaz). zorin aracıyla aynı eylemler; komut: PowerShell. "
     "Site açmak için adres çubuğuna yazma: ac, ne adres. Yazmak için: yaz, alan (alanın adı), yazi, enter. oku ara: uzun sayfada geçen yer. "
     "Oyun tahtası gibi öğe olarak okunamayan şeyler için kapi goster + ekran + fare kullan.",
     "eylem", risk=True, eylem=choice("durum ac oku bas yaz kapat komut"), ne=string(2000), pencere=string(200), ara=string(120),
     oge=dict(anyOf=[string(120), dict(type="array", minItems=1, maxItems=60, items=string(60))]), alan=string(120), yazi=string(8000), enter=BOOL,
     komut=string(8000), sure=integer(1, 300), zorla=BOOL)
tool("sunucu", "ev-sunucu'da (Linux; model ve eğitim işleri, madenci) bash komutu çalıştır. Ölçtüğün anı söyle; ulaşılamazsa eski değeri güncelmiş gibi verme.",
     "komut", risk=True, komut=string(16000), sure=integer(1, 300))
tool("duzen", "Açık pencereleri (uygulama, site, masaüstü, sol/sağ/büyük) bir adla kaydet ve sonra aynısını geri aç: 'ders modu', 'kaldığım yer'. "
     "Kendiliğinden bilinemeyen dosya ya da siteleri ekle ile, kullanıcının 'sırada şu var' notunu sonraki ile ver. ac, açık olanları kullanır, yalnız eksiği açar.",
     "eylem", eylem=choice("kaydet ac liste sil"), ad=string(60), sonraki=string(300), ekle=dict(type="array", minItems=1, maxItems=20, items=string(2000)))
tool("yap", "Öndeki pencerede birkaç adımlı işi HIZLI yap: öğeleri görür, kendi imleciyle basar, yazar, sonucu görene kadar sürdürür (arama, form doldurma, menü, ayar). kip goster: kendisi basmaz, "
     "kullanıcıya nereye basacağını ekranda adım adım gösterir ve her adımda onu bekler; 'nasıl yaparım' için bunu kullan. Uygulama ya da site açık değilse önce ac.",
     "amac", risk=True, amac=string(600, 4), kip=choice("yap goster"), yol=choice("api yerel"))
tool("tikla", "Öndeki pencerede adı verilen düğmeye, bağlantıya, sekmeye bas; kendi imleciyle, kullanıcının faresini almadan. Ad ekranda yazdığı gibi. Tek tıklama için en hızlı yol.",
     "oge", risk=True, oge=string(120))
tool("goster", "Ekrandaki bir yazıyı ya da düğmeyi işaretle, dokunma: 'nerede' sorusu, açıklarken gösterme, yanlış bulma. oge: ekranda yazan sözcükler. yanlis: kırmızı, duzeltme ile doğrusunu yanına yazar.",
     "oge", read=True, oge=string(200), metin=string(200), sekil=choice("daire kutu cizgi yanlis dogru"), duzeltme=string(40))
tool("kamera", "Seçilen kameradan diske kaydetmeden tek kare al.", "kaynak", read=True, kaynak=choice("laptop esp32"))


def valid(value, rule):
    if "anyOf" in rule:
        return any(valid(value, option) for option in rule["anyOf"])
    match rule["type"]:
        case "integer":
            return type(value) is int and rule["minimum"] <= value <= rule["maximum"]
        case "boolean":
            return type(value) is bool
        case "array":
            return (type(value) is list and rule["minItems"] <= len(value) <= rule["maxItems"]
                    and all(valid(v, rule["items"]) for v in value))
        case "string":
            return (isinstance(value, str) and not re.search(r"[\0\ud800-\udfff]", value)
                    and rule.get("minLength", 1) <= len(value) <= rule.get("maxLength", 100)
                    and ("enum" not in rule or value in rule["enum"]))


def validate(name, a):
    if not isinstance(name, str) or name not in TOOLS:
        raise Hata("Bilinmeyen araç. tools/list ile adları kontrol et.")
    spec = TOOLS[name]["inputSchema"]
    if not isinstance(a, dict):
        raise Hata("Araç girdisi bir JSON nesnesi olmalı.")
    props = spec["properties"]
    missing = set(spec["required"]) - a.keys()
    if name == "pencere" and a.get("eylem") != "hepsini_kapat" and "id" not in a:
        missing.add("id")
    if missing:
        raise Hata("Eksik alan: " + ", ".join(sorted(missing)) + (". Pencere kimliğini durum ile öğren." if missing & {"id", "pencere"} else ""))
    if name == "sayfa" and a["eylem"] in props["islem"]["enum"]:
        raise Hata(f"eylem=islem, islem={a['eylem']} olarak ver.")
    for k, v in a.items():
        if k not in props or not valid(v, props[k]):
            raise Hata(f"Geçersiz alan veya değer: {str(k)[:50]}. Araç şemasını kontrol et.")
    op = a.get("eylem")
    if name == "pencere" and op == "hepsini_kapat" and "id" in a:
        raise Hata("Tek pencere için kapat ve id ver. hepsini_kapat kimliksizdir.")
    if name == "klavye":
        if ("tuslar" in a) == ("metin" in a):
            raise Hata("Yalnız metin veya tuslar ver.")
        if "tuslar" in a:
            keys(a["tuslar"])
        elif not a.get("aynen") and re.fullmatch(r"(?:(?:ctrl|alt|shift|super)\+)+\w+|enter|return|escape|esc|tab|backspace|delete", a["metin"].strip(), re.I):
            raise Hata(f"{a['metin'].strip()} bir tuş: tuslar alanında ver. Bu sözcüğü gerçekten yazmak istiyorsan aynen=true ekle.")
    if name == "sayfa" and a.get("adres") and a.get("islem") != "yeni_sekme":
        raise Hata("adres yalnız islem=yeni_sekme ile verilir. Sayfayı kullanıcıya açmak için ac, yalnız okumak için web_oku kullan; öndeki sayfa için adres verme.")
    if name == "ekran" and "bolge" in a and min(a["bolge"][2:]) < 1:
        raise Hata("Bölge genişliği ve yüksekliği pozitif olmalı.")
    if name == "masaustu" and (op == "git" and "numara" not in a or op == "yeni" and a.get("numara") == "home"):
        raise Hata("Git için numara veya home, yeni için boş bir numara kullan.")
    if name == "arayuz" and op != "oku" and not ("ad" in a or "sira" in a):
        raise Hata("Önce arayüzü oku, ardından ad veya sira ver.")
    if name == "fare" and "izgara" in a:
        cells(a)
    elif name == "fare" and "hucre" in a:
        if a.get("eylem") == "surukle" and "hucre2" not in a:
            raise Hata("surukle için hucre2 de ver, örn. hucre e7, hucre2 e5.")
    elif name == "fare" and not {"x", "y"} <= a.keys():
        raise Hata("x ve y ver; tahta ya da tabloda izgara ve hucre ver.")
    if name == "fare" and a.get("miktar") == 0:
        raise Hata("Kaydırma miktarı sıfır olamaz.")
    variants = {
        "fare": {"surukle": ("", "x2 y2 hucre2") if "izgara" in a or "hucre" in a else ("x2 y2", ""), "kaydir": ("", "miktar")},
        "pencere": {"tasi": ("masaustu", "")},
        "duzen": {"kaydet": ("ad", "ekle"), "sil": ("ad", ""), "ac": ("ad", "")},
        "pano": {"yaz": ("metin", "")},
        "sayfa": {"oku": ("", "ara"), "tikla": ("oge", ""), "yaz": ("alan yazi", "enter"), "islem": ("islem", "adres")},
        "arayuz": {"yaz": ("metin", "")},
        "zorin": {"ac": ("ne", ""), "oku": ("", "pencere"), "bas": ("oge", "pencere"), "yaz": ("yazi", "alan pencere enter"), "kapat": ("", "pencere zorla"), "komut": ("komut", "sure")},
    }
    variants["windows"] = {**variants["zorin"], "oku": ("", "pencere ara")}
    variants["zorin"]["getir"] = ("ne", "")
    variants["zorin"]["yaz"] = ("yazi", "alan pencere enter degistir")
    if name in variants:
        cases = variants[name]
        controlled = {k for pair in cases.values() for group in pair for k in group.split()}
        required, optional = cases.get(op, ("", ""))
        if not set(required.split()) <= controlled & a.keys() <= set(required.split() + optional.split()):
            raise Hata(f"{op} için ek alanlar: {required or 'yok'}" + (f" (isteğe bağlı: {optional})" if optional else ""))


# Oturum ve Sway
def wayland(runtime, sock):
    match = re.search(r"\.(\d+)\.sock$", sock)
    if match:
        fds = Path("/proc") / match[1] / "fd"
        sockets = set()
        for fd in fds.glob("*"):
            with suppress(OSError):
                sockets.add(os.readlink(fd))
        for line in Path("/proc/net/unix").read_text().splitlines():
            fields = line.split(maxsplit=7)
            if len(fields) == 8 and f"socket:[{fields[6]}]" in sockets:
                path = Path(fields[7])
                if path.parent == runtime and path.match("wayland-*") and path.is_socket():
                    return path.name
    raise Hata("Wayland ekranı bulunamadı. WAYLAND_DISPLAY ayarını kontrol et.")


def session():
    env = os.environ
    runtime = Path("/run/user") / str(os.getuid())
    if not env.get("SWAYSOCK"):
        alive = []
        for path in sorted(runtime.glob("sway-ipc.*.sock")):
            env["SWAYSOCK"] = str(path)
            with suppress(core.CoreError, OSError):
                spaces = core._ask(1)
                alive.append(str(path))
                if any(ws["name"] == "ultra" for ws in spaces):
                    break
        else:                                               # an empty home screen has no workspace of its own: one living session is the one
            if len(alive) == 1:
                env["SWAYSOCK"] = alive[0]
        if not alive or len(alive) > 1 and env["SWAYSOCK"] == str(path) and not any(ws["name"] == "ultra" for ws in spaces):
            env.pop("SWAYSOCK", None)
            raise Hata("Kiosk oturumu bulunamadı. SWAYSOCK ayarını kontrol et.")
    env.setdefault("XDG_RUNTIME_DIR", str(runtime))
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    if not env.get("WAYLAND_DISPLAY"):
        env["WAYLAND_DISPLAY"] = wayland(runtime, env["SWAYSOCK"])


def command(*args, data=None, timeout=5):
    try:
        return sp.run(args, input=data, stdin=None if data is not None else sp.DEVNULL,
                      stdout=sp.PIPE if data is None else sp.DEVNULL, stderr=sp.DEVNULL,
                      check=True, timeout=timeout).stdout
    except FileNotFoundError:
        raise Hata(f"{args[0]} bulunamadı.") from None
    except sp.CalledProcessError:
        raise Hata(f"{args[0]} başarısız oldu. Hedefi ve oturumu kontrol et.") from None


def identities(n):
    props = n.get("window_properties") or {}
    return [s for s in (n.get("app_id"), props.get("class"), props.get("instance")) if s]


def protected(n):
    return any(s.casefold() in wm.SKIP for s in identities(n))


def windows(tree=None):
    def walk(n, ws=""):
        if n.get("type") == "workspace":
            ws = n["name"]
        if n.get("type") in ("con", "floating_con") and (core._is_window(n) or identities(n) or n.get("window")):
            yield n["id"], (ws, n)
        for child in n.get("nodes", []) + n.get("floating_nodes", []):
            yield from walk(child, ws)
    return dict(walk(core._ask(4) if tree is None else tree))


def lookup(cid):
    if entry := windows().get(cid):
        return entry
    raise Hata("Pencere bulunamadı. durum ile kimliği kontrol et.")


def titled(name):
    """A window named by its title or app instead of its number, when only one fits."""
    if not fold(name):
        raise Hata("Pencere başlığı veya durum ile öğrendiğin id değerini ver.")
    names = lambda n: [n.get("name") or "", *identities(n)]
    all_ = windows()
    hits = ([cid for cid, (_, n) in all_.items() if any(fold(v) == fold(name) for v in names(n))]
            or [cid for cid, (_, n) in all_.items() if fold(name) and any(fold(name) in fold(v) for v in names(n))])
    if len(hits) == 1:
        return hits[0], all_[hits[0]]
    raise Hata("Bu ada uyan " + (f"birden çok pencere var, id ver: {', '.join(map(str, hits[:8]))}." if hits else "pencere yok. durum ile kimliği öğren."))


def focused():
    for ws, n in windows().values():
        if n.get("focused"):
            return n
    raise Hata("Odakta bir pencere yok. Önce pencereyi odakla.")


def check_focus(cid):
    n = focused()
    if n["id"] != cid or n.get("visible") is False:
        raise Hata("Odak değişti. Hedef pencereyi kontrol et ve yeniden dene.")
    return n


def wait_for(check, error, seconds=2):
    end = time.monotonic() + seconds
    while True:
        if result := check():
            return result
        if time.monotonic() >= end:
            raise Hata(error)
        time.sleep(.06)


def switch(target):
    if target == "ultra":
        core._run("workspace --no-auto-back-and-forth ultra", "mode default")
    else:
        core.go(int(target))
    wait_for(lambda: any(w["name"] == target and w["focused"] for w in core._ask(1)),
             "Masaüstü değişmedi. durum ile kontrol et.")


def focus(cid):
    ws, n = lookup(cid)
    mini = wm.minimized(n)
    if mini:
        if protected(n) or ws != "__i3_scratch" or not core.NUMBER.fullmatch(mini):
            raise Hata("Küçültülen pencerenin masaüstü doğrulanamadı.")
        mark = f"_mini_{cid}_{mini}"
        core._run(f'[con_id={cid} con_mark="^{mark}$"] move --no-auto-back-and-forth '
                  f'container to workspace number {mini}, unmark {mark}')
        ws, n = lookup(cid)
        if ws != mini or wm.minimized(n):
            raise Hata("Küçültülen pencere geri getirilemedi.")
    if not n.get("focused") or n.get("visible") is False:
        if ws == "ultra" or core.NUMBER.fullmatch(ws):
            switch(ws)
        core._run(f"[con_id={cid}] focus")
        time.sleep(.09)
    return check_focus(cid)


def desktop(a):
    spaces = core._ask(1)
    used = {w["name"] for w in spaces}
    target = str(a.get("numara", ""))
    before = next((w["name"] for w in spaces if w.get("focused")), "")
    if a["eylem"] == "yeni":
        used.update(wm.minimized(n) for _, n in windows().values())
        if target in used:
            raise Hata("Masaüstü dolu. Başka numara seç veya numarayı boş bırak.")
        target = target or next(str(i) for i in range(1, len(used) + 2) if str(i) not in used)
    elif target == "home":
        target = "ultra"
    switch(target)
    wait_for(lambda: any(w["name"] == target and w.get("focused") for w in core._ask(1)), "Masaüstü değişmedi.")
    NOTE["fis"] = "Ana ekran görünüyor" if target == "ultra" else f"{target}. masaüstü görünüyor"
    if before != target and (before == "ultra" or core.NUMBER.fullmatch(before)):
        NOTE["geri"] = ["masaustu", dict(eylem="git", numara="home" if before == "ultra" else int(before))]
    return "Masaüstü " + ("Home" if target == "ultra" else target)


BINDINGS = {"kucult": ("h", "min"), "buyut": ("up", "max"), "geri": ("down", "restore"),
            "sol": ("left", "left"), "sag": ("right", "right")}


def close_all():
    lines = []
    for cid, (ws, n) in list(windows().items()):
        if protected(n):
            continue
        title = (n.get("name") or str(cid))[:50]
        try:
            window_action(dict(id=cid, eylem="kapat"))
            lines.append(f"kapandı: {title}")
        except Hata as error:
            lines.append(f"KAPANMADI: {cid} {title}: {error}")
    if any(line.startswith("KAPANMADI") for line in lines):
        raise Hata("Bazı pencereler kapanmadı. durum ile kontrol et.\n" + "\n".join(lines))
    NOTE.clear()
    NOTE["fis"] = f"{len(lines)} pencere kapandı, açık pencere kalmadı" if lines else "Açık pencere yoktu"
    return "\n".join(lines) or "Açık pencere yoktu."


CHOICE = "SEÇİLİ"        # the mark set by Ctrl+Super+B or Ctrl+Super+click (dock/apply.sh)


def chosen():
    """The window the user pointed at, or None."""
    return next((cid for cid, (_, n) in windows().items() if CHOICE in n.get("marks", [])), None)


def window_action(a):
    if a["eylem"] == "hepsini_kapat":
        return close_all()
    cid, op = a["id"], a["eylem"]
    if isinstance(cid, str) and fold(cid) in ("secili", "odak"):
        cid = chosen() if fold(cid) == "secili" else focused()["id"]
        if not cid:
            raise Hata("İşaretli bir pencere bulamadım.")
        ws, n = lookup(cid)
        if protected(n):
            raise Hata("Önde bir uygulama penceresi yok; ana ekran ya da sanal makine önde. Önce pencerenin olduğu masaüstüne geç.")
    elif isinstance(cid, str):
        cid, (ws, n) = titled(cid)
    else:
        ws, n = lookup(cid)
    NOTE["hedef"] = f"{(identities(n) or ['?'])[0]} · “{(n.get('name') or '')[:60]}” (kimlik {cid}, {ws}. masaüstü)"
    if protected(n) and op != "odakla":
        raise Hata("Home ve kapı pencereleri korunuyor. Yalnız odaklanabilir.")
    mini = wm.minimized(n)
    title, mode = (n.get("name") or identities(n)[0])[:60], {"left": "sol", "right": "sag", "max": "buyut"}.get(wm.saved(n)[1])
    back = {"kucult": "geri", "tasi": "tasi", "geri": "kucult" if mini else mode}.get(op, mode or "geri")
    if op not in ("kapat", "odakla") and back and not (op == mode or op == "kucult" and mini):
        NOTE["geri"] = ["pencere", dict(id=cid, eylem=back, **({"masaustu": int(ws)} if op == "tasi" and core.NUMBER.fullmatch(ws) else {}))]
    NOTE["fis"] = {"kapat": f"“{title}” kapandı, artık listede yok", "tasi": f"“{title}” {a.get('masaustu')}. masaüstünde görüldü", "kucult": f"“{title}” küçültüldü",
                   "buyut": f"“{title}” büyütüldü", "sol": f"“{title}” sol yarıda görüldü", "sag": f"“{title}” sağ yarıda görüldü", "geri": f"“{title}” eski yerinde", "odakla": f"“{title}” öne alındı"}[op]
    if op == "kapat":
        core._run(f"[con_id={cid}] kill")
        gone = lambda: cid not in windows()
        try:
            wait_for(gone, "", 1.2)
        except Hata:
            many_tabs(n)
            wait_for(gone, "Pencere hâlâ açık. Kaydetme iletişim kutusunu kontrol et.", 3)
    elif op == "tasi":
        if not core.NUMBER.fullmatch(ws) or mini:
            raise Hata("Önce pencereyi numaralı masaüstüne geri getir.")
        core.move_window(cid, int(ws), a["masaustu"])
        wait_for(lambda: lookup(cid)[0] == str(a["masaustu"]), "Hedef masaüstü doğrulanamadı.")
    elif op == "kucult" and mini:
        return f"{cid} zaten küçültülmüş."
    elif op == "odakla" or op == "geri" and mini:
        focus(cid)
    else:
        import freefall_keyboard
        focus(cid)
        # Yönetici tick değil binding olayı dinliyor. Odak güncellemesini bekle.
        time.sleep(.09)
        tree = core._ask(4)
        ws, n = windows(tree).get(cid, ("", {}))
        item = dict(wm.windows(tree)).get((ws, cid))
        if not item or core._ask(12)["name"] != "default":
            raise Hata("Pencere yöneticisi hazır değil. Numaralı masaüstüne dön.")
        key, action = BINDINGS[op]
        original = wm.saved(n)[2]
        check_focus(cid)
        freefall_keyboard.press(["cmd", key])

        def done():
            now = core._ask(4)
            if action == "min":
                space, node = windows(now).get(cid, ("", {}))
                return space == "__i3_scratch" and wm.minimized(node) == ws
            current = dict(wm.windows(now)).get((ws, cid))
            if not current:
                return False
            node, floating, area = current
            mode = wm.saved(node)[1]
            if node.get("fullscreen_mode"):
                return False
            if action == "restore":
                if mode or not original:
                    return not mode
                target = wm.roomy(area, original)
            else:
                if mode != action or not floating:
                    return False
                target = wm.place(area, action)
            return all(abs(x-y) <= 3 for x, y in zip(wm.rect(node), target))

        wait_for(done, "Yerleşim doğrulanamadı. Home panelini kapatıp durum ile kontrol et.", 2.5)
    return f"Pencere {cid} · {op} tamamlandı."


# Görüntü ve giriş
def pixbuf():
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    return GdkPixbuf


def rgb(data, w, h):
    from gi.repository import GLib
    g = pixbuf()
    if len(data) != w*h*3:
        raise Hata("Eksik görüntü verisi.")
    return g.Pixbuf.new_from_bytes(GLib.Bytes.new(data), g.Colorspace.RGB, False, 8, w, h, w*3)


def jpeg(buf):
    ok, data = buf.save_to_bufferv("jpeg", ["quality"], ["80"])
    if not ok:
        raise Hata("JPEG oluşturulamadı.")
    return bytes(data)


def text(msg):
    return dict(type="text", text=msg)


def image(data, msg):
    if not isinstance(data, bytes) or not data.startswith(b"\xff\xd8") or b"\xff\xd9" not in data:
        raise Hata("Geçerli JPEG karesi alınamadı.")
    return [text(msg), dict(type="image", mimeType="image/jpeg", data=base64.b64encode(data).decode("ascii"))]


def client_rect(n):
    # Sway rect başlığın altında başlar. window_rect onun içindeki istemci alanıdır.
    x, y, w, h = wm.rect(n)
    bar = (n.get("deco_rect") or {}).get("height", 0)
    r = n.get("window_rect") or {}
    return [x+r.get("x", 0), y+bar+r.get("y", 0), r.get("width") or w, r.get("height") or h-bar]


def outputs():
    active = {o["name"]: [o["rect"][k] for k in ("x", "y", "width", "height")] +
              [o.get("scale", 1), o.get("transform"), o.get("current_workspace")]
              for o in core._ask(3) if o.get("active")}
    if not active:
        raise Hata("Etkin ekran bulunamadı.")
    return active


def bounds(layout):
    rects = layout.values()
    x, y = min(r[0] for r in rects), min(r[1] for r in rects)
    return [x, y, max(r[0]+r[2] for r in rects)-x, max(r[1]+r[3] for r in rects)-y]


def cross(buf, x, y):
    """Shows where the last click went, so that a near miss can be seen and put right."""
    w, h = buf.get_width(), buf.get_height()
    for color, grow in ((0xffffffff, 1), (0xff0000ff, 0)):
        for left, top, dx, dy in ((x-18, y-1, 12, 3), (x+7, y-1, 12, 3), (x-1, y-18, 3, 12), (x-1, y+7, 3, 12)):
            x1, y1 = max(0, left-grow), max(0, top-grow)
            x2, y2 = min(w, left+dx+grow), min(h, top+dy+grow)
            if x2 > x1 and y2 > y1:
                buf.new_subpixbuf(x1, y1, x2-x1, y2-y1).fill(color)


def find_board(buf):
    """Plain boards first; drawn ones (stone, wood) need a wider idea of "the same colour"."""
    return board_in(buf, 60) or board_in(buf, 80) or board_in(buf, 120)


def board_in(buf, same):
    """[left, top, right, bottom, 8, 8] of a chequered 8x8 board in the picture, or None.

    In a line of pixels that no piece touches, a board is eight equal stretches in two colours by turns. Such lines exist at the edges of
    every rank and file, however full the board is. Rows give left and right, columns top and bottom; the marked squares of the last
    move spoil two ranks and two files at most."""
    w, h, stride, n, data = buf.get_width(), buf.get_height(), buf.get_rowstride(), buf.get_n_channels(), buf.get_pixels()

    def lines(length, count, pixel):
        """(start, size) of eight stretches, found in at least six lines."""
        near = lambda a, b: abs(a[0]-b[0]) + abs(a[1]-b[1]) + abs(a[2]-b[2]) < same
        found = {}
        for k in range(0, count, 3):
            runs, start, last = [], 0, pixel(0, k)
            for i in range(2, length, 2):
                now = pixel(i, k)
                if not near(now, last):
                    runs.append((start, i, last))
                    start, last = i, now
            runs.append((start, length, last))
            # Soft edges and picture noise make short stretches of their own: give them to their neighbours.
            solid = []
            for a, b, color in runs:
                if b - a < 8:
                    continue
                if solid and near(solid[-1][2], color):
                    solid[-1] = (solid[-1][0], b, solid[-1][2])
                else:
                    if solid:
                        middle = (solid[-1][1] + a) / 2
                        solid[-1], a = (solid[-1][0], middle, solid[-1][2]), middle
                    solid.append((a, b, color))
            for i in range(len(solid) - 7):
                eight = solid[i:i+8]
                # What lies beside the board may have the colour of its first or last square: the six inner stretches give the measure.
                size = (eight[6][1] - eight[1][0]) / 6
                if (18 <= size <= 160 and all(abs(r[1]-r[0]-size) <= 3 for r in eight[1:7]) and not near(eight[0][2], eight[1][2])
                        and all(near(r[2], eight[j % 2][2]) for j, r in enumerate(eight)) and min(eight[0][1]-eight[0][0], eight[7][1]-eight[7][0]) >= size-3):
                    found.setdefault((round((eight[1][0]-size) / 6), round(size / 3)), []).append((eight[1][0]-size, size))
        best = max(found.values(), key=len, default=[])
        return (sum(b[0] for b in best) / len(best), sum(b[1] for b in best) / len(best)) if len(best) >= 6 else None
    across = lines(w, h, lambda x, y: data[y*stride + x*n:y*stride + x*n + 3])
    down = across and lines(h, w, lambda y, x: data[y*stride + x*n:y*stride + x*n + 3])
    if not down or abs(across[1] - down[1]) > 2:
        return None
    (left, size), (top, high) = across, down
    return [max(0, round(left)), max(0, round(top)), min(1499, round(left + 8*size)), min(1499, round(top + 8*high)), 8, 8]


def occupied(buf, grid):
    """What stands where on a board of 8x8, read from the pixels: a model that guesses it from the picture takes pieces from empty cells."""
    left, top, right, bottom = grid[:4]
    w, h, stride, n, data = (right-left)/8, (bottom-top)/8, buf.get_rowstride(), buf.get_n_channels(), buf.get_pixels()
    found = {"açık": [], "koyu": []}
    for row in range(8):
        for column in range(8):
            xs = range(round(left+(column+.1)*w), round(left+(column+.9)*w), 2)
            kind = piece_in([data[y*stride+x*n:y*stride+x*n+3] for y in range(round(top+(row+.1)*h), round(top+(row+.9)*h), 2) for x in xs])
            if kind:
                found[kind].append(f"{chr(97+column)}{8-row}")
    return found


def told_cells(found):
    """Both ways round: which corner is a1 cannot be seen from the pixels, but the page or the picture says it."""
    if not found:
        return ""
    turn = lambda n: f"{chr(201 - ord(n[0]))}{9 - int(n[1])}"
    names = lambda way: "; ".join(f"{kind} renkli {' '.join(way(n) for n in found[kind]) or 'yok'}" for kind in ("açık", "koyu"))
    return (f"DOLU HÜCRELER (pikselden okundu, öbürleri BOŞ). a1 sol alttaysa: {names(lambda n: n)}. "
            f"a1 sağ üstteyse (dönük tahta, ters=true ver): {names(turn)}. Sayfanın yazdığı konuma uyan hangisiyse o adları kullan.")


def crop_jpeg(raw, size, region, mark=None, seen=None):
    header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
    if not header:
        raise Hata("grim görüntüsü okunamadı.")
    w, h = map(int, header.groups())
    buf = rgb(raw[header.end():], w, h)
    x, y, dx, dy = region
    sx, sy = w / size[0], h / size[1]
    left, top = round(x*sx), round(y*sy)
    width, height = round((x+dx)*sx)-left, round((y+dy)*sy)-top
    if min(width, height) < 1:
        raise Hata("Daha geniş bir bölge seç.")
    buf = buf.new_subpixbuf(left, top, width, height)
    factor = min(1, 1500 / max(width, height))
    if factor < 1:
        width, height = max(1, round(width*factor)), max(1, round(height*factor))
        buf = buf.scale_simple(width, height, pixbuf().InterpType.BILINEAR)
    if seen is not None:
        seen["izgara"] = find_board(buf)
        seen["dolu"] = occupied(buf, seen["izgara"]) if seen["izgara"] else None
    if mark:
        buf = buf.copy()
        cross(buf, *mark)
    return jpeg(buf), [width, height]


def window_shot(token, rect, scale):
    """One window as (width, height, pixels) at so many pixels for each logical one, without the shadow that some programs draw around themselves."""
    raw = command("grim", "-T", token, "-s", str(scale), "-t", "ppm", "-", timeout=8)
    header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
    if not header:
        raise Hata("grim görüntüsü okunamadı.")
    across, down, at = int(header[1]), int(header[2]), header.end()
    wide, high = round(rect[2]*scale), round(rect[3]*scale)
    if not (0 < across-wide <= 90*scale and 0 <= down-high <= 110*scale):
        return across, down, raw[at:]
    left, top = (across-wide)//2, min(round(10*scale), (down-high)//2)
    return wide, high, b"".join(raw[at+((top+row)*across+left)*3:at+((top+row)*across+left+wide)*3] for row in range(high))


def capture(a, frame):
    cid = a.get("pencere")
    options = []
    if cid:
        _, n = lookup(cid)
        token = n.get("foreign_toplevel_identifier")
        if not token:
            raise Hata("Pencere görüntü kimliği yok. Görünür yapıp tüm ekranı al.")
        options = ["-T", token]
        rect = client_rect(n)
        origin = f"{cid} pencere içi"
        frame["token"] = token
    else:
        frame["layout"] = outputs()
        rect = bounds(frame["layout"])
        origin = "tüm ekran"
    region = a.get("bolge", [0, 0, *rect[2:]])
    x, y, w, h = region
    if min(w, h) <= 0 or x+w > rect[2] or y+h > rect[3]:
        raise Hata(f"Bölge {rect[2]}×{rect[3]} mantıksal alanının içinde olmalı.")
    if cid:
        scale = 1
        with suppress(Hata, core.CoreError):
            scale = next((s for i, j, k, l, s, *_ in outputs().values() if i <= rect[0] < i+k and j <= rect[1] < j+l), 1) or 1
        wide, high, body = window_shot(token, rect, scale)
        raw = b"P6 %d %d 255\n" % (wide, high) + body
    else:
        raw = command("grim", *options, "-t", "ppm", "-", timeout=8)
    data, pixels = crop_jpeg(raw, rect[2:], region, a.get("isaret"), frame)
    frame.update(cid=cid, rect=rect, region=region, pixels=pixels, sock=os.environ["SWAYSOCK"])
    return image(data, f"{pixels[0]}×{pixels[1]} px · {origin}, mantıksal bölge {region}. "
                 "Fare için bu görüntünün sol üstü (0,0), birim piksel." + (" Kırmızı artı son tıkladığın yer." if a.get("isaret") else "")
                 + (" Görüntüde 8x8 tahta bulundu: kareye tıklamak ya da taş sürüklemek için x,y verme, yalnız hucre ver (örn. surukle, hucre e7, hucre2 e5)." if frame.get("izgara") else "")
                 + (" " + full if (full := told_cells(frame.pop("dolu", None))) else ""))


def cells(a):
    """x,y (and x2,y2) of the cells named in a regular field. Arithmetic is not left to the model's eye."""
    left, top, right, bottom, columns, rows = a["izgara"]
    if right - left < columns or bottom - top < rows or min(columns, rows) < 1:
        raise Hata("izgara: [sol, üst, sağ, alt, sütun, satır]; sağ soldan, alt üstten büyük olmalı.")
    out = dict(a)
    for key, names in (("hucre", ("x", "y")), ("hucre2", ("x2", "y2"))):
        if key not in a:
            if key == "hucre" or a["eylem"] == "surukle":
                raise Hata(f"{key} ver, örn. \"3,2\" ya da satrançta \"e4\".")
            continue
        said = a[key].strip().lower()
        if (m := re.fullmatch(r"([a-h])([1-8])", said)) and columns == rows == 8:
            column, row = ord(m[1]) - 96, 9 - int(m[2])
            if a.get("ters"):
                column, row = 9 - column, 9 - row
        elif m := re.fullmatch(r"(\d{1,3})\s*[,;x]\s*(\d{1,3})", said):
            column, row = int(m[1]), int(m[2])
        else:
            raise Hata(f"{key} anlaşılmadı: \"3,2\" (sütun,satır) ya da 8x8 tahtada \"e4\".")
        if not (1 <= column <= columns and 1 <= row <= rows):
            raise Hata(f"{key} alanın dışında.")
        out[names[0]] = round(left + (column - .5) * (right - left) / columns)
        out[names[1]] = round(top + (row - .5) * (bottom - top) / rows)
    return out


def page_now():
    """The page in the front Brave window, to say afterwards what a click changed. None for other programs."""
    with suppress(Exception):
        import home_browser as browser
        n = focused()
        if any(fold(v) in ("brave", "bravebrowser", "combravebrowser") for v in identities(n)):
            at = browser.connect()
            return browser.collect(at, accessible_root(at, n))
    return None


def rough(cid):
    """The window (or the screen) small, as pixels: enough to see that something happened. The window alone has no clock and no card of ours in it."""
    options = ["-T", lookup(cid)[1]["foreign_toplevel_identifier"]] if cid else []
    raw = command("grim", *options, "-s", ".25", "-t", "ppm", "-", timeout=8)
    data = raw[re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw).end():]
    return [data[i:i+3] for i in range(0, len(data)-2, 3)]


def wait_change(a, frame):
    """Until the words of the page, or a real part of the picture, differ from the first look and have settled again."""
    look = {k: a[k] for k in ("pencere", "bolge") if k in a}
    if not look:
        with suppress(Hata, core.CoreError, OSError, KeyError):
            n = focused()
            if n.get("foreign_toplevel_identifier"):
                look = {"pencere": n["id"]}
    small = (lambda: capture(look, {})[1]["data"]) if "bolge" in look else lambda: rough(look.get("pencere"))
    differ = (lambda one, two: float(one != two)) if "bolge" in look else changed_share
    first, end, before = small(), time.monotonic() + a.get("sure", 120), page_now()
    while time.monotonic() < end:
        time.sleep(.6)
        now = small()
        if now == first:
            continue
        page = page_now()
        if not (before and page and page["text"] != before["text"]):
            # The words are the same or unknown. A blinking cursor is too small, a film or an advertisement never stands still.
            if differ(first, now) < (.002 if before and page else .0003):
                continue
            time.sleep(.7)
            if differ(now, small()) > .001:
                continue
        else:
            time.sleep(.7)
        value = capture(look, frame)
        import home_browser as browser
        change = browser.news(before, page_now() or before) if before else ""
        value[0]["text"] = "Değişti. " + value[0]["text"] + ("\n" + change[:1500] if change else "")
        return value
    raise Hata(f"{a.get('sure', 120)} saniyede bir şey değişmedi.")


def point(frame, x, y, rect):
    width, height = frame["pixels"]
    if not (0 <= x < width and 0 <= y < height):
        raise Hata(f"Nokta {width}×{height} görüntüsünün dışında.")
    dx, dy, w, h = frame["region"]
    return rect[0]+dx+x*w//width, rect[1]+dy+y*h//height


def contains(rect, x, y):
    i, j, w, h = rect[:4]
    return i <= x < i+w and j <= y < j+h


def cell_picture(grid, spot, frame, rect, once=None, part=.4):
    """The pixels of one cell of a board, small and rough, to see whether a piece has come to it."""
    left, top, right, bottom, columns, rows = grid
    w, h = (right-left)/columns, (bottom-top)/rows
    x1, y1 = point(frame, max(0, round(spot[0]-w*part)), max(0, round(spot[1]-h*part)), rect)
    x2, y2 = point(frame, round(spot[0]+w*part), round(spot[1]+h*part), rect)
    wide, high = max(8, x2-x1), max(8, y2-y1)
    token = frame.get("token")
    if token is None:
        with suppress(Hata, core.CoreError, AttributeError, KeyError):
            front = focused()
            if contains(client_rect(front), x1, y1):
                token, rect = front.get("foreign_toplevel_identifier"), client_rect(front)
    if token:
        # The window alone: on the screen the assistant's own cursor lies over the very cell it has just clicked.
        across, down, raw = once["shot"] if once and "shot" in once else window_shot(token, rect, 1)
        if once is not None:
            once["shot"] = across, down, raw        # all cells of one look come from one picture
        at, left, top = 0, max(0, x1-rect[0]), max(0, y1-rect[1])
        data = b"".join(raw[at+(row*across+left)*3:at+(row*across+min(across, left+wide))*3] for row in range(top, min(down, top+high)))
    else:
        raw = command("grim", "-g", f"{x1},{y1} {wide}x{high}", "-s", "1", "-t", "ppm", "-", timeout=5)
        header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
        data = raw[header.end():]
    return [data[i:i+3] for i in range(0, len(data)-2, 9)]


def piece_in(cell):
    """"açık" or "koyu" when something stands in the cell, None when it is empty."""
    edge = cell[:max(1, round(len(cell)**.5))]          # the top row: a white piece may cover most of a cell, but not its edge
    ground = max(set(edge), key=edge.count)
    other = sorted(sum(p) for p in cell if sum(abs(a-b) for a, b in zip(p, ground)) > 45)
    return None if len(other) < .18 * len(cell) else "açık" if other[len(other)*65//100] > 450 else "koyu"      # drawings inside a piece have the other colour: a black king is up to a quarter white, a white queen more than half black


def board_look(grid, frame, rect):
    """All 64 cells of an 8x8 board as pixels, from one picture."""
    left, top, right, bottom = grid[:4]
    w, h, once = (right-left)/8, (bottom-top)/8, {}
    return {(c, r): cell_picture([*grid[:4], 8, 8], (left+(c+.5)*w, top+(r+.5)*h), frame, rect, once, .47) for r in range(8) for c in range(8)}


def hints(before, after, source, turned):
    """Game pages mark where a chosen piece may go. Those cells have changed a little; the piece's own and the last move's change much or not at all.
    So the rules need not be known: the page says them."""
    out = []
    for (c, r), was in before.items():
        name = f"{chr(97+(7-c if turned else c))}{r+1 if turned else 8-r}"
        if name != source and .012 < changed_share(was, after[c, r]) < .45:
            out.append(name)
    return sorted(out)


def pieces(grid, frame, rect):
    """Which cells of an 8x8 board hold a light and which a dark piece, by the rows of the picture from the top."""
    left, top, right, bottom = grid[:4]
    w, h, found, once = (right-left)/8, (bottom-top)/8, {"açık": [], "koyu": []}, {}
    for row in range(8):
        for column in range(8):
            kind = piece_in(cell_picture([*grid[:4], 8, 8], (left+(column+.5)*w, top+(row+.5)*h), frame, rect, once))
            if kind:
                found[kind].append((column, row))
    return found


def changed_share(one, two):
    if not one or len(one) != len(two):
        return 1
    return sum(sum(abs(p-q) for p, q in zip(a, b)) > 45 for a, b in zip(one, two)) / len(one)


def own_cursor(verb, args, label, amount):
    """The press through canli.py: the assistant's drawn cursor goes there, the user's pointer stays where it is. False: that way is not there."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "home"))
    try:
        import home_canli
    except ImportError:
        return False
    finally:
        sys.path.pop(0)
    x, y = (args["x1"], args["y1"]) if verb == "drag" else (args["x"], args["y"])
    told = home_canli.order(dict(op="fare", tur=verb, x=x, y=y, x2=args.get("x2", 0), y2=args.get("y2", 0), dugme=args.get("button", "left"), miktar=amount, ekran=label), 14, once=True)
    if not told or "hata" in told:
        return False
    if not told.get("ok"):
        raise Hata(f"Tıklama yapılmadı: {told.get('neden', '')} Birazdan yeniden dene.")
    return True


def points_only(args, output):
    """Going somewhere without pressing is pointing: the drawn cursor does that. The user's own pointer is not dragged along for it."""
    with suppress(Hata):
        return bool(eye({"op": "imlec", "x": args["x"] + output[0], "y": args["y"] + output[1]}, 6).get("ok"))
    return False


def serious(a, order, title):
    """Refuses when what is about to be pressed needs the user's yes; the caller asks the user and comes back with "onayli".
    A place in a picture or a key has no name, so the name is looked up at the last moment (found by a review: a click on Gmail's Send was never asked about)."""
    from izin import agir
    try:
        item = eye(order, 6).get("oge")
        name = item and item["ad"]
        if item and item["rol"] in ("entry", "text", "search box", "spin button", "terminal", "combo box"):
            return
    except Hata:
        name, item = "", None
    # Nothing named there: in a mail or chat window that may be the button all the same.
    if a.get("onayli") != (name or "?") and (agir(name) if item else order["op"] == "altinda" and agir("", title)):
        raise Hata(f"ONAY GEREKLİ: {name or '?'}")


def mouse(a, frame):
    import freefall_pointer
    if "hucre" in a and "izgara" not in a:
        if not (frame or {}).get("izgara"):
            raise Hata("Son görüntüde 8x8 tahta bulunamadı. ekran al; olmazsa izgara ile köşeleri ver.")
        a = {**a, "izgara": frame["izgara"]}
    if "izgara" in a:
        a = cells(a)
    if not frame or frame["sock"] != os.environ["SWAYSOCK"]:
        raise Hata("Önce bu oturumdan ekran görüntüsü al.")
    cid = a.get("pencere", frame["cid"])
    if frame["cid"] and cid != frame["cid"]:
        raise Hata("Görüntü başka pencereye ait. Hedefin görüntüsünü al.")
    if cid:
        focus(cid)
    layout = outputs()
    target = check_focus(cid) if cid else None
    rect = frame["rect"]
    if frame["cid"]:
        rect = client_rect(target)
        if rect[2:] != frame["rect"][2:] or target.get("foreign_toplevel_identifier") != frame["token"]:
            raise Hata("Pencere veya boyutu değişti. Yeni ekran görüntüsü al.")
    elif frame["layout"] != layout:
        raise Hata("Ekran düzeni veya masaüstü değişti. Yeni ekran görüntüsü al.")

    def locate(suffix):
        x, y = point(frame, a["x"+suffix], a["y"+suffix], rect)
        if target and not contains(client_rect(target), x, y):
            raise Hata("Nokta hedef pencerenin dışında.")
        for label, box in layout.items():
            if contains(box, x, y):
                return label, x-box[0], y-box[1]
        raise Hata("Nokta etkin ekranların dışında.")

    label, x, y = locate("")
    op = a["eylem"]
    verb = {"tikla": "click", "cift": "double", "sag": "click", "orta": "click",
            "git": "move", "kaydir": "scroll", "surukle": "drag"}[op]
    args = dict(x=x, y=y, count=1, button={"sag": "right", "orta": "middle"}.get(op, "left"))
    if verb == "drag":
        end, x2, y2 = locate("2")
        if end != label:
            raise Hata("Sürükleme aynı ekranda bitmeli.")
        args = dict(x1=x, y1=y, x2=x2, y2=y2)
    if verb == "scroll":
        args.update(dx=0, dy=a.get("miktar", 60))
    cell = "izgara" in a and frame.get("izgara") and a["izgara"] == frame["izgara"]        # a cell of a board that was found in the picture is no button
    if op in ("tikla", "cift") and not cell:
        title = ""
        with suppress(Hata, core.CoreError, AttributeError):
            title = focused().get("name") or ""
        serious(a, {"op": "altinda", "x": x + layout[label][0], "y": y + layout[label][1]}, title)
    screen = SimpleNamespace(label=label, width=layout[label][2], height=layout[label][3])
    before = page_now() if op not in ("git", "kaydir") and not (op == "tikla" and cell) else None
    # A piece is moved by a drag or by a click on it and one on its new place. Either way the new place has to change.
    # Each call is a process of its own, so what was clicked and what failed travels in the frame.
    target_cell, held = None, frame.pop("secili", None)
    if "izgara" in a and op in ("surukle", "tikla") and not (op == "tikla" and held) and frame.get("takilan", {}).get(a["hucre"] + "'" * bool(a.get("ters")), 0) >= 2:
        others = ""
        with suppress(OSError, AttributeError, sp.SubprocessError):
            mine, turned = piece_in(cell_picture(a["izgara"], (a["x"], a["y"]), frame, rect)), a.get("ters")
            names = [f"{chr(97+(7-c if turned else c))}{r+1 if turned else 8-r}" for c, r in pieces(a["izgara"], frame, rect).get(mine, [])]
            others = " Aynı renkteki öbür taşlar: " + " ".join(n for n in names if n + "'" * bool(turned) not in frame["takilan"]) + "." if names else ""
        raise Hata(f"{a['hucre']} karesindeki taş bu durumda oynanmıyor, iki kez denendi; belki sandığın taş değil. BAŞKA bir karedeki taşı seç.{others}")
    if "izgara" in a and op in ("surukle", "tikla"):
        with suppress(Hata, OSError, AttributeError, sp.SubprocessError):
            if op == "surukle" and "hucre2" in a:
                move = [a["hucre"], a["x"], a["y"], a["hucre2"], a["x2"], a["y2"]]
                target_cell, own = cell_picture(a["izgara"], move[4:], frame, rect), piece_in(cell_picture(a["izgara"], move[1:3], frame, rect))
            elif op == "tikla":
                here = cell_picture(a["izgara"], (a["x"], a["y"]), frame, rect)
                kind, spot = piece_in(here), [a["hucre"], a["x"], a["y"]]
                if held and held[0] != a["hucre"] and held[3] != kind:
                    move, own, target_cell = [*held[:3], *spot], held[3], here
                elif kind and not (held and held[0] == a["hucre"]):          # another piece of the same colour is only picked up instead
                    frame["secili"] = [*spot, kind]
    squares = "izgara" in a and a["izgara"][4:] == [8, 8] and op == "tikla" and re.fullmatch("[a-hA-H][1-8]", a["hucre"])
    seen_before = None
    if squares:
        with suppress(Hata, OSError, AttributeError, TypeError, sp.SubprocessError):
            if held and held[0] != a["hucre"]:              # let go of the piece chosen before: its marks would be taken for those of this one
                px, py = point(frame, held[1], held[2], rect)
                if own_cursor("click", dict(x=px-layout[label][0], y=py-layout[label][1], button="left"), label, 0):
                    time.sleep(.12)
                held = None
            seen_before = board_look(a["izgara"], frame, rect)
    front = None
    with suppress(Hata, core.CoreError):
        front = focused()
    if front and "corridor-windows" in identities(front):
        # The viewer hands on movements, not places, and Windows speeds them up: the pointer would end in a corner.
        x0, y0, w0, h0 = client_rect(front)[:4]
        part = lambda px, py: ((px+layout[label][0]-x0+.5)/w0, (py+layout[label][1]-y0+.5)/h0)
        (fx, fy), (fx2, fy2) = part(x, y), part(x2, y2) if verb == "drag" else (0, 0)
        guest(dict(windows=dict(eylem="fare", tur=verb, x=fx, y=fy, x2=fx2, y2=fy2, miktar=a.get("miktar", 60), dugme=args.get("button", "left"))))
    elif verb == "move" and points_only(args, layout[label]):
        return "Fare · git: kendi imlecimle orayı gösterdim, kullanıcının faresi oynamadı. Üstüne gelince açılan bir şey için tikla kullan."
    elif verb == "move" or not own_cursor(verb, args, label, a.get("miktar", 60)):
        freefall_pointer.execute(SimpleNamespace(verb=verb, args=args), screen)
    change = ""
    if before:
        import home_browser as browser
        for _ in range(5):
            time.sleep(.25)
            if (now := page_now()) and (change := browser.news(before, now)):
                break
    if target_cell:
        with suppress(OSError, AttributeError, sp.SubprocessError):
            time.sleep(.3)
            # Marks and rings change a cell too: a move has happened when the piece has also left its old place.
            unchanged = changed_share(target_cell, cell_picture(a["izgara"], move[4:], frame, rect)) < .12
            if unchanged or own and piece_in(cell_picture(a["izgara"], move[1:3], frame, rect)) == own:
                source, stuck = move[0], frame.setdefault("takilan", {})
                empty = not piece_in(cell_picture(a["izgara"], move[1:3], frame, rect))
                why = f"{source} karesi BOŞ, orada taş yok." if empty else "Hamle kurala aykırı (yol kapalı, şah açıkta kalıyor) ya da sıra sende değil."
                board = ""
                if a["izgara"][4:] == [8, 8] and re.fullmatch("[a-hA-H][1-8]", a["hucre"]):
                    turned = a.get("ters")
                    said = {kind: " ".join(f"{chr(97+(7-c if turned else c))}{r+1 if turned else 8-r}" for c, r in found) for kind, found in pieces(a["izgara"], frame, rect).items()}
                    board = f" Şu an açık renkli taşlar: {said['açık'] or 'yok'}. Koyu renkli taşlar: {said['koyu'] or 'yok'}."
                place = source + "'" * bool(a.get("ters"))              # e7 is another square when black sits below
                stuck[place] = stuck.get(place, 0) + 1
                advice = (f"{source} karesindeki taşı BIRAK, {stuck[place]} kez olmadı. BAŞKA bir taşla oyna." if stuck[place] > 1
                          else "Aynı hamleyi tekrarlama; bu karelere göre başka bir hamle yap.")
                if len(stuck) >= 3 and a["izgara"][4:] == [8, 8]:
                    advice = "Üç ayrı taş oynamadı: satrançsa büyük olasılıkla ŞAHIN TEHDİT ALTINDA. Önce onu kurtar: şahı saldırı yolundan çıkar, araya taş koy ya da saldıranı al."
                raise Hata(f"{source} → {move[3]} OLMADI: taş yerinden kalkmadı. {why}{board} {advice}")
            frame.pop("takilan", None)
    if "izgara" not in a and (grid := frame.get("izgara")) and grid[0] <= a["x"] <= grid[2] and grid[1] <= a["y"] <= grid[3]:
        column, row = int((a["x"]-grid[0]) * 8 / (grid[2]-grid[0]+1)) + 1, int((a["y"]-grid[1]) * 8 / (grid[3]-grid[1]+1)) + 1
        change += f"\n(Tıkladığın kare beyaz alttaysa {chr(96+column)}{9-row}. Bir dahaki sefere x,y yerine hucre ver.)"
    if seen_before:
        with suppress(Hata, OSError, AttributeError, TypeError, sp.SubprocessError):
            time.sleep(.15)
            free = hints(seen_before, board_look(a["izgara"], frame, rect), a["hucre"].lower(), a.get("ters"))
            if 0 < len(free) <= 28:
                change += f"\n{a['hucre']} seçildi. SAYFANIN İŞARETLEDİĞİ, GİDEBİLECEĞİ HÜCRELER: {' '.join(free)}. Yalnız bunlardan birini seç."
            elif frame.get("secili"):
                change += f"\n{a['hucre']} seçildi ama sayfa gidebileceği hücre işaretlemedi: BU TAŞ ŞU AN OYNANAMIYOR olabilir."
    elif frame.get("secili") and a["izgara"][4:] == [8, 8]:
        change += f"\n({a['hucre']} seçildi. Taş oynatmak için bir dahaki sefere tek adım yeter: surukle, hucre {a['hucre']}, hucre2 hedef kare.)"
    where = f" hücre {a['hucre']}" + (f" → {a['hucre2']}" if "hucre2" in a else "") if "izgara" in a else ""
    return f"Fare · {op}{where} ({a['x']},{a['y']})." + ("\nSayfada değişen: " + change[:1500] if change else "\nSayfanın yazılarında değişiklik yok." if before else "")


KEYS = {s.lower(): s for s in ("Return Escape Tab space BackSpace Delete Insert Home End Left Right Up Down "
                                "Page_Up Page_Down plus minus equal comma period slash backslash semicolon "
                                "apostrophe bracketleft bracketright grave Print Menu").split()}
KEYS.update(enter="Return", esc="Escape", pageup="Page_Up", pagedown="Page_Down")
KEYS["del"] = "Delete"
MODS = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "shift": "shift", "super": "logo",
        "logo": "logo", "win": "logo", "altgr": "altgr"}


def keys(chord):
    *prefix, name = (s.strip().lower() for s in chord.split("+"))
    mods = [MODS.get(s) for s in prefix]
    key = KEYS.get(name)
    if re.fullmatch(r"[a-z0-9]|f(?:[1-9]|1\d|2[0-4])", name):
        key = name.upper() if len(name) > 1 else name
    if not key or None in mods or len(set(mods)) != len(mods):
        raise Hata("Geçersiz kısayol. ctrl+l, ctrl+shift+t veya Enter gibi tek tuş birleşimi ver.")
    return mods, key


def wtype(cid, *, chord=None, value=None):
    """Keys for one window; the name is from the time when wtype did it (see canli/klavye.py for why it no longer does)."""
    if value and re.search(r"[\r\n\t]", value):
        raise Hata("Bu metni tuşlarla güvenle yazamadığım için durdum.")
    mods = key = None
    if chord:
        mods, key = keys(chord)
    n = check_focus(cid)
    if chord and protected(n) and ("logo" in mods or key == "F4" or key in ("q", "w") and "ctrl" in mods):
        raise Hata("Korunan pencereye kapatma veya taşıma kısayolu gönderilemez.")
    sys.path.insert(0, str(Path(__file__).resolve().parent / "canli"))
    try:
        import klavye
        if chord:
            klavye.chord("+".join([*mods, key]))
        else:
            klavye.type_text(value or "", lambda: check_focus(cid))
    except (OSError, ValueError, RuntimeError) as error:
        raise Hata(f"Tuş gönderilemedi: {error}") from None
    finally:
        sys.path.pop(0)


def multiple_tabs(root):
    # Ignore page content, which can expose its own tab widgets.
    todo = [root]
    while todo:
        node = todo.pop()
        role = node.get_role_name()
        if role == "page tab list":
            return sum(child.get_role_name() == "page tab" for child in children(node)) > 1
        if not role.startswith("document"):
            todo.extend(children(node))
    return False


def keyboard(a):
    cid = a.get("pencere")
    if cid:
        focus(cid)
        n = lookup(cid)[1]
    else:
        n = focused()
        cid = n["id"]
    if a.get("tuslar") == "ctrl+w":
        import hizli
        if any(app.lower() in hizli.BROWSERS for app in identities(n)):
            import home_browser as browser
            if not multiple_tabs(accessible_root(browser.connect(), check_focus(cid))):
                raise Hata("Birden fazla sekme doğrulanamadı. Pencereyi kapatmamak için durdum.")
    windows = "corridor-windows" in identities(n)
    if not windows and re.search(r"[\r\n\t]", a.get("metin", "")):        # inside Windows its own helper takes care of these
        import home_browser as browser
        at = browser.connect()
        rows = elements(at, accessible_root(at, check_focus(cid)))
        fields = [item for item, _, _, _, _, editable in rows if editable and browser.focused(at, item)]
        text = a["metin"]
        if len(fields) != 1 or (pos := at.Text.get_caret_offset(fields[0])) < 0:
            raise Hata("Yazı alanını doğrulayamadığım için durdum.")
        check_focus(cid)
        if not browser.focused(at, fields[0]) or not at.EditableText.insert_text(fields[0], pos, text, len(text.encode())):
            raise Hata("Bu alana metni güvenle yerleştiremedim.")
    elif windows:                                     # the viewer passes key numbers on; Windows would read other letters
        order = dict(eylem="klavye", **{k: a[k] for k in ("tuslar", "metin", "enter") if k in a})
        if (seconds := keyboard_timeout(a) - 20) > 60:
            order["sure"] = seconds
            return guest(dict(windows=order, sure=seconds))
        return guest(dict(windows=order))
    else:
        if re.fullmatch(r"(?:ctrl\+)?(?:enter|return|space|boşluk)", (a.get("tuslar") or "").replace(" ", "").lower()):
            serious(a, {"op": "odaktaki"}, n.get("name") or "")
        wtype(cid, chord=a.get("tuslar"), value=a.get("metin"))
    if a.get("enter") and "metin" in a:
        time.sleep(.15)
        wtype(cid, chord="Return")
    return f"Girdi {cid} penceresine gönderildi."


# Uygulamalar
def fold(value):
    value = unicodedata.normalize("NFKD", value.casefold().replace("ı", "i"))
    return "".join(c for c in value if c.isalnum())


def choose(wanted, names):
    q = fold(wanted)
    if not q:
        raise Hata("Uygulama adını belirt.")

    def score(s):
        if q == s:
            return 1
        if len(q) >= 3 and s.startswith(q):
            return .95
        if len(q) >= 3 and q in s:
            return .90
        if min(len(q), len(s)) >= 4:
            return .89 * SequenceMatcher(None, q, s).ratio()
        return 0

    scores = {k: max(score(fold(s)) for s in aliases) for k, aliases in names.items()}
    best = max(scores.values(), default=0)
    if best < .66:
        raise Hata("Uygulama bulunamadı. Katalogdaki adını veya tam masaüstü kimliğini kullan.")
    options = [k for k, score in scores.items() if score == best]
    if len(options) > 1:
        raise Hata("Birden çok eşleşme var. Tam adı ver: " + ", ".join(options[:5]))
    return options[0]


def aliases(app):
    app_id = (app.get_id() or "").removesuffix(".desktop")
    names = [app.get_display_name(), app.get_name(), app_id, app_id.split(".")[-1],
             Path(app.get_executable() or "").name, getattr(app, "get_startup_wm_class", lambda: None)()]
    if fold(app_id) in ("brave", "bravebrowser", "combravebrowser"):
        names.extend(["Brave", "brave-browser", "Tarayıcı"])
    if fold(app_id) == "alacritty":
        names.extend(["Terminal", "Uçbirim"])
    return [s for s in names if s]


def on_its_own(pid):
    """Gives a started program its own place among the user's programs. Otherwise it belongs to the assistant's service and is closed
    with it whenever the service restarts."""
    if not Path(f"/run/user/{os.getuid()}/systemd/private").exists() or not os.environ.get("XDG_RUNTIME_DIR", "").startswith("/run/user/"):
        return
    with suppress(OSError, sp.SubprocessError):
        sp.run(["/usr/bin/busctl", "--user", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", "StartTransientUnit",
                "ssa(sv)a(sa(sv))", f"app-asistan-{pid}.scope", "fail", "2", "PIDs", "au", "1", str(pid), "CollectMode", "s", "inactive-or-failed", "0"],
               stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=4)


def users_desktop(tree):
    """The numbered desktop on the screen, or the one the user was on before Home or a machine came in front; "" when there is none."""
    for output in tree.get("nodes", []):
        names = {w["id"]: w.get("name", "") for w in output.get("nodes", [])}
        for i in output.get("focus", []):                   # the last used first
            if core.NUMBER.fullmatch(names.get(i, "")):
                return names[i]
    return ""


def bring(cid, raise_it):
    """A window that turned up on another desktop comes to the user, not the user to it."""
    space, n = lookup(cid)
    here = next((w["name"] for w in core._ask(1) if w.get("focused")), "")
    if wm.minimized(n) or not core.NUMBER.fullmatch(here) or space == here:
        if raise_it:                                        # a new window comes to the front by itself
            focus(cid)
        return False
    core.move_window(cid, int(space), int(here))
    wait_for(lambda: lookup(cid)[0] == here, "Pencere başka masaüstünde kaldı. durum ile kontrol et.")
    focus(cid)
    return space


def open_app(a):
    from gi.repository import Gio, GLib
    wanted = a["ne"].strip()
    home = Path(os.path.expanduser("~"))
    if wanted.startswith(("~/", "./")) or "://" not in wanted and not wanted.startswith("/") and (home / wanted).exists():
        wanted = str(home / wanted.removeprefix("~/"))          # a file, said from the home folder
    url = None
    files = []
    if wanted.startswith("/"):
        if not Path(wanted).exists():
            raise Hata("Dosya bulunamadı. Mutlak yolu kontrol et.")
        files = [Gio.File.new_for_path(wanted)]
        try:
            app = files[0].query_default_handler(None)
        except GLib.Error:
            raise Hata("Dosya türü için varsayılan uygulama bulunamadı.") from None
    else:
        apps = {app.get_id(): app for app in Gio.AppInfo.get_all() if app.get_id() and app.should_show()}
        if re.match(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:[/?#]|$)", wanted, re.I):
            wanted = web_address(wanted)
        if (re.fullmatch(r"(?:[\w-]+\.)+[a-z]{2,24}(?::\d+)?(?:[/?#]\S*)?", wanted, re.I) and not wanted.endswith(".desktop")
                and not any(fold(wanted) in map(fold, [k, *aliases(v)]) for k, v in apps.items())):
            wanted = "https://" + wanted                    # "example.com" as people say it
        if "://" in wanted:
            url, wanted = web_address(wanted), "Brave"
        app = apps[choose(wanted, {k: aliases(v) for k, v in apps.items()})]
    expected = {fold(s) for s in aliases(app)}
    brave = bool(expected & {"brave", "bravebrowser", "combravebrowser"})
    if url and not brave:
        raise Hata("Brave katalogda bulunamadı.")
    if any(w["name"] in ("ultra", "windows", "zorin") and w["focused"] for w in core._ask(1)):
        # Where the user worked last. A new desktop each time looked like "it opens things on a screen of its own".
        last = users_desktop(core._ask(4))
        desktop({"eylem": "git", "numara": last} if last else {"eylem": "yeni"})
    before = windows()
    proc = None
    pids = set()
    if brave:
        args = [os.environ.get("ASISTAN_TARAYICI") or app.get_executable(), "--force-renderer-accessibility", "--new-window"]
        if url or files:
            args.append(url or files[0].get_uri())
        proc = sp.Popen(args, cwd=home, start_new_session=True, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        pids.add(proc.pid)
        on_its_own(proc.pid)
    else:
        def launched(ctx, info, data):
            pid = data.unpack().get("pid") if data else None
            if pid:
                pids.add(pid)
                on_its_own(pid)

        context = Gio.AppLaunchContext.new()
        context.connect("launched", launched)
        with chdir(home):                                   # a terminal starts in the user's folder, not in the assistant's
            started = app.launch(files, context)
        if not started:
            raise Hata("Uygulama başlatılamadı.")

    start = time.monotonic()

    def opened():
        if proc and proc.poll() not in (0, None):
            raise Hata("Brave başlatılamadı.")
        found = []
        for cid, (_, n) in windows().items():
            if protected(n) or not (n.get("pid") in pids or any(fold(i) in expected for i in identities(n))):
                continue
            fresh = cid not in before
            if not fresh and not brave and time.monotonic() - start > 3 and core.NUMBER.fullmatch(before[cid][0]):
                asleep.append(cid)                          # an application that opens only once, already open on some desktop
            reused = (not fresh and not brave and n.get("focused") and
                      (not before[cid][1].get("focused") or before[cid][1].get("name") != n.get("name")
                       or time.monotonic() - start > 1))
            if fresh or reused:
                found.append((fresh, bool(n.get("focused")), cid))
        if found:
            return max(found)[2]
        if asleep:
            return asleep[-1]

    asleep = []
    cid = wait_for(opened, "10 saniyede eşleşen pencere bulunamadı. durum ile kontrol et.", 10)
    title, came = "", bring(cid, cid in before)
    NOTE["fis"] = f"{app.get_display_name()} zaten açıktı, {came}. masaüstünden getirildi" if came and cid in before else f"{app.get_display_name()} açıldı ve penceresi görüldü"
    NOTE.pop("geri", None)
    if cid not in before:
        NOTE["geri"] = ["pencere", dict(id=cid, eylem="kapat")]
    if url:                                                 # the next step reads the page, so let it arrive first
        host = urlsplit(url).hostname.removeprefix("www.")
        with suppress(Exception):
            end = time.monotonic() + 5
            while time.monotonic() < end:
                title = (windows()[cid][1].get("name") or "").removesuffix(" - Brave")
                if title and not re.sub(r"^(?:https?://)?(?:www\.)?", "", title.lower()).startswith(host) and title not in ("New Tab", "Yeni Sekme", "Untitled", "brave-browser"):
                    break
                time.sleep(.2)
    return f"{app.get_display_name()} · pencere id={cid}" + (f" · sayfa: {title[:120]}" if title else "")


# AT-SPI
def children(node, limit=200):
    for i in range(min(limit, node.get_child_count())):
        with suppress(Exception):
            child = node.get_child_at_index(i)
            if child is not None:
                yield child


def accessible_root(at, n):
    pid = n.get("pid")
    if not pid:
        raise Hata("Pencerenin işlem kimliği yok.")
    frames = []
    for app in children(at.get_desktop(0)):
        with suppress(Exception):
            if app.get_process_id() == pid:
                frames.extend(children(app))
    title = n.get("name") or ""
    matches = [f for f in frames if title and f.get_name() == title]
    candidates = matches or frames
    if len(candidates) == 1:
        return candidates[0]
    if n.get("focused"):
        active = [f for f in candidates if f.get_state_set().contains(at.StateType.ACTIVE)]
        if len(active) == 1:
            return active[0]
    raise Hata("AT-SPI penceresi ayırt edilemedi. Hedefe odaklan ve erişilebilirliği kontrol et.")


def many_tabs(n):
    """Brave asks "Close all tabs?" for a window with several tabs. Closing that window was the request, so say yes."""
    if not any(fold(v) in ("brave", "bravebrowser", "combravebrowser") for v in identities(n)):
        return
    with suppress(Exception):
        import home_browser as browser
        at = browser.connect()
        todo = [accessible_root(at, n)]
        while todo:
            node = todo.pop()
            role = node.get_role_name()
            if role == "dialog":
                texts, buttons, inner = [], [], [node]
                while inner:
                    item = inner.pop()
                    if item.get_role_name().startswith("document"):
                        continue
                    (buttons if "button" in item.get_role_name() else texts).append(item)
                    inner += children(item)
                said = [node.get_name() or ""] + [t.get_name() or "" for t in texts]
                yes = [b for b in buttons if re.fullmatch(r"close all|tümünü kapat|hepsini kapat", (b.get_name() or "").strip(), re.I)]
                asks = re.compile(r"\s*(?:close (?:all |\d+ )?tabs\?|(?:tüm|bütün|\d+) sekme(?:ler)?(?:yi|i)? kapat\w*(?: istiyor musunuz| mı)?\?)", re.I)
                if len(yes) == 1 and any(asks.match(t) for t in said):
                    yes[0].get_action_iface().do_action(0)
                    return
            elif not role.startswith("document"):
                todo += children(node)


def password(node, role):
    if "password" in role.lower():
        return True
    if role in ("entry", "text", "combo box", "search box"):
        attrs = node.get_attributes() or {}
        return any(str(attrs.get(k, "")).lower() == "password" for k in ("type", "text-input-type", "input-type"))
    return False


def elements(at, root):
    rows, stack, count = [], [root], 0
    while stack and len(rows) < 120 and count < 2000:
        item = stack.pop()
        count += 1
        try:
            role = item.get_role_name()
            if password(item, role):
                rows.append((item, role, "[parola]", "gizli", False, False))
                continue
            state = item.get_state_set()
            has = state.contains
            types = at.StateType
            if has(types.DEFUNCT):
                continue
            name = " ".join((item.get_name() or "").split())[:160]
            actions = item.get_action_iface() is not None and item.get_n_actions() > 0
            editable = has(types.EDITABLE)
            if not name and role in ("label", "paragraph", "static", "heading"):
                name = " ".join((at.Text.get_text(item, 0, 160) or "").split())
            if name or actions or editable:
                labels = ["etkin" if has(types.ENABLED) else "pasif"]
                for key, label in ((types.FOCUSED, "odak"), (types.CHECKED, "işaretli"),
                                   (types.SELECTED, "seçili"), (types.SHOWING, "görünür")):
                    if has(key):
                        labels.append(label)
                if editable:
                    labels.append("yazılabilir")
                rows.append((item, role, name, ", ".join(labels), actions, editable))
            stack.extend(reversed(list(children(item))))
        except Exception:
            continue
    return rows


def check_label(tool, args, label):
    """The approval covered the requested label. A fuzzy match can mean another action."""
    from izin import karar
    key = "oge" if tool == "sayfa" else "ad"
    if label and label != args.get(key) and karar("mcp__masaustu__" + tool, {**args, key: label}, {})[0] != "izin":
        raise Hata(f"İşlem için tam öğe adını ver: {label[:120]}")


def ui(a):
    import home_browser as browser
    cid, op = a["pencere"], a["eylem"]
    n = lookup(cid)[1] if op == "oku" else focus(cid)
    at = browser.connect()
    rows = elements(at, accessible_root(at, n))
    hits = [(i, row) for i, row in enumerate(rows, 1)
            if ("sira" not in a or i == a["sira"])
            and ("rol" not in a or fold(row[1]) == fold(a["rol"]))
            and ("ad" not in a or browser.score(a["ad"], row[2]))]
    if not hits:
        raise Hata("Eşleşen erişilebilir öğe yok. Filtreleri kaldırıp arayüzü oku.")
    if op == "oku":
        return "\n".join(f"{i}. {role} · {name or 'adsız'} · {status} · bas: {'evet' if click else 'hayır'}"
                         for i, (_, role, name, status, click, _) in hits)
    if "ad" in a:
        best = max(browser.score(a["ad"], row[2]) for _, row in hits)
        hits = [(i, r) for i, r in hits if browser.score(a["ad"], r[2]) == best]
    if len(hits) != 1:
        raise Hata("Birden çok öğe eşleşti. sira veya rol ile ayır.")
    i, (item, role, label, _, click, editable) = hits[0]
    if password(item, item.get_role_name()) or role != item.get_role_name():
        raise Hata("Öğe değişti veya parola alanı. Arayüzü yeniden oku.")
    if not item.get_state_set().contains(at.StateType.ENABLED):
        raise Hata("Öğe pasif.")
    check_focus(cid)
    if op == "bas" and click:
        check_label("arayuz", a, label)
        try:
            browser.act(item)
        except browser.BrowserError as e:
            raise Hata(str(e)) from None
    elif op != "yaz" or not editable or not at.EditableText.set_text_contents(item, a["metin"]):
        raise Hata("Bu öğe işlemi kabul etmedi. Uygun bir öğe seç.")
    return f"Öğe {i} · {op} tamamlandı."


def page(a):
    # Bu araç kendi alt sürecinde çalışır. Yardımcının son kullanılan Brave'e
    # düşmesini engelle ve her yeni taramada insan doğrulamasını denetle.
    import home_browser as browser
    n = focused()
    cid = n["id"]
    if not any(fold(v) in ("brave", "bravebrowser", "combravebrowser") for v in identities(n)):
        raise Hata("Odakta Brave yok. Önce Brave penceresine odaklan.")
    collect, act, full_text = browser.collect, browser.act, browser.full_text

    def current():
        return cid, check_focus(cid).get("name") or ""

    def safe_text(at, item, *args):
        return "" if password(item, item.get_role_name()) else full_text(at, item, *args)

    def checked_collect(*args, **kwargs):
        data = collect(*args, **kwargs)
        for item in data["items"]:
            if password(item["node"], item["role"]):
                item.update(name="[parola]", role="password text", editable=False, value="", options=[])
        if browser.human_check(data):
            raise browser.HumanCheck
        return data

    def checked_act(item):
        check_focus(cid)
        act(item)

    def paste(value, check):
        wtype(cid, chord="ctrl+a")
        check()
        wtype(cid, value=value)
        time.sleep(.3)

    browser.brave_window = current
    browser.sway = lambda *_: check_focus(cid)
    browser.frame = lambda at, title: accessible_root(at, check_focus(cid))
    browser.full_text = safe_text
    browser.collect = checked_collect
    browser.act = checked_act
    browser.paste = paste
    browser.key = lambda name: wtype(cid, chord=name)
    op = a["eylem"]
    if a.get("islem") in ("onceki_sekme", "sonraki_sekme") or a.get("islem") == "yeni_sekme" and a.get("adres"):
        def where():
            """The front tab: place among the tabs, address, title."""
            n = check_focus(cid)
            place, todo = None, [accessible_root(at, n)]
            while todo and place is None:
                node = todo.pop()
                role = node.get_role_name()
                if role == "page tab list":
                    tabs = [t for t in children(node) if t.get_role_name() == "page tab"]
                    place = next((i for i, t in enumerate(tabs) if t.get_state_set().contains(at.StateType.SELECTED)), None)
                elif not role.startswith("document"):
                    todo += children(node)
            return place, page_address(n), current()[1]
        address = web_address(a["adres"]) if a["islem"] == "yeni_sekme" else ""
        at = browser.connect()
        before = where()
        if address:
            exe = os.environ.get("ASISTAN_TARAYICI") or "/usr/bin/brave-browser"
            sp.Popen([exe, *([] if os.environ.get("ASISTAN_TARAYICI") else ["--password-store=basic", "--force-renderer-accessibility"]), address], start_new_session=True, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        else:
            wtype(cid, chord="ctrl+Page_Up" if a["islem"] == "onceki_sekme" else "ctrl+Page_Down")
        with suppress(Hata):
            wait_for(lambda: where() != before, "", 8 if a["islem"] == "yeni_sekme" else 1.5)
        time.sleep(.6)
        now = where()
        if address:                                         # the name comes with the page
            with suppress(Hata):
                wait_for(lambda: (now := where())[2].removesuffix(" - Brave") not in ("", "Untitled", "New Tab", "Yeni Sekme") and now[1], "", 5)
            now = where()
        if now == before and a["islem"] == "yeni_sekme":
            raise Hata("Yeni sekme doğrulanamadı. Tekrar açmadan önce sayfa oku ile bak.")
        if now == before:
            raise Hata("Sekme değişmedi: pencerede tek sekme var." if now[0] is not None else "Kısayol gönderildi ama geçiş doğrulanamadı. sayfa oku ile bak.")
        NOTE["fis"] = f"Öndeki sekme: “{now[2].removesuffix(' - Brave')[:60]}”"
        return f"Şimdiki sekme: {now[2]}" + (f" · {now[1]}" if now[1] else "")
    req = dict(op=a.get("islem", op))
    if op == "oku":
        req["ara"] = a.get("ara", "")
    if op == "tikla":
        req["oge"] = a["oge"]
    if op == "yaz":
        req.update(oge=a["alan"], yazi=a["yazi"], enter=a.get("enter", False))
    try:
        if op in ("tikla", "yaz"):
            found = browser.main(dict(req, dry=True))
            if op == "yaz" and found["role"] in ("button", "push button"):
                check_label("sayfa", {"eylem": "tikla"}, found["name"])
            if op == "tikla" and found["role"] != "option":
                check_label("sayfa", a, found["name"])
            req["expect"] = {k: found[k] for k in ("name", "role", "uri", "url")}
        result = browser.main(req)
        if op != "oku" and "page" not in result:
            browser.main({"op": "oku"})                     # shows a human check that came up
        return result["detail"] + ("\n" + result["page"] if result.get("page") else "")
    except browser.HumanCheck:
        raise Hata("Site insan doğrulaması istiyor. Dur ve kullanıcının doğrulamasını bekle.") from None
    except browser.BrowserError as e:
        raise Hata(str(e)) from None


# Tek kare V4L2 (Linux, tek düzlemli VIDEO_CAPTURE / MMAP)
def infrared(name):
    return bool(re.search(r"\bir\b|infra[- ]?red", name, re.I))


def cameras():
    for path in sorted(Path("/sys/class/video4linux").glob("video[0-9]*")):
        with suppress(OSError):
            name = (path / "name").read_text().strip()
            if name and not infrared(name):
                yield Path("/dev") / path.name, name


def vio(fd, number, buf, direction=3):
    request = direction << 30 | len(buf) << 16 | ord("V") << 8 | number
    fcntl.ioctl(fd, request, buf)
    return buf


def video_format(fd):
    cap = vio(fd, 0, bytearray(104), 2)
    caps, device = struct.unpack_from("II", cap, 84)
    if caps & 0x80000000:
        caps = device
    if caps & 0x04000001 != 0x04000001 or infrared(cap[16:48].decode(errors="ignore")):
        raise Hata("Renkli kamera düğümü değil.")
    formats = set()
    for i in range(64):
        desc = bytearray(64)
        struct.pack_into("II", desc, 0, i, 1)
        try:
            vio(fd, 2, desc)
        except OSError as exc:
            if exc.errno == errno.EINVAL:
                break
            raise
        formats.add(bytes(desc[44:48]))
    offset = struct.calcsize("@I0P")  # v4l2_format.fmt
    for fmt, w, h in ((b"MJPG", 1280, 720), (b"YUYV", 640, 480)):
        if fmt not in formats:
            continue
        data = bytearray(offset + 200)
        struct.pack_into("I", data, 0, 1)
        struct.pack_into("II4s", data, offset, w, h, fmt)
        try:
            vio(fd, 5, data)
        except OSError as exc:
            if exc.errno != errno.EINVAL:
                raise
            continue
        width, height, code, _, stride = struct.unpack_from("II4sII", data, offset)
        if code == fmt and 0 < width*height <= 16_000_000:
            return code, width, height, stride or width*2
    raise Hata("Kamerada MJPG veya YUYV biçimi bulunamadı.")


# index, type, bytesused, flags, field, timeval, timecode, sequence, memory, m, length, reserved
BUFFER = struct.Struct("@5I2l16s2IP3I0P")


def buffer_info(index=0):
    return bytearray(BUFFER.pack(index, 1, 0, 0, 0, 0, 0, b"", 0, 1, 0, 0, 0, 0))


def video_read(fd):
    req = bytearray(struct.pack("5I", 4, 1, 1, 0, 0))
    count, = struct.unpack_from("I", vio(fd, 8, req))
    if not 1 <= count <= 32:
        raise Hata("Kamera tampon ayıramadı.")
    with ExitStack() as stack:
        maps = []
        for i in range(count):
            buf = vio(fd, 9, buffer_info(i))
            offset, length = BUFFER.unpack(buf)[10:12]
            maps.append(stack.enter_context(mmap.mmap(fd, length, offset=offset)))
            vio(fd, 15, buf)
        stream = bytearray(struct.pack("I", 1))
        vio(fd, 18, stream, 1)
        stack.callback(vio, fd, 19, stream, 1)
        for i in range(12):
            if not select.select([fd], [], [], 2)[0]:
                raise Hata("Kamera kare göndermedi.")
            try:
                buf = vio(fd, 17, buffer_info())
            except BlockingIOError:
                continue
            idx, _, used, flags = BUFFER.unpack(buf)[:4]
            if i >= 3 and not flags & 0x40 and 0 < used <= len(maps[idx]):
                return maps[idx][:used]
            vio(fd, 15, buf)
    raise Hata("Sağlam kamera karesi alınamadı.")


def yuyv(data, w, h, stride):
    if w % 2 or stride < w*2 or len(data) < (h-1)*stride + w*2:
        raise Hata("YUYV karesi eksik.")
    out = bytearray()
    for row in range(h):
        start = row*stride
        for y1, u, y2, v in struct.iter_unpack("4B", data[start:start+w*2]):
            u, v = u-128, v-128
            for y in (y1, y2):
                c = 298*(y-16)+128
                for val in (c+409*v, c-100*u-208*v, c+516*u):
                    out.append(min(255, max(0, val >> 8)))
    return bytes(out)


def esp_module():
    try:
        import esp32
        if not hasattr(esp32, "kare"):
            from esp32 import esp32
        return esp32
    except ImportError:
        return None


def camera(a):
    if a["kaynak"] == "esp32":
        esp = esp_module()
        if not esp:
            raise Hata("ESP32 bağlı değil.")
        try:
            data = esp.kare()
        except (OSError, RuntimeError):
            raise Hata("ESP32 bağlı değil veya yanıt vermedi. Kamera servisini kontrol et.") from None
        return image(data, "ESP32 · tek kare")
    error = "Laptop kamerası bağlı değil."
    for path, name in cameras():
        try:
            with open(path, "r+b", buffering=0, opener=lambda p, f: os.open(p, f | os.O_NONBLOCK)) as f:
                fmt, w, h, stride = video_format(f.fileno())
                data = video_read(f.fileno())
        except (OSError, Hata) as exc:
            error = str(exc) if isinstance(exc, Hata) else "Kamera açılamadı. İzinleri ve kullanım durumunu kontrol et."
            continue
        if fmt == b"YUYV":
            data = jpeg(rgb(yuyv(data, w, h, stride), w, h))
        return image(data, f"{name} · {w}×{h} px")
    raise Hata(error)


# Corridor servisleri
DOORS = {"durum": "kapi_durum", "ac": "kapi_baslat", "goster": "kapi_gec", "kapat": "kapi_durdur"}


def status(job):
    esp = esp_module()
    connected = None

    def probe():
        nonlocal connected
        with suppress(OSError, RuntimeError):
            connected = esp.var_mi()

    check = threading.Thread(target=probe, daemon=True) if hasattr(esp, "var_mi") else None
    if check:
        check.start()
    spaces = core._ask(1)
    names = ", ".join(w["name"] for w in spaces)
    visible = ", ".join(w["name"] for w in spaces if w.get("visible") or w.get("focused"))
    lines = [f"{time.strftime('%H:%M')} · Masaüstleri {names} · Görünen {visible} (ultra = Home)"]
    for cid, (ws, n) in windows().items():
        mini = wm.minimized(n)
        x, y, w, h = wm.rect(n)
        title = " ".join((n.get("name") or "").split())[:100]
        flags = (" · odak" if n.get("focused") else "") + (" · SEÇİLİ (kullanıcı “bu/bunu” derken bunu gösteriyor)" if CHOICE in n.get("marks", []) else "") + (" · küçültülmüş" if mini else "")
        lines.append(f"{cid} · {core._app(n)} · {title} · m={mini or ws} ({x},{y}) {w}×{h}{flags}")
    for title, fn, args in [("Zorin", job.door, ("kapi_durum", "zorin")),
                            ("Windows", job.door, ("kapi_durum", "windows")),
                            ("Pil", job.info, ("pil_bilgi",)), ("Ses", job.volume, ("ses_durum", None))]:
        try:
            lines.append(fn(*args))
        except (OSError, ValueError, KeyError, TypeError, home_tools.ToolError):
            lines.append(title + " bilgisi yok")
    with suppress(OSError, ValueError, KeyError):
        disk = os.statvfs(os.path.expanduser("~"))
        mem = {k: int(v.split()[0]) for k, v in (row.split(":", 1) for row in open("/proc/meminfo"))}
        lines.append(f"Disk (ev): {disk.f_bavail * disk.f_frsize / 1e9:.1f} GB boş / {disk.f_blocks * disk.f_frsize / 1e9:.1f} GB · "
                     f"Bellek: {mem['MemAvailable'] / 1048576:.1f} GB boş / {mem['MemTotal'] / 1048576:.1f} GB")
    devices = list(dict.fromkeys(name for _, name in cameras()))
    if check:
        check.join(.25)
    if esp and connected is not False:
        devices.append("ESP32" if connected else "ESP32 (durum bilinmiyor)")
    lines.append("Kamera: " + (", ".join(devices) or "yok"))
    return "\n".join(lines)


def door_settled(name, up, limit=100):
    """Wait until the machine is really up or down. A start may fail once: the miner still held the card and starts it again itself."""
    began, failed, asked = time.monotonic(), None, up or name != "windows"
    while time.monotonic() - began < limit:
        try:
            state = json.loads(Path("/run/corridor-display/status.json").read_text())["doors"][name]
        except (OSError, ValueError, KeyError):
            return None
        if up and state["state"] == "running" and state.get("booted"):
            return f"{name.capitalize()} açıldı, hazır ({time.monotonic()-began:.0f} sn)."
        if not asked and time.monotonic() - began > 20:     # Windows sometimes does not hear the power button; it does listen to its own user
            asked = True
            with suppress(Hata, OSError, sp.SubprocessError):
                guest(dict(windows=dict(eylem="komut", komut="shutdown /s /t 0", sure=10), sure=10))
        if not up and (state["state"] == "stopped" or state["state"] == "failed" and "exited with exit status: 0" in str(state.get("last_error"))):
            return f"{name.capitalize()} kapandı."
        failed = (failed or time.monotonic()) if state["state"] == "failed" else None
        if failed and time.monotonic() - failed > 30:
            raise Hata(f"{name.capitalize()} açılamadı: {state.get('last_error') or 'neden belli değil'}")
        time.sleep(.5)
    raise Hata(f"{name.capitalize()} {limit} saniyede {'açılmadı' if up else 'kapanmadı'}; hâlâ sürüyor olabilir.")


def go_to(name):
    """Whatever it takes until that machine is on the screen: the other one is closed (both cannot run), this one started and shown."""
    fresh = lambda: home_tools.Job(threading.Event(), time.monotonic()+9, None)
    state = lambda n: json.loads(Path("/run/corridor-display/status.json").read_text())["doors"][n]
    other, told = {"zorin": "windows", "windows": "zorin"}[name], ""
    if not (state(name)["state"] == "running" and state(name).get("booted")):
        if state(other)["state"] == "running":
            fresh().door("kapi_durdur", other)
            told = door_settled(other, False) + " "
        if state(name)["state"] in ("stopped", "failed"):
            fresh().door("kapi_baslat", name)
        told += door_settled(name, True) or ""
    here = lambda: any(w["name"] == name and w["focused"] for w in core._ask(1))
    for _ in range(3):                                      # the picture of a machine that has just started comes a little later
        fresh().door("kapi_gec", name)
        with suppress(Hata):
            wait_for(here, "", 5)
            NOTE["fis"] = f"{name.capitalize()} ekranda görüldü"
            return f"{told}{name.capitalize()} ekranda.".strip()
    raise Hata(f"{told}{name.capitalize()} açık ama ekrana gelmedi. Üst çubuktaki {name.capitalize()} düğmesine basılabilir.")


def settings(name, a):
    job = home_tools.Job(threading.Event(), time.monotonic()+9, None)
    if name == "durum":
        return status(job)
    if name == "kapi":
        if a["eylem"] in ("ac", "goster"):
            told = go_to(a["ad"])
        else:
            told = job.door(DOORS[a["eylem"]], a["ad"])
            if a["eylem"] == "kapat":
                told = door_settled(a["ad"], False) or told
        return told + (f" İçinde iş yapmak için {a['ad']} aracını kullan (ac, oku, bas, yaz, komut)." if a["eylem"] in ("ac", "goster") else "")
    if name == "ses":
        level = lambda: re.fullmatch(r"Ses %(\d+) · (sessiz|açık)", job.volume("ses_durum", None))
        old = level()
        if "yuzde" in a or "fark" in a:
            job.set_volume(a["yuzde"] if "yuzde" in a else max(0, min(100, int(old[1]) + a["fark"])))
        if "sessiz" in a:
            job.volume("ses_kapat_ac", a["sessiz"])
        new = level()
        if a:
            wanted = a.get("yuzde", max(0, min(100, int(old[1]) + a["fark"])) if "fark" in a else int(new[1]))
            if abs(int(new[1]) - wanted) > 1 or a.get("sessiz", new[2] == "sessiz") != (new[2] == "sessiz"):
                raise Hata(f"Ses ayarı tutmadı, şu an: {new[0]}.")
            NOTE.update(fis=f"{new[0]} olarak okundu", geri=["ses", dict(yuzde=min(100, int(old[1])), sessiz=old[2] == "sessiz")])
        return new[0]
    if name == "parlaklik":
        old = job.settings(command="brightness", action="get")["percent"]
        if not a:
            return f"Parlaklık %{old}"
        wanted = a["yuzde"] if "yuzde" in a else max(5, min(100, old + a["fark"]))
        job.brightness(wanted)
        new = job.settings(command="brightness", action="get")["percent"]
        told = f"Parlaklık %{new}"
        if abs(new - wanted) > 2:
            raise Hata(f"Parlaklık %{wanted} istendi, okunan %{new}. Ayar tutmadı.")
        NOTE.update(fis=f"{told} olarak okundu", geri=["parlaklik", dict(yuzde=old)])
        return told
    if name == "bildirim":
        command("notify-send", "--", "Asistan", a["metin"])
        return "Bildirim gönderildi."
    if name == "pano":
        if a["eylem"] == "oku":
            return command("wl-paste", "--no-newline", "--type", "text").decode(errors="replace")[:65536]
        try:
            kinds = command("wl-paste", "--list-types").decode(errors="replace")
        except Hata:
            kinds = ""                                      # an empty clipboard answers with an error
        if re.search(r"^(?:text/|(?:UTF8_)?STRING$|TEXT$)", kinds, re.M):
            try:
                undo = dict(eylem="yaz", metin=command("wl-paste", "--no-newline", "--type", "text").decode())
                validate("pano", undo)
            except (Hata, UnicodeError):
                raise Hata("Önceki metni geri almak için saklayamadığımdan panoyu değiştirmedim.") from None
            NOTE["geri"] = ["pano", undo]
        command("wl-copy", "--type", "text/plain;charset=utf-8", data=a["metin"].encode())
        NOTE["fis"] = "Panoya yazıldı"
        return "Pano güncellendi."
    raise Hata("Bilinmeyen araç.")


def guest(order):
    result = sp.run(["sudo", "-n", "/usr/bin/python3", "-I", str(ROOT / "misafir.py")], input=json.dumps(order).encode(),
                    stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=order.get("sure", 60) + 45)
    out = result.stdout.decode(errors="replace").strip()
    if result.returncode or not out:
        raise Hata("Sanal makine yardımcısından yanıt alınamadı. Tekrarlamadan önce sonucu kontrol et.")
    if order.get("ham") and not out.startswith("HATA"):
        return out
    if "sunucu" in order and out.startswith("HATA: Zorin"):
        raise Hata("Sunucuya yol Zorin'den geçiyor ve Zorin'e ulaşılamıyor. Kapalıysa kullanıcıya açmayı öner; eski bilgiyi güncel diye söyleme.")
    if error := re.search(r"^HATA: *(.*)", out, re.M):
        raise Hata(error[1] + ("\n" + out[:error.start()][:350] if error.start() else ""))
    return out[:9000] + ("\n(çıktı kısaltıldı)" if len(out) > 9000 else "")


def from_zorin(path, piece=6_000_000, limit=300_000_000):
    """A file out of Zorin into this laptop's Downloads. Compared by its hash; nothing that is there is overwritten."""
    where = shlex.quote(path) if path.startswith("/") else '"$HOME"/' + shlex.quote(path.removeprefix("~/"))
    said = guest(dict(komut=f'f=$(realpath -e -- {where}) && [ -f "$f" ] && stat -c %s -- "$f" && sha256sum < "$f" && basename -- "$f"', sure=60)).splitlines()
    if len(said) != 3 or not said[0].isdecimal():
        raise Hata(f"Zorin'de böyle bir dosya yok: {path}. Adını zorin komut ls ile bul.")
    size, digest, name = int(said[0]), said[1].split()[0], said[2]
    if size > limit:
        raise Hata(f"Dosya çok büyük ({size // 1_000_000} MB).")
    folder = Path.home() / "Downloads"
    folder.mkdir(exist_ok=True)
    if size + 200_000_000 > shutil.disk_usage(folder).free:
        raise Hata("Laptopta yeterli yer yok.")
    part, seen, done = folder / f".{uuid.uuid4().hex}.yarim", hashlib.sha256(), 0
    try:
        with part.open("xb") as out:
            while done < size:
                data = base64.b64decode(guest(dict(komut=f"tail -c +{done + 1} -- {where} | head -c {piece} | base64 -w0", sure=120, ham=True)), validate=True)
                if not data:
                    raise Hata("Dosya yolda eksik kaldı, yazmadım.")
                out.write(data)
                seen.update(data)
                done += len(data)
        if seen.hexdigest() != digest:
            raise Hata("Dosya yolda bozuldu, yazmadım.")
        stem, n = Path(name), 1
        while True:
            target = folder / (name if n == 1 else f"{stem.stem} ({n}){stem.suffix}")
            try:
                os.link(part, target)                       # fails where the name is taken: never over another file
                break
            except FileExistsError:
                n += 1
    except ValueError:
        raise Hata("Dosya okunamadı, yazmadım.") from None
    finally:
        part.unlink(missing_ok=True)
    NOTE.update(fis=f"{target.name} laptopun Downloads klasöründe", hedef=str(target))
    return f"Kopyalandı: laptopta {target} ({size / 1000:.0f} KB, Zorin'dekiyle birebir aynı)."


def zorin(a):
    if a["eylem"] == "getir":
        return from_zorin(a["ne"])
    if a["eylem"] == "komut":
        return guest(dict(komut=a["komut"], sure=a.get("sure", 60)))
    return guest(dict(ui={k: v for k, v in a.items() if k != "alan"} | ({"oge": a["alan"]} if a.get("alan") else {})))


def with_board(value, a):
    """A game's pieces are no elements: when the shown Windows screen has a board, its picture comes along, ready for the mouse."""
    frame = {}
    if a["eylem"] in ("ac", "bas", "oku"):
        with suppress(Hata, OSError, sp.SubprocessError):
            if "corridor-windows" in identities(focused()):
                picture = capture({}, frame)
                if frame.get("izgara"):
                    picture[0]["text"] = value + "\n\nEKRANDA TAHTA VAR, görüntüsü ektedir. Yeni oyun, rakip seçme gibi şeyler için windows bas; taş oynatmak için fare surukle (hucre, hucre2), sonra bekle.\n" + picture[0]["text"]
                    return picture, frame
    return value, {}


def windows_door(a):
    order = {k: v for k, v in a.items() if k != "alan"} | ({"oge": a["alan"]} if a.get("alan") else {})
    return guest(dict(windows=order, sure=a.get("sure", 60)))


def server(a):
    out = guest(dict(sunucu=a["komut"], sure=a.get("sure", 60)))
    if re.search(r"^ssh: |Permission denied|Connection (?:timed out|refused)", out, re.M):
        raise Hata("Sunucuya bağlanılamadı: " + out[:300])
    return f"(ev-sunucu, {time.strftime('%H:%M')})\n" + (out[:9000] or "(çıktı yok)")


LAYOUTS = Path("duzenler.json")                             # beside the talk and the memory


def page_address(n):
    """The address in a Brave window, without bringing it to the front."""
    with suppress(Exception):
        import home_browser as browser
        at = browser.connect()
        todo = [accessible_root(at, n)]
        while todo:
            node = todo.pop()
            if node.get_role_name() == "document web":
                # On a desktop that is not shown nothing counts as showing: then the window's title tells which tab is in front.
                if node.get_state_set().contains(at.StateType.SHOWING) or (node.get_name() or "?") == (n.get("name") or "").removesuffix(" - Brave"):
                    return web_address(at.Document.get_document_attribute_value(node, "URI") or "")
            else:
                todo += children(node)
    return ""


def shows(n, what):
    """Is this window the saved thing: the same page in front in Brave, or the same program?"""
    brave = any(fold(v) in ("brave", "bravebrowser", "combravebrowser") for v in identities(n))
    if "://" in what:
        plain = lambda u: re.sub(r"^https?://(?:www\.)?|[/#?]+$", "", u.lower())
        return brave and plain(page_address(n)) == plain(what)
    return not brave and any(fold(v) == fold(what) for v in identities(n))


def layout(a):
    name, op = " ".join(a.get("ad", "").split()), a["eylem"]
    try:
        known = json.loads(LAYOUTS.read_text())
        if not isinstance(known, dict):
            raise ValueError
    except FileNotFoundError:
        known = {}
    except (OSError, ValueError):
        raise Hata("Düzen dosyası okunamadı. Eski kayıtları kontrol et.") from None
    notes = {k: v.get("sonraki", "") for k, v in known.items() if isinstance(v, dict)}
    known = {k: v["pencereler"] if isinstance(v, dict) else v for k, v in known.items()}
    said = lambda w: f"{w['ne'][:70]} (masaüstü {w['masaustu']}{', ' + w['yer'] if w['yer'] else ''})"
    if op == "liste":
        return "\n".join(f"- {k}: " + "; ".join(map(said, v)) for k, v in known.items()) or "Kayıtlı düzen yok."
    if not fold(name):
        raise Hata("ad ver, örn. ders modu.")
    match = next((k for k in known if fold(k) == fold(name)), None)
    if not match and op == "ac":
        hits = [k for k in known if fold(name) in fold(k) or fold(k) in fold(name)]
        if len(hits) > 1:
            raise Hata("Tam adı ver: " + ", ".join(hits))
        match = next(iter(hits), None)
    if op == "kaydet":
        items, missing = [], []
        for cid, (ws, n) in windows().items():
            if protected(n) or not core.NUMBER.fullmatch(ws):
                continue
            brave = any(fold(v) in ("brave", "bravebrowser", "combravebrowser") for v in identities(n))
            what = page_address(n) if brave else identities(n)[0] if identities(n) else ""
            if not what:
                missing.append((n.get("name") or str(cid))[:50])
                continue
            items.append(dict(ne=what, masaustu=int(ws), yer={"left": "sol", "right": "sag", "max": "buyut"}.get(wm.saved(n)[1], "")))
        items += [dict(ne=e, masaustu=max([i["masaustu"] for i in items], default=1), yer="") for e in a.get("ekle", [])]
        if not items:
            raise Hata("Kaydedilecek pencere yok; önce aç ya da ekle ile dosya ve site ver.")
        known[match or name] = items
        notes[match or name] = a.get("sonraki", "") or notes.get(match or name, "")
    elif match is None:
        raise Hata("Böyle bir düzen yok. Kayıtlı olanlar: " + (", ".join(known) or "yok"))
    elif op == "sil":
        del known[match]
    if op in ("kaydet", "sil"):
        store(LAYOUTS, json.dumps({k: dict(pencereler=v, sonraki=notes.get(k, "")) for k, v in known.items()}, ensure_ascii=False, indent=1))
        if op == "sil":
            return f"Silindi: {match}"
        return f"Kaydedildi: {name}: " + "; ".join(map(said, items)) + (". Adresi okunamadığı için kaydedilemeyen: " + ", ".join(missing) if missing else "")
    lines, used = [], set()
    for item in known[match]:
        try:                                                # every step is checked by the function that does it; one failure does not hide the others
            here = next((cid for cid, (ws, n) in windows().items() if cid not in used and not protected(n) and shows(n, item["ne"])), None)
            if here:
                cid = here
                if wm.minimized(lookup(cid)[1]):
                    window_action(dict(id=cid, eylem="geri"))
            else:
                desktop(dict(eylem="git", numara=item["masaustu"]))
                cid = int(re.search(r"id=(\d+)", open_app(dict(ne=item["ne"])))[1])
            used.add(cid)
            if lookup(cid)[0] != str(item["masaustu"]):
                window_action(dict(id=cid, eylem="tasi", masaustu=item["masaustu"]))
            if item["yer"] and item["yer"] != {"left": "sol", "right": "sag", "max": "buyut"}.get(wm.saved(lookup(cid)[1])[1]):
                window_action(dict(id=cid, eylem=item["yer"]))
            lines.append(("zaten açıktı: " if here else "açıldı: ") + said(item))
        except Hata as error:
            lines.append(f"OLMADI: {said(item)}: {error}")
    if any(line.startswith("OLMADI") for line in lines):
        raise Hata("Düzen tam açılamadı. Tekrar açmadan önce durum ile bak.\n" + "\n".join(lines))
    NOTE.clear()
    old = sum(line.startswith("zaten") for line in lines)
    NOTE["fis"] = f"“{match}” düzeni: {len(lines)} pencere yerinde görüldü ({old} zaten açıktı, {len(lines) - old} yeni açıldı)"
    if known[match]:
        desktop(dict(eylem="git", numara=known[match][0]["masaustu"]))
        NOTE["fis"] = f"“{match}” düzeni: {len(lines)} pencere yerinde görüldü ({old} zaten açıktı, {len(lines) - old} yeni açıldı)"
        NOTE.pop("geri", None)
    if notes.get(match):
        lines.append("Kullanıcının notu, sırada olan: " + notes[match])
    return "\n".join(lines)


def eye(order, seconds=12):
    """The shared session service (canli/canli.py): finds, points and presses with a cursor of its own."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "home"))
    try:
        import home_canli
    finally:
        sys.path.pop(0)
    answer = home_canli.order(order, seconds)
    if answer is None:
        raise Hata("Ekran gösterme servisi cevap vermedi (corridor-canli).")
    if answer.get("hata"):
        raise Hata(answer["hata"])
    return answer


def hands(a):
    kind = a.get("kip", "yap")
    out = eye({"op": "yap", "amac": a["amac"], "kip": kind, "yol": a.get("yol")}, 470)
    steps = "\n".join(f"- {s}" for s in out.get("adimlar", [])[-12:])
    if out.get("durum") == "onay":
        raise Hata(f"“{out.get('oge')}” için kullanıcının onayı gerekiyor; ona basmadım. Buraya kadar yapılanlar:\n{steps or '- (yok)'}\nKullanıcıya sor, evet derse `tikla` ile yalnız ona bas.")
    if not out.get("tamam"):
        raise Hata(f"{out.get('durum') or 'Tamamlanamadı.'}" + (f" Buraya kadar:\n{steps}" if steps else ""))
    did = [s for s in out.get("adimlar", []) if not s.startswith("HATA")]
    NOTE["fis"] = ("Gösterildi: " if kind == "goster" else "Ekranda yapıldı: ") + ("; ".join(did[-4:]) or out["durum"])
    return f"Tamamlandı, son ekran: {out['durum']}\n{steps}"


def press(a):
    hits = eye({"op": "bul", "soz": a["oge"], "bas": True}).get("yerler", [])
    if not hits:
        raise Hata("Öndeki pencerede bu adda basılacak bir şey görünmüyor. ekran ya da sayfa/arayuz oku ile bak; aşağıda kalmış olabilir.")
    if len(hits) > 1 and fold(hits[0]["metin"]) != fold(a["oge"]) or len(hits) > 1 and fold(hits[1]["metin"]) == fold(hits[0]["metin"]):
        eye({"op": "bul", "soz": a["oge"], "bas": True, "goster": True})
        raise Hata("Birden çok yer uyuyor, ekranda işaretledim: " + "; ".join(h["metin"][:50] for h in hits) + ". Hangisi olduğunu sor ya da tam adını ver.")
    hit = hits[0]
    check_label("arayuz", {"eylem": "bas", "ad": a["oge"], "pencere": 1}, hit["metin"])
    title = focused().get("name")
    first = eye({"op": "iz"}).get("iz")
    name = eye({"op": "bas", "id": hit["id"], "kutu": hit["kutu"], "ad": hit["metin"][:28]})["ad"]
    change, end = "", time.monotonic() + (1.6 if hit["rol"] == "link" else .7)
    while time.monotonic() < end:
        time.sleep(.12)
        if eye({"op": "iz"}).get("iz") != first:
            now = focused().get("name")
            change = f"öndeki pencere artık “{now}”" if now != title else ""
            break
    NOTE["fis"] = f"“{name[:50]}” öğesine basıldı"
    return f"“{name}” öğesine bastım." + (f"\n{change[:300]}" if change else "")


def show(a):
    out = eye({"op": "goster", "soz": a["oge"], **{k: a[k] for k in ("metin", "sekil", "duzeltme") if k in a}})
    if not out.get("bulundu"):
        raise Hata("Bu sözcükler ekranda görünmüyor; yanlış yeri göstermedim. Ekranda yazdığı gibi ver ya da ekran ile bak.")
    return f"Ekranda işaretledim: {out.get('metin') or a['oge']}"


# Her çağrı kısa ömürlü bir süreçte. Ana süreç yalnız son görüntünün geometrisini tutar.
ACTIONS = {"pencere": window_action, "masaustu": desktop, "ac": open_app, "sayfa": page,
           "arayuz": ui, "klavye": keyboard, "kamera": camera, "zorin": zorin, "windows": windows_door, "sunucu": server, "duzen": layout, "yap": hands, "tikla": press, "goster": show}
TIMEOUT = {"yap": 475, "tikla": 25, "goster": 15, "bekle": 300, "fare": 45, "ac": 18, "pencere": 45, "ekran": 12, "arayuz": 15, "sayfa": 45, "zorin": 350, "windows": 350, "kapi": 270, "sunucu": 350, "duzen": 65}
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def worker(name, args, frame, yes=None):
    validate(name, args)
    if yes:
        args = {**args, "onayli": yes}          # what the user has just said yes to; not a field the model could fill in
    if name not in ("kamera", "ses", "parlaklik") and not (name == "kapi" and args["eylem"] == "durum"):
        session()
    if name in ("fare", "klavye", "arayuz", "sayfa", "yap", "tikla"):
        with suppress(Hata, core.CoreError, OSError, IndexError):
            n = focused()
            NOTE["hedef"] = f"{identities(n)[0]} · “{(n.get('name') or '')[:60]}”"
    if name == "ekran":
        frame = {}
        value = capture(args, frame)
    elif name == "bekle":
        frame = {}
        value = wait_change(args, frame)
    elif name == "fare":
        value = mouse(args, frame)
    elif name == "windows":
        value, frame = with_board(windows_door(args), args)
    elif name in ACTIONS:
        value = ACTIONS[name](args)
    else:
        value = settings(name, args)
    return dict(content=[text(value)] if isinstance(value, str) else value, frame=frame, note=NOTE)


def run_worker():
    # The server may itself be killed with SIGKILL. Include helpers still in our session.
    import ctypes
    parent = int(os.environ.pop("ASISTAN_WORKER_PARENT"))
    if os.getpgrp() != os.getpid():
        raise SystemExit(1)
    signal.signal(signal.SIGTERM, lambda *_: os.killpg(0, signal.SIGKILL))
    # Linux PR_SET_PDEATHSIG. Check again in case the server died before prctl.
    if ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0) or os.getppid() != parent:
        raise SystemExit(1)
    os.environ.pop("LD_PRELOAD", None)
    with os.fdopen(os.dup(1), "w") as reply:
        os.dup2(2, 1)
        name, args, frame, *yes = json.load(sys.stdin)
        try:
            result = worker(name, args, frame, *yes)
        except (Hata, core.CoreError, home_tools.ToolError) as e:
            result = {"error": str(e)[:700], "frame": frame, "note": {k: v for k, v in NOTE.items() if k == "hedef"}}
        except (sp.TimeoutExpired, TimeoutError):
            result = {"error": "Zaman aşımı. Tekrarlamadan önce sonucu kontrol et."}
        except FileNotFoundError as e:
            result = {"error": f"{Path(e.filename or 'Yerel araç').name} bulunamadı."}
        except Exception as e:
            result = {"error": f"İşlem tamamlanamadı ({type(e).__name__}). Hedefi ve oturumu kontrol et."}
        json.dump(result, reply)


def isolated(name, args, frame, yes=None):
    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    env["ASISTAN_WORKER_PARENT"] = str(os.getpid())
    with sp.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--worker"],
                  stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, env=env, start_new_session=True) as p:
        try:
            seconds = keyboard_timeout(args) if name == "klavye" else TIMEOUT.get(name, 10)
            raw, _ = p.communicate(json.dumps([name, args, frame, yes]).encode(), timeout=seconds)
        except sp.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            raise Hata("Araç zaman aşımına uğradı. Tekrarlamadan önce sonucu kontrol et.") from None
        if p.returncode or not raw:
            raise Hata("Araç beklenmedik biçimde durdu. Sonucu kontrol et.")
        result = json.loads(raw)
    if name == "fare":
        for key in ("secili", "takilan"):
            frame.pop(key, None)
            if value := (result.get("frame") or {}).get(key):
                frame[key] = value
    if "error" in result:
        error = Hata(result["error"])
        error.note = result.get("note")
        raise error
    if name in ("ekran", "bekle") or name == "windows" and result["frame"]:
        kept = {k: frame[k] for k in ("secili", "takilan") if name == "ekran" and k in frame}
        frame.clear()
        frame.update(result["frame"], **kept)
    return result["content"], result.get("note") or {}


def rpc_error(rid, code, message):
    return dict(jsonrpc="2.0", id=rid, error=dict(code=code, message=message))


def handle(req, frame):
    if (not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str)
            or type(req.get("id")) not in (str, int, type(None))):
        return rpc_error(None, -32600, "Geçersiz JSON-RPC isteği.")
    if "id" not in req:
        return None
    rid, method, params = req["id"], req["method"], req.get("params", {})
    if not isinstance(params, dict):
        return rpc_error(rid, -32602, "Parametreler bir nesne olmalı.")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                      capabilities={"tools": {"listChanged": False}},
                      serverInfo=dict(name="masaustu", version="1.0"))
    elif method in ("ping", "notifications/initialized"):
        result = {}
    elif method == "tools/list":
        result = dict(tools=list(TOOLS.values()))
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments", {})
        try:
            if name == "ekran":
                for key in frame.keys() - {"secili", "takilan"}:
                    del frame[key]
            validate(name, args)
            content, note = isolated(name, args, frame, *([params["onayli"]] if isinstance(params.get("onayli"), str) else []))
            result = dict(content=content, isError=False, **({"_meta": {"asistan": note}} if note else {}))
        except Hata as e:
            result = dict(content=[text(str(e))], isError=True, **({"_meta": {"asistan": e.note}} if getattr(e, "note", None) else {}))
        except Exception:
            result = dict(content=[text("Araç çalıştırılamadı. Girdiyi ve oturumu kontrol et.")], isError=True)
    else:
        return rpc_error(rid, -32601, "Bilinmeyen yöntem.")
    return dict(jsonrpc="2.0", id=rid, result=result)


def invalid_number(_):
    raise ValueError


def serve():
    frame = {}
    for line in sys.stdin.buffer:
        try:
            req = json.loads(line.decode("utf-8"), parse_constant=invalid_number)
            reply = handle(req, frame)
        except (ValueError, RecursionError):
            reply = rpc_error(None, -32700, "JSON okunamadı.")
        except Exception:
            reply = rpc_error(None, -32603, "İstek işlenemedi.")
        if reply is not None:
            print(json.dumps(reply, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        run_worker()
    else:
        serve()
