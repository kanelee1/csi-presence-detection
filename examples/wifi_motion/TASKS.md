# wifi_motion — task checklist

Wi-Fi CSI human presence + coarse location on 3× XIAO ESP32S3, with detection on-device via
`esp-radar` and results relayed by a Raspberry Pi.

**Full plan:** `docs/PLAN.md` — read it for the *why* behind each task, especially "The esp-radar
decision", which explains a change of direction that belongs in the final write-up.

**Revised 2026-08-12.** The earlier plan did all CSI analysis in Python on the Pi. That is dropped:
`esp-radar` 0.3.4 has a multi-peer API that gives per-transmitter presence and motion detection with
independent calibration per link, which is what this project needed. The old Phase 3/5 Python tasks
(`features.py`, `calibrate.py`, `classify.py`) are superseded.

---

## Status

**Phases 1, 2 and 3 complete and verified on hardware (2026-08-13).** Two transmitters at 100 Hz, one
receiver running `esp-radar` with a peer per TX, per-link presence and motion over USB as prefixed
JSON. Walk-in test passes: room empty reads clear, walking in flips both links to present + moving,
sitting still drops `moving` and holds `present`.

**Phase 4 is next and is the week's finish line, to 2026-08-16** — the Pi reading, fusing and
publishing. **Not** peat; that is Phase 6, from 2026-08-17, with the incoming teammate who knows it.

Hardware on hand: **3 ESP32-S3 boards** → 2 TX + 1 RX. The topology is fixed by that count.
TX MACs are `1a:00:00:00:3d:a8` (link 0) and `1a:00:00:00:3d:d4` (link 1).

### Known issues, deliberately not fixed yet

Ordered by how much they matter. None block Phase 4; the first one should be settled before the rig
runs unattended.

- [ ] **`wander` is dead after any reboot.** esp-radar's training reference waveforms live only in
      RAM, so a boot that restores thresholds from NVS never allocates them and `wander` reads exactly
      0.000000 on every link. Presence silently degrades to jitter-only — the boot banner, `alive`,
      and the JSON stream all look perfectly healthy. Workaround is to press BOOT after every reboot;
      the fix is unconditional calibration, or a `wander_valid` flag so the Pi can say so out loud.
      Note a host opening the serial port can itself reset the board. See `FIRMWARE_NOTES.md` §11
- [ ] **NVS thresholds are keyed by link index, not MAC.** Reorder `g_tx_macs[]` or swap the physical
      boards and each link silently loads the other's thresholds, with no error
- [ ] **`moving` needs retuning.** `jitter_sensitivity` 0.20 means "trigger at 5× baseline", which the
      lead-in made reachable but only just. Also the `*_sensitivity` multipliers read backwards — a
      *larger* value makes a link *less* sensitive
- [ ] **`age` is meaningless before a link's first packet** — reports time since boot rather than a
      sentinel. `alive:0` keeps it safe to consume, but it looks alarming in logs
- [ ] **The catch-all peer runs a third detection pipeline** over ambient channel-11 traffic. Source
      of the routine `Timestamp delta out of range` chatter. Unremovable via `esp_radar_del_peer()`;
      eliminating it would mean putting link 0 back on the legacy training calls
- [ ] **`pre-commit` has never been run** against any of this — neither `pre-commit` nor `astyle` is on
      PATH on this machine, so astyle compliance is unverified

---

## Phase 1 — Clean raw CSI baseline ✅ done

Kept as the diagnostic path, not the main pipeline. `csi_recv_rx` stays unmodified so it can be
reflashed onto the receiver whenever the on-device verdicts need to be checked against real
waveforms.

- [x] Copy `examples/get-started/csi_send` → `firmware/csi_send_tx`
- [x] Copy `examples/get-started/csi_recv` → `firmware/csi_recv_rx`
- [x] Change the per-packet gain log from `ESP_LOGI` to `ESP_LOGD` — it was interleaving with the CSV
      and corrupting the stream
- [x] Replace `CONFIG_ESP_CONSOLE_UART_CUSTOM` + baudrate with `CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y`
      (the XIAO has no USB-UART bridge; the old setting pointed at the D6/D7 pads)
