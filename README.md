# csi-presence-detection
Kane Svelan
_Last updated: July 21, 2026

## 1. Overview

This system detects the presence of occupants in a room using WiFi Channel State
Information (CSI) — small distortions in WiFi signals caused by people's bodies.
A network of ESP32-S3 microcontrollers senses these distortions, a Raspberry Pi 5
aggregates and analyzes the data, and a user interface displays
occupancy in real time. The interface can also send commands back down to the
sensor network.

**Vocabulary**
* CSI: Channel State Information
* [ESP-CSI](https://docs.espressif.com/projects/esp-techpedia/en/latest/esp-friends/solution-introduction/esp-csi/esp-csi-solution.html): Espressif's official firmware that obtains state information from WiFi channels
* [ESP-NOW](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/network/esp_now.html): Espressif's official connectionless WiFi communication protocol
* [Peat](https://github.com/defenseunicorns/peat): Defenseunicorn's official mesh network protocol 
* NIC/AP: Network Interface Controller/Access Point
* ICMP: Internet Control Message Protocol
* RPi5: Raspberry Pi 5

## 2. Components

| Component | Role | Notes |
|---|---|---|
| Network Adapter / AP (ALFA NETWORK AWUS036AXML) | WiFi access point that "illuminates" the room by broadcasting empty WiFi packets | Hosted via `hostapd` on a dedicated NIC. Needs 802.11n (HT) mode, not legacy b/g, for richer CSI data. |
| Field nodes (4-6x, ESP32-S3) | Each independently connects to the AP, pings it, and extracts its own CSI reading from the reply. Relays the reading to the collector node over ESP-NOW. | Runs peer-to-peer connection with Collector node using ESP-NOW. |
| Collector node (ESP32-S3) | Receives CSI readings from all field nodes over ESP-NOW and forwards them to the RPi 5 over a wired serial (USB-C) connection. Also fowards config commands to field nodes | Bridges the WiFi/ESP-NOW mesh and the wired RPi 5 connection. Can we replace the serial connection with `peat-lite`? |
| Raspberry Pi 5 | Reads CSI data from the collector's serial port, runs the presence-detection algorithm, and publishes results via Peat. Also receives commands from the UI via Peat and forwards them down to the collector over serial. |  |
| Peat | Transport layer syncing data (and commands) between the RPi 5 and the user interface. | CRDT-based mesh protocol; its data model has a native "commands" collection type suited to this use case. |
| User interface (laptop) | Visualizes occupancy; the intended point for sending commands back to field nodes. | Exact integration model with Peat (full mesh participant vs. thin client) is still open — see Section 6. |

## 3. Data flow — sensing path (nodes → UI)

1. AP Broadcasts WiFi signal
2. Field node extracts a CSI reading from the ping reply.
3. Field node sends the reading to the collector node over ESP-NOW.
4. Collector node forwards the reading to the RPi 5 over serial (USB-C).
5. RPi 5 parses the serial data and runs the presence-detection algorithm.
6. RPi 5 publishes the result via the Peat consumer.
7. User interface receives and displays the result.

## 4. Control flow — commands path (UI → nodes)

1. User issues a command from the interface (e.g. recalibrate, restart, adjust sensitivity, etc.).
2. Command reaches the RPi 5's Peat consumer (exact transport TBD — see Section 6).
3. RPi 5 writes the command to the collector node over serial (USB-C)
4. Collector node looks up the target field node's MAC address and forwards the command over ESP-NOW.
5. Field node executes the command.

## 5. Protocols by hop

| Hop | Protocol | Status |
|---|---|---|
| AP ↔ field nodes | WiFi (WPA2), ICMP ping | Confirmed — matches esp-csi's official router-based CSI method |
| Field nodes ↔ collector node | ESP-NOW (v2, 1470-byte payload cap) | Confirmed — boards support ESP-NOW v2 |
| Collector node ↔ RPi 5 | Serial over USB-C | Confirmed — matches esp-csi's serial + parsing-script pattern |
| RPi 5 ↔ user interface | Peat | Transport confirmed; UI integration model open |

## 6. Open design questions

- **Device-to-device or Dedicated Broadcaster?** — Which architecture is most accurate for detecting human presence? Which is best for determining location?
- **Peat + UI integration model** — does the laptop UI become a full Peat mesh participant (writing directly to a "commands" collection), or a thin client talking to a small API the RPi 5 exposes? Affects how much code lives on the laptop.
- **Peat vs ESP-NOW** — Can we replace the need for ESP-NOW with peat? What are peats limitations in terms of streaming large data packets containing CSI?
- **Command schema** — define the message format for a command (target MAC, command type, parameters) and the set of supported commands (recalibrate baseline, restart, adjust sensitivity threshold, toggle status LED).
- **AP Antenna placement** — decide whether the AP's rod antennas stay physically attached to the RPi 5 or are extended via USB cable to a more central room position.
- **UI End Goal** — What will display on the User's end? How can we communicate more than just "a green dot on a screen"?

## 7. Stretch Goals
- **TAK** -- Upload processed CSI results to [TAK](https://www.dhs.gov/sites/default/files/publications/tactical_awareness_kit_508.pdf) ecosystem
- **Pose Estimation** -- Using AI/ML to determine pose
- **Network Resilience** -- System resilience to power cycles and network stoppages through self-healing mesh

## 8. Misc. Resources

- [Deep dive into esp csi](https://dev.to/pratha_maniar/a-deep-dive-into-esp-csi-channel-state-information-on-esp32-chips-5el1)
- [Through-Wall Human Pose Estimation Using Radio Signals](https://rfpose.csail.mit.edu/)
- [A mobile receiver WiFi-CSI approach for fall detection of construction workers](https://www.sciencedirect.com/science/article/pii/S2666165925001450)
- [ESPARGOS](https://www.youtube.com/watch?v=sXwDrcd1t-E)
- [The Truth Behind RuView](https://www.youtube.com/watch?v=ulqTHJjdKQg)
- [VitalCSI: Contactless Respiratory Rate Estimation Using Consumer-Grade Wi-Fi Channel State Information](https://www.mdpi.com/1424-8220/26/1/225)
- [Espressif's Component Registry](https://components.espressif.com/)



## Appendix: architecture diagram
<img width="960" height="720" alt="Wifi Sensing Architecture(1)" src="https://github.com/user-attachments/assets/6c069cbc-cdf1-4db0-bdf8-64dae550a1e4" />
