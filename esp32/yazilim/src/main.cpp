#include "motor.h"
#include <WiFi.h>
#include <esp_log.h>
#include <esp_rom_crc.h>
#include <driver/temp_sensor.h>

static int fps, parlaklik;
static framesize_t boyut = FRAMESIZE_QVGA;
static bool hareket, sicak;
static float derece = NAN;
static uint32_t sonKare, sonOlcum, sonOlay;

static bool paket(char tur, const uint8_t *veri, uint32_t n) {
    if (!Serial) {
        delay(1);
        if (!Serial) return false;
    }
    uint8_t bas[7] = {0xa5, 0x5a, uint8_t(tur)};
    memcpy(bas+3, &n, 4);  // S3 little-endian
    uint32_t crc = esp_rom_crc32_le(0, veri, n);
    uint32_t basla = millis();
    if (Serial.write(bas, 7) != 7) return false;
    while (n) {
        size_t parca = n > 1024 ? 1024 : n;
        if (!Serial || millis()-basla > 1500 || Serial.write(veri, parca) != parca) return false;
        veri += parca;
        n -= parca;
    }
    return Serial.write((const uint8_t*)&crc, 4) == 4;
}

static void metin(char tur, const char *s) {
    paket(tur, (const uint8_t*)s, strlen(s));
}

static void yanit(const char *op, const char *hata = nullptr) {
    char s[160];
    if (hata) snprintf(s, sizeof s, "{\"komut\":\"%s\",\"ok\":false,\"hata\":\"%s\"}", op, hata);
    else snprintf(s, sizeof s, "{\"komut\":\"%s\",\"ok\":true}", op);
    metin('D', s);
}

static const char *mantik(bool b) { return b ? "true" : "false"; }

static void durum() {
    char s[400];
    char sicaklik[16] = "null";
    if (isfinite(derece)) snprintf(sicaklik, sizeof sicaklik, "%.1f", derece);
    snprintf(s, sizeof s,
        "{\"komut\":\"DURUM\",\"ok\":true,\"kamera\":%s,\"harita\":\"%s\",\"psram\":%u,"
        "\"sicaklik\":%s,\"sicak\":%s,\"fps\":%d,\"hareket\":%s,\"isik\":%d,"
        "\"motor\":\"%s\",\"wifi\":false}",
        mantik(kamera), kamera ? kamera->ad : "", unsigned(ESP.getPsramSize()),
        sicaklik, mantik(sicak), fps, mantik(hareket), bosPin(ISIK_PIN) ? parlaklik : -1,
        Motor::ad[Motor::a.tur]);
    metin('D', s);
}

static void olc() {
    sonOlcum = millis();
    float t = NAN;
    temp_sensor_read_celsius(&t);
    if (!isfinite(t)) return;
    derece = t;
    bool yavas = sicak ? t > 82 : t > 85;
    if (sicak == yavas) return;
    sicak = yavas;
    char s[96];
    snprintf(s, sizeof s, "{\"olay\":\"sicaklik\",\"derece\":%.1f,\"yavas\":%s}", t, mantik(sicak));
    metin('D', s);
}

static void goruntu(framesize_t boy, int kalite, bool tek) {
    camera_fb_t *f = yakala(boy, kalite);
    if (!f || !boyutDogru(f)) {
        if (f) esp_camera_fb_return(f);
        if (tek) yanit("KARE", "kamera veya JPEG hatasi");
        else metin('D', "{\"olay\":\"kamera_hatasi\"}");
        return;
    }
    if (!tek && hareket && fark(f) >= 24 && millis()-sonOlay >= 1000) {
        sonOlay = millis();
        metin('D', "{\"olay\":\"hareket\"}");
    }
    if ((tek || fps) && !paket('J', f->buf, f->len)) fps = 0;
    esp_camera_fb_return(f);
}

static bool sayi(const char *s, int alt, int ust, int &n) {
    if (!s || !*s) return false;
    char *son;
    long x = strtol(s, &son, 10);
    if (*son || x < alt || x > ust) return false;
    n = x;
    return true;
}

static bool cozunurluk(const char *s, framesize_t &boy) {
    if (!s) return true;
    if (!strcmp(s,"qvga")) boy = FRAMESIZE_QVGA;
    else if (!strcmp(s,"vga")) boy = FRAMESIZE_VGA;
    else if (!strcmp(s,"svga")) boy = FRAMESIZE_SVGA;
    else if (!strcmp(s,"xga")) boy = FRAMESIZE_XGA;
    else return false;
    return true;
}

