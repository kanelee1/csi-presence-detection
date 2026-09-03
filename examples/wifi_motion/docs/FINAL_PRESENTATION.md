# Final Presentation: Script and Slide Content

Wi-Fi Channel State Information presence detection and coarse localization, relayed
over the peat mesh.

Kane Svelan, Ryan Vo. Parley Labs internship, summer 2026.

This file is slide text plus speaker notes. It is not a deck. Copy the on-slide blocks
into whatever tool builds the deck; the notes are what gets said out loud.

**Target length: 40 minutes of talking, plus 5 to 10 minutes of questions.** 38 slides.
Per-slide time budgets are marked. Section 8 is the part the design review mentors
specifically asked for, so if the talk runs long, cut from sections 4 and 5, not from
8 or 9.

**Before presenting, two things must be filled in:**

1. Slide 26 has a results table with no numbers in it. The only accuracy figures that
   exist right now come from a synthetic capture with an invented disturbance model.
   They prove the tuner executes. They are not a prediction of real accuracy and must
   not be read out as a result. Either record the labeled dataset and put real numbers
   in, or delete the table and say plainly that accuracy was not measured.
2. Slide 33 is a placeholder for the tooling comparison against RuView. Nothing in the
   project notes records what RuView is or why it was passed over, so those claims have
   to come from whoever made that call.

---

## Running order

| # | Section | Slides | Minutes |
|---|---|---|---|
| 1 | Framing | 1 to 3 | 3 |
| 2 | What is actually measured | 4 to 9 | 8 |
| 3 | From a measurement to a position | 10 to 14 | 8 |
| 4 | The system as built | 15 to 20 | 6 |
| 5 | peat, and why it is load bearing | 21 to 23 | 4 |
| 6 | Demo | 24 | 3 |
| 7 | What it can and cannot do | 25 to 28 | 5 |
| 8 | Where it breaks, and what we would fix | 29 to 32 | 5 |
| 9 | With unlimited resources | 33 to 36 | 5 |
| 10 | Verdict | 37 to 38 | 3 |

---

# Section 1: Framing

## Slide 1: Title

*30 seconds*

> **Seeing People Through Wi-Fi**
>
> Presence detection and coarse localization from Channel State Information,
> distributed over the peat mesh
>
> Kane Svelan and Ryan Vo
> Parley Labs, September 2026

**Notes.** Introduce both of us and split the ownership out loud: the sensing pipeline
and the estimator on one side, the mesh and delivery layer on the other. Say the running
time, and that questions at the end are fine but interrupting is also fine.

---

## Slide 2: The brief

*1 minute*

> **The question we were asked**
>
> What would it take to map where people are inside a building, using only the Wi-Fi
> radios that are already there?
>
> And separately: could **peat**, our mesh coordination protocol, be the layer that
> distributes that answer, including across nodes running different technology?
>
> **peat is half the brief, not an add-on.**
>
> Documented infeasibility was an accepted outcome from day one.

**Notes.** This is the most important slide in the deck for setting expectations. Say the
last line clearly and early. The deliverable was never "a working product." It was "an
honest answer about whether this is possible, and what it costs." A talk that ends in
"here is exactly why this does not work, and here is what would" is a successful outcome
against that brief. Nobody should sit through the limitations section wondering whether
we are apologizing.

Flag the second half now so it does not feel bolted on later. The mesh question is
independent of whether the sensing works, and it got a cleaner answer.

---

## Slide 3: What we committed to deliver

*1.5 minutes*

> **Three deliverables**
>
> 1. Documentation of the design, the decisions, and the dead ends
> 2. A live demo: a person moving through a room shows as a moving dot in a browser
> 3. A written conclusion on whether the approach is viable
>
> **What we built**
>
> ```
> 4x ESP32-S3 transmitters --> 1 ESP32-S3 receiver --> Raspberry Pi 5
>                                                          |
>                                                    peat mesh (QUIC)
>                                                          |
>                                            laptop --> browser dashboard
> ```
>
> Firmware in C, host tooling in Python, a React frontend, on top of a Rust mesh node.

**Notes.** Walk the diagram left to right once, slowly, naming each box. This is the only
architecture overview until slide 15, and it gives the audience somewhere to hang
everything that follows.

Point out that the web server deliberately lives on the laptop and not on the Pi. That
one choice is what makes the mesh do real work rather than being decoration, and it comes
back in section 5.

---

# Section 2: What is actually measured

## Slide 4: Wi-Fi as a sensor, in one slide

*1.5 minutes*

> **A Wi-Fi radio is already a channel measuring instrument**
>
> Every Wi-Fi frame starts with a known training sequence. The receiver knows exactly
> what was sent and measures what arrived. Dividing one by the other gives the
> **channel**: what the room did to the signal on its way across.
>
> The receiver does this because it has to. Equalizing the channel is how it decodes the
> rest of the frame. Sensing is reading a number the radio was already computing.
>
> A body is a bag of salt water. It absorbs, reflects and scatters 2.4 GHz. Move the
> body, the channel changes.

**Notes.** Keep this at the level of "the radio already knows this, we are reading it
over its shoulder." No maths yet.

The salt water line lands, and it is also literally why this works. The dielectric
contrast between a human and air at 2.4 GHz is large, so a person is a strong scatterer
compared to, say, a cardboard box.

Plant the honest caveat now and collect it later: the channel changes when *anything*
changes. A door swinging, a chair moving, the humidity, somebody walking past on the
other side of the wall. Nothing in the measurement distinguishes "a person" from "a
change."

---

## Slide 5: Channel State Information

*1.5 minutes*

> **Channel State Information (CSI)**
>
> Wi-Fi does not use one carrier frequency. It splits a 20 MHz channel into 64 narrow
> **subcarriers** and sends data on all of them at once. That is Orthogonal Frequency
> Division Multiplexing (OFDM).
>
> CSI is the channel measured **separately on every subcarrier**: one complex number per
> subcarrier, carrying an amplitude and a phase.
>
> ```
> Received Signal Strength Indicator (RSSI):   1 number  per frame
> Channel State Information (CSI):            64 numbers per frame, complex
> ```
>
> That is the whole reason to use CSI. Multipath affects each frequency differently, so
> 64 numbers see structure that 1 number averages away.

**Notes.** The comparison block is the point of the slide. Everything about why we moved
off RSSI is already visible here: one number versus 64 complex numbers, off the same
frame, for free.

Concrete illustration of "structure that one number averages away": if a reflected path
arrives half a wavelength late, it cancels at one subcarrier and reinforces at another.
Summed into a single power figure, those cancel to almost nothing. Read per subcarrier,
that pattern is a distinctive fingerprint of the room's geometry.

On the ESP32 the payload arrives interleaved as `[imag0, real0, imag1, real1, ...]`,
concatenating the Legacy Long Training Field and the High Throughput Long Training Field
depending on the frame's data rate and channel width. Mention this only if asked. It is
a firmware detail, not an argument.

---

## Slide 6: What we deliberately do not do with CSI

*1 minute*

> **We do not send raw CSI to the host**
>
> Raw CSI at 100 Hz from two transmitters is about 260 KB/s over USB serial. It drops
> bytes. Four transmitters is worse.
>
> Instead the receiver runs **esp-radar**, Espressif's on-device sensing component, and
> reduces 64 complex numbers per frame down to **two scalars per link at 10 Hz**, about
> 2.5 KB/s.
>
> Decided at the 21 August review. It is the reason the rest of the system is simple.

**Notes.** This is the "edge processing" decision the mentors asked us to explain in
plainer language, so here is the plain version.

