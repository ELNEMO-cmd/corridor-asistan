"""Why did it not do that? The last requests in four steps: what was understood, which target was chosen, which tool was called, what really changed.
And one line in front of it: where it got stuck. Everything comes from what the program saw, nothing is asked from the model."""
import hashlib
import json
import re
import time
from pathlib import Path

from gunluk import clean
from ortak import store

BOOK = Path("son_istekler.json")                # beside the talk; only this user can read it
KEEP = 20
TOOLS = {"komut": "Terminal komutu", "dosya_oku": "Dosya okuma", "dosya_yaz": "Dosya yazma", "dosya_duzenle": "Dosya düzenleme", "web_oku": "İnternetten okuma", "sayfa": "Tarayıcı", "pencere": "Pencere",
         "masaustu": "Masaüstü", "ac": "Uygulama açma", "fare": "Fare", "klavye": "Klavye", "ekran": "Ekrana bakma", "durum": "Duruma bakma", "arayuz": "Uygulama düğmeleri", "kapi": "Zorin/Windows kapısı",
         "zorin": "Zorin'in içi", "windows": "Windows'un içi", "sunucu": "Sunucu", "ses": "Ses", "parlaklik": "Parlaklık", "pano": "Pano", "bildirim": "Bildirim", "duzen": "Pencere düzeni", "bekle": "Bekleme",
         "kamera": "Kamera", "hatirla": "Hafıza", "hatirlat": "Hatırlatıcı", "kisayol": "Kısayol", "sor": "Soru"}
NO_LEAVE = re.compile(r"onaylamad|izin yok|istemedi", re.I)
SLIP = re.compile(r"^(?:Eksik|Geçersiz) alan|ek alanlar|Araç şemasını", re.I)
NOT_SEEN = re.compile(r"göremiyorum|göremedim|bulamadım|bulamıyorum|görünmüyor|açık değil|\byok\b", re.I)
NO_TARGET = re.compile(r"\byok\b|bulunamad|bulunamıyor|eşleş|tam ad|açık değil|geçmiyor|odakta|önde bir|BOŞ|dışında|No such file|cannot find|ulaşılamıyor|birden çok", re.I)


def target(name, args, note):
    """What the step was aimed at: seen by the tool where it says so, else as it was told."""
    if note.get("hedef"):
        return note["hedef"]
    keys = {"pencere": ("id",), "masaustu": ("numara", "pencere"), "komut": (), "kapi": ("ad",), "sunucu": (), "bekle": ()}.get(name, ("ne", "yol", "adres", "pencere", "oge", "alan", "ad", "numara", "hucre", "hucre2"))
    said = [("öndeki pencere" if str(args[k]) == "odak" else "seçtiğin pencere" if str(args[k]) == "secili" else str(args[k])) for k in keys if args.get(k) not in (None, "", [])]
    return " · ".join(said)


def identity(name, args, goal, note):
    # The title and desktop may change between attempts. Keep raw fallback arguments out of the book.
    ids = re.findall(r"\bkimlik (\d+)\b", note.get("hedef") or "")
    if ids:
        goal = "kimlik " + ids[-1]
    elif name == "pencere" and str(args.get("id", "")).isdigit():
        goal = "kimlik " + str(args["id"])
    elif name == "pencere" and not note.get("hedef") and args.get("id") in ("odak", "secili"):
        goal = ""
    key = [name, args.get("eylem"), args.get("islem"), goal or args]
    if name in ("sayfa", "arayuz", "tikla", "windows", "zorin"):
        key.append({k: args[k] for k in ("oge", "alan", "ad", "rol", "sira") if k in args})
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()


def begin(raw, request, source):
    return {"zaman": time.strftime("%d.%m %H:%M"), "istek": raw[:600], "anlasilan": request[:600], "kaynak": source, "yol": "", "adimlar": [], "cevap": "", "hata": ""}


def step(story, name, args, note, kind, words, why):
    if len(story["adimlar"]) >= 60:
        del story["adimlar"][30]
    goal = target(name, args, note)
    story["adimlar"].append({"kimlik": identity(name, args, goal, note), "arac": name, "ne": " ".join(str(args[k])[:60] for k in ("eylem", "komut") if k in args)[:140], "hedef": goal[:160], "tur": kind, "sonuc": words[:200], "neden": why[:240]})


def stuck(story, wanted_action=True):
    where, sentence = place(story, wanted_action)
    if story["hata"] and where in ("HEDEF", "ARAÇ", "ONAY"):
        sentence += f" Başka yol aramak için modele de soramadım ({story['hata'].rstrip('.')})."
    return where, sentence