static void komut(char *satir) {
    char *kalan;
    char *op = strtok_r(satir, " ", &kalan);
    if (!op) return;
    char *a = strtok_r(nullptr, " ", &kalan);
    if (!strcmp(op, "MOTOR") && a && !strcmp(a,"AYAR")) {
        yanit(op, Motor::kilit ? Motor::ayarla(kalan, true) : "motor gorevi yok");
        return;
    }
    char *b = strtok_r(nullptr, " ", &kalan);
    char *c = strtok_r(nullptr, " ", &kalan);
    int x, y;
    const char *hata = "gecersiz arguman";
    if (!strcmp(op, "DURUM")) {
        if (!a) return durum();
    } else if (!strcmp(op, "KARE")) {
        framesize_t boy = FRAMESIZE_VGA;
        int kalite = 12;
        if (a && !cozunurluk(a,boy) && !b) {
            b = a;  // KARE 16
            a = nullptr;
        }
        if (!c && cozunurluk(a,boy) && (!b || sayi(b, 0, 63, kalite)))
            return goruntu(boy, kalite, true);
    } else if (!strcmp(op, "AKIS")) {
        framesize_t boy = FRAMESIZE_QVGA;
        if (!c && sayi(a, 0, 15, x) && cozunurluk(b,boy) && (x || !b)) {
            if (x && !kamera) return yanit(op,"kamera yok");
            fps = x;
            boyut = boy;
            sonKare = millis()-2000;
            hata = nullptr;
        }
    } else if (!strcmp(op, "HAREKET")) {
        if (a && !b && (!strcmp(a,"ac") || !strcmp(a,"kapat"))) {
            bool ac = !strcmp(a,"ac");
            if (ac && !kamera) return yanit(op,"kamera yok");
            if (ac && !kucuk) kucuk = (uint16_t*)ps_malloc(128*96*2);
            if (ac && !kucuk) return yanit(op,"bellek yok");
            hareket = ac;
            oncekiGenislik = 0;
            hata = nullptr;
        }
    } else if (!strcmp(op, "ISIK")) {
        if (!b && sayi(a,0,255,x)) {
            if (!bosPin(ISIK_PIN)) return yanit(op,"isik tanimsiz");
            if (!parlaklik && x) {
                if (!ledcSetup(4,5000,8)) return yanit(op,"PWM hatasi");
                ledcAttachPin(ISIK_PIN,4);
            }
            if (parlaklik || x) ledcWrite(4,x);
            parlaklik = x;
            hata = nullptr;
        }
    } else if (!strcmp(op, "MOTOR")) {
        if (a && !strcmp(a,"dur") && !b) {
            Motor::dur();
            hata = nullptr;
        } else if (a && !strcmp(a,"aci") && sayi(b,-3600,3600,x) && sayi(c,1,360,y)
                   && !strtok_r(nullptr, " ", &kalan)) {
            hata = Motor::git(x,y);
        }
    } else if (!strcmp(op,"YENIDEN")) {
        if (!a) {
            Motor::dur();
            yanit(op);
            delay(50);
            ESP.restart();
            return;
        }
    } else return yanit("?", "bilinmeyen komut");
    yanit(op,hata);
}

void setup() {
    // Arduino 2.x donanım CDC/JTAG için begin çağrısını uygulamaya bırakır.
    Serial.setRxBufferSize(512);
    Serial.setTxBufferSize(4096);
    Serial.begin(115200);
    Serial.setTxTimeoutMs(25);
    esp_log_level_set("*", ESP_LOG_NONE);
    WiFi.mode(WIFI_OFF);
    if (!depo.begin("corridor")) metin('L', "NVS acilamadi");
    kameraBaslat();
    Motor::baslat();
    temp_sensor_config_t tsens = TSENS_CONFIG_DEFAULT();
    tsens.dac_offset = TSENS_DAC_L1; // 20–100 °C aralığı 85 °C eşiğini kapsar.
    if (temp_sensor_set_config(tsens) == ESP_OK) temp_sensor_start();
    olc();
    metin('L', kamera ? kamera->ad : "kamera yok");
}

void loop() {
    static char satir[240];
    static size_t n;
    static bool bozuk;
    for (int i = 0; i < 256 && Serial.available() > 0; ++i) {
        int c = Serial.read();
        if (c == '\n') {
            satir[n] = 0;
            if (bozuk) yanit("?", "gecersiz satir");
            else komut(satir);
            n = 0;
            bozuk = false;
        } else if (c != '\r') {
            if (c < 32 || c > 126 || n >= sizeof(satir)-1) bozuk = true;
            else satir[n++] = c;
        }
    }
    if (millis()-sonOlcum >= 1000) olc();
    if (fps && !Serial) fps = 0;
    if (fps || hareket) {
        uint32_t ara = fps ? 1000/fps : 500;
        if (sicak) ara = ara < 250 ? 500 : 2*ara;
        if (millis()-sonKare >= ara) {
            sonKare = millis();
            goruntu(fps ? boyut : FRAMESIZE_QVGA, 12, false);
        }
    }
    delay(1);
}
