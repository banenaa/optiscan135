"""The scanner tester's trials of OptiScan's own driver on an OpticFilm 135i (optiscan/of135i.py) and an OpticFilm 8200i Ai
(optiscan/driver8200i.py): one command at a time, each started by the owner. `Real` opens the scanner over libusb; `Pretend` is a made-up scanner for the tests and the page.
A command writes to the scanner only from the stage it is on record from (STARTS_FROM); its log and reports go
into the folder it is given."""

from __future__ import annotations

import json
import os
import time
from array import array
from pathlib import Path

# command of a trial -> the driver's step it stands for (optiscan/models.py: STEPS)
GATE = {"start": "start", "load": "load", "scan:1200": "scan", "scan:3600": "scan", "scan:cancel": "scan", "infrared": "infrared", "eject": "eject", "quit": "quit", "out": "out",
        "strip:preview": "preview", "strip:frames": "preview", "strip:six": "preview", "strip:sweeps": "preview", "strip:infrared": "preview", "strip:cancel": "preview",
        "start8200": "8200i-start", "scan8200:600": "8200i-scan", "scan8200:1200": "8200i-scan",
        "scan8200:3600": "8200i-scan", "scan8200:cancel": "8200i-scan", "scan8200:infrared": "8200i-infrared"}
OPENS = {"preview": "preview,frames"}   # the lock opened for a command, where it is more than its step (a strip: the pass and the way back)
NAMES = {"stage": "Read the state", "start": "Start the scanner", "load": "Take the holder in", "scan:1200": "Scan at 1200 dpi",
         "scan:3600": "Scan at 3600 dpi", "scan:cancel": "Scan and stop early", "infrared": "Scan with infrared", "eject": "Eject the holder", "quit": "Bring the holder out", "out": "Move the holder an inch out",
         "strip:preview": "Make a preview", "strip:frames": "Scan two frames", "strip:six": "Scan six frames", "strip:sweeps": "Scan a frame three times", "strip:infrared": "Scan a frame and its infrared", "strip:cancel": "Preview and stop early",
         "start8200": "Start the scanner", "scan8200:600": "Scan a preview", "scan8200:1200": "Scan at 1200 dpi",
         "scan8200:3600": "Scan at 3600 dpi", "scan8200:cancel": "Scan and stop early", "scan8200:infrared": "Scan with infrared"}
STAGES = {"cold": "just switched on", "warm": "closed by a program, no holder", "warm, holder": "closed by a program, a holder in the slot",
          "started": "started, waits for the holder", "started, holder in": "started, the holder pushed in but not taken in",
          "started, holder": "started, a holder in the slot", "loaded": "holder inside, ready to scan",
          "after scan": "holder inside, a scan is done", "scan stopped": "holder inside, a scan was stopped", "cold, holder": "just switched on, with a holder in it",
          "started, holder out": "started, waits for the holder to be pushed in again",
          "not taken in": "the rollers did not take the holder. Press Take the holder in and push it in until it stops",
          "ejected": "the holder was ejected. Press Bring the holder out to close, then Start the scanner",
          "brought out": "the holder was moved an inch outwards. Take it if it comes easily, else move it an inch more", "other": "a state no command starts from",
          "not started": "on, not started by our driver yet", "ready": "started, at rest, ready to scan", "moving": "the motor is running",
          "away": "stopped with its carriage away from home. Switch it off, wait 30 seconds, switch it on and press Start the scanner"}
STARTS_FROM = {"start": ("cold", "warm", "warm, holder"), "load": ("started", "started, holder in", "started, holder", "started, holder out", "not taken in"), "scan": ("loaded",),
               "infrared": ("loaded",), "eject": ("loaded", "after scan", "scan stopped"),
               "quit": ("started", "started, holder", "loaded", "after scan", "scan stopped", "ejected", "started, holder out"),
               "out": ("cold, holder", "brought out", "started, holder"), "preview": ("loaded",),
               "8200i-start": ("not started",), "8200i-scan": ("ready",), "8200i-infrared": ("ready",)}
