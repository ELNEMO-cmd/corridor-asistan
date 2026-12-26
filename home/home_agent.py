"""Home's Laya card and legacy HTTP fixture client."""

import re
import math
import http.client
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import tempfile
from collections import deque
from contextlib import suppress
from urllib.parse import urlsplit

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk, Pango

try:
    import cairo
except ImportError:         # headless tests
    cairo = None

import home_assistant
import home_canli
import home_eller
import home_freefall
import home_voice
import home_tools
from home_agent_context import current_desktop, focused_window, press_again, type_into
from home_glass import GlassBox
from home_preferences import atomic_text, valid_agent_url
from home_motion import animations, point, rectangle
from home_orb import TAP_DURATION, draw_ripple, motion_speed
from home_widgets import clear, column, label
from home_yuz import COLORS, Isik, Spring, state_of

TIMEOUT = 20
DANGEROUS = {"dosya_sil", "bilgisayar_kapat", "bilgisayar_yeniden_baslat", "servis_yeniden_baslat"}
STATUSES = {
    "done": "Sonuç", "confirm": "Onay bekliyor", "unsure": "Emin değil",
    "rejected": "Bunu yapamıyorum", "escalate": "Büyük modele devrediliyor",
    "error": "Hata", "cancelled": "İptal edildi",
}


# One card for every desktop. What the user reads, by state.
CARD_WIDTH = 440
CARD_TOP = 36             # the bubble hangs from the assistant in the bar; what is over the bar takes no clicks
REST_AT = .365            # the free place in the bar, between the desktops and the doors
PHASES = {
    "ready": "Hazır", "connecting": "Bağlanıyor", "listening": "Dinliyor", "transcribing": "Yazıya çevriliyor",
    "thinking": "Düşünüyor", "working": "İşlem yapıyor", "waiting": "Bekliyorum", "speaking": "Konuşuyor", "done": "Tamamlandı",
    "error": "İşlem tamamlanamadı", "confirm": "Onayın gerekiyor", "unsure": "Hangisini istedin?",
    "question": "Sana bir sorum var", "cancelled": "Durduruldu", "rejected": "Bunu yapamıyorum",
    "escalate": "Büyük modele devrediliyor", "offline": "Bağlantı yok",
}
SOUNDS = Path(__file__).resolve().with_name("sesler")


