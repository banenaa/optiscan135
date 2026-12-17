"""The Windows side of the scanner tester: what is on USB, and a recording with USBPcap. Opens no USB device.

USBPcap (desowin.org/usbpcap) is a driver the person installs; its recording needs an administrator. So the tester starts
itself once more for each recording (`--record`), Windows asks, and that second process does only this: it runs USBPcap's own
program on the controller the scanner hangs on and stops it when the file `stop` appears or the tester is gone. The raw
recording holds the other devices of that controller too: `finish` keeps the scanner's transfers (pcap.py) and deletes it."""

from __future__ import annotations

import ctypes
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import pcap, plan
from .mac import PICTURES, Mac, Problem

PAGE = "https://desowin.org/usbpcap/"
BUFFER, LARGEST = 64 << 20, 16 << 20   # USBPcap's buffer and the largest transfer it keeps whole, bytes
LEFT_FREE = 2e9                        # a recording stops before the disk is full
NO_RECORDER, NO_CONTROLLER, FAILED = 3, 4, 5
CANCELLED = 1223                       # ERROR_CANCELLED: the person pressed No
_ID = re.compile(r"USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\", re.I)


def usbpcap() -> Path | None:
    """USBPcap's program, where only an administrator can have put it."""
    root = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
    path = Path(root) / "USBPcap" / "USBPcapCMD.exe"
    return path if path.is_file() else None


def _present_ids() -> list[str]:
    """The instance ids of the USB devices that are connected now."""
    manager = ctypes.WinDLL("cfgmgr32")
    size, flags = ctypes.c_ulong(), 0x1 | 0x100   # of one enumerator, present ones only
    if manager.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", flags):
        return []
    text = ctypes.create_unicode_buffer(size.value + 1024)   # room for a device plugged in meanwhile
    if manager.CM_Get_Device_ID_ListW("USB", text, len(text), flags):
        return []
    return [i for i in text[:].split("\0") if i]


def devices_of(ids: list, details) -> list[dict]:
    """The Plustek devices among instance ids; `details` gives (version, name) of one. No serial number is kept."""
    found = []
    for one in ids:
        match = _ID.match(one)
        if match and int(match[1], 16) == plan.VENDOR_ID:
            version, name = details(one)
            found.append({"product": int(match[2], 16), "version": version, "usb_name": name})
    return found


def _details(instance: str) -> tuple[int, str]:
    import winreg
    version, name = 0, ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\{instance}") as key:
            for hardware in winreg.QueryValueEx(key, "HardwareID")[0]:
                if match := re.search(r"REV_([0-9A-F]{4})", hardware, re.I):
                    version = int(match[1], 16)
            name = str(winreg.QueryValueEx(key, "DeviceDesc")[0]).split(";")[-1]
    except OSError:
        pass
    return version, name


def _known_folder(guid: str, otherwise: Path) -> Path:
    """Desktop, Documents and Pictures may live in OneDrive: Windows is asked where they are."""
    try:
        raw = (ctypes.c_ubyte * 16)()
        ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(guid), ctypes.byref(raw))
        text = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(raw), 0, None, ctypes.byref(text)) == 0:
            path = Path(text.value)
            ctypes.windll.ole32.CoTaskMemFree(text)
            return path
    except (AttributeError, OSError, TypeError):
        pass
    return otherwise


def desktop() -> Path:
    return _known_folder("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", Path.home() / "Desktop")


class Recording:
    """The second process, seen from the tester."""

    def __init__(self, handle, folder: Path):
        self.handle, self.folder = handle, folder

    def poll(self):
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(ctypes.c_void_p(self.handle), ctypes.byref(code))
        return None if code.value == 259 else code.value   # 259: still running

    def terminate(self):
        (self.folder / "stop").touch()


