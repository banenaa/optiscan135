"""A USBPcap recording made into the files of tools/usbtrace (NAME.log, NAME.log.bulk), with the scanner's transfers only.

USBPcap (Windows) records every device of a USB controller, so the keys of a keyboard may be in its file. Nothing of a
device is kept until that device has said, in its own device descriptor, that it is the scanner; an address taken over by
another device is dropped again. A scanner whose descriptor is missing is known by the vendor command every Genesys chip
takes. The caller deletes the source.

Format: USBPcap.h of github.com/desowin/usbpcap, versions before and since 1.5."""

from __future__ import annotations

import struct
from pathlib import Path

LINK = 249
HEADER = struct.Struct("<HQIHBHHBBI")   # length, irp, status, function, info, bus, device, endpoint, transfer, data length
INTERRUPT, CONTROL, BULK = 1, 2, 3
SETUP, DATA = 0, 1


class NotARecording(Exception):
    pass


def packets(f, lost: dict | None = None):
    """(time, packet) of a pcap file; one cut off at its end stops there and is noted in `lost`."""
    lost = {} if lost is None else lost
    head = f.read(24)
    if len(head) < 24:
        return
    magic, link = struct.unpack("<I16xI", head)
    if magic != 0xA1B2C3D4 or link != LINK:
        raise NotARecording("this is not a recording made by USBPcap")
    while head := f.read(16):
        seconds, micro, size, whole = struct.unpack("<IIII", head) if len(head) == 16 else (0, 0, 1, 0)
        packet = f.read(size) if len(head) == 16 else b""
        if len(packet) < size:
            lost["cut"] = lost.get("cut", 0) + 1
            return
        if whole > size:
            lost["clipped"] = lost.get("clipped", 0) + 1
        yield seconds + micro / 1e6, packet


def _is_descriptor(setup: bytes, data: bytes) -> bool:
    return setup[:2] == b"\x80\x06" and setup[2:4] == b"\x00\x01" and len(data) >= 12 and data[1] == 1


def convert(sources: list, log: Path, vendor: int, product: int, keep: int = 8 << 30, lost: dict | None = None) -> int:
    """Writes the log of the scanner's transfers in the recordings and returns how many there are. `lost` takes what
    shows that the recording is not whole: `cut` files that end inside a packet, `clipped` packets and reads of the
    scanner that hold less than they say, `unanswered` requests to the scanner whose result never came."""
    lost = {} if lost is None else lost
    lost.update(cut=0, clipped=0, unanswered=0)
    written = bulk_at = 0
    first = None
    with log.open("w") as out, Path(f"{log}.bulk").open("wb") as bulk:
        out.write("t=0.000000 NOTE recorded with USBPcap\n")
        for source in sources:
            ours = {}      # address -> whether the scanner has it now
            waiting = {}   # irp -> what its request held
            with Path(source).open("rb") as f:
                for when, packet in packets(f, lost):
                    if len(packet) < HEADER.size:
                        continue
                    length, irp, status, _, info, bus, device, endpoint, transfer, said = HEADER.unpack_from(packet)
                    address, data, back = (bus, device), packet[length:], info & 1
                    key = (address, irp, endpoint & 0x7F)
                    if transfer == CONTROL:
                        stage = packet[HEADER.size] if length > HEADER.size else SETUP
                        if stage == SETUP and not back:
                            if len(data) >= 8:
                                waiting[key] = (data[:8], data[8:])
                            continue
                        if stage == DATA:   # before USBPcap 1.5 the data came in a packet of its own
                            if key in waiting:
                                waiting[key] = (waiting[key][0], waiting[key][1] + data)
                            continue
                        if key not in waiting:
                            continue
                        setup, sent = waiting.pop(key)
                        data = data or sent
                        if _is_descriptor(setup, data):
                            ours[address] = struct.unpack("<HH", data[8:12]) == (vendor, product)
                        elif address not in ours and setup[0] in (0x40, 0xC0) and setup[1] in (0x04, 0x0C):
                            ours[address] = True
                        kind, request, value, index, _ = struct.unpack("<BBHHH", setup)
                        if not ours.get(address) or (request == 6 and value >> 8 == 3 and not kind & 0x60):
                            continue   # another device, or a text of the scanner, which may be its serial number
                        line = (f"CTL {'IN' if kind & 0x80 else 'OUT'} rt={kind:02x} rq={request:02x} val={value:04x} "
                                f"idx={index:04x} len={len(data)} ret={status:x} data={data.hex()}")
                    elif transfer in (BULK, INTERRUPT):
                        inward = bool(endpoint & 0x80)
                        if not ours.get(address):
                            waiting.pop(key, None)
                            continue
                        if not back:
                            waiting[key] = (b"", data)
                            continue
                        if not inward:
                            data = waiting.pop(key, (b"", b""))[1]
                        else:
                            waiting.pop(key, None)
                            if said > len(data):   # the scanner sent more than the recorder kept
                                lost["clipped"] += 1
                        at = "-"
                        if data and bulk_at + len(data) <= keep and (transfer == BULK or len(data) == 1):   # a key report is longer
                            bulk.write(data)
                            at, bulk_at = bulk_at, bulk_at + len(data)
                        line = (f"BULK {'IN' if inward else 'OUT'} pipe={endpoint & 0x7F} len={len(data)} ret={status:x} "
                                f"off={at}{' kind=int' if transfer == INTERRUPT else ''}")
                    else:
                        continue
                    first = when if first is None else first
                    out.write(f"t={max(0.0, when - first):.6f} {line}\n")
                    written += 1
            lost["unanswered"] += sum(1 for address, _, _ in waiting if ours.get(address))
    return written
