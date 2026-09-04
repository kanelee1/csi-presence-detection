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

`wifi_motion/firmware/csi_recv_raw` stays in the tree **unmodified**, as a raw-CSI diagnostic build — reflash the receiver with it and use `examples/get-started/tools/csi_viewer.html` when the on-device verdicts need checking against real waveforms. Do not debug the verdict from the verdict.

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

**The system is meant to be set up by other people in other rooms.** Room size, node
coordinates and the ground-truth grid are all configuration, never code. Someone
replicating this measures their own space, edits two config files, recalibrates, and runs
the same firmware and the same tooling. Nothing in the estimator, the firmware or the
dashboard assumes this room's dimensions or this room's four corners. Room geometry below
is the procedure; the numbers there are one worked example.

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

**Nothing about the room is hardcoded.** Geometry is data, not code. It lives in two
config files, and every consumer reads whatever they say, so the same firmware, the same
`room_locate.py` and the same dashboard run in any rectangular room once someone fills in
their own numbers. That is a design goal, not an accident. The deliverable is a system
another person can reproduce, not one that works in a single lab.

- `python/room_locate/config.json` feeds the locator, the recorder and the tuner
- `frontend/vite-project/src/config/room.ts` feeds the dashboard drawing

**Both hold the same node positions and the same spots, and nothing checks that they
agree.** Change one, change the other. That duplication is the biggest hazard for anyone
replicating this.

#### Coordinate frame

Origin is one floor corner, X and Y in metres, both non-negative. Height is ignored
because the estimate is 2D. Which corner is origin does not matter as long as every
number in both files uses the same one. `room` is `[x_extent, y_extent]`, so the origin
corner is always `[0, 0]` and the far corner is `room` itself.

**Metres only in config, inches only in prose.** The two files are metres. Inches appear
only in physical setup notes, because the tape measures here are imperial. The two
conventions must never coexist inside one file.

#### Setting up a different room

1. Measure the floor. The extents go in `room` in `config.json` and `widthM`/`heightM` in
   `room.ts`.
2. Decide where the transmitters go. Read the placement constraint below first, because
   it decides which parts of the floor the system can report at all.
3. Flash the transmitters, then read the MAC each board logs at boot. One binary gives
   every board a distinct `1a:00:00:00:XX:YY` derived from its factory MAC, so the MACs
   come from the hardware and are never chosen. Copy them into three places: `g_tx_macs[]`
   in `csi_recv_rx/main/app_main.c`, `tx` in `config.json`, and `nodes` in `room.ts`.
4. Measure the receiver into `rx`. This one is load-bearing: `stretch_from_rx` pushes
   every estimate away from `rx`, so a wrong value bends every reading in the room.
5. Optionally tape a ground-truth grid and list it in `spots`. Only `tune.py` and the
   dashboard's spot markers read it. Skip it and the demo still works, but there is
   nothing to tune against and no error number to report.
6. Record an empty room, record the grid, run `tune.py`. Baselines, `gate`, `sharpness`
   and `stretch` are all per-room, and none of the values checked in here transfer.
   Commands are under Commands below.

Transmitter count is not fixed at four. `config.tx` is a dict, the frontend `nodes` is an
array, and firmware `LINK_COUNT` is `sizeof(g_tx_macs) / sizeof(g_tx_macs[0])`, so adding
or removing one is a row in that array plus the matching config entries. Below three the
weighted centroid degenerates: with a single live link every weight is 1.0 and the dot
sits exactly on that transmitter.

Node height is not in the config because the estimator never uses it. Mount every node at
the same height, antennas vertical. This deployment uses about 1.2 m.

The radio settings are the part that really is fixed in firmware: channel 11 and HT40 in
both `csi_send_tx` and `csi_recv_rx`. Change one without the other and the receiver
goes silent. Channel is about local interference rather than room shape, so it is worth
revisiting in a noisy building.

#### The placement constraint

**A weighted average can only land inside the polygon formed by the transmitter
positions.** Nothing outside it is reachable no matter how the estimator is tuned, so the
layout decides coverage and the tuning cannot rescue it.

- Transmitters pushed toward the corners cover the most floor. Transmitters clustered
  along one wall leave the opposite side unreachable.
- `stretch` pushes estimates away from `rx`, so spots near the receiver get worse as it
  rises. When those spots are already the worst, the tuner has no good move and settles
  on `stretch = 1.0`. Read that as the sweep telling you the layout is wrong, not the knob.

