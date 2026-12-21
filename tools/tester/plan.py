"""What the scanner tester knows: Plustek's film scanners by USB id and what is known of each, the scanning programs it
can record, and the checks of a test. Data and texts only; nothing here touches the Mac or the scanner. Where each
model's line comes from: tools/tester/README.md, "The models"."""

from __future__ import annotations

from typing import NamedTuple

VENDOR_ID = 0x07B3

# How much is known of a model, from least to most.
NOTHING, PARTLY, SCANS, OURS = "nothing", "partly", "scans", "ours"
LEVELS = {NOTHING: "Not studied yet", PARTLY: "Partly studied", SCANS: "An open driver scans with it", OURS: "OptiScan drives it"}


class Model(NamedTuple):
    name: str
    infrared: bool | None           # None: not known, the person is asked to look
    chip: str = ""                  # "" where nobody has published it
    level: str = NOTHING
    known: str = ""                 # what is known, in a sentence
    loader: bool = False            # the scanner pulls the strip holder in by itself (135, 135i)
    medium: bool = False            # takes 120 film (120, 120 Pro)
    top: int = 7200                 # the highest resolution its programs offer, dpi
    names: tuple = ()               # what may be written on it, where one id is sold under several names
    wanted: bool = False            # its recordings are wanted most


_SANE = "SANE has register tables for it."
MODELS = {
    0x0807: Model("OpticFilm 7200", False, "GL842", SCANS, _SANE),
    0x0C04: Model("OpticFilm 7200i", True, "GL843", SCANS, _SANE),
    0x0C07: Model("OpticFilm 7200 (v2)", False, "GL843", SCANS, _SANE),
    0x0C12: Model("OpticFilm 7300", False, "GL843", SCANS, _SANE),
    0x0C13: Model("OpticFilm 7500i", True, "GL843", SCANS, _SANE),
    0x0C3A: Model("OpticFilm 7400", False, "GL843 or GL845", SCANS, "Two versions under one USB id. " + _SANE),
    0x0C3B: Model("OpticFilm 7600i", True, "GL843 or GL845", SCANS, "Two versions under one USB id; pyopticfilm scans with both."),
    0x130C: Model("OpticFilm 8100", False, "GL845", SCANS, "SANE and pyopticfilm scan with it."),
    0x130D: Model("OpticFilm 8200i", True, "GL845", SCANS, "SANE and pyopticfilm scan with it.", names=("OpticFilm 8200i SE", "OpticFilm 8200i Ai")),
    0x1406: Model("OpticFilm 120", True, "", PARTLY, "Only Plustek's settings file has been seen; no recording.", medium=True, top=5300, wanted=True),
    0x1422: Model("OpticFilm 135", False, "GL126", OURS, "Fully recorded and driven by OptiScan.", loader=True),
    0x1436: Model("OpticFilm 135i", True, "GL128", SCANS, "pyopticfilm scans with it; a recording of Plustek's own program with infrared is missing.", loader=True, wanted=True),
    0x181F: Model("OpticFilm 8300i", True, "GL128", SCANS, "pyopticfilm scans with the SE; no recording is known to come from an Ai.",
                  names=("OpticFilm 8300i Ai", "OpticFilm 8300i SE"), wanted=True),
    0x1820: Model("Film scanner 1820", True, "", PARTLY, "Only a settings file of Plustek's, close to the 8300i's; its name is not known.", wanted=True),
    0x1824: Model("OpticFilm 8100 (V2)", False, "GL128", SCANS, "pyopticfilm scans with it."),
    0x1825: Model("OpticFilm 8200i (new)", True, "GL128", SCANS, "pyopticfilm scans with it; SANE without infrared. OptiScan's own driver is written and waits for its first trial.",
                  names=("OpticFilm 8200i SE", "OpticFilm 8200i Ai"), wanted=True),
    0x182F: Model("OpticFilm 9000i Ai", True, "", PARTLY, "Plustek's settings file is almost the 8300i's; no recording.", wanted=True),
    0x1B00: Model("OpticFilm 120 Pro", True, "", NOTHING, "Only its USB id is known. On a Mac use Plustek's own program: VueScan does not support it there.", medium=True, top=5300, wanted=True),
}
# One id, two machines: the version number of the USB device tells them apart (SANE, pyopticfilm).
VERSIONS = {(0x0C3A, 0x0400): ("v1", "GL843"), (0x0C3A, 0x0605): ("v2", "GL845"),
            (0x0C3B, 0x0400): ("v1", "GL843"), (0x0C3B, 0x0605): ("v2", "GL845")}
