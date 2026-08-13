/*
 * SPDX-FileCopyrightText: 2024-2025 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* CSI receiver: per-link presence/motion detection on-device via esp-radar.
 *
 * Derived from XIAO_esp-csi/examples/room_presence_detection/recv_slave, with the
 * ESP-NOW report-to-master path and the WS2812 LED removed, the granular
 * esp_radar_*_init() calls replaced by the all-in-one esp_radar_init(), and a
 * prefixed-JSON serial protocol added for the Raspberry Pi.
 *
 * Phase 2 of wifi_motion/TASKS.md: one transmitter, legacy single-peer path.
 * Phase 3 switches to esp_radar_new_peer() + wifi_radar_cb_ex for two transmitters;
 * every place that changes is marked "PHASE 3" below.
 *
 * Background -- CSI theory, the shared channel/bandwidth constants, why the console
 * must be USB Serial/JTAG, and the calibration workflow -- lives in
 * wifi_motion/docs/FIRMWARE_NOTES.md and wifi_motion/docs/PLAN.md. Keep prose there,
 * not here.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"

#include "nvs_flash.h"
#include "nvs.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_timer.h"
#include "driver/gpio.h"

#include "esp_radar.h"

static const char *TAG = "csi_recv_slave";

/* Must match csi_send_tx. All boards have to agree or the receiver hears nothing.
 * These also happen to be the ESP_RADAR_WIFI_CONFIG_DEFAULT() values, so the Wi-Fi
 * config below only needs to restate them for clarity. */
#define CONFIG_WIFI_CHANNEL         11

/* Transmitters this receiver listens to, in link order. Link N is g_tx_macs[N].
 *
 * PHASE 3: replace this single entry with the two per-board MACs that csi_send_tx
 * prints at boot (1a:00:00:00:XX:YY, derived from each board's factory MAC). The
 * rest of the file already handles an array. */
static const uint8_t g_tx_macs[][6] = {
    {0x1a, 0x00, 0x00, 0x00, 0x00, 0x00},
};

#define LINK_COUNT                  (sizeof(g_tx_macs) / sizeof(g_tx_macs[0]))

/* Smoothing window, in radar updates. At a 20 Hz transmit rate this is ~1.25 s. */
#define RADAR_WINDOW_LEN            25

/* How often a PRESENCE: line goes out, independent of the radar update rate. */
#define REPORT_PERIOD_MS            100

/* A link with no packets for this long is reported dead and must be excluded from
 * fusion on the Pi rather than contributing a stale verdict. */
#define LINK_TIMEOUT_MS             3000

/* Empty-room calibration length. */
#define CALIB_SECONDS               30

/* BOOT button. Note it cannot be sampled at startup to mean "recalibrate": holding
 * GPIO0 low through reset puts the chip in download mode and no firmware runs at
 * all. So it is polled continuously instead -- press it any time to recalibrate. */
#define BOOT_BUTTON_GPIO            0

#define NVS_NAMESPACE               "presence"

#define REPORT_BUF_LEN              768

/* Per-link detection state. One of these per transmitter. */
typedef struct {
    uint8_t mac[6];

    /* Circular buffers of raw esp-radar output. */
    float wander_hist[RADAR_WINDOW_LEN];
    float jitter_hist[RADAR_WINDOW_LEN];
    uint32_t samples;

    /* Smoothed values, recomputed once the window is full. */
    float wander;
    float jitter;

    /* Learned by calibration. */
    float wander_threshold;
    float jitter_threshold;

    /* Hand-tunable multipliers, kept separate from the calibrated thresholds so one
     * bad link can be retuned without recalibrating everything. */
    float wander_sensitivity;
    float jitter_sensitivity;

    bool calibrated;

    /* Bit histories of "over threshold", bit 0 = most recent. Used for hysteresis. */
    uint16_t present_hist;
    uint16_t moving_hist;

    bool present;
    bool moving;

    int8_t rssi;
    int64_t last_packet_us;
} link_t;

static link_t g_links[LINK_COUNT];
static SemaphoreHandle_t g_links_mutex;

static volatile bool g_calibrating;
static int64_t g_calib_start_us;

/* Values persisted per link. Kept as one blob so a schema change is one key. */
typedef struct __attribute__((packed)) {
    float wander_threshold;
    float jitter_threshold;
    float wander_sensitivity;
    float jitter_sensitivity;
} link_nvs_blob_t;

