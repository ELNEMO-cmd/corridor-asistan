"""python3 -B -m unittest test_ekranda   (sentences and rules of pointing and pressing; no desktop, no model)"""
import unittest
from unittest.mock import patch
import masaustu_mcp as m
import yerel_beyin as y
from izin import karar


class Sentences(unittest.TestCase):
    def said(self, text, answer="“X” öğesine bastım."):
        brain, calls = y.Brain.__new__(y.Brain), []
        brain.request, brain.where, brain.names = text, "", {"goster", "tikla", "yap"}
        brain.context = lambda *a: {"istek": text, "odak": "brave-browser", "url": ""}
        brain.judge = karar
        brain.step = lambda key, name, args, looking=False: calls.append((name, args.get("oge") or args["amac"])) or answer
        return brain.on_screen(), calls

    def test_where(self):
        for text, want in (("Kaydet nerede", "Kaydet"), ("Jarvis, ayarlar nerede?", "ayarlar"), ("fiyat nerede yazıyor", "fiyat"), ("ekranda toplam tutarı göster", "toplam tutarı"), ("sayfadaki iletişimi bul", "iletişimi")):
            text = text.replace(",", "")
            with self.subTest(text=text):
                self.assertEqual(self.said(text)[1], [("goster", want)])

    def test_press(self):
        for text, want in (("Kaydet'e tıkla", "Kaydet"), ("Yeni sohbet düğmesine bas", "Yeni sohbet"), ("lütfen Ayarlar'a tıkla", "Ayarlar"), ("şu Filtrele butonuna basar mısın", "Filtrele")):
            with self.subTest(text=text):
                self.assertEqual(self.said(text)[1], [("tikla", want)])

    def test_work_on_this_page(self):
        for text, want in (("Bu sayfada Edirne maddesini ara ve aç", "Edirne maddesini ara ve aç"), ("bu formda adı Ali yap, şehri Edirne seç", "adı Ali yap, şehri Edirne seç")):
            with self.subTest(text=text):
                self.assertEqual(self.said(text, "Tamamlandı, son ekran: açıldı")[1], [("yap", want)])
        for text in ("Bu sayfada ne yazıyor", "Bu sayfada seçkin madde neyle ilgili, özetle", "Bu sitede geniş genişliğe nasıl geçerim, bana göster", "bu sayfada yanlış var mı kontrol et"):
            with self.subTest(text=text):
                self.assertEqual(self.said(text)[1], [])

    def test_not_these(self):
        for text in ("dosyam nerede", "telefonum nerede", "Edirne nasıl bir yer", "Enter'a bas", "Gönder'e tıkla", "Sil düğmesine bas", "Satın al butonuna tıkla", "Kaydet'e tıkla sonra kapat", "hava durumunu göster", "ona tıkla"):
            with self.subTest(text=text):
                self.assertEqual(self.said(text)[1], [])

    def test_not_found_goes_to_the_model(self):
        self.assertIsNone(self.said("Kaydet nerede", "HATA: yok")[0])

    def test_rules(self):
        ctx = {"istek": "gönder", "odak": "brave-browser", "url": "Posta"}
        self.assertEqual(karar("mcp__masaustu__tikla", {"oge": "Gönder"}, ctx)[0], "sor")
        self.assertEqual(karar("mcp__masaustu__tikla", {"oge": "Taslaklar"}, ctx)[0], "izin")
        self.assertEqual(karar("mcp__masaustu__goster", {"oge": "Gönder"}, ctx)[0], "izin")


class Tools(unittest.TestCase):
    def test_approval_names_the_button(self):
        with patch.object(m, "eye", return_value={"tamam": False, "durum": "onay", "oge": "Gönder", "adimlar": ["Konu alanına yazıldı: Selam"]}):
            with self.assertRaisesRegex(m.Hata, "Gönder.*onayı"):
                m.hands({"amac": "e-postayı gönder"})

    def test_several_places_are_shown_not_pressed(self):
        calls = []
        hits = [dict(id=1, kutu=[0, 0, 9, 9], metin="Add", rol="button"), dict(id=2, kutu=[50, 0, 9, 9], metin="Add", rol="button")]
        with patch.object(m, "eye", side_effect=lambda order, *a: calls.append(order["op"]) or {"yerler": hits}):
            with self.assertRaisesRegex(m.Hata, "Birden çok"):
                m.press({"oge": "Add"})
        self.assertNotIn("bas", calls)

    def test_other_label_needs_its_own_approval(self):
        with patch.object(m, "eye", return_value={"yerler": [dict(id=1, kutu=[0, 0, 9, 9], metin="Hesabı sil", rol="button")]}):
            with self.assertRaisesRegex(m.Hata, "tam öğe adını"):
                m.press({"oge": "Hesabı"})


if __name__ == "__main__":
    unittest.main()
