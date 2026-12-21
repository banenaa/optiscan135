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
| Start, take the holder in, bring it out | done |  |  |  |  |  | no |
| Scan at 1200 dpi | skipped |  |  |  |  |  |  |
| Scan at 3600 dpi | skipped |  |  |  |  |  |  |
| Scan with infrared | skipped |  |  |  |  |  |  |

## OptiScan's own driver

- Read the scanner's state: the scanner reads as "cold"  gpio=00 037=15 031=ff 032=c2 100=70 101=40 001=00 002=00 003=8f 009=00 033=06
- Start, take the holder in, bring it out: the scanner reads as "other" reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first gpio=00 037=15 031=7f 032=1b 100=70 101=f0 001=22 002=18 003=00 009=00 033=8e
- Start, take the holder in, bring it out, start: done, 1.1 s, then "started" (own-moves-20261219-183425-start)
- Start, take the holder in, bring it out, load: done, 10.4 s, then "loaded" (own-moves-20261219-183439-load)
- Start, take the holder in, bring it out, quit: done, 1.8 s, then "warm, holder" (own-moves-20261219-183458-quit)
- Start, take the holder in, bring it out, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-moves-20261219-183514-start)
- Scan at 1200 dpi: the scanner reads as "other" regs 0x32 = 07 and 0x101 = d8 together are on no recording gpio=01 037=15 031=f7 032=07 100=f0 101=d8 001=22 002=78 003=00 009=00 033=8e
- Scan at 1200 dpi, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-low-20261219-183542-start)
- Scan at 1200 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "other": reg 0x101 = f0 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-low-20261219-183555-load)
- Scan at 1200 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "warm, holder" (own-low-20261219-183609-load)
- Scan at 1200 dpi, scan:1200: refused, 0.0 s, then "None": the scanner is not where `scan` starts from (loaded): it reads as "warm, holder" (own-low-20261219-183649-scan)
- Scan at 1200 dpi, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "warm, holder" (own-low-20261219-183659-quit)
- Scan at 1200 dpi, start: done, 1.1 s, then "started" (own-low-20261219-183823-start)
- Scan at 1200 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "other": regs 0x32 = 07 and 0x101 = d8 together are on no recording (own-low-20261219-183838-load)
- Scan at 3600 dpi: the scanner reads as "other" regs 0x32 = 07 and 0x101 = d8 together are on no recording gpio=01 037=15 031=f7 032=07 100=f0 101=d8 001=22 002=78 003=00 009=00 033=8e
- Scan at 3600 dpi, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "started" (own-plain-20261219-183909-start)
- Scan at 3600 dpi, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "other": regs 0x32 = 07 and 0x101 = d8 together are on no recording (own-plain-20261219-183923-load)
- Scan with infrared: the scanner reads as "other" regs 0x32 = 07 and 0x101 = d8 together are on no recording gpio=01 037=95 031=f7 032=07 100=f0 101=d8 001=22 002=78 003=00 009=00 033=8e
- Scan with infrared, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "started" (own-infrared-20261219-183946-start)
- Scan with infrared, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder): it reads as "other": regs 0x32 = 07 and 0x101 = d8 together are on no recording (own-infrared-20261219-183955-load)
