# csi-presence-detection

Kane Svelan
_Last updated: August 24, 2026_

## 1. Overview

This system detects where people are in an indoor space by measuring how their
bodies disturb ambient WiFi. A network of ESP32-S3 boards senses the
disturbance, a Raspberry Pi 5 turns it into presence and location results, and
those results sync to phones and laptops that draw the occupant as a moving spot
on a room map.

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

**Vocabulary**

* Channel State Information (CSI): the fine-grained description of how a WiFi signal changed on its way from transmitter to receiver. A person moving through the space changes it.
* [esp-csi](https://docs.espressif.com/projects/esp-techpedia/en/latest/esp-friends/solution-introduction/esp-csi/esp-csi-solution.html): Espressif's firmware for reading CSI off an ESP32.
* `esp-radar`: the Espressif component that turns CSI into presence and motion verdicts on the board itself.
* [ESP-NOW](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/network/esp_now.html): Espressif's connectionless WiFi protocol. Here it is the radio traffic the transmitters broadcast.
* TX node: a transmitter board. It broadcasts frames and does nothing else.
* RX node: the single receiver board. It listens, computes verdicts, and talks to the Pi.
* Zone: one TX-to-RX radio link. Each link covers a slice of the room, and the slices overlap.
* Received Signal Strength Indicator (RSSI): how strong an incoming signal is, in dBm. Values closer to 0 are stronger. A body between a TX and the RX weakens it.
* [Peat](https://github.com/defenseunicorns/peat): the mesh protocol that syncs results across devices.
* PeatEvent: Peat's standard JSON envelope for a piece of state.
* AutomergeStore: Peat's redb-backed key-value store where every value is a Conflict-free Replicated Data Type (CRDT) document, so replicas on different devices merge without a central server.
* RPi5: Raspberry Pi 5.

## 2. Architecture at a glance

The system is a star. Several transmitter boards are the spokes, one receiver
board is the hub, and the Pi hangs off the hub by a wire.

```
 [TX ESP32-S3] ─┐
 [TX ESP32-S3] ─┼─ ESP-NOW ─▶ [RX ESP32-S3] ─USB serial─▶ [ Raspberry Pi 5 ] ─Peat/QUIC─▶ watchers
 [TX ESP32-S3] ─┘              (esp-radar verdicts)         (zone fusion +               (laptop, phone,
                                                             Peat gateway)                second Pi)
```

No router or access point is involved. The transmitters broadcast ESP-NOW frames
on a fixed 2.4 GHz channel, and the receiver listens on that same channel. Every
transmitter is a spoke, the receiver is the hub, and the hub is wired to the Pi
over USB.

## 3. Components

| Component | Role |
|---|---|
| TX nodes (multiple, Seeed XIAO ESP32-S3) | Broadcast ESP-NOW frames on a fixed channel. Each board is told apart by a MAC of the form `1a:00:00:00:XX:YY` derived from its factory MAC. Transmitters carry no sensing logic. |
| RX node (one, Seeed XIAO ESP32-S3) | Listens on the shared channel and runs `esp-radar` with one peer per TX MAC. Produces a per-link presence and motion verdict and prints it as a prefixed JSON line over USB Serial/JTAG. |
| Raspberry Pi 5 (16 GB) | Reads the RX node's JSON over USB serial, fuses the per-link verdicts into zones, wraps each result as a PeatEvent, and writes it to a local AutomergeStore. Runs the Peat gateway. |
| Peat mesh | Syncs the Pi's store to every watcher device. The Pi writes locally and never addresses a recipient; the mesh reconciles replicas and catches up peers when they reconnect. |
| Watcher devices (laptop, phone, second Pi) | Hold a replica of the store and draw the UI. A laptop runs a local HTTP server through `peat-transport` and renders a page from incoming PeatEvents. A phone runs a Kotlin or Swift app that embeds Peat through `peat-ffi`. |

Antennas: each board uses a 2.4 GHz 6 dBi omnidirectional external rod antenna
(IPEX/U.FL) rather than the on-board PCB antenna, which is directional and gives
weaker CSI.

The current bench setup is two TX boards and one RX board. The topology scales to
more transmitters by registering another `esp-radar` peer per new TX MAC.

## 4. Data flow

1. Each TX node broadcasts ESP-NOW frames on the shared channel.
2. The RX node receives those frames and reads CSI from each one.
3. `esp-radar` on the RX node, running one peer per TX MAC, turns the CSI into a per-link verdict: alive, present, moving, plus `wander` and `jitter` motion figures and the link's RSSI.
4. The RX node prints one JSON document per cycle over USB serial, at roughly 10 Hz.
5. The Pi parses the JSON, fuses the per-link verdicts into a zone estimate, and writes the result as a PeatEvent into its AutomergeStore.
6. Peat syncs the store. Every watcher gets the update and is notified that state changed.
7. Each watcher draws the occupant's estimated position on its room map.

Example JSON line from the RX node, one entry per link:

```json
{
  "t": 351498442,
  "calibrating": 0,
  "calib_phase": "none",
  "calib_remaining": 0,
  "links": [
    { "mac": "1a:00:00:00:3d:a8", "alive": 1, "present": 0, "moving": 0, "wander": 0.003308, "jitter": 0.002819, "rssi": -44, "age": 1 },
    { "mac": "1a:00:00:00:3d:d4", "alive": 1, "present": 1, "moving": 0, "wander": 0.075492, "jitter": 0.021616, "rssi": -57, "age": 16 }
  ]
}
```

## 5. Data model

The Pi's AutomergeStore is a redb-backed key-value store, and every value is an
Automerge CRDT document. That is what lets a laptop and a phone hold the same
state and still merge cleanly after a disconnect.

The key is a zone id. Earlier the key was a whole-room id with a single status
per room, which could only say "someone is in this room." Moving the key to a
zone gives one entry per TX-to-RX link, which is what makes within-room location
possible. The value is a PeatEvent whose payload carries that link's status.

## 6. Location determination

Each zone is one TX-to-RX link, and the zones overlap. When several overlapping
zones each report presence or absence, the combination points to where in the
room the person is, not just whether the room is occupied.

RSSI adds distance. A human body absorbs radio energy, so a person standing
between a transmitter and the receiver weakens that link's signal. A drop in a
zone's RSSI means the occupant moved closer to that transmitter's path. The UI
turns the set of zone verdicts and RSSI readings into a heat map of the estimated
location.

The goal is a believable moving spot on a room map, not survey-grade coordinates.
This is a research build, and rough location is an acceptable result.

## 7. Protocols by hop

| Hop | Protocol |
|---|---|
| TX nodes → RX node | ESP-NOW broadcast, fixed 2.4 GHz channel, no access point |
| RX node → Pi | USB Serial/JTAG, prefixed JSON lines |
| Pi → watcher devices | Peat mesh over QUIC (Iroh transport), Automerge CRDT sync |

## 8. Frontend

Peat's HTTP transport lets a Peat node also run a local web server. On a laptop,
that server reads incoming PeatEvents and renders a custom page, so the browser
UI is driven straight off the synced store with no separate backend. On mobile,
`peat-ffi` embeds Peat inside a Kotlin or Swift app, so a phone on the same LAN
is a full watcher and draws the same map.

## 9. Design decisions

### Sensing runs on the board, not on the Pi

An earlier plan streamed raw CSI to the Pi and ran the presence math in Python.
That is dropped. `esp-radar` computes presence and motion per link on the RX
board and hands the Pi a small JSON verdict instead.

Streaming raw CSI meant throttling each transmitter so the receiver and the
serial link could keep up, and it got worse with every transmitter added.
On-device sensing lets the transmitters run at their native broadcast rate, gives
a simple JSON shape with readable `wander` and `jitter` fields, and uses an
official Espressif component instead of custom analysis code.

### Star topology: many transmitters, one receiver

The alternative was an access point plus several receivers feeding a separate
collection node, with receivers both sensing and forwarding raw CSI. That adds
firmware complexity, floods the network with CSI traffic that can interfere with
itself, and looks nothing like a real home or office.

One receiver with dedicated transmitters gives the same quality of result with
far less firmware to write. Dedicated transmitters are easy to configure
individually, and a single receiver makes health monitoring and debugging
simple: there is one place to watch.

### Peat stays on the Pi, not on the ESP boards

Putting Peat on the ESP boards was considered and rejected. The transmitters only
broadcast; they have nothing to sync and nothing to store, so the mesh overhead
would buy nothing, and CSI-rate traffic is the wrong thing to push through a mesh
built for reconciled state.

Keeping Peat on the Pi keeps the ESP side lean. The Pi worries only about its own
local store and lets Peat handle every peer. Because Peat reaches mobile through
`peat-ffi`, a phone on the LAN becomes a watcher for free.

## 10. Status and what's left

- Move the data model from one status per room to one status per zone, so within-room location syncs across the mesh (in progress).
- Build the Kotlin/Swift consumer app for mobile watchers.
- Build the custom UI served by the laptop's local HTTP server.
- Fix the peer connection bug in the mesh.
- Write the system and design documentation and produce the final verdict on whether the approach works.

## 11. Open questions

- **Zone fusion on the Pi.** The exact rule for combining per-link verdicts and RSSI into a location estimate is not settled.
- **Antenna placement.** Whether the RX antenna stays on the Pi or extends on a cable to a more central spot, and where the transmitters sit for the best zone overlap.
- **How much the UI can say.** The demo target is a moving spot on a map. Deciding what more than that is worth showing, given how rough the location estimate is.

## 12. Future and stretch goals

- **Command path back to the nodes.** A control path from the UI down to the boards (recalibrate, restart, adjust sensitivity, toggle an LED) is not in the current build. The receiver only produces verdicts today. If it comes back, commands would ride Peat to the Pi and reach the boards over the existing USB serial link.
- **TAK.** Publish processed results into the [TAK](https://www.dhs.gov/sites/default/files/publications/tactical_awareness_kit_508.pdf) ecosystem.
- **Pose estimation.** Use machine learning on the signal to estimate how a person is posed, beyond where they are standing.
- **Network resilience.** Survive power cycles and dropped links through the self-healing mesh.

## 13. Hardware

- Multiple Seeed XIAO ESP32-S3 boards (currently two TX, one RX)
- One 2.4 GHz 6 dBi omnidirectional external rod antenna (IPEX/U.FL) per board
- Raspberry Pi 5 (16 GB)
- USB-C cables
- A Windows 11 laptop or PC as a watcher

## 14. Resources

- [A deep dive into esp-csi](https://dev.to/pratha_maniar/a-deep-dive-into-esp-csi-channel-state-information-on-esp32-chips-5el1)
- [Through-Wall Human Pose Estimation Using Radio Signals](https://rfpose.csail.mit.edu/)
- [A mobile receiver WiFi-CSI approach for fall detection of construction workers](https://www.sciencedirect.com/science/article/pii/S2666165925001450)
- [ESPARGOS](https://www.youtube.com/watch?v=sXwDrcd1t-E)
- [The Truth Behind RuView](https://www.youtube.com/watch?v=ulqTHJjdKQg)
- [VitalCSI: Contactless Respiratory Rate Estimation Using Consumer-Grade Wi-Fi CSI](https://www.mdpi.com/1424-8220/26/1/225)
- [Espressif's Component Registry](https://components.espressif.com/)