Two options. Option one: ship every raw CSI sample to the Pi and do all the analysis in
Python, where it is easy to write and easy to change. Option two: let the ESP32 do the
analysis and ship only the conclusion.

Option one loses on bandwidth. The USB serial link physically cannot carry raw CSI from
four transmitters at 100 Hz, so we would have had to slow the transmitters down. Slowing
them down reduces how much of the room's movement we can see, which is the signal we came
for. And it gets worse with every node added, so it does not scale.

Option two costs flexibility. We are stuck with whatever metric esp-radar chose to
compute. That cost is real and it reappears on slide 12 as the biggest constraint on the
estimator. We took it anyway, because a pipeline that drops bytes is not a pipeline.

The other half of the reason: esp-radar is Espressif's own component, maintained by the
vendor. Writing our own CSI reduction in C on a microcontroller, during an internship, in
a language one of us was new to, was not the good use of the time.

---

## Slide 7: The two numbers that matter

*2 minutes*

> **wander**
>
> During calibration the receiver records up to 10 reference CSI waveforms of the
> **empty** room. `wander` is the minimum distance between the current waveform and any
> of those references.
>
> "How unlike an empty room does this link look right now."
>
> **jitter**
>
> Short-term frame-to-frame variation in the waveform. "How unsettled is this link."
>
> **Both are unitless.** Not metres, not decibels, not anything. Typical baseline on our
> links is 0.004 to 0.012, and a person in the room pushes it several times higher.

**Notes.** Spend time here. `wander` is the input to every single thing downstream, so if
the audience remembers one technical detail from the talk, this is the one.

The mental model: calibration takes a photograph of the empty room as the radio sees it.
`wander` is the difference between the current photograph and the closest stored one.
Small means the room looks like it did when nobody was in it. Large means something
changed.

Two consequences, both of which come back later.

**It is a change detector, not a measurement.** It answers "different from empty?" It does
not answer "how far away?" or "in which direction?" There is no physical quantity it is
calibrated against. That single fact decides the whole estimator design in section 3.

**It is only as good as the reference photographs.** If the room was not empty during
calibration, the references are contaminated and the baseline is wrong for as long as the
board stays up. That failure mode is slide 29.

`jitter` we collect and log, but the estimator ignores it. Its threshold inside esp-radar
is computed as a running maximum rather than an average, so it only ever increases, and
any disturbance during training raises it permanently. We measured a threshold of 0.091
on a link that actually sits between 0.004 and 0.012, which made the derived "moving"
flag arithmetically unreachable. A useful diagnostic, an unusable feature.

---

## Slide 8: The complete wire format

*1.5 minutes*

> **One line, ten times per second, out of the receiver**
>
> ```
> PRESENCE:{"t":351498442,"calibrating":0,"links":[
>   {"mac":"1a:00:00:00:3d:a8","alive":1,"present":0,"moving":0,
>    "wander":0.003308,"jitter":0.002819,"rssi":-44,"age":1}, ... ]}
> ```
>
> | Field | What it is | Feeds the position? |
> |---|---|---|
> | `wander` | distance from empty-room reference | **yes, this is the signal** |
> | `jitter` | frame-to-frame variation | no |
> | `rssi` | received power, dBm | no, diagnostic only |
> | `present`, `moving` | the firmware's own verdicts | no, the host re-derives |
> | `alive`, `age` | link liveness | gating only |
> | `t` | uptime, **microseconds** | throttling, reboot detection |
>
> Four transmitters, so four of these objects per line. Keys never disappear at runtime.

**Notes.** The `PRESENCE:` prefix exists so the JSON survives sharing a serial console
with ordinary ESP-IDF log output. The host splits on that marker rather than assuming one
frame per line, which turned out to matter: on connect, bytes left in the ESP32's USB
buffer from before anything was draining the port arrive spliced onto the first live line
with the newline missing. We saw two payloads on one line whose timestamps were 192
seconds apart.

Note the third column. Of eight fields per link, exactly one feeds the position. Say that
out loud, because it sets up how thin the input to the estimator really is: four floating
point numbers, ten times a second, and nothing else.

The `t` field is named for milliseconds and carries microseconds. We left it wrong in
firmware on purpose, because reflashing the receiver forces a full recalibration and the
wire shape has more than one parser on the other end. The host divides on the way in.
Mention it only if somebody reads the field name closely. It is a good small example of a
cheap bug with an expensive fix.

---

## Slide 9: What role RSSI plays, and why we stopped using it for position

*2 minutes*

> **At the 21 August review, RSSI was the position signal**
>
> The plan was: a human absorbs radio frequency energy, so a person near a transmitter
> makes that link's Received Signal Strength Indicator drop. Read which links dropped
> most, infer where the person is.
>
> **That model is wrong here, for four separate reasons.**
>
> 1. **Both ends are bolted to the floor.** RSSI on a fixed link is dominated by the
>    fixed path between two fixed antennas. The occupant perturbs a small fraction of a
>    large constant.
> 2. **Absorption is not the dominant effect.** In a room full of multipath a body can
>    *increase* RSSI by reflecting energy toward the receiver. "Body blocks signal,
>    signal goes down" is a free-space single-path model, and a room is neither.
> 3. **It is one number.** RSSI is total received power summed across all 64
>    subcarriers. The per-frequency structure that makes CSI informative is exactly what
>    RSSI throws away.
> 4. **Path loss inversion solves the wrong problem.** Turning RSSI into a distance needs
>    a known transmit power and an environment-specific exponent, and even then it gives
>    the **transmitter-to-receiver** distance. That distance is a constant here. It is not
>    the occupant's distance to anything.
>
> **RSSI stayed in the system as a diagnostic.** Loose antenna, browned-out node, receiver
> saturation. It reports link health, not occupant position.

**Notes.** This is the biggest correction to come out of the design review, and it is
worth presenting as a correction rather than hiding it. The mentor feedback was direct:
RSSI is not a way to measure a person's distance to a node, use wander instead, because
wander tells you which link is disturbed and by how much.

Reason 2 is the one that convinces people, so linger on it. The intuitive picture is
somebody standing in a doorway blocking a beam. The real picture is somebody standing in
a room where the signal arrives by six paths at once, and their body kills two of those
paths while creating a new one. The sum can go either way. Which is also why per-link
*change* is usable while per-link *level* is not: we do not care which direction the
channel moved, only that it moved.

Concretely, what RSSI still earns its place for. Tx3 and Tx4 sit about 55 inches from
the receiver diagonally. If those links read stronger than roughly -35 dBm the receiver
may be saturating, which flattens the very variation the algorithm depends on. RSSI is
how we would catch that. It is a health check on the instrument, not a measurement of the
subject.

---

# Section 3: From a measurement to a position

## Slide 10: The problem statement

*1 minute*

> **Given four unitless disturbance numbers, produce one (x, y) in metres**
>
> ```
> in:   wander = [0.0121, 0.0043, 0.0038, 0.0051]   (unitless)
> out:  x = 2.79, y = 1.98                          (metres)
> ```
>
> Three candidate approaches:
>
> - **Trilateration**: convert each number to a distance, intersect circles
> - **Fingerprinting**: record signatures at known spots, match new readings to them
> - **Weighted centroid**: weighted average of the transmitter positions
>
> We chose weighted centroid. Here is why the other two lose.

**Notes.** Frame this as a genuine three-way decision that we worked through, because it
was. The next two slides kill the first two options, then slide 13 builds the third.

---

## Slide 11: Why not trilateration

*2 minutes*

