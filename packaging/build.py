"""Builds the desktop application on Linux or Windows with PyInstaller, and packs it for a release.

    python packaging/build.py [--fetch-models] [--smoke]

The Mac application is built by packaging/macos/build.sh. Here: a folder "OptiScan 135" in local/appbuild/dist with
the program, the page, libusb (from the Python package libusb-package), the licences and the models, packed as
OptiScan-135-<version>-linux-x86_64.tar.gz or OptiScan-135-<version>-windows-x64.zip. --fetch-models downloads the
LaMa and orientation models from Hugging Face into local/models (each checked by its sha256) when they are not there;
without them the application has no dust repair and no turning upright. --smoke starts the built program without a
window (OPTISCAN_SMOKE) and fails when it does not answer. Used by .github/workflows/release.yml.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "local" / "models"
BUILD = ROOT / "local" / "appbuild"
DIST = BUILD / "dist"
NAME = "OptiScan 135"
WINDOWS = sys.platform == "win32"

# Models used unchanged, from where they are published (THIRD_PARTY_NOTICES.md), checked against these checksums.
FETCH = {
    "lama_fp32.onnx": ("https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
                       "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6"),
    "orientation_model_v2_0.9882.onnx": (
        "https://huggingface.co/DuarteBarbosa/deep-image-orientation-detection/resolve/main/orientation_model_v2_0.9882.onnx",
        "cffe911c1dff47fbfbbd90110aaab9c07134645c460d35b3ae8832079bea91ba"),
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch_models() -> None:
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in FETCH.items():
        path = MODELS / name
        if path.is_file() and sha256(path) == digest:
            continue
        print(f"fetching {name}", flush=True)
        part = path.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as reply, open(part, "wb") as out:
            shutil.copyfileobj(reply, out)
        if sha256(part) != digest:
            part.unlink()
            raise SystemExit(f"{name}: the download does not have the published checksum")
        part.replace(path)


def version() -> str:
    sys.path.insert(0, str(ROOT))
    import optiscan

    return optiscan.__version__


def build() -> Path:
    import libusb_package

    libusb = Path(libusb_package.get_library_path())
    sep = os.pathsep  # PyInstaller's SRC:DEST is SRC;DEST on Windows
    BUILD.mkdir(parents=True, exist_ok=True)
    notices = BUILD / "THIRD-PARTY-NOTICES.txt"
    subprocess.run([sys.executable, str(ROOT / "packaging" / "notices.py"), str(notices)], check=True)
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", NAME,
            "--icon", str(ROOT / "packaging" / "icons" / ("optiscan.ico" if WINDOWS else "optiscan.png")),
            "--paths", str(ROOT), "--paths", str(ROOT / "app"), "--paths", str(ROOT / "tools"),
            "--hidden-import", "merge", "--hidden-import", "backtest",
            "--add-data", f"{ROOT / 'app' / 'static'}{sep}static",
            "--add-binary", f"{libusb}{sep}.",
            "--add-data", f"{notices}{sep}.",
            "--hidden-import", "onnxruntime", "--collect-binaries", "onnxruntime",
            "--collect-submodules", "optiscan", "--collect-submodules", "webview",
            "--exclude-module", "tkinter", "--exclude-module", "curses", "--exclude-module", "_curses",
            "--distpath", str(DIST), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD)]
    if not WINDOWS:
        args += ["--hidden-import", "qtpy", "--collect-submodules", "qtpy"]
    for model in sorted(MODELS.glob("*.onnx")):
        args += ["--add-data", f"{model}{sep}models"]
    args.append(str(ROOT / "packaging" / "optiscan_app.py"))
    subprocess.run(args, check=True)
    return DIST / NAME


def executable(folder: Path) -> Path:
    return folder / (NAME + ".exe" if WINDOWS else NAME)


def smoke(folder: Path) -> None:
    env = {**os.environ, "OPTISCAN_SMOKE": "1", "OPTISCAN_SCANS": str(BUILD / "smoke-scans")}
    if WINDOWS:  # marked as Windows marks a downloaded archive: the program has to cope with it and load .NET
        for path in list(folder.rglob("*.dll")):
            Path(f"{path}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
    done = subprocess.run([str(executable(folder))], env=env, capture_output=True, text=True, timeout=120)
    print(done.stdout + done.stderr, flush=True)
    if done.returncode != 0 or "SMOKE ok" not in done.stdout:
        raise SystemExit("the built program did not answer")


def pack(folder: Path) -> Path:
    v = version()
    machine = platform.machine().lower().replace("amd64", "x86_64")
    if WINDOWS:
        out = DIST / f"OptiScan-135-{v}-windows-x64.zip"
        shutil.copy2(ROOT / "packaging" / "windows" / "README.txt", folder / "README.txt")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(folder.rglob("*")):
                z.write(path, Path(NAME) / path.relative_to(folder))
    else:
        out = DIST / f"OptiScan-135-{v}-linux-{machine}.tar.gz"
        for name in ("README.txt", "60-optiscan.rules", "install.sh", "optiscan-135.desktop"):
            shutil.copy2(ROOT / "packaging" / "linux" / name, folder / name)
        shutil.copy2(ROOT / "packaging" / "icons" / "optiscan.png", folder / "optiscan.png")
        with tarfile.open(out, "w:gz") as t:
            t.add(folder, arcname=NAME)
    print(f"packed: {out} ({out.stat().st_size // (1 << 20)} MB)", flush=True)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--fetch-models", action="store_true", help="download the models into local/models when missing")
    parser.add_argument("--smoke", action="store_true", help="start the built program without a window and check it answers")
    args = parser.parse_args(argv)
    if sys.platform == "darwin":
        raise SystemExit("On macOS use packaging/macos/build.sh")
    if args.fetch_models:
        fetch_models()
    folder = build()
    if args.smoke:
        smoke(folder)
    pack(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
