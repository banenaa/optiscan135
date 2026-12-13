#!/bin/zsh
# Builds "OptiScan 135.app" into local/appbuild/dist with PyInstaller.
# Needs a Python environment with numpy, Pillow, pyusb, pyinstaller, pywebview, onnxruntime and libusb-package:
#   python3 -m venv local/appbuild/venv
#   local/appbuild/venv/bin/pip install numpy Pillow pyusb pyinstaller pywebview onnxruntime libusb-package
# libusb's dylib is copied into the application (see LIBUSB below) and the models in local/models (the dust repair
# lama_fp32.onnx, the dust finder dust-finder.onnx, the turn upright orientation_model_*.onnx): without them, or
# without onnxruntime, the application has no dust repair and no turning upright.
set -e
cd "${0:A:h}/../.."
PY=${PYTHON:-local/appbuild/venv/bin/python}
# libusb: the one of the Python package libusb-package when it is installed (built for macOS 11 and newer, so the
# application runs on other Macs), else Homebrew's (built for this Mac's macOS and newer only).
LIBUSB=${LIBUSB:-$($PY -c "import libusb_package; print(libusb_package.get_library_path())" 2>/dev/null || echo "$(brew --prefix libusb)/lib/libusb-1.0.dylib")}
echo "libusb: $LIBUSB"
VERSION=$($PY -c "import optiscan; print(optiscan.__version__)")
$PY -c "import onnxruntime" || { echo "onnxruntime is missing: $PY -m pip install onnxruntime"; exit 1; }
ls local/models/lama_fp32.onnx local/models/dust-finder.onnx local/models/orientation_model_*.onnx >/dev/null
# the licences of everything the application carries (Help > Open Source Licences)
mkdir -p local/appbuild
$PY packaging/macos/notices.py local/appbuild/THIRD-PARTY-NOTICES.txt
$PY -m PyInstaller --noconfirm --clean --windowed \
  --name "OptiScan 135" \
  --icon "$PWD/packaging/macos/OptiScan.icns" \
  --osx-bundle-identifier com.nordiclab.optiscan135 \
  --paths "$PWD" --paths "$PWD/app" --paths "$PWD/tools" \
  --hidden-import merge --hidden-import backtest \
  --add-data "$PWD/app/static:static" \
  --add-binary "$LIBUSB:." \
  $(for m in local/models/*.onnx; do print -r -- --add-data "$PWD/$m:models"; done) \
  --hidden-import onnxruntime --collect-binaries onnxruntime \
  --collect-submodules optiscan \
  --exclude-module tkinter --exclude-module curses --exclude-module _curses \
  --add-data "$PWD/local/appbuild/THIRD-PARTY-NOTICES.txt:." \
  --distpath local/appbuild/dist --workpath local/appbuild/work --specpath local/appbuild \
  packaging/macos/optiscan_app.py
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "local/appbuild/dist/OptiScan 135.app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :NSHumanReadableCopyright string 'NordicLab OptiScan 135, MIT licence. Not affiliated with Plustek.'" "local/appbuild/dist/OptiScan 135.app/Contents/Info.plist"
codesign --force --deep --sign - "local/appbuild/dist/OptiScan 135.app"  # the Info.plist changed after PyInstaller signed it
echo "built: local/appbuild/dist/OptiScan 135.app"
