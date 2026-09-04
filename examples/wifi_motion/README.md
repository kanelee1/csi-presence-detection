# wifi_motion guide

CSI capture example project that uses 4 Tx nodes to broadcast to a single Rx node. This repo holds the firmware required to be flashed on each ESP32-S3 device, the python-based localization scripts that run on the raspberry pi, and the frontend Vite + React project for displaying results.

The goal of this project is to allow users to be able to monitor an indoor environment for the presence of a human while also being able to view their rough coordinates within that environment. Currently, the system is only able to accurately locate 1 occupant and you must specify the room dimensions and node positions prior to running the live demo. 

Instructions for testing this system are provided in the `/docs` directory.

## Current architecture

```
[Tx 1]---ESP-NOW---\
[Tx 2]---ESP-NOW----\
[Tx 3]---ESP-NOW-------> [Rx] --- USB-C ---> [Pi] ---peat-mesh---> [User Interface]
[Tx 4]---ESP-NOW----/
```

## Related docs

This README covers the firmware only. The rest of the project lives alongside it:

- `CLAUDE.md` at the repository root: how to configure a room, the position algorithm, the data shapes, Pi setup, the web UI plan, current status, and the firmware background. `TASKS.md`, `docs/PLAN.md` and `docs/FIRMWARE_NOTES.md` were deleted 2026-08-26 and folded into it. The original firmware notes are recoverable with `git show 9faf44f:examples/wifi_motion/docs/FIRMWARE_NOTES.md`.
- `README.md` at the repository root: system overview, architecture, and the design decisions behind this shape.
- `python/room_locate/`: the Pi-side locator. `room_locate.py` turns the per-link numbers below into an (x, y) position, `record.py` captures labeled ground-truth data, and `tune.py` fits the knobs against it. `config.json` is the file a new user edits: room extents, node coordinates, baselines, ground-truth spots and tuning knobs, all in metres.
- `python/tools/json_parser.py`: pretty-prints the receiver's serial output for eyeballing a live link.

Note for anyone writing a parser: the receiver's lines carry a `PRESENCE:` prefix
ahead of the JSON, so the prefix has to be stripped before decoding. See the
`csi_recv_rx` section below.

## Deploying in your own room

**No room dimension appears anywhere in the C.** The firmware measures links,
not positions. Room size, node coordinates and the ground-truth grid live in two
config files on the host side, so running this system in a different space means
measuring that space and editing those files. Reflashing is only needed to teach
the receiver a new set of transmitter MACs.

What changes per room:

| Where | What | Why |
|---|---|---|
| `firmware/csi_recv_rx/main/app_main.c`, `g_tx_macs[]` | one row per transmitter MAC | the receiver registers one `esp_radar` peer per MAC and drops frames from anything else |
| `python/room_locate/config.json` | `room`, `rx`, `tx`, `spots`, and the tuning knobs | the locator reads geometry from here |
| `frontend/vite-project/src/config/room.ts` | `widthM`, `heightM`, `nodes`, `spots` | the dashboard draws from here |

The two config files hold the same node positions and the same spots, and
**nothing checks that they agree**. Change one, change the other.

Order of operations for a fresh room:

1. Flash every transmitter with `csi_send_tx`. One binary covers all of them:
   each board derives its own `1a:00:00:00:XX:YY` from its factory MAC and logs
   it at boot, so there is no per-board edit and no MAC to invent.
2. Collect those MACs from the boot logs, put them in `g_tx_macs[]`, then flash
   `csi_recv_rx`. `LINK_COUNT` is `sizeof(g_tx_macs) / sizeof(g_tx_macs[0])`,
   so the transmitter count follows the array and nothing else needs updating.
3. Measure the floor and the node positions in metres, origin at one floor
   corner, and write them into both config files. Measuring the receiver matters
   as much as the transmitters, because the estimator pushes its output away
   from the receiver position.
4. Press **BOOT** on the receiver to calibrate an empty room. This is not
   optional and it is not restorable from flash. Details under `csi_recv_rx`
   below.
5. Record an empty room with `record.py`, record a labeled grid if you taped
   one, then run `tune.py`. Baselines, `gate`, `sharpness` and `stretch` are
   per-room, and none of the checked-in values transfer.

Transmitter placement is not a free choice. The estimator is a weighted average
of transmitter positions, so **it can only report a position inside the polygon
those transmitters form.** Corners cover the most floor. Transmitters clustered
on one wall leave the opposite side unreachable no matter how the tuner is run.
Four at the room corners is the layout with the fewest surprises. `CLAUDE.md`
covers this under Room geometry.

Two radio settings are fixed in firmware rather than configured, and must match
between `csi_send_tx` and `csi_recv_rx`: **channel 11** and **HT40**
bandwidth. Change one side only and the receiver goes silent. Channel is about
local interference rather than room shape, so it is worth changing in a
congested building, in both projects together.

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

Two constants must match `csi_recv_rx`: channel 11 and HT40 bandwidth. The
MAC does **not** have to match. The receiver lists all four transmitters in its
own table.

After flashing a new transmitter, copy the MAC it logs at boot into `g_tx_macs[]`
in `csi_recv_rx/main/app_main.c`, and into both host config files. Full
procedure under Deploying in your own room above.

## `firmware/csi_recv_rx/` (receiver, presence detection)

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

Output is line-delimited JSON on the USB console, one line per report, at about
10 Hz. The `PRESENCE:` prefix lets the JSON share the console with ordinary
ESP-IDF logs; a reader has to strip it before decoding. The real output carries
one entry per transmitter, so four. The example below is trimmed to two, with the
second showing what a dead link looks like: `alive` drops to 0 and every figure
reads zero rather than the entry disappearing.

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

## `firmware/csi_recv_raw/` (receiver, raw CSI)

A copy of `examples/get-started/csi_recv`. Same hardware role as
`csi_recv_rx`. Reflash the receiver board with this one when the on-device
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
cd firmware/<project>                        # csi_recv_raw, csi_send_tx, or csi_recv_rx
idf.py set-target esp32s3                     # set target board
idf.py build                                  # build project
idf.py -p <connected port> flash monitor      # flash board and monitor; Ctrl-] exits monitor
```

Run `idf.py fullclean` before switching target.
