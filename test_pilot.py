"""python3 -B -m unittest test_pilot   (no desktop, no model)"""
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parent / "canli"))
import pilot

SCENE = {"pencere": {"id": 5, "app": "brave-browser", "ad": "Mağaza - Brave", "misafir": ""}, "adres": "ornek.com", "gizli": False, "metin": "",
         "ogeler": [{"n": 1, "id": 101, "rol": "entry", "ad": "Ara", "kutu": [10, 10, 100, 20]}, {"n": 2, "id": 102, "rol": "button", "ad": "Filtrele", "kutu": [10, 50, 80, 20]}, {"n": 3, "id": 103, "rol": "button", "ad": "Satın al", "kutu": [10, 90, 80, 20]}]}


class Goz:
    def __init__(self, scene=SCENE):
        self.scene, self.calls, self.look = scene, [], 0

    def ask(self, order, seconds=5):
        self.calls.append(order)
        if order["op"] == "sahne":
            return self.scene
        if order["op"] == "iz":
            return {"iz": self.look}
        if order["op"] == "pencere":
            return {"pencere": {"id": 5}}
        return {}


class Layer:
    go = point = clear = staticmethod(lambda *a: None)


class Run(unittest.TestCase):
    def run_with(self, *rounds, kind="yap", goz=None, goal="filtrele"):
        self.goz, answers = goz or Goz(), iter(rounds)
        activity = type("A", (), {"busy": False})()
        p = pilot.Pilot(self.goz, lambda call, *a, **k: call(*a), Layer, threading.Event(), activity)
        p.key = lambda scene, key, text=None, field=None: self.goz.calls.append({"op": "tus", "k": key})
        with patch.object(pilot, "lines", lambda *a: iter(next(answers))), patch.object(pilot.time, "sleep"):
            return p.run(goal, kind)

    def pressed(self):
        return [c["id"] - 100 for c in self.goz.calls if c["op"] == "bas"]

    def test_local_route_overrides_default(self):
        import yerel_beyin as y
        p = pilot.Pilot(Goz(), lambda call, *a: call(*a), Layer, threading.Event(), type("A", (), {"busy": False})())
        fake = {name: dict(url="http://" + name, extra={}, key=Mock(read_text=lambda: "test")) for name in ("api", "yerel")}
        with patch.object(y, "ORDER", ["api"]), patch.object(y, "WAYS", fake), patch.object(pilot.urllib.request, "urlopen") as send:
            send.return_value.__enter__.return_value = [b'data: {"choices":[{"delta":{"content":"bitti oldu"}}]}']
            p.run("filtrele", route="yerel")
            request = send.call_args.args[0]
            self.assertEqual(request.host, "yerel")
            self.assertEqual(request.get_header("X-keep-mining"), "1")

    def test_lines(self):
        for line, want in (('tikla 12', ("tikla", 12, "")), ('yaz 3 "merhaba dünya"', ("yaz", 3, "merhaba dünya")), ('- tıkla 4', ("tikla", 4, "")), ("tus ctrl+l", ("tus", None, "ctrl+l")),
                           ("kaydir aşağı", ("kaydir", None, "asagi")), ('bitti "oldu"', ("bitti", None, "oldu")), ('goster 7 "Dosya\'yı aç."', ("goster", 7, "Dosya'yı aç."))):
            self.assertEqual(pilot.parse(line), want)
        for line in ("Şimdi düğmeye basıyorum", "tikla", 'yaz "x"', "rm -rf /", "tus format", "goster 3"):
            self.assertIsNone(pilot.parse(line), line)

    def test_presses_and_ends_only_after_looking_again(self):
        out = self.run_with(["tikla 2", 'bitti "filtrelendi"'], ['bitti "filtrelendi"'])
        self.assertTrue(out["tamam"])
        self.assertEqual(self.pressed(), [2])
        self.assertEqual(sum(c["op"] == "sahne" for c in self.goz.calls), 2)

    def test_final_button_is_never_pressed(self):
        out = self.run_with(["tikla 3"], goal="bunu satın al")
        self.assertEqual((out["durum"], out["oge"]), ("onay", "Satın al"))
        self.assertEqual(self.pressed(), [])

    def test_space_checks_the_focused_button(self):
        for label in ("Sil", "Gönder", "Filtrele"):
            with self.subTest(label=label):
                eye = Goz()
                ask = eye.ask
                eye.ask = lambda order: {"oge": {"ad": label, "rol": "button"}} if order["op"] == "odaktaki" else ask(order)
                p = pilot.Pilot(eye, None, Layer, threading.Event(), Mock(busy=False))
                p.field = None
                with patch("masaustu_mcp.session"), patch("masaustu_mcp.wtype") as press:
                    out = p.act("filtrele", SCENE, "tus", None, "space", [])
                if label == "Filtrele":
                    press.assert_called_once_with(5, chord="space")
                else:
                    press.assert_not_called()
                    self.assertEqual((out["durum"], out["oge"]), ("onay", label))

    def test_unknown_number(self):
        out = self.run_with(["tikla 99"], ['olmuyor "yok"'])
        self.assertFalse(out["tamam"])
        self.assertEqual(self.pressed(), [])

    def test_enter_only_after_a_search_box(self):
        self.run_with(['yaz 1 "kulaklık"', "tus enter"], ['bitti "arandı"'])
        self.assertIn({"op": "tus", "k": "enter"}, self.goz.calls)
        out = self.run_with(["tus enter"])
        self.assertEqual(out["durum"], "onay")

    def test_word_in_the_message_does_not_make_a_search_box(self):
        scene = {**SCENE, "ogeler": [{"n": 1, "id": 101, "rol": "entry", "ad": "Mesaj yaz", "kutu": [0, 0, 9, 9]}]}
        out = self.run_with(['yaz 1 "search ara adres"', "tus enter"], goz=Goz(scene), goal="ona yaz")
        self.assertEqual((out["durum"], out["oge"]), ("onay", "Enter"))
        self.assertNotIn({"op": "tus", "k": "enter"}, self.goz.calls)

    def test_enter_belongs_to_the_field_written_just_before(self):
        out = self.run_with(['yaz 1 "kulaklık"', "tikla 2", "tus enter"])
        self.assertEqual(out["oge"], "Enter")

    def test_paste_into_a_terminal_is_asked(self):
        scene = {**SCENE, "pencere": {"id": 5, "app": "Alacritty", "ad": "bash", "misafir": ""}}
        out = self.run_with(["tus ctrl+shift+v"], goz=Goz(scene), goal="yapıştır")
        self.assertEqual(self.goz.calls.count({"op": "tus", "k": "ctrl+shift+v"}), 0)
        self.assertFalse(out["tamam"])

    def test_after_a_failed_step_it_looks_again(self):
        goz = Goz()
        answer = goz.ask
        failed = []
        def ask(order, seconds=5):
            if order["op"] == "yaz" and not failed:
                failed.append(1)
                goz.calls.append(order)
                return {"hata": "Öğe bu arada değişti"}
            return answer(order)
        goz.ask = ask
        out = self.run_with(['yaz 1 "kulaklık"', "tus enter"], ['yaz 1 "kulaklık"', "tus enter"], ['bitti "arandı"'], goz=goz)
        self.assertTrue(out["tamam"], out)
        self.assertEqual(goz.calls.count({"op": "tus", "k": "enter"}), 1)

    def test_stop_before_the_key(self):
        goz, stop = Goz(), threading.Event()
        stop.set()
        p = pilot.Pilot(goz, None, Layer, stop, type("A", (), {"busy": False})())
        self.assertIn("durduruldu", p.key(SCENE, "tab"))

    def test_its_own_escape_does_not_stop_it(self):
        import types
        order = []
        m = types.SimpleNamespace(Hata=RuntimeError, session=lambda: None, wtype=lambda cid, chord=None, value=None: order.append(chord))
        p = pilot.Pilot(Goz(), None, Layer, threading.Event(), type("A", (), {"busy": False})(), lambda on: order.append(on))
        with patch.dict(sys.modules, masaustu_mcp=m), patch.object(pilot.time, "sleep"):
            self.assertIsNone(p.key(SCENE, "esc"))
        self.assertEqual(order, [False, "Escape", True])

    def test_other_field_is_not_overwritten(self):
        goz = Goz()
        p = pilot.Pilot(goz, None, Layer, threading.Event(), type("A", (), {"busy": False})())
        self.assertIn("odakta değil", p.key(SCENE, None, "metin", field=101))

    def test_password_screen(self):
        out = self.run_with(goz=Goz({**SCENE, "gizli": True}))
        self.assertIn("parola", out["durum"])

    def test_guide_never_presses(self):
        goz = Goz()
        with patch.object(pilot.Pilot, "show", lambda self, *a: "yaptı"):
            out = self.run_with(["tikla 2", 'goster 2 "Filtrele düğmesine bas."'], ['bitti "tamam"'], kind="goster", goz=goz)
        self.assertTrue(out["tamam"])
        self.assertEqual(self.pressed(), [])


if __name__ == "__main__":
    unittest.main()
