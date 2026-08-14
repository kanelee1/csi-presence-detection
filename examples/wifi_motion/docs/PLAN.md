# Wi-Fi CSI presence + coarse location on XIAO ESP32S3

**Revised 2026-08-12.** This replaces an earlier plan that did all CSI analysis in Python on the
Raspberry Pi. That approach has been dropped in favour of on-device detection using the `esp-radar`
component. The reasoning is in "The esp-radar decision" below — it is written out in full because
the change of direction belongs in the final write-up.

---

## The brief

From the project owner, verbatim:

> "... understand what it would take to build a system that could map the locations of individuals
> within a building and how peat could be layered on to the design to improve efficiency of
> communication between the nodes and potential between nodes of differing technology. We aren't
> expecting you to have a perfectly built, production ready system and If you realized along the way
> that something like this wasn't possible with the time you were given or with the hardware then
> that is completely fine, just write this in your documentation and explain why."

Three things follow from this, and they set the priorities:

1. The deliverable is **understanding what it would take**, not a product. Measured results with
   honest limitations beat a polished demo that hides them.
2. **peat is half the brief**, not an add-on. "How peat could be layered on ... between nodes of
   differing technology" is a first-class question.
3. **"Not possible" is an acceptable answer** if it is documented with reasons. This makes negative
   results worth recording carefully rather than working around silently.

Nothing in the brief requires the CSI mathematics to be implemented by hand. That was an assumption
of the previous plan, not a requirement.

---

## What we are building

```
   ┌──────────────────────── Room ────────────────────────┐
   │                                                      │
   │   [TX1]  ──── ESP-NOW broadcast @100 Hz ────┐         │
   │    1a:00:00:00:xx:xx                        ▼         │
   │                                          [ RX ]       │
   │   [TX2]  ──── ESP-NOW broadcast @100 Hz ────┘         │
   │    1a:00:00:00:yy:yy         esp-radar, one peer      │
   │                              per TX MAC, own          │
   │                              calibration each         │
   └──────────────────────────────┬───────────────────────┘
                                  │ USB-C, prefixed JSON lines @~10 Hz
                                  ▼
                         [ Raspberry Pi ]
                    fuse links -> zone -> publish()
                                  │
                                  ▼
                    console / jsonl / http   ... and later, peat
```

Each TX↔RX pair is one **link**. Two links give a coarse four-state location guess. The receiver
decides *per link* whether that link is disturbed; the Pi combines the links into a room state and a
zone, and hands the result to `publish()`.

**Division of labour, and why:** the firmware does per-link detection because that is what
`esp-radar` already does well. The Pi does fusion, zone logic, and publishing because those are the
parts that need frequent tuning, and changing them on the Pi costs a file edit rather than a
reflash. The Pi is also where peat will live, since peat-mesh is Rust and needs a real OS.

---

## Decisions

| Decision | Choice | Why |
|---|---|---|
| CSI analysis | **On-device, via `esp-radar`** | See below. Frees the schedule for the location and peat questions |
| Topology | **2 TX + 1 RX** | Only 3 ESP32-S3 boards are available. Extra links are cheap as transmitters |
| Telling TX boards apart | Each TX derives its MAC from its own factory MAC | One binary for every TX board, no per-board editing |
| Per-link detection | `esp_radar_new_peer()`, one peer per TX MAC | Each peer keeps its own ring buffer and its own calibration |
| RX→Pi format | Prefixed JSON lines (`PRESENCE:{...}`) | Self-describing, variable link count, coexists with ESP log output |
| Fusion + zone | On the Pi, not the firmware | Tunable without reflashing |
| Raw CSI | Kept as a **diagnostic build**, not the main path | `csi_recv_rx` already works; needed to debug the black box |
| peat-mesh | **Deferred to the week of 2026-08-17**, with the incoming teammate | They know peat; the seam is a one-function boundary |
| Where results go | One `publish(state)` function, swappable backends | peat becomes one new backend, not a redesign |

### Packet rate

**Settled at 100 Hz — 20 Hz was tried on hardware and does not work.** Serial bandwidth stopped being
the constraint once detection moved on-device: the receiver sends two floats and two booleans per link
at 10 Hz instead of 1.3 KB of CSV per packet, roughly 100× under the old load.

