# Helping with the OpticFilm 135i (for the scanner's owner)

Thank you for helping. It takes your Plustek OpticFilm 135i, your Mac and about 40 minutes.
Nothing gets installed and nothing is sent anywhere by itself.

## Have ready

- The scanner connected to the Mac; Plustek's QuickScan Plus installed and working.
- The holder with a strip of colour negative film. I will see the pictures, so take ones you do
  not mind showing. Do not clean the film: dust and scratches are what is needed.
- 10 GB of free disk space (freed again afterwards).

## Start it

1. Save the file `optiscan-135i.sh` you were sent to the Downloads folder.
2. Open Terminal: press Cmd+Space, type `Terminal`, press Return.
3. Copy this line, paste it into the Terminal window (Cmd+V) and press Return:

       zsh ~/Downloads/optiscan-135i.sh

Everything else is written in that window. Keep it where you can see it.

## What happens

Four steps. Before each the program says what to press, and waits.

1. It asks you to switch the scanner off and on, then opens QuickScan Plus itself. You scan the
   strip as usual: Negative, 3600 dpi, 'Remove Scratch/ Dust' in Preference unticked. Save the
   pictures and quit QuickScan Plus from the menu QuickScan Plus > Quit.
2. The same with 'Remove Scratch/ Dust' ticked.
3. Scanner off and on again, a quick scan at 1200 dpi with the tick, then the Eject button on
   the scanner, then quit QuickScan Plus.
4. The last step is made by the new driver, not by QuickScan Plus: it repeats the scan of step 3
   by itself. You only put the holder in when the window asks, and wait. Then answer three
   questions (did the holder go in, did it sound like a scan, did it come out).

Mind:

- Do not open QuickScan Plus yourself: the program opens it.
- Quit QuickScan Plus from the menu QuickScan Plus > Quit (or Cmd+Q), not with the red button.
- If macOS asks whether Terminal may look into Documents or Desktop, allow it: that is how the
  saved pictures are found.

## If something goes wrong

- The holder is stuck or the scanner sounds wrong: switch the scanner off, wait half a minute,
  switch it on. It pushes the holder out when it starts.
- The program says no scan was recorded: press Return, the step is done again.
- The window was closed or everything hangs: run the same line again; it goes on from the step
  that is not done.
- Step 4 stopped before the end or was skipped: that is fine and a result too. Go through to
  the end and send the file.

## What to send

At the end a file `optiscan-135i-<date>.zip` (1 to 3 GB) is on your Desktop; the program shows
it in Finder. Upload it to any cloud (Google Drive, iCloud Drive, Dropbox, WeTransfer) and send
me the link. Then the folder `optiscan-135i-collect` in your home folder can go to the Trash.

In the file: the recordings of the program talking to the scanner, Plustek's settings files, the
pictures QuickScan Plus saved meanwhile, the model of your Mac and the version of macOS, your
answers. Nothing else of yours.
