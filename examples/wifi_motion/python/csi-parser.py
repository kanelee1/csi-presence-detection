#!/usr/bin/env python3
"""
csi_web.py  --  Live CSI viewer served from the Raspberry Pi.

What this does, end to end:
  1. Opens the ESP32-S3's USB-serial port (the same /dev/ttyACM0 you read with
     picocom) and reads it line by line in a background thread.
  2. Parses every line that contains "CSI_DATA" into per-subcarrier amplitude
     and phase. (A subcarrier is one narrow frequency slice of the WiFi channel;
     the board reports one complex number per subcarrier per packet.)
  3. Runs a tiny web server. Any browser on the same network opens the page and
     receives a live stream of parsed frames over Server-Sent Events (SSE) --
     think of SSE as a one-way HTTP response that never closes, so the server
     can keep pushing new lines to the browser. No WebSocket library needed.

Why a server instead of the browser talking to the port directly:
  esp-csi ships csi_viewer.html, but it uses the browser's Web Serial API, which
  can only reach a USB port on the SAME machine as the browser. Your board is on
  the Pi and you want to watch from a laptop, so the Pi has to read the port and
  relay the data over the network. That is exactly what this file is.

Dependencies: Python 3 standard library only. pyserial is used if present but is
NOT required -- there is a fallback that configures the port with `stty`.

Run it:
    python3 csi_web.py --port /dev/ttyACM0 --baud 115200
Then open the URL it prints from any browser on the network.

Rehearse without hardware:
    python3 csi_web.py --demo
This generates fake CSI frames (with a simulated "motion" burst every few
seconds) so you can check the GUI looks right before the demo.
"""

import argparse
import json
import math
import queue
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------------------
# Shared state between the serial-reader thread and the web-server threads.
# Each connected browser gets its own bounded queue. The reader thread pushes
# one parsed frame (a dict) into every client queue. Bounded + drop-oldest means
# a slow browser can never make the whole server lag behind the hardware.
# ---------------------------------------------------------------------------
clients = set()            # set of queue.Queue, one per connected browser
clients_lock = threading.Lock()

# Simple counters so the startup banner / logs can show it's alive.
stats = {"lines": 0, "csi_frames": 0, "bad": 0}


def broadcast(frame: dict):
    """Hand one parsed frame to every connected browser."""
    payload = json.dumps(frame, separators=(",", ":"))
    with clients_lock:
        for q in list(clients):
            try:
                q.put_nowait(payload)
            except queue.Full:
                # Browser is behind. Throw away its oldest frame and keep the
                # newest -- for a live view, fresh data matters more than old.
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except queue.Empty:
                    pass


