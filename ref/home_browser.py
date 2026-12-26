"""Read and use the page in the focused Brave window through the accessibility tree (AT-SPI).

Runs as a short-lived helper: `home_browser.py '{"op": ...}'` prints one JSON object. It never
sees cookies, passwords or the profile; it can do what a screen reader can. Brave must have been
started with --force-renderer-accessibility.
"""
from collections import Counter
import json
import re
import subprocess
from pathlib import Path
import sys
import time
import warnings

warnings.simplefilter("ignore")
CLICKABLE = {"link", "push button", "button", "toggle button", "check box", "radio button", "menu item",
             "page tab", "combo box", "list item", "option"}
FIELDS = {"entry", "text", "combo box", "spin button", "search box"}
SKIP = {"scroll bar", "separator", "image", "static"}
TOOLBAR = {"geri": ("Back", "Geri"), "ileri": ("Forward", "İleri"), "yenile": ("Reload", "Yeniden yükle", "Yenile"),
           "yer_imi": ("Bookmark this tab", "Bu sekmeyi yer işaretlerine ekle", "Edit bookmark for this tab"),
           "yeni_sekme": ("New Tab", "Yeni Sekme", "Yeni sekme")}
LIMIT = 6000          # nodes visited
SECONDS = 9


class BrowserError(Exception):
    """Fixed local messages only."""


class HumanCheck(Exception):
    """The site wants to see a person. The assistant never answers that; the user does."""


SEARCHY = re.compile(r"\b(?:search|ara|arama|find|bul)\b")
HUMAN = re.compile(r"captcha|(?:verify|confirm|prove)\w* (?:that )?you(?:'re| are) (?:a )?human|human verification|not a robot|unusual traffic|"
                   r"are you a robot|checking your browser|just a moment|robot olmad|insan oldugun|olagandisi trafik|guvenlik dogrulamasi")


def human_check(page):
    inside = [i for i in page["items"] if i["page"]]
    words = fold(" ".join([page["title"], *page["text"][:12], *(i["name"] for i in inside[:25])]))
    # Short pages only: an article about captchas is not a check.
    return len(inside) < 30 and (HUMAN.search(words) is not None
                                 or len(inside) < 12 and any(fold(i["name"]) in ("verify", "dogrula") for i in inside))


def fold(text):
    text = text.replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))
    return " ".join(re.sub(r"[^\w%+#.@/-]+", " ", text).split())


def score(wanted, name):
    """How well an element's name answers the request; 0 = no match."""
    a, b = fold(wanted), fold(name)
    if not a or not b:
        return 0
    if a == b:
        return 100
    if b.startswith(a) and len(a) >= 3:
        return 80 - min(len(b) - len(a), 30)
    words = a.split()
    if len(a) >= 3 and re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", b):
        return 60 - min(len(b) - len(a), 30)
    if len(words) > 1 and all(w in b.split() for w in words):
        return 40
    return 0


def pick(items, wanted, roles):
    """Best element; refuses a tie between different names instead of guessing."""
    ranked = sorted(((score(wanted, i["name"]), i) for i in items if i["role"] in roles), key=lambda x: -x[0])
    ranked = [x for x in ranked if x[0] > 0]
    if not ranked:
        return None
    best = [i for s, i in ranked if s == ranked[0][0]]
    best = [i for i in best if not i.get("offscreen")] or best
    if len(best) > 1 and "entry" in roles:
        raise BrowserError("Birden çok yazı alanı eşleştiği için durdum.")
    if len({fold(i["name"]) for i in best}) > 1:
        raise BrowserError("Birden çok benzer öğe var: " + ", ".join(sorted({i["name"][:40] for i in best})[:5]))
    return best[0]


def sway(*args):
    return subprocess.run(["swaymsg", *args], capture_output=True, text=True, timeout=4).stdout


