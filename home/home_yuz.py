"""Işık: the assistant's small living light. One drawing for the card and for the tag beside its cursor (canli/katman.py).

A drop of light with two eyes. What it does is read from three things at once: its colour, where it looks, and how it moves.
A drop; springs instead of fixed tweens after Coucou (MIT, github.com/Louis-CFM/coucou); that a voice has to move
the whole figure and not a bar beside it after orb-ui (MIT, github.com/exprmntl/orb-ui). Drawn anew with cairo: a few curves, no shader,
so a laptop does not get warm from it.
"""
import math
import random

import cairo

# One colour, one meaning, everywhere: turquoise hears, lavender thinks, purple works, amber is the user's turn, green is done.
COLORS = {"idle": (.80, .74, 1), "listening": (.37, .92, .83), "thinking": (.77, .71, .99), "working": (.71, .61, 1), "waiting": (.98, .76, .22),
          "speaking": (.62, .80, 1), "done": (.53, .94, .67), "error": (1, .58, .62)}
STATES = {"ready": "idle", "connecting": "listening", "transcribing": "listening", "question": "waiting", "confirm": "waiting", "unsure": "waiting",
          "cancelled": "idle", "rejected": "error", "offline": "error", "escalate": "waiting"}


def state_of(phase):
    phase = STATES.get(phase, phase)
    return phase if phase in COLORS else "idle"


class Spring:
    """Mass 1, stiffness k, damping c. Steps are cut small, so a late frame never makes it jump."""

    def __init__(self, value, k=220, c=24):
        self.value, self.target, self.speed, self.k, self.c = value, value, 0.0, k, c

    def step(self, dt):
        for _ in range(max(1, math.ceil(dt * 240))):
            h = dt / max(1, math.ceil(dt * 240))
            self.speed += (self.k * (self.target - self.value) - self.c * self.speed) * h
            self.value += self.speed * h
        return self.value

    @property
    def still(self):
        return abs(self.target - self.value) < .004 * max(1, abs(self.target)) and abs(self.speed) < .02 * max(1, abs(self.target))

    def jump(self, value):
        self.value, self.target, self.speed = value, value, 0.0


