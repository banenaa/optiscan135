# Scanner test: OpticFilm 8200i (new)

- Written on it: OpticFilm 8200i Ai
- USB: 07b3:1825, version 0702, Film Scanner(A2M)
- Program: VueScan 9.8.60
- Tester: 0.7.0
- macos: 27.2.1
- mac: Mac17,8
- processor: Apple M5 Pro

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Read the state after switching on | done |  |  |  |  |  |  |
| Scan with no holder | done | 3618 | 35 MB | 212 | 0 |  | no |
| End VueScan in the middle of a scan | done | 3105 | 93 MB | 212 | 0 |  | yes |
| Read the state after that | done |  |  |  |  |  |  |
| Open VueScan after that | done | 6650 | 33 MB | 1758 | 0 |  | no |

## OptiScan's own driver

- Read the state after switching on: the scanner reads as "not started"  gpio=00 00b=21 016=33 017=04 030=00 034=00 001=00 002=00 003=8f 006=00 031=fe 032=df 033=1f 037=30 100=b0 101=4c
- Read the state after that: the scanner reads as "not started"  gpio=00 00b=21 016=33 017=04 030=00 034=00 001=00 002=00 003=8f 006=00 031=fe 032=df 033=1f 037=70 100=b0 101=4c

## Notes

- Scan with no holder: recorded 2 times; whole: usb-20261220-235834-noholder.log
- End VueScan in the middle of a scan: After the force quit the motor ran on for about 2 to 3 seconds and then stopped. The carriage did not go back. The light inside the scanner stayed on. No grinding or knocking. Then I switched the scanner off and on again, before "Read the state after that". When it came on I think I heard the carriage go back, but I am not sure.