That is why the earlier layout moved. Two transmitters sat flat against the receiver wall,
putting the nearest column of spots outside the polygon. A synthetic tuning run showed the
signature: error worst on the row nearest the receiver, best on the far row, `stretch`
pinned at 1.0.

#### Watch on power-up

If any link's `rssi` reads stronger than roughly -35 dBm the receiver may be saturating,
which flattens the variation the algorithm depends on. Transmitters close to the receiver
are the ones to check. Fix by dropping transmit power in firmware for every transmitter,
so the links stay comparable to each other.

#### This deployment

What the two config files currently hold: room 3.658 x 2.438 m (144 x 96 in),
transmitters at the four floor corners, and a 3x3 grid at the quarter, half and
three-quarter points of each axis. Treat this as one worked example of the config above,
not as the shape the code requires.

| Node | MAC | X (m) | Y (m) |
|---|---|---|---|
| Tx1 | `1a:00:00:00:3d:a8` | 0.000 | 0.000 |
| Tx2 | `1a:00:00:00:3d:d4` | 0.000 | 2.438 |
| Tx3 | `1a:00:00:00:c9:60` | 3.658 | 2.438 |
| Tx4 | `1a:00:00:00:c9:74` | 3.658 | 0.000 |
| Rx + Pi | none | 1.829 | 1.219 |
| Room extent | | 3.658 | 2.438 |

Spots are numbered in columns, 1, 2, 3 nearest the far X wall, then 4, 5, 6, then 7, 8, 9.
Within a column the numbers run downwards, 1 at the top.

```
  Y
2.44  +[Tx2]------------------------------[Tx3]--+
      |                                          |
1.83  |        7         4         1             |
      |                                          |
1.22  |        8         5         2             |
      |                                          |
0.61  |        9         6         3             |
      |                                          |
0.00  +[Tx1]------------------------------[Tx4]--+
     0.00     0.91      1.83      2.74      3.66   X
```

| Spot | X (m) | Y (m) |
|---|---|---|
| 1 | 2.743 | 1.829 |
| 2 | 2.743 | 1.219 |
| 3 | 2.743 | 0.610 |
| 4 | 1.829 | 1.829 |
| 5 | 1.829 | 1.219 |
| 6 | 1.829 | 0.610 |
| 7 | 0.914 | 1.829 |
| 8 | 0.914 | 1.219 |
| 9 | 0.914 | 0.610 |

Two things here need a tape measure rather than an edit:

- **`rx` is `[1.829, 1.219]`, which is exactly the room centre and exactly spot 5.** A
  receiver cannot occupy the square a person stands on for ground truth. Either `rx` was
  left at a centre default instead of measured, or spot 5 is unusable. The last
  physically confirmed layout (2026-08-31) had the receiver on a wall at `[3.71, 1.32]` in
  a 3.71 x 2.64 m room, which matches neither file now.
- The MAC-to-corner mapping was read off the boards on 2026-08-31, but the corners
  themselves changed in the live-demo reconfiguration. Confirm each board is at the corner
  claimed above before quoting any error number.

The MAC order here does not match `g_tx_macs` in `csi_recv_rx/main/app_main.c`, which
lists `c9:74` before `c9:60`. That array only decides the link index in firmware log
lines. The receiver, `room_locate.py` and the frontend all match on MAC, so the mismatch
changes nothing. Do not "fix" it by editing one side alone.

## Data shapes

### Rx firmware output (input to room_locate.py)

Every line carries a `PRESENCE:` prefix before the JSON:

```
PRESENCE:{"t":351498442,"calibrating":0,"calib_phase":"none","calib_remaining":0,"links":[{"mac":"1a:00:00:00:3d:a8","alive":1,"present":0,"moving":0,"wander":0.003308,"jitter":0.002819,"rssi":-44,"age":1}]}
```

The prefix exists so the JSON survives sharing a console with ordinary ESP-IDF logs. It
is built by the `snprintf` block near the end of `csi_recv_rx/main/app_main.c`.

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
  Those five are the whole set. The firmware's `jitter`, `present` and `moving` are
  deliberately absent: the estimator does not read them and the frontend does not want
  them (see the comment in `types/room.ts`). `room_locate.py` emitted `present` and
  `moving` anyway until 2026-09-04. Captures keep the full firmware payload, so
  nothing is lost by leaving them out here.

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

