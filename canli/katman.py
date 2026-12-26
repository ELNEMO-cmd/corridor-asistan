"""What the assistant draws on the screen: its cursor, rings, lines, step cards, and the badge of a shared session.

One transparent layer over everything that never takes a click, and one small badge that does. Drawn only while there is
something to show; otherwise the surface does not exist and costs nothing.
"""
import math
import sys
import threading
import time
from pathlib import Path

import cairo
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk, Gtk4LayerShell as Shell, Pango, PangoCairo  # noqa: E402

PURPLE, WHITE, RED, GREEN, INK = (.74, .53, 1), (1, 1, 1), (1, .42, .42), (.55, .92, .55), (.055, .075, .12)
CSS = """
window.canli { background: transparent; }
.rozet { background: linear-gradient(160deg, rgba(34,24,52,.97), rgba(16,14,28,.98)); border: 1px solid rgba(209,165,255,.45); border-radius: 18px; padding: 6px 8px 6px 13px;
         color: #f0e6ff; font-family: Inter, sans-serif; font-size: 13px; box-shadow: 0 8px 18px rgba(0,0,0,.35); }
.rozet button { background: rgba(230,215,255,.12); border: 0; border-radius: 12px; padding: 3px 11px; min-height: 22px; font-size: 12px; color: #f0e6ff; box-shadow: none; }
.rozet button:hover { background: rgba(230,215,255,.24); }
.rozet .nokta { color: #d1a5ff; font-size: 11px; }
.rozet.duruk .nokta { color: #ffd078; }
.ipucu { color: #ffffff; font-size: 14px; padding: 10px 14px; }
"""


sys.path.append(str(Path(__file__).resolve().parent.parent / "home"))
from home_yuz import COLORS, Isik  # noqa: E402

# The same colours and the same face as on the card: what it feels there it feels here.
MOODS = (("sıra sende", "waiting"), ("bitti", "done"), ("dinliyor", "listening"), ("olmadı", "error"), ("düşünüyor", "thinking"), ("bekliyor", "thinking"))


def spring(t, damping=.55, turns=1.15):
    """0 to 1 with a small overshoot, as a spring settles (the formula of a damped oscillator; the feel after Coucou's MIT springs)."""
    if t >= 1:
        return 1
    return 1 - math.exp(-damping * 7 * t) * math.cos(math.tau * turns * t * math.sqrt(1 - damping ** 2))


def ease(t):
    return 1 - (1 - t) ** 3


