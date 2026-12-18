"""Whether a recording of an OpticFilm 135i (GL128) holds an infrared scan, read from the register writes in its log.

A register write is a control transfer out with wValue 0x83 (0x183 for the registers from 0x100); its data are pairs of
register and value. Two ways are known (docs/protocol.md, "The 135i recordings worked through"):

    toggle      reg 0x0c = 01 while reg 0x19 has bit 3 set: the chip then switches the infrared light every other line
    separate    reg 0x32 written with bit 5 set while reg 0x19 bit 3 is clear: a pass of its own under infrared light

Only a write that is followed by image data counts, so that a setting which never reached a scan is not taken for one."""

from __future__ import annotations

import re
from pathlib import Path

_WRITE = re.compile(r" CTL OUT rt=40 rq=\w+ val=0083 .*\bret=0 data=([0-9a-f]*)")
_IMAGE = re.compile(r" (?:BULK|ASYNC) IN pipe=1 len=(\d+) ret=0\b")
IMAGE = 100_000     # bytes read with the light set: less than this is not a scan


def passes(log: Path) -> dict:
    """{"toggle": n, "separate": n}: how many times image data began to arrive with infrared set in each way."""
    found = {"toggle": 0, "separate": 0}
    reg = {0x0C: 0, 0x19: 0, 0x32: 0}
    held = False        # reg 0x32 bit 5 was written while reg 0x19 bit 3 was clear
    mode, got = "", 0   # the way the light is set now, and the image bytes read since it was
    try:
        lines = log.open(errors="replace")
    except OSError:
        return found
    with lines:
        for line in lines:
            if write := _WRITE.search(line):
                data = write[1]
                for i in range(0, len(data) - 3, 4):
                    number, value = int(data[i:i + 2], 16), int(data[i + 2:i + 4], 16)
                    if number in reg:
                        reg[number] = value
                        if number == 0x32:
                            held = bool(value & 0x20) and not reg[0x19] & 0x08
                now = "toggle" if reg[0x19] & 0x08 and reg[0x0C] & 0x0F == 1 else "separate" if held and not reg[0x19] & 0x08 else ""
                if now != mode:
                    mode, got = now, 0
            elif mode and (read := _IMAGE.search(line)):
                before, got = got, got + int(read[1])
                if before < IMAGE <= got:
                    found[mode] += 1
    return found


def present(log: Path) -> bool:
    return any(passes(log).values())
