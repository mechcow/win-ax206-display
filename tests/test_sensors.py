"""Tests for the psutil and Windows sensor sources, and the merge logic.

LHM needs the .NET DLL and admin rights, so it is exercised manually via
`ax206-panel --sensors`, not here.
"""

import sys

import pytest

from ax206panel.sensors.base import SensorSource, merge_polls
from ax206panel.sensors.psutil_src import PsutilSource

REQUIRED_KEYS = {
    "ram.percent", "ram.used_gb", "ram.used_mb", "ram.total_gb",
    "swap.percent", "swap.used_gb",
    "net.down_mbps", "net.up_mbps", "net.down_kbps", "net.up_kbps",
    "net.recv_gb", "net.sent_gb",
    "disk.used_percent", "cpu.load", "cpu.core0.load",
    "proc.count", "uptime.hours",
}

# Sensors that report text, not numbers - only text widgets can show them
STRING_KEYS = {"net.ip"}


def test_psutil_poll_keys_and_types():
    values = PsutilSource().poll()
    assert REQUIRED_KEYS | STRING_KEYS <= values.keys()
    assert all(isinstance(v, str if k in STRING_KEYS else float)
               for k, v in values.items())


def test_psutil_values_sane():
    values = PsutilSource().poll()
    assert 0 <= values["ram.percent"] <= 100
    assert 0 < values["ram.used_gb"] <= values["ram.total_gb"]
    assert values["net.down_mbps"] >= 0
    assert 0 <= values["disk.used_percent"] <= 100


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only source")
def test_windows_source_display_and_volume():
    from ax206panel.sensors.windows_src import WindowsSource

    values = WindowsSource().poll()
    # A display is always present; audio and the RAM clock are best effort
    # (no endpoint, or the background CIM query still running).
    assert values["display.width"] >= 640
    assert values["display.height"] >= 480
    assert isinstance(values["display.mode"], str)
    assert "x" in values["display.mode"]
    if "display.hz" in values:
        assert values["display.hz"] > 0
    if "audio.volume" in values:
        assert 0 <= values["audio.volume"] <= 100


def test_merge_later_source_wins():
    class Fake(SensorSource):
        def __init__(self, name, values):
            self.name = name
            self._values = values

        def poll(self):
            return dict(self._values)

    merged = merge_polls([
        Fake("a", {"cpu.load": 1.0, "only.a": 2.0}),
        Fake("b", {"cpu.load": 9.0}),
    ])
    assert merged == {"cpu.load": 9.0, "only.a": 2.0}
