"""Runs INSIDE Zorin, sent by misafir.py: programs, windows and their elements in the user's session. One JSON order in argv, plain text out."""
import json
import os
import re
import signal
import subprocess
import sys
import time

import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, Gio, GLib

PRESS = {"push button", "button", "toggle button", "check box", "radio button", "menu item", "check menu item", "radio menu item", "menu", "page tab",
         "link", "list item", "combo box", "table cell", "tree item", "icon", "switch"}
WRITE = {"text", "entry", "password text", "spin button", "terminal", "document text", "paragraph", "search box"}
CLOSE = ("close", "kapat", "затваряне", "затвори")


SPOKEN = {"hesap makinesi": "calculator", "dosyalar": "files", "dosya yoneticisi": "files", "metin duzenleyici": "text editor", "not defteri": "text editor", "metin editoru": "text editor", "gedit": "text editor", "notepad": "text editor",
          "ayarlar": "settings", "tarayici": "brave web browser", "ucbirim": "terminal", "takvim": "calendar", "saat": "clocks", "yazilim": "software", "ekran goruntusu": "screenshot"}


class Hata(Exception):
    pass


def fold(text):
    return " ".join(re.findall(r"\w+|[^\w\s]", (text or "").replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("çğıöşü", "cgiosu"))))


def kids(node, limit=400):
    for i in range(min(node.get_child_count(), limit)):
        try:
            child = node.get_child_at_index(i)
        except GLib.Error:
            continue
        if child is not None:
            yield child


def has(node, state):
    return node.get_state_set().contains(getattr(Atspi.StateType, state))


def windows():
    found = []
    for app in kids(Atspi.get_desktop(0)):
        name = app.get_name() or ""
        if name in ("gnome-shell", "ibus-extension-gtk3", "ibus-x11", "mutter-x11-frames", "gjs", "ding", "com.rastersoft.ding") or "ding" in name.lower().split("."):
            continue
        for win in kids(app):
            try:
                role = win.get_role_name()
                if role in ("frame", "window", "dialog", "alert", "file chooser") and has(win, "SHOWING"):
                    # While Zorin is not on the screen nothing in it is active: a question then stands before its window.
                    found.append((2 * has(win, "ACTIVE") + (role in ("dialog", "alert", "file chooser")), name, win.get_name() or name, win, app.get_process_id()))
            except GLib.Error:
                continue
    return sorted(reversed(found), key=lambda w: -w[0])


def target(wanted):
    every = windows()
    if not every:
        raise Hata("Zorin'de açık pencere yok. ac ile bir uygulama aç.")
    if not wanted:
        return every[0]
    name = fold(wanted)
    hits = [w for w in every if name == fold(w[2])]
    if not hits:
        hits = [w for w in every if name in fold(w[1] + " " + w[2])]
    if len(hits) > 1:
        raise Hata("Birden fazla pencere eşleştiği için durdum.")
    if not hits:
        raise Hata("Böyle bir pencere yok. Açık olanlar: " + "; ".join(w[2][:50] for w in every))
    return hits[0]


def elements(win):
    rows, stack, end = [], [win], time.monotonic() + 7
    while stack and len(rows) < 250 and time.monotonic() < end:
        node = stack.pop()
        try:
            role = node.get_role_name()
            if "password" in role or role in WRITE and any(str(v).lower() == "password" for v in (node.get_attributes() or {}).values()):
                continue
            name = " ".join((node.get_name() or node.get_description() or "").split())
            if not (has(node, "SHOWING") or node is win):
                continue
            text = ""
            if role in WRITE | {"label", "static", "heading"} and node.get_text_iface():
                text = " ".join((Atspi.Text.get_text(node, 0, 3000 if role in WRITE else 300) or "").split())
            if role in WRITE and has(node, "EDITABLE") and not name:
                name = "yazı alanı"
            if name or text:
                rows.append((node, role, name, text))
            stack += reversed(list(kids(node)))
        except GLib.Error:
            continue
    return rows


def show(rows):
    lines, seen = [], set()
    named = {r[2] for r in rows if r[1] in PRESS}
    for i, (node, role, name, text) in enumerate(rows, 1):
        if (role, name, text) in seen or role in ("label", "static") and (text or name) in named or role in ("frame", "panel", "filler", "scroll pane", "tool bar", "separator") and not text:
            continue
        seen.add((role, name, text))
        on = " (seçili)" if has(node, "CHECKED") or has(node, "SELECTED") or has(node, "PRESSED") else ""
        lines.append(f"{i}. {role} · {name[:80]}{on}" + (f" · {text[:400]}" if text and text != name else ""))
    return "\n".join(lines)[:6000] or "(adı olan öğe yok; ekran ile bak)"


