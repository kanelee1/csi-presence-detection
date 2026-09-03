# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

[espressif/esp-csi](https://github.com/espressif/esp-csi) — example firmware and host-side tooling for Wi-Fi Channel State Information on ESP32 chips. There is **no library source here**: the repo is a collection of independent ESP-IDF projects under `examples/`, plus `docs/` (bilingual CSI theory) and `tools/ci/`.

The sensing algorithms live in components pulled from the ESP Component Registry at build time, not in this tree: `esp-radar`, `esp_csi_gain_ctrl`, `esp_wifi_sensing`. Each project's `main/idf_component.yml` pins them; they land in a gitignored `managed_components/`. (`.github/workflows/upload_component.yml` still points at a `components/esp-radar` directory that no longer exists in this checkout.)

Every project is standalone — there is no top-level build. `cd` into a project directory before running `idf.py`.

## Active local project — `wifi_motion/`

There is an ongoing project in this checkout that is **not** part of upstream `espressif/esp-csi`: a human presence + coarse-location experiment on Seeed XIAO ESP32S3 boards, with detection running on-device via the `esp-radar` component and results relayed by a Raspberry Pi.

The project brief is to understand *what it would take* to map people's locations in a building, and how **peat-mesh** could layer onto it — including across nodes of differing technology. peat is half the brief, not an add-on, and documented infeasibility is an acceptable outcome.

- **Firmware background** is in **The Rx firmware detector** below. The former `wifi_motion/docs/FIRMWARE_NOTES.md` was deleted 2026-08-26 and folded into this file; the full original is at `git show 9faf44f:examples/wifi_motion/docs/FIRMWARE_NOTES.md`. The `app_main.c` files keep only brief per-function comments, so put new prose here, not in the source.

`wifi_motion/firmware/csi_recv_rx` stays in the tree **unmodified**, as a raw-CSI diagnostic build — reflash the receiver with it and use `examples/get-started/tools/csi_viewer.html` when the on-device verdicts need checking against real waveforms. Do not debug the verdict from the verdict.

Constraints specific to this project:

- **Never modify `examples/get-started/` to serve `wifi_motion/`.** The upstream examples stay pristine as a known-good reference; the copies under `wifi_motion/firmware/` are what gets edited.
- Transmitters are told apart by MAC: each derives `1a:00:00:00:XX:YY` from its own factory MAC. The receiver registers one `esp_radar_new_peer()` per TX MAC and uses `wifi_radar_cb_ex`, which delivers the source MAC with each result. Do not reintroduce the upstream pattern of one hardcoded `CONFIG_CSI_SEND_MAC` shared by both sides — it makes multiple transmitters indistinguishable.


## Environment

ESP-IDF v5.5.4 is installed at `C:\esp\v5.5.4\esp-idf` but is **not** on PATH. Source the export script in each new shell:

```powershell
. C:\esp\v5.5.4\esp-idf\export.ps1
```

The board on this machine is on `COM4` (`examples/get-started/csi_recv/.vscode/settings.json`; `.vscode/`, `sdkconfig`, `build/`, `managed_components/`, and `*.lock` are all gitignored).

## Common commands

```powershell
# From inside a project directory (e.g. examples/get-started/csi_recv)
idf.py set-target esp32c6      # regenerates sdkconfig from sdkconfig.defaults
idf.py build
idf.py -p COM4 flash monitor   # Ctrl-] exits monitor
idf.py fullclean               # REQUIRED before switching target; CI does this every time
idf.py menuconfig
idf.py save-defconfig          # regenerate sdkconfig.defaults after a menuconfig change
```

Host tools — always close `idf.py monitor` first, it holds the port:

```powershell
cd examples/get-started/tools
pip install -r requirements.txt
python csi_data_read_parse.py -p COM4     # PyQt5 plots; -s CSV out, -l log out
# or open tools/csi_viewer.html in Chrome/Edge (Web Serial, no install)

cd examples/esp-radar/console_test/tools
pip install -r requirements.txt
python esp_csi_tool.py -p COM4            # full GUI: connect, calibrate, collect
```

`examples/esp-radar/wifi_sensing_demo/tools/web_serial_monitor.html` and `examples/get-started/tools/csi_viewer.html` are browser pages. If Chrome blocks Web Serial over `file://`, serve the directory: `python -m http.server` then open `http://127.0.0.1:8000/<page>.html`.

## Testing / CI

There are no unit tests. `.gitlab-ci.yml` is a build matrix only — every example is built for its target list under IDF 5.4 and 5.5:

| Example | Targets |
|---|---|
| `get-started/*`, `esp-radar/console_test`, `esp-radar/wifi_sensing_demo` | esp32, esp32s3, esp32s2, esp32c3, esp32c6 (+ esp32c5, esp32c61 on IDF 5.5) |
| `esp-radar/connect_rainmaker` | same, minus esp32 |
| `esp-crab/*` | esp32c5 only |

A change that compiles for one chip must still compile for the rest of its row. GitHub Actions here only handles issue/PR triage and component upload; GitLab is the source of truth for builds, mirrored to GitHub on `master`.

## Repo-wide conventions

Pre-commit (`.pre-commit-config.yaml`) is enforced — run `pre-commit run --all-files` from the repo root before committing:

- **astyle** `--style=otbs --indent=spaces=4 --pad-header --pad-oper --unpad-paren --keep-one-line-statements --max-continuation-indent=120`
- **SPDX headers required** on new C and Python files: `SPDX-FileCopyrightText: {years} Espressif Systems (Shanghai) CO LTD` + `SPDX-License-Identifier: Apache-2.0` (examples may also use MIT / CC0-1.0 / Unlicense)
- LF line endings, no trailing whitespace, single-quoted Python strings, codespell

Docs are bilingual throughout: an edit to `README.md` almost always needs the matching change in `README_cn.md` (or `README_CN.md` under `esp-crab`), and to `docs/en/` ↔ `docs/zh_CN/`. The browser UIs (`csi_viewer.html`, `web_serial_monitor.html`) carry their own EN/中文 string tables — new UI strings must be added to both.

## Chip-family branching (applies everywhere)

The single largest source of complexity across all examples. Wi-Fi and CSI setup forks three ways, and the fork changes the serial output format:

| Family | Wi-Fi config API | `wifi_csi_config_t` fields | `get-started` CSV columns |
|---|---|---|---|
| ESP32-C5, C61, C6 (IDF ≥ 5.4) | `esp_wifi_set_band_mode` + `set_protocols`/`set_bandwidths`, **after** `esp_wifi_start()` | `acquire_csi_*` | 15 (`noise_floor,fft_gain,agc_gain`) |
| ESP32-C6 (IDF < 5.4) | same, minus 5 GHz members | `acquire_csi_*`, no `force_lltf` | 15 |
| ESP32 / S2 / S3 / C3 | `esp_wifi_set_bandwidth`, **before** `esp_wifi_start()` | `lltf_en`/`htltf_en`/`stbc_htltf2_en`/… | 25 (`sig_mode,mcs,bandwidth,…`) |

The start-ordering inversion between the two paths is real and load-bearing. HT20 vs HT40 also decides `WIFI_SECOND_CHAN_NONE` vs `WIFI_SECOND_CHAN_BELOW`.

CSI payload layout is `[imag0, real0, imag1, real1, ...]` per subcarrier, concatenating LLTF, HT-LTF, and STBC-HT-LTF depending on rate and channel config — not all three always present.

## examples/get-started — raw CSI capture

Three projects; the reference starting point and the most-edited area.

```
csi_send (ESP-NOW broadcast @100 Hz)  ──RF──>  csi_recv (promiscuous CSI RX callback)
                                                     │ ets_printf CSV line per frame
                                                     v  UART @921600
                            csi_data_read_parse.py  or  csi_viewer.html
```

`csi_recv_router` swaps the sender for a router: joins an AP via `protocol_examples_common` (`idf.py menuconfig` → Example Connection Config) and pings the gateway, harvesting CSI from ping replies. Same output format, same tools.

**The serial CSV is the firmware↔tools interface.** `wifi_csi_rx_cb` writes it with `ets_printf` straight from the Wi-Fi callback (not `ESP_LOGx`, so it is untagged and unbuffered). Any change to the column list or the `[...]` array must be mirrored in `tools/csi_data_read_parse.py` (`DATA_COLUMNS_NAMES*`) and `tools/csi_viewer.html`.

`csi_send` and `csi_recv` are coupled by constants hardcoded in *both* `app_main.c` files:

- `CONFIG_CSI_SEND_MAC` = `1a:00:00:00:00:00` — **both** boards set this as their own STA MAC, and the receiver filters CSI with `memcmp(info->mac, CONFIG_CSI_SEND_MAC, 6)`. Change it in one file only and the receiver goes silent.
- `CONFIG_LESS_INTERFERENCE_CHANNEL` = 11 — set on both, also the ESP-NOW peer channel.
- `CONFIG_ESP_NOW_PHYMODE` / `CONFIG_ESP_NOW_RATE` — the PHY rate decides which LTFs appear, i.e. how many subcarriers reach the output.

Traffic is unencrypted ESP-NOW to the broadcast address; the receiver never joins an AP.

**Gain compensation** (`esp_csi_gain_ctrl`, used by `csi_recv` and `csi_recv_router`, not `csi_send`): the callback records AGC/FFT gain for the first 100 frames, snapshots a baseline at frame 100, then scales every CSI byte by `compensate_gain` so amplitudes stay comparable as AGC moves. `CONFIG_FORCE_GAIN 1` additionally freezes the radio at that baseline. Guarded by `CONFIG_GAIN_CONTROL` (S3, C3, C5, C6, C61). `CSI_FORCE_LLTF` (C5/C61) switches to 16-bit LLTF unpacking — the two `ets_printf` branches at the end of the callback are not interchangeable.

## examples/esp-radar — sensing applications

Built on the registry component `esp-radar` (`esp_radar_*` API: `esp_radar_wifi_init` / `csi_init` / `dec_init`, then `esp_radar_train_*` to calibrate and `esp_radar_start`).

- **`console_test`** — the full-featured CSI workbench, and a different serial protocol from `get-started`. Firmware runs an `esp_console` REPL over UART; the PyQt GUI (`tools/esp_csi_tool.py`) drives it by writing command lines (`radar --csi_output_type ...`, `wifi_config --ssid ...`, `restart`) and parsing three tagged line types back: `CSI_DATA`, `RADAR_DATA`, `DEVICE_INFO`, each with its own column list near the top of the tool. CSI payload can be `decimal` or `base64` (`--csi_output_format`); the GUI always requests base64. `--csi_output_type` selects the LTF (`LLTF`, `HT-LTF`, `HE-LTF`, `STBC-HT-LTF`, `STBC-HE-LTF`), which changes the subcarrier count. Console commands are registered across `main/app_main.c` (the `radar` command) and `components/commands/src/{wifi,ping,system}_cmd.c`. Collected training data is written under `tools/data/`. Note `tools/esp_csi_tool_gui.py` is generated from `tools/esp_csi_tool_gui.ui` (`pyuic5`) — edit the `.ui`, not the `.py`. The `esp_csi_tool_gui.py` at the project root is a 10-line empty stub, not a second copy; ignore it.
- **`wifi_sensing_demo`** — IDF ≥ 5.4 only. Uses the higher-level `esp_wifi_sensing` FSM (create → add AP channel + two fixed peer MACs → register ACTIVE/INACTIVE callbacks → start → optionally `ping_router_start`). Its serial protocol is line-delimited JSON prefixed `HMS:` outbound and `HMSCMD ` inbound, deliberately sharing the console with normal ESP logs; `main/web_serial_monitor.c` and `tools/web_serial_monitor.html` are the two halves and must be changed together. LED behaviour and Web Serial period are Kconfig options in `main/Kconfig.projbuild`.
- **`connect_rainmaker`** — the radar result reported as RainMaker cloud params (`someone_status`, `move_status`, `move_threshold`, …), with threshold calibration persisted to NVS. Heaviest dependency set: `main/idf_component.yml` pulls six components straight from a pinned esp-rainmaker git SHA, so first build is slow and needs network. Uses a custom `partitions.csv`.


## Who you're talking to

Computer science intern, background in fullstack web development (React, JavaScript,
TypeScript, Node.js). New to: embedded systems, C/C++, Python, Linux, Raspberry Pi,
microcontrollers, ESP-IDF, FreeRTOS, networking, system design. Struggles with
information overload and rabbit holes.

Response rules they've asked for:

- Lead with the direct answer in 1 to 3 sentences. Detail after, only if it changes
  what they should do.
- Under ~250 words unless they ask for depth or the output is code.
- Spell out every acronym on first use, every response. "Channel State Information
  (CSI)", not "CSI".
- Define jargon in the same sentence you use it.
- No corporate language. No em dashes. No "it's not X, it's Y" phrasing.
- Ask before answering when the request depends on project state you don't have, or
  when hardware you can't verify changes the answer.
- **Do not write or modify code without explicit approval.** Design and discuss first.

## The project

Detect and roughly locate one human occupant in a room by measuring how their body
disturbs WiFi signals between fixed ESP32 nodes, then show the result as a dot on a
dashboard. Research experiment for an internship. Accuracy is not the point;
understanding feasibility is. A secondary goal is evaluating whether `peat`, a mesh
coordination protocol, is useful as the layer that distributes the result.

Deliverables: documentation, a demo where a person moving shows as a moving dot, and a
written conclusion on whether the approach is viable.

### Hardware

- 4x Seeed Studio XIAO ESP32-S3, each with a 2.4 GHz 6 dBi rod antenna
- Raspberry Pi 5, 16 GB
- Windows 11 laptop running WSL2 (Windows Subsystem for Linux)

### Data flow

```
[Tx ESP32] ─┐
[Tx ESP32] ─┼─ ESP-NOW frames ─▶ [Rx ESP32] ─USB serial─▶ [Pi] ─QUIC─▶ [laptop] ─HTTP─▶ [browser]
[Tx ESP32] ─┘                     esp-csi +               room_locate.py   peat mesh    React
[Tx ESP32] ─┘                     esp-radar               + peat-room-node
```

Four transmitters send ESP-NOW frames at 100 Hz on channel 11. The receiver runs
esp-csi and esp-radar to produce per-link motion numbers, and emits one JSON line at
about 10 Hz over USB serial. The Pi runs `room_locate.py` which computes a position and
pipes JSON to `peat-room-node`, a Rust program written by a teammate, which writes the
room document into the peat mesh. The laptop holds a replica. A route on the laptop's
peat node serves that document over HTTP to a React app in the browser.

**The mesh is deliberately load-bearing.** The web server lives on the laptop, not the
Pi, so the position has to sync across peat before the browser can see it. Unplugging
the network mid-demo freezes the dot, which is the proof the mesh does work.


### Room geometry

Room is 146 inches (3.71 m) along X by 104 inches (2.64 m) along Y. Origin is the corner
nearest Tx1, on the wall **opposite** the Rx, so X = 3.71 is the Rx wall with the receiver
halfway along it. X runs the long dimension, Y the short one. Landscape was chosen because
the dashboard renders on a laptop screen and a 146x104 canvas fills it naturally.

Confirmed physically 2026-08-31: every MAC below was read off the board it is taped to.
That closes the old "which board is Tx3" question.

| Node | MAC | X (in) | Y (in) | X (m) | Y (m) |
|---|---|---|---|---|---|
| Rx + Pi | none | 146 | 52 | 3.71 | 1.32 |
| Tx1 | `1a:00:00:00:3d:a8` | 0 | 0 | 0.00 | 0.00 |
| Tx2 | `1a:00:00:00:3d:d4` | 0 | 104 | 0.00 | 2.64 |
| Tx3 | `1a:00:00:00:c9:60` | 126 | 104 | 3.20 | 2.64 |
| Tx4 | `1a:00:00:00:c9:74` | 126 | 0 | 3.20 | 0.00 |
| Room extent | | 146 | 104 | 3.71 | 2.64 |

This order does not match `g_tx_macs` in `csi_recv_slave/main/app_main.c`, which lists
`c9:74` before `c9:60`. That array only decides the link index in firmware log lines. The
receiver, `room_locate.py` and the frontend all match on MAC, so the mismatch changes
nothing. Do not "fix" it by editing one side alone.

Tx1 and Tx2 sit flat against the far wall. Tx3 and Tx4 stand 126 inches along X, pulled
20 inches in from the Rx wall so the receiver has room in the middle of it.

Nine taped ground-truth spots, numbered in columns: 1, 2, 3 nearest the Rx wall, then
4, 5, 6, then 7, 8, 9. Within a column the numbers run downwards, 1 at the top.

```
  Y
 104  +[Tx2]-------------------------------[Tx3]--+
      |                                          |
  78  |        7         4         1             |
      |                                          |
  52  |        8         5         2           [Rx]
      |                                          |
  26  |        9         6         3             |
      |                                          |
   0  +[Tx1]-------------------------------[Tx4]--+
      0       36.6      73.2      109.8    126  146   X
```

| Spot | X (in) | Y (in) | X (m) | Y (m) |
|---|---|---|---|---|
| 1 | 109.8 | 78.0 | 2.79 | 1.98 |
| 2 | 109.8 | 52.0 | 2.79 | 1.32 |
| 3 | 109.8 | 26.0 | 2.79 | 0.66 |
| 4 | 73.2 | 78.0 | 1.86 | 1.98 |
| 5 | 73.2 | 52.0 | 1.86 | 1.32 |
| 6 | 73.2 | 26.0 | 1.86 | 0.66 |
| 7 | 36.6 | 78.0 | 0.93 | 1.98 |
| 8 | 36.6 | 52.0 | 0.93 | 1.32 |
| 9 | 36.6 | 26.0 | 0.93 | 0.66 |

All nodes mounted at the same height, around 1.2 m, antennas vertical. Deliberately no
finer than a 3x3 grid, because expected error is on the order of a metre and a tighter
grid would measure nothing resolvable.

**The two unit conventions must never coexist.** `config.json` is metres only. Inches
appear only in physical setup notes like this one.

**The geometry lives in two files and nothing checks that they agree.**
`python/room_locate/config.json` and `frontend/vite-project/src/config/room.ts` both hold
the same node positions and the same nine spots. Change one, change the other.

**Why Tx3 and Tx4 sit 20 inches off the Rx wall.** A weighted average can only land
inside the shape formed by the four transmitter positions. With those two boards only 20
inches from the far corners of the Rx wall, at X = 126 rather than X = 97, the column of
spots nearest the Rx sat outside that shape and was unreachable no matter how the
estimator was tuned. A synthetic tuning run confirmed it: error was worst on the row
nearest the Rx and best on the far row, and the sweep picked `stretch = 1.0` because
stretch pushes away from the Rx, which is the wrong direction for exactly the spots
already worst. All nine spots now fall inside the transmitter box.

**Watch on power-up.** Tx3 and Tx4 now sit about 55 inches from the Rx diagonally. If
their `rssi` reads stronger than roughly -35 dBm the receiver may be saturating, which
flattens the variation the algorithm depends on. Fix by dropping transmit power in
firmware for all four, so the links stay comparable to each other.

## Data shapes

### Rx firmware output (input to room_locate.py)

Every line carries a `PRESENCE:` prefix before the JSON:

```
PRESENCE:{"t":351498442,"calibrating":0,"calib_phase":"none","calib_remaining":0,"links":[{"mac":"1a:00:00:00:3d:a8","alive":1,"present":0,"moving":0,"wander":0.003308,"jitter":0.002819,"rssi":-44,"age":1}]}
```

The prefix exists so the JSON survives sharing a console with ordinary ESP-IDF logs. It
is built by the `snprintf` block near the end of `csi_recv_slave/main/app_main.c`.

**`t` is MICROseconds, despite the name.** `report_once` writes
`esp_timer_get_time()` straight into the field, and that returns microseconds. Confirmed
2026-09-02 against two live values (1371731435 reads as 22 minutes of uptime, which
fits; as milliseconds it would be 16 days). `room_locate.py:build_frame` divides by
`US_PER_MS` on the way in, so `Frame.t_ms` and everything downstream of it really are
milliseconds. **Captures on disk hold the raw microsecond value**, which is correct,
because replay goes through the same parser.

Left unfixed in firmware on purpose: a reflash forces a recalibration, and the wire
shape has more than one parser on the other end. If it is ever fixed there, the divide
in `build_frame` has to go at the same moment.

The bug it caused: `JsonSink` throttles on `est.t_ms`, so a `write_hz` of 2.0 was
comparing a 500 ms interval against a microsecond clock. The throttle never fired and
room documents went out at the full 10 Hz Rx rate. Fixed by the divide.

It restarts near zero on boot, so `t` going backwards is a reliable reboot detector for
the host. `wander` is the motion number the algorithm uses. `present` and `moving` are
the firmware's own verdicts and are currently ignored.

**Two payloads can share one line.** On connect, bytes left in the XIAO's USB
Serial/JTAG FIFO from before anything was draining the port arrive spliced onto the
first live line, newline and all missing. Observed 2026-09-02 with two payloads whose
`t` values were 192 seconds apart, which rules out a live buffer overrun. The host
splits on the `PRESENCE:` marker rather than assuming one frame per line, so whichever
half survived is still used.

### Room document (output of room_locate.py, input to peat-room-node)

```json
{"room_id":"lab-room-1","t":14500,"occupied":true,"x":2.79,"y":1.98,"radius":0.25,"baseline":{"1a:00:00:00:3d:a8":0.003149},"links":{"1a:00:00:00:3d:a8":{"alive":true,"wander":-0.000107,"rssi":-50,"excess":0.0,"weight":0.0}}}
```

One line per document, newline delimited, on stdout, about 2 per second.

- `x`, `y`, `radius` in metres. Meaningless when `occupied` is false.
- `baseline` and `links` always carry the same four MAC address keys.
- `wander` can be slightly negative. `excess` clamps at zero.
- A dead transmitter reports `alive: false` with zeros. Keys never disappear at runtime.
- Each link runs raw to derived: `alive`, `wander`, `rssi`, then `excess`, `weight`.

The shapes differ on purpose. The Rx output is a measurement; the room document is an
interpretation. If the estimator is swapped for something else, the room document shape
does not change, so the Rust node and React app do not change either.

## The algorithm

Weighted centroid. Not distance-based, and nothing in it measures range.

1. `excess` per link = `wander` minus that link's empty-room baseline, clamped at 0
2. `weight` per link = `excess` raised to the `sharpness` power, normalized to sum to 1
3. position = weighted average of the four transmitter (x, y) positions
4. stretch: `rx + stretch * (position - rx)`, counteracting the pull toward the middle
5. clamp inside the room walls
6. exponential moving average against the previous position, weight `smoothing`
7. occupancy gate: total `excess` below `gate` means the room reads empty

`radius` comes from how spread the weights are. One dominant link means a small circle;
four equal weights means the estimator learned nothing, so a large one.

**Why RSSI is not used for distance.** Received Signal Strength Indicator is measured on
a fixed transmitter-to-receiver link. Both ends are bolted to the floor, so RSSI reports
link health, not the occupant's distance from anything. It is kept in the document as a
diagnostic for loose antennas and browned-out nodes.

**Known limitations, all of which belong in the writeup.**

- One occupant only. Two bodies cannot be separated from four scalar numbers.
- No range along a link. A disturbed link puts the person somewhere on an ellipse with
  the transmitter and receiver as focal points, not at a point.
- The estimate can only land inside the shape formed by the four transmitter positions.
  Moving Tx3 and Tx4 to X = 20 inches brought all nine spots inside that shape, but the
  limitation itself remains: nothing can be reported behind the Rx wall or outside the
  transmitter box.
- `confidence_radius` divides by the configured transmitter count, not the live count.
  With a dead link the circle reads slightly too confident.
- All four links dying is indistinguishable from an empty room. The gate trips and the
  document says `occupied: false`. A loose USB cable will look like nobody home.

## Files

Everything is one repository. Python at `examples/wifi_motion/python/room_locate/`,
firmware at `examples/wifi_motion/firmware/` in three ESP-IDF projects: `csi_send_tx`,
`csi_recv_slave` (the modified receiver), and `csi_recv_rx` (unmodified diagnostic).

- `room_locate.py` — the locator. Pure transform functions, one `Locator` class holding
  the smoothed position, `Config` and `Estimate` dataclasses, serial and replay
  iterators, two sinks. One file on purpose.
- `record.py` — labeled recorder. Stamps a ground-truth spot number onto each frame.
  Labeled mode starts paused; type a spot number to begin, `p` to pause, `q` to stop.
  Writes one line per payload, so a spliced line lands in the capture as two frames.
  Lines that are not payloads (ESP-IDF logs, the ROM boot banner) go through verbatim,
  so a capture keeps the console context; a payload that nothing could be recovered from
  is also kept verbatim. Parsing and serial framing are imported from `room_locate.py`
  rather than duplicated, since the earlier duplicate copies drifted and both broke.
- `tune.py` — two-stage tuner. Stage one picks `gate` from an empty-room capture, stage
  two sweeps `sharpness` and `stretch` against labeled data and reports mean error in
  metres per combination plus a per-spot breakdown.
- `config.json` — room geometry, transmitter positions, baselines, taped spots, and
  every tuning knob. Tuning never edits code. `Config` carries a `spots` field so
  `tune.py --write` round-trips it instead of deleting it.

Design choices made for debuggability, worth preserving:

- `Estimate` carries every intermediate (`excess`, `weights`, pre-stretch `centroid`,
  raw firmware readings) so a wrong dot is diagnosed by printing one object.
- `Estimate.explain()` prints one aligned line per update with the dominant link starred.
- Diagnostics always go to stderr, so `--emit` can be piped safely.
- Live and replay produce identical `Frame` objects, so there is one code path.
- `parse_line` classifies every line as `frame`, `noise` or `damaged`, and `_iter_parsed`
  tallies the three separately. **Only `PRESENCE:` lines are data**, so noise needs no
  log format enumerated: ESP-IDF logs at any level, ANSI colour escapes, the ROM boot
  banner and panic backtraces all fall out as noise on their own. This replaced a rule
  that counted every non-JSON line as a failure, which buried one real fault under a
  thousand ordinary warnings. Do not go back to pattern-matching the log format.
- Damaged lines are echoed verbatim and never suppressed, only paced to one per second.
  A line whose payloads do not all decode counts as damaged even when one of them did,
  so a partial recovery still shows up.
- `iter_lines_or_idle` reads `in_waiting` bytes per call rather than using pyserial's
  `readline()`, which is `io.IOBase.readline()` and issues one `read(1)` syscall per
  byte. It yields `None` on a read timeout so `record.py` can drain its console commands
  while the port is silent.

## Pi setup

Pi is headless. User `kane`, hostname `raspberrypi`.

```
/home/kane/csi-locate/
├── room_locate.py
├── record.py
├── tune.py
├── config.json
└── data/
    ├── empty-2026-08-27.jsonl
    └── spots-2026-08-27.jsonl
```

`mkdir -p ~/csi-locate/data` to create it. Add `data/` to `.gitignore`; a five-minute
capture is about 3,000 lines.

Name every capture with a date and what it is. Captures get repeated, and after a node is
bumped or baselines are redone an old file is worthless but otherwise indistinguishable.

Copying files, run from the laptop:

```bash
scp room_locate.py record.py tune.py config.json kane@raspberrypi:~/csi-locate/
```

```bash
scp -r kane@raspberrypi:~/csi-locate/data ./
```

If `raspberrypi` does not resolve, try `raspberrypi.local` or find the IP with `ip addr`
on the Pi. Set up `ssh-keygen` then `ssh-copy-id kane@raspberrypi` to stop typing the
password. Run recordings inside `tmux` so a dropped SSH session does not kill a capture
partway through.

Expect environment problems on the first run, since none of this has executed on the Pi:
`pyserial` may not be installed, `/dev/ttyACM0` may be a different device path, and the
user may not be in the `dialout` group needed to read a serial port.

### Commands

Run from `~/csi-locate`.

```bash
python3 record.py --serial /dev/ttyACM0 --out data/empty-2026-08-27.jsonl
```

```bash
python3 record.py --serial /dev/ttyACM0 --out data/spots-2026-08-27.jsonl --labeled
```

```bash
python3 tune.py --gate data/empty-2026-08-27.jsonl --position data/spots-2026-08-27.jsonl
```

```bash
python3 tune.py --gate data/empty-2026-08-27.jsonl --position data/spots-2026-08-27.jsonl --write
```

```bash
python3 room_locate.py --replay data/spots-2026-08-27.jsonl
```

```bash
python3 room_locate.py --serial /dev/ttyACM0
```

```bash
python3 room_locate.py --serial /dev/ttyACM0 --emit | peat-room-node publish
```

`--calibrate` is redundant when `tune.py --gate` is used, since that measures baselines
from the capture file. Recording first is better anyway, because the file is reusable.

The pipe connects Python's stdout to the Rust program's stdin. Only one process can hold
a serial port open, so Python owns `/dev/ttyACM0` and the Rust node must not also try to
open it.

## Web UI architecture

Settled shape. The earlier idea of using the `peat-transport` crate is **wrong and
abandoned**. That crate is read-only with fixed endpoints (`/nodes`, `/cells`,
`/beacons`) and cannot return an arbitrary room document. A plain Axum server is added
directly to `peat-room-node` instead. Axum is the framework `peat-transport` happens to
be built on; the crate itself is not used.

Same binary runs on both machines with different flags:

- **Pi:** reads JSON Lines from stdin, writes each document into the peat mesh
- **Laptop:** subscribes to the mesh, holds the current document in memory, serves it
  over HTTP

The web server is on the **laptop, not the Pi**, deliberately. That forces the position
to sync across peat before the browser can see it. Unplugging the network mid-demo
freezes the dot, which is the demonstration that the mesh does real work. A server on the
Pi would prove only that a Pi can serve a web page.

### Data path, two independent phases

Page load, once:

```
browser requests localhost:8080
  -> Axum reads dist/index.html off disk, sends it
  -> browser requests the JS bundle, Axum sends that too
  -> browser executes it, React mounts, dashboard renders empty
```

Update loop, twice per second, forever:

```
Pi: room_locate.py --emit -> stdin -> peat-room-node writes the document
  -> peat replicates over QUIC (each node writes locally; the mesh reconciles;
     no node sends a message to a recipient)
  -> laptop's peat-room-node updates its in-memory copy
  -> React calls fetch('/api/room')
  -> Axum handler reads that in-memory copy, serializes to JSON
  -> React setState, dot moves
```

`dist/` plays no part in the update loop. The mesh plays no part in page load. Two
unrelated jobs sharing a port.

HTTP has no way for a server to push, so every transfer starts with the browser asking.
That is why polling is the mechanism. WebSockets would change that and are **out of
scope**; build polling.

### Single port versus two ports

Both have identical runtime performance and identical dot smoothness. The data path is
the same either way.

- **Two ports during development.** Vite on 5173 serving React with hot reload, Axum on
  8080 serving only `/api/room`. Edit-to-see is about 200 ms. Requires a CORS header
  allowing `localhost:5173`.
- **Single port for the demo.** Axum serves both `dist/` and `/api/room` on 8080. No
  CORS. One process to launch. Costs `npm run build` plus a refresh per UI edit, so 5 to
  15 seconds each time.

Plan: two ports while building, then build the single-port version once the UI stops
changing, so the presentation has one thing to launch.

Dot smoothness at 2 Hz comes from three knobs, none related to this choice: `smoothing`
in `config.json`, a CSS `transition: transform 500ms linear` on the dot element, and
optional client-side interpolation. The CSS transition is one line and does most of the
work. Do that first.

`ServeDir` resolves `"dist"` relative to the working directory at launch, not to the
binary's location, so launching from the wrong folder breaks file serving while
`/api/room` keeps working. Use `cargo build --release` for the demo.

## peat-room-node, as actually deployed

**No Rust work is needed.** The earlier sketches in this file (written 2026-08-26,
`MeshHandle` / `write_room` / `subscribe_room`) were never checked against real source
and are deleted. The binary already does everything the plan called for.

**The source tree on this machine is older than the binaries in use.** Both report
version `0.9.0-rc.21`, so `--version` cannot tell them apart. Read the binaries, not
`Desktop/peat/examples/peat-room-node/src/`. Confirmed 2026-09-02 by pulling strings out
of `Desktop/peat binaries/peat-room-node-aarch64-linux`:

| | source tree | deployed binaries |
|---|---|---|
| `--source` values | `serial:`, `replay:`, `synthetic` | `stdin`, `replay:`, `synthetic` |
| frame shape | the `PRESENCE:` shape | the room document shape |
| HTTP | none | `/api/room`, `--http`, `--ui-dir` |
| bad-line counter | `N unparseable frame(s) so far` | `N unparseable line(s) so far` |

Consequences that matter:

- **The deployed node cannot open a serial port at all.** `tokio_serial` is not linked
  in. `room_locate.py` owns `/dev/ttyACM0`, and there is no way for the two to fight over
  it.
- Its stdin source is documented in its own help as "JSON lines from the estimator", and
  its struct fields are `room_id`, `occupied`, `x`, `y`, `radius`, `excess`, `weight`.
  That is the room document, so the shape in Data shapes above is the contract.
- It knows nothing about the `PRESENCE:` prefix, which is correct. Nothing on the Rust
  side should ever learn about it.
- `--source stdin` is the default, so the pipe needs no `--source` flag and there is no
  `--stdin` flag to pass.
- A frame carrying `room_id` is keyed by it, and `--room` is only a fallback. The node
  logs `frames are for lab-room-1, not room-a` and drops the placeholder, which is
  normal, not an error.

To find out what the deployed node accepts, run `peat-room-node publish --help` on the
Pi. Do not quote the source tree.

## The Rx firmware detector (csi_recv_slave)

Folded in from the former `docs/FIRMWARE_NOTES.md`, deleted 2026-08-26. The full 585-line
original is recoverable with
`git show 9faf44f:examples/wifi_motion/docs/FIRMWARE_NOTES.md`. General Channel State
Information (CSI) theory, the chip-family forks, and gain compensation are already
covered in the sections above. What follows is the part specific to this project,
verified on hardware 2026-08-13.

### Multi-peer wiring

Three pieces, all required together:

- `esp_radar_new_peer(mac, &handle)` once per transmitter, called after
  `esp_radar_init()` and **before** `esp_radar_start()`. Start allocates ring buffers for
  every peer it finds.
- `dec_config.wifi_radar_cb_ex` instead of `wifi_radar_cb`. Only the `_ex` form carries
  the source MAC, and without it there is no way to tell two links apart.
- `csi_config.filter_mac` left at its broadcast default. Setting it selects a single
  transmitter, the opposite of what multiple links need.

`esp_radar_init()` always creates a default peer from `filter_mac`, so leaving it
broadcast leaves a catch-all peer registered. It cannot be removed, exact-match peers win
over it so it never steals a real link's frames, but it does absorb every other frame on
the channel and run a full detection pipeline over ambient Wi-Fi. That is the source of
the `Timestamp delta out of range` chatter in normal operation. `wifi_radar_cb_ex` fires
for it too, so the callback must drop MACs it does not recognise.

Debugging tip: `First frame detected (peer=...)` names the peer. If that only ever prints
`ff:ff:ff:ff:ff:ff`, the MAC table does not match what the transmitters are sending.
Check each board's boot line rather than guessing.

### Calibration lead-in

`esp_radar_train_stop_ex()` returns two thresholds derived very differently.
`wander_threshold` is a mean and is well behaved. `jitter_threshold` is a running
maximum and only ever increases, so any disturbance during training raises it
permanently. Calibration starting the instant you press the button records you walking
out. Observed results were 0.350 then 0.091 against a link that actually sits at 0.004
to 0.012, which made `moving` arithmetically unreachable.

Hence the three-phase pass, `CALIB_IDLE` to `CALIB_LEADIN` to `CALIB_TRAINING`. The
lead-in exits on two conditions, the countdown finishing and `all_links_alive()`. A bare
timer starts training into a dead link on a cold boot, where the first CSI frame does not
arrive for about 600 ms. Capped at `CALIB_LEADIN_MAX_SECONDS` so one dead transmitter
delays calibration rather than blocking it.

### wander is not restorable from NVS

The most surprising limitation. `wander` is the minimum distance from the current
waveform to up to 10 reference waveforms recorded during training. Those references live
in `peer->cal`, allocated only inside `esp_radar_train_start_ex()` and never persisted.

On any boot that restores thresholds from non-volatile storage (NVS) and skips
calibration, `peer->cal` is `NULL` and **`wander` reads exactly 0.000000 forever**.
Presence silently degrades to jitter only.

This failure is invisible from outside. The boot banner prints valid thresholds with no
warning, links report `alive:1`, `PRESENCE:` lines keep flowing at 10 Hz, and `present`
still toggles. The only symptom is a `wander` of exactly zero.

So: press **BOOT** after every reboot, or make calibration unconditional. Anything that
resets the board triggers it, including a host opening the serial port, since DTR/RTS
assertion on USB Serial/JTAG can reset the chip.

### Rate, and why 20 Hz breaks detection

`esp-radar` treats `csi_recv_interval` (default 10 ms) as a declared rate, not a
decimator. Nothing throttles incoming frames; the value only sizes the detection window:

```
handle_window = (csi_handle_time / csi_recv_interval) * 2 = (200 / 10) * 2 = 40
```

A window is released at 400 ms or 20 frames, then discarded if it holds fewer than 13
frames. At 20 Hz, 400 ms is 8 frames, so every window is thrown away, the radar callback
never fires, `wander` and `jitter` stay at 0.0, and calibration collects nothing. The
floor is about 33 Hz to clear the size check and about 50 Hz for the clean path.
Separately, `strict_ts_limit` is 100 ms, so at 20 Hz a single dropped frame clears the
window outright.

If the rate ever has to come down, `csi_recv_interval` must come up to match. 50 Hz pairs
with `csi_config.csi_recv_interval = 20`. Changing one without the other reproduces the
failure above.

Serial bandwidth is not the constraint it once was. `csi_recv_slave` sends two floats and
two booleans per link at 10 Hz, roughly 2.5 KB/s. The raw CSV path in `csi_recv_rx` is a
different story: at 100 Hz with two transmitters it is about 260 KB/s and drops bytes, so
power a transmitter down before reflashing the receiver with the diagnostic build.

### Two more traps

`RADAR_WINDOW_LEN` counts radar updates, not packets. The callback fires once per window
flush, roughly every 10 frames, about 10 Hz at a 100 Hz transmit rate. It is set to 10,
so the smoothing window is about 1 second.

The `*_sensitivity` multipliers are named for what they do but not scaled for it. The
test is `value * sensitivity > threshold`, so it trips when `value > threshold /
sensitivity`. `0.20` means trigger at 5x the calibrated baseline, and a larger
sensitivity lowers the bar. They are also persisted, seeded at `app_main()` then
overwritten from the stored blob, so a reflash keeps the old value. Changing a default
needs `idf.py erase-flash`, which also clears the thresholds and forces a recalibration.

The thresholds are not in the `PRESENCE:` line, so a host cannot tell how close a metric
came to tripping, only whether it did. They are logged at boot and after each calibration
pass. Adding them to the JSON is tempting and cheap, but the line shape is a consumed
interface with more than one parser on the other end.

## Running the two peat nodes

Verified working 2026-09-01. Both machines run `peat-room-node 0.9.0-rc.21`. Check with
`--version` before debugging anything, because a version mismatch between the two would
not announce itself.

The binary is at `/usr/local/bin/peat-room-node` on the Pi and `~/.local/bin/` in WSL2.
Global flags go **before** the subcommand, subcommand flags after. `--http` takes an
optional value, so always give it an address: `--http watch` swallows `watch` as the
value and leaves no subcommand.

Pi, publisher:

```bash
peat-room-node --storage ~/.peat/pi-store --identity ~/.peat/pi.key --name pi-room-a --bind 0.0.0.0:39100 publish --source synthetic --room lab-room-1
```

Swap `--source synthetic` for the real pipe once the hardware is up. `--source stdin` is
the **default**, so the Python side never needed any Rust work:

```bash
cd ~/csi-locate && python3 room_locate.py --serial /dev/ttyACM0 --emit | peat-room-node --storage ~/.peat/pi-store --identity ~/.peat/pi.key --name pi-room-a publish --tee ~/csi-locate/data/demo.jsonl
```

Laptop, watcher plus dashboard server. Each node prints its own id at startup; the
watcher needs the Pi's:

```bash
peat-room-node --storage ~/.peat/watch-store --identity ~/.peat/laptop.key --name laptop --peer <PI_NODE_ID_HEX>@192.168.1.140:39100 --http 127.0.0.1:8080 watch
```

Traps, all of them hit on 2026-09-01:

- **Use the Pi's LAN address, not a hostname.** From inside WSL2, `raspberrypi.local`
  resolves to `192.168.1.1`, which is the router. `raspberrypi` resolves correctly to
  `192.168.1.140`, but the raw address avoids the question entirely.
- **Do not use `--mdns`.** WSL2 sits behind its own network adapter, so the laptop has to
  dial out to the Pi. The reverse direction does not work without port forwarding.
- **`--storage` omitted means a temp directory discarded on exit.** Always pass one.
- **`--identity` defaults to `peat-room-node.key` in the working directory.** Launch from
  a different folder and the node silently generates a new id, which breaks every
  `--peer` pointing at the old one. Pass an absolute path.
- **Stale rooms replicate, and deleting them locally does not work.** A `room-a` document
  left in `laptop-store` from an earlier session synced to the Pi the moment the two
  connected, after which `/api/room` refused to serve at all, because it serves one room
  and the node then held two. The peer restores whatever you delete on one side, so both
  stores have to be clean at the same time. This is the mesh working correctly, and it
  belongs in the writeup: nodes reconcile state rather than sending messages to each
  other, so a local delete is only a local absence.

`peat-room-node --help` and `peat-room-node publish --help` are the reference. `--tee`,
`--dwell-empty-ms`, `--min-move-m` and `--move-interval-ms` all change how the demo looks
and are documented there. `--tee` in particular writes every frame it receives to a file,
so a demo run doubles as a recording.

## Status

Done:

- ESP firmware. **All four transmitters are flashed and confirmed visible to the Rx.**
  The Rx firmware was modified to handle the two additional nodes. This retires the
  biggest hardware risk in the project.
- `room_locate.py`, `record.py`, `tune.py`, `config.json` with all nine `spots` filled in
- The `PRESENCE:` prefix bug in `room_locate.py` and `record.py`, fixed 2026-08-31. Both
  strip the prefix before testing for JSON, so real frames now parse.
- Room geometry confirmed against the physical room 2026-08-31 and written into both
  `config.json` and the frontend's `config/room.ts`. No placeholder MACs remain.
- Python tooling copied to `~/csi-locate/` on the Pi and checksum-verified 2026-09-01.
- **The whole chain runs end to end on synthetic data, 2026-09-01.** Pi publisher, QUIC
  replication, laptop watcher in WSL2, HTTP route, React dashboard, moving dot. Commands
  are in Running the two peat nodes above.
- HTTP route. It never needed writing. `peat-room-node --http` already serves
  `/api/room`, and `--ui-dir` takes the built assets, which settles the single-port
  question as well.
- React dashboard, live against the real endpoint. `vite.config.ts` proxies `/api` to
  `127.0.0.1:8080`, which keeps the request same-origin so no CORS header is needed.
  `.env.development` now holds `VITE_MOCK=0`; setting it back to 1 returns the entire UI
  to fixtures with no backend at all, which is the fallback if the mesh dies mid-demo.
- `adaptResponse` in `api/client.ts` needs no work. The endpoint already returns the
  frontend's `RoomDoc` shape, including `roomId`, `links` as an array, and a `mesh` block.
- **Serial reading and line classification, rewritten 2026-09-02** after the first live
  one-link run on the Pi. Four changes, all in `room_locate.py` with `record.py` now
  importing them: three-way `frame`/`noise`/`damaged` classification, the microsecond
  `t` divide, `PRESENCE:` marker splitting with `raw_decode`, and chunked reads with
  `reset_input_buffer()` on open. Details in Files and Data shapes above.
- **The first live run reached the mesh, 2026-09-02.** One transmitter, `links=1/4`, and
  `peat-room-node` published `lab-room-1 -> occupied (estimator) at (0.00, 0.00)`. That
  position is correct for a single link: one weight of 1.0 puts the centroid exactly on
  Tx1. So the Pi half of the chain now works on real CSI, not synthetic.

Not done:

- No real recorded data. Collection slipped from 2026-08-26 and still has not happened.
  This is the only part of the project that cannot be reconstructed later.
- **All four transmitters have never run at once through the Python tooling.** Only the
  one-link test of 2026-09-02.
- The dashboard has never rendered a real measurement.
- The unplug demo, freezing the dot by cutting the network, has not been rehearsed.
- Presentation and end-of-internship documentation.

Known bugs:

- **The synthetic generator emits transposed coordinates.** It reports the occupant at
  `x: 2.639, y: 3.71`, which is the room's two extents swapped. The room is only 2.64 m
  along Y, so the dot renders above the back wall. The map is not at fault: `toSvgY` in
  `lib/coords.ts` flips against a floor computed from `heightM`, and 3.71 projects off
  the top of the plot. Real data cannot do this, because `clamp_to_room` in
  `room_locate.py` holds the estimate inside the walls. Do not add clamping to the
  frontend, because it would hide a genuine upstream fault.
- ~~`peat-room-node` intermittently reports unparseable frames.~~ **Misattributed, and
  fixed 2026-09-02.** The counter was `room_locate.py`'s (`unparseable so far: 1200`),
  not the Rust node's, which never complained once and published normally. The count was
  almost entirely ordinary `W`-level chatter from `esp_radar` and `csi_detection_task`,
  which the old rule counted as failures. Note the level: a regex on `^I \(` would have
  matched none of it, which is why classification now runs the other way round. See the
  debuggability list under Files.
- The watcher logs `skipping undecodable room document: payload is not a RoomStatus JSON
  object` at startup and occasionally after. Harmless so far, since the room still
  renders. Unexplained.

All error numbers so far, about 1.26 m mean, come from a synthetic capture with an
invented disturbance model. They prove the tuner runs. They are **not** a prediction of
real accuracy and must not be quoted as a result.

## Open decisions

Settled 2026-08-26: single-port versus two-port, polling over WebSockets, and that
`peat-transport` is not used.

Settled 2026-08-31: coordinate orientation, which MAC is which transmitter, and the exact
Tx3 and Tx4 offset. See Room geometry above. The frame changed in the process, so any
coordinate written down before that date is in the old mirrored frame and is wrong.

1. **Fewer than three live links.** Options: dashboard warning, or the locator refuses to
   report occupancy. Related limitation: all four links dying is indistinguishable from
   an empty room, so a loose USB cable reads as nobody home.
2. **Frame rate.** 100 Hz per transmitter on channel 11, untested with four running.
   Adding a frames-per-second counter per link to the Rx JSON would show whether
   collisions cause loss. Lowering to 50 Hz costs a re-tune of esp-radar thresholds, so
   measure before changing, and read the rate section above first.
3. **`confidence_radius` defect.** It divides by the configured transmitter count, not
   the live count, so with a dead link the circle reads slightly too confident. Belongs
   in the writeup either way.

## Gaps

Never verified, worth filling in early:

- Whether the ESP-IDF warning chatter drops once all four transmitters are running.
  `csi_detection_task: Motion detection calculation failed` and `esp_radar: Consecutive
  outliers` fire constantly with one transmitter up, and starved peers plus the
  broadcast catch-all are the likely reason. Measure before reaching for
  `esp_log_level_set`, which would also hide `First frame detected (peer=...)`.
- Whether `rssi` on the Tx3 and Tx4 links reads stronger than about -35 dBm now that
  those nodes sit only about 55 inches from the Rx. Saturation would flatten the
  variation the algorithm depends on.

## Schedule

About 52 clocked hours left, working off the clock as needed. Last day is Friday
2026-09-04. Presentation Tuesday 2026-09-01. Data collection slipped one day from
Wed Aug 26, so everything below moved with it and the weekend absorbs the slip.

- Wed Aug 26: done. Flashed Tx3 and Tx4, confirmed four links. Collection did not happen.
- Thu Aug 27: fix the `PRESENCE:` parsing, set up the Pi, record the labeled dataset
- Fri Aug 28: tune against real data, write position into peat, add the HTTP route
- Sat Aug 29: React dashboard, polling, dot plus error circle plus raw link panel
- Sun Aug 30: screen-record a working demo as insurance, build and rehearse the deck
- Mon Aug 31: buffer for whatever broke, write the results section
- Tue Sep 1: presentation
- Wed to Fri Sep 2-4: documentation

Cut order if behind: error circle becomes a fixed radius, then the estimator falls back
to lighting up the nearest taped spot instead of a continuous dot, then the dashboard
drops the raw link panel. Never cut the data collection session, because without it
there is a demo but no conclusion.
