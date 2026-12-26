"""Canlı masaüstü ve donanım gerektirmeyen testler."""
import base64
import errno
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import masaustu_mcp as m

m.own_cursor = m.points_only = lambda *_: False
m.board_look = lambda *_: {}
serious, m.serious = m.serious, lambda *_: None         # it looks at the real screen; has a test of its own


def rpc(method, **params):
    return dict(jsonrpc="2.0", method=method, params=params, id=1)


def box(x, y, w, h):
    return dict(x=x, y=y, width=w, height=h)


def node(**kwargs):
    return dict(type="con", id=17, app_id="Editor", pid=55, focused=True, rect=box(10, 30, 800, 600),
                deco_rect={"height": 20}, foreign_toplevel_identifier="win17") | kwargs


def tree(win, ws="2"):
    space = dict(type="workspace", name=ws, rect=box(0, 0, 1000, 700), floating_nodes=[win])
    return {"nodes": [{"type": "output", "nodes": [space]}]}


class Hints(unittest.TestCase):
    def test_marked_cells_are_the_only_choices(self):
        plain, dot, moved = [b"\x10\x80\x20"] * 100, [b"\x00\x40\x00"] * 9 + [b"\x10\x80\x20"] * 91, [b"\xff\xff\xff"] * 60 + [b"\x10\x80\x20"] * 40
        before = {(c, r): plain for c in range(8) for r in range(8)}
        after = {**before, (3, 2): dot, (4, 3): dot, (2, 4): moved}
        self.assertEqual(m.hints(before, after, "c4", False), ["d6", "e5"])
        self.assertEqual(m.hints(before, after, "f5", True), ["d4", "e3"])


class OwnWindow(unittest.TestCase):
    def test_the_shadow_is_taken_off(self):
        """A window that draws its own frame comes with its shadow: every place in the picture was off by it."""
        wide, high = 40, 30
        rows = [[(0, 0, 0)] * (wide + 32) for _ in range(high + 42)]
        for y in range(high):
            for x in range(wide):
                rows[y + 10][x + 16] = (x, y, 9)
        raw = b"P6 %d %d 255\n" % (wide + 32, high + 42) + b"".join(bytes(p) for r in rows for p in r)
        with patch.object(m, "command", return_value=raw):
            w, h, body = m.window_shot("t", [5, 5, wide, high], 1)
        self.assertEqual((w, h, tuple(body[:3]), tuple(body[-3:])), (wide, high, (0, 0, 9), (wide - 1, high - 1, 9)))

    def test_cells_are_named_both_ways(self):
        said = m.told_cells({"açık": ["e1"], "koyu": ["a8"]})
        self.assertIn("a1 sol alttaysa: açık renkli e1; koyu renkli a8", said)
        self.assertIn("ters=true ver): açık renkli d8; koyu renkli h1", said)


class Serious(unittest.TestCase):
    """A place in a picture and a key have no name: what they press is looked up at the last moment."""

    def ask(self, item, order="altinda", title="Gmail", **a):
        with patch.object(m, "eye", **({"side_effect": item} if isinstance(item, Exception) else {"return_value": {"oge": item}})):
            serious(a, {"op": order}, title)

    def test_send_is_not_pressed_unasked(self):
        for name in ("Gönder", "Send", "Gönder (Ctrl-Enter)", "Hemen Al", "Sil", "İlet", "Öde"):
            for order in ("altinda", "odaktaki"):
                with self.assertRaisesRegex(m.Hata, "ONAY GEREKLİ: " + name[:4]):
                    self.ask(dict(ad=name, rol="button"), order)

    def test_ordinary_things_are(self):
        for name in ("Yeni ileti", "Gönderilenler", "Konu", "Ara", "e4"):
            self.ask(dict(ad=name, rol="button"))
        self.ask(dict(ad="Gönderilecek adres", rol="entry"))
        self.ask(None, title="Analysis board")
        self.ask(None, "odaktaki")

    def test_unknown_in_a_mail_window_is_asked(self):
        for item in (None, m.Hata("göz kapalı")):
            with self.assertRaisesRegex(m.Hata, "ONAY GEREKLİ: [?]"):
                self.ask(item)

    def test_a_yes_counts_for_that_button_only(self):
        self.ask(dict(ad="Gönder", rol="button"), onayli="Gönder")
        with self.assertRaises(m.Hata):
            self.ask(dict(ad="Sil", rol="button"), onayli="Gönder")

    def test_the_model_cannot_say_yes_itself(self):
        with self.assertRaises(m.Hata):
            m.validate("fare", dict(eylem="tikla", x=1, y=1, onayli="Gönder"))


