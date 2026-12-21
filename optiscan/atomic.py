"""Files written whole or not at all: through a file of their own beside them, renamed when complete.

A quit, a crash or a full disk in the middle leaves the old file (or none), never half of a new one. The name of
the file in between carries the process and the thread, so two writers (two threads, two copies of the app on one
scans folder) never write into the same one; the last rename wins.
"""

from __future__ import annotations

import contextlib
import os
import threading
from pathlib import Path


def _beside(path: Path) -> Path:
    return path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")


@contextlib.contextmanager
def writing(path: Path, mode: str = "wb"):
    """An open file that becomes `path` when the block ends without an exception; otherwise it is removed."""
    path = Path(path)
    tmp = _beside(path)
    try:
        with open(tmp, mode) as fh:
            yield fh
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write(path: Path, data: str | bytes) -> None:
    """`data` (text or bytes) into `path`, whole or not at all."""
    with writing(path, "w" if isinstance(data, str) else "wb") as fh:
        fh.write(data)