20 Hz then turned out to be actively broken, not merely suboptimal. `esp-radar` treats
`csi_recv_interval` as a declared rate rather than a decimator, and its window-release logic discards
any window holding fewer than `handle_window / 3` frames. At the defaults that is 13 frames inside
400 ms — about 33 Hz — and 20 Hz supplies 8. Every window was discarded, the radar callback never
fired, and both metrics read 0.0 with calibration collecting nothing. Full arithmetic in
[`FIRMWARE_NOTES.md` §7](FIRMWARE_NOTES.md#why-100-hz--and-why-20-hz-was-tried-and-abandoned).

If the rate ever has to come down, `csi_recv_interval` must come up to match (50 Hz ↔ 20 ms).
Changing one without the other reproduces the failure.

One consequence to remember: the old bandwidth argument still applies to `csi_recv_rx`, the raw-CSV
diagnostic build. Two transmitters at 100 Hz will overrun it.

---

## The esp-radar decision

**What changed.** The earlier plan rejected `esp-radar` for two stated reasons. One was factually
wrong, and the other was an assumption rather than a requirement.

*Reason 1 — "esp-radar can only track one transmitter address at a time."* **This is not true of
esp-radar 0.3.4.** The component exposes a multi-peer API:

```c
esp_err_t esp_radar_new_peer(const uint8_t mac[6], esp_radar_handle_t *out_handle);
typedef void (*wifi_radar_cb_ex_t)(void *ctx, const uint8_t mac[6], const wifi_radar_info_t *info);
esp_err_t esp_radar_train_start_ex(esp_radar_handle_t handle);
esp_err_t esp_radar_train_stop_ex(esp_radar_handle_t handle, float *wander_th, float *jitter_th);
```

The header states that each peer maintains "its own runtime state (ring buffer, subcarrier_len, PCA
buffers, **training/calibration data**, outlier streak, seq counter)." That is exactly the 2-TX
topology, with independent calibration per link, already implemented. Verified in
`XIAO_esp-csi/examples/room_presence_detection/recv_slave/managed_components/espressif__esp-radar/include/esp_radar.h`
against `dependencies.lock`, which resolves `espressif/esp-radar` to **0.3.4**.

*Reason 2 — "the point of the project is to do the analysis yourself."* This was never in the brief.
The brief asks what it would take to map people in a building, and how peat layers onto it.

**Why this is the right call.** Reimplementing per-link presence detection in Python would spend the
project's time on a problem the component already solves, and the parts of the brief that are
genuinely open — location mapping and peat — would get whatever time was left. It also removes the
largest technical risk of the old plan: streaming 1.3 KB per packet over the ESP32-S3's native USB
peripheral, which was already dropping bytes before any analysis existed.

**What we give up, and the hedge.** Verdicts are a black box; if detection misbehaves, two scalars
per link do not explain why. Two mitigations:

- `csi_recv_rx` stays in the tree, unmodified and working, as a **diagnostic build**. Reflash the
  receiver with it, open `examples/get-started/tools/csi_viewer.html`, and look at real waveforms.
- `esp_radar_csi_config_t.csi_filtered_cb` delivers the preprocessed CSI alongside the verdicts, so
  raw data can be added to the production build later without changing topology.

**What we gain that the old plan had written off.** `esp-radar` computes two independent metrics:
`waveform_wander` for presence (including a stationary person) and `waveform_jitter` for movement.
The old plan had a single disturbance score and explicitly conceded that a person sitting still would
look like an empty room. A separate slow-drift metric is the standard answer to that, so
still-presence is now worth measuring rather than declaring out of scope.

---

## Hardware and topology

**Available: 3× Seeed XIAO ESP32S3 with external IPEX antennas, plus a Raspberry Pi.**

> **Attach the IPEX antenna to every board before powering it on.** Transmitting without one can
> permanently damage the radio, and the TX firmware starts transmitting about a second after boot.

| Role | Count | Firmware |
|---|---|---|
| TX | 2 | `firmware/csi_send_tx` — same binary on both |
| RX | 1 | `firmware/csi_recv_slave` — new, esp-radar based |
| RX diagnostic | (same board, reflashed) | `firmware/csi_recv_rx` — raw CSI, unchanged |