# ---------------------------------------------------------------------------
# Parsing one serial line into amplitude / phase.
#
# A real line looks like (the CSI array is the quoted final field):
#   CSI_DATA,0,94:d9:b3:80:8c:81,-30,11,1,6,...,128,1,"[67,48,4,0,...]"
#
# Field order is fixed by the firmware. We only rely on the parts that are
# stable across firmware variants: type/id/mac/rssi/rate at the FRONT, and the
# bracketed data array at the END. We locate the array by finding the first '['
# and the last ']', which is robust whether or not the field is quoted and
# ignores any log text the chip may print on the same line.
#
# The array is interleaved [imag_0, real_0, imag_1, real_1, ...], two int8
# values per subcarrier. Per subcarrier:
#   amplitude = sqrt(real^2 + imag^2)   (how strong that frequency slice came in)
#   phase     = atan2(imag, real)       (how much it was rotated in time)
# Motion in the room changes these values packet to packet -- that's the whole
# basis of WiFi sensing.
# ---------------------------------------------------------------------------
def parse_csi_line(line: str):
    idx = line.find("CSI_DATA")
    if idx < 0:
        return None                      # not a CSI line (probably a log line)
    line = line[idx:]

    start = line.find("[")
    end = line.rfind("]")
    if start < 0 or end < 0 or end <= start:
        return None                      # array missing or line was cut short

    # Parse the bracketed integer array. If the line was truncated mid-array
    # (serial buffering), json.loads raises and we skip this frame.
    try:
        raw = json.loads(line[start:end + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        return None

    # Metadata fields sit before the array, comma-separated. Front fields are
    # stable: [0]=type [1]=id [2]=mac [3]=rssi [4]=rate.
    header = line[:start].rstrip(', "')
    fields = header.split(",")
    mac = fields[2] if len(fields) > 2 else "-"
    rssi = fields[3] if len(fields) > 3 else "-"
    rate = fields[4] if len(fields) > 4 else "-"
    # channel index differs by format (full: 16, C5/C6: 8). Best-effort only.
    nf = len(fields)
    if nf >= 24:
        channel = fields[16]
    elif nf >= 14:
        channel = fields[8]
    else:
        channel = "-"

    # Interleaved imag/real -> amplitude & phase per subcarrier.
    n = len(raw) // 2
    amp = [0.0] * n
    phase = [0.0] * n
    for i in range(n):
        imag = raw[2 * i]
        real = raw[2 * i + 1]
        amp[i] = math.hypot(real, imag)
        phase[i] = math.atan2(imag, real)

    return {
        "amp": [round(a, 2) for a in amp],
        "phase": [round(p, 3) for p in phase],
        "mac": mac,
        "rssi": rssi,
        "rate": rate,
        "channel": channel,
        "n": n,
    }


# ---------------------------------------------------------------------------
# Serial reader thread: real hardware.
# ---------------------------------------------------------------------------
def open_serial(port: str, baud: int):
    """
    Return a file-like object yielding lines from the port.

    Prefers pyserial if it's installed (cleanest). If it isn't, falls back to
    configuring the tty with `stty` and reading the device as a plain file --
    so this runs on a bare Pi with nothing pip-installed. For a USB-CDC device
    (ttyACM*) the baud rate is largely cosmetic, but we set it anyway to match
    what you use with picocom.
    """
    try:
        import serial  # pyserial
        print(f"[serial] using pyserial on {port} @ {baud}")
        return serial.Serial(port, baud, timeout=1)
    except ImportError:
        print(f"[serial] pyserial not found; using stty + file read on {port}")
        # `raw` = don't let the terminal layer mangle bytes; -echo = don't echo.
        subprocess.run(["stty", "-F", port, str(baud), "raw", "-echo"],
                       check=False)
        return open(port, "rb", buffering=0)


def serial_reader(port: str, baud: int):
    ser = open_serial(port, baud)
    # pyserial exposes .readline(); the file fallback does too (binary).
    while True:
        try:
            raw = ser.readline()
        except Exception as e:
            print(f"[serial] read error: {e}; retrying in 2s")
            time.sleep(2)
            try:
                ser = open_serial(port, baud)
            except Exception as e2:
                print(f"[serial] reopen failed: {e2}")
            continue
        if not raw:
            continue
        line = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else raw
        stats["lines"] += 1
        frame = parse_csi_line(line)
        if frame is None:
            stats["bad"] += 1
            continue
        stats["csi_frames"] += 1
        broadcast(frame)


# ---------------------------------------------------------------------------
# Serial reader thread: --demo mode (no hardware).
# Generates plausible-looking CSI so you can test/rehearse the GUI. Amplitudes
# follow a smooth curve across subcarriers plus noise; every ~4 seconds a
# "motion" burst adds a jolt so the motion indicator visibly reacts.
# ---------------------------------------------------------------------------
def demo_reader():
    n = 64                                  # pretend 64 subcarriers
    t = 0.0
    print("[demo] generating synthetic CSI frames at ~50 Hz")
    while True:
        t += 0.02
        motion = 1.0
        # burst of movement for ~0.8s out of every 4s
        if (t % 4.0) < 0.8:
            motion = 1.0 + 6.0 * math.sin(t * 30.0)
        amp, phase = [], []
        for i in range(n):
            base = 20 + 15 * math.sin(i / 6.0)            # shape across freq
            wobble = 3 * math.sin(t * 2 + i / 4.0) * motion
            noise = ((i * 928 + int(t * 1000)) % 7) - 3   # cheap deterministic noise
            a = max(0.0, base + wobble + noise)
            amp.append(round(a, 2))
            phase.append(round(math.sin(t + i / 5.0), 3))
        broadcast({
            "amp": amp, "phase": phase,
            "mac": "de:mo:00:00:00:01", "rssi": "-42",
            "rate": "11", "channel": "6", "n": n,
        })
        stats["csi_frames"] += 1
        time.sleep(0.02)


# ---------------------------------------------------------------------------
# Web server. Two routes:
#   GET /         -> the single-page GUI (HTML+JS below, no external files)
#   GET /stream   -> the SSE feed of parsed frames
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # silence per-request console spam

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/stream":
            self.stream_sse()
        else:
            self.send_response(404)
            self.end_headers()

    def stream_sse(self):
        # SSE handshake: the special content-type tells the browser's
        # EventSource to keep the connection open and treat each "data:" block
        # as one message.
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        q = queue.Queue(maxsize=8)      # small buffer -> low latency, drop-oldest
        with clients_lock:
            clients.add(q)
        try:
            while True:
                try:
                    payload = q.get(timeout=15)
                    self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    # No data for a while: send a comment as a keep-alive ping
                    # so proxies/browsers don't drop an idle connection.
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass                         # browser tab closed -- normal
        finally:
            with clients_lock:
                clients.discard(q)


def lan_ip():
    """Best-effort: find the Pi's LAN IP so we can print a clickable URL."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))       # no packets sent; just picks the route
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    ap = argparse.ArgumentParser(description="Live CSI web viewer for the Pi")
    ap.add_argument("--port", default="/dev/ttyACM0",
                    help="serial device (default /dev/ttyACM0)")
    ap.add_argument("--baud", type=int, default=115200,
                    help="baud rate (default 115200)")
    ap.add_argument("--http-port", type=int, default=8080,
                    help="web server port (default 8080)")
    ap.add_argument("--demo", action="store_true",
                    help="generate fake CSI instead of reading hardware")
    args = ap.parse_args()

    reader = demo_reader if args.demo else (lambda: serial_reader(args.port, args.baud))
    threading.Thread(target=reader, daemon=True).start()

    httpd = ThreadingHTTPServer(("0.0.0.0", args.http_port), Handler)
    ip = lan_ip()
    print("=" * 60)
    print(f"  CSI web viewer running.")
    print(f"  On the Pi:            http://localhost:{args.http_port}/")
    print(f"  From another device:  http://{ip}:{args.http_port}/")
    if args.demo:
        print("  MODE: --demo (synthetic data, no hardware)")
    else:
        print(f"  Reading: {args.port} @ {args.baud} baud")
    print("  Ctrl-C to stop.")
    print("=" * 60)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping.")


if __name__ == "__main__":
    main()