def agent_style_path():
    root = Path(os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config"))
    return root / "corridor/agent-style"


def sounds_enabled():
    try:
        return agent_style_path().with_name("agent-sounds").read_text().strip() != "false"
    except (OSError, UnicodeError):
        return True


def save_sounds_enabled(enabled):
    if type(enabled) is not bool:
        raise ValueError("Invalid sound preference")
    atomic_text(agent_style_path().with_name("agent-sounds"), "true\n" if enabled else "false\n")


def chime(name):
    """A short sound for a change the user has to notice without looking."""
    path = SOUNDS / (name + ".wav")
    if not sounds_enabled() or not path.is_file():
        return
    def play():
        with suppress(OSError, subprocess.SubprocessError):
            subprocess.run(["/usr/bin/paplay", "--client-name=Asistan", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=4, env={k: v for k, v in os.environ.items() if k != "LD_PRELOAD"})
    threading.Thread(target=play, daemon=True).start()


def wake_preference_path():
    return agent_style_path().with_name("agent-wake")


def wake_enabled():
    try:
        return wake_preference_path().read_text().strip() == "true"
    except (OSError, UnicodeError):
        return False


def save_wake_enabled(enabled):
    if type(enabled) is not bool:
        raise ValueError("Invalid wake preference")
    atomic_text(wake_preference_path(), "true\n" if enabled else "false\n")


def agent_hidden():
    try:
        return agent_style_path().with_name("agent-hidden").read_text().strip() == "true"
    except (OSError, UnicodeError):
        return False


class AgentClient:
    def __init__(self, address, timeout=TIMEOUT):
        if not valid_agent_url(address):
            raise ValueError("Invalid agent URL")
        self.origin = urlsplit(address)
        self.timeout = timeout

    def request(self, path, payload=None):
        connection_type = (http.client.HTTPSConnection if self.origin.scheme == "https"
                           else http.client.HTTPConnection)
        connection = connection_type(self.origin.hostname, self.origin.port, timeout=self.timeout)
        limit = 1 << 20
        try:
            if payload is None:
                connection.request("GET", path)
            else:
                connection.request("POST", path, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                   {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("Unexpected HTTP status")
            raw = response.read(limit + 1)
        finally:
            connection.close()
        if len(raw) > limit:
            raise ValueError("Response too large")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Invalid response")
        if path == "/health":
            if data.get("ok") is not True:
                raise ConnectionError("Service unavailable")
            return data
        return validate_reply(data, path, payload)


def confidence(value):
    return type(value) in (float, int) and 0 <= value <= 1


def validate_reply(data, path, payload):
    if any(not isinstance(data.get(key), str) for key in ("id", "tool", "category", "status", "message")):
        raise ValueError("Invalid response fields")
    if (not data["id"] or not isinstance(data.get("args"), dict)
            or not confidence(data.get("confidence"))
            or any(type(data.get(key)) is not bool for key in ("needs_confirm", "dangerous"))
            or (data.get("result") is not None and not isinstance(data["result"], str))):
        raise ValueError("Invalid response fields")
    status = data["status"]
    if status not in STATUSES or status == "cancelled":
        raise ValueError("Invalid status")
    if path != "/ask" and data["id"] != payload["id"]:
        raise ValueError("Unexpected command ID")
    if status == "done":
        guarded = data["tool"] in DANGEROUS or home_assistant.needs_approval(data)
        if (path == "/confirm" and payload.get("approve") is not True) or (guarded and path != "/confirm"):
            raise ValueError("Confirmation required")
        if (path == "/ask" and data["confidence"] < .7) or not isinstance(data.get("result"), str):
            raise ValueError("Invalid automatic result")
    if status == "unsure":
        options = data.get("alternatives")
        if not isinstance(options, list) or not options or not all(
            isinstance(item, dict) and isinstance(item.get("tool"), str) and item["tool"]
            and confidence(item.get("confidence")) for item in options
        ):
            raise ValueError("Invalid alternatives")
    return data


ACTIONS = {
    "dosya_sil": "Dosyayı sil", "surec_kapat": "Süreci kapat",
    "bilgisayar_kapat": "Bilgisayarı kapat", "bilgisayar_yeniden_baslat": "Bilgisayarı yeniden başlat",
    "kapi_durdur": "Kapıyı durdur", "servis_yeniden_baslat": "Servisi yeniden başlat",
    "uygulama_ac": "Uygulamayı aç", "pencere_kapat": "Pencereyi kapat",
    "pencere_odakla": "Pencereyi öne getir", "pencere_tam_ekran": "Tam ekran",
    "saat_tarih": "Saat ve tarih", "ses_degistir": "Sesi değiştir", "ses_kapat_ac": "Sessiz modu",
    "ses_seviyesi_ayarla": "Ses düzeyi", "site_ac": "Siteyi aç", "mail_taslagi": "Mail taslağı aç (göndermez)", "web_ara": "Web’de ara",
    "kapi_baslat": "Kapıyı başlat", "kapi_gec": "Kapıya geç", "kapi_durum": "Kapı durumu",
    "gpu_bilgi": "GPU bilgisi", "hava_bilgi": "Hava durumu",
}


def action_name(tool):
    return ACTIONS.get(tool, tool.replace("_", " ") or "İşlemi onayla")


def targets(reply):
    args = reply["args"]
    return "\n".join(f"{key} · {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"
                     for key, value in args.items())


class Resting(Gtk.DrawingArea):
    """The assistant itself, in the free part of the bar. Nothing is around it. What it has to say comes out of it as a bubble (Ada).

    At rest it blinks and looks around, and between two blinks it sleeps: it is drawn only while something in it moves."""

    WIDE, HIGH = 84, 66

    def __init__(self, face, level=lambda: 0.0, hidden=False):
        super().__init__(content_width=self.WIDE, content_height=self.HIGH)
        self.face, self.level, self.timer, self.last, self.hover = face, level, 0, 0.0, Spring(1, 300, 17)
        self.away = self.goal = float(hidden)
        self.clock_id = None
        self.set_draw_func(self.paint)
        self.connect("map", lambda *_: self.wake())
        self.connect("unmap", self.unmapped)

    def near(self, on):
        self.hover.target = 1.12 if on else 1
        if on and self.clock_id is None and self.face.state == "idle":
            self.face.blink = 0.0
            self.face.x.target, self.face.y.target, self.face.next_glance = 0, .15, 1.4
        self.wake()

    def paint(self, _area, ctx, width, height):
        # A little bow, spring up, then curl into a spark near the top of the bar.
        # Keep even the last spark drawable so a newly mapped surface gets frames.
        t = self.away
        bow = math.sin(math.pi * min(1, t / .34)) ** 2
        hop = math.sin(math.pi * min(1, max(0, (t - .24) / .46))) ** 2
        slip = max(0, (t - .40) / .60)
        slip = slip * slip * (3 - 2 * slip)
        ctx.rectangle(0, 0, self.WIDE, self.HIGH)
        ctx.clip()
        ctx.translate(width / 2, 30)
        ctx.translate(14 * slip - 2 * bow, 3 * bow - 4 * hop - 22 * slip)
        ctx.rotate(-.16 * bow + .24 * hop)
        ctx.scale(1 + .07 * bow - .09 * hop, 1 - .12 * bow + .04 * hop)
        self.face.draw(ctx, 15.5 * self.hover.value * (1 - .88 * slip), 1 - .75 * slip)

    def unmapped(self, *_):
        self.sleep()
        if self.clock_id is not None:
            self.remove_tick_callback(self.clock_id)
            self.clock_id = None
        self.away = self.goal
        self.hover.jump(1)

    def reveal(self, window, show, instant=False):
        """One reversible path. Only the drawing travels, never the layer surface."""
        self.goal = float(not show)
        if self.clock_id is None and self.away == self.goal and window.get_visible() == show:
            return
        if instant or not animations(self) or self.away == self.goal:
            if self.clock_id is not None:
                self.remove_tick_callback(self.clock_id)
                self.clock_id = None
                self.wake()
            self.away = self.goal
            window.set_visible(show)
            self.queue_draw()
            return
        if self.clock_id is not None:
            return                         # the next frame follows the new direction
        self.sleep()
        if not show:
            self.face.blink = 0
            self.face.next_blink = max(.7, self.face.next_blink)
            self.face.x.target, self.face.y.target, self.face.next_glance = .75, -.65, .65
        self.last_frame = None
        self.clock_id = self.add_tick_callback(self.frame)
        window.set_visible(True)
        self.queue_draw()

    def frame(self, _widget, clock):
        now = clock.get_frame_time()
        dt = (now - self.last_frame) / 1e6 if self.last_frame is not None else 0
        self.last_frame = now
        self.hover.step(min(.1, dt))
        self.face.step(dt, self.level())
        self.away = min(1, self.away + dt / .56) if self.goal else max(0, self.away - dt / .34)
        self.queue_draw()
        if self.away != self.goal and animations(self):
            return GLib.SOURCE_CONTINUE
        self.clock_id = None
        self.away = self.goal
        if self.away:
            self.get_root().set_visible(False)
        else:
            self.wake()
        return GLib.SOURCE_REMOVE

    def sleep(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def wake(self):
        if self.clock_id is not None or not self.get_mapped():
            return
        self.sleep()
        self.last = time.monotonic()
        self.beat()

    def beat(self):
        self.timer = 0
        now = time.monotonic()
        dt, face = min(.1, now - self.last), self.face
        self.hover.step(dt)
        face.step(dt, self.level())
        self.last = now
        self.queue_draw()
        if not self.get_mapped() or not animations(self):
            return GLib.SOURCE_REMOVE
        moving = face.state != "idle" or face.blink < .2 or face.since < 1.2 or not (face.x.still and face.y.still and face.size.still and face.hop.still and self.hover.still)
        calm = face.state in ("done", "error", "waiting") and face.since > 2 and face.blink > .2       # only breathing: fewer pictures do
        pause = (.09 if calm else .033) if moving else max(.05, min(face.next_blink, face.next_glance, 4))
        if not moving:                                  # the time that is slept through is taken off at once
            face.next_blink -= pause
            face.next_glance -= pause
            face.blink += pause
        self.timer = GLib.timeout_add(int(pause * 1000), self.beat)
        return GLib.SOURCE_REMOVE


class HomeSurface(Gtk.Box):
    def do_snapshot(self, snapshot):
        if not self.get_sensitive():
            snapshot.push_blur(9)
            Gtk.Box.do_snapshot(self, snapshot)
            snapshot.pop()
        else:
            Gtk.Box.do_snapshot(self, snapshot)


class AgentReveal(Gtk.Box):
    """Animate the compact assistant on the display clock, independently of orb state."""

    def __init__(self, child, **properties):
        super().__init__(**properties)
        self.append(child)
        self.progress = self.target = 0
        self.clock_id = None
        self.finished = None
        self.texture = self.bounds = self.started_at = None
        self.on_progress = lambda: None
        self.connect("unmap", self.unmapped)

    def unmapped(self, *_):
        finish = self.finished
        self.settle(self.target)
        if finish:
            finish()

    def cancel(self):
        if self.clock_id is not None:
            self.remove_tick_callback(self.clock_id)
            self.clock_id = None
        self.finished = None
        self.texture = self.bounds = self.started_at = None

    def settle(self, target):
        self.cancel()
        self.progress = self.target = target
        self.queue_draw()
        self.on_progress()

    def animate_to(self, target, done=None):
        # Reversals continue from the visible position, never from an endpoint.
        self.cancel()
        self.target = target
        if not self.get_mapped() or not animations(self) or self.progress == target:
            self.settle(target)
            if done:
                done()
            return
        initial = self.progress
        duration = max(80_000, (170_000 if target else 170_000) * abs(target - initial))
        self.finished = done

        def frame(_widget, clock):
            now = clock.get_frame_time()
            self.started_at = self.started_at or now
            t = min(1, max(0, (now - self.started_at) / duration))
            if not animations(self):
                t = 1
            eased = 1 - (1 - t) ** 3 if target else t * t * (3 - 2 * t)
            self.progress = initial + (target - initial) * eased
            self.queue_draw()
            self.on_progress()
            if t < 1:
                return GLib.SOURCE_CONTINUE
            self.clock_id = None
            self.texture = self.bounds = self.started_at = None
            finish, self.finished = self.finished, None
            if finish:
                finish()
            return GLib.SOURCE_REMOVE

        self.clock_id = self.add_tick_callback(frame)
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if False and self.clock_id is not None and self.texture is None:      # the body moves by itself now, a still picture of it would hide that
            # Flatten the styled card once, including shadows and Cairo artwork.
            # Start timing after that first paint, so preparation cannot skip
            # the first part of the animation on the laptop's software renderer.
            sample = Gtk.Snapshot.new()
            Gtk.Box.do_snapshot(self, sample)
            node = sample.to_node()
            if node is not None:
                self.bounds = node.get_bounds()
                self.texture = self.get_native().get_renderer().render_texture(node, self.bounds)
            self.started_at = GLib.get_monotonic_time()
        if self.progress <= 0:
            return
        if self.progress >= 1:
            Gtk.Box.do_snapshot(self, snapshot)
            return
        scale = 1
        snapshot.save()
        snapshot.translate(point(self.get_width() * (1 - scale) / 2, -8 * (1 - self.progress)))
        snapshot.scale(scale, scale)
        snapshot.push_opacity(self.progress)
        if self.texture is not None:
            snapshot.append_texture(self.texture, self.bounds)
        else:
            Gtk.Box.do_snapshot(self, snapshot)
        snapshot.pop()
        snapshot.restore()


HESITATION = re.compile(r"\b(?:[ıi]{2,}h?|e{2,}h?|h?[ıi]+m+|hm+|a{3,})\b[,.…]*\s*", re.I)
UNSURE = re.compile(r"\b(?:[ıi]{2,}h?|e{2,}h?|h?[ıi]+m+|hm+|a{3,}|yani|hani|işte|(?<!bir )(?<!her )(?<!çok )(?<!hiçbir )(?<!başka )şey)\b[,.…]*", re.I)


def heard_markup(text, fresh=1.0, tail=0):
    """What is being heard: words that carry nothing are grey, the newest ones fade in. tail: how many letters at the end are new."""
    out, edge = [], len(text) - tail
    grey = [False] * len(text)
    for m in UNSURE.finditer(text):
        grey[m.start():m.end()] = [True] * (m.end() - m.start())
    start = 0
    for i in range(1, len(text) + 1):
        if i == len(text) or grey[i] != grey[start] or i == edge:
            alpha = max(1, round((fresh if start >= edge else 1) * 100))
            out.append(f'<span foreground="{"#62646f" if grey[start] else "#ffffff"}" fgalpha="{alpha}%">{GLib.markup_escape_text(text[start:i])}</span>')
            start = i
    return "".join(out)


class Ada(Gtk.Widget):
    """A thought bubble: two small dots that come out of the assistant, and then the bubble, as large as what it has to say.

    Its content is laid out at once at the final size; only the shape travels, and what is outside of it is not painted. So nothing has
    to be laid out again in between, and a still bubble costs nothing. It hangs from its upper left corner, where the assistant is."""

    GROW, SHRINK, SMALL = (230, 21), (230, 29), (58, 44)
    DOTS = ((6, 4, 3.6), (14.5, 14.5, 5.6))
    LEFT, TOP = 21, 23

    def __init__(self, inner):
        super().__init__()
        self.set_layout_manager(None)
        self.inner = inner
        inner.set_parent(self)
        self.connect("destroy", lambda *_: inner.unparent())
        self.wide, self.high = Spring(self.SMALL[0]), Spring(self.SMALL[1])
        self.want = 0, 0                    # the size its content asks for
        self.out = False                    # is there anything to say?
        self.pop = 0.0                      # 0: only the assistant, 1: the whole bubble
        self.clock_id, self.last, self.shown = None, 0, 1.0
        self.rim, self.rim_at = None, 0.0
        self.settled = self.vanished = lambda: None

    def come(self):
        if not self.out:
            self.out, self.shown = True, 0.0
            if self.pop <= 0:
                self.wide.jump(self.SMALL[0])
                self.high.jump(self.SMALL[1])
        self.move()

    def leave(self):
        if self.out:
            self.out = False
            if self.pop <= 0 or not self.get_mapped():
                self.pop = 0.0
                self.vanished()
                return
        self.move()

    def reset(self):
        """A card can be unmapped before the last frame, e.g. on entering fullscreen."""
        if self.clock_id is not None:
            self.remove_tick_callback(self.clock_id)
            self.clock_id = None
        self.out, self.pop = False, 0.0

    def turn(self):
        """Other content: it fades in while the shape is still travelling."""
        self.shown = 0.0
        self.move()

    def light(self, color):
        self.rim, self.rim_at = color, time.monotonic()
        self.move()

    def move(self):
        if self.clock_id is not None or not self.get_mapped():
            return
        if animations(self):
            self.last = 0
            self.clock_id = self.add_tick_callback(self.frame)
            return
        self.shown, self.pop = 1.0, float(self.out)
        self.aim()
        self.wide.jump(self.wide.target)
        self.high.jump(self.high.target)
        self.inner.set_opacity(1)
        self.queue_draw()
        if not self.out:
            self.vanished()

    def aim(self):
        for spring, target in ((self.wide, self.want[0]), (self.high, self.want[1])):
            if target > 1 and spring.target != target:
                spring.k, spring.c = self.GROW if target > spring.value else self.SHRINK
                spring.target = target

    def natural(self):
        wide = self.inner.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        return wide, self.inner.measure(Gtk.Orientation.VERTICAL, wide)[1]

    def frame(self, _widget, clock):
        now = clock.get_frame_time() / 1e6
        dt, self.last = (min(.05, now - self.last) if self.last else 0), now
        self.aim()
        self.wide.step(dt)
        self.high.step(dt)
        self.pop = min(1, self.pop + dt / .42) if self.out else max(0, self.pop - dt / .24)
        self.shown = min(1, self.shown + dt / .30)
        t = max(0, (self.shown - .25) / .75)
        self.inner.set_opacity((1 - (1 - t) ** 2) if self.out else max(0, self.pop * 2 - 1))
        glowing = self.rim is not None and time.monotonic() - self.rim_at < 1.7
        if not glowing:
            self.rim = None
        self.queue_draw()
        if self.pop != float(self.out) or self.out and (self.shown < 1 or glowing or not (self.wide.still and self.high.still)):
            return GLib.SOURCE_CONTINUE
        self.clock_id = None
        if not self.out:
            self.vanished()
            return GLib.SOURCE_REMOVE
        self.wide.jump(self.wide.target)
        self.high.jump(self.high.target)
        self.queue_resize()                 # now the window may become small as well
        GLib.idle_add(lambda: self.settled() and False)
        return GLib.SOURCE_REMOVE

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, for_size):
        across = orientation == Gtk.Orientation.HORIZONTAL
        size, spring = self.natural()[0 if across else 1], self.wide if across else self.high
        if self.get_mapped() and self.pop > 0:      # the window waits until the shape has shrunk
            size = max(size, math.ceil(spring.value))
        size += self.LEFT if across else self.TOP
        return size, size, -1, -1

    def do_size_allocate(self, width, height, baseline):
        self.inner.allocate(*self.natural(), -1, Gsk.Transform().translate(point(self.LEFT, self.TOP)))
        if self.natural() != self.want:
            self.want = self.natural()
            GLib.idle_add(lambda: self.move() and False)
        self.touch()

    def touch(self):
        """Only the bubble takes clicks. Its window reaches over the bar and over what lies beside it."""
        surface = self.get_native().get_surface() if self.get_native() else None
        if surface is None or cairo is None:
            return
        found, at = self.compute_point(self.get_root(), point(self.LEFT, self.TOP))
        if found:
            surface.set_input_region(cairo.Region(cairo.RectangleInt(int(at.x), int(at.y), max(1, int(self.want[0])), max(1, int(self.want[1])))))

    def part(self, begin, length):
        """How far one part has come out, with a small overshoot; the parts follow one another."""
        t = min(1, max(0, (self.pop - begin) / length))
        if not self.out:
            return t * t * (3 - 2 * t)
        return 1 + 2.1 * (t - 1) ** 3 + 1.1 * (t - 1) ** 2 if t > 0 else 0

    def do_snapshot(self, snapshot):
        shade = lambda r, g, b, a: (lambda c: (setattr(c, "red", r), setattr(c, "green", g), setattr(c, "blue", b), setattr(c, "alpha", a), c)[-1])(Gdk.RGBA())
        glow = 0
        if self.rim is not None:
            t = time.monotonic() - self.rim_at
            glow = min(1, t / .10) * (1 if t < .75 else max(0, 1 - (t - .75) / .9))
        mix = lambda i: (1, 1, 1)[i] * (1 - glow) + (self.rim or (1, 1, 1))[i] * glow
        edge, thick, black = shade(mix(0), mix(1), mix(2), .17 + .83 * glow), 1 + .8 * glow, shade(.030, .030, .048, 1)

        def blob(x, y, w, h, radius, big):
            shape = Gsk.RoundedRect()
            shape.init_from_rect(rectangle(x, y, w, h), radius)
            if big:
                snapshot.append_outset_shadow(shape, shade(0, 0, 0, .40), 0, 10, 0, 24)
            snapshot.append_outset_shadow(shape, shade(0, 0, 0, .30), 0, 1, 0, 3)
            if glow and big:
                snapshot.append_outset_shadow(shape, shade(*self.rim, .48 * glow), 0, 0, 1 + 2 * glow, 20)
            snapshot.push_rounded_clip(shape)
            snapshot.append_color(black if big else shade(.17, .16, .23, 1), rectangle(x, y, w, h))
            if big:
                self.snapshot_child(self.inner, snapshot)
            snapshot.pop()
            snapshot.append_border(shape, [thick] * 4, [edge] * 4)
        for n, (x, y, r) in enumerate(self.DOTS):
            size = r * self.part(.0 + .17 * n, .38)
            if size > .3:
                blob(x - size, y - size, size * 2, size * 2, size, False)
        size = self.part(.34, .66)
        if size > .02:
            w, h = max(10, self.wide.value), max(10, self.high.value)
            snapshot.save()
            snapshot.translate(point(self.LEFT, self.TOP))      # it swells out of its corner beside the dots
            snapshot.scale(size, size)
            snapshot.translate(point(-self.LEFT, -self.TOP))
            blob(self.LEFT, self.TOP, w, h, min(24, h / 2, w / 2), True)
            snapshot.restore()


class OrbArea(Gtk.DrawingArea):
    """Pointer feedback belongs to the individual orb, never the cached artwork."""

    def __init__(self, size, target=None):
        super().__init__(content_width=size, content_height=size, halign=Gtk.Align.CENTER)
        self.reset_input()
        self.moving = False
        target = target or self
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self.hover_changed, True)
        motion.connect("leave", self.hover_changed, False)
        target.add_controller(motion)
        click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self.pressed)
        click.connect("released", self.released)
        click.connect("cancel", self.cancel)
        target.add_controller(click)
        self.connect("unmap", self.reset_input)

    def reset_input(self, *_):
        self.inside = self.down = False
        self.hover = self.press = 0
        self.tapped = self.age = None
        self.next_frame = 0

    def hover_changed(self, _controller, *args):
        self.inside = args[-1]
        if not self.inside:
            self.down = False
        self.refresh()

    def pressed(self, *_):
        self.down = True
        self.tapped = self.age = None
        self.refresh()

    def released(self, gesture, _count, x, y):
        if self.down and gesture.get_widget() is self and self.contains(x, y):
            self.tap()
        self.cancel()

    def cancel(self, *_):
        self.down = False
        self.refresh()

    def tap(self):
        if self.moving:
            self.tapped = GLib.get_monotonic_time()
            self.age = 0

    def refresh(self):
        # The next frame will ease towards the new targets. With motion off,
        # expose just the instantaneous pointer state and leave no clock running.
        self.next_frame = 0
        if not self.moving:
            self.tapped = self.age = None
            self.hover, self.press = float(self.inside), float(self.down)
        self.queue_draw()

    def advance(self, now, dt, interval):
        if self.tapped is not None:
            self.age = max(0, (now - self.tapped) / 1_000_000)
            if self.age >= TAP_DURATION:
                self.tapped = self.age = None
        self.hover += max(-dt / .16, min(dt / .16, self.inside - self.hover))
        if self.age is not None:
            self.press = 0
        else:
            self.press += max(-dt / .08, min(dt / .08, self.down - self.press))
        # Keep the deadline aligned across displays whose refresh interval
        # does not divide our animation interval.
        if now - self.next_frame >= interval:
            self.next_frame = now
        self.next_frame += interval
        self.queue_draw()

    def do_snapshot(self, snapshot):
        # Keep the expanding ring separate from the cached sphere.
        if self.age is not None:
            x, y = self.get_width() / 2, self.get_height() / 2
            ctx = snapshot.append_cairo(rectangle(x - 76, y - 76, 152, 152))
            ctx.translate(x, y)
            ctx.scale(.45, .45)
            draw_ripple(ctx, self.age)
            del ctx
        Gtk.DrawingArea.do_snapshot(self, snapshot)


class AgentCard(GlassBox):
    dot = None
    wake_enabled = False
    wake_session = False
    voice = voice_state = None
    mic_label = "Mikrofon kapalı"
    level = 0
    retry_timer = 0
    retry_delay = 1
    running = None
    progress = None
    health = False
    voice_deadline = 0
    loud = 0           # the loudest moment since the microphone opened
    ignore_voice = False
    entry_requested = False
    entry_focus_requested = False
    entry_open = False
    entry_timer = 0
    on_desktop = None
    on_levels = None
    overlay_window = None
    dismiss_timer = 0
    suppressed = context_hidden = False
    playback = waiting_for_quiet = None
    follow_up = closed = False
    selected_model = "auto"
    dictating = False
    question = None
    question_audio = True
    question_deaf = 0           # how often in a row the microphone gave nothing during this question
    question_draft = ""
    question_timer = 0
    hidden = False

    def attach_overlay(self, app, shell):
        if book := home_assistant.shared("gunluk"):
            book.on("panel")
        """A compact, workspace-independent surface; mapping never activates it."""
        # Keep GTK application activation/window-group focus separate from Home.
        # A click here must never activate the Home toplevel on workspace ultra.
        window = Gtk.Window(title="Corridor Agent", decorated=False, resizable=False)
        self.overlay_group = Gtk.WindowGroup()
        self.overlay_group.add_window(window)
        app.connect("shutdown", lambda *_: window.destroy())
        window.add_css_class("home-window")
        window.set_default_size(1, 1)
        shell.init_for_window(window)
        shell.set_namespace(window, "corridor-agent")
        shell.set_layer(window, shell.Layer.OVERLAY)
        shell.set_anchor(window, shell.Edge.TOP, True)
        shell.set_anchor(window, shell.Edge.RIGHT, False)
        shell.set_margin(window, shell.Edge.TOP, CARD_TOP)
        shell.set_margin(window, shell.Edge.RIGHT, 0)
        # Respect Waybar's exclusive zone without reserving any desktop space.
        shell.set_exclusive_zone(window, 0)
        shell.set_keyboard_mode(window, shell.KeyboardMode.ON_DEMAND)
        self.overlay_shell = shell
        self.overlay_window = window
        self.layer.set_halign(Gtk.Align.FILL)
        self.layer.set_valign(Gtk.Align.START)
        self.layer.set_margin_top(0)
        self.layer.set_margin_bottom(0)
        window.set_child(self.layer)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, _code, mods: self.key_pressed(key, mods))
        window.add_controller(keys)
        window.connect("close-request", lambda *_: (self.close(), True)[1])
        # Clicked into by the user: from now on it keeps the keyboard until the user clicks elsewhere.
        window.connect("notify::is-active", lambda *_: window.is_active() and not self.closed and self.layer.get_visible() and not self.busy and self.hold_keyboard())
        rest = self.rest_window = Gtk.Window(title="Corridor Agent Rest", decorated=False, resizable=False)
        self.overlay_group.add_window(rest)
        app.connect("shutdown", lambda *_: rest.destroy())
        rest.add_css_class("home-window")
        shell.init_for_window(rest)
        shell.set_namespace(rest, "corridor-agent-rest")
        shell.set_layer(rest, shell.Layer.OVERLAY)
        shell.set_anchor(rest, shell.Edge.TOP, True)
        shell.set_anchor(rest, shell.Edge.LEFT, True)
        shell.set_exclusive_zone(rest, -1)
        shell.set_margin(rest, shell.Edge.TOP, 0)
        screen = Gdk.Display.get_default().get_monitors().get_item(0)
        self.stand = round((screen.get_geometry().width if screen else 1920) * REST_AT)       # where it stands
        shell.set_margin(rest, shell.Edge.LEFT, self.stand - Resting.WIDE // 2)
        shell.set_anchor(window, shell.Edge.LEFT, True)
        shell.set_margin(window, shell.Edge.LEFT, self.stand - 24)
        shell.set_keyboard_mode(rest, shell.KeyboardMode.NONE)
        self.resting = Resting(self.face, lambda: self.display_level, self.hidden)
        self.resting.set_tooltip_text("Ajan · tıkla ve yaz, ya da “Hey Jarvis” de · sağ tıkla gizle")
        self.add_hide_click(self.resting)
        call = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        call.connect("released", self.present)
        self.resting.add_controller(call)
        hover = Gtk.EventControllerMotion()
        hover.connect("enter", lambda *_: self.resting.near(True))
        hover.connect("leave", lambda *_: self.resting.near(False))
        self.resting.add_controller(hover)
        rest.set_child(self.resting)
        rest.connect("notify::visible", lambda *_: self.shape_catcher())
        rest.connect("map", lambda *_: self.shape_rest())
        GLib.idle_add(self.sync_rest)
        sheet = self.catcher = Gtk.Window(title="Corridor Agent Sheet", decorated=False)
        self.overlay_group.add_window(sheet)
        app.connect("shutdown", lambda *_: sheet.destroy())
        sheet.add_css_class("home-window")
        shell.init_for_window(sheet)
        shell.set_namespace(sheet, "corridor-agent-sheet")
        shell.set_layer(sheet, shell.Layer.OVERLAY)
        for edge in (shell.Edge.TOP, shell.Edge.BOTTOM, shell.Edge.LEFT, shell.Edge.RIGHT):
            shell.set_anchor(sheet, edge, True)
        shell.set_exclusive_zone(sheet, -1)
        shell.set_keyboard_mode(sheet, shell.KeyboardMode.NONE)
        sheet.set_child(Gtk.Box(hexpand=True, vexpand=True))
        click = Gtk.GestureClick(button=0)
        click.connect("released", self.clicked_away)
        sheet.add_controller(click)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.connect("scroll", self.scrolled_away)
        sheet.add_controller(wheel)
        sheet.connect("map", lambda *_: GLib.timeout_add(20, self.shape_catcher))
        return window

    rest_window = None
    above_bar = True

    def keep_above_bar(self, on):
        """The bar lands on top of its own layer each time it comes back and took every click meant for the figure. So the
        figure stands one layer higher, except where a full-screen window has to cover it."""
        if self.rest_window is not None and on != self.above_bar:
            self.above_bar = on
            self.overlay_shell.set_layer(self.rest_window, self.overlay_shell.Layer.OVERLAY if on else self.overlay_shell.Layer.TOP)

    def shape_rest(self):
        """Only the figure takes clicks: the edge of the screen above it still calls the bar."""
        surface = self.rest_window.get_surface()
        if surface is not None and cairo is not None:
            surface.set_input_region(cairo.Region(cairo.RectangleInt(Resting.WIDE // 2 - 24, 4, 48, 50)))

    def add_hide_click(self, widget):
        click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self.hide_agent)
        widget.add_controller(click)

    def remember_hidden(self, hidden):
        if self.hidden != hidden:
            self.hidden = hidden
            with suppress(OSError):
                atomic_text(agent_style_path().with_name("agent-hidden"), "true\n" if hidden else "false\n")

    @property
    def card_open(self):
        return self.layer.get_visible() and self.leaving is None

    def hide_agent(self, *_):
        self.remember_hidden(True)
        if self.card_open:
            self.close()
        else:
            self.sync_rest()

    def sync_rest(self):
        """Only an open card can borrow the figure while it is put away."""
        pill = self.wake_enabled or (self.get_visible() and not self.layer.get_visible())
        self.top.set_visible(not self.hidden and not self.suppressed and pill)
        if self.rest_window is not None:
            show = not self.hidden or self.card_open
            self.resting.reveal(self.rest_window, show and not self.context_hidden, instant=self.context_hidden)
        return GLib.SOURCE_REMOVE

    def set_context(self, home, hidden):
        self.context_hidden = hidden
        hidden = hidden and not self.talking
        was_hidden, self.suppressed = self.suppressed, hidden
        if hidden:
            self.stop_voice()
        elif was_hidden:
            self.ensure_wake()
        if self.overlay_window is not None:
            if hidden and self.leaving:
                self.bubble_gone()
            if self.leaving is None:
                self.overlay_window.set_visible(self.layer.get_visible() and not hidden)
        self.sync_rest()

    def present(self, *_):
        """Every way the user opens the card: button, bar, shortcut. Same result each time: visible, and ready for typing."""
        self.remember_hidden(False)
        self.talking, self.suppressed, self.closed = True, False, False
        if not self.busy:
            self.beside(False)
        if not self.dictating:
            self.entry_requested = True
        self.open()
        if not self.dictating and not self.question:
            self.show_entry()
        self.take_focus()

    # Sway takes the keyboard away from an ON_DEMAND surface each time any layer surface is arranged: the card growing by a
    # line, a notification, the dock. What was typed then went into the window behind. So the card holds the keyboard
    # (EXCLUSIVE) while it is used, and a click anywhere else lets go of it; that click still reaches what was clicked.
    holding = False
    catcher = None

    def take_focus(self, attempt=0):
        window = self.overlay_window
        if window is None:
            self.focus_card()
            return
        began = time.monotonic()
        self.hold_keyboard()

        def look():
            if not self.holding or not self.layer.get_visible() or self.closed:
                return GLib.SOURCE_REMOVE
            if window.get_mapped() and window.is_active():
                self.focus_card()
                print(f"panel: açıldı, odak {round((time.monotonic() - began) * 1000)} ms", flush=True)
                return GLib.SOURCE_REMOVE
            if time.monotonic() - began < .9:
                return GLib.SOURCE_CONTINUE
            if attempt == 0:                        # map it once more; a surface can be lost with its output
                window.set_visible(False)
                window.set_visible(True)
                self.take_focus(1)
            else:
                print("panel: açıldı ama odak alınamadı", flush=True)
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(30, look)

    def hold_keyboard(self):
        if self.overlay_window is None or self.holding:
            return
        self.holding = True
        self.overlay_shell.set_keyboard_mode(self.overlay_window, self.overlay_shell.KeyboardMode.EXCLUSIVE)
        if self.catcher is not None:
            self.catcher.set_visible(True)
            self.shape_catcher()

    def allow_keyboard(self):
        """From now on a click into the card may give it the keyboard."""
        if not self.holding:
            self.overlay_shell.set_keyboard_mode(self.overlay_window, self.overlay_shell.KeyboardMode.ON_DEMAND)
        return GLib.SOURCE_REMOVE

    def release_keyboard(self):
        if not self.holding:
            return
        self.holding = False
        self.overlay_shell.set_keyboard_mode(self.overlay_window, self.overlay_shell.KeyboardMode.ON_DEMAND)
        if self.catcher is not None:
            self.catcher.set_visible(False)

    def shape_catcher(self):
        """The invisible sheet takes clicks everywhere except on the card itself."""
        surface = self.catcher.get_surface() if self.catcher is not None and self.catcher.get_mapped() else None
        if surface is None or cairo is None:
            return GLib.SOURCE_REMOVE
        width, height = surface.get_width(), surface.get_height()
        region = cairo.Region(cairo.RectangleInt(0, 0, width, height))
        mine = self.overlay_window
        # everything but the bubble (its window is larger than it is) and the assistant itself
        region.subtract(cairo.RectangleInt(self.stand - 24 + 34 + Ada.LEFT, CARD_TOP + 10 + Ada.TOP, max(1, int(self.panel.want[0])), max(1, int(self.panel.want[1]))))
        if self.rest_window is not None and self.rest_window.get_visible():
            region.subtract(cairo.RectangleInt(self.stand - 24, 4, 48, 50))
        surface.set_input_region(region)
        return GLib.SOURCE_REMOVE

    def clicked_away(self, gesture, _count, x, y):
        """Give the keyboard back, then press what the user pressed."""
        button = {1: 272, 2: 274, 3: 273}.get(gesture.get_current_button(), 272)
        width, height = self.catcher.get_width(), self.catcher.get_height()
        self.release_keyboard()
        if not self.busy and not self.pending() and not self.question and not self.dictating and not self.entry.get_text().strip():
            self.schedule_dismiss(6)
        GLib.timeout_add(70, lambda: press_again(button, x, y, width, height) and GLib.SOURCE_REMOVE)

    def scrolled_away(self, *_):
        """Reading a page while writing to the assistant: step aside for the wheel, keep the keyboard."""
        self.catcher.set_visible(False)
        if self.scroll_timer:
            GLib.source_remove(self.scroll_timer)

        def back():
            self.scroll_timer = 0
            if self.holding:
                self.catcher.set_visible(True)
                GLib.timeout_add(40, self.shape_catcher)
            return GLib.SOURCE_REMOVE
        self.scroll_timer = GLib.timeout_add(900, back)
        return True

    scroll_timer = 0

    ear_mode = "normal"

    @property
    def heard_how(self):
        """With other sound in the room what was heard may come from a film; the brain then asks itself first whether it was meant."""
        return "heard_loud" if self.ear_mode == "sıkı" else "heard"

    by_voice = False        # the request at work was spoken: then it is also asked aloud
    choices = ()

    def confirm_aloud(self, detail, cancelled):
        """The user spoke, so the user is asked by voice and answers by voice. Only a plain yes is a yes; silence is none."""
        question = detail.get("soru") or f"{detail.get('label', '')}. Yapayım mı?"
        details = "\n".join(filter(None, (detail.get("command"), detail.get("warning"))))
        for last in (False, True):
            prompt = "Evet mi, hayır mı? " + question if last else question
            answer = self.ask_user(prompt, cancelled, ("Evet", "Hayır"), details=details)
            if answer is None:
                return False
            verdict = home_assistant.agreed(answer, last)
            home_assistant.diary("soru_cevabi", soru=question, cevap=answer, anlasilan=verdict)
            if verdict is not None:
                return verdict
        return False

    def ask_user(self, text, cancelled, choices=(), *, details=""):
        """Worker waits; GTK owns the bubble and all microphone state. Asked the way the user asked: aloud with the microphone, or in writing."""
        done, result = threading.Event(), []
        generation, aloud = self.generation, self.by_voice
        if not choices and (offered := re.search(r"\(([^()]+ / [^()]+)\)$", text)):
            choices = tuple(p.strip() for p in offered[1].split(" / "))[:4]

        def listen(ok):
            if self.question and self.question[1] is done and not self.closed and not self.suppressed and not self.voice:
                self.question_audio = ok
                if ok:
                    self.start_voice(wake=False)
                else:
                    self.question_heard = "Soruyu seslendiremedim, yanıtını yazabilirsin."
                    self.render()
            return GLib.SOURCE_REMOVE

        def show():
            if cancelled.is_set() or generation != self.generation:
                done.set()
                return GLib.SOURCE_REMOVE
            self.stop_voice()
            self.question_draft = self.entry.get_text()
            self.question, self.choices = (text + ("\n\n" + details if details else ""), done, result), choices
            self.question_heard, self.question_deaf = "", 0
            self.question_audio = None if aloud and not self.suppressed else not aloud
            if aloud:
                self.closed = False
            self.entry.set_text("")
            self.entry_requested = True
            self.question_timer = GLib.timeout_add(60_000, self.question_expired)
            self.open()
            self.render()
            if aloud and not self.suppressed:
                home_assistant.voice_service({"op": "soyle", "metin": text, "bekle": True, "duyulsun": True}, lambda ok: GLib.idle_add(listen, ok))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(show)
        while not done.wait(.08):
            if cancelled.is_set():
                GLib.idle_add(lambda: self.cancel_question() if self.question and self.question[1] is done else GLib.SOURCE_REMOVE)
                return None
        return result[0] if result and not cancelled.is_set() else None

    def hear_answer(self, why, unheard=False):
        """A cough, silence or a busy server is no answer: as long as the question stands, the user can say yes or no.
        unheard: the server took nothing of it, so what was said meanwhile goes to the next try."""
        question, tap = self.question, self.tap
        if self.voice is not None and tap is not None and not (tap.error or tap.closed or tap.ending):
            if not unheard:
                tap.sentence()
            self.stop_voice_only()                      # the microphone itself stays open: nothing said in between is lost
        else:
            self.stop_voice()
        self.question_deaf += 1
        home_assistant.diary("soru_dinleme", neden=why, kez=self.question_deaf)
        if self.question_deaf > 20:
            self.stop_voice()
            self.question_heard = "Seni duyamıyorum, düğmeye basabilir ya da yazabilirsin."
            self.render()
            return

        def again():
            if question is not None and self.question is question and self.question_audio and not self.closed and not self.suppressed and not self.voice:
                self.start_voice(wake=False)
            return GLib.SOURCE_REMOVE
        self.question_heard = "Bir daha söyle, dinliyorum."
        self.render()
        GLib.timeout_add(300, again)

    def question_expired(self):
        self.question_timer = 0
        self.stop()
        return GLib.SOURCE_REMOVE

    def cancel_question(self):
        if self.question_timer:
            GLib.source_remove(self.question_timer)
            self.question_timer = 0
        if self.question:
            _, done, result = self.question
            self.question = None
            self.stop_voice()
            draft, self.question_draft = self.question_draft, ""
            typed = self.entry.get_text()
            if typed and (not result or typed.strip() != result[0]):
                draft += (" " if draft else "") + typed
            self.entry_requested = bool(draft)
            self.entry.set_text(draft)
            self.entry.set_position(-1)
            done.set()
        return GLib.SOURCE_REMOVE

    def answer_question(self, text):
        if not self.question or not isinstance(text, str) or not text.strip():
            return
        text = text.strip()
        if len(text) > 4000 or not text.replace("\n", " ").isprintable():
            return
        question, _, result = self.question
        if home_assistant.ending(text, clear=True):
            # "Evet, kapat" answers a shutdown question. "Kapat" alone always ends the conversation.
            closing = question.partition("\n")[0].lower().endswith("kapatayım mı?")
            if not (closing and re.match(r"(?i)(evet|olur)\b", text) and home_assistant.agreed(text)):
                self.farewell("soruya veda")
                return
        result.append(text)
        self.cancel_question()
        self.render()

    def focus_entry(self):
        """Plain grab_focus() selects the whole text, so the next key erased what was already typed."""
        position = self.entry.get_position()
        self.entry.grab_focus_without_selecting()
        self.entry.set_position(position if position else -1)

    def fit_overlay(self):
        """A layer surface keeps its first size unless a different one is requested; answers were cut off."""
        self.fit_pending = 0
        window = self.overlay_window
        if window is not None and self.layer.get_visible():
            size = self.layer.get_preferred_size()[1]
            if size.width > 1 and size.height > 1 and window.get_default_size() != (size.width, size.height):
                window.set_default_size(size.width, size.height)
            if self.holding:
                GLib.timeout_add(40, self.shape_catcher)
        return GLib.SOURCE_REMOVE

    def pointer_inside(self):
        """Never take a card away while the user points at it (reading, scrolling)."""
        return hasattr(self, "scroll") and self.scroll.get_visible() and bool(
            self.scroll.get_state_flags() & Gtk.StateFlags.PRELIGHT)

    def answer(self, text):
        """An answer in words: readable width, receipts folded away, copy button."""
        body, _, steps = text.partition("\n\n1. ")
        item = Gtk.Label(label=body.strip(), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0,
                         max_width_chars=50, halign=Gtk.Align.START)
        item.add_css_class("agent-answer")
        self.feedback.append(item)
        if steps:
            rows = Gtk.Label(label="1. " + steps, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0,
                             max_width_chars=50, halign=Gtk.Align.START)
            rows.add_css_class("agent-sub")
            count = len(re.findall(r"(?m)^\d+\. ", "1. " + steps))
            fold = Gtk.Expander(label=f"Yapılan adımlar ({count})", child=rows)
            fold.add_css_class("agent-steps")
            fold.connect("notify::expanded", lambda *_: (self.schedule_dismiss(120), GLib.timeout_add(50, self.fit_overlay)))
            self.feedback.append(fold)
        self.button("Kopyala", lambda: self.layer.get_clipboard().set(body.strip()), "agent-second")

    def explanation(self, text, expanded=False):
        """"Neden yapmadın?": what was understood, the target, the tool, what changed. Folded under an answer, open when it was asked for."""
        head, _, steps = text.partition("\n\n1. ")
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for line in ("1. " + steps).split("\n"):
            if not line.strip():
                continue
            title = re.match(r"\d\. ", line)
            row = Gtk.Label(label=line.strip(), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, max_width_chars=50, halign=Gtk.Align.START,
                            margin_top=6 if title else 0, margin_start=0 if title else 14)
            row.add_css_class("agent-title" if title else "agent-sub")
            rows.append(row)
        if expanded:
            self.caption(head, "agent-answer")
            self.feedback.append(rows)
            self.button("Kopyala", lambda: self.layer.get_clipboard().set(text), "agent-second")
            return
        fold = Gtk.Expander(label="Neden böyle oldu?" + (" · " + head.partition(":")[0] if re.match(r"[A-ZÇĞİÖŞÜ]+: ", head) else ""), child=rows)
        fold.add_css_class("agent-steps")
        fold.connect("notify::expanded", lambda *_: (self.schedule_dismiss(120), GLib.timeout_add(50, self.fit_overlay)))
        self.feedback.append(fold)

    def receipt(self, reply):
        """What was really done and seen, under the answer; one button puts it back."""
        rows = Gtk.Label(label=reply["slip"], wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, max_width_chars=50, halign=Gtk.Align.START)
        rows.add_css_class("agent-sub")
        self.feedback.append(rows)
        if reply.get("undo"):
            self.button("Geri al", lambda: self.undo(reply), "agent-second")

    def undo(self, reply):
        if (self.reply is not reply or self.busy or self.offline or self.pending() or self.question
                or not reply.get("undo") or not self.executing() or not self.address.agent):
            return
        self.stop_voice()
        self.command, self.reply = "Geri al", None
        self.start("/ask", {"text": "Geri al", "undo": reply["undo"]})

    def cancel_dismiss(self):
        if self.dismiss_timer:
            GLib.source_remove(self.dismiss_timer)
            self.dismiss_timer = 0

    waited = 0

    def schedule_dismiss(self, seconds=30):
        self.cancel_dismiss()
        if self.overlay_window is None or not self.layer.get_visible():
            return

        def expired():
            self.dismiss_timer = 0
            in_use = self.overlay_window.is_active() or self.entry.get_text().strip() or self.voice and not self.voice.wake
            if self.busy or self.pending() or self.voice_state or in_use or self.pointer_inside():
                # Holding the keyboard is not using it: an empty box that nobody has touched for two minutes goes as well.
                idle = not (self.busy or self.pending() or self.voice_state or self.question or self.entry.get_text().strip() or self.voice and not self.voice.wake)
                self.waited = self.waited + seconds if idle else 0
                if self.waited >= 120:
                    self.close()
                else:
                    self.schedule_dismiss()
            else:
                self.close()
            return GLib.SOURCE_REMOVE

        self.dismiss_timer = GLib.timeout_add(seconds * 1000, expired)

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        self.set_css_classes(["glass", "agent-card"])
        self.wake_enabled = wake_enabled()
        self.hidden = agent_hidden()
        self.paint_glass = False
        self.address = home_assistant.configuration()
        self.history = deque(maxlen=20)
        self.consumed = deque(maxlen=128)
        self.reply = None
        self.command = None
        self.busy = False
        self.generation = 0
        self.offline = self.address is None
        self.checked = False
        self.deadline = 0

        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=10)
        mini = Gtk.DrawingArea(content_width=36, content_height=36)
        mini.set_draw_func(self.draw_mini)
        row.append(mini)
        row.append(label("Ajan", "widget-title"))
        self.trigger = Gtk.Button(child=row)
        self.trigger.connect("clicked", self.present)
        self.append(self.trigger)

        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        surface.add_css_class("agent-layer")
        self.layer = AgentReveal(surface, visible=False, focusable=True, halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=58)
        # One row is all there is most of the time: the light, one line, one sign. Everything else comes only when it is needed.
        self.face = Isik()
        body = column(6)
        body.add_css_class("agent-inner")
        self.line = Gtk.Label(xalign=0, hexpand=True, valign=Gtk.Align.CENTER, wrap=False)
        self.line.add_css_class("agent-line")
        self.meter = Gtk.DrawingArea(content_width=30, content_height=22, valign=Gtk.Align.CENTER, visible=False)
        self.meter.set_draw_func(self.draw_meter)
        self.clock = label("", "agent-clock", valign=Gtk.Align.CENTER)
        self.halt = Gtk.Button(icon_name="media-playback-stop-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Durdur (Esc)", visible=False)
        self.halt.add_css_class("agent-round")
        self.halt.add_css_class("agent-halt")
        self.halt.connect("clicked", lambda *_: self.stop())
        self.header = Gtk.Box(spacing=10, valign=Gtk.Align.CENTER)
        for part in (self.line, self.clock, self.meter, self.halt):
            self.header.append(part)
        # What it understood and what it has done so far, above the line that says what it is at.
        self.trail_box = column(3)
        self.trail_box.add_css_class("agent-trail")
        self.trail_box.set_visible(False)
        body.append(self.trail_box)
        body.append(self.header)

        self.feedback = column(6)
        self.feedback.add_css_class("agent-bubble")
        self.scroll = Gtk.ScrolledWindow(child=self.feedback, propagate_natural_height=True, propagate_natural_width=True, max_content_height=380,
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
        body.append(self.scroll)
        self.actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.actions.add_css_class("agent-actions")
        body.append(self.actions)
        self.entry = Gtk.Entry(placeholder_text="Ne yapalım?", hexpand=True, max_length=4000, width_chars=38)
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], ["Ajan komutu"])
        self.entry.connect("activate", self.submit)
        self.entry.connect("changed", self.entry_changed)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", self.entry_left)
        self.entry.add_controller(focus)
        self.composer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                                     transition_duration=140, child=self.build_composer())
        self.composer.connect("notify::child-revealed", self.composer_settled)
        body.append(self.composer)
        self.panel = Ada(body)
        self.panel.settled = self.fit_overlay
        self.panel.vanished = self.bubble_gone
        surface.append(self.panel)
        card_click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        card_click.connect("released", self.card_clicked)
        surface.add_controller(card_click)
        self.top = Gtk.Button(halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=2, visible=False)
        self.add_hide_click(self.top)
        self.top.add_css_class("agent-top")
        self.dot = OrbArea(44, self.top)
        self.dot.set_draw_func(self.draw_dot)
        top_row = Gtk.Box(spacing=4)
        top_row.append(self.dot)
        top_row.append(label("Ajan · yaz ya da konuş", "agent-sub"))
        self.top.set_child(top_row)
        self.layer.on_progress = self.reveal_progress
        self.top.connect("clicked", self.present)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, _code, mods: self.key_pressed(key, mods))
        self.top.add_controller(keys)
        settings = Gtk.Settings.get_default()
        settings.connect("notify::gtk-enable-animations", self.motion_changed)
        self.display_level = 0
        self.seconds = self.phase_seconds = 0
        self.tick_id = self.last_tick = 0
        for area in (self.dot, self.layer):
            area.connect("map", self.sync_motion)
            area.connect("unmap", self.sync_motion)
        self.top.connect("map", self.check_once)
        self.connect("notify::visible", self.visibility_changed)
        self.render()
        self.watch_reminders()
        GLib.timeout_add_seconds(20, self.reconcile)

    def watch_reminders(self):
        """hatirlatici replaces the list after notify-send has acknowledged delivery."""
        from gi.repository import Gio
        folder = Path(os.environ.get("ASISTAN_EV") or home_assistant.LOCAL / "ev")
        book = folder / "hatirlatmalar.json"
        with suppress(GLib.Error):
            self.reminders = {}
            self.reminder_monitor = Gio.File.new_for_path(str(book)).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.reminder_monitor.connect("changed", lambda *_: self.read_reminders(book))
            self.read_reminders(book)

    def read_reminders(self, book):
        try:
            rows = json.loads(book.read_text())["liste"]
            previous, self.reminders = self.reminders, {r["id"]: r["metin"] for r in rows}
            removed = previous.keys() - self.reminders.keys()
            if not self.hidden or not removed:
                return
            receipt = book.with_name(".hatirlatma-fis").read_text()
            match = re.fullmatch(r"(\d+) [1-9]\d*\s*", receipt)
            if not match or (key := int(match[1])) not in removed:
                return
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return
        if self.question or self.pending() or self.dictating or self.voice_state:
            return                        # the desktop notification still carries the reminder
        self.open(reminder="Hatırlatma · " + str(previous[key]))
        self.schedule_dismiss(12)

    reminder = ""

    def reconcile(self):
        """"Hey Jarvis" must come back by itself whatever ended the last capture."""
        if not self.busy and not self.dictating and not self.layer.get_visible():
            self.ensure_wake()
        return GLib.SOURCE_CONTINUE

    def build_composer(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        row = Gtk.Box(spacing=4)
        row.append(self.entry)
        self.dictate_mic = Gtk.Button(icon_name="audio-input-microphone-symbolic", valign=Gtk.Align.CENTER)
        self.dictate_mic.add_css_class("agent-round")
        self.dictate_mic.connect("clicked", self.toggle_dictation)
        row.append(self.dictate_mic)
        self.send = Gtk.Button(icon_name="go-up-symbolic", tooltip_text="Gönder (Enter)", valign=Gtk.Align.CENTER)
        self.send.add_css_class("agent-round")
        self.send.add_css_class("agent-send")
        self.send.connect("clicked", self.submit)
        row.append(self.send)
        box.append(row)
        # What is rarely needed lives behind one small button.
        more = Gtk.MenuButton(icon_name="view-more-symbolic", tooltip_text="Seçenekler", valign=Gtk.Align.CENTER)
        more.add_css_class("agent-round")
        more.add_css_class("agent-more")
        popover = Gtk.Popover()
        choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.share = Gtk.ToggleButton(label="Birlikte")
        self.share.add_css_class("agent-share")
        self.share.set_tooltip_text("Birlikte oturum: ajan ekranı canlı görür ve kendi imleciyle çalışır")
        self.share.connect("toggled", self.toggle_together)
        choices.append(self.share)
        self.wake_note = label("", "agent-sub", halign=Gtk.Align.START, margin_start=8, margin_bottom=6)
        choices.append(self.wake_note)
        self.model_button = label("Otomatik", "agent-sub", halign=Gtk.Align.START, margin_start=8)
        choices.append(self.model_button)
        self.model_labels = {"auto": "Otomatik", "t0": "Hızlı·Laya (T0)",
            "t1": "Orta·Goose 4B (T1)", "t2": "Büyük·Qwen4-35B (T2)",
            "t3": "Ekran·Hibrit (T3)", "t4": "En akıllı·API (T4)"}
        self.api_available = False
        for key, title in self.model_labels.items():
            button = Gtk.Button(label=title)
            if key == "t4":
                self.api_button = button
                button.set_sensitive(False)
                button.set_label(title + " · yapılandırılmadı")
            button.connect("clicked", lambda _, key=key: (self.select_model(key), popover.popdown()))
            choices.append(button)
        popover.set_child(choices)
        more.set_popover(popover)
        try:
            saved = agent_style_path().with_name("agent-model").read_text().strip()
        except (OSError, UnicodeError):
            saved = "auto"
        self.selected_model = saved if saved in self.model_labels else "auto"
        self.model_button.set_label("Model: " + self.model_labels[self.selected_model])
        row.append(more)
        return box

    def select_model(self, key):
        if key not in self.model_labels or key == "t4" and not self.api_available:
            return
        self.selected_model = key
        self.model_button.set_label("Model: " + self.model_labels[key])
        atomic_text(agent_style_path().with_name("agent-model"), key + "\n")
        self.focus_entry()

    def toggle_dictation(self, *_):
        """The microphone in the card: speech becomes text in the draft. Pressed again: finish, nothing said is lost."""
        if self.dictating:
            self.finish_dictation()
        else:
            self.begin_dictation()

    def dictate_here(self, *_):
        """The dictation key: the words go into the window the user is working in."""
        if self.dictating:
            self.finish_dictation()
            return
        def ask():
            window = focused_window()
            GLib.idle_add(lambda: self.begin_dictation(window) and GLib.SOURCE_REMOVE)
        threading.Thread(target=ask, daemon=True).start()

    def begin_dictation(self, target=None):
        self.talking, self.suppressed = True, False
        why = ("Konuşma sunucusu ayarlı değil. Yazarak devam edebilirsin." if not isinstance(self.address, home_assistant.Endpoint)
               else "Önce karttaki soruyu yanıtla." if self.pending() or self.question else "")
        if why:
            self.open()
            self.notice = why
            chime("hata")
            self.render()
            return
        if self.playback is not None:
            self.interrupt_speech(lambda: self.begin_dictation(target))
            return
        self.stop_voice()
        self.reply = None
        self.dictating, self.finishing, self.target, self.written, self.partial = True, False, target, 0, ""
        self.recording, self.write_error, self.notice = object(), "", ""
        if self.writes is None:
            self.writes = deque()
        self.entry_requested = target is None
        self.tap = home_voice.Tap(home_voice.microphone)
        self.open()
        self.start_voice(wake=False, dictate=True)
        self.render()

    def finish_dictation(self):
        """Close the microphone, keep the sentence that was just said."""
        if not self.dictating or self.finishing:
            return
        if self.tap is None or not self.hearing and not self.tap.frames:
            self.end_dictation()
            return
        self.finishing = True
        self.voice.finish()
        self.wait_for_sentence()
        self.render()

    def wait_for_sentence(self):
        if self.finish_timer:
            GLib.source_remove(self.finish_timer)

        def late():
            self.finish_timer = 0
            if self.finishing:
                self.end_dictation("Son cümle yazıya çevrilemedi.")
            return GLib.SOURCE_REMOVE
        self.finish_timer = GLib.timeout_add(12_000, late)

    def end_dictation(self, problem=""):
        target = self.target
        self.stop_voice()
        self.write_error = problem or self.write_error
        pending = self.writes and self.writes[-1][0] is self.recording
        if self.write_error:
            self.notice = self.write_error
            chime("hata")
        elif pending:
            self.notice = "Metni yazıyorum…"
        else:
            self.notice = (f"{self.written} cümle yazıldı." if target else "") if self.written else "Bir şey duymadım."
        self.render()
        if target:
            self.schedule_dismiss(30 if pending else 10 if problem else 4)
        elif self.layer.get_visible():
            self.show_entry()
        self.ensure_wake()

    def dictated(self, text):
        """One finished sentence. It is added once, and the draft that was there stays."""
        self.partial, self.loud = "", 0
        if self.target:
            self.writes.append((self.recording, self.target, text))
            if len(self.writes) == 1:
                self.write_next()
            return
        self.keep_dictated(text)
        self.written += 1

    def write_next(self):
        recording, target, text = self.writes[0]

        def written(ok):
            self.writes.popleft()
            current = recording is self.recording
            if not ok:
                words = [text]
                while self.writes and self.writes[0][0] is recording:
                    words.append(self.writes.popleft()[2])
                self.keep_dictated(" ".join(words))
                if current:
                    self.target, self.entry_requested = None, True
                    self.notice = self.write_error = "O pencereye yazamadım, metin burada."
                    self.render()
            elif current:
                self.written += 1
                if not self.dictating and not self.writes and not self.write_error:
                    self.notice = f"{self.written} cümle yazıldı."
                    self.render()
                    self.schedule_dismiss(4)
            if self.writes:
                self.write_next()
            return GLib.SOURCE_REMOVE

        def write():
            GLib.idle_add(written, type_into(target, text + " "))
        threading.Thread(target=write, daemon=True).start()

    def keep_dictated(self, text):
        """A late window failure must never insert dictated words into an approval."""
        draft = self.question_draft if self.question else self.entry.get_text()
        draft += (" " if draft and not draft[-1].isspace() else "") + text
        if self.question:
            self.question_draft = draft
        else:
            self.entry.set_text(draft)
            self.entry.set_position(-1)

    def toggle_together(self, button):
        if getattr(self, "together_syncing", False):
            return
        wanted = button.get_active()
        ticket = self.together_request = object()

        def asked(answer):
            if self.together_request is not ticket:
                return GLib.SOURCE_REMOVE
            active = (answer or {}).get("acik")
            self.show_together(active if type(active) is bool else None)
            if type(active) is not bool:
                self.notice = "Ekran paylaşımının durumu doğrulanamadı."
            elif not wanted and active:
                self.notice = "Birlikte oturumu kapatamadım, ekran paylaşımı sürüyor."
            elif wanted and not active:
                self.notice = (answer or {}).get("hata") or "Birlikte oturum açılamadı."
                chime("hata")
            else:
                self.notice = ""
            self.render()
            return GLib.SOURCE_REMOVE

        def check(answer):
            if not wanted and (answer or {}).get("acik") is not False:
                home_canli.ask({"op": "durum"}, lambda state: GLib.idle_add(asked, state))
            else:
                GLib.idle_add(asked, answer)
        home_canli.ask({"op": "ac" if wanted else "kapat"}, check)

    def show_together(self, on):
        """Also called when the session was ended from its own badge."""
        self.together_request = None
        self.together, self.together_syncing = on, True
        self.share.set_active(on is not False)     # if unknown the next press must still request a close
        self.together_syncing = False
        self.share.set_label("Durum belirsiz" if on is None else "Ekranı görüyor" if on else "Birlikte")

    def reveal_progress(self):
        pass

    def executing(self):
        return isinstance(self.address, home_assistant.Endpoint) and self.address.execute is True

    def change_mode(self, enabled):
        address = home_assistant.save_execute(enabled)
        self.stop_voice()
        self.cancel_retry()
        self.clear_pending()
        self.address = address
        self.offline = address is None
        self.checked = False
        self.render()
        self.check_once()
        self.ensure_wake()

    def mic_status(self, text):
        """Why "Hey Jarvis" does or does not hear; written in the card, not hidden in a tooltip."""
        self.mic_label = text
        if hasattr(self, "wake_note"):
            armed = self.wake_enabled and self.voice and self.voice.wake and self.hearing
            self.wake_note.set_label("“Hey Jarvis” kapalı" if not self.wake_enabled else "“Hey Jarvis” dinliyor" if armed
                                     else "“Hey Jarvis” kart kapanınca dinler" if self.layer.get_visible() and not self.wake_problem else "“Hey Jarvis” · " + (self.wake_problem or "bağlanıyor"))
        self.top.set_tooltip_text("Ajan (Ctrl Super J) · " + text + " · sağ tıkla gizle")
        self.dot.queue_draw()

    trail, running_step = (), None          # the finished steps of this request, (words, did it work), and the one it is at
    trail_shown = None

    def show_trail(self, on):
        """What was heard stays in sight while it works. The single steps do not: the user does not want to read or hear them."""
        heard = (self.command or "").strip()
        wanted = heard if on and heard else None
        if wanted == self.trail_shown:
            return
        self.trail_shown = wanted
        clear(self.trail_box)
        self.trail_box.set_visible(wanted is not None)
        if wanted is None:
            return

        def row(markup, name):
            item = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=46)
            item.set_markup(markup)
            item.add_css_class(name)
            self.trail_box.append(item)
        row(GLib.markup_escape_text(f"“{heard}”"), "agent-heard")

    waiting = told = ""     # what it said before it began to wait for the user or for the screen
    side = False            # in the corner while it works on the screen, so that it does not cover what it works on

    def beside(self, on):
        """It used to step into the corner while it works. Now there is only the assistant itself then, and that covers nothing."""

    wake_problem = ""
    notice = ""             # one line for the user that is not an answer

    def stop_voice(self, *_):
        self.waiting_for_quiet = None
        self.follow_up = False
        self.dictating = self.hearing = self.finishing = False
        self.target, self.partial = None, ""
        if self.tap is not None:
            self.tap.close()
            self.tap = None
        if self.finish_timer:
            GLib.source_remove(self.finish_timer)
            self.finish_timer = 0
        if self.voice is None:
            return
        stream, self.voice, self.hearing = self.voice, None, False
        stream.stop()
        self.mic_status("Mikrofon kapalı")
        self.voice_reset()

    def stop_voice_only(self):
        stream, self.voice, self.hearing = self.voice, None, False
        stream.stop()

    def clear_voice_deadline(self):
        if self.voice_deadline:
            GLib.source_remove(self.voice_deadline)
            self.voice_deadline = 0

    def voice_reset(self):
        self.clear_voice_deadline()
        self.ignore_voice = self.called = False
        if self.voice_state:
            self.voice_state = self.command = None
            self.level = 0
        self.render()

    def change_wake(self, enabled):
        save_wake_enabled(enabled)
        self.wake_enabled = enabled
        if enabled:
            self.ensure_wake()
        else:
            self.stop_voice()
            self.end_wake()
        self.sync_privacy()

    def sync_privacy(self):
        self.sync_rest()

    def ensure_wake(self, *_):
        if (self.wake_enabled and not self.entry_requested and self.voice is None and not self.suppressed
                and self.playback is None and not self.waiting_for_quiet and not self.question and not self.pending()
                and isinstance(self.address, home_assistant.Endpoint)):
            self.start_voice()

    def open_wake(self):
        """The wake word alone, also while it speaks."""
        playing, self.playback = self.playback, None
        try:
            self.start_voice(wake=True)
        finally:
            self.playback = playing

    def end_wake(self, *, reconnect=True):
        if self.wake_session and not self.busy and not self.pending():
            self.wake_session = False
            self.voice_reset()
            self.close()
        if reconnect:
            self.ensure_wake()

    def start_voice(self, wake=None, dictate=False):
        if self.suppressed or self.pending() or self.voice or self.playback is not None or (self.question and not self.question_audio):
            return
        if self.reply and wake is False:
            self.reply.pop("voice_error", None)
        self.waiting_for_quiet = None
        tap_to_mark = self.tap if dictate else None

        def notify(event):
            # The uploader moves on while GTK is busy. Mark the first boundary now, even for an empty sentence.
            nonlocal tap_to_mark
            if tap_to_mark and event["event"] in ("thinking", "idle"):
                tap_to_mark.sentence()
                tap_to_mark = None
            handler = self.voice_problem if event["event"] in ("disabled", "retry") else self.mic_muted if event["event"] == "muted" else self.voice_event
            GLib.idle_add(handler, stream, event)
        one_talk = not (self.wake_enabled if wake is None else wake)
        if one_talk and self.tap is None:
            self.tap = home_voice.Tap(home_voice.microphone)
        self.voice = stream = home_voice.Stream(self.address, notify, wake=self.wake_enabled if wake is None else wake, **({"dictate": True} if dictate else {}), **({"source": self.tap} if one_talk else {}))
        self.hearing = dictate and self.written > 0          # between two sentences the microphone stays open
        self.loud = 0
        self.mic_status("Mikrofon bağlanıyor")
        self.render()
        self.sync_privacy()
        stream.start()

    def mic_muted(self, stream, data):
        if self.voice is stream:
            self.hearing, self.wake_problem = False, data["message"].lower()
            print("mikrofon: sessizde", flush=True)
            self.mic_status(data["message"])
        return GLib.SOURCE_REMOVE

    def voice_problem(self, stream, data):
        if self.voice is not stream:
            return GLib.SOURCE_REMOVE
        message = data["message"]
        home_assistant.diary("mikrofon", olay=data["event"], mesaj=message)
        print("mikrofon:", data["event"], message, flush=True)
        self.hearing = False
        if self.dictating:
            self.end_dictation(message)
            return GLib.SOURCE_REMOVE
        if self.question and not stream.wake:
            self.hear_answer(message, unheard=True)
            return GLib.SOURCE_REMOVE
        self.wake_problem = message if stream.wake else ""
        show = self.voice_state or not stream.wake
        self.wake_session = False
        if data["event"] == "disabled" or not stream.wake:
            self.stop_voice()
        else:
            self.voice_reset()
        self.mic_status(message)
        if self.question:
            self.question_heard = message + " Yanıtınızı yazabilirsiniz."
        elif show and not self.busy and not self.pending():
            if self.reply and self.reply["status"] == "done":
                self.reply["voice_error"] = message
            else:
                self.reply = dict(status="error", message=message)
        self.render()
        return GLib.SOURCE_REMOVE

    def farewell(self, why="veda"):
        """"Tamamdır, teşekkürler", "kapat", "dur": stop everything at once and be quiet. Nothing is sent, nothing is answered."""
        home_assistant.diary("kapandi", neden=why, soz=self.command)
        working = self.busy and not self.health
        self.stop_voice()
        self.playback, self.follow_up = None, False
        home_assistant.voice_service({"op": "sus"})
        home_canli.ask({"op": "dur"})
        if working or self.question:
            self.clear_pending()
        self.voice_state = self.command = self.reply = None
        self.wake_session = False
        self.phase = "ready"                # its own sound, not that of an interrupted recording
        chime("ayril")
        self.close()

    def ends_now(self, stream, text):
        """The words so far already end the talk: do not wait two seconds for the final text, only make sure nothing follows."""
        def check():
            if stream is self.voice and self.command == text and not self.dictating and not self.question:
                self.farewell()
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(650, check)

    def interrupt_speech(self, resume):
        """A second key press or closing the card can revoke this request before sus returns."""
        self.playback = None
        ticket = self.waiting_for_quiet = object()

        def quiet(ok):
            if self.waiting_for_quiet is not ticket:
                return GLib.SOURCE_REMOVE
            self.waiting_for_quiet = None
            if self.busy or self.pending() or self.question or self.suppressed or not self.layer.get_visible():
                return GLib.SOURCE_REMOVE
            if ok:
                resume()
            else:
                self.reply = dict(status="error", message="Ses durdurulamadı. Mikrofon açılmadı.")
                self.render()
                self.schedule_dismiss(6)
            return GLib.SOURCE_REMOVE

        home_assistant.voice_service({"op": "sus"}, lambda ok: GLib.idle_add(quiet, ok))

    called = False          # its name was said while it works, and it is listening

    def steer(self, text):
        """Said or typed while it works: goes to the running request, which decides anew with it."""
        text, client = text.strip(), home_assistant.local_client()
        if home_assistant.ending(text) or text.casefold().rstrip(".!?") == "dur":
            self.farewell() if home_assistant.ending(text) else self.stop()
            return
        self.ignore_voice = self.called = False
        self.partial = ""
        if self.voice and not self.voice.wake:
            self.stop_voice()
        self.waiting, self.progress = "", "Duydum: " + text[:120]
        self.render()
        generation = self.generation

        def send():
            if client is None or not hasattr(client, "note") or not client.note(text):
                GLib.idle_add(lambda: self.show_missed(generation))
        threading.Thread(target=send, daemon=True).start()
        self.ensure_wake()

    def show_missed(self, generation):
        if generation == self.generation and self.busy:
            self.progress = "Bunu şu anki işe ekleyemedim. Bitince yeniden söyle."
            self.render()
        return GLib.SOURCE_REMOVE

    def talk(self, *_):
        """The talk key, on any desktop: listen at once. Pressed again it stops listening; while the assistant speaks it falls silent and listens."""
        self.talking, self.suppressed = True, False
        self.remember_hidden(False)
        self.sync_rest()
        self.pressed_at = time.monotonic()
        if self.busy and self.health:
            self.clear_pending()
        if self.busy or self.pending() or self.question:
            self.open()
            if self.question:
                if self.voice:
                    self.stop_voice()
                elif isinstance(self.address, home_assistant.Endpoint):
                    self.start_voice(wake=False)
            elif self.busy and not self.health and not self.pending() and isinstance(self.address, home_assistant.Endpoint):
                listening = self.voice and not self.voice.wake
                self.stop_voice()
                if not listening:           # pressed again: never mind
                    self.start_voice(wake=False)
                self.render()
            return
        if self.waiting_for_quiet or (self.voice and (not self.voice.wake or self.voice_state == "listening")):
            self.stop_voice()
            self.schedule_dismiss(3)
            return
        self.stop_voice()
        self.generation += 1
        self.reply = self.command = None
        self.entry_requested = False
        self.open()
        if not isinstance(self.address, home_assistant.Endpoint):
            self.finish(dict(status="error", message="Konuşma sunucusu ayarlı değil. Yazarak devam edebilirsin."))
            return

        def listen():
            if not self.entry_requested and not self.entry.get_text().strip():
                self.start_voice(wake=False)
                self.close_when_silent(9000, "Bir şey duymadım. Tuşa basıp yeniden söyleyebilirsin.")

        self.interrupt_speech(listen)

    def talk_release(self, *_):
        """Held like a walkie-talkie: letting go sends at once. A short press changes nothing, then the end is heard from the silence."""
        if (self.voice and not self.voice.wake and not self.dictating and self.hearing and self.tap is not None
                and time.monotonic() - self.pressed_at > .7):
            self.voice.finish()

    pressed_at = 0
    hearing = False         # the microphone is open and the speech server has it; only then the card may say "Dinliyorum"
    talking = False         # the user asked for the card: it may show where it is otherwise hidden
    finishing = False       # "Kaydı bitir" was pressed: the last sentence is still being written down
    tap = None              # the open microphone of a dictation; it lives through several server sessions
    partial = ""            # what is being heard now, shown above the draft and never inside it
    target = None           # dictation goes into this window instead of the draft
    written = 0             # sentences this dictation has written
    writes = None
    write_error = ""
    phase = "ready"
    since = 0               # when the capture or the work began, for the clock
    clock_timer = finish_timer = 0
    second_chance = False
    quiet_since = 0
    together = False        # the shared session: the assistant sees the screen

    def toggle_voice(self, *_):
        if self.waiting_for_quiet:
            self.stop_voice()
        elif self.voice and not self.voice.wake:
            self.stop_voice()                       # "Hey Jarvis" is switched off in the settings only, never by a stray click
        elif (isinstance(self.address, home_assistant.Endpoint) and self.get_visible()
              and not self.busy and not self.offline and not self.pending()):
            self.talk()

    def voice_event(self, stream, data):
        if self.voice is not stream:
            return GLib.SOURCE_REMOVE
        if data["event"] == "mode":                 # deaf while a film or a game is on, careful while music plays
            self.ear_mode = data["mode"]
            home_assistant.diary("kulak", kip=data["mode"])
            return GLib.SOURCE_REMOVE
        if data["event"] == "wake":
            home_assistant.diary("uyandi", puan=data.get("score"))
        elif data["event"] in ("text", "dictation"):
            home_assistant.diary("duydu", metin=data.get("text") if data["event"] == "text" else f"(dikte, {len(data.get('text') or '')} harf)")
        if data["event"] == "connected":
            self.hearing, self.wake_problem = True, ""
            print("mikrofon: açık" + (" (adını bekliyor)" if stream.wake else ""), flush=True)
        elif data["event"] in ("retry", "disabled"):
            self.hearing = False
        if self.dictating:
            event = data["event"]
            if event in ("dictation", "idle"):
                if event == "dictation":
                    self.dictated(data["text"])
                quiet = event == "idle" and time.monotonic() - self.quiet_since > 15
                if self.tap is None or (self.tap.mark >= self.tap.last if self.finishing else quiet):
                    self.end_dictation()
                else:                               # the next sentence is already in the microphone's memory
                    self.voice.stop()
                    self.voice = None
                    self.start_voice(wake=False, dictate=True)
                    if self.finishing:
                        self.wait_for_sentence()
            elif event == "connected":
                self.quiet_since = time.monotonic()
                self.render()
            elif event in ("level", "speech_level"):
                self.level = min(1, max(0, data["level"]))
                self.loud = max(self.loud, self.level)
                if self.level > .12:
                    self.quiet_since = time.monotonic()
                elif time.monotonic() - self.quiet_since > 15 and not self.finishing and not self.partial:
                    self.end_dictation()            # nobody has spoken for a while; the microphone does not stay open
            elif event == "partial":
                self.partial, self.loud, self.quiet_since = data["text"], 1, time.monotonic()
                self.render()
            elif event == "thinking":
                self.render()
            return GLib.SOURCE_REMOVE
        if self.question:
            event = data["event"]
            if event == "connected":
                self.mic_status("Dinleme açık · Yanıtınızı söyleyin")
                self.question_heard = ""
                self.render()
            elif event in ("level", "speech_level"):
                self.level = min(1, max(0, data["level"]))
                if not self.question_heard and self.tap is not None and self.tap.spoke():       # at once: writing it down takes the server two seconds
                    self.question_heard = "Seni duyuyorum…"
                    self.render()
            elif event == "thinking":
                self.question_heard = "Duydum, bir saniye…"
                self.render()
            elif event in ("partial", "transcript"):
                self.question_heard = data["text"]
                self.render()
            elif event == "text" and not home_assistant.real_words(data["text"]):
                self.hear_answer("sözcük yok")
            elif event == "text":
                home_assistant.diary("soru_duydu", metin=data["text"])
                self.answer_question(data["text"])
                if self.question:
                    self.question_heard = "Yanıt anlaşılamadı. Yazabilir veya tekrar konuşabilirsiniz."
                    self.stop_voice()
            elif event == "idle" and data.get("reason") == "cancelled":
                self.stop()
            elif event in ("disabled", "retry", "idle"):
                self.hear_answer(data.get("reason") or data.get("message") or event)
            return GLib.SOURCE_REMOVE
        event = {"listening": "wake", "transcript": "partial"}.get(data["event"], data["event"])
        if event == "wake" and stream.wake and self.hidden:
            self.remember_hidden(False)
            if self.busy or self.pending() or self.entry.get_text().strip():
                self.open()
        if event == "wake" and self.busy:
            self.ignore_voice = self.called = True
            self.partial = ""
            chime("basla")
            self.show_phase()
        elif self.busy and event == "partial" and (data.get("text") or "").strip():
            self.partial = data["text"]             # the user's words run into the bubble, the work goes on behind it
            self.show_phase()
        elif self.busy and event in ("level", "speech_level"):
            self.level = min(1, max(0, data["level"]))
        if self.ignore_voice and event == "text" and home_assistant.ending(data["text"]):
            self.farewell()                 # "Hey Jarvis, dur" while it works
            return GLib.SOURCE_REMOVE
        if self.busy and not self.question and event == "text" and (data.get("text") or "").strip():
            self.steer(data["text"])
            return GLib.SOURCE_REMOVE
        if self.ignore_voice and event not in ("retry", "disabled"):
            if event in ("idle", "decision"):
                self.ignore_voice = self.called = False
                self.partial = ""
                self.show_phase()
                if data.get("reason") == "cancelled" and self.busy:
                    self.stop()
                elif not stream.wake:
                    self.stop_voice()
                    self.ensure_wake()
            return GLib.SOURCE_REMOVE
        if event == "disabled":
            self.stop_voice()
            self.mic_status("Mikrofon kapalı · Ayarları kontrol edin")
            self.render()
            self.end_wake(reconnect=False)
        elif event == "retry":
            self.mic_status("Akış kesildi · Yeniden bağlanıyor")
            self.voice_reset()
            self.end_wake()
        elif event == "connected":
            self.mic_status("Dinleme açık")
            self.render()
        elif event == "wake":
            if self.playback is not None:   # called while it speaks: fall silent and listen
                self.playback, self.follow_up = None, False
                home_assistant.voice_service({"op": "sus"})
                hushed = True
            else:
                hushed = False
            if self.busy or self.pending() or self.entry.get_text().strip():
                if stream.wake:
                    self.ignore_voice = True
                else:
                    self.stop_voice()
                return GLib.SOURCE_REMOVE
            self.command = None
            self.entry_requested = False
            self.cancel_entry_timer()
            self.clear_voice_deadline()

            def expired():
                self.voice_deadline = 0
                if stream is self.voice and self.voice_state:
                    self.stop_voice()
                    self.finish(dict(status="error", message="Sesli komut zaman aşımına uğradı."))
                return GLib.SOURCE_REMOVE

            self.voice_deadline = GLib.timeout_add(190_000, expired)
            self.wake_session = stream.wake
            self.second_chance = stream.wake and not hushed     # called only to be quiet: silence afterwards ends the talk
            self.talking = self.talking or stream.wake
            self.notice = ""
            self.offline = False
            self.voice_state = "listening"
            self.level = 0
            self.open()
            self.render()
        elif event == "more":               # a pause, not the end: still listening, what was said so far stands on the card
            self.voice_state, self.command, self.loud = "listening", data["text"], 1
            self.render()
        elif event in ("level", "speech_level"):
            self.level = min(1, max(0, data["level"]))
            self.loud = max(self.loud, self.level)
            # The visible orb's throttled clock samples this value. Audio
            # notifications must not add another stream of redraws.
        elif event == "speaking":
            if self.pending() or self.busy:
                return GLib.SOURCE_REMOVE
            # Presentation-only hook for a playback notifier; never starts audio.
            self.voice_state = "speaking"
            self.level = min(1, len(data.get("text", "")) / 120)
            self.render()
        elif event == "spoken":
            self.voice_reset()
        elif event == "partial":
            if self.command != data["text"]:
                self.loud = 1  # fresh words are speech, even on a quiet microphone
            self.command = data["text"]
            self.render()
            if home_assistant.ending(data["text"], True):       # "tamam" may be the beginning of "tamam, şimdi haritayı aç"
                self.ends_now(stream, data["text"])
        elif event in ("thinking", "text"):
            if self.pending() or self.busy or self.entry.get_text().strip() or self.suppressed:
                self.stop_voice()
                return GLib.SOURCE_REMOVE
            if event == "text" and home_assistant.ending(data.get("text") or ""):
                self.farewell()
                return GLib.SOURCE_REMOVE
            if event == "text" and (data.get("text") or "").strip():
                self.reply = None
            self.voice_state = "thinking"
            self.command = data.get("text")
            self.render()
            if (event == "text" and self.command and self.command.strip() and self.selected_model == "auto"
                    and self.executing() and self.address.agent and (client := home_assistant.local_client()) is not None):
                # The words are all that is needed: what the speech server's own planner would decide is not waited for.
                text = self.command
                self.clear_voice_deadline()
                self.voice_state = None
                self.level = 0
                self.stop_voice()
                self.command = text
                self.start("/ask", {"text": text, "source": self.heard_how}, client=client)
        elif event == "idle":
            if not stream.wake:
                self.stop_voice()
                self.ensure_wake()
                return GLib.SOURCE_REMOVE
            if self.wake_session and self.second_chance and not self.command:
                # "Hey Jarvis" and a pause: the server takes the end of the name for a whole sentence and gives up.
                # The user was called, so the user keeps listening instead of vanishing without a word.
                self.second_chance = False
                self.stop_voice()
                self.voice_state = None
                self.wake_session = False
                self.open()
                self.start_voice(wake=False)
                self.close_when_silent(8000, "Seni duyamadım. Yeniden “Hey Jarvis” de ya da yaz.")
                return GLib.SOURCE_REMOVE
            if data.get("reason") == "error":
                self.mic_status("Dinleme açık · Tanıma hatası")
            self.voice_reset()
            self.end_wake()
        elif event == "decision":
            if self.voice_state != "thinking" or not self.command:
                self.stop_voice()
                return GLib.SOURCE_REMOVE
            self.clear_voice_deadline()
            self.voice_state = None
            self.level = 0
            if not stream.wake:
                self.stop_voice()
            reply = data["card"]
            try:
                validate_reply(reply, "/ask", None)
            except ValueError:
                self.voice_state = "thinking"
                self.stop_voice()
                self.finish(dict(status="error", message="Sesli komut için geçerli bir plan gelmedi."))
                return GLib.SOURCE_REMOVE
            if (current_desktop() in ("windows", "zorin") or
                    self.executing() and self.address.agent and (self.address.freefall or reply.get("agent_route") is True)):
                self.start("/ask", {"text": self.command, "source": self.heard_how})
                return GLib.SOURCE_REMOVE
            self.accept(reply)
            if self.pending() and not self.wake_enabled:
                self.stop_voice()
        return GLib.SOURCE_REMOVE

    def visibility_changed(self, *_):
        if not self.get_visible():
            if not self.wake_enabled:
                self.stop_voice()
            self.cancel_retry()
            self.clear_pending()
            self.close()
        self.sync_privacy()

    def cancel_entry_timer(self):
        if self.entry_timer:
            GLib.source_remove(self.entry_timer)
            self.entry_timer = 0

    route_preview = False       # sending what is being typed before Enter, for a faster guess of the route: only if somebody turns it on

    def entry_changed(self, *_):
        self.schedule_dismiss()
        self.cancel_entry_timer()
        previous = getattr(self, "route_timer", 0)
        if previous:
            GLib.source_remove(previous)
        self.route_timer = 0
        text = self.entry.get_text().strip()
        if self.route_preview and text and self.selected_model == "auto" and not self.question and not self.busy and getattr(self.address, "agent", False):
            delay = max(350, int((2 - (time.monotonic() - getattr(self, "route_last", 0))) * 1000))
            self.route_timer = GLib.timeout_add(delay, self.preview_route, text)
        if not self.question and self.entry_open and self.entry.get_visible() and not self.entry.get_text().strip():
            self.entry_timer = GLib.timeout_add(120_000, self.entry_timeout)

    def preview_route(self, text):
        self.route_timer = 0
        # No plan, tools, or execution flag; discard results after any edit/submit.
        address = self.address
        self.route_last = time.monotonic()
        def work():
            try:
                result = home_assistant.request(address, "/partial", {"text": text}, 3)
            except (OSError, ValueError, home_assistant.AssistantError):
                return
            def apply():
                if not self.busy and self.entry.get_text().strip() == text:
                    self.speculative_route = result["routing"]
                return GLib.SOURCE_REMOVE
            GLib.idle_add(apply)
        threading.Thread(target=work, daemon=True).start()
        return GLib.SOURCE_REMOVE

    def entry_timeout(self):
        self.entry_timer = 0
        root = self.layer.get_root()
        focus = root.get_focus() if root else None
        if focus is not None and (focus == self.entry or focus.is_ancestor(self.entry)):
            self.entry_timer = GLib.timeout_add(120_000, self.entry_timeout)
            return GLib.SOURCE_REMOVE
        return self.expire_entry()

    def expire_entry(self, restore_focus=True):
        self.cancel_entry_timer()
        if not self.entry.get_text().strip():
            root = self.layer.get_root()
            focus = root.get_focus() if root else None
            focused = focus is not None and (focus == self.entry or focus.is_ancestor(self.entry))
            self.entry_requested = False
            self.sync_entry()
            if restore_focus and focused and self.layer.get_visible() and self.layer.get_sensitive():
                self.layer.grab_focus()
            self.ensure_wake()
        return GLib.SOURCE_REMOVE

    def entry_left(self, *_):
        # Choosing a model or pasting via the context menu must keep the draft open.
        self.entry_changed()

    def show_entry(self, *_):
        self.follow_up = False
        self.waiting_for_quiet = None
        # An explicit click switches a listening card to typing. sync_entry()
        # deliberately hides the editor during voice capture; without this
        # handover a successfully delivered pointer click appears to do nothing.
        if (self.voice or self.voice_state) and not self.dictating and not self.question and not self.busy:
            self.stop_voice()
            self.wake_session = False
        self.entry_requested = True
        self.entry_focus_requested = True
        self.sync_entry()
        if self.entry_open:
            self.focus_entry()
            self.entry_changed()

    def sync_entry(self):
        editable = bool(self.question) or self.state in ("idle", "done", "rejected", "cancelled", "error") or (
            self.state == "thinking" and not self.voice_state)
        wanted = self.entry_requested or bool(self.question) or bool(self.entry.get_text().strip())
        visible = (editable or self.dictating) and not self.target and (wanted or self.dictating) and (
            self.entry_requested or self.dictating or bool(self.entry.get_text().strip()) or not self.voice_state)
        self.entry_open = visible
        if not visible:
            self.cancel_entry_timer()
        self.entry.set_can_target(visible)
        self.entry.set_can_focus(visible)
        if hasattr(self, "composer"):
            moving = animations(self.layer)
            self.composer.set_transition_duration(140 if moving else 0)
            self.composer.set_visible(visible)          # hidden it would still keep its place in the shape
            self.entry.set_visible(visible)
            self.composer.set_reveal_child(visible)
            self.refit()
        else:
            self.entry.set_visible(visible)

    def composer_settled(self, *_):
        # The first click may open a previously unmapped entry. Retry its GTK
        # focus after the reveal allocation; mapping the overlay never does so.
        if self.entry_focus_requested and self.entry_requested and self.entry_open and self.composer.get_child_revealed():
            self.entry_focus_requested = False
            self.focus_entry()
        if not self.composer.get_reveal_child() and not self.composer.get_child_revealed():
            self.entry.set_visible(False)
        self.fit_overlay()

    def card_clicked(self, gesture, _count, x, y):
        surface = gesture.get_widget()
        target = surface.pick(x, y, Gtk.PickFlags.DEFAULT)
        while target is not None and target is not surface:
            if isinstance(target, (Gtk.Button, Gtk.Entry, Gtk.MenuButton, Gtk.CheckButton)):
                return
            target = target.get_parent()
        if self.phase in ("done", "speaking") and self.short_answer:
            self.expanded = True                    # what was done, copy, put back
            self.schedule_dismiss(60)
            self.render()
            return
        self.show_entry()

    def motion_changed(self, *_):
        self.sync_motion()
        self.sync_rest()
        self.sync_entry()
        if self.leaving and not animations(self.layer):
            self.bubble_gone()
        if self.layer.clock_id is not None and not animations(self.layer):
            finish = self.layer.finished
            self.layer.settle(self.layer.target)
            if finish:
                finish()

    def open(self, source=None, *, reminder=""):
        self.reminder = reminder
        if not self.busy and not self.hidden:     # a temporary card does not renew consent to listen
            self.closed = False
        if self.overlay_window is not None:
            if not self.holding and not self.overlay_window.get_visible():
                # Sway gives the keyboard to every interactive surface that appears. A card that opens by itself (its name was
                # called, dictation into a window, an answer) must not take it from the program the user is typing in.
                self.overlay_shell.set_keyboard_mode(self.overlay_window, self.overlay_shell.KeyboardMode.NONE)
                GLib.timeout_add(250, self.allow_keyboard)
            self.overlay_window.set_visible(not self.suppressed)
        self.schedule_dismiss()
        if source is not None:
            self.entry_requested = True
        self.waited = 0
        if self.layer.get_visible():
            self.leaving = None
            self.sync_rest()
            self.render()
            self.focus_card()
            if self.entry_requested:
                self.entry_changed()
            return
        self.trigger.set_opacity(0)
        self.trigger.set_can_target(False)
        self.trigger.set_can_focus(False)
        self.layer.set_visible(True)
        self.layer.settle(1)
        self.leaving = None
        self.render()
        self.sync_rest()
        self.schedule_dismiss()
        if self.entry_requested:
            self.entry_changed()

    def close(self):
        self.release_keyboard()
        self.closed, self.follow_up = True, False
        if self.waiting_for_quiet or (self.voice and (self.context_hidden or not self.voice.wake or self.voice_state)):
            self.stop_voice()
        self.talking, self.suppressed = False, self.context_hidden
        self.wake_session = False
        self.notice = self.reminder = ""
        self.cancel_dismiss()
        self.cancel_entry_timer()
        self.entry_requested = False
        self.sync_entry()
        if (self.get_visible() and self.layer.get_mapped()
                and animations(self.layer)):
            if self.leaving is None:
                self.leaving = self.hide_card
                self.sync_rest()
                self.panel.leave()
            return
        self.hide_card()

    def hide_card(self):
        self.leaving = None
        self.panel.reset()
        self.layer.settle(0)
        self.layer.set_visible(False)
        self.beside(False)
        self.layer.set_sensitive(True)
        self.sync_privacy()
        if hasattr(self, "trigger"):
            self.trigger.set_opacity(1)
            self.trigger.set_can_target(True)
            self.trigger.set_can_focus(True)
        if self.overlay_window is not None:
            self.overlay_window.set_visible(False)
        elif self.top.get_mapped():
            self.top.grab_focus()
        if self.get_visible():
            self.ensure_wake()

    def draw_dot(self, area, ctx, width, height):
        ctx.translate(width / 2, height / 2)
        # Permanent privacy indicator, including when animations are disabled.
        ctx.arc(15, -14, 4, 0, 6.284)
        if self.voice:
            ctx.set_source_rgb(*((.25, .94, .72) if self.mic_label.startswith("Dinleme")
                                 else (1, .7, .2)))
            ctx.fill()
        else:
            ctx.set_line_width(1.5)
            ctx.set_source_rgba(.75, .81, .88, .85)
            ctx.stroke()
        self.face.draw(ctx, 11 * (1 - .06 * area.press + .04 * area.hover), arcs=False)

    def draw_mini(self, area, ctx, width, height):
        ctx.translate(width / 2, height / 2)
        Isik().draw(ctx, min(width, height) * .30, arcs=False)

    def draw_meter(self, area, ctx, width, height):
        """The state at a glance: five bars in its colour. They follow the voice, work, or wait calmly; when it is done they become a tick."""
        state = state_of(self.phase)
        ctx.translate(width / 2, height / 2)
        ctx.set_source_rgb(*COLORS[state])
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        if state in ("done", "error"):
            grown = 1 if not animations(area) else min(1, self.face.since / .30)
            grown = 1 - (1 - grown) ** 3
            ctx.set_line_join(cairo.LINE_JOIN_ROUND)
            ctx.set_line_width(2.8)
            strokes = (((-6, .5), (-1.8, 4.8), (6.5, -4.6)),) if state == "done" else (((-4.5, -4.5), (4.5, 4.5)), ((4.5, -4.5), (-4.5, 4.5)))
            for points in strokes:                      # it is written, it does not appear
                parts = [math.dist(a, b) for a, b in zip(points, points[1:])]
                left = sum(parts) * grown
                ctx.move_to(*points[0])
                for a, b, length in zip(points, points[1:], parts):
                    if left <= 0:
                        break
                    share = min(1, left / length)
                    ctx.line_to(a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share)
                    left -= length
            ctx.stroke()
            return
        voice = max(0, self.face.voice.value)
        ctx.set_line_width(3)
        for n in range(-2, 3):
            beat = self.seconds * {"waiting": 1.8, "listening": 9, "speaking": 9}.get(state, 5.5) - n * (.7 if state == "waiting" else 1.2)
            swing = (1 + math.sin(beat)) / 2 if animations(area) else .5
            lift = (.4 + 9 * voice) if state in ("listening", "speaking") else 2.6 if state == "waiting" else 5.5
            tall = .5 + lift * (.35 + .65 * swing) * (1 - .16 * abs(n))
            ctx.move_to(n * 5.6, -tall)
            ctx.line_to(n * 5.6, tall)
        ctx.stroke()

    def draw(self, area, ctx, width, height):
        ctx.translate(width / 2, height / 2)
        self.face.draw(ctx, 12.4 * (1 - .06 * area.press + .04 * area.hover))

    def stop_motion(self, *_):
        if self.tick_id:
            self.panel.remove_tick_callback(self.tick_id)
            self.tick_id = 0

    def sync_motion(self, *_):
        self.stop_motion()
        if self.layer.get_mapped() and animations(self.layer):
            self.last_tick = 0
            self.tick_id = self.panel.add_tick_callback(self.tick)

    def tick(self, _area, clock):
        now = clock.get_frame_time()
        if self.last_tick and now - self.last_tick < 30_000:
            return GLib.SOURCE_CONTINUE
        dt = max(0, (now - self.last_tick) / 1_000_000) if self.last_tick else 0
        self.last_tick = now
        self.seconds += dt
        self.display_level += (self.level - self.display_level) * min(1, dt / .09)
        if self.fresh < 1:
            self.fresh = min(1, self.fresh + dt / .22)
            self.write_line()
        if self.meter.get_visible() and not (self.phase in ("done", "error") and self.face.since > .6):
            self.meter.queue_draw()
        elif self.fresh >= 1 and self.level <= .01:
            self.tick_id = 0                        # nothing moves here; the next change of state starts it again
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def key_pressed(self, key, modifiers=0):
        if self.hidden and not self.card_open:
            return False               # a Home keystroke must never choose a hidden answer
        if key == Gdk.KEY_Escape:
            return self.escape()
        blocked = modifiers & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                               | Gdk.ModifierType.SUPER_MASK)
        if blocked:
            return False
        if self.state == "unsure" and Gdk.KEY_1 <= key <= Gdk.KEY_3:
            index = key - Gdk.KEY_1
            if index < len(self.buttons) and (not self.reply or index < len(self.reply["alternatives"])):
                self.buttons[index].emit("clicked")
            return True
        if self.buttons and self.entry_open and self.state not in ("confirm", "unsure"):
            focus = self.layer.get_root().get_focus()
            if focus and (focus == self.entry or focus.is_ancestor(self.entry)):
                return False
        if self.buttons and key in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Left, Gdk.KEY_Right):
            step = 1 if key in (Gdk.KEY_Down, Gdk.KEY_Right) else -1
            current = next((i for i, button in enumerate(self.buttons) if button.has_focus()), 0)
            self.buttons[(current + step) % len(self.buttons)].grab_focus()
            return True
        if self.state not in ("confirm", "unsure", "speaking", "offline") and self.voice_state in (None, "listening"):
            char = Gdk.keyval_to_unicode(key)
            printable = isinstance(char, int) and char and chr(char).isprintable()
            if printable and self.entry_open:
                focus = self.layer.get_root().get_focus()
                if not (focus and (focus == self.entry or focus.is_ancestor(self.entry))):
                    # The box is still sliding open and has no focus yet: keep what is typed meanwhile.
                    self.entry.set_text(self.entry.get_text() + chr(char))
                    self.entry.set_position(-1)
                    return True
            if printable and not self.entry_open:
                self.open()
                self.show_entry()
                if not self.entry_open:
                    return False
                self.entry.set_text(chr(char))
                self.entry.set_position(-1)
                return True
        return False

    def check_once(self, *_):
        if (self.address is not None and not self.busy and not self.retry_timer and (not self.checked or self.offline)
                and not self.waiting_for_quiet and self.playback is None and not self.pending()
                and not self.voice_state and not (self.voice and not self.voice.wake)):
            self.checked = True
            self.start("/health")

    def cancel_retry(self):
        if self.retry_timer:
            GLib.source_remove(self.retry_timer)
            self.retry_timer = 0

    def retry(self):
        self.retry_timer = 0
        self.check_once()
        return GLib.SOURCE_REMOVE

    def schedule_retry(self):
        if isinstance(self.address, home_assistant.Endpoint) and self.get_visible() and not self.retry_timer:
            self.retry_seconds = self.retry_delay
            self.retry_timer = GLib.timeout_add(self.retry_seconds * 1000, self.retry)
            self.retry_delay = min(60, self.retry_delay * 2)

    def clear_pending(self):
        self.cancel_question()
        self.progress = None
        if self.running:
            self.running.set()
            self.running = None
        self.health = False
        self.generation += 1
        self.stop_deadline()
        self.busy = False
        self.reply = self.command = None

    def stop_deadline(self):
        if self.deadline:
            GLib.source_remove(self.deadline)
            self.deadline = 0

    def clear_history(self):
        self.stop_voice()
        self.clear_pending()
        self.history.clear()
        self.entry.set_text("")
        self.render()
        if self.offline:
            self.schedule_retry()
        self.end_wake()

    def pending(self):
        return self.reply and self.reply["status"] in ("confirm", "unsure")

    def stop(self):
        if self.playback is not None or (self.question and self.question_audio is None):
            home_assistant.voice_service({"op": "sus"})
        if self.playback is not None:
            self.playback = None
            self.stop_voice()
            self.render()
            self.ensure_wake()
            return
        self.stop_voice()
        self.clear_pending()
        self.finish(dict(status="cancelled", message="Durduruldu. Başlamış işlemler geri alınmadı."))

    def submit(self, *_):
        text = self.entry.get_text().strip()
        if self.question and text.casefold().rstrip(".!?") != "dur":
            self.answer_question(text)
            return
        if text.casefold().rstrip(".!?") == "dur":
            self.entry.set_text("")
            self.stop()
            return
        if home_assistant.ending(text):
            self.entry.set_text("")
            self.farewell()
            return
        if text and self.busy and not self.health:
            self.entry.set_text("")
            self.steer(text)
            return
        if text and self.health and not self.offline:
            self.clear_pending()
        if text and not self.busy and not self.offline and not self.pending():
            self.command, self.notice = text, ""
            self.entry_requested = False
            self.reply = None
            self.entry.set_text("")
            self.start("/ask", {"text": text, **({"model": self.selected_model} if self.selected_model != "auto" else {})})

    def decide(self, path, **decision):
        status = {"/confirm": "confirm", "/choose": "unsure"}[path]
        if self.busy or not self.reply or self.reply["status"] != status:
            return
        if path == "/confirm" and (set(decision) != {"approve"} or type(decision["approve"]) is not bool):
            return
        if path == "/choose" and (set(decision) != {"tool"} or decision["tool"] not in {
            item["tool"] for item in self.reply["alternatives"]
        }):
            return
        self.start(path, {"id": self.reply["id"], **decision})

    def rewrite(self):
        text = self.command
        self.finish({"status": "cancelled", "message": "Seçim iptal edildi."})
        self.entry_requested = True
        self.entry.set_text(text or "")
        self.reset()

    def escape(self):
        if self.dictating:
            self.end_dictation("Kayıt iptal edildi." if self.partial else "")
            return True
        if self.question or self.playback is not None:
            self.stop()
            return True
        if self.waiting_for_quiet or self.voice_state or (self.voice and not self.voice.wake):
            self.stop_voice()
            self.end_wake()
            return True
        if self.busy and not self.health:
            self.stop()
            return True
        if self.offline or self.busy:
            self.close()
            return True
        if self.pending() and self.reply["status"] == "confirm":
            self.decide("/confirm", approve=False)
        elif self.pending():
            self.finish({"status": "cancelled", "message": "Seçim iptal edildi."})
        elif self.entry_requested and self.entry.get_text().strip():
            self.entry.set_text("")
            self.entry_requested = False
            self.cancel_entry_timer()
            self.sync_entry()
            self.layer.grab_focus()
            self.ensure_wake()
        else:
            self.reply = None
            self.close()
        return True

    def start(self, path, payload=None, *, client=None):
        if self.busy or self.address is None:
            return
        agent = path == "/ask" and self.executing() and self.address.agent is True
        self.waiting_for_quiet = self.playback = None
        if self.voice and (not self.voice.wake or self.voice_state):
            self.stop_voice()
        self.cancel_retry()
        if path == "/ask":
            self.reminder = ""
            home_assistant.voice_service({"op": "sus"})
        self.busy = True
        self.health = path == "/health"
        if not self.health:
            self.release_keyboard()         # the assistant types and clicks in the user's windows; the keyboard belongs there now
        self.generation += 1
        generation, address = self.generation, self.address
        if client is None and agent and (payload or {}).get("model", "auto") == "auto":
            client = home_assistant.local_client()
        local = client is not None
        timeout = (home_assistant.LOCAL_TIMEOUT if local else home_eller.HANDS_TIMEOUT if agent and self.address.freefall else
                   home_eller.TIMEOUT if agent else TIMEOUT)
        cancel = self.running = threading.Event() if agent else None
        self.progress = "Düşünüyor…" if agent else None
        self.trail, self.running_step = [], None
        self.by_voice = (payload or {}).get("source") in ("heard", "heard_loud")
        self.waiting = self.told = ""
        self.render()

        def show(text):
            if generation == self.generation:
                kind = getattr(text, "kind", "")
                if kind and self.running_step:          # a new step begins only after the one before it worked
                    self.trail.append((self.running_step, kind == "adim" or text.worked is True))
                    self.running_step = None
                if kind == "son":
                    if not self.waiting:
                        self.progress = "Düşünüyor…"
                    self.render()
                    return GLib.SOURCE_REMOVE
                if kind == "adim" and not text.startswith("Değişiklik bekleniyor"):
                    self.running_step = str(text)
                if text.startswith("Değişiklik bekleniyor"):
                    self.waiting = self.told or "Ekranda bir şey değişmesini bekliyorum."
                else:
                    self.waiting, self.told = "", text
                self.progress = text
                self.beside(True)
                self.render()
            return GLib.SOURCE_REMOVE

        def desktop(target):
            if self.on_desktop:
                GLib.idle_add(self.on_desktop, target)

        def show_approval():
            if generation == self.generation and self.hidden and not self.card_open:
                self.open()
            return GLib.SOURCE_REMOVE

        def confirm(kind, detail, cancelled):
            if generation != self.generation or cancelled.is_set():
                return False
            if self.by_voice and not self.suppressed:
                return self.confirm_aloud(detail, cancelled)
            GLib.idle_add(show_approval)
            return home_freefall.confirm_dialog(kind, {k: v for k, v in detail.items() if k != "soru"}, cancelled, self.address.freefall)

        def dispatch():
            try:
                request_payload = dict(payload or {}, desktop=current_desktop()) if path == "/ask" else payload
                if isinstance(address, home_assistant.Endpoint):
                    reply = home_assistant.request(address, path, request_payload, timeout, cancel=cancel, client=client,
                                                   progress=lambda s: GLib.idle_add(show, s), desktop=desktop,
                                                   confirm=confirm, ask_user=self.ask_user)
                    if path != "/health" and not isinstance(reply, home_eller.LocalResult):
                        validate_reply(reply, path, payload)
                else:
                    reply = AgentClient(address).request(path, request_payload)
                offline = False
            except home_assistant.AssistantError as error:
                reply = {"status": "error", "message": str(error)}
                offline = True
            except TimeoutError:
                reply = {"status": "error", "message": "Ajan servisi zamanında yanıt vermedi."}
                offline = True
            except ConnectionAbortedError:
                reply = {"status": "cancelled", "message": "Durduruldu. Başlamış işlemler geri alınmadı."}
                offline = False
            except OSError:
                reply = {"status": "error", "message": "Ajan servisine ulaşılamadı."}
                offline = True
            except (ValueError, RecursionError, http.client.HTTPException):
                reply = {"status": "error", "message": "Ajan servisinden geçerli bir yanıt alınamadı."}
                offline = True
            GLib.idle_add(self.received, generation, path, reply, offline)

        def expired():
            self.deadline = 0
            return self.received(generation, path, {
                "status": "error", "message": "Ajan servisi zamanında yanıt vermedi.",
            }, True)

        self.deadline = GLib.timeout_add(timeout * 1000, expired)
        threading.Thread(target=dispatch, daemon=True).start()
        if not self.health:
            self.ensure_wake()              # "Hey Jarvis, dur" has to reach it while it works

    def received(self, generation, path, reply, offline):
        if generation != self.generation:
            return GLib.SOURCE_REMOVE
        self.cancel_question()
        self.generation += 1
        self.stop_deadline()
        self.busy = self.health = False
        if self.running:
            self.running.set()
            self.running = None
        self.progress = None
        # The old server being away does not stop the assistant that lives here; only hearing needs that server.
        self.offline = offline and not (path == "/health" and self.executing() and self.address.agent
                                        and home_assistant.local_client() is not None)
        if path == "/health" and offline and not self.offline:
            reply = {"ok": True}
        if self.offline:
            self.schedule_retry()
        else:
            self.retry_delay = 1
        if path == "/health":
            if hasattr(self, "api_button"):
                self.api_available = reply.get("api_configured") is True
                self.api_button.set_sensitive(self.api_available)
                self.api_button.set_label(self.model_labels["t4"] + ("" if self.api_available else " · yapılandırılmadı"))
                if self.selected_model == "t4" and not self.api_available:
                    self.select_model("auto")
            self.reply = None if reply.get("ok") else reply
            self.render()
        else:
            if (path == "/confirm" and reply["status"] == "done" and reply.get("exec") == "client"
                    and isinstance(self.address, home_assistant.Endpoint)
                    and (not self.reply or self.reply.get("status") != "confirm"
                         or self.reply["id"] != reply["id"]
                         or json.dumps(self.reply["plan"], sort_keys=True) != json.dumps(reply.get("plan"), sort_keys=True))):
                reply = dict(status="rejected", message="Onaylanan plan değişti. İşlem yapılmadı.")
            if path in ("/confirm", "/choose") and reply["status"] == "error" and self.reply:
                reply = self.reply | reply | {"result": None}
            self.accept(reply)
        self.ensure_wake()
        return GLib.SOURCE_REMOVE

    def accept(self, reply):
        if isinstance(reply, home_eller.LocalResult):
            if reply.get("bye"):
                self.farewell("model veda anladı")
                return
            self.finish(reply)
            if self.on_levels:
                self.on_levels()
            return
        if (isinstance(self.address, home_assistant.Endpoint) and not self.executing()
                and reply.get("exec") == "client" and reply["status"] in ("done", "confirm")):
            steps = [action_name(p["tool"]) + (" · " + ", ".join(str(v) for v in p["args"].values())
                                               if p["args"] else "") for p in reply["plan"]]
            self.finish(dict(status="done", message="Önizleme · İşlem yapılmadı.", result=" → ".join(steps)))
            return
        # Harmless "confirm" cards run as before; risky ones wait for the user's button (/confirm).
        if (not self.executing() or reply["status"] not in ("done", "confirm")
                or (reply["status"] == "confirm" and home_assistant.risky(reply))):
            self.finish(reply)
            return
        if reply.get("exec") != "client":
            self.finish(dict(status="rejected", message="Sunucu laptop planını desteklemiyor."))
            return
        if reply["id"] in self.consumed:
            self.finish(dict(status="rejected", message="Bu plan zaten işlendi."))
            return
        self.consumed.append(reply["id"])
        self.busy = True
        self.generation += 1
        generation, address = self.generation, self.address
        cancel = self.running = threading.Event()
        self.reply = None
        self.render()

        def completed(local):
            if generation == self.generation:
                self.stop_deadline()
                self.generation += 1
                self.busy = False
                self.running = None
                self.finish(local)
                if self.on_levels and any(p["tool"] in ("parlaklik_ayarla", "geri_al") for p in reply["plan"]):
                    self.on_levels()
            return GLib.SOURCE_REMOVE

        def expired():
            self.deadline = 0
            cancel.set()
            return completed(dict(status="error", message="Yerel işlem zaman aşımına uğradı."))

        def desktop(target):
            if self.on_desktop:
                GLib.idle_add(self.on_desktop, target)

        def work():
            try:
                local, rows = home_assistant.execute_plan(reply, cancel, desktop)
            except Exception:
                local, rows = dict(status="error", message="Yerel işlem tamamlanamadı."), []
            GLib.idle_add(completed, local)
            if rows and reply.get("report") == 1:
                try:
                    home_assistant.request(address, "/tool_result", {"id": reply["id"], "steps": rows}, 3)
                except (home_assistant.AssistantError, OSError, ValueError, RecursionError):
                    pass  # Lost receipt never retries an action or hides its local result.

        self.deadline = GLib.timeout_add((home_tools.PLAN_SECONDS + 1) * 1000, expired)
        threading.Thread(target=work, daemon=True).start()

    def finish(self, reply):
        self.reminder = ""
        self.reply, self.expanded = reply, False
        if self.command is not None:
            record = (self.command, reply)
            if self.history and self.history[0][1]["status"] in ("confirm", "unsure"):
                self.history[0] = record
            else:
                self.history.appendleft(record)
            if not self.pending():
                self.command = None
        if not self.card_open and (self.hidden or self.pending()) and reply["status"] != "cancelled":
            self.open()
        else:
            self.render()
        if self.dictating:              # the user is dictating into the user's own window: the answer is shown, the microphone stays the user's
            return
        if reply.get("speak") and not self.pending():
            self.wake_session = False
            self.converse(reply["speak"])
            return
        self.end_wake()
        if not self.pending():
            # Four seconds are enough for "Ses %40", not for an answer.
            size = len(reply.get("result") or reply.get("message") or "")
            self.schedule_dismiss(12 if reply.get("undo") else 5 if size < 60 else min(180, 20 + size // 12))

    def converse(self, text):
        """A spoken request gets a spoken answer, and then the microphone opens once more for what comes next."""
        generation = self.generation
        self.stop_voice()              # it must not hear itself
        ticket = self.playback = object()
        self.follow_up = not self.closed and not self.suppressed
        self.schedule_dismiss(180)
        home_assistant.voice_service({"op": "soyle", "metin": text, "bekle": True, "duyulsun": True},
                                     lambda ok: GLib.idle_add(self.listen_again, ticket, generation, ok))
        if self.wake_enabled and isinstance(self.address, home_assistant.Endpoint) and not self.suppressed:
            self.open_wake()
        self.render()

    def listen_again(self, ticket, generation, ok):
        if self.playback is not ticket:
            return GLib.SOURCE_REMOVE
        self.playback = None
        if not ok and generation == self.generation and self.reply and self.reply.get("speak"):
            self.reply["voice_error"] = "Sesli yanıtın oynatıldığı doğrulanamadı. Mikrofon açılmadı."
            self.render()
        if self.voice and self.voice.wake and not self.voice_state:
            self.stop_voice_only()
        if (not ok or not self.follow_up or generation != self.generation or self.busy or self.voice or self.offline or self.pending() or self.question
                or self.entry_requested or self.entry.get_text() or self.suppressed or not self.layer.get_visible()):
            if ok:
                self.ensure_wake()
            return GLib.SOURCE_REMOVE
        self.start_voice(wake=False)
        # Asked something, the user needs a moment. Otherwise it has said its piece and goes.
        self.close_when_silent(7000 if str((self.reply or {}).get("speak") or "").rstrip().endswith("?") else 4000)
        return GLib.SOURCE_REMOVE

    def close_when_silent(self, delay, message=""):
        """Nobody spoke: close the microphone again. A sentence that has begun is left alone, but not for ever."""
        self.loud = 0
        stream, rounds = self.voice, [0]

        def silence():
            if not stream or self.voice is not stream or self.voice_state == "thinking":
                return GLib.SOURCE_REMOVE
            if self.pending() or self.busy or self.question:
                self.stop_voice()
                return GLib.SOURCE_REMOVE
            rounds[0] += 1
            if self.loud >= .12 and rounds[0] < (6 if self.command else 2):      # loud but no words: a film, a fan, somebody else
                self.loud = 0                               # still talking; look again later
                return GLib.SOURCE_CONTINUE
            self.stop_voice()
            self.ensure_wake()
            home_assistant.diary("kapandi", neden="sessizlik")
            if message:
                self.finish(dict(status="cancelled", message=message))
            self.schedule_dismiss(4)
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(delay, silence)

    def reset(self):
        self.follow_up = False
        self.reply = None
        self.render()

    def caption(self, text, style="agent-sub"):
        if text:
            item = Gtk.Label(label=text, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                             xalign=0,
                             max_width_chars=48, halign=Gtk.Align.START)
            item.add_css_class(style)
            self.feedback.append(item)

    def button(self, title, callback, style="primary"):
        button = Gtk.Button(label=title)
        button.add_css_class(style)
        reply = self.reply
        button.connect("clicked", lambda _: callback() if self.reply is reply else None)
        self.actions.append(button)
        self.buttons.append(button)
        return button

    def focus_card(self):
        if self.overlay_window is not None and not self.overlay_window.is_active():
            return
        if self.entry_open:
            return self.focus_entry()
        focus = self.buttons[0] if self.buttons and self.actions.get_visible() else self.layer
        focus.grab_focus()

    def find_phase(self):
        capture = self.voice and not self.voice.wake
        if self.question:
            return "question"
        if self.dictating:
            return "transcribing" if self.finishing else "listening" if self.hearing else "connecting"
        if self.busy and not self.health:
            if capture or self.called:              # the user speaks while it works: that has to be seen
                return "listening" if self.hearing else "connecting"
            if self.waiting:
                return "waiting"
            return "thinking" if (self.progress or "Düşünüyor…").startswith("Düşünüyor") else "working"
        if self.voice_state:
            return {"thinking": "transcribing"}.get(self.voice_state, self.voice_state)
        if self.waiting_for_quiet or capture:
            return "listening" if capture and self.hearing else "connecting"
        if self.playback is not None:
            return "speaking"
        if self.offline:
            return "offline"
        status = (self.reply or {}).get("status")
        return status if status in PHASES else "ready"

    def show_phase(self):
        """Title, second line, clock, meter and sound follow one state; nothing else may set them."""
        old, phase = self.phase, self.find_phase()
        self.phase = phase
        if phase != old:
            home_assistant.diary("durum", eski=old, yeni=phase)
            home_voice.around("S", phase == "speaking" or self.playback is not None)
            print(f"panel: {old} → {phase}", flush=True)      # states only, never words: the journal shows where a talk got stuck
            busy = ("listening", "transcribing", "thinking", "working")
            if phase == "listening" and old != "question" and not (self.dictating and self.written):
                chime("basla")
                self.since = time.monotonic()
            elif old == "listening" and phase != "connecting":
                chime("dur")
            elif phase == "error":
                chime("hata")
            elif phase == "waiting":
                chime("birlikte")
            elif phase == "done" and not (self.reply or {}).get("speak"):
                chime("bitti")
            if phase in busy and old not in busy:
                self.since = time.monotonic()
            if phase == "done":
                self.panel.light(COLORS["done"])
            elif phase in ("error", "rejected"):
                self.panel.light(COLORS["error"])
            elif phase in ("waiting", "question", "confirm") and hasattr(self, "panel"):
                self.panel.light(COLORS["waiting"])
        for name in PHASES:
            self.layer.remove_css_class("phase-" + name)
        self.layer.add_css_class("phase-" + phase)
        if not hasattr(self, "line"):
            return
        self.face.feel("waiting" if phase == "ready" and self.together else phase)
        busy = self.busy and not self.health
        words = (self.partial or ("" if busy else self.command) or "").strip() if phase in ("listening", "transcribing") else ""
        reply = self.reply or {}
        plain = {"connecting": "Bir saniye", "listening": f"{self.target['ad']} içine yazıyorum" if self.target else "Dinliyorum", "transcribing": "Yazıya çeviriyorum",
                 "thinking": "Düşünüyorum", "working": (self.progress or "Çalışıyorum").strip(), "waiting": self.waiting,
                 "speaking": self.short_answer or "Konuşuyorum", "done": self.short_answer, "ready": self.notice}.get(phase, "" if self.scroll.get_visible() else self.notice or PHASES[phase])
        self.say(words or self.reminder or plain, live=bool(words), quiet=not words and phase in ("connecting", "listening", "transcribing", "thinking"))
        # It used to go away when it had heard enough and one felt that nothing had happened. It stays until the work is done.
        self.show_trail(busy and phase in ("thinking", "working", "question") or busy and self.called)
        nothing = phase in ("ready", "cancelled") and not self.line_text
        alone = nothing and not self.entry_open and not self.scroll.get_visible()
        self.header.set_visible(bool(self.line_text))
        inner = self.panel.inner
        for name, on in (("write", self.entry_open and not self.busy), ("full", self.scroll.get_visible() or self.entry_open and self.header.get_visible())):
            (inner.add_css_class if on else inner.remove_css_class)("agent-" + name)
        self.bubble(not alone)
        self.meter.set_visible(phase not in ("ready", "question", "confirm", "unsure", "offline", "cancelled") and self.header.get_visible())
        self.meter.queue_draw()
        if hasattr(self, "resting"):
            self.resting.wake()
        self.halt.set_visible((busy or phase in ("listening", "speaking", "connecting")) and not self.question and not self.dictating)
        self.show_clock()
        shape = ("working" if phase == "thinking" else phase, self.scroll.get_visible(), self.entry_open, alone)
        if shape != self.shape:
            old, self.shape = self.shape, shape
            if not alone and not (old and old[3]):      # it leaves with its words still in it
                self.panel.turn()
            self.refit()
        self.dictate_mic.set_icon_name("media-playback-stop-symbolic" if self.dictating else "audio-input-microphone-symbolic")
        self.dictate_mic.set_tooltip_text("Kaydı bitir" if self.dictating else "Dikte: konuş, yazıya çevireyim")
        self.dictate_mic.set_sensitive(not self.finishing)

    shape, fit_pending = None, 0
    line_text = ""          # the one line, as plain words
    line_live = line_quiet = False
    line_tail, fresh = 0, 1.0
    expanded = False        # a short answer was clicked: show all that belongs to it

    def bubble(self, on):
        """Out of the assistant when there is something to say or to write, back into it when there is not."""
        if self.overlay_window is None or not self.card_open:
            return
        if on:
            if not self.overlay_window.get_visible():
                if not self.holding:
                    self.overlay_shell.set_keyboard_mode(self.overlay_window, self.overlay_shell.KeyboardMode.NONE)
                    GLib.timeout_add(250, self.allow_keyboard)
                self.overlay_window.set_visible(not self.suppressed)
            self.panel.come()
        else:
            self.panel.leave()

    def bubble_gone(self):
        if self.overlay_window is not None:
            self.overlay_window.set_visible(False)
        if self.leaving:
            done, self.leaving = self.leaving, None
            done()

    leaving = None

    def say(self, text, live=False, quiet=False):
        """The one line. Words that are being heard come in one by one, the newest softly."""
        text = " ".join((text or "").split())
        if (text, live, quiet) == (self.line_text, self.line_live, self.line_quiet):
            return
        same = 0
        if live and self.line_live:
            for a, b in zip(text, self.line_text):
                if a != b:
                    break
                same += 1
        self.line_text, self.line_live, self.line_quiet = text, live, quiet
        self.line_tail = len(text) - same if live else 0
        self.fresh = .15 if live and self.line_tail and animations(self.layer) else 1.0
        long = len(text) > 46
        self.line.set_wrap(long)
        self.line.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.line.set_lines(3)
        self.line.set_ellipsize(Pango.EllipsizeMode.START if live else Pango.EllipsizeMode.END)
        self.line.set_max_width_chars(46)
        self.line.set_width_chars(min(46, len(text)) if long else -1)
        self.write_line()
        self.refit()

    def refit(self):
        """The window follows what is in it (a layer surface keeps its size until it is told another)."""
        if not self.fit_pending:
            self.fit_pending = GLib.idle_add(self.fit_overlay)

    def write_line(self):
        if self.line_live:
            self.line.set_markup(heard_markup(self.line_text, self.fresh, self.line_tail))
        else:
            self.line.set_markup(f'<span foreground="{"#9c9da8" if self.line_quiet else "#ffffff"}">{GLib.markup_escape_text(self.line_text)}</span>')

    @property
    def short_answer(self):
        """An answer that fits into the line; the rest of it comes with a click."""
        reply = self.reply or {}
        text = (reply.get("result") or reply.get("message") or "").strip()
        if self.expanded or reply.get("status") != "done" or reply.get("undo") or reply.get("voice_error") or len(text) > 120 or "\n" in text:
            return ""
        return text

    def show_clock(self):
        running = self.phase in ("listening", "transcribing", "thinking", "working")
        seconds = int(time.monotonic() - self.since) if running else 0
        self.clock.set_label(f"{seconds // 60}:{seconds % 60:02d}")
        self.clock.set_visible(running and seconds > 5 and self.phase in ("thinking", "working"))
        if running and not self.clock_timer:
            def tick():
                self.clock_timer = 0
                self.show_clock()
                return GLib.SOURCE_REMOVE
            self.clock_timer = GLib.timeout_add(500, tick)

    def render(self):
        reply = self.reply or {}
        self.state = ("offline" if self.offline else "listening" if self.question else "thinking" if self.busy
                      else reply["status"] if self.follow_up and reply else self.voice_state or reply.get("status", "idle"))
        state = self.state
        for name in ("idle", "listening", "thinking", "speaking", "done", "offline",
                     "confirm", "unsure", "error", "cancelled", "rejected", "escalate"):
            self.layer.remove_css_class("agent-" + name)
        self.layer.add_css_class("agent-" + state)
        if self.voice:
            self.layer.add_css_class("voice-enabled")
        else:
            self.layer.remove_css_class("voice-enabled")
        self.mic_status(self.mic_label)
        clear(self.feedback)
        clear(self.actions)
        self.buttons = []
        self.actions.set_orientation(Gtk.Orientation.VERTICAL if state == "unsure"
                                     else Gtk.Orientation.HORIZONTAL)
        self.sync_entry()
        self.entry.set_placeholder_text("Ekle, değiştir ya da dur yaz" if self.busy and not self.health
                                        else "Ne yapalım?")
        active = state in ("listening", "thinking", "speaking")
        command = self.command or (self.history[0][0] if self.history and self.history[0][1] is reply else None)
        if command and not active and state != "idle":
            self.caption(f"“{command}”")
        message = reply.get("message", "")
        result = reply.get("result")
        if self.dictating:
            self.button("İptal", self.escape, "agent-plain")
            if not self.finishing:
                self.button("Kaydı bitir", self.finish_dictation)
        elif state in ("idle", "listening", "speaking", "thinking"):
            pass                                    # stopping is the round button in the line
        elif state == "offline":
            if self.address is None:
                self.caption("Asistan yapılandırılmadı", "agent-title")
                self.caption("Bağlantıyı assistant.toml dosyasında etkinleştirin.")
                self.button("Kapat", self.close)
            else:
                self.caption(message)
                if self.busy:
                    self.caption("Bağlantı yeniden deneniyor.")
                else:
                    if self.retry_timer:
                        self.caption(f"{self.retry_seconds} sn sonra yeniden denenecek.")
                    self.button("Yeniden dene", lambda: self.start("/health"))
        else:
            local = isinstance(self.address, home_assistant.Endpoint)
            preview = local and not self.executing()
            if local and state == "confirm":
                self.caption("Planı önizleyelim mi?" if preview else "Planı uygulayalım mı?", "agent-title")
                for step in reply["plan"]:
                    self.caption(action_name(step["tool"]) + ("\n" + targets(step) if step["args"] else ""),
                                 "agent-target")
                if preview:
                    self.caption("Kuru deneme · İşlem yapılmaz.")
            else:
                body = result or message or STATUSES[state]
                why = isinstance(reply, home_eller.LocalResult) and reply.get("why") or ""
                if state == "done" and local and result and "\n\n1. Ne anladım" in result:
                    self.explanation(result, expanded=True)
                    why = ""
                elif state == "done" and local and isinstance(reply, home_eller.LocalResult) and result and (
                        "\n\n1. " in result or not result.startswith("1. ")):
                    self.answer(result)
                elif len(body) > 160:
                    self.caption(message if result else STATUSES[state], "agent-title")
                    self.caption(body)
                else:
                    self.caption(body, "agent-title")
                if result and message and result != message and len(body) <= 160 and "\n\n1. " not in result and not reply.get("slip"):
                    self.caption(message)
                if isinstance(reply, home_eller.LocalResult) and reply.get("slip") and reply["slip"].strip() != "Araç çağrılmadı" and "\n\n1. Ne anladım" not in (result or ""):
                    self.receipt(reply)
                if why and state != "done":             # after a success nobody asks why; "neden" still answers
                    self.explanation(why)
                if reply.get("voice_error"):
                    self.caption(reply["voice_error"])
            if state == "confirm":
                if not local:
                    target = targets(reply)
                    if not target and reply["tool"] == "dosya_sil":
                        target = "Servis dosya yolu belirtmedi."
                    self.caption(target, "agent-target")
                    if reply["tool"] == "dosya_sil":
                        self.caption("Bu işlem geri alınamaz.")
                self.button("Vazgeç", lambda: self.decide("/confirm", approve=False))
                self.button("Önizle" if preview else "Uygula" if local else action_name(reply["tool"]),
                            lambda: self.decide("/confirm", approve=True),
                            "primary" if preview else "agent-danger")
            elif state == "unsure":
                for i, option in enumerate(reply["alternatives"], 1):
                    tool = option["tool"]
                    row = Gtk.Box(spacing=12)
                    row.append(Gtk.Image(icon_name="go-next-symbolic"))
                    row.append(label(action_name(tool), hexpand=True, wrap=True,
                                     wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=32))
                    if i <= 3:
                        row.append(label(str(i), "agent-sub"))
                    button = self.button("", lambda tool=tool: self.decide("/choose", tool=tool),
                                         "agent-option")
                    button.set_child(row)
                self.button("Yeniden yaz", self.rewrite)
            else:
                self.button("Tamam", self.reset)
        brief = bool(self.short_answer) and not self.busy and not self.question
        self.actions.set_visible(bool(self.buttons) and not brief)
        if hasattr(self, "scroll"):
            self.scroll.set_visible(self.feedback.get_first_child() is not None and not brief)
            self.scroll.get_vadjustment().set_value(0)
        if self.question:
            clear(self.feedback)
            self.caption(self.question[0], "agent-title")
            self.caption(getattr(self, "question_heard", "") or "")
            for choice in self.choices:
                self.button(choice, lambda choice=choice: self.answer_question(choice), "primary" if choice != "Hayır" else "agent-second")
            self.actions.set_visible(bool(self.choices))
            self.scroll.set_visible(True)
            self.entry.set_placeholder_text("Yanıtınızı yazın…")
            self.entry.set_sensitive(True)
        self.show_phase()
        self.sync_motion()
        if not getattr(self, "fit_pending", 0):
            self.fit_pending = GLib.idle_add(self.fit_overlay)
        if self.layer.get_visible() and self.overlay_window is None:
            self.focus_card()
