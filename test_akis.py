"""python3 -B -m unittest test_akis   -- no screen, no network"""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

import akis
import test_yerel_beyin as t
import yerel_beyin as y


def scene(text, name="Sayfa", **more):
    return dict(pencere=dict(id=7, ad=name), metin=text, gizli=False, **more)


class Stream(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        old, akis.SOCKET = akis.SOCKET, Path(self.dir.name) / "s"
        self.addCleanup(setattr, akis, "SOCKET", old)
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(akis.SOCKET))
        self.server.listen(1)
        self.addCleanup(self.server.close)
        self.flow = akis.Akis()
        self.conn = self.server.accept()[0]
        self.addCleanup(self.conn.close)
        self.addCleanup(self.flow.close)
        self.send(scene("a\nb"))

    def send(self, s, event="", **more):
        self.conn.sendall(json.dumps(dict(sahne=s, saat="02:00:00", olay=event, **more)).encode() + b"\n")
        time.sleep(.05)

    def test_what_happened_in_between_is_told_once(self):
        self.send(scene("a\nc"), "yeni yazı: c", kare="K1")
        self.send(scene("a\nd"), "yeni yazı: d", kare="K2")
        self.assertEqual(self.flow.take(), (["02:00:00 yeni yazı: c", "02:00:00 yeni yazı: d"], ["K1"]))
        self.assertEqual(self.flow.take(), ([], []))

    def test_a_change_before_the_wait_counts(self):
        """The user had moved while the model was still thinking; it then waited for the next change, and the user for the model."""
        self.send(scene("a\nc"), "yeni yazı: c")
        self.assertTrue(self.flow.moved("a\nb"))
        began = time.monotonic()
        self.assertTrue(self.flow.wait("a\nb", 5, lambda: False))
        self.assertLess(time.monotonic() - began, 1.5)

    def test_clocks_and_films_do_not_wake(self):
        def run():
            for n in range(12):
                self.send(scene(f"a\nb\n0:{n}"), "görüntü değişti, yazılar aynı")
                time.sleep(.15)
        threading.Thread(target=run, daemon=True).start()
        self.assertFalse(self.flow.wait("a\nb", 2.2, lambda: False))

    def test_a_lone_picture_change_wakes_when_it_rests(self):
        self.send(scene("a\nb"), "görüntü değişti, yazılar aynı")
        self.assertTrue(self.flow.wait("a\nb", 5, lambda: False))

    def test_a_pause_while_typing_is_not_the_end(self):
        for text in ("Me", "Mer", "Merhaba"):
            self.send(scene(f"[İleti] = {text}\na\nb"), "yeni yazı")
        began = time.monotonic()
        self.assertTrue(self.flow.wait("[İleti] = (boş)\na\nb", 6, lambda: False))
        self.assertGreater(time.monotonic() - began, 2.5)

    def test_a_page_that_never_rests_does_not_hide_a_change(self):
        def run():
            for n in range(30):
                self.send(scene("a\nc"), "görüntü değişti, yazılar aynı")
        threading.Thread(target=run, daemon=True).start()
        began = time.monotonic()
        self.assertTrue(self.flow.wait("a\nb", 8, lambda: False))
        self.assertLess(time.monotonic() - began, 3.5)

    def test_the_service_going_away_ends_the_wait(self):
        threading.Timer(.3, self.conn.shutdown, (socket.SHUT_RDWR,)).start()
        self.assertFalse(self.flow.wait("a\nb", 30, lambda: False))
        self.assertFalse(self.flow.alive)

    def test_a_look_older_than_the_models_is_no_news(self):
        """The stream was half a second behind the agent's own step and called it a change."""
        self.flow.since = time.monotonic()
        self.assertFalse(self.flow.moved("a\nx"))
        self.assertFalse(self.flow.wait("a\nx", .6, lambda: False))
        self.send(scene("a\ny"), "yeni yazı: y")
        self.assertTrue(self.flow.moved("a\nx"))

    def test_private(self):
        self.send(dict(pencere=dict(ad="(özel ekran)"), gizli=True), "özel bir ekran öne geldi")
        self.assertFalse(self.flow.moved("a\nb"))


TURN = '{"asistan_kim": "siyah", "son_adim": "d5 oynandı", "siradaki": "%s"}'