> **Trilateration needs range. We have no range.**
>
> **The units problem.** Trilateration needs a distance in metres per anchor. `wander` is
> unitless, and its scale depends on the calibration, the room geometry, the person's
> size, their clothing and which way they are facing. There is no function from wander to
> metres that stays true when any of those change.
>
> **The geometry problem, which is worse.** Even with a perfect distance we would be
> measuring the wrong shape. Our links are **bistatic**: transmitter and receiver sit in
> different places.
>
> ```
> Monostatic (a radar):   a range gives a CIRCLE around the sensor
> Bistatic (our links):   a disturbance gives an ELLIPSE with Tx and Rx as foci
> ```
>
> A disturbed link says "the person is somewhere on this ellipse." Every point on that
> ellipse has the same total path length. There is no more information in the number.
>
> **The failure mode problem.** Bad ranges make circles that do not intersect at all.
> Trilateration then returns nothing, or something wild. Weighted centroid always returns
> a point inside the transmitter box. For a system that must render a dot twice a second,
> degrading gracefully beats being occasionally exactly right.

**Notes.** Draw the ellipse on a whiteboard if there is one. Two pins and a loop of
string is the classic construction and it makes "constant total path length" obvious.

The follow-up if somebody pushes: even if you accept ellipses and do proper elliptical
multilateration, intersecting ellipses instead of circles, you still need a metric
range-sum for each one. The units problem does not go away. It is the first problem, and
it is fatal on its own.

If asked why we did not just calibrate wander to distance empirically, that is
fingerprinting, and it is the next slide.

---

## Slide 12: Why not fingerprinting

*1.5 minutes*

> **Fingerprinting is the accurate option, and we could not afford it**
>
> Record CSI signatures at many known positions, then match a new reading to the nearest
> stored signature. This is what the research literature uses when it reports sub-metre
> accuracy.
>
> **Why we passed:**
>
> - It needs a large labeled survey **of this specific room**. Hours of a person standing
>   on marked spots. Our whole data collection budget was one afternoon, and it slipped
>   repeatedly.
> - It does not transfer. Move a chair and the survey degrades. Move to another room and
>   it is worthless.
> - It is a lookup table, not an explanation. The brief asked whether the approach is
>   viable and why. "The classifier said so" answers neither.
> - It needs the raw CSI we gave up on slide 6. Four scalars per frame is not enough to
>   fingerprint with.
>
> **The honest ranking:** fingerprinting is more accurate than what we built. We chose the
> approach that fits the schedule and produces an explanation.

**Notes.** Do not oversell the rejection. Fingerprinting is genuinely better on accuracy,
and anyone in the room who has read a Wi-Fi sensing paper knows it. Saying so buys
credibility for the rest of the talk.

The last bullet is the real constraint, and it chains back to the edge processing
decision. Once we chose to reduce CSI on the device, fingerprinting was off the table,
because you cannot fingerprint a room from four numbers. One design decision closed the
door on another. Name that as a lesson: the bandwidth decision was also an algorithm
decision, and we did not see that at the time.

---

## Slide 13: Weighted centroid

*2 minutes*

> **Weighted centroid: no units required**
>
> ```
> position = SUM( weight_i * P_i ) / SUM( weight_i )
> ```
>
> `P_i` is transmitter *i*'s known (x, y). `weight_i` is how disturbed link *i* is
> relative to the others.
>
> **The only property it needs is monotonicity.** More disturbance means more pull. It
> never needs to know what a wander of 0.012 means in metres, only that it is bigger than
> 0.004.
>
> **Seven steps, in order:**
>
> 1. `excess` = `wander` minus that link's empty-room baseline, floored at 0
> 2. `weight` = `excess` raised to the `sharpness` power, normalized to sum to 1
> 3. position = weighted average of the four transmitter positions
> 4. **stretch**: `rx + stretch * (position - rx)`, pushing back against centre bias
> 5. clamp inside the room walls
> 6. exponential moving average against the previous position
> 7. **gate**: if total `excess` is below a threshold, the room reads empty

**Notes.** Walk all seven, one sentence each. Then explain why steps 1, 2, 4 and 7 exist,
because each one patches a specific failure we hit.

**Step 1, baseline subtraction.** A real room never produces a wander of exactly zero.
Every link has a resting level from ambient movement, other Wi-Fi traffic and thermal
noise. Without subtracting it, the position is a weighted average of four noise floors,
which is a confident-looking answer to no question. We measure the baselines from an
empty-room recording, so they live in a config file and can be re-measured without
touching code.

**Step 2, the exponent.** Raw excess values sit close together, so the weighted average
lands near the middle of the room almost regardless of where the person is. Raising each
weight to a power exaggerates the differences so the strongest link pulls harder. A
larger `sharpness` gives a more decisive dot.

**Step 4, stretch.** A weighted average is mathematically trapped inside the shape formed
by the anchors, and biased toward the middle of it. Stretch scales the answer outward from
the receiver to counteract that.

**Step 7, the gate.** Same reason as step 1, one level up. Without the gate the formula
reports a confident position for an empty room, because normalizing four tiny numbers
still produces four weights that sum to one. The gate is what lets the system say nobody
is home.

Then say the uncomfortable thing, because somebody will think it: steps 2 and 4 are both
knobs that exist to fight the estimator's own known bias. That is a smell. It comes back
on slide 37.

---

## Slide 14: Error radius, and the geometry that shaped the room

*1.5 minutes*

> **The dot carries its own uncertainty**
>
> `radius` comes from how spread out the weights are.
>
> - One dominant link: weights concentrated, small circle, the estimate means something
> - Four equal weights: the estimator learned nothing, large circle
>
> **The convex hull constraint, and what it cost us physically**
>
> A weighted average can only land inside the shape formed by the four transmitter
> positions. With transmitters in the far corners, the row of test spots nearest the
> receiver sat **outside** that shape and was unreachable no matter how we tuned.
>
> A tuning sweep confirmed it. Error was worst nearest the receiver and best furthest
> away, and the sweep picked the stretch value that pushes *away* from the receiver, which
> is the wrong direction for exactly the spots already worst.
>
> **Fix: move two transmitters 20 inches off the receiver wall.** All nine test spots then
> fall inside the box.

**Notes.** Good slide for showing that the maths dictated a change to the furniture. The
estimator has a hard geometric constraint, we ran into it, we measured that we had run
into it, and the fix was physical rather than algorithmic. That is what a feasibility
study is supposed to surface.

Be clear that moving the boards fixed our test coverage, not the underlying limitation.
Nothing can ever be reported behind the receiver wall or outside the transmitter box. If
a person walks out of the door the dot pins itself to the nearest edge of the box rather
than following them out.

The error radius has a known defect, worth flagging here rather than burying: it divides
by the *configured* transmitter count rather than the *live* count. With a dead link the
circle reads slightly more confident than it should. Small bug, cheap fix, not done.

---
# Section 4: The system as built

## Slide 15: Architecture, end to end

*1.5 minutes*

> ```
> [Tx1] --+
> [Tx2] --+-- ESP-NOW frames, 100 Hz, ch 11 --> [Rx ESP32-S3]
> [Tx3] --+                                     esp-csi + esp-radar
> [Tx4] --+                                            |
>                                                       | USB serial, 10 Hz
>                                                       v
>                                            [Raspberry Pi 5]
>                                            room_locate.py
>                                            + peat-room-node publish
>                                                       |
>                                                  QUIC, peat mesh
>                                                       |
>                                            [laptop, WSL2]
>                                            peat-room-node watch
>                                            + Axum HTTP server
>                                                       |
>                                                    fetch /api/room, 2 Hz
>                                                       v
>                                              [browser, React]
> ```
>
> **No router and no access point anywhere in the diagram.** The transmitters broadcast
> ESP-NOW frames, the receiver listens promiscuously, and nothing ever associates.

