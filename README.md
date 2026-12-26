# Corridor Asistan

Dizüstü bilgisayarda yaşayan, Türkçe konuşan ve bilgisayarı **gerçekten kullanan** bir asistan. “Hey Jarvis” dersin ya da yazarsın; pencereleri düzenler, tarayıcıda gezer, form doldurur, dosya taşır, sanal makinelerin içinde iş yapar, sonucunu görür ve söyler.

[Corridor OS](https://github.com/ELNEMO-cmd/corridor-os) için yazıldı: Fedora tabanlı, Sway kullanan bir masaüstü ve yanında çalışan Zorin ile Windows sanal makineleri.

![Corridor masaüstü; üstte asistanın kendisi](docs/resim/masaustu.png)

> **Durum:** Deneysel. Yollar, sunucu adresleri ve ekran düzeni örnektir; kendi bilgisayarına uyarlaman gerekir; bkz. [Başka bir bilgisayara uyarlamak](#başka-bir-bilgisayara-uyarlamak).

## İçindekiler

- [Neler yapar?](#neler-yapar)
- [Nasıl kullanılır?](#nasıl-kullanılır)
- [Nasıl çalışır?](#nasıl-çalışır)
- [Güvenlik ve izinler](#güvenlik-ve-izinler)
- [Gizlilik: ne nereye gider?](#gizlilik-ne-nereye-gider)
- [Dosyalar](#dosyalar)
- [Gerekenler ve kurulum](#gerekenler-ve-kurulum)
- [Testler](#testler)
- [Sorun giderme](#sorun-giderme)
- [Bilinen sınırlar](#bilinen-sınırlar)
- [Üçüncü taraf bileşenler](#üçüncü-taraf-bileşenler)

## Neler yapar?

| Alan | Örnek |
|---|---|
| **Pencere ve masaüstü** | “Brave'i sola, terminali sağa al.” · “2. masaüstüne geç.” · “Ders modunu aç.” |
| **Tarayıcı** | “Bu sayfada Edirne'yi ara ve aç.” · “Bu formu birlikte dolduralım.” |
| **Ekranı anlama** | “Kaydet nerede?” · “Bu tabloyu kontrol et.” · seçili yazı için “bunu özetle / çevir” |
| **Öğretme** | “Bunu nasıl yaparım, göster.” Kendisi basmaz, sıradaki yeri işaretler, sen basınca devam eder. |
| **Dosya ve sistem** | “Downloads'taki en büyük dosya hangisi?” · “Pil ne durumda?” |
| **Zorin ve Windows** | “Zorin'deki raporu buraya getir.” · “Windows'ta Steam'i kapat.” Ekrana geçmesi gerekmez. |
| **Birlikte çalışma** | Kendi mor imleci vardır; sen yazarken yazdığını ezmez, fareni elinden almaz. |
| **Hatırlatma ve bellek** | “Yarın 9'da hatırlat.” · “Bunu unutma: …” |
| **Dikte** | **Ctrl+Super+D**, konuş; yazı bulunduğun pencereye yazılır. |
| **Geri alma** | “Son işlemi geri al.” |

## Nasıl kullanılır?

| Ne yapmak istiyorsun? | Nasıl |
|---|---|
| Konuşmak | **“Hey Jarvis”** ya da **Copilot tuşu** (Ctrl+Super+Boşluk) |
| Yazmak | Üst çubuktaki **Ajan** ya da **Ctrl+Super+J** |
| Dikte | **Ctrl+Super+D** |
| Durdurmak | **Esc**, ya da “dur”, “yeter”, “kapat” |
| Gizlemek | Üstteki asistana **sağ tıkla**; çağırınca geri gelir |

Sesle istediğin bir işte soru sorarsa sesle “evet” ya da “hayır” diyebilirsin. Ayrıntılı kullanım: **[KILAVUZ.md](KILAVUZ.md)**.

## Nasıl çalışır?

```mermaid
flowchart LR
    subgraph Laptop
        K["🎙️ uyandir.py<br/>“Hey Jarvis” (yerel)"] --> P
        P["home/ · panel ve kart"] -->|unix soketi| D["asistand.py<br/>servis"]
        D --> B["yerel_beyin.py<br/>istek döngüsü"]
        B --> H["hizli.py<br/>modelsiz komutlar"]
        B --> I{"izin.py<br/>izin kuralları"}
        I --> M["masaustu_mcp.py<br/>araçlar"]
        M --> C["canli/<br/>göz, imleç, hızlı eller"]
        M --> G["misafir.py<br/>Zorin ve Windows"]
        C <--> E["tarayici/<br/>Brave eklentisi"]
        D --> S["gozcu.py + ses.py<br/>Türkçe ses (Piper, yerel)"]
    end
    P <-->|konuşma tanıma| V["kendi sunucun"]
    B <-->|Qwen4-35B| A["model API'si ya da kendi sunucun"]
```

**Bir isteğin yolu:**

1. **Duyma.** `uyandir.py` adını bu bilgisayarda bekler. Çağrılana kadar hiçbir ses dışarı çıkmaz. Sonrası `home/home_voice.py` ile konuşma sunucusuna akar.
2. **Kestirme.** “Sesi kıs”, “yeni sekme” gibi açık cümleler `hizli.py` ile modele hiç sorulmadan, anında yapılır.
3. **Düşünme.** Gerisi `yerel_beyin.py`'ye gider. Model ekranı önce **sözcük olarak** görür (erişilebilirlik ağacı ve eklenti), resmi yalnız gerekince alır. Bu yüzden küçük bir modelle de çalışır.
4. **İzin.** Her araç çağrısı `izin.py`'den geçer. Kural kod içindedir, modelin kararı değildir.
5. **Yapma.** Düğmeye adıyla basar; piksel tahmin etmez. Basmadan hemen önce adın hâlâ aynı olduğuna bakar.
6. **Doğrulama.** Sonucu gerçek ekrandan okur. Göremediğine “yaptım” demez.

### Tasarım kararları

- **Kullanıcı önceliklidir.** Sen yazarken ya da fareyi oynatırken bekler. Çalışırken araya girip yönünü değiştirebilirsin.
- **Az model çağrısı.** Bir sayfadaki bütün adımlar tek planda yürür; küçük kararlar için kısa, ayrı çağrılar kullanılır.
- **Bilinmeyen sonuç başarı sayılmaz.** Bağlantı ortada koparsa işi tekrarlamaz, ne olduğunun belli olmadığını söyler.
- **Yalnız sonuç konuşur.** Ara adımları ve komutları ne okur ne gösterir.

## Güvenlik ve izinler

`izin.py` komutu **çalıştırmadan** çözümler (kabuk, Python, PowerShell) ve üç karardan birini verir:

| Karar | Ne zaman |
|---|---|
| **İzin** | Okuma, bakma, açık istenen zararsız işler |
| **Sor** | Gönderme, silme, satın alma, makine kapatma, etkisi anlaşılmayan kod |
| **Ret** | Anahtar ve parola dosyaları; kullanıcının “yapma” dediği şey |

Ek katmanlar:

- **Önce prova.** Anlaşılması zor komut, ev klasörünün görünmez bir kopyasında, internetsiz denenir (`deneme.py`, bubblewrap). Dosya silecekse hangileri olduğunu yazıp sorar.
- **Yedek ve geri alma.** Değiştirdiği dosyanın eski hâlini saklar.
- **Açık yasak kazanır.** “Zorin'i kapatma, Windows'a geç” cümlesinde Zorin'e dokunmaz.
- **Sesli onay katıdır.** Yalnız açık bir “evet” evettir. “Onaylamıyorum”, “ne göndereceksin?” ya da “konuşmayı kapat” evet sayılmaz.
- **Esc her şeyi durdurur**; çalışan aracı da.

> [!WARNING]
> Asistan senin hesabınla çalışır ve sanal makinelere ulaşmak için `sudo` yetkisi ister (`misafir.py`); izni yalnız gereken komutlarla sınırla. Kişisel kullanım için yazıldı. Paylaşılan ya da kritik bir makinede bu hâliyle kullanma.

## Gizlilik: ne nereye gider?

| Veri | Nereye |
|---|---|
| “Hey Jarvis” beklerken gelen ses | Hiçbir yere; bu bilgisayarda işlenir, saklanmaz |
| Çağırdıktan sonraki konuşman | Kendi konuşma sunucuna |
| İstek, ekrandaki yazı, gerekirse ekran görüntüsü | Modeli çalıştıran API'ye (“yerel modele geç” dersen kendi sunucuna) |
| Asistanın sesi | Bu bilgisayarda üretilir |
| Günlük | Yalnız bu bilgisayarda, 30 gün; parola, anahtar ve kart numarasına benzeyenler gizlenir |

Parola alanlarına yazmaz ve onları okumaz. Gizli pencerelere, parola ve banka ekranlarına kendiliğinden bakmaz.

## Dosyalar

| Yer | Ne işe yarar |
|---|---|
| `asistand.py` · `istemci.py` | Servis ve istemcisi (unix soketi); ilerleme, onay, soru, iptal |
| `yerel_beyin.py` | Model döngüsü, plan, geri alma, bütçe, yerel model ile API arasında geçiş |
| `hizli.py` | Modelsiz komutlar, sesli evet/hayır, vedalaşma |
| `izin.py` · `deneme.py` | İzin kuralları; anlaşılmayan komutun provası |
| `masaustu_mcp.py` | Bütün araçlar: pencere, ekran, fare, klavye, sayfa, pano, sanal makineler… |
| `canli/` | Göz (`goz.py`), ekran akışı (`kare.py`), çizim ve imleç (`katman.py`), hızlı eller (`pilot.py`), eklenti köprüsü (`kopru.py`) |
| `tarayici/` | Brave/Chromium eklentisi; yalnız 127.0.0.1 ile konuşur |
| `home/` | Panel: kart, asistanın yüzü (`home_yuz.py`), ses akışı, Apps sayfası, ayarlar |
| `misafir.py` · `zorin_ic.py` · `windows_ic.ps1` | Sanal makinelerin içinde çalışma (QEMU guest agent) |
| `uyandir.py` · `ses.py` · `gozcu.py` | Uyandırma sözcüğü, Türkçe ses, varlık algılama ve selam |
| `hatirlatici.py` · `gunluk.py` · `neden.py` | Hatırlatma, günlük, “neden yapmadın?” açıklaması |
| `esp32/` | İsteğe bağlı USB kamera kartı (servis ve kart yazılımı) |
| `nobetci.py` | Sunucu tarafı: model kullanılırken GPU madencisini duraklatır |
| `servisler/` | systemd kullanıcı birimleri |
| `doktor.py` | Zincirin her halkasını gerçekten dener |

## Gerekenler ve kurulum

- Wayland + **Sway** (wlr-layer-shell, screencopy, virtual-pointer), GTK 4 ve `gtk4-layer-shell`
- Python 3.12+ ve PyGObject; AT-SPI (erişilebilirlik) açık
- `bubblewrap`, `wtype`, `grim`, `wl-clipboard`, PipeWire
- Ses için ayrı bir Python ortamı: `onnxruntime`, Piper ve Türkçe ses modeli
- OpenAI uyumlu bir model adresi (geliştirme Qwen4-35B ile yapıldı) ve bir konuşma tanıma sunucusu
- İsteğe bağlı: QEMU guest agent kurulu Zorin/Ubuntu ya da Windows sanal makinesi

Adımlar (Corridor OS üzerinde):

```sh
# 1. kaynak: servis birimleri bu yolu bekler
git clone https://github.com/ELNEMO-cmd/corridor-asistan ~/.local/share/corridor-local/asistan
cd ~/.local/share/corridor-local/asistan

# 2. panel: home/ içindekileri kurar, sınar, olmazsa kendiliğinden geri döner
bash kur_panel.sh          # geri almak için: bash kur_panel.sh geri

# 3. servisler
cp servisler/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now corridor-asistan corridor-canli corridor-ses

# 4. her şeyi dene
python3 doktor.py
```

**Depoda olmayanlar:** anahtarlar (`~/.config/corridor/`), ses ortamını taşıyan disk imajı (`ortam.img`: Python paketleri, Piper sesi, yüz modeli) ve kişisel veriler (`ev/`). Bunlar olmadan `corridor-ses` başlamaz; yazılı kullanım çalışır.

**Tarayıcı eklentisi:** `brave://extensions` → **Geliştirici modu** → **Paketlenmemiş öğe yükle** → `tarayici/`. Şart değil ama sayfalarda çok daha hızlı ve isabetli olur.

### Başka bir bilgisayara uyarlamak

Sunucu adresleri ortam değişkenleriyle verilir (`corridor-asistan.service` içine `Environment=` satırı olarak): `ASISTAN_API` OpenAI uyumlu model adresi (`https://…/v1`), `ASISTAN_YEREL` kendi sunucundaki model, `NOBETCI_HOST` sunucudaki nöbetçinin dinlediği adres. Depodaki değerler örnektir, bunlar verilmeden model cevap vermez. `ASISTAN_HIZLI_KARAR=1` yalnız `/systemone` karar uç noktası olan sunucular içindir.

Değiştirmen gerekecek yerler: `~/.config/corridor/assistant.toml`, `sistem_yerel.md` içindeki “BU MAKİNE” bölümü ve `misafir.py` içindeki oturum bilgileri. Sanal makinen yoksa `zorin`, `windows` ve `kapi` araçları kullanılmaz, gerisi çalışır.

## Testler

```sh
export PYTHONPATH=home:/usr/lib/corridor
python3 -B -m unittest $(ls test_*.py | sed 's/\.py$//')   # 590'dan fazla test; ağ, ekran ve model kullanmaz
node tarayici/test.js
```

Panel testleri Corridor OS'in `home_*` modüllerini ister. `sinav*.py` gerçek görevleri gizli bir masaüstünde yaptırır ve sonucu asistanın sözüne göre değil, **gerçek duruma** bakarak değerlendirir; model çağırdığı için ücretlidir.

## Sorun giderme

```sh
python3 doktor.py                       # her parçayı gerçekten dener, bozuk olanı söyler
python3 gunluk.py                       # bugün ne duydu, ne yaptı, ne sordu
systemctl --user status corridor-asistan corridor-canli corridor-ses
```

| Belirti | Bak |
|---|---|
| “Hey Jarvis”e uyanmıyor | Tam ekran video ya da oyun varken bilerek uyanmaz; Copilot tuşunu kullan |
| Sayfadaki düğmeyi bulamıyor | Eklenti yüklü mü; tarayıcı `--force-renderer-accessibility` ile mi açıldı |
| “Neden yapmadın?” | Aynen bunu sor: hangi adımda takıldığını söyler |

## Bilinen sınırlar

- Arayüz ve dil kuralları **Türkçe** için yazıldı.
- Kısa sesli cevaplar (“evet”) sunucuda yaklaşık 2 saniyede yazıya dönüyor.
- Asistan soruyu okurken mikrofon kapalıdır; cevabı soru bitince ver.
- Erişilebilirlik bilgisi vermeyen uygulamalarda (oyunlar, bazı eski programlar) yazı tanıma ve ekran görüntüsüne düşer, daha yavaştır.

## Üçüncü taraf bileşenler

- **openWakeWord** ([dscripka/openWakeWord](https://github.com/dscripka/openWakeWord)): kod Apache-2.0; `model/` içindeki hazır modeller **CC BY-NC-SA 4.0**, yani yalnız ticari olmayan kullanım.
- **Piper** Türkçe ses modeli ve **YuNet** yüz algılama modeli depoda yoktur; ayrıca edinilir, kendi lisansları geçerlidir.

Bu projenin kendi kodu [MIT lisansı](LICENSE) altındadır. `model/` içindeki openWakeWord modelleri bunun dışındadır: CC BY-NC-SA 4.0 koşulları geçerlidir ve **ticari kullanılamaz**; bkz. [model/LICENSE.md](model/LICENSE.md).

---

Büyük bölümü yapay zekâ yardımcılarıyla (Claude Code ve OpenAI Codex) birlikte yazıldı.
