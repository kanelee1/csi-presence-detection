# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

[espressif/esp-csi](https://github.com/espressif/esp-csi) — example firmware and host-side tooling for Wi-Fi Channel State Information on ESP32 chips. There is **no library source here**: the repo is a collection of independent ESP-IDF projects under `examples/`, plus `docs/` (bilingual CSI theory) and `tools/ci/`.

The sensing algorithms live in components pulled from the ESP Component Registry at build time, not in this tree: `esp-radar`, `esp_csi_gain_ctrl`, `esp_wifi_sensing`. Each project's `main/idf_component.yml` pins them; they land in a gitignored `managed_components/`. (`.github/workflows/upload_component.yml` still points at a `components/esp-radar` directory that no longer exists in this checkout.)

Every project is standalone — there is no top-level build. `cd` into a project directory before running `idf.py`.

## Active local project — `wifi_motion/`

There is an ongoing project in this checkout that is **not** part of upstream `espressif/esp-csi`: a human presence + coarse-location experiment on Seeed XIAO ESP32S3 boards, with detection running on-device via the `esp-radar` component and results relayed by a Raspberry Pi.

**The plan was revised on 2026-08-12** — an earlier version streamed raw CSI to the Pi and did all the analysis in Python. That is dropped. `esp-radar` 0.3.4 has a multi-peer API (`esp_radar_new_peer` + `wifi_radar_cb_ex` + `esp_radar_train_*_ex`) giving per-transmitter presence/motion detection with independent calibration per link, so the Python analysis layer was solving a problem the component already solves. Do not resurrect `features.py` / `calibrate.py` / `classify.py`; see "Superseded tasks" in `wifi_motion/TASKS.md`.

The project brief is to understand *what it would take* to map people's locations in a building, and how **peat-mesh** could layer onto it — including across nodes of differing technology. peat is half the brief, not an add-on, and documented infeasibility is an acceptable outcome.

- **Plan — read this first before any `wifi_motion/` work:** `wifi_motion/docs/PLAN.md`
- **Task checklist and current status:** `wifi_motion/TASKS.md`
- **Firmware background** (CSI theory, the shared constants, chip-family forks, the CSV column list, gain compensation, troubleshooting): `wifi_motion/docs/FIRMWARE_NOTES.md`. The two `app_main.c` files keep only brief per-function comments and point here — put new prose in the doc, not in the source.

Shape: **3 ESP32-S3 boards total — 2 TX + 1 RX**, and that count fixes the topology. Two transmitter boards (`wifi_motion/firmware/csi_send_tx`, a copy of `examples/get-started/csi_send`) broadcast ESP-NOW at 20 Hz; one receiver (`wifi_motion/firmware/csi_recv_slave`, based on `XIAO_esp-csi/examples/room_presence_detection/recv_slave`) runs `esp-radar` with one peer per TX MAC and prints prefixed JSON verdict lines (`PRESENCE:{...}`) over USB Serial/JTAG at ~10 Hz; the Pi fuses links into a zone and hands the result to `publish()`.

`wifi_motion/firmware/csi_recv_rx` stays in the tree **unmodified**, as a raw-CSI diagnostic build — reflash the receiver with it and use `examples/get-started/tools/csi_viewer.html` when the on-device verdicts need checking against real waveforms. Do not debug the verdict from the verdict.

Constraints specific to this project:

- **Never modify `examples/get-started/` to serve `wifi_motion/`.** The upstream examples stay pristine as a known-good reference; the copies under `wifi_motion/firmware/` are what gets edited.
- Transmitters are told apart by MAC: each derives `1a:00:00:00:XX:YY` from its own factory MAC. The receiver registers one `esp_radar_new_peer()` per TX MAC and uses `wifi_radar_cb_ex`, which delivers the source MAC with each result. Do not reintroduce the upstream pattern of one hardcoded `CONFIG_CSI_SEND_MAC` shared by both sides — it makes multiple transmitters indistinguishable.
- **Multi-peer is unproven.** The API reads correctly but is not exercised anywhere in either repo (`room_presence_detection` stays on the legacy single-MAC path). Verify it with two TX boards before building on it. Contingency with the same 3 boards is 1 TX + 2 RX, each on the proven single-peer path, both on USB to the Pi.
- Use `esp_radar_init(&cfg)` (all-in-one) rather than the four granular `esp_radar_*_init()` calls that `recv_slave` uses — the multi-peer API documents it as its prerequisite.
- **Prefix every data line.** Unprefixed printing from a Wi-Fi or radar callback is what corrupted the Phase 1 stream; the prefix lets ordinary `ESP_LOGx` output coexist. Related upstream bug: an `ESP_LOGx` at INFO level inside `wifi_csi_rx_cb` interleaves with the `ets_printf` CSV — `csi_recv/main/app_main.c:167`.
- Timestamps come from `esp_timer_get_time()`, never `esp_log_timestamp()` (a log helper that wraps at ~49.7 days — `room_presence_detection` gets this wrong). One receiver stamps every link, so the clock is shared across links for free.
- The XIAO has no USB-UART bridge, so the receiver's console must be `CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y`, not the upstream `CONFIG_ESP_CONSOLE_UART_CUSTOM` (which targets GPIO43/44, the D6/D7 pads). Baud rate is meaningless over USB CDC.
- Fusion and zone logic live **on the Pi**, not in firmware, so they can be tuned without reflashing. The firmware's job ends at per-link verdicts.
- peat-mesh is Phase 6, from **2026-08-17**, with an incoming teammate who knows it. Results exit through the swappable `publish()` seam in `wifi_motion/pi/publish.py`. See Appendix C of the plan before starting.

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

## examples/esp-crab — phase-synchronised dual-chip hardware

ESP32-C5 only, and requires the custom `esp-crab` PCB (two C5s sharing one crystal) — it will build but not do anything useful on a devkit. Three firmwares: `master_recv` (extracts CIR, computes amplitude/phase, drives an LVGL screen), `slave_recv` (extracts CIR, forwards it to the master), `slave_send` (transmits packets; can also run on a plain ESP32-C5-DevKitC-1).

The two chips talk over a board-level UART link (`main/app/app_uart.c`, `UART_NUM_1`), separate from the console UART. `master_recv` bundles a local BSP component (`components/bsp_C5_dual_antenna/`) for display/touch/antenna switching and LVGL UI sources under `main/ui/` — treat `main/ui/screens/` and `main/ui/images/` as SquareLine-generated. Serial output reuses the 15-column `CSI_DATA` format, so `get-started`'s tools can read it.

## Gotchas

- `examples/get-started/tools/csi_data_read_parse.py` reads `csi_data[6]`/`[7]` as fft/agc gain, which is only correct for the 15-column C5/C6/C61 layout — on the 25-column layout those indices are `mcs`/`bandwidth`. It also always writes the 25-column header into the CSV regardless of what it received.
- Console baud is pinned to 921600 in the receivers' `sdkconfig.defaults`, and every host tool hardcodes 921600. `csi_send` does not set it.
- `console_test` needs a real UART port, not USB Serial/JTAG.
- `element number is not equal` / `data is incomplete` from the Python parser means the host can't drain the UART fast enough while Qt redraws — not a firmware bug.
- `ESP_ERR_ESPNOW_NO_MEM` on a sender means the channel is congested; change the channel on both boards.