**Notes.** ESP-NOW is Espressif's connectionless Wi-Fi protocol: a device can broadcast a
frame without joining a network. That is why there is no router. The receiver harvests
CSI from frames it was never the intended recipient of.

Say why that matters for the brief. A version of this that needed a router would only work
where there is a cooperative router. This version works anywhere you can plug in five
boards, which is a better answer to "what would it take to deploy in a building."

Also note the two rate steps. 100 Hz on the air, 10 Hz out of the receiver, 2 Hz into the
mesh. Each step is a deliberate reduction, and each one is where a design decision lives.

---

## Slide 16: Why one receiver and four transmitters

*1 minute*

> **Rejected: access point plus multiple receivers plus a collection node**
>
> - Every receiver would have to both sense and forward, doubling the firmware
> - High network bandwidth, and receivers transmitting interfere with receivers sensing
> - Not representative of a real home, where the sensing hardware is the cheap part
>
> **Chosen: many cheap transmitters, one receiver, star topology**
>
> - Transmitters run one job and run it identically. Four boards, one binary
> - All the complexity lives in one place, so there is one thing to debug
> - Every link shares a receiver, so per-link numbers are directly comparable
>
> **The cost:** the receiver is a single point of failure, and with one receiver there is
> no angle information anywhere in the system. That second one is the deep limitation, and
> it comes back on slide 35.

**Notes.** This is the other decision the mentors asked us to explain more simply.

The plain version: we could have made every board smart, or made one board smart and the
rest dumb. We made one smart. Four identical dumb transmitters means when something
breaks there is exactly one place it can be, and it means the four numbers we compare
against each other were all measured by the same radio with the same gain settings. If
each link had its own receiver, comparing their wander values would be comparing two
different instruments.

The cost line is the one to be honest about. A single receiver with a single antenna
cannot measure the direction a signal arrived from. Everything about why the position
estimate is coarse traces back to that.

---

## Slide 17: Telling four transmitters apart

*1 minute*

> **Each transmitter derives its own MAC address from its factory MAC**
>
> ```
> Tx1  1a:00:00:00:3d:a8      (0, 0)      metres: (0.00, 0.00)
> Tx2  1a:00:00:00:3d:d4      (0, 104)    metres: (0.00, 2.64)
> Tx3  1a:00:00:00:c9:60      (126, 104)  metres: (3.20, 2.64)
> Tx4  1a:00:00:00:c9:74      (126, 0)    metres: (3.20, 0.00)
> Rx   ---                    (146, 52)   metres: (3.71, 1.32)
> ```
>
> The receiver registers one esp-radar **peer** per transmitter MAC and uses the callback
> variant that reports the source MAC with each result.
>
> Everything downstream, the receiver, the Python estimator and the React frontend, keys
> on MAC address, never on array position.

**Notes.** The upstream Espressif examples hardcode one shared MAC on both the sender and
the receiver, which makes multiple transmitters literally indistinguishable. Rewiring that
was the single largest firmware change we made, and it is what turned a presence detector
into something that could be localized with at all.

Three pieces all had to be right together: register a peer per transmitter before starting
the radar, use the extended callback that carries the source MAC, and leave the CSI MAC
filter at broadcast. Setting that filter would have selected exactly one transmitter,
which is the opposite of what we needed.

Worth mentioning as a real trap: esp-radar always creates a default catch-all peer, and it
cannot be removed. It absorbs every other frame on the channel and runs a full detection
pipeline over ambient Wi-Fi. That is the source of most of the warning chatter on the
console during normal operation, and the callback has to drop MAC addresses it does not
recognize.

---

## Slide 18: The room

*1 minute*

> ```
>   Y (inches)
>  104  +[Tx2]-------------------------------[Tx3]--+
>       |                                          |
>   78  |        7         4         1             |
>       |                                          |
>   52  |        8         5         2           [Rx]
>       |                                          |
>   26  |        9         6         3             |
>       |                                          |
>    0  +[Tx1]-------------------------------[Tx4]--+
>       0       36.6      73.2      109.8    126  146   X
> ```
>
> 146 x 104 inches, which is 3.71 x 2.64 metres. All nodes at roughly 1.2 m, antennas
> vertical.
>
> Nine taped ground-truth spots on a 3x3 grid, 36.6 inches apart.
>
> **The grid is deliberately no finer than 3x3.** Expected error is on the order of a
> metre, which is 39 inches. A tighter grid would measure noise.

**Notes.** The last line is the honest one and it is also the uncomfortable one. Our test
spots are 36.6 inches apart and our expected error is about 39 inches. A correct answer
and a wrong answer look similar at that scale. That is a real weakness of the evaluation,
not just of the system, and it belongs in the writeup.

If asked why not tape a finer grid anyway: because the error bars would overlap every
neighbouring spot, so the extra spots would produce data with no discriminating power,
and each spot costs a recording session.

Practical note about units, worth one sentence: physical setup notes are in inches because
that is what the tape measure reads, and every configuration file is in metres only. The
two conventions never coexist in one file, deliberately, because a mixed-unit bug in a
coordinate system is very hard to see.

---

## Slide 19: Calibration, and the lead-in that had to be invented

*1.5 minutes*

> **Calibration is not optional, and it cannot be restored from storage**
>
> The reference waveforms `wander` compares against live in memory and are never
> persisted. On any boot that restores thresholds from non-volatile storage and skips
> calibration:
>
> **`wander` reads exactly 0.000000, forever, with no warning.**
>
> The boot banner prints valid thresholds. Links report alive. Data flows at 10 Hz. The
> only symptom is one field reading zero.
>
> **Why the calibration has a lead-in countdown**
>
> Our first attempt started training the instant the button was pressed, so it recorded
> the operator walking out of the room. It produced thresholds of 0.350 and 0.091 against
> a link that sits at 0.004 to 0.012, which made the motion verdict arithmetically
> unreachable.
>
> Now: idle, then a countdown, then training. The countdown exits on **both** a timer and
> all four links reporting alive, because on a cold boot the first CSI frame does not
> arrive for about 600 ms.

**Notes.** The silent-zero failure is the most surprising thing we found in the whole
project, and it is a good story. Everything looks healthy. The dashboard renders. Presence
still toggles, because the fallback path uses jitter. And the position estimate is
garbage, because the number driving it is a constant zero.

The general lesson, which is the transferable part: a sensor that fails to exactly zero is
worse than a sensor that fails loudly, because zero is a plausible reading. If we were
continuing this, the first change would be for the firmware to refuse to report a position
at all when the reference set is missing.

The lead-in story is the other lesson. Calibration procedures need to account for the
person performing them being in the room.

---

## Slide 20: Design review follow-up

*1 minute*

> **What the 21 August review told us, and what we did**
>
> | Feedback | Action |
> |---|---|
> | RSSI is not a distance measurement, use wander | Rebuilt the estimator on wander. Slide 9 |
> | Explain edge processing and star topology plainly | Slides 6 and 16 |
> | The signal shape ovals are not scientifically accurate | Removed. Replaced with a dot plus an error circle |
> | Combine Rx and Pi in the diagrams | Done throughout |
> | Rx does not have to sit in the middle of the room | It does not, and the geometry now reflects the real layout |
> | Show the occupant as a dot inside an error circle | Done, and the radius is computed rather than fixed |
> | peat's HTTP server cannot host a React app | Correct. See slide 22 |
> | Say where it breaks and how you would fix it | Section 8, and it is the longest section |
> | Say what you would do differently if restarting | Slide 38 |

