# wifi_motion firmware guide

Three standalone ESP-IDF projects, each flashed onto its own Seeed XIAO ESP32S3
board. `cd` into a project directory before running `idf.py`.

Deployment shape is **2 TX + 1 RX**: two boards run `csi_send_tx`, one runs
`csi_recv_slave`. `csi_recv_rx` is the testing build for checking a single link
with raw CSI (no `esp-radar` component).

```
[Tx 1]---ESP-NOW---\
[Tx 2]---ESP-NOW-------> [Rx] --- USB-C ---> [Pi] ---peat-mesh---> [User Interface]
[Tx n]---ESP-NOW---/
```

<img src="docs/diagrams/data-flow.drawio.png" alt="Data flow: Tx 1, Tx 2 and further transmitters send ESP-NOW to a single Rx, which sends over USB/JTAG to the Pi, which syncs to user devices over peat-mesh." height="440" />

## Related docs

This README covers the firmware only. The rest of the project lives alongside it:

- `TASKS.md`: task checklist and current status, phase by phase.
- `docs/PLAN.md`: the full plan and the reasoning behind each decision.
- `docs/FIRMWARE_NOTES.md`: CSI background, chip-family branching, gain compensation, and everything learned running `csi_recv_slave` on hardware.
- `python/`: the Pi-side code. `python/pi/` holds the serial reader. The loose scripts (`csi-parser.py`, `csi-presence.py`) are earlier work kept only for reference, superseded by on-device `esp-radar`.

## Deployment diagram

<img src="docs/diagrams/deployment-diagram.drawio.png" alt="Deployment: a transmitter running csi_send_tx sends ESP-NOW packets to a receiver running esp-radar, which connects over USB/JTAG to a Raspberry Pi running an ingestion script and a Peat gateway, which syncs PeatEvents over peat-protocol to a user device with a dashboard UI." height="500" />

## `firmware/csi_send_tx/` (transmitter, Tx)

A copy of `examples/get-started/csi_send`. Broadcasts a 4-byte ESP-NOW packet at
100 Hz on channel 11, HT40, at a pinned PHY rate. It never joins a network and
never listens for a reply.

| File | Details |
|---|---|
| `main/app_main.c` | Wi-Fi and ESP-NOW init plus the send loop. Derives this board's own MAC as `1a:00:00:00:XX:YY` from the last two bytes of its factory MAC, so one binary gives every transmitter a distinct identity, and logs the result at boot. |
| `main/CMakeLists.txt` | Registers `main` as a component. |
| `main/idf_component.yml` | Dependencies: IDF ≥ 4.4.1 only, no registry components. |
| `CMakeLists.txt` | Project boilerplate. Project name comes from the directory name. |
| `sdkconfig.defaults` | 8 MB flash, CSI enabled, TX AM-PDU aggregation off, 1 kHz FreeRTOS tick. |
| `.clangd` | Strips GCC-only flags so clangd can index the tree. |
| `README.md` | Project readme. |

Two constants must match `csi_recv_slave`: channel 11 and HT40 bandwidth. The
MAC does **not** have to match. The receiver lists both transmitters in its own
table.

After flashing a new transmitter, copy the MAC it logs at boot into `g_tx_macs[]`
in `csi_recv_slave/main/app_main.c`.

## `firmware/csi_recv_slave/` (receiver, Rx)

Based on `XIAO_esp-csi/examples/room_presence_detection/recv_slave`, with the
ESP-NOW report path and WS2812 LED removed and a prefixed-JSON protocol added. It
runs `esp-radar` on-device with one peer per transmitter and reports a verdict
per link.

