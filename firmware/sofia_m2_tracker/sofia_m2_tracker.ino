// Sofia M2 tracker - ESP32-C3-MINI-1
// Arduino-ESP32 3.x | Board: "ESP32C3 Dev Module" | USB CDC On Boot: Enabled
// Библиотека: Adafruit NeoPixel

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Adafruit_NeoPixel.h>
#include <Preferences.h>

// ======== НАСТРОЙ ТЕЗИ ========
const char* WIFI_SSID = "ИМЕ_НА_WIFI";
const char* WIFI_PASS = "ПАРОЛА";
const char* API_URL   = "https://m2.vasko.blog/";
// ================================

#define LED_PIN    2      // IO2 (pad 5 на U1) -> R1 -> LED1
#define BTN_PIN    9      // SW1 / BOOT
#define NUM_LEDS   13     // LED1 = Обеля ... LED13 = Витоша

const uint32_t POLL_MS      = 5000;    // на колко често питаме Worker-а
const uint32_t STALE_MS     = 30000;   // без успешен отговор толкова -> индикация за липса на връзка
const uint8_t  BRIGHTNESS_LEVELS[] = { 10, 25, 50, 100, 180 };
const uint8_t  N_LEVELS = sizeof(BRIGHTNESS_LEVELS);

Adafruit_NeoPixel strip(NUM_LEDS, LED_PIN, NEO_GRB + NEO_KHZ800);
Preferences prefs;

enum Mode : uint8_t { MODE_LIVE, MODE_MAP, MODE_BREATHE, MODE_RAINBOW, MODE_COUNT };
Mode mode = MODE_LIVE;
uint8_t level = 2;

// цел (от Worker-а) и текущо показвано (плавно приближаване)
float target[NUM_LEDS][3];
float shown[NUM_LEDS][3];
uint32_t lastOk = 0;
uint32_t lastPoll = 0;

// ---------- тест при стартиране ----------
void selfTest() {
  const uint32_t c[] = { strip.Color(255, 0, 0), strip.Color(0, 255, 0), strip.Color(0, 0, 255) };
  for (uint8_t k = 0; k < 3; k++) { strip.fill(c[k]); strip.show(); delay(300); }
  for (uint8_t i = 0; i < NUM_LEDS; i++) {
    strip.clear();
    strip.setPixelColor(i, strip.Color(255, 255, 255));
    strip.show();
    delay(70);
  }
  strip.clear();
  strip.show();
}

// ---------- връзка с Worker-а ----------
bool fetchLive() {
  if (WiFi.status() != WL_CONNECTED) return false;

  WiFiClientSecure client;
  client.setInsecure();                 // не проверява сертификата; данните не са чувствителни
  HTTPClient http;
  http.setTimeout(4000);
  if (!http.begin(client, API_URL)) return false;

  bool ok = false;
  int code = http.GET();
  if (code == 200) {
    String s = http.getString();
    s.trim();
    if (s.length() >= NUM_LEDS * 6) {
      for (uint8_t i = 0; i < NUM_LEDS; i++) {
        char buf[3] = { 0, 0, 0 };
        for (uint8_t k = 0; k < 3; k++) {
          buf[0] = s[i * 6 + k * 2];
          buf[1] = s[i * 6 + k * 2 + 1];
          target[i][k] = (float)strtoul(buf, nullptr, 16);
        }
      }
      ok = true;
    }
  } else {
    Serial.printf("HTTP %d\n", code);
  }
  http.end();
  return ok;
}

// ---------- режими ----------
void frameLive() {
  bool stale = (millis() - lastOk) > STALE_MS;

  if (stale) {
    // няма данни: слаба карта + червено мигане на LED1
    for (uint8_t i = 0; i < NUM_LEDS; i++) { target[i][0] = 0; target[i][1] = 3; target[i][2] = 10; }
    if ((millis() / 500) % 2) { target[0][0] = 120; target[0][1] = 0; target[0][2] = 0; }
  }

  for (uint8_t i = 0; i < NUM_LEDS; i++) {
    for (uint8_t k = 0; k < 3; k++) shown[i][k] += (target[i][k] - shown[i][k]) * 0.15f;
    strip.setPixelColor(i, strip.Color((uint8_t)shown[i][0], (uint8_t)shown[i][1], (uint8_t)shown[i][2]));
  }
}

void frameMap() {
  for (uint8_t i = 0; i < NUM_LEDS; i++) strip.setPixelColor(i, strip.Color(0, 28, 90));
  strip.setPixelColor(0, strip.Color(0, 160, 255));
  strip.setPixelColor(NUM_LEDS - 1, strip.Color(0, 160, 255));
  strip.setPixelColor(8, strip.Color(255, 40, 0));   // Сердика II (М1/М4)
  strip.setPixelColor(9, strip.Color(0, 255, 40));   // НДК (М3)
}

void frameBreathe() {
  static float phase = 0;
  phase += 0.05f;
  float k = 0.05f + 0.95f * (0.5f + 0.5f * sinf(phase));
  strip.fill(strip.Color(0, 80 * k, 255 * k));
}

void frameRainbow() {
  static uint16_t hue = 0;
  hue += 400;
  for (uint8_t i = 0; i < NUM_LEDS; i++) {
    uint16_t h = hue + (uint32_t)i * 65536UL / NUM_LEDS;
    strip.setPixelColor(i, strip.gamma32(strip.ColorHSV(h)));
  }
}

// ---------- бутон ----------
// кратко = следващ режим, дълго (>800 ms) = следваща яркост
void handleButton() {
  static bool wasDown = false, longDone = false;
  static uint32_t downAt = 0;
  bool down = (digitalRead(BTN_PIN) == LOW);
  uint32_t now = millis();

  if (down && !wasDown) { downAt = now; longDone = false; }

  if (down && !longDone && now - downAt > 800) {
    longDone = true;
    level = (level + 1) % N_LEVELS;
    strip.setBrightness(BRIGHTNESS_LEVELS[level]);
    prefs.putUChar("level", level);
  }
  if (!down && wasDown && !longDone && now - downAt > 30) {
    mode = (Mode)((mode + 1) % MODE_COUNT);
    prefs.putUChar("mode", mode);
  }
  wasDown = down;
}

void setup() {
  Serial.begin(115200);
  pinMode(BTN_PIN, INPUT_PULLUP);

  prefs.begin("m2", false);
  mode  = (Mode)(prefs.getUChar("mode", MODE_LIVE) % MODE_COUNT);
  level = prefs.getUChar("level", 2) % N_LEVELS;

  for (uint8_t i = 0; i < NUM_LEDS; i++) { target[i][1] = 3; target[i][2] = 10; }

  strip.begin();
  strip.setBrightness(BRIGHTNESS_LEVELS[level]);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  selfTest();
}

void loop() {
  static uint32_t last = 0;
  handleButton();

  if (mode == MODE_LIVE && millis() - lastPoll >= POLL_MS) {
    lastPoll = millis();
    if (fetchLive()) lastOk = millis();
  }

  if (millis() - last >= 30) {
    last = millis();
    switch (mode) {
      case MODE_LIVE:    frameLive();    break;
      case MODE_MAP:     frameMap();     break;
      case MODE_BREATHE: frameBreathe(); break;
      case MODE_RAINBOW: frameRainbow(); break;
      default: break;
    }
    strip.show();
  }
}