**Notes.** Run this fast. The point is not to read every row, it is to show the review
changed the design rather than being absorbed politely.

Call out the second-to-last row specifically. The mentors asked for an edge-case section
and it is now the part of the talk we spent the most preparation on, because a feasibility
study is mostly its failure modes.

---

# Section 5: peat, and why it is load bearing

## Slide 21: What peat is doing here

*1.5 minutes*

> **peat is a mesh coordination protocol. Nodes do not send messages to each other.**
>
> Each node writes to its own local store. The mesh reconciles. Every node converges on
> the same document without anybody addressing anybody.
>
> ```
> Pi:      writes the room document locally
> peat:    replicates over QUIC
> laptop:  its local copy updates
> browser: polls the laptop's HTTP route
> ```
>
> The document is a Conflict-free Replicated Data Type (CRDT), stored in a
> key-value store on disk, wrapped in peat's standard event envelope.
>
> **One key per room, holding the current status.** The estimator's output shape and
> peat's storage shape were designed to match, so no translation layer exists.

**Notes.** The "no node sends a message to a recipient" property is the thing to land,
because it is what makes peat different from a message queue and it is what produces the
demo on slide 23.

Concrete consequence we hit, and it is a good one: a stale room document left over in one
node's store from an earlier session synced *to* the other node the moment the two
connected. Deleting it locally did not work, because the peer restored it. Both stores had
to be cleaned at the same time.

That looks like a bug and it is not. It is the protocol working exactly as designed.
Reconciling state means a local delete is only a local absence, and the mesh corrects it.
Worth saying explicitly because it is the clearest illustration of the difference between
state reconciliation and message passing that we found by accident.

---

## Slide 22: The web layer, and one plan that was wrong

*1 minute*

> **The original plan: use the `peat-transport` crate to serve the dashboard**
>
> **Wrong.** That crate is a read-only Representational State Transfer (REST) interface
> with fixed endpoints. It cannot return an arbitrary room document.
>
> **What actually happened: nothing needed writing.** The deployed `peat-room-node` binary
> already serves an HTTP route with the current room document, and already takes a
> directory of built frontend assets.
>
> **Development:** Vite serves React on one port with hot reload, the mesh node serves the
> data route on another, and Vite proxies across so the browser sees one origin and no
> Cross-Origin Resource Sharing headers are needed.
>
> **Demo:** one binary serves both. One thing to launch.

**Notes.** Two lessons here and both are cheap to say.

First, we wrote a detailed implementation plan for Rust code that already existed. The
plan was written against the source tree on the laptop, which turned out to be older than
the binaries actually deployed. Both report the same version number, so nothing announced
the mismatch. We found out by reading strings out of the binary. The lesson: check the
artifact you are running, not the source you have.

Second, polling. HTTP gives a server no way to push, so every transfer has to start with
the browser asking. WebSockets would change that and were explicitly out of scope. At two
updates a second, polling is fine, and the dot's smoothness comes from a single CSS
transition rule rather than from the transport.

---

## Slide 23: The proof that the mesh is doing work

*1.5 minutes*

> **The web server is on the laptop, not the Pi. On purpose.**
>
> The position is computed on the Pi. The browser talks to the laptop. So the number has
> to cross the mesh before anybody can see it.
>
> **Unplug the network mid-demo and the dot freezes.**
>
> That is the demonstration. A server on the Pi would have proved only that a Pi can serve
> a web page.
>
> **On the cross-technology half of the brief:** peat replicates documents, not device
> state. Any node that can write the same document participates, whatever it is running.
> The estimator could be replaced entirely, or a second room could be fed by completely
> different hardware, and nothing else in the chain changes.

**Notes.** This is the peat conclusion, and it is the cleanest result in the project, so
do not rush it.

The architectural point underneath: we drew a contract at the room document, and both
sides were built against that contract rather than against each other. The receiver's
output is a measurement. The room document is an interpretation. They are deliberately
different shapes. If the estimator is thrown away and replaced with something better, the
room document does not change, so the Rust node and the React app do not change either.

That is what makes the cross-technology answer a real answer rather than a hopeful one.
The interface is a document, not a protocol handshake.

---

# Section 6: Demo

## Slide 24: Live demo

*3 minutes*

> **What you are about to see**
>
> 1. Four transmitters up, receiver calibrated on an empty room
> 2. Dashboard shows the room empty
> 3. One person walks in. The dot appears
> 4. They stand on taped spot 5, then spot 1, then spot 9
> 5. The raw link panel shows which link is disturbed and by how much
> 6. Network unplugged. The dot freezes. Plugged back in. It catches up
>
> **What to watch for, honestly**
>
> - The dot lags by about a second. That is the smoothing, and it is deliberate
> - It will not land on the taped spot. Expect roughly a metre of error
> - Presence is much more reliable than position. Watch the boolean, not the coordinates

**Notes.** Rehearse the failure. If the mesh does not come up, the frontend has an
environment flag that returns the entire dashboard to fixtures with no backend at all.
Say out loud that you are switching to fixtures if you do it. Do not silently demo a mock.

Have a screen recording of a working run as the second fallback.

Set expectations before starting, not after something goes wrong. The last three bullets
are on the slide precisely so the audience is told what to expect before they see it, and
so an honest result does not read as a broken demo.

If a transmitter is dead, say which one and carry on with three. The system degrades to
three links and the dot gets worse rather than disappearing, which is itself a result
worth pointing at.

---
# Section 7: What it can and cannot do

## Slide 25: Capabilities, precisely

*1.5 minutes*

> **What the system tracks, per link, ten times a second**
>
> | Metric | Meaning |
> |---|---|
> | `alive` | is this transmitter still being heard |
> | `wander` | disturbance relative to the empty-room reference |
> | `jitter` | short-term instability |
> | `rssi` | link health, in dBm |
> | `excess` | wander minus baseline, floored at zero |
> | `weight` | this link's share of the total disturbance |
>
> **What it tracks, per room, twice a second**
>
> | Metric | Meaning |
> |---|---|
> | `occupied` | is anybody in the room |
> | `x`, `y` | estimated position, metres |
> | `radius` | confidence circle, metres |
> | `room_id`, `t` | identity and timestamp |
>
> Every intermediate value is carried through to the output, so a wrong dot is diagnosed
> by printing one object rather than by adding print statements.

**Notes.** The last line is a deliberate design choice worth thirty seconds. The estimate
object carries the raw firmware readings, the excess, the weights and the pre-stretch
centroid alongside the final answer. There is also a one-line explain output that prints
an aligned row per update with the dominant link starred.

That paid for itself repeatedly. When the first live run put the dot at exactly (0.00,
0.00), the weights told us immediately that one link had a weight of 1.0, which is exactly
correct for a single live transmitter, because the centroid of one point is that point. A
system that only printed coordinates would have looked broken.

---

## Slide 26: Results

*1 minute*

> **[FILL IN OR DELETE BEFORE PRESENTING]**
>
> | Test spot | True position (m) | Mean estimate (m) | Error (m) |
> |---|---|---|---|
> | 1 | (2.79, 1.98) | | |
> | 5 | (1.86, 1.32) | | |
> | 9 | (0.93, 0.66) | | |
> | | | **Mean error** | |
>
> Empty room false positive rate: ____
> Occupied room detection rate: ____

**Notes.** Read the instruction at the top of this file before building this slide.

