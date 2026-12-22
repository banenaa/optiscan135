# The editor: notes on what its parts do

Short notes on parts of the editor (`app/`) that are not obvious from the page. What the scanner does is in
`docs/protocol.md`; what is still to try is in `docs/plan.md`. Written 2026-12-12; "tried" says where.

## Scan: the live strip while a frame is passed several times (OptiScan)

Every pass of a frame is shown by itself as it comes: the rows of a later pass take the place of the rows of the
pass before (`Station._over` in `app/scanner.py`, fetched by the page through `strip_changes`), as the sensor gave
them and not scaled by the exposure. The line of the sensor follows the pass that runs; in a backward pass it
goes from the far end of the frame down. At 3600 dpi the later passes run back and forth
as `framescan.from_where` plans them (since 2026-12-13). Tried in the simulation.

## Scan: the holder waits where the last pass stopped

After Preview, and after every Scan of frames that went on from there (the frame buttons of the list too, ultra
resolution too), the holder stays where the last pass stopped and the next Scan goes on from there with the
preview's calibration: a quick pass at 300 dpi crosses what is not scanned, then the frames' passes
(`framescan.from_where`, `ultra_weave`). Eject, a whole Preview, Calibrate, closing the app and ten minutes
without a scan bring it home first. See "Every scan from where the holder stands" in `docs/protocol.md`. Tried in
the simulation only.

## Scan: when something fails, and when the app is closed

Written 2026-12-22, tried on the model of the scanner and in the simulation only.

- The computer does not go to sleep by itself while a job of the scanner runs or while the holder waits in the strip
  (`desktop.Awake`; the display may go dark, and closing the lid still sends a laptop to sleep).
- A failure is told as what it is (`scanner.fault`): the USB, the disk, the memory or the program itself. When it came
  in the middle of a pass the motor has stopped with the holder inside: the message says the way out, and after the
  next Connect only Eject is offered (`Station._broken`).
- Passes that were read are not lost when their rows cannot be joined (`driver.NotDeveloped`): the join is tried once
  more, the holder keeps its known place, and `passes.json` names the passes read whole until every one is joined.
- A fault in the live picture stays there (`Station._live`): the pass goes on, the log of the Scan panel says it once.
- A disk that fills up ends the pass as Stop does, also when it is found full only at the flush or the close of a file.
- Closing the window while the scanner works asks first: Stop and close, or Keep open. The window then stays until the
  scanner is at rest: the pass is stopped, the frames read whole are put together (for as long as it takes), the holder
  comes out (`Station.release`).

## Scan: a frame joined while the next one is scanned (off)

Written 2026-12-22, not run with a scanner. "Join frames during the scan" (Settings, General, "Being tried";
`joinahead` in editor.json) is off until it is switched on. The passes of a frame are then put together while the
scanner reads the next one (`app/ahead.py`), and what is left at the end of a scan is the frame that was read last.

- For the 135, scans of frames at 3600 and 1800 dpi. Not for a preview, ultra resolution or a pass with infrared.
- It is done by a process of its own at a low priority, by the same functions, in the folder `ahead` of the scan. The
  file is the same to the byte (`tests/test_ahead.py`), and nothing else is sent to the scanner.
- The sensor's files stay until the frame is taken over. When anything goes wrong (the process dies, a frame takes too
  long, the still lines at the end of the run are not those the frame was made with) the frames are made after the
  scan as always, and the log of the Scan panel says so. A scan cut short throws the folder away.
- Measured on a Mac without a scanner: a frame of three passes takes 13 s beside a writer at the pace of the quickest
  scan (15.8 MB/s); the longest single write to the disk was then 51 ms, alone 2.4 ms. Whether the scanner minds such
  a wait is what a trial has to show.

## The colours of a film: one set of numbers whatever the scan

The look of a frame (densest place, film base, the balance of the colours, the exposure; `develop.measure`) is
the film's, not the frame's. A scan made of a preview (scan.json "of") takes them from that preview, measured as
the preview opens in the editor (its cut, its streaks taken out; `openscan.strip_numbers`), whatever the scan holds:
one frame or all, 300, 3600 or 7200 dpi, one pass or more. Only the black, the white and the pivot of each frame
are measured on the frame's own picture. A scan with no preview measures its own.

- A pass at 3600 dpi or more is measured on its previews (binned 3: 1200 per inch, 2400 for a wide pass), one at
  300 dpi at 300 dpi (`openscan.measure_binning`). The margin left out and the step between samples
  (`negative.inner`) are in proportion to the frame's size: 40 pixels and every fourth at 1200 dpi. Until
  2026-12-13 they were fixed in pixels, and a 300 dpi scan binned to 100 dpi was measured on 64 samples a frame:
  crushed blacks, blown whites, acid reds.
