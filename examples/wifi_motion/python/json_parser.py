#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Parley Labs
# SPDX-License-Identifier: Apache-2.0
'''
json_parser.py -- read PRESENCE JSON from the receiver, redraw it in place.

The receiver prints a PRESENCE:{...} line every 100 ms, too fast to read as it
scrolls past. This redraws the same fixed-height block a few times a second
instead, so the table stays still and only the numbers move.

    python3 json_parser.py

Ctrl-C to stop. Nothing else may hold the port -- close idf.py monitor first.

Every field in the JSON is shown. Two things are derived on top, because a raw
wander/jitter number says nothing on its own:

  bar   The value the metric has to exceed to trip its verdict. The firmware
        tests `value * sensitivity > threshold`, so the bar is th / sens.
  %     value / bar. The verdict trips at 100%, which makes "how close did I
        get" a single readable number.

  peak  The highest value seen since the program started, and its own %. This
        is the one to watch while walking around: if peak jitter never reaches
        100%, `moving` cannot fire and no amount of walking will change that.
        Peaks reset whenever a calibration pass starts.

The peak-hold works against the firmware as it stands. The bar and % columns do
not: `wander_th`/`jitter_th` are not in the PRESENCE line, so they read `--`
until the firmware is extended to send them -- which is a change to a line shape
other people parse, so it needs agreeing first. Meanwhile the thresholds are in
the receiver's boot log and in the line it prints after each calibration pass;
divide by the sensitivity there to get the bar by hand.
'''

import json
import sys
import time

import serial

# The XIAO has no USB-UART bridge, so on the Pi it shows up as ttyACM, not
# ttyUSB. Check with: ls /dev/ttyACM*
SERIAL_PORT = '/dev/ttyACM0'

# Ignored by the hardware -- this is USB CDC, not a real UART. pyserial just
# wants a number.
BAUD_RATE = 115200

# Redraws per second. The port is still read at full speed; only the screen is
# slowed down. Do NOT sleep in the read loop instead: inbound is 10 Hz, so
# sleeping once per line means the backlog grows and you end up watching the past.
DRAW_HZ = 5

PREFIX = 'PRESENCE:'

# Highest wander/jitter seen per link, keyed by MAC. Peak-hold matters because
# the screen redraws slower than the data arrives and because a walk past the
# link lasts a fraction of a second -- the instantaneous value you happen to
# catch is not the one that decides anything.
peaks = {}


def draw(lines, height=[0]):
    '''Overwrite the previous block in place.

    Moves the cursor up by however many lines were drawn last time, then rewrites
    each one. \033[K clears from the cursor to end of line, so a shorter line
    does not leave the tail of a longer one behind. Nothing above the block is
    touched, so the scrollback stays intact.
    '''
    out = []
    if height[0]:
        out.append('\033[{}A'.format(height[0]))
    for line in lines:
        out.append('\033[K' + line + '\n')
    sys.stdout.write(''.join(out))
    sys.stdout.flush()
    height[0] = len(lines)


def bar_of(link, kind):
    '''The value `kind` must exceed to trip, or None if the firmware is older.

    Mirrors the firmware test `value * sensitivity > threshold`. Note this means
    a LARGER sensitivity lowers the bar, i.e. makes the link more sensitive --
    the opposite of what docs/FIRMWARE_NOTES.md line 570 claims.
    '''
    threshold = link.get(kind + '_th')
    sensitivity = link.get(kind + '_sens')
    if threshold is None or not sensitivity:
        return None
    return threshold / sensitivity


def metric_line(kind, value, bar, peak):
    '''One metric as: current value, its bar, and the peak-hold, each with a %.

    The derived fields are formatted as strings first so the two branches come
    out the same width -- otherwise the columns shift the moment you point this
    at older firmware.
    '''
    if bar:
        bar_s = '{:.6f}'.format(bar)
        pct_s = '{:>5.0f}%'.format(100.0 * value / bar)
        peak_pct_s = '{:>5.0f}%'.format(100.0 * peak / bar)
    else:
        # No threshold in the JSON: show what we have rather than nothing.
        bar_s = '{:>8}'.format('--')
        pct_s = '{:>5}%'.format('--')
        peak_pct_s = '{:>5}%'.format('--')

    return '   {:<6} {:.6f}   bar {} {}   peak {:.6f} {}'.format(
        kind, value, bar_s, pct_s, peak, peak_pct_s)


def frame_lines(data):
    '''One PRESENCE frame as a fixed-height list of lines.'''
    # t is the receiver's microsecond clock since boot. Shown as seconds because
    # the raw integer is unreadable, but it is the same number -- a jump back
    # towards zero means the receiver rebooted under you.
    lines = ['t {:.1f}s   calibrating {}   phase {}   remaining {}s'.format(
        data.get('t', 0) / 1e6,
        data.get('calibrating', '?'),
        data.get('calib_phase', '?'),
        data.get('calib_remaining', '?'))]

    for link in data.get('links', []):
        mac = link.get('mac', '?')
        wander = link.get('wander', 0.0)
        jitter = link.get('jitter', 0.0)

        peak = peaks.setdefault(mac, {'wander': 0.0, 'jitter': 0.0})
        peak['wander'] = max(peak['wander'], wander)
        peak['jitter'] = max(peak['jitter'], jitter)

        lines.append('')
        lines.append('{}  alive {}  present {}  moving {}  rssi {:>4}  age {:>8}'
                     .format(mac,
                             link.get('alive', '?'),
                             link.get('present', '?'),
                             link.get('moving', '?'),
                             link.get('rssi', '?'),
                             link.get('age', '?')))
        # wander drives `present`; jitter drives `moving`, and `moving` is also
        # gated on `present` being true, so a jitter over 100% is necessary but
        # not sufficient.
        lines.append(metric_line('wander', wander, bar_of(link, 'wander'), peak['wander']))
        lines.append(metric_line('jitter', jitter, bar_of(link, 'jitter'), peak['jitter']))

    return lines


last_draw = 0.0
was_calibrating = False

try:
    with serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0.1) as ser:
        print('Listening on {}... Press Ctrl-C to stop.'.format(SERIAL_PORT))
        sys.stdout.write('\033[?25l')   # hide the cursor while it flickers about

        while True:
            line = ser.readline().decode('utf-8', errors='ignore').strip()

            # Boot banners and ESP_LOGx output share this console, and they are
            # not JSON. Checking the prefix first keeps them out of the parser.
            if not line.startswith(PREFIX):
                continue

            try:
                data = json.loads(line[len(PREFIX):])
            except json.JSONDecodeError:
                # A line cut in half, normal on the first read after connecting.
                continue

            # A new calibration invalidates the old peaks: the thresholds they
            # were measured against are about to change, and the pass itself
            # records you leaving the room.
            calibrating = bool(data.get('calibrating'))
            if calibrating and not was_calibrating:
                peaks.clear()
            was_calibrating = calibrating

            if time.time() - last_draw < 1.0 / DRAW_HZ:
                continue
            last_draw = time.time()

            draw(frame_lines(data))

except KeyboardInterrupt:
    pass
finally:
    sys.stdout.write('\033[?25h')       # restore the cursor
    sys.stdout.flush()
    print('Stopped.')