As of today the only accuracy figures in existence come from a synthetic capture with an
invented disturbance model. They demonstrate that the tuner runs end to end. They are not
a measurement of anything physical and must not be quoted as a result. Quoting them would
be the single worst thing this presentation could do, because it would turn an honest
feasibility study into a false claim.

If the labeled dataset does not get recorded before the talk, delete the table and put one
sentence in its place: **accuracy was not measured on real data, and that is the largest
gap in this project.** Then say why. Data collection slipped repeatedly, it is the one
part of the work that cannot be reconstructed after the hardware is packed up, and it
should have been the first thing scheduled rather than something that waited on the
pipeline being finished.

That admission is more valuable to the audience than a fabricated number, and it is the
most useful lesson either of us takes out of the internship.

---

## Slide 27: How many people

*1 minute*

> **One. And "one" is generous.**
>
> The system does not detect people. It detects **one aggregate disturbance** and reports
> where the weighted centre of that disturbance appears to be.
>
> With two occupants, the four numbers do not split. The estimator produces a single dot
> somewhere between them, which is:
>
> - not where either person is
> - completely plausible looking
> - indistinguishable from one person standing at that midpoint
>
> **That last property is the dangerous one.** There is no signature in four scalars that
> says "this reading has two causes."
>
> Separating two bodies needs either range along each link, angle of arrival, or a
> per-subcarrier Doppler decomposition. We have none of the three.

**Notes.** Say the "plausible looking" point slowly, because it is the difference between
a limitation and a hazard.

A system that fails visibly is safe to build on. This one fails invisibly: two people in
the room produce a confident dot with a small error radius pointing at an empty patch of
floor. Nothing in the output flags it. If anybody were to deploy this for anything that
mattered, that is the property that would bite them.

The three things that would fix it are all sensing capabilities rather than software, which
is the theme of section 9.

---

## Slide 28: Things we thought were possible and were not

*1.5 minutes*

> **Seven, in the order we discovered them**
>
> 1. **RSSI as a distance proxy.** Killed at the design review. Slide 9
> 2. **A zonal heat map from per-link presence booleans.** Four link corridors do not
>    overlap enough to disambiguate, and the booleans are firmware thresholds the host
>    cannot tune
> 3. **Restoring calibration from storage.** `wander` silently reads zero. Slide 19
> 4. **Reaching the spots nearest the receiver.** Convex hull. Fixed by moving hardware,
>    not code. Slide 14
> 5. **Dropping to 20 Hz to save serial bandwidth.** esp-radar treats its interval as a
>    declared rate, not a decimator, so at 20 Hz every detection window is discarded and
>    both metrics read zero
> 6. **Using the `peat-transport` crate for the dashboard.** Read-only, fixed endpoints.
>    Slide 22
> 7. **Trusting the source tree over the deployed binary.** Same version number, different
>    behaviour
>
> Five of the seven were **silent** failures. Nothing errored.

**Notes.** The last line is the real finding on this slide, so land it hard.

In every one of the silent cases the system kept running and kept producing plausible
output. Zero wander looks like a very still room. A discarded detection window looks like
an empty room. A read-only endpoint returns a valid HTTP response. Nothing in any of those
paths raises an error, because from each component's point of view nothing went wrong.

Item 5 is a nice one to explain in detail if there is time, because the arithmetic is
concrete. The detection window is sized as a count of frames derived from the declared
rate, and a window is thrown away if it holds fewer than about thirteen frames. At 20 Hz
the window covers eight frames, so every window fails the size check, the radar callback
never fires at all, and calibration collects nothing. The fix is not to slow down without
also changing the declared interval to match.

The transferable lesson for the whole section: in a sensing pipeline, "no error" is not
evidence of correctness. Almost every fault we hit was a plausible-looking number rather
than an exception.

---

# Section 8: Where it breaks, and what we would fix

## Slide 29: Failure modes

*1.5 minutes*

> | Failure | What you see | Severity |
> |---|---|---|
> | Calibration run with somebody in the room | Baselines too high, occupancy under-reports forever | High, and invisible |
> | Reboot without recalibration | `wander` exactly 0.000000, position meaningless | High, and invisible |
> | All four links die, e.g. a loose USB cable | Gate trips, document says the room is empty | High, and indistinguishable from truth |
> | One transmitter dies | Position degrades, error circle reads too confident | Medium |
> | Two occupants | One confident dot between them | High, and invisible |
> | Furniture moved after calibration | Baselines stale, drift toward false positives | Medium |
> | Receiver saturating on a close transmitter | That link's variation flattens, it stops contributing | Medium |
> | Frame rate lowered without matching the interval | Both metrics read zero | High, and invisible |
> | Occupant leaves the transmitter box | Dot pins to the nearest edge | Low, expected |
>
> **Four of nine are invisible from the output.**

**Notes.** This is the slide the mentors asked for, so give it room and do not read every
row. Pick three and tell the story.

The one to dwell on is row three. All four links dying is arithmetically identical to an
empty room. The gate trips either way, and the document says unoccupied either way. A
loose USB cable reads as nobody home. That is the most serious design flaw in the system,
it is not fixable inside the current output shape, and the fix is straightforward: report
liveness separately from occupancy so the consumer can tell "nobody there" from "we cannot
see."

The general shape of the problem is the same as slide 28. The system has no way to say "I
do not know." It has a way to say "empty" and a way to say "here they are," and every
sensing failure lands in the first bucket.

---

## Slide 30: Constraints and limitations

*1.5 minutes*

> **Physics and geometry**
>
> - One occupant, and no way to know when that assumption breaks
> - No range along a link. A disturbance is an ellipse, not a point
> - No angle anywhere in the system. One receiver, one antenna
> - Estimates confined to the convex hull of the transmitters
> - 2.4 GHz channel 11, shared with every other radio in the building
>
> **Calibration and operation**
>
> - Requires a verified empty room, and re-calibration after every reboot
> - The jitter threshold is a running maximum, so it is contaminated permanently by any
>   motion during training
> - Sensitivity multipliers persist in flash, so a reflash keeps the old values and
>   changing a default needs a full erase
> - The thresholds are not in the wire format, so the host cannot see how close a metric
>   came to tripping
>
> **Evaluation**
>
> - Test grid spacing, 0.93 m, is smaller than expected error, about 1 m
> - Single room. Nothing at floor scale has been tested
> - No accuracy figure on real data as of this talk

**Notes.** Run the first two groups quickly and stop on the third, because that is the one
that limits what conclusions the project can support.

The evaluation constraints matter more than they look. Even with a perfect recording
session, a 0.93 m grid against a 1 m error cannot distinguish "roughly right" from "wrong
by one spot." Designing the evaluation to be able to detect the outcome is a step we did
not think about hard enough, and it should have driven the grid layout rather than being
decided after it.

If somebody asks what a good evaluation would have looked like: a continuous walked path
with camera-based ground truth, scored on error over time rather than on discrete spots.
That measures whether the dot tracks, which is what the demo actually claims.

---

## Slide 31: What we would fix with the time we have

*1.5 minutes*

> **Cheap and high value, in priority order**
>
> 1. **Record the labeled dataset.** The only irreplaceable thing left. Everything else
>    can be rebuilt from the repository
> 2. **Separate liveness from occupancy** in the room document, so a dead receiver stops
>    reading as an empty room
> 3. **Refuse to report a position when the reference set is missing.** Turns the silent
>    zero into a loud error
> 4. **Add per-link frames-per-second counters** to the receiver output, so link starvation
>    and collisions between four transmitters become visible
> 5. **Fix the error radius** to divide by the live link count, not the configured count
> 6. **Drop transmit power on all four transmitters** so the near ones stop threatening
>    saturation and all four links stay comparable
> 7. **Degrade explicitly below three live links:** report presence, refuse position
>
> Every one of these is hours, not weeks. Five of the seven are about making failures
> visible rather than about accuracy.

