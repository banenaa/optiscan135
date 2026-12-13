#!/bin/zsh
# Build the collection kit for an OpticFilm 135i as one file, local/build/optiscan-135i.sh:
# collect.sh with, inside it, the recorder (tools/usbtrace, for both kinds of Mac) and
# optiscan-replay (optiscan/replay.py made stand-alone with PyInstaller, libusb beside it).
# usage: zsh tools/collect135i/build.sh
# LIBUSB=<dylib> chooses the libusb packed in. It decides where the replay runs: a library for
# both kinds of Mac built for an old macOS gives a replay for every Mac; Homebrew's runs on this
# kind of Mac and on this macOS or newer only (the kit then records and says the replay is not
# for that Mac). PYTHON=<python with pyusb and pyinstaller>, default local/appbuild/venv.
set -e
ROOT=${0:A:h:h:h}
B="$ROOT/local/build"
OUT="$B/optiscan-135i.sh"
PY=${PYTHON:-$ROOT/local/appbuild/venv/bin/python}
if [ -z "$LIBUSB" ]; then
    LIBUSB=$($PY -c "import libusb_package; print(libusb_package.get_library_path())" 2>/dev/null) ||
        LIBUSB=$(brew --prefix libusb)/lib/libusb-1.0.dylib
fi
mkdir -p "$B"

clang -arch x86_64 -arch arm64 -mmacosx-version-min=10.13 -dynamiclib -O1 \
    -o "$B/libusbtrace-universal.dylib" "$ROOT/tools/usbtrace/usbtrace.c" -framework IOKit -framework CoreFoundation
codesign --force -s - "$B/libusbtrace-universal.dylib" 2>/dev/null

ARCHS=$(lipo -archs "$LIBUSB")
MINOS=$(otool -l "$LIBUSB" | awk '/LC_BUILD_VERSION/ { f = 1 } f && /minos/ { print $2; exit }')
[[ "$ARCHS" == *x86_64* && "$ARCHS" == *arm64* ]] && TARGET=universal2 || TARGET=$(uname -m)
print -r -- "libusb: $LIBUSB ($ARCHS, macOS $MINOS or newer) -> replay for $TARGET"
(cd "$ROOT" && $PY -m PyInstaller --noconfirm --clean --onefile --console --name optiscan-replay \
    --target-arch $TARGET --paths "$ROOT" --add-binary "$LIBUSB:." \
    --exclude-module numpy --exclude-module PIL --exclude-module tkinter \
    --distpath "$B/replay-dist" --workpath "$B/replay-work" --specpath "$B" \
    tools/collect135i/replay_entry.py >"$B/replay-build.log" 2>&1) || { tail -20 "$B/replay-build.log"; exit 1; }
# the name of the packed library must be the one the entry looks for
"$B/replay-dist/optiscan-replay" --help >/dev/null

{
    head -1 "$ROOT/tools/collect135i/collect.sh"
    print -r -- "# kit version: $(date +%Y-%m-%d) $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null), replay $TARGET macOS $MINOS+"
    tail -n +2 "$ROOT/tools/collect135i/collect.sh"
    print -r -- "__RECORDER__"
    base64 -i "$B/libusbtrace-universal.dylib"
    print -r -- "__REPLAY__"
    base64 -i "$B/replay-dist/optiscan-replay"
} >"$OUT"
zsh -n "$OUT"
cp "$ROOT/tools/collect135i/INSTRUCTIONS.md" "$B/optiscan-135i-instructions.md"
ls -l "$OUT"
