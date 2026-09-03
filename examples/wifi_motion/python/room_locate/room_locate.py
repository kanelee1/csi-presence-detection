#!/usr/bin/env python3
"""
Weighted-centroid occupant locator.

Reads per-link CSI verdicts from the Rx ESP32-S3 (JSON, one object per line),
estimates a rough (x, y) for a single occupant, and emits a room-state JSON line.

    python room_locate.py --replay data/walk.jsonl                  # no hardware needed
    python room_locate.py --serial /dev/ttyACM0                      # live, human-readable
    python room_locate.py --serial /dev/ttyACM0 --emit | peat-room-node publish
    python room_locate.py --serial /dev/ttyACM0 --calibrate 300      # 5 min empty room

Everything on stdout is machine output. Diagnostics always go to stderr, so
--emit can be piped without corrupting the stream.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from dataclasses import dataclass, field, replace
from typing import Iterator


def log(msg: str) -> None:
    """Diagnostics go to stderr so stdout stays pipeable."""
    print(msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- types


@dataclass(frozen=True)
class Link:
    """One transmitter's link, as the Rx firmware reports it."""

    mac: str
    wander: float
    jitter: float
    rssi: int
    alive: bool
    # The firmware's own verdicts. Nothing in the estimator reads these; they are carried
    # through to the document so a dashboard can show what the Rx thought, next to what
    # the locator decided. Default False so older captures still parse.
    present: bool = False
    moving: bool = False


@dataclass(frozen=True)
class Frame:
    """One line from the Rx. Links not listed in config.tx are dropped at parse time."""

    t_ms: int
    links: tuple[Link, ...]
    spot: int | None = None  # ground-truth label, present only in recordings


@dataclass(frozen=True)
class Config:
    """Every tuning knob. Lives in config.json so tuning never edits code."""

    room_id: str
    room: tuple[float, float]  # (width, depth) in metres; estimates are clamped to this
    rx: tuple[float, float]
    tx: dict[str, tuple[float, float]]
    baseline: dict[str, float]
    # Ground-truth taped positions, keyed by label. Used only by tune.py, but it lives
    # here so `--write` round-trips it instead of deleting it.
    spots: dict[str, tuple[float, float]] = field(default_factory=dict)
    sharpness: float = 2.0
    stretch: float = 1.3
    gate: float = 0.01
    smoothing: float = 0.2
    radius_max: float = 1.50
    radius_min: float = 0.25
    write_hz: float = 2.0

    @staticmethod
    def load(path: str) -> "Config":
        with open(path) as f:
            raw = json.load(f)
        raw["room"] = tuple(raw["room"])
        raw["rx"] = tuple(raw["rx"])
        raw["tx"] = {mac: tuple(xy) for mac, xy in raw["tx"].items()}
        raw.setdefault("baseline", {})
        raw["spots"] = {k: tuple(v) for k, v in raw.get("spots", {}).items()}
        cfg = Config(**raw)
        missing = set(cfg.tx) - set(cfg.baseline)
        if missing:
            log(f"warning: no baseline for {sorted(missing)}, assuming 0.0")
        return cfg

    def save(self, path: str) -> None:
        body = {
            "room_id": self.room_id,
            "room": list(self.room),
            "rx": list(self.rx),
            "tx": {mac: list(xy) for mac, xy in self.tx.items()},
            "baseline": self.baseline,
            "spots": {k: list(v) for k, v in self.spots.items()},
            "sharpness": self.sharpness,
            "stretch": self.stretch,
            "gate": self.gate,
            "smoothing": self.smoothing,
            "radius_max": self.radius_max,
            "radius_min": self.radius_min,
            "write_hz": self.write_hz,
        }
        with open(path, "w") as f:
            json.dump(body, f, indent=2)
            f.write("\n")

    def with_baselines(self, baseline: dict[str, float]) -> "Config":
        return replace(self, baseline=baseline)


