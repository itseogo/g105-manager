"""System telemetry (CPU, RAM, GPU, Network) and PipeWire/PulseAudio volume monitor.

Lightweight, zero-external-dependency Linux collectors powering the
Logitech G15 160x43 LCD System Monitor and live Volume Bar overlay.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

logger = logging.getLogger(__name__)

_PCT_RE = re.compile(r"(\d+)%")


@dataclass
class SystemStats:
    """Snapshot of live Linux system metrics."""

    cpu_total_pct: float = 0.0
    cpu_cores_pct: List[float] = field(default_factory=list)
    cpu_freq_mhz: Optional[float] = None
    cpu_temp_c: Optional[float] = None
    gpu_temp_c: Optional[float] = None
    gpu_usage_pct: Optional[float] = None
    gpu_vram_pct: Optional[float] = None
    ram_used_pct: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    net_down_kbps: float = 0.0
    net_up_kbps: float = 0.0


def list_network_interfaces() -> List[str]:
    """Return all available non-loopback Linux network interfaces from /sys/class/net."""
    net_root = Path("/sys/class/net")
    if not net_root.is_dir():
        return []
    ifaces: List[str] = []
    for entry in sorted(net_root.iterdir()):
        name = entry.name
        if name == "lo":
            continue
        ifaces.append(name)
    return ifaces


class SystemStatsCollector:
    """Reads CPU, RAM, Network, and optional GPU/Temp stats from Linux sysfs & /proc."""

    def __init__(self) -> None:
        self._prev_cpu: dict[str, Tuple[int, int]] = {}
        self._prev_net: Optional[Tuple[str, float, int, int]] = None
        self._last_gpu_poll: float = 0.0
        self._cached_gpu: Tuple[Optional[float], Optional[float], Optional[float]] = (
            None,
            None,
            None,
        )
        self._has_nvidia_smi: bool = shutil.which("nvidia-smi") is not None

    def sample(self, net_interface: str = "auto") -> SystemStats:
        stats = SystemStats()
        stats.cpu_total_pct, stats.cpu_cores_pct = self._read_cpu_usage()
        stats.cpu_freq_mhz = self._read_cpu_freq_mhz()
        stats.cpu_temp_c = self._read_cpu_temp()
        stats.ram_used_pct, stats.ram_used_gb, stats.ram_total_gb = self._read_ram()
        stats.net_down_kbps, stats.net_up_kbps = self._read_network_kbps(net_interface)
        stats.gpu_temp_c, stats.gpu_usage_pct, stats.gpu_vram_pct = self._read_gpu()
        return stats

    def _read_cpu_usage(self) -> Tuple[float, List[float]]:
        total_pct = 0.0
        cores: List[float] = []
        try:
            lines = Path("/proc/stat").read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0.0, []

        for line in lines:
            if not line.startswith("cpu"):
                break
            parts = line.split()
            name = parts[0]
            try:
                nums = [int(x) for x in parts[1:]]
            except ValueError:
                continue
            if len(nums) < 4:
                continue
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
            total = sum(nums)
            prev = self._prev_cpu.get(name)
            self._prev_cpu[name] = (total, idle)
            if prev is None:
                pct = 0.0
            else:
                d_total = total - prev[0]
                d_idle = idle - prev[1]
                pct = (100.0 * (d_total - d_idle) / d_total) if d_total > 0 else 0.0
                pct = max(0.0, min(100.0, pct))
            if name == "cpu":
                total_pct = pct
            else:
                cores.append(pct)
        return total_pct, cores

    @staticmethod
    def _read_cpu_freq_mhz() -> Optional[float]:
        # 1. Try cpufreq sysfs
        freqs: List[float] = []
        cpu_root = Path("/sys/devices/system/cpu")
        if cpu_root.is_dir():
            for f in sorted(cpu_root.glob("cpu[0-9]*/cpufreq/scaling_cur_freq")):
                try:
                    khz = int(f.read_text(encoding="utf-8").strip())
                    if khz > 0:
                        freqs.append(khz / 1000.0)
                except (OSError, ValueError):
                    pass
        if freqs:
            return sum(freqs) / len(freqs)

        # 2. Fallback to /proc/cpuinfo (works inside VMs too)
        try:
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
                if line.lower().startswith("cpu mhz"):
                    return float(line.split(":", 1)[1].strip())
        except (OSError, ValueError):
            pass
        return None

    @staticmethod
    def _read_cpu_temp() -> Optional[float]:
        hwmon_root = Path("/sys/class/hwmon")
        preferred_drivers = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz")
        fallback_temp: Optional[float] = None
        if hwmon_root.is_dir():
            for hdir in sorted(hwmon_root.glob("hwmon*")):
                try:
                    name = (hdir / "name").read_text(encoding="utf-8").strip().lower()
                except OSError:
                    continue
                temp_file = hdir / "temp1_input"
                if not temp_file.is_file():
                    continue
                try:
                    val_c = int(temp_file.read_text(encoding="utf-8").strip()) / 1000.0
                except (OSError, ValueError):
                    continue
                if not (0.0 < val_c < 130.0):
                    continue
                if any(drv in name for drv in preferred_drivers):
                    return val_c
                if fallback_temp is None:
                    fallback_temp = val_c

        # Fallback: thermal zones
        thermal_root = Path("/sys/class/thermal")
        if thermal_root.is_dir():
            for tz in sorted(thermal_root.glob("thermal_zone*/temp")):
                try:
                    val_c = int(tz.read_text(encoding="utf-8").strip()) / 1000.0
                    if 0.0 < val_c < 130.0:
                        return val_c
                except (OSError, ValueError):
                    pass
        return fallback_temp

    @staticmethod
    def _read_ram() -> Tuple[float, float, float]:
        info: dict[str, int] = {}
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if ":" not in line:
                    continue
                k, rest = line.split(":", 1)
                parts = rest.strip().split()
                if parts:
                    try:
                        info[k] = int(parts[0])  # kB
                    except ValueError:
                        pass
        except OSError:
            return 0.0, 0.0, 0.0

        total_kb = info.get("MemTotal", 0)
        avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
        if total_kb <= 0:
            return 0.0, 0.0, 0.0
        used_kb = max(0, total_kb - avail_kb)
        pct = 100.0 * used_kb / total_kb
        return pct, used_kb / (1024 * 1024), total_kb / (1024 * 1024)

    def _read_network_kbps(self, selected_iface: str = "auto") -> Tuple[float, float]:
        now = time.monotonic()
        rx_total = 0
        tx_total = 0
        target = (selected_iface or "auto").strip()
        try:
            lines = Path("/proc/net/dev").read_text(encoding="utf-8").splitlines()[2:]
        except OSError:
            return 0.0, 0.0

        for line in lines:
            if ":" not in line:
                continue
            iface, data = line.split(":", 1)
            iface = iface.strip()
            if target != "auto":
                if iface != target:
                    continue
            else:
                if iface == "lo" or iface.startswith(("docker", "veth", "virbr")):
                    continue
            cols = data.split()
            if len(cols) >= 9:
                try:
                    rx_total += int(cols[0])
                    tx_total += int(cols[8])
                except ValueError:
                    pass

        if self._prev_net is None or self._prev_net[0] != target:
            self._prev_net = (target, now, rx_total, tx_total)
            return 0.0, 0.0

        _, prev_t, prev_rx, prev_tx = self._prev_net
        self._prev_net = (target, now, rx_total, tx_total)
        dt = max(0.05, now - prev_t)
        down_kbps = max(0.0, (rx_total - prev_rx) / 1024.0 / dt)
        up_kbps = max(0.0, (tx_total - prev_tx) / 1024.0 / dt)
        return down_kbps, up_kbps

    def _read_gpu(self) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        now = time.monotonic()
        if now - self._last_gpu_poll < 2.0:
            return self._cached_gpu
        self._last_gpu_poll = now

        # 1. Try NVIDIA via nvidia-smi
        if self._has_nvidia_smi:
            try:
                proc = subprocess.run(
                    [
                        "nvidia-smi",
                        "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=1.0,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    parts = [p.strip() for p in proc.stdout.splitlines()[0].split(",")]
                    if len(parts) >= 4:
                        temp = float(parts[0])
                        util = float(parts[1])
                        mem_used = float(parts[2])
                        mem_tot = float(parts[3])
                        vram_pct = (100.0 * mem_used / mem_tot) if mem_tot > 0 else 0.0
                        self._cached_gpu = (temp, util, vram_pct)
                        return self._cached_gpu
            except (OSError, ValueError, subprocess.SubprocessError):
                pass

        # 2. Try AMD/Intel sysfs (/sys/class/drm/card*/device)
        drm_root = Path("/sys/class/drm")
        if drm_root.is_dir():
            for card_dev in sorted(drm_root.glob("card[0-9]/device")):
                temp_c: Optional[float] = None
                busy_pct: Optional[float] = None
                vram_pct: Optional[float] = None

                for tf in card_dev.glob("hwmon/hwmon*/temp1_input"):
                    try:
                        temp_c = int(tf.read_text(encoding="utf-8").strip()) / 1000.0
                        break
                    except (OSError, ValueError):
                        pass

                busy_file = card_dev / "gpu_busy_percent"
                if busy_file.is_file():
                    try:
                        busy_pct = float(busy_file.read_text(encoding="utf-8").strip())
                    except (OSError, ValueError):
                        pass

                v_used = card_dev / "mem_info_vram_used"
                v_tot = card_dev / "mem_info_vram_total"
                if v_used.is_file() and v_tot.is_file():
                    try:
                        u = float(v_used.read_text(encoding="utf-8").strip())
                        t = float(v_tot.read_text(encoding="utf-8").strip())
                        if t > 0:
                            vram_pct = 100.0 * u / t
                    except (OSError, ValueError):
                        pass

                if temp_c is not None or busy_pct is not None:
                    self._cached_gpu = (temp_c, busy_pct, vram_pct)
                    return self._cached_gpu

        # 3. Fallback: scan /sys/class/hwmon directly for GPU drivers (amdgpu/nouveau/radeon/i915/xe)
        hwmon_root = Path("/sys/class/hwmon")
        gpu_drivers = ("amdgpu", "nouveau", "radeon", "i915", "xe", "nvidia")
        if hwmon_root.is_dir():
            for hdir in sorted(hwmon_root.glob("hwmon*")):
                try:
                    name = (hdir / "name").read_text(encoding="utf-8").strip().lower()
                except OSError:
                    continue
                if any(drv in name for drv in gpu_drivers):
                    tf = hdir / "temp1_input"
                    if tf.is_file():
                        try:
                            val_c = int(tf.read_text(encoding="utf-8").strip()) / 1000.0
                            if 0.0 < val_c < 130.0:
                                self._cached_gpu = (val_c, None, None)
                                return self._cached_gpu
                        except (OSError, ValueError):
                            pass

        self._cached_gpu = (None, None, None)
        return self._cached_gpu


def read_system_volume() -> Tuple[Optional[int], bool]:
    """Read current system output volume percentage (0..150) and mute state."""
    # 1. wpctl (PipeWire / WirePlumber - fast & locale-independent)
    if shutil.which("wpctl"):
        try:
            proc = subprocess.run(
                ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                # Example: "Volume: 0.40" or "Volume: 0.40 [MUTED]"
                out = proc.stdout.strip()
                m = re.search(r"([0-9]+[.,][0-9]+)", out)
                if m:
                    pct = int(round(float(m.group(1).replace(",", ".")) * 100))
                    muted = "MUTED" in out.upper()
                    return max(0, min(150, pct)), muted
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    # 2. pactl (PulseAudio / PipeWire-Pulse)
    if shutil.which("pactl"):
        try:
            vol_proc = subprocess.run(
                ["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            mute_proc = subprocess.run(
                ["pactl", "get-sink-mute", "@DEFAULT_SINK@"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if vol_proc.returncode == 0:
                matches = [int(x) for x in _PCT_RE.findall(vol_proc.stdout)]
                if matches:
                    pct = int(round(sum(matches) / len(matches)))
                    mute_out = mute_proc.stdout.lower()
                    muted = any(w in mute_out for w in ("yes", "ja", "true"))
                    return max(0, min(150, pct)), muted
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    return None, False


class VolumeMonitor:
    """Event-driven background monitor firing callbacks whenever system volume or mute changes."""

    def __init__(self, on_volume_change: Callable[[int, bool], None]) -> None:
        self._on_change = on_volume_change
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen[str]] = None
        self._last_state: Optional[Tuple[int, bool]] = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        # Capture initial baseline so startup doesn't trigger a spurious overlay
        vol, muted = read_system_volume()
        if vol is not None:
            self._last_state = (vol, muted)
        self._thread = threading.Thread(
            target=self._run, name="G15VolumeMonitor", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                pass
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except OSError:
                    pass
            self._proc = None
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def _check_and_emit(self) -> None:
        vol, muted = read_system_volume()
        if vol is None:
            return
        state = (vol, muted)
        if state != self._last_state:
            self._last_state = state
            try:
                self._on_change(vol, muted)
            except Exception:
                logger.exception("Volume callback error")

    def _run(self) -> None:
        # Prefer event-driven `pactl subscribe` (instant, ~0% CPU)
        if shutil.which("pactl"):
            while not self._stop_event.is_set():
                try:
                    env = dict(
                        __import__("os").environ,
                        LC_ALL="C",
                        LANG="C",
                    )
                    self._proc = subprocess.Popen(
                        ["pactl", "subscribe"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        text=True,
                        env=env,
                        bufsize=1,
                    )
                    assert self._proc.stdout is not None
                    for line in self._proc.stdout:
                        if self._stop_event.is_set():
                            break
                        lower = line.lower()
                        if "sink" in lower and ("change" in lower or "new" in lower):
                            self._check_and_emit()
                except Exception as exc:
                    logger.debug("pactl subscribe ended: %s", exc)
                finally:
                    if self._proc is not None:
                        try:
                            self._proc.terminate()
                            self._proc.wait(timeout=0.5)
                        except Exception:
                            pass
                        self._proc = None
                if not self._stop_event.is_set():
                    self._stop_event.wait(2.0)
        else:
            # Fallback polling if pactl is unavailable
            while not self._stop_event.is_set():
                self._check_and_emit()
                self._stop_event.wait(0.25)