def brave_window():
    """(con_id, title) of the focused, else most recently used, Brave window on this desktop."""
    found = []

    def walk(node, rank):
        if node.get("app_id") in ("brave-browser", "brave") or (node.get("window_properties") or {}).get("class") == "Brave-browser":
            found.append((not node.get("focused"), rank, node["id"], node.get("name") or ""))
        order = {cid: i for i, cid in enumerate(node.get("focus", []))}
        for child in node.get("nodes", []) + node.get("floating_nodes", []):
            walk(child, rank + (order.get(child.get("id"), 99),))
    walk(json.loads(sway("-r", "-t", "get_tree") or "{}"), ())
    if not found:
        raise BrowserError("Açık Brave penceresi yok.")
    found.sort()
    return found[0][2], found[0][3]


def connect():
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    Atspi.init()
    Atspi.set_timeout(3000, 8000)
    return Atspi


def frame(Atspi, title, pid=None):
    desktop = Atspi.get_desktop(0)
    frames = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None or "brave" not in (app.get_name() or "").lower():
            continue
        for k in range(app.get_child_count()):
            win = app.get_child_at_index(k)
            if win is not None and win.get_role_name() == "frame":
                frames.append(win)
    if not frames:
        raise BrowserError("Brave erişim modu kapalı. Brave'i tamamen kapatıp yeniden aç.")
    plain = title.removesuffix(" - Brave")
    for win in frames:
        if (win.get_name() or "").removesuffix(" - Brave") == plain:
            return win
    if len(frames) > 1 and any(w.get_state_set().contains(Atspi.StateType.ACTIVE) for w in frames) is False:
        raise BrowserError("Brave penceresi ayırt edilemedi. Hedef pencereye bir kez tıkla.")
    active = [w for w in frames if w.get_state_set().contains(Atspi.StateType.ACTIVE)]
    return (active or frames)[0]


BLOCKS = {"paragraph", "heading", "list", "list item", "table", "table row", "section", "article", "form", "landmark", "image",
          "block quote", "description list", "document web", "header", "footer", "embedded", "internal frame"}


def password(node, role):
    if "password" in role:
        return True
    if role in FIELDS:
        attrs = node.get_attributes() or {}
        return any(str(attrs.get(k, "")).lower() == "password" for k in ("type", "text-input-type", "input-type"))
    return False


def full_text(Atspi, node, limit=600, depth=0):
    """An element's words with its inline children (links, bold, dates) in place; block children stay out."""
    if password(node, node.get_role_name()):
        return ""
    own = Atspi.Text.get_text(node, 0, limit) or ""
    if "\ufffc" not in own or depth > 3:
        return own.replace("\ufffc", " ")
    parts, count = [], 0
    for piece in re.split("(\ufffc)", own):
        if piece != "\ufffc":
            parts.append(piece)
            continue
        try:
            child = Atspi.Hypertext.get_link(node, count).get_object(0)
            parts.append(" " if child.get_role_name() in BLOCKS else full_text(Atspi, child, 200, depth + 1) or " ")
        except Exception:
            parts.append(" ")
        count += 1
    return "".join(parts)[:limit]


def inner_text(Atspi, node, limit=120):
    """Visible words inside an element, in reading order."""
    words, stack, seen = [], [node], 0
    while stack and seen < 40 and sum(map(len, words)) < limit:
        item = stack.pop()
        seen += 1
        if password(item, item.get_role_name()):
            continue
        own = " ".join((Atspi.Text.get_text(item, 0, 200) or "").replace("\ufffc", " ").split())
        if own:
            words.append(own)
        children = [item.get_child_at_index(i) for i in range(min(item.get_child_count(), 20))]
        stack.extend(c for c in reversed(children) if c is not None)
    return " ".join(words)[:limit]


CHOICES = {"menu item", "list item", "option"}


def options(Atspi, box):
    """The entries of a drop-down list, also while it is closed: [name, node, selected]."""
    found, stack = [], [box.get_child_at_index(i) for i in range(min(box.get_child_count(), 300))]
    seen = 0
    while stack and len(found) < 300 and seen < LIMIT:
        seen += 1
        node = stack.pop(0)
        if node is None:
            continue
        if node.get_role_name() in CHOICES:
            found.append((" ".join((node.get_name() or "").split())[:120], node, node.get_state_set().contains(Atspi.StateType.SELECTED)))
        else:
            stack[:0] = [node.get_child_at_index(i) for i in range(min(node.get_child_count(), 300))]
    return [f for f in found if f[0]]


