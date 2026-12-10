"""Logitech G105 (046d:c248) & G15 (046d:c227 / c222) HID & evdev discovery/listener.

Supported hardware:
  1. Logitech G105 (046d:c248) via hidapi / /dev/hidraw* (Interface 1, Usage Page 0xff00):
     - Input Report 0x03 (3 bytes): [0x03, g_mask, m_mask]
       * g_mask: G1=0x01 .. G6=0x20
       * m_mask: M1=0x01, M2=0x02, M3=0x04, MR=0x08
     - Feature Report 0x06 (2 bytes): M-LEDs [0x06, mask] (M1=0x01, M2=0x02, M3=0x04, MR=0x08)
     - Feature Report 0x08 (7 bytes): Disable default F1–F6 mapping on Interface 0

  2. Logitech G15 Refresh / v2 (046d:c227) & G15 v1 (046d:c222):
     Note: On the G15 Refresh, the standard keyboard is 046d:c226 while the
     G1–G6 / M1–M3 keys and LCD live on the companion USB device 046d:c227!
     - Preferred on Linux >= 5.5: kernel driver `hid-lg-g15` exposes a dedicated
       evdev device (/dev/input/eventX) sending KEY_MACRO1..KEY_MACRO6 (0x290..0x295)
       and KEY_MACRO_PRESET1..3 (0x2b3..0x2b5), plus M-LEDs under
       /sys/class/leds/g15::m{1,2,3}/brightness.
     - Fallback (if hid-lg-g15 is not bound): raw /dev/hidraw* Report 0x02 (5 bytes):
       * data[1] bits 0..5: G1..G6
       * data[1] bit 6 (0x40): M1, bit 7 (0x80): M2
       * data[2] bit 5 (0x20): M3, bit 6 (0x40): MR
"""

from __future__ import annotations

import fcntl
import logging
import os
import select
import struct
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import (
    EVDEV_LG_G15_PIDS,
    PID_G105,
    PID_G15_V1_GKEYS,
    PID_G15_V2_GKEYS,
    PID_G15_V2_KBD,
    PID_G510_AUDIO,
    PID_G510_NO_AUDIO,
    SUPPORTED_GKEY_PIDS,
    VENDOR_ID,
)

from .i18n import tr

logger = logging.getLogger(__name__)

# Logitech G105 HID Report IDs and bitmasks (verified against sidewinderd g105.cpp)
REPORT_ID_G105_GM_KEYS = 0x03
REPORT_ID_GM_KEYS = REPORT_ID_G105_GM_KEYS  # backwards-compatible alias
FEATURE_REPORT_M_LEDS = 0x06
FEATURE_REPORT_UNBIND_GKEYS = 0x08
FEATURE_REPORT_UNBIND_GKEYS_SIZE = 7

# Logitech G15 v2 raw HID Report ID
REPORT_ID_G15_V2_GM_KEYS = 0x02

G_KEY_BITS: Tuple[Tuple[int, str], ...] = (
    (0x01, "G1"),
    (0x02, "G2"),
    (0x04, "G3"),
    (0x08, "G4"),
    (0x10, "G5"),
    (0x20, "G6"),
)

M_KEY_BITS: Tuple[Tuple[int, str], ...] = (
    (0x01, "M1"),
    (0x02, "M2"),
    (0x04, "M3"),
    (0x08, "MR"),
)

M_LED_MASKS = {
    "M1": 0x01,
    "M2": 0x02,
    "M3": 0x04,
}
G105_MR_LED_MASK = 0x08
G105_ALL_LEDS_MASK = 0x0F  # M1 (0x01) | M2 (0x02) | M3 (0x04) | MR (0x08)

# Linux input-event-codes.h constants emitted by kernel `hid-lg-g15` (G15 v1/v2 & G510)
EV_KEY = 0x01
EVDEV_KEY_MAP = {
    **{0x290 + i: ("G", f"G{i + 1}") for i in range(18)},  # KEY_MACRO1..KEY_MACRO18
    0x2B3: ("M", "M1"),      # KEY_MACRO_PRESET1
    0x2B4: ("M", "M2"),      # KEY_MACRO_PRESET2
    0x2B5: ("M", "M3"),      # KEY_MACRO_PRESET3
    0x2B0: ("M", "MR"),      # KEY_MACRO_RECORD_START
    0x2B8: ("LCD", "LCD1"),  # KEY_KBD_LCD_MENU1 (round switch button next to display)
    0x2B9: ("LCD", "LCD2"),  # KEY_KBD_LCD_MENU2
    0x2BA: ("LCD", "LCD3"),  # KEY_KBD_LCD_MENU3
    0x2BB: ("LCD", "LCD4"),  # KEY_KBD_LCD_MENU4
    0x2BC: ("LCD", "LCD5"),  # KEY_KBD_LCD_MENU5
}

