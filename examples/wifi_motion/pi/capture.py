#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Parley Labs
# SPDX-License-Identifier: Apache-2.0
'''
capture.py -- read the CSI receiver's serial stream, validate every line, log CSV.

This is Phase 1e of docs/PLAN.md and it is deliberately dumb. Its only job is to
prove the pipe is trustworthy before anything is built on top of it: read lines,
throw away anything that is not a CSI row, check the rows that are, write them to
a CSV, and count what went wrong. No analysis, no plotting, no numpy.

Why it matters: every later stage assumes the byte stream is intact. A truncated
line silently produces a short CSI array, which produces wrong amplitudes, which
produces a presence detector that seems to work but does not. Catching that here
is much cheaper than debugging it in Phase 3.

Usage:
    python3 capture.py --list                          # show candidate serial ports
    python3 capture.py --seconds 300 --out test.csv    # the Phase 1 gate
    python3 capture.py --seconds 60 --stats            # the Phase 2 gate

--port is optional: with nothing given, an Espressif native-USB device is
autodetected (VID 0x303a). On the Pi that resolves to /dev/ttyACM0 -- note ACM,
not USB, because the XIAO has no USB-serial bridge chip. On Windows it resolves
to a COMx port. Baud rate is meaningless over USB CDC; --baud exists only because
pyserial requires a number.

Pass criteria, from docs/PLAN.md:
    Phase 1: >= 5,900 rows over 300 s, fewer than 1 bad line in 10,000.
    Phase 2: exactly 2 distinct MACs, each ~20 rows/sec, few id gaps.
'''

import argparse
import csv
import json
import sys
import time

# The 25 columns csi_recv_rx prints, in order. This list IS the firmware<->host
# interface -- it must stay identical to the header line the receiver emits at
# boot. Note field 21: the firmware calls it rx_format, while docs/PLAN.md line
# 200 calls it rx_state. The firmware's name is the real one.
COLUMNS = [
    'type', 'id', 'mac', 'rssi', 'rate', 'sig_mode', 'mcs', 'bandwidth',
    'smoothing', 'not_sounding', 'aggregation', 'stbc', 'fec_coding', 'sgi',
    'noise_floor', 'ampdu_cnt', 'channel', 'secondary_channel',
    'local_timestamp', 'ant', 'sig_len', 'rx_format', 'len', 'first_word',
    'data',
]

IDX_ID = 1
IDX_MAC = 2
IDX_RSSI = 3
IDX_LOCAL_TS = 18
IDX_LEN = 22

# Number of metadata fields, i.e. everything before the trailing CSI array.
N_META = len(COLUMNS) - 1

CSI_MARKER = 'CSI_DATA'

# A single row is ~1.3 KB. If we ever accumulate this much without seeing a
# newline something is badly wrong; drop it rather than growing without bound.
MAX_LINE_BYTES = 64 * 1024

ESPRESSIF_VID = 0x303A


# ---------------------------------------------------------------------------
# Parsing
#
# The CSI array is the final field and is full of commas, so it must be split
# off BEFORE the metadata is split. Splitting the whole line on commas first
# would shred the row into ~400 pieces. Reference: the upstream tool at
# examples/get-started/tools/csi_data_read_parse.py lines 200-225.
# ---------------------------------------------------------------------------
def parse_line(line):
    '''
    Split one serial line into (metadata list, CSI int list, note).

    On success returns (meta, arr, note) where note is None, or 'recovered_prefix'
    if junk preceded the CSI_DATA marker and was discarded.
    On failure returns (None, None, reason) with reason one of:
        not_csi        line has no CSI_DATA marker (boot banner, log line)
        no_array       no bracketed array found -- line cut short
        bad_array      array present but not parseable as a list of ints
        bad_cols       wrong number of metadata columns
        len_mismatch   array length disagrees with the len column
        trailing_junk  unexpected content after the closing bracket
    '''
    marker = line.find(CSI_MARKER)
    if marker < 0:
        return None, None, 'not_csi'

    note = None
    if marker > 0:
        # Something was printed onto the front of this row -- most likely an
        # ESP_LOGx from inside the Wi-Fi callback. We can salvage the row by
        # slicing from the marker, but the stream is not pristine and the caller
        # should know, so this is counted separately.
        note = 'recovered_prefix'
        line = line[marker:]

    start = line.find('[')
    end = line.rfind(']')
    if start < 0 or end <= start:
        return None, None, 'no_array'

    tail = line[end + 1:].strip().strip('"')
    if tail:
        return None, None, 'trailing_junk'

    try:
        arr = json.loads(line[start:end + 1])
    except ValueError:
        return None, None, 'bad_array'
    if not isinstance(arr, list) or not all(isinstance(v, int) for v in arr):
        return None, None, 'bad_array'

    # rstrip the comma, space and quote that sit between the last metadata
    # field and the opening bracket.
    meta = line[:start].rstrip(', "').split(',')
    if len(meta) != N_META:
        return None, None, 'bad_cols'

    try:
        declared = int(meta[IDX_LEN])
    except ValueError:
        return None, None, 'bad_cols'
    if declared != len(arr):
        return None, None, 'len_mismatch'

    return meta, arr, note


