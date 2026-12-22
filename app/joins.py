"""The files of a scan of frames once its passes are read: joined, placed on the strip, cut, and carried from scan to scan.

What the Station (app/scanner.py) does with the folder of a job after the scanner is done with it: the passes of a frame
joined by tools/merge.py (infrared passes too), the frames put into one pass.raw of the strip, the windows of the cut, and
the settings and the dust marks of the scan before taken over. No USB, no HTTP.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from optiscan import atomic, frames, framescan, session  # noqa: E402
from optiscan.driver import develop_whole  # noqa: E402
from optiscan.picture import fill, infrared  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CUT_FILE = "cut.json"  # the frame windows beside pass.raw (app/openscan.py reads it)
EXPOSURES = (1, 2, 3)

PREVIEW_JOIN = (24, 64, 24)  # for passes at 300 dpi: tools/backtest.py's SKIP_LINES, BLOCK and BLOCK_REACH (made for 3600: 100, 200, 130)
PREVIEW_REACH = 32  # lines of the preview either way within which a frame of a strip is looked for in it (384 lines of 3600 dpi: a backward pass from the far end lay 227 lines late against its cut, 2026-12-13)
PLACE_REACH = 24  # lines either way within which a frame of a preview is looked for in the preview before (PREVIEW_MARGIN is more)


def across_window(window, across: int) -> list:
    """A window [line0, line1, pixel0, pixel1] of the plan (pixels of 5184 a line) in the pixels of a line `across` times as wide."""
    return [*window[:2], *(v * across for v in window[2:])]


SHOWN_CLIPPED = 0.001  # the share of a colour's samples at the top above which a pass is not that colour's own (quality.js: SHOW_CLIPPED)


SENSOR_FULL = 0.98  # the share of the pixel's well at the thinnest film from which a colour counts as run full in a pass


def ran_full(measured: dict, c: int, exposure: float) -> bool:
    """Colour `c` of a pass measured by optiscan/picture/fill.py ran full: the converter clipped, or the pixel's well
    was full, which the converter does not show at the gain of the long exposures (quality.js shows the bars the same
    way: red at exposure 10.7 read 94 % of the scale with no sample clipped and 108 % of the well, 2026-12-12)."""
    ch = measured["channels"][c]
    well = measured.get("well")
    share = max(1.0, well[1 if exposure > 2 else 0][c]) if well and measured.get("basis") == "film" else 1.0
    return ch.get("clipped", 0) > SHOWN_CLIPPED or ch["peak"] * share >= SENSOR_FULL


def own_fills(out: Path, passes: list, chosen: list, width: int, preview: bool, ultra: bool, across: int, seen=None,
              but: set = frozenset()) -> dict:
    """For every frame of `chosen` (place from 1) scanned by several passes (OptiScan): how full the sensor was,
    each colour measured in its own pass, the longest one in which it did not run full. As optiscan/picture/fill.py
    measures a frame, on the passes themselves (frame-N.raw in `out`, before the join); "each" has the exposure of
    every colour's pass. Scan quality shows these: the joined picture is brought to the first pass and would show
    the same bars whatever the further passes gave. A frame that cannot be measured is left out. `seen`: the
    preview the frames of a strip are placed by (preview_place), each pass where its own picture lies in it (a
    pass that turned round lies some 80 lines off one that did not); else each pass at the frame's "first_line".
    `but`: the frames measured already (app/ahead.py)."""
    said = {}
    for n, f in enumerate(chosen, 1):
        mine = [(i, p) for i, p in enumerate(passes, 1) if p["frame"] == n and not p.get("crossing")]
        if len(mine) < 2 or n in but:
            continue
        window = list(f["window"]) if preview else across_window(f.get("cut", f["window"]), across)
        if ultra and not preview:
            window = [window[0] * 2, window[1] * 2, *window[2:]]
        got = []
        try:
            for i, p in mine:
                lines = np.memmap(out / f"frame-{i}.raw", dtype="<u2", mode="r").reshape(-1, width, 3)
                if p.get("reverse"):
                    lines = lines[::-1]
                at = f["first_line"] if seen is None else preview_place(lines, seen, f, ultra)
                inside = [max(0, window[0] - at), min(len(lines), window[1] - at), *window[2:]]
                if inside[1] - inside[0] < 8:
                    raise ValueError("the window is not in the pass")
                got.append((p["exposure"], fill.measure_samples(fill.window_samples(lines, inside), p["exposure"], "film", EXPOSURES)))
                del lines
        except (OSError, ValueError):
            continue
        channels, each = [], []
        for c in range(3):
            exposure, measured = got[0]
            for e, m in got[1:]:
                if e > exposure and not ran_full(m, c, e):
                    exposure, measured = e, m
            channels.append(measured["channels"][c])
            each.append(exposure)
        said[n] = json.loads(json.dumps({**got[0][1], "channels": channels, "each": each}, default=float))
    return said


def join_passes(out: Path, passes: list, count: int, dpi: int = frames.DPI, width: int = frames.WIDTH, made: dict | None = None) -> list:
    """The passes of `out` (frame-N.raw, N the place in `passes`) made into one file per frame, part-F.raw: the
    only pass of a frame as it is, several joined by tools/merge.py. Returns per frame what the join says: {} for
    one pass, else {"joined": passes used, "noise": {colour: noise of the dense film against the first pass alone}}.
    `made`: {frame: what this said of it} of the frames whose part-F.raw is there already (app/ahead.py)."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import merge  # numpy; tools/merge.py
    finally:
        sys.path.pop(0)
    recs, said, bt = merge.read_passes(out, width), [], merge.bt
    made_for = bt.SKIP_LINES, bt.BLOCK, bt.BLOCK_REACH
    if dpi == framescan.PREVIEW_DPI:  # a frame is some 450 lines there: the blocks of 3600 dpi would not fit three times
        bt.SKIP_LINES, bt.BLOCK, bt.BLOCK_REACH = PREVIEW_JOIN
    try:
        return _join_passes(out, passes, count, merge, recs, made or {})
    finally:
        bt.SKIP_LINES, bt.BLOCK, bt.BLOCK_REACH = made_for