# Plustek's office scanners in the same settings files: they feed or lie on paper, this test does not fit them.
PAPER = {0x1301, 0x131C, 0x131E, 0x1320, 0x140E, 0x141F, 0x1426, 0x143D, 0x1443, 0x1801, 0x1802, 0x181B, 0x1823, 0x1826}


def model(product: int, version: int = 0) -> Model:
    known = MODELS.get(product)
    if not known:
        return Model(f"Plustek scanner {product:04x}", None, known="Not in our list.", wanted=product not in PAPER)
    if (product, version) in VERSIONS:
        tag, chip = VERSIONS[product, version]
        return known._replace(name=f"{known.name} ({tag})", chip=chip)
    return known


def catalogue() -> list[dict]:
    """Every film scanner of the list, the wanted ones first."""
    rows = [{"product": p, "name": m.name, "names": list(m.names), "chip": m.chip, "level": LEVELS[m.level], "known": m.known,
             "wanted": m.wanted, "infrared": m.infrared} for p, m in MODELS.items()]
    return sorted(rows, key=lambda r: (not r["wanted"], r["name"]))


# Names an application starts with -> what it is called in the steps.
PROGRAMS = {"QuickScan Plus": "QuickScan Plus", "SilverFast": "SilverFast", "VueScan": "VueScan"}
# Known, so that it is noticed when it is open, but never offered, copied or recorded: after a recording of its copy on a Mac an
# owner's installed SilverFast 9 showed a licence error (2026-12-17; the author's decision: hands off it on every system).
NOT_OFFERED = {"SilverFast"}


def program_kind(app_name: str) -> str | None:
    return next((kind for start, kind in PROGRAMS.items() if app_name.lower().startswith(start.lower())), None)


class Step(NamedTuple):
    id: str
    title: str
    kind: str                   # scanner, program, checks, cycle, record, pack
    why: str
    todo: tuple = ()
    needs_image: bool = False   # a recording without image data does not count
    usual: bool = True          # ticked in the choice of checks from the start
    infrared: bool | None = None   # whether the recording must hold an infrared scan; None: the tester cannot tell
    hint: str = ""              # what to try when it does not
    commands: tuple = ()        # kind "drive": the commands of OptiScan's own driver, in order (tools/tester/drive.py)
    rounds: int = 1             # kind "drive": how often the commands are gone through


# OptiScan's own driver as the "program" of a test: nothing is recorded, the driver's commands are tried one at a time
OWN = "OptiScan driver"
OWN_PROGRAM = {"path": "optiscan:driver", "name": "OptiScan's own driver (trial)", "kind": OWN, "version": ""}
DRIVEN = {0x1436, 0x1825}   # the models it has commands for that still have to be tried on a scanner


def _trials_8200i() -> list[Step]:
    """The 8200i: the holder is pushed by hand, a carriage moves inside. From reading to a whole scan."""
    watch = "If the scanner grinds or knocks, or the motor does not stop, switch it off with its button."
    holder = "Put the holder with a colour negative into the scanner, a frame with a picture in place."
    start = "Press Read the state. If Start the scanner is highlighted then, press it; nothing moves."
    quiet = "Press {} and do not touch the holder until it is done."
    return [
        Step("state", "Read the scanner's state", "drive", "Reads a few registers and writes nothing. What a scanner says right after it is switched on is on no recording yet.",
             ("Do not open VueScan.", "Press Read the state."), commands=("stage",)),
        Step("preview", "Scan a preview", "drive", "The first move of the carriage: to its reference, over the frame at 600 dpi and back. It sounds like a preview of VueScan.",
             (holder, start, quiet.format("Scan a preview"), watch), commands=("start8200", "scan8200:600")),
        Step("low", "Scan at 1200 dpi", "drive", "The frame at 1200 dpi, about 15 seconds.",
             (holder, start, quiet.format("Scan at 1200 dpi"), watch), commands=("start8200", "scan8200:1200")),
        Step("cancel", "Scan and stop early", "drive", "The driver ends a scan at 3600 dpi by itself after a quarter of it, and the carriage has to come home. This has to work before anybody may press Stop.",
             (holder, start, quiet.format("Scan and stop early"), watch), commands=("start8200", "scan8200:cancel")),
        Step("plain", "Scan at 3600 dpi", "drive", "The scan OptiScan would make, about half a minute.",
             (holder, start, quiet.format("Scan at 3600 dpi"), "Leave the holder where it is for the next step.", watch), commands=("start8200", "scan8200:3600")),
        Step("infrared", "Scan with infrared", "drive", "The same frame by infrared light, which dust removal needs. It shows how exactly the two scans lie on each other.",
             ("Leave the holder as it was in the scan at 3600 dpi.", start, quiet.format("Scan with infrared"), watch), commands=("start8200", "scan8200:infrared")),
    ]