| File | What it is |
|---|---|
| `main/app_main.c` | The whole application: `esp_radar_init()` plus one `esp_radar_new_peer()` per TX MAC, per-link smoothing and hysteresis, calibration (lead-in, training, persist to NVS, re-armed by the BOOT button), and the `report_task` that prints one `PRESENCE:{...}` line every 100 ms. |
| `main/CMakeLists.txt` | Registers `main`, sources listed explicitly. |
| `main/idf_component.yml` | Dependencies: IDF ≥ 5.0, `esp-radar` ≥ 0.3.4, the first version with the multi-peer API. |
| `CMakeLists.txt` | Project boilerplate, plus `-Wno-error=strict-aliasing` to get the managed `esp-radar` component past IDF 6.0's stricter warnings. |
| `sdkconfig.defaults` | Console on USB Serial/JTAG (the XIAO has no USB-UART bridge), CSI on, TX aggregation off, 30 s task watchdog for the long calibration pass, perf optimisation. |
| `.clangd` | Same clangd flag filter. |

Output is line-delimited JSON on the USB console, one line per report:

```json
PRESENCE:{
  "t": 351498442,                   /* Receiving node's internal clock timestamp since boot */
  "calibrating": 0,                 /* 0/1 value to tell if calibrating *TODO: change to bool */
  "calib_phase": "none",            /* Current calibration phase (none, lead-in, calibrating) */
  "calib_remaining": 0,             /* 30 sec countdown timer for calibration phase */
  "links": [                        /* Current tx node connections */
    {
      "mac": "1a:00:00:00:3d:a8",   /* Assigned tx node MAC address */
      "alive": 1,                   /* Describes if link is active *TODO: change to bool */
      "present": 0,                 /* Describes if occupant is present in environment */
      "moving": 0,                  /* Describes if occupant is currently moving */
      "wander": 0.003308,           /* Scalar that describes human presence */
      "jitter": 0.002819,           /* Scalar that describes small human movements */
      "rssi": -44,                  /* Strength of signal between Tx/Rx; lower = stronger */
      "age": 1                      /* milliseconds since last transmitted packet */
    },
    {
      "mac": "1a:00:00:00:3d:d4",
      "alive": 0,
      "present": 0,
      "moving": 0,
      "wander": 0.0,
      "jitter": 0.0,
      "rssi": 0,
      "age": 0
    }
  ]
}
```

## `firmware/csi_recv_rx/` (receiver, raw CSI)

A copy of `examples/get-started/csi_recv`. Same hardware role as
`csi_recv_slave`. Reflash the receiver board with this one when the on-device
verdicts need checking against real waveforms. It makes no presence decision. It
prints one CSV line per received packet, readable by
`examples/get-started/tools/csi_viewer.html` and `csi_data_read_parse.py`.

| File | What it is |
|---|---|
| `main/app_main.c` | Promiscuous CSI callback with gain compensation, printing the CSV line with `ets_printf` (untagged and unbuffered, straight from the Wi-Fi callback). |
| `main/CMakeLists.txt` | Registers `main` by source directory. |
| `main/idf_component.yml` | Dependencies: IDF ≥ 4.4.1, `esp_csi_gain_ctrl` ≥ 0.1.4. |
| `CMakeLists.txt` | Project boilerplate, name from directory. |
| `sdkconfig.defaults` | 8 MB flash, console on USB Serial/JTAG, CSI on, TX aggregation off, 30 s watchdog. |
| `.clangd` | Same clangd flag filter. |
| `README.md` | Project readme. |

Note: it filters CSI on the fixed upstream MAC `1a:00:00:00:00:00`, so it will
not see boards running `csi_send_tx` (which derive per-board MACs). Flash a
transmitter with the upstream `examples/get-started/csi_send`, or edit the filter
locally, when using this build.

---

## Generated files (not tracked)

`build/`, `managed_components/`, `sdkconfig`, `sdkconfig.old`, `dependencies.lock`
and `.vscode/` are all produced by the build and gitignored. `sdkconfig.defaults`
is the checked-in configuration. Regenerate it with `idf.py save-defconfig` after
a `menuconfig` change rather than editing `sdkconfig` by hand.

## Building

```powershell
cd firmware/<project>                        # csi_recv_rx, csi_send_tx, or csi_recv_slave
idf.py set-target esp32s3                     # set target board
idf.py build                                  # build project
idf.py -p <connected port> flash monitor      # flash board and monitor; Ctrl-] exits monitor
```

Run `idf.py fullclean` before switching target.
