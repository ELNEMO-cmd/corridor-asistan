# Ajanı kullanma kılavuzu

## Üç yol, hepsi aynı ajana gider

| Ne yapmak istiyorsun? | Nasıl |
|---|---|
| **Yazmak** | Sol üstteki **● Ajan** düğmesi ya da **Ctrl+Super+J**. Kart açılır, hemen yaz, Enter'a bas. |
| **Konuşmak** | **“Hey Jarvis”** de, kısa sesi duyunca konuş. Ya da **Copilot tuşu** (veya Ctrl+Super+Boşluk): basıp konuş, sustuğunda kendi anlar. Basılı tutarsan bıraktığın an gönderir. |
| **Dikte etmek** | Yazının gideceği kutuya tıkla, **Ctrl+Super+D**, konuş. Tuşa yeniden bas: biter, **İptal** o kaydı atar. Cümleler o pencereye yazılır. |

Zorin ve Windows ekranlarında da aynı tuşlar çalışır.

## Bitirmek
- **“Tamamdır, teşekkürler”**, **“kapat”**, **“dur”**, **“yeter”**: hemen susar ve kapanır, cevap vermez.
- O konuşurken **“Hey Jarvis”** de: susar ve seni dinler.
- **Esc**: süren işi durdurur; iş yoksa kartı kapatır.

- “Tamam eyvallah”, “kapat”, “hadi git”, “sus”, “bye” gibi sözler de yeter. “Kapat” tek başına hiçbir pencereyi kapatmaz; pencere için adını ya da “bu pencereyi” de.
- Sorusuz bir cevaptan sonra yalnız 4 saniye daha dinler, sonra gider.

## Film, oyun, müzik

- Tam ekran bir şey ya da Windows/Zorin öndeyken ses çalıyorsa “Hey Jarvis”e hiç uyanmaz. O sırada çağırmak için: Copilot tuşu ya da Ctrl+Super+Boşluk.
- Pencerede video ya da müzik çalarken uyanabilir ama duyduğu söz ona söylenmiş gibi değilse sessizce gider.

## Ne zaman sorar?

- Windows'u ya da Zorin'i kapatırken, göndermeden, silmeden, satın almadan önce; bir istekte ikinci bir pencere kapatırken.
- Sesle istediysen sesle sorar, “evet” ya da “hayır” de. Yazdıysan yazıyla sorar.

## Kayıtlar

Konuşmalar, adımlar, onaylar ve hatalar gün gün `~/.local/state/corridor/asistan-gunluk/` içinde durur; yalnız bu bilgisayarda, 30 gün. Parola, anahtar ve kart numarasına benzeyenler gizlenir. Okumak için:
`python3 ~/.local/share/corridor-local/asistan/gunluk.py` (bugün) ya da sonuna `2026-12-25`.

## Asistan ne diyor?
Üst çubuktaki küçük ışığa tıklarsan yazma baloncuğu açılır.
- Gizlemek için ışığa ya da Ana Sayfa’daki **Ajan** düğmesine sağ tıkla.
- Geri çağırmak için üst çubukta **Ajan**’a tıkla, **Ctrl+Super+J** veya **Copilot** tuşuna bas ya da **“Hey Jarvis”** de.

| Rengi | Anlamı |
|---|---|
| Lavanta, etrafa bakıyor | Boşta ya da düşünüyor (yukarı bakar) |
| Turkuaz, yanında yaylar | Dinliyor; sözlerin baloncuğa akar, “ııı, şey” gri kalır |
| Mor, aşağı bakıyor | Çalışıyor; baloncuk yok. Üstüne gelirsen ne yaptığını ve durdurma düğmesini görürsün |
| Kehribar | Sıra sende ya da sana bir sorusu var |
| Yeşil, gülümsüyor | Bitti. Kısa cevabın üstüne tıklarsan ayrıntısı açılır |
| Kırmızı | Olmadı; nedeni baloncukta |

Sesleri Ayarlar > Ajan'dan kapatabilirsin.

## Çalışırken ne görürsün