def place(story, wanted_action):
    """(where, one sentence). Where: MODEL, ONAY, HEDEF, ARAÇ, ANLAMA, SONUÇ or nothing."""
    steps = story["adimlar"]
    last = {}
    for s in steps:                                         # what failed and worked on a second try is no failure
        if not SLIP.search(s["neden"]):                     # a call the model wrote wrongly never reached the computer
            key = s.get("kimlik") or (s["arac"], s["ne"], s["hedef"])
            last.pop(key, None)
            last[key] = s
    failed = [s for s in last.values() if s["tur"] == "olmadı"]
    if story["hata"] and not failed:
        return "MODEL", f"Modelden cevap alamadım ({story['hata'].rstrip('.')})." + (" Ondan önceki adımlar yapıldı." if any(s["tur"] in ("oldu", "yapıldı") for s in steps) else " Hiçbir şeye dokunmadım.")
    if failed:
        s = failed[-1]
        label, why = TOOLS.get(s["arac"], s["arac"]), s["neden"].rstrip(".")
        if NO_LEAVE.search(s["neden"]):
            return "ONAY", f"{label} için onay verilmedi, o yüzden yapmadım."
        if NO_TARGET.search(s["neden"]):
            return "HEDEF", f"Ne yapacağımı biliyordum ama hedefi bulamadım: {why}."
        return "ARAÇ", f"Hedef belliydi, işlemin kendisi olmadı: {why}."
    if not any(s["tur"] in ("oldu", "yapıldı") for s in steps):
        if not wanted_action:
            return "", "Bu istekte yapılacak bir iş görmedim, yalnız cevap verdim."
        if steps and NOT_SEEN.search(story["cevap"]):
            return "HEDEF", "Ne istediğini anladım, baktım ama hedefi göremedim." + (" Sana ne yapacağımı sordum, cevabını bekliyorum." if story["cevap"].rstrip().endswith("?") else "")
        if story["cevap"].rstrip().endswith("?"):
            return "SORU", "Emin olamadım, sana sordum ve cevabını bekliyorum. Henüz bir şey yapmadım."
        return "ANLAMA", ("Yalnız baktım, bir şey yapmadım" if steps else "Hiçbir araç çağırmadım") + "; ne istediğini yanlış ya da eksik anladım. Biraz daha açık söyler misin?"
    if any(s["tur"] == "yapıldı" for s in last.values()) and not any(s["tur"] == "oldu" for s in last.values()):
        return "SONUÇ", "Adımlar hata vermeden bitti ama sonucu gözümle doğrulamadım; istediğin olmadıysa sorun burada."
    return "", "Takılan bir yer görünmüyor: iş yapıldı ve sonucu görüldü."


def text(story, wanted_action=True):
    story = clean(story)
    where, sentence = stuck(story, wanted_action)
    heard = {"heard": "sesle duydum", "typed": "yazdın"}.get(story["kaynak"], "")
    one = f"“{story['istek']}”" + (f" ({heard})" if heard else "")
    if story["anlasilan"] and story["anlasilan"] != story["istek"]:
        one += f" → “{story['anlasilan']}” olarak düzelttim"
    one += {"doğrudan": "\n   Cümleyi kendim tanıdım, modele sormadım.", "model": "\n   Ne yapılacağına model karar verdi."}.get(story["yol"], "")
    acts = [s for s in story["adimlar"] if s["tur"] != "bakıldı"] or story["adimlar"]
    goals = list(dict.fromkeys(s["hedef"] for s in acts if s["hedef"]))
    calls = []
    for s in story["adimlar"]:
        call = TOOLS.get(s["arac"], s["arac"]) + (" · " + s["ne"] if s["ne"] else "")
        if s["tur"] == "olmadı" and len(goals) > 1 and s["hedef"]:
            call += " · " + s["hedef"]
        calls.append(call + (" ✗" if s["tur"] == "olmadı" else " (baktı)" if s["tur"] == "bakıldı" else " ✓"))
    short = lambda rows, n: rows if len(rows) <= n else rows[:n//2] + [f"… {len(rows)-n} adım daha"] + rows[-(n-n//2):]
    changed = [("✓ " if s["tur"] == "oldu" else "• (doğrulanmadı) ") + s["sonuc"] for s in story["adimlar"] if s["tur"] in ("oldu", "yapıldı")]
    block = lambda rows, none: "\n".join("   " + r for r in rows) if rows else "   " + none
    return "\n".join([(f"{where}: " if where else "") + sentence, "", "1. Ne anladım", "   " + one, "2. Hangi hedefi seçtim", block(short(goals, 4), "Hedef seçmedim."),
                      "3. Hangi aracı çağırdım", block(short(calls, 6), "Araç çağırmadım."), "4. Gerçekte ne değişti", block(short(changed, 5), "Hiçbir şey.")])


def keep(story):
    try:
        book = json.loads(BOOK.read_text())
        book = book if isinstance(book, list) else []
    except (OSError, ValueError):
        book = []
    store(str(BOOK), json.dumps(clean((book + [story])[-KEEP:]), ensure_ascii=False))


def last():
    try:
        book = json.loads(BOOK.read_text())
        return clean(book[-1]) if isinstance(book, list) and book and isinstance(book[-1], dict) else None
    except (OSError, ValueError):
        return None