def find(rows, a, roles):
    if a.get("sira"):
        if not 1 <= a["sira"] <= len(rows):
            raise Hata("Bu sırada öğe yok. Yeniden oku.")
        return rows[a["sira"] - 1]
    wanted = fold(a.get("oge"))
    pool = [r for r in rows if r[1] in roles]
    if not wanted:
        if roles is WRITE and len(pool) == 1:
            return pool[0]
        raise Hata("Öğe adını ver. Önce oku ile alanlara bak.")
    for test in (lambda r: fold(r[2]) == wanted, lambda r: wanted and fold(r[2]).startswith(wanted), lambda r: wanted and wanted in fold(r[2])):
        hits = [r for r in pool if test(r)]
        if len(hits) > 1:
            raise Hata("Birden çok öğe eşleşti. Tam adını ver.")
        if hits:
            if roles is WRITE and a.get("enter") and fold(hits[0][2]) != wanted:
                raise Hata("Alan adını doğrulayamadığım için durdum.")
            if roles is PRESS and fold(hits[0][2]) != wanted:
                raise Hata(f"Tam düğme adını ver: {hits[0][2][:120]}")
            return hits[0]
    raise Hata(f"“{a.get('oge') or ''}” yok. Olanlar: " + ", ".join(dict.fromkeys(r[2][:30] for r in pool if r[2]))[:500])


