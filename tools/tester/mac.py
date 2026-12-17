"""The Mac side of the scanner tester: what is on USB, which scanning programs are installed, a copy of one that takes
the recorder (tools/usbtrace), and its start. Opens no USB device. `Pretend` stands in for it in trials and tests."""

from __future__ import annotations

import hashlib
import os
import plistlib
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import plan

KEEP_MB = "8192"  # image data kept per recording
PICTURES = {".tif", ".tiff", ".jpg", ".jpeg", ".png", ".dng"}


class Problem(Exception):
    """Something the person has to know about, in words for them."""


def devices_of(tree) -> list[dict]:
    """The Plustek devices in a registry listing of `ioreg -a`: id, version and name, without the serial number."""
    found = []

    def walk(node):
        if node.get("idVendor") == plan.VENDOR_ID and "idProduct" in node:
            found.append({"product": node["idProduct"], "version": node.get("bcdDevice", 0),
                          "usb_name": str(node.get("USB Product Name") or node.get("kUSBProductString") or "")})
        for child in node.get("IORegistryEntryChildren", []):
            walk(child)

    for node in tree if isinstance(tree, list) else [tree]:
        walk(node)
    return found


def _run(*command) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True)


class Mac:
    name = "mac"
    by_hand = False   # the tester starts the scanning program itself, and a recording ends when the program quits

    def __init__(self, recorder: Path):
        self.recorder = recorder

    def recorder_ready(self) -> bool:
        return self.recorder.is_file()

    def get_recorder(self) -> None:
        pass

    def recorded(self, log: Path) -> int:
        """Bytes a running recording has so far."""
        return sum(p.stat().st_size for p in (log, Path(f"{log}.bulk")) if p.exists())

    def finish(self, log: Path, product: int) -> None:
        """What is left to do with a recording that has ended."""

    def clean(self, folder: Path) -> None:
        """Removes what a tester closed in the middle has left."""

    def folders(self) -> list[Path]:
        return [Path.home() / name for name in ("Documents", "Pictures", "Desktop")]

    def devices(self) -> list[dict]:
        out = _run("/usr/sbin/ioreg", "-p", "IOUSB", "-l", "-w0", "-a").stdout
        return devices_of(plistlib.loads(out)) if out.strip() else []

    def programs(self) -> list[dict]:
        found = []
        for root in (Path("/Applications"), Path.home() / "Applications"):
            for pattern in ("*.app", "*/*.app", "*/*/*.app"):
                for app in sorted(root.glob(pattern)):
                    kind = plan.program_kind(app.stem)
                    if kind and kind not in plan.NOT_OFFERED and not any(".app" in p.name for p in app.parents):
                        found.append({"path": str(app), "name": app.stem, "kind": kind, "version": self._info(app).get(
                            "CFBundleShortVersionString", "")})
        return found

    @staticmethod
    def _info(app: Path) -> dict:
        try:
            return plistlib.loads((app / "Contents/Info.plist").read_bytes())
        except (OSError, plistlib.InvalidFileException):
            return {}

    def running(self) -> list[str]:
        """Scanning programs that are open now: two programs at the scanner would spoil a recording."""
        names = {Path(line.strip()).name for line in _run("/bin/ps", "-axo", "comm=").stdout.decode(errors="replace").splitlines()}
        return sorted({kind for kind in map(plan.program_kind, names) if kind})

    @staticmethod
    def allowed(program: dict) -> None:
        if program["kind"] in plan.NOT_OFFERED:   # chosen in a test that an older tester began
            raise Problem(f"{program['kind']} cannot be used for the test. Go back to the scanning program and choose another one.")

    def prepare(self, program: dict, copies: Path) -> Path:
        """A copy of the program signed ad hoc, so that macOS lets the recorder in; the installed one is not changed."""
        self.allowed(program)
        app = Path(program["path"])
        key = hashlib.sha256(f"{app}:{program['version']}".encode()).hexdigest()[:12]
        folder = copies / key
        copied = folder / app.name
        if not (folder / ".ready").exists():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            # Plustek's program looks for its frameworks beside it
            for item in [app, *sorted(app.parent.glob("*.framework"))]:
                if _run("/usr/bin/ditto", item, folder / item.name).returncode:
                    raise Problem(f"Could not copy {item.name}. Is there enough free disk space?")
            _run("/usr/bin/xattr", "-dr", "com.apple.quarantine", folder)
            for item in [*folder.glob("*.framework"), copied]:
                signed = _run("/usr/bin/codesign", "--force", "--deep", "-s", "-", item)
                if signed.returncode:
                    raise Problem(f"macOS could not prepare {item.name}: {signed.stderr.decode(errors='replace')[-300:]}")
            (folder / ".ready").touch()
        binary = copied / "Contents/MacOS" / self._info(copied).get("CFBundleExecutable", app.stem)
        if not binary.is_file():
            raise Problem(f"{app.name} has no program inside that can be started.")
        return binary

    def launch(self, binary: Path, log: Path):
        if not self.recorder.is_file():
            raise Problem("The recorder is missing from this copy of the tester. Download it again.")
        env = dict(os.environ, DYLD_INSERT_LIBRARIES=str(self.recorder), OPTISCAN_TRACE=str(log), OPTISCAN_TRACE_KEEP_MB=KEEP_MB)
        try:
            with log.with_suffix(".program.txt").open("wb") as said:
                return subprocess.Popen([str(binary)], env=env, stdout=said, stderr=subprocess.STDOUT)
        except OSError as e:
            raise Problem(f"The program did not start: {e.strerror or e}") from e

    def facts(self) -> dict:
        def said(*command):
            return _run(*command).stdout.decode(errors="replace").strip()
        return {"macos": said("/usr/bin/sw_vers", "-productVersion"), "mac": said("/usr/sbin/sysctl", "-n", "hw.model"),
                "processor": said("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string")}

    def pictures(self, since: float) -> list[Path]:
        found = []
        for root in self.folders():
            for folder, below, files in os.walk(root):
                below[:] = [b for b in below if not b.startswith(".") and not b.endswith((".photoslibrary", ".app"))]
                if len(Path(folder).relative_to(root).parts) > 3:
                    below[:] = []
                for file in files:
                    path = Path(folder, file)
                    try:
                        if path.suffix.lower() in PICTURES and path.stat().st_mtime >= since:
                            found.append(path)
                    except OSError:
                        continue
        return sorted(set(found))

    def reveal(self, path: Path) -> None:
        _run("/usr/bin/open", "-R", path)

    def browse(self, url: str) -> None:
        _run("/usr/bin/open", url)


