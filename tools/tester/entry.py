"""The scanner tester as an application: tools/tester/server.py on a free port and a window that shows it. On Windows the
same program, started with --record, is the recorder that runs as administrator (windows.py)."""

from __future__ import annotations

import os
import sys
import threading
import urllib.request
from pathlib import Path

BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(BUNDLE))

from tools.tester import server  # noqa: E402

NAME = "OptiScan Scanner Tester"


def smoke(url: str) -> int:
    """The check of a build: the page, the state and what is on USB, without a window."""
    good = all(urllib.request.urlopen(url + p).read() for p in ("", "tester.js", "tester.css", "api/state", "api/look"))
    good = good and (sys.platform == "win32" or (BUNDLE / "libusbtrace-universal.dylib").is_file())
    if sys.stdout:
        print(f"SMOKE {'ok' if good else 'failed'}", flush=True)
    return 0 if good else 1


def main() -> int:
    if sys.platform == "win32" and len(sys.argv) == 4 and sys.argv[1] == "--record":
        from tools.tester import windows
        return windows.record(Path(sys.argv[2]), int(sys.argv[3]))
    frozen = getattr(sys, "frozen", False)
    run = server.here(BUNDLE / "libusbtrace-universal.dylib" if frozen else server.RECORDER)
    httpd = server.make(run, static=BUNDLE / "static" if frozen else server.STATIC)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if os.environ.get("OPTISCAN_SMOKE"):
        return smoke(url)
    import webview
    window = webview.create_window(NAME, url, width=1000, height=720, min_size=(820, 600))

    def closing() -> bool:
        if run.busy in ("prepare", "record", "read", "pack"):
            # on a thread: this is the window's own thread, and the page could not answer it
            threading.Thread(target=window.evaluate_js, args=("window.stillBusy && window.stillBusy()",), daemon=True).start()
            return False
        return True
    window.events.closing += closing
    webview.start()
    httpd.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