@dataclass(frozen=True)
class Estimate:
    """Carries every intermediate. If the dot is wrong, this object says why."""

    t_ms: int
    occupied: bool
    x: float
    y: float
    radius: float
    excess: dict[str, float]  # wander minus baseline, clamped at 0
    weights: dict[str, float]  # excess ** sharpness, normalized to sum 1
    centroid: tuple[float, float]  # before stretch, before smoothing
    raw: dict[str, Link | None]  # from the firmware; None means the link went missing

    def explain(self) -> str:
        """One aligned line per update. Dominant link starred."""
        if self.occupied:
            head = (
                f"t={self.t_ms:>10}  OCC  "
                f"x={self.x:5.2f} y={self.y:5.2f} r={self.radius:4.2f}"
            )
        else:
            head = f"t={self.t_ms:>10}  ---  x=  --  y=  --  r=  --"
        top = max(self.weights, key=self.weights.get) if self.weights else None
        parts = [
            f"{mac[-5:]} {self.excess[mac]:.3f}{'*' if mac == top else ' '}"
            for mac in sorted(self.excess)
        ]
        return f"{head} | " + "  ".join(parts)

    def to_json(self, config: Config) -> str:
        """The room-state document. This is the contract with the Rust node.

        Each link carries the raw firmware reading next to the derived numbers, so
        excess == 0.0 is never ambiguous. A quiet link, a dead transmitter, and a
        baseline set too high all look different here.
        """
        body = {
            "room_id": config.room_id,
            "t": self.t_ms,
            "occupied": self.occupied,
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "radius": round(self.radius, 3),
            # static, but the dashboard needs it to draw wander against its baseline
            "baseline": {
                mac: round(config.baseline.get(mac, 0.0), 6) for mac in sorted(config.tx)
            },
            "links": {
                mac: _link_json(self.raw[mac], self.excess[mac], self.weights.get(mac, 0.0))
                for mac in sorted(config.tx)
            },
        }
        return json.dumps(body, separators=(",", ":"))


def _link_json(link: Link | None, excess: float, weight: float) -> dict:
    """A missing link reports alive=false rather than vanishing from the document."""
    return {
        "alive": bool(link and link.alive),
        "present": bool(link and link.present),
        "moving": bool(link and link.moving),
        "wander": round(link.wander, 6) if link else 0.0,
        "rssi": link.rssi if link else 0,
        "excess": round(excess, 6),
        "weight": round(weight, 4),
    }


# ---------------------------------------------------------------- transforms
# Pure functions. Import them into a notebook and call them one at a time.


def collect_raw(frame: Frame, config: Config) -> dict[str, Link | None]:
    """One entry per configured transmitter. None means that link was absent this frame."""
    by_mac = {link.mac: link for link in frame.links}
    return {mac: by_mac.get(mac) for mac in config.tx}


def excess_wander(raw: dict[str, Link | None], config: Config) -> dict[str, float]:
    """wander - baseline, clamped at 0. A dead or missing link contributes nothing."""
    out: dict[str, float] = {}
    for mac, link in raw.items():
        if link is None or not link.alive:
            out[mac] = 0.0
        else:
            out[mac] = max(0.0, link.wander - config.baseline.get(mac, 0.0))
    return out


def normalized_weights(excess: dict[str, float], sharpness: float) -> dict[str, float]:
    """excess ** sharpness, divided by the sum. Uniform when there is no signal."""
    raised = {mac: value**sharpness for mac, value in excess.items()}
    total = sum(raised.values())
    if total <= 0.0:
        share = 1.0 / len(raised) if raised else 0.0
        return {mac: share for mac in raised}
    return {mac: value / total for mac, value in raised.items()}


def centroid(
    weights: dict[str, float], tx: dict[str, tuple[float, float]]
) -> tuple[float, float]:
    """Weighted average of transmitter positions. The core of the whole program."""
    x = sum(w * tx[mac][0] for mac, w in weights.items())
    y = sum(w * tx[mac][1] for mac, w in weights.items())
    return x, y


def stretch_from_rx(
    point: tuple[float, float], rx: tuple[float, float], k: float
) -> tuple[float, float]:
    """rx + k * (point - rx). Counteracts the pull toward the middle of the transmitters."""
    return rx[0] + k * (point[0] - rx[0]), rx[1] + k * (point[1] - rx[1])


def clamp_to_room(
    point: tuple[float, float], room: tuple[float, float]
) -> tuple[float, float]:
    """The stretch factor can push the estimate through a wall. Walls win."""
    return min(max(point[0], 0.0), room[0]), min(max(point[1], 0.0), room[1])


