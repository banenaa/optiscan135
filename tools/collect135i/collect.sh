#!/bin/zsh
# Collection kit for an OpticFilm 135i: records what Plustek's own QuickScan Plus sends to the
# scanner and reads from it (tools/usbtrace) during three guided scans, then has this driver send
# the third recording to the scanner again by itself (optiscan/replay.py) and packs the recordings,
# the log and data of that run, the vendor's settings and the saved pictures into one archive on
# the Desktop.
#
# Given to the scanner's owner as one file with the recorder inside (tools/collect135i/build.sh).
# usage: zsh collect.sh                 the guided run; run again, it goes on where it stopped
#        zsh collect.sh --check         look only: the vendor program, the scanner, the disk
#        zsh collect.sh --extra LABEL   one more recorded session, then pack again
#        zsh collect.sh --replay LABEL  send the recording of that session again, then pack again
#        zsh collect.sh --pack          pack what was recorded so far
# options: --vendor DIR (the folder with "QuickScan Plus.app" and ScanApi.framework),
#          --any-model (do not insist on a 135i; for trying the kit on a 135),
#          --keep-mb N (image data kept per session, default 8192), --lang en|ru,
#          --no-power-cycle (do not ask for the scanner to be switched off and on first)
#
# In steps 1 to 3 only the vendor's program talks to the scanner. The installed program is not
# changed; a copy of it is made in the kit's folder and signed ad hoc so that it takes the recorder.
# In step 4 optiscan-replay sends what step 3 recorded: the vendor's own commands to this scanner.

set -u
SELF=${0:A}
if grep -q '^__RECORDER__$' "$SELF" 2>/dev/null; then   # the one-file kit: its folder is in the home
    KIT="$HOME/optiscan-135i-collect"
    mkdir -p "$KIT"
    sed -n '/^__RECORDER__$/,/^__REPLAY__$/p' "$SELF" | sed '1d;$d' | base64 -D >"$KIT/libusbtrace.dylib"
    sed '1,/^__REPLAY__$/d' "$SELF" | base64 -D >"$KIT/optiscan-replay"
    chmod +x "$KIT/optiscan-replay"
    sed -n 's/^# kit version: //p' "$SELF" >"$KIT/VERSION"
else
    KIT=${SELF:h}
fi
LIB="$KIT/libusbtrace.dylib"
REPLAY="$KIT/optiscan-replay"
OUT="$KIT/out"
COPY="$KIT/vendor-copy"
MODE=run; EXTRA=; VENDOR=; ANY=0; KEEP=8192; CYCLE=1
case "$(defaults read -g AppleLocale 2>/dev/null)" in ru*) LANG_=ru ;; *) LANG_=en ;; esac

while [ $# -gt 0 ]; do
    case "$1" in
        --check) MODE=check ;;
        --pack) MODE=pack ;;
        --extra) MODE=extra; EXTRA=${2:?--extra needs a label}; shift ;;
        --replay) MODE=replay; EXTRA=${2:?--replay needs the label of a recorded session}; shift ;;
        --vendor) VENDOR=${2:?--vendor needs a folder}; shift ;;
        --any-model) ANY=1 ;;
        --no-power-cycle) CYCLE=0 ;;
        --keep-mb) KEEP=${2:?--keep-mb needs a number}; shift ;;
        --lang) LANG_=${2:?--lang needs en or ru}; shift ;;
        -h|--help) sed -n '2,21p' "$SELF" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option $1 (see --help)" >&2; exit 2 ;;
    esac
    shift
done

t() { [ $LANG_ = ru ] && print -r -- "$2" || print -r -- "$1"; }   # English, Russian
say() { print -r -- "$@"; }
rule() { say; say "════════════════════════════════════════════════════════════════════════"; }
die() { say; say "✋ $*" >&2; say; exit 1; }
ask() { local a; print -n -- "$1 "; read -r a || a=; REPLY=$a; }

# ---- what is on this Mac ----------------------------------------------------------------------

