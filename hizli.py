"""Clear everyday sentences that need no model: "terminali aç", "bu pencereyi ikinci masaüstüne taşı", "sesi kapat".

read(text) gives the steps [(tool, arguments, what to say)] only when the WHOLE sentence is understood. Anything else, also a sentence
of which one half is clear, goes to the model as before. The steps run through the same tools, permissions and history as the model's."""
import re
from difflib import SequenceMatcher
from pathlib import Path

APPS = {"terminal": "Alacritty", "uçbirim": "Alacritty", "konsol": "Alacritty", "tarayıcı": "Brave", "brave": "Brave", "internet": "Brave",
        "chatgpt": "chatgpt", "chat gpt": "chatgpt", "codex": "chatgpt", "claude": "claude-desktop", "antigravity": "antigravity"}
# Inside a virtual machine, by the names both helpers know.
INSIDE = {"hesap makinesi": "hesap makinesi", "not defteri": "not defteri", "ayarlar": "ayarlar", "dosyalar": "dosyalar", "dosya yöneticisi": "dosya yoneticisi",
          "tarayıcı": "tarayici", "terminal": "ucbirim", "takvim": "takvim"}
ORDINAL = "birinci ikinci üçüncü dördüncü beşinci altıncı yedinci sekizinci dokuzuncu onuncu".split()
ONES = {w: i for i, w in enumerate("sıfır bir iki üç dört beş altı yedi sekiz dokuz".split())}
TENS = {w: 10 * i for i, w in enumerate("on yirmi otuz kırk elli altmış yetmiş seksen doksan yüz".split(), 1)}
SUFFIX = r"(?:'?(?:y?[ıiuü]|n[ıiuü]))?"
WORDS = "|".join([*TENS, *ONES])
PERCENT = rf"(?:yüzde |%\s?)?(\d{{1,3}}|(?:{WORDS})(?: ?(?:{WORDS}))?)(?: ?%)?(?:'?(?:y?[ae]|n?[ae]))?"
DESK = r"(\d{1,2})(?:\.|'?(?:[ıiuü]nc[ıiuü]))?|(" + "|".join(ORDINAL) + ")"
PLACE = r"(?:masaüstü|masa üstü|ekran|çalışma alanı)(?:n?[ae]|y[ae])?"
THIS = r"(?:bu|şu|şu anki|öndeki|açık olan)? ?pencerey?i"
PICKED = r"(?:bunu|şunu|(?:seçili|seçtiğim|işaretlediğim) (?:pencereyi|olanı))"       # only the window that was pointed at
POLITE = re.compile(r"\b(?:lütfen|hemen|hadi|haydi|bi|bana|şimdi|asistan|jarvis|abi|rica etsem|bir zahmet)\b")
POWER = Path("/sys/class/power_supply")


def battery():
    for folder in POWER.glob("BAT*"):
        try:
            level = (folder / "capacity").read_text().strip()
        except OSError:
            continue
        try:
            state = (folder / "status").read_text().strip()
        except OSError:
            return f"Pil %{level}."
        return f"Pil %{level}" + {"Charging": ", şarj oluyor.", "Discharging": ", pilden çalışıyor.", "Full": ", dolu."}.get(state, ", kablo takılı; %80'de bilerek durduruluyor." if level == "80" else ", kablo takılı.")
    return "Pil bilgisini okuyamadım."


def number(word):
    if word.isdigit():
        return int(word)
    parts = re.findall(WORDS, word)
    if len(parts) == 2 and (parts[0] not in TENS or parts[1] not in ONES or not ONES[parts[1]]):
        return None
    return sum({**ONES, **TENS}[p] for p in parts) if "".join(parts) == word.replace(" ", "") else None


def desk(match, first=1):
    n = int(match[first]) if match[first] else ORDINAL.index(match[first + 1]) + 1
    return n if 1 <= n <= 99 else None