# ---------------------------------------------------------------------------
# Per-transmitter bookkeeping. Each TX stamps its own incrementing counter into
# the id column, so gaps in that counter are lost packets. Because every link is
# measured by the same receiver, local_timestamp is a shared clock across all
# transmitters with no board-to-board synchronisation needed.
# ---------------------------------------------------------------------------
class LinkStats:
    def __init__(self):
        self.rows = 0
        self.first_id = None
        self.last_id = None
        self.gaps = 0
        self.resets = 0
        self.rssi_sum = 0
        self.rssi_min = None
        self.rssi_max = None
        self.first_ts = None
        self.last_ts = None

    def update(self, meta):
        self.rows += 1

        try:
            pkt_id = int(meta[IDX_ID])
        except ValueError:
            pkt_id = None
        if pkt_id is not None:
            if self.first_id is None:
                self.first_id = pkt_id
            elif pkt_id > self.last_id:
                self.gaps += pkt_id - self.last_id - 1
            else:
                # Counter went backwards: the board rebooted, or the counter
                # wrapped. Either way the run of ids restarts here.
                self.resets += 1
                self.first_id = pkt_id
            self.last_id = pkt_id

        try:
            rssi = int(meta[IDX_RSSI])
        except ValueError:
            rssi = None
        if rssi is not None:
            self.rssi_sum += rssi
            self.rssi_min = rssi if self.rssi_min is None else min(self.rssi_min, rssi)
            self.rssi_max = rssi if self.rssi_max is None else max(self.rssi_max, rssi)

        try:
            local_ts = int(meta[IDX_LOCAL_TS])
        except ValueError:
            local_ts = None
        if local_ts is not None:
            if self.first_ts is None:
                self.first_ts = local_ts
            self.last_ts = local_ts

    @property
    def loss_pct(self):
        '''Lost packets as a percentage of what the id counter says was sent.'''
        expected = self.rows + self.gaps
        if expected == 0:
            return 0.0
        return 100.0 * self.gaps / expected

    @property
    def mean_rssi(self):
        return self.rssi_sum / self.rows if self.rows else 0.0


# ---------------------------------------------------------------------------
# Serial plumbing
# ---------------------------------------------------------------------------
def list_ports():
    from serial.tools import list_ports as lp
    return list(lp.comports())


def describe_ports(ports):
    if not ports:
        return '  (none found)'
    lines = []
    for p in ports:
        vid = getattr(p, 'vid', None)
        pid = getattr(p, 'pid', None)
        ids = '{:04x}:{:04x}'.format(vid, pid) if vid and pid else '?'
        lines.append('  {:<12} {:<12} {}'.format(p.device, ids, p.description or ''))
    return '\n'.join(lines)


