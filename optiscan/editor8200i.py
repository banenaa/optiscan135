"""The driver the editor calls for an OpticFilm 8200i (07b3:1825): the editor's calls over optiscan/driver8200i.py, and
a frame put together from what a scan of it gives.

The 8200i is not a 135: the holder is pushed by hand to the frame and a carriage moves inside, so there is no load, no
eject, no strip and no run of frames. The editor's Station asks it for two things (`by_hand`): `start` once, then
`frame(out, dpi, ...)` for each frame the holder is pushed to. The preview is a frame at 600 dpi. Every step goes
through driver8200i.Run: its gate (models.step_allowed, the trial steps "8200i-start", "8200i-scan"), its state checks,
its log in the usbtrace format, its stops.

A pass of the 8200i is RGB, 16 bit, (last - first) x dpi / 7200 pixels a line. Its three colour rows of the sensor
read the same place of the film `rows_apart(dpi)` lines apart: red row i is green row i + k, blue row i is green row
i - k (k = 24 x dpi / 7200; on one owner's VueScan passes at 600, 1200 and 3600, issue 15, and another owner's own at
600 to 7200, issue 16). `aligned` lays them over each other; the frame then has 2 k lines fewer than the pass.
`as_pass` turns the frame into what the editor reads as a 135's pass (lines along the frame's long side, 3600 dpi
across in 5184 pixels).

Written 2026-12-20 at the author's word; never run with a scanner. docs/plan.md, 5.3.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

import numpy as np

from . import driver8200i as d8, frames, models, of8200i as m
from .driver import Driver, Refused, Stopped
from .of135i import Refused as RunRefused, Stopped as RunStopped

PREVIEW_DPI = 600
FRAME_DPIS = (1200, 3600, 7200)
EXPOSURES = m.EXPOSURES
# the driver's stages as the editor names them: "ready" is a scanner the next frame can be scanned from
STAGES = {"not started": "cold", "ready": "ready", "away": "away", "moving": "moving"}
AWAY = "The carriage is not at home. Switch the scanner off for 30 s, on, then Connect."


def rows_apart(dpi: int) -> int:
    """Lines of a pass between two colour rows of the sensor that read the same place of the film."""
    return 24 * dpi // m.SENSOR_DPI


def aligned(data: np.ndarray, dpi: int) -> np.ndarray:
    """The pass (lines, pixels, 3) with its colour rows laid over each other: (lines - 2 k, pixels, 3)."""
    k = rows_apart(dpi)
    n = data.shape[0] - 2 * k
    if n <= 0:
        return np.zeros((0, *data.shape[1:]), dtype=data.dtype)
    out = np.empty((n, *data.shape[1:]), dtype=data.dtype)
    out[..., 0] = data[:n, :, 0]
    out[..., 1] = data[k: k + n, :, 1]
    out[..., 2] = data[2 * k: 2 * k + n, :, 2]
    return out


HOLDER = 620  # what a 135 reads through its holder (frames.THRESHOLD): the pass around an 8200i's frame


def as_pass(frame: np.ndarray, dpi: int) -> tuple[np.ndarray, list]:
    """An aligned frame (lines, pixels, 3) as the editor reads a 135's pass: (the block of lines, the frame's window in
    it as [first line, line after the last, first pixel, pixel after the last]).

    The editor takes a 135's lines along the strip (the frame's long side) and its pixels across at 3600 dpi, 5184 of
    them (10368, 7200 across, in a pass at 7200), with the film between frames.ACROSS. On an 8200i the carriage moves
    along the frame's short side and a scan has the same dpi both ways. So the frame is turned (its pixels become the
    lines), its pixels across repeated up to 3600 dpi below that, and laid in the middle of the 135's film; around it
    the level of the 135's holder. The editor then reads colour c of line x at line x + frames.shift(dpi)[c] (the
    135's rows lag behind each other): each colour is laid that much later here, the lines a colour has none for
    repeating its edge."""
    turned = frame.transpose(1, 0, 2)
    if dpi < frames.DPI:
        turned = np.repeat(turned, frames.DPI // dpi, axis=1)
    k = 2 if dpi > frames.DPI else 1
    width, middle = frames.WIDTH * k, k * (frames.ACROSS[0] + frames.ACROSS[1]) // 2
    lines, pixels = turned.shape[:2]
    if pixels > width:
        cut = (pixels - width) // 2
        turned, pixels = turned[:, cut: cut + width], width
    first = min(max(0, middle - pixels // 2), width - pixels)
    lag = frames.shift(dpi)
    out = np.full((lines + max(lag), width, 3), HOLDER, dtype=frame.dtype)
    across = slice(first, first + pixels)
    for c, s in enumerate(lag):
        out[:s, across, c] = turned[0, :, c]
        out[s: s + lines, across, c] = turned[:, :, c]
        out[s + lines:, across, c] = turned[-1, :, c]
    return out, [0, lines, first, first + pixels]


def read_pass(path: Path, pixels: int) -> np.ndarray:
    data = np.fromfile(path, dtype="<u2")
    lines = data.size // (pixels * 3)
    return data[: lines * pixels * 3].reshape(lines, pixels, 3)


class Driver8200i(Driver):
    """The editor's driver for an 8200i; Driver.connect makes a Driver into one when an 8200i answers."""

    by_hand = True               # the holder is pushed by hand: the Station asks for frames, not strips
    log_dir: Path | None = None  # the application sets it; every step's folder (log, reports, the pass) lies there
    environ = None               # for driver8200i.Run: None reads os.environ (OPTISCAN_TRIAL of a trial build)

    def _adopt(self) -> None:
        """After Driver.connect made this a Driver8200i."""

    def _enter(self, write: bool) -> None:  # the gate is per step, in driver8200i.Run
        if self.io is None:
            raise Refused("not connected", "state")
        if not self._lock.acquire(blocking=False):
            from .driver import Busy
            raise Busy("another call is running")

    def _folder(self, what: str) -> Path:
        base = Path(self.log_dir) if self.log_dir else Path(tempfile.gettempdir()) / "optiscan-8200i"
        out, n = base / f"{time.strftime('%Y%m%d-%H%M%S')}-{what}", 1
        while out.exists():
            n += 1
            out = base / f"{time.strftime('%Y%m%d-%H%M%S')}-{what}-{n}"
        return out

    def _run(self, what: str, do):
        """One step of driver8200i.Run, its refusals and stops as the editor's."""
        self._enter(True)
        try:
            run = d8.Run(self.io, self._folder(what), self._sleep, self._clock, self.environ)
            try:
                return run, do(run)
            except RunRefused as e:
                kind = "model" if "has not run on one yet" in str(e) else "state"
                raise Refused(str(e), kind) from e
            except RunStopped as e:
                report = e.args[1] if len(e.args) > 1 and isinstance(e.args[1], dict) else {}
                after = report.get("after") if isinstance(report.get("after"), dict) else None
                home = bool(after) and "error" not in after and d8.stage(after)[0] == "ready"
                raise Stopped(str(e.args[0]) if e.args else str(e), after=after, home=home,
                              lines=report.get("lines"), of_lines=report.get("of_lines")) from e
        finally:
            self._lock.release()

    # what the Station reads

    def status(self, brequest: int = 0x04) -> dict:
        self._enter(False)
        try:
            state = d8.read_state(self.io)
        finally:
            self._lock.release()
        name, why = d8.stage(state)
        model = self._model()
        return {"usb": {"id": "07b3:%04x" % model.product_id, "model": model.name}, "stage": name, "why": why,
                "registers": {k: "%02x" % v for k, v in state.items()}}

    def stage(self) -> dict:
        s = self.status()
        return {"stage": STAGES.get(s["stage"], s["stage"]), "why": s["why"], "registers": s["registers"]}

    # the calls

    def start(self) -> dict:
        return self._run("start", lambda run: run.start())[1]

    def frame(self, dpi: int, exposure: int = 1, progress=None) -> dict:
        """The frame in the window at `dpi` (PREVIEW_DPI or one of FRAME_DPIS), its colour rows laid over each other.
        Returns {"frame": array (lines, pixels, 3) uint16, "dpi", "exposure", "folder": where the step's files are}.
        `progress(part)` as the lines come; Driver.cancel() ends the pass the way the recorded cancel does."""
        if dpi != PREVIEW_DPI and dpi not in FRAME_DPIS:
            raise Refused(f"{dpi} dpi: an 8200i scans at {', '.join(map(str, (PREVIEW_DPI, *FRAME_DPIS)))}", "state")
        if exposure not in EXPOSURES:
            raise Refused(f"exposure {exposure}: an 8200i scans at {', '.join(map(str, EXPOSURES))}", "state")
        run, report = self._run("preview" if dpi == PREVIEW_DPI else f"{dpi}dpi",
                                lambda run: run.scan(dpi, progress=progress, cancelled=lambda: self.cancelled, exposure=exposure))
        if report.get("cancelled"):
            raise Stopped(report["cancelled"], after=report.get("after"), cancelled=True, home=True,
                          lines=report.get("lines"), of_lines=report.get("of_lines"))
        window = d8.WINDOWS[dpi]
        data = read_pass(run.out / "pass.raw", window.pixels)
        (run.out / "pass.raw").unlink(missing_ok=True)  # the frame goes where the Station puts it; the log and reports stay
        return {"frame": aligned(data, dpi), "dpi": dpi, "exposure": exposure, "folder": str(run.out)}

    # nothing of the 135's mechanics

    def _not_here(self, *args, **kwargs):
        raise Refused("an OpticFilm 8200i has no load, eject or strip: the holder is pushed by hand", "state")

    load = out_move = scan = scan_frames = strip_preview = strip_frames = strip_home = eject = _not_here

    def quit(self, standby: bool = True) -> dict:
        return {}

    @property
    def strip_open(self) -> bool:
        return False


def known_models() -> dict:
    """The models the editor opens: the 135, the 135i and the 8200i (whose every write is a trial step)."""
    return {**models.MODELS, **models.TRIAL_MODELS}
