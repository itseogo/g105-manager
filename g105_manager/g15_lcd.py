"""Logitech G15 (046d:c227 / c222) 160x43 monochrome LCD renderer and hidraw driver.

Hardware protocol (verified against /sys/class/hidraw/hidraw0/device/report_descriptor):
  - Output Report ID: 0x03
  - Total length: 992 bytes (1 byte Report ID + 31 header zero bytes + 960 bytes pixels)
  - Pixel layout: 6 vertical pages (y = 0..42 -> page = y // 8) x 160 columns,
    LSB is the top pixel in each 8-pixel vertical strip.

Features:
  - Crisp built-in 5x7 pixel font (incl. German Umlauts ÄÖÜäöüß°%) + 2x large clock font
  - Multiple switchable pages (cycled via the physical LCD button next to the display):
      * 'system'  : System Monitor inspired by G15_Display (Clock, CPU freq/core bars/temp,
                    GPU temp/usage, RAM % & bar, Network Up/Down) — every widget toggleable!
      * 'profile' : Active Profile (M1–M3) + G1–G6 key binding overview
      * 'clock'   : Large crisp digital clock + German date + active profile
  - Temporary Overlays:
      * Live System Volume Bar (synchronized with PipeWire/PulseAudio, auto-hides after 2s)
      * G-key action feedback popup (auto-hides after 1.5s)
  - G15 LCD & keyboard backlight brightness control via /sys/class/leds/g15::*_backlight
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import (
    LCD_CAPABLE_PIDS,
    PID_G510_AUDIO,
    PID_G510_NO_AUDIO,
    VENDOR_ID,
)
from .config import (
    ACTION_MACRO,
    ACTION_NONE,
    ACTION_PROGRAM,
    ACTION_TEXT,
    ALL_G_KEYS,
    g_keys_for_model,
)
from .macro_recorder import format_macro_summary
from .i18n import is_english, tr
from .media import MediaController, MediaState
from .sysstats import SystemStats, SystemStatsCollector, VolumeMonitor, read_system_volume

logger = logging.getLogger(__name__)

LCD_WIDTH = 160
LCD_HEIGHT = 43
LCD_HEADER_SIZE = 32
LCD_PACKET_SIZE = 992  # 32 header bytes (byte 0 = 0x03) + 960 pixel bytes (6 * 160)

LCD_PAGE_SYSTEM = "system"
LCD_PAGE_PROFILE = "profile"
LCD_PAGE_CLOCK = "clock"
LCD_PAGE_STOPWATCH = "stopwatch"
LCD_PAGE_MEDIA = "media"
ALL_LCD_PAGES = (
    LCD_PAGE_SYSTEM,
    LCD_PAGE_PROFILE,
    LCD_PAGE_CLOCK,
    LCD_PAGE_STOPWATCH,
    LCD_PAGE_MEDIA,
)

LCD_PAGE_TITLES = {
    LCD_PAGE_SYSTEM: "System-Monitor",
    LCD_PAGE_PROFILE: "Profil & G-Tasten",
    LCD_PAGE_CLOCK: "Große Uhr & Datum",
    LCD_PAGE_STOPWATCH: "Stoppuhr & Timer",
    LCD_PAGE_MEDIA: "Spotify / Media",
}

WEEKDAYS_DE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
WEEKDAYS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def lcd_page_title(page: str) -> str:
    return tr(LCD_PAGE_TITLES.get(page, page))

# Crisp 5x7 bitmap font (each entry = 7 rows of 5-bit patterns, MSB on left: bit4..bit0)
_FONT_5X7: Dict[str, Tuple[int, ...]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    "!": (0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04),
    '"': (0x0A, 0x0A, 0x00, 0x00, 0x00, 0x00, 0x00),
    "#": (0x0A, 0x1F, 0x0A, 0x0A, 0x1F, 0x0A, 0x00),
    "$": (0x04, 0x0F, 0x14, 0x0E, 0x05, 0x1E, 0x04),
    "%": (0x18, 0x19, 0x02, 0x04, 0x08, 0x13, 0x03),
    "&": (0x0C, 0x12, 0x14, 0x08, 0x15, 0x12, 0x0D),
    "'": (0x04, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00),
    "(": (0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02),
    ")": (0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08),
    "*": (0x00, 0x0A, 0x04, 0x1F, 0x04, 0x0A, 0x00),
    "+": (0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00),
    ",": (0x00, 0x00, 0x00, 0x00, 0x00, 0x04, 0x08),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    ".": (0x00, 0x00, 0x00, 0x00, 0x00, 0x06, 0x06),
    "/": (0x01, 0x01, 0x02, 0x04, 0x08, 0x10, 0x10),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F),
    "3": (0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    ":": (0x00, 0x06, 0x06, 0x00, 0x06, 0x06, 0x00),
    ";": (0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x08),
    "<": (0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02),
    "=": (0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00),
    ">": (0x08, 0x04, 0x02, 0x01, 0x02, 0x04, 0x08),
    "?": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x00, 0x04),
    "@": (0x0E, 0x11, 0x17, 0x15, 0x17, 0x10, 0x0E),
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "B": (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    "D": (0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C),
    "E": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    "F": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "H": (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "I": (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "J": (0x07, 0x02, 0x02, 0x02, 0x12, 0x12, 0x0C),
    "K": (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    "L": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    "Q": (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "V": (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "W": (0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11),
    "X": (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    "Y": (0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04),
    "Z": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
    "[": (0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E),
    "\\": (0x10, 0x10, 0x08, 0x04, 0x02, 0x01, 0x01),
    "]": (0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E),
    "^": (0x04, 0x0A, 0x11, 0x00, 0x00, 0x00, 0x00),
    "_": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F),
    "a": (0x00, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F),
    "b": (0x10, 0x10, 0x1E, 0x11, 0x11, 0x11, 0x1E),
    "c": (0x00, 0x00, 0x0E, 0x10, 0x10, 0x11, 0x0E),
    "d": (0x01, 0x01, 0x0F, 0x11, 0x11, 0x11, 0x0F),
    "e": (0x00, 0x00, 0x0E, 0x11, 0x1F, 0x10, 0x0E),
    "f": (0x06, 0x08, 0x1E, 0x08, 0x08, 0x08, 0x08),
    "g": (0x00, 0x0F, 0x11, 0x11, 0x0F, 0x01, 0x0E),
    "h": (0x10, 0x10, 0x1E, 0x11, 0x11, 0x11, 0x11),
    "i": (0x04, 0x00, 0x0C, 0x04, 0x04, 0x04, 0x0E),
    "j": (0x02, 0x00, 0x06, 0x02, 0x02, 0x12, 0x0C),
    "k": (0x10, 0x10, 0x12, 0x14, 0x18, 0x14, 0x12),
    "l": (0x0C, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "m": (0x00, 0x00, 0x1A, 0x15, 0x15, 0x15, 0x15),
    "n": (0x00, 0x00, 0x1E, 0x11, 0x11, 0x11, 0x11),
    "o": (0x00, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E),
    "p": (0x00, 0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10),
    "q": (0x00, 0x0F, 0x11, 0x11, 0x0F, 0x01, 0x01),
    "r": (0x00, 0x00, 0x16, 0x19, 0x10, 0x10, 0x10),
    "s": (0x00, 0x00, 0x0F, 0x10, 0x0E, 0x01, 0x1E),
    "t": (0x08, 0x08, 0x1E, 0x08, 0x08, 0x09, 0x06),
    "u": (0x00, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D),
    "v": (0x00, 0x00, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "w": (0x00, 0x00, 0x11, 0x11, 0x15, 0x15, 0x0A),
    "x": (0x00, 0x00, 0x11, 0x0A, 0x04, 0x0A, 0x11),
    "y": (0x00, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    "z": (0x00, 0x00, 0x1F, 0x02, 0x04, 0x08, 0x1F),
    "Ä": (0x0A, 0x00, 0x0E, 0x11, 0x1F, 0x11, 0x11),
    "Ö": (0x0A, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E),
    "Ü": (0x0A, 0x00, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "ä": (0x0A, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F),
    "ö": (0x0A, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E),
    "ü": (0x0A, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D),
    "ß": (0x0C, 0x12, 0x14, 0x12, 0x11, 0x12, 0x1C),
    "°": (0x06, 0x09, 0x06, 0x00, 0x00, 0x00, 0x00),
    "↑": (0x04, 0x0E, 0x15, 0x04, 0x04, 0x04, 0x04),
    "↓": (0x04, 0x04, 0x04, 0x04, 0x15, 0x0E, 0x04),
    "·": (0x00, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00),
    "|": (0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
}


class LcdCanvas:
    """160x43 monochrome pixel canvas with crisp drawing primitives and G15 packet export."""

    def __init__(self, width: int = LCD_WIDTH, height: int = LCD_HEIGHT) -> None:
        self.width = width
        self.height = height
        self._buf = bytearray(width * height)  # 0 or 1 per pixel

    def clear(self, value: int = 0) -> None:
        fill = 1 if value else 0
        self._buf[:] = bytes([fill]) * (self.width * self.height)

    def set_pixel(self, x: int, y: int, on: bool = True) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self._buf[y * self.width + x] = 1 if on else 0

    def get_pixel(self, x: int, y: int) -> int:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self._buf[y * self.width + x]
        return 0

    def draw_hline(self, x: int, y: int, length: int, on: bool = True) -> None:
        for dx in range(length):
            self.set_pixel(x + dx, y, on)

    def draw_vline(self, x: int, y: int, length: int, on: bool = True) -> None:
        for dy in range(length):
            self.set_pixel(x, y + dy, on)

    def draw_rect(self, x: int, y: int, w: int, h: int, on: bool = True) -> None:
        if w <= 0 or h <= 0:
            return
        self.draw_hline(x, y, w, on)
        self.draw_hline(x, y + h - 1, w, on)
        self.draw_vline(x, y, h, on)
        self.draw_vline(x + w - 1, y, h, on)

    def fill_rect(self, x: int, y: int, w: int, h: int, on: bool = True) -> None:
        for dy in range(h):
            for dx in range(w):
                self.set_pixel(x + dx, y + dy, on)

    def draw_bar(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        fraction: float,
        border: bool = True,
    ) -> None:
        """Draw a horizontal progress bar (fraction in 0.0..1.0)."""
        frac = max(0.0, min(1.0, fraction))
        if border and w >= 4 and h >= 3:
            self.draw_rect(x, y, w, h, True)
            inner_w = w - 2
            inner_h = h - 2
            filled = int(round(inner_w * frac))
            if filled > 0:
                self.fill_rect(x + 1, y + 1, filled, inner_h, True)
        else:
            filled = int(round(w * frac))
            if filled > 0:
                self.fill_rect(x, y, filled, h, True)

    def text_width(self, text: str, scale: int = 1) -> int:
        if not text:
            return 0
        return len(text) * (6 * scale) - scale

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        scale: int = 1,
        on: bool = True,
        align: str = "left",
        max_width: Optional[int] = None,
    ) -> int:
        """Draw crisp pixel text. align: 'left', 'right', or 'center'."""
        if max_width is not None:
            char_w = 6 * scale
            max_chars = max(0, (max_width + scale) // char_w)
            if len(text) > max_chars:
                if max_chars >= 2:
                    text = text[: max_chars - 1] + "."
                else:
                    text = text[:max_chars]

        tw = self.text_width(text, scale=scale)
        if align == "right":
            x = x - tw
        elif align == "center":
            x = x - tw // 2

        cursor_x = x
        for ch in text:
            glyph = _FONT_5X7.get(ch) or _FONT_5X7.get(ch.upper()) or _FONT_5X7["?"]
            for row_idx, bits in enumerate(glyph):
                for col_idx in range(5):
                    if bits & (1 << (4 - col_idx)):
                        if scale == 1:
                            self.set_pixel(cursor_x + col_idx, y + row_idx, on)
                        else:
                            self.fill_rect(
                                cursor_x + col_idx * scale,
                                y + row_idx * scale,
                                scale,
                                scale,
                                on,
                            )
            cursor_x += 6 * scale
        return tw

    def draw_speaker_icon(self, x: int, y: int, muted: bool = False) -> None:
        """Draw a crisp 13x11 speaker icon (with waves or X when muted)."""
        # Speaker body (cols 0..6)
        self.fill_rect(x, y + 3, 3, 5, True)
        self.draw_vline(x + 3, y + 2, 7, True)
        self.draw_vline(x + 4, y + 1, 9, True)
        self.draw_vline(x + 5, y, 11, True)
        if muted:
            # Draw crisp X
            for i in range(5):
                self.set_pixel(x + 8 + i, y + 3 + i, True)
                self.set_pixel(x + 8 + i, y + 7 - i, True)
        else:
            # Sound waves
            self.draw_vline(x + 8, y + 3, 5, True)
            self.set_pixel(x + 7, y + 2, True)
            self.set_pixel(x + 7, y + 8, True)
            self.draw_vline(x + 11, y + 2, 7, True)
            self.set_pixel(x + 10, y + 1, True)
            self.set_pixel(x + 10, y + 9, True)

    def draw_softkey_bar(self, labels: Tuple[str, str, str, str]) -> None:
        """Draw a crisp 4-button softkey bar aligned above the 4 physical LCD buttons."""
        y_line = self.height - 9  # y = 34
        self.draw_hline(0, y_line, self.width, True)
        slot_w = self.width // 4  # 40 px per button
        for idx, raw_label in enumerate(labels):
            x0 = idx * slot_w
            if idx > 0:
                self.draw_vline(x0, y_line + 1, self.height - y_line - 1, True)
            lbl = raw_label.strip()
            if lbl:
                self.draw_text(
                    x0 + slot_w // 2,
                    y_line + 2,
                    lbl,
                    scale=1,
                    align="center",
                    max_width=slot_w - 4,
                )

    def to_g15_packet(self, invert: bool = False) -> bytes:
        """Convert 160x43 pixel buffer into the exact 992-byte G15 HID Output Report 0x03."""
        pkt = bytearray(LCD_PACKET_SIZE)
        pkt[0] = 0x03  # Report ID 0x03 (verified via report descriptor: 991 payload bytes)
        buf = self._buf
        w = self.width
        h = self.height

        for y in range(h):
            page_offset = LCD_HEADER_SIZE + (y // 8) * w
            bit = 1 << (y % 8)
            row_start = y * w
            if invert:
                for x in range(w):
                    if not buf[row_start + x]:
                        pkt[page_offset + x] |= bit
            else:
                for x in range(w):
                    if buf[row_start + x]:
                        pkt[page_offset + x] |= bit
        return bytes(pkt)

    def to_preview_rgb(self, invert: bool = False) -> bytes:
        """Render an authentic G15 orange-on-dark-amber RGB888 image (160x43x3 bytes)."""
        bg = (255, 138, 20) if invert else (20, 14, 6)
        fg = (20, 14, 6) if invert else (255, 146, 28)
        out = bytearray(self.width * self.height * 3)
        idx = 0
        for px in self._buf:
            r, g, b = fg if px else bg
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            idx += 3
        return bytes(out)


def find_g15_lcd_hidraw() -> Optional[str]:
    """Return the /dev/hidrawX path for Logitech G15 (c227/c222) or G510 (c22d/c22e) LCD."""
    hidraw_root = Path("/sys/class/hidraw")
    if not hidraw_root.is_dir():
        return None
    candidates: List[Tuple[int, str]] = []
    for entry in sorted(hidraw_root.glob("hidraw*")):
        uevent_path = entry / "device" / "uevent"
        try:
            text = uevent_path.read_text(encoding="utf-8", errors="replace").upper()
        except OSError:
            continue
        matched_pid: Optional[int] = None
        for pid in LCD_CAPABLE_PIDS:
            if f"{VENDOR_ID:08X}:{pid:08X}" in text:
                matched_pid = pid
                break
        if matched_pid is None:
            continue

        dev_path = f"/dev/{entry.name}"
        if not os.access(dev_path, os.W_OK):
            continue

        # On G510 (c22d/c22e), Interface 1 (/input1) carries the 992-byte LCD report 0x03
        if matched_pid in (PID_G510_NO_AUDIO, PID_G510_AUDIO):
            priority = 0 if "/INPUT1" in text else 2
        else:
            priority = 0
        candidates.append((priority, dev_path))

    if not candidates:
        return None
    candidates.sort()
    return candidates[0][1]


def get_g15_backlight(kind: str) -> Optional[Tuple[int, int]]:
    """Read (current, max) brightness for 'lcd' or 'kbd' backlight (G15 & G510)."""
    led_dir = Path("/sys/class/leds") / (
        "g15::lcd_backlight" if kind == "lcd" else "g15::kbd_backlight"
    )
    if not led_dir.is_dir():
        return None
    try:
        cur = int((led_dir / "brightness").read_text(encoding="utf-8").strip())
        mx = int((led_dir / "max_brightness").read_text(encoding="utf-8").strip())
        return cur, mx
    except (OSError, ValueError):
        return None


def set_g15_backlight(kind: str, level: int) -> bool:
    """Set 'lcd' or 'kbd' backlight level (0=Aus, 1=Mittel, 2=Hell; auto-scaled to max_brightness)."""
    led_dir = Path("/sys/class/leds") / (
        "g15::lcd_backlight" if kind == "lcd" else "g15::kbd_backlight"
    )
    led_file = led_dir / "brightness"
    if not led_file.is_file():
        return False
    try:
        max_b = 2
        try:
            max_b = max(1, int((led_dir / "max_brightness").read_text(encoding="utf-8").strip()))
        except (OSError, ValueError):
            pass
        lvl = max(0, min(2, int(level)))
        raw_val = 0 if lvl == 0 else (max_b if lvl == 2 else max(1, max_b // 2))
        led_file.write_text(str(raw_val), encoding="utf-8")
        return True
    except OSError as exc:
        logger.debug("Cannot set %s backlight: %s", kind, exc)
        return False


def _format_rate(kbps: float) -> str:
    if kbps >= 1024.0:
        return f"{kbps / 1024.0:.1f}M"
    if kbps >= 100.0:
        return f"{int(round(kbps))}K"
    return f"{kbps:.1f}K"


class G15LcdDevice:
    """Low-level writer pushing 992-byte frames to the G15 LCD /dev/hidrawX."""

    def __init__(self) -> None:
        self._fd: Optional[int] = None
        self._dev_path: Optional[str] = None
        self._last_packet: Optional[bytes] = None
        self._lock = threading.Lock()

    @property
    def is_connected(self) -> bool:
        return self._fd is not None

    @property
    def device_path(self) -> Optional[str]:
        return self._dev_path

    def write_packet(self, packet: bytes, force: bool = False) -> bool:
        if len(packet) != LCD_PACKET_SIZE:
            raise ValueError(f"G15 LCD packet must be {LCD_PACKET_SIZE} bytes")
        with self._lock:
            if not force and packet == self._last_packet and self._fd is not None:
                return True
            if self._fd is None:
                path = find_g15_lcd_hidraw()
                if not path:
                    return False
                try:
                    self._fd = os.open(path, os.O_WRONLY)
                    self._dev_path = path
                    self._last_packet = None
                except OSError as exc:
                    logger.debug("Could not open G15 LCD %s: %s", path, exc)
                    return False
            try:
                written = os.write(self._fd, packet)
                if written == LCD_PACKET_SIZE:
                    self._last_packet = packet
                    return True
                return False
            except OSError as exc:
                logger.info("G15 LCD write failed (%s), closing handle", exc)
                self._close_unlocked()
                return False

    def clear(self) -> None:
        blank = LcdCanvas().to_g15_packet(invert=False)
        self.write_packet(blank, force=True)

    def _close_unlocked(self) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
            self._dev_path = None
            self._last_packet = None

    def close(self) -> None:
        with self._lock:
            self._close_unlocked()


class G15LcdController:
    """Coordinates G15 LCD pages, LCD button switching, Volume Bar overlay, and GUI preview."""

    def __init__(
        self,
        get_config: Callable[[], Dict[str, Any]],
        on_preview_frame: Optional[Callable[[bytes, str], None]] = None,
        on_select_profile: Optional[Callable[[str], None]] = None,
        on_toggle_invert: Optional[Callable[[], None]] = None,
        on_backlight_changed: Optional[Callable[[int], None]] = None,
        is_session_active: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._get_config = get_config
        self._on_preview_frame = on_preview_frame
        self._on_select_profile = on_select_profile
        self._on_toggle_invert = on_toggle_invert
        self._on_backlight_changed = on_backlight_changed
        self._is_session_active = is_session_active
        self._device = G15LcdDevice()
        self._stats_collector = SystemStatsCollector()
        self._media_controller = MediaController()
        self._volume_monitor = VolumeMonitor(self._on_system_volume_changed)

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._current_page: str = LCD_PAGE_SYSTEM
        self._last_stats = SystemStats()
        self._last_stats_ts: float = 0.0
        self._last_media = MediaState()
        self._last_media_ts: float = 0.0
        self._media_scroll_tick: int = 0

        # Page-specific interactive state (controlled via the 4 buttons under the LCD)
        self._clock_show_seconds: bool = True
        self._profile_bank_idx: int = 0  # 0=G1-G6, 1=G7-G12, 2=G13-G18 (18-key models)
        self._sw_mode: str = "stopwatch"  # "stopwatch" or "timer"
        self._sw_running: bool = False
        self._sw_elapsed: float = 0.0
        self._sw_started_at: float = 0.0
        self._sw_lap_s: Optional[float] = None
        self._timer_preset_s: float = 300.0  # 5:00 default countdown
        self._timer_remaining: float = 300.0
        self._timer_finished: bool = False

        # Temporary overlays: (expiry_monotonic, payload)
        self._volume_overlay: Optional[Tuple[float, int, bool]] = None
        self._gkey_overlay: Optional[Tuple[float, str, str]] = None
        self._mr_overlay: Optional[Dict[str, Any]] = None

    @property
    def current_page(self) -> str:
        with self._lock:
            return self._current_page

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._volume_monitor.start()
        self._thread = threading.Thread(
            target=self._run, name="G15LcdController", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        self._volume_monitor.stop()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._device.close()

    def request_redraw(self) -> None:
        """Immediately wake the render loop after config or profile changes."""
        self._wake_event.set()

    def enabled_pages(self) -> List[str]:
        lcd_cfg = self._lcd_settings()
        pages_cfg = lcd_cfg.get("pages", {})
        enabled = [p for p in ALL_LCD_PAGES if pages_cfg.get(p, True)]
        return enabled or [LCD_PAGE_SYSTEM]

    def next_page(self) -> str:
        pages = self.enabled_pages()
        with self._lock:
            if self._current_page in pages:
                idx = (pages.index(self._current_page) + 1) % len(pages)
            else:
                idx = 0
            self._current_page = pages[idx]
            self._volume_overlay = None
            self._gkey_overlay = None
            chosen = self._current_page
        self.request_redraw()
        return chosen

    def prev_page(self) -> str:
        pages = self.enabled_pages()
        with self._lock:
            if self._current_page in pages:
                idx = (pages.index(self._current_page) - 1) % len(pages)
            else:
                idx = 0
            self._current_page = pages[idx]
            self._volume_overlay = None
            self._gkey_overlay = None
            chosen = self._current_page
        self.request_redraw()
        return chosen

    def set_page(self, page: str) -> None:
        if page not in ALL_LCD_PAGES:
            return
        with self._lock:
            self._current_page = page
            self._volume_overlay = None
            self._gkey_overlay = None
        self.request_redraw()

    def trigger_volume_overlay(
        self, percent: Optional[int] = None, muted: Optional[bool] = None
    ) -> None:
        """Display the volume overlay immediately for the configured duration (default 2s)."""
        lcd_cfg = self._lcd_settings()
        if not lcd_cfg.get("enabled", True) or not lcd_cfg.get("volume_overlay", True):
            return
        if percent is None or muted is None:
            vol, is_muted = read_system_volume()
            if vol is None:
                return
            percent, muted = vol, is_muted
        duration = max(0.5, min(10.0, float(lcd_cfg.get("volume_overlay_sec", 2.0))))
        with self._lock:
            self._volume_overlay = (time.monotonic() + duration, percent, bool(muted))
        self.request_redraw()

    def trigger_gkey_overlay(self, title: str, detail: str) -> None:
        """Briefly show pressed G-key / action feedback on the G15 LCD."""
        lcd_cfg = self._lcd_settings()
        if not lcd_cfg.get("enabled", True) or not lcd_cfg.get("gkey_overlay", True):
            return
        with self._lock:
            self._gkey_overlay = (time.monotonic() + 1.5, title, detail)
        self.request_redraw()

    def set_mr_overlay(
        self,
        state: Optional[str],
        profile: str = "M1",
        g_key: str = "",
        live_keys: str = "",
        key_count: int = 0,
        saved_key: str = "",
        error: bool = False,
    ) -> None:
        """Show or clear the persistent, blinking MR macro-recording screen on the G15/G510 LCD.

        state: None (clear), "armed" (waiting for G-key) or "recording" (capturing keys).
        """
        with self._lock:
            if not state:
                self._mr_overlay = None
            else:
                prev = self._mr_overlay or {}
                saved_until = float(prev.get("saved_until", 0.0))
                saved_name = str(prev.get("saved_key", ""))
                if saved_key:
                    saved_until = time.monotonic() + 3.0
                    saved_name = saved_key
                self._mr_overlay = {
                    "state": state,
                    "profile": profile,
                    "g_key": g_key,
                    "live_keys": live_keys,
                    "key_count": int(key_count),
                    "saved_key": saved_name,
                    "saved_until": saved_until,
                    "error": bool(error),
                }
        self.request_redraw()

    def _draw_mr_overlay(self, c: LcdCanvas, ov: Dict[str, Any], now: float) -> str:
        """Draw the blinking MR recording screen. Returns the preview title."""
        blink_on = int(now * 2.5) % 2 == 0
        profile = str(ov.get("profile", "M1"))
        g_key = str(ov.get("g_key", ""))
        c.draw_rect(0, 0, LCD_WIDTH, LCD_HEIGHT, True)

        if ov.get("state") == "recording" and g_key:
            target = f"{profile}/{g_key}"
            header = tr("MAKRO AUF {target}", target=target)
            # Blinking header bar (inverts every 0.4 s, like the blinking MR LED)
            if blink_on:
                c.fill_rect(1, 1, LCD_WIDTH - 2, 11, True)
            c.draw_text(LCD_WIDTH // 2, 3, header, on=not blink_on, align="center", max_width=150)
            c.draw_text(
                LCD_WIDTH // 2,
                15,
                tr("Wird aufgezeichnet..."),
                align="center",
                max_width=152,
            )
            keys = str(ov.get("live_keys", "")) or tr("Tasten jetzt drücken...")
            count = int(ov.get("key_count", 0))
            if count:
                keys = f"{keys} ({count})"
            # Show the most recent part of the sequence
            while keys and c.text_width(keys) > 150:
                keys = ".." + keys[3:]
            c.draw_text(4, 24, keys, max_width=152)
            c.draw_hline(1, 33, LCD_WIDTH - 2, True)
            c.draw_text(LCD_WIDTH // 2, 35, tr("MR = Speichern"), align="center", max_width=150)
            return tr("Aufnahme: {target}", target=target)

        # ARMED: waiting for G-key selection
        header = tr("MAKRO-AUFNAHME AKTIV")
        if blink_on:
            c.fill_rect(1, 1, LCD_WIDTH - 2, 11, True)
        c.draw_text(LCD_WIDTH // 2, 3, header, on=not blink_on, align="center", max_width=150)
        if ov.get("error"):
            c.draw_text(4, 15, tr("Keine Leserechte auf Tastatur!"), max_width=152)
            c.draw_text(4, 24, tr("udev-Regel aktualisieren"), max_width=152)
        else:
            c.draw_text(LCD_WIDTH // 2, 15, tr("Bitte G-Taste wählen"), align="center", max_width=150)
            saved_key = str(ov.get("saved_key", ""))
            if saved_key and now < float(ov.get("saved_until", 0.0)):
                line = tr("Gespeichert: {target}", target=f"{profile}/{saved_key}")
            else:
                line = tr("Profil {profile} aktiv", profile=profile)
            c.draw_text(LCD_WIDTH // 2, 24, line, align="center", max_width=150)
        c.draw_hline(1, 33, LCD_WIDTH - 2, True)
        c.draw_text(LCD_WIDTH // 2, 35, tr("G = Start   MR = Ende"), align="center", max_width=150)
        return header

    def _current_stopwatch_value(self, now: Optional[float] = None) -> float:
        now = time.monotonic() if now is None else now
        if self._sw_mode == "stopwatch":
            if self._sw_running:
                return self._sw_elapsed + (now - self._sw_started_at)
            return self._sw_elapsed
        # Countdown timer mode
        if self._sw_running:
            rem = self._timer_remaining - (now - self._sw_started_at)
            if rem <= 0.0:
                self._timer_remaining = 0.0
                self._sw_running = False
                self._timer_finished = True
                return 0.0
            return rem
        return self._timer_remaining

    def _cycle_lcd_backlight(self) -> int:
        cur_info = get_g15_backlight("lcd")
        if cur_info is None:
            next_lvl = 2
        else:
            cur, mx = cur_info
            cur_lvl = 0 if cur <= 0 else (2 if cur >= mx else 1)
            next_lvl = (cur_lvl + 1) % 3
        set_g15_backlight("lcd", next_lvl)
        if self._on_backlight_changed is not None:
            try:
                self._on_backlight_changed(next_lvl)
            except Exception:
                pass
        return next_lvl

    def _cycle_profile(self) -> str:
        cur = self._get_config().get("active_profile", "M1")
        order = ("M1", "M2", "M3")
        nxt = order[(order.index(cur) + 1) % 3] if cur in order else "M1"
        if self._on_select_profile is not None:
            self._on_select_profile(nxt)
        return nxt

    def current_softkey_labels(self) -> Tuple[str, str, str, str]:
        """Return the 4 context-sensitive labels for LCD2..LCD5 on the active screen."""
        cfg = self._get_config()
        model_keys = g_keys_for_model(cfg.get("keyboard_model", "auto"))
        with self._lock:
            page = self._current_page
            sw_mode = self._sw_mode
            sw_running = self._sw_running
            show_sec = self._clock_show_seconds
            bank_idx = self._profile_bank_idx

        if page == LCD_PAGE_STOPWATCH:
            b1 = "STOP" if sw_running else "START"
            b2 = tr("RUNDE") if sw_mode == "stopwatch" else "+1m"
            b3 = "RESET"
            b4 = "TIMER" if sw_mode == "stopwatch" else tr("STOPP")
            return (b1, b2, b3, b4)

        if page == LCD_PAGE_MEDIA:
            is_playing = self._last_media.available and self._last_media.status == "Playing"
            return ("PAUSE" if is_playing else "PLAY", "STOP", "<<", ">>")

        if page == LCD_PAGE_PROFILE:
            if len(model_keys) > 6:
                bank_lbl = ("G7-12", "G13-18", "G1-6")[bank_idx % 3]
            else:
                bank_lbl = "VOL"
            return ("M1", "M2", "M3", bank_lbl)

        if page == LCD_PAGE_CLOCK:
            return (tr("OHNE S") if show_sec else tr("MIT S"), "INV", "VOL", tr("HELL"))

        # System-Monitor page
        return ("PROF", "INV", "VOL", tr("HELL"))

    def handle_lcd_button(self, btn_name: str) -> Optional[str]:
        """Handle physical G15/G510 LCD buttons:
          - LCD1 (round button left of LCD): cycle through enabled display pages
          - LCD2..LCD5 (4 buttons directly under LCD): context-sensitive page actions
        """
        if btn_name == "LCD1":
            page = self.next_page()
            return tr("LCD-Menü: {page}", page=lcd_page_title(page))

        with self._lock:
            page = self._current_page

        # --- Page: Spotify / Media ---
        if page == LCD_PAGE_MEDIA:
            msg = None
            if btn_name == "LCD2":  # Taste 1: Play / Pause
                _, msg = self._media_controller.play_pause()
            elif btn_name == "LCD3":  # Taste 2: Stop
                _, msg = self._media_controller.stop()
            elif btn_name == "LCD4":  # Taste 3: Vorheriger Track
                _, msg = self._media_controller.previous_track()
            elif btn_name == "LCD5":  # Taste 4: Nächster Track
                _, msg = self._media_controller.next_track()
            if msg is not None:
                self._last_media_ts = 0.0  # force immediate refresh
                self.request_redraw()
                return msg

        # --- Page: Stoppuhr & Timer ---
        if page == LCD_PAGE_STOPWATCH:
            now = time.monotonic()
            if btn_name == "LCD2":  # START / STOP
                with self._lock:
                    if self._sw_mode == "stopwatch":
                        if self._sw_running:
                            self._sw_elapsed += now - self._sw_started_at
                            self._sw_running = False
                            msg = tr("Stoppuhr pausiert")
                        else:
                            self._sw_started_at = now
                            self._sw_running = True
                            msg = tr("Stoppuhr gestartet")
                    else:
                        if self._sw_running:
                            self._timer_remaining = max(
                                0.0, self._timer_remaining - (now - self._sw_started_at)
                            )
                            self._sw_running = False
                            msg = tr("Timer pausiert")
                        else:
                            if self._timer_remaining <= 0.0:
                                self._timer_remaining = self._timer_preset_s
                            self._timer_finished = False
                            self._sw_started_at = now
                            self._sw_running = True
                            msg = tr("Timer gestartet")
                self.request_redraw()
                return msg

            if btn_name == "LCD3":  # RUNDE / +1m
                with self._lock:
                    if self._sw_mode == "stopwatch":
                        self._sw_lap_s = self._current_stopwatch_value(now)
                        msg = tr("Rundenzeit gespeichert: {val}", val=self._format_duration(self._sw_lap_s))
                    else:
                        if self._sw_running:
                            self._timer_remaining = max(
                                0.0, self._timer_remaining - (now - self._sw_started_at)
                            )
                            self._sw_started_at = now
                        self._timer_remaining = min(3599.0, self._timer_remaining + 60.0)
                        self._timer_preset_s = max(60.0, self._timer_remaining)
                        self._timer_finished = False
                        msg = tr("Timer +1 Min ({val})", val=self._format_mmss(self._timer_remaining))
                self.request_redraw()
                return msg

            if btn_name == "LCD4":  # RESET
                with self._lock:
                    self._sw_running = False
                    if self._sw_mode == "stopwatch":
                        self._sw_elapsed = 0.0
                        self._sw_lap_s = None
                        msg = tr("Stoppuhr zurückgesetzt")
                    else:
                        self._timer_remaining = self._timer_preset_s
                        self._timer_finished = False
                        msg = tr("Timer zurückgesetzt")
                self.request_redraw()
                return msg

            if btn_name == "LCD5":  # MODUS (Stoppuhr <-> Timer)
                with self._lock:
                    if self._sw_running:
                        if self._sw_mode == "stopwatch":
                            self._sw_elapsed += now - self._sw_started_at
                        else:
                            self._timer_remaining = max(
                                0.0, self._timer_remaining - (now - self._sw_started_at)
                            )
                        self._sw_running = False
                    self._sw_mode = "timer" if self._sw_mode == "stopwatch" else "stopwatch"
                    self._timer_finished = False
                    msg = tr("LCD-Modus: Timer") if self._sw_mode == "timer" else tr("LCD-Modus: Stoppuhr")
                self.request_redraw()
                return msg

        # --- Page: Profil & G-Tasten ---
        if page == LCD_PAGE_PROFILE:
            if btn_name in ("LCD2", "LCD3", "LCD4"):
                prof = {"LCD2": "M1", "LCD3": "M2", "LCD4": "M3"}[btn_name]
                if self._on_select_profile is not None:
                    self._on_select_profile(prof)
                self.request_redraw()
                return tr("Profil {prof} aktiviert", prof=prof)
            if btn_name == "LCD5":
                model_keys = g_keys_for_model(self._get_config().get("keyboard_model", "auto"))
                if len(model_keys) > 6:
                    with self._lock:
                        self._profile_bank_idx = (self._profile_bank_idx + 1) % 3
                        idx = self._profile_bank_idx
                    self.request_redraw()
                    return tr("LCD G-Tasten-Bank: {bank}", bank=("G1–G6", "G7–G12", "G13–G18")[idx])
                self.trigger_volume_overlay()
                return tr("LCD: Lautstärke eingeblendet")

        # --- Page: Große Uhr & Datum ---
        if page == LCD_PAGE_CLOCK:
            if btn_name == "LCD2":
                with self._lock:
                    self._clock_show_seconds = not self._clock_show_seconds
                    state = tr("mit Sekunden") if self._clock_show_seconds else tr("ohne Sekunden")
                self.request_redraw()
                return tr("Uhr-Anzeige: {state}", state=state)
            if btn_name == "LCD3":
                if self._on_toggle_invert is not None:
                    self._on_toggle_invert()
                return tr("LCD-Invertierung umgeschaltet")
            if btn_name == "LCD4":
                self.trigger_volume_overlay()
                return tr("LCD: Lautstärke eingeblendet")
            if btn_name == "LCD5":
                lvl = self._cycle_lcd_backlight()
                return tr("LCD-Helligkeit: {level}", level=(tr("Aus"), tr("Mittel"), tr("Hell"))[lvl])

        # --- Page: System-Monitor ---
        if btn_name == "LCD2":
            nxt = self._cycle_profile()
            return tr("Profil gewechselt: {prof}", prof=nxt)
        if btn_name == "LCD3":
            if self._on_toggle_invert is not None:
                self._on_toggle_invert()
            return tr("LCD-Invertierung umgeschaltet")
        if btn_name == "LCD4":
            self.trigger_volume_overlay()
            return tr("LCD: Lautstärke eingeblendet")
        if btn_name == "LCD5":
            lvl = self._cycle_lcd_backlight()
            return tr("LCD-Helligkeit: {level}", level=(tr("Aus"), tr("Mittel"), tr("Hell"))[lvl])

        return None

    def _on_system_volume_changed(self, percent: int, muted: bool) -> None:
        self.trigger_volume_overlay(percent=percent, muted=muted)

    def _lcd_settings(self) -> Dict[str, Any]:
        cfg = self._get_config()
        return cfg.get("lcd", {})

    def render_current_frame(self) -> Tuple[LcdCanvas, str]:
        """Render the currently active overlay or page onto a fresh 160x43 LcdCanvas."""
        now = time.monotonic()
        cfg = self._get_config()
        lcd_cfg = cfg.get("lcd", {})

        with self._lock:
            vol_ov = self._volume_overlay
            if vol_ov is not None and now >= vol_ov[0]:
                self._volume_overlay = None
                vol_ov = None

            gkey_ov = self._gkey_overlay
            if gkey_ov is not None and now >= gkey_ov[0]:
                self._gkey_overlay = None
                gkey_ov = None

            mr_ov = dict(self._mr_overlay) if self._mr_overlay else None

            enabled = self.enabled_pages()
            if self._current_page not in enabled:
                self._current_page = enabled[0]
            page = self._current_page

        canvas = LcdCanvas()

        # Priority 0: Active MR Macro Recording Mode (blinking screen)
        if mr_ov is not None:
            title = self._draw_mr_overlay(canvas, mr_ov, now)
            return canvas, title

        # Priority 1: Live Volume Bar Overlay (auto-hides after 2 seconds)
        if vol_ov is not None:
            _, percent, muted = vol_ov
            self._draw_volume_overlay(canvas, percent, muted)
            return canvas, tr("Lautstärke")

        # Priority 2: G-Key Feedback Overlay
        if gkey_ov is not None:
            _, title, detail = gkey_ov
            self._draw_gkey_overlay(canvas, title, detail)
            return canvas, title

        # Regular pages
        if page == LCD_PAGE_SYSTEM:
            if now - self._last_stats_ts >= 0.9:
                net_iface = str(lcd_cfg.get("network_interface", "auto") or "auto")
                self._last_stats = self._stats_collector.sample(net_interface=net_iface)
                self._last_stats_ts = now
            self._draw_system_page(canvas, self._last_stats, cfg, lcd_cfg)
            return canvas, lcd_page_title(LCD_PAGE_SYSTEM)

        if page == LCD_PAGE_PROFILE:
            self._draw_profile_page(canvas, cfg)
            return canvas, lcd_page_title(LCD_PAGE_PROFILE)

        if page == LCD_PAGE_STOPWATCH:
            self._draw_stopwatch_page(canvas, now)
            return canvas, lcd_page_title(LCD_PAGE_STOPWATCH)

        if page == LCD_PAGE_MEDIA:
            if now - self._last_media_ts >= 0.8:
                self._last_media = self._media_controller.poll()
                self._last_media_ts = now
                self._media_scroll_tick += 1
            self._draw_media_page(canvas, self._last_media)
            return canvas, lcd_page_title(LCD_PAGE_MEDIA)

        self._draw_clock_page(canvas, cfg)
        return canvas, lcd_page_title(LCD_PAGE_CLOCK)

    def _draw_volume_overlay(self, c: LcdCanvas, percent: int, muted: bool) -> None:
        c.draw_rect(0, 0, LCD_WIDTH, LCD_HEIGHT, True)
        c.draw_speaker_icon(8, 6, muted=muted)
        header = tr("STUMM") if muted else tr("LAUTSTÄRKE")
        c.draw_text(26, 8, header, scale=1)
        val_txt = "0%" if muted else f"{percent}%"
        c.draw_text(LCD_WIDTH - 8, 8, val_txt, scale=1, align="right")

        # Full-width synchronized progress bar (0..100%, with notch if boosted >100%)
        bar_frac = 0.0 if muted else min(1.0, percent / 100.0)
        c.draw_bar(8, 22, LCD_WIDTH - 16, 13, bar_frac, border=True)

        # Scale ticks at 25%, 50%, 75%
        for frac in (0.25, 0.5, 0.75):
            tx = 9 + int((LCD_WIDTH - 18) * frac)
            c.set_pixel(tx, 36, True)
            c.set_pixel(tx, 37, True)

    def _draw_gkey_overlay(self, c: LcdCanvas, title: str, detail: str) -> None:
        c.draw_rect(0, 0, LCD_WIDTH, LCD_HEIGHT, True)
        c.fill_rect(1, 1, LCD_WIDTH - 2, 12, True)
        c.draw_text(LCD_WIDTH // 2, 3, title, scale=1, on=False, align="center", max_width=150)
        c.draw_text(8, 20, detail, scale=1, max_width=144)

    def _draw_system_page(
        self,
        c: LcdCanvas,
        stats: SystemStats,
        cfg: Dict[str, Any],
        lcd_cfg: Dict[str, Any],
    ) -> None:
        """System-Monitor layout inspired by the user's G15_Display configuration."""
        widgets = lcd_cfg.get("system_widgets", {})
        show_clock = widgets.get("clock", True)
        show_cpu_freq = widgets.get("cpu_freq", True)
        show_cpu_bars = widgets.get("cpu_bars", True)
        show_cpu_temp = widgets.get("cpu_temp", True)
        show_gpu = widgets.get("gpu", True)
        show_ram = widgets.get("ram", True)
        show_net = widgets.get("network", True)

        # --- Top status row (y = 1..8) ---
        prof = cfg.get("active_profile", "M1")
        c.fill_rect(1, 1, 15, 9, True)
        c.draw_text(3, 2, prof, scale=1, on=False)

        if show_cpu_freq:
            if stats.cpu_freq_mhz is not None:
                freq_str = (
                    f"{stats.cpu_freq_mhz / 1000.0:.2f}G"
                    if stats.cpu_freq_mhz >= 1000.0
                    else f"{int(stats.cpu_freq_mhz)}M"
                )
            else:
                freq_str = f"CPU {int(round(stats.cpu_total_pct))}%"
            c.draw_text(20, 2, freq_str, scale=1)

        if show_ram:
            c.draw_text(80, 2, f"RAM {int(round(stats.ram_used_pct))}%", scale=1)

        if show_clock:
            c.draw_text(159, 2, time.strftime("%H:%M"), scale=1, align="right")

        c.draw_hline(0, 11, LCD_WIDTH, True)

        # --- Left column (x = 1..76): CPU core bars + CPU temp ---
        if show_cpu_bars:
            cores = stats.cpu_cores_pct[:4] if stats.cpu_cores_pct else [stats.cpu_total_pct]
            bar_w = 46 if show_cpu_temp else 68
            row_h = 7
            for idx, pct in enumerate(cores):
                ry = 14 + idx * row_h
                c.draw_text(1, ry, f"{idx}", scale=1)
                c.draw_bar(8, ry + 1, bar_w, 5, pct / 100.0, border=True)

        if show_cpu_temp:
            temp_x = 56 if show_cpu_bars else 4
            if stats.cpu_temp_c is not None:
                c.draw_text(temp_x, 14, f"{int(round(stats.cpu_temp_c))}°C", scale=1)
            else:
                c.draw_text(temp_x, 14, f"{int(round(stats.cpu_total_pct))}%", scale=1)
            c.draw_text(temp_x, 24, "CPU", scale=1)

        # Vertical divider between CPU (left) and GPU/RAM/NET (right)
        c.draw_vline(79, 12, LCD_HEIGHT - 12, True)

        # --- Right column (x = 83..159): RAM bar, GPU temp/usage, Network Up/Down ---
        cur_y = 13
        if show_ram:
            c.draw_bar(83, cur_y, 75, 5, stats.ram_used_pct / 100.0, border=True)
            cur_y += 6

        if show_gpu:
            g_parts = ["GPU"]
            if stats.gpu_temp_c is not None:
                g_parts.append(f"{int(round(stats.gpu_temp_c))}°C")
            if stats.gpu_usage_pct is not None:
                g_parts.append(f"{int(round(stats.gpu_usage_pct))}%")
            if len(g_parts) == 1:
                g_parts.append("--°C")
            c.draw_text(83, cur_y, " ".join(g_parts), scale=1, max_width=76)
            cur_y += 8

        if show_net:
            net_y_up = min(cur_y, 27)
            net_y_dn = min(net_y_up + 8, 35)
            c.draw_text(83, net_y_up, f"↑ {_format_rate(stats.net_up_kbps)}", scale=1, max_width=76)
            c.draw_text(83, net_y_dn, f"↓ {_format_rate(stats.net_down_kbps)}", scale=1, max_width=76)

    def _draw_profile_page(self, c: LcdCanvas, cfg: Dict[str, Any]) -> None:
        prof = cfg.get("active_profile", "M1")
        model = cfg.get("keyboard_model", "auto")
        model_keys = g_keys_for_model(model)
        with self._lock:
            bank_idx = self._profile_bank_idx % 3

        if len(model_keys) > 6:
            start = bank_idx * 6
            display_keys = list(model_keys[start : start + 6])
            bank_tag = f" ({display_keys[0]}-{display_keys[-1]})"
        else:
            display_keys = list(model_keys)
            bank_tag = ""

        c.fill_rect(0, 0, LCD_WIDTH, 9, True)
        c.draw_text(2, 1, f"{prof}{bank_tag}", scale=1, on=False)
        c.draw_text(LCD_WIDTH - 2, 1, time.strftime("%H:%M"), scale=1, on=False, align="right")

        bindings = cfg.get("profiles", {}).get(prof, {})
        for idx, g_key in enumerate(display_keys):
            col = 0 if idx < 3 else 1
            row = idx % 3
            x = 2 + col * 80
            y = 11 + row * 8
            b = bindings.get(g_key, {})
            summary = self._short_binding_label(b)
            c.draw_text(x, y, f"{g_key}:{summary}", scale=1, max_width=76)
        c.draw_vline(79, 10, 24, True)
        c.draw_softkey_bar(self.current_softkey_labels())

    @staticmethod
    def _short_binding_label(binding: Dict[str, Any]) -> str:
        label = str(binding.get("label", "")).strip()
        if label:
            return label
        btype = binding.get("type", ACTION_NONE)
        if btype == ACTION_PROGRAM:
            cmd = str(binding.get("command", "")).strip()
            if cmd:
                return Path(cmd.split()[0]).name
            return "Prog"
        if btype == ACTION_TEXT:
            txt = str(binding.get("text", "")).strip().splitlines()
            return txt[0] if txt else "Text"
        if btype == ACTION_MACRO:
            evs = binding.get("macro_events", [])
            return format_macro_summary(evs, max_steps=2) if evs else tr("Makro")
        return "---"

    def _draw_clock_page(self, c: LcdCanvas, cfg: Dict[str, Any]) -> None:
        now = time.localtime()
        with self._lock:
            show_sec = self._clock_show_seconds
        time_str = time.strftime("%H:%M:%S" if show_sec else "%H:%M", now)
        if is_english():
            day_name = WEEKDAYS_EN[now.tm_wday]
            date_str = f"{day_name}, {time.strftime('%Y-%m-%d', now)}"
        else:
            day_name = WEEKDAYS_DE[now.tm_wday]
            date_str = f"{day_name}, {time.strftime('%d.%m.%Y', now)}"
        prof = cfg.get("active_profile", "M1")

        # Large 2x digital clock centered at top
        c.draw_text(LCD_WIDTH // 2, 2, time_str, scale=2, align="center")
        c.draw_text(4, 22, date_str, scale=1)

        # Active profile badge on right
        c.fill_rect(LCD_WIDTH - 20, 21, 16, 9, True)
        c.draw_text(LCD_WIDTH - 12, 22, prof, scale=1, on=False, align="center")

        c.draw_softkey_bar(self.current_softkey_labels())

    @staticmethod
    def _format_duration(seconds: float) -> str:
        s = max(0.0, seconds)
        mins = int(s // 60)
        secs = int(s % 60)
        tenths = int((s - int(s)) * 10)
        if mins >= 60:
            hrs = mins // 60
            mins = mins % 60
            return f"{hrs:02d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}.{tenths}"

    @staticmethod
    def _format_mmss(seconds: float) -> str:
        s = max(0.0, seconds)
        total_secs = int(s + 0.999) if s > 0 else 0
        mins = total_secs // 60
        secs = total_secs % 60
        return f"{mins:02d}:{secs:02d}"

    def _draw_stopwatch_page(self, c: LcdCanvas, now: float) -> None:
        with self._lock:
            mode = self._sw_mode
            val = self._current_stopwatch_value(now)
            running = self._sw_running
            lap = self._sw_lap_s
            finished = self._timer_finished

        header = tr("STOPPUHR") if mode == "stopwatch" else "TIMER"
        status_tag = tr("LAEUFT") if running else (tr("FERTIG!") if finished else tr("BEREIT"))
        c.fill_rect(0, 0, LCD_WIDTH, 9, True)
        c.draw_text(3, 1, header, scale=1, on=False)
        c.draw_text(LCD_WIDTH - 3, 1, status_tag, scale=1, on=False, align="right")

        time_str = (
            self._format_duration(val) if mode == "stopwatch" else self._format_mmss(val)
        )
        # Flash timer cleanly when countdown reaches 00:00
        if finished and int(now * 2) % 2 == 0:
            c.fill_rect(18, 12, LCD_WIDTH - 36, 18, True)
            c.draw_text(LCD_WIDTH // 2, 14, "00:00!", scale=2, on=False, align="center")
        elif lap is not None and mode == "stopwatch":
            c.draw_text(4, 13, time_str, scale=2)
            c.draw_text(LCD_WIDTH - 3, 13, tr("RUNDE"), scale=1, align="right")
            c.draw_text(
                LCD_WIDTH - 3,
                22,
                self._format_duration(lap),
                scale=1,
                align="right",
            )
        else:
            c.draw_text(LCD_WIDTH // 2, 14, time_str, scale=2, align="center")

        c.draw_softkey_bar(self.current_softkey_labels())

    @staticmethod
    def _marquee_slice(text: str, max_chars: int, tick: int) -> str:
        if len(text) <= max_chars:
            return text
        padded = text + "   ·   "
        offset = tick % len(padded)
        doubled = padded + padded
        return doubled[offset : offset + max_chars]

    def _draw_media_page(self, c: LcdCanvas, state: MediaState) -> None:
        """Render Spotify / MPRIS2 media view with prev / current / next track & 4 softkeys."""
        c.fill_rect(0, 0, LCD_WIDTH, 9, True)
        if not state.available:
            c.draw_text(3, 1, "SPOTIFY / MEDIA", scale=1, on=False)
            c.draw_text(
                LCD_WIDTH - 3, 1, time.strftime("%H:%M"), scale=1, on=False, align="right"
            )
            c.draw_text(LCD_WIDTH // 2, 13, tr("Kein Player aktiv"), scale=1, align="center")
            c.draw_text(LCD_WIDTH // 2, 23, tr("Spotify starten..."), scale=1, align="center")
            c.draw_softkey_bar(self.current_softkey_labels())
            return

        status_sym = ">" if state.status == "Playing" else ("||" if state.status == "Paused" else "[]")
        c.draw_text(2, 1, f"{state.player_name} {status_sym}", scale=1, on=False, max_width=90)
        if state.length_s > 0:
            time_right = f"{self._format_mmss(state.position_s)}/{self._format_mmss(state.length_s)}"
        else:
            time_right = time.strftime("%H:%M")
        c.draw_text(LCD_WIDTH - 2, 1, time_right, scale=1, on=False, align="right")

        # Row 1 (y = 10): Previous track (or artist if no previous track yet)
        if state.prev_title:
            c.draw_text(2, 10, f"< {state.prev_title}", scale=1, max_width=156)
        elif state.artist:
            c.draw_text(2, 10, state.artist, scale=1, max_width=156)
        else:
            c.draw_text(2, 10, "< ---", scale=1, max_width=156)

        # Row 2 (y = 18): Highlighted current track (auto-scrolls if long)
        cur_text = state.title or tr("(Kein Titel)")
        if state.artist and state.prev_title:
            cur_text = f"{cur_text} - {state.artist}"
        c.fill_rect(0, 17, LCD_WIDTH, 9, True)
        visible_cur = self._marquee_slice(cur_text, 25, self._media_scroll_tick)
        c.draw_text(2, 18, f">{visible_cur}", scale=1, on=False, max_width=156)

        # Row 3 (y = 26): Next track (if TrackList/history has it) or playback progress bar
        if state.next_title:
            c.draw_text(2, 26, f"> {state.next_title}", scale=1, max_width=156)
        elif state.length_s > 0:
            frac = min(1.0, max(0.0, state.position_s / state.length_s))
            c.draw_bar(2, 27, LCD_WIDTH - 4, 5, frac, border=True)
        else:
            c.draw_text(2, 26, tr("> (Warteschlange)"), scale=1, max_width=156)

        c.draw_softkey_bar(self.current_softkey_labels())

    def _run(self) -> None:
        was_enabled = True
        was_active = True
        while not self._stop_event.is_set():
            # Multi-user safety: pause LCD writes & release hidraw while another user is active
            if self._is_session_active is not None and not self._is_session_active():
                if was_active:
                    was_active = False
                    self._device.close()
                self._wake_event.wait(timeout=1.5)
                self._wake_event.clear()
                continue

            force_push = not was_active
            was_active = True

            lcd_cfg = self._lcd_settings()
            enabled = bool(lcd_cfg.get("enabled", True))
            invert = bool(lcd_cfg.get("invert", False))

            if enabled:
                was_enabled = True
                canvas, title = self.render_current_frame()
                pkt = canvas.to_g15_packet(invert=invert)
                self._device.write_packet(pkt, force=force_push)
                if self._on_preview_frame is not None:
                    try:
                        self._on_preview_frame(canvas.to_preview_rgb(invert=invert), title)
                    except Exception:
                        pass
            else:
                if was_enabled:
                    was_enabled = False
                    self._device.clear()
                    if self._on_preview_frame is not None:
                        try:
                            blank = LcdCanvas().to_preview_rgb(invert=False)
                            self._on_preview_frame(blank, tr("LCD deaktiviert"))
                        except Exception:
                            pass

            # Determine sleep time: fast 0.2s tick while stopwatch/timer is running or flashing
            wait_s = 1.0
            now = time.monotonic()
            with self._lock:
                if self._current_page == LCD_PAGE_STOPWATCH and (
                    self._sw_running or self._timer_finished
                ):
                    wait_s = 0.2
                if self._mr_overlay is not None:
                    wait_s = min(wait_s, 0.2)
                for ov in (self._volume_overlay, self._gkey_overlay):
                    if ov is not None:
                        remaining = max(0.05, ov[0] - now)
                        wait_s = min(wait_s, remaining)

            self._wake_event.wait(timeout=wait_s)
            self._wake_event.clear()
