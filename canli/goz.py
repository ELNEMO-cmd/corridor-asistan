"""The eye: what is on the front window, in words and with exact places. No picture, no model.

Places come from the program itself (AT-SPI), never from a model's guess: a wrong pointer is worse than none. That rule,
finding "where is X" among the words on the screen, holding a click to every word that was said, and never pointing at
secrets are taken from Nūs Companion (github.com/potlakai/nus-companion, Apache-2.0); written anew here for AT-SPI and Turkish.

Runs as a process of its own (goz.py --serve, JSON lines), so that a program that does not answer cannot stop the overlay.
"""
import json
import re
import secrets
import sys
import time
import unicodedata
from contextlib import suppress
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "ref"), str(HERE.parent), str(Path.home() / ".local/share/corridor/freefall/home-lib"), "/usr/lib/corridor"]
import masaustu_mcp as m                # noqa: E402
import home_browser as browser          # noqa: E402

KEEP_OUT = re.compile(r"parola|sifre|password|passcode|\bpin\b|cvv|cvc|guvenlik kod|security code|kart (?:no|num)|card num|iban|kimlik no|dogrulama kod|\botp\b")       # fields whose content is never read
GUESTS = {"corridor-windows": "windows", "corridor-zorin": "zorin"}
PRESSABLE = {"push button", "button", "toggle button", "check box", "radio button", "menu item", "check menu item", "radio menu item", "menu", "page tab",
             "link", "list item", "combo box", "option", "switch", "tree item", "entry", "text", "search box", "spin button"}
WRITABLE = {"entry", "text", "search box", "spin button", "terminal"}
# Not to be pressed on a mere match of names, and never without the user's yes.
FINAL = re.compile(r"\b(?:sil|gonder|satin al|ode|onayla|kaldir|yayinla|paylas|teslim et|bitir|sifirla|bosalt|iptal et|cikis yap|delete|send|submit|pay|buy|purchase|order|"
                   r"post|publish|share|confirm|remove|uninstall|erase|discard|sign out|log out|transfer|checkout|reset|empty)\b")
PRIVATE = re.compile(r"\b(?:banka\w*|bank|bankacilik\w*|parola\w*|sifre\w*|password\w*|sign in|log ?in|oturum ac\w*|giris yap\w*|1password|bitwarden|keepass\w*|gcr-prompter|wallet|cuzdan\w*|"
                     r"incognito|private (?:window|browsing)|ozel pencere|gizli pencere|private with tor)\b")
# Brave says it only in the name for screen readers: "Example Domain - Brave (Private)".
HIDDEN = re.compile(r"\((?:private|incognito|ozel|gizli)[^)]*\)\s*$")
SMALL = {"ve", "ile", "bir", "bu", "su", "o", "da", "de", "the", "a", "an", "of", "to", "in", "on"}
KIND = {"dugme", "dugmesi", "dugmesini", "dugmesine", "buton", "butonu", "butonuna", "tus", "tusu", "tusuna", "sekme", "sekmesi", "sekmesini", "sekmesine", "baglanti", "baglantisi", "baglantisina", "link", "linki", "linkine", "simge", "simgesi", "ikon", "ikonu",
        "menu", "menusu", "menusunu", "kutu", "kutusu", "kutusuna", "alan", "alani", "yazi", "yazisi", "yazisina", "video", "videosu", "videosunu", "resim", "resmi", "baslik", "basligi", "secenek", "secenegi", "bolum", "bolumu"}
ENDINGS = re.compile(r"(?:['’]?(?:n?[ıiuü]n|y?[ae]|[dt][ae]n?|y?[ıiuü]|n[ae]|s[ıiuü]n[ıiuüae]?|l[ae]r[ıi]?n?[ıiae]?))$")


def fold(text):
    text = unicodedata.normalize("NFKD", (text or "").replace("İ", "i").replace("I", "ı").casefold().replace("ı", "i"))
    return "".join(c for c in text if not unicodedata.combining(c))


def words(text):
    return re.findall(r"\w+", fold(text))


def once(text):
    """Cards repeat their words for screen readers: "56 min 56 min" is "56 min"."""
    half = len(text) // 2
    return text[:half] if len(text) % 2 and text[:half] == text[half + 1:] else text