**Notes.** The pattern in that list is the point. Almost none of it is "make the estimate
better." It is "make the system able to tell you when the estimate is worthless."

That is the honest reading of where the effort should go next given what we learned, and
it is a more useful recommendation than another tuning pass would be. The estimator is not
the weakest part of this system. The instrumentation around it is.

If asked which single one matters most: number one, and it is not close. The hardware gets
packed up and the room gets reused. Recorded data is the only thing that survives that.

---

## Slide 32: The one real algorithmic upgrade, using the same inputs

*1.5 minutes*

> **Replace the centroid with an ellipse-aware likelihood grid**
>
> The weighted centroid ignores the actual geometry of a bistatic link. We know the
> geometry: a disturbed link means the occupant is near an ellipse with the transmitter
> and receiver as foci.
>
> ```
> for each candidate point on a 10 cm grid over the room:
>     predict the excess each of the four links would show
>       if somebody stood there
>     score how well that prediction matches what we observed
> report the best-scoring point, or the weighted centre of the scores
> ```
>
> **Why this is better, on identical hardware and identical inputs:**
>
> - It can place the occupant **outside** the transmitter box, because it scores positions
>   rather than averaging anchors. The convex hull constraint disappears
> - The score surface is a real uncertainty map, so the error circle stops being a proxy
> - Two occupants show up as **two peaks**, which is at least detectable even if not
>   resolvable
> - `sharpness` and `stretch` both disappear, because they only ever existed to fight
>   centroid bias
>
> **What it needs:** a forward model of how excess falls off with distance from the
> ellipse. Which needs the labeled dataset. Which is slide 31 item 1.

**Notes.** This is the slide that shows we understand our own design rather than just
having implemented it, so it is worth the ninety seconds even if the talk is running long.

Frame the difference plainly. The current estimator asks "where is the average of the
anchors, weighted by disturbance." This one asks "for every place a person could be, how
well does that explain what we measured." The second question is the right question, and
it happens to be answerable with exactly the same four numbers.

The catch is the forward model, and the catch is instructive. We cannot write it from
first principles, because how much a body perturbs a link depends on the room. So it has
to be fitted from measured data. Which puts the recording session back at the front of the
queue, and closes the loop on why that slipped item was the expensive one.

---

# Section 9: With unlimited resources

## Slide 33: Tooling comparison

*1 minute*

> **[PLACEHOLDER: RuView versus esp-csi]**
>
> Fill in from whoever made the call:
>
> - What RuView is, and what it would have provided
> - What it costs, in money, licensing, or hardware lock-in
> - Which of our requirements it did not meet
>
> **Why esp-csi and esp-radar, on their own merits:**
>
> - Vendor-maintained by Espressif, so the CSI extraction path is supported rather than
>   reverse engineered
> - Runs on the hardware we already had, at roughly ten dollars per node
> - On-device reduction, which is what makes the bandwidth budget work at all. Slide 6
> - Open source, so every design decision in this talk is inspectable and reproducible
> - Comes with a raw-CSI diagnostic build and a browser-based waveform viewer, so an
>   on-device verdict can be checked against real waveforms. Never debug a verdict from
>   the verdict alone

**Notes.** The RuView half of this slide has to come from whoever evaluated it. Nothing in
the project record says what it is or why it was passed over, and inventing a comparison
would be worse than leaving it out.

The esp-csi half stands on its own regardless. The strongest argument is the last bullet
and it is worth a sentence. We kept an unmodified raw-CSI build in the tree the whole time
specifically so that when the on-device verdict looked wrong we could reflash the receiver
and look at actual waveforms. That saved us at least once and it is a practice worth
recommending: keep a known-good diagnostic path that bypasses the thing you are debugging.

---

## Slide 34: The root limitation, and it is not software

*1.5 minutes*

> **Everything coarse about this system traces to three hardware facts**
>
> | Fact | Consequence |
> |---|---|
> | One antenna on the receiver | No angle of arrival, ever |
> | 20 MHz of bandwidth | Range resolution of about 7.5 metres. Useless indoors |
> | No phase coherence between nodes | Phase is unusable, so we work from amplitude only |
>
> Range resolution is set by bandwidth: roughly the speed of light divided by twice the
> bandwidth. 20 MHz gives 7.5 m. To resolve a person to 10 cm you need about 1.5 GHz.
>
> **No estimator, no tuning and no machine learning recovers information the radio never
> captured.** This is not a software gap.

**Notes.** This is the most important slide in section 9 and possibly in the talk, because
it converts "our system is inaccurate" into "here is the specific physical reason, and
here is the number."

The bandwidth arithmetic is the clean version of the argument. Commodity Wi-Fi gives 20 or
40 MHz. That buys metres of range resolution. Nothing built on it will ever localize a body
to centimetres, no matter how good the software is. Systems that do achieve that in the
literature use hundreds of megahertz to gigahertz of bandwidth, and that is the whole
reason.

The phase point is worth one extra sentence, because it is subtle and it is where most of
the theoretically available information went. CSI phase carries far more location
information than amplitude, but it is corrupted by carrier frequency offset and sampling
time offset between independent radios. Techniques exist to cancel that, mostly by taking
ratios between antennas on one receiver, and they need multiple coherent antennas we do
not have. We threw away the phase and worked from amplitude, which is throwing away most of
the signal.

---

## Slide 35: What we would build with unlimited resources

*2 minutes*

> **Different hardware, in rough order of how much it changes**
>
> **60 GHz millimetre-wave FMCW radar.** Frequency Modulated Continuous Wave, sweeping a
> wide band and measuring the beat frequency. Gives true range, radial velocity and angle,
> from one sensor, with multiple antennas on the chip. Resolves several people. This is
> what commercial presence sensing actually uses, and it is a sixty dollar part.
>
> **Ultra-wideband, IEEE 802.15.4z.** Nanosecond-scale time of flight, so genuine ranging
> at roughly 10 cm. Turns trilateration from impossible into the obvious choice.
>
> **A phase-coherent multi-antenna Wi-Fi receiver.** Keeps the "use the Wi-Fi that is
> already there" premise. Angle of arrival plus usable phase plus per-subcarrier Doppler,
> which is what research systems use to reach sub-metre tracking and pose estimation.
>
> **IEEE 802.11bf.** The Wi-Fi sensing standard, built for exactly this. Coordinated
> multi-access-point sensing, defined measurement reporting, no reverse engineering.
>
> **Software and data, given the above**
>
> - A forward model fitted from tens of hours of camera-supervised recordings
> - Convolutional networks over CSI amplitude and phase spectrograms
> - Doppler and angle spectrum estimation for velocity and direction
> - Anchors surveyed to centimetres, clocks synchronized, background subtraction over long
>   windows

**Notes.** Order this as a trade, because it is one. Millimetre-wave radar and ultra-wideband
both solve the sensing problem properly, and both abandon the premise of the brief, which
was to use the Wi-Fi that is already in the building.

The coherent multi-antenna Wi-Fi option is the interesting middle. It keeps the premise and
fixes the physics, and it is roughly what the research literature does. The honest caveat
is that it requires either specialized radios or firmware access that commodity access
points do not give you, which is precisely the gap 802.11bf exists to close.

