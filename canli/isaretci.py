"""Virtual pointer (wlr-virtual-pointer v2) bound to a named seat.

Only seat0 is used: to hand on a click the user made themself, and to borrow the user's pointer for a tenth of a second (Odunc).
A seat of the assistant's own was tried and given up: GTK followed it, Chromium ignored it, programs that take
the last seat they are told about (wtype) lost the keyboard, and Sway cannot remove a seat again before it restarts.
"""
import ctypes as C
import time

from kare import IP, Interface, Message, NONE, messages, p, u
from ctypes.util import find_library


class Isaretci:
    def __init__(self, seat="seat0", output=None):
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
        i_seat, i_output, i_registry = (Interface.in_dll(wl, f"wl_{n}_interface") for n in ("seat", "output", "registry"))
        requests = messages((b"motion", b"uff", None), (b"motion_absolute", b"uuuuu", None), (b"button", b"uuu", None), (b"axis", b"uuf", None),
                            (b"frame", b"", None), (b"axis_source", b"u", None), (b"axis_stop", b"uu", None), (b"axis_discrete", b"uufi", None), (b"destroy", b"", None))
        self.i_pointer = Interface(b"zwlr_virtual_pointer_v1", 2, 9, requests, 0, None)
        two, three = (IP * 2)(C.pointer(i_seat), C.pointer(self.i_pointer)), (IP * 3)(C.pointer(i_seat), C.pointer(i_output), C.pointer(self.i_pointer))
        i_manager = Interface(b"zwlr_virtual_pointer_manager_v1", 2, 3, messages((b"create_virtual_pointer", b"?on", two), (b"destroy", b"", None),
                                                                              (b"create_virtual_pointer_with_output", b"2?o?on", three)), 0, None)
        self.keep, seats, outputs, found = [requests, two, three, i_manager], {}, {}, {}

        def hear(proxy, rows):
            calls = [C.CFUNCTYPE(None, *signature)(fn) for signature, fn in rows]
            table = (p * len(calls))(*[C.cast(c, p) for c in calls])
            self.keep.append((calls, table))
            listen(proxy, table, None)

        def appeared(_, registry, name, interface, version):
            def bind(wanted, v):
                return self.marshal(registry, 0, C.byref(wanted), v, 0, u(name), C.c_char_p(interface), u(v), p())
            if interface == b"wl_seat":
                proxy = bind(i_seat, 2)
                hear(proxy, [((p, p, u), lambda *_: None), ((p, p, C.c_char_p), lambda d, x, n: seats.__setitem__(n.decode(), proxy))])
            elif interface == b"wl_output" and version >= 4:
                proxy = bind(i_output, 4)
                i = C.c_int32
                hear(proxy, [((p, p, i, i, i, i, i, C.c_char_p, C.c_char_p, i), lambda *_: None), ((p, p, u, i, i, i), lambda *_: None), ((p, p), lambda *_: None),
                             ((p, p, i), lambda *_: None), ((p, p, C.c_char_p), lambda d, x, n: outputs.__setitem__(n.decode(), proxy)), ((p, p, C.c_char_p), lambda *_: None)])
            elif interface == b"zwlr_virtual_pointer_manager_v1" and version >= 2:
                found["manager"] = bind(i_manager, 2)
        registry = self.marshal(self.display, 1, C.byref(i_registry), 1, 0, p())
        hear(registry, [((p, p, u, C.c_char_p, u), appeared), ((p, p, u), lambda *_: None)])
        self.roundtrip(self.display)
        self.roundtrip(self.display)
        if seat not in seats or "manager" not in found:
            self.disconnect(self.display)
            raise OSError(f"“{seat}” adlı fare yok.")
        self.pointer = self.marshal(found["manager"], 2, C.byref(self.i_pointer), 2, 0, p(seats[seat]), p(outputs.get(output) if output else next(iter(outputs.values()))), p())
        self.roundtrip(self.display)

    def send(self, op, *args):
        self.marshal(self.pointer, op, None, 2, 0, *args)

    def done(self):
        self.send(4)
        if self.roundtrip(self.display) < 0:
            raise OSError("Fare bağlantısı koptu.")

    def move(self, x, y, width, height):
        self.send(1, u(stamp()), u(round(x)), u(round(y)), u(width), u(height))
        self.done()

    def button(self, code, down):
        self.send(2, u(stamp()), u(code), u(int(down)))
        self.done()

    def click(self, code=272, times=1):
        for _ in range(times):
            self.button(code, True)
            time.sleep(.04)
            self.button(code, False)
            time.sleep(.07)

    def scroll(self, dy):
        self.send(5, u(0))
        self.send(3, u(stamp()), u(0), C.c_int32(round(dy * 256)))
        self.done()

    def close(self):
        self.send(8)
        self.roundtrip(self.display)
        self.disconnect(self.display)


class Odunc:
    """The user's pointer, borrowed while it rests and put back where it was.

    Wayland has one pointer per seat, and Chromium knows only one seat. So the assistant's own cursor is drawn and travels at its own
    pace, and the real one is needed only for the instant of the press: it is gone from its place for about a tenth of a second."""

    def __init__(self, where):
        self.where, self.hand = where, None         # where: fareyeri.FareYeri

    def do(self, kind, start, end=None, button=272, amount=0, size=(0, 0), stopped=lambda: False, patience=6):
        """Places in physical pixels of the output, size its size. False when the user never rested or it was stopped."""
        began = time.monotonic()
        until = began + patience
        # A hand that rests is best; the longer it does not, the shorter a pause will do. Waiting for a full rest took 13 s once.
        while self.where.still() < max(.025, .22 - .10 * (time.monotonic() - began)):
            if stopped() or time.monotonic() > until:
                return False
            time.sleep(.02)
        if stopped() or not self.where.inside:
            return False
        if self.hand is None:
            self.hand = Isaretci("seat0")
        home, hand = self.where.at, self.hand
        try:
            hand.move(*start, *size)
            if kind == "scroll":
                hand.scroll(amount)
                time.sleep(.05)
            elif kind == "drag":
                hand.button(button, True)
                try:
                    time.sleep(.03)
                    for n in range(1, 6):
                        hand.move(start[0] + (end[0] - start[0]) * n / 5, start[1] + (end[1] - start[1]) * n / 5, *size)
                        time.sleep(.012)
                    time.sleep(.035)                # two pictures of the page: it follows a drag only when it draws
                finally:
                    hand.button(button, False)
                time.sleep(.02)
            else:
                for n in range(2 if kind == "double" else 1):
                    try:
                        hand.button(button, True)
                        time.sleep(.03)
                    finally:
                        hand.button(button, False)
                    time.sleep(.03)
        except OSError:
            self.hand = None
            raise
        finally:
            if home:
                hand.move(*home, *size)
        return True


def stamp():
    return int(time.monotonic() * 1000) & 0xffffffff


def press(code=272, x=None, y=None, width=0, height=0):
    hand = Isaretci("seat0")
    try:
        if x is not None:
            hand.move(x, y, width, height)
        hand.click(code)
    finally:
        hand.close()
