# Scanner test: OpticFilm 135i

- Written on it: not said
- USB: 07b3:1436, version 0702, Film Scanner(A81)
- Program: OptiScan's own driver (trial) 0.6.1
- Tester: 0.6.1
- macos: 26.7.3
- mac: MacBookPro16,1
- processor: Intel(R) Core(TM) i9-9980HK CPU @ 2.40GHz

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Read the scanner's state | done |  |  |  |  |  |  |
| Start, take the holder in, bring it out | skipped |  |  |  |  |  |  |
| Scan at 1200 dpi | done |  |  |  |  |  | no |
| Scan at 3600 dpi | done |  |  |  |  |  | no |
| Scan with infrared | skipped |  |  |  |  |  |  |

## OptiScan's own driver

- Read the scanner's state: the scanner reads as "cold"  gpio=00 037=15 031=ff 032=c2 100=70 101=40 001=00 002=00 003=8f 009=00 033=06
- Start, take the holder in, bring it out: the scanner reads as "other" reg 0x101 = d8 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first gpio=01 037=15 031=77 032=1d 100=f0 101=d8 001=22 002=08 003=00 009=00 033=8e
- Start, take the holder in, bring it out, start: done, 1.1 s, then "started" (own-moves-20261220-154325-start)
- Start, take the holder in, bring it out, load: stopped, 2.1 s, then "loaded": load, forward: reg 0x101 is f8 after the move, the vendor traces have f0 (own-moves-20261220-154337-load)
- Start, take the holder in, bring it out, quit: stopped, 0.0 s, then "other": sensors: reg 0x032 reads 1d, the vendor traces have 05 (own-moves-20261220-154357-quit)
- Start, take the holder in, bring it out, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder in, started, holder): it reads as "other": reg 0x101 = d8 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-moves-20261220-154430-load)
- Start, take the holder in, bring it out, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder in, started, holder): it reads as "other": reg 0x101 = d8 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-moves-20261220-154443-load)
- Start, take the holder in, bring it out, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "other": reg 0x101 = d8 (with reg 0x37 = 15) is on no recording of a start; switch the scanner off and on first (own-moves-20261220-154454-quit)
- Scan at 1200 dpi: the scanner reads as "other" gpio 00 and reg 0x37 = 75 are on no recording of a start gpio=00 037=75 031=77 032=9f 100=f0 101=f8 001=22 002=18 003=00 009=00 033=8e
- Scan at 1200 dpi, start: done, 1.1 s, then "started" (own-low-20261220-154618-start)
- Scan at 1200 dpi, load: done, 3.3 s, then "loaded" (own-low-20261220-154638-load)
- Scan at 1200 dpi, scan:1200: done, 62.4 s, then "after scan", 12073 lines of 12073 (own-low-20261220-154647-scan)
- Scan at 1200 dpi, quit: done, 1.8 s, then "warm, holder" (own-low-20261220-154754-quit)
- Scan at 3600 dpi: the scanner reads as "other" regs 0x32 = 9f and 0x101 = f8 together are on no recording gpio=00 037=35 031=f7 032=9f 100=f0 101=f8 001=22 002=18 003=00 009=00 033=8e
- Scan at 3600 dpi, start: done, 1.1 s, then "started" (own-plain-20261220-154912-start)
- Scan at 3600 dpi, load: done, 3.3 s, then "loaded" (own-plain-20261220-154929-load)
- Scan at 3600 dpi, scan:3600: done, 153.9 s, then "after scan", 36219 lines of 36219 (own-plain-20261220-154941-scan)
- Scan at 3600 dpi, eject: done, 0.9 s, then "other" (own-plain-20261220-155227-eject)
- Scan with infrared: the scanner reads as "other" a holder is at the slot of a scanner just switched on: no recording of a 135i starts that way; pull the holder out, start, then push it in gpio=01 037=15 031=ff 032=c6 100=f0 101=48 001=00 002=00 003=8f 009=00 033=06
- Scan with infrared, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder in, started, holder): it reads as "other": a holder is at the slot of a scanner just switched on: no recording of a 135i starts that way; pull the holder out, start, then push it in (own-infrared-20261220-155349-load)
- Scan with infrared, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder in, started, holder): it reads as "other": a holder is at the slot of a scanner just switched on: no recording of a 135i starts that way; pull the holder out, start, then push it in (own-infrared-20261220-155400-load)
- Scan with infrared, start: done, 1.1 s, then "started" (own-infrared-20261220-155457-start)
- Scan with infrared, load: stopped, 2.1 s, then "loaded": load, forward: reg 0x101 is f8 after the move, the vendor traces have f0 (own-infrared-20261220-155509-load)
- Scan with infrared, infrared: stopped, 0.1 s, then "other": scan set-up: reg 0x032 reads 9f, the vendor traces have b7 or 97 (own-infrared-20261220-155517-infrared)
- Scan with infrared, infrared: refused, 0.0 s, then "None": the scanner is not where `infrared` starts from (loaded): it reads as "other": regs 0x32 = 9f and 0x101 = dc together are on no recording (own-infrared-20261220-155551-infrared)
- Scan with infrared, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "other": regs 0x32 = 9f and 0x101 = dc together are on no recording (own-infrared-20261220-155558-quit)
- Scan with infrared, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "other": regs 0x31 = ff and 0x100 = 70 are on no recording of an idle scanner (own-infrared-20261220-155627-quit)
- Scan with infrared, start: done, 1.1 s, then "started" (own-infrared-20261220-155724-start)
- Scan with infrared, load: done, 3.2 s, then "loaded" (own-infrared-20261220-155741-load)
- Scan with infrared, infrared: stopped, 5.0 s, then "other": white lines: reg 0x100 reads f1, the vendor traces have f0 (own-infrared-20261220-155750-infrared)
- Scan with infrared, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "other": regs 0x32 = 9d and 0x101 = dc together are on no recording (own-infrared-20261220-155902-quit)
- Scan with infrared, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "other": regs 0x32 = bd and 0x101 = dc together are on no recording (own-infrared-20261220-155912-quit)
- Scan with infrared, start: refused, 0.0 s, then "None": the scanner is not where `start` starts from (cold, warm, warm, holder): it reads as "other": a holder is at the slot of a scanner just switched on: no recording of a 135i starts that way; pull the holder out, start, then push it in (own-infrared-20261220-160009-start)
- Scan with infrared, load: refused, 0.0 s, then "None": the scanner is not where `load` starts from (started, started, holder in, started, holder): it reads as "other": a holder is at the slot of a scanner just switched on: no recording of a 135i starts that way; pull the holder out, start, then push it in (own-infrared-20261220-160014-load)
- Scan with infrared, quit: refused, 0.0 s, then "None": the scanner is not where `quit` starts from (started, loaded, after scan): it reads as "other": a holder is at the slot of a scanner just switched on: no recording of a 135i starts that way; pull the holder out, start, then push it in (own-infrared-20261220-160021-quit)