# On the screen of a virtual machine these names mean the programs in there; what exists only on the laptop is opened on the laptop.
THERE = {**INSIDE, "internet": "tarayici", "uçbirim": "ucbirim", "konsol": "ucbirim", "brave": "tarayici"}
HERE = r"(?:corridor'?da|koridor'?da|laptop'?ta) "


def one(s, where=""):
    if where in ("zorin", "windows"):
        m = re.fullmatch(r"(?:yeni |bir )*(" + "|".join(sorted(THERE, key=len, reverse=True)) + rf"){SUFFIX}(?: penceresi| uygulamasını)? (?:aç|açar mısın|açsana|açıver)", s)
        if m:
            return where, {"eylem": "ac", "ne": THERE[m[1]]}, f"{where.capitalize()}'{'ta' if where == 'windows' else 'de'} {m[1]} açık."
        if re.search(r"pencerey?i|\bbunu\b|\bşunu\b", s):
            return None                                     # its windows are not the laptop's; the model looks inside
    s = re.sub("^" + HERE, "", s)
    m = re.fullmatch(rf"(?:{DESK}) (?:masaüstü|masa üstü|ekran)", s)
    if m and (n := desk(m)):
        return "masaustu", {"eylem": "git", "numara": n}, f"{n}. masaüstündesin."
    m = re.fullmatch(r"(?:yeni |bir )*(" + "|".join(sorted(APPS, key=len, reverse=True)) + rf"){SUFFIX}(?: penceresi| uygulamasını)? (?:aç|açar mısın|açsana|açıver)", s)
    if m:
        return "ac", {"ne": APPS[m[1]]}, f"{m[1].capitalize()} açık."
    m = re.fullmatch(r"(windows|zorin)(?:'?[ıiuü]n)?(?:'?(?:a|e|ya|ye)| ekranın[ae]) (?:geç|git|dön)|(windows|zorin)(?:'?[ıiuü])? göster", s)
    if m:
        door = m[1] or m[2]
        return "kapi", {"ad": door, "eylem": "goster"}, f"{door.capitalize()} ekranındasın."
    m = re.fullmatch(r"(?:(?:o )?kapanınca |açılınca )?(windows|zorin)(?:'?[ıiuü])? (aç|başlat|kapat|durdur)", s)
    if m:
        up = m[2] in ("aç", "başlat")
        return "kapi", {"ad": m[1], "eylem": "ac" if up else "kapat"}, f"{m[1].capitalize()} {'açıldı' if up else 'kapandı'}."
    m = re.fullmatch(r"(windows|zorin)'?(?:ta|da|te|de) (?:yeni |bir )*(" + "|".join(sorted(INSIDE, key=len, reverse=True)) + rf"){SUFFIX}(?: penceresi| uygulamasını)? (?:aç|açar mısın|açsana|açıver)", s)
    if m:
        return m[1], {"eylem": "ac", "ne": INSIDE[m[2]]}, f"{m[1].capitalize()}'{'ta' if m[1] == 'windows' else 'de'} {m[2]} açık."
    m = re.fullmatch(rf"{PICKED} (?:{DESK}) {PLACE} (?:taşı|gönder|al|at|götür|yolla)", s)
    if m and (n := desk(m)):
        return "pencere", {"eylem": "tasi", "id": "secili", "masaustu": n}, f"Seçtiğin pencere {n}. masaüstünde."
    m = re.fullmatch(rf"{PICKED} (?:(sol|sağ)(?:a| tarafa| yarıya)? ?(?:al|yasla|koy|taşı|yerleştir)|(küçült|büyüt|kapat|tam ekran yap))", s)
    if m:
        op = {"sol": "sol", "sağ": "sag", "küçült": "kucult", "büyüt": "buyut", "tam ekran yap": "buyut", "kapat": "kapat"}[m[1] or m[2]]
        return "pencere", {"eylem": op, "id": "secili"}, "Seçtiğin pencere " + {"sol": "sol yarıda.", "sag": "sağ yarıda.", "kucult": "küçüldü.", "buyut": "büyüdü.", "kapat": "kapandı."}[op]
    m = re.fullmatch(rf"{THIS} (?:{DESK}) {PLACE} (?:taşı|gönder|al|at|götür|yolla)", s)
    if m and (n := desk(m)):
        return "pencere", {"eylem": "tasi", "id": "odak", "masaustu": n}, f"Pencere {n}. masaüstünde."
    m = re.fullmatch(rf"{THIS} (sol|sağ)(?:a| tarafa| yarıya)? ?(?:al|yasla|koy|taşı|yerleştir)", s)
    if m:
        return "pencere", {"eylem": "sol" if m[1] == "sol" else "sag", "id": "odak"}, f"Pencere {m[1]} yarıda."
    m = re.fullmatch(rf"{THIS} (küçült|büyüt|kapat|tam ekran yap)", s)
    if m:
        op = {"küçült": "kucult", "büyüt": "buyut", "tam ekran yap": "buyut", "kapat": "kapat"}[m[1]]
        return "pencere", {"eylem": op, "id": "odak"}, {"kucult": "Pencereyi küçülttüm.", "buyut": "Pencereyi büyüttüm.", "kapat": "Pencereyi kapattım."}[op]
    m = re.fullmatch(rf"(?:{DESK}) {PLACE} (?:geç|git|dön)", s)
    if m and (n := desk(m)):
        return "masaustu", {"eylem": "git", "numara": n}, f"{n}. masaüstündesin."
    if re.fullmatch(r"(?:ana ekrana|ana sayfaya|home'?a|eve) (?:dön|git|geç)", s):
        return "masaustu", {"eylem": "git", "numara": "home"}, "Ana ekrandasın."
    if re.fullmatch(r"(?:sesi|hoparlörü) (?:kapat|kes|sustur)|(?:sesi )?sessize al", s):
        return "ses", {"sessiz": True}, "Sesi kapattım."
    if re.fullmatch(r"(?:sesi|hoparlörü) (?:geri )?aç|sessizden çıkar", s):
        return "ses", {"sessiz": False}, "Sesi açtım."
    m = re.fullmatch(r"(sesi|parlaklığı|ekran parlaklığını) (?:biraz |az |birazcık )?(kıs|azalt|düşür|yükselt|artır|arttır|aç)", s)
    if m:
        if m[1] == "sesi" and m[2] == "aç":
            return "ses", {"fark": 10, "sessiz": False}, "Ses %{yuzde}."
        return "ses" if m[1] == "sesi" else "parlaklik", {"fark": -10 if m[2] in ("kıs", "azalt", "düşür") else 10}, ("Ses" if m[1] == "sesi" else "Parlaklık") + " %{yuzde}."
    m = re.fullmatch(rf"(sesi|ses seviyesini|parlaklığı|ekran parlaklığını) {PERCENT} (?:yap|getir|ayarla|çek|al)", s)
    if m and (n := number(m[2])) is not None and n <= 100:
        return "ses" if m[1].startswith("ses") else "parlaklik", {"yuzde": n}, ("Ses" if m[1].startswith("ses") else "Parlaklık") + " %{yuzde}."
    if re.fullmatch(r"(?:şu an )?saat (?:kaç|kaçtır|kaç oldu)(?: acaba)?", s):
        return "saat", {}, ""
    if re.fullmatch(r"(?:pil|şarj) (?:ne kadar|yüzde kaç|kaç|nasıl|durumu|ne durumda)(?: kaldı)?", s):
        return "pil", {}, ""
    m = re.fullmatch(r"(zorin|windows)(?:'?[ıiu]n)? (?:şu an )?(?:açık|kapalı|çalışıyor) m[ıiuü]", s)
    if m:
        return "kapi_sor", {"ad": m[1]}, ""
    if re.fullmatch(r"(?:peki )?(?:niye|neden) (?:çalışmadı|olmadı|yapmadın|yapamadın|yapmadı|yapamadı|öyle yaptın|yanlış yaptın)|ne anladın|(?:benden )?ne anladın|son iste(?:ği|k) (?:göster|açıkla|ne oldu)|son isteğe ne oldu", s):
        return "neden", {}, ""
    if re.fullmatch(r"(?:niye|neden) çalışmıyor|sistem durumu(?: nasıl)?|durumun nasıl|her şey çalışıyor mu", s):
        return "durum_ozeti", {}, ""
    if re.fullmatch(r"(?:son (?:yaptığını|işlemi) |yaptığını |bunu )?geri al", s):
        return "geri_al", {}, ""


