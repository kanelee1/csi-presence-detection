# Running the demo on real hardware

Bringing up the same system as `DEMOGUIDE.md`, but with four ESP32 boards
measuring an actual person instead of the Pi inventing one.

Read the synthetic guide first. Parts 2 onward are nearly identical and are not
re-explained here.

## What is different

Only one thing changes in the chain. The Pi stops making data up and starts reading it
from a receiver over USB.

```
4 ESP32 transmitters ─radio─> ESP32 receiver ─USB─> Pi ─mesh─> laptop ─> web page
```

Everything from the laptop onward is untouched.

There is a catch, and it is not optional. The software has no idea what an empty room
looks like until you show it one. Until you complete Phase A, the dot will be wrong in
ways that look like a broken program rather than an untuned one.

## Before you start

- All four transmitter boards powered and in position
- The receiver board plugged into the Pi by USB
- Nobody in the room except when the guide says otherwise
- About 45 minutes for Phase A

Confirm the geometry in `~/csi-locate/config.json` matches where the boards physically
are. If any board has moved even slightly since the last recording, Phase A has to be
redone.

---

# Phase A: teach it the room

Do this once. The result is a tuned `config.json` you can reuse until something moves.

## Step 1: Find the receiver

Connect to the Pi in window 1:

```
ssh kane@raspberrypi
```

```
tmux new -A -s capture
```

```
ls -l /dev/ttyACM*
```

You want `/dev/ttyACM0`. If you get a different number, use it everywhere below. If you
get nothing, the receiver is not plugged in or not powered.

## Step 2: Start the locator and calibrate

```
cd ~/csi-locate && python3 room_locate.py --serial /dev/ttyACM0
```

Now walk to the receiver and **press the BOOT button on it**.

Order matters. Opening the serial port can reset the board by itself, so pressing BOOT
before starting the program achieves nothing.

Leave the room immediately. Calibration takes 15 seconds of lead-in and then 30 seconds
of training, and the room must be empty and still for all of it. The receiver is
recording what silence looks like, and anything you do during those 45 seconds is learned
as normal.

## Step 3: Check it is actually working

Read the output from your laptop. You want four lines, each with a five-character MAC
ending and a number.

Three things to confirm:

- All four transmitters appear
- No number is exactly `0.000` on every single line
- The `rssi` values are not stronger than about -35

A reading of exactly zero forever means calibration did not take. Press BOOT again. This
failure is silent and shows no error, so check it deliberately.

An `rssi` stronger than -35 means the receiver is being overwhelmed by a transmitter that
is too close, which flattens out the very differences the system depends on. Reduce
transmit power before continuing.

Press `Ctrl` and `C` when satisfied.

## Step 4: Record the empty room

Start it, walk out, and leave it alone for five minutes.

```
python3 record.py --serial /dev/ttyACM0 --out data/empty-2026-09-01.jsonl
```

Press `Ctrl` and `C` to stop. This file teaches the software what quiet looks like on
each of the four links.

## Step 5: Record the nine taped spots

```
python3 record.py --serial /dev/ttyACM0 --out data/spots-2026-09-01.jsonl --labeled
```

It starts paused and does nothing until you tell it where you are.

For each of the nine floor markers:

1. Walk to the spot
2. Type its number and press enter
3. Stand still for about 30 seconds
4. Type `p` and press enter before walking to the next one

Type `q` when all nine are done.

Spot 1 is the top spot in the column nearest the receiver. Spot 9 is the bottom spot in
the column furthest from it.

Give every spot roughly the same amount of time, and visit them in a consistent order. If
a spot later looks wrong, a consistent order is what lets you tell a mislabelled run from
a genuinely difficult position.

**Do not press BOOT between Step 4 and Step 5.** Calibration records fresh reference
readings, and the empty-room numbers you just captured only describe the references that
existed when you captured them. If the board resets for any reason, and unplugging the
USB counts, go back to Step 2 and start over.