def _as_administrator(arguments: list) -> int:
    """Starts this program once more with Windows' question; returns the handle of the process."""
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("mask", ctypes.c_ulong), ("window", ctypes.c_void_p), ("verb", ctypes.c_wchar_p),
                    ("file", ctypes.c_wchar_p), ("parameters", ctypes.c_wchar_p), ("directory", ctypes.c_wchar_p), ("show", ctypes.c_int),
                    ("instance", ctypes.c_void_p), ("ids", ctypes.c_void_p), ("class_", ctypes.c_wchar_p), ("key", ctypes.c_void_p),
                    ("hotkey", ctypes.c_ulong), ("icon", ctypes.c_void_p), ("process", ctypes.c_void_p)]

    command = list(arguments) if getattr(sys, "frozen", False) else [str(Path(__file__).with_name("entry.py")), *arguments]
    info = Info(mask=0x40, verb="runas", file=sys.executable, parameters=subprocess.list2cmdline(command), show=0)
    info.size = ctypes.sizeof(info)
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        if ctypes.get_last_error() == CANCELLED:
            raise Problem("Windows did not let the recorder start. Press Start recording again and answer Yes.")
        raise Problem(f"The recorder did not start (Windows error {ctypes.get_last_error()}).")
    return info.process


class Windows(Mac):
    """As `Mac`, with USBPcap in place of a copied program: the person opens and closes the scanning program."""

    name = "windows"
    by_hand = True

    def __init__(self):
        super().__init__(Path())

    def devices(self) -> list[dict]:
        return devices_of(_present_ids(), _details)

    def recorder_ready(self) -> bool:
        return usbpcap() is not None

    def get_recorder(self) -> None:
        self.browse(PAGE)

    def programs(self) -> list[dict]:
        """All that are offered can be chosen; those Windows lists as installed come first, with their version."""
        installed = {}
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for where in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:
                    with winreg.OpenKey(root, where) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                with winreg.OpenKey(key, winreg.EnumKey(key, i)) as entry:
                                    name = str(winreg.QueryValueEx(entry, "DisplayName")[0])
                                    kind = plan.program_kind(name)
                                    if kind:
                                        installed[kind] = str(winreg.QueryValueEx(entry, "DisplayVersion")[0])
                            except OSError:
                                continue
                except OSError:
                    continue
        kinds = sorted((k for k in dict.fromkeys(plan.PROGRAMS.values()) if k not in plan.NOT_OFFERED), key=lambda k: k not in installed)
        return [{"path": k, "name": k, "kind": k, "version": installed.get(k, "")} for k in kinds]

    def running(self) -> list[str]:
        done = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, creationflags=0x08000000)   # no console window
        names = {line.split('","')[0].strip('"') for line in done.stdout.decode(errors="replace").splitlines()}
        return sorted({kind for kind in map(plan.program_kind, names) if kind})

    def prepare(self, program, copies):
        self.allowed(program)
        if not self.recorder_ready():
            raise Problem("USBPcap is not installed. Go back to the step Install the recorder.")
        return Path()

    @staticmethod
    def raw(log: Path) -> Path:
        return log.parent / f"raw-{log.stem}"

    def launch(self, binary, log):
        folder = self.raw(log)
        folder.mkdir(parents=True)
        recording = Recording(_as_administrator(["--record", str(folder), str(os.getpid())]), folder)
        end = time.time() + 30
        while not (folder / "started").exists():
            code = recording.poll()
            if code is not None or time.time() > end:
                recording.terminate()
                raise Problem({NO_RECORDER: "USBPcap is not installed.",
                               NO_CONTROLLER: "USBPcap does not see the USB port of the scanner. Restart Windows once after installing USBPcap, then try again."}
                              .get(code, "The recorder did not start. Restart Windows and try again."))
            time.sleep(0.1)
        return recording

    def recorded(self, log: Path) -> int:
        return sum(p.stat().st_size for p in self.raw(log).glob("*.pcap")) if self.raw(log).is_dir() else 0

    def finish(self, log: Path, product: int) -> None:
        folder = self.raw(log)
        try:
            kept = pcap.convert(sorted(folder.glob("*.pcap")), log, plan.VENDOR_ID, product)
        except pcap.NotARecording as e:
            raise Problem(f"The recording cannot be read: {e}.") from e
        finally:
            self._delete(folder)
        if not kept:
            raise Problem("The recording holds nothing of the scanner. Connect it to another USB port, restart Windows and try again.")

    @staticmethod
    def _delete(folder: Path) -> None:
        for _ in range(20):   # USBPcap may hold its file a moment longer
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():
                return
            time.sleep(0.25)
        raise Problem(f"The raw recording could not be deleted. It may hold what other USB devices sent, so delete this folder yourself: {folder}")

    def clean(self, folder: Path) -> None:
        """Raw recordings left by a tester that was closed in the middle."""
        for left in folder.glob("raw-*"):
            self._delete(left)

    def facts(self) -> dict:
        return {"windows": platform.version(), "processor": platform.processor()}

    def folders(self) -> list[Path]:
        return [_known_folder("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", Path.home() / "Documents"),
                _known_folder("{33E28130-4E1E-4676-835A-98395C3BC3BB}", Path.home() / "Pictures"), desktop()]

    def reveal(self, path: Path) -> None:
        subprocess.Popen(f'explorer /select,"{path}"')

    def browse(self, url: str) -> None:
        os.startfile(url)