# Similarity alone must never turn another word into an action ("geri kal").
KNOWN = ("saat kaç", "pil ne kadar", "niye çalışmadı")
CORRECTIONS = {"gevi all": "geri al", "geri alın": "geri al", "sesi küs": "sesi kıs", "ana ekrana döb": "ana ekrana dön"}
VOWELS = str.maketrans("üöıâîû", "uoiaiu")


def heard(text):
    """Whisper repeats short sentences. A correction or a different number must survive intact."""
    plain = lambda t: " ".join(t.replace("I", "ı").replace("İ", "i").lower().strip(" .!?").split())
    alike = lambda a, b: SequenceMatcher(None, a.translate(VOWELS), b.translate(VOWELS)).ratio()
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if plain(p)]
    if not parts or any(len(p) > 40 for p in parts):
        return text
    # "Saat kaçta?" and "pil ne kadardı?" have a different meaning even in a repeated phrase.
    if any(plain(p).startswith(k) and plain(p) != k for p in parts for k in KNOWN):
        return text
    said = plain(parts[0])
    if len(parts) > 1:
        if all(plain(p) == said for p in parts[1:]) or (
                said in KNOWN and all(alike(said, plain(p)) >= .7 for p in parts[1:])):
            text = parts[0]
        else:
            return text
    if read(text):
        return text
    if said in CORRECTIONS:
        return CORRECTIONS[said]
    # Said fast, "tarayıcıyı aç" arrives as "treygi aç", "treyji aç": the consonants are still there.
    m = re.fullmatch(r"(\w{4,10})(?: aç)", said)
    if m:
        bones = lambda w: re.sub(r"y$", "", re.sub(r"[aeıioöuü]", "", w).translate(str.maketrans("gjç", "ccc")))
        for name, right in (("tarayıcı", "tarayıcıyı aç"), ("terminal", "terminali aç")):
            if bones(m[1]) == bones(name):
                return right
    ranked = sorted(((alike(said, k), k) for k in KNOWN), reverse=True)
    (best, name), (second, _) = ranked[:2]
    return name if best >= .8 and best - second >= .06 else text


