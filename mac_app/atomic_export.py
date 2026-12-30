"""Publish a complete private file without ever replacing an existing name."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import sys
import tempfile


@contextmanager
def new_export(filename):
    target = Path(filename)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                     dir=target.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if sys.platform == "darwin":
                # Atomic replace with RENAME_EXCL (sys/stdio.h). os.replace
                # alone would silently overwrite files created during save.
                rename = ctypes.CDLL(None, use_errno=True).renamex_np
                rename.argtypes = ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint
                if rename(os.fsencode(temp), os.fsencode(target), 4):
                    code = ctypes.get_errno()
                    raise OSError(code, os.strerror(code), filename)
                temp = None
            else:
                os.link(temp, target)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