class _PretendProgram:
    """A program that "scans" for a few seconds and quits."""

    def __init__(self, log: Path, seconds: float, until_stopped: bool = False):
        self.log, self.seconds, self.until_stopped, self.code = log, seconds, until_stopped, None
        self.halt = threading.Event()
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        with self.log.open("w") as f:
            f.write("t=0.000000 NOTE usbtrace loaded pid=1\n")
            for i in range(200):
                f.write(f"t={i / 10:.6f} CTL OUT rt=40 rq=04 val=0083 idx=0000 len=2 ret=0 data=0130\n")
                f.write(f"t={i / 10:.6f} BULK IN pipe=1 len=100000 ret=0 off={i * 100000}\n")
                f.flush()
                if self.halt.wait(self.seconds / 200):
                    break
        if self.until_stopped:
            self.halt.wait()
        self.code = 0

    def poll(self):
        return self.code

    def terminate(self):
        self.halt.set()


class Pretend(Mac):
    """A made-up scanner and program. Nobody switches it off, so its fresh start is cancelled or skipped."""

    def __init__(self, product: int, seconds: float = 4.0, windows: bool = False):
        self.name, self.by_hand = ("windows", True) if windows else ("mac", False)
        self.ready = not windows
        self.product, self.seconds, self.born = product, seconds, time.time()
        self.unplugged_until = 0.0

    def devices(self):
        if time.time() < self.unplugged_until:
            return []
        return [{"product": self.product, "version": 0x0100, "usb_name": "Pretend scanner"}]

    def recorder_ready(self):
        return self.ready

    def get_recorder(self):
        self.ready = True

    def programs(self):
        kind = "QuickScan Plus" if plan.model(self.product).loader else "VueScan"
        return [{"path": f"/Pretend/{kind}.app", "name": kind, "kind": kind, "version": "0.0"}]

    def running(self):
        return []

    def prepare(self, program, copies):
        return Path(program["path"])

    def launch(self, binary, log):
        return _PretendProgram(log, self.seconds, self.by_hand)

    def facts(self):
        return {"macos": "pretend", "mac": "pretend", "processor": "pretend"}

    def pictures(self, since):
        return []

    def reveal(self, path):
        pass

    def browse(self, url):
        pass