# What Whisper writes when it has understood nothing.
NOISE = re.compile(r"(?:izlediğiniz için teşekkür(?:ler| ederim)|altyazı m\.? ?k\.?|abone ol(?:mayı unutmayın)?|(?:teşekkürler[.! ]*){2,}|bir sonraki videoda görüşmek üzere|herhangi bir şey söyledi ona)[.! ]*", re.I)


# The same inside of a real sentence: "Hayır, niye kapattın? Altyazı M.K." The rest was said, this was not.
GHOST = re.compile(r"\s*\b(?:altyazı\s+m\.?\s?k\.?|izlediğiniz için teşekkür(?:ler| ederim)|abone ol(?:mayı unutmayın)|bir sonraki videoda görüşmek üzere)(?!\w)[.! ]*", re.I)


def without_ghosts(text):
    return " ".join(GHOST.sub(" ", text).split())


# "Tamamdır, teşekkürler", "kapat", "dur": the talk is over. Whole sentence only: "sesi kapat" or "tamam, şimdi haritayı aç" is a request.
_BYE = (r"kapat(?:abilirsin|sana|ıver|ın)?(?: (?:kendini|çeneni))?|kapan(?:abilirsin|sana)?|kapa(?:sana)?(?: (?:kendini|çeneni))?|(?:kendini|çeneni|konuşmayı|mikrofonu|dinlemeyi|sohbeti) (?:kapat|kapa|kes|bitir|bırak)(?:sana|ır mısın|abilirsin)?|"
        r"sus(?:sana|abilirsin|ar mısın)?|kes(?:sene)?(?: (?:sesini|artık))?|sesini kes|yeter(?:li)?|görüşürüz|görüşmek üzere|hoşça ?kal|güle güle|iyi geceler|kendine iyi bak|bye(?: bye)?|bay ?bay|çav|çao|"
        r"siktir(?: ?ol)?(?: ?(?:git|yiğit|yit|et))?|defol(?: ?git)?|git(?:sene)?|gidebilirsin|çık(?: git)?|çıkabilirsin|kaybol|yok ol|çekil(?: git)?|"
        r"(?:beni )?dinleme(?:yi (?:bırak|kes|kapat))?")
