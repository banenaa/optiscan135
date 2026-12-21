"""Send a scanner what a usbtrace recording of the vendor's program sent it, and write down what
comes back: the way to try a model this driver has no sequences for (the 135i) with its own
recording, made minutes before on the same scanner.

    python -m optiscan.replay RECORDING.log --out OURS.log

The output is a log of the recording's format (tools/usbtrace/README.md, tools/tracelog.py reads
both) with the image data in OURS.log.bulk, plus NOTE lines for what the replay did by itself and
a summary in OURS.log.json.

How it goes (docs/protocol.md, "A recording sent again"):

- Every control write, table upload and data read of the recording is made again, in order, each
  as long after the one before as in the recording (data reads at once: the scanner paces them).
- Left out: the SPI flash requests (wValue 0x8b and the reads at wValue 0x8a that are not the
  GPIO read), which this driver never sends; the interrupt endpoint; the standard requests.
- Nothing is written before the reads that open the recording have come back as recorded: the
  scanner has to be in the state the vendor's program found it in.
- The status register 0x101 is the only reply that is acted on. Where the recording polls it, the
  replay may skip ahead to the poll that returned what the scanner returns now, and before the
  next write it waits until the scanner returns what the last poll recorded. If that does not come,
  and the difference is in the motor, holder or home bits, the replay stops and writes no more.

The check of the model in optiscan/usbio.py is not used here: what is sent is what the vendor's
program sent to this very scanner. The scanner has to be of the model the recording was made on (its
device descriptor, or the 135i the kit is for when the recording has none); any other is refused.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

VENDOR_ID = 0x07B3
PRODUCT_135I = 0x1436
EP_BULK_OUT, EP_BULK_IN = 0x02, 0x81
SET_REGISTER, BULK_SETUP, BUF_ENDACCESS, END_READ = 0x83, 0x82, 0x8C, 0x8D
GET_REGISTER, GPIO_READ, GPIO_INDEX = 0x8E, 0x8A, 0x26FE
WRITES = (SET_REGISTER, BULK_SETUP, BUF_ENDACCESS, END_READ)
STATUS = 0x101
MOTOR, HOLDER, HOME = 0x01, 0x08, 0x20   # bits of reg 0x101 that stop the replay if they differ
MAX_GAP = 30.0          # no pause of the recording is kept longer than this
STATE_TIMEOUT = 40.0    # wait for the recorded status before a write
HOLDER_TIMEOUT = 600.0  # the same when it is the person who has to move the holder
POLL = 0.02

_KV = re.compile(r"(\w+)=(\S*)")

TEXT = {
    "en": {
        "insert": "→ Put the holder into the scanner now, the same way as before.",
        "remove": "→ Take the holder out of the scanner now.",
        "start_in": "The holder must be in the scanner's slot the way it was when the recording began. Put it in",
        "start_out": "The holder must be OUT of the scanner, as it was when the recording began. Take it out",
        "start_other": "The scanner is not in the state the recording began in. Switch it off, wait 30 seconds, switch it on",
        "return": "and press Return (s = give up):",
    },
}


class Item:
    __slots__ = ("t", "kind", "dir", "rt", "rq", "val", "idx", "len", "data", "pipe", "off", "ret")

    def __init__(self, t, kind, direction, f):
        self.t, self.kind, self.dir = t, kind, direction
        self.rt = int(f.get("rt", "0"), 16)
        self.rq = int(f.get("rq", "0"), 16)
        self.val = int(f.get("val", "0"), 16)
        self.idx = int(f.get("idx", "0"), 16)
        self.len = int(f.get("len", "0"))
        self.data = bytes.fromhex(f.get("data", ""))
        self.pipe = int(f.get("pipe", "0"))
        self.off = None if f.get("off", "-") == "-" else int(f["off"])
        self.ret = int(f.get("ret", "0"), 16)

    @property
    def reg(self):
        """The register of a register read, else None."""
        if self.kind == "CTL" and self.dir == "IN" and self.val & 0xFF == GET_REGISTER and self.len == 2:
            return (self.val & 0x100) | (self.idx >> 8)
        return None


def parse(path: Path) -> list[Item]:
    """The transfers of a recording that are sent again, in order."""
    items = []
    for line in Path(path).read_text(errors="replace").splitlines():
        parts = line.split(" ", 3)
        if len(parts) < 4 or not parts[0].startswith("t=") or parts[1] not in ("CTL", "BULK"):
            continue
        item = Item(float(parts[0][2:]), parts[1], parts[2], dict(_KV.findall(parts[3])))
        if item.ret == 0 and what(item) is not None:
            items.append(item)
    return items


def what(item: Item) -> str | None:
    """"write", "read" or "data" for a transfer that is sent again, None for one left out."""
    if item.kind == "BULK":
        if item.pipe == 2 and item.dir == "OUT":
            return "write" if item.off is not None else None
        return "data" if item.pipe == 1 and item.dir == "IN" else None   # pipe 3: the interrupt endpoint
    base = item.val & 0xFF
    if item.rt == 0x40 and base in WRITES:
        return "write"
    if item.rt == 0xC0 and (base == GET_REGISTER or (base == GPIO_READ and item.idx == GPIO_INDEX)):
        return "read"
    return None   # flash (0x8b, 0x8a with another index), standard requests


class Stopped(Exception):
    pass


class Replay:
    def __init__(self, dev, recording: Path, out: Path, lang="en", ask=input, say=print,
                 sleep=time.sleep, clock=time.monotonic):
        self.dev, self.out = dev, Path(out)
        self.items = parse(recording)
        self.bulk_path = Path(str(recording) + ".bulk")
        self.text = TEXT.get(lang, TEXT["en"])
        self.ask, self.say, self.sleep, self.clock = ask, say, sleep, clock
        self.summary = {"recording": Path(recording).name, "items": len(self.items), "sent": 0, "writes": 0,
                        "data_bytes": 0, "reads_differ": {}, "skipped_ahead": 0, "waits": 0, "stopped": None}

    # ---- the log ------------------------------------------------------------------------------

    def _t(self):
        return self.clock() - self.t0

    def note(self, text):
        self.log.write("t=%.6f NOTE replay %s\n" % (self._t(), text))
        self.log.flush()

    def _log_ctl(self, item, data):
        self.log.write("t=%.6f CTL %s rt=%02x rq=%02x val=%04x idx=%04x len=%u ret=0 data=%s\n"
                       % (self._t(), item.dir, item.rt, item.rq, item.val, item.idx, item.len, data.hex()))

    def _log_bulk(self, item, data, keep=True):
        self.log.write("t=%.6f BULK %s pipe=%u len=%u ret=0 off=%s\n"
                       % (self._t(), item.dir, item.pipe, len(data), self.bulk.tell() if keep else "-"))
        if keep:
            self.bulk.write(data)

    # ---- one transfer -------------------------------------------------------------------------

    def _read(self, item) -> bytes:
        data = bytes(self.dev.ctrl_transfer(item.rt, item.rq, item.val, item.idx, item.len, timeout=1000))
        self._log_ctl(item, data)
        self.summary["sent"] += 1
        return data

    def _write(self, item):
        if item.kind == "CTL":
            self.dev.ctrl_transfer(item.rt, item.rq, item.val, item.idx, item.data, timeout=1000)
            self._log_ctl(item, item.data)
        else:
            self.source.seek(item.off)
            data = self.source.read(item.len)
            if len(data) != item.len:
                raise Stopped("the recording's data file is short at offset %d" % item.off)
            self.dev.write(EP_BULK_OUT, data, timeout=5000)
            self._log_bulk(item, data)
        self.summary["sent"] += 1
        self.summary["writes"] += 1

    def _data(self, item):
        data = bytearray()
        while len(data) < item.len:
            got = self.dev.read(EP_BULK_IN, item.len - len(data), timeout=30000)
            if not len(got):
                break
            data += bytes(got)
        self._log_bulk(item, bytes(data))
        self.summary["sent"] += 1
        self.summary["data_bytes"] += len(data)
        if len(data) != item.len:
            raise Stopped("image data ended after %d of %d bytes" % (len(data), item.len))

    # ---- the status register ------------------------------------------------------------------

    def _status_now(self, item) -> int:
        return self._read(item)[0]

    def _settle(self, item, got, later):
        """The last status poll before a write returned `got`, not what was recorded: wait for
        the recorded value, or for one a later poll of this stretch recorded."""
        want = item.data[0]
        person = bool((got ^ want) & HOLDER)
        limit = HOLDER_TIMEOUT if person else STATE_TIMEOUT
        began, told = self.clock(), False
        self.summary["waits"] += 1
        self.note("waiting for reg 101 = %02x, it reads %02x" % (want, got))
        while got != want and got not in later:
            waited = self.clock() - began
            if person and not told and waited > 1.5:
                self.say(self.text["insert" if want & HOLDER else "remove"])
                told = True
            if waited > limit:
                break
            self.sleep(POLL)
            new = self._status_now(item)
            if new != got:
                self.note("reg 101 = %02x" % new)
            got = new
            person = person or bool((got ^ want) & HOLDER)
        self.note("waited %.2f s, reg 101 = %02x" % (self.clock() - began, got))
        self.log.flush()
        if got != want and got not in later and (got ^ want) & (MOTOR | HOLDER | HOME):
            raise Stopped("reg 0x101 stays %02x where the recording has %02x" % (got, want))
        return got

    # ---- the run ------------------------------------------------------------------------------

    def _opening_reads(self, stretch):
        """Before the first write: every read must come back as recorded."""
        for attempt in range(6):
            differ = []
            for item in stretch:
                got = self._read(item)
                if got != item.data:
                    differ.append((item, got))
            self.log.flush()
            if not differ:
                return
            self.note("opening reads differ: " + ", ".join(
                "%s %04x/%04x %s not %s" % (i.dir, i.val, i.idx, g.hex(), i.data.hex()) for i, g in differ))
            status = [(i, g) for i, g in differ if i.reg == STATUS]
            if status and (status[-1][0].data[0] ^ status[-1][1][0]) & HOLDER:
                key = "start_in" if status[-1][0].data[0] & HOLDER else "start_out"
            else:
                key = "start_other"
            if self.ask(self.text[key] + " " + self.text["return"] + " ").strip().lower() == "s":
                break
        raise Stopped("the scanner is not in the state the recording began in; nothing was written")

    def run(self) -> dict:
        self.t0 = self.clock()
        with open(self.out, "w") as self.log, open(str(self.out) + ".bulk", "wb") as self.bulk, \
                open(self.bulk_path, "rb") as self.source:
            self.note("of %s: %d transfers" % (self.summary["recording"], len(self.items)))
            try:
                self._run()
                self.note("end of the recording")
            except Stopped as stop:
                self.summary["stopped"] = str(stop)
            except KeyboardInterrupt:
                self.summary["stopped"] = "interrupted at the keyboard"
            except Exception as error:   # a USB error: nothing more is sent
                self.summary["stopped"] = "%s: %s" % (type(error).__name__, error)
            if self.summary["stopped"]:
                self.note("STOPPED: " + self.summary["stopped"])
        self.summary["seconds"] = round(self._t(), 1)
        Path(str(self.out) + ".json").write_text(json.dumps(self.summary, indent=1))
        return self.summary

    def _run(self):
        items, kinds = self.items, [what(i) for i in self.items]
        first_write = next((n for n, k in enumerate(kinds) if k != "read"), len(items))
        self._opening_reads(items[:first_write])
        done_at, n = self.clock(), first_write
        while n < len(items):
            item, kind = items[n], kinds[n]
            if kind != "data":   # data reads are paced by the scanner
                gap = min(item.t - items[n - 1].t, MAX_GAP) if n else 0.0
                wait = done_at + gap - self.clock()
                if wait > 0:
                    self.sleep(wait)
            if kind == "write":
                self._write(item)
            elif kind == "data":
                self._data(item)
            else:
                got = self._read(item)
                if got != item.data:
                    if item.reg == STATUS:
                        n = self._status(n, got[0], kinds)
                    else:
                        key = "%03x" % item.reg if item.reg is not None else "%04x/%04x" % (item.val, item.idx)
                        self.summary["reads_differ"][key] = self.summary["reads_differ"].get(key, 0) + 1
            done_at = self.clock()
            n += 1
        self.log.flush()

    def _status(self, n, got, kinds) -> int:
        """Status poll `n` returned `got`, not the recorded value. Returns the poll to go on from."""
        items = self.items
        end = n + 1
        while end < len(items) and kinds[end] == "read":
            end += 1
        polls = [m for m in range(n + 1, end) if items[m].reg == STATUS]
        for m in polls:   # the scanner is ahead of the recording: go on from that poll
            if items[m].data[0] == got:
                self.summary["skipped_ahead"] += 1
                self.note("reg 101 = %02x is %d reads ahead" % (got, m - n))
                return m
        if polls:         # more polls to come before the next write: the last of them settles it
            return n
        self._settle(items[n], got, set())
        return n


# ---- the scanner -------------------------------------------------------------------------------

def recorded_product(path: Path) -> int:
    """The product id of the scanner a recording was made on: from the first device descriptor read in it
    (GET_DESCRIPTOR, wValue 0100), or the 135i's when the recording holds none."""
    with open(path, errors="replace") as f:
        for line in f:
            m = re.search(r"CTL IN rt=80 rq=06 val=0100 .* data=([0-9a-f]{36})", line)
            if m:
                d = bytes.fromhex(m.group(1))
                return d[10] | d[11] << 8
    return PRODUCT_135I