def _checks_8200i(opens: str, quit_it: str, by_hand: bool) -> list[Step]:
    """What the recordings of the first owner (2026-12-20) do not hold: the states between programs, a program that died
    in a scan and what the next one does about it, the light with no holder."""
    read = ("Do not open VueScan.", "Press Read the state. It only reads.")
    kill = ("When the carriage has been moving for about 10 seconds at 3600 dpi, "
            + ("open the Task Manager (Ctrl+Shift+Esc), choose VueScan and press End task, then press Finish the recording here." if by_hand
               else "press Cmd+Option+Esc, choose VueScan and press Force Quit."))
    out = [
        Step("state", "Read the state after switching on", "drive", "What the scanner says before any program has spoken to it. Nothing is written to it.", read, commands=("stage",)),
        Step("noholder", "Scan with no holder", "record", "The light alone over the whole width. In the first recordings VueScan had cropped this scan to almost nothing.",
             (opens, "Take the holder out of the scanner.", "On the Input tab choose 1200 dpi; on the Filter tab set Infrared clean to None; on the Crop tab set Crop size to Maximum.",
              "Press Scan and wait until it is done.", quit_it, "Set Crop size back the next time you open VueScan."), True),
        Step("killed", "End VueScan in the middle of a scan", "record", "What the scanner does when a program dies while the carriage is away. It is what happens when a program crashes; leave the step out if you would rather not.",
             (opens, "Choose 3600 dpi, put the holder in and press Scan.", kill, "Wait a minute. If the motor still runs then, switch the scanner off, and write so in the note.",
              "Do not open VueScan again before the next steps.")),
        Step("killedstate", "Read the state after that", "drive", "Where the interrupted scan has left the scanner. Nothing is written to it.", read, commands=("stage",)),
        Step("recover", "Open VueScan after that", "record", "How VueScan finds the carriage again and brings it home.",
             ("If the scanner is off, switch it on.", opens, "Wait until it shows the scanner as ready, then scan one frame at 1200 dpi.", quit_it), True),
    ]
    return [s for s in out if not by_hand or s.kind != "drive"]   # our driver cannot reach the scanner under Windows


