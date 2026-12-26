"""Where the user's pointer is (ext-image-copy-capture cursor session): places only, no picture, no buttons, no keys.

With it the assistant can start its own cursor from the user's, and put the real pointer back where it was after it had to
borrow it for a click.
"""
import ctypes as C
import select
import threading
import time
from ctypes.util import find_library

from kare import IP, NONE, Interface, messages, p, u

i = C.c_int32


class FareYeri:
    def __init__(self):
        self.at, self.moved, self.inside = None, 0.0, False        # physical pixels of the output; when it last moved
        self.fresh = threading.Condition()
        wl = self.wl = C.CDLL(find_library("wayland-client"))

        def api(name, result, *args):
            fn = getattr(wl, name)
            fn.restype, fn.argtypes = result, list(args)
            return fn
        marshal = api("wl_proxy_marshal_flags", p, p, u, IP, u, u)
        listen = api("wl_proxy_add_listener", C.c_int, p, C.POINTER(p), p)
        self.roundtrip = api("wl_display_roundtrip", C.c_int, p)
        self.dispatch = api("wl_display_dispatch", C.c_int, p)
        self.flush = api("wl_display_flush", C.c_int, p)
        self.fd = api("wl_display_get_fd", C.c_int, p)
        self.disconnect = api("wl_display_disconnect", None, p)
        self.display = api("wl_display_connect", p, C.c_char_p)(None)
        if not self.display:
            raise OSError("Wayland bağlantısı kurulamadı.")
        i_registry, i_seat, i_output, i_pointer = (Interface.in_dll(wl, f"wl_{n}_interface") for n in ("registry", "seat", "output", "pointer"))
        i_source = Interface(b"ext_image_capture_source_v1", 1, 1, messages((b"destroy", b"", None)), 0, None)
        i_sources = Interface(b"ext_output_image_capture_source_manager_v1", 1, 2,
                              messages((b"create_source", b"no", (IP * 2)(C.pointer(i_source), C.pointer(i_output))), (b"destroy", b"", None)), 0, None)
        i_cursor = Interface(b"ext_image_copy_capture_cursor_session_v1", 1, 2, messages((b"destroy", b"", None), (b"get_capture_session", b"n", None)), 4,
                             messages((b"enter", b"", None), (b"leave", b"", None), (b"position", b"ii", None), (b"hotspot", b"ii", None)))
        i_copy = Interface(b"ext_image_copy_capture_manager_v1", 1, 3,
                           messages((b"create_session", b"nou", None), (b"create_pointer_cursor_session", b"noo", (IP * 3)(C.pointer(i_cursor), C.pointer(i_source), C.pointer(i_pointer))),
                                    (b"destroy", b"", None)), 0, None)
        self.keep, found = [i_source, i_sources, i_cursor, i_copy], {}

        def hear(proxy, rows):
            calls = [C.CFUNCTYPE(None, *signature)(fn) for signature, fn in rows]
            table = (p * len(calls))(*[C.cast(c, p) for c in calls])
            self.keep.append((calls, table))
            listen(proxy, table, None)

        def appeared(_, registry, name, interface, version):
            wanted = {b"wl_seat": i_seat, b"wl_output": i_output, i_sources.name: i_sources, i_copy.name: i_copy}.get(interface)
            if wanted is not None and interface not in found:           # the first seat is the user's
                found[interface] = marshal(registry, 0, C.byref(wanted), 1, 0, u(name), C.c_char_p(interface), u(1), p())
        registry = marshal(self.display, 1, C.byref(i_registry), 1, 0, p())
        hear(registry, [((p, p, u, C.c_char_p, u), appeared), ((p, p, u), lambda *_: None)])
        self.roundtrip(self.display)
        if len(found) < 4:
            self.disconnect(self.display)
            raise OSError("Farenin yerini veren protokol yok.")
        pointer = marshal(found[b"wl_seat"], 0, C.byref(i_pointer), 1, 0, p())
        source = marshal(found[i_sources.name], 0, C.byref(i_source), 1, 0, p(), p(found[b"wl_output"]))
        cursor = marshal(found[i_copy.name], 1, C.byref(i_cursor), 1, 0, p(), p(source), p(pointer))

        def place(_, proxy, x, y):
            with self.fresh:
                if (x, y) != self.at:
                    self.at, self.moved = (x, y), time.monotonic()
                self.fresh.notify_all()
        hear(cursor, [((p, p), lambda *_: setattr(self, "inside", True)), ((p, p), lambda *_: setattr(self, "inside", False)), ((p, p, i, i), place), ((p, p, i, i), lambda *_: None)])
        self.roundtrip(self.display)
        self.roundtrip(self.display)
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while self.dispatch(self.display) >= 0:
            pass
        self.at = None

    def still(self):
        """Seconds since it last moved."""
        return time.monotonic() - self.moved


if __name__ == "__main__":
    f, last = FareYeri(), None
    for _ in range(100):
        time.sleep(.1)
        if f.at != last:
            last = f.at
            print(f.at, f.inside, flush=True)
    print("son", f.at)
