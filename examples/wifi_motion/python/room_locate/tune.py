#!/usr/bin/env python3
"""
Two-stage tuner. Stage one picks `gate` from an empty-room capture. Stage two sweeps
`sharpness` and `stretch` against a labeled capture and reports mean error in metres.

    python tune.py --gate data/empty.jsonl
    python tune.py --position data/spots.jsonl
    python tune.py --gate data/empty.jsonl --position data/spots.jsonl --write

Run the gate stage first. A gate set too high discards frames the position stage needs.
`--write` patches the winning values into config.json; without it nothing is modified.

Requires a `spots` map in config.json: {"1": [0.66, 0.93], "2": [1.32, 0.93], ...}
"""

from __future__ import annotations

import argparse
import math
import statistics
from dataclasses import replace

from room_locate import (
    Config,
    Locator,
    excess_wander,
    iter_recording,
    log,
    warn_baseline_outliers,
)

SHARPNESS_GRID = [1.0, 1.5, 2.0, 2.5, 3.0, 4.0]
STRETCH_GRID = [1.0, 1.2, 1.4, 1.6, 1.8, 2.0]
GATE_GRID = [0.002, 0.005, 0.01, 0.02, 0.03, 0.05, 0.08]


def measure_baselines(frames, config: Config) -> dict[str, float]:
    """Median wander per link across a whole empty-room capture.

    Median rather than mean, so an accidental walk-through barely moves it. Lives here
    rather than in room_locate.py because tuning is the only thing that measures
    baselines; the locator only ever reads them back out of config.json.
    """
    samples: dict[str, list[float]] = {mac: [] for mac in config.tx}
    for frame in frames:
        for mac, link in frame.links.items():
            if link.alive and mac in samples:
                samples[mac].append(link.wander)
    out: dict[str, float] = {}
    for mac, values in samples.items():
        if values:
            out[mac] = round(statistics.median(values), 6)
            log(f"  {mac}  median={out[mac]:.6f}  n={len(values)}")
        else:
            out[mac] = 0.0
            log(f"  {mac}  NO SAMPLES, check that this transmitter is running")
    return out


# ---------------------------------------------------------------- stage one


def stage_gate(path: str, config: Config) -> tuple[dict[str, float], float]:
    """Baselines from the empty room, then the false-occupancy rate at each gate.

    Returns both, so main does not have to measure the same capture a second time.
    """
    log(f"\n=== stage 1: gate, from {path} ===")
    # Read once. Baselines have to exist before excess can be computed, so this needs
    # two passes over the frames, but not two passes over the file.
    frames = list(iter_recording(path, config))
    if not frames:
        raise SystemExit(f"no usable frames in {path}")

    baselines = measure_baselines(frames, config)
    config = replace(config, baseline=baselines)
    warn_baseline_outliers(config)

    totals = [sum(excess_wander(frame, config).values()) for frame in frames]

    log(f"\n{len(totals)} empty-room frames. Total excess wander across all links:")
    log(f"  median {statistics.median(totals):.5f}   max {max(totals):.5f}")
    log("\n  gate    false 'occupied'   verdict")
    # GATE_GRID is ascending, so the first gate that passes is the lowest one.
    best = None
    for gate in GATE_GRID:
        rate = sum(1 for t in totals if t >= gate) / len(totals)
        verdict = "too loose" if rate > 0.01 else "ok"
        if rate <= 0.01 and best is None:
            best = gate
        log(f"  {gate:<7.3f} {rate * 100:>8.1f}%          {verdict}")

    if best is None:
        # Reporting the loosest gate as though it had passed is how a contaminated
        # capture gets tuned against and believed. Say what actually happened.
        best = GATE_GRID[-1]
        log(
            f"\n  -> NO gate in the grid held false occupancy under 1%. Falling back "
            f"to {best}, the loosest one. This capture was probably not an empty "
            f"room: check the per-link medians above, re-record, and re-run."
        )
    else:
        log(f"\n  -> lowest gate holding false occupancy under 1%: {best}")
    log("     (lower is more sensitive; if the room reads empty with someone in it, lower it)")
    return baselines, best


# ---------------------------------------------------------------- stage two


