OptiScan Scanner Tester for Windows (test version)

1. Unzip the whole folder and start "OptiScan Scanner Tester.exe".
   Windows may warn that the program is not known, because it is not signed:
   press More info, then Run anyway.
2. Follow the steps in the window. It will ask you to install USBPcap,
   a free recorder for USB, and to restart Windows once.
3. At each recording Windows asks whether the tester may make changes:
   answer Yes. The recorder needs it.

You do not have to change the scanner's driver. Keep the one that works with
QuickScan Plus or VueScan. Do not use SilverFast for the test: the test may
upset its licence.

USBPcap listens to every device on the scanner's USB controller, which can
include a keyboard. The tester keeps only what the scanner sent and received
and deletes the rest before anything is packed. Nothing is sent by itself.

This version has not been tried with a real scanner yet. Please tell us how
it went: https://github.com/sasha-nordiclab/optiscan135/issues
