#ifndef UNIT_TEST

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <mbedtls/sha256.h>

#include "board_config.h"
#include "event_logic.h"
#include "feedback.h"

/**
 * Runtime configuration should be provisioned via LittleFS/Preferences or build-time
 * untracked secrets header—never commit real Wi-Fi passwords, reader tokens, or keys.
 */
namespace {

constexpr uint32_t HEARTBEAT_INTERVAL_MS = 30000;
constexpr uint64_t DEBOUNCE_WINDOW_MS = 1500;
constexpr const char* FIRMWARE_VERSION = "0.1.0-phase1-skeleton";

const char* READER_ID = "reader-unprovisioned";
const char* PI_BASE_URL = "https://10.42.0.10";
const char* READER_TOKEN = "";
const char* LOCAL_CA_CERT_PEM = "";

focustag::ReaderEventLogic g_logic(READER_ID, DEBOUNCE_WINDOW_MS, 256);
focustag::FeedbackController g_feedback;
HardwarePinMap g_pins;
uint64_t g_last_heartbeat_ms = 0;

void apply_feedback_outputs(const focustag::FeedbackOutputState& st) {
#if HARDWARE_PINS_VERIFIED == 1
    int on_level = LED_ACTIVE_HIGH ? HIGH : LOW;
    int off_level = LED_ACTIVE_HIGH ? LOW : HIGH;
    if (g_pins.led_green != PIN_UNVERIFIED) {
        digitalWrite(g_pins.led_green, st.green_led_on ? on_level : off_level);
    }
    if (g_pins.led_red != PIN_UNVERIFIED) {
        digitalWrite(g_pins.led_red, st.red_led_on ? on_level : off_level);
    }
    if (g_pins.buzzer != PIN_UNVERIFIED) {
#if BUZZER_IS_PASSIVE == 1
        if (st.buzzer_on) {
            tone(g_pins.buzzer, 2700);
        } else {
            noTone(g_pins.buzzer);
        }
#else
        digitalWrite(g_pins.buzzer, st.buzzer_on ? HIGH : LOW);
#endif
    }
#else
    (void)st;
#endif
}

std::string sha256_hex(const uint8_t* data, size_t len) {
    uint8_t digest[32];
    mbedtls_sha256(data, len, digest, 0);
    static const char hex[] = "0123456789abcdef";
    std::string out;
    out.reserve(64);
    for (size_t i = 0; i < 32; ++i) {
        out.push_back(hex[(digest[i] >> 4) & 0x0F]);
        out.push_back(hex[digest[i] & 0x0F]);
    }
    return out;
}

bool post_json_tls(const char* path, const JsonDocument& doc) {
    if (WiFi.status() != WL_CONNECTED || strlen(LOCAL_CA_CERT_PEM) == 0) {
        return false;
    }

    WiFiClientSecure client;
    // Enforce CA certificate validation; never call setInsecure() in production.
    client.setCACert(LOCAL_CA_CERT_PEM);

    HTTPClient http;
    String url = String(PI_BASE_URL) + path;
    if (!http.begin(client, url)) {
        return false;
    }

    http.addHeader("Content-Type", "application/json");
    http.addHeader("Authorization", String("Bearer ") + READER_TOKEN);

    String payload;
    serializeJson(doc, payload);
    int code = http.POST(payload);
    http.end();

    return code >= 200 && code < 300;
}

void send_heartbeat(uint64_t now_ms) {
    JsonDocument doc;
    doc["reader_id"] = READER_ID;
    doc["firmware_version"] = FIRMWARE_VERSION;
    doc["hardware_verified"] = (HARDWARE_PINS_VERIFIED == 1);
    doc["uptime_ms"] = now_ms;
    doc["offline_queue_depth"] = g_logic.queue_size();
    post_json_tls("/api/v1/readers/heartbeat", doc);
}

void flush_offline_queue() {
    focustag::NfcTapEvent pending;
    while (g_logic.peek_offline(pending)) {
        JsonDocument doc;
        doc["event_id"] = pending.event_id;
        doc["reader_id"] = pending.reader_id;
        doc["card_uid_hash"] = pending.card_uid_hash;
        doc["device_uptime_ms"] = pending.device_uptime_ms;
        doc["is_offline_replay"] = true;
        if (post_json_tls("/api/v1/nfc/events", doc)) {
            g_logic.pop_offline();
        } else {
            g_logic.mark_oldest_attempt(millis());
            break;
        }
    }
}

}  // namespace

void setup() {
    Serial.begin(115200);
    LittleFS.begin(true);

#if HARDWARE_PINS_VERIFIED == 1
    if (g_pins.led_green != PIN_UNVERIFIED) pinMode(g_pins.led_green, OUTPUT);
    if (g_pins.led_red != PIN_UNVERIFIED) pinMode(g_pins.led_red, OUTPUT);
    if (g_pins.buzzer != PIN_UNVERIFIED) pinMode(g_pins.buzzer, OUTPUT);
    apply_feedback_outputs({});
#else
    Serial.println("[WARN] HARDWARE_PINS_VERIFIED=0: NFC bus & LED/buzzer pins disabled until post-build inspection.");
#endif
}

void loop() {
    uint64_t now_ms = millis();

    g_feedback.update(now_ms);
    apply_feedback_outputs(g_feedback.state());

    if (now_ms - g_last_heartbeat_ms >= HEARTBEAT_INTERVAL_MS) {
        g_last_heartbeat_ms = now_ms;
        send_heartbeat(now_ms);
    }

    flush_offline_queue();

    // NFC polling hook: enabled once HARDWARE_PINS_VERIFIED == 1 and board_config.h is populated.
    // On live tap HTTP 2xx -> g_feedback.trigger_success(now_ms) (Green LED + 1 beep).
    // On tap rejection/failure -> g_feedback.trigger_failure(now_ms) (Red LED + 2 beeps).
    delay(20);
}

#endif