# ---- the second process, run as administrator ----

def _controller_of(instance: str) -> str:
    """The instance id of the root hub above a device."""
    manager = ctypes.WinDLL("cfgmgr32")
    node = ctypes.c_ulong()
    if manager.CM_Locate_DevNodeW(ctypes.byref(node), instance, 0):
        return ""
    text = ctypes.create_unicode_buffer(400)
    for _ in range(12):
        if manager.CM_Get_Device_IDW(node, text, len(text), 0):
            return ""
        if text.value.upper().startswith("USB\\ROOT_HUB"):
            return text.value
        if manager.CM_Get_Parent(ctypes.byref(node), node, 0):
            return ""
    return ""


def same_hub(link: str, instance: str) -> bool:
    r"""Whether a device link (\??\USB#ROOT_HUB30#4&1&0&0#{...}) names the hub with this instance id."""
    return bool(instance) and instance.replace("\\", "#").upper() in link.upper()


def _hubs() -> dict:
    """USBPcap's devices -> the root hub each records (IOCTL_USBPCAP_GET_HUB_SYMLINK)."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    out = {}
    for n in range(1, 33):
        name = rf"\\.\USBPcap{n}"
        handle = kernel.CreateFileW(name, 0, 0, None, 3, 0, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            continue
        text, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong()
        code = (0x22 << 16) | (0x803 << 2)
        good = kernel.DeviceIoControl(ctypes.c_void_p(handle), code, None, 0, text, ctypes.sizeof(text), ctypes.byref(size), None)
        kernel.CloseHandle(ctypes.c_void_p(handle))
        out[name] = text.value if good else ""
    return out


def record(folder: Path, parent: int) -> int:
    program = usbpcap()
    if not program:
        return NO_RECORDER
    scanners = [i for i in _present_ids() if (m := _ID.match(i)) and int(m[1], 16) == plan.VENDOR_ID]
    controllers = {_controller_of(i) for i in scanners} - {""}
    hub = [name for name, link in _hubs().items() if any(same_hub(link, c) for c in controllers)]
    if not hub:
        return NO_CONTROLLER
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    tester = kernel.OpenProcess(0x00100000, False, parent)   # SYNCHRONIZE: to notice when it is gone
    files = [folder / f"{name.rsplit(chr(92), 1)[-1]}.pcap" for name in hub]
    running = [subprocess.Popen([str(program), "-d", name, "-o", str(file), "-s", str(LARGEST), "-b", str(BUFFER), "-A", "--inject-descriptors"],
                                creationflags=0x08000000) for name, file in zip(hub, files)]
    try:
        end = time.time() + 10
        while not all(f.exists() and f.stat().st_size for f in files):
            if time.time() > end or any(p.poll() is not None for p in running):
                return FAILED
            time.sleep(0.1)
        (folder / "started").touch()
        while not (folder / "stop").exists():
            if any(p.poll() is not None for p in running) or shutil.disk_usage(folder).free < LEFT_FREE:
                break
            if not tester or kernel.WaitForSingleObject(ctypes.c_void_p(tester), 0) == 0:
                break
            time.sleep(0.2)
        time.sleep(1)   # the last transfers reach the file
        return 0
    finally:
        for p in running:
            p.kill()
            p.wait(10)
