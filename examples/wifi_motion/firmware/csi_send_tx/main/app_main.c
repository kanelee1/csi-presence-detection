/*
 * SPDX-FileCopyrightText: 2025-2026 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */
/* Get Start Example

   This example code is in the Public Domain (or CC0 licensed, at your option.)

   Unless required by applicable law or agreed to in writing, this
   software is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
   CONDITIONS OF ANY KIND, either express or implied.
*/

/*
 * csi_send_tx -- the transmitter half of the wifi_motion experiment.
 *
 * Broadcasts a 4-byte ESP-NOW packet 100 times a second on a fixed channel, at a
 * fixed PHY rate, from a per-board MAC. It never joins a network and never listens
 * for a reply; csi_recv_slave measures the CSI of these packets, runs esp-radar on
 * it, and reports a verdict per transmitter to the Raspberry Pi.
 *
 * The channel and bandwidth below MUST match csi_recv_slave/main/app_main.c --
 * change one only and the boards stop hearing each other with no error message.
 * The MAC no longer has to match: it is derived per board, and the receiver lists
 * both in its own table.
 *
 * Background, output format, chip-family notes and troubleshooting:
 *   wifi_motion/docs/FIRMWARE_NOTES.md
 */

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>

#include "nvs_flash.h"

#include "esp_mac.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_netif.h"
#include "esp_now.h"

#define CONFIG_LESS_INTERFERENCE_CHANNEL   11

#if CONFIG_IDF_TARGET_ESP32C5 || CONFIG_IDF_TARGET_ESP32C61 || (CONFIG_IDF_TARGET_ESP32C6 && ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 4, 0))
#define CONFIG_WIFI_BAND_MODE   WIFI_BAND_MODE_2G_ONLY
#define CONFIG_WIFI_2G_BANDWIDTHS           WIFI_BW_HT40
#define CONFIG_WIFI_5G_BANDWIDTHS           WIFI_BW_HT40
#define CONFIG_WIFI_2G_PROTOCOL             WIFI_PROTOCOL_11N
#define CONFIG_WIFI_5G_PROTOCOL             WIFI_PROTOCOL_11N
#else
#define CONFIG_WIFI_BANDWIDTH           WIFI_BW_HT40
#endif

#define CONFIG_ESP_NOW_PHYMODE           WIFI_PHY_MODE_HT40
#define CONFIG_ESP_NOW_RATE             WIFI_PHY_RATE_MCS0_LGI

/* Keep at upstream's 100 Hz. esp-radar's decoder sizes its window from
   csi_recv_interval (10 ms by default), and below ~33 Hz every window is discarded
   as too small, so the receiver produces no verdicts at all. If this has to drop to
   50 Hz, set csi_config.csi_recv_interval = 20 in csi_recv_slave to match. */
#define CONFIG_SEND_FREQUENCY               100

/* IDF 6.0 renamed this enum. Alias it so the same source builds on 5.x and 6.x. */
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(6, 0, 0)
#define ESP_IF_WIFI_STA ESP_MAC_WIFI_STA
#endif

/* This board's own MAC. The last two bytes are replaced at boot with the last two
   of the factory MAC, so one binary gives every transmitter a distinct identity --
   which is what lets csi_recv_slave register a separate esp-radar peer per board
   and attribute each result to the link it arrived on. The board logs the finished
   MAC at boot; copy that into g_tx_macs[] in csi_recv_slave.

   Consequence: this board is no longer visible to csi_recv_rx, the raw-CSI
   diagnostic build, which still filters on the fixed 1a:00:00:00:00:00. */
static uint8_t CONFIG_CSI_SEND_MAC[] = {0x1a, 0x00, 0x00, 0x00, 0x00, 0x00};

static const char *TAG = "csi_send";

/**
 * @brief Bring the radio up as a bare transmitter: STA mode, no AP, no IP stack,
 *        pinned to a known channel and bandwidth, with our recognisable MAC.
 *        Power save is disabled so the send timing stays even.
 */
