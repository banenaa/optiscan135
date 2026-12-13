"""Entry of the stand-alone `optiscan-replay` in the 135i collection kit: optiscan/replay.py with
the libusb that is packed beside it (built by tools/collect135i/build.sh)."""

import sys
from pathlib import Path

from optiscan import replay, usbio

bundled = Path(getattr(sys, "_MEIPASS", "")) / "libusb-1.0.dylib"
if bundled.exists():
    usbio._LIBUSB_CANDIDATES = (str(bundled), *usbio._LIBUSB_CANDIDATES)
    usbio.libusb_package = None

sys.exit(replay.main())
