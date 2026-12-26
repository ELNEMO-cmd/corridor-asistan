# ESP32-S3 kamerayı yükleme ve geri alma

Komutların başlangıç dizini `esp32/`. **İlk yazmadan önce tam flash yedeğini al ve doğrula.** Kartı motor ve ek sürücü bağlı olmadan dene. Seri monitörü ve varsa `esp32.py servis` sürecini kapat. Aşağıdaki esptool komutları kartı programlama moduna geçirir.

## 1. Kartı tanı ve yedekle

Dizüstünde Bash ve [esptool 4.8.1](https://github.com/espressif/esptool/tree/v4.8.1) kullan. Alt çizgili komutlar bu sürüm içindir. esptool yalnızca yükleme ve yedeklemede gereklidir. Çalışan servisin harici Python paketi yoktur.

```bash
python3 -m venv .build/esptool
.build/esptool/bin/python -m pip install 'esptool==4.8.1'
port=/dev/ttyACM0
espkart() {
    .build/esptool/bin/python -m esptool --chip esp32s3 --port "$port" --baud 460800 "$@"
}
sudo -n setfacl -m "u:$(id -u):rw" "$port"
espkart --after no_reset flash_id
espkart --after no_reset get_security_info
```

Aynı kabukta devam et. USB tekrar bağlanırsa portu kontrol et ve gerekirse ACL komutunu tekrarla. 303a:1001 aygıtını, çipin S3 olduğunu ve `Detected flash size` değerini kontrol et. **8 MB PSRAM bilgisi flash kapasitesini belirlemez.** Secure Boot veya Flash Encryption etkinse ya da durum okunamıyorsa yüklemeyi durdur. `--force` kullanma.

[Espressif'in tam flash okuma komutu](https://docs.espressif.com/projects/esptool/en/release-v4/esp32s3/esptool/basic-commands.html#read-flash-contents-read-flash) `ALL` ile otomatik boyut seçer. Aşağıdaki `flash_mb` değerini `flash_id` sonucuna göre gir. Her yedek için ayrı klasör oluşturulur. Flash ağ bilgileri ve başka özel veriler içerebilir.

```bash
flash_mb=8
umask 077
yedek=$(mktemp -d ./yedek-XXXXXXXX) &&
espkart --after no_reset read_flash 0x0 ALL "$yedek/flash.bin" &&
test "$(stat -c %s "$yedek/flash.bin")" -eq "$((flash_mb * 1024 * 1024))" &&
espkart --after no_reset verify_flash 0x0 "$yedek/flash.bin" &&
(cd "$yedek" && sha256sum flash.bin > SHA256SUMS && sha256sum -c SHA256SUMS) &&
printf 'Doğrulanmış yedek %s\n' "$yedek"
```

Son doğrulama satırı görünmeden ilerleme. Klasörü, kartın kimliğini ve kapasitesini güvenli bir yerde sakla. Yedek eFuse alanını kapsamaz. `--after no_reset` doğrulama sırasında eski uygulamanın flash'a yazmasını engellemek için kartı yükleyicide bırakır. Bu aşamada devam etmeyeceksen RESET'e bas.

## 2. Derle

`ev-sunucu` üzerinde PlatformIO ile çalıştır. Proje Arduino-ESP32 2.0.17, USB Serial/JTAG ve `qio_opi` için ayarlı. Varsayım en az 8 MB quad flash ve 8 MB octal PSRAM. Daha büyük quad flash varsa bu bölüm tablosu ilk 8 MB'ı kullanır. Daha küçük veya octal flash varsa kartın modül koduna göre `platformio.ini` ve bölüm tablosunu uyarlamadan yükleme.

```bash
pio run -d yazilim -e s3
cikti=yazilim/.pio/build/s3
cp "${PLATFORMIO_CORE_DIR:-$HOME/.platformio}/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin" "$cikti/"
(cd "$cikti" && sha256sum bootloader.bin partitions.bin boot_app0.bin firmware.bin > SHA256SUMS)
```

Dört `.bin` ile `SHA256SUMS` dosyasını birlikte dizüstünde `esp32/yazilim/.pio/build/s3/` altına kopyala. Sunucuya flash yedeği gerekmez. Adresler [Arduino S3 derleme betiği](https://github.com/espressif/arduino-esp32/blob/2.0.17/tools/platformio-build.py) ve [8 MB bölüm tablosu](https://github.com/espressif/arduino-esp32/blob/2.0.17/tools/partitions/default_8MB.csv) içindir.

## 3. Yükle ve dene

Dizüstünde 1. adımdaki kabuğu ve doğrulanmış `yedek` klasörünü kullan. Bu adım mevcut yazılımı değiştirir.

```bash
cikti=yazilim/.pio/build/s3
(cd "$yedek" && sha256sum -c SHA256SUMS) &&
(cd "$cikti" && sha256sum -c SHA256SUMS) &&
espkart write_flash 0x0 "$cikti/bootloader.bin" 0x8000 "$cikti/partitions.bin" \
    0xe000 "$cikti/boot_app0.bin" 0x10000 "$cikti/firmware.bin"
```

USB tekrar görününce aşağıdaki komutu normal kullanıcıyla başlat. İzin yoksa servis ilgili aygıta `sudo -n setfacl` uygular. Hata alırsan `acl` paketini ve `sudo` iznini kontrol et.

```bash
python3 esp32.py servis
```

İkinci terminalde aynı kullanıcı ve `XDG_RUNTIME_DIR` ile dene. Görüntü diske kaydedilmez.

```bash
python3 - <<'PY'
import esp32
print(esp32.durum())
for boy in ("qvga", "vga", "svga", "xga"):
    jpeg = esp32.kare(boy)
    assert jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9")
    print(boy, len(jpeg))
PY
```

`kamera` yanlışsa önce `psram`, sensör beslemesi ve pin haritasını kontrol et. Otomatik tarama model kimliğini doğrulamaz. Kart şeması bilinmeden motor veya ışık bağlama.

## 4. Gerekirse eski yazılıma dön

Servisi durdur. Aynı fiziksel kartı, kapasiteyi ve yedek dizinini doğrula. Yeni kabuktaysan 1. adımdaki `port`, `espkart`, ACL ve kapasite ayarlarını yeniden yap, `yedek=./yedek-...` ile doğru dizini seç. Aşağıdaki komutlar **tüm flash içeriğini değiştirir**. [Başlık ayarlarını koruyarak](https://docs.espressif.com/projects/esptool/en/release-v4/esp32s3/esptool/flash-modes.html) yazıp [geri okumayla doğrular](https://docs.espressif.com/projects/esptool/en/release-v4/esp32s3/esptool/advanced-commands.html).

```bash
(cd "$yedek" && sha256sum -c SHA256SUMS) &&
test "$(stat -c %s "$yedek/flash.bin")" -eq "$((flash_mb * 1024 * 1024))" &&
espkart --after no_reset write_flash --flash_mode keep --flash_freq keep --flash_size keep 0x0 "$yedek/flash.bin" &&
espkart verify_flash 0x0 "$yedek/flash.bin"
```

Doğrulama başarılı olduğunda eski yazılım başlar. Eski yazılımın Wi-Fi erişim noktasını tekrar açabileceğini hesaba kat.
