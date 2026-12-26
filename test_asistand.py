"""python3 -B -m unittest test_asistand   -- the service against a scripted fake brain; no network, no account"""
import json, os, socket, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from io import BytesIO
import asistand as a
import istemci


class Pipe:
    """Same line protocol in a sandbox without Unix sockets."""
    def __init__(self, read, write):
        self.reader, self.writer = os.fdopen(read, "rb"), os.fdopen(write, "wb", buffering=0)

    def __enter__(self): return self
    def __exit__(self, *_): self.reader.close(); self.writer.close()
    def connect(self, path):
        if path != self.path:
            raise FileNotFoundError(path)
    def settimeout(self, _): pass
    def makefile(self, _): return self.reader
    def recv(self, size): return self.reader.read1(size)
    def sendall(self, data): self.writer.write(data)


def client(service, path):
    a, b = os.pipe()
    c, d = os.pipe()
    threading.Thread(target=service.serve, args=(Pipe(a, d),), daemon=True).start()
    pipe = Pipe(c, b)
    pipe.path = str(path)
    return pipe


FAKE = r'''
import json,sys
def out(o): print(json.dumps(o),flush=True)
def done(t): out({"type":"result","subtype":"success","result":t,"session_id":"s1"})
n=0
for line in sys.stdin:
    m=json.loads(line)
    if m["type"]!="user":
        if m["type"]=="control_request" and m["request"]["subtype"]=="interrupt": done("kesildi")
        continue
    t=m["message"]["content"][0]["text"].split("\n",1)[1]; n+=1
    def perm(tool,inp):
        out({"type":"control_request","request_id":"r%d"%n,"request":{"subtype":"can_use_tool","tool_name":tool,"input":inp}})
        return json.loads(sys.stdin.readline())["response"]["response"]
    if t=="değiştir": out({"type":"result","subtype":"success","result":"tamam","fis":"ses","geri":True})
    elif t=="sil": done(perm("Bash",{"command":"rm x"})["behavior"])
    elif t=="anahtar": done(perm("Bash",{"command":"cat ~/.config/corridor/a.key"})["behavior"])
    elif t=="soru": done(json.dumps(perm("AskUserQuestion",{"questions":[{"question":"renk?","options":[{"label":"mavi"}]}]})["updatedInput"]["answers"]))
    elif t=="uzun": out({"type":"assistant","message":{"content":[{"type":"tool_use","name":"Bash","input":{"command":"sleep 9"}}]}})
    elif t=="ol": sys.exit(1)
    elif t=="yarim": out({"type":"assistant","message":{"content":[{"type":"tool_use","name":"Bash","input":{"command":"mv a b"}}]}}); sys.exit(1)
    else: done("yanit "+t)
'''


