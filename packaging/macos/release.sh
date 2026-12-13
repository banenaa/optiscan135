#!/bin/zsh
# Makes the files of a release of the Mac application, for the version in optiscan/__init__.py: builds the
# application (build.sh), runs its self-test when OPTISCAN_SELFTEST names a scan, zips it and writes the Homebrew
# cask with the zip's checksum. Publishes nothing: the commands that do are printed at the end.
set -e
cd "${0:A:h}/../.."
PY=${PYTHON:-local/appbuild/venv/bin/python}
VERSION=$($PY -c "import optiscan; print(optiscan.__version__)")
DIST=local/appbuild/dist
APP="$DIST/OptiScan 135.app"
ZIP="$DIST/OptiScan-135-$VERSION-arm64.zip"
grep -q "^## $VERSION" CHANGELOG.md || { echo "CHANGELOG.md has no section for $VERSION"; exit 1; }
zsh packaging/macos/build.sh
if [[ -n "$OPTISCAN_SELFTEST" ]]; then
  "$APP/Contents/MacOS/OptiScan 135" 2>&1 | grep SELFTEST
fi
rm -f "$ZIP"
ditto -c -k --sequesterRsrc --keepParent "$APP" "$ZIP"
SHA=$(shasum -a 256 "$ZIP" | cut -d' ' -f1)
sed -e "s/^  version \".*\"/  version \"$VERSION\"/" -e "s/^  sha256 \".*\"/  sha256 \"$SHA\"/" \
  packaging/homebrew/optiscan-135.rb > "$DIST/optiscan-135.rb"
# the notes of the release: this version's section of CHANGELOG.md
awk -v v="## $VERSION" '$0 ~ "^"v {on=1; next} /^## / {on=0} on' CHANGELOG.md > "$DIST/notes-$VERSION.md"
echo "zip:   $ZIP ($(du -h "$ZIP" | cut -f1))"
echo "cask:  $DIST/optiscan-135.rb"
echo "notes: $DIST/notes-$VERSION.md"
echo
echo "To publish (after the commit of this version is pushed):"
echo "  gh release create v$VERSION \"$ZIP\" --title \"OptiScan 135 $VERSION\" --notes-file \"$DIST/notes-$VERSION.md\""
echo "  then copy $DIST/optiscan-135.rb to Casks/optiscan-135.rb of sasha-nordiclab/homebrew-optiscan and push it"
