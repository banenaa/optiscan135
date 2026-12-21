# Scanner test: OpticFilm 8200i (new)

- Written on it: OpticFilm 8200i Ai
- USB: 07b3:1825, version 0702, Film Scanner(A2M)
- Program: VueScan 9.8.60
- Tester: 0.6.1
- macos: 27.2.1
- mac: Mac17,8
- processor: Apple M5 Pro

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Open and close the program | skipped | 69 | 0 MB | 0 | 0 |  |  |
| Scan at 3600 dpi | done | 3514 | 221 MB | 196 | 0 |  | no |
| Scan with infrared | done | 7671 | 441 MB | 643 | 0 |  | no |
| Scan at 1200 dpi | done | 3135 | 33 MB | 223 | 0 |  | no |
| Scan at 7200 dpi | done | 3099 | 844 MB | 205 | 0 |  | no |
| Scan as positive | done | 3192 | 33 MB | 212 | 0 |  | no |
| Scan with multi-exposure | done | 5433 | 59 MB | 399 | 0 |  | no |
| Scan at other resolutions | done | 6493 | 166 MB | 649 | 0 |  | no |
| Scan with an empty holder | done | 4002 | 8 MB | 229 | 0 |  | no |
| Cancel a scan | done | 3058 | 65 MB | 208 | 1 |  | no |
| Press the buttons | skipped | 70 | 0 MB | 0 | 0 |  |  |

## Notes

- Open and close the program: recorded 5 times; whole: none
- Scan at 3600 dpi: recorded 10 times; whole: usb-20261220-161714-plain.log
- Scan with infrared: recorded 3 times; whole: usb-20261220-163627-infrared.log
- Scan with an empty holder: recorded 5 times; whole: usb-20261220-164735-empty.log
- Press the buttons: recorded 2 times; whole: none