STOPPABLE = ("load", "scan", "infrared", "strip")   # commands the person can end: how each begins
STOP_AT = 0.25           # the part of the pass after which "Scan and stop early" ends it
WHOLE = 16_000_000       # a scan of an 8200i up to this size goes into the file as it is, a larger one by every third pixel
WAIT_FOR_HOLDER = 90.0   # seconds the load waits for the holder to be pushed in
SMALL = 12               # every twelfth line and pixel of a scan goes into the file to send


def fits(command: str, stage: str | None) -> bool:
    return command == "stage" or stage in STARTS_FROM[GATE[command]]


def small(raw: Path, pixels: int, target: Path, first: int = 0, every: int = SMALL, lines_step: int = SMALL) -> dict:
    """A small copy of a scan (16 bits, three values a pixel) without numpy: every `every`-th pixel of every
    `lines_step`-th line from line `first`. Returns its size."""
    line_bytes, count = pixels * 6, 0
    total = raw.stat().st_size // line_bytes
    with raw.open("rb") as source, target.open("wb") as sink:
        for n in range(first, total, lines_step):
            source.seek(n * line_bytes)
            line = array("H", source.read(line_bytes))
            if len(line) != pixels * 3:
                break
            kept = array("H")
            for i in range(0, pixels, every):
                kept.extend(line[3 * i:3 * i + 3])
            sink.write(kept.tobytes())
            count += 1
    return {"file": target.name, "pixels": len(range(0, pixels, every)), "lines": count, "of_lines": total, "every": every, "first": first,
            "lines_step": lines_step}