find_vendor() {
    local d
    if [ -n "$VENDOR" ]; then
        [ -d "$VENDOR/QuickScan Plus.app" ] || die "no QuickScan Plus.app in $VENDOR"
        return
    fi
    for d in /Applications/Plustek/*(N/) "$HOME"/Applications/Plustek/*(N/); do
        [ -d "$d/QuickScan Plus.app" ] || continue
        [ -n "$(find "$d" -name 'ScanInfoVID_07B3_PID_1436*.plist' -print -quit 2>/dev/null)" ] || continue
        VENDOR=$d
    done
    [ -n "$VENDOR" ] || die "$(t "Plustek's program QuickScan Plus for the OpticFilm 135i is not installed on this Mac.
Install it (from the disc in the box or from plustek.com), scan one picture with it to see
that it works, and start this again." "На этом Mac не установлена программа Plustek QuickScan Plus для OpticFilm 135i.
Установите её (с диска из коробки или с plustek.com), отсканируйте в ней один кадр, чтобы
убедиться, что она работает, и запустите это снова.")"
}

# Product numbers of the Plustek devices on the bus, in hex, one per line.
scanner_products() {
    ioreg -p IOUSB -l -w0 2>/dev/null | awk '
        /\+-o / { vendor = ""; product = "" }
        /"idVendor" = /  { vendor = $NF }
        /"idProduct" = / { product = $NF }
        vendor == 1971 && product != "" { printf "%04x\n", product; vendor = ""; product = "" }'
}

scanner_there() {
    local found=" $(scanner_products | tr '\n' ' ')"
    case "$found" in *" 1436 "*) return 0 ;; *" 1422 "*) [ $ANY = 1 ]; return ;; esac
    return 1
}

vendor_running() { ps -axo comm= | grep -q -i '[Q]uickScan'; }

check() {
    [ "$(uname -s)" = Darwin ] || die "this kit is for macOS"
    [ -s "$LIB" ] || die "libusbtrace.dylib is missing in $KIT"
    xattr -d com.apple.quarantine "$LIB" "$REPLAY" 2>/dev/null
    find_vendor
    local found; found=$(scanner_products | tr '\n' ' ')
    local free; free=$(df -g "$KIT" | awk 'NR == 2 { print $4 }')
    if [ $MODE = check ]; then
        say "vendor program: $VENDOR"; say "plustek on usb: ${found:-none}"; say "free disk: $free GB"
        vendor_running && say "QuickScan Plus is running"
        say "replay: $("$REPLAY" --check 2>&1 | tail -1)"
        return
    fi
    [ $MODE = pack ] && return
    case " $found" in
        *" 1422 "*) [ $ANY = 1 ] || die "$(t "The scanner connected is an OpticFilm 135. This is for the OpticFilm 135i only." \
            "Подключён OpticFilm 135. Эта программа только для OpticFilm 135i.")" ;;
    esac
    [ "$free" -ge 10 ] || die "$(t "The disk has only $free GB free; 10 GB are needed for a while. Free some space and start again." \
        "На диске свободно только $free ГБ, а на время нужно 10 ГБ. Освободите место и запустите снова.")"
    while vendor_running; do
        ask "$(t "QuickScan Plus is open. Quit it (menu QuickScan Plus > Quit) and press Return." \
            "QuickScan Plus открыта. Закройте её (меню QuickScan Plus > Quit) и нажмите Return.")"
    done
    while ! scanner_there; do
        ask "$(t "The scanner is not seen. Connect its USB cable, switch it on and press Return." \
            "Сканер не виден. Подключите его кабель USB, включите его и нажмите Return.")"
    done
}

# ---- the copy of the vendor's program that takes the recorder ----------------------------------

make_copy() {
    [ -d "$COPY/QuickScan Plus.app" ] && return
    say "$(t "Getting ready (half a minute) ..." "Подготовка (полминуты) ...")"
    rm -rf "$COPY"; mkdir -p "$COPY"
    ditto "$VENDOR" "$COPY" || die "could not copy $VENDOR"
    xattr -dr com.apple.quarantine "$COPY" 2>/dev/null
    local f
    for f in "$COPY"/*.framework(N) "$COPY"/*.app(N); do
        codesign --force --deep -s - "$f" >>"$OUT/setup.log" 2>&1 || die "codesign failed on $f (see $OUT/setup.log)"
    done
}

app_binary() {
    local app="$COPY/QuickScan Plus.app" name
    name=$(/usr/libexec/PlistBuddy -c 'Print CFBundleExecutable' "$app/Contents/Info.plist" 2>/dev/null)
    print -r -- "$app/Contents/MacOS/${name:-QuickScan Plus}"
}

# ---- one recorded session ----------------------------------------------------------------------

transfers() { local n; n=$(cat "$OUT"/usb-*-"$1".log(N) /dev/null | grep -c ' CTL '); print -- ${n:-0}; }

record() {  # label
    local label=$1 log bin n bulk
    bin=$(app_binary)
    [ -x "$bin" ] || die "the copied program has no executable at $bin"
    while :; do
        while vendor_running; do
            ask "$(t "QuickScan Plus is still open. Quit it and press Return." "QuickScan Plus ещё открыта. Закройте её и нажмите Return.")"
        done
        log="$OUT/usb-$(date +%Y%m%d-%H%M%S)-$label.log"
        say
        say "$(t "● Recording. QuickScan Plus is opening. Do the steps above; this window waits." \
            "● Идёт запись. Открывается QuickScan Plus. Выполните шаги выше; это окно ждёт.")"
        DYLD_INSERT_LIBRARIES="$LIB" OPTISCAN_TRACE="$log" OPTISCAN_TRACE_KEEP_MB="$KEEP" "$bin" \
            >"$log.app.txt" 2>&1
        n=$(grep -c ' CTL ' "$log" 2>/dev/null); n=${n:-0}
        bulk=$(stat -f %z "$log.bulk" 2>/dev/null); bulk=${bulk:-0}
        if [ "$n" -gt 100 ] && [ "$bulk" -gt 20000000 ]; then
            say "$(t "✓ Recorded ($((bulk / 1048576)) MB)." "✓ Записано ($((bulk / 1048576)) МБ).")"
            break
        fi
        say "$(t "✗ No scan was recorded this time (the program was closed before a scan, or the scanner did not answer)." \
            "✗ В этот раз скан не записался (программу закрыли до скана или сканер не ответил).")"
        ask "$(t "Return = do this step again, n = go on without it:" "Return = повторить этот шаг, n = идти дальше без него:")"
        [ "$REPLY" = n ] && break
    done
    ask "$(t "Did anything odd happen (a noise, an error message, the holder pushed out)? Type it in a few words, or just press Return:" \
        "Было что-то странное (шум, сообщение об ошибке, рамку вытолкнуло)? Напишите в двух словах или просто нажмите Return:")"
    print -r -- "$(date +%H:%M:%S) $label: ${REPLY:-nothing noted}" >>"$OUT/notes.txt"
}

session() {  # label, title, steps
    rule; say "$2"; say
    if [ "$(transfers "$1")" -gt 100 ]; then
        ask "$(t "This step is already recorded. Return = go on, r = record it again:" "Этот шаг уже записан. Return = дальше, r = записать заново:")"
        [ "$REPLY" = r ] || return
    fi
    say "$3"; say
    ask "$(t "Read the steps, then press Return to start (s = skip this step):" "Прочитайте шаги и нажмите Return, чтобы начать (s = пропустить шаг):")"
    if [ "$REPLY" = s ]; then
        print -r -- "$(date +%H:%M:%S) $1: skipped" >>"$OUT/notes.txt"
        return
    fi
    record "$1"
}

# This driver sends the recording of a session again (optiscan/replay.py) and keeps what comes back.
replay() {  # label, title
    local label=$1 src log a
    local -a found
    rule; say "$2"; say
    found=("$OUT"/usb-*-"$label".log(N))
    src=${found[-1]:-}
    if [ -z "$src" ] || [ "$(grep -c ' CTL ' "$src")" -le 100 ]; then
        say "$(t "Skipped: there is no recording of the step before to send again." "Пропущено: нет записи предыдущего шага, которую можно повторить.")"
        print -r -- "$(date +%H:%M:%S) replay $label: no recording" >>"$OUT/notes.txt"
        return
    fi
    if ! "$REPLAY" --check >"$OUT/replay-check.txt" 2>&1; then
        say "$(t "Skipped: this part does not run on this Mac. The recordings above are what matters most." \
            "Пропущено: эта часть на этом Mac не запускается. Главное — записи выше, они сделаны.")"
        print -r -- "$(date +%H:%M:%S) replay $label: the replay does not run here" >>"$OUT/notes.txt"
        return
    fi
    [ $CYCLE = 0 ] || power_cycle
    say
    say "$(t "Now this driver, not QuickScan Plus, makes the same scan as in the step before: it sends the
scanner the very commands that were just recorded. Do NOT open QuickScan Plus.

  1. The holder is OUT of the scanner now.
  2. Press Return here and watch this window.
  3. When it says so, put the holder in, the same way as in the step before.
  4. Then just wait. It takes as long as the step before did, and for stretches nothing seems
     to happen. Do not press the buttons on the scanner; the holder comes out by itself at the end.

If something sounds wrong or the holder gets stuck: switch the scanner off, wait, switch it on
(it pushes the holder out when it starts)." "Теперь тот же скан, что в прошлом шаге, делает не QuickScan Plus, а этот драйвер: он шлёт
сканеру те самые команды, которые только что были записаны. QuickScan Plus НЕ открывайте.

  1. Рамка сейчас ВЫНУТА из сканера.
  2. Нажмите здесь Return и смотрите в это окно.
  3. Когда оно попросит, вставьте рамку так же, как в прошлом шаге.
  4. Дальше просто ждите. Это займёт столько же, сколько прошлый шаг, и временами будет казаться,
     что ничего не происходит. Кнопки на сканере не нажимайте; в конце рамка выедет сама.

Если что-то звучит не так или рамка застряла: выключите сканер, подождите, включите
(при включении он выталкивает рамку).")"
    say
    ask "$(t "Press Return to start (s = skip this step):" "Нажмите Return, чтобы начать (s = пропустить шаг):")"
    if [ "$REPLY" = s ]; then
        print -r -- "$(date +%H:%M:%S) replay $label: skipped" >>"$OUT/notes.txt"
        return
    fi
    while vendor_running; do
        ask "$(t "QuickScan Plus is open. Quit it and press Return." "QuickScan Plus открыта. Закройте её и нажмите Return.")"
    done
    log="$OUT/ours-$(date +%Y%m%d-%H%M%S)-$label.log"
    say "$(t "● Our driver is working ..." "● Работает наш драйвер ...")"
    "$REPLAY" "$src" --out "$log" --lang $LANG_ 2>"$log.err.txt"
    if grep -q '"stopped": null' "$log.json" 2>/dev/null; then
        say "$(t "✓ It went through to the end." "✓ Прошло до конца.")"
    else
        say "$(t "✗ It stopped before the end. That is a result too: it is written down." \
            "✗ Остановилось раньше конца. Это тоже результат: он записан.")"
        say "$(t "  If the holder is inside: switch the scanner off, wait 30 seconds, switch it on." \
            "  Если рамка внутри: выключите сканер, подождите 30 секунд, включите.")"
    fi
    print -r -- "$(date +%H:%M:%S) replay $label:" >>"$OUT/notes.txt"
    for a in "$(t "Did the holder go into the scanner by itself? [y/n]" "Рамка сама въехала в сканер? [y/n]")" \
             "$(t "Did it sound like a scan (the holder moving slowly for a while)? [y/n]" "Было похоже на скан (рамка какое-то время медленно ехала)? [y/n]")" \
             "$(t "Did the holder come out at the end by itself? [y/n]" "Рамка в конце выехала сама? [y/n]")" \
             "$(t "Anything odd? Type it, or just press Return:" "Что-то странное? Напишите или просто нажмите Return:")"; do
        ask "$a"
        print -r -- "    $a ${REPLY:--}" >>"$OUT/notes.txt"
    done
}

# The scanner switched off, half a minute, on again: watched on the USB bus, nothing is sent.
power_cycle() {
    local i
    rule
    say "$(t "The scanner has to start afresh." "Сканер должен запуститься с нуля.")"
    say "$(t "→ Take the film holder out of the scanner. Then switch the scanner OFF with its power button." \
        "→ Выньте рамку с плёнкой из сканера. Потом ВЫКЛЮЧИТЕ сканер его кнопкой питания.")"
    i=0
    while scanner_there; do
        sleep 1; i=$((i + 1))
        [ $i = 60 ] && { ask "$(t "It still looks switched on. Press Return when it is off (or s if it has no way to switch off):" \
            "Он всё ещё выглядит включённым. Нажмите Return, когда выключите (или s, если выключить нельзя):")"; [ "$REPLY" = s ] && return; i=0; }
    done
    for i in {30..1}; do print -n -- "\r$(t "Off. Wait" "Выключен. Ждите") $i $(t "s " "с ") "; sleep 1; done
    say; say "$(t "→ Now switch the scanner ON. Do not put the holder in yet." "→ Теперь ВКЛЮЧИТЕ сканер. Рамку пока не вставляйте.")"
    until scanner_there; do sleep 1; done
    sleep 3
    say "$(t "✓ The scanner is on." "✓ Сканер включён.")"
}

# ---- what goes into the archive besides the recordings ------------------------------------------

version_of() {  # an application or a framework
    local p
    for p in "$1/Contents/Info.plist" "$1/Resources/Info.plist" "$1/Versions/Current/Resources/Info.plist"; do
        [ -f "$p" ] || continue
        /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$p" 2>/dev/null ||
            /usr/libexec/PlistBuddy -c 'Print CFBundleVersion' "$p" 2>/dev/null
        return
    done
    print '?'
}

facts() {
    local d="$OUT/vendor-settings" f
    mkdir -p "$d"
    {
        say "kit: $(cat "$KIT/VERSION" 2>/dev/null || echo unversioned)"
        say "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
        say "macOS: $(sw_vers -productVersion) ($(sw_vers -buildVersion)), $(uname -m)"
        say "mac: $(sysctl -n hw.model 2>/dev/null), $(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
        say "vendor folder: ${VENDOR:t}"
        say "plustek on usb: $(scanner_products | tr '\n' ' ')"
        for f in "$VENDOR"/*.app(N) "$VENDOR"/*.framework(N); do
            say "${f:t}: $(version_of "$f")"
        done
        find "$VENDOR" -type f -path '*ScanApi.framework*' -name 'ScanApi' -exec shasum -a 256 {} + 2>/dev/null |
            sed "s|$VENDOR/||"
    } >"$OUT/facts.txt"
    # The scanner's USB description (this device only, not the other devices on the bus).
    local name
    name=$(ioreg -p IOUSB -w0 | sed -n 's/.*+-o \(.*[Ss]canner[^@]*\)@.*/\1/p' | head -1)
    [ -n "$name" ] && ioreg -p IOUSB -w0 -l -r -n "$name" >"$OUT/usb-device.txt" 2>/dev/null
    # The vendor's settings of the scanners and its change list (small text files).
    find "$VENDOR" -type f \( -name 'ScanInfoVID_*.plist' -o -name 'Modify' \) -exec cp -p {} "$d/" \; 2>/dev/null
    # What the vendor's driver keeps for itself: calibration results and its log.
    for f in "$HOME/Library/Application Support/Plustek" "$HOME/Library/Application Support/QuickScan Plus"; do
        [ -d "$f" ] || continue
        mkdir -p "$OUT/vendor-support/${f:t}"
        find "$f" -type f -size -20000k -exec cp -p {} "$OUT/vendor-support/${f:t}/" \; 2>/dev/null
    done
}