class Katman:
    on_end = on_pause = staticmethod(lambda: None)

    def __init__(self):
        style = Gtk.CssProvider()
        style.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = self.layer("corridor-canli", (Shell.Edge.TOP, Shell.Edge.BOTTOM, Shell.Edge.LEFT, Shell.Edge.RIGHT))
        self.area = Gtk.DrawingArea(hexpand=True, vexpand=True, can_target=False)
        self.area.set_draw_func(self.draw)
        self.window.set_child(self.area)
        self.window.connect("map", lambda *_: self.window.get_surface().set_input_region(cairo.Region()))
        self.near, self.spot = [], None
        self.at = None                          # where the cursor stands
        self.face, self.rest_from = Isik(), None
        self.wide, self.tag_at = None, 0        # the tag's width follows its words
        self.staying, self.mood = 0, ""         # staying: a request works on this screen, the cursor stays; mood: what it is doing, beside its name
        self.born, self.homing = None, False    # (when, where) it left the user's pointer; homing: on its way back into it
        self.move = None                        # (from, to, began, seconds, label, click, arrived)
        self.label, self.click_at, self.click_on = "", None, (0, 0)
        self.marks, self.text, self.step, self.marks_at, self.until = [], "", None, 0, 0
        self.fade_from = None
        self.tick = 0
        self.badge()

    def layer(self, name, edges):
        window = Gtk.Window(decorated=False)
        window.add_css_class("canli")
        Shell.init_for_window(window)
        Shell.set_namespace(window, name)
        Shell.set_layer(window, Shell.Layer.OVERLAY)
        for edge in edges:
            Shell.set_anchor(window, edge, True)
        Shell.set_exclusive_zone(window, -1)
        Shell.set_keyboard_mode(window, Shell.KeyboardMode.NONE)
        return window

    # the badge: always there while the assistant can see the screen
    def badge(self):
        self.pill = self.layer("corridor-canli-rozet", (Shell.Edge.TOP, Shell.Edge.RIGHT))
        Shell.set_margin(self.pill, Shell.Edge.TOP, 62)
        Shell.set_margin(self.pill, Shell.Edge.RIGHT, 16)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.box.add_css_class("rozet")
        # What it noticed has a place of its own, away from the session's buttons and the program's toolbar.
        self.note = self.layer("corridor-canli-ipucu", (Shell.Edge.BOTTOM, Shell.Edge.RIGHT))
        Shell.set_margin(self.note, Shell.Edge.BOTTOM, 150)
        Shell.set_margin(self.note, Shell.Edge.RIGHT, 16)
        self.hint = Gtk.Label(xalign=0, wrap=True, width_chars=34, max_width_chars=38)
        self.hint.add_css_class("rozet")
        self.hint.add_css_class("ipucu")
        self.note.set_child(self.hint)
        row = Gtk.Box(spacing=8)
        dot = Gtk.Label(label="●")
        dot.add_css_class("nokta")
        row.append(dot)
        self.told = Gtk.Label(label="", hexpand=True, xalign=0)
        row.append(self.told)
        self.pause = Gtk.Button(label="Duraklat")
        self.pause.connect("clicked", lambda *_: self.on_pause())
        row.append(self.pause)
        end = Gtk.Button(label="Bitir")
        end.connect("clicked", lambda *_: self.on_end())
        row.append(end)
        self.box.append(row)
        self.pill.set_child(self.box)
        self.hint_timer = 0

    def show_session(self, on, paused, private, hint=None):
        self.told.set_label("Ekrana bakmıyorum" if paused else "Özel ekran, bakmıyorum" if private else "Ekranı birlikte görüyoruz")
        self.pause.set_label("Sürdür" if paused else "Duraklat")
        (self.box.add_css_class if paused or private else self.box.remove_css_class)("duruk")
        if hint:
            self.hint.set_label(hint)
            self.note.set_default_size(1, 1)
            self.note.set_visible(True)
            if self.hint_timer:
                GLib.source_remove(self.hint_timer)

            def old():
                self.hint_timer = 0
                self.note.set_visible(False)
                return GLib.SOURCE_REMOVE
            self.hint_timer = GLib.timeout_add_seconds(14, old)
        elif not on or paused or private:
            self.note.set_visible(False)
        self.pill.set_default_size(1, 1)
        self.pill.set_visible(on)
        return GLib.SOURCE_REMOVE

    # moving and marking
    def wake(self):
        if not self.window.get_visible():
            self.window.set_visible(True)
        if not self.tick:
            self.tick = self.area.add_tick_callback(self.frame)

    def stay(self, on):
        """While a request works on the screen its cursor does not vanish between two steps; at the end it goes home."""
        self.staying = max(0, self.staying + (1 if on else -1))
        if not self.staying:
            self.until = min(self.until, time.monotonic() + 1.3)        # long enough to read "bitti"

    def feel(self, text):
        self.mood = text if self.window.get_visible() else ""
        self.area.queue_draw()

    user = staticmethod(lambda: None)           # where the user's own pointer is

    resting = staticmethod(lambda: True)        # has the user's pointer been still for a moment?

    def go(self, x, y, label="", click=False):
        arrived = threading.Event()
        if self.homing or not self.window.get_visible():
            self.at = None                      # it had gone back into the user's pointer
        self.homing = False
        start = self.at
        if start is None:                       # it comes out of the user's pointer and goes its own way
            start = self.user() or (self.area.get_width() / 2 or x, 110)
            self.born = (time.monotonic(), start)
        distance = math.dist(start, (x, y))
        self.move = (start, (x, y), time.monotonic(), min(.55, .16 + distance / 3200), click, arrived)
        self.label, self.fade_from = label, None
        self.until = time.monotonic() + 3.5
        self.wake()
        return arrived

    def point(self, marks, text="", step=None, seconds=8, near=()):
        """near: places of the other controls; the card goes where it covers least of them."""
        self.marks, self.text, self.step, self.near, self.spot = marks, text, step, list(near), None
        x, y, w, h = marks[0]["kutu"]
        # On a small thing the arrow stands at its corner: what is pointed at must stay readable.
        arrived = self.go(x + w + 3, y + h - 1, "", False) if w < 60 else self.go(x + min(w * .5, 60), y + h * .7, "", False)
        self.marks_at = time.monotonic() + self.move[3] * .7
        self.until = time.monotonic() + seconds
        return arrived

    def clear(self):
        self.marks, self.text, self.step = [], "", None
        self.until = min(self.until, time.monotonic() + .4)
        self.area.queue_draw()

    def frame(self, area, clock):
        now = time.monotonic()
        if self.move:
            start, end, began, seconds, click, arrived = self.move
            if self.homing and not self.resting():     # the user moves on: it does not chase the user, it goes out where it is
                self.move, self.until = None, now - 1
                return GLib.SOURCE_CONTINUE
            t = min(1, (now - began) / seconds)
            e = ease(t)
            bend = math.sin(math.pi * t) * min(40, math.dist(start, end) * .08)      # a hand does not move along a ruler
            self.at = (start[0] + (end[0] - start[0]) * e, start[1] + (end[1] - start[1]) * e - bend)
            if t >= 1:
                self.move = None
                if click:
                    self.click_at, self.click_on = now, end
                arrived.set()
        if self.staying and self.at and not self.homing:
            self.until = max(self.until, now + .6)
        if now > self.until and not self.move and not self.homing and not self.marks and self.at and self.resting() and (home := self.user()):
            self.homing, self.label, self.mood = True, "", ""
            self.move = (self.at, home, now, min(.6, .22 + math.dist(self.at, home) / 3000), False, threading.Event())
        if now > self.until and not self.move:
            self.fade_from = self.fade_from or now
            if now - self.fade_from > .25:
                self.marks, self.text, self.fade_from, self.click_at = [], "", None, None
                self.tick, self.at, self.homing, self.wide, self.tag_at, self.mood = 0, None, False, None, 0, ""
                self.window.set_visible(False)
                return GLib.SOURCE_REMOVE
        still = not self.move and not (self.born and now - self.born[0] < .7) and self.fade_from is None and (not self.click_at or now - self.click_at > .6) and now - self.marks_at > 1
        lively = not self.marks and self.at     # the bars in the tag move; 15 pictures a second are enough for that
        if not still or int(now * (24 if lively else 4)) != getattr(self, "beat", 0):
            self.beat = int(now * (24 if lively else 4))
            area.queue_draw()
        return GLib.SOURCE_CONTINUE

    def draw(self, area, ctx, width, height):
        now = time.monotonic()
        alpha = 1 if self.fade_from is None else max(0, 1 - (now - self.fade_from) / .25)
        grown = ease(max(0, min(1, (now - self.marks_at) / .38))) if self.marks else 0
        for mark in self.marks:
            if grown > 0:
                self.mark(ctx, mark, grown, alpha)
        if self.marks and self.text and grown > .5:
            self.card(ctx, self.marks[0]["kutu"], width, height, alpha * min(1, (grown - .5) * 2))
        if self.at:
            self.parting(ctx, alpha, now)
            self.cursor(ctx, *self.at, alpha, now)

    def parting(self, ctx, alpha, now):
        """The moment it leaves the user's pointer: a drop that stretches, thins and tears, and a ring that stays behind for a moment."""
        if not self.born:
            return
        t = (now - self.born[0]) / .62
        if t >= 1:
            self.born = None
            return
        x, y = self.born[1]
        ctx.arc(x + 4, y + 7, 7 + 12 * ease(t), 0, math.tau)
        ctx.set_source_rgba(*PURPLE, alpha * (1 - t) * .7)
        ctx.set_line_width(2.5)
        ctx.stroke()
        ex, ey = self.at
        reach = math.dist((x, y), (ex, ey))
        thin = max(0, 1 - reach / 64)                # a drop: beyond that it has torn
        if thin > 0 and reach > 2:
            nx, ny = -(ey - y) / reach, (ex - x) / reach
            wide, waist = 9 * thin + 1, 7 * thin * thin
            mx, my = (x + ex) / 2 + 4, (y + ey) / 2 + 7
            ctx.move_to(x + 4 + nx * wide, y + 7 + ny * wide)
            ctx.curve_to(mx + nx * waist, my + ny * waist, mx + nx * waist, my + ny * waist, ex + 4 + nx * wide, ey + 7 + ny * wide)
            ctx.line_to(ex + 4 - nx * wide, ey + 7 - ny * wide)
            ctx.curve_to(mx - nx * waist, my - ny * waist, mx - nx * waist, my - ny * waist, x + 4 - nx * wide, y + 7 - ny * wide)
            ctx.close_path()
            ctx.set_source_rgba(*PURPLE, alpha * thin * .75)
            ctx.fill()

    def outline(self, ctx, color, alpha, width):
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        for grow, share in ((8, .14), (4, .22), (0, 1)):
            ctx.set_source_rgba(*color, alpha * share)
            ctx.set_line_width(width + grow)
            ctx.stroke_preserve()
        ctx.new_path()

    def rounded(self, ctx, x, y, w, h, r):
        r = min(r, w / 2, h / 2)
        ctx.new_sub_path()
        ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        ctx.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
        ctx.close_path()

    def mark(self, ctx, mark, grown, alpha):
        x, y, w, h = mark["kutu"]
        shape = mark.get("sekil", "daire")
        color = {"yanlis": RED, "dogru": GREEN}.get(shape, PURPLE)
        if shape == "cizgi":
            ctx.move_to(x, y + h + 3)
            ctx.line_to(x + w * grown, y + h + 3)
            self.outline(ctx, color, alpha, 3)
            return
        if shape == "dogru":
            size = min(22, max(12, h))
            left, base = x + w + 8, y + h / 2
            ctx.move_to(left, base)
            ctx.line_to(left + size * .35, base + size * .35)
            ctx.line_to(left + size * .35 + size * .6 * grown, base + size * .35 - size * .9 * grown)
            self.outline(ctx, color, alpha, 3.4)
            return
        gap = 7 + 10 * (1 - grown)
        self.rounded(ctx, x - gap, y - gap, w + 2 * gap, h + 2 * gap, 14 if shape != "daire" or w > 260 else 999)
        self.outline(ctx, color, alpha * grown, 3)
        if mark.get("duzeltme"):
            self.words(ctx, mark["duzeltme"], x + w + gap + 8, y + h / 2, 17, color, alpha * grown, True)

    def words(self, ctx, text, x, y, size, color, alpha, middle=False, wide=None, bold=True):
        layout = PangoCairo.create_layout(ctx)
        font = Pango.FontDescription("Inter")
        font.set_absolute_size(size * Pango.SCALE)
        font.set_weight(Pango.Weight.SEMIBOLD if bold else Pango.Weight.MEDIUM)
        layout.set_font_description(font)
        if wide:
            layout.set_width(int(wide * Pango.SCALE))
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_text(text, -1)
        w, h = layout.get_pixel_size()
        if color is not None:
            ctx.move_to(x, y - h / 2 if middle else y)
            ctx.set_source_rgba(*color, alpha)
            PangoCairo.show_layout(ctx, layout)
            ctx.new_path()
        return w, h

    def card(self, ctx, box, width, height, alpha):
        x, y, w, h = box
        head = f"{self.step}. adım" if self.step else ""
        tw, th = self.words(ctx, self.text, 0, 0, 15, None, 0, wide=300)
        cw, ch = max(tw, 90) + 30, th + 24 + (19 if head else 0)
        if self.spot is None:
            def covered(a, b):
                return sum(max(0, min(a + cw, i + k) - max(a, i)) * max(0, min(b + ch, j + l) - max(b, j)) for i, j, k, l in [*self.near, box, (x, y, w + 90, h)])
            spots = [(a, b, gap) for gap in (24, 70, 130, 200) for a, b in ((x + w / 2 - cw / 2, y + h + gap), (x + w / 2 - cw / 2, y - ch - gap), (x + w + gap + 60, y + h / 2 - ch / 2), (x - cw - gap, y + h / 2 - ch / 2))]
            spots = [s for s in spots if s[0] >= 10 and s[1] >= 64 and s[0] + cw <= width - 10 and s[1] + ch <= height - 10] or \
                [(max(10, min(width - cw - 10, spots[0][0])), max(64, min(height - ch - 10, spots[0][1])), 24)]
            self.spot = min(spots, key=lambda s: covered(s[0], s[1]) + s[2] * 6)[:2]
        cx, cy = self.spot
        # a thin line from the card to what it talks about
        mx, my = x + w / 2, y + h / 2
        ax, ay = max(cx, min(cx + cw, mx)), max(cy, min(cy + ch, my))
        reach = math.dist((ax, ay), (mx, my))
        edge = max(w, h) / 2 + 16 if max(w, h) < 60 else (h / 2 + 14 if abs(ay - my) > abs(ax - mx) else w / 2 + 14)
        if reach > edge + 8:
            if max(w, h) < 60 and abs(ax - mx) > abs(ay - my):      # a small button has its name beside it: pass under the name
                side = 1 if ax > mx else -1
                ctx.move_to(ax, min(cy + ch - 8, my + edge * .72))
                ctx.line_to(mx + side * edge * .7, my + edge * .72)
            else:
                ctx.move_to(ax, ay)
                ctx.line_to(mx + (ax - mx) * edge / reach, my + (ay - my) * edge / reach)
            ctx.set_source_rgba(*PURPLE, .85 * alpha)
            ctx.set_line_width(2)
            ctx.stroke()
        self.rounded(ctx, cx, cy, cw, ch, 14)
        ctx.set_source_rgba(*INK, .96 * alpha)
        ctx.fill_preserve()
        ctx.set_source_rgba(*PURPLE, .7 * alpha)
        ctx.set_line_width(1.4)
        ctx.stroke()
        top = cy + 12
        if head:
            self.words(ctx, head, cx + 15, top - 1, 12, PURPLE, alpha)
            top += 19
        self.words(ctx, self.text, cx + 15, top, 15, WHITE, alpha, wide=300, bold=False)

    def cursor(self, ctx, x, y, alpha, now):
        if self.click_at and now - self.click_at < .43:
            t = (now - self.click_at) / .43
            ctx.arc(*self.click_on, 7 + 16 * ease(t), 0, math.tau)
            ctx.set_source_rgba(*PURPLE, alpha * (1 - t) * .22)
            ctx.fill_preserve()
            ctx.set_source_rgba(*PURPLE, alpha * (1 - t))
            ctx.set_line_width(2.6)
            ctx.stroke()
        # A drop leaves the user's pointer and becomes the arrow; on the way home it is a drop again.
        drop = 0
        if self.born:
            drop = 1 - ease(min(1, max(0, (now - self.born[0] - .10) / .26)))
        elif self.homing and self.move:
            drop = ease(min(1, (now - self.move[2]) / .16))
        dt = min(.1, now - self.tag_at) if self.tag_at else 0
        self.tag_at = now
        self.face.aim = None
        if self.move:
            (x0, y0), (x1, y1) = self.move[0], self.move[1]
            far = max(1, math.dist((x0, y0), (x1, y1)))
            self.face.aim = (x1 - x0) / far, (y1 - y0) / far
        self.face.step(dt)
        if drop > .02:
            size = 9.5 * (drop if self.born else drop * max(.25, 1 - .6 * min(1, (now - self.move[2]) / self.move[3])))
            if self.born:
                size *= spring(min(1, (now - self.born[0]) / .34))
            ctx.save()
            ctx.translate(x + 5 * drop, y + 8 * drop)
            self.face.draw(ctx, max(.5, size), alpha, arcs=False)
            ctx.restore()
        grown = 1 - drop
        if grown <= .02:
            return
        pressed = .86 if self.click_at and now - self.click_at < .11 else 1
        ctx.save()
        ctx.translate(x, y)
        ctx.scale(grown * pressed, grown * pressed)

        def arrow(dx=0, dy=0):
            for px, py in ((0, 0), (0, 24), (6.4, 18), (17.6, 17.2)):       # a plain wedge: no tail, so it is never taken for the user's own
                ctx.line_to(px + dx, py + dy)
            ctx.close_path()
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        for spread, share in ((9, .07), (6, .10), (3, .13)):                # a soft shadow below it
            arrow(1.5, 2.5)
            ctx.set_source_rgba(0, 0, 0, share * alpha)
            ctx.set_line_width(spread)
            ctx.stroke_preserve()
            ctx.fill()
        arrow()
        ctx.set_source_rgba(.07, .05, .12, alpha)
        ctx.set_line_width(4.4)
        ctx.stroke_preserve()
        paint = cairo.LinearGradient(0, 0, 10, 24)
        paint.add_color_stop_rgba(0, .90, .78, 1, alpha)
        paint.add_color_stop_rgba(1, .66, .40, 1, alpha)
        ctx.set_source(paint)
        ctx.fill()
        if self.marks and self.text or grown < .9:              # the card says it; a tag would lie over its words
            ctx.restore()
            return
        self.tag(ctx, alpha, now)
        ctx.restore()

    def tag(self, ctx, alpha, now):
        """A dark bubble beside the arrow: the assistant's own face, and what it is doing or about to press."""
        busy = self.move or self.click_at and now - self.click_at < 1.6
        said = self.label if busy and self.label else self.mood or self.label
        state = next((c for word, c in MOODS if (said if said == self.mood else "").startswith(word)), "working")
        self.face.feel(state)
        color = COLORS[state]
        said = said.rstrip("…")
        w = self.words(ctx, said, 0, 0, 13, None, 0)[0] if said else 0
        wide = w + 42 if said else 28
        if self.wide is None:
            self.wide = wide
        self.wide += (wide - self.wide) * min(1, .22)           # it grows with its words, it does not jump
        x, y, height = 14, 20, 28
        for spread, share in ((10, .05), (5, .09)):
            self.rounded(ctx, x - spread / 2, y - spread / 2 + 2.5, self.wide + spread, height + spread, height)
            ctx.set_source_rgba(0, 0, 0, share * alpha)
            ctx.fill()
        self.rounded(ctx, x, y, self.wide, height, height / 2)
        ctx.set_source_rgba(.004, .004, .012, alpha)
        ctx.fill_preserve()
        ctx.set_source_rgba(*(.5 + .5 * c for c in color), .20 * alpha)
        ctx.set_line_width(1)
        ctx.stroke()
        cy = y + height / 2
        ctx.save()
        self.rounded(ctx, x, y, self.wide, height, height / 2)
        ctx.clip()
        ctx.translate(x + 14, cy + .5)
        self.face.draw(ctx, 7.6, alpha, arcs=False)
        ctx.restore()
        if said:
            ctx.save()
            self.rounded(ctx, x, y, self.wide - 8, height, height / 2)
            ctx.clip()
            self.words(ctx, said, x + 29, cy, 13, tuple(.25 * c + .75 for c in color), alpha, middle=True)
            ctx.restore()