- Rows and columns whose mean green is below `frames.THRESHOLD` (the holder, the zeros of lines no pass went over
  when a window lies off its frame) are left out of the measure (`negative.film_only`): they once made a frame
  scanned alone flat grey.
- The cutting table's positive is kept per side of the film and made again when the numbers change at two
  significant digits (`Scan.table_key`); the Edit strip draws each frame with its own black, white and pivot.
- Tried on the stored scans of 2026-12-12/13 (frame 6 of one film): six frames at 300 dpi, the frame alone at
  3600 forward and backward, at 7200, the six frames at 3600 all take low 6360-6440 / 2095-2146 / 1020-1045 and
  exposure 30.8-31.2; the median brightness of the frame is 0.51-0.53 at 3600 and 7200, 0.54-0.56 at 300 dpi.

## The kind of film: Colour, B&W, Positive

Scan, "How the next pass is made", Film. The choice is kept with the open scan (`scan.json`, `"film"`: `colour`, `bw`,
`positive`; scans made before 2026-12-13 say `"bw": true/false`) and is the one a new scan starts with.

- Colour and B&W are the same negative with the same numbers; B&W only takes the colour and the colour corrections out
  of the settings (`chain.mono`).
- Positive is a slide (E6). The picture is the light the film lets through (`develop.measure_slide`,
  `develop.slide_density`): white is the clearest place of the strip (99.9th percentile, the lightest of the three
  colours, the same for the three), black is no light, no balance is taken from the pictures and no exposure factor is
  applied; the frames stay as light or dark as they are on the film. It goes through the same chain and shader as a
  negative: the density handed to them is 1 + log10(light) / 2.5 with the spread of the three colours (`chain.PURITY`)
  taken back beforehand, which gives the light back to within 1e-6. Contrast and Saturation are counted from the
  film's own (`chain.slide`): the defaults 1.80 and 1.15 leave the slide as it is.
- The numbers of a positive are not those of a negative, so the meta and the strip of the cache are kept apart
  (`-pos`), and changing to or from Positive opens the scan anew (the page loads again).
- The scanner works the same for a slide: the meter takes the clearest place of a frame, which on a slide is its
  highlights, so a light slide gets exposure 1 and a dense one more.
- Not tried on a slide: no E6 film was at hand on 2026-12-13; a negative opened as Positive shows the orange film
  as it is. Open light reads the same in the three colours (65349, 65393, 65406 at exposure 1), which is what the one
  white for the three colours rests on. Only the strip holder is known; the holder for mounted slides is not.

## Cut: frames put upright

`app/orient.py` asks a model (`local/models/orientation_model_v2_0.9882.onnx`, onnxruntime) how many quarter turns a
frame is turned. The frame is asked about in all four positions; the turn is taken when the four answers agree
and their mean probability is at least `SURE`.

- When a scan opens, every frame nobody has turned yet is asked once and turned (`Scan.turn_new`); who turned a
  frame last is kept in `turns.json` of the scan ("auto" or "hand"). A frame turned by hand is never turned
  again; an unsure frame is asked again at the next opening.
- "Turn frames upright" in the settings window switches this off and on (editor.json, `autoturn`). The cut table
  has no button for it; `POST /api/upright` (every frame not turned by hand, with an undo) is kept in the server.
- Without the model or onnxruntime (the Mac app as it is built now) no frame is turned.
- Tried on the stored scans, 2026-12-12: 24 frames (the same six pictures in four scans, two of them turned a
  quarter left, two a quarter right), all upright, every answer near 0.92. One film is not enough to set `SURE`.

## Cut: the page stays as it is

- Another frame, or the same one turned: the large picture of before stays until the first picture of the new one is
  loaded (960 pixels, about 100 ms the first time; the frames on either side are loaded ahead and are there at the
  click), then the sharp part, then the whole preview. Until 2026-12-22 there was an empty black view in between.
- A frame added, taken away, split or merged is taken in place: the page is not loaded anew, the chosen frame, the tab
  and the zoom stay. A frame dragged with the mouse becomes the chosen one.
- Auto crop, Find again and Trim the edges ask first when they would drop frames set by hand. A scan made frame by frame
  writes its own `cut.json`; that one is not taken for the person's (`Scan.cut_info`, `custom`).
- The numbers on the boxes are those on the film, as everywhere else on the page.

## Edit: the correction cells

