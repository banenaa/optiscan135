# Scanner test: OpticFilm 135i

- Written on it: not said
- USB: 07b3:1436, version 0702, Film Scanner(A81)
- Program: QuickScan Plus 2.8.8.1
- Tester: 0.5.0
- macos: 27.3
- mac: Mac17,2
- processor: Apple M5

| Step | Result | Commands | Image data | Button signals | USB errors | Infrared | Odd |
|---|---|---|---|---|---|---|---|
| Start the scanner afresh | done |  |  |  |  |  |  |
| Open and close the program | done | 124 | 0 MB | 0 | 1 |  | no |
| Scan at 3600 dpi | done | 6359 | 1150 MB | 0 | 1 | no | no |
| Scan with infrared | done | 11316 | 2299 MB | 0 | 1 | toggle 1 | no |
| Preview with infrared | done | 3532 | 0 MB | 0 | 1 | no | no |
| Scan at 1200 dpi | done | 7044 | 130 MB | 0 | 1 | no | no |
| Scan at 7200 dpi | done | 13262 | 4585 MB | 0 | 1 | no | no |
| Scan black-and-white film | done | 15559 | 4529 MB | 0 | 1 | toggle 1 | no |
| Scan mounted slides | done | 5860 | 253 MB | 0 | 1 | no | no |
| Scan at other resolutions | done | 12832 | 2171 MB | 0 | 1 | no | no |
| Scan with an empty holder | done | 4429 | 130 MB | 0 | 1 | no | no |
| Cancel a scan | done | 4428 | 222 MB | 0 | 1 |  | no |
| Press the buttons | done | 4917 | 0 MB | 8 | 0 |  | no |

## Notes

- Preview with infrared: My version of QuickScan Plus does not offer a preview option; “Scan” is the only choice.
- Preview with infrared, the tester: Infrared did not switch on in this recording: the scanner was never told to use its infrared light. Open Preference again and look whether Remove Scratch/ Dust is still ticked; a scan with infrared takes clearly longer than one without. Some versions of QuickScan Plus never switch infrared on: if it fails a second time, keep the recording and write so in the note. VueScan does switch it on; its free trial is enough for the test.
- Scan black-and-white film: Film type is KE 06 5553, or Eastman Double-X 5222.
- Scan at other resolutions: 600,1800,2400. I don’t know how to do anything except scan the full strip. I tried to scan a single frame also, but am not sure it worked.
- Scan with an empty holder: Received an error dialog saying “Auto-multicrop failed? Do you want to discard this scan?” I chose no, deleted all but one frame, and clicked OK.
- Press the buttons: Eject, Positive, Negative, Custom, Power. After pressing Eject, the holder ejected and the scanner would not respond further, so I re-inserted the holder and pressed Positive, Negative, Custom, and Power at 5-sec intervals. Note: I have not programmed any of the buttons in the scanner prefs.
