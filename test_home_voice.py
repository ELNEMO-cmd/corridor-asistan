"""Home speech protocol, in memory. No GTK, microphone, token file or network."""
import json
import sys
import threading
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

assistant = SimpleNamespace(diary=lambda *_, **__: None, MAX_RESPONSE=65536, AssistantError=type("AssistantError", (Exception,), {}),
                            read_token=lambda _: "test", validate_card=Mock())
with patch.dict(sys.modules, home_assistant=assistant):
    from home import home_voice as v

ready = dict(event="ready", status="idle", v=1, frame_bytes=v.FRAME, dry_run=True)
wake = dict(event="wake", level=.4, dry_run=True)
ack = dict(event="ack", frames=50, dry_run=True)


class Peer:
    def __init__(self, *events):
        self.events = list(events)
        self.closed = threading.Event()
        self.sent = []

    def __enter__(self): return self
    def __exit__(self, *_): self.closed.set()
    def setsockopt(self, *_): pass
    def settimeout(self, value): self.timeout = value
    def sendall(self, data): self.sent.append(data)
    def shutdown(self, *_): self.closed.set()
    def makefile(self, *_): return self
    def readline(self, *_): return self.recv(4096)

    def recv(self, size):
        if not self.events:
            raise TimeoutError
        event = self.events.pop(0)
        if callable(event):
            return event()
        return (json.dumps(event) + "\n").encode()


