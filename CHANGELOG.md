# Changes

What changed for the people who use the program. The newest version is at the top; the version of a copy is in
Settings › General › About and in `optiscan --version`.

## 0.1.0 (2026-12-13)

The first release of the Mac application.

- The scanner without Plustek's software: connect, a preview of the strip in about 24 seconds, scans frame by frame
  at 1800, 3600 or 7200 dpi with an exposure of its own for every frame, extra passes over a frame joined into one
  with less noise (OptiScan), eject.
- The holder moves back and forth: a scan starts from wherever the holder stands, and a single frame can be scanned
  again without the whole strip.
- Both rows of the sensor are read, which Plustek's program never does.
- Four windows after the scan: Cut (where the frames are), Edit (colour by choosing among variants, tone, detail),
  Dust (marked by hand, repaired), Export (TIFF, DNG, JPEG).
- Colour negative, black and white and slide film.
- Help › Check for Updates and Help › Report a Problem; a log in `~/Library/Logs/OptiScan 135`.
- Help › Open Source Licences: the licences of everything the application carries (THIRD_PARTY_NOTICES.md).
- Install with Homebrew: `brew install --cask sasha-nordiclab/optiscan/optiscan-135`.

Known limits: the OpticFilm 135 only (the 135i is recognised and refused), Apple silicon, macOS 14 or newer; the
application is not signed with an Apple Developer ID.