def trials(m: Model) -> list[Step]:
    """The trials of OptiScan's own driver, from the least to the most that is asked of the scanner. Every command is
    started by the person, and writes only when the scanner reads as it does in the recordings."""
    if not m.loader:
        return _trials_8200i()
    watch = "If the scanner grinds or knocks, or the motor does not stop, switch it off with its button."
    # a start is on record from power-on with no holder, and after a quit, with the holder left at the slot or taken out:
    # not from power-on with a holder in the slot; after an eject the quit comes first
    fresh = "take the holder out, switch the scanner off, wait 30 seconds, switch it on and press Read the state again"
    start = f"Press Read the state. If Start the scanner is highlighted then, press it. If not, {fresh}."
    load = ("Press Take the holder in and push the holder gently into the slot until the scanner pulls it in. If it stands in the slot already, "
            "take it out and push it in again. You have a minute and a half.")
    out = "Press {} and wait until the holder has come out."
    leave = "Leave the holder standing in the slot. Do not switch the scanner off."
    failed = f"If Take the holder in says that the rollers did not take the holder, press it again and push the holder in until it stops. If it stops in another way, write so in the note, and to try again {fresh}."
    wait = "Press {} and wait. Do not touch the holder."
    film = "Put a strip of colour negative film into the holder."
    way = "Bring the holder out"
    ran = "It has gone through on one 135i: tick it if yours has not done it. "
    return [
        Step("state", "Read the scanner's state", "drive", "Reads a few registers and writes nothing: it tells whether the scanner answers our driver at all and where it stands.",
             ("Press Read the state.",), commands=("stage",)),
        Step("moves", "Start, take the holder in, bring it out", "drive", ran + "The three moves around every scan, without a scan: the start-up, the load of the holder and its way out.",
             (start, load, out.format(way), leave, failed, watch), usual=False, commands=("start", "load", "quit")),
        Step("again", "The same three times without switching off", "drive", "The rollers did not take the holder in 4 of 18 tries on one scanner. Now the load can be tried again without switching the scanner off, and that has never run on a real one. If it happens to you, the step is worth twice as much.",
             ("Three rounds, one after another. Do not switch the scanner off between them.", start, load, out.format(way), leave, failed, watch),
             commands=("start", "load", "quit"), rounds=3),
        Step("backin", "Take the holder out and put it back", "drive", "What people do between two films. Our driver did not know the scanner after it and gave up.",
             ("Take the holder out of the slot, wait ten seconds and put it back into the slot, about 10 to 15 mm deep, without pushing it further.", start,
              "Now take the holder out once more and wait ten seconds.", load, out.format(way), leave, failed, watch),
             commands=("start", "load", "quit")),
        Step("slot", "Start with the holder in the slot, and close", "drive", ran + "What OptiScan does when it is opened and closed again without a scan. The holder is not taken in.",
             ("Leave the holder in the slot as the step before left it.", start, out.format(way), watch), usual=False, commands=("start", "quit")),
        Step("ejected", "Scan, eject, and the next strip", "drive", "A scan at 1200 dpi (about a minute) and the eject as the scanner's button does it, then the same again without switching the scanner off. After an eject our driver could not go on before.",
             (film, start, load, wait.format("Scan at 1200 dpi"), out.format("Eject the holder"),
              "Then press Bring the holder out once more: it closes the scanner, and the holder does not move.",
              "Now the same once more, with another strip if you have one, beginning with Read the state.", failed, watch),
             commands=("start", "load", "scan:1200", "eject", "quit"), rounds=2),
        Step("cancel", "Scan and stop early, twice", "drive", "The driver ends a scan at 3600 dpi by itself after a quarter of it, and the scanner brings the holder home (about a minute). The second round is the new part: a start after a stopped scan, without switching off.",
             (film, start, load, wait.format("Scan and stop early"), out.format(way), leave, "Now the same once more, beginning with Read the state.", failed, watch),
             commands=("start", "load", "scan:cancel", "quit"), rounds=2),
        Step("low", "Two strips in a row at 1200 dpi", "drive", ran + "Calibration, one pass over the strip and the way back, twice.",
             (film, start, load, wait.format("Scan at 1200 dpi"), out.format(way), "Now the same once more: Start the scanner, Take the holder in, scan, Bring the holder out.", failed, watch),
             usual=False, commands=("start", "load", "scan:1200", "quit"), rounds=2),
        Step("plain", "Scan at 3600 dpi", "drive", ran + "The full scan as Plustek's program makes it (about three minutes, 1.1 GB on disk).",
             (film, start, load, wait.format("Scan at 3600 dpi"), out.format(way), failed, watch), usual=False, commands=("start", "load", "scan:3600", "quit")),
        Step("infrared", "Scan with infrared", "drive", ran + "The scan with an infrared line after every colour line (about five minutes, 2.3 GB on disk).",
             (film, start, load, wait.format("Scan with infrared"), out.format(way), failed, watch), usual=False, commands=("start", "load", "infrared", "quit")),
        Step("strip", "Make a preview", "drive", ran + "The first of OptiScan's own passes, which Plustek's program does not make: quickly over the whole strip to its far end, a stop there, and the way home. It sounds different from the scans before.",
             (film, start, load, wait.format("Make a preview"), out.format(way), failed, watch), usual=False, commands=("start", "load", "strip:preview", "quit")),
        Step("frames", "Scan two frames", "drive", "How OptiScan scans: a preview to the far end, then frame 5 and frame 2 on the way back, frame 2 a second time forwards (about three minutes). The holder changes direction several times. In the first run the edge of frame 2 was cut off; the plan of the passes was corrected, and this shows whether it is right now.",
             (film, start, load, wait.format("Scan two frames"), out.format(way), failed, watch),
             commands=("start", "load", "strip:frames", "quit")),
        Step("six", "Scan six frames", "drive", "A whole strip as OptiScan scans it: a preview, then the six frames one after another on the way back, with a stop between them (about five minutes, 1.2 GB on disk). Never run on a real 135i.",
             ("Only if the two frames before it went well.", "Put a strip of six frames into the holder if you have one.", start, load, wait.format("Scan six frames"), out.format(way), failed, watch),
             commands=("start", "load", "strip:six", "quit")),
        Step("sweeps", "Scan a frame three times", "drive", "A preview, then frame 5 three times with longer and longer light, back, forth and back, and frame 2 once (about seven minutes, 1 GB on disk). OptiScan joins such scans into one with less noise. Never run on a real 135i.",
             ("Only if the two frames before it went well.", film, start, load, wait.format("Scan a frame three times"), out.format(way), failed, watch),
             commands=("start", "load", "strip:sweeps", "quit")),
        Step("light", "Scan a frame and its infrared", "drive", ran + "A preview, one frame in colour and then the same frame by infrared light alone (about two minutes): the faster way to find dust.",
             ("Only if the two frames went well.", film, start, load, wait.format("Scan a frame and its infrared"), out.format(way), failed, watch), usual=False,
             commands=("start", "load", "strip:infrared", "quit")),
        Step("stopstrip", "Preview and stop early", "drive", ran + "The driver ends a preview by itself after a quarter of it, and the scanner has to bring the holder home. OptiScan's Stop button does the same.",
             ("Only if the preview went well.", film, start, load, wait.format("Preview and stop early"), out.format(way), failed, watch), usual=False,
             commands=("start", "load", "strip:cancel", "quit")),
        Step("stuck", "Only if the holder stays inside", "drive", "Skip this step when the holder has come out. It moves a holder that a stopped command left inside an inch outwards at a time. On one 135i it brought the holder out.",
             ("Do not pull the holder by force.", "Switch the scanner off, wait 30 seconds and switch it on again, with the holder as it is.",
              "Press Read the state. If Move the holder an inch out is highlighted then, press it.",
              "Take the holder if it comes easily. If not, press the button again, up to ten times.",
              "When it is out, switch the scanner off, wait 30 seconds and switch it on.", watch), usual=False, commands=("out",)),
    ]