static void wifi_init()
{
    /* Personalise the MAC first, before esp_wifi_set_mac() below reads it. This is
       an efuse read, so it keeps returning the factory value afterwards -- it is not
       reading back whatever we just set. */
    uint8_t factory_mac[6];
    ESP_ERROR_CHECK(esp_read_mac(factory_mac, ESP_MAC_WIFI_STA));
    CONFIG_CSI_SEND_MAC[4] = factory_mac[4];
    CONFIG_CSI_SEND_MAC[5] = factory_mac[5];

    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_init());

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));

#if CONFIG_IDF_TARGET_ESP32C5
    /* Newer chips: start the radio first, then configure it per band. */
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_set_band_mode(CONFIG_WIFI_BAND_MODE);
    wifi_protocols_t protocols = {
        .ghz_2g = CONFIG_WIFI_2G_PROTOCOL,
        .ghz_5g = CONFIG_WIFI_5G_PROTOCOL
    };
    ESP_ERROR_CHECK(esp_wifi_set_protocols(ESP_IF_WIFI_STA, &protocols));
    wifi_bandwidths_t bandwidth = {
        .ghz_2g = CONFIG_WIFI_2G_BANDWIDTHS,
        .ghz_5g = CONFIG_WIFI_5G_BANDWIDTHS
    };
    ESP_ERROR_CHECK(esp_wifi_set_bandwidths(ESP_IF_WIFI_STA, &bandwidth));
#elif (CONFIG_IDF_TARGET_ESP32C6 && ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 4, 0)) || CONFIG_IDF_TARGET_ESP32C61
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_set_band_mode(CONFIG_WIFI_BAND_MODE);
    wifi_protocols_t protocols = {
        .ghz_2g = CONFIG_WIFI_2G_PROTOCOL,
    };
    ESP_ERROR_CHECK(esp_wifi_set_protocols(ESP_IF_WIFI_STA, &protocols));
    wifi_bandwidths_t bandwidth = {
        .ghz_2g = CONFIG_WIFI_2G_BANDWIDTHS,
    };
    ESP_ERROR_CHECK(esp_wifi_set_bandwidths(ESP_IF_WIFI_STA, &bandwidth));
#else
    /* XIAO ESP32S3 path. Older API: bandwidth BEFORE start -- the reverse order
       silently fails on these chips. */
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(ESP_IF_WIFI_STA, CONFIG_WIFI_BANDWIDTH));
    ESP_ERROR_CHECK(esp_wifi_start());

#endif

    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));

    /* Pin the channel. HT40 needs a secondary half, and channel 11 is at the top
       of the band, so it can only go BELOW. */
#if CONFIG_IDF_TARGET_ESP32C5
    if ((CONFIG_WIFI_BAND_MODE == WIFI_BAND_MODE_2G_ONLY && CONFIG_WIFI_2G_BANDWIDTHS == WIFI_BW_HT20)
            || (CONFIG_WIFI_BAND_MODE == WIFI_BAND_MODE_5G_ONLY && CONFIG_WIFI_5G_BANDWIDTHS == WIFI_BW_HT20)) {
        ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_LESS_INTERFERENCE_CHANNEL, WIFI_SECOND_CHAN_NONE));
    } else {
        ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_LESS_INTERFERENCE_CHANNEL, WIFI_SECOND_CHAN_BELOW));
    }
#elif (CONFIG_IDF_TARGET_ESP32C6 && ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 4, 0)) || CONFIG_IDF_TARGET_ESP32C61
    if (CONFIG_WIFI_BAND_MODE == WIFI_BAND_MODE_2G_ONLY && CONFIG_WIFI_2G_BANDWIDTHS == WIFI_BW_HT20) {
        ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_LESS_INTERFERENCE_CHANNEL, WIFI_SECOND_CHAN_NONE));
    } else {
        ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_LESS_INTERFERENCE_CHANNEL, WIFI_SECOND_CHAN_BELOW));
    }