def value(Atspi, item):
    """What a form element holds now, in words the reader of the page would use."""
    role, node = item["role"], item["node"]
    if role in ("check box", "radio button", "toggle button"):
        on = node.get_state_set().contains(Atspi.StateType.CHECKED) or node.get_state_set().contains(Atspi.StateType.PRESSED)
        return "seçili" if on else "seçili değil"
    if role == "combo box" and not item["editable"]:
        return next((n for n, _, chosen in options(Atspi, node) if chosen), "")
    return content(Atspi, node)[:80] if role in FIELDS and item["editable"] else ""


def collect(Atspi, root, rows=400):
    """Showing elements in reading order, plus the page's title, address and visible text."""
    end, seen = time.monotonic() + SECONDS, 0
    page = dict(title="", url="", items=[], text=[], below=[])
    stack = [(root, False, None)]
    while stack and seen < (LIMIT if rows <= 400 else 4 * LIMIT) and time.monotonic() < end:
        node, inside, card = stack.pop()     # card: the link this node sits in
        seen += 1
        try:
            role = node.get_role_name()
            if password(node, role):
                continue
            states = node.get_state_set()
            name = " ".join((node.get_name() or "").split())
            showing = states.contains(Atspi.StateType.SHOWING)
            # Laid out but scrolled away: readable and clickable without scrolling.
            offscreen = inside and not showing and states.contains(Atspi.StateType.VISIBLE)
            if role == "document web":
                if not showing:
                    continue
                inside, page["title"] = True, name
            if not inside and role == "entry" and fold(name) in ("address and search bar", "adres ve arama cubugu"):
                page["url"] = Atspi.Text.get_text(node, 0, 400) or ""
            if (showing or offscreen) and not name and inside and role in ("link", "button", "push button"):
                name = inner_text(Atspi, node)      # cards are often links without a name of their own
            if inside and not name and role in FIELDS and (showing or offscreen):
                name = ((node.get_attributes() or {}).get("placeholder-text") or node.get_description() or "Adsız alan").strip()
            if card is not None and card["role"] == "combo box":
                continue                              # the entries of a closed list belong to the list
            if (showing or offscreen) and name and role not in SKIP and (role in CLICKABLE or role in FIELDS or role == "password text"):
                page["items"].append(dict(node=node, role=role, name=name[:120], page=inside, offscreen=offscreen,
                                          editable=role != "combo box" or states.contains(Atspi.StateType.EDITABLE),
                                          enabled=states.contains(Atspi.StateType.ENABLED)))
                last = page["items"][-1]
                if inside and role in FIELDS | {"check box", "radio button", "toggle button"}:
                    last["value"] = value(Atspi, last)
                    if role == "combo box" and not last["editable"]:
                        last["options"] = [(n, chosen) for n, _, chosen in options(Atspi, node)]
                if role == "link" or last.get("options"):
                    card = last
            elif inside and (showing or offscreen) and role not in ("document web", "menu", "label") and len(page["below" if offscreen else "text"]) < rows:
                # Any element's own words (tables and plain blocks too); U+FFFC stands for a child element.
                own = full_text(Atspi, node) if role not in ("static", "image", "separator") else ""
                body = re.sub(r"\s*\[\s*(?:\d+|not \d+)\s*\]", "", " ".join(own.split())) or (name if role == "heading" else "")
                if role == "heading" and card and card["role"] == "link" and body and body not in card["name"]:
                    card["name"] = (body + " · " + card["name"])[:120]
                    card["card"] = True
                if len(body) > 1 and re.search(r"\w", body):
                    page["below" if offscreen else "text"].append(("# " if role == "heading" else "") + body[:600])
            for i in range(min(node.get_child_count(), 400) - 1, -1, -1):
                child = node.get_child_at_index(i)
                if child is not None:
                    stack.append((child, inside, card))
        except Exception:
            continue      # a node vanished while the page was changing
    return page