/* Insertion sort. Small fixed arrays, and it beats the bubble sort the upstream
 * example runs twice per packet inside the radar callback. */
static void sort_f(float *a, size_t n)
{
    for (size_t i = 1; i < n; i++) {
        float key = a[i];
        size_t j = i;
        while (j > 0 && a[j - 1] > key) {
            a[j] = a[j - 1];
            j--;
        }
        a[j] = key;
    }
}

/* Mean of the middle (1 - portion) of the samples, discarding the outer tails.
 * Stack buffer, no allocation -- upstream mallocs here on every packet and returns
 * 0.0f when it fails, which reads downstream as "nobody here". */
static float trimmean_f(const float *src, size_t n, float portion)
{
    float buf[RADAR_WINDOW_LEN];

    if (n == 0 || n > RADAR_WINDOW_LEN) {
        return 0.0f;
    }

    memcpy(buf, src, n * sizeof(float));
    sort_f(buf, n);

    size_t trim = (size_t)(n * portion / 2.0f);
    if (trim * 2 >= n) {
        trim = (n - 1) / 2;
    }

    float sum = 0.0f;
    size_t count = 0;
    for (size_t i = trim; i < n - trim; i++) {
        sum += buf[i];
        count++;
    }

    return count ? sum / count : 0.0f;
}

/* Median of the samples. Same stack-buffer rule as trimmean_f(). */
static float median_f(const float *src, size_t n)
{
    float buf[RADAR_WINDOW_LEN];

    if (n == 0 || n > RADAR_WINDOW_LEN) {
        return 0.0f;
    }

    memcpy(buf, src, n * sizeof(float));
    sort_f(buf, n);

    return (n % 2) ? buf[n / 2] : (buf[n / 2 - 1] + buf[n / 2]) / 2.0f;
}

/* Which link a source MAC belongs to, or -1 if it is not one of ours. */
static int link_index_for_mac(const uint8_t mac[6])
{
    for (size_t i = 0; i < LINK_COUNT; i++) {
        if (memcmp(mac, g_links[i].mac, 6) == 0) {
            return (int)i;
        }
    }
    return -1;
}

/* Latch a verdict from its bit history: on when >= 2 of the last 5 samples were over
 * threshold, off only after 12 consecutive clear samples. Fast on / slow off is how a
 * presence sensor should feel, and testing M-of-N rather than a consecutive run means
 * one dropped packet cannot reset the decision. */
static bool latch_verdict(uint16_t hist, bool current)
{
    if (!current && __builtin_popcount(hist & 0x001F) >= 2) {
        return true;
    }
    if (current && (hist & 0x0FFF) == 0) {
        return false;
    }
    return current;
}

/* Push one radar update into a link and re-evaluate its verdict. */
static void link_push(link_t *link, float wander, float jitter)
{
    link->wander_hist[link->samples % RADAR_WINDOW_LEN] = wander;
    link->jitter_hist[link->samples % RADAR_WINDOW_LEN] = jitter;
    link->samples++;

    /* Wait for a full window. Upstream reads its 25-slot buffer after only 5 samples,
     * so the 20 still-zero slots drag the trimmed mean toward zero for the first 25
     * packets -- 1.25 s of false "clear" at 20 Hz. */
    if (link->samples < RADAR_WINDOW_LEN) {
        return;
    }

    link->wander = trimmean_f(link->wander_hist, RADAR_WINDOW_LEN, 0.5f);
    link->jitter = median_f(link->jitter_hist, RADAR_WINDOW_LEN);

    bool over_wander = link->calibrated &&
                       (link->wander * link->wander_sensitivity > link->wander_threshold);
    bool over_jitter = link->calibrated &&
                       (link->jitter * link->jitter_sensitivity > link->jitter_threshold);

    link->present_hist = (uint16_t)((link->present_hist << 1) | ((over_wander || over_jitter) ? 1u : 0u));
    link->moving_hist  = (uint16_t)((link->moving_hist << 1) | (over_jitter ? 1u : 0u));

    link->present = latch_verdict(link->present_hist, link->present);
    /* Motion cannot be reported without presence. */
    link->moving = link->present && latch_verdict(link->moving_hist, link->moving);
}

