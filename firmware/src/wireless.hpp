#pragma once
// Measurement node only. The radio worker never touches an actuator.
// Provision an empty NVS namespace once over a physically trusted USB port.
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <esp_ota_ops.h>
#include <esp_secure_boot.h>
#include <mbedtls/md.h>
#include <mbedtls/sha256.h>
#include <time.h>
#include "recorder_data.hpp"

extern "C" bool verifyRollbackLater() { return true; }
namespace radio {
struct Packet {
  uint32_t end;
  float speed, temp, vib, amps, kw;
  unsigned flags;
};
static QueueHandle_t spool;
static String endpoint, node, ca;
static unsigned char key[32];
static uint32_t version;
static Preferences config;
static bool trial = false;
static uint32_t trialStart = 0;
static String hexBytes(const unsigned char* p, int n) {
  const char* alphabet = "0123456789abcdef";
  String out;
  out.reserve(n * 2);
  for (int i = 0; i < n; i++) {
    out += alphabet[p[i] >> 4];
    out += alphabet[p[i] & 15];
  }
  return out;
}
static String sign(const String& body) {
  unsigned char tag[32];
  if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), key, 32,
                      reinterpret_cast<const unsigned char*>(body.c_str()), body.length(),
                      tag) != 0)
    return "";
  return hexBytes(tag, 32);
}
static bool equal(const String& a, const String& b) {
  if (a.length() != 64 || b.length() != 64) return false;
  uint8_t delta = 0;
  for (int i = 0; i < 64; i++) delta |= a[i] ^ b[i];
  return !delta;
}
static bool provision() {
  Serial.println("ID fleet-setup-v1");
  if (!Serial.available()) return false;
  Serial.setTimeout(3000);
  if (Serial.readStringUntil('\n') != "SETUP1") return false;
  String id = Serial.readStringUntil('\n'), secret = Serial.readStringUntil('\n'),
         ssid = Serial.readStringUntil('\n'), password = Serial.readStringUntil('\n'),
         url = Serial.readStringUntil('\n'), cert = Serial.readStringUntil('\n'),
         ver = Serial.readStringUntil('\n');
  cert.replace("|", "\n");
  if (!id.length() || id.length() > 63 || secret.length() != 64 || !ssid.length() ||
      !url.startsWith("https://") || !cert.startsWith("-----BEGIN CERTIFICATE-----") ||
      ver.toInt() < 0)
    return false;
  if (!config.putString("secret", secret) || !config.putString("ssid", ssid) ||
      !config.putString("pass", password) || !config.putString("url", url) ||
      !config.putString("ca", cert) || !config.putUInt("version", ver.toInt()))
    return false;
  if (!config.putString("id", id)) return false;
  Serial.println("PAIRED");
  return true;
}

static int request(HTTPClient& client, WiFiClientSecure& tls, const String& body) {
  tls.setCACert(ca.c_str());
  if (!client.begin(tls, endpoint)) return -1;
  client.setTimeout(7000);
  client.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
  client.addHeader("Content-Type", "application/json");
  client.addHeader("X-Device", node);
  client.addHeader("X-MAC", sign(body));
  return client.POST(body);
}

static void install(const String& descriptor) {
#if !defined(CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE) || !CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
  // The owner's bootloader must support pending-verify and rollback.
  return;
#endif
  // A release never enters a partition until Secure Boot is provisioned by the owner.
  if (!esp_secure_boot_enabled() || !descriptor.startsWith(node + ":") || trial) return;
  int split = descriptor.lastIndexOf(':');
  int mid = descriptor.indexOf(':', node.length() + 1);
  if (mid < 0 || split - mid != 65 ||
      !equal(sign(descriptor.substring(0, split)), descriptor.substring(split + 1)))
    return;
  long target = descriptor.substring(node.length() + 1, mid).toInt();
  if (target <= 0 || uint32_t(target) <= version) return;
  String digest = descriptor.substring(mid + 1, split);
  WiFiClientSecure tls;
  HTTPClient http;
  String body = "{\"fetch\":" + String(target) + ",\"version\":" + String(version) +
                ",\"t\":" + String(uint32_t(time(nullptr))) + "}";
  if (request(http, tls, body) != 200) return;
  int remaining = http.getSize();
  auto part = esp_ota_get_next_update_partition(nullptr);
  if (!part || remaining <= 0 || uint32_t(remaining) > part->size) return;
  esp_ota_handle_t handle;
  if (esp_ota_begin(part, remaining, &handle) != ESP_OK) return;
  mbedtls_sha256_context hash;
  mbedtls_sha256_init(&hash);
  bool ok = mbedtls_sha256_starts_ret(&hash, 0) == 0;
  uint8_t block[1024], result[32];
  while (remaining > 0 && ok) {
    size_t n = http.getStream().readBytes(block, min(remaining, 1024));
    ok = n > 0 && esp_ota_write(handle, block, n) == ESP_OK &&
         mbedtls_sha256_update_ret(&hash, block, n) == 0;
    remaining -= int(n);
  }
  ok = ok && mbedtls_sha256_finish_ret(&hash, result) == 0 && equal(digest, hexBytes(result, 32));
  mbedtls_sha256_free(&hash);
  if (!ok) {
    esp_ota_abort(handle);
    return;
  }
  if (esp_ota_end(handle) != ESP_OK || config.putString("trialHash", digest) != 64 ||
      !config.putUInt("trial", uint32_t(target)))
    return;
  if (esp_ota_set_boot_partition(part) == ESP_OK) ESP.restart();
}