def same(said, seen):
    """A spoken word against a written one: equal, or the same stem under a Turkish ending ("kaydete" for "Kaydet")."""
    if said == seen:
        return True
    if min(len(said), len(seen)) < 3:
        return False
    stem = ENDINGS.sub("", said)
    return len(stem) >= 3 and (stem == seen or stem == ENDINGS.sub("", seen)) or len(seen) >= 4 and said.startswith(seen) and len(said) - len(seen) <= 4


class Eye:
    def __init__(self):
        m.session()
        self.at = browser.connect()
        self.secret = False
        # id -> (node, role, label). An id is never given twice: a number approved in one look can not mean another
        # button after the next look. The model sees the short n of its own look instead.
        self.nodes, self.count = {}, secrets.randbits(96) << 32  # a fresh range even after a restart

    def keep(self, node, role, label):
        self.count += 1
        self.nodes[self.count] = (node, role, label)
        for old in [k for k in self.nodes if k <= self.count - 1500]:
            del self.nodes[old]
        return self.count

    def same_thing(self, number):
        """The node, when it is still the control that was shown under this id."""
        if number not in self.nodes:
            raise m.Hata("Bu öğe artık bilinmiyor; ekrana yeniden bak.")
        node, role, label = self.nodes[number]
        try:
            now = " ".join((node.get_name() or "").split()) or once(browser.inner_text(self.at, node, 160))
            state = node.get_state_set()
            fine = node.get_role_name() == role and state.contains(self.at.StateType.SHOWING) and state.contains(self.at.StateType.ENABLED)
        except Exception:
            fine, now = False, ""
        if not fine or now and fold(now)[:60] != fold(label)[:60] and role not in WRITABLE:
            raise m.Hata("Öğe bu arada değişti; basmadım. Ekrana yeniden bak.")
        return node, role, label

    def window(self):
        tree = m.core._ask(4)
        n = next((n for _, n in m.windows(tree).values() if n.get("focused")), None)
        if n is None:                   # an empty desktop, or the keyboard is in the assistant's own card
            shown = [n for _, n in m.windows(tree).values() if n.get("visible")]
            n = shown[-1] if shown else None
        if n is None:
            return None
        app = m.identities(n)[0] if m.identities(n) else ""
        return dict(id=n["id"], app=app, ad=" ".join((n.get("name") or "").split())[:120], kutu=m.client_rect(n)[:4], misafir=GUESTS.get(app, ""), _n=n)

    def front(self):
        """Which window is in front and whether it is a private one, without reading it. Two windows with one title: private if either is."""
        window = self.window()
        if window is None:
            return dict(pencere=None, gizli=False)
        out = dict(pencere={k: window[k] for k in ("id", "app", "ad", "kutu", "misafir")}, gizli=bool(PRIVATE.search(fold(f"{window['app']} {window['ad']}"))))
        if not window["misafir"] and not out["gizli"]:
            title = " ".join((window["_n"].get("name") or "").split())
            frames = []
            for app in m.children(self.at.get_desktop(0)):
                with suppress(Exception):
                    if app.get_process_id() == window["_n"].get("pid"):
                        frames += [f for f in m.children(app) if " ".join((f.get_name() or "").split()).startswith(title)]
            active = [f for f in frames if f.get_state_set().contains(self.at.StateType.ACTIVE)]
            out["gizli"] = any(HIDDEN.search(fold(f.get_name() or "")) for f in (active if len(active) == 1 else frames))
        if out["gizli"]:
            out["pencere"]["ad"] = "(özel ekran)"
        return out

    def scale(self, box):
        """Chromium reports page elements in real pixels but its own toolbar in logical ones."""
        for x, y, w, h, scale, *_ in m.outputs().values():
            if x <= box[0] < x + w and y <= box[1] < y + h:
                return scale or 1
        return 1

    def shadow(self, window):
        """Windows that draw their own frame count its shadow in: (left, top), to be taken off."""
        with suppress(Exception):
            r = self.at.Component.get_extents(m.accessible_root(self.at, window["_n"]), self.at.CoordType.WINDOW)
            wide, high = r.width - window["kutu"][2], r.height - window["kutu"][3]
            if 0 < wide <= 80 and 0 < high <= 100:
                return wide / 2, min(10, high / 2)
        return 0, 0

    def document(self):
        """The rectangle of the page itself inside the browser window."""
        window = self.window()
        if window is None or window["misafir"]:
            return None
        window["scale"] = self.scale(window["kutu"])
        stack, end = [m.accessible_root(self.at, window["_n"])], time.monotonic() + 1
        while stack and time.monotonic() < end:
            node = stack.pop()
            with suppress(Exception):
                if node.get_role_name() == "document web" and node.get_state_set().contains(self.at.StateType.SHOWING):
                    return self.place(node, window, True)
                stack.extend(c for c in reversed(list(m.children(node, 60))))
        return None

    def under(self, x, y):
        """The smallest control at this place of the screen: what a click there would press."""
        window = self.window()
        if window is None or window["misafir"]:
            return None
        window["scale"], secret, best = self.scale(window["kutu"]), self.secret, None
        for node, role, page, state in self.walk(window):
            if role in PRESSABLE and (box := self.place(node, window, page)) and box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]:
                if best is None or box[2] * box[3] <= best[0]:
                    best = box[2] * box[3], dict(ad=(" ".join((node.get_name() or "").split()) or once(browser.inner_text(self.at, node, 160)))[:120], rol=role)
        self.secret = secret
        return best[1] if best else None

    def focused(self):
        """The control that has the keyboard, by name; for a key that would press it."""
        window = self.window()
        if window is None or window["misafir"]:
            return None
        window["scale"], secret, found = 1, self.secret, None
        for node, role, _, state in self.walk(window, .8):
            if state.contains(self.at.StateType.FOCUSED) and role in PRESSABLE:
                found = dict(ad=(" ".join((node.get_name() or "").split()) or once(browser.inner_text(self.at, node, 160)))[:120], rol=role)
        self.secret = secret
        return found

    def value(self, node, role, label):
        """What stands in a field; never of one that looks like a password or a card."""
        if role not in WRITABLE or role == "terminal" or KEEP_OUT.search(fold(label)):
            return None
        text = " ".join((self.at.Text.get_text(node, 0, 400) or "").replace("\ufffc", " ").split())
        return text or " ".join(browser.full_text(self.at, node, 400).split())

    def place(self, node, window, page, part=None):
        """Logical screen rectangle, cut to the window; None when nothing of it can be seen."""
        kind = self.at.CoordType.WINDOW
        r = self.at.Text.get_range_extents(node, *part, kind) if part else self.at.Component.get_extents(node, kind)
        s = window["scale"] if page else 1
        x, y, w, h = window["kutu"]
        if "shadow" not in window:
            window["shadow"] = self.shadow(window)
        left, top = x + r.x / s - window["shadow"][0], y + r.y / s - window["shadow"][1]
        right, bottom = min(left + r.width / s, x + w), min(top + r.height / s, y + h)
        left, top = max(left, x), max(top, y)
        return [round(left), round(top), round(right - left), round(bottom - top)] if right - left >= 4 and bottom - top >= 4 else None

    def walk(self, window, seconds=1.2, most=3500):
        """(node, role, inside a page?) of everything that can be seen, in reading order."""
        end, count = time.monotonic() + seconds, 0
        stack = [(m.accessible_root(self.at, window["_n"]), False)]
        while stack and count < most and time.monotonic() < end:
            node, page = stack.pop()
            count += 1
            with suppress(Exception):
                role, state = node.get_role_name(), node.get_state_set()
                showing = state.contains(self.at.StateType.SHOWING)
                if role == "document web":
                    if not showing:
                        continue
                    page = True
                if m.password(node, role):
                    self.secret = self.secret or state.contains(self.at.StateType.FOCUSED)
                    continue
                if showing or count == 1:
                    yield node, role, page, state
                stack.extend((c, page) for c in reversed(list(m.children(node, 300))))

    def look(self, limit=110, letters=2600):
        """The scene for the model: window, address, numbered controls with places, visible text."""
        window = self.window()
        if window is None:
            return dict(pencere=None, ogeler=[], metin="", gizli=False)
        self.secret = False
        out = dict(pencere={k: window[k] for k in ("id", "app", "ad", "kutu", "misafir")}, adres="", ogeler=[], metin="", gizli=False)
        if window["misafir"]:
            return out
        window["scale"] = self.scale(window["kutu"])
        lines, fields, size, chosen = [], [], 0, ""
        try:
            for node, role, page, state in self.walk(window):
                name = " ".join((node.get_name() or "").split())
                if role == "frame" and HIDDEN.search(fold(name)):
                    self.secret = True
                    break
                if not page and role == "entry" and fold(name) in ("address and search bar", "adres ve arama cubugu"):
                    out["adres"] = (self.at.Text.get_text(node, 0, 300) or "").strip()
                if role in PRESSABLE and len(out["ogeler"]) < limit and not (role in ("list item", "text") and not node.get_n_actions()):
                    label = name or once(browser.inner_text(self.at, node, 160))
                    if not label and role in WRITABLE:
                        label = (node.get_attributes() or {}).get("placeholder-text") or node.get_description() or "adsız alan"
                    if label and (box := self.place(node, window, page)):
                        number = len(out["ogeler"]) + 1
                        flags = [w for f, w in (("FOCUSED", "odakta"), ("CHECKED", "işaretli"), ("SELECTED", "seçili")) if state.contains(getattr(self.at.StateType, f))]
                        if not state.contains(self.at.StateType.ENABLED):
                            flags.append("pasif")
                        with suppress(Exception):
                            if page and (value := self.value(node, role, label)) is not None:
                                fields.append(f"[{label[:40]}] = {value[:300] or '(boş)'}" + (" (imleç burada)" if "odakta" in flags else ""))
                        out["ogeler"].append(dict(n=number, id=self.keep(node, role, label), rol=role, ad=label[:80], kutu=box, **({"sayfa": True} if page else {}), **({"hal": ", ".join(flags)} if flags else {})))
                        continue
                if size < letters and role in ("paragraph", "heading", "label", "static", "text", "table cell", "block quote", "list item", "section", "terminal", "document text"):
                    text = " ".join(browser.full_text(self.at, node, 500).split())
                    if len(text) > 1 and text not in lines[-6:]:
                        lines.append(("# " if role == "heading" else "") + text)
                        size += len(text)
                if not chosen:
                    with suppress(Exception):
                        if self.at.Text.get_n_selections(node):
                            r = self.at.Text.get_selection(node, 0)
                            chosen = " ".join((self.at.Text.get_text(node, r.start_offset, r.end_offset) or "").split())[:600]
        except m.Hata:
            out["not"] = "Bu program içeriğini yazı olarak vermiyor."
        if self.secret or PRIVATE.search(fold(f"{window['app']} {window['ad']}")):
            # Nothing of a private screen leaves this process, whoever asks.
            return dict(pencere=dict(out["pencere"], ad="(özel ekran)"), adres="", ogeler=[], metin="", gizli=True, secili="")
        out.update(metin="\n".join(fields[:14] + ["\n".join(lines)[:letters]]),       # what stands in the fields first: it is what two people change by turns
                    gizli=False, secili=chosen)
        return out

    def find(self, said, act=False, most=3):
        """Places of the named thing, best first. For a click every word must be there and the label must not say more of a kind."""
        window = self.window()
        if window is None or window["misafir"]:
            return []
        self.secret, window["scale"] = False, self.scale(window["kutu"])
        asked = [w for w in words(said) if w not in SMALL]
        named = [w for w in asked if w not in KIND] or asked
        if not named or len(named) == 1 and len(named[0]) < 2:
            return []
        hits = []
        with suppress(m.Hata):
            for node, role, page, state in self.walk(window):
                label = " ".join((node.get_name() or "").split())
                control = role in PRESSABLE and not (role in ("list item", "text") and not node.get_n_actions())
                if control and not label:
                    label = once(browser.inner_text(self.at, node, 160))
                own = "" if control else " ".join(browser.full_text(self.at, node, 700).split()) if role in ("paragraph", "heading", "label", "static", "table cell", "text", "block quote", "list item", "section") else ""
                text = label if control else own
                if not text:
                    continue
                seen = words(text)
                matched = sum(any(same(w, s) for s in seen) for w in named)
                if matched < (len(named) if act or len(named) <= 2 else max(2, -(-len(named) * 3 // 5))):
                    continue
                if act and (not control or not state.contains(self.at.StateType.ENABLED)):
                    continue
                part = None
                if not control and len(text) > 60:          # ring the words, not the whole paragraph
                    raw = self.at.Text.get_text(node, 0, 700) or ""
                    spans = [w.span() for w in re.finditer(r"\w+", raw) if any(same(a, fold(w[0])) for a in named)]
                    if spans:
                        part = (spans[0][0], max(e for _, e in spans if e - spans[0][0] < 90))
                box = self.place(node, window, page, part)
                if not box:
                    continue
                # Exact names first, then the shortest label that has every word, controls before text.
                exact = seen == named
                score = 100 * matched / len(named) + 60 * exact + 25 * control - min(40, len(seen) - matched)
                hits.append((score, len(hits), dict(kutu=box, metin=text[:90], rol=role, basilir=control, kesin=bool(FINAL.search(fold(label)))), node))
        hits.sort(key=lambda h: (-h[0], h[1]))
        out = []
        for score, _, hit, node in hits:
            x, y, w, h = hit["kutu"]
            if any(abs(x - o["kutu"][0]) < 12 and abs(y - o["kutu"][1]) < 12 or o["kutu"][0] <= x + w / 2 <= o["kutu"][0] + o["kutu"][2] and o["kutu"][1] <= y + h / 2 <= o["kutu"][1] + o["kutu"][3] for o in out):
                continue                                    # a link and the text inside it are one place
            if out and score < hits[0][0] - 30:
                break
            name = " ".join((node.get_name() or "").split()) or once(browser.inner_text(self.at, node, 160))
            out.append(dict(hit, id=self.keep(node, hit["rol"], name)))
            if len(out) >= most:
                break
        return out

    def press(self, number):
        node, role, label = self.same_thing(number)
        if role in WRITABLE:
            if not self.at.Component.grab_focus(node):
                raise m.Hata("Alana odaklanılamadı.")
        else:
            browser.act(node)
        return label

    def write(self, number, text):
        """Puts text into the field itself, without the keyboard. True: the field shows it; False: it has to be typed."""
        node, role, label = self.same_thing(number)
        if m.password(node, role):
            raise m.Hata("Parola alanına yazmam.")
        done = False
        self.at.Component.grab_focus(node)              # Enter afterwards has to reach this field
        time.sleep(.15)
        if not self.has_focus(number):
            raise m.Hata("Seçilen alan odakta olmadığı için yazmadım.")
        with suppress(Exception):
            done = self.at.EditableText.set_text_contents(node, text)
        if done:
            for _ in range(8):
                time.sleep(.05)
                if (self.at.Text.get_text(node, 0, len(text) + 5) or "").strip() == text.strip():
                    return True
        for _ in range(6):
            if self.has_focus(number):
                return False
            time.sleep(.05)
        raise m.Hata("Alana odaklanılamadı; başka bir yere yazmamak için yazmadım.")

    def has_focus(self, number):
        with suppress(Exception):
            return self.nodes[number][0].get_state_set().contains(self.at.StateType.FOCUSED)
        return False

    def mark(self, number=None):
        """A short value that changes when the user did the shown step: window, address, or the control itself."""
        window = self.window()
        value = [window and window["id"], window and window["ad"]]
        if number in self.nodes:
            with suppress(Exception):
                node = self.nodes[number][0]
                s, t = node.get_state_set(), self.at.StateType
                value += [s.contains(k) for k in (t.SHOWING, t.CHECKED, t.SELECTED, t.EXPANDED, t.PRESSED, t.FOCUSED)]
                return value
            value.append("gone")
        return value


def answer(eye, order):
    op = order["op"]
    if op == "sahne":
        return eye.look(**{k: order[k] for k in ("limit", "letters") if k in order})
    if op == "bul":
        return dict(yerler=eye.find(order["soz"], order.get("bas") is True))
    if op == "bas":
        return dict(ad=eye.press(order["id"]))
    if op == "yaz":
        return {} if eye.write(order["id"], order["metin"]) else {"odak": True}
    if op == "odakta":
        return dict(odakta=eye.has_focus(order["id"]))
    if op == "on":
        return eye.front()
    if op == "belge":
        return dict(kutu=eye.document())
    if op == "altinda":
        return dict(oge=eye.under(order["x"], order["y"]))
    if op == "odaktaki":
        return dict(oge=eye.focused())
    if op == "iz":
        return dict(iz=eye.mark(order.get("id")))
    if op == "pencere":
        w = eye.window()
        return dict(pencere=w and {k: w[k] for k in ("id", "app", "ad", "kutu", "misafir")})
    raise ValueError(op)


def serve():
    eye = Eye()
    for line in sys.stdin:
        try:
            out = answer(eye, json.loads(line))
        except (m.Hata, browser.BrowserError) as error:
            out = dict(hata=str(error))
        except Exception as error:              # a window that closes in the middle of a look
            out = dict(hata=f"Ekran okunamadı ({type(error).__name__}).")
        print(json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        serve()
    else:
        eye, began = Eye(), time.monotonic()
        value = eye.find(" ".join(sys.argv[2:]), sys.argv[1] == "bas") if len(sys.argv) > 2 else eye.look()
        print(json.dumps(value, ensure_ascii=False, indent=1)[:4000], round(time.monotonic() - began, 2), "sn")
