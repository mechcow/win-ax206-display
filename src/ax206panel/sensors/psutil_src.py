"""psutil sensor source: RAM, network throughput, disk usage/IO, CPU
load/frequency/per-core, swap, uptime, process count, local IP.

Also provides cpu.load as a fallback; the LHM source overrides it when
available (see merge order in sensors/__init__.py).
"""

from __future__ import annotations

import socket
import time

import psutil

from .base import SensorSource

GIB = 1024 ** 3
MIB = 1024 ** 2
KIB = 1024
IP_REFRESH = 30.0  # seconds between local-IP lookups


def local_ip() -> str:
    """Local (LAN) IP of the default route interface. The UDP connect
    never sends a packet - it just makes the OS pick a source address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "no network"


class PsutilSource(SensorSource):
    name = "psutil"

    def __init__(self, disk_path: str = "C:\\"):
        self._disk_path = disk_path
        # Prime the counters so the first poll() reports a rate, not garbage
        self._last_net = psutil.net_io_counters()
        self._last_disk = psutil.disk_io_counters()
        self._last_time = time.monotonic()
        psutil.cpu_percent(interval=None)  # first call always returns 0.0
        psutil.cpu_percent(interval=None, percpu=True)
        self._ip = local_ip()
        self._ip_checked = time.monotonic()

    def poll(self) -> dict[str, float | str]:
        out: dict[str, float | str] = {}

        vm = psutil.virtual_memory()
        out["ram.percent"] = float(vm.percent)
        out["ram.used_gb"] = (vm.total - vm.available) / GIB
        out["ram.used_mb"] = (vm.total - vm.available) / MIB
        out["ram.total_gb"] = vm.total / GIB

        swap = psutil.swap_memory()
        out["swap.percent"] = float(swap.percent)
        out["swap.used_gb"] = swap.used / GIB

        now = time.monotonic()
        dt = max(1e-6, now - self._last_time)

        net = psutil.net_io_counters()
        out["net.down_mbps"] = (net.bytes_recv - self._last_net.bytes_recv) * 8 / dt / 1e6
        out["net.up_mbps"] = (net.bytes_sent - self._last_net.bytes_sent) * 8 / dt / 1e6
        # KB/s alongside Mbps: format strings can't convert units, so a
        # theme that wants "4.2 KB/s" needs its own key.
        out["net.down_kbps"] = (net.bytes_recv - self._last_net.bytes_recv) / dt / KIB
        out["net.up_kbps"] = (net.bytes_sent - self._last_net.bytes_sent) / dt / KIB
        out["net.recv_gb"] = net.bytes_recv / GIB   # since boot
        out["net.sent_gb"] = net.bytes_sent / GIB
        self._last_net = net

        disk_io = psutil.disk_io_counters()
        if disk_io is not None and self._last_disk is not None:
            out["disk.read_mbps"] = (disk_io.read_bytes - self._last_disk.read_bytes) / dt / 1e6
            out["disk.write_mbps"] = (disk_io.write_bytes - self._last_disk.write_bytes) / dt / 1e6
        self._last_disk = disk_io
        self._last_time = now

        out["disk.used_percent"] = float(psutil.disk_usage(self._disk_path).percent)
        out["cpu.load"] = float(psutil.cpu_percent(interval=None))
        for i, load in enumerate(psutil.cpu_percent(interval=None, percpu=True)):
            out[f"cpu.core{i}.load"] = float(load)
        freq = psutil.cpu_freq()
        if freq is not None and freq.current:
            out["cpu.freq_ghz"] = freq.current / 1000.0

        out["proc.count"] = float(len(psutil.pids()))
        out["uptime.hours"] = (time.time() - psutil.boot_time()) / 3600.0

        # The IP almost never changes; don't hit the socket API every second
        if now - self._ip_checked >= IP_REFRESH:
            self._ip = local_ip()
            self._ip_checked = now
        out["net.ip"] = self._ip

        return out
