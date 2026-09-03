#!/usr/bin/env python3
"""
Labeled recorder. Stamps a ground-truth spot number onto every frame from the Rx.

    python record.py --serial /dev/ttyACM0 --out data/empty.jsonl
    python record.py --serial /dev/ttyACM0 --out data/spots.jsonl --labeled

Unlabeled mode just captures, which is what you want for the empty room. Labeled mode
prompts for a spot number and stamps every frame until you change it.

Controls in labeled mode: type a spot number and press enter to start recording that
spot. Type `p` to pause (frames are dropped, not stamped). Type `q` to stop.

One output line per PRESENCE payload, so a line that arrived carrying two of them, which
happens on connect, is written out as two. Lines that are not payloads at all, meaning
ESP-IDF logs and the ROM boot banner, go through verbatim so a capture keeps the console
context next to the data. room_locate.py classifies those as noise on replay.

Parsing and serial framing are imported from room_locate.py rather than duplicated. The
two files are always copied to the Pi together.
"""

from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import time

from room_locate import (
    ANSI_RE,
    PRESENCE_PREFIX,
    decode_payload,
    iter_lines_or_idle,
    log,
    payload_starts,
)


def read_console(commands: "queue.Queue[str]") -> None:
    """Blocking stdin reads live on their own thread so serial never stalls."""
    for line in sys.stdin:
        commands.put(line.strip())
    commands.put("q")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial", required=True, help="serial port, e.g. /dev/ttyACM0")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--out", required=True, help="output .jsonl path")
    p.add_argument("--labeled", action="store_true", help="prompt for spot numbers")
    args = p.parse_args()

    import serial  # only needed here, so replay-only machines need not install it

    spot: int | None = None
    paused = args.labeled  # labeled runs start paused until you name a spot
    counts: dict[str, int] = {}
    written = 0
    noise = 0
    damaged = 0
    next_log = 100
    started = time.monotonic()

    commands: "queue.Queue[str]" = queue.Queue()
    if args.labeled:
        threading.Thread(target=read_console, args=(commands,), daemon=True).start()
        log("labeled mode: type a spot number to begin, `p` to pause, `q` to quit")
    else:
        log("unlabeled mode: recording everything, ctrl-c to stop")

    with serial.Serial(args.serial, args.baud, timeout=1) as ser, open(args.out, "w") as out:
        # Whatever is already buffered predates this process, and on the XIAO's USB
        # Serial/JTAG console it is usually the tail of a line written while nothing was
        # draining the port. See iter_serial in room_locate.py.
        ser.reset_input_buffer()
        log(f"reading {args.serial} -> {args.out}")

        for line in iter_lines_or_idle(ser):
            # 1. drain any console commands. iter_lines_or_idle yields None on a read
            #    timeout, so this still runs while the port is silent.
            while not commands.empty():
                cmd = commands.get().lower()
                if cmd == "q":
                    log(f"stopping. {written} frames written to {args.out}")
                    log(f"per spot: {dict(sorted(counts.items()))}")
                    log(f"noise: {noise}  damaged: {damaged}")
                    return
                if cmd == "p":
                    paused, spot = True, None
                    log("paused")
                elif cmd.isdigit():
                    spot, paused = int(cmd), False
                    log(f"recording spot {spot}")
                elif cmd:
                    log(f"unrecognized: {cmd!r} (use a number, `p`, or `q`)")

            # 2. one line of serial, or None while the port is quiet
            if line is None:
                continue
            text = ANSI_RE.sub("", line).strip()
            if not text or paused:
                continue

            starts = payload_starts(text)
            if not starts:
                out.write(text + "\n")
                out.flush()
                noise += 1
                continue

            # Re-serialized rather than passed through, because one line can carry more
            # than one payload and a capture is only replayable at one frame per line.
            kept = 0
            for start in starts:
                raw = decode_payload(text, start)
                if raw is None:
                    continue
                if spot is not None:
                    raw["spot"] = spot
                out.write(PRESENCE_PREFIX + json.dumps(raw, separators=(",", ":")) + "\n")
                kept += 1

            if kept < len(starts):
                damaged += 1
                if kept == 0:
                    # Nothing survived, so keep the line verbatim to be inspected later.
                    out.write(text + "\n")
            out.flush()

            written += kept
            key = "unlabeled" if spot is None else str(spot)
            counts[key] = counts.get(key, 0) + kept

            if written >= next_log:
                next_log = written + 100
                elapsed = time.monotonic() - started
                log(
                    f"{written} frames, {written / elapsed:.1f}/s, spot={spot}, "
                    f"noise={noise}, damaged={damaged}"
                )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("stopped")
