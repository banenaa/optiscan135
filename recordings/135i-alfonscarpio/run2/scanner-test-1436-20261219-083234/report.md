# Scanner test: OpticFilm 135i

- Written on it: not said
- USB: 07b3:1436, version 0702, Film Scanner(A81)
- Program: VueScan 9.8.60.08
- Tester: 0.5.1
- windows: 10.0.26300
- processor: Intel64 Family 6 Model 142 Stepping 10, GenuineIntel

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Open and close the program | done | 141 | 0 MB | 0 | 0 |  | no |
| Scan at 3600 dpi | done | 6224 | 115 MB | 1 | 0 | no | no |
| Preview with infrared | done | 4122 | 14 MB | 1 | 0 | toggle 1 | no |
| Scan with two exposures | done | 13742 | 29 MB | 1 | 0 | no | no |

## Notes

- Scan at 3600 dpi: preview 600 dpi and scan at 3600 dpi
- Scan at 3600 dpi: recorded 2 times; whole: usb-20261219-082217-plain.log
- Preview with infrared: preview 600 dpi. In the image preview I see that the infrarred dust removal have been used
- Scan with two exposures: Preview 600 dpi Scan 1200 dpi Exposute 1.781 Scan 1200 dpi Exposure 3,6