All three boards must agree on **channel 11** and **HT40**, or the receiver hears nothing.

### Placement

Receiver in one corner. TX1 and TX2 positioned so the straight lines from each to the receiver cross
**different** parts of the room, ideally near 90° apart. All three at roughly chest height, at least
1 m from walls and metal, antennas pointing the same way.

Current measurements show RSSI around −23 dBm, which means the boards are close together. Separate
them before calibrating — at −23 dBm a human body may barely dent the signal, and every threshold
learned at that range will sit near the noise floor.

### Contingency if multi-peer does not work

The multi-peer API reads correctly but **is not exercised anywhere in either repo** —
`room_presence_detection` stays on the legacy single-MAC path. So it is unproven in practice, and
Phase 3 is deliberately placed early to find out before anything is built on top of it.

If `esp_radar_new_peer` does not deliver per-MAC callbacks as documented, the fallback uses the same
three boards in the inverse arrangement:

- **1 TX + 2 RX.** Each receiver runs `esp-radar` on the *legacy single-peer path* — the proven one —
  filtering on the single TX MAC. Both receivers plug into the Pi over USB, and the Pi reads two
  serial ports instead of one.
- This still yields two links whose paths cross different parts of the room, so the zone logic is
  unaffected. It costs a second USB cable and loses the "extra links are cheap" property.
- It does **not** require the ESP-NOW master/slave relay that `room_presence_detection` uses. Two USB
  cables to the Pi is simpler and avoids a whole class of pairing bugs.

Record which path was taken and why in `docs/NOTES.md` — this is exactly the kind of hardware
constraint the brief asks to have written down.

---

## The RX→Pi serial protocol

One line per update, about 10 Hz, prefixed so ordinary `ESP_LOGx` output can share the console
without corrupting the stream. This pattern is borrowed from
`examples/esp-radar/wifi_sensing_demo`, which uses an `HMS:` prefix for the same reason.

```
PRESENCE:{"t":1234567,"links":[{"mac":"1a:00:00:00:a4:b1","present":1,"moving":0,"wander":0.000123,"jitter":0.000045,"rssi":-42,"age":48},{"mac":"1a:00:00:00:9f:02","present":0,"moving":0,"wander":0.000031,"jitter":0.000012,"rssi":-51,"age":102}]}
```

| Field | Meaning |
|---|---|
| `t` | Receiver timestamp, microseconds, from `esp_timer_get_time()` |
| `mac` | Which transmitter — identifies the link |
| `present` / `moving` | This link's own verdict, after smoothing and hysteresis |
| `wander` / `jitter` | The raw smoothed metrics, so the Pi can log and re-threshold offline |
| `rssi` | Signal strength for that link |
| `age` | Milliseconds since a packet last arrived on this link — the liveness signal |

Two rules that matter:

- **Use `esp_timer_get_time()`, not `esp_log_timestamp()`.** The latter is a log-formatting helper
  returning `uint32_t` milliseconds since boot; it wraps after ~49.7 days and is what
  `room_presence_detection` uses for link timeouts. Because a single receiver stamps every link, this
  clock is automatically shared across links and no board-to-board synchronisation is needed.
- **Always send the raw `wander`/`jitter`, not just the booleans.** They are what makes offline
  re-thresholding and any later classifier possible. Two floats per link is nothing.

---

## Phases

**This week, to 2026-08-16: Phases 2, 3 and 4 — presence detection working and arriving on the Pi.**
Phase 5 is the location work. Phase 6 is peat, from 2026-08-17 with the incoming teammate.

### Phase 1 — Clean raw CSI baseline ✅ done

Kept for reference and as the diagnostic path. Both example projects were copied into `firmware/`,
the per-packet gain log was moved from `ESP_LOGI` to `ESP_LOGD` (it was corrupting the CSV stream),
the console was switched to USB Serial/JTAG for the XIAO, flash size set to 8 MB, and the TX rate
dropped to 20 Hz — later reverted to 100 Hz, which the detector requires; see Packet rate. A real
capture was validated by hand: 25 columns, `len` 384 matching the array length, and the subcarrier
occupancy matching spec (see Appendix B).