def _join_passes(out: Path, passes: list, count: int, merge, recs: list, made: dict) -> list:
    said = []
    for frame in range(1, count + 1):
        if frame in made:
            said.append(made[frame])
            continue
        mine = [r for r in recs if passes[r["number"] - 1]["frame"] == frame and not passes[r["number"] - 1].get("crossing")]
        if len(mine) == 1:
            if mine[0].get("backward"):  # the only pass of the frame ran backwards: its lines turned round along the holder
                size = mine[0]["path"].stat().st_size // max(1, passes[mine[0]["number"] - 1]["lines"])
                lines = np.fromfile(mine[0]["path"], dtype="u1").reshape(-1, size)
                lines[::-1].tofile(out / f"part-{frame}.raw")
                mine[0]["path"].unlink()
            else:
                mine[0]["path"].rename(out / f"part-{frame}.raw")
            said.append({})
            continue
        merged, entry, _ = merge.join_group(frame, mine, log=lambda text: None)
        merged.astype("<u2").tofile(out / f"part-{frame}.raw")
        noise = entry["stats"].get("noise", {})
        said.append({"joined": 1 + sum(1 for p in entry["passes"] if p["used"]),
                     "noise": {c: round(v["ratio"], 3) for c, v in noise.items() if isinstance(v, dict) and v.get("ratio") is not None}})
        for r in mine:
            r["path"].unlink()
    for r in recs:
        if passes[r["number"] - 1].get("crossing"):
            r["path"].unlink(missing_ok=True)  # the holder only passed there
            (out / f"frame-{r['number']}-sensor.raw").unlink(missing_ok=True)  # kept by an ultra scan, not of a frame
    return said