class Isik:
    def __init__(self):
        self.state, self.t, self.since = "idle", 0.0, 0.0
        self.x, self.y = Spring(0, 300, 21), Spring(0, 300, 21)          # where it looks, -1..1
        self.size, self.hop, self.lean = Spring(1, 180, 16), Spring(0, 260, 13), Spring(0, 200, 16)
        self.voice, self.joy, self.sad = Spring(0, 320, 17), Spring(0, 220, 22), Spring(0, 220, 22)
        self.color = [Spring(v, 90, 19) for v in COLORS["idle"]]
        self.blink, self.next_blink, self.next_glance, self.level = 9.0, 2.0, 1.5, 0.0
        self.aim = None                                                 # something to look at, -1..1 each way

    @property
    def lively(self):
        """Does it need many pictures a second, or only one now and then for a blink?"""
        return self.state != "idle" or self.since < 1.2 or self.blink < .2 or not (self.x.still and self.y.still and self.size.still)

    def feel(self, state):
        state = state_of(state)
        if state == self.state:
            return
        self.state, self.since, self.blink = state, 0.0, 0.0             # every change begins with a blink
        for spring, value in zip(self.color, COLORS[state]):
            spring.target = value
        self.joy.target, self.sad.target = float(state == "done"), float(state == "error")
        self.hop.speed = -5.5 if state == "done" else -2.6 if state in ("listening", "waiting") else -1.2
        self.lean.target = .16 if state == "waiting" else 0
        self.next_glance = .25

    def step(self, dt, level=0.0):
        dt = min(.1, max(0, dt))
        self.t += dt
        self.since += dt
        self.blink += dt
        self.level = min(1, max(0, level))
        self.next_blink -= dt
        self.next_glance -= dt
        if self.next_blink <= 0:
            self.blink, self.next_blink = 0.0, .22 if random.random() < .22 else random.uniform(2.2, 5.2)
        if self.aim is not None:
            self.x.target, self.y.target = self.aim
        elif self.next_glance <= 0:
            if self.state == "thinking":                                # up, from side to side, as one does
                self.x.target, self.y.target = random.choice((-.75, .8)), -.8
                self.next_glance = random.uniform(.9, 1.6)
            elif self.state == "working":                               # down at the work, reading along
                self.x.target, self.y.target = (.8 if self.x.target < 0 else -.7), random.uniform(.25, .7)
                self.next_glance = random.uniform(.45, .9)
            elif self.state in ("listening", "waiting", "speaking"):    # at the user
                self.x.target, self.y.target = random.uniform(-.14, .14), -.12
                self.next_glance = random.uniform(1.2, 2.4)
            else:
                self.x.target, self.y.target = (0, 0) if random.random() < .5 else (random.uniform(-.8, .8), random.uniform(-.4, .5))
                self.next_glance = random.uniform(.8, 2.6)
        self.voice.target = self.level if self.state in ("listening", "speaking") else 0
        self.size.target = 1.06 if self.state == "listening" else .94 if self.state == "thinking" else 1
        for spring in (self.x, self.y, self.size, self.hop, self.lean, self.voice, self.joy, self.sad, *self.color):
            spring.step(dt)

    def draw(self, ctx, r, alpha=1.0, arcs=True):
        """Around (0, 0); r is the radius of its body, the light reaches out to about 1.9 r."""
        color = [min(1, max(0, s.value)) for s in self.color]
        voice, joy, sad = max(0, self.voice.value), max(0, min(1, self.joy.value)), max(0, min(1, self.sad.value))
        breath = math.sin(self.t * (4.5 if self.state == "thinking" else 1.9))
        ctx.save()
        ctx.translate(math.sin(self.since * 34) * r * .10 * max(0, 1 - self.since / .45) if self.state == "error" else 0, self.hop.value * r * .5)
        # its light on what is around it
        reach = r * (1.75 + .10 * breath + .35 * voice)
        glow = cairo.RadialGradient(0, 0, r * .7, 0, 0, reach)
        glow.add_color_stop_rgba(0, *color, .42 * alpha)
        glow.add_color_stop_rgba(.45, *color, .13 * alpha)
        glow.add_color_stop_rgba(1, *color, 0)
        ctx.set_source(glow)
        ctx.arc(0, 0, reach, 0, math.tau)
        ctx.fill()
        if arcs and self.state == "listening":
            self.hearing(ctx, r, color, alpha)
        ctx.rotate(self.lean.value + .03 * math.sin(self.t * 1.3))
        size = self.size.value * (1 + .016 * breath)
        squash = max(-.2, min(.2, self.hop.speed * .018))
        ctx.scale(size * (1 - squash), size * (1 + squash))
        self.body(ctx, r, voice)
        body = cairo.RadialGradient(-r * .32, -r * .45, r * .05, 0, r * .1, r * 1.25)
        body.add_color_stop_rgba(0, *(1 - (1 - c) * .22 for c in color), alpha)
        body.add_color_stop_rgba(.48, *color, alpha)
        body.add_color_stop_rgba(1, *(c * .58 + d * .10 for c, d in zip(color, (.55, .35, 1))), alpha)
        ctx.set_source(body)
        ctx.fill()
        # a wet highlight
        ctx.save()
        ctx.translate(-r * .42, -r * .56)
        ctx.rotate(-.6)
        ctx.scale(1, .55)
        ctx.arc(0, 0, r * .19, 0, math.tau)
        ctx.restore()
        ctx.set_source_rgba(1, 1, 1, .62 * alpha)
        ctx.fill()
        self.eyes(ctx, r, alpha, joy, sad, voice)
        ctx.restore()

    def body(self, ctx, r, voice):
        """A round drop whose skin is never quite still; a voice makes waves in it."""
        ctx.new_path()
        points, wave = [], .014 + .040 * voice
        for i in range(48):
            a = i / 48 * math.tau
            ripple = math.sin(3 * a + self.t * 2.1) + .6 * math.sin(5 * a - self.t * 3.1) + (.4 * math.sin(4 * a + self.t * 6.2) if voice > .02 else 0)
            tip = max(0, math.cos(a + math.pi / 2)) ** 14 * .20          # a hint of a drop's tip, above
            radius = r * (1 + wave * ripple + tip)
            points.append((math.cos(a) * radius, math.sin(a) * radius))
        middle = lambda p, q: ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        ctx.move_to(*middle(points[-1], points[0]))
        for i, p in enumerate(points):
            q = middle(p, points[(i + 1) % 48])
            a = middle(points[i - 1], p)
            ctx.curve_to(a[0] + (p[0] - a[0]) * 2 / 3, a[1] + (p[1] - a[1]) * 2 / 3, q[0] + (p[0] - q[0]) * 2 / 3, q[1] + (p[1] - q[1]) * 2 / 3, *q)
        ctx.close_path()

    def eyes(self, ctx, r, alpha, joy, sad, voice):
        shut = math.sin(math.pi * min(1, self.blink / .16)) if self.blink < .16 else 0
        wide, high = r * .135, r * (.29 + .05 * voice) * (1 - .93 * shut) * (1 - .12 * sad)
        cx, cy = self.x.value * r * .24, r * .06 + self.y.value * r * .19
        ink = (.055, .04, .13, alpha)
        for side in (-1, 1):
            near = 1 - .12 * side * self.x.value * -1
            x = cx + side * r * .335
            ctx.save()
            ctx.translate(x, cy)
            if joy > .5:                                # glad eyes are two small bows
                ctx.set_line_width(r * .15)
                ctx.set_line_cap(cairo.LINE_CAP_ROUND)
                ctx.set_source_rgba(*ink)
                ctx.arc(0, r * .13, r * .185, math.pi * 1.12, math.pi * 1.88)
                ctx.stroke()
            else:
                ctx.rotate(-side * .30 * sad)
                ctx.scale(near, near)
                h = max(wide * .32, high)
                ctx.new_path()
                ctx.arc(0, -max(0, h - wide), wide, math.pi, 0) if h > wide else ctx.save()
                if h > wide:
                    ctx.arc(0, h - wide, wide, 0, math.pi)
                    ctx.close_path()
                else:
                    ctx.scale(1, h / wide)
                    ctx.arc(0, 0, wide, 0, math.tau)
                    ctx.restore()
                ctx.set_source_rgba(*ink)
                ctx.fill()
                if h > wide:
                    ctx.arc(-wide * .22 + self.x.value * wide * .2, -h * .46, wide * .36, 0, math.tau)
                    ctx.set_source_rgba(1, 1, 1, .92 * alpha)
                    ctx.fill()
            ctx.restore()

    def hearing(self, ctx, r, color, alpha):
        ctx.save()
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_width(max(1.2, r * .10))
        beat = self.t / .8 % 1 * 3.4
        for n in range(2):
            glow = max(0, 1 - abs(beat - n - .5) / 1.1)
            for side in (0, math.pi):
                ctx.new_sub_path()
                ctx.arc(0, 0, r * (1.36 + .27 * n + .08 * max(0, self.voice.value)), side - .5 + n * .04, side + .5 - n * .04)
                ctx.set_source_rgba(*color, alpha * (.14 + .8 * glow * (.45 + .55 * self.level)))
                ctx.stroke()
        ctx.restore()