Note `csi_recv_rx` still filters on the fixed `1a:00:00:00:00:00`, which no transmitter uses since
Phase 3 gave each board its own MAC. Point its filter at whichever board you are diagnosing.

### Phase 2 — Presence on-device, one TX ✅ done 2026-08-13

Create `firmware/csi_recv_slave`. Base it on
`XIAO_esp-csi/examples/room_presence_detection/recv_slave` — 540 lines with working `esp-radar`
initialisation, calibration, and NVS persistence — then strip what is not needed and add the serial
protocol.

- Copy `recv_slave`, tracked files only. Remove the ESP-NOW report-to-master path and the WS2812 LED
  code (no master, and status goes over USB).
- Initialise with **`esp_radar_init(&config)`** using `ESP_RADAR_CONFIG_DEFAULT()`, not the four
  granular `esp_radar_*_init()` calls that `recv_slave` uses. The multi-peer API documents
  `esp_radar_init()` as its prerequisite, and using the all-in-one removes any ambiguity about
  whether the peer table was set up.
- Set `csi_config.filter_mac` to the TX MAC for now, channel 11, HT40.
- Register `dec_config.wifi_radar_cb` and print one `PRESENCE:` line at ~10 Hz.
- Keep the console on `CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y` and flash size at 8 MB.
- Add a `calibrate` trigger. Simplest thing that works: a serial command, or a fixed 30 s calibration
  window at boot with a countdown logged. Persist the resulting thresholds to NVS.

**Done when:** with the room empty the verdict reads clear, and walking in front of the link flips it
within about a second. Verified by eye on `idf.py monitor`.

### Phase 3 — Two transmitters, multi-peer ✅ done 2026-08-13