/* Write thresholds and sensitivities for every link to NVS. */
static void nvs_store_links(void)
{
    nvs_handle_t handle;

    if (nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle) != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open for write failed; settings will not persist");
        return;
    }

    for (size_t i = 0; i < LINK_COUNT; i++) {
        char key[8];
        snprintf(key, sizeof(key), "link%u", (unsigned)i);

        link_nvs_blob_t blob = {
            .wander_threshold = g_links[i].wander_threshold,
            .jitter_threshold = g_links[i].jitter_threshold,
            .wander_sensitivity = g_links[i].wander_sensitivity,
            .jitter_sensitivity = g_links[i].jitter_sensitivity,
        };
        nvs_set_blob(handle, key, &blob, sizeof(blob));
    }

    nvs_commit(handle);
    nvs_close(handle);
    ESP_LOGI(TAG, "settings saved");
}

/* Load persisted thresholds. Returns true if every link came back calibrated. */
static bool nvs_load_links(void)
{
    nvs_handle_t handle;
    bool all_loaded = true;

    if (nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        ESP_LOGW(TAG, "no saved settings");
        return false;
    }

    for (size_t i = 0; i < LINK_COUNT; i++) {
        char key[8];
        snprintf(key, sizeof(key), "link%u", (unsigned)i);

        link_nvs_blob_t blob = {0};
        size_t len = sizeof(blob);

        if (nvs_get_blob(handle, key, &blob, &len) != ESP_OK || len != sizeof(blob)) {
            all_loaded = false;
            continue;
        }

        g_links[i].wander_threshold = blob.wander_threshold;
        g_links[i].jitter_threshold = blob.jitter_threshold;
        g_links[i].wander_sensitivity = blob.wander_sensitivity;
        g_links[i].jitter_sensitivity = blob.jitter_sensitivity;
        g_links[i].calibrated = (blob.wander_threshold > 0.0f && blob.jitter_threshold > 0.0f);

        if (!g_links[i].calibrated) {
            all_loaded = false;
        }
    }

    nvs_close(handle);
    return all_loaded;
}

/* Start an empty-room calibration pass. Clears every verdict so nothing is reported
 * from stale thresholds while training runs. */
static void calibration_begin(void)
{
    xSemaphoreTake(g_links_mutex, portMAX_DELAY);
    for (size_t i = 0; i < LINK_COUNT; i++) {
        g_links[i].calibrated = false;
        g_links[i].present = false;
        g_links[i].moving = false;
        g_links[i].present_hist = 0;
        g_links[i].moving_hist = 0;
    }
    xSemaphoreGive(g_links_mutex);

    esp_err_t err = esp_radar_train_start();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_radar_train_start failed: %s", esp_err_to_name(err));
        return;
    }

    g_calib_start_us = esp_timer_get_time();
    g_calibrating = true;
    ESP_LOGW(TAG, "calibrating for %d s -- LEAVE THE ROOM NOW", CALIB_SECONDS);
}

/* Stop calibration, keep the thresholds it produced, and persist them.
 *
 * PHASE 3: esp_radar_train_stop() is the legacy single-peer call. With peers
 * registered, use esp_radar_train_stop_ex(handle, &w, &j) once per peer so each link
 * gets its own thresholds. */
static void calibration_finish(void)
{
    float wander_threshold = 0.0f;
    float jitter_threshold = 0.0f;

    g_calibrating = false;

    esp_err_t err = esp_radar_train_stop(&wander_threshold, &jitter_threshold);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_radar_train_stop failed: %s -- was the link alive?",
                 esp_err_to_name(err));
        return;
    }

    if (wander_threshold <= 0.0f || jitter_threshold <= 0.0f) {
        ESP_LOGE(TAG, "calibration produced no usable thresholds (wander=%.6f jitter=%.6f). "
                 "Check that a transmitter is powered and on channel %d",
                 wander_threshold, jitter_threshold, CONFIG_WIFI_CHANNEL);
        return;
    }

    xSemaphoreTake(g_links_mutex, portMAX_DELAY);
    for (size_t i = 0; i < LINK_COUNT; i++) {
        g_links[i].wander_threshold = wander_threshold;
        g_links[i].jitter_threshold = jitter_threshold;
        g_links[i].calibrated = true;
    }
    xSemaphoreGive(g_links_mutex);

    ESP_LOGI(TAG, "calibration done: wander_th=%.6f jitter_th=%.6f",
             wander_threshold, jitter_threshold);
    nvs_store_links();
}