def describe(page):
    lines, used, names = [], 0, set()
    # Content cards before menus, what is on the screen before what is below it.
    for item in sorted(page["items"], key=lambda i: (i["offscreen"], not i.get("card"))):
        if not item["page"] or (item["role"], item["name"]) in names:
            continue
        names.add((item["role"], item["name"]))
        lines_kind = {"link": "bağlantı", "check box": "kutu", "radio button": "seçenek"}
        kind = "liste" if item.get("options") else "alan" if item["role"] in FIELDS and item["editable"] else lines_kind.get(item["role"], "düğme")
        line = f"- {kind}: {item['name'][:80]}" + (f" = {item['value']}" if item.get("value") else "")
        if item.get("options"):
            line += " (seçilebilir: " + ", ".join(n for n, chosen in item["options"] if not chosen)[:300] + ")"
        if used + len(line) > 1700 or len(lines) >= 50:
            lines.append("- …")
            break
        lines.append(line)
        used += len(line)
    listed = {i["name"] for i in page["items"] if i["page"]}      # menus are listed below as elements
    text = " / ".join(t for t in dict.fromkeys(page["text"]) if t not in listed)[:1500]
    below = " / ".join(t for t in dict.fromkeys(page["below"]) if len(t) > 40 or t.startswith("# "))[:max(300, 1900 - len(text))]
    if below:
        text += "\nEkranın altında kalan kısım: " + below
    return f"Başlık: {page['title'][:150]}\nAdres: {page['url'][:200]}\nMetin: {text}\nÖğeler:\n" + "\n".join(lines)


def find(page, wanted):
    """Places in the whole page that mention the words, each with the few entries that follow it."""
    rows = [r for r in dict.fromkeys(page["text"] + page["below"])]
    lower = lambda t: t.replace("İ", "i").replace("I", "ı").lower()
    for clean in (lower, fold):      # "öldü" must not find "oldu" while the exact spelling exists
        words = [re.compile(r"(?<!\w)" + re.escape(w[:max(3, len(w) - 1)])) for w in clean(wanted).split() if len(w) > 1]
        places = [i for i, row in enumerate(rows) if words and all(w.search(clean(row)) for w in words)]
        if places:
            break
    places.sort(key=lambda i: len(rows[i]) > 220)     # facts in boxes and tables before long paragraphs
    hits, used = [], set()
    for i in places:
        if i not in used and len(hits) < 7:
            span = range(i, i + (1 if len(rows[i]) > 120 else 4))
            used.update(span)
            hits.append(" / ".join(rows[k] for k in span if k < len(rows))[:600])
    return hits


def news(before, page):
    """What a click changed on the page, or the whole page when it is another one."""
    if (before["title"], before["url"]) != (page["title"], page["url"]):
        return describe(page)
    # Counted, not only looked up: the same word may come a second time, as "e4" does in a list of moves.
    old, text = Counter(before["text"] + before["below"]), []
    for t in page["text"]:
        if old[t] > 0:
            old[t] -= 1
        else:
            text.append(t)
    state = lambda p: {(i["role"], i["name"], i.get("value", ""), tuple(i.get("options", [])), i.get("enabled", True))
                       for i in p["items"] if i["page"]}
    fresh = [n + (f" = {v}" if v else "") + (" (" + ", ".join(x for x, _ in opts) + ")" if opts else "") + ("" if enabled else " (pasif)")
             for _, n, v, opts, enabled in sorted(state(page) - state(before))]
    return "\n".join(filter(None, ["Yeni görünen: " + " / ".join(text)[:1500] if text else "", "Yeni öğeler: " + ", ".join(fresh)[:500] if fresh else ""]))


def act(node):
    names = [(node.get_action_name(i) or "").lower() for i in range(node.get_n_actions())]
    index = next((i for i, n in enumerate(names) if n in ("click", "press", "jump", "activate", "open", "select", "check", "uncheck")), 0)
    if not names or not node.do_action(index):
        raise BrowserError("Öğe tıklamayı kabul etmedi.")


def key(name):
    import freefall_keyboard
    freefall_keyboard.press([name])