- [x] Add `CONFIG_ESPTOOLPY_FLASHSIZE_8MB=y`
- [x] ~~Set `CONFIG_SEND_FREQUENCY` from 100 to 20~~ → **reverted to 100 in Phase 2.** Below ~33 Hz
      `esp-radar` discards every detection window and emits no verdicts at all. The bandwidth argument
      for 20 Hz was sound but applied only to the raw-CSV path, which is no longer the pipeline
- [x] Build and flash both boards for `esp32s3`
- [x] Verify the stream by hand → 25 columns, `len` 384 == array length, LLTF 52/64 + HT-LTF 114/128
      non-zero (matching 802.11 spec), no log text spliced into rows. Details in `docs/PLAN.md`
      Appendix B
- [x] `pi/capture.py` + `pi/requirements.txt` written and tested against a fake serial port
      → **partly superseded.** Its serial reading, Espressif-VID port autodetection, per-link stats
      and bad-line accounting carry over to Phase 4; the 384-element array validation does not.

---

## Phase 2 — Presence on-device, one TX

`firmware/csi_recv_slave`, based on
`XIAO_esp-csi/examples/room_presence_detection/recv_slave` (540 lines, working `esp-radar` init +
calibration + NVS). Code is written and builds clean; **hardware verification is what remains.**

- [x] Copy `recv_slave` → `firmware/csi_recv_slave`, tracked files only (no `build/`, `sdkconfig`,
      `managed_components/`, `dependencies.lock`, `.vscode/`, `.clangd`, `sdkconfig.old`)
- [x] Remove the ESP-NOW report-to-master path and the WS2812 LED code — there is no master, and
      status leaves over USB
- [x] Initialise with **`esp_radar_init(&cfg)`** using `ESP_RADAR_CONFIG_DEFAULT()`, *not* the four
      granular `esp_radar_*_init()` calls `recv_slave` uses. The multi-peer API documents
      `esp_radar_init()` as its prerequisite, so this removes any ambiguity about the peer table
      → the defaults turned out to already be channel 11 / 11n / HT40 / secondary-below, i.e. exactly
      what `csi_send_tx` uses. Restated explicitly in `radar_init()` so a mismatch is visible
- [x] Set `csi_config.filter_mac` to the TX MAC, channel 11, HT40
- [x] Keep `CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y` and 8 MB flash in `sdkconfig.defaults`
- [x] Register `dec_config.wifi_radar_cb`; print one `PRESENCE:{...}` JSON line at ~10 Hz
      (prefix so ordinary `ESP_LOGx` output cannot corrupt the stream — same reason
      `wifi_sensing_demo` uses `HMS:`)
      → emitted from a separate `report_task`, not from the radar callback, so the cadence to the Pi
      is steady regardless of what the transmitters are doing
- [x] Use `esp_timer_get_time()` for timestamps, **not** `esp_log_timestamp()`
- [x] Smooth before thresholding: circular buffer, `trimmean(…, 0.5)` on wander, `median` on jitter,
      **full window required before emitting**
- [x] Use a fixed-size stack buffer in the sort helpers, and insertion sort rather than the upstream
      bubble sort
- [x] Add a calibration trigger, persist thresholds to NVS
      → **BOOT button (GPIO0), polled continuously.** It cannot be sampled at startup to mean
      "recalibrate": holding GPIO0 low through reset puts the chip in download mode and no firmware
      runs. Auto-calibrates once if NVS holds no thresholds, so a fresh board is not stuck reporting
      a permanent "clear"
- [x] Emit raw `wander`/`jitter` alongside the booleans
- [x] Per-link liveness and RSSI — `wifi_radar_info_t` carries only the two metrics, so
      `csi_config.csi_filtered_cb` is registered purely to stamp `last_packet_us` and `rssi` per MAC.
      Reported as `alive` and `age` so the Pi can exclude a dead link
- [x] Structure written for `LINK_COUNT` links from the start (MAC table, `link_index_for_mac()`),
      so Phase 3 is a small change. Every line that changes is marked `PHASE 3` in the source
