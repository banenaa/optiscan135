# Plan

What comes next, in the order the author gave on 2026-12-12. Each item says what "done" is. Facts about the scanner
go to `docs/protocol.md` once they are measured; this file only lists the work.

## 1. Try on the scanner what was written without it

Everything here was written and tested on the model scanner or in the simulation only. Each trial needs the author's
agreement at the scanner, as every scanner command does.

- **OptiScan there and back** (`framescan.there_and_back`, "There and back in the editor" in `docs/protocol.md`).
  First trial: one frame with two passes at 3600. Done when: the backward pass gives data, the holder ends at the
  home sensor (reg 0x101 = f8), the join uses the backward pass, and edges show no comb of two lines (the order of
  the two sensor rows on the way back was worked out, not seen). Then: three passes, then a run of several frames.
- **The live strip during OptiScan**: every pass shown by itself, the sensor line moving through the frame again,
  backwards in a backward pass.
- **Frames put upright when a scan opens** (`Scan.turn_new`): on film other than the one strip of six frames all the
  stored scans hold. Done when: a strip with pictures in all four positions, indoor and low-contrast frames
  included, opens with every sure frame upright and no frame turned wrongly; the threshold `orient.SURE` is set from
  what these frames give (the model's probability tops out near 0.925, the threshold is 0.90).
- **Export**: the strip and the large picture, a frame at full size, OptiSave on a normal and on an Ultra scan (the
  sizes it picks looked at by eye against the full-size TIFF), DNG opened in the raw converters the author uses.
- **Frames found by the picture, per holder** (`optiscan/framefind.py`; the author's decisions of 2026-12-18: the
  holder is chosen beside Frames in the Scan panel, Auto by default; a change finds the preview's frames anew and cuts
  the open scan anew at once, unless its frames were set in Cut; dust marks of a frame cut anew go "aside", as on the
  135). Waits for the scanner to be unpacked. First trial: a preview in the panorama holder, then one long frame (up
  to 226 mm of the 255 mm pass); a slide holder, if one is in the box, to see whether its tab has one hole. Done when:
  the preview names the holder right, the long frame passes and joins, and the strip holder cuts as before.
- Left from before (CLAUDE.md, the list of what has not run on the scanner): `scan --dpi` 600 to 1800, `scan --strip`, Eject in the
  editor without waiting for the chip and the load after it, the question New strip / Same film, moves above 80 %.

## 2. The edits

Every control of the Edit window gone through on real frames of more than one film: colour, tone, curves, detail,
black and white film, the turn, the cut. Done when: each control does what its tip says in the page and in the
exported file (TIFF, JPEG, Instagram), and what is wrong is listed with the frame it was seen on.

## 3. Dust removal

- **Without infrared** (what there is: marks by hand, Find dust with the trained scorer, the LaMa repair laid into
  every export). The Dust window is shown again for trials. Done when: on frames of more than one film the finder's
  hits and misses are counted against marks made by hand, the repair is judged frame by frame, and the window
  either stays or is put away again with the reason written down.
- **With infrared** (the 135i only; no 135i at hand; two owners' recordings since 2026-12-18: the Mac driver from
  a cold start without infrared, VueScan on Windows with infrared in Toggle; `docs/protocol.md` from "The first
  recordings of a 135i" to "Infrared lines of a 135i read for dust"). The author's decisions (2026-12-18): the
  owners' logs stay out of the repository until they say yes (issues 3 and 5), so 135i trace tests are local; a
  line is stored as 5184 pixels; the write trials are made by the owner with the Intel Mac (issue 3) in trial
  builds of the app; plain scanning is released once it works on that scanner; the clock stays the vendor's and
  exposure is set by `LPERIOD`; both infrared modes are offered and the default is chosen by measurement; silver
  film gets no infrared dust; no razor-blade tests.
  - **Written** (2026-12-18): what the recordings answer ("The 135i recordings worked through"); the stored
    `infrared.raw`, the marks of the Dust window from it, the settings Infrared capture and its mode, the model in
    the Scanner panel; the stand-in scan `local/scans/135i-ir-20261217` (one Toggle frame, another owner's unit).
    Left: the repair from those marks judged on the frame.
  - **To write, in this order** (each tried on recordings standing in for the scanner):
    1. A profile per model in `optiscan/models.py` for the sequence modules (registers, clock and its time limits,
       32 shading banks, `MAXWD` and `BUFSEL`, motor curve and ticks, front end, levels, row shift); the model
       check as a set of proven steps, a step entering after an owner's archive; every run on a 135i logged in
       the usbtrace format. The 135's trace tests pass unchanged.
    2. The vendor's sequences against the Mac driver's recordings: start, load with the push-out, calibrate,
       shading, the strip at 3600 and 1200, stop, quit, eject. Half steps, vendor levels, exposure 1.
    3. The strip of a 135i in the app, in the vendor's shape (stand-in from the Mac driver's recording).
    4. A probe of still lines with the motor off: lamp, reg 0x32 bit 5, reg 0x19 bit 3, `EXPB` (0x90-0x92) and
       `LPERIOD` changed one at a time.
    5. The Toggle pass as VueScan made it (LINCNT = 2 x pairs + 80, two tables, closing writes), split by
       `infrared.write_toggle`.
    6. Exposure by `LPERIOD` on the 135i (scan table, `BUFSEL`, limits; `EXPB` as trial T4 says).
    7. The separate infrared pass (the vendor's `NegativeIR`, read in the driver first), forward, at 3600, 1200 and
       600 along; a way of laying it on the colour that has one answer per frame.
    8. Our own moves, the pass on the way back, 7200: each off on a 135i until tried.
  - **With the owner**, one new kind of risk per build, an archive after each (log and data of the whole run,
    every pass with its registers, state reads, times, the owner's answers); before any write the opening reads
    must be those of the recording; stops: a reply of 0x101 not on record, a motor bit past its limit, data that
    stops, a USB error, a sound the owner does not like; never the flash requests (0x8b).
    - T0 open and read. T1 the owner's own `open` sent again, then our start. T2 eject and load. T3 calibrate,
      dark and white lines (motor off).
    - T4 still lines, motor off: infrared alone, both lights, Toggle pairs, `EXPB` 0 to 14000, `LPERIOD` x1 to x4.
      Answers: what lights the infrared with 0x19 bit 3 clear; whether both lights can be on and what they add;
      what `EXPB` is; light and noise against exposure.
    - T5 the strip at 3600 in the vendor's shape, and a stop in a pass. **Plain scanning is released after it.**
    - T6 one frame plain and in Toggle. Measured again on this unit: the lag of the infrared, the thresholds,
      the colour of the Toggle lines against the plain ones.
    - T7 **the default exposure**: exposures 1, 1.5, 2, 3, 4 on that frame; the shortest after which the noise
      hardly falls, then the gain so the film base sits under the top of the scale; where red clips. Done when
      the default and the editor's choices for a 135i are written with their numbers.
    - T8 **infrared as fast as dust allows** (the aim is the fastest scan that still finds the dust): the separate
      pass at 3600, 1200 and 600 along, each counted against T6's Toggle frame (places, marked area, time, how
      exactly it lies on the colour). Time comes from fewer lines along, not from exposure: a line cannot get
      much shorter than the vendor's (no period below 14000 was ever sent), and in Toggle both lines take one
      period. Offline before it (done): 1200 keeps 57 % of the places, 600 33 %; made darker by arithmetic the
      frame keeps its places down to 1/8 of the light and gains false ones, so the infrared has light to spare.
      An infrared exposure per frame from the preview is written only if T8 shows frames differ.
    - T9 **black and white silver film** (infrared capture off for it; on for chromogenic film): a strip plain,
      in Toggle, with the separate pass and with both lights at once. What the infrared shows on silver; with
      both lights, noise and sharpness at the same time a pass, and time at the same noise.
    - T10 a preview and a frame by our fast move; the infrared pass on the way back, joined and judged.
      T11 and on: 7200 and our own improvements, one a build.
  - **Done** when (a) a strip of a 135i is scanned by a released app; (b) a frame scanned with infrared is
    repaired from its marks and judged; (c) one infrared mode is the default, for reasons written down: how the
    infrared lies on the colour, places found and area marked, the repair frame by frame, time, and the colour
    picture against a plain pass.

## 4. Ready for publication

- **Tracking errors**: a log file of the editor and of the Mac app (what was asked of the scanner, what stopped and
  why, tracebacks), a way to send it (a button that shows the file, an issue template that asks for it), the
  version and the commit in the log and in the page. Nothing is sent anywhere without the person doing it.
- **The models**: the turn model, the dust finder and LaMa lie in `local/models`, which is not in the repository,
  and the Mac app is built without them and without onnxruntime, so there the frames are turned by the guess from
  the sky only and nothing is repaired. Decide where the models come from (their licences, a download at first
  use or files in the app) and build the app with them.
- **The repository**: README brought up to what the editor does now; the licences of everything shipped; the
  install from a clean machine tried; a release with the app attached; issue templates; continuous tests.
- **What a stranger meets first**: a first start without a scanner, the messages when the scanner or QuickScan
  Plus is in the way, a scanner that is not a 135.