class Audio(unittest.TestCase):
    def test_dictation_into_focused_zorin_only(self):
        from home import home_agent_context as context
        from io import StringIO
        desktop = Mock()
        desktop.identities.return_value = ["corridor-zorin"]
        for current in (8, 7):
            desktop.focused.return_value = {"id": current}
            order = json.dumps({"id": 7, "metin": "İyi günler"})
            with patch.dict(sys.modules, masaustu_mcp=desktop), patch.object(sys, "stdin", StringIO(order)), patch.object(sys, "path", sys.path.copy()), patch.object(sys, "argv", ["", "."]):
                if current == 8:
                    with self.assertRaises(SystemExit):
                        exec(context.TYPE, {})
                    desktop.wtype.assert_not_called()
                else:
                    exec(context.TYPE, {})
                    desktop.wtype.assert_called_once_with(7, value="İyi günler")

    def setUp(self):
        self.enterContext(patch.object(v, "local_ear", return_value=False))         # the server's way; the local one is tested below

    def run_stream(self, peer, source=None, **options):
        events = []
        @contextmanager
        def mic():
            def read():
                peer.closed.wait(.4)
                raise EOFError
            yield read, lambda: None
        def notify(data):
            events.append(data)
            if data["event"] in ("retry", "disabled"):
                stream.stop()
        stream = v.Stream(SimpleNamespace(host="127.0.0.1", port=1, token_file=None), notify, source or mic, **options)
        with patch.object(v.socket, "create_connection", return_value=peer):
            stream.run()
        self.assertTrue(peer.closed.is_set())
        self.assertIn(events[-1]["event"], ("retry", "disabled"))
        self.assertTrue(events[-1].get("message", "").endswith("."), events)
        return events

    def test_one_shot_cannot_reconnect_before_gtk_handles_failure(self):
        for opts in (dict(wake=False), dict(dictate=True)):
            with self.subTest(opts=opts):
                events = []
                stream = v.Stream(None, events.append, **opts)
                stream.session = Mock(side_effect=[TimeoutError, ValueError])
                stream.stopped.wait = Mock()
                stream.run()
                stream.session.assert_called_once()
                self.assertNotIn("Yeniden bağlanıyorum", events[0]["message"])

    def test_one_shot_capture_ends_at_idle_even_if_gtk_is_busy(self):
        peer = Peer(ready, wake, dict(event="idle", dry_run=True), wake)
        events = []
        @contextmanager
        def mic():
            yield lambda: (peer.closed.wait(.4), b"")[1], lambda: None
        stream = v.Stream(SimpleNamespace(host="127.0.0.1", port=1, token_file=None), events.append, mic, wake=False)
        with patch.object(v.socket, "create_connection", return_value=peer):
            stream.session()
        self.assertEqual([x["event"] for x in events], ["connected", "wake", "idle"])
        self.assertTrue(peer.closed.is_set())

    def test_silent_server_never_opens_mic(self):
        source = Mock()
        events = self.run_stream(Peer(), source)
        source.assert_not_called()
        self.assertIn("sunucu", events[-1]["message"])

    def test_bad_handshake(self):
        source = Mock()
        events = self.run_stream(Peer(ready | {"dry_run": False}), source)
        source.assert_not_called()
        self.assertEqual(events[-1]["event"], "disabled")

    def test_ack_cannot_extend_listening(self):
        peer = Peer(ready, wake, ack, ack, ack)
        with patch.object(v, "LISTEN_SECONDS", 0, create=True):
            events = self.run_stream(peer, wake=False)
        self.assertTrue(peer.events)
        self.assertIn("süre", events[-1]["message"])

    def test_no_fake_reconnect_when_dictation_stops(self):
        events = self.run_stream(Peer(), dictate=True)
        self.assertNotIn("Yeniden bağlanıyorum", events[-1]["message"])

    def test_split_and_combined_events_preserve_dictation(self):
        raw = b"".join((json.dumps(x) + "\n").encode() for x in [
            ready, wake, dict(event="thinking", dry_run=True), dict(event="dictation", text="Merhaba", dry_run=True)])
        events = self.run_stream(Peer(lambda: raw[:8], lambda: raw[8:]), dictate=True)
        self.assertEqual([e["event"] for e in events[:-1]], ["connected", "wake", "thinking", "dictation"])
        self.assertEqual(events[-2]["text"], "Merhaba")

    def test_resume_rejects_stale_events(self):
        elapsed = [0]
        def resume():
            elapsed[0] += 3600
            return (json.dumps(wake) + "\n").encode()
        with patch.object(v, "now", lambda: elapsed[0], create=True):
            events = self.run_stream(Peer(ready, resume))
        self.assertFalse(any(e["event"] == "wake" for e in events))

    def test_resume_stops_upload_before_next_server_event(self):
        elapsed = [0]
        peer = Peer(ready, lambda: (peer.closed.wait(.5), b"")[1])
        @contextmanager
        def mic():
            def read():
                if elapsed[0]:
                    raise EOFError
                elapsed[0] += 3600
                return b"x"*v.FRAME
            yield read, lambda: None
        with patch.object(v, "now", lambda: elapsed[0]):
            self.run_stream(peer, mic)
        self.assertEqual(len(peer.sent), 1)  # hello only

    def test_missing_parecord(self):
        with patch.object(v.subprocess, "Popen", side_effect=FileNotFoundError):
            events = self.run_stream(Peer(ready), v.microphone)
        self.assertEqual(events[-1]["event"], "disabled")
        self.assertIn("parecord", events[-1]["message"])

    def test_mic_unplugged_or_silent(self):
        for failure in (EOFError, OSError, None):
            with self.subTest(failure=failure):
                peer = Peer(ready, lambda: (peer.closed.wait(.5), b"")[1])
                @contextmanager
                def mic():
                    def read():
                        if failure:
                            raise failure
                        if len(peer.sent) > 400:
                            raise EOFError
                        return bytes(v.FRAME)
                    yield read, lambda: None
                events = self.run_stream(peer, mic, wake=False)
                self.assertIn("mikrofon", events[-1]["message"].lower())
                self.assertLess(len(peer.sent), 400)

    def test_muted_microphone_keeps_the_wake_word(self):
        peer = Peer(ready, lambda: (peer.closed.wait(.5), b"")[1])
        @contextmanager
        def mic():
            frames = iter([bytes(v.FRAME)] * 200 + [b"\1" * v.FRAME] * 5)
            def read():
                frame = next(frames, None)
                if frame is None:
                    raise EOFError
                return frame
            yield read, lambda: None
        events = [e["event"] for e in self.run_stream(peer, mic, wake=True)]
        self.assertEqual(events[:3], ["connected", "muted", "connected"])
        self.assertGreater(len(peer.sent), 200)

    def test_finish_sends_what_was_already_said(self):
        tap = v.Tap()
        tap.frames, tap.thread = [bytes([i + 1]) * v.FRAME for i in range(5)], True
        with tap() as (read, _):
            self.assertEqual(read()[0], 1)
            tap.finish()
            tap.frames.append(b"\x63" * v.FRAME)            # after the button: not part of it
            self.assertEqual([read()[0] for _ in range(6)], [2, 3, 4, 5, 0, 0])

    def test_padding_after_finish_is_not_a_muted_microphone(self):
        tap = v.Tap()
        tap.finish()
        stream = v.Stream(None, Mock(), source=tap, wake=False, dictate=True)
        ended, failures, peer = threading.Event(), [], Mock()
        peer.sendall.side_effect = lambda _: ended.set()
        with patch.object(v, "SILENT_FRAMES", 1), patch.object(v, "check_resume"):
            stream.send(peer, tap.read, ended, failures, 0)
        self.assertEqual(failures, [])
        peer.sendall.assert_called_once_with(bytes(v.FRAME))

    def test_next_sentence_starts_where_the_last_ended(self):
        tap = v.Tap()
        tap.frames, tap.thread = [bytes([i + 1]) * v.FRAME for i in range(5)], True
        with tap() as (read, _):
            read(), read()
            tap.sentence()
            read(), read()                                   # sent while the server was still writing: goes to the next one again
        with tap() as (read, _):
            self.assertEqual(read()[0], 3)

    def talk(self, voice_after_first, *, finish=False, reason=None, words=("Tarayıcıyı aç", "ve habere gir.")):
        """Two sentences on the server; voice_after_first: the user goes on speaking after the first one."""
        import array
        text = lambda words: dict(event="text", text=words, dry_run=True)
        decision = dict(event="decision", dry_run=True, card=dict(status="done", dry_run=True))
        quiet, loud = array.array("h", [20] * 640).tobytes(), array.array("h", [3000, -3000] * 320).tobytes()
        tap = v.Tap()
        tap.thread, tap.frames = True, [quiet] * 20 + [loud] * 20 + [quiet] * 10

        def thinking():
            while tap.position < len(tap.frames):
                tap.read()
            return b'{"event":"thinking","dry_run":true}\n'

        def transcribed():
            tap.frames.extend([loud if voice_after_first else quiet] * 12)
            if finish:
                tap.finish()
            return json.dumps(text(words[0])).encode() + b"\n"

        first = Peer(ready, wake, thinking, transcribed, decision)
        result = dict(event="idle", reason=reason, dry_run=True) if reason else text(words[1])
        second = Peer(ready, wake, thinking, result, decision)
        peers, events = [first, second], []
        stream = v.Stream(SimpleNamespace(host="127.0.0.1", port=1, token_file=None), events.append, source=tap, wake=False)
        with patch.object(v.socket, "create_connection", side_effect=lambda *a, **k: peers.pop(0)), \
                patch.object(v, "validate_card"), patch.object(stream, "send"):
            stream.run()
        self.assertEqual(events[-1], result if reason else decision)
        return [e for e in events if e["event"] in ("text", "more")], len(peers)

    def test_failed_continuation_cannot_submit_a_yes(self):
        for reason in ("cancelled", "error"):
            with self.subTest(reason=reason):
                events, left = self.talk(True, reason=reason, words=("Evet", ""))
                self.assertEqual(left, 0)
                self.assertEqual([e["event"] for e in events], ["more"])

    def test_key_release_keeps_the_correction(self):
        events, left = self.talk(True, finish=True, words=("Evet", "Hayır, gönderme"))
        self.assertEqual([e["text"] for e in events if e["event"] == "text"], ["Evet Hayır, gönderme"])
        self.assertEqual(left, 0)

    def test_a_pause_is_not_the_end(self):
        events, left = self.talk(True)
        self.assertEqual([(e["event"], e["text"]) for e in events], [("more", "Tarayıcıyı aç"), ("text", "Tarayıcıyı aç ve habere gir.")])
        self.assertEqual(left, 0)

    def test_silence_after_the_sentence_is_the_end(self):
        events, left = self.talk(False)
        self.assertEqual([(e["event"], e["text"]) for e in events], [("text", "Tarayıcıyı aç")])
        self.assertEqual(left, 1)

    def test_name_heard_here_then_one_talk(self):
        """Nothing is sent before the name; one talk with the server; then it waits for the name again."""
        peers, events = [], []
        class Ear:
            def __init__(self):
                self.events, self.proc, self.rounds = v.queue.Queue(), Mock(), 0
                for e in ("R", "W 0.93"):
                    self.events.put(e)
            @contextmanager
            def source(self):
                yield (lambda: b"\1" * v.FRAME), lambda: None
            def again(self): stream.stopped.set(); self.events.put("")
            def close(self): self.closed = True
        def connect(*a, **k):
            peers.append(Peer(ready, wake, dict(event="thinking", dry_run=True), dict(event="idle", dry_run=True)))
            return peers[-1]
        stream = v.Stream(SimpleNamespace(host="127.0.0.1", port=1, token_file=None), events.append, wake=True)
        with patch.object(v, "local_ear", return_value=True), patch.object(v, "Ear", Ear), patch.object(v.socket, "create_connection", side_effect=connect):
            stream.run()
        self.assertEqual([e["event"] for e in events], ["connected", "wake", "idle", "connected"])
        self.assertEqual(len(peers), 1)
        self.assertIs(json.loads(peers[0].sent[0])["wake"], False)

    def test_stalled_frame(self):
        proc = Mock()
        proc.__enter__ = Mock(return_value=proc)
        proc.__exit__ = Mock(return_value=False)
        clock = [0]
        def fragment(*_):
            clock[0] += 1
            return b"x"
        with patch.object(v.subprocess, "Popen", return_value=proc), patch.object(v.select, "select", return_value=([1], [], [])), \
                patch.object(v.os, "read", side_effect=fragment), patch.object(v, "now", lambda: clock[0], create=True):
            with v.microphone() as (read, _), self.assertRaises(TimeoutError):
                read()
        proc.terminate.assert_called()

    def test_voice_problem_is_visible_without_touching_text_handler(self):
        modules = {name: Mock() for name in ("home_freefall", "home_tools", "home_eller", "home_agent_context",
                                             "home_preferences", "home_motion", "home_orb", "home_widgets", "home_canli", "home_yuz")}
        glib = Mock(SOURCE_REMOVE=False)
        modules.update({"home_voice": v, "home_assistant": assistant, "home_glass": SimpleNamespace(GlassBox=object),
                        "gi.repository": SimpleNamespace(Gdk=Mock(), Gtk=SimpleNamespace(Box=object, DrawingArea=object, Widget=object), GLib=glib, Pango=Mock(), Graphene=Mock(), Gsk=Mock())})
        with patch.dict(sys.modules, modules):
            from home.home_agent import AgentCard
        card = Mock(voice_state="listening", dictating=False, busy=False, question=None, reply=None)
        card.pending.return_value = False
        card.voice.wake = False
        message = "Mikrofon bağlantısı kesildi."
        AgentCard.voice_problem(card, card.voice, dict(event="retry", message=message))
        self.assertEqual(card.reply["message"], message)
        card.render.assert_called()




