#!/usr/bin/env python3
"""
presence.py -- Human presence / motion detection from raw CSI, on the Pi.

This is the Python equivalent of what the esp_radar component computes on the
ESP32. Use it when you want the detection logic on the Pi (easier to iterate on,
easier to debug, all in a language you already know) instead of on the nodes.

It consumes the amplitude arrays that csi_web.py's parse_csi_line() already
produces, so the two files compose:

    from presence import PresenceDetector
    det = PresenceDetector.load("baseline.json")
    frame = parse_csi_line(line)
    result = det.feed(frame["amp"], time.time())
    if result:
        print(result)   # {'motion': True, 'occupied': True, ...}

Two-step workflow, same as the ESP-IDF console tool's train_start/train_stop:

    1. Calibrate with an EMPTY room (leave, close the door, wait):
           python3 presence.py --calibrate 60 --port /dev/ttyACM0
       Writes baseline.json.

    2. Run detection:
           python3 presence.py --port /dev/ttyACM0

Success for step 1 looks like: "calibration complete, 1200 windows" and a
baseline.json containing two non-zero thresholds. If motion_threshold comes out
at ~0, the room was not actually empty or the link was dead.
"""

import argparse
import json
import math
import sys
import time
from collections import deque

import numpy as np


# --- Tunables -------------------------------------------------------------
# WINDOW_SECONDS: how much history each decision looks at. Human motion puts
#   most of its energy below ~10 Hz, so 1 second is plenty of context and keeps
#   the detector responsive.
# HOP_SECONDS: how often a decision comes out. 0.1 s -> 10 decisions/second.
# GRID_HZ: the fixed rate we resample onto. Packets from the radio arrive
#   irregularly (the node has to share the radio with its own transmissions),
#   and every downstream statistic assumes even spacing.
WINDOW_SECONDS = 1.0
HOP_SECONDS = 0.1
GRID_HZ = 30.0

# How many standard deviations above the empty-room mean counts as a detection.
# Higher = fewer false alarms, less sensitive. On synthetic test data, 5 left a
# ~7% false-motion rate in an empty room while 6 dropped it to zero with no loss
# in detection, so 6 is the default. Re-tune against your own real captures --
# this number is the main knob you have.
THRESHOLD_SIGMA = 6.0

# Hysteresis. Without this the output flickers on and off many times a second
# right at the threshold, which looks broken even when the features are fine.
ASSERT_WINDOWS = 2      # consecutive windows above threshold to turn ON
CLEAR_WINDOWS = 8       # consecutive windows below threshold to turn OFF

# How long after the last detected motion we still call the room occupied.
# See the note at the bottom of this file about why this matters.
OCCUPANCY_HOLD_SECONDS = 30.0


