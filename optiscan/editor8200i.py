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

from . import driver8200i as d8, frames, meter, models, of8200i as m
from .driver import Driver, Refused, Stopped
from .of135i import Refused as RunRefused, Stopped as RunStopped

PREVIEW_DPI = 600
FRAME_DPIS = (1200, 3600, 7200)
# the driver's stages as the editor names them: "ready" is a scanner the next frame can be scanned from
STAGES = {"not started": "cold", "ready": "ready", "away": "away", "moving": "moving"}
AWAY = "The carriage is not at home. Switch the scanner off for 30 s, on, then Connect."
# A scanner that reads as started before this driver started it was started by another program, or by an earlier run of
# this one: what that left in it is not known (SilverFast leaves the lamp on, 0x101 = ec; issue 16), so nothing is
# scanned until it was switched off and on. Our own start leaves 0x101 = d8.
STARTED_ELSEWHERE = ("The scanner was started by another program (or before this one was opened). "
                     "Switch it off for 30 s, on, then Connect.")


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
BAR = 128  # lines of holder before and after a frame, as the bars between a 135's frames: what reads a frame and the
           # lines around it (the dust mask from infrared: picture.infrared.window_mask) finds the film's edge there


def _lay(turned: np.ndarray, dpi: int, lag) -> tuple[np.ndarray, list]:
    """`turned` (lines along the frame's long side, pixels across at dpi; with or without colours) in the 135's width,
    each colour `lag[c]` lines later (see as_pass)."""
    if dpi < frames.DPI:
        turned = np.repeat(turned, frames.DPI // dpi, axis=1)
    k = 2 if dpi > frames.DPI else 1
    width, middle = frames.WIDTH * k, k * (frames.ACROSS[0] + frames.ACROSS[1]) // 2
    lines, pixels = turned.shape[:2]
    if pixels > width:
        cut = (pixels - width) // 2
        turned, pixels = turned[:, cut: cut + width], width
    first = min(max(0, middle - pixels // 2), width - pixels)
    flat = turned.ndim == 2
    planes = turned[..., None] if flat else turned
    out = np.full((BAR + lines + max(frames.shift(dpi)) + BAR, width, planes.shape[2]), HOLDER, dtype=turned.dtype)
    across = slice(first, first + pixels)
    for c in range(planes.shape[2]):
        s = BAR + lag[c]
        out[s: s + lines, across, c] = planes[:, :, c]
    return (out[..., 0] if flat else out), [BAR, BAR + lines, first, first + pixels]


def as_pass(frame: np.ndarray, dpi: int) -> tuple[np.ndarray, list]:
    """An aligned frame (lines, pixels, 3) as the editor reads a 135's pass: (the block of lines, the frame's window in
    it as [first line, line after the last, first pixel, pixel after the last]).

    The editor takes a 135's lines along the strip (the frame's long side) and its pixels across at 3600 dpi, 5184 of
    them (10368, 7200 across, in a pass at 7200), with the film between frames.ACROSS. On an 8200i the carriage moves
    along the frame's short side and a scan has the same dpi both ways. So the frame is turned (its pixels become the
    lines), its pixels across repeated up to 3600 dpi below that, and laid in the middle of the 135's film; around it
    the level of the 135's holder. The editor then reads colour c of line x at line x + frames.shift(dpi)[c] (the
    135's rows lag behind each other): each colour is laid that much later here. BAR lines of holder come before and
    after the frame, as the bars between a 135's frames."""
    return _lay(frame.transpose(1, 0, 2), dpi, frames.shift(dpi))


# The infrared pass of a frame has this resolution whatever the frame's: 14 s against 28 at 3600 and 88 at 7200, and dust is
# all it is for. A speck is paler in it, so the Dust tab reads it with levels of its own (picture.infrared.LOW_LEVELS;
# docs/protocol.md, "Infrared at a lower resolution").
INFRARED_DPI = 1200


def _finer(plane: np.ndarray, per: int, shape, moved=(0, 0)) -> np.ndarray:
    """`plane` made `per` times finer, linear between the centres of its pixels: [y, x] of the result (`shape`) is the
    place [y + moved[0], x + moved[1]] of the finer grid. The edge repeats."""
    def at(n, size, shift):
        v = np.clip((np.arange(n) + shift + 0.5) / per - 0.5, 0, size - 1)
        low = np.minimum(v.astype(int), max(0, size - 2))
        return low, np.minimum(low + 1, size - 1), (v - low).astype(np.float32)

    (y0, y1, fy), (x0, x1, fx) = at(shape[0], plane.shape[0], moved[0]), at(shape[1], plane.shape[1], moved[1])
    across = plane[:, x0] * (1 - fx) + plane[:, x1] * fx
    out = np.empty(shape, np.float32)
    for a in range(0, shape[0], 512):
        r = slice(a, a + 512)
        out[r] = across[y0[r]] * (1 - fy[r, None]) + across[y1[r]] * fy[r, None]
    return out


def infrared_layer(infra: np.ndarray, colour: np.ndarray, per: int = 1) -> tuple[np.ndarray, tuple]:
    """The infrared pass of a frame (aligned, lines x pixels x 3) as one value a pixel on the colour pass of the same
    frame (aligned), which is `per` times finer: the mean of its three rows, moved by the shift picture.infrared.aligned
    finds between the dark places of both (the median of its blocks; on banenaa's VueScan pass at 3600 the infrared lay
    1 to 2 lines early and 0 to 1 pixel across, issue 15; AlLaguna's own pass 1 line and 2 pixels, issue 16). The shift
    is looked for on every second pixel of a frame at 7200. Returns (layer uint16, (lines, pixels) moved)."""
    from .picture import infrared

    ir = infra.astype(np.float32).mean(axis=2)
    k = 2 if per > frames.DPI // INFRARED_DPI else 1
    seen = colour[::k, ::k]
    _, found = infrared.aligned(_finer(ir, per // k, seen.shape[:2]), seen.astype(np.float32), reach=(12, 6))
    dy, dx = (int(v) * k for v in np.median(found, axis=0)) if len(found) else (0, 0)
    layer = _finer(ir, per, colour.shape[:2], (dy, dx))
    return np.clip(np.rint(layer), 0, 65535).astype("<u2"), (dy, dx)


def as_infrared(layer: np.ndarray, dpi: int) -> np.ndarray:
    """The infrared layer of a frame laid as as_pass lays its colours, on the lines of the picture (picture.infrared,
    "The stored format": line y is the place the colour picture has on line y, that is no lag)."""
    return _lay(layer.T, dpi, (0,))[0]


# ---- the exposure ----
# The shading table brings open light to 1.02 of full scale at exposure 1 and is left so for a longer one, as VueScan
# leaves it: a sample grows with the exposure, and the scale of the file ends before the converter's (1.07 times open
# light) and before the pixel's well as measured on a 135 (meter.WELL). So the longest exposure of a colour is the one that
# keeps the thinnest place of the picture under meter.HEADROOM of full scale.
# Checked on banenaa's recorded passes of one frame (issue 15): the preview at 600 gives the thinnest place of the pass at
# 1200 within 1 %, and the pass at exposure 2 is 2.0 to 2.05 times the one at 1 (docs/protocol.md, "Exposure by the frame").
FULL = 65535
BLACK = 400        # the level that does not grow with the exposure: 2 x (exposure 1) - (exposure 2) in the densest places
RAN_FULL = 0.98    # of full scale: a colour whose thinnest place is there has run full
MOST_FULL = 0.0005  # or with more than this share of its samples at the top


def at_one(frame: np.ndarray, exposure) -> np.ndarray:
    """A frame scanned at `exposure` on the scale of exposure 1, so that the frames of a film stay on one scale (the
    editor takes the film's base from all of them together)."""
    if exposure == 1:
        return frame
    k = m.line_period(exposure) / m.LINE_PERIOD
    out = np.empty(frame.shape, dtype="<u2")
    for a in range(0, len(frame), 512):
        out[a: a + 512] = np.clip(np.rint((frame[a: a + 512].astype(np.float32) - BLACK) / k + BLACK), 0, FULL)
    return out


def advise(frame: np.ndarray, dpi: int, exposure=1) -> dict:
    """The exposures the film of a frame can take, from a pass of it at `exposure` (the preview, or the first pass of a
    scan): {"limits": the longest of each colour, "advised": the longest all three can take, "sweep": the passes of
    OptiScan, as meter.frame_plan: the advised one, then one at the limit of each colour that can take at least
    meter.APART times the pass before}. The thinnest place is meter.measure's of a picture: clear film between two
    frames in the window is left out."""
    step = max(1, dpi // PREVIEW_DPI)
    small = np.ascontiguousarray(frame[::step, ::step])
    if dpi == PREVIEW_DPI:  # the preview's window is wider than a frame's
        w, p = d8.WINDOWS[FRAME_DPIS[0]], d8.WINDOWS[dpi]
        first, left = (w.feed - p.feed) * dpi // m.STEPS_PER_INCH, (w.first - p.first) * dpi // m.SENSOR_DPI
        small = small[first: first + w.lines * dpi // w.dpi, left: left + w.pixels * dpi // w.dpi]
    block, window = as_pass(small, PREVIEW_DPI)
    found = meter.measure(memoryview(np.ascontiguousarray(block).tobytes()).cast("H"), PREVIEW_DPI, windows=[tuple(window)])
    limits = []
    for peak in found["frames"][0]["picture_peak"]:
        light = max(1.0, (peak - BLACK) / (m.line_period(exposure) / m.LINE_PERIOD))  # of exposure 1
        longest = (meter.HEADROOM * FULL - BLACK) / light
        limits.append(min(m.LONGEST, max(1, int(longest * 10 + 1e-9) / 10)))
    sweep = [min(limits)]
    for e in sorted(set(limits)):
        if e >= meter.APART * sweep[-1]:
            sweep.append(e)
    whole = lambda e: int(e) if e == int(e) else e  # noqa: E731
    return {"limits": [whole(e) for e in limits], "advised": whole(sweep[0]), "sweep": [whole(e) for e in sweep]}


def fits(advice: dict, exposure, dpi: int) -> bool:
    """Whether `exposure`, advised by an earlier pass, is right for the frame `advice` was made of: it is not when the
    holder was pushed on after the preview."""
    longest = min(advice["advised"], m.longest_exposure(dpi))
    return exposure <= 1.08 * longest and longest < meter.APART * exposure


def stands(preview: np.ndarray, frame: np.ndarray, dpi: int) -> bool:
    """Whether the holder stands where it stood for `preview` (a frame at PREVIEW_DPI), told by a colour pass of the frame
    at `dpi`: then the infrared pass made after the preview is of the same film. Both are brought to 300 dpi, high-passed
    in the log and compared at the place the windows give and up to 4 pixels (0.34 mm) around it: the best must be there or
    next to it, and the place itself nearly as good. On the recorded passes of a holder left alone it is 0.94 to 0.95, one pixel (85 um) aside 0.8
    or less (docs/protocol.md, "Infrared after the preview"). A move of less than half a pixel infrared_layer finds."""
    from .picture.infrared import _box

    def small(picture, at):
        k = at // 300
        h, w = picture.shape[0] // k, picture.shape[1] // k
        x = np.log(picture[: h * k, : w * k, 1].reshape(h, k, w, k).mean((1, 3), dtype=np.float32) + 50)
        return x - _box(_box(x, 15, 0), 15, 1)

    a, b = small(preview, PREVIEW_DPI), small(frame, dpi)
    w, p = d8.WINDOWS[FRAME_DPIS[0]], d8.WINDOWS[PREVIEW_DPI]
    top, left = round((w.feed - p.feed) * 300 / m.STEPS_PER_INCH), round((w.first - p.first) * 300 / m.SENSOR_DPI)
    edge = min(b.shape) // 10  # the rim of the window does not move with the film
    b = b[edge:-edge, edge:-edge]
    b = b - b.mean()
    alike = {}
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            y, x = top + edge + dy, left + edge + dx
            c = a[y: y + b.shape[0], x: x + b.shape[1]]
            if c.shape == b.shape:
                c = c - c.mean()
                alike[dy, dx] = float((b * c).sum() / max(1e-9, float(np.sqrt((b * b).sum() * (c * c).sum()))))
    best = max(alike, key=alike.get)
    return max(map(abs, best)) <= 1 and alike[0, 0] > max(0.6, 0.9 * alike[best])


def fill_of(passes: list, exposures: list) -> dict:
    """How full the scale was, each colour in the longest of the frame's passes in which it did not run full; in the form
    of picture/fill.py with "each" (app/scanner.py own_fills)."""
    from .picture import fill

    best = [None, None, None]
    for e, frame in sorted(zip(exposures, passes), key=lambda p: p[0]):
        h, w = frame.shape[:2]
        step = max(1, h // 400)
        s = frame[h // 25: h - h // 25: step, w // 25: w - w // 25: step].reshape(-1, 3)
        levels = np.percentile(s, [fill.PEAK, fill.TYPICAL, fill.FLOOR], axis=0)
        clipped = (s >= fill.TOP).mean(axis=0)
        for c in range(3):
            if best[c] is None or (levels[0][c] < RAN_FULL * FULL and clipped[c] <= MOST_FULL):
                best[c] = (e, levels[:, c], clipped[c], (s[:, c] == 0).mean())
    out = fill.describe([b[1][0] for b in best], [b[1][1] for b in best], [b[2] for b in best], None, "level",
                        floor=[b[1][2] for b in best], zero=[b[3] for b in best])
    return {**out, "exposure": min(exposures), "each": [b[0] for b in best], "note": "sample level / 65535, each colour in its own pass"}


def read_pass(path: Path, pixels: int) -> np.ndarray:
    data = np.fromfile(path, dtype="<u2")
    lines = data.size // (pixels * 3)
    return data[: lines * pixels * 3].reshape(lines, pixels, 3)


class Driver8200i(Driver):
    """The editor's driver for an 8200i; Driver.connect makes a Driver into one when an 8200i answers."""

    by_hand = True               # the holder is pushed by hand: the Station asks for frames, not strips
    log_dir: Path | None = None  # the application sets it; every step's folder (log, reports, the pass) lies there
    environ = None               # for driver8200i.Run: None reads os.environ (OPTISCAN_TRIAL of a trial build)

    started_here = False  # this driver started the scanner since it was opened (Driver8200i.start)

    def _adopt(self) -> None:
        """After Driver.connect made this a Driver8200i."""
        self.started_here = False

    def close(self) -> None:
        self.started_here = False  # opened again, the scanner may have been switched off and on, or taken by another
        super().close()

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
        report = self._run("start", lambda run: run.start())[1]
        self.started_here = True
        return report

    def frame(self, dpi: int, exposure: float = 1, progress=None, infrared: bool = False) -> dict:
        """The frame in the window at `dpi` (PREVIEW_DPI or one of FRAME_DPIS), its colour rows laid over each other.
        Returns {"frame": array (lines, pixels, 3) uint16, "dpi", "exposure", "folder": where the step's files are}.
        `progress(part)` as the lines come; Driver.cancel() ends the pass the way the recorded cancel does.
        `infrared`: the infrared pass of the same window instead (exposure 1; the holder must not have moved)."""
        if dpi != PREVIEW_DPI and dpi not in FRAME_DPIS:
            raise Refused(f"{dpi} dpi: an 8200i scans at {', '.join(map(str, (PREVIEW_DPI, *FRAME_DPIS)))}", "state")
        if not m.exposure_allowed(exposure, dpi):
            raise Refused(f"exposure {exposure}: an 8200i scans from 1 to {m.longest_exposure(dpi)} at {dpi} dpi", "state")
        if not self.started_here:
            raise Refused(STARTED_ELSEWHERE, "state")
        what = "preview" if dpi == PREVIEW_DPI else f"{dpi}dpi" + ("-infrared" if infrared else "")
        run, report = self._run(what, lambda run: run.scan(dpi, infrared=infrared, progress=progress,
                                                           cancelled=lambda: self.cancelled, exposure=exposure))
        if report.get("cancelled"):
            raise Stopped(report["cancelled"], after=report.get("after"), cancelled=True, home=True,
                          lines=report.get("lines"), of_lines=report.get("of_lines"))
        window = d8.WINDOWS[dpi]
        data = read_pass(run.out / "pass.raw", window.pixels)
        (run.out / "pass.raw").unlink(missing_ok=True)  # the frame goes where the Station puts it; the log and reports stay
        return {"frame": aligned(data, dpi), "dpi": dpi, "exposure": exposure, "infrared": infrared, "folder": str(run.out)}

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