def confidence_radius(weights: dict[str, float], config: Config) -> float:
    """Small when one link dominates, radius_max when all links are equal."""
    if not weights:
        return config.radius_max
    n = len(weights)
    uniform = 1.0 / n
    top = max(weights.values())
    concentration = (top - uniform) / (1.0 - uniform) if n > 1 else 1.0
    span = config.radius_max - config.radius_min
    return config.radius_min + span * (1.0 - concentration)


# ---------------------------------------------------------------- state


class Locator:
    """Owns the smoothed position across frames. Everything else is pure."""

    def __init__(self, config: Config) -> None:
        self._config = config
        self._last: tuple[float, float] | None = None

    def update(self, frame: Frame) -> Estimate:
        cfg = self._config
        raw = collect_raw(frame, cfg)
        excess = excess_wander(raw, cfg)
        weights = normalized_weights(excess, cfg.sharpness)
        centre = centroid(weights, cfg.tx)

        if sum(excess.values()) < cfg.gate:
            # Forget the old position so re-entry does not drag the dot across the room.
            self._last = None
            return Estimate(
                t_ms=frame.t_ms,
                occupied=False,
                x=cfg.rx[0],
                y=cfg.rx[1],
                radius=cfg.radius_max,
                excess=excess,
                weights=weights,
                centroid=centre,
                raw=raw,
            )

        point = clamp_to_room(stretch_from_rx(centre, cfg.rx, cfg.stretch), cfg.room)
        if self._last is not None:
            a = cfg.smoothing
            point = (
                a * point[0] + (1 - a) * self._last[0],
                a * point[1] + (1 - a) * self._last[1],
            )
        self._last = point

        return Estimate(
            t_ms=frame.t_ms,
            occupied=True,
            x=point[0],
            y=point[1],
            radius=confidence_radius(weights, cfg),
            excess=excess,
            weights=weights,
            centroid=centre,
            raw=raw,
        )


# ---------------------------------------------------------------- edges

# The Rx tags every JSON line with this so it survives sharing a console with ordinary
# ESP-IDF logs. Built by the snprintf block at the end of csi_recv_slave/main/app_main.c.
# record.py imports this rather than keeping a second copy, so the two cannot drift.
PRESENCE_PREFIX = "PRESENCE:"

# ESP-IDF colourises log output, so a line can arrive wrapped in escape sequences.
# Stripped before anything else looks at the line.
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_PRESENCE_RE = re.compile(re.escape(PRESENCE_PREFIX))

# raw_decode stops at the end of the first JSON value and ignores whatever follows, so a
# payload with garbage stapled to its tail still decodes while a truncated one still
# fails. json.loads rejects both.
_DECODER = json.JSONDecoder()

# The firmware writes esp_timer_get_time() straight into "t", which is MICROseconds,
# even though the field is named and documented as milliseconds. Converted on the way in
# rather than in firmware so no reflash, and therefore no recalibration, is needed.
# Without this JsonSink compares a millisecond interval against a microsecond clock, the
# write_hz throttle never fires, and room documents go out at the full Rx rate.
US_PER_MS = 1000

# No newline in this much data means the console lost one. The buffer is handed up as a
# line so it lands in the tally, then the next newline resynchronises.
MAX_LINE_BYTES = 16 * 1024

# How often the frame/noise/damage tally goes out, and the shortest gap between two
# verbatim echoes of a damaged line. Damage is never suppressed, only paced.
TALLY_SECONDS = 30.0
DAMAGE_ECHO_SECONDS = 1.0


def payload_starts(text: str) -> list[int]:
    """Offsets in `text` where a JSON payload begins.

    Normally one. Two when the Rx console lost the newline between two lines, which
    happens on connect: bytes sitting in the USB Serial/JTAG FIFO from before anything
    was draining the port arrive spliced onto the first live line. Splitting on the
    marker recovers whichever half survived instead of losing both.
    """
    starts = [m.end() for m in _PRESENCE_RE.finditer(text)]
    if not starts and text.startswith("{"):
        starts = [0]  # a capture recorded before the prefix existed
    return starts