class PresenceDetector:
    def __init__(self, valid_idx=None, baseline_shape=None,
                 motion_threshold=None, static_threshold=None):
        # Which subcarrier indices are usable. Rather than hardcoding the
        # index map (it differs between LLTF / HT-LTF and between chip
        # families), we learn it during calibration: any subcarrier that is
        # essentially always zero is a guard or null carrier and gets dropped.
        self.valid_idx = valid_idx

        # The average normalized channel shape of the empty room. A body
        # changes this even while standing still -- that's the static presence
        # signal.
        self.baseline_shape = (np.array(baseline_shape, dtype=float)
                               if baseline_shape is not None else None)

        self.motion_threshold = motion_threshold
        self.static_threshold = static_threshold

        # Resampling state: raw (timestamp, normalized amplitude vector) pairs
        # waiting to be placed on the fixed time grid.
        self._pending = deque(maxlen=4096)
        self._grid = deque(maxlen=int(WINDOW_SECONDS * GRID_HZ))
        self._next_grid_t = None
        self._last_emit = 0.0

        # Hysteresis counters and latched output state.
        self._above = 0
        self._below = 0
        self._motion_latched = False
        self._last_motion_time = 0.0

    # -- Step 1 + 2: normalize one packet ---------------------------------
    @staticmethod
    def _normalize(amp):
        """
        Turn one packet's raw amplitudes into a gain-independent shape vector.

        THIS IS THE STEP THAT MATTERS MOST. The ESP32's receiver runs automatic
        gain control: it turns its own amplification up and down depending on
        how strong the incoming packet is. That means the absolute amplitude
        numbers jump around for reasons that have nothing to do with the room.
        Dividing by the packet's own mean removes that common scale factor and
        leaves only the *shape* across frequency, which is what the room
        actually determines.
        """
        a = np.asarray(amp, dtype=float)
        m = a.mean()
        if m <= 1e-9:
            return None          # dead packet, all zeros
        return a / m

    def _push(self, vec, t):
        """Place a normalized packet onto the fixed-rate time grid."""
        if self._next_grid_t is None:
            self._next_grid_t = t
        self._pending.append((t, vec))

        step = 1.0 / GRID_HZ
        # Emit grid samples using the most recent packet at or before each
        # grid time (zero-order hold). Simple, cheap, and good enough at these
        # rates -- linear interpolation buys almost nothing here.
        while self._next_grid_t <= t:
            best = None
            for (pt, pv) in self._pending:
                if pt <= self._next_grid_t:
                    best = pv
                else:
                    break
            if best is not None:
                self._grid.append(best)
            self._next_grid_t += step
            # Drop pending packets we've moved past.
            while self._pending and self._pending[0][0] < self._next_grid_t - step:
                self._pending.popleft()

    # -- Step 5: the two features -----------------------------------------
    def _features(self):
        """
        Compute (motion, static_distance) from the current window.

        motion: for each subcarrier, how much it varied over the window
          relative to its own average -- the coefficient of variation. A person
          moving physically changes the paths the radio takes to get from the
          transmitter to the receiver, so the per-subcarrier amplitudes wobble.
          We take the MEDIAN across subcarriers, not the mean, because a couple
          of subcarriers are always noisy and would drag a mean around.

        static_distance: how different this window's average shape is from the
          empty-room baseline. A still body is still an obstacle, so it shifts
          the average even with no movement.
        """
        if len(self._grid) < self._grid.maxlen:
            return None

        M = np.stack(self._grid)                    # (time, subcarriers)
        if self.valid_idx is not None:
            M = M[:, self.valid_idx]

        col_mean = M.mean(axis=0)
        col_std = M.std(axis=0)
        cv = col_std / (np.abs(col_mean) + 1e-9)
        motion = float(np.median(cv))

        static_distance = 0.0
        if self.baseline_shape is not None:
            shape = col_mean / (np.linalg.norm(col_mean) + 1e-9)
            base = self.baseline_shape / (np.linalg.norm(self.baseline_shape) + 1e-9)
            # 1 - cosine similarity. 0 = identical to the empty room.
            static_distance = float(1.0 - np.dot(shape, base))

        return motion, static_distance

    # -- Public API --------------------------------------------------------
    def feed(self, amp, t=None):
        """
        Feed one parsed packet. Returns a result dict roughly every HOP_SECONDS,
        or None in between.
        """
        t = time.time() if t is None else t
        vec = self._normalize(amp)
        if vec is None:
            return None
        self._push(vec, t)

        if t - self._last_emit < HOP_SECONDS:
            return None
        self._last_emit = t

        f = self._features()
        if f is None:
            return None
        motion_val, static_val = f

        # Threshold with hysteresis.
        if self.motion_threshold is None:
            return {"motion_value": motion_val, "static_value": static_val,
                    "calibrated": False}

        if motion_val > self.motion_threshold:
            self._above += 1
            self._below = 0
        else:
            self._below += 1
            self._above = 0

        if not self._motion_latched and self._above >= ASSERT_WINDOWS:
            self._motion_latched = True
        elif self._motion_latched and self._below >= CLEAR_WINDOWS:
            self._motion_latched = False

        if self._motion_latched:
            self._last_motion_time = t

        static_present = (self.static_threshold is not None
                          and static_val > self.static_threshold)
        recently_moved = (t - self._last_motion_time) < OCCUPANCY_HOLD_SECONDS

        return {
            "motion": self._motion_latched,
            "occupied": bool(recently_moved or static_present),
            "static_present": bool(static_present),   # least trustworthy field
            "motion_value": round(motion_val, 5),
            "static_value": round(static_val, 5),
            "calibrated": True,
        }

    # -- Calibration -------------------------------------------------------
    @classmethod
    def calibrate(cls, frames, seconds):
        """
        Learn the empty-room baseline. `frames` is an iterable of
        (amplitude_list, timestamp). Run this with nobody in the room.
        """
        det = cls()
        motion_samples, shapes = [], []
        t0 = None

        for amp, t in frames:
            t0 = t if t0 is None else t0
            if t - t0 > seconds:
                break
            vec = det._normalize(amp)
            if vec is None:
                continue
            det._push(vec, t)
            f = det._features()
            if f is not None:
                motion_samples.append(f[0])
                M = np.stack(det._grid)
                shapes.append(M.mean(axis=0))

        if len(motion_samples) < 10:
            raise RuntimeError(
                f"only {len(motion_samples)} windows collected -- is the link "
                "alive? Check that CSI packets are actually arriving.")

        shape_stack = np.stack(shapes)
        mean_shape = shape_stack.mean(axis=0)

        # Learn which subcarriers are real: guard and null carriers sit at
        # essentially zero the whole time.
        valid = np.where(mean_shape > 0.05 * mean_shape.max())[0]

        m = np.array(motion_samples)
        motion_threshold = float(m.mean() + THRESHOLD_SIGMA * m.std())

        # Static threshold: how much the empty room's own shape wanders against
        # its own average. Anything meaningfully beyond that is an obstacle.
        base = mean_shape[valid]
        base_n = base / (np.linalg.norm(base) + 1e-9)
        dists = []
        for s in shape_stack:
            sv = s[valid]
            sv = sv / (np.linalg.norm(sv) + 1e-9)
            dists.append(1.0 - float(np.dot(sv, base_n)))
        d = np.array(dists)
        static_threshold = float(d.mean() + THRESHOLD_SIGMA * d.std())

        return cls(valid_idx=valid.tolist(),
                   baseline_shape=base.tolist(),
                   motion_threshold=motion_threshold,
                   static_threshold=static_threshold), len(motion_samples)

    def save(self, path):
        with open(path, "w") as f:
            json.dump({
                "valid_idx": self.valid_idx,
                "baseline_shape": (list(self.baseline_shape)
                                   if self.baseline_shape is not None else None),
                "motion_threshold": self.motion_threshold,
                "static_threshold": self.static_threshold,
            }, f, indent=2)

    @classmethod
    def load(cls, path):
        with open(path) as f:
            d = json.load(f)
        return cls(**d)


