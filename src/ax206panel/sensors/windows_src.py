"""Windows-only desktop sensors: display mode, master volume, RAM clock.

These are the values AIDA64-style themes show that neither psutil nor
LibreHardwareMonitor provides. Each concern is independently guarded, so a
failure in one (e.g. no audio endpoint) never costs the others.

Emits:
  display.width / display.height / display.hz   primary display mode
  display.mode      "3440 x 1440" (string - a text widget binds one sensor,
                    so the combined label has to be its own key)
  audio.volume      master output volume, 0-100
  audio.muted       1.0 when muted, else 0.0
  ram.clock_mts     configured memory speed in MT/s, e.g. 3600
  ram.clock_mhz     real DDR clock, i.e. MT/s / 2 - what AIDA64 shows

Everything is best effort: a key is simply absent when unavailable, and
widgets bound to it render "--".
"""

from __future__ import annotations

import ctypes
import logging
import subprocess
import sys
import threading
import time
from ctypes import wintypes

from .base import SensorSource

log = logging.getLogger(__name__)

DISPLAY_REFRESH = 30.0   # seconds; resolution changes are rare
ENUM_CURRENT_SETTINGS = -1
VOLUME_MAX_FAILURES = 5

S_OK = 0
S_FALSE = 1
RPC_E_CHANGED_MODE = -2147417850   # 0x80010106
CLSCTX_ALL = 0x17
COINIT_MULTITHREADED = 0x0


class DEVMODEW(ctypes.Structure):
    """Only the fields up to dmDisplayFrequency matter here; the rest is
    padded out so dmSize/the driver copy stay correct."""
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", ctypes.c_long),
        ("dmPositionY", ctypes.c_long),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


