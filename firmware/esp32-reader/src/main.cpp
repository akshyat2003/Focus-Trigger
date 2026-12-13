#ifndef UNIT_TEST

#include <Arduino.h>
#include <ArduinoJson.h>
#include <Adafruit_PN532.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <SPI.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>

#include "board_config.h"
#include "event_logic.h"
#include "feedback.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

namespace {

constexpr uint32_t HEARTBEAT_INTERVAL_MS = 30000;
constexpr uint32_t WIFI_RECONNECT_INTERVAL_MS = 10000;
constexpr uint64_t DEBOUNCE_WINDOW_MS = 1500;
constexpr const char* FIRMWARE_VERSION = "0.2.0-spi";
constexpr const char* OFFLINE_QUEUE_PATH = "/offline_queue.jsonl";

focustag::ReaderEventLogic g_logic(READER_ID, DEBOUNCE_WINDOW_MS, 100);
focustag::FeedbackController g_feedback;
HardwarePinMap g_pins;

Adafruit_PN532* g_nfc = nullptr;
bool g_nfc_ok = false;
uint64_t g_last_heartbeat_ms = 0;
uint64_t g_last_wifi_attempt_ms = 0;
uint64_t g_next_retry_ms = 0;
uint32_t g_tap_counter = 0;
String g_boot_id;

String uid_to_hex(const uint8_t* uid, uint8_t len) {
    static const char hex[] = "0123456789ABCDEF";
    String out;
    out.reserve(len * 2);
    for (uint8_t i = 0; i < len; ++i) {
        out += hex[(uid[i] >> 4) & 0x0F];
        out += hex[uid[i] & 0x0F];
    }
    return out;
}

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

void save_offline_queue_to_flash() {
    // Rewriting compact JSONL keeps bounded LittleFS state synchronized with memory queue.
    File f = LittleFS.open(OFFLINE_QUEUE_PATH, FILE_WRITE);
    if (!f) return;

    std::vector<focustag::NfcTapEvent> snapshot;
    focustag::NfcTapEvent ev;
    while (g_logic.peek_offline(ev)) {
        snapshot.push_back(ev);
        g_logic.pop_offline();
    }
    for (const auto& item : snapshot) {
        JsonDocument doc;
        doc["event_id"] = item.event_id;
        doc["reader_id"] = item.reader_id;
        doc["credential_ref"] = item.card_uid_hash;
        doc["device_uptime_ms"] = item.device_uptime_ms;
        String line;
        serializeJson(doc, line);
        f.println(line);
        g_logic.enqueue_offline(item);
    }
    f.close();
}

void load_offline_queue_from_flash() {
    if (!LittleFS.exists(OFFLINE_QUEUE_PATH)) return;
    File f = LittleFS.open(OFFLINE_QUEUE_PATH, FILE_READ);
    if (!f) return;

    while (f.available()) {
        String line = f.readStringUntil('\n');
        line.trim();
        if (line.isEmpty()) continue;
        JsonDocument doc;
        if (deserializeJson(doc, line) == DeserializationError::Ok) {
            focustag::NfcTapEvent ev;
            ev.event_id = doc["event_id"] | "";
            ev.reader_id = doc["reader_id"] | READER_ID;
            ev.card_uid_hash = doc["credential_ref"] | "";
            ev.device_uptime_ms = doc["device_uptime_ms"] | 0ULL;
            ev.is_offline_replay = true;
            if (!ev.event_id.empty() && !ev.card_uid_hash.empty()) {
                g_logic.enqueue_offline(ev);
            }
        }
    }
    f.close();
}

int post_json_tls(const char* path, const JsonDocument& doc, String& out_response) {
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("[HTTP] Skip: WiFi not connected");
        return -1;
    }
    if (strstr(LOCAL_CA_CERT_PEM, "REPLACE_WITH") != nullptr) {
        Serial.println("[TLS] Error: LOCAL_CA_CERT_PEM still has placeholder in secrets.h");
        return -1;
    }

    WiFiClientSecure client;
    // Enforce CA certificate validation; never call setInsecure() in production.
    client.setCACert(LOCAL_CA_CERT_PEM);

    HTTPClient http;
    String url = String(PI_BASE_URL) + path;
    if (!http.begin(client, url)) {
        Serial.printf("[HTTP] begin() failed for %s\n", url.c_str());
        return -1;
    }