# ---------------------------------------------------------------------------
# Minimal serial front end so this file runs on its own. In the real system
# you'd import PresenceDetector into csi_web.py instead.
# ---------------------------------------------------------------------------
def parse_amp(line):
    """Extract per-subcarrier amplitude from one csi_recv serial line."""
    i = line.find("CSI_DATA")
    if i < 0:
        return None
    line = line[i:]
    s, e = line.find("["), line.rfind("]")
    if s < 0 or e <= s:
        return None
    try:
        raw = json.loads(line[s:e + 1])
    except ValueError:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    # Interleaved [imag_0, real_0, imag_1, real_1, ...], two int8 per subcarrier.
    return [math.hypot(raw[2 * k + 1], raw[2 * k]) for k in range(len(raw) // 2)]


def serial_frames(port, baud):
    import serial
    ser = serial.Serial(port, baud, timeout=1)
    while True:
        raw = ser.readline()
        if not raw:
            continue
        amp = parse_amp(raw.decode("utf-8", errors="ignore"))
        if amp:
            yield amp, time.time()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--baseline", default="baseline.json")
    ap.add_argument("--calibrate", type=float, metavar="SECONDS",
                    help="record an empty room for N seconds and write baseline")
    args = ap.parse_args()

    frames = serial_frames(args.port, args.baud)

    if args.calibrate:
        print(f"calibrating for {args.calibrate:.0f}s -- LEAVE THE ROOM NOW")
        det, n = PresenceDetector.calibrate(frames, args.calibrate)
        det.save(args.baseline)
        print(f"calibration complete, {n} windows")
        print(f"  motion_threshold = {det.motion_threshold:.6f}")
        print(f"  static_threshold = {det.static_threshold:.6f}")
        print(f"  usable subcarriers = {len(det.valid_idx)}")
        print(f"wrote {args.baseline}")
        return

    det = PresenceDetector.load(args.baseline)
    print(f"loaded {args.baseline}; {len(det.valid_idx)} subcarriers")
    last = None
    for amp, t in frames:
        r = det.feed(amp, t)
        if r and (r["motion"], r["occupied"]) != last:
            last = (r["motion"], r["occupied"])
            state = ("MOTION" if r["motion"]
                     else "occupied (still)" if r["occupied"] else "empty")
            print(f"{time.strftime('%H:%M:%S')}  {state:18s} "
                  f"motion={r['motion_value']:.4f} static={r['static_value']:.4f}")


if __name__ == "__main__":
    main()