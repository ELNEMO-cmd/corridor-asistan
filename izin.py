"""Araç çağrılarının statik izin denetimi. Dosya açmaz, komut çalıştırmaz."""

import ast
import fnmatch
import json
import os
import posixpath
import re
import unicodedata
from urllib.parse import unquote


_HOME = os.environ.get("HOME", "/home/kullanici").rstrip("/")
_LIMIT = 65536
_UNKNOWN = "\0"  # Girdide NUL kabul edilmez. Çözülemeyen genişletmeler için.
_GLOB = "\0kalıp\0"
_OUTPUT = "\0çıktı\0"  # İç komut denetlendi, ürettiği metin bilinmiyor.
_ALLOW = ("izin", "İşlem yalnızca bilgi okuyor.")
_UNCLEAR = ("sor", "İşlemin etkisi güvenle belirlenemedi.")


def _fold(text):
    text = unicodedata.normalize("NFKD", text.casefold()).replace("ı", "i")
    return "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cf"))


def _words(text):
    return " ".join(re.findall(r"[a-z0-9]+", _fold(text)))


# Bir argümanın içinde (ör. --file=..., URL veya program metni) de aranır.
_SECRET = re.compile(
    r"(?<![a-z0-9])(?:"
    r"\.git-credentials\b|\.npmrc\b|"
    r"\.credentials|\.gnupg\b|\.env(?:\b|rc\b)|\.netrc\b|\.kaggle\b|"
    r"\.aws/+credentials\b|\.config/+laya-asistan/+token\b|"
    r"auth\.json\b|backup\.pass\b|assistant\.token\b|keyrings?\b|"
    r"cookies(?:\.sqlite)?\b|login[ _-]+data\b|local[ _-]+state\b|logins\.json\b|"
    r"id_(?:rsa|ed25519|dsa|ecdsa|ed448)(?:_sk)?\b(?!\.pub\b)|"
    r"kaggle\.json\b|api[-_. ]?(?:keys?|token)(?:\b|_)|kaggle[-_.\/](?:key|access_token)\b|"
    r"(?:openai|anthropic|gemini|github|kaggle)[_-](?:token|key)\b)"
    r"|\.(?:pem|key)\b|/+etc/+(?:g?shadow)\b|/proc/(?:self|\d+)/(?:environ|cmdline|mem|fd|root)\b"
    r"|-----begin [a-z0-9 ]*private key-----"
)
_PRIVATE = re.compile(r"(?:^|/)(?:\.config/corridor|\.local/(?:share|state)/(?:corridor(?:-local)?|codex))(?:/|$)")
_SSH = re.compile(r"(?:^|/)\.ssh/+([^/\s'\";|&<>]+)")
_PUBLIC = re.compile(r"(?:[^/]+\.pub|config|known_hosts2?|authorized_keys2?|environment|config\.d)$")
_GLOB_NAMES = (".env", ".credentials", ".gnupg", "auth.json", "backup.pass", "assistant.token",
               "keyrings", "cookies", "login data", "local state", "kaggle.json", "api_key",
               "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "x.key", "x.pem")


class _Denied(Exception):
    """Ret kesin sonuçtur. Bir sonraki adım kararı hafifletemez."""


def _deny_secret():
    raise _Denied("Bu işlem özel anahtar, kimlik bilgisi veya oturum sırrına erişebilir.")


def _secret(text):
    if not text:
        return
    s = _fold(unquote(text)).replace("\\ ", " ").replace("\\", "/")
    if _SECRET.search(s):
        _deny_secret()
    for match in _SSH.finditer(s):
        name = match[1].rstrip("),:}]")
        if name not in (".", "..") and not _PUBLIC.fullmatch(name):
            _deny_secret()


def _glob_secret(path):
    """Diske bakmadan, bilinen adları hedefleyen kabuk kalıplarını denetle."""
    if not any(c in path for c in "*?["):
        return
    parts = _fold(path).split("/")
    for i, part in enumerate(parts):
        if not any(c in part for c in "*?[") or len(part) > 256:
            continue
        def matches(name):
            return fnmatch.fnmatchcase(name, part)
        if (matches("etc") and i + 1 < len(parts) and
                (part != "*" or parts[i + 1] != "*") and fnmatch.fnmatchcase("shadow", parts[i + 1])):
            _deny_secret()
        if i and parts[i - 1] == "etc" and matches("shadow"):
            _deny_secret()
        if part.startswith(".") and matches(".ssh") and i + 1 < len(parts):
            if not _PUBLIC.fullmatch(parts[i + 1]):
                _deny_secret()
        # Düz '*' her sıradan dizin listesini engellememeli.
        if part not in ("*.json", "*.pass", "*.token") and (
                part.startswith(".") or len(part.strip("*?")) >= 2):
            if any(matches(name) for name in _GLOB_NAMES):
                _deny_secret()
            if re.search(r"\.(?:k[e?*]y|ke[?*]|[?*]ey|p[e?*]m|pe[?*]|[?*]em)$", part):
                _deny_secret()


def _scan(data, depth=0):
    if depth > 16:
        raise ValueError
    if isinstance(data, str):
        if "\0" in data or len(data) > _LIMIT:
            raise ValueError
        _secret(data)
        if any(c in data for c in "*?["):
            for word in re.split(r"""[\s"'=;&|()<>]+""", data):
                _glob_secret(word)
    elif isinstance(data, (tuple, list, dict)):
        for value in (data.values() if isinstance(data, dict) else data):
            _scan(value, depth + 1)


def _path(name, cwd):
    name = re.sub(r"^\$(?:HOME\b|\{HOME\})", "~", name)
    if name == "~" or name.startswith("~/"):
        name = _HOME + name[1:]
    return posixpath.normpath(posixpath.join(cwd, name))


def _check_path(name, cwd):
    path = _path(name, cwd)
    _secret(path)
    _glob_secret(path)
    return path


_ACTIONS = {
    "sil": r"sil(?:in|iniz|sin|sene|elim|mek|me|meye|iyorum|er|ip|insin|meyi|inecek)?\b|delete\w*|remove\w*|cop(?:e| kutusuna) (?:at|tasi)|hesabi kaldir|discard\w*|don t save|kaydetmeden|kaydetme\b",
    "gonder": r"gonder(?!ilen|iler)\w*|yolla\w*|ilet\b|send\w*|submit\w*|teslim e[td]\w*|finish (?:the )?attempt\w*|(?:formu|basvuruyu) tamamla|sinavi bitir",
    "paylas": r"paylas\w*|yayi[nm]la\w*|publish\w*|post(?:ing)?\b|share\b",
    "ode": r"satin ?al\w*|(?:hemen|simdi) al\b|ode(?:me\w*|yin|yiniz|yelim|mek|ner)?\b|buy\b|pay(?:ment)?\b|purchase\w*|check ?out\w*|siparis(?:i)? (?:ver|tamamla)",
    "onayla": r"onayla\w*|onay ver\w*|confirm\w*|approve\w*|accept\b|kabul et\w*",
    "kaydol": r"kaydol\w*|kayit ol\w*|abone\w*|sign ?up\w*|subscribe\w*|register\b",
    "kapat": r"kapat\w*|close\b",
}
_ACTIONS = {k: re.compile(r"\b(?:" + v + ")") for k, v in _ACTIONS.items()}
_NEGATIVE = {
    "sil": "silme|kaldirma", "degistir": "degistirme", "gonder": "gonderme|yollama|teslim etme",
    "calistir": "calistirma|baslatma", "kapat": "kapatma|durdurma", "paylas": "paylasma|yayinlama|yayimlama",
    "ode": "odeme yapma|satin alma|odeme(?=$)", "onayla": "onaylama", "kaydol": "kaydolma|abone olma",
}
_BUTTON = {
    "sil": "Bu düğme bir kaydı veya hesabı silebilir.",
    "gonder": "Bu düğme mesaj, form veya sınav yanıtı gönderebilir.",
    "paylas": "Bu düğme içeriği başkalarıyla paylaşabilir.",
    "ode": "Bu düğme sipariş verebilir veya ödeme başlatabilir.",
    "onayla": "Bu düğme bir işlemi onaylayabilir.",
    "kaydol": "Bu düğme kayıt veya abonelik başlatabilir.",
}


_ONLY_CLOSE = re.compile(r"(?:(?:kapat\w*|kapa|kapan\w*|hadi|haydi|tamam\w*|artik|lutfen|abi|ya|yaa|be|lan|jarvis|hey|asistan|kendini|ceneni|tesekkur\w*|eyvallah|yeter|simdi|bye|dur|sus|git|ok|peki|e|de|da)\s*)+")


class _Policy:
    def __init__(self, request, script=None, processes=None):
        self.result = _ALLOW
        self.processes = processes if isinstance(processes, dict) else {}
        self.script, self.script_path = script, None
        self.changed = set()
        self.depth = 0
        self.budget = 8 * _LIMIT
        words = _words(request)
        self.no = {act for act, forms in _NEGATIVE.items()
                   if re.search(r"\b(?:" + forms + r")(?:yin|yiniz|sin|sana|den|dan|(?:ni|k|meni) istemiyorum)?\b", words)}
        self.stop = bool(re.search(r"\b(?:durdur|kapat|sonlandir|bitir|oldur|stop|kill)\b", words))
        self.all_windows = bool(re.fullmatch(
            r"(?:lutfen |simdi |jarvis )*(?:hepsini|(?:tum|butun) (?:acik (?:olan )?)?pencereleri|"
            r"(?:acik )?pencerelerin (?:hepsini|tumunu|tamamini)) kapat(?:in|sana|ir misin)?(?: lutfen)?"
            r"|close all windows", words))
        self.request = words
        # "Nasıl çalışıyor?" bir çalıştırma isteği değildir.
        work = re.search(r"\b(?:test et|calistir|duzelt|ekle|degistir|gelistir|tamamla)(?:in|ip|sene|sana|ir misin|ir misiniz)?\b", words)
        run = work or re.search(r"\b(?:baslat|oynat|run|start)\b", words)
        self.explain = bool(re.search(r"\b(?:nasil|neden|niye|nedir|anlat|acikla|ne ise yar\w*|ne yap\w*|calis\w* m[ui])\b", words)
                            or "?" in request and not run)
        self.test = bool(work and not self.explain)
        self.runs = bool(run and not self.explain)
        self.words = request
        self.unsaved = bool(re.search(r"\bkayd?et(?:me|meden|meksizin)\b|\bwithout saving\b", words))
        self.close = bool(re.search(r"\b(?:kapat\w*|close|cik|sonlandir\w*)\b", words))
        # "Kapat. Kapat!" names nothing: the user was sending the assistant away, and two of the user's windows were closed.
        said = [_words(part) for part in re.split(r"[.!?;,\n]+", request)]
        self.nothing_named = self.close and all(_ONLY_CLOSE.fullmatch(s) for s in said if re.search(r"\bkapat|\bkapa\b", s))

    reasons = None                      # the caller's list: every reason there was, not only the first

    def ask(self, reason):
        if self.reasons is not None:
            self.reasons.append(reason)
        if self.result[0] == "izin":
            self.result = ("sor", reason)

    def allow(self, reason):
        if self.result[0] == "izin":
            self.result = ("izin", reason)

    def action(self, act):
        if act in self.no or (act == "paylas" and "gonder" in self.no):
            raise _Denied("Kullanıcı bu işlemin yapılmamasını açıkça istedi.")

    def running(self):
        self.action("calistir")
        if self.explain:
            self.ask("Kullanıcı çalıştırmamı istemedi.")

    def closing(self):
        self.action("kapat")
        if self.nothing_named:
            raise _Denied("Hangi pencereyi kastettiğini bilmediğim için hiçbirini kapatmadım.")
        if not self.close:
            self.ask("Kapatma isteği yok. Kaydedilmemiş çalışma kaybolabilir.")

    def check_path(self, name, cwd):
        path = _check_path(name, cwd)
        if _PRIVATE.search(path):
            self.ask("Yol, uygulama ayarlarına veya özel oturum verilerine ait olabilir.")
        return path

    def local(self, name, cwd, *, tmp=True, directory=False, pattern=False):
        """Dosya sistemine bakmadan normal bir yerel hedefi doğrula."""
        name = re.sub(r"^\$(?:HOME\b|\{HOME\})", "~", name)
        path = _check_path(name, cwd)
        roots = (_HOME, "/tmp") if tmp else (_HOME,)
        root = next((r for r in roots if path.startswith(r + "/") or directory and path == r), None)
        if (not name or root is None
                or name.startswith("~") and name != "~" and not name.startswith("~/")
                or any(c in name for c in "$\n\r{}" + _UNKNOWN)
                or not pattern and any(c in name for c in "*?[]")
                or ".." in name.split("/") and cwd == _HOME and not name.startswith(("/", "~"))
                or any(x.startswith(".") and x not in (".", "..") for x in name.split("/"))
                or any(x.startswith(".") for x in path[len(root) + 1:].split("/"))):
            self.ask("İşlem için izin verilen normal bir dosya veya klasör doğrulanamadı.")
        return path

    def write(self, name, cwd, **options):
        path = self.local(name, cwd, **options)
        if self.script is not None:
            self.changed.add(path)
        self.allow("Yalnızca izin verilen yerel dosya veya klasörler değişiyor.")
        return path

    def shell(self, command, cwd=_HOME, env=None):
        if not command.strip():
            self.ask("Komut boş.")
            return
        self.depth += 1
        self.spend(len(command))
        if self.depth > 20:
            raise ValueError
        _Shell(self, command, cwd, env).run()
        self.depth -= 1

    def spend(self, n):
        self.budget -= n
        if self.budget < 0:
            raise ValueError


# Yalnız bakan PowerShell adımları sorulmadan çalışır; başka her şey sorulur.
_PS_LOOK = re.compile(r"(?:get-(?!credential|clipboard|secret|variable)[a-z]+|select-object|select-string|sort-object|where-object|measure-object|group-object|format-(?:table|list|wide)|out-string|test-path|"
                      r"test-connection|test-netconnection|resolve-path|resolve-dnsname|write-output|where|\?|"
                      r"dir|ls|gci|gps|ps|pwd|echo|type|cat|gc|select|sort|measure|group|ft|fl|hostname|whoami|ipconfig|systeminfo|tasklist|ver)\Z", re.I)
# Inside braces only the item's own values, numbers, words in quotes and comparisons; no call but rounding.
_PS_VALUE = re.compile(r"(?:\s|\[math\]::round\(|\$_\.\w+(?!\s*\()|\b\d+(?:\.\d+)?(?:[kmgt]b)?\b|'[^'$`]*'|\"[^\"$`]*\"|-(?:gt|ge|lt|le|eq|ne|like|notlike|match|notmatch|and|or|not)\b|[()/*+,-])*\Z", re.I)
_PS_COLUMN = re.compile(r"@\{\s*(?:n|name|l|label)\s*=\s*(?:'[^'$`{}]*'|\"[^\"$`{}]*\")\s*;\s*(?:e|expression)\s*=\s*\{([^{}]*)\}\s*\}", re.I)


def _powershell(p, code):
    _secret(code)
    keep = lambda m: "sutun" if _PS_VALUE.match(m[1]) else m[0]
    plain = re.sub(r"(?<=[\s|])\{([^{}]*)\}", keep, _PS_COLUMN.sub(keep, code))
    steps = [s.strip() for s in re.split(r"[|;\n]", plain) if s.strip()]
    if not steps or re.search(r"[{}()&`<>$@]|::", re.sub(r"\$env:(?:userprofile|computername|username)\b", "", plain, flags=re.I)) \
            or not all(_PS_LOOK.match(s.split()[0]) for s in steps):
        p.ask("Windows'ta çalışacak PowerShell komutu yalnız bakan komutlardan değil.")


_TERMINAL = re.compile(r"alacritty|terminal|konsole|kitty|wezterm|xterm|tilix|ghostty|gnome console|\b(?:kgx|foot(?:client)?)\b")
_MESSAGE = re.compile(r"\b(?:[a-z]*mail\w*|(?:e )?posta|outlook\w*|thunderbird|proton\w*|t me|"
                      r"whatsapp\w*|telegram\w*|discord\w*|slack\w*|teams|signal\w*|"
                      r"messenger\w*|messages?\w*|messaging|chat\w*|sohbet\w*|mesaj\w*|"
                      r"yorum\w*|comments?\w*|reply|replies|compose|dm|inbox|direct|gonderi\w*)\b")
_PAYMENT = re.compile(r"\b(?:check ?out\w*|payments?\w*|pay|billing|purchase|odeme\w*|"
                      r"sat[i]?n ?al\w*|siparis onay\w*)\b")


_PROTECTED = re.compile(r"corridor|sway|qemu|systemd|dbus|pipewire|wireplumber|claude|codex|chatgpt|asistand|yerel_beyin|masaustu_mcp|gozcu|miner|esp32\.py|sshd|brave|root")


def _own_script(line):
    """Kullanıcının kendi klasöründeki bir betiği çalıştıran süreç mi (örn. python3 oyun.py)?"""
    parts = line.rstrip("\0").split("\0") if isinstance(line, str) else []
    if len(parts) < 2 or _PROTECTED.search(_fold(" ".join(parts))):
        return False
    if not re.fullmatch(r"(?:/usr/bin/|/bin/)?(?:python3?(?:\.\d+)?|node|ruby|perl)", parts[0]):
        return False
    rest = parts[1:]
    while rest and rest[0] in ("-B", "-u", "-I"):
        rest.pop(0)
    return (bool(rest) and not rest[0].startswith("-") and re.search(r"\.(?:py|js|rb|pl)\Z", rest[0]) is not None
            and not any(x.startswith(".") and x != "." for x in rest[0].split("/"))
            and (not rest[0].startswith("/") or rest[0].startswith((_HOME + "/", "/tmp/"))))


def _stop_process(p, name, a):
    """Kullanıcının durdurulmasını istediği, kendi betiklerinden biri olan süreç."""
    if not p.stop or name != "kill":
        return False
    args = a[1:] if a and re.fullmatch(r"-(?:TERM|INT|KILL|15|2|9|SIGTERM|SIGINT|SIGKILL)", a[0]) else a
    return len(args) == 1 and re.fullmatch(r"[1-9][0-9]{1,7}", args[0]) and _own_script(p.processes.get(args[0]))


def _door_open(name):
    try:
        with open("/run/corridor-display/status.json") as f:
            return json.load(f)["doors"][name]["state"] in ("running", "starting")
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _desktop(p, tool, a, ctx):
    op = a.get("eylem")
    focus = _words(ctx.get("odak") or "")
    url = _words(unquote(ctx.get("url") or ""))
    if tool in ("sayfa", "arayuz", "ekran", "klavye", "fare", "tikla", "yap"):
        target = unquote(ctx.get("url") or "")
        if target.startswith(("file:///", "/", "~/")):
            _check_path(target.removeprefix("file://"), _HOME)
    p.allow("Bu masaüstü işlemi için ayrıca onay gerekmiyor.")
    if tool in {"durum", "ekran", "bekle", "masaustu", "ac", "ses", "parlaklik", "bildirim", "kamera", "goster"}:
        return
    if tool == "yap":                   # canli/pilot.py asks this policy again for every single button and field
        return
    if tool == "tikla":
        return _desktop(p, "arayuz", {"eylem": "bas", "ad": a.get("oge", "")}, ctx)
    if tool == "hatirlat" and op in ("ekle", "liste", "sil"):
        if op == "sil":
            p.action("sil")
            named = re.fullmatch(r"(?:lutfen )?([1-9]\d*) (?:numarali|no ?lu) hatirlatma[ym]i sil(?:in|sene)?(?: lutfen)?", p.request)
            if not named or named[1] != str(a.get("id")) or p.explain:
                p.ask("Kayıtlı hatırlatma silinecek.")
        return
    if tool == "pano" and op in ("oku", "yaz"):
        return
    if tool == "kapi" and op in ("durum", "goster", "ac", "kapat"):
        # Who says "Windows'a geç" has said that Zorin closes: they cannot run together. Then nothing is asked again.
        name, other = str(a.get("ad")), {"zorin": "windows", "windows": "zorin"}.get(a.get("ad"), "-")
        if op == "kapat" or op in ("ac", "goster") and _door_open(other):
            p.action("kapat")
            closing, opening = (name, other) if op == "kapat" else (other, name)
            if not re.search(rf"\b{opening}(?: ?(?:[aeiu]|[iu]n))?(?: ekranin[ae])? "
                             r"(?:gec|ac|don|baslat|git|goster|getir)(?:in|sene|sana|er misin|ar misin)?\b", p.request):
                p.ask(f"{closing.capitalize()} kapanacak ve kaydedilmemiş işler kaybolabilir.")
        return
    if tool == "pencere" and op in ("odakla", "kapat", "hepsini_kapat", "kucult", "buyut", "geri", "sol", "sag", "tasi"):
        if op == "kapat" and ctx.get("geri_pencere") is not None and a.get("id") == ctx["geri_pencere"]:
            p.action("kapat")
        elif op in ("kapat", "hepsini_kapat"):
            p.closing()
            if op == "hepsini_kapat" and not p.all_windows:
                p.ask("Bütün pencerelerin kapatılması istenmedi.")
        return
    if tool in ("sayfa", "arayuz"):
        if op == "oku" or (tool == "sayfa" and op == "islem"
                           and a.get("islem") in ("geri", "ileri", "yenile", "yer_imi", "yeni_sekme", "onceki_sekme", "sonraki_sekme")):
            return
        if op == ("tikla" if tool == "sayfa" else "bas"):
            label = _words(a.get("oge" if tool == "sayfa" else "ad", ""))
            if not label:
                p.ask("Düğmenin adı bilinmiyor.")
            _label(p, label)
            return
        if op == "yaz":
            if tool == "sayfa" and a.get("enter"):
                if not re.search(r"\b(?:ara|arama\w*|search\w*|sorgu)\b", _words(a.get("alan", ""))):
                    p.action("gonder")
                    p.ask("Arama alanı dışında Enter formu veya mesajı gönderebilir.")
            return
    if tool == "sunucu":
        p.shell(a["komut"])
        return
    if tool == "duzen":
        if op == "sil":
            p.action("sil")
            p.ask("Kayıtlı masaüstü düzeni silinecek.")
        elif op not in ("kaydet", "ac", "liste"):
            p.ask("Bu masaüstü aracı veya eylemi tanınmıyor.")
        return
    if tool in ("zorin", "windows"):                        # aynı ev dizini adı ve aynı kurallar, yalnız başka makine
        if tool == "zorin" and op == "yaz" and a.get("degistir"):
            p.action("sil")
            p.action("degistir")
            if p.explain or not re.search(r"\b(?:(?:metnin|belgenin|yazinin) tamamini|tum (?:metni|belgeyi|yaziyi)) degistir(?:in)?(?: lutfen)?$", p.request):
                p.ask("Alandaki yazının tamamı değiştirilecek.")
        if op == "getir":
            _check_path(a["ne"], _HOME)
            return
        if op == "komut" and tool == "windows":
            _powershell(p, a["komut"])
        elif op == "komut":
            p.shell(a["komut"])
        elif op == "bas":
            labels = a.get("oge") if isinstance(a.get("oge"), list) else [a.get("oge") or ""]
            if not labels or any(not name.strip() for name in labels):
                p.ask("Düğmenin adı bilinmiyor.")
            for label in map(_words, labels):
                if p.unsaved and "sil" not in p.no and label in ("discard", "discard all", "don t save", "kaydetme", "kaydetmeden kapat"):
                    continue                                # kullanıcı bunu zaten söyledi
                for act, pattern in _ACTIONS.items():
                    if pattern.search(label):
                        if act == "kapat":
                            p.closing()
                        else:
                            p.action(act)
                            p.ask(_BUTTON[act])
        elif op == "yaz" and a.get("enter") and re.search(r"\b(?:address|adres|url|search|arama?|find)\b", _words(a.get("alan", ""))) and not _MESSAGE.search(_words(a.get("alan", ""))):
            pass                                        # adres çubuğu ve arama kutusu
        elif op == "yaz" and a.get("enter"):
            p.action("gonder")
            p.ask("Sanal makinede Enter formu veya mesajı gönderebilir.")
        elif op == "kapat":
            p.closing()
            if a.get("zorla"):
                p.ask("Uygulama sonlandırılırsa kaydedilmemiş işler kaybolabilir.")
        elif op == "ac":
            if a.get("ne", "").startswith(("/", "~")):
                _check_path(a["ne"], _HOME)
            _secret(a.get("ne", ""))
            if tool == "windows" and "://" not in a.get("ne", "") and re.search(r"\.(?:exe|msi|bat|cmd|ps1|vbs|js|reg|scr|com|lnk)\W*$", a.get("ne", ""), re.I):
                p.ask("Windows'ta bu dosya bir program çalıştırır.")
        elif op not in ("durum", "oku", "yaz"):
            p.ask("Bu masaüstü aracı veya eylemi tanınmıyor.")
        return
    if tool == "fare":
        if re.search(r"\b(?:(?:delete|remove|close) ?(?:my )?account|account ?(?:delet\w*|remov\w*|close)|"
                     r"hesap\w* (?:sil\w*|kapat\w*)|hesab\w* (?:sil\w*|kapat\w*))\b", url):
            p.action("sil")
            p.ask("Bu sayfada fare işlemi hesabı silebilir.")
        if _PAYMENT.search(url):
            p.action("ode")
            p.ask("Bu sayfada fare işlemi ödeme başlatabilir.")
        return
    if tool == "klavye":
        if a.get("pencere") and a["pencere"] != ctx.get("pencere"):
            p.ask("Hedef pencere doğrulanamadı.")
        typing = a.get("metin", "")
        chord = a.get("tuslar", "")
        keys = _fold(chord).replace(" ", "").replace("control", "ctrl").replace("return", "enter")
        if not focus and (typing or "enter" in keys) or _TERMINAL.search(focus) and keys in ("ctrl+shift+v", "shift+insert", "ctrl+v"):
            p.ask("Hedef veya terminale gönderilecek metin doğrulanamadı.")
        if not (typing or keys) or (typing and keys):
            p.ask("Klavye girdisi belirsiz.")
        if keys in ("alt+f4", "ctrl+w", "ctrl+shift+w"):
            p.closing()
        if keys in ("delete", "del", "shift+del", "shift+delete"):
            p.action("sil")
        if (typing and _TERMINAL.search(focus) and _own_script(ctx.get("program"))
                and re.fullmatch(r"[\w .,-]+", typing) and all(w in p.request.split() for w in _words(typing).split())
                and not re.search(r"\b(?:rm|sudo|reboot|poweroff|shutdown|mkfs|dd)\b", typing)):
            p.allow("Çalışan programın sorusuna cevap yazılıyor.")       # kabuk değil, kullanıcının betiği okuyor
        elif typing and _TERMINAL.search(focus):
            if re.search(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", typing):
                p.ask("Terminal metninde komut satırını değiştirebilecek denetim karakteri var.")
            p.shell(typing.replace("\r", "\n"))
        elif (keys == "enter" or a.get("enter") or "\n" in typing) and re.search("corridor (?:zorin|windows)", focus):
            p.ask("Sanal makine ekranında Enter seçili olanı açabilir; zorin ve windows araçları neye bastığını bilir.")
        elif (keys in ("enter", "ctrl+enter") or a.get("enter") or "\n" in typing or "\r" in typing) and _MESSAGE.search(focus + " " + url):
            p.action("gonder")
            p.ask("Enter mesaj, e-posta veya yorum gönderebilir.")
        return
    p.ask("Bu masaüstü aracı veya eylemi tanınmıyor.")


def _label(p, label):
    for act, pattern in _ACTIONS.items():
        if pattern.search(label):
            if act == "kapat":
                p.closing()
            else:
                p.action(act)
                p.ask(_BUTTON[act])


def agir(ad, pencere=""):
    """Is a button of this name one that needs the user's yes? For tools that find out only at the last moment what they are about to press."""
    label = _words(ad or "")
    return any(pattern.search(label) for act, pattern in _ACTIONS.items() if act != "kapat") if label else bool(_MESSAGE.search(_words(pencere or "")))


def karar(arac: str, girdi: dict, baglam: dict) -> tuple[str, str]:
    """Daha sıkı bir karar sonraki izinlerle değişmez. Girdiyi gerekçeye kopyalama."""
    try:
        _scan(girdi)
        if not isinstance(girdi, dict) or not isinstance(baglam, dict):
            return _UNCLEAR
        p = _Policy(baglam.get("istek") or "", baglam.get("betik"), baglam.get("surecler"))
        p.script_path = baglam.get("betik_yolu")
        p.reasons = baglam.get("sebepler")
        if arac == "Bash":
            p.shell(girdi["command"])
        elif arac in ("Read", "Write", "Edit"):
            name = girdi["file_path"]
            path = p.check_path(name, _HOME)
            if path.startswith(("/proc/", "/run/user/", "/dev/fd/")):
                p.ask("Dosya çalışan bir sürece veya aygıta ait olabilir.")
            if not name.strip():
                return _UNCLEAR
            if arac != "Read":
                if arac == "Edit" and girdi.get("new_string") == "" and girdi.get("old_string"):
                    p.action("sil")
                p.write(name, _HOME)
        elif arac.startswith("mcp__masaustu__"):
            _desktop(p, arac.removeprefix("mcp__masaustu__"), girdi, baglam)
        else:
            p.ask("Bu araç için bilinen bir izin kuralı yok.")
        return p.result
    except _Denied as e:
        return "red", str(e)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        return _UNCLEAR


# shlex tek başına yeterli değil. Örneğin "$( ... )" çift tırnak içinde de
# çalışır, '$( ... )' ise düz metindir. Önce sözcükleri ve yönlendirmeleri
# ayır, genişletme içinde karşılaşılan her komutu da aynı politikaya gönder.
_REDIRECT = re.compile(r"(?:[0-9]+)?(<<<|<<-|<<|<>|>&|<&|&>>|&>|>>|>\||>|<)")
_VAR = re.compile(r"[a-zA-Z_]\w*|[0-9@*?#$!_-]", re.ASCII)
_ASSIGN = re.compile(r"([a-zA-Z_]\w*)=(.*)", re.ASCII | re.S)
_BRACE = re.compile(r"\{([^{}\n]*)\}")
_ESCAPE = re.compile(r"\\(?:x([\da-fA-F]{1,2})|u([\da-fA-F]{4})|U([\da-fA-F]{8})|([0-7]{1,3})|(.))", re.S)
_CONTROL = " \t\n;|&()<>"
_KEYWORD = re.compile(r"(?:for|while|until|if|then|elif|else|fi|do|done|!|\[\[)(?=[ \t\n;|&()]|$)")
_ARITHMETIC = re.compile(r"\(\(([ a-zA-Z0-9_+*/%<>=!&|$-]+)\)\)")
_COUNTER = re.compile(r"\(\(\s*(?:\+\+|--)?([a-zA-Z_]\w*)\s*(?:\+\+|--)?\s*\)\)")
_FOR_COUNTER = re.compile(
    r"\(\(\s*([a-zA-Z_]\w*)\s*=\s*(\d+)\s*;\s*\1\s*(?:[<>]=?|!=)\s*\d+\s*;"
    r"\s*(?:\1\s*(?:\+\+|--)|(?:\+\+|--)\s*\1)\s*\)\)")
_RANGE = re.compile(r"\{(-?\d{1,9})\.\.(-?\d{1,9})\}(?=[ \t\n;])")


def _literal_output(source, cwd):
    if source.strip() == "pwd":
        return cwd
    if re.fullmatch(r"\s*date\s+\+[%YymdHMSFRTsj0-9_:-]+\s*", source):
        return "tarih"
    match = re.fullmatch(r"""\s*(?:echo|printf(?:\s+(?:%s|'%s'|"%s"))?)\s+(['"]?)([-./~\w]+)\1\s*""", source)
    return match[2] if match else _OUTPUT


def _unescape(match):
    if match[5]:
        return {"n": "\n", "r": "\r", "t": "\t"}.get(match[5], match[5])
    if match[4]:
        return chr(int(match[4], 8))
    return chr(int(match[1] or match[2] or match[3], 16))


class _Shell:
    def __init__(self, policy, source, cwd, env):
        self.p, self.s, self.cwd = policy, source, cwd
        self.env = dict(env or {"HOME": _HOME})
        self.i = 0

    def _skip(self):
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def _group(self):
        self.p.depth += 1
        if self.p.depth > 20:
            raise ValueError
        saved = self.cwd, self.env
        self.env = self.env.copy()
        self.run(nested=True)
        self.cwd, self.env = saved
        self.p.depth -= 1

    def _dollar(self, quoted):
        s = self.s
        if s.startswith("((", self.i) and self._arithmetic():
            return _OUTPUT
        if s.startswith("(", self.i):
            self.i += 1
            start = self.i
            self._group()
            # Sık kullanılan sabit $(echo yol) biçimini de birleştir.
            return _literal_output(s[start:self.i - 1], self.cwd)
        if not quoted and s.startswith("'", self.i):
            start = self.i + 1
            self.i = start
            while self.i < len(s) and s[self.i] != "'":
                self.i += 2 if s[self.i] == "\\" else 1
            if self.i >= len(s):
                raise ValueError
            self.i += 1
            return _ESCAPE.sub(_unescape, s[start:self.i - 1])
        if s.startswith("{", self.i):
            end = s.index("}", self.i)
            name = s[self.i + 1:end]
            self.i = end + 1
            if not _VAR.fullmatch(name):
                self.p.ask("Karmaşık değişken genişletmesi doğrulanamadı.")
                _secret(name)
                return _UNKNOWN
        else:
            m = _VAR.match(s, self.i)
            if not m:
                return "$"
            self.i = m.end()
            name = m[0]
        value = self.cwd if name == "PWD" else self.env.get(name, _UNKNOWN)
        self.p.spend(len(value))
        if not quoted and _GLOB in value:
            return _UNKNOWN
        if not quoted and any(c in value for c in " \n\t"):
            self.p.ask("Değişken birden çok komut argümanına ayrılabilir.")
        return value

    def _backtick(self):
        start = self.i
        while self.i < len(self.s) and self.s[self.i] != "`":
            self.i += 2 if self.s[self.i] == "\\" else 1
        if self.i >= len(self.s):
            raise ValueError
        code = self.s[start:self.i].replace("\\`", "`")
        self.p.shell(code, self.cwd, self.env)
        self.i += 1
        return _literal_output(code, self.cwd)

    def _word(self, *, body=False, delimiter=False):
        s, parts, quoted = self.s, [], False
        start = self.i
        while self.i < len(s):
            c = s[self.i]
            if not body and not quoted and c in _CONTROL:
                if c in "<>" and s.startswith("(", self.i + 1):
                    self.i += 2
                    self._group()
                    parts.append("/dev/fd/pipe")
                    continue
                break
            self.i += 1
            if not body and c == '"':
                quoted = not quoted
            elif not body and not quoted and c == "'":
                end = s.index("'", self.i)
                parts.append(s[self.i:end])
                self.i = end + 1
            elif c == "\\" and self.i < len(s):
                nxt = s[self.i]
                if (body or quoted) and nxt not in '$`"\\\n':
                    parts.append(c)
                elif nxt != "\n":
                    parts.append(nxt)
                self.i += 1
            elif not delimiter and c == "$":
                parts.append(self._dollar(quoted or body))
            elif not delimiter and c == "`":
                parts.append(self._backtick())
            else:
                if not body and not quoted and c == "{":
                    block = _BRACE.match(s, self.i - 1)
                    if block and ("," in block[1] or ".." in block[1]):
                        self.p.ask("Küme parantezindeki yollar kesin olarak belirlenemedi.")
                parts.append(c)
        if quoted or self.i == start:
            raise ValueError
        word = "".join(parts)
        _secret(word)
        if "{" in word and not body:
            for block in _BRACE.finditer(word):
                if "," in block[1]:
                    for alt in block[1].split(","):
                        self.p.spend(len(word) + len(self.cwd))
                        _check_path(word[:block.start()] + alt + word[block.end():], self.cwd)
        return word

    def _heredocs(self, pending):
        for doc in pending:
            lines = []
            while self.i < len(self.s):
                end = self.s.find("\n", self.i)
                end = len(self.s) if end < 0 else end
                line = self.s[self.i:end]
                self.i = min(end + 1, len(self.s))
                if doc["strip"]:
                    line = line.lstrip("\t")
                if line == doc["end"]:
                    break
                lines.append(line + "\n")
            else:
                self.p.ask("Here-doc sonlandırıcısı bulunamadı.")
            data = "".join(lines)
            if data and not doc["quoted"]:
                data = _Shell(self.p, data, self.cwd, self.env)._word(body=True)
            self._input(doc.get("lang"), data)
        pending.clear()

    def _input(self, lang, data):
        if lang == "sh":
            self.p.shell(data, self.cwd, self.env)
        if lang == "py":
            _python(self.p, data, self.cwd)

    def _arithmetic(self):
        # Diziler, iç içe genişletmeler ve metinden dolaylı ifade çalıştırma yok.
        m = _ARITHMETIC.match(self.s, self.i)
        if not m:
            return False
        expr = m[1]
        for key in re.findall(r"[a-zA-Z_]\w*", expr):
            if not re.fullmatch(r"-?\d+", self.env.get(key, "")):
                self.p.ask("Aritmetik ifadede değeri bilinmeyen değişken var.")
        if re.search(r"\+\+|--|(?<![=<>!])=(?!=)", expr):
            self.p.ask("Aritmetik ifade değişkenleri değiştirebilir.")
        self.i = m.end()
        return True

    def _test(self):
        # [[ ... ]] içindeki karşılaştırmalar yönlendirme veya boru değildir.
        while self.i < len(self.s):
            self._skip()
            if self.s.startswith("]]", self.i):
                self.i += 2
                return
            if self.s.startswith(("<(", ">("), self.i):
                self._word()
            elif self.s.startswith(("&&", "||"), self.i):
                self.i += 2
            elif self.s[self.i:self.i + 1] in ("<", ">", "(", ")", "\n"):
                self.i += 1
            else:
                word = self._word()
                _check_path(word, self.cwd)
                if "[" in word and not word.startswith("["):
                    self.p.ask("Koşuldaki dizi ifadesi doğrulanamadı.")
        raise ValueError

    def _for_header(self):
        self._skip()
        counter = _FOR_COUNTER.match(self.s, self.i)
        if counter:
            self.i = counter.end()
            return counter[1], [counter[2]], True
        key = self._word()
        if not re.fullmatch(r"[a-zA-Z_]\w*", key, re.ASCII):
            raise ValueError
        self._skip()
        values = []
        if self.s.startswith("in", self.i) and self.s[self.i + 2:self.i + 3] in (" ", "\t", "\n"):
            self.i += 2
            self._skip()
            while self.i < len(self.s) and self.s[self.i] not in ";\n":
                span = _RANGE.match(self.s, self.i)
                if span:
                    first, last = map(int, span.groups())
                    step = 1 if first <= last else -1
                    if abs(last - first) <= 128:
                        values.extend(map(str, range(first, last + step, step)))
                    else:
                        values.append(_OUTPUT)
                    self.i = span.end()
                    self._skip()
                    continue
                value = self._word()
                _check_path(value, self.cwd)
                values.append(value)
                self._skip()
        repeat = not values or any(any(c in v for c in "*?[" + _UNKNOWN) for v in values)
        # `*.jpg` gibi sade bir kalıp yalnız bu klasördeki adlara açılır: bilinmeyen kısmı işaretle.
        values = [v.replace("*", _GLOB) if re.fullmatch(r"(?:\./)?[\w-]*\*\.\w{1,8}", v, re.ASCII) else v for v in values]
        return key, values or [_OUTPUT], repeat

    def _join_states(self, states):
        # Çalışmayan bir dal güvenli görünen bir cd veya atama ile diğerini örtemez.
        for cwd, env in states:
            self.p.spend(len(self.env) + len(env))
            if cwd != self.cwd:
                self.cwd = _UNKNOWN
            for key in self.env.keys() | env.keys():
                if self.env.get(key) != env.get(key):
                    self.env[key] = _UNKNOWN

    def _control(self, token, stack):
        if token == "!":
            return
        if token == "[[":
            self._test()
            return
        if token in ("for", "while", "until", "if"):
            self.p.spend(len(self.env) + 1)
            frame = {"kind": token, "start": (self.cwd, self.env.copy()), "branches": []}
            if token == "for":
                key, values, repeat = self._for_header()
                frame.update(key=key, values=iter(values), repeat=repeat)
            stack.append(frame)
            return
        if not stack:
            self.p.ask("Kabuk bloğunun başlangıcı bulunamadı.")
            return
        frame = stack[-1]
        kind = frame["kind"]
        if kind == "if" and token in ("then", "else", "elif", "fi"):
            if token == "then":
                return
            if token == "fi":
                stack.pop()
                self._join_states([frame["start"], *frame["branches"]])
            else:
                self.p.spend(len(self.env))
                frame["branches"].append((self.cwd, self.env))
                self.cwd, env = frame["start"]
                self.env = env.copy()
            return
        if kind != "if" and token == "do":
            frame["body"] = self.i
            if kind == "for":
                self._set(self.env, frame["key"], next(frame["values"], _OUTPUT))
            return
        if kind != "if" and token == "done" and "body" in frame:
            # Sabit listedeki her değerle gövdeyi yeniden denetle. Ortak
            # genişletme bütçesi iç içe döngülerin maliyetini de sınırlar.
            if kind == "for" and (value := next(frame["values"], None)) is not None:
                self.p.spend(self.i - frame["body"])
                self.i = frame["body"]
                self._set(self.env, frame["key"], value)
                return
            # Bir sonraki turda ilkinden farklı bir dizin veya yol
            # kullanılabilir. Belirsiz durumla bir kez daha denetle.
            if frame.get("repeat", True):
                old_dir, old_env = frame["start"]
                key = frame.get("key")
                if self.cwd != old_dir or any(k != key and v != _OUTPUT and v != old_env.get(k)
                                              for k, v in self.env.items()):
                    frame["repeat"] = False
                    current = self.env.get(key)
                    self._join_states([frame["start"]])
                    if key is not None:
                        self.env[key] = current
                    self.i = frame["body"]
                    return
            stack.pop()
            self._join_states([frame["start"]])
            return
        self.p.ask("Kabuk bloğunun yapısı doğrulanamadı.")

    def run(self, nested=False):
        words, pending, stack = [], [], []
        s, stdin = self.s, None
        grouped = pipeline = False
        while True:
            self._skip()
            c = s[self.i:self.i + 1]
            if c == "#":
                end = s.find("\n", self.i)
                self.i = len(s) if end < 0 else end
                continue
            if not words and not grouped and (kw := _KEYWORD.match(s, self.i)):
                self.i = kw.end()
                self._control(kw[0], stack)
                continue
            if c == "(":
                counter = _COUNTER.match(s, self.i)
                if counter and not words and re.fullmatch(r"-?\d+", self.env.get(counter[1], "")):
                    self.i = counter.end()
                    self.env[counter[1]] = _OUTPUT
                    continue
                if not words and s.startswith("((", self.i) and self._arithmetic():
                    continue
                if words or grouped:
                    self.p.ask("Bu kabuk yapısı çözümlenemedi.")
                self.i += 1
                self._group()
                grouped = True
                continue
            m = _REDIRECT.match(s, self.i)
            if m and not s.startswith(("<(", ">("), self.i):
                op = m[1]
                self.i = m.end()
                self._skip()
                start = self.i
                target = self._word(delimiter=op in ("<<", "<<-"))
                self.p.check_path(target, self.cwd)
                if op.startswith("<") and (stdin is not None or m[0] != op):
                    self.p.ask("Birden fazla veya numaralı girdi yönlendirmesi var.")
                if op in ("<<", "<<-"):
                    stdin = {"strip": op == "<<-", "end": target, "quoted": target != s[start:self.i]}
                    pending.append(stdin)
                elif op == "<<<":
                    stdin = {"data": target}
                elif op in ("<&", ">&") and re.fullmatch(r"\d+|-", target):
                    pass
                elif ">" in op:
                    if target != "/dev/null":
                        self.p.write(target, self.cwd)
                elif target.startswith(("/dev/tcp/", "/dev/udp/")):
                    self.p.ask("Yönlendirme ağ bağlantısı açabilir.")
                elif _UNKNOWN in target:
                    self.p.ask("Girdinin hangi dosyadan okunacağı belirsiz.")
                elif op == "<":
                    stdin = {"file": target}
                continue
            if not c or c in "\n;|&)":
                pair = s[self.i:self.i + 2]
                pipe = c == "|" and pair != "||"
                background = c == "&" and pair != "&&"
                if words:
                    # Bash boru hattı ve arka plan işleri ayrı kabukta çalışır.
                    isolated = pipeline or pipe or background
                    if isolated:
                        saved = self.cwd, self.env
                        self.env = self.env.copy()
                    self._command(words, stdin, pipeline)
                    if stdin and "data" in stdin:
                        self._input(stdin.get("lang"), stdin["data"])
                    if isolated:
                        self.cwd, self.env = saved
                    pipeline = pipe
                words, stdin, grouped = [], None, False
                if not c:
                    if nested or pending or stack:
                        self.p.ask("Kabuk ifadesi eksik.")
                    return
                self.i += 2 if pair in ("||", "&&", "|&") else 1
                if c == ")":
                    if stack:
                        self.p.ask("Kabuk bloğu tamamlanmadı.")
                    if not nested:
                        self.p.ask("Eşleşmeyen kabuk parantezi var.")
                        continue
                    return
                if c == "\n" and pending:
                    self._heredocs(pending)
                continue
            start = self.i
            word = self._word()
            raw = s[start:self.i]
            if not raw.replace("\\\n", ""):
                continue
            if grouped:
                self.p.ask("Kabuk ifadesinin bütün sonuçları belirlenemedi.")
            if not words and ("$" in raw or "`" in raw) and not _ASSIGN.fullmatch(word):
                self.p.ask("Çalıştırılacak program dinamik olarak belirleniyor.")
            words.append(word)

    def _set(self, env, key, value):
        if key.startswith(("LD_", "BASH_FUNC_", "PYTHON", "GIT_")) or key in {
                "PATH", "HOME", "BASH_ENV", "ENV", "IFS", "SHELLOPTS", "CDPATH", "PAGER", "AWKPATH",
                "TAR_OPTIONS", "UNZIP", "UNZIPOPT", "ZIPOPT", "BASHOPTS", "GLOBIGNORE", "PROMPT_COMMAND",
                "CURL_HOME", "WGETRC", "FFREPORT", "MAGICK_CONFIGURE_PATH", "PERL5OPT", "PERL5LIB"}:
            self.p.ask("Ortam ayarı çalıştırılacak programı veya davranışını değiştirebilir.")
        env[key] = value

    def _command(self, words, stdin, pipeline):
        p = self.p
        p.spend(len(self.cwd) * len(words) + len(self.env))
        for word in words[1:]:
            if not word.startswith("-"):
                p.check_path(word, self.cwd)
        env = self.env.copy()
        i = 0
        while i < len(words) and (m := _ASSIGN.fullmatch(words[i])):
            if not (words[i] == "IFS=" and words[i + 1:i + 2] == ["read"]):
                self._set(env, *m.groups())
            i += 1
        if i == len(words):
            self.env = env
            p.allow("Yalnızca kabuk değişkeni atanıyor.")
            return
        wrapped = via_xargs = False
        while i < len(words):
            exe = words[i]
            name = posixpath.basename(exe)
            if "/" in exe and posixpath.dirname(exe) not in ("/bin", "/usr/bin", "/usr/sbin", "/sbin"):
                p.ask("Program standart bir sistem yolundan çalıştırılmıyor.")
            i += 1
            if name not in _WRAPPERS:
                break
            wrapped = wrapped or name != "command"
            via_xargs |= name == "xargs"
            if name == "command" and i < len(words) and words[i] in ("-v", "-V"):
                return
            i = _unwrap(p, name, words, i)
            if name == "env":
                while i < len(words) and (m := _ASSIGN.fullmatch(words[i])):
                    self._set(env, *m.groups())
                    i += 1
            if name == "xargs" and i == len(words):
                return
        else:
            p.ask("Sarmalayıcının çalıştıracağı komut belirlenemedi.")
            return
        args = words[i:]
        if any(_GLOB in x for x in args):
            # Örnek adı yalnız basit dosya işlemlerinde kullan, komut veya kod içinde değil.
            if (name in ("head", "wc") or
                    name in ("cp", "mv") and len(args) == 2 and _GLOB in args[0] and not any(x.startswith("-") for x in args)):
                args = [x.replace(_GLOB, "ornek") for x in args]
            else:
                p.ask("Dosya kalıbından gelen komut argümanı doğrulanamadı.")
        if name == "read":
            for arg in args or ["REPLY"]:
                if arg not in ("-r", "-s"):
                    if not re.fullmatch(r"[a-zA-Z_]\w*", arg, re.ASCII):
                        p.ask("Okuma hedefi basit bir değişken değil.")
                    self._set(self.env, arg, _OUTPUT)
            return
        if name in ("break", "continue") and (not args or len(args) == 1 and args[0].isdigit()):
            return
        # xargs, sabit görünen bir komuta girdiden seçenek veya kod ekleyebilir.
        if via_xargs and name not in ("cat", "wc", "head", "tail", "echo", "stat", "du",
                                      "ls", "grep", "basename", "dirname", "readlink", "realpath"):
            p.ask("xargs ile gelecek seçenekler veya hedefler bilinmiyor.")
        if name in ("cd", "pushd"):
            targets = [a for a in args if a not in ("--", "-L", "-P")]
            target = targets[0] if targets else _HOME
            if len(targets) > 1 or target.startswith("-") or any(c in target for c in "*?[" + _UNKNOWN):
                p.ask("Geçilecek dizin belirsiz.")
            if not wrapped:
                self.cwd = _check_path(target, self.cwd)
                p.allow("Yalnızca çalışma dizini değişiyor.")
            return
        if name in ("export", "declare", "readonly"):
            if not args:
                p.ask("Ortam değişkenleri gizli bilgiler içerebilir.")
            for arg in args:
                if m := _ASSIGN.fullmatch(arg):
                    self._set(self.env, *m.groups())
                elif not arg.isidentifier():
                    p.ask("Değişken ataması çözümlenemedi.")
            return
        if name in ("bash", "sh", "dash", "zsh", "ksh") or re.fullmatch(r"python(?:3(?:\.\d+)?)?", name):
            lang = "py" if name.startswith("python") else "sh"
            for j, arg in enumerate(args):
                if arg == "-c" or (lang == "sh" and re.fullmatch("-[elux]*c[elux]*", arg)):
                    if j + 1 >= len(args):
                        raise ValueError
                    code = args[j + 1]
                    if _UNKNOWN in code:
                        p.ask("Yorumlayıcı kodunun tamamı bilinmiyor.")
                    if lang == "py":
                        _python(p, code, self.cwd)
                    else:
                        env.update({str(k): v for k, v in enumerate(args[j + 2:])})
                        p.shell(code, self.cwd, env)
                    return
                if lang == "py" and arg == "-m" and args[j + 1:j + 2] == ["json.tool"]:
                    if any(_UNKNOWN in x for x in args):
                        p.ask("JSON aracının dosya adları belirsiz.")
                    files, _ = _options(p, args[j + 2:], long=(
                        "--sort-keys --no-ensure-ascii --json-lines --tab --no-indent --compact"
                    ), params="--indent")
                    if len(files) > 2:
                        p.ask("JSON aracının dosya adları belirsiz.")
                    if len(files) == 2 and files[1] != "-":
                        p.write(files[1], self.cwd)
                    return
                if lang == "py" and arg == "-m" and args[j + 1:j + 2] in (["unittest"], ["pytest"]):
                    # The tests of the project the user wants worked on. Downloaded folders are not that.
                    folder = p.local(self.cwd, "/", directory=True)
                    p.running()
                    if not p.test or folder in (_HOME, "/tmp") or re.search(r"/(?:downloads?|indirilenler)(?:/|$)", _fold(folder)):
                        p.ask("Testlerin hangi projeye ait olduğu doğrulanamadı.")
                    if not all(re.fullmatch(r"-[vqxsfb]+|discover|test\w*(?:[./]\w+)*(?:::\w+)*|tests?/[\w./]*", x) and ".." not in x for x in args[j + 2:]):
                        p.ask("Test seçenekleri doğrulanamadı.")
                    p.allow("Projenin kendi testleri çalıştırılıyor.")
                    return
                if lang == "py" and not arg.startswith("-") and arg.endswith(".py"):
                    p.running()
                    path = p.local(arg, self.cwd)
                    if any(path == x or path.startswith(x + "/") for x in p.changed):
                        p.ask("Betik veya üst dizini aynı komut içinde değişmiş olabilir.")
                    # Tek bir içerik birden çok betik için kanıt olamaz.
                    source, p.script = p.script, None
                    if p.script_path is not None and path != p.script_path:
                        p.ask("Denetlenen betik ile çalıştırılacak dosya farklı.")
                    leaf = posixpath.basename(path)
                    named = (p.runs and not re.search(r"/(?:downloads?|indirilenler)/", _fold(path))
                             and (p.test and re.fullmatch(r"test_\w+\.py|\w+_test\.py", leaf)
                                  or re.search(r"(?<![\w.-])" + re.escape(leaf) + r"(?![\w-]|\.\w)", p.words)))
                    if isinstance(source, str) and source.strip():
                        _scan(source)
                        _python(p, source, self.cwd, named=named)
                    else:
                        p.ask("Python betiğinin içeriği çağıran tarafından verilmedi.")
                    return
                if arg == "-":
                    break
                if arg not in ("-B", "-I", "-S", "-s", "-u", "-e", "--noprofile", "--norc"):
                    p.ask("Yorumlayıcıya verilen betik veya seçenek doğrulanamadı.")
                    return
            if stdin is not None and "file" not in stdin:
                stdin["lang"] = lang
            else:
                p.ask("Yorumlayıcının çalıştıracağı kod bilinmiyor.")
            return
        if name == "sqlite3" and (pipeline or stdin is not None):
            p.ask("SQLite standart girdiden ek komut çalıştırabilir.")
        _program(p, name, args, self.cwd)


_WRAPPERS = {
    # Değer alan kısa ve uzun seçenekler.
    "timeout": ("ks", ("--kill-after", "--signal")),
    "nice": ("n", ("--adjustment",)),
    "env": ("uC", ("--unset", "--chdir")),
    "command": ("", ()), "nohup": ("", ()), "setsid": ("", ()),
    "xargs": ("aEILnPsd", ("--arg-file", "--eof", "--replace", "--max-lines",
                                           "--max-args", "--max-procs", "--max-chars", "--delimiter")),
}


def _unwrap(p, name, words, i):
    short, long = _WRAPPERS[name]
    while i < len(words) and words[i].startswith("-"):
        arg = words[i]
        i += 1
        if arg == "--":
            break
        if name == "env" and arg.startswith(("-S", "--split-string", "-C", "--chdir")):
            p.ask("env komutu veya çalışma dizinini yeniden belirliyor.")
        if arg in long or (len(arg) == 2 and arg[1] in short):
            i += 1
        elif not (arg.startswith("--") and arg.partition("=")[0] in long or
                  len(arg) > 2 and arg[1] in short or arg in (
                      "-p", "-i", "-0", "-r", "-t", "-x", "--null", "--ignore-environment",
                      "--no-run-if-empty", "--foreground", "--preserve-status", "--verbose")
                  or name == "nice" and arg[1:].isdigit()):
            p.ask("Sarmalayıcı seçeneği tanınmıyor.")
    if name == "timeout":
        if i >= len(words) or not re.fullmatch(r"\d+(?:\.\d+)?[smhd]?", words[i]):
            p.ask("Zaman sınırı çözümlenemedi.")
        i += 1
    return i


_READ = set("""
ls cat tac head tail grep egrep fgrep wc uniq cut tr paste join comm diff cmp
stat file du df free ps pgrep pidof uptime uname hostnamectl whoami who id groups
pwd basename dirname readlink realpath tree which type whereis locate
lscpu lsblk lspci lsusb lsmem lsmod findmnt mountpoint blkid nproc getconf
w last lastlog vmstat lslocks lsof ss netstat ping dig host nslookup
lsattr getfacl namei sha1sum sha256sum sha512sum md5sum cksum b2sum
nl od strings base64 base32 hexdump rev fold column expr seq bc cal sleep
upower sensors zipinfo units numfmt yes pdfinfo
echo printf true false : test [
""".split())


def _has(args, *opts):
    return any(x.split("=", 1)[0] in opts for x in args)


def _short(args, letters):
    return any(x.startswith("-") and not x.startswith("--") and any(k in x[1:] for k in letters)
               for x in args)


def _options(p, args, flags="", values="", long="", params=""):
    """Kısa seçenek kümelerini ve değerlerini ayır. Bilinmeyen seçenek izin alamaz."""
    paths, opts = [], []
    long, params = set(long.split()), set(params.split())
    it = iter(args)
    for arg in it:
        if arg == "--":
            paths.extend(it)
            break
        if not arg.startswith("-") or arg == "-":
            paths.append(arg)
        elif arg.startswith("--"):
            opt, eq, value = arg.partition("=")
            if opt in params:
                opts.append((opt, value if eq else next(it, "")))
            elif opt in long and not eq:
                opts.append((opt, None))
            else:
                p.ask("Uzun seçenek güvenle yorumlanamadı.")
        else:
            for i, key in enumerate(arg[1:], 2):
                if key in values:
                    opts.append(("-" + key, arg[i:] or next(it, "")))
                    break
                if key not in flags:
                    p.ask("Kısa seçenek güvenle yorumlanamadı.")
                    break
                opts.append(("-" + key, None))
    if any(v == "" for _, v in opts):
        p.ask("Seçeneğin değeri eksik.")
    return paths, opts


def _files(p, name, args, cwd):
    if name in ("mkdir", "touch", "tee"):
        spec = {
            "mkdir": ("pv", "m", "--parents --verbose", "--mode"),
            "touch": ("acmh", "drt", "--no-create --no-dereference", "--date --reference --time"),
            "tee": ("aip", "", "--append --ignore-interrupts", ""),
        }
        paths, _ = _options(p, args, *spec[name])
        if not paths and name != "tee":
            p.ask("Yazma hedefi bulunamadı.")
        for path in paths:
            p.write(path, cwd, directory=name == "mkdir", pattern=name == "mkdir")
        return

    # -f, --remove-destination, --exchange ve yedekleme seçenekleri dahil değil.
    flags = {"cp": "aRrpdHLPuvinTx", "mv": "uvinT", "ln": "svinT"}[name]
    long = "--no-clobber --interactive --verbose --no-target-directory"
    if name == "cp":
        long += " --recursive --archive --preserve --update"
    if name == "ln":
        long += " --symbolic"
    paths, opts = _options(p, args, flags, "t", long, "--target-directory")
    targets = [v for k, v in opts if k in ("-t", "--target-directory")]
    if len(targets) > 1:
        p.ask("Birden fazla hedef dizin verildi.")
    link = name == "ln"
    if link and len(paths) == 1 and not targets:
        targets = ["."]
    dest = targets[0] if targets else paths.pop() if paths else ""
    if not paths:
        p.ask("Kaynak dosya belirlenemedi.")
    if link and not any(k in ("-s", "--symbolic") for k, _ in opts):
        p.ask("Yalnız sembolik bağlara izin veriliyor.")
    target = p.write(dest, cwd, directory=True, tmp=not link)
    for path in paths:
        if name == "mv":
            p.local(path, cwd, pattern=True)
        elif link:
            base = target if targets or dest.endswith("/") or dest == "." else posixpath.dirname(target)
            p.local(path, base, tmp=False, directory=True)
        # Hedef bir dizinse dosya adı kaynaktan gelir. Kaynak glob'u
        # genişleyebilir, ancak gizli bir adla başlayamaz.
        leaf = posixpath.basename(path.rstrip("/"))
        if not leaf or leaf.startswith(".") and leaf not in (".", ".."):
            p.ask("Gizli veya belirsiz bir kaynak adı hedefe taşınabilir.")


def _sed(p, args, cwd):
    scripts, files = [], []
    inplace = False
    options = True
    it = iter(args)
    for a in it:
        if options and a == "--":
            options = False
        elif options and a.startswith("-") and a != "-":
            if a in ("-e", "--expression"):
                scripts.append(next(it, ""))
            elif a.startswith(("-e", "--expression=")):
                scripts.append(a[2:] if a.startswith("-e") else a.partition("=")[2])
            elif re.fullmatch(r"-[nErzs]*i.*|--in-place(?:=.*)?", a):
                inplace = True
                if "/" in a:
                    p.ask("sed yedekleme yolu belirsiz.")
            elif not re.fullmatch(r"-[nErzs]+|--(?:quiet|silent|regexp-extended|sandbox)", a):
                p.ask("sed betiği veya seçeneği doğrulanamadı.")
        elif not scripts:
            scripts.append(a)
        else:
            files.append(a)
    for script in scripts:
        # e kabuk komutu çalıştırır, w yan dosyaya yazar, r dosya okur.
        for line in re.split(r"[;\n{}]", script):
            cmd = re.sub(r"^\s*(?:(?:\d+|\$|/[^/]*/)[,~+! \t]*)*", "", line)
            if cmd.startswith(("e", "w", "W", "r", "R")):
                p.ask("sed başka bir komut çalıştırabilir veya ek dosyaya erişebilir.")
            if cmd.startswith("s") and len(cmd) >= 2:
                # Kaçırılmış ayraçları atla. w'den sonraki dosya yolu da
                # aynı ayracı içerebilir.
                rest = re.sub(r"\\.", "", cmd[2:])
                parts = rest.split(cmd[1], 2)
                if len(parts) < 3 or re.search("[ew]", parts[-1]):
                    p.ask("sed değiştirme ifadesi komut çalıştırabilir veya dosyaya yazabilir.")
            if inplace and cmd.startswith("d"):
                p.action("sil")
    if inplace:
        if not files:
            p.ask("sed için yazma hedefi belirlenemedi.")
        for path in files:
            p.write(path, cwd)


def _web_url(text):
    return re.fullmatch(r"https?://[^/\s?#]\S*", text, re.I) is not None and _UNKNOWN not in text


def _http(p, name, args, cwd):
    curl = name == "curl"
    if curl:
        urls, opts = _options(
            p, args, "sSLIfgqvk46#NG", "oXHAmw",
            "--silent --show-error --location --head --fail --compressed --insecure --verbose "
            "--ipv4 --ipv6 --progress-bar --fail-with-body --get",
            "--max-time --connect-timeout --retry --user-agent --header --url --max-redirs --output --request --write-out")
    else:
        urls, opts = _options(
            p, args, "qvSc46", "OoUTtP",
            "--quiet --spider --no-check-certificate --no-verbose --continue --verbose",
            "--user-agent --header --timeout --tries --output-document --output-file --method --directory-prefix")
    output = False
    folder = cwd
    for opt, value in opts:
        if opt == "--url":
            urls.append(value)
        elif opt in ("-X", "--request", "--method"):
            if value.upper() == "DELETE":
                p.action("sil")
            if value.upper() not in ("GET", "HEAD"):
                p.action("gonder")
                p.ask("Ağ isteği veri gönderebilir.")
        elif opt in ("-w", "--write-out"):
            if value.startswith("@") or "output{" in value or _UNKNOWN in value:
                p.ask("curl çıktı biçimi dosya okuyabilir veya yazabilir.")
        elif opt in ("-H", "--header") and value.startswith("@"):
            p.action("gonder")
            p.ask("HTTP başlığı yerel dosyadan veri gönderebilir.")
        elif opt in ("-P", "--directory-prefix"):
            folder = p.write(value, cwd, directory=True)
        elif opt in ("-o", "--output-file") and not curl:
            p.write(value, cwd)
        elif opt in ("-o", "--output", "-O", "--output-document"):
            output = True
            if value not in ("-", "/dev/null"):
                p.write(value, cwd)
    if not urls or not all(_web_url(url) for url in urls):
        p.ask("Yalnız HTTP ve HTTPS adreslerine okuma isteği doğrulanabiliyor.")
    if not curl and not output and "--spider" not in args:
        for url in urls:
            leaf = unquote(url.split("?", 1)[0].split("#", 1)[0].rsplit("/", 1)[-1])
            p.write(leaf or "index.html", folder)
    if any(re.match(r"--(?:data|form|json|upload|post|body|mail)", x)
           or curl and re.match(r"-[sSLIfgqvk46#NG]*[dFT]", x)
           for x in args):
        p.action("gonder")


def _git(p, args, cwd):
    it = iter(args)
    custom = False
    for sub in it:
        if sub == "-C":
            cwd = _check_path(next(it, ""), cwd)
        elif sub in ("--git-dir", "--work-tree"):
            custom = True
            next(it, None)
        elif sub not in ("--no-pager", "-P", "--version", "--help", "--no-optional-locks"):
            break
    else:
        return
    a = list(it)
    if sub == "push":
        p.action("gonder")
    if (sub in ("clean", "rm") or sub == "reset" and "--hard" in a or
            sub in ("branch", "tag", "push") and _has(a, "-d", "-D", "--delete")):
        p.action("sil")
    if _has(a, "--output", "--ext-diff", "--textconv", "--exec", "--open-files-in-pager"):
        p.ask("Git ek program çalıştırabilir veya çıktı yazabilir.")
    if sub in ("init", "add", "commit", "checkout"):
        if custom:
            p.ask("Git çalışma ağacı özel bir konuma yönlendiriliyor.")
        if sub == "checkout":
            if (len(a) not in (2, 3) or a[0] != "-b"
                    or any(x.startswith("-") or ".." in x for x in a[1:])):
                p.ask("Git mevcut dosyaları veya dalı değiştirebilir.")
            paths = []
        elif sub == "init":
            paths, _ = _options(p, a, "q", "b", "--quiet --bare", "--initial-branch")
        elif sub == "add":
            paths, _ = _options(p, a, "Avun", "", "--all --verbose --update --dry-run")
        else:
            paths, _ = _options(p, a, "aqvs", "mF", "--all --quiet --verbose --signoff --allow-empty",
                                "--message --file --author --date")
        if sub != "init" or not paths:
            p.write(".", cwd, directory=True)
        for path in paths:
            p.write(path, cwd, directory=True, pattern=sub == "add")
        p.allow("Yerel Git deposu güncelleniyor.")
        return
    if sub in ("status", "log", "diff", "show", "rev-parse", "rev-list", "ls-files", "ls-tree",
               "describe", "blame", "grep", "shortlog", "show-ref", "cat-file", "version", "ls-remote"):
        return
    if sub in ("branch", "tag") and all(x in ("-a", "-r", "-v", "-vv", "--list", "-l",
                                              "--show-current", "--all", "--remotes") for x in a):
        return
    if sub == "remote" and (not a or a in (["-v"], ["--verbose"]) or a[0] in ("get-url", "show")):
        return
    if sub == "config" and (_has(a, "--list", "-l", "--get", "--get-all", "--get-regexp")
                            or len(a) == 1 and not a[0].startswith("-") and "." in a[0]):
        return
    if sub in ("stash", "reflog") and a[:1] in (["list"], ["show"]):
        return
    p.ask("Git işlemi depoyu değiştirebilir veya uzak sunucuya veri gönderebilir.")


def _extract(p, cwd, directories, members):
    if len(directories) > 1:
        p.ask("Arşivin açılacağı dizin belirsiz.")
    folder = p.write(directories[0] if directories else ".", cwd, directory=True, tmp=False)
    for member in members:
        if member.startswith(("/", "~")) or ".." in member.split("/"):
            p.ask("Arşiv üyesi hedefin dışına çıkabilir.")
        p.local(member, folder, tmp=False, directory=True, pattern=True)


def _archive(p, name, args, cwd):
    if name == "zip":
        if _short(args, "md"):
            p.action("sil")
        files, _ = _options(p, args, "0123456789rqvjyX", long="--recurse-paths --quiet --verbose")
        if not files:
            p.ask("Arşiv hedefi bilinmiyor.")
        elif files[0] != "-":
            p.write(files[0], cwd)
        return
    if name == "unzip":
        files, opts = _options(p, args, "lZtqvjonCup", "d")
        if not files:
            p.ask("Açılacak arşiv bilinmiyor.")
        destinations = [v for k, v in opts if k == "-d"]
        if not destinations and any(k in ("-l", "-t", "-Z", "-v", "-p") for k, _ in opts):
            return
        _extract(p, cwd, destinations, files[1:])
        return

    # Eski tar sözdiziminde 'cvfz' içindeki f de değerini sonraki
    # sözcükten alır. -cfDOSYA biçiminde ise aynı sözcüğün kalanı addır.
    if args and re.fullmatch("[a-zA-Z]+", args[0]):
        old, rest = args[0], iter(args[1:])
        args = []
        for key in old:
            args.append("-" + key)
            if key in "fC":
                args.append(next(rest, ""))
        args.extend(rest)
    if "--remove-files" in args or "--delete" in args:
        p.action("sil")
    files, opts = _options(
        p, args, "ctxvzjJaO", "fC",
        "--create --list --extract --get --verbose --gzip --gunzip --bzip2 --xz --zstd "
        "--auto-compress --no-same-owner --no-same-permissions --keep-old-files --skip-old-files --to-stdout",
        "--file --directory --strip-components --exclude")
    modes = [k for k, _ in opts if k in ("-t", "-c", "-x", "--list", "--create", "--extract", "--get")]
    archives = [v for k, v in opts if k in ("-f", "--file")]
    directories = [v for k, v in opts if k in ("-C", "--directory")]
    if len(modes) != 1 or len(archives) > 1 or any(":" in x for x in archives):
        p.ask("Arşiv işlemi veya yerel arşiv yolu doğrulanamadı.")
        return
    for path in archives:
        _check_path(path, cwd)
    if modes[0] in ("-c", "--create"):
        if archives and archives[0] != "-":
            p.write(archives[0], cwd)
        for folder in directories:
            cwd = _check_path(folder, cwd)
        for path in files:
            _check_path(path, cwd)
    elif modes[0] in ("-x", "--extract", "--get"):
        _extract(p, cwd, directories, files)


def _operands(p, args, flags, values):
    """Tek tireli uzun seçenek kullanan araçlarda gerçek dosya adlarını bul."""
    flags, values = set(flags.split()), set(values.split())
    paths = []
    it = iter(args)
    for arg in it:
        if arg in values:
            if next(it, None) is None:
                p.ask("Seçeneğin değeri eksik.")
        elif arg not in flags:
            if arg.startswith("-") and arg != "-":
                p.ask("Bu seçenek ek dosyaya erişebilir veya işlemi değiştirebilir.")
            else:
                paths.append(arg)
    return paths


def _media(p, name, args, cwd):
    if name == "pdftotext":
        paths = _operands(p, args, "-layout -raw -nopgbrk -q -htmlmeta -bbox -bbox-layout -tsv -cropbox",
                          "-f -l -r -x -y -W -H -enc -eol -fixed -colspacing")
        if not 1 <= len(paths) <= 2:
            p.ask("Metin çıktısı belirlenemedi.")
        elif paths[-1] != "-":
            dest = paths[1] if len(paths) == 2 else posixpath.splitext(paths[0])[0] + ".txt"
            p.write(dest, cwd)
        return
    if name in ("identify", "convert"):
        paths = _operands(
            p, args, "-verbose -ping -quiet -regard-warnings -strip -auto-orient -flatten -normalize "
            "-monochrome -negate -flip -flop -trim +repage +adjoin",
            "-format -resize -quality -rotate -scale -thumbnail -crop -gravity -extent -background "
            "-colorspace -depth -compress -density -alpha -border -bordercolor -geometry -filter -blur")
        if any(":" in path or path.startswith(("@", "|")) for path in paths):
            p.ask("Görüntü aracı özel bir kaynak veya hedef kullanabilir.")
        if name == "identify":
            return
        if len(paths) < 2:
            p.ask("Görüntünün yazılacağı dosya belirsiz.")
            return
        paths = paths[-1:]
    else:
        # Her -i bir girdi tüketir. Kalan dosyaların her biri ayrı çıktı olabilir.
        if any(re.search(r"(?:[a-zA-Z]+://|^(?:file|concat|subfile|tcp|udp|rtmp|srt|crypto|data):"
                         r"|(?:^|[,;])(?:a?movie|subtitles|drawtext|sendcmd|zmq|metadata|ametadata)\b)", x)
               for x in args):
            p.ask("Medya komutu ağ bağlantısı veya ek dosya kullanabilir.")
        paths = _operands(
            p, args, "-y -n -hide_banner -nostdin -stats -nostats -an -vn -sn -dn -shortest -bitexact "
            "-show_streams -show_format -show_chapters -show_frames -show_packets -show_error -show_data "
            "-count_frames -count_packets -pretty -print_filename -sexagesimal",
            "-i -v -loglevel -ss -t -to -r -s -ar -ac -b -b:v -b:a -c -c:v -c:a -codec -codec:v -codec:a "
            "-vcodec -acodec -q:v -q:a -qscale:v -crf -preset -tune -pix_fmt -threads -map -map_metadata "
            "-movflags -frames:v -vframes -vf -af -filter:v -filter:a -metadata -f -of -print_format "
            "-show_entries -select_streams -read_intervals -probesize -analyzeduration")
        for i, x in enumerate(args):
            if x in ("-vf", "-af", "-filter:v", "-filter:a") and i + 1 < len(args):
                if re.search(r"(?i)(?:file|path|url|filename)\s*=|(?:^|[,;])\s*(?:movie|amovie|zmq)", args[i + 1]):
                    p.ask("Medya filtresi ek dosya veya ağ bağlantısı kullanabilir.")
            if x == "-f" and args[i + 1:i + 2] and args[i + 1] not in (
                    "mp4", "mp3", "wav", "flac", "avi", "matroska", "webm", "image2", "gif", "null", "ogg"):
                p.ask("Medya biçimi ek hedeflere yazabilir.")
        if name == "ffprobe":
            return
        if not paths:
            p.ask("Medya çıktısı belirlenemedi.")
    for path in paths:
        if path != "-":
            if ":" in path or "|" in path:
                p.ask("Medya çıktısı yerel bir dosya değil.")
            p.write(path, cwd)


def _sqlite(p, args):
    flags = {"-readonly", "--readonly", "-header", "-headers", "-noheader", "-column", "-csv",
             "-json", "-list", "-line", "-batch", "-bail", "-tabs", "-safe"}
    it = iter(args)
    readonly = False
    for arg in it:
        if arg not in flags:
            break
        readonly |= arg in ("-readonly", "--readonly")
    else:
        p.ask("SQLite veritabanı belirtilmemiş.")
        return
    if not readonly or arg.startswith(("-", "file:")):
        p.ask("SQLite salt okunur bir yerel veritabanıyla sınırlandırılmadı.")
    for sql in it:
        if re.fullmatch(r"\.(?:tables|schema|databases|indexes)(?:[ \t]+[\w*]+)?", sql.strip(), re.I):
            continue
        if re.search(r"\b(?:delete|drop)\b", sql, re.I):
            p.action("sil")
        if (not re.match(r"\s*(?:select|with|explain|pragma)\b", sql, re.I)
                or re.search(r"(?im)^\s*\.|\b(?:attach|detach|insert|delete|update|drop|replace|create|"
                             r"alter|vacuum|load_extension|writefile|readfile|edit|system|shell|eval)\b", sql)
                or re.search(r"\bpragma\b[^;]*=", sql, re.I)):
            p.ask("SQLite ek komut çalıştırabilir veya veritabanını değiştirebilir.")


def _query(name, args):
    a = [x for x in args if not x.startswith("-")]
    sub = a[0] if a else ""
    if name == "bluetoothctl":
        return sub in ("show", "devices", "list", "info", "paired-devices") and args[0] == sub
    if name in ("brightnessctl", "pactl", "wpctl"):
        it = iter(args)
        for arg in it:
            if name == "brightnessctl" and arg in ("-d", "--device", "-c", "--class"):
                next(it, None)
            elif name == "brightnessctl" and arg.startswith(("--device=", "--class=")):
                continue
            elif name == "pactl" and arg in ("--format", "-f"):
                next(it, None)
            elif name == "pactl" and arg.startswith("--format="):
                continue
            elif arg not in ("-q", "-m", "--quiet", "--machine-readable", "-n", "--names"):
                sub = arg
                break
        else:
            return False
        if name == "brightnessctl":
            return sub in ("get", "g", "set", "s", "info", "i", "max", "m")
        if name == "pactl":
            return (sub in ("info", "list", "get-default-sink", "get-default-source")
                    or re.fullmatch(r"(get|set)-(sink|source|sink-input|source-output)-(volume|mute)", sub))
        return sub in ("status", "inspect", "get-volume", "get-mute", "get", "get-default",
                       "set-volume", "set-mute")
    if name == "systemctl" and "--failed" in args and all(x in ("--user", "--failed", "--no-legend", "--no-pager", "--all") for x in args):
        return True
    if name == "systemctl":
        it = iter(args)
        for arg in it:
            if not arg.startswith("-"):
                sub = arg
                break
            if arg in ("-p", "--property", "-t", "--type", "--state"):
                next(it, None)
            elif arg not in ("--user", "--system", "--no-pager", "--no-legend", "--all", "-a",
                             "--failed", "--quiet", "-q", "--full", "-l", "--plain", "--no-block",
                             "--value") and not arg.startswith(("--property=", "--type=", "--state=")):
                return False
        else:
            return False
        return (sub in ("status", "show", "cat", "help", "list", "get-default", "get-property")
                or sub.startswith(("list-", "is-"))) and not _has(args, "--now", "--kill-whom")
    if name == "journalctl":
        return not any(x.startswith(("--vacuum", "--rotate", "--flush", "--sync", "--relinquish",
                                     "--smart-relinquish", "--setup-keys", "--update-catalog")) for x in args)
    if name == "ip":
        return not any(x.startswith("-b") and x not in ("-br", "-brief") for x in args) and (
            sub in ("a", "addr", "address", "link", "l", "r", "route", "neigh", "n",
                    "rule", "maddr", "tunnel", "netns") and
            (len(a) == 1 or a[1] in ("s", "sh", "show", "list", "get", "ls")))
    if name == "nmcli":
        if _has(args, "--show-secrets", "-s"):
            _deny_secret()
        it = iter(args)
        a = []
        for arg in it:
            if arg in ("-f", "--fields", "-g", "--get-values", "-m", "--mode", "-c", "--colors"):
                next(it, None)
            elif arg not in ("-t", "--terse", "-p", "--pretty"):
                a.append(arg)
        if a and a[0] not in ("dev", "device", "con", "connection", "general", "radio", "networking"):
            return False
        if len(a) < 2:
            return True
        if a[0] in ("dev", "device") and a[1] == "wifi":
            return len(a) == 2 or a[2] == "list"
        return a[1] in ("status", "show", "list", "connectivity", "permissions") or (
            a[0] == "radio" and a[1:] in (["wifi"], ["all"], ["wwan"]))
    if name == "swaymsg":
        flags = [x for x in args if x not in ("-r", "--raw", "-p", "--pretty", "-q", "--quiet")]
        return (len(flags) == 2 and flags[0] in ("-t", "--type")
                and re.fullmatch(r"get_[a-z_]+", flags[1]))
    if name == "nvidia-smi":
        if "-c" in args and args[:1] not in (["pmon"], ["dmon"]):
            return False
        return all(re.fullmatch(r"-q|-L|-x|--list-gpus|--query(?:-\w+)*(?:=[\w.,-]+)?|--format=[\w,]+|-i|--id=\d+|\d+|pmon|dmon|-c|-s|[pucm]{1,4}", x) for x in args)
    if name == "tmux":
        if any(";" in x or "#" in x for x in args):
            return False
        return args[:1] in (["ls"], ["list-sessions"], ["list-windows"], ["list-panes"]) or args[:1] == ["capture-pane"] and "-p" in args and "-b" not in args
    if name in ("docker", "podman"):
        return args[:1] in (["ps"], ["images"], ["stats"], ["version"], ["info"]) and (args[0] != "stats" or "--no-stream" in args)
    if name == "playerctl":
        return not _has(args, "--playerctl") and any(x in (
            "play", "pause", "play-pause", "next", "previous", "stop", "metadata", "status",
            "volume", "position", "loop", "shuffle", "-l", "--list-all") for x in args)
    return False


def _program(p, name, a, cwd):
    # Denetlenen bir komutun çıktısı salt veri olarak kullanılabilir.
    # Bunu program, yazma hedefi veya kod olarak yorumlamaya izin verme.
    data_only = name in ("cat", "wc", "head", "tail", "ls", "stat", "basename", "dirname", "du", "upower",
                         "grep", "cut", "tr", "seq", "md5sum", "sha256sum", "notify-send", "sleep", "bc",
                         "paste", "comm", "diff", "strings", "numfmt", "column", "cal")
    if (any(_UNKNOWN in (x.replace(_OUTPUT, "") if data_only else x) for x in a)
            and name not in ("echo", "printf", "true", ":", "test", "[")):
        p.ask("Komutun bazı argümanları çalıştırılmadan belirlenemiyor.")
    if name in ("rm", "rmdir", "shred", "truncate", "dd", "unlink", "wipefs") or name.startswith("mkfs"):
        p.action("sil")
        p.ask("Dosyalar veya disk verileri kalıcı olarak silinebilir.")
    elif name in ("kill", "killall", "pkill", "reboot", "poweroff", "halt", "shutdown"):
        p.action("kapat")
        if _stop_process(p, name, a):
            p.allow("Kullanıcının durdurulmasını istediği betik durduruluyor.")
        else:
            p.ask("Bir süreç veya sistem durdurulacak.")
    elif name in ("scp", "rsync", "mail", "mailx", "sendmail"):
        p.action("gonder")
        p.ask("Veri başka bir sisteme veya kişiye gönderilebilir.")
    elif name in ("sudo", "doas", "su"):
        p.ask("Komut başka yetkilerle çalıştırılacak.")
        if any(x in ("rm", "shred", "rmdir", "truncate", "-delete") for x in a):
            p.action("sil")
    elif name in ("ssh", "sftp"):
        p.ask("Komut uzak bir bilgisayara bağlanacak.")
    elif name in ("at", "crontab"):
        p.ask("Komut zamanlanmış görevleri etkileyebilir.")
    elif name in ("dnf", "yum", "rpm", "apt", "apt-get", "pacman", "flatpak", "pip", "pip3", "npm"):
        p.ask("Paket yöneticisi kurulu yazılımları değiştirebilir.")
    elif name in ("node", "nodejs", "perl"):
        p.ask("Bu dildeki kodun etkileri çalıştırmadan doğrulanamıyor.")
    elif name in ("mkdir", "touch", "tee", "cp", "mv", "ln"):
        _files(p, name, a, cwd)
    elif name in ("tar", "zip", "unzip"):
        _archive(p, name, a, cwd)
    elif name in ("ffmpeg", "convert", "ffprobe", "identify", "pdftotext"):
        _media(p, name, a, cwd)
    elif name == "sqlite3":
        _sqlite(p, a)
    elif name == "exiftool":
        for arg in a:
            if arg.startswith("-") and (not re.fullmatch(r"-[a-zA-Z0-9_:*-]+", arg)
                    or re.match(r"-(?:o$|w|geotag|tagsfromfile|addtagsfromfile|srcfile|config|execute|"
                                r"delete|restore|overwrite|if|p$|extfrom|csvdelim|api|userparam|efile|echo)", arg, re.I)):
                p.ask("ExifTool dosya değiştirebilir veya ek kod okuyabilir.")
    elif name == "xxd":
        args = [x for x in a if not re.fullmatch(r"-[cglso][+-]?(?:0x[\da-fA-F]+|\d+)", x)]
        paths = _operands(p, args, "-a -b -C -E -e -i -p -ps -u -v", "-c -g -l -s -o")
        if len(paths) > 1:
            p.ask("xxd ikinci dosyaya yazabilir.")
    elif name == "shuf":
        _, opts = _options(p, a, "erz", "ino", "--echo --repeat --zero-terminated",
                           "--input-range --head-count --output --random-source")
        for k, v in opts:
            if k in ("-o", "--output"):
                p.write(v, cwd)
    elif name == "xdg-open":
        if len(a) != 1 or a[0].startswith("-"):
            p.ask("Açılacak adres veya dosya belirlenemedi.")
        elif a[0].startswith("file:///"):
            p.local(unquote(a[0][7:]), cwd, tmp=False)
        elif not _web_url(a[0]):
            if re.match(r"^[A-Za-z][\w+.-]*:", a[0]):
                p.ask("Yalnız HTTP ve HTTPS adresleri doğrudan açılabilir.")
            else:
                p.local(a[0], cwd, tmp=False)
        p.allow("Web adresi veya evdeki dosya varsayılan uygulamada açılıyor.")
    elif name == "gtk-launch":
        if not a or not re.fullmatch(r"[\w][\w.-]*", a[0]) or not all(_web_url(x) for x in a[1:]):
            p.ask("Masaüstü uygulaması veya açacağı adres doğrulanamadı.")
        p.allow("Masaüstü uygulaması başlatılıyor.")
    elif name == "notify-send":
        p.allow("Yerel masaüstü bildirimi gösteriliyor.")
    elif name == "sed":
        _sed(p, a, cwd)
    elif name in ("curl", "wget"):
        _http(p, name, a, cwd)
    elif name == "git":
        _git(p, a, cwd)
    elif name == "find":
        if any(x in a for x in ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint",
                                 "-fprint0", "-fprintf", "-fls")):
            if "-delete" in a or any(x in a for x in ("rm", "shred", "rmdir", "unlink")):
                p.action("sil")
            p.ask("find dosyaları değiştirebilir veya komut çalıştırabilir.")
    elif name in ("awk", "gawk", "mawk"):
        if (_short(a, "filE") or _has(a, "--file", "--load", "--include", "--exec")
                or any(re.search(r"system\s*\(|getline|@(?:include|load)|(?<!\|)\|(?!\|)|\bprintf?\b[^;}]*>", x)
                       for x in a)):
            p.ask("awk dış komut çalıştırabilir veya dosyaya erişebilir.")
    elif name == "rg":
        if _has(a, "--pre", "--hostname-bin", "--search-zip", "-z"):
            p.ask("Arama harici bir program çalıştırabilir.")
    elif name == "sort":
        if _short(a, "o") or _has(a, "--output", "--compress-program"):
            p.ask("Sıralama dosyaya yazabilir veya yardımcı program çalıştırabilir.")
    elif name == "jq":
        if _has(a, "-f", "--from-file") or any(re.search(r"\b(include|import)\s", x) for x in a):
            p.ask("Harici jq programı denetlenemiyor.")
    elif name == "date":
        if _short(a, "s") or _has(a, "--set") or any(x.isdigit() and len(x) >= 8 for x in a):
            p.ask("Sistem saati değişebilir.")
    elif name == "top":
        if not _short(a, "b"):
            p.ask("Etkileşimli top süreçleri değiştirebilir.")
    elif name in _READ:
        if (name == "hostnamectl" and a not in ([], ["status"], ["hostname"])
                or name == "sensors" and (_short(a, "s") or "--set" in a)
                or name == "units" and (_short(a, "L") or _has(a, "--log"))
                or name == "file" and (_short(a, "C") or "--compile" in a)
                or name == "tree" and _short(a, "o")
                or name == "ss" and (_short(a, "K") or "--kill" in a)
                or name == "printf" and any(x.startswith("-v") for x in a)
                or name == "uniq" and len([x for x in a if not x.startswith("-")]) > 1):
            p.ask("Bu seçenek veriyi veya sistem ayarlarını değiştirebilir.")
    elif _query(name, a):
        if name == "playerctl":
            p.allow("Bu medya oynatıcı işlemi için onay gerekmiyor.")
        elif name in ("wpctl", "pactl", "brightnessctl"):
            p.allow("Yerel ses veya parlaklık ayarına erişiliyor.")
    else:
        if name == "systemctl" and set(a) & {"stop", "kill", "poweroff", "reboot", "halt"}:
            p.action("kapat")
        p.ask("Komutun yalnızca bilgi okuduğu veya güvenli bir yerel işlem yaptığı doğrulanamadı.")


# Python'u eval/exec ile sınamak yerine, yalnız tanınan AST düğümlerine ve
# çağrılara izin ver. Yazılacak yol ve kip statik olarak bilinmeli.
_MODULES = set("""math statistics json csv pathlib os os.path sys datetime time re collections
itertools random string textwrap""".split())
_BUILTINS = set("""
print abs all any bin bool chr dict divmod enumerate float format frozenset hex int
isinstance len list max min oct ord pow range repr reversed round set sorted str sum tuple zip
map filter next iter bytes bytearray
""".split())
_PURE = set("""
json.loads json.dumps json.load json.dump csv.reader csv.DictReader csv.writer csv.DictWriter
csv.QUOTE_ALL csv.QUOTE_MINIMAL csv.QUOTE_NONE csv.QUOTE_NONNUMERIC
datetime.date.today datetime.date.fromisoformat datetime.datetime.now datetime.datetime.today
datetime.datetime.strptime datetime.datetime.fromisoformat datetime.datetime.fromtimestamp
datetime.datetime.utcnow datetime.timedelta datetime.time datetime.timezone datetime.timezone.utc
datetime.UTC time.time time.ctime
os.getcwd os.uname os.cpu_count os.getpid re.findall re.match re.search re.sub re.split re.fullmatch
re.compile re.finditer re.escape re.subn re.IGNORECASE re.I re.M re.MULTILINE re.S re.DOTALL
os.path.join os.path.basename os.path.dirname os.path.abspath os.path.normpath os.path.expanduser
collections.Counter collections.defaultdict collections.deque collections.OrderedDict collections.ChainMap
pathlib.Path pathlib.Path.cwd
random.random random.randint random.choice random.choices random.sample random.shuffle random.randrange
random.uniform random.seed random.Random random.getrandbits
string.ascii_letters string.ascii_lowercase string.ascii_uppercase string.digits string.hexdigits
string.octdigits string.printable string.punctuation string.whitespace string.capwords string.Template
textwrap.wrap textwrap.fill textwrap.indent textwrap.dedent textwrap.shorten textwrap.TextWrapper
itertools.chain.from_iterable
""".split())
_READ_CALLS = set("""
os.listdir os.stat os.scandir os.path.exists os.path.getsize os.path.isfile os.path.isdir
os.path.getmtime open
""".split())
_READ_METHODS = set("read_text read_bytes exists is_file is_dir iterdir stat glob rglob".split())
# These tell that a file is there, how large and how old, never what is in it: then the path may be worked out by the code.
_ABOUT = set("os.stat os.path.exists os.path.getsize os.path.isfile os.path.isdir os.path.getmtime".split())
_METHODS = set("""
read readline readlines strip rstrip lstrip split splitlines join lower upper
startswith endswith count find get items keys values most_common isoformat strftime timestamp date
total_seconds findall search match fullmatch sub group groups groupdict append extend add update
encode decode title capitalize casefold isdigit isalpha rsplit partition expanduser
writerow writerows writeheader substitute safe_substitute wrap fill
""".split())
_FIELDS = set("name suffix suffixes stem parent parts year month day hour minute second days st_size st_mtime".split())
_ATTRS = _PURE | _READ_CALLS | {
    "os.path", "sys.version", "sys.version_info", "sys.platform", "sys.executable",
    "datetime.datetime", "datetime.date", "pathlib.Path.home", "sys.argv",
}


_NODES = (
    ast.Module, ast.Expr, ast.Constant, ast.Name, ast.Load, ast.Store,
    ast.Assign, ast.Import, ast.ImportFrom, ast.alias, ast.Call, ast.keyword, ast.Attribute,
    ast.With, ast.withitem, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
    ast.operator, ast.unaryop, ast.boolop, ast.cmpop, ast.Dict, ast.List, ast.Tuple, ast.Set,
    ast.Subscript, ast.Slice, ast.JoinedStr, ast.FormattedValue, ast.ListComp, ast.DictComp,
    ast.SetComp, ast.GeneratorExp, ast.comprehension, ast.If, ast.For, ast.Pass, ast.Break, ast.Continue,
)


def _python(p, code, cwd, named=False):
    # İstenen test veya sunucunun bilinen çağrılarına izin ver, diğer kararları koru.
    modules = _MODULES | {"unittest", "http.server"} if named else _MODULES

    def known(name):
        return (name in _ATTRS or re.fullmatch(r"(?:math|statistics|itertools)\.[a-z][a-z0-9_]*", name)
                or named and name in ("unittest.main", "http.server", "http.server.HTTPServer"))

    reason = "Python kodunun etkileri güvenle belirlenemedi."
    if len(code) > 16000:
        p.ask(reason)
        return
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        p.ask(reason)
        return
    names, constants, handles = {}, {}, set()
    direct_calls = {n.func for n in ast.walk(tree) if isinstance(n, ast.Call)}
    stored = set()
    writes = False
    protected = _BUILTINS | modules | {"open"}

    def symbol(node):
        if isinstance(node, ast.Name):
            return names.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return symbol(node.value) + "." + node.attr
        return "?"

    def method_allowed(node):
        if not isinstance(node, ast.Attribute):
            return False
        # os.read gibi bir modül işlevi ile dosya nesnesinin read yöntemi
        # aynı adı taşıyabilir. Modüllerde tam ad eşleşmesi gerekir.
        if symbol(node.value) in modules:
            return False
        if named and node.attr == "serve_forever" and isinstance(node.value, ast.Call):
            return symbol(node.value.func) == "http.server.HTTPServer"
        if node.attr in ("write", "writelines"):
            return (isinstance(node.value, ast.Call) and symbol(node.value.func) == "open"
                    or isinstance(node.value, ast.Name) and node.value.id in handles)
        return node.attr in _METHODS or node.attr in _READ_METHODS

    def literal(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return constants.get(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            left, right = literal(node.left), literal(node.right)
            if left is not None and right is not None:
                p.spend(len(left) + len(right))
                return left + right if isinstance(node.op, ast.Add) else posixpath.join(left, right)
        if isinstance(node, ast.Call):
            fn = symbol(node.func)
            if fn == "pathlib.Path.home" and not node.args:
                return _HOME
            if fn == "pathlib.Path.cwd" and not node.args:
                return cwd
            if isinstance(node.func, ast.Attribute) and node.func.attr == "expanduser" and not node.args:
                return literal(node.func.value)
            if fn in ("pathlib.Path", "os.path.join", "os.path.expanduser"):
                parts = [literal(x) for x in node.args]
                if None not in parts:
                    p.spend(sum(map(len, parts)))
                    return posixpath.join(*parts) if parts else "."

    def reading(node, about=False):
        path = literal(node)
        if path is None and about:
            return
        if path is None:
            p.ask("Python kodunun okuyacağı dosyanın yolu belirlenemedi.")
        else:
            return p.check_path(path, cwd)

    def check_open(node):
        nonlocal writes
        files = node.args[:1] + [k.value for k in node.keywords if k.arg == "file"]
        modes = node.args[1:] + [k.value for k in node.keywords if k.arg == "mode"]
        if (len(files) != 1 or len(modes) > 1 or
                any(k.arg not in ("file", "mode", "encoding", "errors", "newline") for k in node.keywords)):
            p.ask(reason)
        if files:
            path = literal(files[0])
            reading(files[0])
            mode = literal(modes[0]) if modes else "r"
            if mode in ("w", "wt", "wb") and path is not None:
                writes = True
                p.write(path, cwd)
            elif mode not in ("r", "rt", "rb"):
                p.ask("Python dosyayı doğrulanamayan bir kipte açabilir.")

    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            p.ask(reason)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            _secret(node.value)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for item in node.names:
                mod = node.module if isinstance(node, ast.ImportFrom) else item.name
                if mod not in modules or getattr(node, "level", 0) or item.name.startswith("_") or item.name == "*":
                    p.ask(reason)
                key = item.asname or item.name
                if key in names or (item.asname and key in protected):
                    p.ask(reason)
                protected.add(key)
                if isinstance(node, ast.ImportFrom):
                    names[key] = f"{mod}.{item.name}"
                    if not known(names[key]):
                        p.ask(reason)
                elif item.asname:
                    names[key] = item.name
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id not in constants:
                    constants[target.id] = literal(node.value)
                    if isinstance(node.value, ast.Call) and symbol(node.value.func) == "open":
                        handles.add(target.id)
                else:
                    p.ask(reason)
        elif isinstance(node, ast.withitem):
            if (isinstance(node.optional_vars, ast.Name) and isinstance(node.context_expr, ast.Call)
                    and symbol(node.context_expr.func) == "open"):
                handles.add(node.optional_vars.id)
        elif isinstance(node, ast.Attribute):
            if (isinstance(node.ctx, ast.Store)
                    or node.attr in _READ_METHODS and node not in direct_calls
                    or node.attr not in _FIELDS and not known(symbol(node)) and not method_allowed(node)):
                p.ask(reason)
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id != "__name__" or node.id == "open" and node not in direct_calls:
                p.ask(reason)
            if isinstance(node.ctx, ast.Store):
                if node.id in protected or node.id in stored:
                    p.ask(reason)
                stored.add(node.id)
        elif isinstance(node, ast.Call):
            fn = symbol(node.func)
            method = fn.rsplit(".", 1)[-1]
            if method in ("unlink", "remove", "rmtree", "rmdir", "removedirs", "truncate"):
                p.action("sil")
            if fn == "open":
                check_open(node)
            elif fn in _READ_CALLS:
                if node.args:
                    reading(node.args[0], fn in _ABOUT)
                elif fn not in ("os.listdir", "os.scandir"):
                    p.ask(reason)
            elif isinstance(node.func, ast.Attribute) and method in _READ_METHODS:
                base = reading(node.func.value, method in ("exists", "is_file", "is_dir", "stat"))
                if base and method in ("glob", "rglob"):
                    pattern = literal(node.args[0]) if node.args else None
                    if pattern is None:
                        p.ask(reason)
                    else:
                        _check_path(pattern, base)
            elif fn not in _BUILTINS and not known(fn) and not method_allowed(node.func):
                p.ask(reason)
    if not writes:
        p.allow("Python kodunda yalnızca hesaplama ve okuma işlemleri var.")