## Step 6: Tune

```
python3 tune.py --gate data/empty-2026-09-01.jsonl --position data/spots-2026-09-01.jsonl
```

This prints a table of settings and the average error in metres for each. Read it before
changing anything. Expect something around one metre. If every combination shows five
metres, something is wrong upstream and writing the results will not help.

When the numbers look sane, write them in:

```
python3 tune.py --gate data/empty-2026-09-01.jsonl --position data/spots-2026-09-01.jsonl --write
```

That edits `config.json` on the Pi. It changes only the tuning settings and the
baselines, never the room layout, so nothing on the laptop needs updating.

## Step 7: Save your work

From a PowerShell window on the laptop, copy the recordings and the tuned settings back:

```
scp -r kane@raspberrypi:~/csi-locate/data ./
```

```
scp kane@raspberrypi:~/csi-locate/config.json "C:\Users\Parley Labs\Desktop\csi-presence-detection\examples\wifi_motion\python\room_locate\config.json"
```

Do this now rather than later. The recordings are the only part of this project that
cannot be recreated once the boards come down off the walls.

---

# Phase B: run the live demo

## Step 8: Start the Pi

In window 1, on the Pi:

```
cd ~/csi-locate && python3 room_locate.py --serial /dev/ttyACM0 --emit | peat-room-node --storage ~/.peat/pi-store --identity ~/.peat/pi.key --name pi-room-a --bind 0.0.0.0:39100 publish --tee ~/csi-locate/data/demo-2026-09-01.jsonl
```

Press BOOT on the receiver again, because starting this reset the board.

`--tee` saves every reading to a file as it goes, so the demo doubles as a recording. Use
it every time.

Copy the long `id=` value from the output. You need it in the next step.

## Step 9 to 11: The laptop

Identical to the synthetic guide. Start the laptop node in the Ubuntu window with the
Pi's id, start `npm run dev` in a PowerShell window, open the address in a browser.

The one difference is what you should see. The dot now stays inside the room, because the
software clamps every estimate to the walls before publishing. If it leaves the room with
real data, something is genuinely broken.

## Step 12: The demonstration

Walk around the room and the dot follows you, roughly. Expect about a metre of error.
That is the honest result and it is worth saying out loud rather than hoping nobody
notices.

Then do the network test from the synthetic guide. Turn the laptop's wifi off, watch the
dot freeze, turn it back on, watch it catch up.

One behaviour to explain before someone asks. When you leave the room, the dot takes
about 25 seconds to disappear. That delay is deliberate. A person sitting completely
still is invisible to this technique, so the software waits before declaring a room empty
rather than losing someone who stopped moving.

---

## Troubleshooting

| What you see | What it means | What to do |
|---|---|---|
| Every reading is exactly `0.000000` | The board restored old settings and skipped calibration | Press BOOT. This has no other symptom. |
| Only two or three transmitters listed | A board is off, out of range, or on the wrong channel | Check the missing board is powered and check its MAC against `config.json` |
| `Permission denied` opening the port | Your user cannot read serial ports | `sudo usermod -aG dialout kane`, then log out and back in |
| `Device or resource busy` | Two programs are trying to read the receiver | Only one can. Close the other, including any `idf.py monitor` |
| The dot barely moves | The gate is too high or the baselines are stale | Redo Phase A |
| The dot is wildly wrong but stable | A board moved since the last recording | Redo Phase A |
| `this node holds 2 rooms` | Leftover document from an earlier session | Stop both nodes, delete both store folders, start again |

## What this cannot do

Say these before someone asks, because all three are real and none is a bug.

One person only. Four numbers cannot describe two bodies.

About a metre of error, by design. The floor markers are a metre apart for exactly that
reason.

If all four transmitters die at once, the room reads as empty. There is no way to tell
"nobody here" from "everything is broken" using this method alone, so a loose USB cable
looks like an empty room.