    http.setTimeout(4000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Reader-Id", READER_ID);
    http.addHeader("Authorization", String("Bearer ") + READER_TOKEN);

    String payload;
    serializeJson(doc, payload);
    int code = http.POST(payload);
    if (code > 0) {
        out_response = http.getString();
    } else {
        char tls_err[128] = {0};
        client.lastError(tls_err, sizeof(tls_err));
        Serial.printf("[HTTP] POST %s failed: %s (code=%d, tls=%s)\n", path, http.errorToString(code).c_str(), code, tls_err);
    }
    http.end();
    return code;
}

bool is_tap_accepted(int http_code, const String& response_body) {
    if (http_code < 200 || http_code >= 300) {
        return false;
    }
    JsonDocument resp;
    if (deserializeJson(resp, response_body) != DeserializationError::Ok) {
        return false;
    }
    const char* result = resp["result"] | "";
    return strcmp(result, "ACCEPTED") == 0;
}

void send_heartbeat(uint64_t now_ms) {
    JsonDocument doc;
    doc["reader_id"] = READER_ID;
    doc["firmware_version"] = FIRMWARE_VERSION;
    doc["uptime_s"] = static_cast<uint64_t>(now_ms / 1000ULL);
    doc["rssi"] = WiFi.RSSI();
    doc["nfc_ok"] = g_nfc_ok;
    doc["queue_depth"] = static_cast<uint32_t>(g_logic.queue_size());
    doc["free_heap"] = ESP.getFreeHeap();
    doc["ip"] = WiFi.localIP().toString();
    doc["boot_id"] = g_boot_id;

    String resp;
    int code = post_json_tls("/api/v1/readers/heartbeat", doc, resp);
    Serial.printf("[HEARTBEAT] HTTP %d\n", code);
}

void flush_offline_queue(uint64_t now_ms) {
    if (now_ms < g_next_retry_ms || g_logic.queue_size() == 0) {
        return;
    }

    focustag::NfcTapEvent pending;
    bool changed = false;
    while (g_logic.peek_offline(pending)) {
        JsonDocument doc;
        doc["event_id"] = pending.event_id;
        doc["reader_id"] = pending.reader_id;
        doc["credential_ref"] = pending.card_uid_hash;
        doc["firmware_version"] = FIRMWARE_VERSION;
        doc["counter"] = ++g_tap_counter;
        doc["boot_id"] = g_boot_id;
        doc["offline_queued"] = true;

        String resp;
        int code = post_json_tls("/api/v1/readers/events", doc, resp);
        if (code >= 200 && code < 500) {
            // 2xx accepted/duplicate or 4xx permanent rejection: remove from queue.
            g_logic.pop_offline();
            changed = true;
        } else {
            g_logic.mark_oldest_attempt(now_ms);
            g_next_retry_ms = now_ms + focustag::ReaderEventLogic::compute_backoff_ms(
                pending.attempt_count + 1, 1000, 30000
            );
            break;
        }
    }

    if (changed) {
        save_offline_queue_to_flash();
    }
}

void ensure_wifi(uint64_t now_ms) {
    static bool started = false;
    static bool was_connected = false;
    wl_status_t st = WiFi.status();
    if (st == WL_CONNECTED) {
        if (!was_connected) {
            was_connected = true;
            Serial.printf("[WIFI] Connected! IP=%s\n", WiFi.localIP().toString().c_str());
        }
        return;
    }
    was_connected = false;
    if (!started) {
        started = true;
        g_last_wifi_attempt_ms = now_ms;
        WiFi.mode(WIFI_STA);
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
        Serial.printf("[WIFI] Connecting to SSID: %s\n", WIFI_SSID);
        return;
    }
    if ((st == WL_CONNECT_FAILED || st == WL_NO_SSID_AVAIL || st == WL_CONNECTION_LOST) &&
        (now_ms - g_last_wifi_attempt_ms >= 20000)) {
        g_last_wifi_attempt_ms = now_ms;
        Serial.printf("[WIFI] Retrying connection (status=%d)...\n", static_cast<int>(st));
        WiFi.disconnect(false);
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }
}

void init_nfc_spi() {
#if HARDWARE_PINS_VERIFIED == 1 && NFC_INTERFACE_MODE == 2
    delay(150);
    SPI.begin(g_pins.sck, g_pins.miso, g_pins.mosi, g_pins.ss);
    g_nfc = new Adafruit_PN532(g_pins.ss, &SPI);
    g_nfc->begin();

    uint32_t versiondata = g_nfc->getFirmwareVersion();
    if (!versiondata) {
        delay(200);
        versiondata = g_nfc->getFirmwareVersion();
    }
    if (versiondata) {
        g_nfc->SAMConfig();
        g_nfc_ok = true;
        Serial.printf("[NFC] PN532 detected, fw=0x%08lX\n", static_cast<unsigned long>(versiondata));
    } else {
        g_nfc_ok = false;
        Serial.println("[ERROR] PN532 not detected on SPI bus (check SEL0/SEL1=SPI, 3.3V power LED, and MOSI/MISO/SCK/SS wiring).");
    }
#else
    Serial.println("[WARN] HARDWARE_PINS_VERIFIED=0: NFC SPI bus & LED/buzzer pins disabled.");
#endif
}

}  // namespace