static void worker(void*) {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(config.getString("ssid").c_str(), config.getString("pass").c_str());
  configTime(0, 0, "pool.ntp.org", "time.cloudflare.com");
  while (true) {
    if (trial && millis() - trialStart > 120000) {
      esp_ota_mark_app_invalid_rollback_and_reboot();
      ESP.restart();
    }
    Packet p;
    if (WiFi.status() != WL_CONNECTED || xQueuePeek(spool, &p, pdMS_TO_TICKS(500)) != pdTRUE) {
      delay(1000);
      continue;
    }
    char body[420];
    snprintf(body, sizeof(body),
             "{\"t\":%lu,\"version\":%lu,\"reading\":{\"seconds\":10,\"rpm\":%.2f,\"temp_c\":%."
             "2f,\"vibration_mg\":%.3f,\"amps\":%.6f,\"kw\":%.9f,\"flags\":%u}}",
             (unsigned long)p.end, (unsigned long)version, p.speed, p.temp, p.vib, p.amps, p.kw,
             p.flags);
    String reply;
    {
      WiFiClientSecure tls;
      HTTPClient http;
      if (request(http, tls, body) == 200 && http.getSize() > 0 && http.getSize() < 300)
        reply = http.getString();
      http.end();
    }
    if (!reply.length()) {
      delay(5000);
      continue;
    }
    xQueueReceive(spool, &p, 0);
    if (trial) {
      auto target = config.getUInt("trial");
      // Only confirm the exact still-approved image. A generic OK can also mean
      // a replayed sample or a withdrawn release.
      const String hash = config.getString("trialHash");
      const String desc = node + ":" + String(target) + ":" + hash;
      if (esp_secure_boot_enabled() && hash.length() == 64 && !p.flags && target > version &&
          millis() - trialStart <= 120000 && equal(reply, desc + ":" + sign(desc)) &&
          esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
        config.putUInt("version", target);
        config.remove("trial");
        config.remove("trialHash");
        version = target;
        trial = false;
      }
    } else if (reply != "OK")
      install(reply);
  }
}

static void start() {
  if (!config.begin("ecu-fleet", false)) return;
  auto part = esp_ota_get_running_partition();
  esp_ota_img_states_t state;
  trial =
      esp_ota_get_state_partition(part, &state) == ESP_OK && state == ESP_OTA_IMG_PENDING_VERIFY;
  trialStart = millis();
  while (!config.isKey("id")) {
    if (trial) {
      esp_ota_mark_app_invalid_rollback_and_reboot();
      return;
    }
    if (!provision()) delay(600);
  }
  node = config.getString("id");
  ca = config.getString("ca");
  endpoint = config.getString("url");
  version = config.getUInt("version");
  String secret = config.getString("secret");
  if (secret.length() != 64) return;
  for (int i = 0; i < 32; i++)
    key[i] = uint8_t(strtoul(secret.substring(2 * i, 2 * i + 2).c_str(), nullptr, 16));
  spool = xQueueCreate(120, sizeof(Packet));
  if (spool) xTaskCreatePinnedToCore(worker, "telemetry", 16384, nullptr, 1, nullptr, 0);
}

static void ingest(const rig::Reading& r) {
  static unsigned n = 0, bits = 0;
  static double sum[3] = {}, sq = 0, speed = 0, temp = 0, amps = 0, power = 0;
  static uint32_t last = 0;
  if (!spool) return;
  bits |= rig::status(r);
  for (int i = 0; i < 3; i++) {
    double a = r.axes[i] * (1000. / 16384.);
    sum[i] += a;
    sq += a * a;
  }
  double current = r.shunt * 2.5e-5;
  amps += current;
  power += current * r.bus * .00125;
  speed += r.speed;
  temp += (r.mv - 500.) / 10.;
  if (++n < 1000) return;
  double gravity2 = 0;
  for (int i = 0; i < 3; i++) {
    gravity2 += sum[i] * sum[i] / 1e6;
    sum[i] = 0;
  }
  if (gravity2 < 640000 || gravity2 > 1440000) bits |= 128;
  uint32_t now = uint32_t(time(nullptr));
  if (now > 1700000000 && now >= last + 10) {
    Packet p = {now,
                float(speed / 1000),
                float(temp / 1000),
                float(sqrt(fmax(0., sq / 1000 - gravity2))),
                float(fmax(0., amps / 1000)),
                float(fmax(0., power / 1e6)),
                bits};
    bits = xQueueSend(spool, &p, 0) == pdTRUE ? 0 : 64;
    last = now;

  } else
    bits = 64;
  n = 0;
  sq = speed = temp = amps = power = 0;
}
}  // namespace radio
