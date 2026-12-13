# Collecting data from an OpticFilm 135i

The driver does not work with the 135i: nobody who writes it has one (docs/protocol.md, "The 135i
in the vendor driver of 2025"). This kit is for somebody who owns a 135i and a Mac and is willing
to help, however little they know about computers. In four steps it

1. records how Plustek's own QuickScan Plus drives their scanner at 3600 from a cold start
   without dust removal,
2. at 3600 with it (the infrared),
3. at 1200 with it from a cold start, with the eject,
4. has this driver send the recording of step 3 to the scanner again by itself
   (`optiscan/replay.py`; docs/protocol.md, "A recording sent again"): the first time this
   driver moves a 135i and lights its infrared,

and leaves one archive on their Desktop.

## Build and give

    zsh tools/collect135i/build.sh

makes `local/build/optiscan-135i.sh`, one file of 10 MB: `collect.sh` with the recorder
(`tools/usbtrace`, built for Intel and Apple silicon) and `optiscan-replay` (the replay made
stand-alone with PyInstaller) inside, and copies `INSTRUCTIONS.md` beside it as
`optiscan-135i-instructions.md`. Send the owner both: the instructions say what to prepare, the
one line to paste into Terminal (`zsh ~/Downloads/optiscan-135i.sh`), what the four steps are,
what to do when something goes wrong and what to send back. In Russian and in English; the
script itself speaks Russian on a Mac set to Russian and English otherwise (`--lang en|ru`).

Where step 4 runs depends on the libusb packed in (the build says which). With `libusb-package`
in the build's Python (`local/appbuild/venv/bin/pip install libusb-package`): Apple silicon,
macOS 11 or newer. With Homebrew's: this macOS or newer only. Where it does not run (an Intel
Mac) the kit records and skips step 4.

## What the owner meets

- A page that says what will happen and what goes into the archive; Return to begin.
- Plain messages, each with what to do, when QuickScan Plus is not installed, is open, the
  scanner is not connected, the scanner is a 135, or the disk has less than 10 GB free.
- "Switch the scanner off": the script watches the USB bus, counts 30 seconds itself, asks for
  the scanner to be switched on and goes on when it is back.
- Three recorded steps. Each lists what to set in QuickScan Plus, opens it, waits until it is
  quit, and says whether a scan was recorded; if not, Return repeats the step.
- Step 4: the holder out, Return, the holder in when the window says so, wait; then three
  questions about what the holder did. A replay that stops says so and how to get the holder out.
- Run again after a closed window or a crash, it goes on from the first step not yet recorded.
- The pictures QuickScan Plus saved meanwhile are found by themselves (new image files in
  Documents, Pictures and Desktop), the archive is packed and shown in Finder.

## What it does on their Mac

- Makes the folder `~/optiscan-135i-collect`: the recorder, a copy of QuickScan Plus signed ad
  hoc so that it loads the recorder, and the recordings. The installed program is not touched.
- In steps 1 to 3 only Plustek's program talks to the scanner; the recorder writes down every
  USB transfer and changes none. In step 4 `optiscan-replay` sends the scanner what step 3
  recorded, without the flash requests. Nothing is installed, nothing is sent anywhere.

## What comes back

`optiscan-135i-<date>.zip`, 1 to 3 GB:

- `usb-*-<step>.log` and `.log.bulk`: the recordings, in the format of `tools/usbtrace/README.md`
  (registers, motor commands, the flash replies, raw lines of both lights).
- `ours-*-cold-dust-1200.log`, `.log.bulk`, `.log.json`: what our driver sent and read in step 4,
  in the same format, and its summary (where it stopped, which reads differed).
- `vendor-settings/`: Plustek's settings files; `vendor-support/`: the driver's own log and
  calibration files from `~/Library/Application Support/Plustek`.
- `vendor-pictures/`: what QuickScan Plus saved during the run.
- `facts.txt`, `usb-device.txt`: versions of macOS and of Plustek's program, the model of the
  Mac, the scanner's USB description. `notes.txt`: what the owner typed after each step.

## Other ways to run it

`--check` looks and starts nothing; `--pack` packs what there is; `--extra <name>` records one
more session; `--replay <step>` sends a recorded step again; `--vendor <folder>`, `--any-model` (a 135, for trying the kit), `--no-power-cycle`,
`--keep-mb N`. From the repository `zsh tools/collect135i/collect.sh` needs `libusbtrace.dylib`
beside it; the built file carries its own.

## Tried

On 2026-12-13, against stand-ins on an Apple silicon Mac: the recorder loads into a program and
wraps the USB interface, the steps run to the archive, an archive over 4 GB packs, the replay
sends the vendor's strip at 3600 from the 135 to a stand-in scanner transfer for transfer.
Not tried: with a vendor program and a scanner; the replay on a scanner; the wait for the scanner
to be switched off and on. The names of the controls in QuickScan Plus are from the 135i's guide.