# The pictures QuickScan Plus saved since the run began, wherever it was told to save them.
pictures() {
    local dir n
    rm -rf "$OUT/vendor-pictures"; mkdir -p "$OUT/vendor-pictures"
    for dir in "$HOME/Documents" "$HOME/Pictures" "$HOME/Desktop"; do
        [ -d "$dir" ] || continue
        find "$dir" -maxdepth 5 -type f -newer "$OUT/.started" \( -iname '*.tif' -o -iname '*.tiff' -o -iname '*.jpg' \
            -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.bmp' \) -not -path '*.photoslibrary/*' \
            -not -path "$KIT/*" -not -name 'Screenshot*' -not -name 'Снимок экрана*' \
            -exec cp -p {} "$OUT/vendor-pictures/" \; 2>/dev/null
    done
    n=$(ls "$OUT/vendor-pictures" | wc -l | tr -d ' ')
    say "$(t "Pictures saved by QuickScan Plus during this run, taken into the archive: $n." \
        "Картинок, сохранённых QuickScan Plus за это время и взятых в архив: $n.")"
}

pack() {
    [ -d "$OUT" ] || die "nothing recorded yet"
    local zip="$HOME/Desktop/optiscan-135i-$(date +%Y%m%d-%H%M).zip"
    rule; say "$(t "Packing everything into one file (a few minutes, please wait) ..." "Упаковка всего в один файл (несколько минут, подождите) ...")"
    ditto -c -k --norsrc --noextattr --keepParent "$OUT" "$zip" || die "could not write $zip"
    rule
    say "$(t "ALL DONE. Thank you!" "ГОТОВО. Спасибо!")"
    say
    say "$(t "The file is on your Desktop:" "Файл лежит на рабочем столе:") ${zip:t} ($(du -h "$zip" | cut -f1 | tr -d ' '))"
    say "$(t "It is too big for e-mail. Upload it to a cloud you use (Google Drive, iCloud Drive, Dropbox,
WeTransfer) and send the link to the person who asked you for it." "Для почты он слишком большой. Загрузите его в облако, которым пользуетесь (Google Диск, iCloud Drive,
Яндекс Диск, Dropbox), и отправьте ссылку тому, кто вас об этом попросил.")"
    say "$(t "Afterwards the folder optiscan-135i-collect in your home folder can go to the Trash." \
        "После этого папку optiscan-135i-collect в домашней папке можно выбросить в Корзину.")"
    open -R "$zip" 2>/dev/null
}

# ---- the run -----------------------------------------------------------------------------------

if [ $MODE = run ]; then
    clear 2>/dev/null
    t "OptiScan: collecting data from an OpticFilm 135i
================================================

This will open Plustek's QuickScan Plus three times and write down how the program talks to the
scanner while you scan the same strip of film. Each time it tells you exactly what to press.
In a fourth step it repeats the last scan by itself, without QuickScan Plus: that is the test
of the new driver on your scanner. At the end one file appears on your Desktop; you send it
yourself. Nothing is sent by this program and nothing is installed.

You need:
  • the scanner connected and its holder with a strip of colour NEGATIVE film whose pictures
    you do not mind showing. Do not clean the film: the dust is needed;
  • about 40 minutes;
  • to keep this window where you can see it: the steps are here.

The file will hold: the recordings, Plustek's settings files, the pictures QuickScan Plus saves
in these 40 minutes, the model of this Mac and the version of macOS. Nothing else of yours.
If macOS asks whether Terminal may look into Documents or Desktop, allow it: that is how the
saved pictures are found." "OptiScan: сбор данных со сканера OpticFilm 135i
===============================================

Эта программа три раза откроет QuickScan Plus от Plustek и запишет, как она общается со
сканером, пока вы сканируете одну и ту же полоску плёнки. Каждый раз здесь будет написано,
что именно нажать. Четвёртым шагом она сама, без QuickScan Plus, повторит последний скан:
это и есть проверка нового драйвера на вашем сканере. В конце на рабочем столе появится
один файл; вы отправите его сами. Программа ничего никуда не отправляет и не устанавливает.

Понадобится:
  • подключённый сканер и рамка с полоской цветной НЕГАТИВНОЙ плёнки, кадры которой вам
    не жалко показать. Плёнку не чистите: пыль как раз нужна;
  • около 40 минут;
  • держать это окно на виду: шаги написаны здесь.

В файл попадут: записи, файлы настроек Plustek, картинки, которые QuickScan Plus сохранит
за эти 40 минут, модель этого Mac и версия macOS. Больше ничего вашего.
Если macOS спросит, можно ли Терминалу смотреть в «Документы» или на рабочий стол,
разрешите: так находятся сохранённые картинки."
    say
    ask "$(t "Press Return to begin." "Нажмите Return, чтобы начать.")"
fi

check
[ $MODE = check ] && exit 0
[ $MODE = pack ] && { [ -d "$OUT" ] && { facts; pictures; }; pack; exit 0; }

mkdir -p "$OUT"
[ -f "$OUT/.started" ] || touch "$OUT/.started"
make_copy

if [ $MODE = replay ]; then
    replay "$EXTRA" "$(t "Sending the recording '$EXTRA' again" "Повтор записи «$EXTRA»")"
    facts; pictures; pack; exit 0
fi

if [ $MODE = extra ]; then
    session "${EXTRA//[^A-Za-z0-9_-]/-}" "$EXTRA" "$(t "Do in QuickScan Plus what you were asked to, then quit it (menu QuickScan Plus > Quit)." \
        "Сделайте в QuickScan Plus то, о чём вас попросили, и закройте её (меню QuickScan Plus > Quit).")"
    facts; pictures; pack; exit 0
fi

[ $CYCLE = 0 ] || [ "$(transfers cold-plain-3600)" -gt 100 ] || power_cycle

QUIT_EN="Quit QuickScan Plus: menu QuickScan Plus > Quit (or Cmd+Q). Closing its window is not enough."
QUIT_RU="Закройте QuickScan Plus: меню QuickScan Plus > Quit (или Cmd+Q). Просто закрыть окно недостаточно."

session cold-plain-3600 "$(t "STEP 1 of 4: an ordinary scan, dust removal OFF" "ШАГ 1 из 4: обычный скан, удаление пыли ВЫКЛЮЧЕНО")" "$(t \
"  1. Press Return here. QuickScan Plus opens by itself (do not open it yourself).
  2. In QuickScan Plus open Preference and UNTICK 'Remove Scratch/ Dust'. Close Preference.
  3. Choose Negative. Resolution: 3600 dpi. Change nothing else.
  4. Put the holder with the film into the scanner the way you always do, and press Scan.
  5. Wait until the pictures appear (3 to 5 minutes), press Save.
  6. $QUIT_EN
     Leave the scanner switched on." \
"  1. Нажмите здесь Return. QuickScan Plus откроется сама (сами её не открывайте).
  2. В QuickScan Plus откройте Preference и СНИМИТЕ галочку «Remove Scratch/ Dust». Закройте Preference.
  3. Выберите Negative. Resolution: 3600 dpi. Больше ничего не меняйте.
  4. Вставьте рамку с плёнкой в сканер, как обычно, и нажмите Scan.
  5. Дождитесь, пока появятся кадры (3–5 минут), нажмите Save.
  6. $QUIT_RU
     Сканер оставьте включённым.")"

session dust-3600 "$(t "STEP 2 of 4: the same scan, dust removal ON" "ШАГ 2 из 4: тот же скан, удаление пыли ВКЛЮЧЕНО")" "$(t \
"  1. Press Return here. QuickScan Plus opens by itself.
  2. Open Preference and TICK 'Remove Scratch/ Dust'. Do not touch the list beside it. Close Preference.
  3. Negative, 3600 dpi, as before. If the holder came out, put it in again. Press Scan.
  4. Wait until the pictures appear (this time 6 to 10 minutes), press Save.
  5. $QUIT_EN
     Leave the scanner switched on." \
"  1. Нажмите здесь Return. QuickScan Plus откроется сама.
  2. Откройте Preference и ПОСТАВЬТЕ галочку «Remove Scratch/ Dust». Список рядом с ней не трогайте. Закройте Preference.
  3. Negative, 3600 dpi, как раньше. Если рамка выехала, вставьте её снова. Нажмите Scan.
  4. Дождитесь, пока появятся кадры (в этот раз 6–10 минут), нажмите Save.
  5. $QUIT_RU
     Сканер оставьте включённым.")"

[ $CYCLE = 0 ] || [ "$(transfers cold-dust-1200)" -gt 100 ] || power_cycle

session cold-dust-1200 "$(t "STEP 3 of 4: a quick scan from a fresh start, and the Eject button" "ШАГ 3 из 4: быстрый скан с чистого запуска и кнопка Eject")" "$(t \
"  1. The holder is OUT of the scanner. Press Return here. QuickScan Plus opens by itself.
  2. Leave 'Remove Scratch/ Dust' ticked. Negative. Resolution: 1200 dpi.
  3. Put the holder in the way you always do and press Scan. Remember how you put it in:
     in the next step you will do it once more.
  4. Wait until the pictures appear, press Save.
  5. Press the Eject button ON THE SCANNER and wait until the holder has come out.
  6. $QUIT_EN" \
"  1. Рамка ВЫНУТА из сканера. Нажмите здесь Return. QuickScan Plus откроется сама.
  2. Галочку «Remove Scratch/ Dust» оставьте. Negative. Resolution: 1200 dpi.
  3. Вставьте рамку, как обычно, и нажмите Scan. Запомните, как вы её вставили:
     в следующем шаге это надо будет повторить.
  4. Дождитесь, пока появятся кадры, нажмите Save.
  5. Нажмите кнопку Eject НА СКАНЕРЕ и дождитесь, пока рамка выедет.
  6. $QUIT_RU")"

replay cold-dust-1200 "$(t "STEP 4 of 4: the same scan made by our driver" "ШАГ 4 из 4: тот же скан делает наш драйвер")"

facts
pictures
pack
exit 0