def paste(text, check):
    """Replace the focused field's text; wtype handles any Unicode and leaves the clipboard alone."""
    import freefall_keyboard
    freefall_keyboard.press(["control", "a"])
    check()
    script = Path.home() / ".local/share/corridor-local/asistan/canli/klavye.py"
    subprocess.run(["/usr/bin/python3", "-B", str(script), "metin", text], check=True, timeout=20)
    time.sleep(.3)


def focused(Atspi, node):
    try:
        return node.get_state_set().contains(Atspi.StateType.FOCUSED)
    except Exception:
        return False


def content(Atspi, node):
    try:
        return " ".join((Atspi.Text.get_text(node, 0, 1000) or "").replace("\ufffc", " ").split())
    except Exception:
        return ""


def choose(Atspi, page, wanted, text):
    """An entry of a drop-down list: `yaz` names the list and the entry, `tikla` names the entry alone."""
    lists = [i for i in page["items"] if i["page"] and i.get("options")]
    if text is not None:
        box = pick(lists, wanted, {"combo box"})
        if box is None:
            return None
        field = pick([i for i in page["items"] if i["page"] and i["editable"]], wanted, FIELDS)
        if field and score(wanted, field["name"]) >= score(wanted, box["name"]):
            if score(wanted, field["name"]) == score(wanted, box["name"]):
                raise BrowserError("Hem liste hem metin alanı eşleşti. Tam alan adını ver.")
            return None
        lists, wanted = [box], text
    elif any(score(wanted, i["name"]) == 100 for i in page["items"] if i["page"] and not i.get("options")):
        return None
    hits = [(score(wanted, n), box, n, node) for box in lists for n, node, _ in options(Atspi, box["node"])]
    best = max((h[0] for h in hits), default=0)
    hits = [h for h in hits if h[0] == best and best >= (1 if text is not None else 100)]
    if len(hits) == 1:
        if not hits[0][1].get("enabled", True):
            raise BrowserError("Liste pasif. Önce sayfayı yeniden oku.")
        return hits[0][1:]
    if text is not None:
        raise BrowserError(("Birden çok benzer seçenek var: " if hits else f"“{text[:60]}” listede yok. Seçenekler: ")
                           + ", ".join(n for n, _ in lists[0]["options"])[:400])
    return None


