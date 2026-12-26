"""Screen frames that arrive only when the screen changes (wlr-screencopy v3, copy_with_damage).

The compositor answers when something was drawn, so a still screen costs nothing. Pixels stay in one shared memory
buffer of this process: nothing is written to the disk and nothing is sent anywhere from here.
"""
import ctypes as C
import mmap
import os
import select
from ctypes.util import find_library

p, u, i = C.c_void_p, C.c_uint32, C.c_int32


class Interface(C.Structure):
    pass


class Message(C.Structure):
    _fields_ = [("name", C.c_char_p), ("signature", C.c_char_p), ("types", C.POINTER(C.POINTER(Interface)))]


Interface._fields_ = [("name", C.c_char_p), ("version", C.c_int), ("method_count", C.c_int), ("methods", C.POINTER(Message)),
                      ("event_count", C.c_int), ("events", C.POINTER(Message))]
IP = C.POINTER(Interface)
NONE = (IP * 8)()


def messages(*rows):
    return (Message * len(rows))(*[Message(name, signature, types or NONE) for name, signature, types in rows])


class Ekran:
    """for change in Ekran(): change = list of changed rectangles in pixels; .rgb(rect) gives the picture."""

    def __init__(self, output=None):
        wl = self.wl = C.CDLL(find_library("wayland-client"))

        def api(name, result, *args):
            fn = getattr(wl, name)
            fn.restype, fn.argtypes = result, list(args)
            return fn
        self.marshal = api("wl_proxy_marshal_flags", p, p, u, IP, u, u)
        self.listen = api("wl_proxy_add_listener", C.c_int, p, C.POINTER(p), p)
        self.destroy = api("wl_proxy_destroy", None, p)
        self.roundtrip = api("wl_display_roundtrip", C.c_int, p)
        self.dispatch = api("wl_display_dispatch", C.c_int, p)
        self.pending = api("wl_display_dispatch_pending", C.c_int, p)
        self.flush = api("wl_display_flush", C.c_int, p)
        self.fd = api("wl_display_get_fd", C.c_int, p)
        self.disconnect = api("wl_display_disconnect", None, p)
        self.display = api("wl_display_connect", p, C.c_char_p)(None)
        if not self.display:
            raise OSError("Wayland bağlantısı kurulamadı.")
        try:
            self.setup(output)
        except Exception:
            self.close()
            raise

    def setup(self, output):
        core = lambda name: Interface.in_dll(self.wl, name)
        self.i_registry, self.i_output, self.i_shm = core("wl_registry_interface"), core("wl_output_interface"), core("wl_shm_interface")
        self.i_pool, self.i_buffer = core("wl_shm_pool_interface"), core("wl_buffer_interface")
        self.frame_requests = messages((b"copy", b"o", (IP * 1)(C.pointer(self.i_buffer))), (b"destroy", b"", None),
                                       (b"copy_with_damage", b"2o", (IP * 1)(C.pointer(self.i_buffer))))
        self.frame_events = messages((b"buffer", b"uuuu", None), (b"flags", b"u", None), (b"ready", b"uuu", None), (b"failed", b"", None),
                                     (b"damage", b"2uuuu", None), (b"linux_dmabuf", b"3uuu", None), (b"buffer_done", b"3", None))
        self.i_frame = Interface(b"zwlr_screencopy_frame_v1", 3, 3, self.frame_requests, 7, self.frame_events)
        self.manager_requests = messages(
            (b"capture_output", b"nio", (IP * 3)(C.pointer(self.i_frame), None, C.pointer(self.i_output))),
            (b"capture_output_region", b"nioiiii", (IP * 7)(C.pointer(self.i_frame), None, C.pointer(self.i_output))),
            (b"destroy", b"", None))
        self.i_manager = Interface(b"zwlr_screencopy_manager_v1", 3, 3, self.manager_requests, 0, None)
        self.keep, self.outputs, self.names, found = [], [], {}, {}

        def bind(registry, name, interface, wanted, version):
            return self.marshal(registry, 0, C.byref(wanted), version, 0, u(name), C.c_char_p(interface), u(version), p())

        def appeared(_, registry, name, interface, version):
            if interface == b"wl_shm":
                found["shm"] = bind(registry, name, interface, self.i_shm, 1)
            elif interface == b"zwlr_screencopy_manager_v1" and version >= 3:
                found["manager"] = bind(registry, name, interface, self.i_manager, 3)
            elif interface == b"wl_output" and version >= 4:
                proxy = bind(registry, name, interface, self.i_output, 4)
                self.outputs.append(proxy)
                nothing = [((p, p, i, i, i, i, i, C.c_char_p, C.c_char_p, i), lambda *_: None), ((p, p, u, i, i, i), lambda *_: None),
                           ((p, p), lambda *_: None), ((p, p, i), lambda *_: None),
                           ((p, p, C.c_char_p), lambda d, x, n, proxy=proxy: self.names.__setitem__(n.decode(), proxy)), ((p, p, C.c_char_p), lambda *_: None)]
                self.hear(proxy, nothing)
        self.registry = self.marshal(self.display, 1, C.byref(self.i_registry), 1, 0, p())
        self.hear(self.registry, [((p, p, u, C.c_char_p, u), appeared), ((p, p, u), lambda *_: None)])
        self.roundtrip(self.display)
        self.roundtrip(self.display)
        self.shm, self.manager = found.get("shm"), found.get("manager")
        self.output = self.names.get(output) if output else next(iter(self.names.values()), None)
        if not (self.shm and self.manager and self.output):
            raise OSError("Ekran yakalama protokolü yok.")
        self.buffer = self.memory = None
        self.size = self.stride = self.format = 0
        self.first = True

    def hear(self, proxy, rows):
        calls = [C.CFUNCTYPE(None, *signature)(fn) for signature, fn in rows]
        table = (p * len(calls))(*[C.cast(c, p) for c in calls])
        self.keep.append((calls, table))
        self.listen(proxy, table, None)

    def room(self, fmt, width, height, stride):
        """One buffer, made again only when the screen's size changes."""
        if self.buffer and (self.size, self.stride, self.format) == ((width, height), stride, fmt):
            return
        if self.buffer:
            self.marshal(self.buffer, 0, None, 1, 1)
            self.memory.close()
        fd = os.memfd_create("corridor-canli", os.MFD_CLOEXEC)
        os.ftruncate(fd, stride * height)
        self.memory = mmap.mmap(fd, stride * height)
        pool = self.marshal(self.shm, 0, C.byref(self.i_pool), 1, 0, p(), i(fd), i(stride * height))
        self.buffer = self.marshal(pool, 0, C.byref(self.i_buffer), 1, 0, p(), i(0), i(width), i(height), i(stride), u(fmt))
        self.marshal(pool, 1, None, 1, 1)
        os.close(fd)
        self.size, self.stride, self.format, self.first = (width, height), stride, fmt, True

    def next(self, stop=lambda: False):
        """Blocks until the screen changes. Changed rectangles, or None when stop() became true."""
        frame = self.marshal(self.manager, 0, C.byref(self.i_frame), 3, 0, p(), i(0), p(self.output))
        state, damage = {}, []
        keep = len(self.keep)

        def buffer(_, f, fmt, width, height, stride):
            state["room"] = (fmt, width, height, stride)

        def done(_, f):
            if "room" not in state:
                state["end"] = "failed"
                return
            self.room(*state["room"])
            self.marshal(frame, 0 if self.first else 2, None, 3, 0, p(self.buffer))
        self.hear(frame, [((p, p, u, u, u, u), buffer), ((p, p, u), lambda _, f, flags: state.__setitem__("flip", flags & 1)),
                          ((p, p, u, u, u), lambda *_: state.__setitem__("end", "ready")), ((p, p), lambda *_: state.__setitem__("end", "failed")),
                          ((p, p, u, u, u, u), lambda _, f, x, y, w, h: damage.append((x, y, w, h))), ((p, p, u, u, u), lambda *_: None), ((p, p), done)])
        try:
            while "end" not in state:
                self.flush(self.display)
                if select.select([self.fd(self.display)], [], [], .25)[0]:
                    if self.dispatch(self.display) < 0:
                        raise OSError("Ekran bağlantısı koptu.")
                elif stop():
                    return None
            if state["end"] == "failed":
                raise OSError("Ekran karesi alınamadı.")
            whole, self.first = self.first, False
            return [(0, 0, *self.size)] if whole or not damage else damage
        finally:
            self.marshal(frame, 1, None, 3, 1)
            self.flush(self.display)
            del self.keep[keep:]

    def close(self):
        if self.display:
            self.disconnect(self.display)
            self.display = None