def join_hand(made: list, dpi: int) -> tuple:
    """The passes of one frame of an 8200i, [(exposure, frame as scanned)], joined by tools/merge.py on the lines and the
    scale of the first (the shortest): (the frame, {"joined", "noise", "dropped"} as join_passes says it). The carriage
    stops a fraction of a line off from pass to pass, which the join finds along the lines; across nothing moves."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import merge  # numpy; tools/merge.py
    finally:
        sys.path.pop(0)
    bt, middle = merge.bt, made[0][1].shape[1] // 2
    made_for = bt.STRIP, bt.SKIP_LINES, bt.BLOCK, bt.BLOCK_REACH
    bt.STRIP = slice(middle - 300, middle + 300)
    bt.SKIP_LINES, bt.BLOCK, bt.BLOCK_REACH = (100, 200, 24) if dpi >= 3600 else (40, 100, 24)
    try:
        recs = [{"number": i, "raw": frame, "exposure": e, "backward": False, "frame": 1, "pass_of_frame": i - 1, "window": None}
                for i, (e, frame) in enumerate(made, 1)]
        merged, entry, _ = merge.join_group(1, recs, log=lambda text: None)
    finally:
        bt.STRIP, bt.SKIP_LINES, bt.BLOCK, bt.BLOCK_REACH = made_for
    noise = entry["stats"].get("noise", {})
    return merged.astype("<u2"), {
        "joined": 1 + sum(1 for p in entry["passes"] if p["used"]), **({"dropped": len(entry["dropped"])} if entry["dropped"] else {}),
        "noise": {c: round(v["ratio"], 3) for c, v in noise.items() if isinstance(v, dict) and v.get("ratio") is not None}}


INFRARED_PART = "infrared-part-%d.raw"  # of a frame: its infrared lines on the lines of its part-F.raw, until laid


def infrared_parts(out: Path, passes: list, width: int) -> None:
    """The infrared passes of `out` (frame-N.raw of the passes with "infrared", N the place in `passes`: lines of
    `width` pixels at the pass's own dpi along) made into one picture per frame on the lines of the frame's colour
    part (optiscan.picture.infrared.of_pass), INFRARED_PART. A pass cut short gives none."""
    for n, p in enumerate(passes, 1):
        path = out / f"frame-{n}.raw"
        if not p.get("infrared") or not path.exists() or path.stat().st_size != p["lines"] * width * 6:
            continue
        lines = np.memmap(path, dtype="<u2", mode="r").reshape(p["lines"], width, 3)
        one = infrared.of_pass(lines, frames.shift(p["dpi"]), frames.DPI // p["dpi"], bool(p.get("reverse")))
        one.tofile(out / (INFRARED_PART % p["frame"]))


def infrared_along(out: Path, count: int, width: int) -> dict:
    """{frame: lines by which its infrared part lies after its colour part} for the frames of `out` that have both
    (infrared.along_shift: by the holder's bars; a pass the other way, or at another speed, lies a little off)."""
    late = {}
    for n in range(1, count + 1):
        try:
            one = np.memmap(out / (INFRARED_PART % n), dtype="<u2", mode="r").reshape(-1, width)
            part = np.memmap(out / f"part-{n}.raw", dtype="<u2", mode="r").reshape(-1, width, 3)
        except (OSError, ValueError):
            continue
        late[n] = infrared.along_shift(one, part)
    return late


def infrared_across(out: Path, count: int, width: int, late: dict) -> dict:
    """The infrared parts of `out` moved across onto their colour parts where the pictures say by how much
    (infrared.across_shifts: by the two edges of the holder's window; no edges found, nothing moved). Rewrites
    INFRARED_PART; {frame: {"shifts", "late"}} is returned and kept in infrared.json of `out`."""
    seen = {}
    for n in range(1, count + 1):
        try:
            one = np.fromfile(out / (INFRARED_PART % n), dtype="<u2").reshape(-1, width)
            part = np.memmap(out / f"part-{n}.raw", dtype="<u2", mode="r").reshape(-1, width, 3)
        except (OSError, ValueError):
            continue
        d = late.get(n, 0)
        a, b = max(0, -d), min(len(part), len(one) - d)
        if b - a < 64:
            continue
        shifts = infrared.across_shifts(one[a + d:b + d], part[a:b])
        seen[n] = {"shifts": shifts, "late": d}
        if shifts:
            infrared.moved_across(one, shifts).tofile(out / (INFRARED_PART % n))
    if seen:
        atomic.write(out / "infrared.json", json.dumps({"frames": seen}, indent=1))
    return seen


def join_infrared(out: Path, base: Path | None, at: list, late: dict, dpi: int = frames.DPI, width: int = frames.WIDTH) -> bool:
    """infrared.raw in `out` beside its pass.raw: the infrared parts of the frames (INFRARED_PART, removed here),
    each on the lines its colour part was laid at (`at`, one per frame in order) less the lines it lies late by
    (`late`); the rest as `base` has it (the scan the frames were added to) or zeros (holes of the file). Nothing
    is written, and False returned, when no frame has an infrared part: a scan without infrared has no such file."""
    parts = [(n, out / (INFRARED_PART % n)) for n in range(1, len(at) + 1) if (out / (INFRARED_PART % n)).exists()]
    if not parts:
        return False
    whole, size = session.pass_lines(dpi), width * 2
    before = base / infrared.FILE if base is not None else None
    if before is not None and before.exists() and before.stat().st_size == whole * size:
        copy(before, out / infrared.FILE)
    with open(out / infrared.FILE, "r+b" if (out / infrared.FILE).exists() else "wb") as dst:
        dst.truncate(whole * size)
        for n, path in parts:
            one = np.fromfile(path, dtype="<u2").reshape(-1, width)
            first = at[n - 1]
            rows = np.clip(np.arange(len(one)) + late.get(n, 0), 0, len(one) - 1)  # row i of the frame: infrared line i + late
            lo, hi = max(0, -first), min(len(one), whole - first)
            if hi > lo:
                dst.seek((first + lo) * size)
                dst.write(one[rows[lo:hi]].tobytes())
            path.unlink()
    return True


def write_width(out: Path, width: int, dpi: int) -> None:
    """pass.json beside a pass.raw made of frames: frames.pass_width reads the width of a line from it (5184 when it
    is missing, so a pass of 10368 pixels without it would be read as twice the lines)."""
    atomic.write(out / "pass.json", json.dumps({"line_pixels": width, "dpi": dpi, "lines": session.pass_lines(dpi)}, indent=1))


def join_frames(out: Path, chosen: list, dpi: int = frames.DPI, width: int = frames.WIDTH) -> None:
    """pass.raw in `out` from its part-F.raw files (one per entry of `chosen`, in order): a whole pass at `dpi`
    with each frame's lines at their place and zeros where no pass went (holes of the file: they take no room on the
    disk). The windows of the plan go to cut.json; the part files are removed, their bytes being in pass.raw."""
    size = width * 6
    with atomic.writing(out / "pass.raw") as dst:  # a pass.raw is there whole or not at all: the editor opens any it finds
        dst.truncate(session.pass_lines(dpi) * size)
        for n, f in enumerate(chosen, 1):
            dst.seek(f["first_line"] * size)
            room = (session.pass_lines(dpi) - f["first_line"]) * size  # lines past the end of the pass are left out
            with open(out / f"part-{n}.raw", "rb") as src:
                while room > 0 and (block := src.read(min(1 << 24, room))):
                    dst.write(block)
                    room -= len(block)
    atomic.write(out / CUT_FILE, json.dumps({"windows": [f["window"] for f in chosen]}))
    write_width(out, width, dpi)
    for n in range(1, len(chosen) + 1):
        (out / f"part-{n}.raw").unlink()


def late_lines(part, before, at: int, reach: int = PLACE_REACH) -> int:
    """Lines by which the picture of `part` (lines x pixels x 3) comes later than `before` (a whole pass) has it,
    were its first line put at line `at`: the best match of the green of every fourth pixel within `reach` lines
    either way. 0 when nothing matches well (another film, an empty frame), and when the best match is at the end of
    the reach: the picture lies further off, and a match there is no place (the author's scan 20261213-002819 was
    moved by 24, the reach, against a frame of the pass before that lay 113 lines early itself)."""
    n = len(part)
    if n < 4 * reach:
        return 0
    cols = slice(part.shape[1] // 5, part.shape[1] * 4 // 5, 4)
    x = part[reach : n - reach, cols, 1].astype(np.float64)
    x -= x.mean()
    best, late = 0.5, 0
    for s in range(-reach, reach + 1):
        lo = at + reach - s
        if lo < 0 or lo + len(x) > len(before):
            continue
        y = before[lo : lo + len(x), cols, 1].astype(np.float64)
        y -= y.mean()
        c = float((x * y).sum() / np.sqrt((x * x).sum() * (y * y).sum() + 1e-12))
        if c > best:
            best, late = c, s
    return 0 if abs(late) == reach else late


def _preview_green(part, pixels: int, per: int) -> np.ndarray:
    """The green of `part` at the pixels late_by_preview compares (every eighth of the middle three fifths of a line of
    `pixels`), as floats in lines of 3600 dpi: a part twice as wide as the preview (ultra resolution) has each pair of
    pixels (2i, 2i+1) averaged, and `per` lines of it (2 at 7200 dpi) are averaged into one."""
    lo, hi = pixels // 5, pixels * 4 // 5
    if part.shape[1] == 2 * pixels:
        g = (part[:, 2 * lo : 2 * hi : 16, 1].astype(np.float64) + part[:, 2 * lo + 1 : 2 * hi : 16, 1]) / 2
    else:
        g = part[:, lo:hi:8, 1].astype(np.float64)
    if per > 1:
        g = g[: len(g) // per * per].reshape(-1, per, g.shape[1]).mean(axis=1)
    return g


def late_by_preview(part, preview, at: int, reach: int = PREVIEW_REACH, per: int = 1) -> int:
    """Lines (of 3600 dpi) by which the picture of `part` (a frame at 3600 dpi, lines x pixels x 3) comes later than the
    preview (a whole pass at 300 dpi, lines of the same pixels) has it, were its first line put at line `at`: a pass
    that starts where the pass before stopped (the strip from the far end) is not at the line the arithmetic gives it,
    and one that ran backwards lies some 80 lines off a forward one. The best match of the green of every eighth
    pixel, of the frame thinned to the preview's lines at each of the 12 places within a line of it, `reach` lines of
    the preview either way. `per` 2: a part at 7200 dpi (ultra resolution, lines of 10368 pixels), its pairs of lines
    and of pixels averaged first; `at` and the answer are in lines of 3600 still. 0 when nothing matches well, and when
    the best match is at the end of the reach.

    For each lateness L = 12 s + sub the blocks of 12 lines of `part` start where a line of the preview begins once the
    part is moved by L: (at + first - sub) is a whole number of lines of the preview. (Before 2026-12-13 every place
    within a line compared the blocks of place 0 a line of the preview over and was told as another lateness: the
    places came out up to 9 lines off and in steps of 12; the author's scan 20261213-001225 read -129 for -114.)"""
    scale = frames.DPI // framescan.PREVIEW_DPI
    pixels = preview.shape[1]
    cols = slice(pixels // 5, pixels * 4 // 5, 8)
    g = _preview_green(part, pixels, per)
    if (len(g) - scale) // scale < 4 * reach:
        return 0
    seen = np.asarray(preview[:, cols, 1], dtype=np.float64)
    best, late = 0.5, 0
    for sub in range(scale):
        first = (sub - at) % scale  # the first line of `part` that begins a line of the preview when the part is sub lines late
        count = (len(g) - first) // scale
        x = g[first : first + count * scale].reshape(count, scale, -1).mean(axis=1)[reach : count - reach]
        x = x - x.mean()
        xx = (x * x).sum()
        row = (at + first - sub) // scale + reach  # the line of the preview the first of them would be, with no lateness
        for s in range(-reach, reach + 1):
            if s * scale + sub > reach * scale:  # the same reach either way
                break
            lo = row - s
            if lo < 0 or lo + len(x) > len(seen):
                continue
            y = seen[lo : lo + len(x)]
            y = y - y.mean()
            c = float((x * y).sum() / np.sqrt(xx * (y * y).sum() + 1e-12))
            if c > best:
                best, late = c, s * scale + sub
    return 0 if abs(late) == reach * scale else late


def preview_place(part, preview, f: dict, ultra: bool = False) -> int:
    """The line of the pass made here at which the first line of `part` (a pass or the joined passes of frame `f` of a
    plan, sent to its "first_line") lies, by where its picture lies in the preview that found the frame
    (late_by_preview), in the lines of the frame's cut, which is its window in the pass made here. The plan puts the
    cut (cut - window) lines off 12 lines a line of the preview (its window there: meter.to_3600), so the part is
    looked for in the preview that much the other way from "first_line", and moved by what it comes late by from
    there: picture and window agree whatever that offset is. Nothing matching, the part stays at "first_line".
    `ultra`: `part` and "first_line" at 7200 dpi, the answer too."""
    per = 2 if ultra else 1
    at = f["first_line"] // per
    off = f["cut"][0] - f["window"][0] if f.get("cut") else 0
    return per * (at - late_by_preview(part, preview, at - off, per=per))


def copy(src: Path, dst: Path) -> None:
    """A copy of `src` (a pass of a gigabyte and more): a clone on APFS, which takes no time and no room until it is
    written to; a plain copy elsewhere."""
    import subprocess
    if sys.platform == "darwin" and subprocess.run(["cp", "-c", str(src), str(dst)], capture_output=True).returncode == 0:
        return
    shutil.copyfile(src, dst)


def frames_text(numbers: list, capital: bool = True) -> str:
    """The film numbers of frames as the page says them: "Frames 1-4", "Frame 3", "5 and 6" (`capital` False: the
    numbers alone, after frames were named already); three and more in a row as a range."""
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    said = [str(a) if a == b else f"{a}-{b}" if b - a > 1 else f"{a}|{b}" for a, b in runs]
    said = [part for text in said for part in text.split("|")]
    text = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
    if not capital:
        return text
    return ("Frame " if len(numbers) == 1 else "Frames ") + text


def whole_frames(out: Path, passes: list, chosen: list) -> tuple | None:
    """After a chain of frames cut short (Stop, Eject, a failure; the driver's record of it in passes.json of `out`,
    Driver._note_whole): the frames every pass of which was read to its last line (each exposure, each OptiScan pass,
    forward and backward, wherever in the chain it lies), as a chain of their own. Returns (passes, chosen) of these
    frames alone, the passes numbered anew with their files (frame-N.raw, developed first where only the sensor's
    lines are there) and passes.json, as if only they had been asked for; the files of the other passes (the frame
    that was being read, crossings) are removed. None, and nothing touched, when no frame is whole or `out` holds no
    record of a run cut short. Nothing is sent to the scanner."""
    try:
        about = json.loads((out / "passes.json").read_text())
        whole = {int(n) for n in about["whole"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(about.get("passes"), list) or len(about["passes"]) != len(passes):
        return None
    of = {}  # frame -> its passes (from 1)
    for n, p in enumerate(passes, 1):
        if not p.get("crossing") and p.get("pass_of_frame", 0) >= 0:
            of.setdefault(p["frame"], []).append(n)
    frames_kept = [f for f in range(1, len(chosen) + 1) if of.get(f) and all(n in whole for n in of[f])]
    if not frames_kept:
        return None
    place = {f: i for i, f in enumerate(frames_kept, 1)}
    keep = [n for f in frames_kept for n in of[f]]
    keep.sort()
    files = lambda n: [out / f"frame-{n}.raw", out / f"frame-{n}.json", out / f"frame-{n}-sensor.raw"]  # noqa: E731
    for n in range(1, len(passes) + 1):
        if n not in keep:
            for path in files(n):
                path.unlink(missing_ok=True)
    develop_whole(out)  # frame-N.raw of the passes kept (the sensor files of the others are gone)
    if not all((out / f"frame-{n}.raw").exists() for n in keep):
        raise OSError("a pass read whole has no frame file")
    for new, n in enumerate(keep, 1):  # down to the numbers free now, the lowest first
        if new != n:
            for src, dst in zip(files(n), files(new)):
                if src.exists():
                    src.replace(dst)
    less = [{**passes[n - 1], "frame": place[passes[n - 1]["frame"]]} for n in keep]
    about.pop("whole", None)
    atomic.write(out / "passes.json", json.dumps({**about, "passes": less}, indent=1) + "\n")
    return less, [chosen[f - 1] for f in frames_kept]


def cut_windows(base: Path, before: dict) -> dict:
    """{film number: window} of the frames of the scan in `base` as the person cut them in the Cut tab (cut.json there,
    which the scan's own join wrote first and the Cut tab writes over; `before`: its scan.json). Empty when cut.json
    is missing or has another count of frames than the scan (a frame was taken out or put in on the Cut table: which
    window is whose is not known here)."""
    numbers = [f.get("number") for f in before.get("frames", []) if isinstance(f, dict)]
    try:
        windows = json.loads((base / CUT_FILE).read_text())["windows"]
        if len(windows) != len(numbers) or not all(len(w) == 4 for w in windows):
            return {}
        return {n: [int(v) for v in w] for n, w in zip(numbers, windows)}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def carry_settings(base: Path, out: Path, was: list, now: list, again=()) -> None:
    """edit.json and turns.json of the scan in `base` into `out`: the settings are kept by the place of a frame in the
    scan, which moves when a frame is added, so each goes to where its frame (film number) lies now. The frame
    scanned again keeps its settings too.

    The dust marked in the Dust tab (dust-marks/marks.json, app/dust.py) follows the same way, of the frames that
    stay only: a frame scanned again (`again`, film numbers) has other pixels and starts without marks, and the
    records put aside of an earlier cut stay behind (all of them are still in `base`). A repair that was made goes
    along as carried-* files (carry_repair): the Dust page takes it for the frame of the new scan when that frame is
    developed to the very same picture (dust.Marks.adopt), else Repair makes it again from the marks."""
    place = {n: i for i, n in enumerate(now, 1)}
    try:  # where the frames scanned again lie now: a record of such a window is theirs whatever its number says
        cut = json.loads((out / CUT_FILE).read_text())["windows"]  # (the numbers of marks.json are those of the Cut table)
        anew = {tuple(int(v) for v in cut[place[n] - 1]) for n in again if n in place}
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        anew = set()
    try:
        doc = json.loads((base / "dust-marks" / "marks.json").read_text())
        moved = {int(i): place[was[int(i) - 1]] for i, e in doc["frames"].items()
                 if 0 < int(i) <= len(was) and was[int(i) - 1] in place and was[int(i) - 1] not in again and isinstance(e, dict)
                 and not (isinstance(e.get("window"), list) and tuple(e["window"]) in anew)}
        marks = {str(m): doc["frames"][str(i)] for i, m in moved.items()}
        if marks:
            (out / "dust-marks").mkdir(exist_ok=True)
            atomic.write(out / "dust-marks" / "marks.json", json.dumps({"frames": marks}))
            for i, m in moved.items():
                if marks[str(m)].get("repaired"):
                    carry_repair(base / "dust-marks", out / "dust-marks", i, m)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    for file, key in (("edit.json", "frames"), ("turns.json", None)):
        try:
            doc = json.loads((base / file).read_text())
            kept = doc.get(key, {}) if key else doc
            moved = {str(place[was[int(i) - 1]]): v for i, v in kept.items() if 0 < int(i) <= len(was) and was[int(i) - 1] in place}
        except (OSError, ValueError, AttributeError, KeyError):
            continue
        if moved:
            atomic.write(out / file, json.dumps({key: moved} if key else moved, indent=1))


def carry_repair(src: Path, dst: Path, i: int, m: int) -> None:
    """The repair of frame `i` of an earlier scan beside the marks of frame `m` of the new one, as carried-* files: the
    frame it was made of with its key, the patch, and the pictures of the Check view. Links where the folders are on
    one disk (a developed frame is about 100 MB), copies otherwise. Only when the frame, its key and the patch are
    all there; dust.Marks.adopt decides whether they are still true and removes them."""
    names = {f"frame-{i}.npy": f"carried-{m}.npy", f"frame-{i}.json": f"carried-{m}.json", f"patch-{i}.npz": f"carried-patch-{m}.npz",
             f"repaired-{i}.jpg": f"carried-repaired-{m}.jpg", f"repaired-{i}.tif": f"carried-repaired-{m}.tif"}
    if not all((src / name).exists() for name in list(names)[:3]):
        return
    for name, to in names.items():
        try:
            (dst / to).unlink(missing_ok=True)
            try:
                os.link(src / name, dst / to)
            except OSError:
                shutil.copy2(src / name, dst / to)
        except OSError:
            pass  # without one of them nothing is adopted, and Repair makes the repair again


def join_preview(out: Path, chosen: list, base: Path, windows: list, dpi: int = framescan.PREVIEW_DPI, width: int = frames.WIDTH,
                 placed: bool = False) -> list:
    """pass.raw in `out`: the preview in `base` with the frames of `chosen` (part-F.raw, as for join_frames) laid
    over it, each where its picture lies in `base` (late_lines: a pass after a move does not start to the line where
    the arithmetic puts it). `placed`: the frames were placed by the preview already (preview_place) and are laid at
    their "first_line": `base` may hold a frame laid off its picture, and a match against it would move the new one
    off too. `windows` (of every frame of the holder) go to cut.json. Returns the lines each frame came late by."""
    size, whole = width * 6, session.pass_lines(dpi)
    before = np.memmap(base / "pass.raw", dtype="<u2", mode="r").reshape(whole, width, 3)
    copy(base / "pass.raw", out / "pass.raw")
    late = []
    with open(out / "pass.raw", "r+b") as dst:
        for n, f in enumerate(chosen, 1):
            part = np.fromfile(out / f"part-{n}.raw", dtype="<u2").reshape(-1, width, 3)
            late.append(0 if placed else late_lines(part, before, f["first_line"]))
            at = f["first_line"] - late[-1]
            lo, hi = max(0, -at), min(len(part), whole - at)
            dst.seek((at + lo) * size)
            dst.write(part[lo:hi].tobytes())
    atomic.write(out / CUT_FILE, json.dumps({"windows": windows}))
    write_width(out, width, dpi)
    for n in range(1, len(chosen) + 1):
        (out / f"part-{n}.raw").unlink()
    return late


# ---- simulation: the same methods, exceptions and events, no scanner ----
