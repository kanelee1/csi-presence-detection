#!/usr/bin/env python3
"""
Labeled recorder. Stamps a ground-truth spot number onto every line from the Rx.

    python record.py --serial /dev/ttyACM0 --out data/empty.jsonl
    python record.py --serial /dev/ttyACM0 --out data/spots.jsonl --labeled

Unlabeled mode just captures raw lines, which is what you want for the empty room.
Labeled mode prompts for a spot number and stamps every line until you change it.

Controls in labeled mode: type a spot number and press enter to start recording that
spot. Type `p` to pause (lines are dropped, not stamped). Type `q` to stop.

Lines the Rx emits that are not JSON are written through unchanged, so a capture is a
faithful record of the serial stream. room_locate.py skips them on replay.
"""

from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import time


# The Rx tags every JSON line with this so it survives sharing a console with ordinary
# ESP-IDF logs. room_locate.py carries its own copy; the two must agree.
PRESENCE_PREFIX = "PRESENCE:"


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def split_presence(line: str) -> tuple[str, str]:
    """Split an Rx line into its prefix and its JSON body.

    Returns ("", line) for a line with no prefix, so this keeps working if the firmware
    ever stops tagging its output.
    """
    if line.startswith(PRESENCE_PREFIX):
        return PRESENCE_PREFIX, line[len(PRESENCE_PREFIX) :].lstrip()
    return "", line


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
    started = time.monotonic()

    commands: "queue.Queue[str]" = queue.Queue()
    if args.labeled:
        threading.Thread(target=read_console, args=(commands,), daemon=True).start()
        log("labeled mode: type a spot number to begin, `p` to pause, `q` to quit")
    else:
        log("unlabeled mode: recording everything, ctrl-c to stop")

    with serial.Serial(args.serial, args.baud, timeout=1) as ser, open(args.out, "w") as out:
        log(f"reading {args.serial} -> {args.out}")
        while True:
            # 1. drain any console commands without blocking the serial read
            while not commands.empty():
                cmd = commands.get().lower()
                if cmd == "q":
                    log(f"stopping. {written} lines written to {args.out}")
                    log(f"per spot: {dict(sorted(counts.items()))}")
                    return
                if cmd == "p":
                    paused, spot = True, None
                    log("paused")
                elif cmd.isdigit():
                    spot, paused = int(cmd), False
                    log(f"recording spot {spot}")
                elif cmd:
                    log(f"unrecognized: {cmd!r} (use a number, `p`, or `q`)")

            # 2. one line of serial
            chunk = ser.readline()
            if not chunk:
                continue
            line = chunk.decode("utf-8", errors="replace").strip()
            if not line or paused:
                continue

            if spot is not None:
                # The prefix is put back exactly as found, so a capture stays a faithful
                # record of the serial stream and replays through the same parser.
                prefix, text = split_presence(line)
                if text.startswith("{"):
                    try:
                        body = json.loads(text)
                        body["spot"] = spot
                        line = prefix + json.dumps(body, separators=(",", ":"))
                    except ValueError:
                        pass  # unparseable lines are recorded verbatim, on purpose

            out.write(line + "\n")
            out.flush()
            written += 1
            key = "unlabeled" if spot is None else str(spot)
            counts[key] = counts.get(key, 0) + 1

            if written % 100 == 0:
                elapsed = time.monotonic() - started
                log(f"{written} lines, {written / elapsed:.1f}/s, spot={spot}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("stopped")