- One occupant only. Two bodies cannot be separated from a handful of scalar numbers.
- No range along a link. A disturbed link puts the person somewhere on an ellipse with
  the transmitter and receiver as focal points, not at a point.
- The estimate can only land inside the polygon formed by the transmitter positions.
  Nothing outside it is reachable, whatever the tuning says, so any room this is deployed
  in has to place transmitters with the interesting floor inside that polygon. See The
  placement constraint under Room geometry.
- `confidence_radius` divides by the configured transmitter count, not the live count.
  With a dead link the circle reads slightly too confident.
- All four links dying is indistinguishable from an empty room. The gate trips and the
  document says `occupied: false`. A loose USB cable will look like nobody home.

## Files

Everything is one repository. Python at `examples/wifi_motion/python/room_locate/`,
firmware at `examples/wifi_motion/firmware/` in three ESP-IDF projects: `csi_send_tx`,
`csi_recv_rx` (the modified receiver), and `csi_recv_raw` (unmodified diagnostic).

- `room_locate.py` — the locator. Pure transform functions, one `Locator` class holding
  the smoothed position, `Config` and `Estimate` dataclasses, serial and replay
  iterators, and `JsonSink` for the throttled `--emit` stream. One file on purpose. It
  reads baselines and never measures them; that belongs to `tune.py`.
- `record.py` — labeled recorder. Stamps a ground-truth spot number onto each frame.
  Labeled mode starts paused; type a spot number to begin, `p` to pause, `q` to stop.
  Writes one line per payload, so a spliced line lands in the capture as two frames.
  Lines that are not payloads (ESP-IDF logs, the ROM boot banner) go through verbatim,
  so a capture keeps the console context; a payload that nothing could be recovered from
  is also kept verbatim. Line classification and serial framing come from
  `room_locate.py`: `parse_payloads` does the ANSI strip, the `PRESENCE:` split and the
  decode, and `record.py` only decides what to write. That claim used to be half true.
  The primitives were shared but the loop around them was copied, and the two copies
  had already drifted in how they counted damage. Consolidated 2026-09-04.
- `tune.py` — two-stage tuner. Stage one picks `gate` from an empty-room capture, stage
  two sweeps `sharpness` and `stretch` against labeled data and reports mean error in
  metres per combination plus a per-spot breakdown.
- `config.json` — **the file a new user edits.** Room extents, transmitter and receiver
  coordinates, per-link baselines, the taped ground-truth spots, and every tuning knob.
  Tuning never edits code. `Config` carries a `spots` field so `tune.py --write`
  round-trips it instead of deleting it. Its frontend twin is
  `frontend/vite-project/src/config/room.ts`, and the two are not checked against each
  other. See Room geometry.

Design choices made for debuggability, worth preserving:

- `Estimate` carries the intermediates that something reads (`excess`, `weights`, the
  raw firmware readings) so a wrong dot is diagnosed by printing one object. It used to
  carry the pre-stretch centroid too; nothing ever read it, so it was deleted
  2026-09-04. Add an intermediate back when something needs it, not in advance.
- `Estimate.explain()` prints one aligned line per update with the dominant link starred.
- Diagnostics always go to stderr, so `--emit` can be piped safely.
- Live and replay produce identical `Frame` objects, so there is one code path.
- `Frame.links` is a dict keyed by transmitter MAC. It was a tuple, and every consumer
  rebuilt the same MAC index before using it; `collect_raw` existed only to do that
  conversion and is gone. `excess_wander` takes the `Frame` directly.
- `tune.py` parses each capture once and sweeps over the frames in memory. The sharpness
  x stretch grid is 36 cells plus a final pass for the winner, and `replay_errors` used
  to take a path and re-read the file for every one of them. It takes frames now.
- `parse_payloads` is the shared half: one console line in, a kind plus the decoded
  payload dicts out. `record.py` stops there, because it wants the dicts to stamp a
  spot number onto. `parse_line` wraps it and builds `Frame`s, downgrading a line to
  `damaged` when a payload decoded as JSON but was not shaped like a frame.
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

Baselines are measured only by `tune.py --gate`, from a capture file. `room_locate.py`
had a `--calibrate SECONDS` flag that did the same thing off the live port; it was
deleted 2026-09-04 as a second way to do one job. Recording first is better anyway,
because the file is reusable and a live pass is not.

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

