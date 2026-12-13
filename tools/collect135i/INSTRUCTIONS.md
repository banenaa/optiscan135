# Как помочь с OpticFilm 135i (инструкция для владельца сканера)

Спасибо, что согласились помочь. Нужны ваш сканер Plustek OpticFilm 135i, ваш Mac и около
40 минут. Ничего устанавливать не придётся, и ничего само никуда не отправляется.

## Что приготовить

- Сканер подключён к Mac, программа QuickScan Plus от Plustek установлена и работает.
- Рамка с полоской цветной негативной плёнки. Кадры увижу я, так что возьмите те, которые
  не жалко показать. Плёнку не чистите: пыль и царапины как раз нужны.
- 10 ГБ свободного места на диске (потом освободится).

## Как запустить

1. Сохраните присланный файл `optiscan-135i.sh` в папку «Загрузки».
2. Откройте программу «Терминал»: нажмите Cmd+Пробел, наберите `Terminal`, нажмите Return.
3. Скопируйте эту строку, вставьте её в окно Терминала (Cmd+V) и нажмите Return:

       zsh ~/Downloads/optiscan-135i.sh

Дальше всё написано в этом окне, по-русски. Держите его на виду.

## Что будет происходить

Программа проведёт вас через четыре шага. Перед каждым она пишет, что нажать, и ждёт.

1. Попросит выключить и включить сканер, потом сама откроет QuickScan Plus. Вы сканируете
   полоску как обычно: Negative, 3600 dpi, галочка «Remove Scratch/ Dust» в Preference снята.
   Сохраняете кадры и закрываете QuickScan Plus через меню QuickScan Plus > Quit.
2. То же самое, но галочка «Remove Scratch/ Dust» поставлена.
3. Снова выключить и включить сканер, быстрый скан на 1200 dpi с галочкой, в конце нажать
   кнопку Eject на сканере и закрыть QuickScan Plus.
4. Последний шаг делает уже не QuickScan Plus, а новый драйвер: он сам повторяет скан из
   шага 3. От вас нужно только вставить рамку, когда окно попросит, и подождать. Потом
   ответить на три вопроса (въехала ли рамка, было ли похоже на скан, выехала ли она).

Важно:

- QuickScan Plus сами не открывайте: её открывает программа.
- Закрывать QuickScan Plus надо через меню QuickScan Plus > Quit (или Cmd+Q), а не крестиком.
- Если macOS спросит, можно ли Терминалу смотреть в «Документы» или на рабочий стол,
  разрешите: так программа находит сохранённые кадры.

## Если что-то пошло не так

- Рамка застряла или сканер странно шумит: выключите сканер, подождите полминуты, включите.
  При включении он сам выталкивает рамку.
- Программа пишет, что скан не записался: нажмите Return, шаг повторится.
- Закрыли окно или всё зависло: запустите ту же строку ещё раз, программа продолжит с того
  шага, который не доделан.
- Четвёртый шаг остановился раньше конца или был пропущен: это нормально, это тоже результат.
  Доведите программу до конца и пришлите файл.

## Что прислать

В конце на рабочем столе появится файл `optiscan-135i-<дата>.zip` (1–3 ГБ), программа сама
покажет его в Finder. Загрузите его в любое облако (Google Диск, iCloud Drive, Яндекс Диск,
Dropbox) и пришлите мне ссылку. После этого папку `optiscan-135i-collect` в вашей домашней
папке можно выбросить в Корзину.

В файле: записи обмена программы со сканером, файлы настроек Plustek, кадры, сохранённые
QuickScan Plus за это время, модель вашего Mac и версия macOS, ваши ответы на вопросы.
Больше ничего вашего туда не попадает.

---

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
