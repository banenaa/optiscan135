"""The OpticFilm 135i from the command line: where it stands, by reads alone, and the vendor's steps for it.

A 135i is not writable as a whole (optiscan/models.py). Each step here (start, load, scan, eject, quit) is one of
the vendor's sequences written from an owner's recordings (docs/protocol.md, "The 135i's own sequences"), and is
sent only when

- the step is proven on a 135i or this build was made to try it (models.step_allowed, OPTISCAN_TRIAL);
- the state read just before is one a recording has that step start from (`stage`), with nothing written to find
  it out;
- QuickScan Plus is not running (checked by the caller, optiscan/__main__.py).

Every step is logged transfer by transfer in the format of the usbtrace recordings (optiscan/runlog.py) into the
run's directory, with a .json of what was read before and after and what the step measured: the owner's archive
of a trial is that directory. A step that stops (optiscan/sequence.py: the motor stop is sent when a move or a
pass goes wrong) leaves the same files, with the reason.

On an owner's 135i start, load, scan at 1200 and 3600, eject and quit have run (2026-12-20, journal of that day);
the scan with infrared, `out`, and the passes of optiscan/strip135i.py since (2026-12-21).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import load as load_seq
from . import models, quit as quit_seq, runlog, scan as scan_seq, session, start as start_seq, toggle
from .sequence import BREQUEST, FEEDFSH, LAMP, LOADER, MOTORENB, REG32_135I_KEPT, REG32_135I_NO_HOLDER, STATUS_IDLE, Aborted, Cancelled, same_unit

# What is read to tell the stage. The vendor's program reads the gpio and regs 0x37, 0x101 before its start, and
# regs 0x31, 0x100, 0x101 whenever it is idle; reg 0x32 before every use of the sensors. The others are what the
# sequences wrote last: no recording reads them, so they are written down and not judged.
JUDGED = (0x37, 0x31, 0x32, 0x100, 0x101)
NOTED = (0x01, 0x02, 0x03, 0x09, 0x33)
STANDBY_LOW = {True: 0x77, False: 0x7F}  # reg 0x31 as quit.Quit135i leaves it, with a holder and with none
REG31_AWAKE = 0xF7
REG32_LOADED = (0x05, 0x1D)  # after the load that follows a cold start, and a warm one
REG32_EJECTED = 0x9F  # after the eject that follows a scan
REG32_AFTER_SCAN = quit_seq.REG32_135I_SCAN  # after a first scan of a session, at 3600 and at 1200
EJECT_BYTE = 0x44  # 48 on a third owner's unit, whose third film button sends 28 for the first unit's 04 (buttons)
DPIS = (3600, 1200)
CUT_FROM_DPI = 6  # a scan is stopped no earlier than a sixth of an inch into its pass: 600 lines at 3600 dpi. The
# recorded stops are all far along the strip; a 135 stopped in its first lines, the holder still on the home sensor,
# reads differently afterwards (scan.STATUS_BACK_AT_ONCE), and no recording shows a 135i there.
# the stages each step starts from (`stage`); anywhere else it sends nothing
STARTS_FROM = {"start": ("cold", "warm", "warm, holder"), "load": ("started", "started, holder in", "started, holder", "started, holder out", "not taken in"), "scan": ("loaded",),
               "infrared": ("loaded",), "eject": ("loaded", "after scan", "scan stopped"),
               "quit": ("started", "started, holder", "loaded", "after scan", "scan stopped", "ejected", "started, holder out"),
               "out": ("cold, holder", "brought out", "started, holder"), "preview": ("loaded",)}  # "preview": optiscan/strip135i.py, the scanner tester's
SCANNED = ("after scan", "scan stopped")  # the holder home after a pass


SETTLE_READS, SETTLE_SECONDS = 50, 0.1  # how long the load waits for a holder that is still being pushed


class Refused(Exception):
    """Nothing was sent."""


def read_state(io) -> dict:
    state = {"gpio": io.read_gpio(BREQUEST)}
    state.update({"%03x" % reg: io.read_reg(reg, BREQUEST) for reg in JUDGED + NOTED})
    return state


def stage(state: dict) -> tuple[str, str]:
    """(name, why) from `read_state`. Names: "cold", "warm", "warm, holder" (a start is on record from there:
    start.start_kind_135i), "started" (after a start with no holder: push the holder in and load), "started,
    holder in" (the same start, the holder pushed in since and not taken in: what the load reads after the
    scanner's signal, load.AFTER_START_135I), "cold, holder" (just switched on with a holder in it) and "brought
    out" (an inch out from there): only `out` starts from these two; "started, holder" (after the start-up move: push the holder in and
    load), "loaded", "after scan" (the holder home after a pass), "scan stopped" (home after a pass that was
    ended early: the vendor's program quits from there, nothing else is on record), "not taken in" (a load whose
    rollers did not take the holder: it may be loaded again), "ejected" (after the eject: the quit, then a start) and "other", with the reason nothing starts from
    there."""
    gpio, reg37, reg31, reg32, reg100, reg101 = (state[k] for k in ("gpio", "037", "031", "032", "100", "101"))
    if reg101 & MOTORENB:
        return "other", "the motor is running (reg 0x101 bit 0)"
    asleep = not reg31 & 0x80  # the standby bit low: just switched on, or closed by the program
    # regs 0x37 and 0x31 are judged without the pins that differ from unit to unit (sequence.UNIT_PINS)
    awake = same_unit(0x31, reg31, REG31_AWAKE)
    if state.get("033", 0) & 0x80 and reg101 & ~LAMP == STATUS_IDLE and awake and reg32 in REG32_LOADED:
        # the load writes reg 0x33 = 0e as its last step and the start 8e: an owner's 135i, 2026-12-20
        # four times on 2026-12-21, each a holder the rollers had not taken: it stands where it stood before the load
        return "not taken in", "the rollers did not take the holder: push it in until it stops and load it again"
    if gpio in (0x00, 0x01) and same_unit(0x37, reg37, start_seq.COLD_135I[0x37]) and reg101 == start_seq.COLD_135I[0x101] | LOADER:
        return "cold, holder", "no recording of a 135i starts with a holder in it: take it out, or bring it out"
    if asleep or reg101 & ~LOADER == start_seq.COLD_135I[0x101]:
        try:
            kind = start_seq.start_kind_135i(gpio, reg37, reg101, reg31)
        except ValueError as e:
            return "other", str(e)
        if kind != "cold" and not same_unit(0x31, reg31, STANDBY_LOW[kind == "warm, holder"]):
            return "other", "reg 0x31 = %02x: not as the quit leaves a scanner" % reg31
        return kind, ""
    # after a start the program reads nothing until the holder is pushed in: only regs 0x32 and 0x101 are known
    # bits 3 and 4 of reg 0x32 as a session left them; bit 6 set with no holder at the slot on a third unit (its
    # program polls it), clear on the first
    if reg101 == start_seq.STATUS_NO_HOLDER and reg32 & ~(REG32_135I_KEPT | REG32_135I_NO_HOLDER) == start_seq.PINS_135I[False][1]:
        return "started", ""
    # the holder pushed in before the load was asked for (an owner's scanner, 2026-12-19): the signal waits unread
    pins = same_unit(0x31, reg31, start_seq.PINS_135I[True][0])
    if reg101 == STATUS_IDLE and pins and reg32 & ~REG32_135I_KEPT == start_seq.PINS_135I[True][1] and reg100 == 0xF0:
        return "started, holder in", ""
    if reg101 == STATUS_IDLE | FEEDFSH and reg32 == load_seq.REG32_135I_WARM:
        return "started, holder", ""
    if reg101 == STATUS_IDLE | FEEDFSH and pins and (reg32 | 0x04) & ~REG32_135I_KEPT == start_seq.PINS_135I[True][1]:
        return "brought out", ""
    # the eject of an open session, the holder at the slot or taken out since (reg 0x32 with bit 7 of the scan; an
    # owner's scanner, 2026-12-21)
    if reg101 | LOADER == STATUS_IDLE | FEEDFSH and state.get("033", 0) & 0x80 and (reg32 | 0x04) == REG32_EJECTED:
        return "ejected", ""
    # the same, the holder taken out to be pushed in again (an owner's scanner, 2026-12-21; reg 0x100 = 70)
    if reg101 == STATUS_IDLE & ~LOADER | FEEDFSH and state.get("033", 0) & 0x80 and reg32 | 0x04 == load_seq.REG32_135I_WARM:
        return "started, holder out", ""
    if not awake or reg100 != 0xF0:  # the idle reads of the program with a holder inside
        return "other", "regs 0x31 = %02x and 0x100 = %02x are on no recording of an idle scanner" % (reg31, reg100)
    lamp_off = reg101 & ~LAMP
    if lamp_off == STATUS_IDLE and reg32 in REG32_LOADED:
        return "loaded", ""
    if lamp_off == STATUS_IDLE | FEEDFSH and reg32 == REG32_AFTER_SCAN:
        return "after scan", ""
    if lamp_off == scan_seq.STATUS_BACK_CUT and reg32 == REG32_AFTER_SCAN:
        return "scan stopped", ""
    return "other", "regs 0x32 = %02x and 0x101 = %02x together are on no recording" % (reg32, reg101)


class Run:
    """One step on one scanner: the checks, the log, the files."""

    split = True  # pass.raw and infrared.raw are made of a scan with infrared; the scanner tester keeps the lines as they came

    def __init__(self, io, out: Path, sleep=time.sleep, clock=time.monotonic, say=print, environ=None):
        self.io, self.out, self.sleep, self.clock, self.say, self.environ = io, Path(out), sleep, clock, say, environ

    def _begin(self, step: str, wanted: tuple) -> tuple:
        """The gate and the state check, then the log. Returns (logged io, state, stage)."""
        model = self.io.model
        if not models.step_allowed(model, step, self.environ):
            raise Refused(models.STEP_REFUSED % (model.name, step))
        self.out.mkdir(parents=True, exist_ok=True)
        logged = runlog.Logged(self.io, self.out / time.strftime(f"usb-%Y%m%d-%H%M%S-{step}.log"), self.clock)
        try:
            state = read_state(logged)
        except BaseException:
            logged.close()
            raise
        name, why = stage(state)
        logged.note("stage %s %s" % (name, why))
        if name not in wanted:
            logged.close()
            raise Refused("the scanner is not where `%s` starts from (%s): it reads as \"%s\"%s"
                          % (step, ", ".join(wanted), name, ": " + why if why else ""))
        logged.step = step
        return logged, state, name

    def _end(self, step: str, logged, before: dict, result: dict | None, stopped: Exception | None, status) -> dict:
        try:
            try:
                after = read_state(logged)
            except Exception as e:  # the scanner gone: the files still say what happened
                after = {"error": str(e)}
        finally:
            logged.io.step = None  # the gate closes behind every step, however it ended
            logged.close()
        report = {"model": self.io.model.name, "step": step, "log": logged.path.name, "before": before, "after": after,
                  "stage_after": stage(after)[0] if "error" not in after else None,
                  "stopped": str(stopped) if stopped else None, "status": [list(pair) for pair in status],
                  **{k: v for k, v in (result or {}).items() if isinstance(v, (int, float, str, bool, list, tuple, type(None)))}}
        (self.out / f"{step}.json").write_text(json.dumps(report, indent=1))
        return report

    def _run(self, step: str, wanted: tuple, make, prepare=None) -> dict:
        logged, before, name = self._begin(step, wanted)
        run, result, stopped = None, None, None
        try:
            if prepare:
                prepare(logged, name)
            run = make(logged, name)
            result = run.run()
        except Aborted as e:
            logged.note("stopped: %s" % e)
            if isinstance(e, Cancelled) and getattr(run, "home", False):  # as it was asked to, and the holder is back
                result = {"cancelled": str(e)}
            else:
                stopped = e
        except BaseException as e:  # a USB error, a protocol error, Ctrl-C: the step ends, its files say how, then it goes on up
            logged.note("failed: %r" % e)
            self._end(step, logged, before, result, e, run.status if run else [])
            raise
        report = self._end(step, logged, before, result, stopped, run.status if run else [])
        if stopped:
            raise Stopped(str(stopped), report)
        return {**(result or {}), **report}

    # the steps

    def start(self) -> dict:
        def prepare(io, name):
            io.open_like_vendor()
            self.sleep(start_seq.PAUSE_AFTER_OPEN)

        r = self._run("start", STARTS_FROM["start"],
                      lambda io, name: start_seq.ColdStart135i(io, self.sleep, self.clock), prepare)
        return r

    def out_(self) -> dict:
        """A holder left inside, an inch out (start.BringOut135i): from power-on, then again from where that leaves it."""
        def prepare(io, name):
            if name != "cold, holder":
                io.join()
            else:
                io.open_like_vendor()
                self.sleep(start_seq.PAUSE_AFTER_OPEN)

        return self._run("out", STARTS_FROM["out"], lambda io, name: start_seq.BringOut135i(
            io, self.sleep, self.clock, again=name != "cold, holder"), prepare)

    def load(self, wait_seconds: float, wait=None) -> dict:
        """`wait(io, seconds, found)`: another wait for the insert signal than load.wait_for_insert (one that can be
        cancelled: optiscan/driver135i.py)."""
        wait = wait or (lambda io, seconds, found=None: load_seq.wait_for_insert(io, seconds, self.clock, found=found))

        moved = [False]  # the start made the move home: the load's way in is the long line (load.Load135i)

        def prepare(io, name):
            again = name == "not taken in"
            io.join()
            if again:
                load_seq.LoaderSensor135i(io, self.sleep, self.clock).run()
            warm = name in ("started, holder", "started, holder out")
            at_slot = warm or again
            hint = "; if nothing happens, take it out and push it in again" if at_slot else ""
            self.say(f"push the holder in until it stops{hint} (waiting {wait_seconds:.0f} s for the scanner's signal)")
            # for a unit that sends no byte (load.wait_for_insert): a holder at the slot counts as pushed in where the
            # start left none there, and only one taken out and put back where the start left one
            if not wait(io, wait_seconds, load_seq.HolderPutBack() if at_slot else load_seq.holder_at_slot):
                raise Aborted("before any write: no insert signal came")
            self.sleep(load_seq.PAUSE_AFTER_SIGNAL)
            for _ in range(SETTLE_READS):  # a holder still being moved reads otherwise for a moment (twice, 2026-12-21)
                state = tuple(io.read_reg(reg, BREQUEST) for reg in load_seq.AFTER_START_REGS)
                reason = load_seq.after_start_problem_135i(state, warm=warm, again=again)
                if not reason or not load_seq.being_moved_135i(state):
                    break
                self.sleep(SETTLE_SECONDS)
            if reason:
                raise Aborted("before any write: " + reason)
            moved[0] = state[load_seq.AFTER_START_REGS.index(0x02)] == load_seq.REG02_135I_MOVED_HOME

        return self._run("load", STARTS_FROM["load"], lambda io, name: load_seq.Load135i(
            io, self.sleep, self.clock, warm=name.startswith("started, holder") and name != "started, holder in", moved=moved[0], again=name == "not taken in"), prepare)

    def scan(self, dpi: int = 3600, on_data=None, infrared: bool = False, cancelled=None, stop_at: float | None = None) -> dict:
        """The vendor's scan into pass.raw of the run's directory. `infrared`: its scan with infrared
        (optiscan/toggle.py, 3600 only): the lines as they come into toggle.raw, an infrared and a colour line in
        turn, of which pass.raw and infrared.raw are made afterwards (optiscan/picture/infrared.py).

        `cancelled()` true, or the part `stop_at` of the pass read: the pass is ended as the vendor's program ends one
        (scan.Scan._cancelled_home; three recordings), the chip brings the holder home and the result has
        "cancelled", with the lines read so far in the file. It is asked with every piece of data, so a stop wished
        for during the calibration comes at the start of the pass, CUT_FROM_DPI into it."""
        step = "infrared" if infrared else "scan"
        if infrared and dpi != 3600:
            raise Refused("a 135i's scan with infrared is on record at 3600 dpi only")
        if dpi not in DPIS:
            raise Refused(f"a 135i is scanned at {' or '.join(map(str, DPIS))} dpi: no recording of a first scan has {dpi}")
        if not models.step_allowed(self.io.model, step, self.environ):
            raise Refused(models.STEP_REFUSED % (self.io.model.name, step))
        shape = session.shape(self.io.model, dpi, toggle=infrared)
        total, got, raw = shape.lines * shape.line_bytes, [0], self.out / ("toggle.raw" if infrared else "pass.raw")
        least = dpi // CUT_FROM_DPI * (2 if infrared else 1) * shape.line_bytes
        runs, files = [], []

        def sink(data: bytes) -> None:
            if not files:
                files.append(open(raw, "wb"))  # with the first data: a refused scan leaves no file
            files[0].write(data)
            got[0] += len(data)
            if on_data:
                on_data(got[0], total)
            if got[0] < total and got[0] >= least:
                if cancelled and cancelled():
                    raise Cancelled("ended at the person's wish")
                if stop_at is not None and got[0] >= total * stop_at:
                    raise Cancelled("ended on purpose")

        def make(io, name):
            io.join()
            lamp_on = bool(io.read_reg(0x101, BREQUEST) & LAMP)
            if infrared:
                runs.append(toggle.ToggleScan(io, sink, self.sleep, self.clock, lamp_on=lamp_on))
            else:
                runs.append(scan_seq.Scan(io, sink, self.sleep, self.clock, lamp_on=lamp_on, dpi=dpi))
            return runs[0]

        try:
            r = self._run(step, STARTS_FROM[step], make)
        finally:
            for f in files:
                f.close()
            for run in runs:
                for name, data in {**run.lines, **run.blocks}.items():
                    (self.out / (name.replace(",", "").replace(" ", "-") + ".bin")).write_bytes(data)
                (self.out / "pass.json").write_text(json.dumps({
                    "model": self.io.model.name, "dpi": dpi, "line_pixels": shape.line_pixels,
                    "lines": got[0] // shape.line_bytes // (2 if infrared else 1), "of_lines": shape.lines // (2 if infrared else 1),
                    **({"infrared": "toggle"} if infrared else {})}, indent=1))
        lines = got[0] // shape.line_bytes
        split = None
        if infrared and lines >= 2 and self.split:
            try:  # the scan is on disk in any case: where numpy is missing (the scanner tester) toggle.raw is all
                import numpy as np
                from .picture import infrared as picture

                both = np.memmap(raw, dtype="<u2", mode="r")[: lines // 2 * 2 * shape.line_pixels * 3].reshape(-1, shape.line_pixels, 3)
                split = picture.write_toggle(both, self.out)
                del both
            except Exception as e:
                self.say(f"the lines are in {raw.name}; they were not split into pass.raw and infrared.raw ({type(e).__name__}: {e})")
        return {**r, "raw": str(self.out / "pass.raw") if split or not infrared else str(raw), "lines": lines, "of_lines": shape.lines}

    def eject(self) -> dict:
        return self._run("eject", STARTS_FROM["eject"], lambda io, name: quit_seq.Quit135i(
            io, self.sleep, self.clock, after_scan=name in SCANNED, standby=False, cut=name == "scan stopped"), lambda io, name: io.join())

    def quit(self) -> dict:
        def make(io, name):
            if name in ("ejected", "started, holder out"):
                return quit_seq.Quit135i(io, self.sleep, self.clock, ejected=True, holder=bool(io.read_reg(0x101, BREQUEST) & LOADER))
            return quit_seq.Quit135i(io, self.sleep, self.clock, holder=name != "started", after_scan=name in SCANNED,
                                       cut=name == "scan stopped", at_slot=name == "started, holder")

        return self._run("quit", STARTS_FROM["quit"], make, lambda io, name: io.join())


class Stopped(Exception):
    """A step ended early; `report` is what its .json holds."""

    def __init__(self, reason: str, report: dict):
        super().__init__(reason)
        self.report = report


# ---- the command line -----------------------------------------------------------------------------------------

def infrared_pass(io, out: Path, dpi: int, say=print, sleep=time.sleep, clock=time.monotonic) -> int:
    """`python -m optiscan infrared`: with the holder loaded, the 135's mechanics on a 135i (optiscan/driver135i.py,
    steps `preview` and `frames`): a preview to the far end, whose calibration takes the white lines of the
    infrared light too, then one pass back over the whole holder by that light alone at `dpi` along, and the chip
    brings the holder home. In `out`: preview/, infrared/ (the pass as it came, frame-1.raw), logs/, and
    infrared.raw with infrared.json: one value a pixel, the lines from the home end on, at `dpi` along.
    0 done, 5 stopped, 7 nothing sent. Never run on a scanner."""
    import numpy as np

    from . import frames, framescan
    from .driver import Refused as NotSent, Stopped as Halted
    from .driver135i import Driver135i
    from .picture import infrared as picture

    driver = Driver135i.over(io, sleep=sleep, clock=clock)
    driver._adopt()
    driver.log_dir, driver.infrared_separate = out / "logs", True
    try:
        driver.strip_preview(out / "preview")
        say("preview: done, the holder is at its far end")
        first = driver.strip_position
        lines = (first - framescan.LEAST_FIRST_LINE) // (3600 // dpi)
        whole = {"first_line": first, "lines": lines, "exposure": 1, "here": True, "reverse": True, "infrared": True, "dpi": dpi}
        r = driver.strip_frames(out / "infrared", [whole])
    except NotSent as e:
        say(f"nothing sent: {e}")
        return 7
    except Halted as e:
        say(f"infrared stopped: {e}")
        say(f"the log of the run is in {out / 'logs'}")
        return 5
    width = session.LINE_BYTES // 6  # the lines are kept as the 135's: 5184 pixels (driver135i.widened)
    sent = np.memmap(out / "infrared" / "frame-1.raw", dtype="<u2", mode="r").reshape(-1, width, 3)
    picture.of_pass(sent, frames.shift(dpi), backward=True).tofile(out / picture.FILE)
    (out / "infrared.json").write_text(json.dumps({"dpi": dpi, "lines": int(sent.shape[0]), "line_pixels": width,
                                                   "first_line": first - sent.shape[0] * (3600 // dpi)}, indent=1))
    say(f"infrared: done, {sent.shape[0]} lines at {dpi} dpi" + (", %d lines of %d" % (r["lines"], lines) if r.get("lines") != lines else ""))
    say(f"infrared.raw and the log of the run are in {out}")
    return 0


def _hx(state: dict) -> str:
    return "  ".join(f"{k}={v:02x}" for k, v in state.items() if isinstance(v, int))


def _trail(status) -> str:
    return "reg 0x101: " + "  ".join(f"{v:02x} ({where})" for where, v in status)


def command(io, args, say=print, sleep=time.sleep, clock=time.monotonic) -> int:
    """`python -m optiscan <command>` with a 135i on USB. 0 done, 5 stopped, 7 nothing sent."""
    cmd = args.cmd
    if cmd == "stage":
        state = read_state(io)
        name, why = stage(state)
        say(_hx(state))
        say(f"stage: {name}" + (f" ({why})" if why else ""))
        return 0
    if cmd not in ("start", "load", "scan", "eject", "quit", "out", "session", "infrared"):
        say(f"`{cmd}` is not written for an {io.model.name}: start, load, scan, infrared, eject, quit, out, session and stage are")
        return 7
    out = getattr(args, "out", None) or Path("local/scans") / time.strftime("%Y%m%d-%H%M%S-135i")
    if cmd == "infrared":
        return infrared_pass(io, out, getattr(args, "dpi", 1800), say, sleep, clock)
    run = Run(io, out, sleep, clock, say)
    seen = [0]

    def progress(got: int, total: int) -> None:
        if got * 20 // total != seen[0] * 20 // total:
            say(f"pass: {got * 100 // total} %")
        seen[0] = got

    steps = {
        "start": run.start, "load": lambda: run.load(getattr(args, "wait", 60.0)),
        "scan": lambda: run.scan(getattr(args, "dpi", 3600), progress, bool(getattr(args, "infrared", False))),
        "eject": run.eject, "quit": run.quit, "out": run.out_,
    }
    order = ("start", "load", "scan", "quit") if cmd == "session" else (cmd,)
    if cmd == "scan" and not getattr(args, "keep", False):
        order = ("scan", "quit")
    for step in order:
        try:
            r = steps[step]()
        except Refused as e:
            say(f"nothing sent: {e}")
            return 7
        except Stopped as e:
            say(f"{step} stopped: {e}")
            say(_trail(e.report["status"]))
            say("after:  " + _hx(e.report["after"]))
            say(f"the log of the run is in {out}")
            return 5 if "before any write" not in str(e) else 7
        say(f"{step}: done" + (", move %.3f s" % r["move_seconds"] if r.get("move_seconds") else "")
            + (", %d lines of %d in %.1f s, holder back after %.1f s" % (r["lines"], r["of_lines"], r["pass_seconds"], r["return_seconds"]) if step == "scan" else ""))
        say(_trail(r["status"]))
        say("after:  " + _hx(r["after"]) + f"  (stage: {r['stage_after']})")
    say(f"the log of the run is in {out}")
    return 0