_END = (_BYE + r"|teşekkür(?:ler| ederim| ettim)?|sağ ?ol(?:un|asın)?|eyvallah|eline sağlık|bu kadar(?: yeter(?:li)?)?|"
        r"dur(?:abilirsin|sana)?|bitti|boş ?ver|vazgeçtim|iptal(?: et)?|gerek (?:yok|kalmadı)|"
        r"başka (?:bir )?(?:şey|isteğim|sorum) yok|yok başka(?: bir şey)?|hepsi bu(?: kadar)?")
_SOFT = (r"tamam(?:dır|dir)?|peki|oldu|olur|okey|ok|iyi|güzel|süper|harika|evet|hayır|yok|çok|artık|şimdilik|jarvis|hey|asistan|abi|hadi|haydi|lütfen|sana|bana|için|her şey|"
         r"göreceğiz|görürüz|bakarız|anladım|anlaştık|neyse|aynen|o zaman|ya|yaa|be|lan|kanka|kardeşim|canım|dostum|hocam|aslanım|işte|öyle|ha|he|hı|bi|bir|job|bu")       # job: what "bye" arrives as
ENDING = re.compile(rf"(?:(?:{_SOFT}|{_END})(?:\s+|$))+")
_HARD = re.compile(rf"\b(?:{_END})\b|^(?:hey |jarvis )*(?:tamam(?:dır|dir)?|peki|yok|hayır)(?: jarvis)?$|\b(?:hadi|haydi) job\b")
_CLEAR = re.compile(rf"\b(?:{_BYE}|teşekkür(?:ler| ederim))\b")
# Somewhere in it stands a word people end a talk with. Whether they do is then asked of the quick decision model (yerel_beyin.leaving).
PARTING = re.compile(rf"\b(?:{_BYE}|teşekkür\w*|sağ ?ol\w*|eyvallah|bu kadar|boş ?ver|vazgeçtim|bitti|tamamdır)\b")


def _plain(text):
    return " ".join(re.sub(r"[^\w\s]", " ", without_ghosts(text).replace("İ", "i").replace("I", "ı").lower()).split())


def ending(text, clear=False):
    """True when the whole utterance only ends the conversation. clear: also while the user may still be speaking, so not for a mere "tamam"."""
    s = _plain(text)
    return bool(s) and len(s) <= 90 and bool(ENDING.fullmatch(s)) and bool((_CLEAR if clear else _HARD).search(s))


def parting(text):
    """Not plainly the end, but it may be: (True, sure when nobody can be asked)."""
    s = _plain(text)
    if not s or len(s) > 200 or not PARTING.search(s):
        return False, False
    last = [p for p in map(_plain, re.split(r"[.!?…]+", without_ghosts(text))) if p][-1]
    return True, ending(last, True)