/* CSI-level callback. Only used for per-link liveness and RSSI -- the radar callback
 * has no access to either, because wifi_radar_info_t carries just the two metrics.
 * Keep this trivial; it runs on the CSI path. */
static void csi_filtered_cb(void *ctx, const wifi_csi_filtered_info_t *info)
{
    int index = link_index_for_mac(info->mac);
    if (index < 0) {
        return;
    }

    g_links[index].rssi = info->rx_ctrl_info.rssi;
    g_links[index].last_packet_us = esp_timer_get_time();
}

/* Radar callback: one presence/motion update for the link being tracked.
 *
 * PHASE 3: switch dec_config to wifi_radar_cb_ex, whose signature is
 * (ctx, const uint8_t mac[6], const wifi_radar_info_t *info), and replace the
 * hardcoded index 0 with link_index_for_mac(mac). That is the whole change. */
static void wifi_radar_cb(void *ctx, const wifi_radar_info_t *info)
{
    xSemaphoreTake(g_links_mutex, portMAX_DELAY);
    link_push(&g_links[0], info->waveform_wander, info->waveform_jitter);
    xSemaphoreGive(g_links_mutex);
}

/* Emit one PRESENCE: line.
 *
 * The prefix is what lets ordinary ESP_LOGx output share this console without
 * corrupting the stream -- the Pi keeps prefixed lines and ignores everything else.
 * Raw wander/jitter go out alongside the booleans so thresholds can be re-derived
 * offline without reflashing. */
static void report_once(char *line, size_t line_len)
{
    link_t snapshot[LINK_COUNT];
    bool calibrating;
    int calib_remaining = 0;
    int64_t now_us;

    /* Copy under the lock, then format outside it, so the radar callback is never
     * blocked waiting on float formatting. */
    xSemaphoreTake(g_links_mutex, portMAX_DELAY);
    memcpy(snapshot, g_links, sizeof(snapshot));
    xSemaphoreGive(g_links_mutex);

    now_us = esp_timer_get_time();
    calibrating = g_calibrating;
    if (calibrating) {
        calib_remaining = CALIB_SECONDS - (int)((now_us - g_calib_start_us) / 1000000);
        if (calib_remaining < 0) {
            calib_remaining = 0;
        }
    }

    int n = snprintf(line, line_len,
                     "PRESENCE:{\"t\":%" PRId64 ",\"calibrating\":%d,\"calib_remaining\":%d,\"links\":[",
                     now_us, calibrating ? 1 : 0, calib_remaining);

    for (size_t i = 0; i < LINK_COUNT && n > 0 && n < (int)line_len; i++) {
        int64_t age_ms = (now_us - snapshot[i].last_packet_us) / 1000;
        bool alive = (snapshot[i].last_packet_us != 0) && (age_ms < LINK_TIMEOUT_MS);

        n += snprintf(line + n, line_len - n,
                      "%s{\"mac\":\"" MACSTR "\",\"alive\":%d,\"present\":%d,\"moving\":%d,"
                      "\"wander\":%.6f,\"jitter\":%.6f,\"rssi\":%d,\"age\":%" PRId64 "}",
                      i ? "," : "",
                      MAC2STR(snapshot[i].mac),
                      alive ? 1 : 0,
                      (alive && snapshot[i].present) ? 1 : 0,
                      (alive && snapshot[i].moving) ? 1 : 0,
                      snapshot[i].wander,
                      snapshot[i].jitter,
                      snapshot[i].rssi,
                      age_ms);
    }

    if (n > 0 && n < (int)line_len) {
        n += snprintf(line + n, line_len - n, "]}");
    }

    if (n > 0 && n < (int)line_len) {
        puts(line);
    } else {
        ESP_LOGW(TAG, "report line truncated (%d bytes); raise REPORT_BUF_LEN", n);
    }
}

/* Periodic reporter, decoupled from the radar update rate so the Pi sees a steady
 * cadence whatever the transmitters are doing. */
static void report_task(void *arg)
{
    char *line = malloc(REPORT_BUF_LEN);

    if (!line) {
        ESP_LOGE(TAG, "no memory for report buffer");
        vTaskDelete(NULL);
        return;
    }

    while (1) {
        vTaskDelay(pdMS_TO_TICKS(REPORT_PERIOD_MS));
        report_once(line, REPORT_BUF_LEN);
    }
}