## The Rx firmware detector (csi_recv_rx)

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

Serial bandwidth is not the constraint it once was. `csi_recv_rx` sends two floats and
two booleans per link at 10 Hz, roughly 2.5 KB/s. The raw CSV path in `csi_recv_raw` is a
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
- Geometry is fully configuration. `config.json` and the frontend's `config/room.ts` hold
  room extents, node coordinates and the nine spots, and nothing in firmware, estimator or
  dashboard hardcodes a dimension. Both files were confirmed against the physical room
  2026-08-31, then edited for the live demo, so the layout they now describe has **not**
  been re-measured. No placeholder MACs remain.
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
- **The live-demo geometry has never been checked with a tape measure.** `rx` currently
  sits at the room centre, which is also spot 5's coordinates, so at least one of the two
  is wrong. See This deployment under Room geometry.
- **An empty-room recording that is actually of an empty room.** The one the current
  baselines and gate came from was not, and both values are guesses until it is redone.
  This is five minutes of work and it gates every real accuracy number.
- **`config.json` has to be copied to the Pi after any edit.** The Pi runs its own copy
  at `~/csi-locate/config.json`, so a change in the repo does nothing until
  `scp config.json kane@raspberrypi:~/csi-locate/` runs. The 2026-09-04 baseline and
  gate edit has not been copied over.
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
- ~~`JsonSink` went silent for minutes after an Rx reboot.~~ **Fixed 2026-09-04.** The
  throttle compared `est.t_ms` against a deadline built from the previous frame, and
  `t` is uptime, so a reboot restarted it near zero and every frame then failed the
  check until the old uptime came round again. Rebooting after 20 minutes up froze the
  dashboard for 20 minutes. `JsonSink.write` now treats a step back further than one
  interval as a new clock epoch, logs it once, and resyncs. This is the documented
  reboot case, not an exotic one, and anything that resets the board triggers it,
  including a host opening the serial port.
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

**The baselines and the gate in `config.json` are a stopgap, not a measurement.**
Tx1's baseline read `0.141703` against `0.00144`, `0.004473` and `0.016058` for the
other three, roughly 14x the median of the set. `excess_wander` clamps at zero, so a
baseline that high meant Tx1 could never contribute a weight: a four-transmitter rig
was quietly running on three while the document still reported the link alive. The
gate told the same story. `0.08` is `GATE_GRID[-1]`, which `stage_gate` returned as a
fallback when no gate in the grid held false occupancy under 1%, and it reported that
fallback in the same words it uses for a success. Both values come from one capture
that was not of an empty room.

On 2026-09-04, with no capture left on disk to re-measure from, Tx1 was set to
`0.004473`, the median of the other three, and the gate to `0.01`, the `Config`
default. The reasoning for the baseline is that all four boards are identical hardware
at the same height, so a peer median is the least unreasonable guess. It is still a
guess. **Neither number may be quoted as a measurement, and any accuracy figure
computed on top of them is provisional.** Re-record an empty room and run
`tune.py --gate ... --write` to replace both.

Two guards were added at the same time so this cannot recur silently.
`warn_baseline_outliers` in `room_locate.py` logs a warning at startup when any
baseline exceeds `BASELINE_OUTLIER_RATIO` (10x) the median of the set, naming the link
and saying it will contribute nothing; `Config.load` and `tune.py --gate` both call it.
And `stage_gate` now says plainly when it fell back to the loosest gate instead of
claiming it found one that works.

All error numbers so far, about 1.26 m mean, come from a synthetic capture with an
invented disturbance model. They prove the tuner runs. They are **not** a prediction of
real accuracy and must not be quoted as a result.

## Open decisions

Settled 2026-08-26: single-port versus two-port, polling over WebSockets, and that
`peat-transport` is not used.

Settled 2026-08-31: coordinate orientation and which MAC is which transmitter. See Room
geometry above. The frame changed in the process, so any coordinate written down before
that date is in the old mirrored frame and is wrong.

Settled 2026-09-04: geometry is user configuration, not a project constant. Transmitter
placement, room extents and node count come from `config.json` and `room.ts`, and the
docs describe the procedure rather than only this room's numbers. Anything that would
bake a dimension into code is out.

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