def small_strip(folder: Path) -> list[dict]:
    """The small copies of a round over a strip (optiscan/strip135i.py), all at 300 dots an inch across: the preview
    with every line it has, the frames and the infrared pass with as many lines an inch."""
    out = []
    for raw in sorted([*folder.glob("preview/pass.raw"), *folder.glob("frames/frame-*.raw")]):
        about = raw.with_suffix(".json")
        if raw.name.endswith("-sensor.raw") or not about.is_file():   # a pass that was cut short
            continue
        said = json.loads(about.read_text())
        name = "small-preview.raw" if raw.parent.name == "preview" else f"small-{raw.name}"
        out.append({**small(raw, said["line_pixels"], folder / name, 0, SMALL, max(1, said.get("dpi", 3600) // 300)), "dpi": said.get("dpi", 3600)})
    (folder / "small.json").write_text(json.dumps(out, indent=1))
    return out


def smalls(folder: Path) -> list[dict]:
    """The small copies of what a scan left in `folder`; the whole scan stays there and is not sent."""
    if (folder / "strip.json").is_file():
        return small_strip(folder)
    try:
        about = json.loads((folder / "pass.json").read_text())
    except (OSError, ValueError):
        return []
    pixels, out = about["line_pixels"], []
    if about.get("window"):   # an 8200i's scan: one frame
        raw = folder / "pass.raw"
        if raw.is_file():
            every = 1 if raw.stat().st_size <= WHOLE else 3
            out.append(small(raw, pixels, folder / "small-colour.raw", 0, every, every))
        (folder / "small.json").write_text(json.dumps(out, indent=1))
        return out
    if (folder / "toggle.raw").is_file():   # an infrared and a colour line in turn
        out.append(small(folder / "toggle.raw", pixels, folder / "small-infrared.raw", 0))
        out.append(small(folder / "toggle.raw", pixels, folder / "small-colour.raw", 1))
    elif (folder / "pass.raw").is_file():
        out.append(small(folder / "pass.raw", pixels, folder / "small-colour.raw"))
    (folder / "small.json").write_text(json.dumps(out, indent=1))
    return out


class Real:
    """The scanner on this computer."""

    def available(self) -> str:
        """"" when the driver can be used here, else why not."""
        try:
            from optiscan import usbio
            usbio.find_backend()
        except Exception as e:
            return f"{type(e).__name__}: {e}"
        return ""

    def _open(self):
        from optiscan import models, usbio
        return usbio.UsbIo.open({**models.MODELS, **models.TRIAL_MODELS})

    def look(self) -> dict:
        """Reads the registers that tell where the scanner stands. Nothing is written."""
        from optiscan import driver8200i, models, of135i
        io = self._open()
        try:
            driver = driver8200i if io.model is models.OF8200I else of135i
            state = driver.read_state(io)
        finally:
            io.close()
        name, why = driver.stage(state)
        return {"stage": name, "why": why, "registers": {k: f"{v:02x}" for k, v in state.items()}}

    def run(self, command: str, out: Path, progress=None, cancelled=None) -> dict:
        """One command. Returns {"result": done | stopped | refused, "text", "after", "seconds", ...}. The driver's own
        lock on writing (optiscan/models.py) is opened for this command's step alone and closed again."""
        from optiscan import load as load_seq, models, of135i
        from optiscan.sequence import Aborted
        io = self._open()
        if (io.model is models.OF8200I) != ("8200" in command):
            io.close()
            return {"result": "refused", "text": f"this command is not for an {io.model.name}", "seconds": 0.0}
        said: list[str] = []
        before, t0 = os.environ.get(models.TRIAL_VARIABLE), time.time()
        os.environ[models.TRIAL_VARIABLE] = OPENS.get(GATE[command], GATE[command])
        try:
            if io.model is models.OF8200I:
                return self._run_8200i(io, command, out, progress, cancelled)
            if command.startswith("strip:"):
                return self._run_strip(io, command.partition(":")[2], out, progress, cancelled)
            run = of135i.Run(io, out, say=said.append)
            run.split = False   # the lines go into the file as they came; two more files of 1 GB would stay on the owner's disk

            def wait(io, seconds, found=None):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    if cancelled and cancelled():
                        raise Aborted("before any write: the wait for the holder was cancelled")
                    got = io.read_interrupt(500)
                    if got == load_seq.INSERT_SIGNAL:
                        return True
                    if got is None and found and found(io):  # a 135i that sends no byte for it
                        return True
                    if got is not None:
                        raise Aborted(f"before any write: the scanner sent the signal {got:02x}, not the one of a holder pushed in")
                return False

            def data(got, total):
                if progress:
                    progress(got / total)
            steps = {"start": run.start, "load": lambda: run.load(WAIT_FOR_HOLDER, wait), "scan:1200": lambda: run.scan(1200, data, cancelled=cancelled),
                     "scan:3600": lambda: run.scan(3600, data, cancelled=cancelled), "scan:cancel": lambda: run.scan(3600, data, cancelled=cancelled, stop_at=STOP_AT),
                     "infrared": lambda: run.scan(3600, data, True, cancelled), "eject": run.eject, "quit": run.quit, "out": run.out_}
            try:
                r = steps[command]()
            except of135i.Refused as e:
                return {"result": "refused", "text": str(e), "seconds": time.time() - t0}
            except of135i.Stopped as e:
                refused = "before any write" in str(e)
                return {"result": "refused" if refused else "stopped", "text": str(e), "after": e.report.get("stage_after"),
                        "seconds": time.time() - t0, "said": said}
            early = r.get("cancelled", "")
            return {"result": "ended" if early and early != "ended on purpose" else "done", "text": early, "after": r.get("stage_after"), "seconds": time.time() - t0, "said": said,
                    **{k: r[k] for k in ("lines", "of_lines", "pass_seconds", "return_seconds", "move_seconds") if k in r}}
        finally:
            if before is None:
                os.environ.pop(models.TRIAL_VARIABLE, None)
            else:
                os.environ[models.TRIAL_VARIABLE] = before
            io.close()

    @staticmethod
    def _run_strip(io, what: str, out: Path, progress, cancelled) -> dict:
        """A round of the editor's own passes on a 135i (optiscan/strip135i.py)."""
        from optiscan import strip135i
        from optiscan.driver import Refused, Stopped
        t0 = time.time()
        try:
            r = strip135i.run(io, what, out, progress, cancelled)
        except (Refused, Stopped) as e:
            sent = isinstance(e, Stopped) or (out / "preview").is_dir()
            return {"result": "stopped" if sent else "refused", "text": str(e), "after": getattr(e, "stage_after", None), "seconds": time.time() - t0}
        early = r["cancelled"]
        lines = {"lines": r["preview_lines"] + r.get("frame_lines", 0), "of_lines": r["preview_lines"] + r.get("of_frame_lines", 0)} if "preview_lines" in r else {}
        return {"result": "ended" if early and early != "ended on purpose" else "done", "text": early, "after": r["stage_after"], "seconds": time.time() - t0, **lines}

    @staticmethod
    def _run_8200i(io, command: str, out: Path, progress, cancelled) -> dict:
        from optiscan import driver8200i, of135i
        run, t0 = driver8200i.Run(io, out), time.time()
        what = command.partition(":")[2]
        try:
            if command == "start8200":
                r = run.start()
            else:
                r = run.scan(int(what) if what.isdigit() else 3600, what == "infrared", progress, cancelled, STOP_AT if what == "cancel" else None)
        except of135i.Refused as e:
            return {"result": "refused", "text": str(e), "seconds": time.time() - t0}
        except of135i.Stopped as e:
            return {"result": "stopped" if e.report["wrote"] else "refused", "text": str(e), "after": e.report["stage_after"], "seconds": time.time() - t0}
        early = r.get("cancelled", "")
        return {"result": "ended" if early and early != "ended on purpose" else "done", "text": early, "after": r["stage_after"], "seconds": time.time() - t0,
                **({k: r[k] for k in ("lines", "of_lines")} if r.get("of_lines") else {})}


class Pretend:
    """A made-up 135i or 8200i that goes from stage to stage as the commands say."""

    AFTER = {"start": "started", "load": "loaded", "scan:1200": "after scan", "scan:3600": "after scan", "scan:cancel": "scan stopped", "infrared": "after scan",
             "strip:preview": "after scan", "strip:frames": "after scan", "strip:six": "after scan", "strip:sweeps": "after scan", "strip:infrared": "after scan", "strip:cancel": "scan stopped",
             "eject": "ejected", "quit": "warm, holder", "out": "brought out", "start8200": "ready"}

    def __init__(self, seconds: float = 0.0, product: int = 0x1436):
        self.stage, self.seconds, self.stops = "not started" if product == 0x1825 else "cold", seconds, set()   # `stops`: commands that stop half-way

    def available(self) -> str:
        return ""

    def look(self) -> dict:
        return {"stage": self.stage, "why": "", "registers": {"101": "e8"}}

    def run(self, command: str, out: Path, progress=None, cancelled=None) -> dict:
        if not fits(command, self.stage):
            return {"result": "refused", "text": f"the scanner is not where `{GATE[command]}` starts from", "seconds": 0.0}
        out.mkdir(parents=True, exist_ok=True)
        (out / f"usb-{time.strftime('%Y%m%d-%H%M%S')}-{GATE[command]}.log").write_text("NOTE pretend\n")
        for i in range(10):
            time.sleep(self.seconds / 10)
            if progress and (command.startswith(("scan", "strip")) or command == "infrared"):
                progress((i + 1) / 10)
        if command in self.stops:
            self.stage = "away" if "8200" in command else "other"
            return {"result": "stopped", "text": "pretend: reg 0x101 = d9, expected f8", "after": self.stage, "seconds": self.seconds}
        (out / f"{GATE[command]}.json").write_text(json.dumps({"step": GATE[command]}))
        if GATE[command] in ("scan", "infrared"):
            lines = 48 if command == "infrared" else 24
            (out / ("toggle.raw" if command == "infrared" else "pass.raw")).write_bytes(bytes(lines * 24 * 6))
            (out / "pass.json").write_text(json.dumps({"line_pixels": 24}))
        if command.startswith("strip"):
            for name, dpi in (("preview/pass", 300), *((("frames/frame-1", 3600),) if command in ("strip:frames", "strip:six", "strip:sweeps", "strip:infrared") else ())):
                (out / name).parent.mkdir(exist_ok=True)
                (out / f"{name}.raw").write_bytes(bytes(24 * 24 * 6))
                (out / f"{name}.json").write_text(json.dumps({"line_pixels": 24, "dpi": dpi}))
            (out / "strip.json").write_text(json.dumps({"round": command.partition(":")[2]}))
        if command.startswith("scan8200"):
            (out / "pass.raw").write_bytes(bytes(24 * 24 * 6))
            (out / "pass.json").write_text(json.dumps({"line_pixels": 24, "window": {}, "dpi": 600}).replace("{}", '{"dpi": 600}'))
        self.stage = self.AFTER.get(command, "ready")
        return {"result": "done", "text": "", "after": self.stage, "seconds": self.seconds}
