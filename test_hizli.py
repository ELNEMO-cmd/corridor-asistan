"""python3 -B -m unittest test_hizli"""
import unittest
import hizli
from hizli import heard, read


class Sentences(unittest.TestCase):
    def test_clear(self):
        w = lambda op, **k: [("pencere", {"eylem": op, "id": "odak", **k})]
        for said, want in {
            "Terminal aç": [("ac", {"ne": "Alacritty"})], "Terminali aç.": [("ac", {"ne": "Alacritty"})], "Lütfen tarayıcıyı açar mısın?": [("ac", {"ne": "Brave"})],
            "ChatGPT'yi aç": [("ac", {"ne": "chatgpt"})], "Bir terminal aç.": [("ac", {"ne": "Alacritty"})],
            "Bu pencereyi ikinci ekrana taşı": w("tasi", masaustu=2), "bu pencereyi 3. masaüstüne gönder": w("tasi", masaustu=3), "Pencereyi 2 masaüstüne taşı": w("tasi", masaustu=2),
            "Pencereyi sola al": w("sol"), "bu pencereyi sağ yarıya koy": w("sag"), "Bu pencereyi büyüt": w("buyut"), "Pencereyi küçült.": w("kucult"), "Şu pencereyi kapat": w("kapat"),
            "İkinci masaüstüne geç": [("masaustu", {"eylem": "git", "numara": 2})], "3. masaüstüne git": [("masaustu", {"eylem": "git", "numara": 3})],
            "Ana ekrana dön": [("masaustu", {"eylem": "git", "numara": "home"})],
            "Sesi kapat": [("ses", {"sessiz": True})], "SESİ KES!": [("ses", {"sessiz": True})], "Sesi aç": [("ses", {"sessiz": False})], "sesi biraz kıs": [("ses", {"fark": -10})],
            "Sesi yüzde kırka getir.": [("ses", {"yuzde": 40})], "sesi %35 yap": [("ses", {"yuzde": 35})], "sesi yirmi beşe getir": [("ses", {"yuzde": 25})], "Sesi 100'e getir": [("ses", {"yuzde": 100})],
            "Parlaklığı artır": [("parlaklik", {"fark": 10})], "parlaklığı 60 yap": [("parlaklik", {"yuzde": 60})], "Geri al": [("geri_al", {})], "Windows'ta hesap makinesini aç": [("windows", {"eylem": "ac", "ne": "hesap makinesi"})], "Zorin'de dosyaları aç": [("zorin", {"eylem": "ac", "ne": "dosyalar"})],
            "Windows'u kapat, kapanınca Zorin'i aç": [("kapi", {"ad": "windows", "eylem": "kapat"}), ("kapi", {"ad": "zorin", "eylem": "ac"})], "Zorin'i başlat": [("kapi", {"ad": "zorin", "eylem": "ac"})],
            "Bunu ikinci ekrana taşı": [("pencere", {"eylem": "tasi", "id": "secili", "masaustu": 2})], "şunu sola al": [("pencere", {"eylem": "sol", "id": "secili"})], "bunu kapat": [("pencere", {"eylem": "kapat", "id": "secili"})],
            "Windows'a geç": [("kapi", {"ad": "windows", "eylem": "goster"})], "zorin ekranına geç": [("kapi", {"ad": "zorin", "eylem": "goster"})], "Niye çalışmadı?": [("neden", {})], "Neden yapmadın?": [("neden", {})], "ne anladın": [("neden", {})], "Son isteği göster": [("neden", {})], "Sistem durumu nasıl?": [("durum_ozeti", {})], "Saat kaç?": [("saat", {})], "Zorin açık mı?": [("kapi_sor", {"ad": "zorin"})], "Windows kapalı mı?": [("kapi_sor", {"ad": "windows"})], "Pil ne kadar?": [("pil", {})],
            "Sesi kapat ve terminali aç": [("ses", {"sessiz": True}), ("ac", {"ne": "Alacritty"})],
            "2. masaüstüne geç, tarayıcıyı aç": [("masaustu", {"eylem": "git", "numara": 2}), ("ac", {"ne": "Brave"})],
        }.items():
            with self.subTest(said): self.assertEqual([x[:2] for x in read(said) or []], want)

    def test_heard(self):
        for said, want in {"Saat kaç? Sat kaç?": "Saat kaç?", "Saat kaç? Saat kaç? Saati kaç?": "Saat kaç?", "Gevi all.": "geri al", "Sesi küs.": "sesi kıs", "Geri alın.": "geri al", "Ana ekrana döb.": "ana ekrana dön",
                           "İkinci masa üstüne geç.": "İkinci masa üstüne geç.", "Sesi kapat.": "Sesi kapat.", "Bu pencereyi kapat.": "Bu pencereyi kapat.", "Lora.": "Lora.", "Sesi kapatma.": "Sesi kapatma.",
                           "Süt al. Ekmek al.": "Süt al. Ekmek al.", "Hava nasıl?": "Hava nasıl?", "Dosyayı aç.": "Dosyayı aç.", "": ""}.items():
            with self.subTest(said): self.assertEqual(heard(said), want)

    def test_no_guessed_actions_or_discarded_corrections(self):
        for said in ("Sesi açma", "Terminali açma", "Sesi aç. Sesi açma.", "Sesi kapat. Sesi kapatma!",
                     "Bu pencereyi sola al. Bu pencereyi sağa al.", "Bu pencereyi kapat. Bu pencereyi kapatma.",
                     "Geri kal", "Geri at", "Geri al mı?", "Sesi aç mı", "Sesli aç", "Terminali aç mı?",
                     "Sesi %15 yap. Sesi %95 yap.", "Sesi kapat değil", "Terminali açık", "Geri alma"):
            with self.subTest(said):
                self.assertEqual(heard(said), said)

    def test_slightly_louder_also_unmutes_when_explicitly_asked_to_open_sound(self):
        self.assertEqual(read("Sesi biraz aç")[0][:2], ("ses", {"fark": 10, "sessiz": False}))
        self.assertEqual(read("Sesi biraz artır")[0][:2], ("ses", {"fark": 10}))

    def test_different_questions_are_not_clock_or_battery_queries(self):
        for said in ("Saat kaçta?", "Saat kaçtı?", "Saat kaç? Saat kaçta?", "Pil ne kadardı?"):
            with self.subTest(said=said):
                self.assertEqual(heard(said), said)
                self.assertIsNone(read(said))

    def test_no_adding_alternatives_or_executing_a_deferred_command_now(self):
        for said in ("Sesi yirmi otuz yap", "Parlaklığı üç beş yap", "Sonra sesi kapat", "Terminali aç, sonra"):
            with self.subTest(said=said):
                self.assertIsNone(read(said))

    def test_where_the_user_is(self):
        for where, said, want in (("zorin", "Tarayıcı aç.", ("zorin", {"eylem": "ac", "ne": "tarayici"})), ("windows", "tarayıcıyı aç", ("windows", {"eylem": "ac", "ne": "tarayici"})), ("zorin", "hesap makinesini aç", ("zorin", {"eylem": "ac", "ne": "hesap makinesi"})),
                                  ("zorin", "laptopta tarayıcıyı aç", ("ac", {"ne": "Brave"})), ("zorin", "chatgpt aç", ("ac", {"ne": "chatgpt"})), ("", "tarayıcı aç", ("ac", {"ne": "Brave"})), ("zorin", "ikinci masaüstü", ("masaustu", {"eylem": "git", "numara": 2}))):
            self.assertEqual(read(said, where)[0][:2], want, (where, said))
        self.assertIsNone(read("bu pencereyi kapat", "zorin"))
        for said in ("İzlediğiniz için teşekkür ederim.", "Altyazı M.K.", "Teşekkürler. Teşekkürler."): self.assertTrue(hizli.NOISE.fullmatch(said), said)
        self.assertFalse(hizli.NOISE.fullmatch("Teşekkürler."))

    def test_where_after_each_switch(self):
        steps = read("Windows'a geç ve terminali aç, Zorin'e geç, tarayıcıyı aç, ana ekrana dön, terminal aç")
        self.assertEqual([s[0] for s in steps], ["kapi", "windows", "kapi", "zorin", "masaustu", "ac"])

    def test_said_fast(self):
        for said in ("Treygi aç.", "Treyji aç.", "Trayıcı aç"): self.assertEqual(heard(said), "tarayıcıyı aç", said)
        for said in ("Kapıyı aç", "Trafik aç", "Haritayı aç"): self.assertEqual(heard(said), said)
        self.assertEqual([s[0:2] for s in read("Zorini kapat. Windows'a geç.")], [("kapi", {"ad": "zorin", "eylem": "kapat"}), ("kapi", {"ad": "windows", "eylem": "goster"})])

    def test_left_to_the_model(self):
        for said in ("Sesi kapatma", "Terminali açma", "terminal nedir", "Terminal aç ve hava durumuna bak", "tarayıcıda youtube aç", "bunu sil", "bunu oku", "pencereleri kapat", "bütün pencereleri kapat",
                     "sesi 140 yap", "sesi neden kapattın", "Windows'u kapatma", "Windows'u kapatayım mı", "bu pencereyi kapatıp yenisini aç", "dosyayı geri al", "terminali aç diyen kim", "sesi kırk kere aç",
                     "ikinci sekmeye geç", "Terminali sol yarıya al", "", "ve", "geri al ve sesi aç", "0. masaüstüne geç", "ekranı kapat"):
            with self.subTest(said): self.assertIsNone(read(said))