def replay_errors(frames, config: Config):
    """Mean error per spot for one config. Returns (overall_mean, per_spot_means).

    Takes already-parsed frames, because the sweep calls this once per grid cell and
    re-reading the capture for each one made the tuner IO-bound for nothing.
    """
    locator = Locator(config)
    per_spot: dict[int, list[float]] = {}
    for frame in frames:
        est = locator.update(frame)
        if frame.spot is None or frame.spot not in config.spots or not est.occupied:
            continue
        tx, ty = config.spots[frame.spot]
        per_spot.setdefault(frame.spot, []).append(math.hypot(est.x - tx, est.y - ty))
    if not per_spot:
        return None, {}
    means = {spot: statistics.mean(errs) for spot, errs in per_spot.items()}
    return statistics.mean(means.values()), means


def stage_position(path: str, config: Config):
    """Sweep sharpness x stretch. Returns (sharpness, stretch, mean_error, per_spot)."""
    log(f"\n=== stage 2: sharpness and stretch, from {path} ===")

    # Parsed once for the whole sweep. build_frame only depends on config.tx, which
    # sharpness and stretch do not touch, so the same frames serve every grid cell.
    frames = list(iter_recording(path, config))
    if not frames:
        raise SystemExit(f"no usable frames in {path}")

    grid: dict[tuple[float, float], float] = {}
    for sharpness in SHARPNESS_GRID:
        for stretch in STRETCH_GRID:
            mean, _ = replay_errors(
                frames, replace(config, sharpness=sharpness, stretch=stretch)
            )
            if mean is not None:
                grid[(sharpness, stretch)] = mean

    if not grid:
        raise SystemExit(
            f"no labeled frames scored in {path}. Check that lines carry a `spot` field, "
            "that those spots exist in config.spots, and that the gate is not too high."
        )

    best = min(grid, key=grid.get)
    log("\nmean error in metres (lower is better, * marks the best)\n")
    log("            " + "".join(f"{s:>7.1f}" for s in STRETCH_GRID) + "   <- stretch")
    for sharpness in SHARPNESS_GRID:
        cells = ""
        for stretch in STRETCH_GRID:
            value = grid.get((sharpness, stretch))
            if value is None:
                cells += "      -"
            else:
                mark = "*" if (sharpness, stretch) == best else " "
                cells += f"{value:>6.2f}{mark}"
        log(f"  {sharpness:>6.1f}    {cells}")
    log("  ^ sharpness")

    mean, per_spot = replay_errors(
        frames, replace(config, sharpness=best[0], stretch=best[1])
    )
    log(f"\nbest: sharpness={best[0]} stretch={best[1]}  mean error {mean:.2f} m")
    log("\nper-spot error at those settings:")
    log("  spot   true (x, y)      mean error")
    for spot in sorted(per_spot):
        tx, ty = config.spots[spot]
        log(f"  {spot:<6} ({tx:.2f}, {ty:.2f})    {per_spot[spot]:.2f} m")
    worst = max(per_spot, key=per_spot.get)
    log(f"\n  worst spot: {worst} at {per_spot[worst]:.2f} m. Say why in the writeup.")
    log(f"  suggested radius_max: {max(per_spot.values()):.2f} "
        f"(circle should cover your worst case)")
    return best[0], best[1], mean, per_spot


# ---------------------------------------------------------------- entry point


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", default="config.json")
    p.add_argument("--gate", metavar="EMPTY_JSONL", help="empty-room capture")
    p.add_argument("--position", metavar="LABELED_JSONL", help="labeled spot capture")
    p.add_argument("--write", action="store_true", help="patch winners into --config")
    args = p.parse_args()
    if not args.gate and not args.position:
        p.error("give --gate, --position, or both")

    config = Config.load(args.config)
    updated = config

    if args.gate:
        baselines, gate = stage_gate(args.gate, config)
        updated = replace(updated, baseline=baselines, gate=gate)

    if args.position:
        if not updated.spots:
            raise SystemExit(
                "config.json needs a `spots` map, e.g.\n"
                '  "spots": {"1": [0.66, 0.93], "2": [1.32, 0.93], "3": [1.98, 0.93]}'
            )
        sharpness, stretch, _, per_spot = stage_position(args.position, updated)
        updated = replace(
            updated,
            sharpness=sharpness,
            stretch=stretch,
            radius_max=round(max(per_spot.values()), 2),
        )

    if args.write:
        updated.save(args.config)
        log(f"\nwritten to {args.config}: gate={updated.gate} "
            f"sharpness={updated.sharpness} stretch={updated.stretch} "
            f"radius_max={updated.radius_max}")
    else:
        log("\nnothing written. Re-run with --write to patch config.json.")


if __name__ == "__main__":
    main()