def checks(m: Model, program: str, by_hand: bool = False) -> list[Step]:
    """The recordings that make sense for a model with the chosen program, in the order they are made. `by_hand`: the
    person opens and closes the program and ends the recording (Windows)."""
    if program == OWN:
        return trials(m)
    quit_it = f"Quit {program} with Cmd+Q. Closing its window is not enough."
    opens = f"Press Start recording. {program} opens by itself; do not open it yourself."
    if by_hand:
        quit_it = f"Close {program}, come back here and press Finish the recording."
        opens = f"Press Start recording and answer Yes when Windows asks. When this page says Recording, open {program}."
    insert = ("Put the holder with the film into the scanner the way you always do." if m.loader or m.medium
              else "Push the holder into the scanner so that a frame with a picture is in place.")
    quick = program == "QuickScan Plus"
    dust_off = ("Open Preference and untick Remove Scratch/ Dust, if it is there." if quick
                else "Switch off infrared, dust removal (iSRD, Infrared clean) and multi-exposure.")
    dust_on = ("Open Preference and tick Remove Scratch/ Dust." if quick
               else "Switch on the infrared dust removal (Infrared clean in VueScan).")
    same = "Leave everything else as in the scan at 3600 dpi."
    near = " If 3600 is not offered, take the nearest and write it in the note." if m.medium else ""
    if m.loader and m.infrared:
        return _checks_135i(m, program, opens, quit_it, insert)
    new = _checks_8200i(opens, quit_it, by_hand) if program == "VueScan" and m is MODELS[0x1825] else []
    out = [
        Step("open", "Open and close the program", "record", "What the program sends before any scan: it wakes the scanner and reads its state.",
             (opens, "Wait until it shows the scanner as ready. Do not preview or scan.", quit_it), usual=m.level != OURS),
        Step("plain", "Scan at 3600 dpi", "record", "The basic scan: warm-up, calibration, motor and colour.",
             (opens, "Choose colour negative, 3600 dpi. Leave the rest as it is." + near, dust_off, insert,
              "Scan" + (" all frames of the strip and wait until the pictures appear." if m.loader else " one frame and save it."), quit_it), True),
    ]
    if m.infrared is not False:
        unsure = " Skip this step if your scanner has no infrared." if m.infrared is None else ""
        out.append(Step("infrared", "Scan with infrared", "record", "Shows how the infrared lamp is switched and read." + unsure,
                        (opens, dust_on, "Scan the same film at 3600 dpi again." + near, quit_it), True))
    out.append(Step("low", "Scan at 1200 dpi", "record", "A second resolution shows which settings change with it.",
                    (opens, dust_off, "Choose 1200 dpi, with everything else as before.", "Scan the same film.", quit_it), True))
    out.append(Step("top", f"Scan at {m.top} dpi", "record", "The highest resolution: the slowest motor and the whole sensor. The recording can be several GB.",
                    (opens, dust_off, f"Choose the highest resolution, {m.top} dpi if it is offered. {same}", "Scan one frame." if not m.loader else "Scan the same film.", quit_it), True,
                    usual=m.level in (NOTHING, PARTLY)))
    if m.medium:
        out.append(Step("medium", "Scan 120 film", "record", "Another holder and a wider part of the sensor than 35 mm film.",
                        (opens, dust_off, "Put in the holder for 120 film and choose its frame size in the program.", "Scan one frame at 1200 dpi.", quit_it,
                         "Write the frame size (6x6, 6x9 and so on) in the note."), True))
        out.append(Step("strip", "Scan a whole 35 mm strip", "record", "How the holder travels from frame to frame.",
                        (opens, dust_off, "Put in the holder for 35 mm strips with a strip of several frames.", "Choose all frames and 1200 dpi, then scan.", quit_it,
                         "Write the number of frames in the note."), True))
    if m.loader:
        out.append(Step("panorama", "Scan a panorama", "record", "One long picture instead of six frames: how far the holder travels in one go.",
                        (opens, dust_off, "Put in the panoramic holder. If you have none, use the usual strip holder.",
                         "Choose the panorama mode in the program. If it has none, quit it and skip this step.", "Scan at 1200 dpi.", quit_it,
                         "Write in the note which holder you used."), True))
    if m.loader or m.medium:
        out.append(Step("slides", "Scan mounted slides", "record", "The holder for slides is found and moved differently.",
                        (opens, dust_off, "Put in the holder with mounted slides and choose positive.", "Scan one slide at 1200 dpi.", quit_it), True, usual=False))
    else:
        out.append(Step("slides", "Scan as positive", "record", "The exposure for slides differs from the one for negatives.",
                        (opens, dust_off, "Choose positive, 1200 dpi. A negative in the holder is fine.", "Scan one frame.", quit_it), True, usual=False))
    if not quick:
        out.append(Step("exposure", "Scan with multi-exposure", "record", "The second, longer exposure shows how far the sensor and lamp can go.",
                        (opens, dust_off, "Switch on multi-exposure (Multi exposure in VueScan).", "Scan one frame at 1200 dpi.", quit_it,
                         "Switch multi-exposure off again the next time you open the program."), True, usual=m.level in (NOTHING, PARTLY)))
    out.append(Step("ladder", "Scan at other resolutions", "record", "Each resolution has its own motor speed and sensor timing.",
                    (opens, dust_off, "Scan the same frame at 600, 1800 and 2400 dpi, one after another. Leave out what is not offered.", quit_it,
                     "Write the resolutions you scanned, in order, in the note."), True, usual=False))
    out.append(Step("empty", "Scan with an empty holder", "record", "The lamp alone: how even the light is and how much the sensor takes.",
                    (opens, dust_off, "Put the holder in without film.", "Scan one frame at 1200 dpi.", quit_it), True, usual=False))
    out.append(Step("cancel", "Cancel a scan", "record", "How the program stops a running scan and brings the scanner home safely.",
                    (opens, "Start a scan at 3600 dpi and press Cancel in the program after about 20 seconds." + near,
                     "Wait until the scanner is quiet.", quit_it), usual=False))
    out.append(Step("buttons", "Press the buttons", "record", "Shows which signal each button on the scanner sends.",
                    (opens, "Press each button on the scanner once, from left to right, 5 seconds apart.",
                     "If a scan starts, let it finish.", quit_it, "Write the names of the buttons, in the order you pressed them, in the note.")))
    return new + [s._replace(usual=False) for s in out] if new else out   # an owner has sent all the others