def agreed(text, last=False):
    """The answer to "shall I?": True, False, or None when it is neither. "Tamam" is also how the user ends a talk, so it only counts when asked again."""
    s = re.sub(r"\b(evet|hayır)[ıi]\b", r"\1", _plain(text))       # a short word alone is often written down with a vowel too many
    if re.search(r"\b(?:hayır|yok|olmaz|istemiyorum|istemem|sakın|dur|iptal|vazgeç\w*|boş ?ver|bekle|\w+m[ae](?:sın|y[ıi]n(?:[ıi]z)?)?|onaylamıyorum|değil\w*|no)\b", s):
        return False
    if "?" in text:
        return None
    # The entire answer must be affirmative, even on the second try.
    yes = r"evet|aynen|olur|tabii?(?: ki)?|elbette|eminim|he|hı hı|yes"
    action = (r"onaylıyorum|onay veriyorum|yap(?:abilirsin|sana|ın)?|kapat(?:abilirsin|ın)?|"
              r"sil(?:ebilirsin|in)?|gönder(?:ebilirsin|in)?|bas|devam(?: et)?|çalıştır|al")
    if re.fullmatch(rf"(?:{yes})(?: tamam| lütfen)?|(?:(?:{yes}|tamam) )?"
                    rf"(?:lütfen |hay?di (?!kapat))?(?:{action})(?: gitsin| lütfen)?", s):
        return True
    if ending(text, clear=True):
        return False
    return True if last and re.fullmatch(r"tamam(?:dır|dir)?|ok|okey|peki", s) else None


BRAVE = {"brave", "brave-browser", "com.brave.browser"}
BROWSERS = BRAVE | {"firefox", "org.mozilla.firefox", "chromium", "org.chromium.chromium",
                    "google-chrome", "com.google.chrome", "microsoft-edge", "vivaldi"}
TERMINALS = {"alacritty", "foot", "kitty", "org.gnome.terminal", "org.gnome.ptyxis", "org.wezfurlong.wezterm", "com.mitchellh.ghostty", "xterm"}
PAGE_KEYS = {"yeni_sekme": "ctrl+t", "onceki_sekme": "ctrl+Page_Up", "sonraki_sekme": "ctrl+Page_Down",
             "geri": "alt+Left", "ileri": "alt+Right", "yenile": "ctrl+r"}
BROWSER_COMMANDS = {
    r"(?:bir )?yeni (?:bir )?sekme(?: aç(?:sana|ıver|ın)?)?": ("yeni_sekme", "Yeni sekme açtım."),
    r"(?:(?:bu|şu|aktif|öndeki) )?sekmeyi kapat(?:sana|ın)?": ("ctrl+w", "Sekmeyi kapattım."),
    r"(?:(?:son )?kapattığım|kapanan|kapalı) sekmeyi (?:geri |yeniden )?aç(?:sana|ın)?": ("ctrl+shift+t", "Sekmeyi geri açtım."),
    r"(?:bir )?sonraki sekme(?:ye (?:geç|git)(?:sene)?)?": ("sonraki_sekme", "Sonraki sekmedesin."),
    r"(?:bir )?önceki sekme(?:ye (?:geç|git|dön)(?:sene)?)?": ("onceki_sekme", "Önceki sekmedesin."),
    r"(?:sayfayı )?(?:biraz |birazcık )?aşağı(?:ya)? (?:kaydır(?:sana|ın)?|in(?:sene)?)": ("Page_Down", "Aşağı kaydırdım."),
    r"(?:sayfayı )?(?:biraz |birazcık )?yukarı(?:ya)? (?:kaydır|çık)(?:sana|ın)?": ("Page_Up", "Yukarı kaydırdım."),
    r"sayfanın başına (?:git|dön|geç)(?:sene)?": ("ctrl+Home", "Sayfanın başındasın."),
    r"sayfanın sonuna (?:git|geç)(?:sene)?": ("ctrl+End", "Sayfanın sonundasın."),
    r"geri(?:ye)? (?:git|dön)(?:sene)?": ("geri", "Geri döndüm."),
    r"ileri(?:ye)? git(?:sene)?": ("ileri", "İleri gittim."),
    r"(?:(?:bu|şu) )?sayfayı yenile(?:sene|yin)?": ("yenile", "Sayfayı yeniledim."),
}
EDIT_COMMANDS = {
    r"kopyala(?:sana|yın)?": ("ctrl+c", "Kopyaladım."),
    r"yapıştır(?:sana|ın)?": ("ctrl+v", "Yapıştırdım."),
    r"yinele(?:sene|yin)?": ("ctrl+y", "Yineledim."),
    r"tümünü seç(?:sene|in)?": ("ctrl+a", "Tümünü seçtim."),
}