/* Bring up Wi-Fi, CSI, ESP-NOW and the radar decoder in one call.
 *
 * esp_radar_init() is used rather than the four granular esp_radar_*_init() calls the
 * upstream example makes, because the multi-peer API documents this as its
 * prerequisite -- Phase 3 depends on the peer table existing. ESP-NOW is initialised
 * as a side effect and simply left unused; this receiver talks to the Pi over USB. */
static void radar_init(void)
{
    esp_radar_config_t config = ESP_RADAR_CONFIG_DEFAULT();

    /* Defaults are already 2.4 GHz / 11n / HT40 / secondary-below on channel 11,
     * which is what csi_send_tx uses. Restated so a mismatch is visible here. */
    config.wifi_config.channel = CONFIG_WIFI_CHANNEL;
    config.wifi_config.bandwidths.ghz_2g = WIFI_BW_HT40;
    config.wifi_config.second_chan = WIFI_SECOND_CHAN_BELOW;

    /* PHASE 3: drop this filter (leave it broadcast) and register one
     * esp_radar_new_peer() per TX MAC instead -- the peer table then does the
     * matching, and exact-match peers take precedence over a wildcard. */
    memcpy(config.csi_config.filter_mac, g_tx_macs[0], 6);
    config.csi_config.csi_filtered_cb = csi_filtered_cb;

    config.dec_config.wifi_radar_cb = wifi_radar_cb;

    ESP_ERROR_CHECK(esp_radar_init(&config));
}

/* Configure the BOOT button as a recalibrate trigger. */
static void button_init(void)
{
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << BOOT_BUTTON_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&cfg));
}

/* True once per press, on the falling edge. Called from the 100 ms main loop, which
 * is slow enough to debounce on its own. */
static bool button_pressed(void)
{
    static bool was_down;
    bool is_down = (gpio_get_level(BOOT_BUTTON_GPIO) == 0);
    bool edge = is_down && !was_down;

    was_down = is_down;
    return edge;
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    g_links_mutex = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(g_links_mutex ? ESP_OK : ESP_ERR_NO_MEM);

    /* Seed each link from its MAC, with sensitivities at the upstream defaults. */
    for (size_t i = 0; i < LINK_COUNT; i++) {
        memcpy(g_links[i].mac, g_tx_macs[i], 6);
        g_links[i].wander_sensitivity = 0.15f;
        g_links[i].jitter_sensitivity = 0.20f;
    }

    bool have_calibration = nvs_load_links();

    ESP_LOGI(TAG, "================ CSI RECV SLAVE ================");
    ESP_LOGI(TAG, "channel: %d, links: %u, report: %d Hz",
             CONFIG_WIFI_CHANNEL, (unsigned)LINK_COUNT, 1000 / REPORT_PERIOD_MS);
    for (size_t i = 0; i < LINK_COUNT; i++) {
        ESP_LOGI(TAG, "  link %u: " MACSTR " wander_th=%.6f jitter_th=%.6f%s",
                 (unsigned)i, MAC2STR(g_links[i].mac),
                 g_links[i].wander_threshold, g_links[i].jitter_threshold,
                 g_links[i].calibrated ? "" : "  (NOT CALIBRATED)");
    }
    ESP_LOGI(TAG, "press the BOOT button at any time to recalibrate (%d s, empty room)",
             CALIB_SECONDS);

    button_init();
    radar_init();
    ESP_ERROR_CHECK(esp_radar_start());

    xTaskCreate(report_task, "presence_report", 4096, NULL, 5, NULL);

    /* No saved thresholds means nothing can be detected yet, so calibrate once now
     * rather than reporting a permanent "clear". */
    if (!have_calibration) {
        ESP_LOGW(TAG, "no saved calibration");
        calibration_begin();
    }

    while (1) {
        vTaskDelay(pdMS_TO_TICKS(100));

        if (g_calibrating &&
                (esp_timer_get_time() - g_calib_start_us) >= (int64_t)CALIB_SECONDS * 1000000) {
            calibration_finish();
        } else if (!g_calibrating && button_pressed()) {
            calibration_begin();
        }
    }
}