- [x] Builds clean for `esp32s3` — no warnings in `app_main.c`; `esp-radar` resolves to 0.3.4
- [x] **Flash and verify on hardware** — the actual Phase 2 gate. Took three iterations:
      - `CONFIG_SEND_FREQUENCY` back to 100. At 20 Hz every detection window was discarded as too
        small (8 frames per 400 ms against a 13-frame floor), so the radar callback never fired and
        both metrics sat at 0.0
      - `RADAR_WINDOW_LEN` 25 → 10. It had been sized as though the radar callback fired per packet;
        it actually fires once per half window, ~10 Hz at a 100 Hz transmit rate, so 25 samples was
        ~2.5 s of smoothing rather than the intended ~1.25 s
      - `wander` stayed 0 until calibration was actually run in-session — the NVS restore path skips
        it, which is the first known issue above
- [x] Separate the boards first; at RSSI −23 dBm the calibration is worthless → now −50 and −62 dBm
- [ ] Run `pre-commit run --all-files` once `pre-commit` is installed — astyle compliance on the new
      source is currently unverified (neither `pre-commit` nor `astyle` is on PATH on this machine)

**Done when:** room empty reads clear; walking in front of the link flips it within ~1 s. Verified by
eye on `idf.py monitor`. ✅

---

## Phase 3 — Two transmitters, multi-peer ✅ done 2026-08-13

**The gate passed.** The multi-peer API works as documented, despite not being exercised anywhere in
either repo — `room_presence_detection` stays on the legacy single-MAC path. The contingency topology
was not needed.

- [x] In `csi_send_tx`, derive the TX MAC from the board's own factory MAC
      (`1a:00:00:00:factory[4]:factory[5]`) instead of the hardcoded `1a:00:00:00:00:00`, and log it
      at boot. One binary for both boards
      → `esp_read_mac()` reads efuse, so it keeps returning the factory value after
      `esp_wifi_set_mac()`. Must run before that call
- [x] Flash both TX boards; label each with its printed MAC
      → **read the MACs off each board's boot line rather than deriving them by hand.** A wrong table
      cost a flash cycle: every frame went to the catch-all peer, both links read `alive:0`, and the
      only clue was `First frame detected (peer=ff:ff:ff:ff:ff:ff)`
