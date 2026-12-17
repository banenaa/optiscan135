"""The scanner tester as an application: tools/tester/server.py on a free port and a window that shows it."""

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
from tools.tester.mac import Mac  # noqa: E402
from tools.tester.run import Run  # noqa: E402


def main() -> int:
    frozen = getattr(sys, "frozen", False)
    home = Path.home() / "OptiScan Scanner Tester"
    home.mkdir(exist_ok=True)
    recorder = BUNDLE / "libusbtrace-universal.dylib" if frozen else server.RECORDER
    run = Run(Mac(recorder), home, Path.home() / "Desktop")
    httpd = server.make(run, static=BUNDLE / "static" if frozen else server.STATIC)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if os.environ.get("OPTISCAN_SMOKE"):   # the check of a build: the page and the state, no window
        pages = [urllib.request.urlopen(url + p).read() for p in ("", "tester.js", "tester.css", "api/state", "api/look")]
        print(f"SMOKE {'ok' if all(pages) and recorder.is_file() else 'failed'}", flush=True)
        return 0 if all(pages) and recorder.is_file() else 1
    import webview
    window = webview.create_window("OptiScan Scanner Tester", url, width=1000, height=720, min_size=(820, 600))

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