def front_command(s, front):
    if re.fullmatch(r"tam ekran yap(?:sana|ın)?", s):
        return "pencere", {"eylem": "buyut", "id": "odak"}, "Pencereyi büyüttüm."
    if re.fullmatch(r"tam ekrandan çık(?:sana|ın)?", s):
        return "pencere", {"eylem": "geri", "id": "odak"}, "Pencereyi eski boyutuna getirdim."
    for pattern, (key, words) in EDIT_COMMANDS.items():
        if re.fullmatch(pattern, s):
            app = (front() if callable(front) else front or "").lower()
            if app in TERMINALS:            # there ctrl+c ends the running program and ctrl+v types a sign
                key = {"ctrl+c": "ctrl+shift+c", "ctrl+v": "ctrl+shift+v"}.get(key)
            return ("klavye", {"tuslar": key}, words) if key else None
    for pattern, (op, words) in BROWSER_COMMANDS.items():
        if re.fullmatch(pattern, s):
            app = (front() if callable(front) else front or "").lower()
            if app not in BROWSERS:
                return None
            if app in BRAVE and op in PAGE_KEYS:
                return "sayfa", {"eylem": "islem", "islem": op}, words
            return "klavye", {"tuslar": PAGE_KEYS.get(op, op)}, words


def after(where, name, args):
    """Desktop after a successful step."""
    if name == "masaustu":
        return ""
    if name == "kapi":
        if args["eylem"] in ("ac", "goster"):
            return args["ad"]
        if args["eylem"] == "kapat" and args["ad"] == where:
            return ""
    return where


def read(text, where="", front=""):
    raw = " ".join(text.strip(" .!?").split())
    if len(raw) <= 160:
        m = re.fullmatch(rf"(?:lütfen )?(?:bana )?(\d{{1,8}}|(?:{WORDS})(?: (?:{WORDS}))?) dakika sonra (?:bana )?([^,;!?.]+) hatırlat", raw, re.I)
        if m and not re.search(r"\b(?:sonra|ardından|hatırlat)\b", m[2], re.I):
            minutes = number(m[1].replace("İ", "i").replace("I", "ı").lower())
            if minutes is not None:
                return [("hatirlat", {"eylem": "ekle", "metin": m[2], "dakika": minutes}, "")]
    s = text.replace("I", "ı").replace("İ", "i").lower().replace("’", "'")
    s = re.sub(r"(?:\s*,)+", ",", " ".join(POLITE.sub(" ", re.sub(r"[.!?]+(?=\s|$)(?<!\d\.)", ",", s)).split())).strip(" ,;")
    if not s or len(s) > 160:
        return None
    # Match only the complete request, never individual clauses.
    if not where and "?" not in text and (step := front_command(s, front)):
        return [step]
    if s == "hatırlatmalarım neler":
        return [("hatirlat", {"eylem": "liste"}, "")]
    if s == "yerel modele geç":
        return [("model", {"yol": "yerel"}, "")]
    if s in ("api'ye dön", "apiye dön", "apı'ye dön", "apıye dön"):
        return [("model", {"yol": "api"}, "")]
    parts = [p.strip(" ,;") for p in re.split(r",|;|\b(?:ve|sonra|ardından|ondan sonra)\b", s)]
    if not parts[0] or not parts[-1]:
        return None
    steps = []
    for part in filter(None, parts):
        step = one(part, where)
        if not step:
            return None
        steps.append(step)
        where = after(where, *step[:2])
    if "?" in text and any(step[0] == "geri_al" for step in steps):
        return None
    return steps if steps and (len(steps) == 1 or all(x[0] not in ("geri_al", "durum_ozeti", "neden", "saat", "pil", "kapi_sor") for x in steps)) else None
