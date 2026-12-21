# How OptiScan is put together

A map for someone who opens the code for the first time: which parts there are, who talks to whom, what happens
between a press of Preview and an exported file, and where each kind of change belongs. It stays at the level of
files and classes; what a file does in detail is said at its top, and what the scanner does is in
[protocol.md](protocol.md).

Written from a reading of the code on 2026-12-20 (`d5dd01a`). Names are the code's own.

## The parts

The application is a small web server and a window that shows its page. The page is the application's screen,
not a website: it is served from this computer to this computer only.

```mermaid
flowchart LR
    person(["The person"])
    other(["Another program<br/>(NegPy)"])
    page["The application's window<br/>packaging/optiscan_app.py<br/>showing the page: app/static"]
    server["The server<br/>app/server.py<br/>Handler, Scan"]
    station["The scanner side<br/>app/scanner.py<br/>Station, one worker thread"]
    driver["The driver<br/>optiscan/<br/>driver.py, sequences, usbio.py"]
    scanner(["The scanner<br/>(Plustek OpticFilm 135)"])
    disk[("The scans folder")]

    person --> page
    page -->|"HTTP /api/..."| server
    other -->|"HTTP /api/scanner/..."| server
    server -->|"jobs"| station
    station -->|"one call at a time"| driver
    driver -->|"USB"| scanner
    station -->|"pass.raw, scan.json"| disk
    server -->|"settings, cache, exports"| disk
```

- **The window** (`packaging/optiscan_app.py`) starts the server on a free local port, on a thread, and shows its page
  in a window of its own. From a checkout the same page is opened in a browser (`python app/server.py`).
- **The page** (`app/static`) is the whole screen: the windows Scan, Cut table, Edit and Export are one page
  (`index.html`), Dust is a page of its own (`dust.html`). Every script says at its top what it is for.
- **The server** (`app/server.py`) answers the page. `Handler` takes the requests; `Scan` is the scan that is open: it
  reads `pass.raw`, finds and develops the frames, keeps the settings and writes the exports.
- **The scanner side** (`app/scanner.py`) has no HTTP in it. A `Station` owns one driver and one worker thread; it
  also joins the passes of a scan into the files of a scan folder. With `--simulate` it is given a `SimulatedDriver`,
  which replays a stored pass, in place of the driver: no USB at all.
- **The driver** (`optiscan/`) is what talks to the scanner. `Driver` is how a program calls it; the sequences are
  the steps themselves; `usbio.py` is the only place that touches USB. The command line (`optiscan/__main__.py`)
  calls the same sequences ([driver.md](driver.md)).
- **The picture maths** (`optiscan/picture`) turns the stored negative into a picture. It exists twice on purpose:
  in numpy (`chain.py`, the reference, used for exports) and as a shader in the page (`app/static/gl.js`, for the
  screen). `app/static/check.js` compares the two.

## Rules the parts keep

These are what the code says of itself; a change should leave them true.

- The server listens on 127.0.0.1 only, and `Handler.guarded` refuses a request whose `Host` is not the server's own
  address or whose `Origin` is another one.
- Nothing opens USB until Connect is pressed. A job of the `Station` runs exactly the one driver method its button
  names; nothing is chained.
- All USB access happens on the `Station`'s worker thread, one job at a time. `snapshot()` and `strip_rows()`, which
  the page asks for all the time, only return what is stored.
- Every `Driver` method first reads the scanner's state and sends nothing (`Refused`) when it is not the state the
  sequence was tried from. One call at a time (`Busy`).
- What is sent to the scanner is checked against recordings of the vendor's program in the tests (`captures/`,
  `tests/trace_io.py`).

## A strip from Preview to the exported file

```mermaid
sequenceDiagram
    actor P as Person
    participant Pg as Page
    participant S as Server<br/>Handler, Scan
    participant St as Station<br/>worker thread
    participant D as Driver
    participant Sc as Scanner
    participant F as Scans folder

    P->>Pg: Connect
    Pg->>S: POST /api/scanner/prepare
    S->>St: prepare (answer 202 at once)
    St->>D: connect, start, load
    D->>Sc: the cold start, the holder drawn in
    loop while anything runs
        Pg->>S: GET /api/scanner
        S-->>Pg: snapshot (what is stored)
    end

    P->>Pg: Preview
    Pg->>S: POST /api/scanner/scan (300 dpi)
    St->>D: one pass
    D->>Sc: calibration, pass
    Sc-->>D: lines
    St->>F: new folder: pass.raw, scan.json
    Pg->>S: GET /api/scanner/strip (the live strip)
    Pg->>S: POST /api/open, GET /api/scan
    S->>F: Scan reads pass.raw, finds the frames, fills app-cache
    Pg->>S: GET /api/scanner/plan (frames, exposure advised)

    P->>Pg: Scan (frames ticked)
    Pg->>S: POST /api/scanner/frames
    St->>D: the passes of each frame
    St->>F: new folder: the frames joined into pass.raw, scan.json names the preview ("of")
    Pg->>S: POST /api/open

    P->>Pg: Cut, Edit, Dust
    Pg->>S: POST /api/cut, PUT /api/frame/N/settings, /api/dust/...
    S->>F: cut.json, edit.json, turns.json, dust-marks/

    P->>Pg: Export
    Pg->>S: POST /api/export, then GET /api/export (how far)
    S->>F: the export folder beside the pass, or the folder chosen
```

A scan is never changed in place by the scanner: a Preview and every Scan of frames each make a folder of their own.
The page draws a frame itself (WebGL) from the densities the server sends; the detail preview, the small pictures
and the exports are developed by the server.