def _checks_135i(m: Model, program: str, opens: str, quit_it: str, insert: str) -> list[Step]:
    """The 135i: its infrared is what is wanted most, and the tester reads from each recording whether it was on
    (tools/tester/infrared.py), so every scan says whether it has to be."""
    quick = program == "QuickScan Plus"
    if quick:
        ir_off = "Open Preference and make sure that Remove Scratch/ Dust is not ticked."
        ir_on = "Open Preference, tick Remove Scratch/ Dust and close Preference with OK."
        hint = ("Open Preference again and look whether Remove Scratch/ Dust is still ticked; a scan with infrared takes clearly longer than one "
                "without. Some versions of QuickScan Plus never switch infrared on: if it fails a second time, keep the recording and write so "
                "in the note. VueScan does switch it on; its free trial is enough for the test.")
        preview = "Make one preview (prescan) of the strip and do not scan. If your program has no preview, quit it and skip this step."
        one = "Scan the strip."
    else:
        ir_off = "On the Filter tab set Infrared clean to None."
        ir_on = ("On the Input tab set Media to Color negative. On the Filter tab set Infrared clean to Medium. "
                 "If there is no Filter tab, press More at the bottom of the window.")
        hint = ("Infrared clean is on the Filter tab, and VueScan shows it only while Media on the Input tab is a colour film (Color negative), "
                "not B/W negative. Set it to Medium and scan again.")
        preview = "Press Preview once and wait until the picture appears. Do not press Scan."
        one = "Scan one frame."
    told = "When the program has quit, the tester reads the recording and tells you whether infrared was really on."
    out = [
        Step("open", "Open and close the program", "record", "What the program sends before any scan: it wakes the scanner and reads its state.",
             (opens, "Wait until it shows the scanner as ready. Do not preview or scan.", quit_it)),
        Step("plain", "Scan at 3600 dpi", "record", "The basic scan: warm-up, calibration, motor and colour.",
             (opens, "Choose colour negative, 3600 dpi. Leave the rest as it is.", ir_off, insert, one + " Wait until the picture appears.", quit_it),
             True, infrared=False),
        Step("infrared", "Scan with infrared", "record", "Shows how the infrared light is switched and read. This is the recording we need most.",
             (opens, ir_on, "Scan the same film at 3600 dpi again.", quit_it, told), True, infrared=True, hint=hint),
        Step("irpreview", "Preview with infrared", "record", "A preview is a quick scan of its own, and with infrared it is set up differently.",
             (opens, "Leave infrared on, as in the step before.", preview, quit_it), infrared=True, hint=hint),
        Step("low", "Scan at 1200 dpi", "record", "A second resolution shows which settings change with it.",
             (opens, ir_off, "Choose 1200 dpi, with everything else as before.", "Scan the same film.", quit_it), True, infrared=False),
        Step("top", f"Scan at {m.top} dpi", "record", "The highest resolution: the slowest motor and the whole sensor. The recording can be several GB.",
             (opens, ir_off, f"Choose {m.top} dpi. Leave everything else as in the scan at 3600 dpi.", "Scan one frame, or the strip if the program scans only whole strips.", quit_it),
             True, usual=False, infrared=False),
        Step("panorama", "Scan a panorama", "record", "One long picture instead of six frames: how far the holder travels in one go.",
             (opens, ir_off, "Put in the panoramic holder. If you have none, use the usual strip holder.",
              "Choose the panorama mode in the program. If it has none, quit it and skip this step.", "Scan at 1200 dpi.", quit_it,
              "Write in the note which holder you used."), True, infrared=False),
    ]
    if not quick:
        out.append(Step("lock", "Scan with two exposures", "record", "The same frame with the usual and with twice the exposure shows how the scanner sets its exposure time.",
                        (opens, ir_off, "Choose 1200 dpi and press Preview.",
                         "On the Input tab tick Lock exposure. If it is not there, set Options on the Input tab to Professional; if it still is not there, quit VueScan and skip this step.",
                         "Scan one frame.", "Under Lock exposure there is now RGB exposure with a number. Type a number twice as large and scan the same frame again.",
                         quit_it, "Write both numbers in the note. Untick Lock exposure the next time you open VueScan."), True, infrared=False))
    out += [
        Step("bw", "Scan black-and-white film", "record", "Silver in the film stops infrared light, so dust removal fails on it. One scan without and one with infrared show how the scanner sees such film. Skip it if you have no such film.",
             (opens, "Put in a strip of true black-and-white film (not one developed in colour chemistry, such as Ilford XP2).",
              "Scan one frame at 3600 dpi with infrared off, as in the step Scan at 3600 dpi.",
              ("Tick Remove Scratch/ Dust in Preference" if quick else "Keep Media on Color negative, or VueScan hides the infrared; set Infrared clean on the Filter tab to Medium")
              + " and scan the same frame again.", quit_it, "Write the name of the film in the note."), True, usual=False, infrared=True, hint=hint),
        Step("slides", "Scan mounted slides", "record", "The holder for slides is found and moved differently.",
             (opens, ir_off, "Put in the holder with mounted slides and choose positive.", "Scan one slide at 1200 dpi.", quit_it), True, usual=False, infrared=False),
        Step("ladder", "Scan at other resolutions", "record", "Each resolution has its own motor speed and sensor timing.",
             (opens, ir_off, "Scan the same frame at 600, 1800 and 2400 dpi, one after another. Leave out what is not offered.", quit_it,
              "Write the resolutions you scanned, in order, in the note."), True, usual=False, infrared=False),
        Step("empty", "Scan with an empty holder", "record", "The lamp alone: how even the light is and how much the sensor takes.",
             (opens, ir_off, "Put the holder in without film.", "Scan one frame at 1200 dpi.", quit_it), True, usual=False, infrared=False),
        Step("cancel", "Cancel a scan", "record", "How the program stops a running scan and brings the scanner home safely.",
             (opens, "Start a scan at 3600 dpi and press Cancel in the program after about 20 seconds.", "Wait until the scanner is quiet.", quit_it), usual=False),
        Step("buttons", "Press the buttons", "record", "Shows which signal each button on the scanner sends.",
             (opens, "Press each button on the scanner once, from left to right, 5 seconds apart.",
              "If a scan starts, let it finish.", quit_it, "Write the names of the buttons, in the order you pressed them, in the note.")),
    ]
    # What owners have already sent with this program (2026-12-18) is offered unticked, what is still missing is ticked.
    # "open" and "plain" stay ticked: the other scans are told apart by what differs from them in the same sitting.
    wanted = _WANTED_135I["QuickScan Plus" if quick else "VueScan"]
    return [s._replace(usual=s.id in wanted) for s in out]


