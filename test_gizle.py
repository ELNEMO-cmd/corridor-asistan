"""Headless panel, real face and frame times. No application, microphone or user config."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import cairo
from home_preferences import atomic_text
from home_yuz import Isik, Spring
from test_home_voice import panel


def widget(visible=False):
    w = Mock(visible=visible)
    w.get_visible.side_effect = lambda: w.visible
    w.get_mapped.side_effect = lambda: w.visible
    w.set_visible.side_effect = lambda on: setattr(w, "visible", on)
    return w


class Visibility(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=".")))
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(self.folder)))
        self.enterContext(patch.object(panel, "atomic_text", atomic_text))
        self.enterContext(patch.object(panel, "animations", return_value=False))
        self.enterContext(patch.object(panel, "chime"))
        self.enterContext(patch.object(panel.home_assistant, "diary"))
        self.enterContext(patch.object(panel.home_assistant, "voice_service"))
        self.glib = self.enterContext(patch.object(panel, "GLib", SOURCE_REMOVE=False))
        c = self.c = panel.AgentCard.__new__(panel.AgentCard)
        c.generation = 0
        c.busy = c.offline = False
        c.command = c.reply = None
        c.address = panel.home_assistant.Endpoint("127.0.0.1", 1, None, True, True)
        c.get_visible = lambda: True
        c.layer, c.top, c.rest_window, c.overlay_window = (widget() for _ in range(4))
        c.overlay_window.is_active.return_value = False
        c.pointer_inside = lambda: False
        for name in ("entry", "dot", "sync_entry", "entry_changed", "render", "overlay_shell", "trigger", "beside",
                     "focus_card", "take_focus", "show_entry", "ensure_wake", "start_voice", "panel"):
            setattr(c, name, Mock())
        c.entry.get_text.return_value = ""
        c.resting = panel.Resting.__new__(panel.Resting)
        c.resting.away = 0
        c.resting.clock_id = None
        c.resting.queue_draw = Mock()
        c.sync_rest()

    def check(self, figure, pill, card):
        c = self.c
        self.assertEqual((c.rest_window.visible, c.top.visible, c.layer.visible, c.overlay_window.visible),
                         (figure, pill, card, card))

    def test_right_press_hides_both_without_stopping_job_or_wake(self):
        c = self.c
        c.wake_enabled = c.busy = True
        c.voice = Mock(wake=True)
        c.running = threading.Event()
        c.open()
        self.check(True, True, True)
        for target in (c.resting, c.top):
            target.add_controller = Mock()
            with patch.object(panel.Gtk, "GestureClick") as click:
                c.add_hide_click(target)
                self.assertEqual(click.call_args.kwargs["button"], panel.Gdk.BUTTON_SECONDARY)
                signal, hide = click.return_value.connect.call_args.args
                self.assertEqual(signal, "pressed")
                hide()
            self.check(False, False, False)
            c.sync_privacy()
            c.set_context(True, False)
            self.check(False, False, False)
            self.assertTrue(c.busy and c.wake_enabled and c.get_visible())
            self.assertFalse(c.running.is_set())
            c.voice.stop.assert_not_called()
            c.present()

    def test_restart_and_broken_preference(self):
        c = self.c
        self.assertFalse(panel.agent_hidden())
        c.hide_agent()
        path = panel.wake_preference_path().with_name("agent-hidden")
        self.assertEqual(path.read_text(), "true\n")
        c.hidden = panel.agent_hidden()
        c.rest_window = widget()
        c.resting.away = float(c.hidden)
        c.sync_privacy()
        c.sync_rest()
        self.check(False, False, False)
        c.rest_window.set_visible.assert_not_called()
        self.assertFalse(panel.wake_preference_path().exists())
        for data in (b"", b"tru", b"TRUE", b"\xff"):
            path.write_bytes(data)
            self.assertFalse(panel.agent_hidden())

    def test_catcher_hole_tracks_figure(self):
        c = self.c
        c.stand, c.panel.want, c.catcher = 400, (220, 100), widget(True)
        surface = c.catcher.get_surface.return_value
        surface.get_width.return_value, surface.get_height.return_value = 1200, 800
        for visible in (True, False):
            c.rest_window.set_visible(visible)
            c.shape_catcher()
            region = surface.set_input_region.call_args.args[0]
            self.assertEqual(region.contains_point(c.stand, 30), not visible)
            self.assertTrue(region.contains_point(c.stand - 50, 30))

    def test_calls_stay_after_close(self):
        c = self.c
        for call in ("present", "talk", "wake", "busy wake"):
            with self.subTest(call=call):
                c.hide_agent()
                if "wake" in call:
                    c.busy = call == "busy wake"
                    c.voice = Mock(wake=True)
                    c.show_phase = Mock()
                    c.voice_event(c.voice, dict(event="wake"))
                else:
                    getattr(c, call)()
                self.check(True, False, True)
                c.close()
                self.check(True, True, False)
                self.assertFalse(panel.agent_hidden())

    def test_dictation_is_temporary(self):
        c = self.c
        c.hide_agent()
        with patch.object(panel, "focused_window", return_value={"ad": "Belge"}), \
                patch.object(panel.threading, "Thread", side_effect=lambda target, **kw: Mock(start=target)):
            self.glib.idle_add.side_effect = lambda f: f()
            c.dictate_here()
        self.assertTrue(c.dictating)
        self.check(True, False, True)
        c.end_dictation()
        self.glib.timeout_add.call_args.args[1]()
        self.check(False, False, False)
        self.assertTrue(panel.agent_hidden())

    def test_finished_job_and_approval_borrow_figure(self):
        c = self.c
        c.hide_agent()
        for status in ("done", "confirm", "unsure"):
            reply = dict(status=status, message="Tamam")
            c.finish(reply)
            self.check(True, False, True)
            c.hide_agent()
            self.check(False, False, False)
            self.assertTrue(panel.agent_hidden())
            self.assertFalse(c.key_pressed(panel.Gdk.KEY_1))
            self.assertIs(c.reply, reply)

    def test_answer_during_card_exit_reverses_close_without_rearming_voice(self):
        c = self.c
        c.open()
        c.busy = True
        c.resting.reveal = Mock()
        with patch.object(panel, "animations", return_value=True):
            c.hide_agent()
            c.panel.leave.assert_called_once()
            c.set_context(True, False)
            c.sync_privacy()
            c.resting.reveal.assert_called_with(c.rest_window, False, instant=False)
            c.busy = False
            c.finish(dict(status="done", message="Evet", speak="Evet"))
            self.assertIsNone(c.leaving)
            c.resting.reveal.assert_called_with(c.rest_window, True, instant=False)
            self.assertFalse(c.follow_up)
            self.assertTrue(panel.agent_hidden())

    def test_native_approval_keeps_its_own_decision(self):
        c = self.c
        c.open()
        self.glib.idle_add.side_effect = lambda f, *args: f(*args)

        def request(*args, confirm, cancel, **kwargs):
            c.hide_agent()
            self.assertFalse(confirm("irreversible", {}, cancel))
            self.assertFalse(cancel.is_set())
            self.check(True, False, True)
            return panel.home_eller.LocalResult(status="done", message="Vazgeçildi")

        with patch.object(panel.home_assistant, "request", request), \
                patch.object(panel.home_freefall, "confirm_dialog", return_value=False) as dialog, \
                patch.object(panel.threading, "Thread", side_effect=lambda target, **kw: Mock(start=target)):
            c.start("/ask", {"text": "Sil"}, client=Mock())
            dialog.assert_called_once()
        c.close()
        self.check(False, False, False)

    def test_question_after_hide_is_shown_and_waits_for_an_answer(self):
        c = self.c
        c.open()
        c.busy = True
        c.hide_agent()

        def during_question(show):
            show()
            self.check(True, False, True)
            _, done, result = c.question
            c.hide_agent()
            self.assertFalse(done.is_set())
            self.assertEqual(result, [])
            self.check(False, False, False)
            c.present()
            c.answer_question("Mavi")

        self.glib.idle_add.side_effect = during_question
        self.assertEqual(c.ask_user("Renk?", threading.Event()), "Mavi")

    def test_only_delivered_reminder_temporarily_opens(self):
        c = self.c
        c.hide_agent()
        c.reminders = {3: "Çay", 4: "Silindi"}
        book = self.folder / "hatirlatmalar.json"
        book.write_text(json.dumps({"liste": [{"id": 3, "metin": "Çay"}]}))
        c.read_reminders(book)
        self.check(False, False, False)
        book.with_name(".hatirlatma-fis").write_text("3 42\n")
        book.write_text('{"liste":[]}')
        c.read_reminders(book)
        self.check(True, False, True)
        self.assertIn("Çay", c.reminder)
        c.close()
        self.check(False, False, False)


class Motion(unittest.TestCase):
    def setUp(self):
        self.motion = self.enterContext(patch.object(panel, "animations", return_value=True))
        self.glib = self.enterContext(patch.object(panel, "GLib", SOURCE_REMOVE=False, SOURCE_CONTINUE=True))
        self.glib.timeout_add.return_value = 7
        self.window = widget(True)
        self.callbacks = {}
        r = self.r = panel.Resting.__new__(panel.Resting)
        r.get_root = lambda: self.window
        r.get_mapped = self.window.get_mapped
        r.face, r.hover, r.level = Isik(), Spring(1.12), lambda: 1
        r.away = r.goal = 0
        r.clock_id, r.timer = None, 7
        r.queue_draw = Mock()
        def register(callback):
            self.assertFalse(self.callbacks)
            self.callbacks[1] = callback
            return 1
        r.add_tick_callback = Mock(side_effect=register)
        r.remove_tick_callback = self.callbacks.pop
        self.now = 0

    def advance(self, frames):
        for _ in range(frames):
            self.now += 1
            for key, callback in list(self.callbacks.items()):
                if not callback(self.r, self):
                    del self.callbacks[key]

    def get_frame_time(self):
        return round(self.now * 1e6 / 120)

    def test_reversal_and_settling_at_120_hz(self):
        r = self.r
        r.reveal(self.window, False)
        self.advance(41)
        self.assertAlmostEqual(r.away, 40 / 120 / .56, places=5)
        self.assertEqual(r.timer, 0)
        t = r.away
        r.reveal(self.window, True)
        self.assertEqual(r.away, t)
        self.advance(5)
        self.assertLess(r.away, t)
        t = r.away
        r.reveal(self.window, False)
        self.assertEqual(r.away, t)
        r.add_tick_callback.assert_called_once()
        self.advance(40)
        self.assertFalse(self.window.visible)
        self.assertFalse(self.callbacks)
        self.assertIsNone(r.clock_id)
        r.reveal(self.window, True)
        self.assertTrue(self.window.visible)
        self.advance(43)
        self.assertEqual(r.away, 0)
        self.assertFalse(self.callbacks)
        self.assertIsNone(r.clock_id)

    def test_instant_and_motion_disabled_midway(self):
        r = self.r
        r.reveal(self.window, False)
        self.advance(15)
        self.motion.return_value = False
        r.reveal(self.window, False)
        self.assertFalse(self.window.visible)
        self.assertFalse(self.callbacks)
        r.reveal(self.window, True)
        self.assertTrue(self.window.visible)
        self.assertFalse(self.callbacks)
        self.assertEqual(r.away, 0)

    def test_unmap_removes_clock(self):
        self.r.reveal(self.window, False)
        self.r.unmapped()
        self.assertFalse(self.callbacks)
        self.assertEqual(self.r.timer, 0)

    def test_paint_fits_and_entrance_has_a_visible_first_frame(self):
        r = self.r
        for state in ("idle", "listening", "done"):
            r.face.feel(state)
            for i in range(69):
                r.away = i / 68
                r.face.step(1 / 120, 1)
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 104, 86)
                ctx = cairo.Context(surface)
                ctx.translate(10, 10)
                r.paint(r, ctx, 84, 66)
                pixels = surface.get_data().cast("I")
                self.assertTrue(any(pixels))
                for y in range(86):
                    row = pixels[104*y:104*(y+1)]
                    if 10 <= y < 76:
                        self.assertFalse(any(row[:10]) or any(row[94:]))
                    else:
                        self.assertFalse(any(row))
                    if y in (10, 75):       # only a little glow can touch the edge
                        self.assertLess(max(row) >> 24, 80)
