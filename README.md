# csi-presence-detection

Kane Svelan
_Last updated: August 27, 2026_

## 1. Overview

This system detects where a person is in an indoor space by measuring how their
body disturbs ambient WiFi. Four ESP32-S3 boards transmit, a fifth receives and
senses the disturbance, a Raspberry Pi 5 turns it into a position, and that
position syncs to a laptop that draws the occupant as a moving dot on a room map.

The setup imitates a normal home or office LAN, where stationary devices already
talk to each other over WiFi: smart-home appliances, routers, access points, IoT
beacons. Instead of adding a dedicated radar, the system reuses that ambient
radio traffic as its sensing signal.

Two ideas do the heavy lifting. First, sensing runs at the edge: the receiving
board computes presence and motion itself using Espressif's `esp-radar`
component, so the Pi never sees raw WiFi data. Second, results move through
[Peat](https://github.com/defenseunicorns/peat), a mesh protocol. The Pi writes
results to its own local store, and Peat reconciles that store with every other
device on its own. Nobody sends a message to a specific recipient, and writes
still succeed when no other device is connected.

Accuracy is not the point. This is a research build for an internship, and a
documented conclusion that the approach does not work well enough is an
acceptable result.

**Vocabulary**

* Channel State Information (CSI): the fine-grained description of how a WiFi signal changed on its way from transmitter to receiver. A person moving through the space changes it.
* [esp-csi](https://docs.espressif.com/projects/esp-techpedia/en/latest/esp-friends/solution-introduction/esp-csi/esp-csi-solution.html): Espressif's firmware for reading CSI off an ESP32.
* `esp-radar`: the Espressif component that turns CSI into presence and motion verdicts on the board itself.
* [ESP-NOW](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/network/esp_now.html): Espressif's connectionless WiFi protocol. Here it is the radio traffic the transmitters broadcast.
* TX node: a transmitter board. It broadcasts frames and does nothing else.
* RX node: the single receiver board. It listens, computes verdicts, and talks to the Pi.
* Link: one TX-to-RX radio path. Four transmitters means four links, and each one is disturbed differently depending on where the occupant stands.
* `wander`: the per-link motion number `esp-radar` produces. This is what the position estimate is built from.
* Received Signal Strength Indicator (RSSI): how strong an incoming signal is, in dBm. Values closer to 0 are stronger. Kept as a health diagnostic, not used for distance. See section 6.
* [Peat](https://github.com/defenseunicorns/peat): the mesh protocol that syncs results across devices.
* PeatEvent: Peat's standard JSON envelope for a piece of state.
* AutomergeStore: Peat's redb-backed key-value store where every value is a Conflict-free Replicated Data Type (CRDT) document, so replicas on different devices merge without a central server.
* RPi5: Raspberry Pi 5.

## 2. Architecture at a glance

The system is a star. Four transmitter boards are the spokes, one receiver
board is the hub, and the Pi hangs off the hub by a wire.

```
 [TX ESP32-S3] ─┐
 [TX ESP32-S3] ─┼─ ESP-NOW ─▶ [RX ESP32-S3] ─USB serial─▶ [ Raspberry Pi 5 ] ─Peat/QUIC─▶ [ Windows laptop ]
 [TX ESP32-S3] ─┤              (esp-radar verdicts)        (room_locate.py +               (peat-room-node +
 [TX ESP32-S3] ─┘                                           peat-room-node)                 Axum + React)
```

No router or access point is involved. The transmitters broadcast ESP-NOW frames
on channel 11 at 100 Hz, and the receiver listens on that same channel. Every
transmitter is a spoke, the receiver is the hub, and the hub is wired to the Pi
over USB.

The web server runs on the laptop, not the Pi, on purpose. That forces the
position to cross the mesh before a browser can see it, so unplugging the network
mid-demo freezes the dot. A server on the Pi would only prove that a Pi can serve
a web page.

## 3. Components

| Component | Role |
|---|---|
| TX nodes (four, Seeed XIAO ESP32-S3) | Broadcast ESP-NOW frames on channel 11 at 100 Hz. Each board is told apart by a MAC of the form `1a:00:00:00:XX:YY` derived from its factory MAC. Transmitters carry no sensing logic. |
| RX node (one, Seeed XIAO ESP32-S3) | Listens on the shared channel and runs `esp-radar` with one peer per TX MAC. Produces a per-link presence and motion verdict and prints it as a `PRESENCE:`-prefixed JSON line over USB Serial/JTAG at about 10 Hz. |
| Raspberry Pi 5 (16 GB) | Reads the RX node's JSON over USB serial. `room_locate.py` turns the four per-link `wander` numbers into an (x, y) position and prints a room document. `peat-room-node` reads those documents from stdin and writes them into a local AutomergeStore. |
| Peat mesh | Syncs the Pi's store to the laptop. The Pi writes locally and never addresses a recipient; the mesh reconciles replicas and catches up peers when they reconnect. |
| Windows laptop (WSL2) | Runs the same `peat-room-node` binary in subscribe mode, holds the current room document in memory, and serves it over HTTP from a plain Axum server. A React page polls that route and draws the dot. |

Antennas: each board uses a 2.4 GHz 6 dBi omnidirectional external rod antenna
(IPEX/U.FL) rather than the on-board PCB antenna, which is directional and gives
weaker CSI.

All four transmitters are flashed and confirmed visible to the receiver. The
topology scales further by registering another `esp-radar` peer per new TX MAC.

## 4. Data flow

1. Each TX node broadcasts ESP-NOW frames on channel 11.
2. The RX node receives those frames and reads CSI from each one.
3. `esp-radar` on the RX node, running one peer per TX MAC, turns the CSI into a per-link verdict: alive, present, moving, plus `wander` and `jitter` motion figures and the link's RSSI.
4. The RX node prints one `PRESENCE:` line per cycle over USB serial, at roughly 10 Hz.
5. `room_locate.py` on the Pi parses those lines, subtracts each link's empty-room baseline, and computes a weighted centroid of the four transmitter positions. It prints one room document per update, about twice a second.
6. `peat-room-node` reads those documents from stdin and writes each into the Pi's AutomergeStore. Peat syncs the store to the laptop.
7. The laptop's React page polls `/api/room` and draws the occupant's estimated position.

Example line from the RX node. The `PRESENCE:` prefix exists so the JSON survives
sharing a console with ordinary ESP-IDF logs, and it must be stripped before
parsing. One entry per link, four in the real output:

```
PRESENCE:{"t":351498442,"calibrating":0,"calib_phase":"none","calib_remaining":0,"links":[{"mac":"1a:00:00:00:3d:a8","alive":1,"present":0,"moving":0,"wander":0.003308,"jitter":0.002819,"rssi":-44,"age":1}]}
```

Example room document, the Pi's output and the mesh's payload:

```json
{"room_id":"lab-room-1","t":14500,"occupied":true,"x":2.639,"y":1.31,"radius":0.25,"baseline":{"1a:00:00:00:3d:a8":0.003149},"links":{"1a:00:00:00:3d:a8":{"alive":true,"wander":-0.000107,"rssi":-50,"excess":0.0,"weight":0.0}}}
```

The two shapes differ on purpose. The RX output is a measurement; the room
document is an interpretation. Swapping the estimator for something better does
not change the room document, so the Rust node and the React page do not change
either.

## 5. Data model

The Pi's AutomergeStore is a redb-backed key-value store, and every value is an
Automerge CRDT document. That is what lets the Pi and the laptop hold the same
state and still merge cleanly after a disconnect.

The key is a room id and the value is the room document shown above, carried in a
PeatEvent payload. An earlier design keyed the store per zone, one entry per
TX-to-RX link, so that within-room location was assembled on the watcher side.
That is dropped. The Pi now resolves the links into a single (x, y) before
writing, so a watcher receives a position rather than four verdicts it has to
interpret. Every consumer sees the same answer, and the estimator can be replaced
without touching anything downstream.

The room document always carries all four MAC keys. A dead transmitter reports
`alive: false` with zeros rather than disappearing, so a consumer never has to
handle a missing key.

## 6. Location determination

The estimator is a weighted centroid. Nothing in it measures range.

1. For each link, subtract that link's empty-room baseline from its `wander` and clamp at zero. Call the result `excess`.
2. Raise each `excess` to a `sharpness` power and normalize the four so they sum to 1. Those are the weights.
3. The position is the weighted average of the four transmitter coordinates.
4. Push the result away from the receiver by a `stretch` factor, clamp it inside the walls, and smooth it against the previous position.
5. If the total `excess` is below a gate threshold, the room reads empty.

The reported `radius` comes from how spread the weights are. One dominant link
gives a small circle. Four equal weights mean the estimator learned nothing, so
the circle is large and honest about it.

**RSSI is deliberately not used for distance.** RSSI is measured on a fixed
transmitter-to-receiver link, and both ends are bolted to the floor, so it
reports link health rather than the occupant's distance from anything. It stays
in the room document as a diagnostic for loose antennas and browned-out nodes.
An earlier draft of this document claimed RSSI added distance information. It
does not.

The room is 3.71 m by 2.64 m with nine taped ground-truth spots on a 3x3 grid,
deliberately no finer, because expected error is on the order of a metre and a
tighter grid would measure nothing resolvable. Exact node and spot coordinates
live in `CLAUDE.md` and in `examples/wifi_motion/python/room_locate/config.json`,
which is the single source of truth in metres.

Two limits are worth stating plainly. The estimate can only land inside the box
formed by the four transmitter positions, so nothing can be reported behind the
receiver wall. And one occupant is the ceiling: two bodies cannot be separated
out of four scalar numbers.

The goal is a believable moving dot on a room map, not survey-grade coordinates.

## 7. Protocols by hop

| Hop | Protocol |
|---|---|
| TX nodes → RX node | ESP-NOW broadcast, fixed 2.4 GHz channel, no access point |
| RX node → Pi | USB Serial/JTAG, `PRESENCE:`-prefixed JSON lines |
| Pi → laptop | Peat mesh over QUIC (Iroh transport), Automerge CRDT sync |
| Laptop → browser | HTTP, React polling `/api/room` twice a second |

## 8. Frontend

A React page draws the room to scale, with a dot for the estimated position, a
circle around it sized by confidence, and a panel showing the raw per-link
numbers so a wrong dot can be diagnosed on the spot.

The page is served by a plain [Axum](https://github.com/tokio-rs/axum) server
added directly to `peat-room-node` on the laptop. That server does two unrelated
jobs on one port: it serves the built React bundle off disk on page load, and it
answers `/api/room` from the in-memory copy of the latest synced document. The
mesh plays no part in serving the page, and the page bundle plays no part in the
update loop.

Polling, not WebSockets. HTTP gives a server no way to push, so every transfer
starts with the browser asking. At two updates per second, a CSS transition on
the dot does the smoothing and WebSockets would buy nothing worth the complexity.

Peat's own `peat-transport` crate was considered and rejected. It is read-only
with fixed endpoints (`/nodes`, `/cells`, `/beacons`) and cannot return an
arbitrary room document. Axum is the framework it happens to be built on, and
using Axum directly is simpler than bending the crate.

**No mobile app.** An earlier plan embedded Peat in a Kotlin or Swift app through
`peat-ffi` so a phone on the LAN would be a full watcher. That is cut for time.
See section 12.

## 9. Design decisions

### Sensing runs on the board, not on the Pi

An earlier plan streamed raw CSI to the Pi and ran the presence math in Python.
That is dropped. `esp-radar` computes presence and motion per link on the RX
board and hands the Pi a small JSON verdict instead.

Streaming raw CSI meant throttling each transmitter so the receiver and the
serial link could keep up, and it got worse with every transmitter added. At
100 Hz with two transmitters the raw path is about 260 KB/s and drops bytes. The
on-device path sends two floats and two booleans per link at 10 Hz, roughly
2.5 KB/s, so serial bandwidth stopped being a constraint the moment sensing
moved onto the board.

### Star topology: many transmitters, one receiver

The alternative was an access point plus several receivers feeding a separate
collection node, with receivers both sensing and forwarding raw CSI. That adds
firmware complexity, floods the network with CSI traffic that can interfere with
itself, and looks nothing like a real home or office.

One receiver with dedicated transmitters gives the same quality of result with
far less firmware to write. Dedicated transmitters are easy to configure
individually, and a single receiver makes health monitoring and debugging
simple: there is one place to watch. It also means every link shares one clock,
so no board-to-board time sync is needed.

### Peat stays on the Pi, not on the ESP boards

Putting Peat on the ESP boards was considered and rejected. The transmitters only
broadcast; they have nothing to sync and nothing to store, so the mesh overhead
would buy nothing, and CSI-rate traffic is the wrong thing to push through a mesh
built for reconciled state.

Keeping Peat on the Pi keeps the ESP side lean. The Pi worries only about its own
local store and lets Peat handle every peer.

### The Pi resolves position, the watcher only draws it

Fusion could have happened on each watcher, with the mesh carrying four raw link
verdicts. Doing it on the Pi instead means there is exactly one position in the
system and every watcher agrees. It also keeps the estimator swappable: the room
document shape is the contract, and improving the math changes nothing
downstream.

## 10. Status and what's left

Working:

- Firmware on all five boards. Four transmitters flashed and confirmed visible to the receiver, which retires the largest hardware risk in the project.
- The Pi runs `peat-room-node`, parsing and storing verdicts.
- The laptop is joined to the mesh in WSL2 and syncing state.
- `room_locate.py`, `record.py`, `tune.py` and `config.json` are written, with all nine ground-truth spots filled in.

Left to do:

- Record real data. Nothing has been captured yet, and the Python tooling has run only against synthetic data in a sandbox, never on the Pi or against hardware.
- Tune the estimator against that real capture.
- Add the stdin ingest path and the `/api/room` route to `peat-room-node`.
- Build the React dashboard.
- Write the system documentation and the final verdict on whether the approach works.

Known bugs:

- The RX node prints `PRESENCE:`-prefixed lines, but `room_locate.py` and `record.py` both accept only lines starting with `{`, so every real frame is dropped. This silently ruins a capture session and is the first thing to fix.
- `peat-room-node` intermittently reports unparseable frames. The prime suspect is ESP-IDF log output interleaving with JSON on the same serial port, but the parser counts bad lines without showing them, so the cause is unconfirmed.

Every error figure produced so far comes from a synthetic capture with an
invented disturbance model. Those numbers prove the tuner runs. They are not a
prediction of real accuracy and must not be quoted as a result.

## 11. Open questions

- **Which transmitter is which.** The receiver's MAC table lists four transmitters in link order, but which physical board sits at which corner has not been confirmed. Getting two of them backwards mirrors the dot across the room and reads as a bad estimator rather than a bad config.
- **Fewer than three live links.** Either the dashboard warns, or the locator refuses to report occupancy. All four links dying is indistinguishable from an empty room, so a loose USB cable currently reads as nobody home.
- **Frame rate.** 100 Hz per transmitter on channel 11 is untested with four boards running at once. A per-link frames-per-second counter would show whether collisions cause loss. Dropping to 50 Hz costs a full recalibration, so measure before changing.
- **Antenna placement.** Whether the RX antenna stays on the Pi or extends on a cable to a more central spot, and where the transmitters sit for the best link coverage.
- **How much the UI can say.** The demo target is a moving dot. Deciding what more is worth showing, given how rough the estimate is.

## 12. Future and stretch goals

- **Mobile watcher.** Embedding Peat in a Kotlin or Swift app through `peat-ffi` would make a phone on the LAN a full watcher drawing the same map. Planned earlier, cut for time. Nothing in the current design blocks it: the room document is the only contract a watcher needs.
- **Command path back to the nodes.** A control path from the UI down to the boards (recalibrate, restart, adjust sensitivity, toggle an LED) is not in the current build. The receiver only produces verdicts today. If it comes back, commands would ride Peat to the Pi and reach the boards over the existing USB serial link.
- **TAK.** Publish processed results into the [TAK](https://www.dhs.gov/sites/default/files/publications/tactical_awareness_kit_508.pdf) ecosystem.
- **Pose estimation.** Use machine learning on the signal to estimate how a person is posed, beyond where they are standing.
- **Network resilience.** Survive power cycles and dropped links through the self-healing mesh.
- **More than one occupant.** Out of reach with four scalar numbers, but more transmitters and a real inference model would be the direction.

## 13. Hardware

- Five Seeed XIAO ESP32-S3 boards (four TX, one RX)
- One 2.4 GHz 6 dBi omnidirectional external rod antenna (IPEX/U.FL) per board
- Raspberry Pi 5 (16 GB)
- USB-C cables
- A Windows 11 laptop running WSL2 as the watcher

## 14. Resources

- [A deep dive into esp-csi](https://dev.to/pratha_maniar/a-deep-dive-into-esp-csi-channel-state-information-on-esp32-chips-5el1)
- [Through-Wall Human Pose Estimation Using Radio Signals](https://rfpose.csail.mit.edu/)
- [A mobile receiver WiFi-CSI approach for fall detection of construction workers](https://www.sciencedirect.com/science/article/pii/S2666165925001450)
- [ESPARGOS](https://www.youtube.com/watch?v=sXwDrcd1t-E)
- [The Truth Behind RuView](https://www.youtube.com/watch?v=ulqTHJjdKQg)
- [VitalCSI: Contactless Respiratory Rate Estimation Using Consumer-Grade Wi-Fi CSI](https://www.mdpi.com/1424-8220/26/1/225)
- [Espressif's Component Registry](https://components.espressif.com/)
