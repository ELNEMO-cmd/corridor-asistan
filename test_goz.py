"""python3 -B -m unittest test_goz   (words only; no desktop)"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parent / "canli"))
import goz
import canli
import kare


class Words(unittest.TestCase):
    def test_same(self):
        for said, seen in (("kaydet", "Kaydet"), ("kaydete", "Kaydet"), ("ayarlara", "Ayarlar"), ("ayarları", "Ayarlar"), ("INBOX", "inbox"), ("indirilenleri", "İndirilenler"),
                           ("download'a", "Download"), ("gönderilenler", "Gönderilenler"), ("sekmeyi", "Sekme"), ("Add'e", "Add")):
            with self.subTest(said=said):
                self.assertTrue(goz.same(goz.words(said)[0], goz.words(seen)[0]))

    def test_other(self):
        for said, seen in (("kaydet", "kaydol"), ("aç", "açıklama"), ("sil", "silme"), ("on", "off"), ("gir", "giriş"), ("ekle", "eklenti")):
            with self.subTest(said=said):
                self.assertFalse(goz.same(goz.words(said)[0], goz.words(seen)[0]))

    def test_final(self):
        for label in ("Gönder", "Sil", "Satın al", "Delete account", "Place order", "Submit", "Çıkış yap"):
            self.assertTrue(goz.FINAL.search(goz.fold(label)), label)
        for label in ("Silikon vadisi", "Kaydet", "Yeni sekme", "Settings", "Gönderilenler"):
            self.assertFalse(goz.FINAL.search(goz.fold(label)), label)

    def test_once(self):
        self.assertEqual(goz.once("56 min 56 min"), "56 min")
        self.assertEqual(goz.once("Kaydet"), "Kaydet")


class Controls(unittest.TestCase):
    def eye(self):
        from types import SimpleNamespace as NS
        e = goz.Eye.__new__(goz.Eye)
        e.nodes, e.count = {}, 0
        e.at = NS(StateType=NS(SHOWING=1, ENABLED=2, FOCUSED=3))
        return e

    def button(self, name, states=(1, 2)):
        node = Mock()
        node.get_name.return_value, node.get_role_name.return_value = name, "button"
        node.get_state_set.return_value.contains = lambda s: s in states
        return node

    def fresh_eye(self):
        with patch.object(goz.m, "session"), patch.object(goz.browser, "connect", return_value=self.eye().at):
            return goz.Eye()

    def test_first_request_can_check_a_button(self):
        e = self.fresh_eye()
        node = self.button("Sil", (1, 2, 3))
        e.window = lambda: dict(misafir="", kutu=[0, 0, 50, 50])
        e.scale = lambda box: 1
        e.walk = lambda *a: [(node, "button", False, node.get_state_set())]
        e.place = lambda *a: [0, 0, 20, 20]
        for order in (dict(op="altinda", x=1, y=1), dict(op="odaktaki")):
            with self.subTest(order=order):
                self.assertEqual(goz.answer(e, order)["oge"]["ad"], "Sil")

    def test_focus_must_stay_on_the_original_field(self):
        e, search, draft = self.eye(), self.button("Ara"), self.button("Mesaj", (1, 2, 3))
        search.get_role_name.return_value = draft.get_role_name.return_value = "entry"
        search.get_attributes.return_value = {}
        e.at.Component = e.at.EditableText = Mock()
        e.at.Text = Mock(get_text=lambda *_: "Edirne")
        e.writing_field = lambda: draft
        number = e.keep(search, "entry", "Ara")
        with patch.object(goz.time, "sleep"), self.assertRaises(goz.m.Hata):
            e.write(number, "Edirne")
        e.at.EditableText.set_text_contents.assert_not_called()
        self.assertIs(e.nodes[number][0], search)

    def test_a_number_never_means_another_button(self):
        e = self.eye()
        first = e.keep(self.button("Taslak"), "button", "Taslak")
        later = e.keep(self.button("Sil"), "button", "Sil")
        self.assertNotEqual(first, later)
        self.assertEqual(e.same_thing(first)[2], "Taslak")

    def test_restart_cannot_reuse_an_old_number(self):
        first, next_eye = self.fresh_eye(), self.fresh_eye()
        number = first.keep(self.button("Ayarlar"), "button", "Ayarlar")
        current = next_eye.keep(self.button("Sil"), "button", "Sil")
        with patch.object(goz.browser, "act") as press:
            with self.assertRaises(goz.m.Hata):
                next_eye.press(number)
            press.assert_not_called()
            self.assertEqual(next_eye.press(current), "Sil")

    def test_a_changed_button_is_not_pressed(self):
        e, node = self.eye(), self.button("Taslak")
        number = e.keep(node, "button", "Taslak")
        node.get_name.return_value = "Hesabı sil"
        with self.assertRaisesRegex(goz.m.Hata, "değişti"):
            e.same_thing(number)
        with self.assertRaises(goz.m.Hata):
            e.same_thing(999)

    def test_private_screens(self):
        for title in ("Brave Yeni Özel Pencere", "Ziraat Bankası - Giriş yap", "Bitwarden", "New Private Window - Brave", "Sign in - Google Accounts"):
            self.assertTrue(goz.PRIVATE.search(goz.fold(title)), title)
        self.assertTrue(goz.HIDDEN.search(goz.fold("Example Domain - Brave (Private)")))
        self.assertTrue(goz.HIDDEN.search(goz.fold("Yeni Sekme - Brave (Private with Tor)")))
        self.assertFalse(goz.HIDDEN.search(goz.fold("C++ (private members) nedir - Brave")))
        for title in ("Edirne - Vikipedi - Brave", "Bütçe tablosu", "YouTube", "main.py - Kod"):
            self.assertFalse(goz.PRIVATE.search(goz.fold(title)), title)


class Capture(unittest.TestCase):
    def test_close_before_retry(self):
        session = canli.Session(Mock(), Mock(), Mock())
        session.open = True
        screens = [Mock() for _ in range(3)]
        for screen in screens:
            screen.next.side_effect = OSError("kare yok")
        def retry(_):
            if screens[-1].next.called:
                session.stop()
        with patch.object(kare, "Ekran", side_effect=screens), patch.object(canli.time, "sleep", retry):
            session.watch(session.generation)
        for screen in screens:
            screen.close.assert_called_once_with()

    def test_disconnect_when_setup_fails(self):
        wl = Mock()
        with patch.object(kare, "find_library"), patch.object(kare.C, "CDLL", return_value=wl), \
                patch.object(kare.Interface, "in_dll", return_value=kare.Interface()):
            with self.assertRaisesRegex(OSError, "protokol"):
                kare.Ekran()
        wl.wl_display_disconnect.assert_called_once_with(wl.wl_display_connect.return_value)


class Service(unittest.TestCase):
    """Run the socket handler with a fake desktop, without opening a socket or starting threads."""
    def setUp(self):
        self.eye, self.layer, self.bridge = Mock(), Mock(), Mock()
        gi = MagicMock()
        gi.repository.GLib.idle_add.side_effect = lambda fn, *args: fn(*args)
        modules = {"gi": gi, "gi.repository": gi.repository, "katman": Mock(Katman=lambda: self.layer),
                   "fareyeri": Mock(), "isaretci": Mock(), "kopru": Mock(Kopru=lambda: self.bridge)}
        with patch.dict(sys.modules, modules), patch.object(canli, "Goz", return_value=self.eye), patch.object(canli, "Activity"), \
                patch.object(canli, "signal"), patch.object(canli.subprocess, "run", return_value=Mock(stdout="[]")), patch.object(canli, "SOCKET"), \
                patch.object(canli.socket, "socket") as server, patch.object(canli.threading, "Thread") as thread, patch.object(canli.os, "umask"):
            server.return_value.accept.side_effect = [(Mock(), None), StopIteration]
            canli.main()
            with self.assertRaises(StopIteration):
                thread.call_args.kwargs["target"]()
            self.serve = thread.call_args.kwargs["target"]
        self.enterContext(patch.object(canli.threading.Thread, "start"))

    def call(self, **order):
        conn = MagicMock()
        conn.makefile.return_value.readline.return_value = json.dumps(order)
        if order["op"] == "akis":
            conn.sendall.side_effect = BrokenPipeError
        self.serve(conn)
        return json.loads(conn.sendall.call_args_list[0].args[0])

    def test_stop_during_cursor_travel(self):
        box = [0, 0, 30, 30]
        self.eye.ask.return_value = dict(pencere=dict(id=5, app="brave", kutu=[0, 0, 800, 600]))
        self.bridge.ask.return_value = dict(tamam=True)
        self.layer.go.side_effect = lambda *a: self.call(op="dur")
        for order in (dict(op="bas", id=7), dict(op="sayfa_adim", adim={"is": "bas", "no": 1})):
            with self.subTest(op=order["op"]):
                self.eye.ask.reset_mock()
                result = self.call(**order, kutu=box)
                self.assertNotIn("bas", [c.args[0]["op"] for c in self.eye.ask.call_args_list])
                self.bridge.ask.assert_not_called()
                self.assertIn("hata", result)

    def test_stream_forgets_the_pause(self):
        with patch.object(Path, "read_text", return_value="false"):
            self.call(op="ac")
        flow = canli.Session(self.eye, None, Mock())
        def frames(stay):
            if not stay:
                return
            def frame(words):
                self.eye.ask.return_value = dict(pencere={}, metin=words)
                flow.refresh(flow.generation)
            frame("önce")
            self.call(op="duraklat")
            frame("sonra\nkişisel not")
            self.call(op="surdur")
            frame("sonra")
            self.assertEqual(flow.notes, [])
        self.layer.stay.side_effect = frames
        def session(eye, activity, tell, push):
            flow.push = push
            return flow
        with patch.object(canli, "Session", session):
            row = self.call(op="akis")
        self.assertEqual(row.get("sahne", {}).get("metin"), "sonra", row)
        self.assertEqual(row["olay"], "")
        self.assertEqual([c.args[0]["op"] for c in self.eye.ask.call_args_list].count("sahne"), 2)

    def test_mouse_and_keyboard_look_up_the_button(self):
        for order in (dict(op="altinda", x=1, y=2), dict(op="odaktaki")):
            with self.subTest(order=order):
                self.eye.ask.return_value = dict(oge=dict(ad="Gönder", rol="button"))
                self.assertEqual(self.call(**order), self.eye.ask.return_value)
                self.eye.ask.assert_called_with(order)


if __name__ == "__main__":
    unittest.main()
