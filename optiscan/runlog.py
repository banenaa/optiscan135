"""A log of every transfer of a run, in the format of the usbtrace recordings (tools/usbtrace/README.md).

`Logged(io, path)` stands between a sequence and the transport and writes one line per transfer as it is made:
control reads and writes with their bytes, table uploads (the bytes go to `path`.bulk, the line has their offset),
image reads by their length (the data is the caller's to keep), the bytes of the interrupt endpoint, and NOTE lines
for what the caller says and for a transfer that failed. tests/trace_io.py and tools/tracelog.py read such a log as
they read a recording of the vendor's program, so a run on an owner's scanner can be laid beside the recording it
was written from (docs/plan.md, item 3: every run on a 135i is logged).
"""

from __future__ import annotations

import time
from pathlib import Path

BREQUEST = 0xA0
_GPIO = (0x8A, 0x26FE)


class Logged:
    def __init__(self, io, path: Path, clock=time.monotonic):
        self.io, self.path, self.clock = io, Path(path), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.log = open(self.path, "a")
        self.bulk = open(str(self.path) + ".bulk", "ab")
        self.t0 = clock()
        self.note("log opened for the %s" % getattr(getattr(io, "model", None), "name", "scanner"))

    def __getattr__(self, name):  # model, dev, join, open_like_vendor ...
        return getattr(self.io, name)

    @property
    def step(self):
        return getattr(self.io, "step", None)

    @step.setter
    def step(self, name) -> None:
        self.io.step = name
        self.note("step %s" % name)

    def _line(self, text: str) -> None:
        self.log.write("t=%.6f %s\n" % (self.clock() - self.t0, text))
        self.log.flush()

    def note(self, text: str) -> None:
        self._line("NOTE " + " ".join(str(text).split()))

    def close(self) -> None:
        self.log.close()
        self.bulk.close()

    def _made(self, what: str, call):
        try:
            return call()
        except BaseException as e:
            self.note("failed: %s: %s: %s" % (what, type(e).__name__, e))
            raise

    def _ctl(self, way: str, rq: int, value: int, index: int, length: int, data: bytes) -> None:
        self._line("CTL %s rt=%s rq=%02x val=%04x idx=%04x len=%u ret=0 data=%s"
                   % (way, "c0" if way == "IN" else "40", rq, value, index, length, bytes(data).hex()))

    # reads

    def control_in(self, value: int, index: int, length: int, brequest: int = BREQUEST) -> bytes:
        data = self._made("read val=%04x idx=%04x" % (value, index), lambda: self.io.control_in(value, index, length, brequest))
        self._ctl("IN", brequest, value, index, length, data)
        return data

    def read_reg(self, reg: int, brequest: int = 0x04) -> int:
        value = self._made("read of reg %03x" % reg, lambda: self.io.read_reg(reg, brequest))
        self._ctl("IN", brequest, (reg & 0x100) | 0x8E, ((reg & 0xFF) << 8) | 0x22, 2, bytes([value, 0x55]))
        return value

    def read_gpio(self, brequest: int = 0x0C) -> int:
        value = self._made("gpio read", lambda: self.io.read_gpio(brequest))
        self._ctl("IN", brequest, *_GPIO, 1, bytes([value]))
        return value

    def read_interrupt(self, timeout_ms: int):
        byte = self._made("interrupt read", lambda: self.io.read_interrupt(timeout_ms))
        if byte is not None:
            self._line("BULK IN pipe=3 len=1 ret=0 off=-")
            self.note("interrupt byte %02x" % byte)
        return byte

    def bulk_in(self, length: int, *timeout) -> bytes:
        data = self._made("image read of %u bytes" % length, lambda: self.io.bulk_in(length, *timeout))
        self._line("BULK IN pipe=1 len=%u ret=0 off=-" % len(data))
        return data

    # writes

    def control_out(self, value: int, index: int, data: bytes, **allow) -> None:
        data = bytes(data)
        self._made("write val=%04x idx=%04x data=%s" % (value, index, data.hex()),
                   lambda: self.io.control_out(value, index, data, **allow))
        self._ctl("OUT", BREQUEST, value, index, len(data), data)

    def bulk_out(self, data: bytes) -> None:
        self._made("upload of %u bytes" % len(data), lambda: self.io.bulk_out(data))
        self._line("BULK OUT pipe=2 len=%u ret=0 off=%u" % (len(data), self.bulk.tell()))
        self.bulk.write(data)
        self.bulk.flush()
