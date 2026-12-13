"""What keeps the program looked after once it is in other people's hands: a log file, a report of a problem made
of it, and the look for a newer release on GitHub.

Nothing here sends anything by itself. The log stays on the disk; a report is a zip the person attaches to an issue
with their own hands; the look for a release is one GET of GitHub's public API (no account, nothing about the person
or the scans in it) that the page asks for, and does not ask for when the setting is off.
"""
from __future__ import annotations

import json
import platform
import shutil
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

import desktop  # app/desktop.py
from optiscan import __version__

REPO = "sasha-nordiclab/optiscan135"
LINKS = {  # what the page and the Mac app's Help menu may open in the browser: these and nothing else
    "repo": f"https://github.com/{REPO}",
    "releases": f"https://github.com/{REPO}/releases/latest",
    "issue": f"https://github.com/{REPO}/issues/new?template=bug_report.yml",
    "issues": f"https://github.com/{REPO}/issues",
    "support": "https://ko-fi.com/nordiclab",
}
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
CURL = shutil.which("curl") or "/usr/bin/curl"  # macOS and Windows 10 and newer have curl; most Linux systems too
LOGS = desktop.logs_dir()
LOG_NAME = "optiscan.log"
LOG_LIMIT = 2_000_000  # bytes: a longer log becomes optiscan.log.1 at the next start
CHECK_EVERY = 6 * 3600  # s: GitHub is asked again no sooner, unless the person presses the button

_checked: dict | None = None
_checked_at = 0.0
_lock = threading.Lock()


def numbers(version: str) -> tuple:
    """"v0.10.2" -> (0, 10, 2): the numbers of a version for comparing; what is not a number ends it."""
    out = []
    for part in str(version).strip().lstrip("vV").split("."):
        digits = ""
        for ch in part:
            if not ch.isdigit():
                break
            digits += ch
        if not digits:
            break
        out.append(int(digits))
    return tuple(out)


def _fetch(url: str) -> dict:
    """The JSON at `url`. A Python that has no root certificates of its own (python.org's, and the one inside the Mac
    application) cannot check GitHub's certificate: the system's curl, which uses the system's, is asked then. The
    certificate is checked either way."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "OptiScan-135"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=6) as reply:
            return json.loads(reply.read())
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLError) or not Path(CURL).is_file():
            raise
    args = [CURL, "-fsSL", "--max-time", "6", "--proto", "=https"]
    for key, value in headers.items():
        args += ["-H", f"{key}: {value}"]
    done = subprocess.run([*args, url], capture_output=True, timeout=10)
    if done.returncode:
        raise OSError(f"curl: {done.stderr.decode(errors='replace').strip()[:120] or done.returncode}")
    return json.loads(done.stdout)


def check_update(force: bool = False, fetch=_fetch, current: str = __version__) -> dict:
    """{"current", "latest", "newer", "url", "notes"} from the newest release on GitHub, or {"current", "error"} when
    GitHub cannot be reached or the project has no release. An answer is kept for CHECK_EVERY unless `force`."""
    global _checked, _checked_at
    with _lock:
        if not force and _checked is not None and time.time() - _checked_at < CHECK_EVERY:
            return _checked
    try:
        release = fetch(LATEST)
        latest = str(release["tag_name"]).lstrip("vV")
        url = str(release.get("html_url") or "")
        if not url.startswith(f"https://github.com/{REPO}/"):  # the link the page offers is the project's own, whatever came back
            url = LINKS["releases"]
        result = {"current": current, "latest": latest, "newer": numbers(latest) > numbers(current), "url": url,
                  "notes": str(release.get("body") or "")[:2000]}
    except Exception as e:  # no network, no release yet, a limit of the API: said, never raised
        text = f"{type(e).__name__}: {e}"[:200]
        result = {"current": current, "error": "no release is published yet" if "404" in text else text}
    with _lock:
        _checked, _checked_at = result, time.time()
    return result


def open_link(which: str) -> bool:
    """Open one of LINKS in the person's browser ("release": the page of the newest release the last check found)."""
    url = LINKS.get(which)
    if which == "release":
        url = (_checked or {}).get("url") or LINKS["releases"]
    if not url:
        return False
    webbrowser.open(url)
    return True


class _Tee:
    """stdout or stderr of the program, written into the log as well (the Mac app has no terminal to show them)."""

    def __init__(self, stream, log):
        self.stream, self.log = stream, log

    def write(self, text):
        try:
            self.log.write(text)
            self.log.flush()
        except (OSError, ValueError):
            pass
        return self.stream.write(text) if self.stream is not None else len(text)

    def flush(self):
        if self.stream is not None:
            self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


def start_log(folder: Path = LOGS) -> Path | None:
    """Begin the log file of this run: the version and the Mac at the top, then everything the program prints and every
    traceback of any thread. Returns the file, None when it cannot be written (the program runs without a log)."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / LOG_NAME
        if path.is_file() and path.stat().st_size > LOG_LIMIT:
            path.replace(folder / (LOG_NAME + ".1"))
        log = open(path, "a", encoding="utf-8", errors="replace")
    except OSError:
        return None
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} OptiScan 135 {__version__} ===\n{system_text()}\n")
    log.flush()
    sys.stdout, sys.stderr = _Tee(sys.stdout, log), _Tee(sys.stderr, log)

    def uncaught(kind, value, trace, thread=None):
        where = f" in thread {thread.name}" if thread is not None else ""
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} uncaught{where}:\n" + "".join(traceback.format_exception(kind, value, trace)))

    sys.excepthook = uncaught
    threading.excepthook = lambda a: uncaught(a.exc_type, a.exc_value, a.exc_traceback, a.thread)
    return path


def system_text() -> str:
    """The program and the Mac in a few lines: what a report begins with."""
    try:
        model = subprocess.run(["sysctl", "-n", "hw.model"], capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        model = ""
    return "\n".join([
        f"OptiScan 135 {__version__} ({'application' if getattr(sys, 'frozen', False) else 'from source'})",
        f"{(('macOS ' + platform.mac_ver()[0]) if platform.mac_ver()[0] else platform.platform())}, {platform.machine()}{', ' + model if model else ''}",
        f"Python {platform.python_version()}",
    ])


def private(text: str) -> str:
    """`text` without the person's home folder in its paths (their account's name is in it)."""
    return text.replace(str(Path.home()), "~")


def report(scanner_state: dict | None = None, folder: Path = LOGS) -> Path:
    """Write a zip to attach to an issue: the program and the Mac, what the scanner said last, and the log of this run
    and of the one before. Paths are written from "~"; no picture and no scan goes in."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"OptiScan-report-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    try:
        state = json.dumps(scanner_state, indent=1, default=str) if scanner_state is not None else "not asked"
    except (TypeError, ValueError) as e:
        state = f"could not be written: {e}"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", private(f"{system_text()}\nwritten {time.strftime('%Y-%m-%d %H:%M:%S')}\n\nScanner:\n{state}\n"))
        for name in (LOG_NAME, LOG_NAME + ".1"):
            try:
                z.writestr(name, private((folder / name).read_text(encoding="utf-8", errors="replace")))
            except OSError:
                continue
    return path


def reveal(path: Path) -> None:
    """Show a file in the file manager."""
    desktop.show_file(path)