# struct input_event on 64-bit Linux: long tv_sec, long tv_usec, uint16 type, uint16 code, int32 value
_INPUT_EVENT_FMT = "llHHi"
_INPUT_EVENT_SIZE = struct.calcsize(_INPUT_EVENT_FMT)


def _hidiocsfeature(length: int) -> int:
    """Linux ioctl number for HIDIOCSFEATURE(len)."""
    return (3 << 30) | (length << 16) | (ord("H") << 8) | 0x06


@dataclass
class G105InterfaceInfo:
    """Metadata for a discovered Logitech G105/G15 hidraw or evdev interface."""

    dev_path: str
    product_id: int = PID_G105
    interface_number: Optional[int] = None
    usage_page: Optional[int] = None
    hid_name: str = "Logitech G105"
    hid_phys: str = ""
    driver: str = ""
    readable: bool = False
    writable: bool = False
    hidapi_path: Optional[bytes] = None
    source: str = "sysfs"  # "sysfs" (hidraw), "hidapi", or "evdev"

    @property
    def model_name(self) -> str:
        return SUPPORTED_GKEY_PIDS.get(
            self.product_id,
            "Logitech G15 Refresh Tastatur (ohne G-Tasten-Interface)"
            if self.product_id == PID_G15_V2_KBD
            else f"Logitech (046d:{self.product_id:04x})",
        )

    @property
    def is_gkey_interface(self) -> bool:
        """True if this interface delivers G-keys and M1–M3 keys."""
        if self.product_id == PID_G15_V2_KBD:
            return False
        if self.source == "evdev" and self.product_id in EVDEV_LG_G15_PIDS:
            return True
        if self.product_id in (PID_G15_V2_GKEYS, PID_G15_V1_GKEYS):
            return True
        if self.product_id in (PID_G510_NO_AUDIO, PID_G510_AUDIO):
            # G510 Interface 0 = standard keyboard, Interface 1 = G-keys + LCD
            return self.interface_number == 1 or self.hid_phys.endswith("/input1")
        if self.usage_page == 0xFF00:
            return True
        if self.interface_number == 1:
            return True
        if self.hid_phys.endswith("/input1"):
            return True
        return False