- Three layouts (view bar, key T goes through them; `ring.js` `geometry`): **Large** (the default since 2026-12-22): the
  picture as it is now, large in the middle, a correction in each small picture beside it, on the side of its colour;
  **Tiles**: all of one size; **Ring**: one picture cut into wedges. Nothing is drawn beyond the cells: until 2026-12-22
  the board of tiles was laid again in grey at its sides so that a sliding tile left no empty place, and it looked crooked.
- A click on a small picture brings it into the middle in 0.32 s, over the picture that was there; another frame, layout,
  step, zoom or view comes in over the old picture in 0.16 s. Nothing moves with "Reduce motion" of the system.
- The small picture of the whole frame at the upper right is there only when a part of the frame is shown.
- While another window is shown Edit draws nothing and asks for no picture: choosing a frame in Cut cost 24 MB of density
  and the drawing of them before 2026-12-22.
- Moving and zooming the view does not end the one step back of Reset frame and Copy to all frames.
- The keys of the cells, the zoom and the steps work in Edit only; in another window they changed it unseen.
- The shader is checked against `optiscan/picture/chain.py` in all three layouts (`/?check`, or `await selfCheck()`).

## Export

- A strip of the frames on the left, the frame clicked large on the right. A click only shows a frame; its box
  says whether it is exported. Arrow keys go through the frames, Space ticks the one shown.
- The large picture comes in steps: the small picture of the strip at once, a render of 720 pixels, one as large
  as its place on the screen; a click loads the frame at full size and shows it pixel for pixel (without the
  detail settings, as every preview). `GET /api/export/preview?size=` (0: full size). The same frame in the same format
  made again (the window shown again) does not go soft first; a tick changes the line under the picture only.
- The panel is three steps: the frames, the formats (each with its folder and options), Export.
- **OptiSave** (TIFF): a frame is written no larger than its detail needs. `Scan.optisave` takes the frame's
  measured sharpness (`optiscan/picture/sharpness.py`, the sharper of the two axes), keeps 15 % above it, never
  goes below a quarter of the size and leaves a frame at full size when under 10 % of its side would be saved or
  when the sharpness could not be measured. The file's dpi tag follows. The three numbers were chosen, not found
  by comparing pictures.
- **DNG** (`optiscan/dng.py`, the format of a first start): the frame as the scanner read it, linear 16 bit, still
  a negative, turned and mirrored as the export puts it; a small positive as the file's preview; inside, as XMP
  and as DNGPrivateData, the editor's settings of the frame and the numbers of the film. No dust repair and no
  detail work: nothing is developed. The colour matrix is that of sRGB (the scanner has no characterisation).
  A file made this way passes `exiftool -validate` and is read as a DNG by macOS; it was not opened in a raw
  converter, and the editor cannot open one yet.
- The Dust window stands before Export again, for trials of the repair.

## Dust: the window

- `dust.html` is a page of its own in a frame of the editor. Since 2026-12-22 it stays loaded: shown again it has the
  frame, the marks and the view as they were (`dustShown`, asked by `tabs.js`); it opens a frame anew only when another
  one is chosen or this one is developed otherwise since, and loads anew only for another scan. Before, every visit
  fetched the developed frame again (12 MB, 2 s).
- A repair goes on while another window is shown, and its bar is found again.

## What the browser keeps

The addresses of the small pictures (`thumb.jpg`, `strip.jpg`) carry `v`, which changes with what the picture is made
from; with it the server lets the browser keep them for an hour (`server.kept`), without it they are asked for anew.

## The look and the settings

- Every colour of the page is a variable of `app/static/look.css`. Two looks: `mac` (the one a page has when nothing
  is chosen: neutral greys, the windows as one switch of segments, the NordicLab yellow for what is chosen and for
  the button to press next) and `contrast` (High Contrast: black and yellow, square corners). The picture lies on a
  middle grey without a tint in both. The choice is "Look" in the settings window and two items of the Mac app's
  Settings menu; it is kept in editor.json (`look`) and the server writes it into `<html data-look>` of the page.
- A line over the top bar (`#busy`) says when the page or a scan is loading. After a change of the cut the other
  windows read the frames again in place; so they do when a scan ends or the side of the film is changed, unless Cut or
  Dust is on the screen. The page still loads anew when another scan is opened from the list.
- While the server opens the other scan the page still shows the frames of the old one, dimmed, and takes no correction
  (`apart` in main.js, from "optiscan:opening" until the first new frame): it would be written to the new scan's frame of
  the same number. A save names the scan it was made on (`?scan=`), and the server refuses one of another scan (409).