class Service(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = self.dir / "s"
        self.patches = [patch.object(a, "HOME", self.dir), patch.object(a, "STATE", self.dir / "o.json"), patch.object(istemci, "SOCKET", path)]
        for p in self.patches: p.start()
        self.session = a.Session([sys.executable, "-c", FAKE])
        self.service = service = a.Service(self.session)
        try:
            server = socket.socket(socket.AF_UNIX)
            server.bind(str(path))
        except PermissionError:
            if "server" in locals():
                server.close()
            self.enterContext(patch.object(istemci.socket, "socket", lambda *_: client(service, path)))
            self.server = None
            return
        server.listen(4); self.server = server
        def loop():
            while True:
                try: conn, _ = server.accept()
                except OSError: return
                threading.Thread(target=service.serve, args=(conn,), daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()

    def tearDown(self):
        if self.server: self.server.close()
        self.session.stop()
        for p in self.patches: p.stop()

    def test_escape_before_sending(self):
        stop = threading.Event()
        stop.set()
        with patch.object(istemci.socket, "socket", return_value=MagicMock()) as factory:
            sock = factory.return_value.__enter__.return_value
            sock.makefile.return_value = BytesIO(b'{"t":"son","durum":"done","mesaj":"ok"}\n')
            result = istemci.ask("bu pencereyi kapat", cancel=stop)
            sock.sendall.assert_not_called()
            self.assertEqual(result["durum"], "cancelled")

    def test_answer_and_memory(self):
        self.assertEqual(istemci.ask("selam")["sonuc"], "yanit selam")
        self.assertEqual(json.loads((self.dir / "o.json").read_text())["id"], "s1")

    def test_undo_belongs_to_one_receipt_even_across_restart(self):
        first = istemci.ask("değiştir")["geri_id"]
        second = istemci.ask("değiştir")["geri_id"]
        self.assertNotEqual(first, second)
        self.assertEqual(istemci.ask("Geri al", undo=first)["durum"], "error")
        self.assertEqual(istemci.ask("Geri al", undo=second)["durum"], "done")
        self.assertEqual(istemci.ask("Geri al", undo=second)["durum"], "error")
        last = istemci.ask("değiştir")["geri_id"]
        self.session.stop()
        self.assertEqual(istemci.ask("Geri al", undo=last)["durum"], "error")

    def test_full_disk_after_answer(self):
        with patch.object(Path, "replace", side_effect=OSError(28, "disk")):
            answer = istemci.ask("x")
        self.assertEqual(answer["sonuc"], "yanit x")
        self.assertIn("kaydedilemedi", str(answer))
        self.assertEqual(istemci.ask("y")["sonuc"], "yanit y")

    def test_bad_state_and_long_idle(self):
        a.STATE.write_text('{"turns":"x","id":123}')
        self.assertFalse(a.Session().state)
        istemci.ask("x")
        old = self.session.proc
        with patch.object(a, "now", return_value=10**10, create=True):
            self.assertEqual(istemci.ask("y")["sonuc"], "yanit y")
        self.assertIsNot(old, self.session.proc)
        self.assertEqual(self.session.state["turns"], 1)

    def test_session_age_ignores_wall_clock(self):
        istemci.ask("x")
        old = self.session.proc
        with patch.object(a.time, "time", return_value=10**10):
            istemci.ask("y")
        self.assertIs(old, self.session.proc)
        with patch.object(a, "TURNS", 2):
            istemci.ask("z")
        self.assertIsNot(old, self.session.proc)

    def test_silent_brain_is_retired_without_replay(self):
        req = a.Request(self.session, Mock())
        with patch.object(a, "SILENCE", .05, create=True):
            reply = req.run("uzun", "typed", "", seconds=.5)
        self.assertEqual(reply["durum"], "error")
        self.assertIn("süre doldu", reply["mesaj"])
        self.assertFalse(self.session.alive())
        self.assertEqual(istemci.ask("y")["sonuc"], "yanit y")

    def test_long_keyboard_input_keeps_its_time(self):
        req = a.Request(self.session, Mock())
        req.steps = []
        clock = [0]
        def events():
            block = dict(type="tool_use", name="mcp__masaustu__klavye", input={"metin": "x"*16000})
            yield dict(type="assistant", message=dict(content=[block]))
            clock[0] = 200
            yield dict(type="progress")
            yield dict(type="result", result="bitti")
        self.session.lines = Mock()
        self.session.lines.get.side_effect = events()
        with patch.object(a, "now", lambda: clock[0]):
            self.assertEqual(req.follow(1500)["durum"], "done")

    def test_long_command_keeps_its_time_after_approval(self):
        req = a.Request(self.session, Mock())
        req.steps, req.settle = [], Mock()
        clock = [0]
        def events():
            yield dict(type="assistant", message=dict(content=[dict(type="tool_use", name="Bash", sure=600)]))
            yield dict(type="control_request", request_id="x", request=dict(subtype="can_use_tool"))
            clock[0] = 300
            yield dict(type="control_response")
            yield dict(type="result", result="bitti")
        self.session.lines = Mock()
        self.session.lines.get.side_effect = events()
        with patch.object(a, "now", lambda: clock[0]):
            self.assertEqual(req.follow(1500)["sonuc"], "bitti")

    def test_empty_result_is_not_success(self):
        req = a.Request(self.session, Mock())
        self.session.lines.put(dict(type="result", result=""))
        self.assertEqual(req.follow(1)["durum"], "error")

    def test_stop_when_another_writer_keeps_the_pipe_open(self):
        read, write = os.pipe()
        proc = self.session.proc = Mock()
        proc.stdout = os.fdopen(read, "rb")
        reader = threading.Thread(target=self.session.read, args=(proc, self.session.lines), daemon=True)
        reader.start()
        os.write(write, b'{"type":"asama"}\n{')
        self.session.lines.get(timeout=1)
        time.sleep(.03)
        release = threading.Timer(.7, os.close, (write,))
        release.start()
        try:
            start = time.monotonic()
            self.session.stop()
            self.assertLess(time.monotonic() - start, .4)
        finally:
            if release.is_alive():
                release.cancel()
                try: os.close(write)
                except OSError: pass
            reader.join(1)

    def test_stalled_pipe_write_is_bounded(self):
        self.session.command = [sys.executable, "-c", "import time; time.sleep(2)"]
        start = time.monotonic()
        with patch.object(a, "WRITE_TIMEOUT", .05, create=True):
            self.session.start()
            with self.assertRaises(OSError):
                self.session.send({"data": "x"*500000})
        self.assertLess(time.monotonic() - start, 1)

    def test_two_panels_cannot_cancel_each_other(self):
        owner = self.service.current = a.Request(self.session, Mock())
        with self.service.busy, MagicMock() as conn:
            data = b'{"op":"ask","text":"z"}\n{"op":"dur"}\n'
            conn.makefile.return_value = BytesIO(data)
            conn.recv.side_effect = [data, b""]
            self.service.serve(conn)
        self.assertFalse(owner.cancelled.is_set())
        for i in range(500):
            owner.reply(str(i), True)
        self.assertFalse(owner.replies)

    def test_silent_and_oversize_clients(self):
        for line in (b"", b"x"*90000):
            conn = MagicMock()
            conn.recv.side_effect = [line, b""]
            self.service.serve(conn)
            conn.settimeout.assert_called()

    def test_restart_does_not_repeat_order(self):
        for tail in (b"", b'{"t":"so', ConnectionResetError()):
            sock = MagicMock()
            sock.__enter__.return_value = sock
            if isinstance(tail, bytes):
                sock.makefile.return_value = BytesIO(b'{"t":"ilerleme","metin":"adim"}\n' + tail)
            else:
                sock.makefile.side_effect = tail
            with patch.object(istemci.socket, "socket", return_value=sock):
                reply = istemci.ask("yap")
            self.assertEqual(reply["durum"], "error")
            self.assertIn("bilinmiyor", reply["mesaj"])
            sock.sendall.assert_called_once()

    def test_approval(self):
        self.assertEqual(istemci.ask("sil", confirm=lambda *_: True)["sonuc"], "allow")
        self.assertEqual(istemci.ask("sil", confirm=lambda *_: False)["sonuc"], "deny")

    def test_secrets_never_ask(self):
        asked = []
        self.assertEqual(istemci.ask("anahtar", confirm=lambda *x: asked.append(x) or True)["sonuc"], "deny")
        self.assertFalse(asked)

    def test_question(self):
        self.assertEqual(json.loads(istemci.ask("soru", question=lambda *_: "yeşil")["sonuc"]), {"renk?": "yeşil"})

    def test_stop_then_continue(self):
        stop = threading.Event(); threading.Timer(.4, stop.set).start(); start = time.time()
        self.assertEqual(istemci.ask("uzun", cancel=stop)["durum"], "cancelled"); self.assertLess(time.time() - start, 3)
        self.assertEqual(istemci.ask("b")["sonuc"], "yanit b")

    def test_old_approval_cannot_reach_new_session(self):
        from unittest.mock import Mock
        req = a.Request(self.session, Mock())
        self.session.answer = Mock()
        def permit(*args):
            self.session.proc = Mock()
            self.session.proc.poll.return_value = 1
            return {"behavior": "allow"}
        req.permission = permit
        req.settle("y1", {}, self.session.proc)
        self.session.answer.assert_not_called()

    def test_stopped_session_closes_streams(self):
        self.session.start()
        proc = self.session.proc
        self.session.stop()
        self.assertTrue(proc.stdin.closed and proc.stdout.closed)

    def test_dead_brain_is_restarted(self):
        self.assertEqual(istemci.ask("x")["durum"], "done")
        self.session.proc.kill(); self.session.proc.wait()
        self.assertEqual(istemci.ask("y")["sonuc"], "yanit y")

    def test_started_work_is_not_repeated(self):
        """Found by a review: a brain that died after a step got the whole request again."""
        istemci.ask("merhaba"); steps = []
        reply = istemci.ask("yarim", progress=steps.append)
        self.assertEqual(reply["durum"], "error"); self.assertIn("mv a b", reply["mesaj"]); self.assertEqual(len([x for x in steps if x == "İş yapılıyor"]), 1)
        self.assertEqual(istemci.ask("yine")["sonuc"], "yanit yine")

    def test_silence_is_explained(self):
        lines = []; real = a.time.monotonic; start = real()
        cancel = threading.Event(); threading.Timer(1.5, cancel.set).start()
        with patch.object(a.time, "monotonic", lambda: start + (real() - start) * 20): istemci.ask("uzun", cancel=cancel, progress=lines.append)
        self.assertTrue(any("İş yapılıyor · " in x for x in lines), lines)
        self.assertEqual(istemci.status()["servis"], "çalışıyor")
        with patch.object(istemci, "SOCKET", self.dir / "yok"): self.assertEqual(istemci.status()["servis"], "cevap vermiyor")

    def test_busy(self):
        stop = threading.Event()
        t = threading.Thread(target=istemci.ask, args=("uzun",), kwargs=dict(cancel=stop)); t.start(); time.sleep(.4)
        self.assertEqual(istemci.ask("z")["durum"], "error"); stop.set(); t.join(5)

    def test_busy_questions_leave_the_owner_and_undo_alone(self):
        stop, running = threading.Event(), threading.Event()
        t = threading.Thread(target=istemci.ask, args=("uzun",), kwargs=dict(cancel=stop, progress=lambda _: running.set()))
        t.start()
        try:
            self.assertTrue(running.wait(2))
            owner = self.service.current
            self.service.undo_id, self.service.undo_proc = "önceki", self.session.proc
            bat = self.dir / "BAT0"
            bat.mkdir()
            (bat / "capacity").write_text("63")
            (bat / "status").write_text("Charging")
            with patch.object(a.hizli, "POWER", self.dir), patch.object(a.time, "strftime", return_value="Saat 14:02."), patch.object(self.session, "send") as send:
                self.assertEqual(istemci.ask("Saat kaç?")["sonuc"], "Saat 14:02.")
                self.assertEqual(istemci.ask("Pil ne kadar?")["sonuc"], "Pil %63, şarj oluyor.")
                for text in ("Saat kaç ve sesi aç", "geri al", "terminal aç", "yerel modele geç"):
                    self.assertIn("uzun", istemci.ask(text)["mesaj"])
                send.assert_not_called()
            self.assertTrue(self.service.busy.locked())
            self.assertIs(self.service.current, owner)
            self.assertFalse(owner.cancelled.is_set())
            self.assertEqual((self.service.undo_id, self.service.undo_proc), ("önceki", self.session.proc))
        finally:
            stop.set()
            t.join(3)

    def test_spoken(self):
        self.assertEqual(a.spoken("**Pil:** %80\n\n- [site](https://a.b/c)\n- `df -h` ✅"), "Pil: %80\nsite\ndf -h")
        self.assertEqual(a.spoken("2 * 3 = 6, dosya_adi.txt"), "2 * 3 = 6, dosya_adi.txt")

    def test_code_is_never_read_aloud(self):
        for tool, words in (("zorin", "Zorin'de bir komut"), ("windows", "Windows'ta bir komut"), ("sunucu", "Sunucuda bir komut")):
            said = a.spoken_question("mcp__masaustu__" + tool, {"eylem": "komut", "komut": "python3 - <<'EOF'\nimport os"})
            self.assertTrue(said.startswith(words), said)
            self.assertNotIn("import", said)

    def test_steps_are_shown_without_commands(self):
        for tool, data in (("Bash", {"command": "ls -la ~/x"}), ("mcp__masaustu__zorin", {"eylem": "komut", "komut": "python3 -c 'x'"}), ("mcp__masaustu__sunucu", {"komut": "nvidia-smi"})):
            for words in (a.step_words(tool, data), a.describe(tool, data)):
                self.assertNotRegex(words, "ls -la|python3|nvidia|komut")
        self.assertEqual(a.step_words("mcp__masaustu__ac", {"ne": "Brave"}), "Açılıyor · Brave")

    def test_describe(self):
        self.assertEqual(a.describe("mcp__masaustu__ac", {"ne": "Brave"}), "Açılıyor · Brave")
        for text in ("cat ~/.ssh/id", "cp a.key b", "cat ~/.codex/auth.json"): self.assertTrue(a.forbidden("Bash", {"command": text}))
        for text in ("ls ~/keynote", "cat notlar.txt"): self.assertFalse(a.forbidden("Bash", {"command": text}))


if __name__ == "__main__":
    unittest.main()