def the_one(plustek: list, product: int):
    """The one device of `plustek` (Plustek devices on USB) that is of model `product`; SystemExit otherwise."""
    found = [d for d in plustek if d.idProduct == product]
    if len(found) != 1:
        raise SystemExit("expected one Plustek scanner %04x:%04x on USB (the model of the recording), found %d; "
                         "Plustek devices on USB: %s" % (VENDOR_ID, product, len(found),
                                                         ", ".join("%04x" % d.idProduct for d in plustek) or "none"))
    return found[0]


def open_scanner(product: int = PRODUCT_135I):
    """The Plustek film scanner on the bus, configured and claimed as the vendor's driver does; only one of the
    model `product`, the one the recording was made on: another model's scanner never gets its writes."""
    import usb.core
    import usb.util

    from .usbio import find_backend
    dev = the_one(list(usb.core.find(find_all=True, idVendor=VENDOR_ID, backend=find_backend())), product)
    dev.set_configuration(1)
    usb.util.claim_interface(dev, 0)
    return dev


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("recording", type=Path, nargs="?", help="usbtrace log of the vendor's program (its .bulk beside it)")
    ap.add_argument("--out", type=Path, help="log of this run")
    ap.add_argument("--check", action="store_true", help="find libusb and count the scanners on USB; sends nothing")
    ap.add_argument("--lang", default="en", choices=sorted(TEXT))
    ap.add_argument("--list", action="store_true", help="say what would be sent and leave")
    args = ap.parse_args(argv)
    if args.check:
        import usb.core

        from .usbio import find_backend
        print("scanners on usb: %d" % len(list(usb.core.find(find_all=True, idVendor=VENDOR_ID, backend=find_backend()))))
        return 0
    if args.recording is None or (args.out is None and not args.list):
        ap.error("a recording and --out are needed")
    items = parse(args.recording)
    if args.list:
        kinds = [what(i) for i in items]
        print("%d transfers: %d writes, %d reads, %d data reads (%d MB), %.0f s" % (
            len(items), kinds.count("write"), kinds.count("read"), kinds.count("data"),
            sum(i.len for i, k in zip(items, kinds) if k == "data") // 2**20, items[-1].t - items[0].t if items else 0))
        return 0
    if not any(what(i) == "write" for i in items):
        print("the recording has no writes: nothing to send", file=sys.stderr)
        return 2
    dev = open_scanner(recorded_product(args.recording))
    summary = Replay(dev, args.recording, args.out, lang=args.lang).run()
    print("stopped: %s" % summary["stopped"] if summary["stopped"] else "went through: %d transfers, %d MB of data in %.0f s"
          % (summary["sent"], summary["data_bytes"] // 2**20, summary["seconds"]))
    return 1 if summary["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main())
