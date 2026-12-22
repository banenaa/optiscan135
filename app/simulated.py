"""The scanner played by files: SimulatedDriver (an OpticFilm 135) and SimulatedDriver8200i, with the calls of the real
drivers, for the editor without a scanner (app/server.py --simulate) and for the tests.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from optiscan import editor8200i, frames, framescan, load as load_seq, meter, of8200i, scan as scan_seq, session  # noqa: E402
from optiscan.driver import Busy, Refused, ScanOptions, Stopped  # noqa: E402
from optiscan.picture import infrared, wide  # noqa: E402


class SimulatedDriver:
    """A driver on a stored pass: for demos and tests. `scan` replays
    `pass_raw` through on_data and the events and writes it as the new
    pass.raw, taking about `seconds` for the pass."""

    MODEL = "OpticFilm 135 (simulated)"
    writes_final = True  # at sensor speed 1 it writes the joined files itself (the stored pass is 5184 wide; ultra repeats each pixel), no sensor.raw

    def __init__(self, pass_raw: Path, report=None, seconds: float = 25.0, load_seconds: float = 2.0, preview_raw: Path | None = None):
        self.whole_raw, self.preview_raw = Path(pass_raw), Path(preview_raw) if preview_raw else None  # a pass at 300 dpi replays preview_raw
        self.pass_raw, self.seconds, self.load_seconds = Path(pass_raw), seconds, load_seconds
        self.return_seconds = 0.0  # how long the holder takes back to the home sensor after the last line
        self.pause = min(0.3, seconds / 10)  # the calibration before a pass, the move to a frame, the chip's return between frames
        self._report = report
        self.state = "off"
        self.io = None
        self._lock = threading.Lock()
        self._cancel = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def reset_cancel(self) -> None:
        self._cancel.clear()

    def _emit(self, step: str, event: str, **more) -> None:
        if self._report:
            self._report({"step": step, "event": event, **more})

    def _enter(self, needs: tuple, why: str) -> None:
        if self.io is None:
            raise Refused("not connected", "state")
        if not self._lock.acquire(blocking=False):
            raise Busy("another call is running")
        if self.state not in needs:
            self._lock.release()
            raise Refused(why, "state")

    def connect(self) -> dict:
        self.io = True
        return self.status()

    def close(self) -> None:
        self.io, self.state = None, "off"
        self.strip_open, self.strip_far = False, False  # as Driver.close: a new connection reads the state afresh

    def cancel(self) -> None:
        self._cancel.set()

    def button(self, timeout_ms: int = 200):
        """A press waiting in self.presses (a list of bytes the test or the simulation fills), or None. After the eject
        the holder is pushed in again load_seconds later: the byte 08."""
        presses = getattr(self, "presses", None)
        if presses:
            return presses.pop(0)
        if self.state == "out" and getattr(self, "_out_at", None) is not None and time.monotonic() - self._out_at >= self.load_seconds:
            self._out_at = None
            return load_seq.INSERT_SIGNAL
        return None

    def status(self, brequest: int = 0x04) -> dict:
        if self.io is None:
            raise Refused("not connected", "state")
        return {"usb": {"id": "07b3:1422", "bcdDevice": "0x0000", "model": self.MODEL}, "gpio": 0,
                "regs": {"0x101": 0xD0 if self.state in ("off", "ejected", "out") else 0x48}, "decoded": {}, "simulated_state": self.state}

    def stage(self) -> dict:
        if self.io is None:
            raise Refused("not connected", "state")
        names = {"off": "cold", "started": "started", "loaded": "loaded", "scanned": "after_pass", "out": "ejected"}
        return {"stage": names.get(self.state, "other"), "why": {}}

    def start(self) -> dict:
        self._enter(("off",), "the scanner is not freshly switched on (simulation: switch it off and on, then connect again)")
        try:
            self._emit("start", "begin")
            time.sleep(0.5)
            self.state = "started"
            self._emit("start", "done")
            return {}
        finally:
            self._lock.release()

    def out_move(self) -> dict:
        self._enter(("started",), "the scanner has not just been started")
        try:
            self._emit("out", "begin")
            time.sleep(0.5)
            self._emit("out", "done", moves=1)
            return {"holder": True, "held": False, "moves": 1, "move_seconds": 0.5}
        finally:
            self._lock.release()

    def load(self, wait_seconds: float, after_eject: bool = False, signalled: bool = False) -> dict:
        self._enter(("out",) if after_eject else ("started",), "the scanner is not as the eject leaves it" if after_eject
                    else "the scanner has not just been started, so there is no holder to load")
        try:
            if not signalled:
                self._emit("load", "waiting", seconds=wait_seconds)
                if self._cancel.wait(min(self.load_seconds, wait_seconds)):
                    raise Refused("cancelled before anything was sent", "cancelled")
                if self.load_seconds > wait_seconds:
                    raise Refused("no insert signal came", "no_signal")
            self._out_at = None
            self._emit("load", "begin")
            self.state = "loaded"
            self._emit("load", "done")
            return {}
        finally:
            self._lock.release()

    @staticmethod
    def _wide(data: bytes, average: bool) -> bytes:
        """What a pass at sensor speed 1 gives for lines of the stored 5184 pixels: as they are (the rows averaged), or
        each pixel twice (both rows kept, 10368 across)."""
        if average:
            return data
        return np.repeat(np.frombuffer(data, dtype="<u2").reshape(-1, session.LINE_PIXELS, 3), 2, axis=1).tobytes()

    def scan(self, out: Path, options: ScanOptions = ScanOptions(), on_data=None, average: bool = True) -> dict:
        wide = options.sensor_speed == 1
        if options.sensor_speed not in (1, 2):
            raise Refused("the sensor speed is 1 or 2", "state")
        self._enter(("loaded", "scanned"), "the holder is not loaded: press Connect first")
        try:
            self.pass_raw = self.preview_raw if self.preview_raw and options.dpi == meter.PRESCAN_DPI else self.whole_raw
            out.mkdir(parents=True, exist_ok=True)
            of_lines = self.pass_raw.stat().st_size // session.LINE_BYTES
            total = of_lines * session.LINE_BYTES
            chunk = session.READ_CHUNK
            if wide:  # whole lines, so that a line can be doubled; the count is that of the sensor's: two rows
                chunk = max(1, chunk // session.LINE_BYTES) * session.LINE_BYTES
            slices = -(-total // chunk)
            raw, got, cancelled = out / "pass.raw", 0, False
            self._emit("scan", "begin", total=total * (2 if wide else 1))
            cancelled = self._cancel.wait(self.pause)  # the calibration, as the driver does it before the first line
            with open(self.pass_raw, "rb") as src, open(raw, "wb") as dst:
                while got < total and not cancelled:
                    data = src.read(min(chunk, total - got))
                    final = self._wide(data, average) if wide else data  # the file: as the sensor's rows are joined
                    dst.write(final)
                    dst.flush()  # as the driver: what on_data has delivered is in the file
                    got += len(data)
                    if on_data:
                        on_data(self._wide(data, False) if wide else data)  # the sensor's lines: both rows
                    self._emit("scan", "data", got=got * (2 if wide else 1), total=total * (2 if wide else 1))
                    if self._cancel.wait(self.seconds / slices):
                        cancelled = True
                        break
                if not cancelled and self._cancel.wait(self.return_seconds):  # the holder's way back to the home sensor
                    cancelled = True
            self._calibration_lines(out)
            lines = got // session.LINE_BYTES
            if wide:
                (out / "pass.json").write_text(json.dumps({"line_pixels": session.LINE_PIXELS * (1 if average else 2), "dpi": options.dpi,
                                                           "lines": lines, **({"averaged": True} if average else {})}))
            if cancelled:
                self.state = "scanned"  # the holder came back to the home sensor, as the driver's cancel leaves it
                self._emit("scan", "stopped")
                raise Stopped("cancelled", cancelled=True, raw=raw, lines=lines, of_lines=of_lines, home=True)
            self.state = "scanned"
            self._emit("scan", "done")
            return {"raw": raw, "lines": lines, "of_lines": of_lines, "after": {}}
        finally:
            self._lock.release()

    def scan_frames(self, out: Path, passes: list, after_pass: bool = False, on_data=None, dpi: int = 3600,
                    sensor_speed: int = 2, average: bool = True, stay: bool = False) -> dict:
        """The frames from the stored pass (taken as a whole pass at 3600 dpi; zeros past its end); with `stay` a last
        pass that stays leaves the strip open, as Driver.scan_frames; at 300 dpi
        from the stored preview, every pass from its "at_line"; at 7200 each line of the stored pass twice. At `sensor_speed` 1 as the driver: no on_data, the
        data events count the sensor's bytes (two rows), "develop" before "done", and frame-N.raw is of lines of 5184
        pixels (`average`) or of 10368 (each pixel twice)."""
        wide = sensor_speed == 1
        if sensor_speed not in (1, 2) or (wide and dpi not in (3600, 7200) and not passes[0].get("here")):
            raise Refused("a scan frame by frame at sensor speed 1 is made at 3600 or 7200 dpi", "state")
        if stay and (not wide or self.strip_open):
            raise Refused("a run left open is made at sensor speed 1, with no strip open", "state")
        rows = 2 if wide else 1
        self._enter(("loaded", "scanned"), "the holder is not loaded: press Connect first")
        try:
            out.mkdir(parents=True, exist_ok=True)
            size, chunk = session.LINE_BYTES, session.READ_CHUNK
            if wide or dpi == 7200:
                chunk = max(2, chunk // size // 2 * 2) * size  # whole lines; at 7200 pairs of them
            total = sum(p["lines"] for p in passes) * size * rows
            got, cancelled, paths, whole = 0, False, [], []
            self._emit("scan", "begin", total=total)
            cancelled = self._cancel.wait(self.pause)  # the calibration, as the driver does it before the first pass
            with open(self.whole_raw if dpi >= 3600 or not self.preview_raw else self.preview_raw, "rb") as src:
                def take(nbytes: int) -> bytes:
                    """The next `nbytes` of the pass: at 7200 every line of the stored pass twice."""
                    if dpi != 7200:
                        return src.read(nbytes).ljust(nbytes, b"\0")
                    n = nbytes // size  # even but for the last piece of a pass (chunk below)
                    half = src.read(-(-n // 2) * size).ljust(-(-n // 2) * size, b"\0")
                    return np.repeat(np.frombuffer(half, "u1").reshape(-1, size), 2, axis=0)[:n].tobytes()

                for number, p in enumerate(passes):
                    if not cancelled and number:  # the chip's return after the pass before, then the fast move to this one
                        cancelled = self._cancel.wait(2 * self.pause)
                    if cancelled:
                        break
                    paths.append(out / f"frame-{number + 1}.raw")
                    src.seek({3600: p["first_line"], 7200: p["at_line"] // 2}.get(dpi, p["at_line"]) * size)
                    left = p["lines"] * size
                    back = None
                    if p.get("dpi", dpi) != dpi:  # a crossing at 300 dpi in a run of 3600: the join drops what it gives
                        back = io.BytesIO(bytes(left))
                    elif p.get("reverse"):  # the lines before first_line, the last of them first
                        src.seek((p["first_line"] - p["lines"] if dpi >= 3600 else p["at_line"]) * size)
                        back = io.BytesIO(np.frombuffer(src.read(left).ljust(left, b"\0"), "u1").reshape(-1, size)[::-1].tobytes())
                    with open(paths[-1], "wb") as dst, (open(out / f"frame-{number + 1}-sensor.raw", "wb") if wide else contextlib.nullcontext()) as raw:
                        while left and not cancelled:
                            data = back.read(min(chunk, left)) if back else take(min(chunk, left))
                            dst.write(self._wide(data, average) if wide else data)
                            dst.flush()  # as the driver: what on_data has delivered is in the file
                            if wide:  # and the sensor lines of the pass, as the driver flushes them
                                raw.write(self._wide(data, False))
                                raw.flush()
                            left -= len(data)
                            got += len(data) * rows
                            if on_data and not wide:
                                on_data(number, data)
                            self._emit("scan", "data", got=got, total=total)
                            cancelled = self._cancel.wait(self.seconds * len(data) * rows / total)
                    if not left:
                        whole.append(number + 1)
                    if cancelled:
                        break
                if not cancelled:  # the chip's return after the last pass
                    cancelled = self._cancel.wait(self.pause)
            self._calibration_lines(out)
            if wide and average:  # as the driver: the sensor files are removed once they are averaged
                for sensor in out.glob("frame-*-sensor.raw"):
                    sensor.unlink()
            (out / "passes.json").write_text(json.dumps({"dpi": dpi, "passes": passes, **({"sensor_speed": 1, "averaged": average} if wide else {}),
                                                         # as Driver._note_whole: the passes read to their last line before the stop
                                                         **({"whole": whole, "stopped": True} if cancelled else {})}))
            self.state = "scanned"
            if cancelled:
                self._emit("scan", "stopped")
                raise Stopped("cancelled", cancelled=True, raw=paths[0], lines=got // size, of_lines=total // size, home=True)
            if stay:
                self._wait_at(passes[-1])
            if wide:
                self._emit("scan", "develop")
            self._emit("scan", "done")
            return {"frames": paths, "lines": got // size, "of_lines": total // size, "after": {}}
        finally:
            self._lock.release()

    def _wait_at(self, last: dict) -> None:
        """After a last pass that stays: the strip open where it stopped, as Driver's strip_open, strip_position
        (framescan.FramePasses.position, no further than a whole pass) and strip_far."""
        if not last.get("stay"):
            return
        span = round(last["lines"] * 3600 / last.get("dpi", 3600))
        at = last["first_line"] - span if last.get("reverse") else last["first_line"] + span
        self.state, self.strip_open = "away", True
        self.strip_position = min(session.pass_lines(3600), at)
        self.strip_far = self.strip_position >= session.pass_lines(3600)

    strip_open = False  # the holder waits away from the home sensor: after strip_preview, or strip_frames whose last pass stays
    strip_far = False  # it waits at the far end, where strip_preview left it
    strip_position = None  # where it waits, a line of a whole pass at 3600 dpi (None: framescan.far_end())
    far_position = None  # strip_position after strip_preview (None: framescan.far_end()); a test makes it nearer

    def strip_preview(self, out: Path, after_pass: bool = False, on_data=None) -> dict:
        """As Driver.strip_preview: the stored preview as a pass with both rows of the sensor (the data events count
        the sensor's bytes), pass.raw of 5184 pixels, and the holder stays at the far end; from the far end the
        same pass backward (`on_data` gets the far end first) and the holder is home."""
        options = ScanOptions(scan_seq.HALF, scan_seq.FLAT, 1, meter.PRESCAN_DPI, sensor_speed=1)
        if not self.strip_open:
            r = self.scan(out, options, on_data=on_data, average=True)
            self.state, self.strip_open, self.strip_far, self.strip_position = "away", True, True, self.far_position
            return {**r, "away": True, "position": framescan.far_end()}
        if not self.strip_far:
            raise Refused("the holder is not at the far end: strip_home first", "state")
        self.state, self.strip_open, self.strip_far = "scanned", False, False  # whatever happens, the holder ends at the home sensor
        stored, size = self.preview_raw, session.LINE_BYTES
        if stored:  # the stored preview with its lines turned round, as a backward pass gives them
            out.mkdir(parents=True, exist_ok=True)
            self.preview_raw = out / "backward.tmp"
            np.fromfile(stored, dtype="u1").reshape(-1, size)[::-1].tofile(self.preview_raw)
        try:
            r = self.scan(out, options, on_data=on_data, average=True)
        finally:
            if stored:
                self.preview_raw.unlink(missing_ok=True)
                self.preview_raw = stored
                raw = out / "pass.raw"
                if raw.exists():
                    np.fromfile(raw, dtype="u1").reshape(-1, size)[::-1].tofile(raw)
        return {**r, "away": False, "position": 0}

    def strip_frames(self, out: Path, passes: list, average: bool = True) -> dict:
        if not self.strip_open:
            raise Refused("no strip is open: strip_preview comes first", "state")
        self.state, self.strip_open, self.strip_far = "scanned", False, False  # a stop: the holder ends at the home sensor
        r = self.scan_frames(out, passes, dpi=max(p.get("dpi", 3600) for p in passes), sensor_speed=1, average=average)
        self._wait_at(passes[-1])  # the holder stays where the last pass stopped (framescan.FramePasses.position)
        return r

    def strip_home(self) -> dict:
        if not self.strip_open:
            raise Refused("no strip is open", "state")
        self.status()  # as Driver.strip_home: the state is read before anything is sent
        time.sleep(self.pause)
        self.state, self.strip_open, self.strip_far = "scanned", False, False
        return {"after": {}}

    HOT_COLUMN = (1234, 1)  # the simulated sensor has one hot pixel: column 1234, green

    @classmethod
    def _calibration_lines(cls, out: Path) -> None:
        """dark-lines.bin and white-lines.bin as the driver writes them (128 lines each): made-up numbers of a sensor with a
        slope of light across, the first 32 pixels unlit and one hot column."""
        rng = np.random.default_rng(7)
        dark = rng.normal(600, 40, (128, session.LINE_PIXELS, 3))
        dark[:, cls.HOT_COLUMN[0], cls.HOT_COLUMN[1]] += 250
        white = np.linspace(40000, 48000, session.LINE_PIXELS)[None, :, None] + rng.normal(0, 420, (128, session.LINE_PIXELS, 3))
        white[:, :32] = 20
        for name, a in (("dark", dark), ("white", white)):
            (out / f"{name}-lines.bin").write_bytes(a.clip(0, 65535).astype("<u2").tobytes())

    def quit(self, standby: bool = True) -> dict:
        self._enter(("scanned",), "the scanner is not as a whole scan leaves it: scan first")
        try:
            self._emit("quit", "begin")
            time.sleep(0.5)
            self.state = "ejected" if standby else "out"  # "out": awake, the next holder is loaded (Driver.eject)
            self._out_at = None if standby else time.monotonic()
            self._emit("quit", "done")
            return {"after": {}}
        finally:
            self._lock.release()

    def eject(self) -> dict:
        if self.state == "loaded":  # as the vendor's eject button: right after the load too
            self.state = "scanned"
        return self.quit(standby=False)


class SimulatedDriver8200i:
    """An OpticFilm 8200i on a stored pass of the 135, for demos and tests: each frame is a part of that strip, turned
    across as an 8200i sees a frame (its long side across) and brought to the frame's size at the dpi asked for, on its
    scale (open light at full scale at exposure 1, LEVEL of a 135's sample). Once a frame is scanned the Station tells
    it (`pushed`) and the holder stands at the next one."""

    MODEL = "OpticFilm 8200i Ai (simulated)"
    by_hand = True
    log_dir = None
    LEVEL = 65535 * 1.02 / scan_seq.FLAT[1][1]
    FRAME_LINES = 5100  # lines of the stored 3600 dpi pass a frame takes (36 mm and its gap)

    def __init__(self, pass_raw: Path, report=None, seconds: float = 6.0):
        self.pass_raw, self.seconds, self._report = Path(pass_raw), seconds, report
        self.io, self.state, self.at = None, "off", 0
        self._lock, self._cancel = threading.Lock(), threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def reset_cancel(self) -> None:
        self._cancel.clear()

    def cancel(self) -> None:
        self._cancel.set()

    def connect(self) -> dict:
        self.io = True
        return self.status()

    def close(self) -> None:
        self.io, self.state = None, "off"

    def button(self, timeout_ms: int = 200):
        return None

    def status(self, brequest: int = 0x04) -> dict:
        if self.io is None:
            raise Refused("not connected", "state")
        return {"usb": {"id": "07b3:1825", "model": self.MODEL}, "stage": "ready" if self.state == "started" else "not started",
                "why": "", "registers": {}, "simulated_state": self.state}

    def stage(self) -> dict:
        if self.io is None:
            raise Refused("not connected", "state")
        return {"stage": "ready" if self.state == "started" else "cold", "why": "", "registers": {}}

    def start(self) -> dict:
        with self._lock:
            if self.state != "off":
                raise Refused('the scanner reads as "ready"; this starts from not started', "state")
            time.sleep(min(0.3, self.seconds / 10))
            self.state = "started"
        return {}

    def _strip_frame(self, index: int) -> np.ndarray:
        width = frames.pass_width(self.pass_raw)
        data = np.memmap(self.pass_raw, dtype="<u2", mode="r")
        lines = data.size // (width * 3)
        data = data[: lines * width * 3].reshape(lines, width, 3)
        count = max(1, lines // self.FRAME_LINES)
        first = (index % count) * self.FRAME_LINES
        return np.asarray(data[first: first + min(self.FRAME_LINES, lines)]).transpose(1, 0, 2)  # the long side across

    def pushed(self) -> None:
        self.at += 1

    def frame(self, dpi: int, exposure: float = 1, progress=None, infrared: bool = False) -> dict:
        """As Driver8200i.frame; `infrared`: clear film with a few dark specks where the frame has its darkest places."""
        if dpi != editor8200i.PREVIEW_DPI and dpi not in editor8200i.FRAME_DPIS:
            raise Refused(f"{dpi} dpi: not an 8200i's", "state")
        with self._lock:
            if self.state != "started":
                raise Refused("not started", "state")
            window = editor8200i.d8.WINDOWS[dpi]
            n = window.lines - 2 * editor8200i.rows_apart(dpi)
            source = self._strip_frame(self.at)
            # the strip fills the window of a scan; the preview's window begins earlier and is wider: the edge repeats
            whole, of = editor8200i.d8.WINDOWS[3600], of8200i
            lines = (window.feed - whole.feed) / of.STEPS_PER_INCH * dpi + np.arange(n)
            pixels = (window.first - whole.first) / of.SENSOR_DPI * dpi + np.arange(window.pixels)
            at = lambda x, size, full: np.clip(x / (full / 3600 * dpi) * size, 0, size - 1).astype(int)  # noqa: E731
            rows = at(lines, source.shape[0], whole.lines - 2 * editor8200i.rows_apart(3600))
            cols = at(pixels, source.shape[1], whole.pixels)
            picture = np.ascontiguousarray(source[rows][:, cols])
            seconds = self.seconds * (dpi / 3600) * exposure
            steps = 20
            for i in range(steps):
                if self._cancel.is_set():
                    raise Stopped("cancelled in the pass", cancelled=True, home=True, lines=i * window.lines // steps,
                                  of_lines=window.lines)
                time.sleep(seconds / steps)
                if progress:
                    progress((i + 1) / steps)
            if infrared:
                specks = picture.min(axis=2) < np.percentile(picture.min(axis=2), 0.05)
                ir = np.where(specks, 20000, 62000).astype("<u2")
                return {"frame": np.repeat(ir[..., None], 3, axis=2), "dpi": dpi, "exposure": 1, "infrared": True, "folder": ""}
            black = editor8200i.BLACK
            picture = np.clip((picture * self.LEVEL - black) * exposure + black, 0, 65535).astype("<u2")
            return {"frame": picture, "dpi": dpi, "exposure": exposure, "folder": ""}

    def quit(self, standby: bool = True) -> dict:
        return {}