class Schemas(unittest.TestCase):
    def test_actionable_errors(self):
        for name, args, fix in [
                ("klavye", dict(metin="Enter"), "tuslar"),
                ("sayfa", dict(eylem="islem", islem="geri", adres="example.org"), "yeni_sekme"),
                ("pencere", dict(eylem="geri"), "durum"),
                ("sayfa", dict(eylem="sonraki_sekme"), "islem")]:
            with self.subTest(name=name), self.assertRaisesRegex(m.Hata, fix):
                m.validate(name, args)
        m.validate("klavye", dict(metin="Enter", aynen=True))

    def test_examples(self):
        cases = dict(durum={}, ekran={"pencere": 1, "bolge": [0, 2, 20, 10]},
                     fare=dict(eylem="surukle", x=1, y=2, x2=7, y2=8), klavye={"metin": "İyi günler\n"},
                     pencere=dict(id=1, eylem="tasi", masaustu=3), masaustu=dict(eylem="git", numara="home"),
                     ac={"ne": "Uçbirim"}, sayfa=dict(eylem="yaz", alan="Ara", yazi="Çağrı", enter=True),
                     arayuz=dict(eylem="bas", pencere=17, sira=1), kapi=dict(ad="zorin", eylem="kapat"),
                     kamera={"kaynak": "laptop"}, ses=dict(yuzde=0, sessiz=False), parlaklik=dict(yuzde=100),
                     bildirim=dict(metin="Test"), sunucu=dict(komut="uptime"), bekle=dict(sure=5), duzen=dict(eylem="ac", ad="ders modu"), windows=dict(eylem="ac", ne="calculator"), zorin=dict(eylem="bas", oge=["1", "+"], pencere="Calculator"),
                     yap=dict(amac="Edirne'yi ara", kip="goster"), tikla=dict(oge="Kaydet"), goster=dict(oge="27", sekil="yanlis", duzeltme="15"), pano=dict(eylem="yaz", metin=""))
        self.assertEqual(set(cases), set(m.TOOLS))
        for name, args in cases.items():
            with self.subTest(name=name):
                m.validate(name, args)
                self.assertFalse(m.TOOLS[name]["inputSchema"]["additionalProperties"])
                with self.assertRaises(m.Hata):
                    m.validate(name, args | {"fazla": "x"})
                hints = m.TOOLS[name]["annotations"]
                self.assertEqual(hints["readOnlyHint"], name in ("durum", "ekran", "kamera", "bekle", "goster"))
                if name in ("pencere", "kapi", "fare", "sayfa", "arayuz", "klavye"):
                    self.assertTrue(hints["destructiveHint"])

    def test_clipboard_undo_restores_the_whole_text(self):
        old = "ç" * 65536 + "son"
        with patch.dict(m.NOTE), patch.object(m, "command", side_effect=lambda *a, **k: b"text/plain\n" if "--list-types" in a else old.encode()) as run:
            m.settings("pano", dict(eylem="yaz", metin="yeni"))
            name, args = m.NOTE["geri"]
            m.validate(name, args)
            m.settings(name, args)
            self.assertTrue(run.call_args.kwargs["data"] == old.encode())

    def test_unrestorable_text_is_not_overwritten(self):
        with patch.dict(m.NOTE), patch.object(m, "command", side_effect=[b"text/plain\n", b"x\0y"]) as run:
            with self.assertRaises(m.Hata):
                m.settings("pano", dict(eylem="yaz", metin="yeni"))
            self.assertEqual(run.call_count, 2)

    def test_empty_or_picture_clipboard_can_be_written(self):
        for kinds in (m.Hata("Nothing is copied"), b"image/png\n"):
            with self.subTest(kinds=kinds), patch.dict(m.NOTE, clear=True), patch.object(m, "command", side_effect=[kinds, b""]) as run:
                self.assertIn("güncellendi", m.settings("pano", dict(eylem="yaz", metin="yeni")))
                self.assertEqual(run.call_args.args[0], "wl-copy")
                self.assertNotIn("geri", m.NOTE)

    def test_lines_for_windows_go_to_its_helper(self):
        n = dict(id=5, app_id="corridor-windows", name="Windows")
        with patch.object(m, "focused", return_value=n), patch.object(m, "guest", return_value="Tamam") as guest, patch.object(m, "accessible_root") as root:
            m.keyboard(dict(metin="bir\niki"))
            self.assertEqual(guest.call_args.args[0]["windows"]["metin"], "bir\niki")
            root.assert_not_called()

    def test_brightness_is_compared(self):
        for read, fine in ((60, True), (61, True), (100, False)):
            job = Mock(); job.settings.side_effect = [dict(percent=100), dict(percent=read)]
            with patch.object(m.home_tools, "Job", return_value=job), patch.dict(m.NOTE, clear=True):
                if fine: self.assertIn(str(read), m.settings("parlaklik", dict(yuzde=60))); self.assertEqual(m.NOTE["geri"], ["parlaklik", dict(yuzde=100)])
                else:
                    with self.assertRaisesRegex(m.Hata, "%60 istendi, okunan %100"): m.settings("parlaklik", dict(yuzde=60))
                    self.assertEqual(m.NOTE, {})

    def test_find_board(self):
        def picture(left, top, size, colours, pieces=(), marked=()):
            w, h = 900, 700; data = bytearray(bytes((40, 40, 45)) * w * h)
            def fill(x, y, dx, dy, c):
                for row in range(y, y+dy): data[(row*w+x)*3:(row*w+x+dx)*3] = bytes(c) * dx
            for r in range(8):
                for c in range(8): fill(left+c*size, top+r*size, size, size, colours[(r+c) % 2])
            for r, c in marked: fill(left+c*size, top+r*size, size, size, (245, 246, 130))
            for r, c in pieces: fill(left+c*size+size//5, top+r*size+size//6, size*3//5, size*2//3, (250, 250, 250))
            return m.rgb(bytes(data), w, h)
        full = [(r, c) for r in range(8) for c in range(8)]
        for colours in (((235, 236, 208), (115, 149, 82)), ((240, 217, 181), (181, 136, 99))):
            for left, top, size, pieces in ((120, 60, 70, ()), (33, 90, 44, full), (300, 12, 60, full[:16] + full[48:])):
                with self.subTest(size=size): self.assertTrue(all(abs(a-b) <= 3 for a, b in zip(m.find_board(picture(left, top, size, colours, pieces)), [left, top, left+8*size, top+8*size, 8, 8])))
        for marked in ([(0, 1), (2, 2)], [(7, 3), (7, 4)], [(0, 0), (7, 7)]):           # A marked square on the top rank moved the board by one
            self.assertTrue(all(abs(a-b) <= 3 for a, b in zip(m.find_board(picture(120, 60, 70, colours, full[:16] + full[48:], marked)), [120, 60, 680, 620, 8, 8])), marked)
        self.assertIsNone(m.find_board(m.rgb(bytes((90, 90, 90)) * 900 * 700, 900, 700)))

    def test_which_squares_hold_a_piece(self):
        green, white, black, dot = b"\x10\x80\x20", b"\xf9\xf9\xf9", b"\x20\x20\x20", b"\x00\x40\x00"
        self.assertEqual([m.piece_in([green] * 70 + [c] * 30) for c in (white, black, green)], ["açık", "koyu", None])
        light = b"\xeb\xec\xd0"
        self.assertEqual(m.piece_in([light] * 30 + [black] * 10 + [white] * 60), "açık")       # a white pawn on a light square
        self.assertIsNone(m.piece_in([green] * 86 + [dot] * 14))
        def cell(grid, spot, *_): return [green] * 60 + [white if spot[1] > 700 else black if spot[1] < 250 else green] * 40
        with patch.object(m, "cell_picture", side_effect=cell):
            found = m.pieces([0, 0, 800, 800, 8, 8], None, None)
        self.assertEqual((found["koyu"][0], len(found["koyu"]), found["açık"][-1], len(found["açık"])), ((0, 0), 16, (7, 7), 8))

    def test_a_move_that_did_not_happen(self):
        empty, piece, dot = [b"\x10\x80\x20"] * 100, [b"\xff\xff\xff"] * 60 + [b"\x10\x80\x20"] * 40, [b"\x00\x40\x00"] * 8 + [b"\x10\x80\x20"] * 92
        ring = [b"\x10\x80\x20"] * 80 + [b"\x00\x20\x00"] * 20
        self.assertGreater(m.changed_share(empty, piece), .12); self.assertLess(m.changed_share(empty, dot), .12); self.assertEqual(m.changed_share(empty, empty), 0)
        frame = dict(sock="s", cid=None, layout={"e": [0, 0, 1500, 938]}, rect=[0, 0, 1500, 938], region=[0, 0, 1500, 938], pixels=[1500, 938], izgara=[254, 228, 812, 786, 8, 8])
        move = dict(eylem="surukle", hucre="g5", hucre2="b5")
        for after, fine in ((piece, True), (dot, False)):
            with patch.dict(os.environ, SWAYSOCK="s"), patch.dict(sys.modules, freefall_pointer=Mock()), patch.object(m, "outputs", return_value=frame["layout"]), patch.object(m, "page_now", return_value=None), \
                    patch.object(m, "cell_picture", side_effect=[empty, piece if fine else empty, after] + [empty] * 66 + [empty, empty, after] + [empty] * 200), patch.object(m.time, "sleep"):
                if fine: self.assertRegex(m.mouse(move, frame), "g5 → b5")
                else:
                    with self.assertRaisesRegex(m.Hata, "g5 → b5 OLMADI.*g5 karesi BOŞ.*başka bir hamle"): m.mouse(move, frame)
                    with self.assertRaisesRegex(m.Hata, "taşı BIRAK, 2 kez"): m.mouse(move, frame)
                    with self.assertRaisesRegex(m.Hata, "BAŞKA bir karedeki"): m.mouse(move, frame)
        # The same with two clicks: g5 is picked up, then b5 stays as it was.
        with patch.dict(os.environ, SWAYSOCK="s"), patch.dict(sys.modules, freefall_pointer=Mock()), patch.object(m, "outputs", return_value=frame["layout"]), patch.object(m, "page_now", return_value=None), \
                patch.object(m, "cell_picture", side_effect=[piece, empty, dot] + [piece] * 65), patch.object(m.time, "sleep"):
            frame.pop("takilan", None)
            m.mouse(dict(eylem="tikla", hucre="g5"), frame); self.assertEqual(frame["secili"][0], "g5")
            with self.assertRaisesRegex(m.Hata, "g5 → b5 OLMADI.*kurala aykırı"): m.mouse(dict(eylem="tikla", hucre="b5"), frame)
            self.assertNotIn("secili", frame)
        # The new place got a ring, but the piece still stands where it was. And a second own piece is only picked up.
        with patch.dict(os.environ, SWAYSOCK="s"), patch.dict(sys.modules, freefall_pointer=Mock()), patch.object(m, "outputs", return_value=frame["layout"]), patch.object(m, "page_now", return_value=None), \
                patch.object(m, "cell_picture", side_effect=[empty, piece, ring, piece] + [piece] * 65 + [piece, piece]), patch.object(m.time, "sleep"):
            frame.pop("takilan", None)
            with self.assertRaisesRegex(m.Hata, "g5 → b5 OLMADI: taş yerinden"): m.mouse(move, frame)
            m.mouse(dict(eylem="tikla", hucre="g5"), frame); m.mouse(dict(eylem="tikla", hucre="c5"), frame)
            self.assertEqual(frame["secili"][0], "c5")

    def test_cells(self):
        board = [254, 228, 812, 786, 8, 8]
        at = lambda **k: (lambda a: (a["x"], a["y"], a.get("x2"), a.get("y2")))(m.cells(dict(eylem="tikla", izgara=board, **k)))
        self.assertEqual(at(hucre="e7"), (568, 333, None, None)); self.assertEqual(at(hucre="5,2"), at(hucre="E7")); self.assertEqual(at(hucre="d2", ters=True), at(hucre="e7"))
        move = dict(eylem="surukle", izgara=board, hucre="e7", hucre2="e5"); m.validate("fare", move); self.assertEqual(m.cells(move)["y2"], 472)
        for bad in (dict(hucre="i9"), dict(hucre="9,1"), {}, dict(hucre="0,1")):
            with self.assertRaises(m.Hata): at(**bad)
        with self.assertRaises(m.Hata): m.validate("fare", dict(eylem="surukle", izgara=board, hucre="e7"))
        with self.assertRaises(m.Hata): m.validate("fare", dict(eylem="tikla", x=5))

    def test_reject(self):
        for name, args in [
            ("eksik", {}), ("durum", []), ("ses", {"sessiz": 1}), ("ses", {"yuzde": True}),
            ("parlaklik", {"yuzde": 101}), ("ekran", {"bolge": [0, 0, 0, 5]}), ("ekran", {"bolge": [0, 1, 2]}),
            ("ekran", {"pencere": "1; kill"}), ("fare", dict(eylem="tikla", x=-1, y=1)),
            ("fare", dict(eylem="surukle", x=1, y=2, x2=3)), ("fare", dict(eylem="git", x=1, y=2, miktar=5)),
            ("klavye", {}), ("klavye", dict(metin="a", tuslar="ctrl+l")), ("klavye", dict(tuslar="ctrl+--")),
            ("klavye", dict(metin="\0")), ("pencere", dict(id=17, eylem="tasi")),
            ("masaustu", dict(eylem="git")), ("masaustu", dict(eylem="yeni", numara="home")),
            ("sayfa", dict(eylem="oku", enter=True)), ("sayfa", dict(eylem="yaz", alan="x")),
            ("arayuz", dict(pencere=17, eylem="yaz", ad="ok")), ("arayuz", dict(pencere=17, eylem="bas")),
            ("pano", dict(eylem="oku", metin="a")), ("kamera", {"kaynak": "ir"}),
            ("kapi", dict(ad="linux", eylem="ac")), ("ac", dict(ne="x"*4097)),
        ]:
            with self.subTest(name=name, args=args), self.assertRaises(m.Hata):
                m.validate(name, args)

    def test_turkish(self):
        names = {"a": ["Çalışma Alanı"], "b": ["Çağrı"], "c": ["Görüntüleyici"]}
        for query, answer in [("CALISMA ALANI", "a"), ("cağrı", "b"), ("GORUNTULEYCI", "c"), ("ÇALIŞ", "a")]:
            self.assertEqual(m.choose(query, names), answer)
        for q in ["xyz", "!!!", "çağ"]:
            with self.assertRaises(m.Hata):
                m.choose(q, names | {"d": ["Çağdaş"]})
        self.assertEqual(m.choose("Çağrı", names | {"d": ["Çağrı Ayarları"]}), "b")


class Protocol(unittest.TestCase):
    def test_worker_frame_handoff(self):
        frame = {}
        data = {"cid": 17, "pixels": [640, 480]}
        result = m.image(b"\xff\xd8image\xff\xd9", "örnek")
        with patch.object(m.sp, "Popen") as start:
            p = start.return_value.__enter__.return_value
            p.returncode = 0
            p.communicate.return_value = (json.dumps(dict(frame=data, content=result)), None)
            reply = m.handle(rpc("tools/call", name="ekran", arguments={"pencere": 17}), frame)
            self.assertEqual(reply["result"], dict(content=result, isError=False))
            self.assertEqual(frame, data)
            m.handle(rpc("tools/call", name="fare", arguments=dict(x=1, y=2, eylem="git")), frame)
            self.assertEqual(json.loads(p.communicate.call_args.args[0])[2], data)
            m.handle(rpc("tools/call", name="ekran", arguments={"bolge": [1]}), frame)
            self.assertFalse(frame)

    def test_stdio(self):
        messages = [rpc("initialize", protocolVersion="2025-06-18"),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"}, rpc("tools/list"),
                    rpc("tools/call", name="ses", arguments={"yuzde": 200}),
                    rpc("tools/call", name="fare", arguments=dict(eylem="git", x=0, y=0)),
                    rpc("olmayan"), rpc("ping") | {"id": "son"}]
        data = "{\n" + "\n".join(map(json.dumps, messages)) + "\n"
        env = dict(os.environ, SWAYSOCK="/olmayan/test.sock", WAYLAND_DISPLAY="test")
        env.pop("LD_PRELOAD", None)
        out = subprocess.run([sys.executable, "-B", m.__file__], input=data, capture_output=True,
                             text=True, timeout=5, check=True, env=env)
        errors, init, listing, invalid, noframe, unknown, ping = map(json.loads, out.stdout.splitlines())
        self.assertEqual(errors["error"]["code"], -32700)
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(list(m.TOOLS.values()), listing["result"]["tools"])
        for response in (invalid, noframe):
            self.assertTrue(response["result"]["isError"])
            self.assertEqual(response["result"]["content"][0]["type"], "text")
        self.assertIn("görüntüsü", noframe["result"]["content"][0]["text"])
        self.assertEqual(unknown["error"]["code"], -32601)
        self.assertEqual(ping, dict(jsonrpc="2.0", id="son", result={}))
        self.assertEqual(out.stderr, "")

    def test_server_death_stops_worker_and_its_children(self):
        with tempfile.TemporaryDirectory() as d:
            script = m.Path(d) / "fake.py"
            script.write_text(f"""import sys, subprocess, time
sys.path.insert(0, {str(m.ROOT)!r})
import masaustu_mcp as m
def work(*args):
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(.5); open('child', 'w').close()"])
    open("first", "w").close()
    time.sleep(.5)
    open("second", "w").close()
if "--worker" in sys.argv:
    m.worker = work
    m.run_worker()
else:
    m.__file__ = __file__
    m.isolated("durum", {{}}, {{}})
""")
            with subprocess.Popen([sys.executable, "-B", script], cwd=d, start_new_session=True) as server:
                for _ in range(200):
                    if (script.parent / "first").exists():
                        break
                    m.time.sleep(.01)
                server.kill()
                server.wait()
            self.assertTrue((script.parent / "first").exists())
            m.time.sleep(.7)
            self.assertFalse((script.parent / "second").exists())
            self.assertFalse((script.parent / "child").exists())

    def test_keyboard_timeout_includes_keymap_changes_and_caller(self):
        import yerel_beyin as y
        with patch.object(m.sp, "Popen") as start, patch.object(y.Tools, "start"):
            p = start.return_value.__enter__.return_value
            p.returncode = 0
            p.communicate.return_value = (b'{"content":[]}', None)
            tools = y.Tools()
            tools.proc = Mock()
            tools.proc.poll.return_value = None
            tools.ask = Mock(return_value={"content": [m.text("ok")]})
            for size in (1, 16000):
                args = dict(metin="x"*size)
                m.isolated("klavye", args, {})
                seconds = p.communicate.call_args.kwargs["timeout"]
                tools.call("klavye", args)
                self.assertGreater(seconds, size * .004 + (size // 47 + 1) * .12)
                self.assertGreater(tools.ask.call_args.args[2], seconds)
                if size == 1:
                    self.assertLessEqual(seconds, 45)

    def test_timeout_and_environment(self):
        popen = subprocess.Popen

        def slow(cmd, **kwargs):
            self.assertNotIn("LD_PRELOAD", kwargs["env"])
            self.assertTrue(kwargs["start_new_session"])
            return popen([sys.executable, "-B", "-c", "import time; time.sleep(5)"], **kwargs)

        with (patch.dict(os.environ, LD_PRELOAD="test"), patch.dict(m.TIMEOUT, durum=.08),
              patch.object(m.sp, "Popen", side_effect=slow)):
            result = m.handle(rpc("tools/call", name="durum"), {})["result"]
        self.assertTrue(result["isError"])
        self.assertIn("zaman aşımı", result["content"][0]["text"])
        self.assertEqual(m.handle(rpc("ping"), {})["result"], {})

    def test_no_side_effects_for_notifications_and_bad_calls(self):
        with patch.object(m, "isolated") as run:
            msg = rpc("tools/call", name="kamera", arguments={"kaynak": "laptop"})
            msg.pop("id")
            self.assertIsNone(m.handle(msg, {}))
            self.assertEqual(m.handle([], {})["error"]["code"], -32600)
            self.assertTrue(m.handle(rpc("tools/call", name="bilinmeyen"), {})["result"]["isError"])
            run.assert_not_called()


@patch.dict(os.environ, SWAYSOCK="fake")
class Coordinates(unittest.TestCase):
    def setUp(self):
        self.layout = {"screen": [-100, 0, 1600, 900, 1.5, "normal", "2"]}
        self.frame = dict(sock="fake", cid=None, rect=[-100, 0, 1600, 900], layout=self.layout,
                          pixels=[1500, 844], region=[0, 0, 1600, 900])

    def test_center_and_limits(self):
        self.assertEqual(m.point(self.frame, 750, 422, self.frame["rect"]), (700, 450))
        for x, y in ((-1, 0), (1500, 0), (0, 844)):
            with self.assertRaises(m.Hata):
                m.point(self.frame, x, y, self.frame["rect"])
        self.assertEqual(m.bounds(self.layout | {"second": [1500, -50, 900, 800]}), [-100, -50, 2500, 950])

    def test_grim_targets_hidden_client(self):
        win = node(focused=False, visible=False, window_rect=box(3, 0, 794, 597))
        self.assertEqual(m.client_rect(win), [13, 30, 794, 597])
        frame = {}
        with (patch.object(m, "lookup", return_value=("7", win)), patch.object(m, "command", return_value=b"P6 794 597 255\n" + bytes(794 * 597 * 3)) as cmd,
              patch.object(m, "outputs", return_value=self.layout), patch.object(m, "crop_jpeg", return_value=(b"\xff\xd8data\xff\xd9", [300, 150])),
              patch.object(m, "focus") as focus):
            out = m.capture(dict(pencere=17, bolge=[10, 50, 200, 100]), frame)
        self.assertEqual(cmd.call_args.args[:3], ("grim", "-T", "win17"))
        focus.assert_not_called()
        self.assertEqual(out[1]["mimeType"], "image/jpeg")
        self.assertEqual(base64.b64decode(out[1]["data"]), b"\xff\xd8data\xff\xd9")
        self.assertEqual(m.point(frame, 150, 75, frame["rect"]), (123, 130))

    def test_crop_and_scale(self):
        try:
            m.pixbuf()
        except (ImportError, ValueError):
            self.skipTest("GdkPixbuf yok")
        raw = b"P6\n3000 1500\n255\n" + bytes(3*3000*1500)
        with patch.object(m, "jpeg", side_effect=lambda p: (p.get_width(), p.get_height())):
            actual, size = m.crop_jpeg(raw, [2000, 1000], [200, 100, 1600, 800])
        self.assertEqual(size, [1500, 750])
        self.assertEqual(list(actual), size)

    def test_window_moves_and_drag(self):
        self.frame.update(cid=17, rect=[10, 30, 800, 600], token="win17",
                          pixels=[300, 150], region=[10, 20, 200, 100])
        target = node(rect=box(50, 70, 800, 600))
        with (patch.object(m, "focus") as focus, patch.object(m, "outputs", return_value=self.layout),
              patch.object(m, "check_focus", return_value=target), patch("freefall_pointer.execute") as send):
            m.mouse(dict(eylem="surukle", x=0, y=0, x2=150, y2=75), self.frame)
            focus.assert_called_once_with(17)
            cmd, output = send.call_args.args
            self.assertEqual((output.label, output.width), ("screen", 1600))
            self.assertEqual(cmd.args, dict(x1=160, y1=90, x2=260, y2=140))
            target["rect"]["width"] = 790
            with self.assertRaises(m.Hata):
                m.mouse(dict(eylem="git", x=1, y=1), self.frame)
            send.assert_called_once()

    def test_reject_wrong_window_or_endpoint(self):
        with (patch.object(m, "focus"), patch.object(m, "outputs", return_value=self.layout),
              patch.object(m, "check_focus", return_value=node()), patch("freefall_pointer.execute") as send):
            for args in [dict(eylem="tikla", x=0, y=0), dict(eylem="surukle", x=300, y=300, x2=1200, y2=700)]:
                with self.assertRaises(m.Hata):
                    m.mouse(args | {"pencere": 17}, self.frame)
            with self.assertRaises(m.Hata):
                m.mouse(dict(eylem="git", x=1, y=1, pencere=18), self.frame | {"cid": 17})
            with self.assertRaises(m.Hata):
                m.mouse(dict(eylem="git", x=1, y=1), self.frame | {"layout": {}})
            send.assert_not_called()


class WindowSafety(unittest.TestCase):
    def test_front_and_marked_are_distinct(self):
        import hizli
        with (patch.object(m, "chosen", return_value=23), patch.object(m, "focused", return_value=node()),
              patch.object(m, "lookup", return_value=("2", node())), patch.object(m.core, "_run") as run,
              patch.object(m, "wait_for"), patch.dict(m.NOTE)):
            for request, cid in (("Bunu kapat", 23), ("Öndeki pencereyi kapat", 17)):
                m.window_action(hizli.read(request)[0][1])
                run.assert_called_with(f"[con_id={cid}] kill")

    def test_status(self):
        windows = {17: ("2", node(name="Yazı")), 23: ("__i3_scratch", node(id=23, focused=False, marks=["_mini_23_3"]))}
        job = NS(info=lambda key: "Pil %50", volume=lambda *args: "Ses %25", door=lambda op, key: key.title())
        with (patch.object(m.core, "_ask", return_value=[dict(name="2", focused=True)]),
              patch.object(m, "windows", return_value=windows),
              patch.object(m.os, "statvfs", side_effect=OSError),
              patch.object(m, "cameras", return_value=[("video0", "HD"), ("video1", "HD")]),
              patch.object(m, "esp_module", return_value=NS(var_mi=lambda: True))):
            output = m.status(job)
        for field in ("Görünen 2", "17 · Editor · Yazı", "odak", "m=3", "küçültülmüş", "Pil %50",
                      "Ses %25", "Zorin", "Windows", "Kamera: HD, ESP32"):
            self.assertIn(field, output)

    def test_kiosk_selection(self):
        runtime = m.Path("/run/user") / str(os.getuid())
        paths = [runtime / f"sway-ipc.1.{i}.sock" for i in [3, 5]]
        with (patch.dict(os.environ, {}, clear=True), patch.object(m.Path, "glob", return_value=paths),
              patch.object(m.core, "_ask", side_effect=[[dict(name="1")], [dict(name="ultra")]]),
              patch.object(m, "wayland", return_value="wayland-7") as match):
            m.session()
            match.assert_called_once_with(runtime, str(paths[1]))
            self.assertEqual(os.environ["SWAYSOCK"], str(paths[1]))
            self.assertEqual(os.environ["WAYLAND_DISPLAY"], "wayland-7")

    def test_started_programs_leave_the_service(self):
        with patch.object(m.Path, "exists", return_value=True), patch.dict(os.environ, XDG_RUNTIME_DIR="/run/user/987"), patch.object(m.sp, "run") as run:
            m.on_its_own(42)
            self.assertIn("app-asistan-42.scope", run.call_args.args[0])
        with patch.dict(os.environ, XDG_RUNTIME_DIR="/tmp/nest.x/run"), patch.object(m.sp, "run") as run:
            m.on_its_own(42)
            run.assert_not_called()

    def test_opens_where_the_user_is(self):
        """"it opens things on its own screen, not on mine"."""
        space = lambda i, name: dict(id=i, name=name)
        tree = dict(nodes=[dict(name="__i3", nodes=[space(9, "__i3_scratch")], focus=[9]), dict(name="eDP-1", focus=[5, 2, 1], nodes=[space(1, "1"), space(2, "4"), space(5, "ultra")])])
        self.assertEqual(m.users_desktop(tree), "4")
        self.assertEqual(m.users_desktop(dict(nodes=[dict(focus=[5], nodes=[space(5, "ultra")])])), "")
        with patch.object(m.core, "_ask", return_value=[dict(name="4", focused=True)]), patch.object(m, "focus") as focus, patch.object(m.core, "move_window") as move:
            with patch.object(m, "lookup", side_effect=[("2", node()), ("4", node())]):
                self.assertEqual(m.bring(17, True), "2")
            move.assert_called_once_with(17, 2, 4)
            focus.assert_called_once_with(17)
            with patch.object(m, "lookup", return_value=("4", node())):
                self.assertFalse(m.bring(17, False))
            focus.assert_called_once()

    @patch.object(m, "bring", Mock(return_value=False))
    @patch.object(m, "on_its_own")
    def test_brave_launch_waits_for_matching_window(self, _):
        app = Mock()
        app.get_id.return_value = "brave-browser.desktop"
        app.get_executable.return_value = "brave-browser"
        app.get_display_name.return_value = app.get_name.return_value = "Brave"
        app.get_startup_wm_class.return_value = None
        gio = NS(AppInfo=NS(get_all=lambda: [app]))
        before = {17: ("2", node(app_id="brave"))}
        after = before | {19: ("2", node(id=19, app_id="brave-browser")), 20: ("2", node(id=20))}
        with (patch.dict(sys.modules, {"gi.repository": NS(Gio=gio, GLib=Mock())}),
              patch.object(m, "windows", side_effect=[before, before, after]),
              patch.object(m.core, "_ask", return_value=[]), patch.object(m.time, "sleep"),
              patch.object(m.sp, "Popen") as start):
            start.return_value.poll.return_value = None
            start.return_value.pid = 42
            self.assertIn("id=19", m.open_app(dict(ne="https://example.org/a")))
            self.assertEqual(start.call_args.args[0], ["brave-browser", "--force-renderer-accessibility",
                                                       "--new-window", "https://example.org/a"])
            for bad in ("ftp://example.org", "https://user@example.org", "https://x:99999", "https://x:0"):
                with self.assertRaises(m.Hata):
                    m.open_app(dict(ne=bad))
            start.assert_called_once()
            waiting = {19: ("2", node(id=19, app_id="brave", name="http://example.org/a - Brave"))}
            ready = {19: ("2", node(id=19, app_id="brave", name="Haber - Brave"))}
            with patch.object(m, "windows", side_effect=[before, waiting, waiting, ready]):
                self.assertIn("Haber", m.open_app(dict(ne="http://example.org/a")))
            for said in ("example.org", "tr.wikipedia.org/wiki/Cahit_Arf", "brave-browser.desktop"):
                with patch.object(m, "windows", side_effect=[before, before, after]):
                    m.open_app(dict(ne=said))
                self.assertEqual(start.call_args.args[0][3:], [] if said.endswith(".desktop") else ["https://" + said])
            for url in ("http://127.0.0.1:8000/form", "http://example.org"):
                with patch.object(m, "windows", side_effect=[before, after]):
                    m.open_app(dict(ne=url))
                self.assertEqual(start.call_args.args[0][-1], url)

    def test_title_lookup_never_interpolates_text(self):
        a = dict(id="Defter", eylem="tasi", masaustu=3)
        with patch.object(m.core, "move_window") as move, patch.object(m, "windows") as windows:
            windows.return_value = {17: ("2", node(name="Defter")), 18: ("1", node(id=18, name="Defter"))}
            with self.assertRaisesRegex(m.Hata, "17.*18"):
                m.window_action(a)
            move.assert_not_called()
            windows.side_effect = [{17: ("2", node(name="Defter"))}, {17: ("3", node(name="Defter"))}]
            m.validate("pencere", a)
            m.window_action(a)
            move.assert_called_once_with(17, 2, 3)

    @patch.object(m, "bring", Mock(return_value=False))
    def test_open_home_files(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home):
            app = Mock()
            app.get_id.return_value = "editor.desktop"
            app.get_executable.return_value = app.get_display_name.return_value = app.get_name.return_value = "Editor"
            app.get_startup_wm_class.return_value = None
            gio = Mock()
            gio.File.new_for_path.return_value.query_default_handler.return_value = app
            with (patch.dict(sys.modules, {"gi.repository": NS(Gio=gio, GLib=Mock())}),
                  patch.object(m.core, "_ask", return_value=[]), patch.object(m.sp, "Popen") as start):
                for said in ("~/not.txt", "./not.txt", "not.txt"):
                    (m.Path(home) / "not.txt").touch()
                    with patch.object(m, "windows", side_effect=[{}, {17: ("2", node())}]):
                        m.open_app(dict(ne=said))
                    gio.File.new_for_path.assert_called_with(home + "/not.txt")
                start.assert_not_called()

    def test_draft_does_not_press_return(self):
        import home_browser as b
        text = "bir\niki"
        at, field = Mock(), Mock()
        at.Text.get_caret_offset.return_value = 3
        with (patch.object(m, "focused", return_value=node()), patch.object(m, "wtype") as keys,
              patch.object(b, "connect", return_value=at), patch.object(m, "accessible_root"),
              patch.object(m, "elements", return_value=[(field, "entry", "Mesaj", "odak", False, True)])):
            m.keyboard(dict(metin=text, enter=False))
            keys.assert_not_called()
            at.EditableText.insert_text.assert_called_once_with(field, 3, text, len(text.encode()))

    def test_raw_typing_cannot_emit_enter(self):
        board = Mock()
        with patch.dict(sys.modules, klavye=board), patch.object(m, "focused", return_value=node()):
            with self.assertRaises(m.Hata):
                m.wtype(17, value="bir\niki")
            board.type_text.assert_not_called()

    def test_lose_focus_before_typing(self):
        with patch.object(m, "focused", side_effect=[node(), node(id=18)]), patch.object(m.sp, "Popen") as start:
            with self.assertRaisesRegex(m.Hata, "Odak"):
                m.keyboard(dict(metin="ışık"))
            start.assert_not_called()

    def test_lose_focus_while_typing(self):
        import types
        typed = []
        def type_text(text, check):
            typed.append(text)
            check()
        with patch.object(m, "focused", side_effect=[node(), node(id=18)]), patch.dict(sys.modules, klavye=types.SimpleNamespace(type_text=type_text)):
            with self.assertRaisesRegex(m.Hata, "Odak"):
                m.wtype(17, value="Türkçe")
        self.assertEqual(typed, ["Türkçe"])
        self.assertEqual(m.keys("Ctrl+Shift+L"), (["ctrl", "shift"], "l"))

    def test_protected(self):
        with patch.object(m.core, "_run") as run, patch.object(m.core, "move_window") as move:
            for n in (node(app_id="org.corridor.Home"), node(window_properties={"class": "Corridor-Zorin"}),
                      node(window_properties={"instance": "corridor-windows"})):
                with patch.object(m, "lookup", return_value=("2", n)):
                    for op in ("tasi", "kapat", "kucult", "sol"):
                        with self.assertRaisesRegex(m.Hata, "korunuyor"):
                            m.window_action(dict(id=17, eylem=op))
            run.assert_not_called()
            move.assert_not_called()

    def test_binding_and_verification(self):
        initial = tree(node())
        changed = tree(node(rect=box(0, 20, 500, 680), marks=["_ada_17_left_10_10_800_620"]))
        with (patch.object(m.core, "_ask", side_effect=[initial, initial, initial, initial, {"name": "default"},
                                                        initial, changed]),
              patch.object(m.time, "sleep"), patch("freefall_keyboard.press") as press):
            m.window_action(dict(id=17, eylem="sol"))
            press.assert_called_once_with(["cmd", "left"])

    def test_minimized_restore(self):
        hidden = tree(node(marks=["_mini_17_2"], focused=False), "__i3_scratch")
        shown = tree(node())
        with (patch.object(m.core, "_ask", side_effect=[hidden, hidden, shown, shown]),
              patch.object(m.core, "_run") as run):
            m.window_action(dict(id=17, eylem="geri"))
            self.assertIn("con_id=17", run.call_args.args[0])
            self.assertIn("workspace number 2, unmark _mini_17_2", run.call_args.args[0])

    def test_move_with_source_check(self):
        with (patch.object(m, "lookup", side_effect=[("2", node()), ("4", node())]),
              patch.object(m.core, "move_window") as move):
            m.window_action(dict(id=17, eylem="tasi", masaustu=4))
            move.assert_called_once_with(17, 2, 4)

    def test_new_and_home(self):
        with (patch.object(m.core, "_ask", return_value=[dict(name="1"), dict(name="ultra")]),
              patch.object(m, "windows", return_value={17: ("__i3_scratch", node(marks=["_mini_17_2"]))}),
              patch.object(m, "switch") as switch, patch.object(m, "wait_for")):
            m.desktop(dict(eylem="yeni"))
            switch.assert_called_with("3")
            m.desktop(dict(eylem="git", numara="home"))
            switch.assert_called_with("ultra")

    def test_door_stop_and_show(self):
        info = dict(ok=True, timestamp=m.time.time(), doors={"zorin": dict(state="running", booted=True, generation=4)})
        with (patch.object(m.home_tools, "read", return_value=json.dumps(info)),
              patch.object(m.home_tools.Job, "command") as cmd, patch.object(m.home_tools.Job, "settings") as settings, patch.object(m, "door_settled", return_value="Zorin kapandı.")):
            with patch.object(m.Path, "read_text", return_value=json.dumps(info)), patch.object(m.core, "_ask", return_value=[dict(name="zorin", focused=True)]):
                self.assertIn("Zorin ekranda", m.settings("kapi", dict(ad="zorin", eylem="goster")))
            cmd.assert_called_once_with("swaymsg", "-q", "-t", "send_tick", "nop corridor-show zorin")
            m.settings("kapi", dict(ad="zorin", eylem="kapat"))
            settings.assert_called_once_with(command="door-actions", door="zorin", action="stop",
                                             generation=4, confirmed=True)


class BrowserActions(unittest.TestCase):
    def helpers(self):
        import home_browser
        from home import home_browser as panel
        for b in (home_browser, panel):
            with patch.dict(vars(b)):
                b.connect, b.frame, b.collect = Mock(), Mock(), Mock()
                b.brave_window, b.sway = Mock(return_value=(17, "Site")), Mock()
                b.act, b.paste, b.key = Mock(), Mock(), Mock()
                b.focused = lambda at, n: n.active
                b.content = lambda at, n: " ".join(n.value.split())
                b.time = NS(sleep=Mock(), monotonic=iter(range(100)).__next__)
                yield b

    def item(self, name, role="entry"):
        n = Mock(active=True, value="taslak")
        return dict(node=n, role=role, name=name, page=True, editable=True, enabled=True, offscreen=False)

    def page(self, *items, url="site/2"):
        return dict(title="Site", url=url, items=list(items), text=[], below=[])

    def write(self, b, text="Edirne"):
        req = dict(op="yaz", oge="Ara", yazi=text, enter=True)
        found = b.main(dict(req, dry=True))
        found.pop("ok")
        return b.main(dict(req, expect=found))

    def test_same_title_history_moves_only_once(self):
        for b in self.helpers():
            for op, name in (("geri", "Back"), ("ileri", "Forward")):
                with self.subTest(op=op), patch.dict(sys.modules, freefall_keyboard=Mock()):
                    button = dict(self.item(name, "button"), page=False)
                    b.collect.side_effect = [self.page(button)] + [self.page(button, url="site/1")] * 10
                    b.act.reset_mock()
                    try:
                        self.assertTrue(b.main(dict(op=op))["ok"])
                    finally:
                        b.act.assert_called_once_with(button["node"])
                        sys.modules["freefall_keyboard"].press.assert_not_called()

    def test_search_does_not_replace_the_only_field(self):
        for b in self.helpers():
            draft = self.item("Mesaj")
            b.collect.return_value = self.page(draft)
            b.paste.side_effect = lambda text, *_: setattr(draft["node"], "value", text)
            with self.assertRaises(b.BrowserError):
                self.write(b)
            b.paste.assert_not_called()
            b.key.assert_not_called()

    def test_check_field_before_typing_and_return(self):
        for b in self.helpers():
            for when in ("before", "after", "return", "never"):
                with self.subTest(helper=b.__file__, when=when):
                    box, other = self.item("Ara"), self.item("Mesaj")
                    other["node"].active = False
                    b.collect.return_value = self.page(box, other)
                    def move():
                        box["node"].active, other["node"].active = False, True
                    def paste(text, check):
                        box["node"].value = text
                        if when == "after":
                            move()
                    b.paste, b.key = Mock(side_effect=paste), Mock()
                    box["node"].grab_focus.side_effect = move if when == "before" else None
                    b.time.sleep.side_effect = lambda _: move() if when == "return" and b.paste.called else None
                    if when == "never":
                        self.write(b)
                        b.key.assert_called_once_with("Return")
                    else:
                        with self.assertRaises(b.BrowserError):
                            self.write(b)
                        b.key.assert_not_called()
                    self.assertEqual(b.paste.call_count, int(when != "before"))

    def test_multiline_draft_is_inserted_without_keys(self):
        for b in self.helpers():
            draft = self.item("Mesaj")
            b.collect.return_value = self.page(draft)
            text = "bir\r\niki"
            insert = b.connect.return_value.EditableText.set_text_contents
            insert.side_effect = lambda n, s: setattr(n, "value", s) or True
            b.paste.side_effect = lambda s, *_: setattr(draft["node"], "value", s)
            req = dict(op="yaz", oge="Mesaj", yazi=text, enter=False)
            found = b.main(dict(req, dry=True))
            found.pop("ok")
            b.main(dict(req, expect=found))
            b.paste.assert_not_called()
            b.key.assert_not_called()
            insert.assert_called_once_with(draft["node"], text)

    def test_search_button_preview_is_read_only(self):
        for b in self.helpers():
            button = self.item("Ara", "button")
            b.collect.return_value = self.page(button)
            req = dict(op="yaz", oge="Ara", yazi="Edirne")
            found = b.main(dict(req, dry=True))
            b.act.assert_not_called()
            found.pop("ok")
            button["name"] = "Ara ve gönder"
            for order in (dict(req, dry=True), dict(req, expect=found)):
                with self.assertRaises(b.BrowserError):
                    b.main(order)
                b.act.assert_not_called()
            button["name"] = "Ara"
            field = self.item("Arama kutusu")
            b.act.side_effect = lambda _: setattr(b.collect, "return_value", self.page(field))
            b.paste.side_effect = lambda text, check: setattr(field["node"], "value", text)
            b.main(dict(req, expect=found))
            b.act.assert_called_once_with(button["node"])
            b.paste.assert_called_once()

    def test_unconfirmed_history_is_not_repeated_or_reported_as_success(self):
        for b in self.helpers():
            b.collect.return_value = self.page(dict(self.item("Back", "button"), page=False))
            b.brave_window.side_effect = [(17, "Site"), b.BrowserError()]
            with self.assertRaises(b.BrowserError):
                b.main({"op": "geri"})
            b.act.assert_called_once()

    def test_search_never_guesses_between_same_named_fields(self):
        for b in self.helpers():
            b.collect.return_value = self.page(self.item("Ara"), self.item("Ara"))
            with self.assertRaises(b.BrowserError):
                self.write(b)
            b.paste.assert_not_called()


class Accessibility(unittest.TestCase):
    def test_close_only_brave_native_tab_dialog(self):
        def part(role, name, *children):
            item = Mock()
            item.get_name.return_value = name
            item.get_role_name.return_value = role
            item.get_child_count.return_value = len(children)
            item.get_child_at_index.side_effect = children
            item.get_action_iface.return_value = item
            return item
        win = node(app_id="brave", name="A")
        yes = part("push button", "Close all")
        dialog = part("dialog", "Close 3 tabs?", yes)
        with (patch("home_browser.connect"), patch.object(m, "lookup", return_value=("1", win)),
              patch.object(m, "accessible_root") as root):
            for wrong in (part("document web", "x", dialog), part("document frame", "x", dialog),
                          part("dialog", "Keep 3 tabs open?", yes), part("dialog", "Do not close 3 tabs?", yes), part("dialog", "Close 2 tabs?", yes, yes)):
                root.return_value = part("frame", "A", wrong)
                m.many_tabs(win)
                yes.do_action.assert_not_called()
            root.return_value = part("frame", "A", dialog)
            m.many_tabs(win)
            yes.do_action.assert_called_once()
            yes.do_action.reset_mock()                  # the words Brave really uses
            root.return_value = part("frame", "A", part("dialog", "", part("static", "Close all tabs?"), part("static", "You have 2 tabs open in this browser window."), part("button", "Cancel"), yes))
            m.many_tabs(win)
            yes.do_action.assert_called_once()

    def test_tab_invalid_address_and_no_effect(self):
        win = node(app_id="brave", name="A")
        browser = NS(connect=Mock(), act=Mock(), collect=Mock(), full_text=Mock(), main=Mock(return_value=dict(title="A", url="example.org")),
                     HumanCheck=RuntimeError, BrowserError=ValueError)
        with (patch.dict(sys.modules, home_browser=browser), patch.object(m, "focused", return_value=win),
              patch.object(m, "accessible_root", side_effect=lambda *_: Mock(get_role_name=lambda: "document web")), patch.object(m, "page_address", return_value="https://a.b"), patch.object(m, "wtype") as keys, patch.object(m.sp, "Popen") as launch,
              patch.object(m, "wait_for", side_effect=m.Hata("değişmedi")), patch.object(m.time, "sleep")):
            for url in ("https://x:0", "https://x:99999", "https://[bad", "file:///a", "foo:bar", "javascript:alert(1)"):
                with self.subTest(url=url), self.assertRaises(m.Hata):
                    m.page(dict(eylem="islem", islem="yeni_sekme", adres=url))
            launch.assert_not_called()
            with self.assertRaises(m.Hata):
                m.page(dict(eylem="islem", islem="yeni_sekme", adres="example.org"))
            keys.assert_not_called()
            with self.assertRaises(m.Hata):
                m.page(dict(eylem="islem", islem="sonraki_sekme"))
            keys.assert_called_once_with(17, chord="ctrl+Page_Down")

    def test_action_by_name_and_index(self):
        import home_browser as browser
        at = Mock()
        item = Mock()
        item.get_role_name.return_value = "entry"
        item.get_attributes.return_value = {}
        rows = [(item, "entry", "Çağrı", "etkin", True, True)]*2
        with (patch.object(m, "focus", return_value=node()), patch.object(m, "check_focus"),
              patch.object(browser, "connect", return_value=at), patch.object(m, "accessible_root"),
              patch.object(m, "elements", return_value=rows), patch.object(browser, "act") as press):
            args = dict(eylem="bas", pencere=17, ad="Cagri")
            with self.assertRaisesRegex(m.Hata, "Birden çok"):
                m.ui(args)
            press.assert_not_called()
            m.ui(args | dict(sira=2))
            press.assert_called_once_with(item)
            m.ui(dict(eylem="yaz", pencere=17, sira=1, metin="Şule"))
            at.EditableText.set_text_contents.assert_called_once_with(item, "Şule")

    def test_password_hidden_including_children(self):
        secret = Mock()
        secret.get_role_name.return_value = "password text"
        at = Mock()
        rows = m.elements(at, secret)
        self.assertEqual(rows[0][2], "[parola]")
        secret.get_name.assert_not_called()
        secret.get_child_count.assert_not_called()
        at.Text.get_text.assert_not_called()
        secret.get_attributes.return_value = {"text-input-type": "password"}
        self.assertTrue(m.password(secret, "entry"))

    def test_atspi_pid_and_title(self):
        def parent(*children):
            return NS(get_child_count=lambda: len(children), get_child_at_index=children.__getitem__)
        wrong = parent(NS(get_name=lambda: "İş"))
        wrong.get_process_id = lambda: 23
        target = NS(get_name=lambda: "İş")
        good = parent(NS(get_name=lambda: "Öteki"), target)
        good.get_process_id = lambda: 55
        at = NS(get_desktop=lambda i: parent(wrong, good))
        self.assertIs(m.accessible_root(at, node(name="İş")), target)
        with self.assertRaises(m.Hata):
            m.accessible_root(at, node(pid=25))

    def test_page_dry_expect_and_captcha(self):
        class Human(Exception):
            pass
        result = dict(name="x", role="link", uri="https://test", url="https://start")
        browser = NS(connect=Mock(), act=Mock(), collect=Mock(), full_text=Mock(), HumanCheck=Human, BrowserError=ValueError,
                     main=Mock(side_effect=[result, {"detail": "ok"}, {}]))
        with (patch.dict(sys.modules, home_browser=browser),
              patch.object(m, "focused", return_value=node(app_id="brave-browser"))):
            self.assertEqual(m.page(dict(eylem="tikla", oge="x")), "ok")
            calls = browser.main.call_args_list
            self.assertTrue(calls[0].args[0]["dry"])
            self.assertEqual(calls[1].args[0]["expect"], result)
            browser.main.side_effect = [dict(result, name="Delete", role="button"), {"detail": "ok"}, {}]
            with self.assertRaisesRegex(m.Hata, "Delete"):
                m.page(dict(eylem="tikla", oge="Del"))
            browser.main.side_effect = [dict(result, name="Ara ve gönder", role="button")]
            with self.assertRaisesRegex(m.Hata, "Ara ve gönder"):
                m.page(dict(eylem="yaz", alan="Ara", yazi="Edirne"))
            browser.main.side_effect = Human
            with self.assertRaisesRegex(m.Hata, "insan doğrulaması"):
                m.page(dict(eylem="yaz", alan="Ara", yazi="örnek"))


class SecondPass(unittest.TestCase):
    def test_helper_failure_and_truncated_error(self):
        for result in (NS(returncode=1, stdout=b""), NS(returncode=0, stdout=b"x"*10000+b"\nHATA: kod 2")):
            for fn in (m.zorin, m.server):
                with self.subTest(fn=fn, code=result.returncode), patch.object(m.sp, "run", return_value=result), self.assertRaises(m.Hata):
                    fn(dict(eylem="komut", komut="date"))

    def test_guest_force_and_layout_options(self):
        with self.subTest(case="close"), self.assertRaises(m.Hata):
            m.validate("pencere", dict(eylem="hepsini_kapat", id=17))
        with self.subTest(case="layout"), self.assertRaises(m.Hata):
            m.validate("duzen", dict(eylem="ac", ad="ders", ekle=["x"]))
        m.validate("zorin", dict(eylem="kapat", zorla=True))

    def test_windows_keyboard_and_mouse_go_inside(self):
        viewer = node(app_id="corridor-windows")
        with patch.object(m, "focused", return_value=viewer), patch.object(m, "guest", return_value="ok") as guest, patch.object(m, "wtype") as host:
            m.keyboard(dict(metin="ğüş", enter=True)); host.assert_not_called()
            self.assertEqual(guest.call_args[0][0], dict(windows=dict(eylem="klavye", metin="ğüş", enter=True)))
        frame = dict(sock="s", cid=None, layout={"e": [0, 0, 1920, 1200]}, rect=[0, 0, 1920, 1200], region=[0, 0, 1920, 1200], pixels=[1500, 938])
        with patch.dict(os.environ, SWAYSOCK="s"), patch.dict(sys.modules, freefall_pointer=Mock()) as mods, patch.object(m, "outputs", return_value=frame["layout"]), patch.object(m, "page_now", return_value=None), \
                patch.object(m, "focused", return_value=viewer), patch.object(m, "client_rect", return_value=[0, 0, 1920, 1200]), patch.object(m, "guest", return_value="Tamam.") as guest:
            m.mouse(dict(eylem="tikla", x=750, y=469), frame)
            sent = guest.call_args[0][0]["windows"]
            self.assertEqual((sent["eylem"], sent["tur"], round(sent["x"], 2), round(sent["y"], 2)), ("fare", "click", .5, .5))
            sys.modules["freefall_pointer"].execute.assert_not_called()

    def test_windows_answer_brings_the_board(self):
        def look(a, frame):
            frame.update(izgara=[0, 0, 8, 8, 8, 8]); return [m.text("resim"), {"type": "image"}]
        for app, op, images in (("corridor-windows", "bas", 2), ("corridor-windows", "komut", 0), ("brave-browser", "bas", 0)):
            with patch.object(m, "focused", return_value=node(app_id=app)), patch.object(m, "capture", side_effect=look):
                value, frame = m.with_board("Tamam.", dict(eylem=op))
            self.assertEqual((len(value) if images else 0, bool(frame)), (images, bool(images)))

    def test_going_to_the_other_machine(self):
        doors = dict(zorin=dict(state="running", booted=True), windows=dict(state="failed", booted=False)); told = []
        def door(job, what, name):
            told.append((what, name))
            if what == "kapi_durdur": doors[name] = dict(state="stopped", booted=False)
            if what == "kapi_baslat": self.assertEqual(doors["zorin"]["state"], "stopped"); doors[name] = dict(state="running", booted=True)
        with patch.object(m.Path, "read_text", side_effect=lambda *a, **k: json.dumps({"doors": doors})), patch.object(m.home_tools.Job, "door", door), patch.object(m.time, "sleep"), \
                patch.object(m.core, "_ask", side_effect=lambda _: [dict(name="windows", focused=told[-1][0] == "kapi_gec")]):
            self.assertRegex(m.go_to("windows"), "Zorin kapandı.*Windows açıldı.*Windows ekranda")
            self.assertEqual(told, [("kapi_durdur", "zorin"), ("kapi_baslat", "windows"), ("kapi_gec", "windows")])
            told.clear(); m.go_to("windows"); self.assertEqual(told, [("kapi_gec", "windows")])

    def test_door_start_that_fails_once(self):
        states = [dict(state="starting"), dict(state="failed", last_error="QMP"), dict(state="starting"), dict(state="running", booted=True)]
        with patch.object(m.Path, "read_text", side_effect=[json.dumps({"doors": {"windows": s}}) for s in states]), patch.object(m.time, "sleep"):
            self.assertIn("Windows açıldı", m.door_settled("windows", True))
        states = [dict(state="stopping")] * 3 + [dict(state="failed", last_error="QEMU exit: QEMU exited with exit status: 0")]
        with patch.object(m.Path, "read_text", side_effect=[json.dumps({"doors": {"windows": s}}) for s in states]), patch.object(m.time, "sleep"), \
                patch.object(m.time, "monotonic", side_effect=range(0, 400, 10)), patch.object(m, "guest") as guest:
            self.assertIn("Windows kapandı", m.door_settled("windows", False))
            guest.assert_called_once(); self.assertIn("shutdown", guest.call_args[0][0]["windows"]["komut"])

    def windows_code(self, start, end):
        script = (m.ROOT / "windows_ic.ps1").read_text(encoding="utf-8-sig")
        return script.split(start, 1)[1].split(end, 1)[0]

    def test_windows_text_never_presses_enter_or_tab(self):
        code = self.windows_code("public static void Type(", "public static void Chord(")
        self.assertNotIn("Press(", code)
        self.assertIn("Key(0,", code)  # KEYEVENTF_UNICODE
        verify = self.windows_code("function Write-It", "function Close-It")
        self.assertNotIn(r"-replace '\s+'", verify)  # a space is not a line break

    def test_windows_long_write_is_batched(self):
        m.validate("windows", dict(eylem="yaz", yazi="ş"*8000))
        code = self.windows_code("public static void Type(", "public static void Chord(")
        self.assertNotIn("Thread.Sleep", code)
        self.assertIn("Send(batch)", code)
        # A classic edit control must also read back all 8000 possible surrogate pairs.
        classic = self.windows_code("public static string Text(", "public static void Text(")
        self.assertIn("16001", classic)

    def test_windows_enter_does_not_accept_partial_field(self):
        code = self.windows_code("function Find(", "function Press(")
        self.assertIn("-not $order.enter", code.split("$near =", 1)[1].split("return $near[0]", 1)[0])

    def test_windows_checks_field_before_keys_and_each_batch(self):
        code = self.windows_code("function Write-It", "function Close-It")
        self.assertNotIn("SetFocus() } catch { }", code)
        for key in ("35", "65", "13"):
            self.assertIn("Check-Focus $w.handle $e; [CA]::Press(" + key, code)
        check = self.windows_code("function Check-Focus", "function Write-It")
        self.assertIn("::FocusedElement", check)
        self.assertIn("::IsFront", check)
        self.assertRegex(check, r"(?s)while .*Check-Focus .*\[CA\]::Type")

    def test_windows_exact_before_partial(self):
        code = self.windows_code("function Target(", "function Use(")
        self.assertLess(code.index("(Fold $_.name) -eq $f"), code.index(".Contains($f)"))
        self.assertIn("$hit.Count -gt 1", code)

    def test_windows_keyboard_budget_covers_both_key_events(self):
        args = dict(metin="ç"*16000)
        with patch.object(m, "focused", return_value=node(app_id="corridor-windows")), patch.object(m, "guest") as guest:
            m.keyboard(args)
        order = guest.call_args.args[0]
        self.assertGreater(order["windows"].get("sure", 60), 16000 * .012)
        self.assertGreater(m.keyboard_timeout(args), order["windows"]["sure"])

    def test_windows_takes_request_at_timeout(self):
        import io, runpy
        link, clock, sent = Mock(), [0], []
        stream = link.makefile.return_value
        def reply():
            packet = json.loads(stream.write.call_args.args[0])
            op, args = packet["execute"], packet["arguments"]
            value = {}
            if op == "guest-sync":
                value = args["id"]
            elif op == "guest-file-open":
                if args["mode"] == "wb":
                    sent.append(args["path"])
                if "cevap-" in args["path"] and clock[0] < ready:
                    return b'{"error":{}}'
                value = 1
            elif op == "guest-file-read":
                value = {"buf-b64": "T0s=", "eof": True}
            elif op == "guest-exec":
                value = {"pid": 7}
            elif op == "guest-exec-status":
                value = {"exited": True, "exitcode": exitcode}
            return json.dumps({"return": value}).encode()
        stream.readline.side_effect = reply
        # Yalnızca dosya başarıyla geri alındıysa yeniden gönderilir.
        for exitcode, count, ready in ((1, 1, 4), (None, 1, 4), (0, 2, 4), (1, 1, 200)):
            order = dict(eylem="klavye", sure=250) if ready == 200 else dict(eylem="bas", oge="Gönder")
            clock[0] = 0
            sent.clear()
            with (self.subTest(exitcode=exitcode), patch("socket.socket", return_value=link),
                  patch("time.monotonic", side_effect=lambda: clock[0]),
                  patch("time.sleep", side_effect=lambda _: clock.__setitem__(0, clock[0] + 4)),
                  patch.object(sys, "stdin", io.StringIO(json.dumps({"windows": order}))),
                  patch.object(sys, "stdout", io.StringIO()) as out):
                runpy.run_path(str(m.ROOT / "misafir.py"), run_name="__main__")
                self.assertEqual(len(sent), count)
                self.assertEqual(out.getvalue().strip(), "OK")

    def test_guest_signal(self):
        import io, runpy
        link = Mock()
        link.makefile.return_value.readline.side_effect = [
            json.dumps({"return": state}).encode() for state in ({}, 42, {"pid": 5}, {"exited": True, "signal": 9})]
        with (patch("socket.socket", return_value=link), patch("random.randint", return_value=42),
              patch.object(sys, "stdin", io.StringIO('{"komut":"date"}')), patch.object(sys, "stdout", io.StringIO()) as out):
            runpy.run_path(str(m.ROOT / "misafir.py"), run_name="__main__")
            self.assertIn("HATA", out.getvalue())

    def guest(self):
        import runpy
        with (patch.dict(sys.modules, {"gi": Mock(), "gi.repository": NS(Atspi=Mock(), Gio=Mock(), GLib=Mock())}),
              patch.object(os, "dup2"), patch.object(sys, "stderr"), patch.object(sys, "argv", ["x", "{}"]), patch("builtins.print")):
            return NS(**runpy.run_path(str(m.ROOT / "zorin_ic.py")))

    def test_guest_exact_before_partial(self):
        z = self.guest()
        wins = [(0, "edit", title, Mock(), 42) for title in ("copy_A.txt", "A.txt")]
        with patch.dict(z.target.__globals__, windows=lambda: wins):
            self.assertEqual(z.target("A.txt"), wins[1])
            self.assertEqual(z.target("copy"), wins[0])
            self.assertEqual(z.target(""), wins[0])
            with self.assertRaises(z.Hata):
                z.target(".txt")

    def test_guest_button_sequence_stays_in_window(self):
        z = self.guest()
        win = (0, "edit", "Note", Mock(), 42)
        first, ok = Mock(), Mock()
        for pid, linked in ((43, False), (42, False), (42, True)):
            dialog = (3, "edit", "Settings", Mock(), pid)
            dialog[3].get_role_name.return_value = "dialog"
            dialog[3].get_parent.return_value = win[3] if linked else Mock()
            dialog[3].get_relation_set.return_value = []
            pressed = []
            def rows(node):
                return [(first, "button", "Preferences", "")] if node == win[3] else [(ok, "button", "OK", "")]
            with (self.subTest(pid=pid, linked=linked), patch.object(m.time, "sleep"),
                  patch.dict(z.main.__globals__, windows=lambda: [dialog, win] if pressed else [win],
                             elements=rows, press=lambda n: pressed.append(n) or True)):
                order = dict(eylem="bas", pencere="Note", oge=["Preferences", "OK"])
                if linked:
                    z.main(order)
                    self.assertEqual(pressed, [first, ok])
                else:
                    with self.assertRaises(z.Hata):
                        z.main(order)
                    self.assertEqual(pressed, [first])

    def test_guest_append_preserves_document(self):
        z = self.guest()
        field = Mock()
        win = (0, "edit", "Note", Mock(), 42)
        edit = z.Atspi.EditableText
        field.get_state_set.return_value.contains.return_value = True
        for role in ("document text", "paragraph", "text", "entry"):  # includes multi-line GTK entries
            content = ["eski"]
            edit.set_text_contents.side_effect = lambda n, t: content.__setitem__(0, t) or True
            edit.insert_text.side_effect = lambda n, i, t, size: content.append(t) or True
            z.Atspi.Text.get_text.side_effect = lambda *_: "".join(content)
            with (self.subTest(role=role), patch.object(m.time, "sleep"),
                  patch.dict(z.main.__globals__, windows=lambda: [win], elements=lambda _: [(field, role, "Note", "eski")])):
                order = dict(eylem="yaz", yazi="İki  ")
                z.main(order)
                self.assertEqual("".join(content), "eski\nİki  ")
                edit.insert_text.assert_called_with(field, 4, "\nİki  ", len("\nİki  ".encode()))
                content[:] = ["eski"]
                m.validate("zorin", dict(order, degistir=True))
                z.main(dict(order, degistir=True))
                self.assertEqual("".join(content), "İki  ")

    def test_guest_single_line_field_is_replaced(self):
        z = self.guest()
        field, content = Mock(), ["eski.txt"]
        z.Atspi.StateType.SINGLE_LINE, z.Atspi.StateType.MULTI_LINE = "tek", "cok"
        field.get_state_set.return_value.contains.side_effect = lambda s: s != "cok"
        z.Atspi.EditableText.set_text_contents.side_effect = lambda n, t: content.__setitem__(0, t) or True
        z.Atspi.Text.get_text.side_effect = lambda *_: content[0]
        with (patch.object(m.time, "sleep"), patch.dict(z.main.__globals__, windows=lambda: [(0, "edit", "Rename", Mock(), 42)],
                                                      elements=lambda _: [(field, "text", "Name", "eski.txt")])):
            z.main(dict(eylem="yaz", yazi="yeni.txt"))
        self.assertEqual(content, ["yeni.txt"])

    def test_bring_a_file_from_zorin(self):
        import hashlib, re
        data = bytes(range(256)) * 40
        def guest(order, broken=False):
            if order.get("ham"):
                start = int(re.search(r"\+(\d+)", order["komut"])[1]) - 1
                return base64.b64encode(data[start:start + 6000][:: -1 if broken else 1]).decode()
            return f"{len(data)}\n{hashlib.sha256(data).hexdigest()}  -\nbir not.pdf"
        with tempfile.TemporaryDirectory() as t, patch.object(m.Path, "home", return_value=m.Path(t)), patch.dict(m.NOTE):
            with patch.object(m, "guest", side_effect=guest):
                m.from_zorin("~/Downloads/bir not.pdf")
                self.assertIn("bir not (2).pdf", m.zorin(dict(eylem="getir", ne="~/Downloads/bir not.pdf")))
            with patch.object(m, "guest", side_effect=lambda o: guest(o, True)), self.assertRaises(m.Hata):
                m.from_zorin("~/x")
            self.assertEqual({f.name: f.read_bytes() == data for f in (m.Path(t) / "Downloads").iterdir()}, {"bir not.pdf": True, "bir not (2).pdf": True})

    def test_guest_close_only_one_window(self):
        z = self.guest()
        wins = [(0, "edit", title, Mock(), 42) for title in ("A", "B")]
        with (patch.dict(z.close.__globals__, windows=lambda: wins, elements=lambda _: []),
              patch.object(subprocess, "run") as run, patch.object(m.time, "sleep"), patch.object(os, "kill") as kill):
            with self.assertRaises(z.Hata):
                z.close({"pencere": "A"})
            run.assert_not_called()
            kill.assert_not_called()

    def test_guest_search_never_uses_message_contents(self):
        z = self.guest()
        field = Mock()
        win = (0, "chat", "Chat", Mock(), 42)
        order = dict(eylem="yaz", oge="Search", yazi="abc", enter=True)
        z.Atspi.Text.get_text.return_value = "abc"
        for label in ("Message", "Message Search", "Search"):
            field.get_name.return_value = "Message"
            with (self.subTest(label=label), patch.object(m.time, "sleep"),
                  patch.dict(z.main.__globals__, windows=lambda: [win], press=Mock(return_value=True),
                             elements=lambda _: [(field, "entry", label, "Search")]) as env):
                with self.assertRaises(z.Hata):
                    z.main(order)
                z.Atspi.EditableText.set_text_contents.assert_not_called()
                env["press"].assert_not_called()

    def test_guest_search_rechecks_before_enter(self):
        z = self.guest()
        field = Mock()
        win = (0, "chat", "Chat", Mock(), 42)
        field.get_role_name.return_value = "entry"
        for changed in (True, False):
            field.get_name.return_value = "Search"
            def write(node, text):
                if changed:
                    node.get_name.return_value = "Message"
                z.Atspi.Text.get_text.return_value = text
                return True
            z.Atspi.EditableText.set_text_contents.side_effect = write
            z.Atspi.Text.get_text.return_value = "old query"
            order = dict(eylem="yaz", oge="Search", yazi="abc", enter=True)
            with (self.subTest(changed=changed), patch.object(m.time, "sleep"),
                  patch.dict(z.main.__globals__, windows=lambda: [win], press=Mock(return_value=True),
                             elements=lambda _: [(field, "entry", "Search", "old query")]) as env):
                if changed:
                    with self.assertRaises(z.Hata):
                        z.main(order)
                    env["press"].assert_not_called()
                else:
                    z.main(order)
                    env["press"].assert_called_once_with(field, ("activate",))

    def test_guest_write_only_named_field(self):
        z = self.guest()
        rows = [(None, "entry", "Message", "")]
        with self.assertRaises(z.Hata):
            z.find(rows, {"oge": "Ara"}, z.WRITE)
        self.assertEqual(z.find(rows, {}, z.WRITE), rows[0])
        with self.assertRaises(z.Hata):
            z.find(rows*2, {}, z.WRITE)

    def test_guest_button_cannot_be_approved_by_prefix(self):
        z = self.guest()
        with self.assertRaisesRegex(z.Hata, "Delete"):
            z.find([(None, "button", "Delete", "")], {"oge": "Del"}, z.PRESS)

    def test_guest_close_does_not_kill_dialog(self):
        z = self.guest()
        win = (0, "edit", "Note", None, 42)
        dialog = (1, "edit", "Save changes?", None, 42)
        with (patch.dict(z.close.__globals__, windows=Mock(side_effect=[[win], [win]]+[[dialog, win]]*30), elements=Mock(return_value=[])),
              patch.object(subprocess, "run"), patch.object(m.time, "sleep"), patch.object(os, "kill") as kill):
            with self.assertRaisesRegex(z.Hata, "Save changes"):
                z.close({"zorla": True})
            kill.assert_not_called()

    def test_guest_password(self):
        z = self.guest()
        field = Mock()
        field.get_role_name.return_value = "password text"
        field.get_name.return_value = "gizli"
        field.get_child_count.return_value = 0
        z.Atspi.Text.get_text.return_value = "özel"
        z.elements(field)
        z.Atspi.Text.get_text.assert_not_called()
        field.get_name.assert_not_called()

    def test_layout_ambiguous_delete_and_broken_file(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m, "LAYOUTS", m.Path(d) / "duzen.json"), patch.object(m, "windows", return_value={}):
            for op, data in [("sil", '{"ders 1":[],"ders 2":[]}'), ("kaydet", "{")]:
                with self.subTest(op=op):
                    m.LAYOUTS.write_text(data)
                    with self.assertRaises(m.Hata):
                        m.layout(dict(eylem=op, ad="ders", ekle=["Editor"]))
                    self.assertEqual(m.LAYOUTS.read_text(), data)

    def test_layout_and_close_all_report_partial_failure(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m, "LAYOUTS", m.Path(d) / "duzen.json"), patch.object(m, "windows", return_value={17: ("1", node())}):
            m.LAYOUTS.write_text('{"ders":[{"ne":"Editor","yer":"","masaustu":1}]}')
            with self.subTest(case="layout"), patch.object(m, "desktop", side_effect=m.Hata("yok")), self.assertRaises(m.Hata):
                m.layout(dict(eylem="ac", ad="ders"))
            with patch.object(m, "window_action", side_effect=m.Hata("yok")), self.assertRaises(m.Hata):
                m.close_all()

    def test_no_empty_title_or_address(self):
        with self.subTest(case="title"), patch.object(m, "windows", return_value={17: ("2", node(name=""))}), self.assertRaises(m.Hata):
            m.titled("...")
        for value in ("http:8000", "https://x:", "javascript:123", "https://a%40b"):
            with self.subTest(value=value), self.assertRaises(m.Hata):
                m.web_address(value)
        self.assertEqual(m.web_address("localhost:8000/x"), "http://localhost:8000/x")

    def test_options_news_and_disabled(self):
        import home_browser as b
        entries = [Mock() for i in range(7)]
        for i, item in enumerate(entries):
            item.get_name.return_value = str(i)
            item.get_role_name.return_value = "option"
        box = NS(get_child_count=lambda: len(entries), get_child_at_index=entries.__getitem__)
        with self.subTest(case="all"):
            self.assertEqual(len(b.options(Mock(), box)), 7)
        field = dict(node=box, name="İl", role="combo box", editable=False, options=[("1", False)], page=True, enabled=False)
        page = dict(title="Form", url="site", items=[field], text=[], below=[])
        with self.subTest(case="disabled"), self.assertRaises(b.BrowserError):
            b.choose(Mock(), page, "İl", "1")
        with self.subTest(case="changes"):
            self.assertIn("İl", b.news(page, dict(page, items=[dict(field, options=[("2", False)], enabled=True)])))

    def test_password_never_becomes_page_value(self):
        import home_browser as b
        root, field, at = Mock(), Mock(), Mock()
        root.get_role_name.return_value = "document web"
        root.get_name.return_value = "Sayfa"
        root.get_child_count.return_value = 1
        root.get_child_at_index.return_value = field
        field.get_role_name.return_value = "entry"
        field.get_name.return_value = "Parola"
        field.get_child_count.return_value = 0
        field.get_attributes.return_value = {"type": "password"}
        at.Text.get_text.return_value = "özel"
        result = b.collect(at, root)
        self.assertNotIn("özel", b.describe(result))
        at.Text.get_text.assert_not_called()


class Camera(unittest.TestCase):
    def test_format_and_color(self):
        def ioctl(fd, nr, data, *args):
            if nr == 0:
                struct.pack_into("II", data, 84, 0x80000000, 0x04000001)
            elif nr == 2:
                index, = struct.unpack_from("I", data)
                if index > 1:
                    raise OSError(errno.EINVAL, "bitti")
                data[44:48] = (b"YUYV", b"MJPG")[index]
            return data

        with patch.object(m, "vio", side_effect=ioctl):
            self.assertEqual(m.video_format(0)[:3], (b"MJPG", 1280, 720))
        self.assertTrue(m.infrared("ASUS IR camera"))
        self.assertFalse(m.infrared("ASUS USB2.0 HD Camera"))
        self.assertEqual(m.yuyv(bytes([16, 128, 235, 128, 0, 0])*2, 2, 2, 6), (bytes(3)+b"\xff"*3)*2)

    def test_streamoff_also_on_timeout(self):
        def ioctl(fd, nr, data, *args):
            if nr == 17:
                struct.pack_into("I", data, 8, 4)
            return data

        for ready in (True, False):
            with (patch.object(m, "vio", side_effect=ioctl) as call,
                  patch.object(m.mmap, "mmap") as mapping,
                  patch.object(m.select, "select", return_value=([7] if ready else [], [], []))):
                mapping.return_value.__enter__.return_value = b"JPEGpad"
                if ready:
                    self.assertEqual(m.video_read(7), b"JPEG")
                    self.assertEqual(sum(c.args[1] == 17 for c in call.call_args_list), 4)
                else:
                    with self.assertRaises(m.Hata):
                        m.video_read(7)
                self.assertEqual(call.call_args.args[1], 19)
                self.assertEqual(mapping.return_value.__exit__.call_count, 4)

    def test_esp32(self):
        for missing in (None, NS()):
            with patch.dict(sys.modules, esp32=missing), self.assertRaisesRegex(m.Hata, "bağlı değil"):
                m.camera({"kaynak": "esp32"})
        data = b"\xff\xd8abc\xff\xd9"
        esp = NS(kare=lambda: data)
        for module in (esp, NS(esp32=esp)):
            with patch.dict(sys.modules, esp32=module):
                self.assertEqual(base64.b64decode(m.camera({"kaynak": "esp32"})[1]["data"]), data)


if __name__ == "__main__":
    unittest.main()
