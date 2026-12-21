# Scanner test: OpticFilm 8200i (new)

- Written on it: not said
- USB: 07b3:1825, version 0702, Film Scanner(A2M)
- Program: OptiScan's own driver (trial) 0.7.2
- Tester: 0.7.2
- macos: 27.2.1
- mac: Mac17,8
- processor: Apple M5 Pro

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Read the scanner's state | done |  |  |  |  |  |  |
| Scan a preview | done |  |  |  |  |  | no |
| Scan at 1200 dpi | done |  |  |  |  |  | no |
| Scan and stop early | done |  |  |  |  |  | no |
| Scan at 3600 dpi | done |  |  |  |  |  | no |
| Scan with infrared | done |  |  |  |  |  | no |

## OptiScan's own driver

- Read the scanner's state: the scanner reads as "not started"  gpio=00 00b=21 016=33 017=04 030=00 034=00 001=00 002=00 003=8f 006=00 031=fe 032=df 033=1f 037=70 100=b0 101=4c
- Scan a preview: the scanner reads as "ready"  gpio=01 00b=4c 016=27 017=0c 030=6f 034=80 001=22 002=30 003=00 006=f0 031=7e 032=f6 033=07 037=b0 100=b0 101=f8
- Scan a preview, start8200: done, 0.0 s, then "ready" (own-preview-20261221-214203-8200i-start)
- Scan a preview, scan8200:600: done, 10.6 s, then "ready", 605 lines of 605 (own-preview-20261221-214225-8200i-scan)
- Scan at 1200 dpi: the scanner reads as "ready"  gpio=01 00b=4c 016=27 017=0c 030=6f 034=80 001=22 002=30 003=00 006=f0 031=7e 032=f6 033=07 037=b0 100=b0 101=f8
- Scan at 1200 dpi, scan8200:1200: done, 13.6 s, then "ready", 1147 lines of 1147 (own-low-20261221-214313-8200i-scan)
- Scan and stop early: the scanner reads as "ready"  gpio=01 00b=4c 016=27 017=0c 030=6f 034=80 001=22 002=30 003=00 006=f0 031=7e 032=f6 033=07 037=b0 100=b0 101=e8
- Scan and stop early, scan8200:cancel: done, 12.7 s, then "ready", 859 lines of 3439: ended on purpose (own-cancel-20261221-214358-8200i-scan)
- Scan and stop early, start8200: refused, 0.0 s, then "None": the scanner reads as "ready"; this starts from not started (own-cancel-20261221-214456-8200i-start)
- Scan and stop early, scan8200:cancel: ended, 10.3 s, then "ready", 456 lines of 3439: cancelled in the pass (own-cancel-20261221-214501-8200i-scan)
- Scan and stop early, scan8200:cancel: done, 12.8 s, then "ready", 859 lines of 3439: ended on purpose (own-cancel-20261221-214546-8200i-scan)
- Scan at 3600 dpi: the scanner reads as "ready"  gpio=01 00b=4c 016=27 017=0c 030=6f 034=80 001=22 002=30 003=00 006=f0 031=7e 032=f6 033=07 037=b0 100=b0 101=f8
- Scan at 3600 dpi, scan8200:3600: done, 28.0 s, then "ready", 3439 lines of 3439 (own-plain-20261221-214613-8200i-scan)
- Scan with infrared: the scanner reads as "ready"  gpio=01 00b=4c 016=27 017=0c 030=6f 034=80 001=22 002=30 003=00 006=f0 031=7e 032=f6 033=07 037=b0 100=b0 101=f8
- Scan with infrared, scan8200:infrared: done, 28.0 s, then "ready", 3439 lines of 3439 (own-infrared-20261221-214651-8200i-infrared)