class Loop(unittest.TestCase):
    """The loop itself, on a screen that somebody else changes too."""

    def setUp(self):
        self.old = os.getcwd(), y.Tools
        self.dir = tempfile.TemporaryDirectory()
        os.chdir(self.dir.name)
        y.Tools = t.NoTools
        b = self.b = y.Brain(False)
        b.sent = []
        b.emit, b.hands, b.save, b.well = b.sent.append, lambda: None, lambda: None, lambda **_: None
        b.direct = lambda: None
        b.view = lambda heard: ""
        b.names = {"fare", "bekle", "ekran"}
        b.tools = Mock(specs=[{"name": n} for n in ("fare", "bekle", "ekran")], note={})
        b.tools.call.return_value = ("resim", [])
        b.judge = lambda *_: ("izin", "")
        self.page = "tahta\nd4"
        b.look = lambda: scene(self.page)
        b.settled = lambda *_: []

    def tearDown(self):
        os.chdir(self.old[0])
        y.Tools = self.old[1]
        self.dir.cleanup()

    def play(self, *answers, text="Bununla devam et"):
        """Each answer: (text, calls) or a function of the messages."""
        self.asked, left = [], list(answers)

        def think(messages, thinking, limit=3000):
            self.asked.append((json.dumps(messages, ensure_ascii=False), thinking))
            a = left.pop(0)
            return a(messages) if callable(a) else a
        self.b.think = think
        return self.b.run("[12:00 · yazıldı]\n" + text)

    def test_it_does_not_wait_when_it_is_its_own_turn(self):
        self.b.use = Mock(return_value=("Oldu", []))
        self.play(("Sıra sende.", [t.call("bekle")]), (TURN % "asistan", []), ("", [t.call("fare", eylem="git", x=1, y=1)]), ("Bitti mi?", []))
        self.assertEqual([c.args[0] for c in self.b.use.call_args_list], ["fare"])
        self.assertNotIn("Sıra sende.", json.dumps(self.b.sent, ensure_ascii=False))     # and nothing wrong was said
        self.assertIn("sıra SENDE", self.asked[2][0])

    # The page in front as its own parts, through the browser extension.
    PARTS = {"baslik": "Posta", "adres": "https://posta", "sekme": 3, "satirlar": ["[1] düğme: Yaz", "[2] alan: Kime = «»", "[3] düğme: Gönder", "[4] düğme: İleri"],
             "ogeler": [{"no": 1, "tur": "düğme", "ad": "Yaz"}, {"no": 2, "tur": "alan", "ad": "Kime", "surum": 1}, {"no": 3, "tur": "düğme", "ad": "Gönder"}, {"no": 4, "tur": "düğme", "ad": "İleri"},
                        {"no": 5, "tur": "alan", "ad": "Şifre", "hal": "gizli alan, dokunma"}]}

    def steps(self, *steps, answer=None, **more):
        from home import home_canli
        self.b.page, self.b.deeds, self.b.request = self.PARTS, [], "Ayşe'ye yaz"
        self.b.permission = self.b.__dict__.get("permission") or Mock(return_value={"behavior": "deny"})
        old, home_canli.order = home_canli.order, Mock(side_effect=answer or (lambda *a, **k: {"tamam": True}))
        try:
            return self.b.page_steps({"adimlar": list(steps), **more}), home_canli.order.call_args_list
        finally:
            home_canli.order = old

    def test_a_plan_stops_where_the_user_says_no(self):
        from izin import karar
        self.b.judge = karar
        self.b.look_page = lambda: self.PARTS
        told, done = self.steps({"is": "yaz", "no": 2, "metin": "Ayşe"}, {"is": "bas", "no": 3}, {"is": "bas", "no": 4}, sonuc="Gönderdim.")
        self.assertEqual([c.args[0]["adim"]["no"] for c in done], [2])
        self.assertIn("Kullanıcı onaylamadı", told)
        self.assertEqual((self.b.finish, self.b.refused, self.b.deeds), ("", True, ["yaz “Kime” = “Ayşe”"]))

    def test_a_step_carries_the_name_it_was_allowed_under(self):
        _, done = self.steps({"is": "bas", "no": 4})
        self.assertEqual(done[0].args[0]["adim"]["ad"], "İleri")            # the page refuses when "Next" has become "Send"

    def test_what_is_not_there_is_not_pressed(self):
        for step in ({"is": "bas", "no": 99}, {"is": "yaz", "no": 5, "metin": "1234"}, {"is": "surukle", "no": 1, "hedef": 98}):
            told, done = self.steps(step)
            self.assertIn("HATA", told)
            self.assertFalse(done)

    def test_no_click_or_write_by_focus(self):
        from izin import karar
        self.b.judge = karar
        for kind in ("bas", "cift", "yaz", "sec", "surukle"):
            for number in (0, None, False, 1.5):
                with self.subTest(kind=kind, number=number):
                    told, done = self.steps({"is": kind, "no": number, "metin": "Merhaba"})
                    self.assertFalse(done)
                    self.assertIn("HATA", told)
        told, done = self.steps({"is": "tus", "no": 0, "metin": "space"})
        self.assertFalse(done)
        self.assertIn("HATA", told)

    def test_user_starts_typing_between_fields(self):
        message = {"no": 6, "tur": "alan", "ad": "İleti", "surum": 2}
        self.PARTS = dict(self.PARTS, ogeler=[*self.PARTS["ogeler"], message])
        for change in (dict(surum=3), dict(hal="imleç burada"), dict(ad="Başka alan")):
            with self.subTest(change=change):
                fresh = dict(self.PARTS, ogeler=[dict(message, **change)])
                self.b.look_page = Mock(side_effect=[self.PARTS, fresh])
                told, done = self.steps({"is": "yaz", "no": 2, "metin": "Ayşe"}, {"is": "yaz", "no": 6, "metin": "Merhaba"})
                self.assertEqual([c.args[0]["adim"]["no"] for c in done], [2])
                self.assertIn("HATA", told)

    def test_click_then_write_in_the_same_field(self):
        self.b.look_page = lambda: dict(self.PARTS, ogeler=[dict(self.PARTS["ogeler"][1], hal="imleç burada")])
        _, done = self.steps({"is": "bas", "no": 2}, {"is": "yaz", "no": 2, "metin": "Ayşe"})
        self.assertEqual([c.args[0]["adim"]["is"] for c in done], ["bas", "yaz"])

    def test_a_click_or_tab_that_moves_the_focus_is_our_own(self):
        """A search icon opens the box, Tab goes to the next field: that is not the user writing there."""
        field = dict(self.PARTS["ogeler"][1], hal="imleç burada")
        self.b.look_page, self.b.page_stop = lambda: dict(self.PARTS, ogeler=[field]), ""
        for first in ({"is": "bas", "no": 1}, {"is": "tus", "no": 0, "metin": "Tab"}):
            with self.subTest(first=first):
                self.b.permission = Mock(return_value={"behavior": "allow"})
                _, done = self.steps(first, {"is": "yaz", "no": 2, "metin": "Edirne"})
                self.assertEqual([c.args[0]["adim"]["is"] for c in done], [first["is"], "yaz"])
                self.assertEqual(self.b.page_stop, "")

    def test_a_step_without_effect_is_told_and_ends_the_plan(self):
        told, done = self.steps({"is": "bas", "no": 1}, {"is": "bas", "no": 4}, answer=lambda *a, **k: {"tamam": True, "etkisiz": True})
        self.assertIn("HİÇBİR ŞEY değişmedi", told)
        self.assertEqual(len(done), 1)

    def test_who_wants_to_learn_is_shown_not_served(self):
        self.b.wanted = "ogret"
        told, done = self.steps({"is": "bas", "no": 1})
        self.assertIn("öğrenmek istiyor", told)
        self.assertFalse(done)

    def test_work_on_the_page_does_not_touch_files_unasked(self):
        """"Put my screenshots in the folder", said of a page, moved real pictures out of a project."""
        self.b.this_page, self.b.request, self.b.refused = True, "ekran görüntülerini klasöre koy", False
        self.b.permission, self.b.shell = Mock(return_value={"behavior": "deny"}), Mock(return_value="")
        from izin import karar
        self.b.judge = karar
        self.b.names = {*self.b.names, "komut"}
        result = self.b.use("komut", {"komut": "mv ~/a/*.png ~/b/", "amac": "taşı"})
        self.assertIn("onaylamadı", result[0] if isinstance(result, tuple) else result)
        self.b.shell.assert_not_called()
        self.b.page, self.b.specs = self.PARTS, [{"function": {"name": n}} for n in ("komut", "sor", "tikla")]
        self.assertEqual([x["function"]["name"] for x in self.b.offered()], ["adimlar", "sor"])

    def test_waiting_is_taken_away_when_it_is_its_turn(self):
        """The check said twice that it was its turn, the model chose to wait again, and was let."""
        self.b.use = Mock(return_value=("Oldu", []))
        choices = []
        wait, mine = ("Sıra sende.", [t.call("bekle")]), (TURN % "asistan", [])
        see = lambda a: lambda _: (choices.append(self.b.act_now), a)[1]
        out = self.play(see(wait), mine, see(wait), mine, see(wait), mine, see(wait), mine)
        self.assertEqual(choices, [False, True, True, True])
        self.b.use.assert_not_called()
        self.assertIn("Sıra bende", out)

    def test_a_game_does_not_end_with_a_sentence(self):
        """"At e4'e gidiyor" was the last word, and nothing had moved."""
        self.b.use = Mock(return_value=("Oldu", []))
        press = ("", [t.call("fare", eylem="tikla", x=1, y=1)])
        out = self.play(press, (TURN % "asistan", []), (TURN % "asistan", []), press, (TURN % "asistan", []), ("At e4'e gidiyor.", []), (TURN % "asistan", []), press,
                        (TURN.replace("d5 oynandı", "Mat oldu, sen kazandın") % "bitti", []), text="Karşılıklı oynayalım")
        self.assertEqual(self.b.use.call_count, 3)
        self.assertEqual(out, "Mat oldu, sen kazandın.")

    def test_the_note_about_a_broken_request_is_not_learned(self):
        """"Bu iş yarıda kaldı." stood in the talk from the evening before, and at the next request it came back as the answer."""
        self.b.talk = [{"role": "user", "content": "[1] eski istek"}, {"role": "assistant", "content": "Bu iş yarıda kaldı. Adım sonuçlarını kontrol et."},
                       {"role": "user", "content": "[2] saat kaç"}, {"role": "assistant", "content": "Saat 3."}]
        self.b.on_page = True
        self.b.view = lambda heard: setattr(self.b, "on_page", True) or ""
        self.b.use = Mock(return_value=("Oldu", []))
        self.play(("Bitti mi?", []), text="Bu tahtadaki oyunumuza devam et")
        self.assertNotIn("yarıda kaldı", self.asked[0][0])
        self.assertNotIn("eski istek", self.asked[0][0])
        self.assertIn("Saat 3.", self.asked[0][0])

    def quick(self, **answers):
        """The quick half of its head, with fixed answers; what it was asked is kept."""
        self.quick_asked = []
        def decide(state, questions, *_):
            self.quick_asked.append(tuple(questions))
            return {k: answers[k] for k in questions if k in answers}
        self.b.decide = decide
        self.b.names = {*self.b.names, "tikla"}
        self.b.tools.specs = [{"name": n} for n in self.b.names]
        self.b.on_page = True
        self.b.view = lambda heard: setattr(self.b, "on_page", True) or ""
        self.page = "Posta kutusu, iki ileti var"
        self.b.look = lambda: dict(scene(self.page), ogeler=[dict(ad="Yeni ileti", rol="button", sayfa=True), dict(ad="Taslaklar", rol="button", sayfa=True)])

    def test_a_clear_press_needs_no_thought(self):
        self.quick(adim=("bas", .7), oge=("0", .95))
        def use(name, args):
            self.page = "Yeni ileti penceresi, alanlar boş"
            self.b.decide = lambda *_: {"adim": ("yaz", .9), "oge": ("hicbiri", .9)}
            return "Bastım", []
        self.b.use = Mock(side_effect=use)
        self.play(("Bitti mi?", []), text="Yeni bir ileti aç")
        self.assertEqual(self.b.use.call_args_list[0].args, ("tikla", {"oge": "Yeni ileti"}))
        self.assertEqual(len(self.asked), 1)                                    # the slow half was asked only afterwards

    def test_when_not_sure_it_thinks(self):
        for adim, oge in ((("bas", .7), ("0", .85)), (("baska", .8), ("0", .97)), (("bas", .3), ("0", .97)), (("bas", .9), ("hicbiri", .95))):
            self.quick(adim=adim, oge=oge)
            self.b.use = Mock(return_value=("Bastım", []))
            self.b.talk = []
            self.play(("Bitti mi?", []), text="Yeni bir ileti aç")
            self.b.use.assert_not_called()

    def test_a_press_that_does_nothing_is_not_repeated(self):
        self.quick(adim=("bas", .9), oge=("0", .99))
        self.b.use = Mock(return_value=("Bastım", []))
        self.play(("Bitti mi?", []), text="Yeni bir ileti aç")
        self.assertEqual(self.b.use.call_count, 1)

    def test_it_waits_and_says_for_what(self):
        self.b.use = Mock(return_value=("Değişti.", []))
        self.play(("", [t.call("bekle")]), (TURN % "kullanici", []), ("Bitti mi?", []))
        self.assertEqual([c.args[0] for c in self.b.use.call_args_list], ["bekle"])
        self.assertIn("Sıra sende.", json.dumps(self.b.sent, ensure_ascii=False))

    def test_every_decision_sees_the_present(self):
        def use(name, args):
            self.page = "tahta\nd4\nd5\nc4"                              # its own step and the user's answer
            return "Oldu", []
        self.b.use = Mock(side_effect=use)
        self.b.sight = None
        self.play(("", [t.call("ekran")]), ("", [t.call("fare", eylem="git", x=1, y=1)]), ("Bitti mi?", []))
        self.assertIn("ŞU ANKİ EKRAN", self.asked[-1][0])
        self.assertIn("c4", self.asked[-1][0])
        self.assertNotIn("ŞU ANKİ EKRAN", json.dumps(self.b.talk, ensure_ascii=False))       # never kept

    def test_the_same_failed_step_is_not_tried_again_and_again(self):
        self.b.use = Mock(return_value=("HATA: olmadı", []))
        same = ("", [t.call("fare", eylem="tikla", x=1, y=1)])
        self.play(same, same, same, same, ("Bunu yapamadım, nasıl devam edeyim?", []))
        self.assertEqual(self.b.use.call_count, 2)
        self.assertTrue(self.asked[-1][1])                     # and in the end it thinks it over
        self.assertLess(sum(bool(m.get("tool_calls")) for m in self.b.talk), 4)              # the row of failures is gone from the talk

    def test_no_step_out_of_turn(self):
        """It pressed "1 taş al" while it was the user's turn; only the user's quicker click saved the game."""
        self.b.use = Mock(return_value=("Değişti.", []))
        press = ("", [t.call("fare", eylem="tikla", x=1, y=1)])
        # its first step is checked, after its own step only one question is asked, and then it waits
        self.play(press, (TURN % "kullanici", []), press, (TURN % "kullanici", []), ("Bitti mi?", []), text="Karşılıklı oynayalım")
        self.assertEqual([c.args[0] for c in self.b.use.call_args_list], ["bekle", "fare", "bekle"])

    def test_what_the_user_says_meanwhile_changes_the_next_step(self):
        """"Daha resmi olsun", "vazgeçtim, perşembe": it was ignored until the work was over."""
        self.b.use = Mock(return_value=("Oldu", []))
        late = lambda _: (self.b.note("vazgeçtim, perşembe olsun"), ("", [t.call("fare", eylem="git", x=1, y=1)]))[1]
        def heard(_): self.b.note("bir de saat 3"); raise y.Heard
        self.play(late, heard, ("", [t.call("fare", eylem="git", x=2, y=2)]), ("Bitti mi?", []))
        self.assertEqual([c.args[1]["x"] for c in self.b.use.call_args_list], [2])          # decided before the user spoke: not carried out
        self.assertIn("perşembe olsun", self.asked[2][0])
        self.assertIn("bir de saat 3", self.asked[2][0])
        self.assertIn("Duydum: ", json.dumps(self.b.sent, ensure_ascii=False))

    def test_a_decision_about_a_past_screen_is_not_carried_out(self):
        self.b.use = Mock(return_value=("Oldu", []))
        self.b.watching = lambda: setattr(self.b, "flow", self.b.flow or Mock(alive=True, moved=Mock(side_effect=[True, False, False]), take=lambda: ([], [])))
        self.b.watching()
        self.b.unwatch = lambda: None
        step = ("", [t.call("fare", eylem="git", x=1, y=1)])
        self.play(step, step, ("Bitti mi?", []))
        self.assertEqual(self.b.use.call_count, 1)
        self.assertIn("sen karar verirken ekran değişti", self.asked[1][0])


if __name__ == "__main__":
    unittest.main()