If asked what we would pick with a real budget and a year: millimetre-wave radar per room
for the sensing, and peat unchanged for the distribution. The mesh half of this project
does not care what produces the number, which is exactly the property slide 23 claims.

---

## Slide 36: Through-wall sensing, specifically

*1.5 minutes*

> **Asked directly: what would through-wall sensing take?**
>
> **Not our hardware, and not by a small margin.**
>
> Four requirements, all simultaneous:
>
> 1. **Wide coherent bandwidth at a penetrating frequency.** Research systems that do this
>    sweep well over a gigahertz in the low single-digit gigahertz range. 60 GHz radar does
>    not go through walls at all. Our 20 MHz has no range resolution to work with
> 2. **Enormous dynamic range.** The reflection off the wall is orders of magnitude
>    stronger than the return from a body behind it. The wall has to be actively
>    subtracted, which needs a very clean front end and a stable background estimate
> 3. **Multiple spatially separated antennas.** Range alone puts the person on a sphere.
>    Angle is what turns that into a point
> 4. **Regulatory headroom.** Those bandwidths at those powers are restricted. This is a
>    licensing problem, not only an engineering one
>
> **What we have:** one antenna, 20 MHz, no phase coherence, amplitude only.
>
> **Our system can barely tell one room from itself.** Through-wall is not a feature we
> did not get to. It is a different instrument.

**Notes.** Answer this one flatly, because it is the question people most want to ask
about Wi-Fi sensing and the honest answer is the most useful thing in the talk.

The dynamic range point is the one that surprises people and it is worth the extra
sentence. It is not mainly that the wall blocks the signal. It is that the wall's own
reflection swamps the thing you are trying to see, so the hard engineering is in
subtracting a huge static return to reveal a tiny moving one. That needs a stable
background, which is also why through-wall systems struggle when anything in the
environment changes.

If somebody cites a demonstration they have seen: those are real, they come from
laboratories with purpose-built wideband coherent arrays, and the gap between that and five
ten-dollar microcontrollers is four orders of magnitude of bandwidth and an antenna array.
Nothing about the software is the hard part.

---

# Section 10: Verdict

## Slide 37: Did it work

*1.5 minutes*

> **Presence: yes, and reliably.** A person entering the room moves wander well clear of
> baseline. This half is solid, and it is a genuinely useful capability on its own.
>
> **Position: it produces a plausible dot, and we would not build on it.**
>
> **Why it could be garbage, stated plainly:**
>
> - The mapping from wander to position is not physically grounded. It is a monotonic
>   heuristic with two tuning knobs
> - Both of those knobs exist only to fight the estimator's own known bias, which is a
>   design smell we can name but did not have time to remove
> - Calibration is fragile, easily contaminated, and fails to a plausible value
> - Nothing in the pipeline can detect that an answer is *wrong*. It can only report that
>   an answer is *uncertain*, and those are not the same thing
> - Our test grid spacing is smaller than our expected error, so the evaluation could not
>   have caught a wrong answer even if we had run it
>
> **peat: yes, cleanly.** The document contract held. The estimator could be replaced
> entirely without touching the mesh, the HTTP layer or the frontend. The unplug demo is a
> real result about state reconciliation, not a stunt.

**Notes.** This is the conclusion, so do not hedge it and do not soften it. The brief said
documented infeasibility was an acceptable outcome, and this is what that looks like when
written down properly.

Split the verdict three ways out loud, because the three parts genuinely got different
answers. Presence detection from commodity Wi-Fi works and is worth pursuing. Coarse
localization from four amplitude scalars is not viable for anything that depends on being
right, and slide 34 says exactly why in one number. The mesh distribution layer worked as
designed and the architecture around the document contract is the part we would reuse
unchanged.

The fourth bullet is the one to say slowly. A system that cannot detect its own errors
cannot be improved by tuning, because there is no signal to tune against. That is the
structural problem, and it is upstream of every accuracy number.

---

## Slide 38: What we would do differently

*1.5 minutes*

> **If we restarted on Monday, same hardware, same eleven weeks**
>
> 1. **Record data in week one, against a stub estimator.** We waited for the pipeline to
>    be finished. The pipeline was never finished, so the recording never happened, and it
>    is the one deliverable that cannot be reconstructed
> 2. **Design the evaluation before the system.** Grid spacing should have been derived
>    from expected error, not from what fitted the room
> 3. **Make every failure loud on day one.** Five of our seven dead ends were silent. A
>    day spent on assertions and health reporting would have paid for itself several times
> 4. **Read the deployed binaries, not the source tree.** We wrote an implementation plan
>    for Rust that already existed
> 5. **Treat the bandwidth decision as an algorithm decision.** Choosing on-device
>    reduction quietly eliminated fingerprinting, which was the more accurate approach. We
>    did not notice the coupling until much later
>
> **What we would keep unchanged**
>
> - The document contract between the estimator and the mesh. It absorbed every change we
>   made upstream of it
> - Carrying every intermediate value through to the output
> - The unmodified diagnostic firmware kept alongside the real one
> - Tuning parameters in a config file, never in code

**Notes.** Close on the keep list rather than the change list, so the talk ends on what
transferred rather than on regret.

Item 1 is the one to own without qualification. We sequenced the work so that the
irreplaceable deliverable depended on the replaceable one, and that was the wrong way
round. The hardware gets packed up, the room gets reused, the code stays in git forever. It
should have been obvious, and it was not.

Item 5 is the most interesting one intellectually and it is the one to offer if there is
appetite for a question. Two decisions that looked independent, one about serial bandwidth
and one about which estimator to use, were actually the same decision. The bandwidth choice
was made in August on bandwidth grounds and it silently removed the best-performing
algorithm from consideration. Seeing that coupling earlier would have changed the project.

Then thank the mentors specifically for the RSSI correction, because it changed the design
rather than just the wording, and open for questions.

---

# Appendix: backup slides

Keep these out of the running order. Pull them up only if asked.

**A1. Rate arithmetic.** Why 20 Hz breaks esp-radar. Detection window sizing, the
thirteen-frame minimum, the 400 ms flush, and the strict timestamp limit that clears a
window on a single dropped frame. Floor is about 33 Hz to pass the size check and about
50 Hz for the clean path. Lowering the transmit rate requires raising the declared
interval to match.

**A2. Chip family branching.** Wi-Fi and CSI configuration forks three ways across the
ESP32 family, and the fork inverts the ordering of Wi-Fi start relative to configuration.
It also changes the serial output column count. Relevant if anybody asks about porting.

**A3. Gain compensation.** The receiver records automatic gain control and Fast Fourier
Transform gain for the first hundred frames, snapshots a baseline, then scales every CSI
byte so amplitudes stay comparable as the gain moves. Without it, an automatic gain change
looks like a person walking in.

**A4. The catch-all peer.** esp-radar always creates a default peer from the CSI MAC
filter and it cannot be removed. Exact-match peers win, so it never steals a real link's
frames, but it runs a full detection pipeline over all ambient Wi-Fi on the channel. It is
the source of most console warning chatter.

**A5. peat operational traps.** Storage and identity paths must be absolute, because
defaulting them silently generates a new node identity and breaks every peer pointing at
the old one. Use the peer's LAN address rather than a hostname from inside WSL2. Multicast
DNS does not work in that direction. Stale documents replicate, and a local delete is
restored by the peer.

**A6. The 0.9.0-rc.21 version collision.** The Rust source tree on the laptop and the
deployed binaries report the same version and behave differently. The deployed node reads
JSON lines from standard input and serves HTTP; the source tree reads a serial port and
does not. Confirmed by extracting strings from the binary.
