# Scanner test: OpticFilm 135i

- Written on it: not said
- USB: 07b3:1436, version 0702, Film Scanner(A81)
- Program: OptiScan's own driver (trial) 0.6.0
- Tester: 0.6.0
- macos: 26.7.3
- mac: MacBookPro16,1
- processor: Intel(R) Core(TM) i9-9980HK CPU @ 2.40GHz

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Read the scanner's state | done |  |  |  |  |  |  |
| Start, take the holder in, bring it out | done |  |  |  |  |  | yes |
| Scan at 1200 dpi | skipped |  |  |  |  |  |  |
| Scan at 3600 dpi | skipped |  |  |  |  |  |  |
| Scan with infrared | skipped |  |  |  |  |  |  |

## OptiScan's own driver

- Read the scanner's state: the scanner reads as "cold"  gpio=00 037=15 031=ff 032=c2 100=70 101=40 001=00 002=00 003=8f 009=00 033=06
- Start, take the holder in, bring it out: the scanner reads as "warm, holder"  gpio=01 037=95 031=77 032=1f 100=f0 101=f8 001=22 002=18 003=00 009=00 033=8e
- Start, take the holder in, bring it out, start: done, 1.1 s, then "started" (own-moves-20261219-185026-start)
- Start, take the holder in, bring it out, load: done, 5.0 s, then "loaded" (own-moves-20261219-185101-load)
- Start, take the holder in, bring it out, quit: done, 1.8 s, then "warm, holder" (own-moves-20261219-185117-quit)
- Start, take the holder in, bring it out, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-moves-20261219-185133-start)
- Start, take the holder in, bring it out, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-moves-20261219-185158-load)
- Start, take the holder in, bring it out, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-moves-20261219-185255-load)
- Start, take the holder in, bring it out, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-moves-20261219-185300-load)
- Scan at 1200 dpi: the scanner reads as "warm, holder"  gpio=01 037=95 031=77 032=1f 100=f0 101=f8 001=22 002=18 003=00 009=00 033=8e
- Scan at 1200 dpi, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-low-20261219-185346-start)
- Scan at 1200 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-low-20261219-185358-load)
- Scan at 1200 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-low-20261219-185406-load)
- Scan at 1200 dpi, scan:1200: refused, 0.0 s, then "None": the scanner is not where `scan` starts from (loaded): it reads as "warm, holder" (own-low-20261219-185409-scan)
- Scan at 1200 dpi, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "warm, holder" (own-low-20261219-185414-quit)
- Scan at 3600 dpi: the scanner reads as "warm, holder"  gpio=01 037=95 031=77 032=1f 100=f0 101=f8 001=22 002=18 003=00 009=00 033=8e
- Scan at 3600 dpi, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-plain-20261219-185449-start)
- Scan at 3600 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-plain-20261219-185501-load)
- Scan at 3600 dpi, scan:3600: refused, 0.0 s, then "None": the scanner is not where `scan` starts from (loaded): it reads as "warm, holder" (own-plain-20261219-185505-scan)
- Scan at 3600 dpi, eject: refused, 0.0 s, then "None": the scanner is not where `eject` starts from (loaded, after scan): it reads as "warm, holder" (own-plain-20261219-185507-eject)
- Scan with infrared: the scanner reads as "warm, holder"  gpio=01 037=95 031=77 032=1f 100=f0 101=f8 001=22 002=18 003=00 009=00 033=8e
- Scan with infrared, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-infrared-20261219-185520-start)
- Scan with infrared, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-infrared-20261219-185532-load)
- Scan with infrared, infrared: refused, 0.0 s, then "None": the scanner is not where `infrared` starts from (loaded): it reads as "warm, holder" (own-infrared-20261219-185535-infrared)
- Scan with infrared, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "warm, holder" (own-infrared-20261219-185538-quit)

## Notes

- Start, take the holder in, bring it out: No the strip is not taken in by the scanner and there is no sound. nothing happens.
