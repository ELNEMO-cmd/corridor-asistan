"""Types into the window that has the keyboard, always as the user's own seat (the first one).

wtype takes whichever seat the compositor names last. With a second seat its keys go nowhere and it still reports success.
It also puts letters on any key code, for example "a" on Escape; here letters only use letter keys.
  python3 klavye.py metin "çok güzel"        python3 klavye.py tus ctrl+l
"""
import ctypes as C
import os
import sys
import time
from ctypes.util import find_library

from kare import IP, Interface, messages, p, u

# evdev codes of the keys that carry signs on every keyboard: digits, letters, punctuation
SIGNS = [*range(2, 14), *range(16, 28), *range(30, 42), *range(43, 54)]
PLAIN = {"\n": 28, "\t": 15, " ": 57}
MODS = {"shift": 1, "ctrl": 4, "control": 4, "alt": 8, "super": 64, "logo": 64, "altgr": 128}


class Klavye:
    def __init__(self):
        wl = self.wl = C.CDLL(find_library("wayland-client"))

        def api(name, result, *args):
            fn = getattr(wl, name)
            fn.restype, fn.argtypes = result, list(args)
            return fn
        self.marshal = api("wl_proxy_marshal_flags", p, p, u, IP, u, u)
        listen = api("wl_proxy_add_listener", C.c_int, p, C.POINTER(p), p)
        self.roundtrip = api("wl_display_roundtrip", C.c_int, p)
        self.disconnect = api("wl_display_disconnect", None, p)
        self.display = api("wl_display_connect", p, C.c_char_p)(None)
        if not self.display:
            raise OSError("Wayland bağlantısı kurulamadı.")
        seat_i, registry_i = Interface.in_dll(wl, "wl_seat_interface"), Interface.in_dll(wl, "wl_registry_interface")
        requests = messages((b"keymap", b"uhu", None), (b"key", b"uuu", None), (b"modifiers", b"uuuu", None), (b"destroy", b"1", None))
        self.keyboard_i = Interface(b"zwp_virtual_keyboard_v1", 1, 4, requests, 0, None)
        create = (IP * 2)(C.pointer(seat_i), C.pointer(self.keyboard_i))
        manager_i = Interface(b"zwp_virtual_keyboard_manager_v1", 1, 1, messages((b"create_virtual_keyboard", b"on", create)), 0, None)
        found = {}

        def appeared(_, registry, name, interface, version):
            wanted = {b"wl_seat": ("seat", seat_i), b"zwp_virtual_keyboard_manager_v1": ("manager", manager_i)}.get(interface)
            if wanted and wanted[0] not in found:           # the first seat is the user's
                found[wanted[0]] = self.marshal(registry, 0, C.byref(wanted[1]), 1, 0, u(name), C.c_char_p(interface), u(1), p())
        calls = [C.CFUNCTYPE(None, p, p, u, C.c_char_p, u)(appeared), C.CFUNCTYPE(None, p, p, u)(lambda *_: None)]
        table = (p * 2)(*[C.cast(c, p) for c in calls])
        self.keep = [requests, create, manager_i, calls, table]
        registry = self.marshal(self.display, 1, C.byref(registry_i), 1, 0, p())
        listen(registry, table, None)
        self.roundtrip(self.display)
        if "seat" not in found or "manager" not in found:
            raise OSError("Sanal klavye protokolü yok.")
        self.keyboard = self.marshal(found["manager"], 0, C.byref(self.keyboard_i), 1, 0, p(found["seat"]), p())

    def keymap(self, signs):
        """A keymap in which each sign lies on its own letter key; the named keys keep their usual codes."""
        named = {"ESC": (1, "Escape"), "BKSP": (14, "BackSpace"), "TAB": (15, "Tab"), "RTRN": (28, "Return"), "SPCE": (57, "space")}
        keys = [(f"K{code}", code, f"U{ord(sign):04X}") for sign, code in signs.items()] + [(n, c, s) for n, (c, s) in named.items()]
        text = ("xkb_keymap {\nxkb_keycodes \"a\" { minimum = 8; maximum = 255;\n" + "".join(f"<{n}> = {c + 8};\n" for n, c, _ in keys) + "};\n"
                "xkb_types \"a\" { include \"complete\" };\nxkb_compatibility \"a\" { include \"complete\" };\nxkb_symbols \"a\" {\n"
                + "".join(f"key <{n}> {{ [ {s} ] }};\n" for n, _, s in keys) + "};\n};\n").encode() + b"\0"
        fd = os.memfd_create("corridor-klavye", os.MFD_CLOEXEC)
        try:
            os.write(fd, text)
            self.marshal(self.keyboard, 0, None, 1, 0, u(1), C.c_int(fd), u(len(text)))
            self.roundtrip(self.display)
        finally:
            os.close(fd)
        time.sleep(.12)                     # programs take the new map before the first letter

    def tap(self, code):
        for down in (1, 0):
            self.marshal(self.keyboard, 1, None, 1, 0, u(int(time.monotonic() * 1000) & 0xffffffff), u(code), u(down))
        self.roundtrip(self.display)
        time.sleep(.004)

    def type(self, text, check=lambda: None):
        """check() runs before each piece and may raise: the window can lose the focus in the middle of a long text."""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        i = 0
        while i < len(text):
            signs, end = {}, i
            while end < len(text) and (text[end] in PLAIN or text[end] in signs or len(signs) < len(SIGNS)):
                if text[end] not in PLAIN and text[end] not in signs:
                    signs[text[end]] = SIGNS[len(signs)]
                end += 1
            check()
            self.keymap(signs)
            check()
            for n, sign in enumerate(text[i:end]):
                if n and n % 200 == 0:
                    check()
                self.tap(PLAIN.get(sign) or signs[sign])
            i = end

    def close(self):
        self.marshal(self.keyboard, 3, None, 1, 1)
        self.roundtrip(self.display)
        self.disconnect(self.display)


def type_text(text, check=lambda: None):
    board = Klavye()
    try:
        board.type(text, check)
    finally:
        board.close()


def chord(keys):
    """ctrl+l, Page_Down, alt+Left: real key codes of a US map, first seat (freefall_keyboard)."""
    from pathlib import Path
    folder = str(Path.home() / ".local/share/corridor/freefall/home-lib")
    if folder not in sys.path:
        sys.path.append(folder)
    import freefall_keyboard
    names = {"ctrl": "control", "super": "cmd", "logo": "cmd", "win": "cmd"}
    *mods, key = keys.split("+")
    freefall_keyboard.press([names.get(m.lower(), m.lower()) for m in mods] + [key if len(key) > 1 else key.lower()])


if __name__ == "__main__":
    type_text(sys.argv[2]) if sys.argv[1] == "metin" else chord(sys.argv[2])