This was the risk gate, and it passed: `esp_radar_new_peer()` + `wifi_radar_cb_ex` work as
documented. Two peers reported distinct MACs, RSSI ~10 dB apart, and independently moving
`wander`/`jitter`. The contingency topology was not needed. Two things the plan below did not
anticipate — `filter_mac` must be left broadcast, which leaves an unremovable catch-all peer, and
calibration needs a lead-in countdown or the ratcheted `jitter_threshold` comes out unusable. Both
written up in [`FIRMWARE_NOTES.md` §11](FIRMWARE_NOTES.md#11-the-on-device-detector-csi_recv_slave).

- In `csi_send_tx`, derive the TX MAC from the board's own factory MAC so one binary serves both
  boards, and log it at boot:
  ```c
  uint8_t factory[6];
  esp_read_mac(factory, ESP_MAC_WIFI_STA);
  uint8_t tx_mac[6] = {0x1a, 0x00, 0x00, 0x00, factory[4], factory[5]};
  ESP_ERROR_CHECK(esp_wifi_set_mac(WIFI_IF_STA, tx_mac));
  ESP_LOGI(TAG, "This node's TX address: " MACSTR, MAC2STR(tx_mac));
  ```
  Flash both TX boards, write each printed MAC on a sticky note, stick it to the board. `0x1a` is a
  locally administered address, so this is legal and will not collide with real hardware.
- In `csi_recv_slave`, call `esp_radar_new_peer()` once per TX MAC and switch the callback to
  `dec_config.wifi_radar_cb_ex`, which delivers the source MAC with each result.
- Calibrate each peer independently with `esp_radar_train_start_ex()` / `esp_radar_train_stop_ex()`
  and store thresholds per peer in NVS.
- Add per-link liveness: track the last packet time per peer and mark a link dead after ~3 s. A dead
  link must be excluded from fusion rather than contributing a stale verdict.

**Done when:** the `PRESENCE:` line carries two entries with distinct MACs, each with its own
threshold, each responding when you walk across *its* path and not the other's. If it does not work,
switch to the contingency topology above and record why.

### Phase 4 — The Pi receives and publishes

**This is the week's finish line.** Deliberately thin.

- `pi/presence_read.py` — open the serial port, keep `PRESENCE:` lines, parse the JSON, count and
  report malformed lines, log every update to CSV. The serial reading, port autodetection by
  Espressif USB VID, per-link statistics, and bad-line accounting in the existing `pi/capture.py`
  transfer directly; the 384-element array validation does not.
- `pi/publish.py` — the `publish(state)` seam with `console` and `jsonl` backends.
- `pi/detect.py` — read updates, fuse links, build the flat `state` dict, call `publish(state)`.
  Never print directly.

Keep `state` small, flat and JSON-serialisable, because that is what any sync layer will want:

```python
state = {'ts': ..., 'present': bool, 'moving': bool, 'zone': 'NEAR_TX1_PATH',
         'links': {'1a:00:00:00:a4:b1': {'present': True, 'moving': False,
                                         'wander': 0.000123, 'jitter': 0.000045,
                                         'rssi': -42, 'alive': True}, ...}}
```

**Done when:** `python3 pi/detect.py --port /dev/ttyACM0 --publish console` prints a live status line
that tracks reality, for five minutes, with essentially no malformed lines. Note the actual bad-line
count in `docs/NOTES.md`.

### Phase 5 — Coarse location

Fusion rules worth taking from `room_presence_detection`, which are more robust than a bare
per-link lookup table:

- **Require ≥2 links to agree** before declaring the room occupied. A person anywhere in a small
  room disturbs *every* link to some degree, so a single link crossing its threshold is weak
  evidence.
- **Adapt the floor to how many links are alive**: `min_votes = (alive >= 2) ? 2 : 1`, so losing a
  board degrades to single-link instead of going permanently blind.
- **Gate `moving` on `present`** — motion cannot be reported without presence.

Zone table, applied after fusion:

| TX1 link | TX2 link | Zone |
|---|---|---|
| quiet | quiet | `EMPTY` |
| **MOVE** | quiet | `NEAR_TX1_PATH` |
| quiet | **MOVE** | `NEAR_TX2_PATH` |
| **MOVE** | **MOVE** | `CENTER_OR_NEAR_RX` |

**Also log the ratio of the two links' `wander` and `jitter` values.** What separates zones is which
link is disturbed *more*, not whether a link is disturbed at all. If the ratio separates zones better
than the on/off table, use the ratio and say so — discovering that is a legitimate result.

Test: 30 s in each of 3 zones, 5 rounds, random order. **Record the actual accuracy number.** The MVP
bar is "better than half the time", which is low on purpose.

### Phase 6 — peat-mesh, from 2026-08-17

Owned jointly with the incoming teammate, who knows peat. Everything needed to start is in
Appendix C: what peat-mesh is, the three things likely to bite, and the recommended half-day spike.
The `publish()` seam means this is one new backend.

The spike has a genuinely unknown answer, and "not feasible in the time available" is an acceptable
outcome per the brief — but only if it is found early enough to be written up properly. Run the three
spike questions before writing any integration code.

---

## Risks

| Risk | Symptom | Response |
|---|---|---|
| ~~`esp_radar_new_peer` does not work as documented~~ | — | **Retired 2026-08-13.** Verified on hardware: two peers, distinct MACs, ~10 dB RSSI apart, independently moving metrics. Contingency not needed |
| ~~Boards too close together~~ | — | **Resolved.** Now −50 and −62 dBm. The −23 dBm bench setup was useless for calibration |
| Detection is a black box | Verdicts look wrong and there is nothing to inspect | Reflash `csi_recv_rx` and use `csi_viewer.html` — but note it filters on the fixed `1a:00:00:00:00:00`, which no transmitter uses now, and two TX at 100 Hz will overrun it |
| ~~esp-radar defaults tuned for ~100 Hz~~ | — | **Resolved by staying at 100 Hz.** Below ~33 Hz the detector produces nothing at all; see Packet rate |
| `wander` unavailable after any reboot | `wander` reads exactly 0.000000 on every link while everything else looks healthy | esp-radar's training references are RAM-only and not in NVS. Press BOOT after every reboot, or make calibration unconditional. Silent failure — see `FIRMWARE_NOTES.md` §11 |
| NVS thresholds keyed by link index, not MAC | Each link silently loads the other's thresholds | Reorder `g_tx_macs[]` or swap boards and it happens with no error. Key by MAC before relying on persistence |
| Two transmitters colliding | Many gaps, weak RSSI, `ESP_ERR_ESPNOW_NO_MEM` on a TX | Change channel on all three boards |
| Channel 11 busy in the office | Same as above | Same |
| Transmitting with no antenna | Very short range, possible permanent radio damage | **Check every board, every time** |
| Flashing a native-USB board fails | esptool cannot connect | Hold **B**(BOOT), tap **R**(RESET), release BOOT, then flash |
| Stationary detection does not work | `wander` looks the same empty vs. sitting still | Plausible outcome. Measure it and write it up; do not chase breathing-rate analysis |

---

## Not in scope

- **No custom Python CSI analysis.** Superseded by `esp-radar`; rationale above.
- **No 5 GHz** — the ESP32-S3 radio is 2.4 GHz only.
- **No phase information**, amplitude only. Phase needs calibration this hardware cannot easily do.
- **No breathing / respiration analysis.** If `wander` does not resolve stationary presence, that is
  a documented limitation, not a work item.
- **No zone classifier for now.** A `RandomForestClassifier` over the logged `wander`/`jitter` values
  remains possible — that is why Phase 4 logs them — but it is two features per link instead of 192,
  so expect it to be weaker than the lookup table deserves credit for. Optional stretch only.
- **No base64 CSI encoding.** It existed to fit raw CSI through the serial link; that problem is gone.
- **No `esp_wifi_sensing` component.** It handles multiple transmitters but exposes only its own
  verdict and never the metrics, so there would be nothing to log, tune, or write up.

---

## Appendix A — esp-radar API notes

Version **0.3.4**. Dependencies pulled with it: `cmake_utilities`, `esp_csi_gain_ctrl >=0.1.3`,
`esp_radar_motion_dec`. Add to `main/idf_component.yml`:

```yaml
dependencies:
  idf: ">=5.0"
  esp-radar: ">=0.3.4"
```

```c
/* The two metrics. This is the entire output per link. */
typedef struct {
    float waveform_jitter;  /* movement */
    float waveform_wander;  /* presence, including stationary */
} wifi_radar_info_t;
```

| Call | Notes |
|---|---|
| `esp_radar_init(&cfg)` | All-in-one; initialises WiFi, CSI, ESP-NOW and decoder. Documented prerequisite for the peer API. Use `ESP_RADAR_CONFIG_DEFAULT()` |
| `esp_radar_new_peer(mac, &h)` | One peer per source MAC. `FF:FF:FF:FF:FF:FF` creates a wildcard; exact matches take precedence. Safe to call while running |
| `esp_radar_del_peer(h)` | **Requires radar stopped.** Cannot delete the default peer |
| `wifi_radar_cb_ex` | `(ctx, mac[6], info)` — set in `dec_config`. This is what makes per-link attribution possible |
| `esp_radar_train_start_ex(h)` / `_stop_ex(h, &w_th, &j_th)` | Per-peer calibration |
| `esp_radar_train_get_diag_ex(h, &diag)` | Training diagnostics — sample counts, background stats, `thresholds_ready`. Useful for showing calibration progress |
| `csi_config.csi_filtered_cb` | Preprocessed raw CSI, if it is ever needed alongside the verdicts |
| `csi_config.csi_recv_interval` | Milliseconds. Default 10 (100 Hz ceiling) |
| `dec_config.dec_window_size`, `csi_handle_time` | Default 4 and 200 ms. Tuned around a ~100 Hz sender |

---

## Appendix B — raw CSI reference (diagnostic path)

Confirmed against real receiver output on 2026-08-12, from `firmware/csi_recv_rx` on ESP32-S3 at
HT40. Useful when the diagnostic build is needed, and for the write-up.

- 25 columns, then the CSI array. Field 21 is **`rx_format`** (earlier drafts of this plan called it
  `rx_state`; the firmware's name is the real one):
  `type,id,mac,rssi,rate,sig_mode,mcs,bandwidth,smoothing,not_sounding,aggregation,stbc,fec_coding,sgi,noise_floor,ampdu_cnt,channel,secondary_channel,local_timestamp,ant,sig_len,rx_format,len,first_word,data`
- Useful indices: `id` = 1, `mac` = 2, `rssi` = 3, `local_timestamp` = 18, `len` = 22.
- `len` = **384** bytes = 192 subcarriers. `bandwidth=1` and `secondary_channel=2` confirm HT40 with
  the secondary channel below.
- The 192 subcarriers are LLTF[0:64] + HT-LTF[64:192], with **52** and **114** non-zero respectively
  — exactly the used-subcarrier counts 802.11 defines for a 20 MHz LLTF and a 40 MHz HT-LTF. Zero
  runs fall on the DC nulls (subcarrier 32 in the LLTF, 123–133 across the HT40 centre) and the band
  edges.
- Each subcarrier is two signed bytes, **imaginary first**:
  `complex(real=data[i*2+1], imag=data[i*2])`, amplitude `sqrt(real² + imag²)`.
- The array must be split off the end of the line **before** splitting the metadata on commas.
- **Trap:** `examples/get-started/tools/csi_data_read_parse.py` reads fields 6 and 7 as FFT/AGC gain.
  On this 25-column format those are `mcs` and `bandwidth`, so its gain plots are wrong here. It also
  runs `int(csi_data[-3])` before checking the column count, with no `try`, inside a `QThread` — a
  short malformed line kills the reader thread silently and the window just stops updating.

Browser fallback that needs no Python: `examples/get-started/tools/csi_viewer.html`, opened in
Chrome or Edge on a laptop plugged into the receiver. It validates six distinct failure modes and
exports CSV. If Chrome blocks Web Serial over `file://`, serve the directory with
`python -m http.server`.

---

## Appendix C — peat-mesh, for the week of 2026-08-17

Established from public sources on 2026-08-11. **Verify all of it internally before building
anything** — the public documentation is visibly out of date.

### What it is

[`defenseunicorns/peat-mesh`](https://github.com/defenseunicorns/peat-mesh), Apache-2.0, Rust. The
networking and state-sync layer of the larger [Peat](https://github.com/defenseunicorns/peat)
project. Nodes discover each other (mDNS or a static peer list), authenticate (Ed25519 identity,
X25519 key exchange, ChaCha20-Poly1305 encryption), and sync shared state as **CRDTs** —
conflict-free replicated data types, which let several devices edit the same document offline and
merge without conflicts. Backend is Automerge with Iroh peer-to-peer sync, over QUIC and/or BLE.

That model fits well: the Pi writes `zone = NEAR_TX1_PATH` into a shared document and every
subscribed device converges on it.

### The three things that will bite

1. **No Python bindings.** Multi-language SDKs (Go, Python, Kotlin) are
   [ADR 0009](https://github.com/defenseunicorns/peat-mesh/tree/main/docs/adr), status *Proposed*.
   Something must bridge.
2. **The HTTP escape hatch is unconfirmed.** There is a `broker` cargo feature (Axum,
   `localhost:3000`) in the `peat-mesh-node` binary, which would let Python simply POST results. But
   the only publicly documented routes are firmware-over-the-air ones (`POST /api/v1/ota/<peer_id>`).
   The general design — "Consumer Interface Adapters (HTTP/WS/TCP)" — is ADR 0007, also *Proposed*.
   **Check whether a generic publish route exists today. If it does, that is the whole integration
   and no Rust is needed.**
3. **Versions disagree, so trust nothing you read.** README and crates.io say `0.3.2`; docs.rs says
   `0.8.2` (July 2026); Libraries.io lists `0.9.0-rc.12`. Find out which version the team is on and
   read that tag's `examples/` directory in the repo, not the rendered docs.

### The spike, in order

1. Which peat-mesh version is the team standardising on?
2. Does its broker expose a generic "write this JSON into a document" route? → if yes, implement the
   `peat` backend in `publish.py` as an HTTP POST and stop.
3. If no: write `pi/peat_bridge/`, a small Rust binary reading one JSON object per line on stdin
   (piped from `detect.py --publish jsonl`) and writing each into a mesh document. The public
   quickstart is roughly:
   ```rust
   let mesh = PeatMeshBuilder::new()
       .with_config(MeshConfig::default())
       .build()
       .await?;
   ```
   Expect the real API to differ. Build natively on the Pi with `cargo build --release` — 64-bit ARM,
   which Rust supports fine, just slowly.

### On the viewing device

[ADR 0012 "Android CI Toolchain"](https://github.com/defenseunicorns/peat-mesh/tree/main/docs/adr)
is also *Proposed*, so a phone client may not exist. Unless the team already has a working mobile
peat client, make the second mesh node a **laptop running `peat-mesh-node`** — that proves sync works
without depending on mobile.

### The "differing technology" half of the brief

Worth stating explicitly in the write-up: the ESP-NOW / Wi-Fi ↔ peat-mesh (QUIC/BLE) boundary at the
Pi **is** an interface between nodes of differing technology. The Pi is the gateway that translates
one to the other. That is the thing the brief asks about, and this architecture already contains it.

---

## Appendix D — lessons from `room_presence_detection`

`XIAO_esp-csi/examples/room_presence_detection` solves the same problem with the topology inverted:
1 TX and 3 RX, detection on-device per receiver, results fused on a master that serves a web UI from
its own soft-AP. It is the best available reference for `esp-radar` usage. Its detection ideas are
sound; its implementation has defects worth not copying.

### Worth taking

- **Two metrics, two thresholds** — `wander` for presence, `jitter` for motion.
- **Smooth before thresholding.** A 25-deep circular buffer, then `trimmean(buf, 25, 0.5)` for
  wander and `median(buf, 25)` for jitter. The 50% trim suggests they found the raw metric spiky.
- **Separate calibrated threshold from a tunable per-link sensitivity**: `value * sensitivity > threshold`.
  Lets one bad link be retuned without recalibrating everything, and without editing code.
- **M-of-N hysteresis** (2 of the last 5 over threshold) rather than a consecutive-run requirement —
  one dropped packet does not reset the count.
- **`LINK_TIMEOUT_MS 3000`** and excluding dead links from the vote.
- **NVS persistence** of thresholds and sensitivities across reboots.
- **The web UI** (`recv_master_RX1/main/web/`, 191 lines HTML + 289 JS + 647 CSS) is a working
  reference for a live page: WebSocket at 4 Hz with an HTTP `/api/status` polling fallback. Its JSON
  is already the flat per-link shape `publish()` needs, so `app.js` could be pointed at the Pi.

### Not worth copying

- **`malloc`/`free` inside the radar callback**, up to 100 Hz, in `trimmean()` and `median()`. Both
  return `0.0f` on allocation failure, which reads downstream as "nobody here" — it fails toward the
  wrong answer. Use a fixed-size stack buffer; the length is a compile-time constant.
- **Bubble sort** per call, twice per packet, in a callback.
- **The smoothing window is read before it is full.** The guard is `buff_count < 5` but the array is
  25 long and zero-initialised, so entries 5–24 are still `0.0` for the first 25 updates, biasing the
  trimmed mean toward zero. Require a full window before emitting.

  A related trap we walked into ourselves: the window length is in **radar updates, not packets.** The
  radar callback fires once per half window of CSI — about 10 Hz at a 100 Hz transmit rate, not 100 Hz
  — so a 25-slot window is ~2.5 s of smoothing, not 0.25 s. Ours is now 10 (~1 s).
- **A no-op vote loop.** `recv_slave/main/app_main.c:347` iterates `i` from 0 to 4, but the wander
  condition never references `i`, so `someone_count` is always 0 or 5 and the following `>= 1` test
  is just the single comparison. It looks like a windowed vote and is not. (The jitter branch in the
  same loop does use the index, so motion detection genuinely is M-of-N; only presence is fake.)
- **`esp_log_timestamp()` as a clock** for link timeouts and pacing. Wraps at ~49.7 days, and their
  cross-board timestamps are boot-relative so comparing them between boards is meaningless.
- **Slaves never actually pair** — `g_master_mac` stays broadcast despite a comment claiming
  otherwise, so every report goes everywhere and commands are distinguished only by a magic byte
  range (0x10–0x1F).
- **Sensitivity changes are unconfirmed.** The master displays what it last *sent* to a slave; a lost
  broadcast leaves the UI and the device silently disagreeing.
- **Hardcoded WPA2 password `12345678`** in source.
