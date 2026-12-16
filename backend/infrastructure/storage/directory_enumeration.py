"""Experimental Windows directory enumeration on a caller-owned handle.

This does not establish that the handle is local or safe, open children, or provide a snapshot.
"""

import sys
from collections.abc import Iterator

from backend.infrastructure.storage.directory_records import directory_names

if sys.platform == "win32":
    import ctypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetFileInformationByHandleEx.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    _kernel32.GetFileInformationByHandleEx.restype = ctypes.c_int
    _RESTART = 11
    _CONTINUE = 10
    _NO_MORE_FILES = 18
    _BUFFER_WORDS = 8192

    def enumerate_names(handle: int) -> Iterator[str]:
        """Yield names using an exclusively held caller-owned handle.

        Names may be yielded before an error. Callers requiring a complete listing
        must discard partial results on failure and separately verify the handle
        and safely open any children they use.
        """
        information_class = _RESTART
        while True:
            buffer = (ctypes.c_uint64 * _BUFFER_WORDS)()
            ok = _kernel32.GetFileInformationByHandleEx(
                handle, information_class, buffer, ctypes.sizeof(buffer)
            )
            if not ok:
                error = ctypes.get_last_error()
                if error == _NO_MORE_FILES:
                    return
                raise ctypes.WinError(error)
            yield from directory_names(bytes(buffer))
            information_class = _CONTINUE

else:

    def enumerate_names(handle: int) -> Iterator[str]:
        raise OSError("Directory handle enumeration is not supported on this platform.")
