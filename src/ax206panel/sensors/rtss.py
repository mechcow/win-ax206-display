"""Frame rate from RivaTuner Statistics Server (bundled with MSI Afterburner).

RTSS publishes per-application frame statistics in a named shared-memory
block, "RTSSSharedMemoryV2", which any process can read - no hooking, no
elevation, and it covers every API RTSS supports (D3D9/11/12, OpenGL,
Vulkan). One mapping serves both 32- and 64-bit games.

Emits:
  fps.value   frames per second of the foreground 3D application (float)
  fps.app     that application's executable name, e.g. "cyberpunk2077.exe"

Both keys are absent whenever RTSS is not running or nothing is rendering,
so text widgets bound to them show "--" (see widgets.MISSING_TEXT).

`parse_apps` is a pure function over the raw bytes, so the layout handling
can be unit-tested without RTSS installed.
"""

from __future__ import annotations

import ctypes
import logging
import struct
from dataclasses import dataclass

from .base import SensorSource

log = logging.getLogger(__name__)

MAPPING_NAME = "RTSSSharedMemoryV2"
SIGNATURE = 0x52545353  # 'RTSS' little-endian
MIN_VERSION = 0x00020000
FILE_MAP_READ = 0x0004

# Header: dwSignature, dwVersion, dwAppEntrySize, dwAppArrOffset, dwAppArrSize
HEADER_FORMAT = "<5I"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

# App entry: dwProcessID(+0), szName[260](+4), dwFlags(+264), dwTime0(+268),
# dwTime1(+272), dwFrames(+276). Later RTSS versions append more fields, so
# entries are always strided by the header's dwAppEntrySize, never by this.
NAME_LEN = 260
ENTRY_STATS_OFFSET = 268
ENTRY_MIN_SIZE = 280


@dataclass
class AppEntry:
    pid: int
    name: str          # full executable path as RTSS reports it
    time0: int         # statistics window start, ms (timeGetTime)
    time1: int         # statistics window end, ms
    frames: int        # frames rendered within the window

    @property
    def fps(self) -> float | None:
        span = self.time1 - self.time0
        if span <= 0 or self.frames <= 0:
            return None
        return 1000.0 * self.frames / span

    @property
    def exe(self) -> str:
        return self.name.replace("/", "\\").rsplit("\\", 1)[-1]


def parse_apps(buf: bytes) -> list[AppEntry]:
    """Decode the app array from a shared-memory snapshot.

    Returns [] for anything that is not a supported RTSS block rather than
    raising - a truncated or foreign mapping must never take the panel down.
    """
    if len(buf) < HEADER_SIZE:
        return []
    signature, version, entry_size, arr_offset, arr_size = \
        struct.unpack_from(HEADER_FORMAT, buf)
    if signature != SIGNATURE or version < MIN_VERSION or entry_size < ENTRY_MIN_SIZE:
        return []

    apps = []
    for i in range(arr_size):
        base = arr_offset + i * entry_size
        if base + ENTRY_MIN_SIZE > len(buf):
            break
        pid, = struct.unpack_from("<I", buf, base)
        if not pid:  # free slot
            continue
        raw_name = buf[base + 4:base + 4 + NAME_LEN].split(b"\0", 1)[0]
        time0, time1, frames = struct.unpack_from("<3I", buf,
                                                  base + ENTRY_STATS_OFFSET)
        apps.append(AppEntry(pid, raw_name.decode("mbcs", "replace"),
                             time0, time1, frames))
    return apps


_kernel32 = None


def _load_kernel32():
    """kernel32 with the prototypes this module needs, loaded once."""
    global _kernel32
    if _kernel32 is not None:
        return _kernel32
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except (AttributeError, OSError):  # non-Windows
        return None
    kernel32.OpenFileMappingW.restype = ctypes.c_void_p
    kernel32.OpenFileMappingW.argtypes = (ctypes.c_uint32, ctypes.c_int,
                                          ctypes.c_wchar_p)
    # Without an explicit c_void_p restype ctypes truncates the 64-bit view
    # pointer to a signed int, and string_at() then faults.
    kernel32.MapViewOfFile.restype = ctypes.c_void_p
    kernel32.MapViewOfFile.argtypes = (ctypes.c_void_p, ctypes.c_uint32,
                                       ctypes.c_uint32, ctypes.c_uint32,
                                       ctypes.c_size_t)
    kernel32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    _kernel32 = kernel32
    return kernel32


def read_shared_memory() -> bytes | None:
    """Snapshot of the RTSS block, or None when RTSS is not running.

    Deliberately uses OpenFileMappingW rather than mmap(tagname=...):
    Python's mmap calls CreateFileMapping, which would *create* an empty
    mapping under RTSS's name when RTSS is absent and could then stop the
    real RTSS from publishing its statistics.
    """
    kernel32 = _load_kernel32()
    if kernel32 is None:
        return None

    handle = kernel32.OpenFileMappingW(FILE_MAP_READ, False, MAPPING_NAME)
    if not handle:
        return None
    try:
        view = kernel32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, 0)
        if not view:
            return None
        try:
            header = ctypes.string_at(view, HEADER_SIZE)
            signature, version, entry_size, arr_offset, arr_size = \
                struct.unpack(HEADER_FORMAT, header)
            if signature != SIGNATURE or version < MIN_VERSION:
                return None
            return ctypes.string_at(view, arr_offset + arr_size * entry_size)
        finally:
            kernel32.UnmapViewOfFile(view)
    finally:
        kernel32.CloseHandle(handle)


class RtssSource(SensorSource):
    """Never raises when RTSS is missing.

    Unlike LhmSource this stays registered and simply emits nothing until
    RTSS appears, so starting Afterburner (or a game) after the panel does
    not need a restart.
    """

    name = "rtss"

    def __init__(self, reader=read_shared_memory):
        self._read = reader
        self._last_time1: dict[int, int] = {}
        self._warned_absent = False

    def poll(self) -> dict[str, float | str]:
        try:
            buf = self._read()
        except Exception as exc:  # a mapping can vanish mid-read
            log.debug("RTSS read failed: %s", exc)
            return {}
        if buf is None:
            self._last_time1.clear()
            if not self._warned_absent:
                self._warned_absent = True
                log.info("RTSS shared memory not present - fps.* stays empty "
                         "until RivaTuner Statistics Server is running")
            return {}
        self._warned_absent = False

        apps = parse_apps(buf)
        seen = {app.pid: app.time1 for app in apps}
        # An exited game keeps its slot until RTSS reuses it, so "is this
        # app still rendering?" means "did its statistics window advance
        # since the previous poll?", not "does it have a nonzero FPS".
        live = [app for app in apps
                if self._last_time1.get(app.pid) not in (None, app.time1)
                and app.fps is not None]
        self._last_time1 = seen
        if not live:
            return {}

        current = max(live, key=lambda app: app.time1)
        return {"fps.value": current.fps, "fps.app": current.exe}
