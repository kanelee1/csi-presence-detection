# Firmware notes — `csi_send_tx`, `csi_recv_rx` and `csi_recv_slave`

Background reading for the firmware projects under `wifi_motion/firmware/`. Everything here used to
live as long comment blocks inside the `main/app_main.c` files; it was moved out so the source stays
readable. The code now carries only brief function-level comments and short warnings that point back
here.

Sections 1–10 cover the transmitter and the raw-CSI receiver (`csi_recv_rx`). [§11](#11-the-on-device-detector-csi_recv_slave)
covers `csi_recv_slave`, the on-device detector that is the actual pipeline — everything learned from
running it on hardware lives there.

- Plan and overall design: [`PLAN.md`](PLAN.md)
- Task checklist and current status: [`../TASKS.md`](../TASKS.md)

Target hardware for both projects is the **Seeed XIAO ESP32S3**. The `#if` blocks in the source
also keep the code building for the other ESP32 chips the upstream example supports, which the CI
build matrix requires.

---

## 1. What CSI is, and why it detects people

A Wi-Fi packet does not arrive as a single clean copy. It reflects off walls, furniture, floors and
people, so many delayed copies land on the receiving antenna at once and add together. Before the
radio can decode anything it has to measure how the air distorted the signal, and it does that
using a known pattern at the front of every packet — the **training field** (LLTF for legacy
802.11a/g, HT-LTF for 802.11n).

802.11n splits the channel into many narrow **subcarriers** — think of one radio channel as a comb
of ~57 (HT20) or ~114+ (HT40) closely spaced tones. The radio measures amplitude and phase for each
tone *separately*. That vector of per-tone measurements is the **Channel State Information**: a
high-resolution fingerprint of everything the radio waves touched on the way over.

A human body is mostly water, which absorbs and reflects 2.4 GHz radio well. Move through the room
and the fingerprint changes; sit perfectly still and it barely changes at all (a known limitation of
the technique, not a bug in this code). So, holding everything else constant:

> "how much is the fingerprint wobbling?" ≈ "is somebody moving in here?"

## 2. Where the two firmwares sit in the system

```
    [TX board 1]  -+  ESP-NOW broadcast, 20 packets/sec each
    csi_send_tx    |
                   +---- radio ---->  [RX board]  -- USB CDC -->  [Raspberry Pi]
    [TX board 2]  -+                  csi_recv_rx                 wifi_motion/pi/
    csi_send_tx                       measures CSI,               decides "person
                                      prints one CSV              present? where?"
                                      line per packet
```

**`csi_send_tx` does very little, on purpose.** It is a radio metronome: once every 50 ms it shouts
a tiny Wi-Fi packet into the room and goes back to sleep. It never joins a network, never listens
for a reply, and never learns anything about the room.

**`csi_recv_rx` is a sensor and a printer, nothing more.** It listens to the air and prints one line
of CSV per packet heard from one of our transmitters. It makes no decisions about presence, motion
or location — all of that happens in Python on the Pi.

Two or more transmitters are used because a single TX→RX path only sees movement that happens to
cross that one line through the room. Two paths crossing at an angle give a crude sense of *where*
the movement is, not just that it happened.

### The three things the transmitter must get right

1. **Send on a fixed, known channel** (11) so the receiver is listening in the right place. Radios
   cannot hear channels they are not tuned to.
2. **Send at a fixed, known PHY rate and bandwidth** (MCS0, HT40) so every packet produces the
   *same shape* of CSI measurement. Change the rate and the receiver suddenly gets a different
   number of subcarriers, which breaks the analysis downstream.
3. **Use a recognisable source MAC**, so the receiver can tell our traffic apart from the
   neighbours' Wi-Fi and tell one TX board from another.

---

## 3. Configuration constants — the two files are coupled

Both `app_main.c` files hardcode the same constants as plain `#define`s rather than menuconfig
options, matching the upstream example. **They must agree between the two files.** Change one and
the boards stop hearing each other with no error message on either side.

| Constant | Value | Notes |
|---|---|---|
| `CONFIG_LESS_INTERFERENCE_CHANNEL` | 11 | 1, 6 and 11 are the three non-overlapping 2.4 GHz channels, so 11 is a decent quiet corner. If the room's own Wi-Fi uses 11 you will see interference and `ESP_ERR_ESPNOW_NO_MEM` — pick another channel *in both files*. |
| `CONFIG_WIFI_BANDWIDTH` | `WIFI_BW_HT40` | HT40 = a 40 MHz channel (two 20 MHz channels bonded). Wider channel → more subcarriers → more detail per fingerprint. |
| `CONFIG_ESP_NOW_PHYMODE` | `WIFI_PHY_MODE_HT40` | Matches the bandwidth above. |
| `CONFIG_ESP_NOW_RATE` | `WIFI_PHY_RATE_MCS0_LGI` | The slowest, most robust 802.11n rate (Long Guard Interval). See below. |
| `CONFIG_SEND_FREQUENCY` | 100 (TX only) | Upstream's value. Below ~33 Hz `esp-radar` discards every detection window and produces no verdicts at all — see [§7](#why-100-hz--and-why-20-hz-was-tried-and-abandoned). |
| `CONFIG_FORCE_GAIN` | 0 (RX only) | See [§6](#6-gain-compensation-rx). |

**Why the slowest rate?** Slow is good here. A robust rate decodes reliably at long range, and the
payload is 4 bytes, so throughput is irrelevant. The rate also decides which training fields
(LLTF / HT-LTF) the packet carries, and therefore how many CSI subcarriers the receiver can
measure.

`WIFI_PHY_MODE_*` / `WIFI_PHY_RATE_*` fields `ersu` and `dcm` are 802.11ax (Wi-Fi 6) features this
project does not use, and are left `false`.

### The MAC address

```c
static const uint8_t CONFIG_CSI_SEND_MAC[] = {0x1a, 0x00, 0x00, 0x00, 0x00, 0x00};
```

A MAC address is the 6-byte hardware name of a network interface. Every board ships with a unique
one burned in, but the Wi-Fi driver lets you override it at runtime — which both boards do, so our
traffic is trivially recognisable. `0x1a` as the first byte is deliberate: bit 1 of the first byte
marks a *locally administered* address, i.e. one made up rather than assigned to a manufacturer, so
we are not impersonating a real vendor.

The same array is used for three different things, which is confusing until it is written down:

1. **TX: this board's own MAC** — every packet it sends carries this as its source address.
2. **RX: a filter** — `wifi_csi_rx_cb()` compares the sender MAC of every received packet against
   it and ignores everything else. Without this we would print CSI for every neighbouring router
   and phone on channel 11.
3. **RX: this board's own MAC** — set at the end of `wifi_init()`. Inherited from the upstream
   example and not really needed (this board only listens), but harmless, and it keeps the two
   files symmetric.

**Planned change (TASKS.md phase 2a/2b), not implemented yet.** Today every TX board claims the
*same* MAC, so the receiver cannot tell them apart — with more than one transmitter they are
indistinguishable. The fix is for each board to derive `1a:00:00:00:XX:YY` from its own factory MAC,
and for the receiver's `memcmp` to be relaxed from 6 bytes to the 4-byte `1a:00:00:00` prefix so all
TX boards pass the filter while staying distinguishable in the `mac` CSV column.

### ESP-NOW

ESP-NOW is a stripped-down Espressif protocol that sends short packets directly from one ESP32 to
another with no access point, no association handshake and no IP stack — a walkie-talkie rather than
a phone call. That is ideal here: a steady drum-beat of packets with the smallest amount of protocol
machinery that could introduce timing jitter or retries.

The peer address is `ff:ff:ff:ff:ff:ff`, the broadcast address, meaning "everyone on this channel".
Broadcast rather than unicast for two reasons:

- The transmitter does not need to know the receiver's MAC, so any RX board works with an
  unmodified TX binary.
- Broadcast frames are not acknowledged and never retransmitted, so packet timing stays even. A
  retried unicast frame would arrive late and bunch up the CSI samples.

`encrypt = false` because there is nothing secret in a 4-byte counter, and encryption is not
supported for broadcast peers anyway. The PMK (Primary Master Key,
`esp_now_set_pmk("pmk1234567890123")`) is only used to encrypt peer keys, so with an unencrypted
peer the value is inert — **it is not a secret**, it is set only because the API expects one.

The receiver also initialises ESP-NOW even though it never transmits. Registering the broadcast peer
with an explicit rate config puts its radio into the same PHY state as the transmitters; keeping the
two sides symmetric is the simplest way to guarantee they agree about bandwidth and rate.

**Pinning the peer rate** (`esp_now_set_peer_rate_config`) is the single most important call on the
TX side. Wi-Fi normally adapts its rate to conditions — faster when the link is good, slower when
poor. That would be a disaster here: the rate determines which training fields a packet carries, so
an adaptive rate would silently change the number of CSI subcarriers mid-capture and the Pi's
analysis would see a phantom step change. Pinning keeps every frame comparable to every other frame.

---

## 4. Chip-family forks

The single largest source of `#if` complexity in both files. See also the repo-wide table in
`CLAUDE.md`.

### Fork 1 — how you configure the radio, and *when*

Espressif changed the Wi-Fi configuration API for the newer chips (C5, C61, and C6 on IDF 5.4+).
Those chips describe protocol and bandwidth *per frequency band* (2.4 GHz vs 5 GHz) and must be
configured **after** `esp_wifi_start()`. The older chips — including the ESP32-S3 on the XIAO — use a
single `esp_wifi_set_bandwidth()` call **before** `esp_wifi_start()`.

That start-ordering inversion is real and load-bearing. On the S3, setting the bandwidth after
starting the radio silently fails.

### Fork 2 — pinning the channel

An HT40 (40 MHz) channel is a primary 20 MHz channel plus a secondary one immediately above or
below it. Channel 11 sits at the top of the 2.4 GHz band, so the secondary half can only go
**below** — hence `WIFI_SECOND_CHAN_BELOW`. At HT20 there is no secondary half at all, hence
`WIFI_SECOND_CHAN_NONE`.

All three `#if` branches implement the same logic; they differ only in which bandwidth macro exists
on that chip. The XIAO takes the `#else` branch and resolves to channel 11 + `SECOND_CHAN_BELOW`.

### Fork 3 — the CSI config struct

`wifi_csi_config_t` has completely different field names per chip family, which is why
`wifi_csi_init()` has three versions of it. What they have in common: they decide *which* parts of
the packet preamble get measured, and therefore how many numbers end up in `info->buf`.

The ESP32/S2/S3/C3 fields the XIAO uses:

| Field | Meaning |
|---|---|
| `lltf_en` | Capture the Legacy Long Training Field — present in every 802.11 packet, the oldest and most universal part of the preamble. |
| `htltf_en` | Capture the 802.11n High Throughput LTF — wider and more detailed, and the main source of our data. |
| `stbc_htltf2_en` | Capture the second HT-LTF used by space-time block coding, when present. |
| `ltf_merge_en` | Combine the LLTF and HT-LTF measurements into one consistent set rather than reporting them separately. |
| `channel_filter_en` | Apply the hardware's channel filter; smooths the edge subcarriers, which are noisy anyway. |
| `manu_scale` / `shift` | Manual scaling of the raw values. Left off, because the gain compensation in the callback handles scaling in software where we can see and change it. |

Enabling all three LTFs is why `info->len` is not a fixed number: the buffer contains whichever of
them the incoming frame actually carried.

### Fork 4 — IDF version aliases

`ESP_IF_WIFI_STA` was renamed `ESP_MAC_WIFI_STA` in IDF 6.0. Both files alias it so one source
builds on 5.x and 6.x.

### `CSI_FORCE_LLTF` (C5 / C61 only)

Captures the legacy (802.11a/g) LLTF instead of the HT training fields. This changes the CSI buffer
from 8-bit samples to 12-bit-in-16-bit samples, which is why there are two different unpacking loops
at the end of `wifi_csi_rx_cb()`. **The two loops are not interchangeable** — picking the wrong one
produces plausible-looking nonsense rather than an error. Not used on the S3.

---

## 5. The receive callback and its constraints

`wifi_csi_rx_cb()` is called by the Wi-Fi driver from inside its own time-critical task, roughly 20
times per second per transmitter. Everything it does must be fast and non-blocking. It:

1. rejects malformed callbacks and packets from anyone but our transmitters,
2. corrects for the receiver's automatic gain so amplitudes stay comparable over time,
3. digs the transmitter's sequence counter out of the packet payload,
4. prints one CSV line: metadata columns, then the raw CSI array.

The `wifi_csi_info_t *info` fields that matter:

| Field | Meaning |
|---|---|
| `info->mac` | MAC of whoever *sent* the packet — what the filter tests. |
| `info->rx_ctrl` | Reception metadata: RSSI, rate, channel, noise floor, hardware timestamp, … |
| `info->buf` | The raw CSI bytes — the actual fingerprint. |
| `info->len` | How many bytes are in that buffer. |
| `info->payload` | The received frame body, from which the transmitter's counter is read. |

**`info->buf` layout.** An array of signed 8-bit values laid out as

```
[imag0, real0, imag1, real1, imag2, real2, ...]
```

one complex number per subcarrier, **imaginary part first**. Two bytes per subcarrier, so `len`
bytes means `len / 2` subcarriers. The Pi turns each pair into an amplitude with
`sqrt(real² + imag²)`; the sequence of amplitudes across subcarriers is the fingerprint. Depending
on rate and channel width the buffer concatenates LLTF, HT-LTF and STBC-HT-LTF blocks — not all
three are always present, which is why nothing in the code assumes a fixed length.

**The sequence counter.** `rx_id = *(uint32_t *)(info->payload + 15)` recovers the counter the
transmitter put in its packet. It sits at a fixed offset inside the frame body: the ESP-NOW headers
(action-frame category + OUI + the vendor-specific element header, type and version) occupy the
first 15 bytes, and the user payload begins right after. It is printed as the `id` column and is the
only way the Pi can tell a dropped packet from a slow one — gaps in the sequence mean loss.

The transmitter's `count` is a `uint32_t` and wraps to 0 after ~1.4 years at 100 Hz; gap detection on
the Pi has to tolerate that wrap.

### Two rules, learned the hard way

- **No `ESP_LOGx` at INFO level inside the callback.** `ESP_LOGx` and `ets_printf` take different
  paths to the console and interleave mid-line, producing garbage rows the Pi has to throw away.
  Upstream `csi_recv` has exactly this bug at `main/app_main.c:167`; the gain log in our copy is
  deliberately kept at `ESP_LOGD`. The `ESP_LOGW` on a null `info` is fine — it only fires in a
  broken state, not per packet.
- **Printing straight from the callback means the Wi-Fi task blocks on USB writes.** If nothing is
  draining the port the board can appear to freeze. Start the Pi-side capture script *before*
  expecting output. The permanent fix (a queue plus a separate printing task) is noted in TASKS.md
  and is only worth doing if this becomes a real problem.

`ets_printf` is a minimal `printf` baked into the chip's ROM. Unlike `ESP_LOGx` it is unbuffered and
untagged, and safe to call from a driver callback.

### Why the filter reads the way it does

```c
if (memcmp(info->mac, CONFIG_CSI_SEND_MAC, 6)) {
    return;
}
```

`memcmp()` returns 0 when the two buffers are identical, so `if (memcmp(...))` reads as "if this
packet is **not** from our transmitter, ignore it".

### Promiscuous mode

Normally a Wi-Fi chip discards any frame not addressed to it. `esp_wifi_set_promiscuous(true)` tells
it to hand everything up instead. The receiver needs this because our transmitters broadcast rather
than talking to it specifically, and because CSI is only reported for frames the radio actually
processes.

### `ESP_ERROR_CHECK`

An ESP-IDF macro: if the call inside it returns anything other than `ESP_OK`, it prints the error and
reboots the chip. A loud assert, used throughout both files because none of these setup failures are
recoverable.

---

## 6. Gain compensation (RX)

Compiled in when `CONFIG_GAIN_CONTROL` is set, which covers S3, C3, C5, C6 and C61 — so this block
**is live on the XIAO**. It uses the registry component `esp_csi_gain_ctrl`.

**The problem.** The radio has automatic gain control (AGC) — an amplifier that turns itself up for
weak signals and down for strong ones, exactly like a camera's auto-exposure. Great for decoding
packets, terrible for our purposes: if the AGC steps its gain mid-recording, every CSI amplitude
jumps at once and the Pi sees a large sudden change that looks just like a person walking past.

**The fix.** Read the gain the radio actually used for this frame and scale the CSI values by the
inverse, so the numbers stay on a consistent scale. Two gains are involved: **AGC gain** (the analog
amplifier) and **FFT gain** (digital scaling applied during the radio's Fourier transform).

**The schedule.**

| Frames | What happens |
|---|---|
| 0–99 | Record the gains being used, learning what "normal" looks like in this room. |
| 100 | Snapshot that as the baseline. If `CONFIG_FORCE_GAIN` were 1, also freeze the hardware at those values. |
| every frame | Compute `compensate_gain` relative to the baseline and apply it to every CSI byte before printing. |

So the first ~1 second of a capture (100 frames at 100 Hz) is warm-up. **Do not start a calibration
recording in that window** — this is one of the reasons `csi_recv_slave` arms a lead-in countdown
instead of training immediately on boot (see [§11](#11-the-on-device-detector-csi_recv_slave)).

`compensate_gain` is a plain multiplier; 1.0 means unchanged. What reaches the Pi is already
gain-corrected.

**`CONFIG_FORCE_GAIN`** — 0 means compensate mathematically only; 1 means additionally *freeze* the
radio's gain at the measured baseline. Freezing gives the most directly comparable raw numbers, but a
frozen gain cannot adapt, so a strong nearby signal can saturate the receiver. Left at 0.

---

## 7. The output format is the interface

Everything downstream — `wifi_motion/pi/` and the debugging fallback
`examples/get-started/tools/csi_viewer.html` — parses the CSV that `wifi_csi_rx_cb()` prints. **Treat
that line format as a public API.** Adding, removing or reordering a column here without updating
the parsers breaks the whole pipeline silently.

On the ESP32-S3 the line has **25 comma-separated columns**, the last of which is a quoted `"[...]"`
array of raw CSI bytes. The header row is printed once, before the first data row.

| # | Column | Meaning |
|---|---|---|
| 0 | `type` | Always the literal `CSI_DATA` — a row marker, so a parser can skip boot logs and stray text. |
| 1 | `id` | The transmitter's counter. Gaps mean packet loss. |
| 2 | `mac` | Sender MAC — which TX board this row came from. |
| 3 | `rssi` | Received signal strength, dBm (negative). |
| 4 | `rate` | PHY rate index the frame was sent at. |
| 5 | `sig_mode` | 0 = legacy 11b/g, 1 = 802.11n (HT). |
| 6 | `mcs` | Modulation/coding index. |
| 7 | `bandwidth` | Printed from `rx_ctrl->cwb`: 0 = 20 MHz, 1 = 40 MHz. |
| 8–13 | `smoothing`, `not_sounding`, `aggregation`, `stbc`, `fec_coding`, `sgi` | 802.11 PHY header flags (`sgi` = short guard interval). Rarely useful here, kept so the format matches the upstream tools. |
| 14 | `noise_floor` | Background noise level, dBm. |
| 15 | `ampdu_cnt` | Aggregation counter. |
| 16 | `channel` | Primary channel — should always read 11. |
| 17 | `secondary_channel` | Which side the HT40 second half is on. |
| 18 | `local_timestamp` | **The receiver's own microsecond clock.** Use this for all timing, never the Pi's arrival time: it is jitter-free, and because every link is measured by this one board they share a clock, so no board-to-board time sync is needed. |
| 19 | `ant` | Which antenna received it. |
| 20 | `sig_len` | Frame length in bytes. |
| 21 | `rx_format` | Filled with `sig_mode` again, because this chip family has no `cur_bb_format` field. Duplicated on purpose so the column count matches upstream. |
| 22 | `len` | Number of bytes in the CSI array. The Pi validates that the array holds this many entries and drops the row if not. |
| 23 | `first_word` | 1 = the first 4 bytes of the CSI array are garbage (a known hardware quirk) and should be discarded by the analysis. |
| 24 | `data` | The CSI itself, as a quoted `"[a,b,c,…]"` list. |

The newer chips (C5, C6, C61) emit a **15-column** format instead — they report
`noise_floor,fft_gain,agc_gain` and a `cur_bb_format` field, and do not expose the older per-frame
802.11n details. The columns are **not** a subset of the 25-column layout; a host parser has to
handle both.

In the array-printing loops, the first element is printed separately (`"[a` then `,b` `,c` … then
`]"`) purely so the commas land in the right places without a trailing comma.

### Why 100 Hz — and why 20 Hz was tried and abandoned

The rate was briefly dropped to 20 Hz on a bandwidth argument, then put back. Both halves are worth
recording, because the bandwidth limit is real but applies to a path we no longer use.

**The bandwidth argument, which is still true for the raw CSV path.** At HT40/MCS0 the CSI array is a
few hundred bytes, so each line is over a kilobyte of ASCII:

- 100 Hz × 2 TX = 200 packets/s ≈ **260 KB/s** → drops bytes.
- 20 Hz × 2 TX = 40 packets/s ≈ **52 KB/s** → comfortable.

That still holds for `csi_recv_rx`, the diagnostic build. **If you reflash the receiver with
`csi_recv_rx` while two transmitters are running at 100 Hz, expect dropped bytes** — power one
transmitter down, or accept the loss.

**Why it does not apply to `csi_recv_slave`.** That build sends two floats and two booleans per link
at 10 Hz, roughly 2.5 KB/s, about 100× under the old load. Serial bandwidth stopped being a
constraint the moment detection moved on-device.

**Why 20 Hz actually breaks detection.** `esp-radar` treats `csi_recv_interval` (default 10 ms) as a
*declared* rate, not a decimator — nothing throttles incoming frames, and the value only sizes the
detection window (`esp_radar.c`, `esp_radar_start`):

```
handle_window = (csi_handle_time / csi_recv_interval) * 2 = (200 / 10) * 2 = 40
```

A window is released to the detector when `spent_time >= csi_handle_time * 2` (400 ms) or
`window >= handle_window / 2` (20 frames) — but is then **discarded** if `window < handle_window / 3`
(13 frames). At 20 Hz, 400 ms of data is 8 frames. 8 < 13, so every window is thrown away and the
radar callback never fires: `wander` and `jitter` stay at 0.0 forever and calibration collects
nothing. The floor is ~33 Hz to clear the size check at all, ~50 Hz to hit the clean path.

Separately, `strict_ts_limit` is `csi_handle_time / 2` = 100 ms, so at 20 Hz a *single* dropped frame
opens a 100 ms gap that clears the window outright.

**If the rate ever has to come down**, `csi_recv_interval` must come up to match — 50 Hz pairs with
`csi_config.csi_recv_interval = 20`. Changing one without the other reproduces the failure above.

**TX pacing** (`usleep(1000 * 1000 / CONFIG_SEND_FREQUENCY)`) is deliberately simple rather than
accurate: the delay does not subtract the time `esp_now_send()` took, so the real rate is a hair
under 100 Hz and drifts slightly. That is fine — nothing assumes perfectly even spacing.

---

## 8. Program lifecycle

`app_main()` is not `main()` from a desktop program: ESP-IDF calls it once, after the RTOS has
booted, as one FreeRTOS task among several (Wi-Fi driver tasks, the idle task, and so on).

- **TX** loops forever at the bottom of `app_main()` — the transmit loop never returns.
- **RX** has no loop. It sets everything up and returns, which is fine: the task it ran in is
  cleaned up while the Wi-Fi driver's tasks keep running. From then on the program is entirely
  event-driven, and all the work happens inside `wifi_csi_rx_cb()`.

Both call `nvs_flash_init()` first. NVS is a small key/value store in flash; the Wi-Fi driver keeps
RF calibration data there, so it must work before `esp_wifi_init()`. The two error codes handled
(`ESP_ERR_NVS_NO_FREE_PAGES`, `ESP_ERR_NVS_NEW_VERSION_FOUND`) mean the partition is full or was
written by a different NVS version; both are fixed by erasing and re-initialising. We store nothing
of our own, so wiping it costs nothing.

Neither board is a normal Wi-Fi client. `wifi_init()` never scans, never joins an access point and
never gets an IP address — it just wants a powered-on radio parked on a known channel, at a known
bandwidth, with a known MAC. The steps:

1. **event loop + netif** — infrastructure the Wi-Fi driver expects to exist. We subscribe to no
   events and run no IP stack, but the driver posts to the event loop internally and fails without
   it.
2. **`esp_wifi_init`** — allocate the driver. `WIFI_INIT_CONFIG_DEFAULT()` fills in sane buffer
   counts and task priorities; both files take the defaults wholesale.
3. **STA mode** — "station" (client) rather than access point. ESP-NOW and promiscuous capture both
   ride on a station interface.
4. **storage = RAM** — do not persist Wi-Fi settings to flash. Faster, and avoids stale config
   surviving a reflash.
5. **bandwidth + start** — order depends on the chip family; see [§4](#4-chip-family-forks).
6. **power save off** — `WIFI_PS_NONE` keeps the radio awake permanently. On TX, a sleeping radio
   would miss its send slots and make packet timing ragged, showing up as fake "movement" in the
   analysis. On RX, a dozing receiver would miss frames, and missing frames unevenly is worse for
   the analysis than a lower steady rate.
7. **lock the channel** — no channel hopping.
8. **override the MAC** — so the receiver can recognise our traffic.

The TX boot banner (`ESP_LOGI` of channel, send frequency and MAC) is worth reading over the serial
monitor after a flash: if the channel or MAC does not match what the receiver expects, the receiver
simply prints nothing and gives no other clue.

---

## 9. Errors you will actually see

| Symptom | Cause |
|---|---|
| `ESP_ERR_ESPNOW_NO_MEM` from `esp_now_send`, logged with `free_heap` | The driver's transmit queue is full because the channel is too busy. Occasional warnings are survivable; a constant stream means congestion — change `CONFIG_LESS_INTERFERENCE_CHANNEL` on **both** boards. `free_heap` is printed alongside so a slow memory leak would also be visible. |
| Receiver prints nothing at all | Channel or MAC mismatch between the two files, or the transmitters are not running. Neither side reports an error for this. |
| `element number is not equal` / `data is incomplete` from the host parser | The host cannot drain the serial port fast enough. Not a firmware bug. |
| Board appears to freeze | Nothing is draining the USB port; the Wi-Fi task is blocked on the write. Start the host-side reader. |
| Amplitudes jump for no reason in the first ~5 s of a capture | Gain-compensation warm-up ([§6](#6-gain-compensation-rx)). Discard it. |

## 10. Console note

The XIAO has no USB-UART bridge, so the receiver's console must be
`CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y` (see its `sdkconfig.defaults`), not the upstream
`CONFIG_ESP_CONSOLE_UART_CUSTOM`, which targets GPIO43/44 — the D6/D7 pads. Baud rate is meaningless
over USB CDC, even though the host tools all hardcode 921600.

---

## 11. The on-device detector (`csi_recv_slave`)

Verified on hardware 2026-08-13: two transmitters, one receiver, per-link presence and motion. This
section is what that cost to get working, since almost none of it is obvious from the API.

### Multi-peer wiring

Three pieces, all required together:

- `esp_radar_new_peer(mac, &handle)` once per transmitter, called after `esp_radar_init()` and
  **before** `esp_radar_start()` — start allocates ring buffers for every peer it finds.
- `dec_config.wifi_radar_cb_ex` instead of `wifi_radar_cb`. Only the `_ex` form carries the source
  MAC, and without it there is no way to tell two links apart.
- `csi_config.filter_mac` left at its broadcast default. Setting it selects a *single* transmitter,
  which is the opposite of what multiple links need.

`esp_radar_init()` always creates a default peer from `filter_mac`, so leaving it broadcast leaves a
**catch-all peer** registered. Consequences worth knowing:

- It cannot be removed — `esp_radar_del_peer()` explicitly refuses the default peer.
- Exact-match peers win over it (`esp_radar_select_peer`), so it never steals a real link's frames.
- It *does* absorb every other frame on the channel, running a full detection pipeline over ambient
  Wi-Fi. That is the source of the `Timestamp delta out of range` chatter in normal operation —
  irregular ambient arrivals, not a problem with your links.
- `wifi_radar_cb_ex` fires for it too, so the callback **must** drop MACs it does not recognise.

Registering peers is also what takes the component off its legacy path: `esp_radar_select_peer` keeps
the old single-MAC filtering behaviour while `peer_count == 1`.

**Debugging tip.** `First frame detected (peer=...)` names the peer. If that only ever prints
`ff:ff:ff:ff:ff:ff`, your MAC table does not match what the transmitters are sending — check each
board's boot line rather than guessing.

### Calibration: the lead-in, and why the thresholds go wrong without it

`esp_radar_train_stop_ex()` returns two thresholds, derived very differently:

| Threshold | Source | Behaviour |
|---|---|---|
| `wander_threshold` | `none_wander_sum / none_wander_count` | A **mean**. Well behaved. |
| `jitter_threshold` | `cal->static_wander` | A **running maximum**. Only ever increases. |

The ratchet is the problem. Any disturbance during training raises `jitter_threshold` permanently,
and calibration starting the instant you press the button means it records you walking out. Observed
results: 0.350 and then 0.091, against a link that actually sits at 0.004–0.012. With
`jitter_sensitivity` at 0.20 the motion test is `jitter * 0.20 > threshold`, so `moving` was
arithmetically unreachable and read 0 forever.

Hence the three-phase pass — `CALIB_IDLE` → `CALIB_LEADIN` → `CALIB_TRAINING`. The lead-in exits on
**two** conditions, not just a timer: the countdown finishing *and* `all_links_alive()`. A bare timer
still starts training into a dead link on a cold boot, where the first CSI frame does not arrive for
~600 ms and gain compensation does not baseline until ~1200 ms. Capped at `CALIB_LEADIN_MAX_SECONDS`
so one dead transmitter delays calibration rather than blocking it, and says so when it does.

After the lead-in, `moving` toggled correctly for the first time.

### `wander` is not restorable from NVS

The single most surprising limitation. `wander` is computed as the minimum distance from the current
waveform to up to 10 **reference waveforms recorded during training** (`csi_detection_compute_wander`).
Those references live in `peer->cal`, which is allocated *only* inside `esp_radar_train_start_ex()`
and is never persisted.

So on any boot that restores thresholds from NVS and skips calibration, `peer->cal` is `NULL`,
`csi_detection_compute_wander` is never reached, and **`wander` reads exactly 0.000000 forever**.
Presence silently degrades to jitter-only.

This failure is invisible from the outside: the boot banner prints valid thresholds with no warning,
both links report `alive:1`, `PRESENCE:` lines keep flowing at 10 Hz, and `present` still toggles.
The only symptom is a `wander` of exactly zero.

Practical consequences:

- Press **BOOT** after every reboot, or make calibration unconditional. There is no third option that
  keeps `wander`.
- Anything that resets the board triggers it — including a host opening the serial port, since
  DTR/RTS assertion on USB Serial/JTAG can reset the chip.
- `"t"` in the JSON is `esp_timer_get_time()` and restarts near zero on boot, so **`t` going
  backwards is a reliable reboot detector** for the host.

### Two more things to know

**`RADAR_WINDOW_LEN` is in radar updates, not packets.** The radar callback fires once per window
flush — `window_start_seq += window / 2`, so roughly every 10 frames, about 10 Hz at a 100 Hz
transmit rate. A 25-slot smoothing window is therefore ~2.5 s, not the ~1.25 s a per-packet reading
would suggest. It is set to 10 (~1 s).

**The `*_sensitivity` multipliers are named for what they do, not scaled for it.** The test is
`value * sensitivity > threshold`, i.e. it trips when `value > threshold / sensitivity`. So `0.20`
means "trigger at 5× the calibrated baseline", and a *larger* sensitivity **lowers** that bar and
makes the link *more* sensitive — the name reads the right way round, but the useful number is the
reciprocal, and 0.15/0.20 are multiples of 6.7×/5× hiding as fractions.

**Sensitivities are persisted, so editing the defaults is not enough.** They are seeded at
`app_main()` and then overwritten by `nvs_load_links()` from the stored blob, so a reflash keeps
using the old value. Changing the default needs `idf.py erase-flash`, which also clears the
thresholds — recalibrate afterwards.

**The thresholds are not in the `PRESENCE:` line**, so a host cannot tell how close a metric came to
tripping — only whether it did. They are logged at boot and again after each calibration pass; read
them there and divide by the sensitivity by hand. Adding them to the JSON is tempting and cheap, but
the line shape is a consumed interface with more than one parser on the other end, so it needs
coordinating rather than just doing.
