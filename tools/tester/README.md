# Scanner tester

An application for Mac and Windows, for owners of any Plustek OpticFilm scanner who want to help OptiScan support it. It needs no
terminal: a checklist on the left, one step at a time on the right, one file on the Desktop at the end.

Download for a Mac (Apple silicon or Intel) or a Windows PC: [releases](https://github.com/sasha-nordiclab/optiscan135/releases), "Scanner Tester".

## What it does

1. Finds the scanner on USB and names the model (`plan.py`, 18 film scanners; others are tested under their USB id, paper scanners
   are refused).
2. Lets the person choose the scanning program they use: QuickScan Plus or VueScan. SilverFast is not offered.
3. Asks what is written on the scanner (the 8300i SE and Ai look the same over USB) and which checks to make. The ones
   needed for that model are ticked: the less is known of it, the more of them.
4. Watches the scanner being switched off for 30 seconds and on again, then records the USB traffic (`tools/usbtrace`) while
   the person makes each check in their program: opening it without a scan, 3600 dpi, infrared, 1200 dpi, the highest
   resolution, 120 film, a whole 35 mm strip (120, 120 Pro), a panorama (135, 135i), slides, multi-exposure, other resolutions, an empty holder, a cancelled scan, the buttons. Each
   recording is measured at once: commands, image data, button signals, USB errors.
5. Asks after each recording whether the scanner behaved as usual.
6. Packs the recordings, `report.md`, `state.json` and the saved pictures the person ticked into one zip.

The tester itself never opens the scanner and sends it nothing: only the chosen program drives it. Nothing is sent over the
internet. The installed program is not changed on disk; a copy of it, which may share its settings and licence, signed ad hoc so that macOS lets the recorder in, is kept
with the recordings in `~/OptiScan Scanner Tester`. A closed window loses nothing: choosing the same scanner goes on with
the test that was not packed.

## Try it and build it

    .venv/bin/python -m tools.tester.server --pretend 1b00

shows every page at http://127.0.0.1:8150/ with a made-up scanner of that USB id. `zsh tools/tester/build.sh` makes the
application and its zip in `local/testerbuild`, for the kind of Mac it runs on.

## On Windows

There the scanning program is not copied: USBPcap, a driver the person installs once, records the USB traffic, and the person
opens the program and presses Finish the recording. USBPcap needs an administrator, so `windows.py` starts the tester once more for each recording
and Windows asks. It records the controller the scanner hangs on with every device on it, a keyboard too; `pcap.py` keeps only
the device whose descriptor is the scanner's, writes it in the format of `tools/usbtrace`, and the raw file is deleted at once.
The scanner's own driver stays as it is. `--pretend 1b00 --windows` shows these pages; `build_windows.py` and
`.github/workflows/tester.yml` build the program on GitHub.

## On a Mac

The application is not signed with an Apple developer certificate, so macOS refuses the first start: System Settings >
Privacy & Security > Open Anyway.

## The models

| USB id | Model | Chip | What is known | Source |
|---|---|---|---|---|
| 0807, 0c04, 0c07, 0c12, 0c13 | 7200, 7200i, 7200 v2, 7300, 7500i | GL842, GL843 | register tables, scans | SANE `genesys` |
| 0c3a, 0c3b | 7400, 7600i, each v1 (`0400`) and v2 (`0605`) | GL843, GL845 | scans | SANE, pyopticfilm |
| 130c, 130d | 8100, 8200i | GL845 | scans | SANE, pyopticfilm |
| 1824, 1825 | 8100 V2, newer 8200i | GL128 | scans | pyopticfilm; SANE the 1825 without infrared |
| 181f | 8300i SE, Ai | GL128 | the SE scans; the Ai is said to be the same machine with other software, its id is not confirmed | pyopticfilm, shops |
| 1422 | 135 | GL126 | everything here | `docs/protocol.md` |
| 1436 | 135i | GL128 | scans from VueScan recordings | pyopticfilm, Plustek's settings file |
| 182f | 9000i Ai | not known | a settings file that differs from the 8300i's in one value | Plustek's 135i package; the name from negaflow-scanner-sane |
| 1820 | no name found | not known | a settings file close to the 8300i's, 7200 dpi, infrared | Plustek's 135i package |
| 1406 | 120 | not known | a settings file: 10600 dpi sensor, infrared | Plustek's 135i package; the name from VueScan |
| 1b00 | 120 Pro | not known | nothing but the id and 5300 dpi optical; Plustek and SilverFast support it on macOS | VueScan's and SilverFast's pages |

Plustek's change list (2022-11-18) also names `1440` as a new board for the 120, while the settings file `1440` describes a
paper scanner; such a device is tested as unknown.

## Files

`plan.py` models, programs and the texts of the steps; `run.py` the state of a test, the check of a recording, the archive;
`mac.py` USB list, program copy and start; `windows.py` and `pcap.py` the same for Windows; `server.py` requests; `static/` the page; `entry.py` the window.
Tests: `tests/test_tester.py`.

## Not tried

With a real scanner and a real scanning program. SilverFast 9 was tried by one owner on a Mac (8200i, 2026-12-17): the
re-signed copy warned that its connection to LaserSoft was not secure, and the owner's SilverFast then showed a licence
error. The cause is not proved, but SilverFast is no longer offered on any system. VueScan may refuse to run as a copy too, or ask for its licence again. On Windows nothing was run with USBPcap yet. Linux is not supported.