#else
    if (CONFIG_WIFI_BANDWIDTH == WIFI_BW_HT20) {
        ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_LESS_INTERFERENCE_CHANNEL, WIFI_SECOND_CHAN_NONE));
    } else {
        ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_LESS_INTERFERENCE_CHANNEL, WIFI_SECOND_CHAN_BELOW));
    }
#endif

    ESP_ERROR_CHECK(esp_wifi_set_mac(WIFI_IF_STA, CONFIG_CSI_SEND_MAC));
}

/**
 * @brief Start ESP-NOW, register the peer we transmit to, and pin the PHY rate
 *        for it.
 *
 * Pinning the rate is what keeps every frame's CSI comparable: an adaptive rate
 * would change which training fields each packet carries, and so how many
 * subcarriers the receiver reports.
 *
 * @param peer  Who we send to, by value; the driver copies what it needs.
 */
static void wifi_esp_now_init(esp_now_peer_info_t peer)
{
    ESP_ERROR_CHECK(esp_now_init());

    /* Only used for encrypted peers, so inert here. Not a secret. */
    ESP_ERROR_CHECK(esp_now_set_pmk((uint8_t *)"pmk1234567890123"));

    ESP_ERROR_CHECK(esp_now_add_peer(&peer));

    esp_now_rate_config_t rate_config = {
        .phymode = CONFIG_ESP_NOW_PHYMODE,
        .rate = CONFIG_ESP_NOW_RATE,
        .ersu = false,
        .dcm = false
    };
    ESP_ERROR_CHECK(esp_now_set_peer_rate_config(peer.peer_addr, &rate_config));
}

/**
 * @brief Entry point: init NVS, Wi-Fi and ESP-NOW, then broadcast an
 *        incrementing counter forever at CONFIG_SEND_FREQUENCY Hz.
 *
 * The payload contents do not affect CSI (that comes from the packet preamble),
 * but the receiver copies the counter into the CSV `id` column so the Pi can spot
 * dropped packets as gaps in the sequence.
 */
void app_main()
{
    /* The Wi-Fi driver keeps RF calibration data in NVS, so it must work before
       esp_wifi_init(). Both error codes mean "wipe it and start over". */
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    wifi_init();

    /* Broadcast peer: no ACKs and no retransmissions, so packet timing stays
       even, and any RX board works with an unmodified TX binary. */
    esp_now_peer_info_t peer = {
        .channel   = CONFIG_LESS_INTERFERENCE_CHANNEL,
        .ifidx     = WIFI_IF_STA,
        .encrypt   = false,
        .peer_addr = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff},
    };
    wifi_esp_now_init(peer);

    /* Worth checking after a flash: a channel or MAC mismatch makes the receiver
       print nothing, with no other clue. */
    ESP_LOGI(TAG, "================ CSI SEND ================");
    ESP_LOGI(TAG, "wifi_channel: %d, send_frequency: %d, mac: " MACSTR,
             CONFIG_LESS_INTERFERENCE_CHANNEL, CONFIG_SEND_FREQUENCY, MAC2STR(CONFIG_CSI_SEND_MAC));

    for (uint32_t count = 0; ; ++count) {
        esp_err_t ret = esp_now_send(peer.peer_addr, (const uint8_t *)&count, sizeof(count));
        if (ret != ESP_OK) {
            /* Usually ESP_ERR_ESPNOW_NO_MEM: the transmit queue is full because
               the channel is busy. A constant stream of these means congestion --
               change the channel on BOTH boards. */
            ESP_LOGW(TAG, "free_heap: %ld <%s> ESP-NOW send error", esp_get_free_heap_size(), esp_err_to_name(ret));
        }

        /* Coarse pacing: the delay ignores how long the send took, so the real
           rate drifts slightly under 20 Hz. Harmless -- the Pi times frames by
           the receiver's local_timestamp, not by assuming even spacing. */
        usleep(1000 * 1000 / CONFIG_SEND_FREQUENCY);
    }
}
