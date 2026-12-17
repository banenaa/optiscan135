"""Builds the scanner tester for Windows with PyInstaller and packs it: a folder with the program and README.txt in
local/testerbuild/OptiScan-Scanner-Tester-windows-x64.zip. Run by .github/workflows/tester.yml; needs pyinstaller,
pywebview and pythonnet. The built program is started once without a window, with its libraries
marked as downloaded, to check that it answers and can load .NET."""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "local" / "testerbuild"
NAME = "OptiScan Scanner Tester"


def main() -> int:
    if sys.platform != "win32":
        raise SystemExit("On a Mac use tools/tester/build.sh")
    BUILD.mkdir(parents=True, exist_ok=True)
    notices = BUILD / "THIRD-PARTY-NOTICES.txt"
    subprocess.run([sys.executable, str(ROOT / "packaging" / "notices.py"), str(notices)], check=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", NAME,
                    "--icon", str(ROOT / "packaging" / "icons" / "optiscan.ico"), "--paths", str(ROOT),
                    "--add-data", f"{ROOT / 'tools' / 'tester' / 'static'};static", "--add-data", f"{notices};.",
                    "--collect-submodules", "webview", "--hidden-import", "tools.tester.windows",
                    "--exclude-module", "numpy", "--exclude-module", "PIL", "--exclude-module", "tkinter",
                    "--distpath", str(BUILD / "dist"), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD),
                    str(ROOT / "tools" / "tester" / "entry.py")], check=True)
    folder = BUILD / "dist" / NAME
    marked = list(folder.rglob("*.dll"))
    for path in marked:   # as Windows does with a downloaded archive; the start below has to cope with it
        Path(f"{path}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
    subprocess.run([str(folder / f"{NAME}.exe")], env={**os.environ, "OPTISCAN_SMOKE": "1"}, check=True, timeout=120)
    (folder / "README.txt").write_bytes((ROOT / "tools" / "tester" / "README-windows.txt").read_bytes().replace(b"\n", b"\r\n"))
    out = BUILD / "OptiScan-Scanner-Tester-windows-x64.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(folder.rglob("*")):
            z.write(path, Path(NAME) / path.relative_to(folder))
    print(f"packed: {out} ({out.stat().st_size >> 20} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
