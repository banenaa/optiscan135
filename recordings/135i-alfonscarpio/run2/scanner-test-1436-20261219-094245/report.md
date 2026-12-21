# Scanner test: OpticFilm 135i

- Written on it: not said
- USB: 07b3:1436, version 0702, Film Scanner(A81)
- Program: QuickScan Plus
- Tester: 0.5.1
- windows: 10.0.26300
- processor: Intel64 Family 6 Model 142 Stepping 10, GenuineIntel

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Open and close the program | done | 814 | 0 MB | 1 | 0 |  | no |
| Scan at 7200 dpi | done | 34511 | 3762 MB | 0 | 0 | no | no |
| Scan a panorama | done | 1462 | 126 MB | 1 | 0 | no | no |
| Scan at other resolutions | done | 10371 | 1085 MB | 0 | 0 | no | no |
| Scan with an empty holder | done | 2882 | 129 MB | 1 | 0 | no | no |
| Cancel a scan | done | 3054 | 246 MB | 1 | 0 |  | no |

## Notes

- Scan a panorama: I use standard 35 mm holder that I cut the central bars to have a one big central space. Quickscan do not have a panorama option and do not detect the panorama. It cut the panorama in 6 35 mm frames
- Scan a panorama: recorded 2 times; whole: usb-20261219-093142-panorama.log
- Scan at other resolutions: 600 -1800 -2400 dpi
- Scan at other resolutions: recorded 3 times; whole: usb-20261219-093447-ladder.log