def main(req):
    op = req["op"]
    cid, title = brave_window()
    Atspi = connect()
    root = frame(Atspi, title)
    page = collect(Atspi, root)
    if op in ("oku", "tikla", "yaz") and human_check(page):
        raise HumanCheck
    if op == "oku" and req.get("ara"):
        hits = find(collect(Atspi, root, rows=5000), req["ara"])
        found = "\n".join("- " + h for h in hits) if hits else "Sayfanın hiçbir yerinde geçmiyor."
        return dict(ok=True, title=page["title"], url=page["url"],
                    detail=f"Başlık: {page['title'][:150]}\nAdres: {page['url'][:200]}\n“{req['ara'][:60]}” geçen yerler:\n{found}")
    if op == "oku":
        return dict(ok=True, title=page["title"], url=page["url"], detail=describe(page))
    if op in TOOLBAR:
        item = next((i for n in TOOLBAR[op] for i in page["items"] if not i["page"] and fold(i["name"]) == fold(n)), None)
        if item is None:
            raise BrowserError("Tarayıcı düğmesi bulunamadı.")
        if op == "yer_imi" and fold(item["name"]).startswith("edit bookmark"):
            return dict(ok=True, title=page["title"], detail="Bu sayfa zaten yer imlerinde.")
        if req.get("dry"):
            return dict(ok=True, name=item["name"], role=item["role"])
        if op in ("geri", "ileri") and not item["enabled"]:
            raise BrowserError("Gidilecek " + ("önceki" if op == "geri" else "sonraki") + " sayfa yok.")
        act(item["node"])
        if op == "yer_imi":
            time.sleep(.6)
            sway(f"[con_id={cid}] focus")
            key("Escape")          # the page is saved as soon as the bubble opens; just close it
    elif op in ("tikla", "yaz"):
        chosen = choose(Atspi, page, req["oge"], req.get("yazi"))
        if chosen:
            box, name, node = chosen
            found = dict(name=box["name"] + ": " + name, role="option", uri="", url=page["url"])
            if req.get("dry"):
                return dict(ok=True, **found)
            if req.get("expect") != found:
                raise BrowserError("Sayfa değişti; liste artık aynı değil.")
            act(node)
            end = time.monotonic() + 2
            while time.monotonic() < end and value(Atspi, box) != name:
                time.sleep(.1)
            if value(Atspi, box) != name:
                raise BrowserError(f"“{name[:60]}” seçilemedi.")
            time.sleep(.3)
            return dict(ok=True, title=title, detail=f"Seçildi: {box['name'][:60]} = {name[:80]}", page=news(page, collect(Atspi, frame(Atspi, brave_window()[1]))))
        wanted, roles = req["oge"], CLICKABLE if op == "tikla" else FIELDS | {"password text"}
        # A combo box is either a search field or a plain drop-down list; only the first takes text.
        inside = [i for i in page["items"] if i["page"] and (op == "tikla" or i["editable"])]
        item = pick(inside, wanted, roles)
        search = op == "yaz" and SEARCHY.search(fold(wanted))
        opened = False
        if not item and search:
            buttons = [i for i in page["items"] if i["page"] and not i["offscreen"] and i["enabled"]]
            opener = pick(buttons, wanted, {"button", "push button"})
            if not opener or not re.fullmatch(r"ara|arama(?:yi ac| yap)?|(?:open )?search|find|bul", fold(opener["name"])):
                raise BrowserError("Arama alanını doğrulayamadım.")
            found = dict(name=opener["name"], role=opener["role"], uri="", url=page["url"])
            if req.get("dry"):
                return dict(ok=True, **found)
            if req.get("expect") != found:
                raise BrowserError("Arama düğmesi değiştiği için durdum.")
            act(opener["node"])
            time.sleep(.8)
            page = collect(Atspi, frame(Atspi, title))
            if human_check(page):
                raise HumanCheck
            if page["url"] != found["url"]:
                raise BrowserError("Sayfa değiştiği için durdum.")
            item = pick([i for i in page["items"] if i["page"] and i["editable"]], wanted, roles)
            opened = True
        if op == "yaz" and (not item or not item["enabled"] or search and not SEARCHY.search(fold(item["name"]))):
            raise BrowserError(f"“{wanted[:60]}” alanını doğrulayamadım.")
        if item is None:
            options = ", ".join(dict.fromkeys(i["name"][:40] for i in inside if i["role"] in roles))[:400]
            raise BrowserError(f"“{wanted[:60]}” sayfada görünmüyor. Görünenler: {options or 'yok'}")
        if item["role"] == "password text":
            raise BrowserError("Parola alanına yazmıyorum. Parolayı kendin gir.")
        uri = ""
        if item["role"] == "link":
            try:
                uri = (item["node"].get_hyperlink().get_uri(0) or "")[:2000]
            except Exception:
                pass
        found = dict(name=item["name"], role=item["role"], uri=uri, url=page["url"])
        if req.get("dry"):
            return dict(ok=True, **found)
        if not opened and req.get("expect") != found:
            raise BrowserError("Sayfadaki öğe değiştiği için durdum.")
        if op == "tikla":
            act(item["node"])
        else:
            sway(f"[con_id={cid}] focus")
            try:
                item["node"].grab_focus()
            except Exception:
                pass                  # some fields refuse it but accept the click below
            time.sleep(.15)
            if not focused(Atspi, item["node"]):
                try:
                    act(item["node"])
                except Exception:
                    pass              # the page may have swapped the field; checked below
                time.sleep(.2)

            def check_field():
                current, heading = brave_window()
                window = frame(Atspi, heading)
                live = collect(Atspi, window)
                if human_check(live):
                    raise HumanCheck
                now = [i for i in live["items"] if i["page"] and focused(Atspi, i["node"])]
                if (current != cid or not window.get_state_set().contains(Atspi.StateType.ACTIVE)
                        or live["url"] != found["url"] or len(now) != 1
                        or now[0]["node"] != item["node"] or now[0]["name"] != found["name"]
                        or now[0]["role"] != found["role"] or not now[0]["editable"] or not now[0]["enabled"]):
                    raise BrowserError("Yazı alanının odağını doğrulayamadığım için durdum.")

            check_field()
            text = req["yazi"]
            if re.search(r"[\r\n\t]", text):
                if not Atspi.EditableText.set_text_contents(item["node"], text):
                    raise BrowserError("Bu alana metni güvenle yerleştiremedim.")
            else:
                paste(text, check_field)
            want = " ".join(text.split())
            end = time.monotonic() + 2.5
            while content(Atspi, item["node"]) != want:
                if time.monotonic() >= end:
                    raise BrowserError("Yazıyı doğrulayamadığım için durdum.")
                time.sleep(.2)
            if req.get("enter"):
                time.sleep(.15)
                check_field()
                if content(Atspi, item["node"]) != want:
                    raise BrowserError("Alandaki yazı değiştiği için durdum.")
                key("Return")
    else:
        raise BrowserError("Bilinmeyen tarayıcı işlemi.")
    if op == "yer_imi":
        time.sleep(.3)
        again = collect(Atspi, frame(Atspi, title))
        if not any(fold(i["name"]).startswith("edit bookmark") for i in again["items"] if not i["page"]):
            raise BrowserError("Yer imi eklendiği doğrulanamadı.")
        return dict(ok=True, title=page["title"], detail=f"Yer imlerine eklendi: {page['title'][:150]}")
    if op == "yaz" and not req.get("enter"):
        return dict(ok=True, title=title, detail=f"Yazıldı: {item['name'][:80]}")
    if op == "tikla" and item["role"] in ("check box", "radio button"):
        time.sleep(.3)
        return dict(ok=True, title=title, detail=f"Tıklandı: {item['name'][:80]} · şimdi {value(Atspi, item)}",
                    page=news(dict(page, items=[i for i in page["items"] if i["role"] != item["role"]]),
                              (lambda p: dict(p, items=[i for i in p["items"] if i["role"] != item["role"]]))(collect(Atspi, frame(Atspi, brave_window()[1])))))
    # A history entry may have the same title. Never retry a possibly successful click.
    history = op in ("geri", "ileri")
    end = time.monotonic() + (4 if history or req.get("enter") else 2.5)
    after, change = title, ""
    while time.monotonic() < end and after == title and not change:
        time.sleep(.25)
        try:
            current, after = brave_window()
        except BrowserError:
            if history:
                raise
            break
        if history and current != cid:
            raise BrowserError("Tarayıcı penceresi değiştiği için durdum.")
        if op == "tikla" and after == title:
            change = news(page, collect(Atspi, frame(Atspi, title)))
        if history and after == title and page["url"]:
            url = collect(Atspi, frame(Atspi, after))["url"]
            if url and url != page["url"]:
                break
    else:
        if history and after == title:
            raise BrowserError("Sayfa geçişini doğrulayamadım.")
    time.sleep(.4)
    with_page = {}
    if op in ("tikla", "yaz", "geri", "ileri"):
        try:
            with_page["page"] = news(page, collect(Atspi, frame(Atspi, after)))
        except BrowserError:
            pass
    did = {"tikla": "Tıklandı: ", "yaz": "Yazıldı: "}.get(op)
    did = did + item["name"][:80] + " · " if did else ""
    return dict(ok=True, title=after, detail=did + ("Şimdiki sayfa: " if after != title else "Yapıldı; sayfa başlığı aynı: ")
                + after.removesuffix(" - Brave")[:150], **with_page)


if __name__ == "__main__":
    try:
        out = main(json.loads(sys.argv[1]) if len(sys.argv) > 1 else json.load(sys.stdin))
    except HumanCheck:
        out = dict(ok=False, code="human", message="Bu site insan doğrulaması istiyor. Onu yalnız sen yapabilirsin; "
                   "sayfada tamamladıktan sonra isteğini tekrarla.")
    except BrowserError as error:
        out = dict(ok=False, message=str(error))
    except Exception as error:      # noqa: BLE001 - never print page data or a traceback
        out = dict(ok=False, message=f"Tarayıcıya ulaşılamadı ({type(error).__name__}).")
    print(json.dumps(out, ensure_ascii=False))