- [x] In `csi_recv_slave`, call `esp_radar_new_peer()` once per TX MAC (replace the `g_tx_macs[]`
      table's single entry with the two per-board MACs, and drop `csi_config.filter_mac`)
      → register after `esp_radar_init()` and before `esp_radar_start()`, which allocates ring buffers
      for every peer it finds. Dropping `filter_mac` leaves an **unremovable catch-all peer**;
      exact-match peers beat it, but `wifi_radar_cb_ex` fires for it, so unknown MACs must be dropped
- [x] Switch to `dec_config.wifi_radar_cb_ex` — it delivers the source MAC with each result, which is
      what makes per-link attribution possible
- [x] Calibrate each peer independently via `esp_radar_train_start_ex()` / `_stop_ex()`; store
      per-peer thresholds in NVS
      → per-link failure handling: one link failing no longer discards the other's thresholds
- [x] Add a calibration lead-in — **not in the original plan.** `jitter_threshold` comes from a running
      maximum inside esp-radar, so training that starts the instant you press BOOT records you walking
      out and inflates it permanently (0.350, then 0.091, against a link sitting at 0.004–0.012).
      `moving` was arithmetically unreachable until this was fixed. Now `CALIB_IDLE` → `CALIB_LEADIN`
      (15 s **and** all links alive, capped at 30 s) → `CALIB_TRAINING`, with `calib_phase` in the JSON
- [x] Add per-link liveness: last-packet time per peer, mark dead after ~3 s, and exclude dead links
      from fusion rather than letting a stale verdict contribute
- [x] Confirm channel 11 + HT40 match across all three projects
- [x] Separate the boards physically before calibrating → now −50 and −62 dBm

**Done when:** the `PRESENCE:` line carries two entries with distinct MACs, each with its own
threshold, each responding to motion across *its* path and not the other's. ✅ — verified by the ~10 dB
RSSI split and by `wander`/`jitter` moving independently per link.

~~**If it fails:** switch to the contingency topology — 1 TX + 2 RX.~~ Not needed. Retained in
`docs/PLAN.md` in case a third transmitter ever exposes a peer-table limit.

---

## Phase 4 — The Pi receives and publishes  ← **the week's finish line**

Serial protocol note: the JSON now carries **`calib_phase`** (`none` / `leadin` / `training`) alongside
`calibrating` and `calib_remaining`, so the Pi can distinguish "waiting for you to leave" from
"recording the baseline" rather than showing a silent 45-second gap.

- [ ] **Prove the serial path before writing any code** — `picocom -b 115200 /dev/ttyACM0` over SSH.
      The XIAO enumerates as `ttyACM`, not `ttyUSB`; the user needs to be in `dialout`. Logging with
      `-g` plus `tail -f | grep --line-buffered PRESENCE` in a second session gives a readable live
      view with no firmware changes
- [ ] `pi/presence_read.py` — open the serial port, keep `PRESENCE:` lines, parse the JSON, count
      malformed lines by reason, log every update to CSV. Reuse the serial reading, Espressif-VID
      port autodetection and per-link stats from `pi/capture.py`
- [ ] `pi/publish.py` — the `publish(state)` seam with `console` and `jsonl` backends
- [ ] `pi/detect.py` — read updates, fuse links, build the flat `state` dict, call `publish(state)`.
      Never print directly from `detect.py`
- [ ] Keep `state` small, flat and JSON-serialisable — that is what any sync layer will want, peat
      included
- [ ] Update `pi/requirements.txt` — `pyserial` is now the only hard requirement
- [ ] Open the port with DTR/RTS **not** asserted (`dsrdtr=False`, then clear both). On USB
      Serial/JTAG those lines can reset the chip, and a reset silently kills `wander` — see the known
      issues above. Watch for `t` jumping backwards; that is the reboot tell
- [ ] Treat unprefixed lines as normal `ESP_LOGx` traffic to discard, **not** as malformed. Counting
      them as errors makes a healthy stream look broken

**Done when:** `python3 pi/detect.py --port /dev/ttyACM0 --publish console` prints a live status line
that tracks reality for 5 minutes with essentially no malformed lines. Record the actual bad-line
count in `docs/NOTES.md`.

---

## Phase 5 — Coarse location

- [ ] Place RX in a corner, TX1 and TX2 so their paths to RX cross different parts of the room
      (~90° apart), all at chest height, ≥ 1 m from walls and metal
- [ ] Fuse with **≥2-link voting**, not a bare per-link table — a person anywhere in a small room
      disturbs every link to some degree
- [ ] Adapt the vote floor to live links: `min_votes = (alive >= 2) ? 2 : 1`, so losing a board
      degrades to single-link instead of going blind
- [ ] Gate `moving` on `present` — motion cannot be reported without presence
- [ ] Implement the 4-state zone table
      (`EMPTY` / `NEAR_TX1_PATH` / `NEAR_TX2_PATH` / `CENTER_OR_NEAR_RX`)
- [ ] Also log the **ratio** of the two links' `wander` and `jitter`. What separates zones is which
      link is disturbed *more*. If the ratio separates them better than the table, use it and say so
- [ ] Add the `http` backend to `publish.py`. Consider reusing `app.js` + `style.css` from
      `room_presence_detection/recv_master_RX1/main/web/` — its JSON is already the flat per-link
      shape, and it has a polling fallback if WebSocket is unavailable
- [ ] Run the zone test: 30 s in each of 3 zones, 5 rounds, random order. **Record the real accuracy**
- [ ] Measure whether `wander` distinguishes a stationary person from an empty room, and write the
      answer down either way. The old plan wrote this off; `esp-radar` makes it worth testing
- [ ] Write `docs/SETUP.md` — wiring, flashing, placement, how to run

**Done when:** reported zone is correct more than half the time. Low bar on purpose — write down the
real number.

---

## Phase 6 — peat-mesh, from 2026-08-17

With the incoming teammate. Everything needed to start is in `docs/PLAN.md` Appendix C. Run the spike
before writing integration code — the answer is genuinely unknown, and "not feasible in the time
available" is an acceptable outcome per the brief *if* it is found early enough to write up.

- [ ] Copy Appendix C into `docs/PEAT_MESH.md` as the working document
- [ ] Spike: which peat-mesh version is the team standardising on? (public sources disagree —
      README/crates.io `0.3.2`, docs.rs `0.8.2`, Libraries.io `0.9.0-rc.12`)
- [ ] Spike: does the `broker` feature expose a generic "write this JSON to a document" HTTP route?
      If yes, the `peat` backend is one POST and no Rust is needed
- [ ] If not: `pi/peat_bridge/`, a small Rust binary reading JSON lines on stdin
- [ ] Decide the viewing device — likely a laptop running `peat-mesh-node`, since the Android
      toolchain ADR is still only *Proposed*
- [ ] Write up the ESP-NOW/Wi-Fi ↔ peat-mesh boundary at the Pi as the "nodes of differing
      technology" interface the brief asks about — this architecture already contains it

---

## Superseded tasks

Kept for traceability. Do not do these.

- ~~`pi/features.py` — 384 bytes → 192 amplitudes, good-subcarrier detection, sliding window,
  median std/mean disturbance score~~ → `esp-radar` computes `waveform_wander` and
  `waveform_jitter` on-device
- ~~`pi/calibrate.py` — 60 s empty-room recording → `baseline.json`, `threshold = p95 × 3`~~ →
  `esp_radar_train_start_ex()` / `_stop_ex()`, persisted to NVS per peer
- ~~`pi/collect_labeled.py` + `pi/classify.py` — RandomForest zone classifier~~ → still possible over
  the logged `wander`/`jitter`, but that is 2 features per link instead of 192. Optional stretch only
- ~~5-minute raw CSI capture gate (< 1 bad line in 10,000)~~ → the receiver now sends ~1 KB/s instead
  of ~52 KB/s, so the byte-dropping risk that defined Phase 1 is gone. Phase 4 keeps a lighter
  version of the same check

Note also that `wifi_motion/python/csi-parser.py` and `csi-presence.py` (earlier local work) are not
part of this plan. `csi-presence.py` reimplements in Python what `esp-radar` now does on-device.
`csi-parser.py`'s SSE relay is still a reasonable basis for the Phase 5 `http` publisher if the
`room_presence_detection` web UI is not reused.

---

## Known traps — re-read before debugging

- **Attach the IPEX antenna before powering any board on.** Transmitting without one can permanently
  damage the radio, and the TX firmware transmits about a second after boot.
- Flashing a native-USB board: hold **B**(BOOT), tap **R**(RESET), release BOOT, then flash.
- All three boards must agree on **channel 11** and **HT40**, or the receiver hears nothing.
- Never print unprefixed text from a Wi-Fi or radar callback — that is what corrupted the Phase 1
  stream. Prefix data lines so logs can coexist.
- `esp_radar_del_peer()` requires the radar to be **stopped** first.
- `esp-radar`'s defaults (`csi_recv_interval` 10 ms, `csi_handle_time` 200 ms, `dec_window_size` 4)
  assume a ~100 Hz sender, and `csi_recv_interval` is a *declared* rate, not a decimator. Below ~33 Hz
  every detection window is discarded and there are no verdicts at all. Stay at 100 Hz; if the rate
  must drop, raise `csi_recv_interval` to match (50 Hz ↔ 20 ms).
- `ESP_ERR_ESPNOW_NO_MEM` on a transmitter means the channel is congested; change channel on all
  three boards.
- If detection looks wrong and there is nothing to inspect, reflash the receiver with `csi_recv_rx`
  and open `examples/get-started/tools/csi_viewer.html`. Do not try to debug the verdict from the
  verdict.
- `examples/get-started/tools/csi_data_read_parse.py` reads fields 6/7 as FFT/AGC gain; on this
  25-column format they are `mcs`/`bandwidth`. Its gain plots are wrong here, and a short malformed
  line kills its reader thread silently.