class Front(unittest.TestCase):
    def test_commands(self):
        for action, phrases in {
            "yeni_sekme": "yeni sekme|yeni sekme aç|Yeni bir sekme aç.|lütfen yeni sekme açsana|bir yeni sekme aç",
            "ctrl+w": "sekmeyi kapat|bu sekmeyi kapat|şu sekmeyi kapatsana|Lütfen, sekmeyi kapat.",
            "ctrl+shift+t": "kapattığım sekmeyi geri aç|son kapattığım sekmeyi aç|kapalı sekmeyi geri aç",
            "sonraki_sekme": "sonraki sekme|sonraki sekmeye geç|bir sonraki sekmeye git",
            "onceki_sekme": "önceki sekme|önceki sekmeye geç|bir önceki sekmeye dön",
            "Page_Down": "aşağı kaydır|biraz aşağı in|sayfayı aşağı kaydır|aşağıya kaydırsana",
            "Page_Up": "yukarı kaydır|biraz yukarı çık|sayfayı yukarı kaydır",
            "ctrl+Home": "sayfanın başına git|sayfanın başına dön",
            "ctrl+End": "sayfanın sonuna git|sayfanın sonuna geç",
            "geri": "geri git|geri dön|geriye git",
            "ileri": "ileri git|İLERİ GİT!",
            "yenile": "sayfayı yenile|bu sayfayı yenilesene",
            "buyut": "tam ekran yap|tam ekran yapsana",
            "restore": "tam ekrandan çık|tam ekrandan çıksana",
            "ctrl+c": "kopyala|lütfen kopyala", "ctrl+v": "yapıştır|yapıştırsana",
            "ctrl+y": "yinele|şimdi yinele", "ctrl+a": "tümünü seç|TÜMÜNÜ SEÇ!",
            "geri_al": "geri al|lütfen geri al",
        }.items():
            if action in ("buyut", "restore"):
                want = ("pencere", dict(id="odak", eylem="geri" if action == "restore" else action))
            elif action == "geri_al":
                want = (action, {})
            elif action.startswith(("ctrl+", "Page_")):
                want = ("klavye", dict(tuslar=action))
            else:
                want = ("sayfa", dict(eylem="islem", islem=action))
            for phrase in phrases.split("|"):
                with self.subTest(phrase):
                    for text in (phrase, heard(phrase)):
                        self.assertEqual([x[:2] for x in read(text, front="Brave") or []], [want])
                    if want[0] == "sayfa" or action in ("ctrl+w", "ctrl+shift+t", "Page_Down", "Page_Up", "ctrl+Home", "ctrl+End"):
                        for app in ("", "Alacritty", "fake-brave"):
                            self.assertIsNone(read(phrase, front=app))

    def test_tab_count(self):
        import masaustu_mcp as desktop
        from unittest.mock import Mock

        def node(role, *children):
            item = Mock()
            item.get_role_name.return_value = role
            item.get_child_count.return_value = len(children)
            item.get_child_at_index.side_effect = children.__getitem__
            return item

        tab = node("page tab")
        pair = node("page tab list", tab, tab)
        self.assertTrue(desktop.multiple_tabs(node("frame", pair)))
        self.assertFalse(desktop.multiple_tabs(node("frame", node("page tab list", tab))))
        self.assertFalse(desktop.multiple_tabs(node("document web", pair)))
        self.assertFalse(desktop.multiple_tabs(node("frame")))

    def test_other_browser(self):
        self.assertEqual(read("geri git", front="Firefox")[0][:2], ("klavye", {"tuslar": "alt+Left"}))
        self.assertIsNone(read("geri git", "windows", front="Brave"))

    def test_unsafe(self):
        for phrase in (
            "Sayfayı kapat", "sekmeyi kapatma", "sekmeyi kapat?", "sekmeyi kapatır mısın?",
            "sekmeyi kapatsam", "eğer açıksa sekmeyi kapat", "sekmeyi kapatınca", "sekmeleri kapat",
            "son sekmeyi kapat", "sekme kapat", "kapat", "tümünü kapat", "yeni sekme açma",
            "yeni sekme mi", "yeni sekme aç?", "‘yeni sekme aç’", '"kopyala"', "“geri dön”",
            "geri", "ileri", "aşağı", "yukarı", "geri dönme", "ileri gitme", "sayfayı yenileme",
            "sayfayı sil", "aşağı kaydır ve gönder", "sonra yukarı kaydır", "geri git sonra ileri git",
            "tam ekran yapma", "tam ekrandan çıkma", "kopyalama", "yapıştırma", "yineleme", "tümünü seçme",
            "bunu kopyala", "metni yapıştır", "yinele ve gönder", "kopyala, yapıştır", "kopyala. Yapıştır.",
            "terminal aç ve kopyala", "kopyala sonra", "geri al?", "geri al ve yinele", "tümünü seç ve sil",
            "sayfayı yenile mi", "satın al", "kapattığım pencereyi geri aç", "kopyala dersen"):
            with self.subTest(phrase):
                self.assertIsNone(read(phrase, front="Brave"))


