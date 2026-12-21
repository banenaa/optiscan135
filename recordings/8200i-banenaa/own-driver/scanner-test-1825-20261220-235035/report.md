# Scanner test: OpticFilm 8200i (new)

- Written on it: not said
- USB: 07b3:1825, version 0702, Film Scanner(A2M)
- Program: OptiScan's own driver (trial) 0.7.0
- Tester: 0.7.0
- macos: 27.2.1
- mac: Mac17,8
- processor: Apple M5 Pro

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Read the scanner's state | done |  |  |  |  |  |  |
| Start and read the dark | skipped |  |  |  |  |  |  |
| Scan a preview | skipped |  |  |  |  |  |  |
| Scan at 1200 dpi | skipped |  |  |  |  |  |  |
| Scan and stop early | skipped |  |  |  |  |  |  |
| Scan at 3600 dpi | skipped |  |  |  |  |  |  |
| Scan with infrared | skipped |  |  |  |  |  |  |
| Scan with no holder | skipped |  |  |  |  |  |  |

## OptiScan's own driver

- Read the scanner's state: the scanner reads as "not started"  gpio=00 00b=21 016=33 017=04 030=00 034=00 001=00 002=00 003=8f 006=00 031=fe 032=df 033=1f 037=70 100=b0 101=4c
- Start and read the dark: the scanner reads as "not started"  gpio=00 00b=21 016=33 017=04 030=00 034=00 001=00 002=00 003=8f 006=00 031=fe 032=df 033=1f 037=70 100=b0 101=4c
- Start and read the dark, start8200: done, 0.0 s, then "ready" (own-dark-20261220-234418-8200i-start)
- Start and read the dark, dark8200: done, 1.3 s, then "away" (own-dark-20261220-234437-8200i-dark)