def find_port():
    '''
    Pick the receiver's port automatically.

    The ESP32-S3's built-in USB peripheral registers under Espressif's vendor id,
    which is a much more reliable signal than the port name -- /dev/ttyACM0 and
    COM4 are not stable across reboots or across machines.
    '''
    ports = list_ports()
    scored = []
    for p in ports:
        if getattr(p, 'vid', None) == ESPRESSIF_VID:
            score = 2
        elif 'JTAG' in (p.description or '').upper():
            score = 1
        else:
            score = 0
        scored.append((score, p))

    best = [p for score, p in scored if score > 0]
    if len(best) == 1:
        return best[0].device
    if not best:
        raise SystemExit(
            'No Espressif USB device found. Ports visible right now:\n'
            + describe_ports(ports)
            + '\nPass one explicitly with --port.')
    raise SystemExit(
        'Several Espressif devices found -- pass one with --port:\n'
        + describe_ports(best))


def open_serial(port, baud):
    import serial
    # A short timeout keeps the read loop responsive to Ctrl-C without spinning.
    return serial.Serial(port, baud, timeout=0.1)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def print_summary(elapsed, good, bad_reasons, notes, links, out_path,
                  want_stats, target_seconds):
    bad = sum(bad_reasons.values())
    considered = good + bad

    print()
    print('=' * 68)
    print('capture summary')
    print('=' * 68)
    print('  elapsed          : {:.1f} s'.format(elapsed))
    print('  good rows        : {}'.format(good))
    print('  bad rows         : {}'.format(bad))
    print('  non-CSI lines    : {}   (boot banner, log output -- not an error)'
          .format(notes.get('not_csi', 0)))
    if good:
        print('  row rate         : {:.1f} rows/sec'.format(good / elapsed))

    recovered = notes.get('recovered_prefix', 0)
    if recovered:
        print()
        print('  WARNING: {} rows had junk printed onto the front of them and were'
              .format(recovered))
        print('  salvaged. Something is writing to the console from inside the')
        print('  Wi-Fi callback. Check the ESP_LOGI -> ESP_LOGD change from')
        print('  Phase 1b in csi_recv_rx/main/app_main.c.')

    if bad:
        print()
        print('  bad row breakdown:')
        for reason, count in sorted(bad_reasons.items(), key=lambda kv: -kv[1]):
            print('    {:<16} {}'.format(reason, count))

    # The Phase 1 gate: fewer than 1 bad line in 10,000.
    if considered:
        per_10k = 10000.0 * bad / considered
        print()
        print('  bad rate         : {:.2f} per 10,000'.format(per_10k))
        verdict = 'PASS' if per_10k < 1.0 else 'FAIL'
        print('  cleanliness      : {} (bar: < 1.00 per 10,000)'.format(verdict))

    # Row-count half of the gate, only meaningful for a fixed-length run.
    if target_seconds:
        expected = int(target_seconds * 20 * max(1, len(links)))
        floor = int(expected * 0.98)
        verdict = 'PASS' if good >= floor else 'FAIL'
        print('  row count        : {} vs {} expected for {:.0f} s x 20 Hz x {} TX'
              .format(good, expected, target_seconds, max(1, len(links))))
        print('  throughput       : {} (bar: >= {})'.format(verdict, floor))

    if out_path:
        print()
        print('  wrote            : {}'.format(out_path))

    if want_stats:
        print()
        print('-' * 68)
        print('per-transmitter stats ({} distinct MAC{})'
              .format(len(links), '' if len(links) == 1 else 's'))
        print('-' * 68)
        for mac in sorted(links):
            st = links[mac]
            print('  {}'.format(mac))
            print('    rows           : {}  ({:.1f}/sec)'
                  .format(st.rows, st.rows / elapsed if elapsed else 0.0))
            print('    id range       : {} .. {}'.format(st.first_id, st.last_id))
            print('    id gaps        : {}  ({:.2f}% loss)'
                  .format(st.gaps, st.loss_pct))
            if st.resets:
                print('    id resets      : {}  (board reboot or counter wrap)'
                      .format(st.resets))
            print('    rssi           : mean {:.1f} dBm, range {} .. {}'
                  .format(st.mean_rssi, st.rssi_min, st.rssi_max))
            if st.first_ts is not None and st.last_ts is not None:
                span_s = (st.last_ts - st.first_ts) / 1e6
                print('    local_timestamp: spans {:.1f} s of receiver clock'
                      .format(span_s))
    print()


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(
        description='Read and validate the CSI receiver serial stream.')
    ap.add_argument('--port', default=None,
                    help='serial device; autodetected if omitted')
    ap.add_argument('--baud', type=int, default=115200,
                    help='ignored over USB CDC, but pyserial wants a number')
    ap.add_argument('--seconds', type=float, default=0.0,
                    help='stop after N seconds (default: run until Ctrl-C)')
    ap.add_argument('--out', default=None,
                    help='CSV output path (default: csi_<timestamp>.csv; '
                         'use "none" to validate without writing)')
    ap.add_argument('--stats', action='store_true',
                    help='also report per-MAC row rate and id counter gaps')
    ap.add_argument('--list', action='store_true',
                    help='list serial ports and exit')
    ap.add_argument('--quiet', action='store_true',
                    help='no live progress line')
    args = ap.parse_args()

    if args.list:
        print('serial ports:')
        print(describe_ports(list_ports()))
        return 0

    port = args.port or find_port()

    if args.out is None:
        out_path = time.strftime('csi_%Y%m%d_%H%M%S.csv')
    elif args.out.lower() == 'none':
        out_path = None
    else:
        out_path = args.out

    ser = open_serial(port, args.baud)
    print('reading {} (baud {} -- ignored over USB)'.format(port, args.baud))
    if args.seconds:
        print('running for {:.0f} s; Ctrl-C to stop early'.format(args.seconds))
    else:
        print('running until Ctrl-C')

    writer = None
    fh = None
    if out_path:
        fh = open(out_path, 'w', newline='')
        writer = csv.writer(fh, lineterminator='\n')
        # host_ts is prepended for wall-clock correlation only ('I walked in at
        # 14:03'). It is jittery because of USB buffering -- for anything that
        # needs real timing, use the local_timestamp column, which the receiver
        # stamps in hardware.
        writer.writerow(['host_ts'] + COLUMNS)

    good = 0
    bad_reasons = {}
    notes = {}
    links = {}
    buf = bytearray()
    start = time.time()
    last_progress = start

    def bump(table, key):
        table[key] = table.get(key, 0) + 1

    try:
        while True:
            now = time.time()
            if args.seconds and now - start >= args.seconds:
                break

            waiting = getattr(ser, 'in_waiting', 0)
            chunk = ser.read(waiting if waiting else 1)
            if chunk:
                buf += chunk

            while True:
                nl = buf.find(b'\n')
                if nl < 0:
                    break
                raw = bytes(buf[:nl])
                del buf[:nl + 1]

                line = raw.decode('utf-8', errors='ignore').strip()
                if not line:
                    continue

                meta, arr, reason = parse_line(line)
                if meta is None:
                    if reason == 'not_csi':
                        bump(notes, 'not_csi')
                    else:
                        bump(bad_reasons, reason)
                    continue

                if reason:
                    bump(notes, reason)

                good += 1
                mac = meta[IDX_MAC]
                if mac not in links:
                    links[mac] = LinkStats()
                links[mac].update(meta)

                if writer:
                    writer.writerow(
                        ['{:.6f}'.format(now)] + meta
                        + [json.dumps(arr, separators=(',', ':'))])

            if len(buf) > MAX_LINE_BYTES:
                # No newline in 64 KB: the stream is not line-oriented any more.
                bump(bad_reasons, 'overlong_line')
                del buf[:]

            if not args.quiet and now - last_progress >= 1.0:
                last_progress = now
                bad = sum(bad_reasons.values())
                sys.stderr.write(
                    '\r  {:6.1f}s  {:7d} rows  {:5.1f}/s  {} bad  {} MAC   '
                    .format(now - start, good, good / (now - start), bad,
                            len(links)))
                sys.stderr.flush()
    except KeyboardInterrupt:
        pass
    finally:
        if not args.quiet:
            sys.stderr.write('\r' + ' ' * 70 + '\r')
            sys.stderr.flush()
        ser.close()
        if fh:
            fh.close()

    print_summary(max(time.time() - start, 1e-9), good, bad_reasons, notes,
                  links, out_path, args.stats, args.seconds)

    bad = sum(bad_reasons.values())
    considered = good + bad
    if considered and 10000.0 * bad / considered >= 1.0:
        return 1
    if good == 0:
        print('No CSI rows at all. Is a transmitter powered on, and are both')
        print('boards on channel 11?')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