class Ending(unittest.TestCase):
    def test_ends(self):
        for said in ("Tamamdır, teşekkürler.", "Tamamdır teşekkür", "tamam teşekkür ederim", "Kapat.", "kapat", "Tamam kapat", "Dur!", "Sus artık", "Yeter", "Tamam, bu kadar yeterli.", "Sağ ol Jarvis", "Teşekkürler Jarvis, kapatabilirsin",
                     "Tamam. Göreceğiz. Hadi kapa.", "Teşekkürler. Hadi bye.", "Ya kapatsana kendini.", "Tamam. Teşekkürler. Hadi job.", "tamam hadi siktir git", "Abi bu. Siktir yiğit.", "Kapat. Kapat!", "Tamam eyvallah kapat",
                     "Kapa çeneni", "Sus ya", "Güle güle", "Hadi git artık", "Tamam. Altyazı M.K.", "defol git", "Hey Jarvis dur", "Eyvallah abi", "Tamam", "Hayır, teşekkürler", "Başka bir şey yok, teşekkürler", "Dinlemeyi bırak", "Görüşürüz", "Tamamdır.", "çok teşekkür ederim", "yok", "İptal et", "Boş ver"):
            with self.subTest(said=said):
                self.assertTrue(hizli.ending(said))

    def test_requests_go_on(self):
        for said in ("Sesi kapat", "Zorin'i kapat", "Bu pencereyi kapat", "Tamam, şimdi haritayı aç", "Teşekkür mesajı yaz", "Müziği durdur", "Durum nedir", "Sekmeyi kapat", "Işığı kapat", "Geri git", "Windows'u kapat", "Şunu kapat", "Tamamdır. Teşekkürler. Şimdi basacak mısın gerçekten peki?", "Hayır, niye kapattın?", "Bir çay yap", "Tamamla", "Kapat dediğimde ne oluyor",
                     "Peki yarın hava nasıl", "Dur bir dakika, önce şunu oku", "Yeterince yer var mı", "Evet", "Güzel", "", "Hey Jarvis", "Mikrofon açık mı", "Teşekkürler, bir de saati söyle"):
            with self.subTest(said=said):
                self.assertFalse(hizli.ending(said))


    def test_a_sentence_that_has_only_begun(self):
        for said in ("Tamam", "Peki", "Hayır", "Dur", "Tamamdır"):          # "Tamam… şimdi haritayı aç"
            self.assertFalse(hizli.ending(said, clear=True), said)
        for said in ("Kapat", "Siktir git", "Teşekkürler, görüşürüz"):
            self.assertTrue(hizli.ending(said, clear=True), said)

    def test_perhaps(self):
        self.assertEqual(hizli.parting("Yapşı vdaya çeşme. Yapşıp daya çekme. Kapat. Kapat!"), (True, True))
        self.assertEqual(hizli.parting("Tamamdır. Teşekkürler. Şimdi basacak mısın gerçekten peki?"), (True, False))
        self.assertEqual(hizli.parting("Yarın hava nasıl olacak"), (False, False))

    def test_yes_and_no(self):
        for said in ("Evet", "Evet, kapat.", "olur", "aynen yap", "Onaylıyorum", "Gönder gitsin", "evet tamam", "Kapat. Altyazı M.K."):
            self.assertIs(hizli.agreed(said), True, said)
        for said in ("Hayır", "yok yok dur", "Kapatma", "gönderme sakın", "Vazgeçtim", "evet demedim, yapma", "olmaz", "silme", "konuşmayı kapat", "tamam teşekkürler"):
            self.assertIs(hizli.agreed(said), False, said)
        for said in ("tamam", "Hava nasıl", "ne", ""):
            self.assertIsNone(hizli.agreed(said), said)
        self.assertIs(hizli.agreed("tamam", True), True)
        self.assertEqual([hizli.agreed(t) for t in ("Eveti yap.", "Eveti.", "Hayırı.", "El ait.")], [True, True, False, None])      # how the server wrote short answers down

    def test_serious_confirmation(self):
        for yes, forms in (
            (True, ("Evet", "olur", "tamam sil", "gönder", "onaylıyorum", "Evet, lütfen gönder.", "sil gitsin", "evet onaylıyorum", "gönderin",
                    "Evet lütfen", "Hadi gönder", "Haydi sil")),
            (False, ("onaylamıyorum", "göndermeyin", "ne göndereceksin", "konuşmayı kapat", "Evet?",
                     "Evet Hayır, gönderme", "Hadi göndermeyin", "Hadi gönder?", "Hadi kapat", "Evet lütfen görüşürüz",
                     "olur mu", "silsem mi", "tamam silme", "onaylıyor musun", "hayır gönder", "evet demedim",
                     "gönderme dedim", "tamam teşekkürler", "sohbeti kapat", "evet görüşürüz", "tamam mı")),
        ):
            for text in forms:
                for last in (False, True):
                    with self.subTest(text=text, last=last):
                        self.assertEqual(hizli.agreed(text, last) is True, yes)

    def test_ghosts(self):
        self.assertEqual(hizli.without_ghosts("Hayır, niye kapattın? Altyazı M.K. Abi"), "Hayır, niye kapattın? Abi")


class Terminal(unittest.TestCase):
    def test_copy_does_not_end_the_running_program(self):
        self.assertEqual(hizli.read("kopyala", front="Alacritty")[0][1], {"tuslar": "ctrl+shift+c"})
        self.assertEqual(hizli.read("yapıştır", front="Alacritty")[0][1], {"tuslar": "ctrl+shift+v"})
        self.assertIsNone(hizli.read("tümünü seç", front="Alacritty"))
        self.assertEqual(hizli.read("kopyala", front="brave-browser")[0][1], {"tuslar": "ctrl+c"})


if __name__ == "__main__":
    unittest.main()