def read_display_mode() -> dict[str, float | str]:
    """Primary display's current mode. EnumDisplaySettings reports the real
    mode regardless of this process's DPI awareness (GetSystemMetrics does
    not)."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
    except (AttributeError, OSError):  # non-Windows
        return {}
    mode = DEVMODEW()
    mode.dmSize = ctypes.sizeof(DEVMODEW)
    if not user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS,
                                       ctypes.byref(mode)):
        return {}
    width, height = int(mode.dmPelsWidth), int(mode.dmPelsHeight)
    if not width or not height:
        return {}
    out: dict[str, float | str] = {
        "display.width": float(width),
        "display.height": float(height),
        "display.mode": f"{width} x {height}",
    }
    if mode.dmDisplayFrequency > 1:  # 0 and 1 both mean "hardware default"
        out["display.hz"] = float(mode.dmDisplayFrequency)
    return out


# -- master volume via Core Audio ----------------------------------------
#
# Raw ctypes COM rather than pycaw: no extra dependencies, and the calls
# needed are three vtable slots deep. Slot numbers count IUnknown's
# QueryInterface/AddRef/Release as 0/1/2.

class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, text: str):
        super().__init__()
        ole32 = ctypes.WinDLL("ole32")
        if ole32.CLSIDFromString(ctypes.c_wchar_p(text),
                                 ctypes.byref(self)) != S_OK:
            raise ValueError(f"bad GUID {text!r}")


CLSID_MMDeviceEnumerator = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
IID_IMMDeviceEnumerator = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
IID_IAudioEndpointVolume = "{5CDF2C82-841E-4546-9722-0CF74078229A}"

E_RENDER, E_CONSOLE = 0, 0
SLOT_GET_DEFAULT_ENDPOINT = 4    # IMMDeviceEnumerator
SLOT_ACTIVATE = 3                # IMMDevice
SLOT_GET_MASTER_SCALAR = 9       # IAudioEndpointVolume
SLOT_GET_MUTE = 15               # IAudioEndpointVolume


def _vtable_call(interface, slot, restype, argtypes, *args):
    """Invoke method `slot` on a COM interface pointer."""
    vtable = ctypes.cast(interface,
                         ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
    method = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(
        vtable[0][slot])
    return method(interface, *args)


def _release(interface) -> None:
    if interface:
        _vtable_call(interface, 2, ctypes.c_ulong, ())


class _VolumeReader:
    """Holds the IAudioEndpointVolume for the default output device.

    COM is initialised lazily on the first poll so it lands on whichever
    thread does the polling, and the endpoint is re-acquired whenever a call
    fails - which is what happens when the user switches output device.
    """

    def __init__(self):
        self._endpoint = None
        self._com_thread: int | None = None

    def _ensure_com(self) -> None:
        thread_id = threading.get_ident()
        if self._com_thread == thread_id:
            return
        ole32 = ctypes.WinDLL("ole32")
        hresult = ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        # S_FALSE: already initialised on this thread. RPC_E_CHANGED_MODE:
        # something else (pythonnet/.NET, or pystray) picked the apartment
        # first - the calls below work in either apartment.
        if hresult not in (S_OK, S_FALSE, RPC_E_CHANGED_MODE):
            raise OSError(f"CoInitializeEx failed: 0x{hresult & 0xFFFFFFFF:08x}")
        self._com_thread = thread_id

    def _acquire(self) -> None:
        self._ensure_com()
        ole32 = ctypes.WinDLL("ole32")
        enumerator = ctypes.c_void_p()
        hresult = ole32.CoCreateInstance(
            ctypes.byref(GUID(CLSID_MMDeviceEnumerator)), None, CLSCTX_ALL,
            ctypes.byref(GUID(IID_IMMDeviceEnumerator)),
            ctypes.byref(enumerator))
        if hresult != S_OK:
            raise OSError(f"CoCreateInstance failed: 0x{hresult & 0xFFFFFFFF:08x}")
        device = ctypes.c_void_p()
        try:
            hresult = _vtable_call(
                enumerator, SLOT_GET_DEFAULT_ENDPOINT, ctypes.HRESULT,
                (ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
                E_RENDER, E_CONSOLE, ctypes.byref(device))
            if hresult != S_OK or not device:
                raise OSError("no default audio endpoint")
            endpoint = ctypes.c_void_p()
            hresult = _vtable_call(
                device, SLOT_ACTIVATE, ctypes.HRESULT,
                (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                 ctypes.POINTER(ctypes.c_void_p)),
                ctypes.byref(GUID(IID_IAudioEndpointVolume)), CLSCTX_ALL,
                None, ctypes.byref(endpoint))
            if hresult != S_OK or not endpoint:
                raise OSError("IAudioEndpointVolume unavailable")
            self._endpoint = endpoint
        finally:
            _release(device)
            _release(enumerator)

    def read(self) -> dict[str, float]:
        if self._endpoint is None:
            self._acquire()
        scalar = ctypes.c_float()
        hresult = _vtable_call(self._endpoint, SLOT_GET_MASTER_SCALAR,
                               ctypes.HRESULT, (ctypes.POINTER(ctypes.c_float),),
                               ctypes.byref(scalar))
        if hresult != S_OK:
            # Device invalidated (unplugged, or default output changed).
            self.close()
            raise OSError(f"GetMasterVolumeLevelScalar: "
                          f"0x{hresult & 0xFFFFFFFF:08x}")
        out = {"audio.volume": max(0.0, min(100.0, scalar.value * 100.0))}
        muted = ctypes.c_int()
        if _vtable_call(self._endpoint, SLOT_GET_MUTE, ctypes.HRESULT,
                        (ctypes.POINTER(ctypes.c_int),),
                        ctypes.byref(muted)) == S_OK:
            out["audio.muted"] = 1.0 if muted.value else 0.0
        return out

    def close(self) -> None:
        _release(self._endpoint)
        self._endpoint = None


# -- configured memory speed ---------------------------------------------

RAM_CLOCK_QUERY = ("Get-CimInstance Win32_PhysicalMemory | "
                   "Where-Object ConfiguredClockSpeed | "
                   "Select-Object -First 1 -ExpandProperty ConfiguredClockSpeed")


def read_ram_clock_mts() -> float | None:
    """Configured memory speed in MT/s, via a one-shot CIM query.

    Uses PowerShell rather than the `wmi` package to avoid a pywin32
    dependency. It takes a second or two, hence the background thread in
    WindowsSource - never call this from poll().
    """
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             RAM_CLOCK_QUERY],
            capture_output=True, text=True, timeout=30,
            creationflags=creationflags)
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("RAM clock query failed: %s", exc)
        return None
    text = result.stdout.strip().splitlines()
    if result.returncode != 0 or not text:
        return None
    try:
        speed = float(text[0].strip())
    except ValueError:
        return None
    return speed if speed > 0 else None


class WindowsSource(SensorSource):
    name = "windows"

    def __init__(self):
        if sys.platform != "win32":
            from .base import SensorError

            raise SensorError("Windows-only sensor source")
        self._display: dict[str, float | str] = read_display_mode()
        self._display_checked = time.monotonic()
        self._volume = _VolumeReader()
        self._volume_failures = 0

        # ConfiguredClockSpeed never changes while running, so fetch it once
        # off the sensor thread and cache it.
        self._ram_clock: dict[str, float] = {}
        threading.Thread(target=self._fetch_ram_clock, name="ram-clock",
                         daemon=True).start()

    def _fetch_ram_clock(self) -> None:
        mts = read_ram_clock_mts()
        if mts is None:
            return
        # WMI reports transfers per second; AIDA64 shows the real DDR clock.
        self._ram_clock = {"ram.clock_mts": mts, "ram.clock_mhz": mts / 2.0}

    def poll(self) -> dict[str, float | str]:
        now = time.monotonic()
        if now - self._display_checked >= DISPLAY_REFRESH:
            self._display = read_display_mode()
            self._display_checked = now

        out: dict[str, float | str] = dict(self._display)
        out.update(self._ram_clock)

        if self._volume_failures < VOLUME_MAX_FAILURES:
            try:
                out.update(self._volume.read())
                self._volume_failures = 0
            except Exception as exc:
                # Transient failures (default device switched) recover on the
                # next poll; give up after a few so a machine with no audio
                # endpoint isn't retrying COM every second forever.
                self._volume_failures += 1
                if self._volume_failures == VOLUME_MAX_FAILURES:
                    log.warning("giving up on audio.volume: %s", exc)
                else:
                    log.debug("volume read failed: %s", exc)
        return out

    def close(self) -> None:
        self._volume.close()