def load_panel():
    modules = {name: Mock() for name in ("home_freefall", "home_tools", "home_eller", "home_agent_context",
                                         "home_preferences", "home_motion", "home_orb", "home_widgets", "home_canli", "home_yuz")}
    modules["home_agent_context"].DESKTOPS = ("ultra",)
    modules["home_agent_context"].current_desktop.return_value = "ultra"
    modules["home_freefall"].runtime.return_value = __import__("pathlib").Path("fake")
    modules["home_eller"].LocalResult = type("LocalResult", (dict,), {})
    modules.update({"home_voice": v, "home_glass": SimpleNamespace(GlassBox=object),
                    "gi.repository": SimpleNamespace(Gdk=Mock(), Gtk=Mock(Box=object, DrawingArea=object, Widget=object),
                                                     GLib=Mock(SOURCE_REMOVE=False, SOURCE_CONTINUE=True), Pango=Mock(), Graphene=Mock(), Gsk=Mock())})
    with patch.dict(sys.modules, modules):
        from home import home_assistant
        sys.modules["home_assistant"] = home_assistant
        from home import home_agent
        return home_agent


panel = load_panel()
ha = panel.home_assistant
voice_request = ha.voice_service


class Card(unittest.TestCase):
    def setUp(self):
        c = self.c = panel.AgentCard.__new__(panel.AgentCard)
        c.generation = c.deadline = 0
        c.busy = c.offline = False
        c.command = c.reply = None
        c.history = panel.deque()
        c.address = ha.Endpoint("127.0.0.1", 1, None, True, True)
        for key in ("entry", "layer", "overlay_window", "top", "trigger", "edge", "overlay_shell", "mic_status",
                    "sync_entry", "panel", "sync_rest", "show_phase", "focus_card", "render", "get_visible", "apply_style", "entry_changed"):
            setattr(c, key, Mock())
        c.style = "a"
        c.entry.get_text.return_value = ""
        c.layer.get_visible.return_value = c.get_visible.return_value = True
        c.layer.target = 1
        c.layer.get_mapped.return_value = False
        self.local = self.enterContext(patch.object(ha, "local_client"))
        self.enterContext(patch.object(panel, "chime"))
        self.speech = self.enterContext(patch.object(ha, "voice_service"))
        self.stream = self.enterContext(patch.object(v, "Stream", side_effect=lambda *a, **k: Mock(wake=k["wake"])))
        self.glib = self.enterContext(patch.object(panel, "GLib", SOURCE_REMOVE=False, SOURCE_CONTINUE=True))
        self.glib.idle_add.side_effect = lambda f, *a: f(*a)
        self.glib.timeout_add.return_value = 1

    def complete(self, ok=True, index=-1):
        args = self.speech.call_args_list[index].args
        if len(args) > 1 and not args[1].__code__.co_argcount:
            args[1]()
        elif len(args) > 1:
            args[1](ok)

    def test_close_cuts_one_shot_before_animation_even_with_wake_preference(self):
        c = self.c
        c.wake_enabled = True
        c.layer.get_mapped.return_value = True
        c.start_voice(wake=False)
        old = c.voice
        c.close()
        old.stop.assert_called_once()
        self.assertIsNone(c.voice)

    def test_retry_clears_hearing_and_stops_one_shot(self):
        c = self.c
        c.start_voice(wake=False)
        c.voice_event(c.voice, dict(event="connected"))
        c.voice_problem(c.voice, dict(event="retry", message="Kesildi."))
        self.assertFalse(c.hearing)
        self.assertIsNone(c.voice)
        self.assertIn("Kesildi", c.reply["message"])

    def test_idle_while_thinking_does_not_leave_mic_on(self):
        c = self.c
        c.start_voice(wake=False)
        c.close_when_silent(7000)
        c.voice_state = "thinking"
        self.glib.timeout_add.call_args.args[1]()
        c.voice_event(c.voice, dict(event="idle"))
        self.assertIsNone(c.voice)

    def test_silence_timer_cannot_discard_approval(self):
        c = self.c
        c.start_voice(wake=False)
        c.close_when_silent(9000, "Sessiz.")
        timer = self.glib.timeout_add.call_args.args[1]
        approval = c.reply = dict(status="confirm")
        timer()
        self.assertIs(c.reply, approval)
        self.assertIsNone(c.voice)

    def test_hidden_context_and_talk_override(self):
        c = self.c
        c.set_context(False, True)
        c.reply = dict(status="confirm")
        c.talk()
        c.overlay_window.set_visible.assert_called_with(True)
        self.assertFalse(c.suppressed)
        c.close()
        self.assertFalse(c.talking)
        self.assertTrue(c.suppressed)
        self.stream.assert_not_called()

    def test_suppression_stops_capture_and_hidden_question_is_keyboard_only(self):
        c = self.c
        c.start_voice(wake=False)
        old = c.voice
        c.set_context(False, True)
        old.stop.assert_called_once()
        self.glib.idle_add.side_effect = lambda f, *a: (f(*a), c.cancel_question())
        c.ask_user("Renk?", threading.Event())
        self.assertIsNone(c.voice)
        self.assertEqual(self.stream.call_count, 1)

    def test_talk_does_not_turn_off_wake_instead_of_listening(self):
        c = self.c
        c.wake_enabled = True
        c.ensure_wake()
        old = c.voice
        c.talk()
        self.complete()
        old.stop.assert_called_once()
        self.assertIsNotNone(c.voice)
        self.assertFalse(c.voice.wake)
        c.voice_event(c.voice, dict(event="wake"))
        self.assertFalse(c.wake_session)

    def test_talk_waits_for_hush_and_second_press_cancels(self):
        c = self.c
        c.converse("Yirmi")
        c.talk()
        self.stream.assert_not_called()
        c.talk()
        self.complete()
        self.complete(index=0)
        self.stream.assert_not_called()

    def test_close_and_reopen_invalidates_spoken_callback(self):
        c = self.c
        c.converse("Tamam")
        c.close()
        c.open()
        self.complete()
        self.stream.assert_not_called()

    def test_no_wake_during_playback_or_second_listen_on_failure(self):
        c = self.c
        c.wake_enabled = True
        c.received(0, "/ask", panel.home_eller.LocalResult(status="done", speak="Merhaba"), False)
        self.assertEqual([call.kwargs["wake"] for call in self.stream.call_args_list], [True])       # only its name, never a transcript of itself
        self.complete(False)
        self.assertFalse(c.voice and not c.voice.wake)

    def test_its_name_silences_it(self):
        c = self.c
        c.wake_enabled = True
        c.received(0, "/ask", panel.home_eller.LocalResult(status="done", speak="Uzun bir yanıt"), False)
        c.voice_event(c.voice, dict(event="connected"))
        c.voice_event(c.voice, dict(event="wake"))
        self.assertIn({"op": "sus"}, [call.args[0] for call in self.speech.call_args_list])
        self.assertIsNone(c.playback)
        self.assertEqual(c.voice_state, "listening")

    def end_with(self, prepare, words="Tamamdır, teşekkürler."):
        c = self.c
        prepare(c)
        with patch.object(panel, "chime"), patch.object(c, "start", create=True) as start:
            c.voice_event(c.voice, dict(event="text", text=words))
        start.assert_not_called()
        self.assertTrue(c.closed)
        self.assertIsNone(c.reply)
        self.assertFalse(c.follow_up)
        return c

    def test_thanks_ends_the_talk_without_an_answer(self):
        def prepare(c):
            c.reply = dict(status="done", message="Saat 10.")
            c.start_voice(wake=False)
            c.voice_event(c.voice, dict(event="wake"))
        self.end_with(prepare)

    def test_stop_word_ends_running_work(self):
        def prepare(c):
            c.wake_enabled = True
            c.busy, c.running = True, threading.Event()
            self.cancelled = c.running
            c.start_voice(wake=True)
            c.voice_event(c.voice, dict(event="wake"))
        self.end_with(prepare, "Dur.")
        self.assertTrue(self.cancelled.is_set())

    def test_failed_playback_is_visible_on_the_answer(self):
        c = self.c
        reply = panel.home_eller.LocalResult(status="done", result="Saat sekiz.", speak="Saat sekiz.")
        c.received(0, "/ask", reply, False)
        c.render.reset_mock()
        self.complete(False)
        self.assertIs(c.reply, reply)
        self.assertIn("Sesli yanıt", c.reply.get("voice_error", ""))
        c.render.assert_called()
        self.stream.assert_not_called()

    def test_failed_followup_keeps_the_answer_and_undo(self):
        c = self.c
        for key in ("status", "actions", "feedback", "scroll", "wave", "caption", "button", "sync_motion", "mic"):
            setattr(c, key, Mock())
        c.fit_pending = 1
        c.compact = True
        reply = panel.home_eller.LocalResult(status="done", result="Sesi kıstım.", speak="Sesi kıstım.", slip="Ses %30", undo="id1")
        c.received(0, "/ask", reply, False)
        self.complete()
        c.voice_problem(c.voice, dict(event="disabled", message="Ses sunucusu meşgul."))
        self.assertIs(c.reply, reply)
        panel.AgentCard.render(c)
        self.assertIn("Ses sunucusu meşgul.", [call.args[0] for call in c.caption.call_args_list])
        self.assertIn("Geri al", [call.args[0] for call in c.button.call_args_list])

    def test_first_key_takes_over_from_listening(self):
        c = self.c
        c.buttons = []
        c.talk()
        self.complete()
        stream = c.voice
        c.voice_event(stream, dict(event="wake"))
        c.state = "listening"
        c.render.side_effect = lambda: setattr(c, "state", c.voice_state or "idle")
        c.sync_entry.side_effect = lambda: setattr(c, "entry_open", c.entry_requested and c.state == "idle")
        with patch.object(panel, "Gdk", KEY_Escape=27, ModifierType=SimpleNamespace(CONTROL_MASK=1, ALT_MASK=2, SUPER_MASK=4)) as keys:
            keys.keyval_to_unicode.return_value = ord("Ş")
            self.assertTrue(c.key_pressed(ord("Ş")))
        stream.stop.assert_called_once()
        c.entry.set_text.assert_called_once_with("Ş")
        self.assertIsNone(c.voice)

    def test_escape_during_dictation_preserves_typed_draft(self):
        c = self.c
        c.entry.get_text.return_value = "Saat"
        c.toggle_dictation()
        c.escape()
        self.assertIsNone(c.voice)
        c.entry.set_text.assert_not_called()
        self.assertTrue(c.entry_requested)

    def test_followup_visible_once_even_with_wake(self):
        c = self.c
        c.wake_enabled = c.wake_session = True
        c.received(0, "/ask", panel.home_eller.LocalResult(status="done", speak="Merhaba"), False)
        c.layer.set_visible.assert_not_called()
        self.complete()
        self.assertFalse(c.voice.wake)
        self.assertEqual([call.kwargs["wake"] for call in self.stream.call_args_list], [True, False])      # its name while it speaks, then one round of listening

    def test_retry_after_connection_does_not_say_listening_for_question(self):
        c = self.c
        for key in ("status", "actions", "feedback", "scroll", "wave", "caption", "button", "sync_motion", "mic"):
            setattr(c, key, Mock())
        c.compact = True
        c.fit_pending = 1
        c.question = ("Ad?", threading.Event(), [])
        c.start_voice(wake=False)
        c.voice_event(c.voice, dict(event="connected"))
        c.voice_problem(c.voice, dict(event="retry", message="Kesildi."))
        self.assertFalse(c.hearing)
        self.assertEqual(c.find_phase(), "question")
        self.assertIn("Bir daha söyle", c.question_heard)
        self.assertIsNone(c.voice)
        self.glib.timeout_add.call_args.args[1]()
        self.assertFalse(c.voice.wake)                      # and it really listens again

    def test_noise_does_not_end_the_wait_for_a_yes(self):
        """A cough or silence closed the microphone, the user's "evet" went nowhere and the user had to press the button."""
        c, done, result = self.c, threading.Event(), []
        c.question = ("Kapatayım mı?", done, result)
        c.start_voice(wake=False)
        tap = c.tap
        for event in (dict(event="idle", reason="no_speech"), dict(event="text", text="Altyazı M.K."), dict(event="idle")):
            with self.subTest(event=event):
                c.voice_event(c.voice, event)
                self.assertIsNone(c.voice)
                self.assertFalse(done.is_set())
                self.glib.timeout_add.call_args.args[1]()
                self.assertIsNotNone(c.voice)
                self.assertIs(c.tap, tap)                   # the same open microphone
        c.voice_event(c.voice, dict(event="thinking"))
        self.assertIn("Duydum", c.question_heard)
        c.voice_event(c.voice, dict(event="text", text="Evet."))
        self.assertTrue(done.is_set())
        self.assertEqual(result, ["Evet."])

    def test_a_dead_microphone_is_told_in_the_end(self):
        c = self.c
        c.question = ("Kapatayım mı?", threading.Event(), [])
        for _ in range(21):
            c.start_voice(wake=False)
            c.voice_problem(c.voice, dict(event="disabled", message="Ses sunucusu meşgul."))
        self.assertIn("düğmeye basabilir", c.question_heard)
        self.assertIsNone(c.tap)

    def test_direct_path_only_with_local_agent(self):
        c = self.c
        c.start = Mock()
        for execute, agent in ((True, False), (False, True), (True, True)):
            with self.subTest(execute=execute, agent=agent):
                c.address = ha.Endpoint("127.0.0.1", 1, None, execute, agent)
                c.start_voice(wake=False)
                stream = c.voice
                for event in ("wake", "thinking", "text", "text"):
                    c.voice_event(stream, dict(event=event, text="Saat kaç?"))
                self.assertEqual(c.start.call_count, int(execute and agent))
                c.stop_voice()
                c.start.reset_mock()

    def test_late_text_cannot_override_pending_or_draft(self):
        c = self.c
        c.start = Mock()
        for pending in (True, False):
            c.start_voice(wake=False)
            c.voice_state = "thinking"
            c.reply = dict(status="confirm") if pending else None
            c.entry.get_text.return_value = "" if pending else "taslak"
            c.voice_event(c.voice, dict(event="text", text="Terminal aç"))
            c.start.assert_not_called()

    def test_health_fallback_only_for_usable_local_agent(self):
        c = self.c
        c.address = ha.Endpoint("127.0.0.1", 1, None, False, True)
        c.received(0, "/health", dict(status="error"), True)
        self.assertTrue(c.offline)

    def test_escape_during_followup_connection(self):
        c = self.c
        c.reply = dict(status="done")
        c.start_voice(wake=False)
        c.escape()
        self.assertIsNone(c.voice)

    def test_stale_undo_cannot_act_on_next_receipt_or_question(self):
        c = self.c
        c.feedback, c.button, c.start = Mock(), Mock(), Mock()
        c.reply = dict(status="done", slip="ilk", undo="id1")
        c.receipt(c.reply)
        click = c.button.call_args.args[1]
        c.reply = dict(status="done", slip="ikinci", undo="id2")
        click()
        c.start.assert_not_called()

    def test_local_request_does_not_require_legacy_token(self):
        client = self.local.return_value
        client.ask.return_value = dict(durum="done", mesaj="Tamam")
        with patch.object(ha, "read_token", side_effect=ha.AssistantError("token")):
            ha.request(self.c.address, "/ask", {"text": "Merhaba", "desktop": "ultra"}, 5)
        client.ask.assert_called_once()

    def test_selected_local_request_cannot_fall_back_on_restart(self):
        client = Mock()
        client.ask.return_value = dict(durum="error", mesaj="Servis kapandı.")
        self.local.side_effect = [client, None, None]
        c = self.c
        c.start_voice(wake=False)
        with patch.object(ha, "read_token", side_effect=ha.AssistantError("token")) as token, \
                patch.object(panel.threading, "Thread", side_effect=lambda target, **kw: SimpleNamespace(start=target)):
            for event in ("wake", "thinking", "text"):
                c.voice_event(c.voice, dict(event=event, text="Merhaba"))
        token.assert_not_called()
        client.ask.assert_called_once()
        self.assertIn("kapandı", c.reply["message"])

    def test_lost_or_failed_speech_ack_is_not_a_completed_answer(self):
        from unittest.mock import MagicMock
        from io import BytesIO
        for line in (b"", b'{"ok":false}\n', b'{"ok":true,"konusuyor":true}\n'):
            with self.subTest(line=line), patch.object(ha.socket, "socket", return_value=MagicMock()) as sock, \
                    patch.object(ha.threading, "Thread", side_effect=lambda target, **kw: SimpleNamespace(start=target)):
                conn = sock.return_value.__enter__.return_value
                conn.recv.return_value = line
                conn.makefile.return_value = BytesIO(line)
                done = Mock()
                voice_request({"op": "soyle", "bekle": True}, done)
                done.assert_called_once_with(False)

    def test_question_talk_can_stop_and_restart_just_the_microphone(self):
        c = self.c
        c.question = ("Ad?", threading.Event(), [])
        c.busy = True
        c.start_voice(wake=False)
        c.talk()
        self.assertIsNone(c.voice)
        self.assertTrue(c.question)
        c.talk()
        self.assertIsNotNone(c.voice)

    def test_escape_or_typing_cancels_wait_for_hush(self):
        c = self.c
        c.talk()
        c.escape()
        self.complete()
        self.assertIsNone(c.voice)


    def test_undo_never_sent_to_legacy_server(self):
        self.local.return_value = None
        with patch.object(ha, "read_token", side_effect=ha.AssistantError("token")) as token:
            try:
                ha.request(self.c.address, "/ask", {"text": "Geri al", "undo": "id1"}, 5)
            except ha.AssistantError:
                pass
        token.assert_not_called()

    def test_undo_button_passes_receipt_to_local_client(self):
        client = self.local.return_value
        client.ask.return_value = dict(durum="done", mesaj="Tamam", fis="ses", geri=True, geri_id="id1")
        reply = ha.request(self.c.address, "/ask", {"text": "Sesi aç"}, 5)
        self.assertEqual(reply["undo"], "id1")
        ha.request(self.c.address, "/ask", {"text": "Geri al", "undo": reply["undo"]}, 5)
        self.assertEqual(client.ask.call_args.kwargs["undo"], "id1")

    def test_close_when_wake_active_does_not_hide_running_mic(self):
        c = self.c
        c.talking = c.wake_enabled = c.context_hidden = True
        c.ensure_wake()
        old = c.voice
        c.close()
        old.stop.assert_called_once()
        self.assertIsNone(c.voice)

    def test_followup_mic_visible_even_with_answer_on_compact_card(self):
        c = self.c
        for key in ("status", "actions", "feedback", "scroll", "wave", "caption", "button", "sync_motion", "mic"):
            setattr(c, key, Mock())
        c.compact = True
        c.fit_pending = 1
        c.reply = dict(status="done", message="Evet.")
        c.start_voice(wake=False)
        c.voice_event(c.voice, dict(event="connected"))
        self.assertEqual(c.find_phase(), "listening")

    def test_voice_problem_does_not_retry_continuously_in_background(self):
        c = self.c
        c.wake_enabled = True
        c.ensure_wake()
        c.voice_event(c.voice, dict(event="connected"))
        c.voice_problem(c.voice, dict(event="retry", message="Kesildi."))
        self.assertFalse(c.hearing)
        self.assertIsNotNone(c.voice)

    def test_late_question_cannot_reopen_after_close(self):
        c = self.c
        c.busy = True
        c.close()
        self.glib.idle_add.side_effect = lambda f, *a: (f(*a), c.cancel_question())
        c.ask_user("Renk?", threading.Event())
        self.stream.assert_not_called()

    def test_delayed_health_check_does_not_cancel_talk_or_hide_approval(self):
        c = self.c
        c.start = Mock()
        c.checked = False
        c.talk()
        c.check_once()
        c.start.assert_not_called()
        c.stop_voice()
        c.reply = dict(status="confirm")
        c.check_once()
        c.start.assert_not_called()

    def test_no_voice_dispatch_during_approval_or_wake_for_suppressed_card(self):
        c = self.c
        c.wake_enabled = True
        c.set_context(False, True)
        c.ensure_wake()
        self.stream.assert_not_called()
        c.reply = dict(status="confirm")
        c.set_context(False, False)
        c.ensure_wake()
        self.stream.assert_not_called()

    def test_no_hidden_capture_when_toggling_mic_on_closed_card(self):
        c = self.c
        c.layer.get_visible.return_value = False
        c.toggle_voice()
        if c.voice:
            c.layer.set_visible.assert_called_with(True)

    def test_soft_partial_extends_once_then_silence_closes(self):
        c = self.c
        c.start_voice(wake=False)
        c.close_when_silent(9000)
        timer = self.glib.timeout_add.call_args.args[1]
        c.voice_event(c.voice, dict(event="wake"))
        c.voice_event(c.voice, dict(event="partial", text="Lütfen"))
        self.assertTrue(timer())
        self.assertFalse(timer())
        self.assertIsNone(c.voice)

    def test_dictation_during_answer_does_not_leave_phantom_mic(self):
        c = self.c
        c.converse("Hava açık")
        c.toggle_dictation()
        self.assertFalse(c.dictating and not c.voice)

    def test_he_can_speak_while_it_works(self):
        """"While it thinks, dictation and voice control can not be used": the name was heard, and nothing showed it."""
        c = self.c
        c.busy, c.health, c.progress, c.voice = True, False, "Düşünüyor…", Mock(wake=True)
        c.show_phase = Mock()
        c.hearing = True
        c.voice_event(c.voice, dict(event="wake"))
        self.assertEqual(c.find_phase(), "listening")
        c.voice_event(c.voice, dict(event="partial", text="daha resmi"))
        self.assertEqual(c.partial, "daha resmi")
        client = self.local.return_value
        client.note.return_value = True
        c.voice_event(c.voice, dict(event="text", text="daha resmi olsun"))
        for _ in range(50):
            if client.note.called:
                break
            __import__("time").sleep(.02)
        client.note.assert_called_once_with("daha resmi olsun")
        self.assertEqual(c.find_phase(), "working")

    def test_spoken_question_shows_delete_details(self):
        c = self.c
        c.by_voice = True
        question = "1 dosya silinecek. Sileyim mi?"
        details = "~/Ders/tez.pdf\nYedek alınamayacak."
        shown = []
        def play(order, done):
            shown.append(c.question[0])
            c.answer_question("Hayır")
        self.speech.side_effect = play
        c.confirm_aloud(dict(soru=question, command=details), threading.Event())
        self.assertIn(details, shown[0])
        self.assertEqual(self.speech.call_args.args[0]["metin"], question)

    def test_silent_interruption_stops_tap_and_resumes_wake(self):
        c = self.c
        c.busy = c.wake_enabled = True
        c.progress = "Belgeyi açıyorum"
        c.talk()
        stream, tap = c.voice, c.tap
        for event in ("connected", "wake", "idle"):
            c.voice_event(stream, dict(event=event))
        self.assertTrue(tap.closed)
        self.assertTrue(c.voice.wake)
        self.assertEqual(c.progress, "Belgeyi açıyorum")

    def test_question_returns_draft(self):
        c = self.c
        c.entry.set_text.side_effect = lambda text: setattr(c.entry.get_text, "return_value", text)
        for action in (lambda: c.answer_question("Evet"), c.stop, c.cancel_question):
            with self.subTest(action=action):
                c.entry.set_text("ek talimat ")
                def during(show):
                    show()
                    self.assertEqual(c.entry.get_text(), "")
                    action()
                self.glib.idle_add.side_effect = during
                c.ask_user("Sileyim mi?", threading.Event())
                self.assertEqual(c.entry.get_text(), "ek talimat ")

    def test_finish_drains_dictation_after_first_result(self):
        c = self.c
        c.begin_dictation()
        c.entry.set_text.side_effect = lambda text: setattr(c.entry.get_text, "return_value", text)
        tap = c.tap
        tap.thread = True
        tap.frames = [bytes(v.FRAME)] * 10
        tap.position = 10
        c.voice.finish.side_effect = tap.finish
        notify = self.stream.call_args.args[1]
        notify(dict(event="connected"))
        notify(dict(event="partial", text="ilk"))
        notify(dict(event="thinking"))
        tap.frames.extend([b"\x05" * v.FRAME] * 30)
        c.finish_dictation()
        notify(dict(event="dictation", text="ilk"))
        self.assertTrue(c.finishing)
        with tap() as (read, _):
            self.assertEqual([read()[0] for _ in range(30)], [5] * 30)
        notify = self.stream.call_args.args[1]
        notify(dict(event="thinking"))
        notify(dict(event="dictation", text="son"))
        self.assertEqual(c.entry.get_text(), "ilk son")
        self.assertFalse(c.dictating)

    def test_slow_card_does_not_move_the_sentence_boundary(self):
        c = self.c
        c.begin_dictation()
        notify = self.stream.call_args.args[1]
        tap = c.tap
        tap.position = 10
        queued = []
        self.glib.idle_add.side_effect = lambda fn, *args: queued.append(lambda: fn(*args))
        notify(dict(event="thinking"))
        tap.position = 40
        queued.pop()()
        self.assertEqual(tap.mark, 10)

    def test_finish_preserves_connection_error(self):
        c = self.c
        c.begin_dictation()
        c.hearing, c.loud = True, .8
        c.finish_dictation()
        c.voice_problem(c.voice, dict(event="disabled", message="Bağlantı kesildi."))
        self.assertEqual(c.notice, "Bağlantı kesildi.")

    def delayed_writes(self, *results):
        jobs = []
        self.enterContext(patch.object(panel.threading, "Thread",
            side_effect=lambda target, **kw: Mock(start=lambda: jobs.append(target))))
        write = self.enterContext(patch.object(panel, "type_into", side_effect=results))
        self.c.begin_dictation(dict(id=1))
        return jobs, write

    def test_writes_in_order_and_reports_only_completed_sentences(self):
        jobs, write = self.delayed_writes(True, True)
        c = self.c
        c.dictated("ilk")
        c.dictated("son")
        c.end_dictation()
        self.assertEqual(c.written, 0)
        self.assertNotIn("yazıldı", c.notice)
        while jobs:
            jobs.pop()()
        self.assertEqual([x.args[1] for x in write.call_args_list], ["ilk ", "son "])
        self.assertEqual(c.notice, "2 cümle yazıldı.")

    def test_old_write_failure_keeps_words_and_new_target(self):
        jobs, _ = self.delayed_writes(False)
        c = self.c
        c.dictated("ilk")
        c.end_dictation()
        target = dict(id=2)
        c.begin_dictation(target)
        jobs.pop()()
        self.assertIs(c.target, target)
        self.assertEqual(c.written, 0)
        c.entry.set_text.assert_called_with("ilk")

    def test_window_failure_preserves_queued_words_outside_approval(self):
        jobs, write = self.delayed_writes(False)
        c = self.c
        c.dictated("Evet")
        c.dictated("olur")
        c.end_dictation()
        def during(show):
            show()
            jobs.pop()()
            c.entry.set_text.assert_called_once_with("")
            c.cancel_question()
        self.glib.idle_add.side_effect = lambda fn, *args: fn(*args) if args else during(fn)
        c.ask_user("Sileyim mi?", threading.Event())
        write.assert_called_once()
        c.entry.set_text.assert_called_with("Evet olur")
        self.assertNotIn("yazıldı", c.notice)

    def test_followup_idle_preserves_receipt(self):
        c = self.c
        for name in ("actions", "feedback", "scroll", "button", "sync_motion"):
            setattr(c, name, Mock())
        c.fit_pending = 1
        reply = panel.home_eller.LocalResult(status="done", result="Kıstım.", speak="Kıstım.", slip="Ses %30", undo="id1")
        c.received(0, "/ask", reply, False)
        self.complete()
        for event in ("connected", "wake", "idle"):
            c.voice_event(c.voice, dict(event=event))
            c.button.reset_mock()
            panel.AgentCard.render(c)
            self.assertIn("Geri al", [call.args[0] for call in c.button.call_args_list])
        self.assertIs(c.reply, reply)
        self.assertEqual(c.reply["undo"], "id1")

    def test_stopped_playback_cannot_finish_the_next_one(self):
        c = self.c
        c.converse("İlk.")
        c.stop()
        c.converse("Son.")
        self.complete(index=0)
        self.assertIsNotNone(c.playback)
        self.assertIsNone(c.voice)

    def test_stop_and_escape_silence_playback(self):
        c = self.c
        for action in (c.stop, c.escape):
            with self.subTest(action=action):
                c.converse("Hava açık.")
                index = len(self.speech.call_args_list) - 1
                action()
                self.assertEqual(self.speech.call_args.args[0]["op"], "sus")
                self.assertIsNone(c.playback)
                self.complete(index=index)
                self.assertIsNone(c.voice)

    def confirm_by_voice(self, text, ok=True):
        c = self.c
        c.busy = c.by_voice = True
        c.running = threading.Event()
        c.open = Mock()

        def play(order, done=None):
            if order["op"] == "soyle":
                done(ok)
                if c.voice:
                    c.voice_event(c.voice, dict(event="text", text=text))
                if c.question:
                    c.cancel_question()

        self.speech.side_effect = play
        return c.confirm_aloud(dict(soru="1 dosya silinecek. Sileyim mi?"), c.running)

    def test_spoken_delete_confirmation(self):
        for yes, forms in (
            (True, ("Evet", "olur", "tamam sil", "gönder", "onaylıyorum", "Evet lütfen", "Hadi gönder")),
            (False, ("onaylamıyorum", "göndermeyin", "ne göndereceksin", "Evet Hayır, gönderme", "konuşmayı kapat", "Kapat")),
        ):
            for text in forms:
                with self.subTest(text=text):
                    self.assertIs(self.confirm_by_voice(text), yes)
                    if text in ("konuşmayı kapat", "Kapat"):
                        self.assertTrue(self.c.closed)

    def test_unheard_question_requires_written_answer(self):
        self.assertFalse(self.confirm_by_voice("Evet", ok=False))
        self.stream.assert_not_called()

    def test_unheard_question_still_accepts_typed_answer(self):
        c = self.c
        c.busy = c.by_voice = True
        def play(order, done):
            done(False)
            c.talk()
            self.assertIsNone(c.voice)
            c.entry.get_text.return_value = "Evet"
            c.submit()
        self.speech.side_effect = play
        self.assertTrue(c.confirm_aloud(dict(soru="Sileyim mi?"), threading.Event()))

    def test_escape_while_reading_question(self):
        c = self.c
        c.busy = c.by_voice = True
        def play(order, done=None):
            if order["op"] == "soyle":
                c.escape()
                done(True)
        self.speech.side_effect = play
        self.assertIsNone(c.ask_user("Hangisi?", threading.Event()))
        self.assertEqual(self.speech.call_args.args[0]["op"], "sus")
        self.stream.assert_not_called()

    def test_together_close_checks_actual_state(self):
        c = self.c
        c.share = Mock()
        c.show_together(True)
        c.share.get_active.return_value = False
        calls = []

        def ask(value, done):
            calls.append(value["op"])
            done({"acik": True} if value["op"] == "durum" else None)

        with patch.object(panel.home_canli, "ask", ask):
            c.toggle_together(c.share)
        self.assertEqual(calls, ["kapat", "durum"])
        self.assertTrue(c.together)
        self.assertIn("kapat", c.notice)

    def test_unreachable_together_does_not_claim_to_be_off(self):
        c = self.c
        c.share = Mock()
        c.show_together(True)
        c.share.get_active.return_value = False
        with patch.object(panel.home_canli, "ask", lambda value, done: done(None)):
            c.toggle_together(c.share)
        c.share.set_active.assert_called_with(True)
        self.assertIn("belirsiz", c.share.set_label.call_args.args[0])

    def test_together_commands_run_in_order(self):
        from home import home_canli
        started, release, closed = threading.Event(), threading.Event(), threading.Event()
        calls = []

        def order(value):
            if value["op"] == "ac":
                started.set()
                release.wait(2)
            calls.append(value["op"])
            return dict(acik=value["op"] == "ac")

        with patch.object(home_canli, "order", order):
            home_canli.ask({"op": "ac"})
            self.assertTrue(started.wait(1))
            home_canli.ask({"op": "kapat"}, lambda _: closed.set())
            try:
                self.assertFalse(closed.wait(.05))
            finally:
                release.set()
            self.assertTrue(closed.wait(1))
        self.assertEqual(calls, ["ac", "kapat"])

    def ask(self, aloud, *answers, choices=("Evet", "Hayır")):
        """The question as the worker asks it; answers come one after the other."""
        c, left, cancelled = self.c, list(answers), __import__("threading").Event()
        c.by_voice, c.suppressed, c.closed, c.voice, c.question, c.question_timer = aloud, False, False, None, None, 0
        c.start_voice, c.open, c.stop_voice = Mock(), Mock(), Mock()

        def render():
            if c.question and left:
                __import__("threading").Timer(.02, lambda text=left.pop(0): c.answer_question(text)).start()
        c.render = render
        return (c.confirm_aloud(dict(soru="Windows'u kapatayım mı?", label="x"), cancelled) if aloud else c.ask_user("Hangisi? (A / B)", cancelled)), c

    def test_who_spoke_is_asked_aloud(self):
        """"if I spoke ask me by voice, if I did not, ask in writing"."""
        said = lambda: [a.args[0].get("metin") for a in self.speech.call_args_list if a.args[0]["op"] == "soyle"]
        self.assertIs(self.ask(True, "Evet, kapat")[0], True)
        self.assertEqual(said(), ["Windows'u kapatayım mı?"])
        self.assertIs(self.ask(True, "Hayır")[0], False)
        self.assertIs(self.ask(True, "tamam", "tamam")[0], True)               # a mere "tamam" is asked again
        self.assertIn("Evet mi, hayır mı?", said()[-1])
        self.assertIs(self.ask(True, "ne diyorsun", "bilmem ki")[0], False)    # no yes is a no

    def test_who_wrote_is_asked_in_writing(self):
        answer, c = self.ask(False, "B")
        self.assertEqual((answer, c.choices), ("B", ("A", "B")))
        self.speech.assert_not_called()
        c.start_voice.assert_not_called()

    def test_goodbye_understood_by_the_model_closes_without_a_word(self):
        c = self.c
        c.farewell, c.finish = Mock(), Mock()
        reply = panel.home_eller.LocalResult(status="done", message="Tamam", result="Görüşürüz.", bye=True)
        c.accept(reply)
        c.farewell.assert_called_once()
        c.finish.assert_not_called()

    def test_what_it_did_is_ticked_off_only_when_known(self):
        """"when it stops listening it goes away, one feels nothing happened"."""
        from istemci import Step
        c, told = self.c, []
        def fake(address, path, payload, timeout, *, progress, **_):
            for text, kind, worked in (("Bas: Yeni", "adim", None), ("Yaz: Ad = “A”", "adim", None), ("", "son", False), ("Bas: Kaydet", "adim", None)):
                step = Step(text)
                step.kind, step.worked = kind, worked
                progress(step)
            told.append((list(c.trail), c.running_step, c.find_phase()))
            return dict(status="done")
        c.ensure_wake = c.received = Mock()
        with patch.object(ha, "request", fake), patch.object(panel, "current_desktop", Mock(return_value="ultra")), patch.object(panel.threading, "Thread", side_effect=lambda target, **_: Mock(start=target)):
            c.start("/ask", dict(text="kaydet"))
        self.assertEqual(told, [([("Bas: Yeni", True), ("Yaz: Ad = “A”", False)], "Bas: Kaydet", "working")])

    def test_dictation_while_it_works(self):
        c = self.c
        c.busy, c.health, c.voice = True, False, None
        with patch.object(panel, "home_voice", Mock()):
            c.begin_dictation(dict(id=3, ad="Belge"))
        self.assertTrue(c.dictating)
        c.finish(dict(status="done", message="Tamam", result="Bitti.", speak="Bitti."))      # the work ends meanwhile
        self.assertTrue(c.dictating)
        self.speech.assert_not_called()

    def test_question_rejects_long_text_and_stops_capture(self):
        c = self.c
        c.question = ("Ad?", threading.Event(), [])
        c.start_voice(wake=False)
        c.voice_event(c.voice, dict(event="text", text="a"*4001))
        self.assertIsNone(c.voice)
        self.assertTrue(c.question)

    def test_start_typing_while_waiting_for_silence_cancels_follow_up(self):
        c = self.c
        c.converse("Tamam")
        c.show_entry()
        c.entry_requested = False
        self.complete()
        self.assertIsNone(c.voice)

    def test_close_then_reopen_while_request_runs_is_not_consent_to_listen(self):
        c = self.c
        c.busy = True
        c.close()
        c.open()
        c.received(0, "/ask", panel.home_eller.LocalResult(status="done", speak="Evet"), False)
        self.complete()
        self.stream.assert_not_called()

if __name__ == "__main__":
    unittest.main()