void setup() {
    Serial.begin(115200);
    LittleFS.begin(true);
    load_offline_queue_from_flash();

    // Generate a fresh random boot_id on every boot so counter=1 does not trigger COUNTER_REGRESSION.
    g_boot_id = String(esp_random(), HEX) + String(esp_random(), HEX);

#if HARDWARE_PINS_VERIFIED == 1
    if (g_pins.led_green != PIN_UNVERIFIED) pinMode(g_pins.led_green, OUTPUT);
    if (g_pins.led_red != PIN_UNVERIFIED) pinMode(g_pins.led_red, OUTPUT);
    if (g_pins.buzzer != PIN_UNVERIFIED) pinMode(g_pins.buzzer, OUTPUT);
    // Quick boot self-test for Green (GPIO 25) and Red (GPIO 26) LEDs
    apply_feedback_outputs({true, false, false});
    delay(250);
    apply_feedback_outputs({false, true, false});
    delay(250);
    apply_feedback_outputs({});
#endif

    init_nfc_spi();
    ensure_wifi(millis());
}

void loop() {
    uint64_t now_ms = millis();

    g_feedback.update(now_ms);
    apply_feedback_outputs(g_feedback.state());

    ensure_wifi(now_ms);

    if (now_ms - g_last_heartbeat_ms >= HEARTBEAT_INTERVAL_MS) {
        g_last_heartbeat_ms = now_ms;
        send_heartbeat(now_ms);
    }

    flush_offline_queue(now_ms);

    if (g_nfc_ok && g_nfc != nullptr) {
        uint8_t uid[7] = {0};
        uint8_t uid_len = 0;
        if (g_nfc->readPassiveTargetID(PN532_MIFARE_ISO14443A, uid, &uid_len, 40)) {
            String hex_uid = uid_to_hex(uid, uid_len);
            focustag::NfcTapEvent ev;
            if (g_logic.on_card_detected(hex_uid.c_str(), now_ms, ev)) {
                Serial.printf("[NFC] Tap detected UID=%s event_id=%s\n", hex_uid.c_str(), ev.event_id.c_str());
                JsonDocument doc;
                doc["event_id"] = ev.event_id;
                doc["reader_id"] = ev.reader_id;
                doc["credential_ref"] = ev.card_uid_hash;
                doc["firmware_version"] = FIRMWARE_VERSION;
                doc["counter"] = ++g_tap_counter;
                doc["boot_id"] = g_boot_id;
                doc["offline_queued"] = false;

                String resp;
                int code = post_json_tls("/api/v1/readers/events", doc, resp);
                Serial.printf("[TAP] HTTP %d resp=%s\n", code, resp.c_str());
                // Use fresh millis() after blocking HTTP/TLS call so feedback duration is accurate.
                uint64_t feedback_now = millis();
                if (code < 0 || code >= 500) {
                    // Pi unreachable or transient server error: persist offline and signal failure.
                    g_logic.enqueue_offline(ev);
                    save_offline_queue_to_flash();
                    g_feedback.trigger_failure(feedback_now);
                } else if (is_tap_accepted(code, resp)) {
                    g_feedback.trigger_success(feedback_now);
                } else {
                    g_feedback.trigger_failure(feedback_now);
                }
            }
        } else {
            g_logic.on_field_idle(now_ms);
        }
    }

    delay(20);
}

#endif
