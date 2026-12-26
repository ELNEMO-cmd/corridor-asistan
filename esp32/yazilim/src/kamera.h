#pragma once
#include <Arduino.h>
#include <Preferences.h>
#include <driver/gpio.h>
#include <esp_camera.h>
#include <img_converters.h>

#ifndef ISIK_PIN
#define ISIK_PIN -1
#endif

struct Harita {
    const char *ad;
    // XCLK, SDA, SCL, VSYNC, HREF, PCLK, D0 ... D7
    int pin[14];
    int ayrilmis[4]; // PMU, mikrofon, SD seçimi
};

// Klasik AI-Thinker ESP32-CAM (19,26,27,32,...) S3 için uygun değil.
static const Harita haritalar[] = {
    {"Freenove/S3-EYE/AI-Thinker-S3-CAM", {15,4,5, 6,7,13, 11,9,8,10,12,18,17,16}, {}},
    {"XIAO-Sense",                {10,40,39, 38,47,13, 15,17,18,16,14,12,11,48}, {21,41,42}},
    {"DFRobot-FireBeetle2/Romeo", {45,1,2, 6,42,5, 39,40,41,4,7,8,46,48}, {}},
    {"DFRobot-S3-AI-CAM",         {5,8,9, 1,2,15, 16,18,21,17,14,7,6,4}, {}},
    {"LilyGO-T-Camera-S3",        {38,5,4, 8,18,12, 14,47,48,21,13,11,10,9}, {6,7,41,42}},
    {"ESP32S3-CAM-LCD",           {40,17,18, 21,38,11, 13,47,14,3,12,42,41,39}, {}},
};
static const Harita *kamera;
static Preferences depo;

static bool uygunHarita(const Harita &h) {
    uint64_t kullanilan = 0;
    for (int p : h.pin) {
        if (!((p >= 1 && p <= 18) || p == 21 || (p >= 38 && p <= 48))) return false;
        if (kullanilan & (1ULL << p)) return false;
        kullanilan |= 1ULL << p;
    }
    return true;
}

static bool bosPin(int p) {
    // Tarama sırasında çıkışa dönüşebilen pinler de ayrıldı.
    const int izin[] = {6,7,11,12,13,14,16,21,41,42,47};
    if (!kamera) return false;
    for (int k : kamera->pin) if (k == p) return false;
    for (int k : kamera->ayrilmis) if (k == p) return false;
    for (const Harita &h : haritalar)
        if (p == h.pin[0] || p == h.pin[1] || p == h.pin[2]) return false;
    for (int k : izin) if (k == p) return true;
    return false;
}

static bool dene(const Harita &h) {
    if (!uygunHarita(h)) return false;
    const int *p = h.pin;
    camera_config_t c = {};
    c.pin_pwdn = c.pin_reset = -1;
    c.pin_xclk = p[0]; c.pin_sccb_sda = p[1]; c.pin_sccb_scl = p[2];
    c.pin_vsync = p[3]; c.pin_href = p[4]; c.pin_pclk = p[5];
    c.pin_d0 = p[6];  c.pin_d1 = p[7];  c.pin_d2 = p[8];  c.pin_d3 = p[9];
    c.pin_d4 = p[10]; c.pin_d5 = p[11]; c.pin_d6 = p[12]; c.pin_d7 = p[13];
    c.xclk_freq_hz = 20000000;
    c.ledc_channel = LEDC_CHANNEL_0;
    c.ledc_timer = LEDC_TIMER_0;
    c.pixel_format = PIXFORMAT_JPEG;
    c.frame_size = FRAMESIZE_XGA;  // Tamponu en büyük boyut için ayır.
    c.jpeg_quality = 12;
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_PSRAM;
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;

    // esp_camera_init SCCB üzerinden sensör kimliğini okur. Tarama sırasında
    // XCLK sürüşü düşük, SCCB açık drenaj, veri hatları yalnız giriş.
    for (int i = 0; i < 3; ++i) gpio_set_drive_capability((gpio_num_t)p[i], GPIO_DRIVE_CAP_0);
    if (esp_camera_init(&c) == ESP_OK) {
        gpio_set_drive_capability((gpio_num_t)p[0], GPIO_DRIVE_CAP_2);
        return true;
    }
    // Başarısız init sürücüyü kaldırır. Önceki XCLK matrisini de ayır.
    for (int i = 0; i < 3; ++i) gpio_reset_pin((gpio_num_t)p[i]);
    for (int k : h.pin) pinMode(k, INPUT);
    return false;
}

static void kameraBaslat() {
    if (!psramFound()) return;
    String kayit = depo.getString("harita", "");
    for (int tur = 0; tur < 2; ++tur) {
        for (const Harita &h : haritalar) {
            if ((kayit == h.ad) != (tur == 0)) continue;
            if (dene(h)) {
                kamera = &h;
                if (kayit != h.ad) depo.putString("harita", h.ad);
                return;
            }
        }
    }
}

static camera_fb_t *yakala(framesize_t boyut, int kalite) {
    if (!kamera) return nullptr;
    sensor_t *s = esp_camera_sensor_get();
    if (!s || (s->status.framesize != boyut && s->set_framesize(s, boyut)) ||
        (s->status.quality != kalite && s->set_quality(s, kalite))) return nullptr;
    // Tek tampon beklemede eski bir görüntü tutabilir.
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) return nullptr;
    esp_camera_fb_return(fb);
    return esp_camera_fb_get();
}

// JPEG'in SOF0 başlığını doğrula. Kod çözücü çıktı tamponunun boyutunu bilmez.
static bool boyutDogru(camera_fb_t *f) {
    const uint8_t *b = f->buf;
    if (f->len < 4 || b[0] != 255 || b[1] != 216 ||
        b[f->len-2] != 255 || b[f->len-1] != 217) return false;
    for (size_t i = 2; i + 9 < f->len && b[i] == 255; ) {
        size_t n = b[i+2]*256 + b[i+3];
        if (n < 2 || i + 2 + n > f->len || b[i+1] == 218) return false;
        if (b[i+1] == 192)
            return n >= 8 && f->height == size_t(b[i+5]*256 + b[i+6]) &&
                   f->width == size_t(b[i+7]*256 + b[i+8]);
        i += n + 2;
    }
    return false;
}

static uint16_t *kucuk;
static int oncekiGenislik;

static int fark(camera_fb_t *f) {
    static uint8_t once[12][16];
    if (!kucuk || f->width > 1024 || f->height > 768 ||
        !jpg2rgb565(f->buf, f->len, (uint8_t*)kucuk, JPG_SCALE_8X)) return 0;
    int degisen = 0, w = f->width/8, h = f->height/8;
    for (int y = 0; y < 12; ++y) {
        for (int x = 0; x < 16; ++x) {
            uint16_t rgb = kucuk[((2*y+1)*h/24)*w + (2*x+1)*w/32];
            int yesil = (rgb >> 5) & 63;
            if (abs(yesil - once[y][x]) >= 8) ++degisen;
            once[y][x] = yesil;
        }
    }
    if (oncekiGenislik != w) degisen = 0;
    oncekiGenislik = w;
    return degisen;
}