## Where the scanner can stand

The driver knows where the scanner stands from reads alone (`Driver.stage`), and each step starts from one of these
and from nothing else. Two more are not drawn: `cold_no_holder` (switched on with no holder at the slot: the editor
asks for one and sends nothing) and `other` (a state no step starts from: nothing is sent). After `quit` the
scanner is in standby and is switched off and on before the next start.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> cold: switched on, a holder at the slot
    cold --> started: start
    started --> loaded: load
    loaded --> after_pass: scan
    after_pass --> after_pass: scan again
    loaded --> ejected: eject
    after_pass --> ejected: eject
    ejected --> loaded: load
    after_pass --> [*]: quit
```

Between a Preview and the Scan of its frames the holder may wait away from the home sensor (an "open strip":
`Driver.strip_open`); Eject, a whole Preview, Calibrate, closing the application and ten minutes without a scan bring
it home first ([editor.md](editor.md)). Start-up registers sent to a scanner that is already started can run the
motor by themselves, which is why the order matters ([driver.md](driver.md), "A session").

## What lies in the scans folder

The scans folder is `~/Documents/OptiScan`, or the one chosen in the settings, or `OPTISCAN_SCANS`, or `--scans`.

| File | Written by | What it is |
|---|---|---|
| `editor.json` | server (`Handler.prefs`) | the person's choices in the page: keys, panels, look, holder |
| `scanner-calibration.json` | `Station` | what the last calibration of the sensor found |
| `<date>-<time>[-suffix]/` | `Station` | one folder per scan: a preview, a whole pass, or frames |

In a scan's folder:

| File | Written by | What it is |
|---|---|---|
| `pass.raw` | `Station` | the lines as the sensor read them; the pictures and the cache are made from it |
| `scan.json` | `Station`, server | resolution, exposure, side of the film, kind of film, the frames, the preview it was made of (`of`) |
| `dark-lines.bin`, `white-lines.bin` | driver | the calibration lines of the pass |
| `sensor.raw`, `sensor.json` | driver | both rows of the sensor; `sensor.raw` is deleted once `pass.raw` is made of it |
| `frame-N.raw`, `part-F.raw`, `passes.json`, `pass.json` | driver, `Station` | the passes of a scan frame by frame, and their join |
| `infrared.raw` | a scan of a 135i | the infrared picture beside the pass (`optiscan/picture/infrared.py` holds the format) |
| `cut.json` | server | the frame windows the person set on the Cut table |
| `edit.json` | server | the settings of each frame |
| `turns.json` | server | who turned each frame last: `auto` or `hand` |
| `dust-marks/` | `app/dust.py` | `marks.json` and the repair of each frame |
| `app-cache/` | server | previews, measures, strip and table pictures; made again when missing or of an older version |
| `export/<format>/` | server | exported files, when "next to the scan" is chosen |

Outside the scans folder the application keeps `settings.json` (which scans folder was chosen) and its log, in the
places `app/desktop.py` names for each system.

## Threads

- One thread per request (`ThreadingHTTPServer`).
- The `Station`'s worker (`scanner`): every scanner job, and the joining of the passes.
- Opening a scan (`Scan.load`) runs on a thread of its own, with a small pool for the frames, and two more that
  write the cache and develop the frames ahead of the page.
- An export runs in the request that asked for it (`Scan.export_lock`: one at a time; the page asks how far it is
  meanwhile). A dust repair runs on a thread of its own (`app/dust.py`). A change of the cut is one at a time
  (`Handler.cut_lock`).
- In the desktop application the window owns the main thread and the server runs beside it.

## Where a change belongs

| To change | Look at |
|---|---|
| what is sent to the scanner | the sequence in `optiscan/` (`start.py`, `load.py`, `calibrate.py`, `scan.py`, `framescan.py`, `quit.py`), after [protocol.md](protocol.md); a test against a recording |
| a button of the Scan panel | `app/static/scanner.js` → `Handler.scanner_route` → `Station` |
| how the frames are found | `optiscan/framefind.py`, `optiscan/frames.py` |
| the colour of a negative | `optiscan/picture/develop.py`, `negative.py`, `chain.py`; the shader `app/static/gl.js` must give the same |
| a control of Edit | `app/static/main.js`, `ring.js`, `curves.js`; the layout is described by `tests/test_page.py` |
| the Cut table | `app/static/cut.js`, `cutview.js` → `Handler.cut_route` → `Scan.put_cut` |
| dust | `app/static/dust.html`, `app/dust.py`, `app/dustfind.py` |
| an export format | `app/static/export.js` → `Scan.export_many`; `optiscan/tiff.py`, `optiscan/dng.py`, `optiscan/picture/colour.py` |
| settings and keys | `app/static/settings.js`, `prefs.js` → `Handler.prefs` |
| dialogs, the file manager, where files live | `app/desktop.py` |
| the log, the problem report, the look for updates | `app/support.py` |
| the window and the menus | `packaging/optiscan_app.py` |
| frames for another program | `app/handover.py` |
| the 135i | `optiscan/models.py`, `of135i.py`, `driver135i.py`, `toggle.py` |
| the 8200i Ai (a trial: only the scanner tester sends it, one command at a time) | `optiscan/of8200i.py`, `driver8200i.py`; `tools/tester/drive.py`; [protocol.md](protocol.md), "The OpticFilm 8200i Ai" |
| working without a scanner | `SimulatedDriver` in `app/scanner.py`; `app/server.py --simulate <pass.raw>` |
