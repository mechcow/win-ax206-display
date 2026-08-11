"""RTSS shared-memory parsing and the frame-rate source.

RTSS itself is not needed: the layout handling is exercised against
synthetic buffers, and RtssSource takes its reader as a constructor
argument so staleness can be driven deterministically.
"""

import struct

import pytest

from ax206panel.sensors.rtss import (SIGNATURE, AppEntry, RtssSource,
                                     parse_apps)

# Deliberately not the size of any real RTSS build: every offset must come
# from the header, so a version that grew its entries still parses.
ENTRY_SIZE = 512
ARR_OFFSET = 4096


def build_block(entries, entry_size=ENTRY_SIZE, arr_offset=ARR_OFFSET,
                signature=SIGNATURE, version=0x00020000):
    """A shared-memory snapshot holding `entries` of (pid, name, t0, t1, frames)."""
    buf = bytearray(arr_offset + len(entries) * entry_size)
    struct.pack_into("<5I", buf, 0, signature, version, entry_size,
                     arr_offset, len(entries))
    for i, (pid, name, time0, time1, frames) in enumerate(entries):
        base = arr_offset + i * entry_size
        struct.pack_into("<I", buf, base, pid)
        buf[base + 4:base + 4 + len(name)] = name.encode("mbcs")
        struct.pack_into("<3I", buf, base + 268, time0, time1, frames)
    return bytes(buf)


def test_parse_reads_entries_using_header_stride():
    buf = build_block([
        (1234, r"C:\games\doom.exe", 1000, 2000, 120),
        (5678, r"D:\quake.exe", 500, 1500, 60),
    ])
    apps = parse_apps(buf)
    assert [a.pid for a in apps] == [1234, 5678]
    assert [a.exe for a in apps] == ["doom.exe", "quake.exe"]
    assert apps[0].fps == pytest.approx(120.0)   # 120 frames in 1000 ms
    assert apps[1].fps == pytest.approx(60.0)


def test_parse_skips_free_slots():
    buf = build_block([(0, "", 0, 0, 0), (99, "a.exe", 0, 1000, 30),
                       (0, "", 0, 0, 0)])
    assert [a.pid for a in parse_apps(buf)] == [99]


def test_parse_rejects_foreign_or_truncated_blocks():
    assert parse_apps(b"") == []
    assert parse_apps(b"\x00" * 8) == []
    assert parse_apps(build_block([(1, "a.exe", 0, 1, 1)],
                                  signature=0xDEADBEEF)) == []
    assert parse_apps(build_block([(1, "a.exe", 0, 1, 1)],
                                  version=0x00010000)) == []
    # header promises an entry the buffer does not contain
    truncated = build_block([(1, "a.exe", 0, 1000, 30)])[:ARR_OFFSET + 100]
    assert parse_apps(truncated) == []


def test_fps_none_for_degenerate_windows():
    assert AppEntry(1, "a.exe", 1000, 1000, 60).fps is None   # zero-length
    assert AppEntry(1, "a.exe", 2000, 1000, 60).fps is None   # timer wrapped
    assert AppEntry(1, "a.exe", 0, 1000, 0).fps is None       # nothing drawn


def test_source_reports_only_apps_whose_window_advanced():
    frames = [build_block([(7, r"C:\g.exe", 0, 1000, 60)]),
              build_block([(7, r"C:\g.exe", 0, 1000, 60)]),   # unchanged
              build_block([(7, r"C:\g.exe", 1000, 2000, 90)])]
    source = RtssSource(reader=lambda: frames.pop(0))

    assert source.poll() == {}, "first poll only establishes the baseline"
    assert source.poll() == {}, "a game that exited leaves its slot behind"
    assert source.poll() == {"fps.value": pytest.approx(90.0),
                             "fps.app": "g.exe"}


def test_source_prefers_the_most_recently_updated_app():
    frames = [build_block([(11, r"C:\old.exe", 0, 1000, 60),
                           (22, r"C:\new.exe", 0, 5000, 500)]),
              build_block([(11, r"C:\old.exe", 1000, 2000, 60),
                           (22, r"C:\new.exe", 5000, 6000, 200)])]
    source = RtssSource(reader=lambda: frames.pop(0))
    source.poll()
    assert source.poll()["fps.app"] == "new.exe"


def test_source_is_quiet_without_rtss():
    source = RtssSource(reader=lambda: None)
    assert source.poll() == {}
    assert source.poll() == {}


def test_source_survives_a_failing_reader():
    def boom():
        raise OSError("mapping vanished")

    assert RtssSource(reader=lambda: None).poll() == {}
    source = RtssSource(reader=lambda: None)
    source._read = boom
    assert source.poll() == {}