def open_app(name):
    if not name:
        raise Hata("Uygulama adını ver.")
    before = windows()
    if re.match(r"https?://", name) or name.startswith(("/", "~")):
        what = os.path.expanduser(name)
        if not name.startswith("http") and not os.path.exists(what):
            raise Hata("Zorin'de böyle bir dosya yok.")
        subprocess.Popen(["xdg-open", what], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        label = name
    else:
        wanted, best = SPOKEN.get(fold(name), fold(name)), None
        for app in Gio.AppInfo.get_all():
            if not app.should_show():
                continue
            names = [fold(n) for n in (app.get_display_name(), app.get_name(), (app.get_id() or "").removesuffix(".desktop"), os.path.basename(app.get_executable() or ""), *(getattr(app, "get_keywords", list)() or []))]
            score = 3 if wanted in names[:4] else 2 if any(n.startswith(wanted) for n in names[:4]) else 1 if any(wanted in n for n in names) else 0
            if score and (best is None or score > best[0]):
                best = (score, app)
        if best is None:
            raise Hata("Zorin'de böyle bir uygulama bulunamadı. İngilizce adını dene (örn. calculator, files, text editor) ya da komut ile bak.")
        subprocess.Popen(["gtk-launch", best[1].get_id()], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        label = best[1].get_display_name()
    end = time.monotonic() + 9
    while time.monotonic() < end:
        time.sleep(.3)
        fresh = arrived(before)
        if fresh:
            time.sleep(.5)
            return f"Açıldı: {label}\nPencere: {fresh[2]}\n" + show(elements(fresh[3]))
    return f"{label} başlatıldı ama yeni pencere görülmedi (zaten açık olabilir).\n" + listing()


def press(node, names=("click", "press", "activate", "toggle", "jump", "open", "select")):
    for i in range(node.get_n_actions()):
        if (Atspi.Action.get_action_name(node, i) or "").lower() in names:
            return node.do_action(i)
    return False


def listing():
    return "Zorin pencereleri:\n" + ("\n".join(f"- {w[2][:80]} [{w[1]}]" + (" · önde" if i == 0 else "") for i, w in enumerate(windows())) or "- yok")


def arrived(before):
    """A window that came up since then, such as a question before closing."""
    old = [(w[1], w[2]) for w in before]
    now = windows()
    return next((w for w in now if (w[1], w[2]) not in old), None) or (now[0] if len(now) > len(old) else None)


def close(a):
    before = windows()
    _, app, title, win, pid = target(a.get("pencere"))
    rows = elements(win)
    button = next((r for r in rows if r[1] in PRESS and fold(r[2]) in CLOSE), None)
    if button:
        press(button[0])
    elif a.get("zorla"):
        subprocess.run(["gapplication", "action", app, "quit"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    else:
        raise Hata("Yalnız bu pencereyi kapatacak düğmeyi bulamadım.")
    for step in range(20):
        time.sleep(.2)
        now = [w for w in windows() if (w[1], w[2], w[4]) == (app, title, pid)]
        if not now:
            return f"Kapandı: {title}"
        if arrived(before):
            break
        if step == 12 and not button and pid > 1 and a.get("zorla"):
            os.kill(pid, signal.SIGTERM)                      # what the session manager sends at log-out; unsaved work can ask
    asks = arrived(before)
    raise Hata(f"Pencere kapanmadı, “{asks[2]}” soruyor. Ne yapılacağını kullanıcı söylemediyse sor. Seçenekler:\n" + show(elements(asks[3])) if asks else "Pencere kapanmadı.")


def next_window(before, win, pid):
    now = windows()
    dialogs = []
    for _, _, _, node, owner in now:
        if owner != pid or any(node == old[3] for old in before):
            continue
        if node.get_role_name() not in ("dialog", "alert", "file chooser"):
            continue
        if node.get_parent() == win or any(
                rel.get_relation_type() in (Atspi.RelationType.SUBWINDOW_OF, Atspi.RelationType.POPUP_FOR)
                and rel.get_target(i) == win for rel in (node.get_relation_set() or []) for i in range(rel.get_n_targets())):
            dialogs.append(node)
    if len(dialogs) > 1:
        raise Hata("Birden fazla iletişim kutusu açıldığı için durdum.")
    if dialogs:
        return dialogs[0]
    if not any(w[3] == win for w in now):
        raise Hata("Hedef pencere artık görünmüyor.")
    return win


def check_field(node, role, label):
    name = node.get_name() or node.get_description() or "yazı alanı"
    if node.get_role_name() != role or fold(name) != fold(label):
        raise Hata("Yazı alanını doğrulayamadığım için durdum.")


def main(a):
    Atspi.init(); Atspi.set_timeout(2000, 5000)
    op = a["eylem"]
    if op == "durum":
        return listing()
    if op == "ac":
        return open_app(a["ne"].strip())
    if op == "kapat":
        return close(a)
    before = windows()
    _, app, title, win, pid = target(a.get("pencere"))
    rows = elements(win)
    if op == "oku":
        return f"Pencere: {title}\n" + show(rows)
    if op == "bas":
        names = a["oge"] if isinstance(a.get("oge"), list) else [a.get("oge")]
        for index, name in enumerate(names):
            for wait in range(9):
                if index:
                    rows = elements(next_window(before, win, pid))
                try:
                    node, role, label, _ = find(rows, {**a, "oge": name}, PRESS)
                    break
                except Hata:
                    if not index:
                        raise
                    if wait == 8:
                        raise Hata(f"“{name}” düğmesini hedef pencerede doğrulayamadığım için durdum.") from None
                    time.sleep(.25)
            if not press(node):
                raise Hata(f"“{label}” basılamıyor.")
            time.sleep(.12 if len(names) > 1 else .5)
    elif op == "yaz":
        node, role, label, _ = find(rows, a, WRITE)
        if role == "password text":
            raise Hata("Parola alanına yazmıyorum; onu kullanıcı girer.")
        try:
            node.grab_focus()
        except GLib.Error:
            pass                                            # GTK 4 refuses it and takes the text all the same
        if a.get("enter"):
            check_field(node, role, label)
        if not node.get_editable_text_iface():
            raise Hata("Bu alana yazamıyorum.")
        text = a["yazi"]
        old = Atspi.Text.get_text(node, 0, -1)
        if old is None:
            raise Hata("Mevcut yazıyı okuyamadığım için durdum.")
        search = re.search(r"\b(?:address|adres|url|search|ara|arama|find)\b", fold(label))
        document = role in ("document text", "paragraph") or not search and (
            has(node, "MULTI_LINE") or role == "text" and not has(node, "SINGLE_LINE"))       # a GTK entry calls itself "text" too
        if document and old and not a.get("degistir"):
            if not old.endswith(("\r", "\n")) and not text.startswith(("\r", "\n")):
                text = "\n" + text
            done = Atspi.EditableText.insert_text(node, len(old), text, len(text.encode()))
            text = old + text
        else:
            done = Atspi.EditableText.set_text_contents(node, text)
        time.sleep(.2)
        if not done or Atspi.Text.get_text(node, 0, -1) != text:
            raise Hata("Alanın son halini doğrulayamadığım için durdum.")
        if a.get("enter"):
            check_field(node, role, label)
            if not press(node, ("activate",)):
                raise Hata("Yazıldı ama Enter gönderilemedi; ilgili düğmeye bas.")
        time.sleep(.4)
    old = {(r[1], r[2], r[3]) for r in rows}
    left = windows()
    current = arrived(before) or next((w for w in left if (w[1], w[2]) == (app, title)), left[0] if left else None)
    if current is None:
        return "Tamam. Zorin'de açık pencere kalmadı."
    fresh = elements(current[3])
    changed = [r for r in fresh if (r[1], r[2], r[3]) not in old]
    return f"Tamam. Pencere: {current[2]}\nDeğişen:\n" + (show(changed) if changed else "(görünen bir değişiklik yok)")


if __name__ == "__main__":
    sys.stderr = open(os.devnull, "w")
    os.dup2(sys.stderr.fileno(), 2)                             # the accessibility library talks a lot
    try:
        print(main(json.loads(sys.argv[1])))
    except Hata as error:
        print("HATA:", error)
    except Exception as error:
        print("HATA: Zorin içinde", type(error).__name__, str(error)[:200])