def decode_payload(text: str, start: int) -> dict | None:
    """The JSON object beginning at or after `start`. None if it will not decode."""
    brace = text.find("{", start)
    if brace < 0:
        return None
    try:
        raw, _ = _DECODER.raw_decode(text, brace)
    except ValueError:
        return None
    return raw if isinstance(raw, dict) else None


def build_frame(raw: dict, config: Config) -> Frame | None:
    """A Frame from one decoded payload. None if the payload is not shaped like one."""
    try:
        links = tuple(
            Link(
                mac=item["mac"],
                wander=float(item["wander"]),
                jitter=float(item.get("jitter", 0.0)),
                rssi=int(item.get("rssi", 0)),
                alive=bool(item.get("alive", 1)),
                present=bool(item.get("present", 0)),
                moving=bool(item.get("moving", 0)),
            )
            for item in raw["links"]
            if item.get("mac") in config.tx
        )
        return Frame(t_ms=int(raw["t"]) // US_PER_MS, links=links, spot=raw.get("spot"))
    except (ValueError, KeyError, TypeError):
        return None


def parse_line(line: str, config: Config) -> tuple[str, tuple[Frame, ...]]:
    """Classify one serial line and pull every frame out of it. Never raises.

    Returns "frame", "noise" or "damaged", together with the frames recovered.

    Only PRESENCE: lines are data. Everything else on this console is noise by
    definition: ESP-IDF logs at any level, the ROM boot banner, panic backtraces.
    Classifying by what data looks like, rather than by what noise looks like, means no
    log format has to be enumerated. The old rule counted every non-JSON line as a
    failure, which buried one real fault under a thousand ordinary warnings.

    A line whose payloads do not all decode is "damaged" even when one of them did, so
    a partial recovery still gets reported.
    """
    text = ANSI_RE.sub("", line).strip()
    starts = payload_starts(text) if text else []
    if not starts:
        return "noise", ()

    frames = []
    for start in starts:
        raw = decode_payload(text, start)
        frame = build_frame(raw, config) if raw is not None else None
        if frame is not None:
            frames.append(frame)

    kind = "frame" if len(frames) == len(starts) else "damaged"
    return kind, tuple(frames)


def _iter_parsed(lines: Iterator[str], config: Config, source: str) -> Iterator[Frame]:
    """Tally frames, noise and damage separately, so damage stays visible.

    A damaged line is echoed verbatim, paced so a burst cannot drown the console. The
    tally goes out every TALLY_SECONDS and once more when the source ends.
    """
    tally = {"frame": 0, "noise": 0, "damaged": 0}
    next_tally = time.monotonic() + TALLY_SECONDS
    next_echo = 0.0

    def summarise() -> None:
        log(
            f"[{source}] {tally['frame']} frames, {tally['noise']} noise, "
            f"{tally['damaged']} damaged"
        )

    try:
        for line in lines:
            kind, frames = parse_line(line, config)
            tally[kind] += 1
            now = time.monotonic()

            if kind == "damaged" and now >= next_echo:
                next_echo = now + DAMAGE_ECHO_SECONDS
                log(f"damaged [{source}]: {line.strip()[:200]!r}")

            yield from frames

            if now >= next_tally:
                next_tally = now + TALLY_SECONDS
                summarise()
    finally:
        summarise()


def iter_lines_or_idle(ser, chunk: int = 4096) -> Iterator[str | None]:
    """Newline-delimited text from an open serial port, read in blocks.

    Yields None on a read timeout, so a caller with other work to do (record.py
    draining its console commands) gets control back while the port is silent.

    pyserial's readline() is io.IOBase.readline(), which issues one read(1) syscall per
    byte. Reading whatever is waiting instead drains the port in a handful of calls and
    keeps the OS buffer from filling while this process is busy estimating.
    """
    buf = bytearray()
    while True:
        waiting = getattr(ser, "in_waiting", 0) or 0
        data = ser.read(max(1, min(waiting, chunk)))
        if not data:
            yield None  # ser.read() already did the waiting; nothing arrived
            continue
        buf.extend(data)

        while True:
            nl = buf.find(b"\n")
            if nl < 0:
                break
            line = bytes(buf[:nl])
            del buf[: nl + 1]
            yield line.decode("utf-8", errors="replace")

        if len(buf) > MAX_LINE_BYTES:
            yield bytes(buf).decode("utf-8", errors="replace")
            del buf[:]


def iter_lines(ser, chunk: int = 4096) -> Iterator[str]:
    """iter_lines_or_idle with the idle ticks swallowed. Complete lines only."""
    for line in iter_lines_or_idle(ser, chunk):
        if line is not None:
            yield line


def iter_serial(port: str, baud: int, config: Config) -> Iterator[Frame]:
    import serial  # imported here so --replay works without pyserial installed

    with serial.Serial(port, baud, timeout=1) as ser:
        # Whatever is already buffered predates this process. On the ESP32-S3's USB
        # Serial/JTAG console that is usually the tail of a line written while nothing
        # was draining the port, which would otherwise arrive spliced onto a live one.
        ser.reset_input_buffer()
        log(f"reading {port} at {baud}")
        yield from _iter_parsed(iter_lines(ser), config, port)


def iter_recording(path: str, config: Config) -> Iterator[Frame]:
    """Same Frames from a saved capture. Identical downstream code path to iter_serial."""
    with open(path) as f:
        yield from _iter_parsed(iter(f), config, path)


def measure_baselines(
    frames: Iterator[Frame], seconds: int, config: Config
) -> dict[str, float]:
    """Median wander per link over an empty room. Median survives an accidental walk-through."""
    samples: dict[str, list[float]] = {mac: [] for mac in config.tx}
    deadline = time.monotonic() + seconds
    log(f"calibrating for {seconds}s, keep the room empty")
    for frame in frames:
        for link in frame.links:
            if link.alive and link.mac in samples:
                samples[link.mac].append(link.wander)
        if time.monotonic() >= deadline:
            break
    out: dict[str, float] = {}
    for mac, values in samples.items():
        if values:
            out[mac] = round(statistics.median(values), 6)
            log(f"  {mac}  median={out[mac]:.6f}  n={len(values)}")
        else:
            out[mac] = 0.0
            log(f"  {mac}  NO SAMPLES, check that this transmitter is running")
    return out


class PrintSink:
    """est.explain() to stdout. What you stare at while tuning."""

    def write(self, est: Estimate) -> None:
        print(est.explain(), flush=True)


class JsonSink:
    """One JSON line per write, throttled. This is what the Rust node reads."""

    def __init__(self, config: Config) -> None:
        self._config = config
        # Throttle on the Rx timestamp, not the wall clock, so a replay emits the
        # same lines a live run would.
        self._interval_ms = 1000.0 / config.write_hz if config.write_hz > 0 else 0.0
        self._next_ms: float | None = None

    def write(self, est: Estimate) -> None:
        if self._next_ms is not None and est.t_ms < self._next_ms:
            return
        self._next_ms = est.t_ms + self._interval_ms
        print(est.to_json(self._config), flush=True)


# ---------------------------------------------------------------- entry point


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", default="config.json")
    p.add_argument("--serial", help="serial port, e.g. /dev/ttyACM0")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--replay", help="saved capture, one JSON object per line")
    p.add_argument(
        "--calibrate",
        type=int,
        metavar="SECONDS",
        help="measure empty-room baselines and write them to --config",
    )
    p.add_argument(
        "--emit",
        action="store_true",
        help="print room-state JSON instead of human-readable lines",
    )
    args = p.parse_args()
    if not args.serial and not args.replay:
        p.error("give either --serial or --replay")
    return args


def main() -> None:
    args = parse_args()
    config = Config.load(args.config)

    frames = (
        iter_recording(args.replay, config)
        if args.replay
        else iter_serial(args.serial, args.baud, config)
    )

    if args.calibrate:
        updated = config.with_baselines(measure_baselines(frames, args.calibrate, config))
        updated.save(args.config)
        log(f"baselines written to {args.config}")
        return

    locator = Locator(config)
    sink = JsonSink(config) if args.emit else PrintSink()
    log(
        f"room={config.room_id} tx={len(config.tx)} sharpness={config.sharpness} "
        f"stretch={config.stretch} gate={config.gate}"
    )

    for frame in frames:
        sink.write(locator.update(frame))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("stopped")
