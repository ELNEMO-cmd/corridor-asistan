#pragma once
#include "kamera.h"
#include <cJSON.h>

namespace Motor {
enum Tur { KAPALI, SERVO, DC, STEP };
static const char *ad[] = {"kapali", "servo", "dc", "step"};
struct Ayar {
    Tur tur = KAPALI;
    int pin = -1, yon = -1, alt = 0, ust = 180, hiz = 60, ilk = 90;
    int adim = 200, tamHiz = 0;
    bool kes = true;
};
static Ayar a;
static SemaphoreHandle_t kilit;
static bool bagli, hareket;
static float konum, surat;
static int hedef, hiz;
static uint32_t sonKomut, sonTik, sonAdim, varis;
constexpr int PWM = 2;

static bool coz(cJSON *j, Ayar &b) {
    if (!cJSON_IsObject(j)) return false;
    cJSON *t = cJSON_GetObjectItemCaseSensitive(j, "tur");
    if (!cJSON_IsString(t)) return false;
    for (int i = 0; i <= STEP; ++i)
        if (!strcmp(t->valuestring, ad[i])) b.tur = (Tur)i;
    if (!b.tur) return !strcmp(t->valuestring, "kapali") && j->child == t && !t->next;
    for (cJSON *v = j->child; v; v = v->next) {
        const char *k = v->string;
        if (v != cJSON_GetObjectItemCaseSensitive(j, k)) return false;
        if (v == t) continue;
        if (b.tur == SERVO && !strcmp(k,"kes") && cJSON_IsBool(v)) {
            b.kes = cJSON_IsTrue(v);
            continue;
        }
        if (!cJSON_IsNumber(v) || v->valuedouble != v->valueint) return false;
        int n = v->valueint;
        if (!strcmp(k,"pin")) b.pin = n;
        else if (!strcmp(k,"min")) b.alt = n;
        else if (!strcmp(k,"max")) b.ust = n;
        else if (!strcmp(k,"hiz")) b.hiz = n;
        else if (!strcmp(k,"baslangic")) b.ilk = n;
        else if (b.tur != SERVO && !strcmp(k,"yon")) b.yon = n;
        else if (b.tur == STEP && !strcmp(k,"adim")) b.adim = n;
        else if (b.tur == DC && !strcmp(k,"tam_hiz")) b.tamHiz = n;
        else return false;
    }
    if (!bosPin(b.pin) || b.pin == ISIK_PIN || b.alt >= b.ust ||
        b.ilk < b.alt || b.ilk > b.ust || b.hiz < 1 || b.hiz > 360) return false;
    if (b.tur == SERVO) return b.alt >= 0 && b.ust <= 180;
    if (!bosPin(b.yon) || b.yon == b.pin || b.yon == ISIK_PIN ||
        b.alt < -3600 || b.ust > 3600) return false;
    if (b.tur == DC) return b.tamHiz >= b.hiz && b.tamHiz <= 3600;
    return b.adim >= 20 && b.adim <= 6400 && b.adim*b.hiz <= 360*800;
}

static void durdur(bool birak = false) {
    hareket = false;
    surat = 0;
    if (!bagli) return;
    if (a.tur != STEP) ledcWrite(PWM, 0);
    if (a.tur != SERVO) digitalWrite(a.yon, LOW);
    if (birak || a.tur == SERVO) {
        if (a.tur != STEP) ledcDetachPin(a.pin);
        pinMode(a.pin, INPUT);
        if (a.tur != SERVO) pinMode(a.yon, INPUT);
        bagli = false;
    }
}

static const char *ayarla(const char *json, bool kaydet) {
    if (!json) return "JSON eksik";
    while (*json == ' ') ++json;
    if (*json != '{' || strpbrk(json+1, "{[\\")) return "duz JSON nesnesi gerekli";
    Ayar yeni;
    cJSON *j = cJSON_ParseWithOpts(json, nullptr, true);
    bool uygun = coz(j, yeni);
    cJSON_Delete(j);
    if (!uygun) return "gecersiz ayar veya pin";
    xSemaphoreTake(kilit, portMAX_DELAY);
    durdur(true);
    bool ok = !kaydet || depo.putString("motor", json) == strlen(json);
    if (ok) {
        a = yeni;
        konum = a.ilk;
    }
    xSemaphoreGive(kilit);
    return ok ? nullptr : "NVS yazilamadi";
}

static bool bagla() {
    if (a.tur != STEP) {
        double f = a.tur == SERVO ? ledcSetup(PWM, 50, 14) : ledcSetup(PWM, 16000, 10);
        if (!f) return false;
        ledcWrite(PWM, 0);
        ledcAttachPin(a.pin, PWM);
    } else {
        pinMode(a.pin, OUTPUT);
        digitalWrite(a.pin, LOW);
    }
    if (a.tur != SERVO) {
        pinMode(a.yon, OUTPUT);
        digitalWrite(a.yon, LOW);
    }
    bagli = true;
    return true;
}

static const char *git(int derece, int istenen) {
    if (!a.tur) return "motor kapali";
    if (derece < a.alt || derece > a.ust || istenen < 1 || istenen > a.hiz)
        return "aci veya hiz siniri";
    xSemaphoreTake(kilit, portMAX_DELAY);
    if (bagli || bagla()) {
        if (hareket && (derece-konum)*(hedef-konum) < 0) {
            if (a.tur == DC) ledcWrite(PWM, 0);
            surat = 0;
        }
        hedef = derece;
        hiz = istenen;
        if (!hareket) sonTik = sonAdim = micros();
        sonKomut = millis();
        hareket = true;
    }
    bool ok = bagli;
    xSemaphoreGive(kilit);
    return ok ? nullptr : "PWM hatasi";
}

static void dur() {
    if (!kilit) return;
    xSemaphoreTake(kilit, portMAX_DELAY);
    durdur();
    xSemaphoreGive(kilit);
}

// Ayrı görev sayesinde kamera karesi ya da USB beklenirken de DC zaman aşımı işler.
static void tik() {
    if (!hareket) {
        if (bagli && a.tur == SERVO && a.kes && millis()-varis >= 300) durdur();
        return;
    }
    if (a.tur == DC && millis()-sonKomut >= 2000) {
        durdur();
        return;
    }
    uint32_t simdi = micros();
    float dt = fminf((simdi-sonTik)*1e-6f, .02f);
    sonTik = simdi;
    float kalan = fabsf(hedef-konum);
    int yon = hedef > konum ? 1 : -1;
    float ivme = 4.f*hiz;
    surat = fminf(fminf(surat + ivme*dt, hiz), sqrtf(2*ivme*kalan));
    if (a.tur == STEP) {
        float adim = 360.f/a.adim;
        float sonraki = konum + yon*adim;
        if (kalan <= adim/2 || sonraki < a.alt || sonraki > a.ust) {
            durdur();
        } else if ((simdi-sonAdim)*surat >= adim*1e6f) {
            digitalWrite(a.yon, yon > 0);
            delayMicroseconds(5);
            digitalWrite(a.pin, HIGH);
            delayMicroseconds(5);
            digitalWrite(a.pin, LOW);
            konum = sonraki;
            sonAdim = simdi;
        }
        return;
    }
    bool son = kalan <= fmaxf(surat*dt, .01f);
    konum = son ? hedef : konum + yon*surat*dt;
    if (a.tur == SERVO) {
        ledcWrite(PWM, lroundf((1000.f + konum*1000.f/180)*16384/20000));
        if (son) {
            hareket = false;
            surat = 0;
            varis = millis();
        }
    } else if (son) {
        durdur();
    } else {
        digitalWrite(a.yon, yon > 0);
        ledcWrite(PWM, lroundf(1023.f*surat/a.tamHiz));
    }
}

static void gorev(void *) {
    for (;;) {
        xSemaphoreTake(kilit, portMAX_DELAY);
        tik();
        xSemaphoreGive(kilit);
        vTaskDelay(1);
    }
}

static void baslat() {
    kilit = xSemaphoreCreateMutex();
    if (!kilit) return;
    if (xTaskCreate(gorev, "motor", 3072, nullptr, 3, nullptr) != pdPASS) {
        vSemaphoreDelete(kilit);
        kilit = nullptr;
        return;
    }
    String json = depo.getString("motor", "");
    if (json.length()) ayarla(json.c_str(), false);
}
}
