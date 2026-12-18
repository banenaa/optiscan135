#!/bin/zsh
# Makes the files of a release of the Mac application, for the version in optiscan/__init__.py: builds the
# application (build.sh), runs its self-test when OPTISCAN_SELFTEST names a scan, puts it into a disk image (the
# application and a link to Applications to drag it onto) and writes the Homebrew cask with the image's checksum.
# ARCH=x86_64 makes the image for Intel Macs (build.sh under Rosetta) and no cask. Publishes nothing: the commands that do are printed at the end.
set -e
cd "${0:A:h}/../.."
ARCH=${ARCH:-arm64}
VERSION=$(python3 -c "import re; print(re.search(r'__version__ = \"(.+?)\"', open('optiscan/__init__.py').read())[1])")
if [[ $ARCH == x86_64 ]]; then DIST=local/appbuild/dist-x86_64; else DIST=local/appbuild/dist; fi
APP="$DIST/OptiScan 135.app"
DMG="$DIST/OptiScan-135-$VERSION-$ARCH.dmg"
grep -q "^## $VERSION" CHANGELOG.md || { echo "CHANGELOG.md has no section for $VERSION"; exit 1; }
ARCH=$ARCH zsh packaging/macos/build.sh
if [[ -n "$OPTISCAN_SELFTEST" ]]; then
  "$APP/Contents/MacOS/OptiScan 135" 2>&1 | grep SELFTEST
fi
STAGE=local/appbuild/dmg
rm -rf "$STAGE" "$DMG"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/OptiScan 135.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create -quiet -volname "OptiScan 135 $VERSION" -srcfolder "$STAGE" -fs HFS+ -format UDZO -imagekey zlib-level=9 -ov "$DMG"
rm -rf "$STAGE"
hdiutil verify -quiet "$DMG"
if [[ $ARCH == x86_64 ]]; then
  echo "dmg:   $DMG ($(du -h "$DMG" | cut -f1))"
  echo "To publish: gh release upload v$VERSION \"$DMG\""
  exit 0
fi
SHA=$(shasum -a 256 "$DMG" | cut -d' ' -f1)
sed -e "s/^  version \".*\"/  version \"$VERSION\"/" -e "s/^  sha256 \".*\"/  sha256 \"$SHA\"/" \
  packaging/homebrew/optiscan-135.rb > "$DIST/optiscan-135.rb"
# the notes of the release: this version's section of CHANGELOG.md
awk -v v="## $VERSION" '$0 ~ "^"v {on=1; next} /^## / {on=0} on' CHANGELOG.md > "$DIST/notes-$VERSION.md"
echo "dmg:   $DMG ($(du -h "$DMG" | cut -f1))"
echo "cask:  $DIST/optiscan-135.rb"
echo "notes: $DIST/notes-$VERSION.md"
echo
echo "To publish (after the commit of this version is pushed):"
echo "  gh release create v$VERSION \"$DMG\" --title \"OptiScan 135 $VERSION\" --notes-file \"$DIST/notes-$VERSION.md\""
echo "  then copy $DIST/optiscan-135.rb to Casks/optiscan-135.rb of sasha-nordiclab/homebrew-optiscan and push it"