def _parse_uevent(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                result[k.strip()] = v.strip()
    except OSError:
        pass
    return result


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _read_usb_interface_number(hidraw_sys_path: Path) -> Optional[int]:
    """Walk up from /sys/class/hidraw/hidrawX/device to find bInterfaceNumber."""
    try:
        current = (hidraw_sys_path / "device").resolve()
    except OSError:
        return None
    for _ in range(5):
        iface_file = current / "bInterfaceNumber"
        if iface_file.is_file():
            try:
                return int(iface_file.read_text(encoding="utf-8").strip(), 16)
            except (OSError, ValueError):
                return None
        if current.parent == current:
            break
        current = current.parent
    return None


def has_g15_keyboard_without_gkeys() -> bool:
    """Return True if G15 Refresh standard keyboard (046d:c226) is connected without 046d:c227."""
    seen_pids = set()
    hidraw_root = Path("/sys/class/hidraw")
    if hidraw_root.is_dir():
        for entry in hidraw_root.glob("hidraw*"):
            hid_id = _parse_uevent(entry / "device" / "uevent").get("HID_ID", "").upper()
            parts = hid_id.split(":")
            if len(parts) == 3 and parts[1].endswith("046D"):
                try:
                    seen_pids.add(int(parts[2], 16))
                except ValueError:
                    pass
    return PID_G15_V2_KBD in seen_pids and PID_G15_V2_GKEYS not in seen_pids


def _discover_evdev_g15_interfaces() -> List[G105InterfaceInfo]:
    """Find /dev/input/eventX devices created by Linux kernel `hid-lg-g15`."""
    results: List[G105InterfaceInfo] = []
    input_root = Path("/sys/class/input")
    if not input_root.is_dir():
        return results

    for entry in sorted(input_root.glob("event*")):
        dev_dir = entry / "device"
        vendor_hex = _read_text(dev_dir / "id" / "vendor").lower()
        product_hex = _read_text(dev_dir / "id" / "product").lower()
        if vendor_hex != f"{VENDOR_ID:04x}":
            continue
        try:
            pid = int(product_hex, 16)
        except ValueError:
            continue
        if pid not in EVDEV_LG_G15_PIDS:
            continue

        dev_path = f"/dev/input/{entry.name}"
        name = _read_text(dev_dir / "name") or SUPPORTED_GKEY_PIDS.get(pid, "Logitech G-Series")
        phys = _read_text(dev_dir / "phys")
        # On G510 (c22d/c22e), standard keyboard & consumer control share the same PID:
        # only select the dedicated `hid-lg-g15` Gaming Keys evdev device!
        if pid in (PID_G510_NO_AUDIO, PID_G510_AUDIO):
            lower_name = name.lower()
            if "gaming keys" not in lower_name and "g15" not in lower_name and "g510" not in lower_name:
                continue
            if "consumer control" in lower_name:
                continue
        results.append(
            G105InterfaceInfo(
                dev_path=dev_path,
                product_id=pid,
                interface_number=0,
                hid_name=name,
                hid_phys=phys,
                driver="hid-lg-g15",
                readable=os.access(dev_path, os.R_OK),
                writable=os.access(dev_path, os.W_OK),
                source="evdev",
            )
        )
    return results


def discover_g105_interfaces(include_companion_kbd: bool = False) -> List[G105InterfaceInfo]:
    """Discover all interfaces for Logitech G105 (046d:c248) and G15 (046d:c227 / c222).

    Returns candidates sorted by priority:
      1. Native kernel `hid-lg-g15` evdev device for G15 (046d:c227 / c222)
      2. G105 auxiliary hidraw Interface 1 (046d:c248) or G15 hidraw fallback
    """
    found: List[G105InterfaceInfo] = []
    found.extend(_discover_evdev_g15_interfaces())

    target_pids = set(SUPPORTED_GKEY_PIDS.keys())
    if include_companion_kbd:
        target_pids.add(PID_G15_V2_KBD)

    hidraw_by_path: dict[str, G105InterfaceInfo] = {}

    # 1. Inspect Linux /sys/class/hidraw
    hidraw_root = Path("/sys/class/hidraw")
    if hidraw_root.is_dir():
        for entry in sorted(hidraw_root.glob("hidraw*")):
            uevent = _parse_uevent(entry / "device" / "uevent")
            hid_id = uevent.get("HID_ID", "").upper()
            parts = hid_id.split(":")
            if len(parts) != 3 or not parts[1].endswith(f"{VENDOR_ID:04X}"):
                continue
            try:
                pid = int(parts[2], 16)
            except ValueError:
                continue
            if pid not in target_pids:
                continue

            dev_path = f"/dev/{entry.name}"
            iface_num = _read_usb_interface_number(entry)
            hid_phys = uevent.get("HID_PHYS", "")
            if iface_num is None and "/input" in hid_phys:
                try:
                    iface_num = int(hid_phys.rsplit("/input", 1)[1])
                except ValueError:
                    pass

            hidraw_by_path[dev_path] = G105InterfaceInfo(
                dev_path=dev_path,
                product_id=pid,
                interface_number=iface_num,
                hid_name=uevent.get("HID_NAME", SUPPORTED_GKEY_PIDS.get(pid, "Logitech")),
                hid_phys=hid_phys,
                driver=uevent.get("DRIVER", ""),
                readable=os.access(dev_path, os.R_OK),
                writable=os.access(dev_path, os.W_OK),
                source="sysfs",
            )

    # 2. Enrich via python3-hid (hidapi) if installed
    try:
        import hid  # type: ignore

        for pid in SUPPORTED_GKEY_PIDS:
            for dev in hid.enumerate(VENDOR_ID, pid):
                raw_path = dev.get("path")
                if isinstance(raw_path, bytes):
                    path_str = raw_path.decode("utf-8", errors="replace")
                    path_bytes = raw_path
                else:
                    path_str = str(raw_path or "")
                    path_bytes = path_str.encode("utf-8")

                iface_num = dev.get("interface_number")
                usage_page = dev.get("usage_page")
                prod_str = dev.get("product_string") or SUPPORTED_GKEY_PIDS[pid]

                if path_str in hidraw_by_path:
                    existing = hidraw_by_path[path_str]
                    existing.hidapi_path = path_bytes
                    if existing.interface_number is None and iface_num is not None:
                        existing.interface_number = int(iface_num)
                    if usage_page is not None:
                        existing.usage_page = int(usage_page)
                    if prod_str:
                        existing.hid_name = prod_str
                else:
                    matched = None
                    if iface_num is not None:
                        for existing in hidraw_by_path.values():
                            if (
                                existing.product_id == pid
                                and existing.interface_number == int(iface_num)
                            ):
                                matched = existing
                                break
                    if matched is not None:
                        matched.hidapi_path = path_bytes
                        if usage_page is not None:
                            matched.usage_page = int(usage_page)
                    else:
                        hidraw_by_path[path_str] = G105InterfaceInfo(
                            dev_path=path_str,
                            product_id=pid,
                            interface_number=int(iface_num) if iface_num is not None else None,
                            usage_page=int(usage_page) if usage_page is not None else None,
                            hid_name=prod_str,
                            readable=os.access(path_str, os.R_OK)
                            if path_str.startswith("/dev/")
                            else True,
                            writable=os.access(path_str, os.W_OK)
                            if path_str.startswith("/dev/")
                            else True,
                            hidapi_path=path_bytes,
                            source="hidapi",
                        )
    except Exception:
        pass

    found.extend(hidraw_by_path.values())
    found.sort(
        key=lambda i: (
            0 if i.is_gkey_interface else 1,
            # For G15 with kernel driver bound, prefer evdev first; for G105 prefer usage_page 0xff00 / iface 1
            0 if i.source == "evdev" else 1,
            0 if i.usage_page == 0xFF00 else 1,
            0 if i.interface_number == 1 else 1,
            i.dev_path,
        )
    )
    return found


class G105ReportParser:
    """Stateful parser for Logitech G105 (Report 0x03) and G15 v2 (Report 0x02) with rising-edge detection."""

    def __init__(self, product_id: int = PID_G105) -> None:
        self.product_id = product_id
        self._last_g_mask: int = 0
        self._last_m_mask: int = 0

    def reset(self) -> None:
        self._last_g_mask = 0
        self._last_m_mask = 0

    def feed(self, packet: bytes) -> Tuple[List[str], List[str]]:
        """Process a raw HID input report and return newly pressed (g_keys, m_keys)."""
        if not packet or len(packet) < 3:
            return [], []

        report_id = packet[0]

        # Logitech G105 (046d:c248): Report 0x03 -> [0x03, g_mask, m_mask]
        if report_id == REPORT_ID_G105_GM_KEYS and self.product_id == PID_G105:
            g_mask = packet[1] & 0x3F
            m_mask = packet[2] & 0x0F
            return self._diff_masks(g_mask, m_mask)

        # Logitech G15 Refresh / v2 (046d:c227): Report 0x02 (5 bytes)
        # data[1] bits 0..5 = G1..G6, bit 6 = M1, bit 7 = M2
        # data[2] bit 5 = M3, bit 6 = MR
        if report_id == REPORT_ID_G15_V2_GM_KEYS and self.product_id == PID_G15_V2_GKEYS:
            g_mask = packet[1] & 0x3F
            m_mask = 0
            if packet[1] & 0x40:
                m_mask |= 0x01  # M1
            if packet[1] & 0x80:
                m_mask |= 0x02  # M2
            if packet[2] & 0x20:
                m_mask |= 0x04  # M3
            if packet[2] & 0x40:
                m_mask |= 0x08  # MR
            return self._diff_masks(g_mask, m_mask)

        return [], []

    def _diff_masks(self, g_mask: int, m_mask: int) -> Tuple[List[str], List[str]]:
        g_rising = g_mask & (~self._last_g_mask)
        m_rising = m_mask & (~self._last_m_mask)
        self._last_g_mask = g_mask
        self._last_m_mask = m_mask
        pressed_g = [name for bit, name in G_KEY_BITS if g_rising & bit]
        pressed_m = [name for bit, name in M_KEY_BITS if m_rising & bit]
        return pressed_g, pressed_m


def parse_evdev_event_full(raw: bytes) -> Tuple[List[str], List[str], List[str]]:
    """Decode a single Linux input_event struct from `hid-lg-g15` evdev into (g, m, lcd)."""
    if len(raw) < _INPUT_EVENT_SIZE:
        return [], [], []
    _, _, ev_type, code, value = struct.unpack(_INPUT_EVENT_FMT, raw[:_INPUT_EVENT_SIZE])
    if ev_type != EV_KEY or value != 1:  # press edge only
        return [], [], []
    mapped = EVDEV_KEY_MAP.get(code)
    if not mapped:
        return [], [], []
    kind, name = mapped
    if kind == "G":
        return [name], [], []
    if kind == "M":
        return [], [name], []
    return [], [], [name]


def parse_evdev_event(raw: bytes) -> Tuple[List[str], List[str]]:
    """Backwards-compatible wrapper returning (g_keys, m_keys)."""
    g_keys, m_keys, _ = parse_evdev_event_full(raw)
    return g_keys, m_keys


class G105HidConnection:
    """Unified connection supporting G105 (hidapi/hidraw) and G15 (evdev/hidraw)."""

    def __init__(self) -> None:
        self.info: Optional[G105InterfaceInfo] = None
        self._hidapi_dev = None
        self._hidapi_style: str = ""
        self._raw_fd: Optional[int] = None
        self._mode: str = ""  # "hidapi", "hidraw", "evdev"

    @property
    def is_open(self) -> bool:
        return self._hidapi_dev is not None or self._raw_fd is not None

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def product_id(self) -> int:
        return self.info.product_id if self.info else PID_G105

    @property
    def device_label(self) -> str:
        if not self.info:
            return "Nicht verbunden"
        if self._mode == "evdev":
            return f"{self.info.model_name} – {self.info.dev_path} (hid-lg-g15)"
        iface = (
            f"Interface {self.info.interface_number}"
            if self.info.interface_number is not None
            else "HID"
        )
        return f"{self.info.model_name} – {self.info.dev_path} ({iface})"

    def open(self) -> G105InterfaceInfo:
        """Find and open the best supported G105 or G15 G-key interface."""
        self.close()
        interfaces = [i for i in discover_g105_interfaces() if i.is_gkey_interface]
        if not interfaces:
            if has_g15_keyboard_without_gkeys():
                raise FileNotFoundError(
                    tr(
                        "Logitech G15 Refresh Tastatur (046d:c226) erkannt, aber das "
                        "G-Tasten/LCD-Gerät (046d:c227) fehlt. Bitte USB-Verbindung prüfen (lsusb)."
                    )
                )
            raise FileNotFoundError(
                tr(
                    "Keine Logitech G105 (046d:c248), G15 (046d:c227/c222) "
                    "oder G510 (046d:c22d/c22e) gefunden."
                )
            )

        last_error: Optional[Exception] = None
        for target in interfaces:
            # Option A: Linux evdev (hid-lg-g15 for G15 v1/v2)
            if target.source == "evdev":
                try:
                    fd = os.open(target.dev_path, os.O_RDONLY | os.O_NONBLOCK)
                    self._raw_fd = fd
                    self._mode = "evdev"
                    self.info = target
                    return target
                except OSError as exc:
                    last_error = exc
                    logger.debug("evdev open failed for %s: %s", target.dev_path, exc)
                    continue

            # Option B: hidapi (python3-hid)
            if target.hidapi_path is not None:
                try:
                    self._open_hidapi(target.hidapi_path)
                    self._mode = "hidapi"
                    self.info = target
                    return target
                except Exception as exc:
                    last_error = exc
                    logger.debug("hidapi open failed, trying raw /dev/hidraw: %s", exc)

            # Option C: Direct Linux /dev/hidraw*
            if target.dev_path.startswith("/dev/hidraw"):
                try:
                    try:
                        fd = os.open(target.dev_path, os.O_RDWR | os.O_NONBLOCK)
                    except PermissionError:
                        fd = os.open(target.dev_path, os.O_RDONLY | os.O_NONBLOCK)
                    self._raw_fd = fd
                    self._mode = "hidraw"
                    self.info = target
                    return target
                except OSError as exc:
                    last_error = exc

        first_path = interfaces[0].dev_path
        if isinstance(last_error, PermissionError):
            raise PermissionError(
                tr(
                    "Keine Zugriffsrechte für {path}. "
                    "Bitte udev-Regel (/lib/udev/rules.d/70-logitech-g105.rules) "
                    "via ./install.sh installieren und Tastatur neu anstecken.",
                    path=first_path,
                )
            ) from last_error

        raise OSError(
            f"Konnte {first_path} nicht öffnen: {last_error}"
        ) from last_error

    def _open_hidapi(self, path_bytes: bytes) -> None:
        import hid  # type: ignore

        if hasattr(hid, "device"):
            dev = hid.device()
            dev.open_path(path_bytes)
            dev.set_nonblocking(True)
            self._hidapi_dev = dev
            self._hidapi_style = "cython"
            return

        if hasattr(hid, "Device"):
            dev = hid.Device(path=path_bytes)
            dev.nonblocking = True
            self._hidapi_dev = dev
            self._hidapi_style = "ctypes"
            return

        raise RuntimeError("Unbekannte python3-hid API-Version")

    def read(self, timeout_ms: int = 100) -> Optional[bytes]:
        """Read one input packet (HID report or evdev input_event), or None on timeout."""
        if self._hidapi_dev is not None:
            if self._hidapi_style == "cython":
                data = self._hidapi_dev.read(64, timeout_ms)
                return bytes(data) if data else None
            else:
                data = self._hidapi_dev.read(64, timeout=timeout_ms)
                return bytes(data) if data else None

        if self._raw_fd is not None:
            rlist, _, _ = select.select([self._raw_fd], [], [], timeout_ms / 1000.0)
            if not rlist:
                return None
            read_size = _INPUT_EVENT_SIZE if self._mode == "evdev" else 64
            data = os.read(self._raw_fd, read_size)
            if not data:
                raise OSError("Gerät getrennt (EOF)")
            return data

        return None

    def send_feature_report(self, report: bytes) -> bool:
        """Send a HID feature report safely (G105/G15 hidraw only)."""
        if self._mode == "evdev":
            return False
        try:
            if self._hidapi_dev is not None:
                self._hidapi_dev.send_feature_report(list(report))
                return True
            if self._raw_fd is not None:
                buf = bytearray(report)
                fcntl.ioctl(self._raw_fd, _hidiocsfeature(len(buf)), buf)
                return True
        except Exception as exc:
            logger.debug("Feature report 0x%02x ignored: %s", report[0], exc)
        return False

    def disable_default_gkey_mapping(self) -> bool:
        """Disable default hardware F1–F6 mapping on G105 (7-byte Feature Report 0x08)."""
        if self.product_id != PID_G105:
            return False
        report = bytes([FEATURE_REPORT_UNBIND_GKEYS] + [0x00] * (FEATURE_REPORT_UNBIND_GKEYS_SIZE - 1))
        return self.send_feature_report(report)

    def set_profile_led(self, profile: str, mr_on: bool = False) -> bool:
        """Update the M1/M2/M3 (and optional MR) indicator LED on G105 or G15/G510."""
        if self.product_id in EVDEV_LG_G15_PIDS or self._has_g15_sysfs_leds():
            ok_m = self._set_g15_sysfs_led(profile)
            ok_mr = self._set_g15_mr_sysfs_led(mr_on)
            return ok_m or ok_mr

        mask = M_LED_MASKS.get(profile, 0)
        if mr_on:
            mask |= G105_MR_LED_MASK
        return self.send_feature_report(bytes([FEATURE_REPORT_M_LEDS, mask]))

    @staticmethod
    def _set_g15_mr_sysfs_led(mr_on: bool) -> bool:
        mr_file = Path("/sys/class/leds/g15::macro_record/brightness")
        if not mr_file.is_file():
            return False
        try:
            mr_file.write_text("1" if mr_on else "0", encoding="utf-8")
            return True
        except OSError:
            return False

    def set_all_leds(self, on: bool) -> Tuple[bool, List[str], List[str]]:
        """Turn all addressable keyboard LEDs (M1, M2, M3, MR + G15/G510 backlights) on/off.

        Returns (any_succeeded, ok_led_names, failed_led_names).
        """
        if self.product_id in EVDEV_LG_G15_PIDS or self._has_g15_sysfs_leds():
            return self._set_all_g15_sysfs_leds(on)

        # Logitech G105 (046d:c248): Feature Report 0x06, mask 0x0F = M1|M2|M3|MR (0x01..0x08)
        mask = G105_ALL_LEDS_MASK if on else 0x00
        ok = self.send_feature_report(bytes([FEATURE_REPORT_M_LEDS, mask]))
        names = ["M1", "M2", "M3", "MR"]
        return (ok, names, []) if ok else (False, [], names)

    @staticmethod
    def _has_g15_sysfs_leds() -> bool:
        leds_root = Path("/sys/class/leds")
        return any(
            (leds_root / n / "brightness").is_file()
            for n in ("g15::macro_preset1", "g15::m1", "g15::macro_record")
        )

    @staticmethod
    def snapshot_g15_sysfs_leds() -> Dict[str, str]:
        """Capture current brightness values of all G15/G510 sysfs LEDs before a test."""
        leds_root = Path("/sys/class/leds")
        snapshot: Dict[str, str] = {}
        for led_name in (
            "g15::macro_preset1",
            "g15::macro_preset2",
            "g15::macro_preset3",
            "g15::macro_record",
            "g15::m1",
            "g15::m2",
            "g15::m3",
            "g15::kbd_backlight",
            "g15::lcd_backlight",
        ):
            f = leds_root / led_name / "brightness"
            if f.is_file():
                try:
                    snapshot[led_name] = f.read_text(encoding="utf-8").strip()
                except OSError:
                    pass
        return snapshot

    @staticmethod
    def restore_g15_sysfs_leds(snapshot: Dict[str, str], active_profile: str) -> None:
        """Restore G15/G510 LEDs after an LED test, ensuring the active profile M-LED is on."""
        leds_root = Path("/sys/class/leds")
        for led_name, val in snapshot.items():
            f = leds_root / led_name / "brightness"
            if f.is_file():
                try:
                    f.write_text(val, encoding="utf-8")
                except OSError:
                    pass
        # Ensure active profile M1/M2/M3 LED matches current config and MR is off
        G105HidConnection._set_g15_sysfs_led(active_profile)
        mr_file = leds_root / "g15::macro_record" / "brightness"
        if mr_file.is_file():
            try:
                mr_file.write_text("0", encoding="utf-8")
            except OSError:
                pass

    @staticmethod
    def _set_all_g15_sysfs_leds(on: bool) -> Tuple[bool, List[str], List[str]]:
        """Switch M1, M2, M3, MR, LCD & Keyboard backlight LEDs on (max) or off (0)."""
        leds_root = Path("/sys/class/leds")
        targets = (
            ("M1", ("g15::macro_preset1", "g15::m1")),
            ("M2", ("g15::macro_preset2", "g15::m2")),
            ("M3", ("g15::macro_preset3", "g15::m3")),
            ("MR", ("g15::macro_record",)),
            ("LCD", ("g15::lcd_backlight",)),
            ("Tastatur", ("g15::kbd_backlight",)),
        )
        ok_names: List[str] = []
        failed_names: List[str] = []
        for label, candidates in targets:
            for led_name in candidates:
                led_dir = leds_root / led_name
                b_file = led_dir / "brightness"
                if not b_file.is_file():
                    continue
                try:
                    if on:
                        max_file = led_dir / "max_brightness"
                        val = (
                            max_file.read_text(encoding="utf-8").strip()
                            if max_file.is_file()
                            else "1"
                        )
                    else:
                        val = "0"
                    b_file.write_text(val, encoding="utf-8")
                    ok_names.append(label)
                except OSError as exc:
                    logger.debug("LED test write failed for %s: %s", b_file, exc)
                    failed_names.append(label)
                break
        return bool(ok_names), ok_names, failed_names

    @staticmethod
    def _set_g15_sysfs_led(profile: str) -> bool:
        """Set G15 M1/M2/M3 LEDs via /sys/class/leds/g15::macro_preset{1,2,3}/brightness."""
        leds_root = Path("/sys/class/leds")
        led_candidates = {
            "M1": ("g15::macro_preset1", "g15::m1"),
            "M2": ("g15::macro_preset2", "g15::m2"),
            "M3": ("g15::macro_preset3", "g15::m3"),
        }
        any_ok = False
        for prof, names in led_candidates.items():
            for led_name in names:
                led_file = leds_root / led_name / "brightness"
                if led_file.is_file():
                    try:
                        led_file.write_text("1" if prof == profile else "0", encoding="utf-8")
                        any_ok = True
                    except OSError as exc:
                        logger.debug("Cannot write %s: %s", led_file, exc)
                    break
        return any_ok

    def close(self) -> None:
        if self._hidapi_dev is not None:
            try:
                self._hidapi_dev.close()
            except Exception:
                pass
            self._hidapi_dev = None
            self._hidapi_style = ""

        if self._raw_fd is not None:
            try:
                os.close(self._raw_fd)
            except OSError:
                pass
            self._raw_fd = None

        self._mode = ""
        self.info = None


class G105BackgroundListener:
    """Hotplug-resilient background thread listening for G1–G6 and M1–M3 presses."""

    def __init__(
        self,
        on_g_key: Callable[[str], None],
        on_m_key: Callable[[str], None],
        on_status_change: Callable[[bool, str], None],
        on_raw_packet: Optional[Callable[[bytes], None]] = None,
        on_lcd_key: Optional[Callable[[str], None]] = None,
        on_mr_key: Optional[Callable[[], None]] = None,
        get_active_profile: Optional[Callable[[], str]] = None,
        should_unbind_f_keys: Optional[Callable[[], bool]] = None,
        should_sync_leds: Optional[Callable[[], bool]] = None,
        reconnect_interval_s: float = 2.0,
    ) -> None:
        self._on_g_key = on_g_key
        self._on_m_key = on_m_key
        self._on_status_change = on_status_change
        self._on_raw_packet = on_raw_packet
        self._on_lcd_key = on_lcd_key
        self._on_mr_key = on_mr_key
        self._get_active_profile = get_active_profile
        self._should_unbind_f_keys = should_unbind_f_keys
        self._should_sync_leds = should_sync_leds
        self._reconnect_interval_s = reconnect_interval_s

        self._stop_event = threading.Event()
        self._paused = threading.Event()
        self._conn_lock = threading.Lock()
        self._conn = G105HidConnection()
        self._parser = G105ReportParser()
        self._detected_pid: Optional[int] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def detected_pid(self) -> Optional[int]:
        return self._detected_pid

    @property
    def is_paused(self) -> bool:
        return self._paused.is_set()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused.set()
        else:
            self._paused.clear()

    def sync_profile_led(self, profile: str, mr_on: bool = False) -> bool:
        with self._conn_lock:
            if self._conn.is_open:
                return self._conn.set_profile_led(profile, mr_on=mr_on)
            if G105HidConnection._has_g15_sysfs_leds():
                ok_m = G105HidConnection._set_g15_sysfs_led(profile)
                ok_mr = G105HidConnection._set_g15_mr_sysfs_led(mr_on)
                return ok_m or ok_mr
        return False

    def set_mr_led(self, mr_on: bool, active_profile: str) -> bool:
        """Turn MR indicator LED on/off while keeping active_profile M1/M2/M3 LED lit."""
        with self._conn_lock:
            if G105HidConnection._has_g15_sysfs_leds():
                return G105HidConnection._set_g15_mr_sysfs_led(mr_on)
            if self._conn.is_open:
                sync_m = bool(self._should_sync_leds and self._should_sync_leds())
                prof = active_profile if sync_m else ""
                return self._conn.set_profile_led(prof, mr_on=mr_on)
        return False

    def start_led_test(self) -> Tuple[bool, List[str], List[str], Dict[str, str]]:
        """Turn on all addressable keyboard LEDs and return (ok, ok_leds, failed_leds, snapshot)."""
        with self._conn_lock:
            snapshot = G105HidConnection.snapshot_g15_sysfs_leds()
            if self._conn.is_open:
                ok, ok_leds, failed_leds = self._conn.set_all_leds(True)
                return ok, ok_leds, failed_leds, snapshot
            if G105HidConnection._has_g15_sysfs_leds():
                ok, ok_leds, failed_leds = G105HidConnection._set_all_g15_sysfs_leds(True)
                return ok, ok_leds, failed_leds, snapshot
        return False, [], [], {}

    def finish_led_test(self, snapshot: Dict[str, str], active_profile: str) -> None:
        """Restore LEDs to normal state after an LED test."""
        with self._conn_lock:
            if snapshot or G105HidConnection._has_g15_sysfs_leds():
                G105HidConnection.restore_g15_sysfs_leds(snapshot, active_profile)
            elif self._conn.is_open:
                self._conn.set_profile_led(active_profile)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="G105G15Listener", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        with self._conn_lock:
            self._conn.close()

    def _run(self) -> None:
        last_status: Optional[Tuple[bool, str]] = None

        def emit_status(connected: bool, message: str) -> None:
            nonlocal last_status
            state = (connected, message)
            if state != last_status:
                last_status = state
                try:
                    self._on_status_change(connected, message)
                except Exception:
                    logger.exception("Error in status callback")

        while not self._stop_event.is_set():
            try:
                with self._conn_lock:
                    info = self._conn.open()
                    label = self._conn.device_label
                    mode = self._conn.mode
                    if self._should_unbind_f_keys and self._should_unbind_f_keys():
                        self._conn.disable_default_gkey_mapping()
                    if (
                        self._should_sync_leds
                        and self._should_sync_leds()
                        and self._get_active_profile
                    ):
                        self._conn.set_profile_led(self._get_active_profile())
                self._detected_pid = info.product_id
                self._parser = G105ReportParser(product_id=info.product_id)
                emit_status(True, tr("Verbunden: {label}", label=label))
            except PermissionError as exc:
                self._detected_pid = None
                emit_status(False, str(exc))
                self._stop_event.wait(self._reconnect_interval_s)
                continue
            except FileNotFoundError as exc:
                self._detected_pid = None
                emit_status(False, str(exc))
                self._stop_event.wait(self._reconnect_interval_s)
                continue
            except Exception as exc:
                self._detected_pid = None
                emit_status(False, tr("Verbindungsfehler: {exc}", exc=exc))
                self._stop_event.wait(self._reconnect_interval_s)
                continue

            while not self._stop_event.is_set():
                try:
                    packet = self._conn.read(timeout_ms=100)
                except Exception as exc:
                    logger.info("Tastatur getrennt: %s", exc)
                    with self._conn_lock:
                        self._conn.close()
                    emit_status(False, tr("Verbindung getrennt – suche erneut…"))
                    self._stop_event.wait(self._reconnect_interval_s)
                    break

                if not packet:
                    continue

                if self._on_raw_packet is not None:
                    try:
                        self._on_raw_packet(packet)
                    except Exception:
                        pass

                pressed_lcd: List[str] = []
                if mode == "evdev":
                    pressed_g, pressed_m, pressed_lcd = parse_evdev_event_full(packet)
                else:
                    pressed_g, pressed_m = self._parser.feed(packet)

                if self._paused.is_set():
                    continue

                for lcd_key in pressed_lcd:
                    if self._on_lcd_key is not None:
                        try:
                            self._on_lcd_key(lcd_key)
                        except Exception:
                            logger.exception("Error handling %s", lcd_key)

                for m_key in pressed_m:
                    if m_key == "MR":
                        if self._on_mr_key is not None:
                            try:
                                self._on_mr_key()
                            except Exception:
                                logger.exception("Error handling MR")
                    elif m_key in ("M1", "M2", "M3"):
                        try:
                            self._on_m_key(m_key)
                        except Exception:
                            logger.exception("Error handling %s", m_key)

                for g_key in pressed_g:
                    try:
                        self._on_g_key(g_key)
                    except Exception:
                        logger.exception("Error handling %s", g_key)

        with self._conn_lock:
            self._conn.close()
