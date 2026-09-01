# Running the demo

A guide to bring up the entire system (peat mesh network, 2 peat nodes, frontend UI) using no ESP32 hardware and pre-generated synthetic data.

Last verified 2026-09-01.

## Goal of demo

A Raspberry Pi invents a fake person walking around a room. It writes that information
into a peat mesh, which is a way for computers to share the same document without any of
them being a central server. A laptop holds its own copy of that document, and a web page
on the laptop draws the person as a dot on a map.

```
Raspberry Pi  ──── peat mesh ────  Laptop (WSL2)  ──── web page
  makes up          over the         holds a copy      draws the dot
  the data          network          of the document
```

The important part is that the web page runs on the laptop, not on the Pi. The position
has to travel across the network before anyone can see it. That is what the demo is
proving.

## Prerequisites

- The Raspberry Pi powered on and connected to the same network as the laptop
- tmux is installed on Pi
- The laptop, running Windows with WSL2 installed
- `peat-room-node` installed on both machines
- Node.js installed on Windows
- The Pi's address on the network. This guide uses `192.168.1.140`

To check the Pi is reachable, open Windows PowerShell and run:

```
ping raspberrypi
```

If you get replies, you are fine. If not, nothing else in this guide will work.

## The windows you will open

You will end up with three windows open at once. Keep all three open for the whole demo.

| Window | What it is | What runs in it |
|---|---|---|
| 1 | PowerShell, connected to the Pi | the publisher |
| 2 | Ubuntu (WSL) | the laptop's mesh node |
| 3 | PowerShell | the web page |

Open PowerShell by pressing the Windows key, typing `powershell`, and pressing enter.
Open Ubuntu the same way, typing `ubuntu`.

## Part 1: Start the Pi

**Step 1.** In window 1, connect to the Pi:

```
ssh <user>@<hostname>
```

Then enter password.

**Step 2.** Start a tmux session that survives if your connection drops:

```
tmux new -A -s peat
```

**Step 3.** Start the publisher:

```
peat-room-node --storage ~/.peat/pi-store --identity ~/.peat/pi.key --name pi-room-a --bind 0.0.0.0:39100 publish --source synthetic --room lab-room-1
```

**What success looks like.** Several lines of text, then a line repeating every second or
so that looks like this:

```
lab-room-1 → occupied (2.87, 3.50) ±0.25m  links=4/4 estimator  peers=0
```

`peers=0` is expected right now. Nothing has connected yet.

**Step 4.** Find the Pi's id. Near the top of the output is a line like:

```
node 'pi-room-a' up — id=cea6cb9a9592e8cae39dcd042c9f9414072bb810e30b2c194ae3bd3b6a62f03b
```

Copy that string after `id=`. You need it in the next part. It stays the same every
time as long as nobody deletes `~/.peat/pi.key`.

Leave this window alone from now on.

## Part 2: Start the laptop

**Step 5.** In window 2, the Ubuntu one, run this, pasting the id from step 4 where it
says `PASTE_ID_HERE`:

```
peat-room-node --storage ~/.peat/watch-store --identity ~/.peat/laptop.key --name laptop --peer PASTE_ID_HERE@192.168.1.140:39100 --http 127.0.0.1:8080 watch
```

**What success looks like** A table appears and refreshes, listing four transmitters
with columns for ROLE, MAC, ALIVE, WANDER, EXCESS, WEIGHT and RSSI.

Go back and glance at window 1. The Pi's line should now say `peers=1` instead of
`peers=0`. The two machines have found each other.

Leave this window alone too.

## Part 3: Check the data is flowing

This step is optional but tells you the problem is not the web page if something looks
wrong later.

**Step 6.** Open a new PowerShell window and run:

```
curl http://127.0.0.1:8080/api/room
```

**What success looks like.** A long line of text starting with
`{"roomId":"lab-room-1"`.

If instead you see the word `error`, jump to Troubleshooting below. Close this window
when you are done.

## Part 4: Start the web page

**Step 7.** In window 3, go to the dashboard folder:

```
cd "C:\Users\Parley Labs\Desktop\csi-presence-detection\examples\wifi_motion\frontend\vite-project"
```

**Step 8.** Start it:

```
npm run dev
```

**What success looks like.** A few lines ending with an address, usually
`http://localhost:5173/`.

**Step 9.** Open that address in your browser or with Ctrl + click

You should see a room map with a moving dot, a table of the four transmitters, and a top
bar showing the mesh is connected.

The dot will wander outside the walls of the room. That is a known fault in the fake data
generator, which reports the room's width and height the wrong way round. Real data
cannot do this. Do not try to fix the map.

## Part 5: Prove the mesh is doing the work

This is the point of the whole demo, so do not skip it.

**Step 10.** With the dot moving, disconnect the laptop from wifi. Click the network icon
in the Windows taskbar and turn wifi off.

**Step 11.** Watch the dot. It freezes where it was. The page does not go blank and does
not show an error, because the laptop still holds its own copy of the last document it
received.

**Step 12.** Turn wifi back on. Within a few seconds the dot starts moving again and
catches up.

That is the demonstration. The Pi kept working the whole time. The laptop kept showing
what it knew. Nothing was lost, and no central server was involved.

## Part 6: Shutting down

Stop things in this order.

1. Window 3: press `Ctrl` and `C` together to stop the web page
2. Window 2: press `Ctrl` and `C` to stop the laptop node
3. Window 1: press `Ctrl` and `C` to stop the Pi, then type `exit` twice

## Troubleshooting

| What you see | What it means | What to do |
|---|---|---|
| `error: unexpected argument '--http' found` | `--http` was typed after the word `watch` | It goes before. Copy the command in step 5 exactly. |
| `this node holds 2 rooms` | An old leftover document is stored from a previous session | Stop both nodes. On the Pi run `rm -rf ~/.peat/pi-store`. In Ubuntu run `rm -rf ~/.peat/watch-store`. Start again from step 3. |
| `503` or `mesh has not synced a document yet` | The laptop has not received anything yet | Wait ten seconds. If it persists, check window 1 says `peers=1`. |
| `peers=0` never changes to `peers=1` | The two machines cannot reach each other | Check the address in step 5 is the Pi's real address. Use the number, not the name `raspberrypi.local`, which points at the router when used from Ubuntu. |
| `exec: node: not found` when running npm | You ran `npm` inside Ubuntu instead of PowerShell | Use window 3, a PowerShell window, for step 8. |
| The map is there but nothing moves | The web page is showing built-in example data | Check the file `.env.development` in the dashboard folder says `VITE_MOCK=0`, then stop and restart step 8. |
| The dot sits outside the room | Known fault in the fake data generator | Ignore it. This cannot happen with real measurements. |

## Switching to real hardware later

Only one command changes. In step 3, replace the publisher command with this, which reads
from the real receiver over USB instead of inventing data:

```
cd ~/csi-locate && python3 room_locate.py --serial /dev/ttyACM0 --emit | peat-room-node --storage ~/.peat/pi-store --identity ~/.peat/pi.key --name pi-room-a publish --tee ~/csi-locate/data/demo.jsonl
```

Everything from step 5 onwards is identical.

Two things to know before doing that. Press the BOOT button on the receiver after it
powers up, or every reading comes back as exactly zero with no other warning. And
`--tee` saves a copy of everything to a file, so the demo doubles as a recording.