- Konuşman bitince baloncuk kaybolmaz: duyduğu cümle ve o an nerede çalıştığı yazar (örneğin “Zorin'de çalışılıyor”). Komutları göstermez, okumaz. Durdurmak için baloncuktaki kare ya da Esc.
- Anlaşılması zor komutları önce ev klasörünün görünmez bir kopyasında, internetsiz dener. Zararsızsa uygular; dosya silecekse hangi dosyalar olduğunu yazıp sana sorar. Değişen ve silinen dosyaların yedeğini alır (çok büyükse söyler).

## Ekranınla ilgili şeyler
Önce ilgili pencereyi öne al, sonra söyle ya da yaz:
- **“Kaydet nerede?”** Yerini halkayla gösterir.
- **“Ayarlar'a tıkla.”** Basar; senin faren yerinden oynamaz.
- **“Bu sayfada Edirne'yi ara ve aç.”** Kendi mor imleciyle yapar.
- **“Bunu nasıl yaparım, bana göster.”** Kendi basmaz: “1. adım: şuna tıkla” der, sen tıklayınca sıradakini gösterir.
- **“Bu tabloyu kontrol et.”** Yanlışı kırmızıyla çevirir, doğrusunu yanına yazar; kendiliğinden düzeltmez.
- Bir yazıyı seçip **“bunu özetle / çevir / açıkla.”**
- Kısa komutlar: “yeni sekme aç”, “sekmeyi kapat”, “aşağı kaydır”, “geri git”.

Gönder, Sil, Satın al, Paylaş gibi düğmelerde önce sana sorar.

## Birlikte bir şey yapmak
“**Beraber mail yazalım**”, “**bu formu birlikte dolduralım**”, “**bu oyunu karşılıklı oynayalım, ben beyazım**” de.
- Ajanın mor imleci senin farenden ayrılır, işini yapar, bitince geri döner. Yanındaki etiket ne yaptığını yazar: düşünüyor, sıra sende, bitti.
- Sen de aynı anda yazabilir, tıklayabilirsin. Senin yazdığını ezmez; sen yazarken alana girmez.
- **Çalışırken araya gir:** “Hey Jarvis, daha resmi olsun” de ya da karta yaz. İşi durdurmaz, yolunu değiştirir.
- Mail'i kendisi göndermez; “gönder” desen bile son kez sorar.

## Birlikte oturum
Karttaki **Birlikte** düğmesine bas. Sağ üstte “Ekranı birlikte görüyoruz” yazdığı sürece ajan ekranı canlı izler, işine yarayacak bir şey görürse oraya kısaca yazar. **Duraklat** ya da **Bitir** ile anında kesersin.
Gizli pencere, parola ve banka ekranlarına kendiliğinden bakmaz.

## Tarayıcı eklentisi (isteğe bağlı)

Eklenti kuruluysa ajan öndeki sayfanın parçalarını (düğme, alan, tablo, liste) doğrudan görür; piksel ya da ad tahmin etmez, bütün adımları tek planda yapar.

Kurmak (bir kez): `brave://extensions` → sağ üstte **Geliştirici modu** → **Paketlenmemiş öğe yükle** → `~/.local/share/corridor-local/asistan/tarayici`

- Yalnız bu bilgisayardaki asistanla konuşur (127.0.0.1). Sayfaya ancak asistan sorunca bakar.
- Okuduğu sayfa yazısı, bugün de olduğu gibi, cevap için model sunucusuna gider.
- Gizli pencerede çalışmaz; parola ekranı görürse hiçbir şey vermez, kart ve kod alanlarını atlar.
- Gönder, Sil, Satın al gibi düğmelerde yine sana sorar.
- “Nasıl yapılır, göster” dersen basmaz, imleciyle gösterir.
- Kaldırmak: aynı sayfada **Kaldır**. Ajan eski yoluyla çalışmaya devam eder.

## Bir şey çalışmazsa
Terminalde: `python3 ~/.local/share/corridor-local/asistan/doktor.py`
Her parçayı gerçekten dener, bozuk olanı ve ne yapacağını söyler.