# The recordings of a 135i still wanted, by program. QuickScan Plus (the vendor's driver): the highest resolution, the
# other resolutions, a cancelled scan, the lamp alone, a preview with infrared and the panorama are on record from
# VueScan only or not at all. VueScan: its two exposures and its preview with infrared are missing.
_WANTED_135I = {"QuickScan Plus": {"open", "plain", "irpreview", "top", "panorama", "ladder", "empty", "cancel"},
                "VueScan": {"open", "plain", "irpreview", "lock"}}


def steps(m: Model, program: str = "the scanning program", chosen: list | None = None, by_hand: bool = False) -> list[Step]:
    """The checklist for a model. `chosen` holds the ids of the checks to make; None stands for the usual ones."""
    if program == OWN:
        return [
            Step("scanner", "Find the scanner", "scanner", "Reads the model from the USB bus. Nothing is sent to the scanner."),
            Step("program", "Choose the scanning program", "program", "The tester listens while a program that already works with your scanner drives it, or tries OptiScan's own driver on it."),
            Step("cycle", "Start the scanner afresh", "cycle", "The driver's start is on record from a scanner that was just switched on.",
                 ("Quit every scanning program.", "Take the film holder out of the scanner.", "Switch the scanner off with its button or unplug its power.",
                  "Wait until this page tells you to switch it on again.")),
            *[s for s in trials(m) if chosen is None or s.id in chosen],
            Step("pack", "Make the file to send", "pack", "Puts the logs of every command and your answers into one file."),
        ]
    return [
        Step("scanner", "Find the scanner", "scanner", "Reads the model from the USB bus. Nothing is sent to the scanner."),
        Step("program", "Choose the scanning program", "program", "The tester listens while a program that already works with your scanner drives it."),
        *([Step("recorder", "Install the recorder", "recorder", "USBPcap is a free, open-source recorder for USB on Windows. The tester needs it to listen.",
                ("Press Open the download page and get the installer, USBPcapSetup, from there.", "Run it and leave its settings as they are.",
                 "Restart Windows, open the tester again and choose your scanner: it goes on from here."))] if by_hand else []),
        Step("checks", "Choose the checks", "checks", "The ticked ones are what we need most for your scanner. Any of them can be skipped later."),
        Step("cycle", "Start the scanner afresh", "cycle", "The first commands after power-on matter most, so the scanner has to start from cold.",
             ("Take the film holder out of the scanner.", "Switch the scanner off with its button or unplug its power.",
              "Wait until this page tells you to switch it on again.")),
        *[s for s in checks(m, program, by_hand) if (s.usual if chosen is None else s.id in chosen)],
        Step("pack", "Make the file to send", "pack", "Puts the recordings and your answers into one file."),
    ]
