"""Hardware MR (Macro Record) state machine and Linux evdev keystroke recorder.

Implements authentic Logitech MR recording workflow:
  1. IDLE      -> Press MR  -> ARMED     (MR LED solid ON, waits for G-key or MR)
  2. ARMED     -> Press Gx  -> RECORDING (MR LED blinks, records keystrokes)
  3. RECORDING -> Press MR  -> ARMED     (saves macro to Gx, MR LED solid ON again
                                          so user can record another G-key or press MR to exit)
  4. ARMED     -> Press MR  -> IDLE      (MR LED OFF, exits recording mode)
"""

from __future__ import annotations

import logging
import os
import select
import struct
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import MAX_MACRO_DELAY_MS
from .i18n import tr

logger = logging.getLogger(__name__)

MR_STATE_IDLE = "idle"
MR_STATE_ARMED = "armed"
MR_STATE_RECORDING = "recording"

_EV_KEY = 0x01
_INPUT_EVENT_FMT = "llHHi"
_INPUT_EVENT_SIZE = struct.calcsize(_INPUT_EVENT_FMT)

# Modifier keycodes (for clean "Strg + C" chord formatting)
MODIFIER_CODES = {29, 97, 42, 54, 56, 100, 125, 126}

# German QWERTZ-friendly human-readable names for Linux evdev keycodes (1..248)
LINUX_KEY_NAMES: Dict[int, str] = {
    1: "Esc",
    2: "1",
    3: "2",
    4: "3",
    5: "4",
    6: "5",
    7: "6",
    8: "7",
    9: "8",
    10: "9",
    11: "0",
    12: "ß",
    13: "´",
    14: "Rücktaste",
    15: "Tab",
    16: "Q",
    17: "W",
    18: "E",
    19: "R",
    20: "T",
    21: "Z",
    22: "U",
    23: "I",
    24: "O",
    25: "P",
    26: "Ü",
    27: "+",
    28: "Enter",
    29: "Strg",
    30: "A",
    31: "S",
    32: "D",
    33: "F",
    34: "G",
    35: "H",
    36: "J",
    37: "K",
    38: "L",
    39: "Ö",
    40: "Ä",
    41: "^",
    42: "Umschalt",
    43: "#",
    44: "Y",
    45: "X",
    46: "C",
    47: "V",
    48: "B",
    49: "N",
    50: "M",
    51: ",",
    52: ".",
    53: "-",
    54: "UmschaltR",
    55: "Num*",
    56: "Alt",
    57: "Leertaste",
    58: "Feststell",
    59: "F1",
    60: "F2",
    61: "F3",
    62: "F4",
    63: "F5",
    64: "F6",
    65: "F7",
    66: "F8",
    67: "F9",
    68: "F10",
    69: "NumLock",
    70: "Rollen",
    71: "Num7",
    72: "Num8",
    73: "Num9",
    74: "Num-",
    75: "Num4",
    76: "Num5",
    77: "Num6",
    78: "Num+",
    79: "Num1",
    80: "Num2",
    81: "Num3",
    82: "Num0",
    83: "Num,",
    86: "<",
    87: "F11",
    88: "F12",
    96: "NumEnter",
    97: "StrgR",
    98: "Num/",
    99: "Druck",
    100: "AltGr",
    102: "Pos1",
    103: "Hoch",
    104: "Bild↑",
    105: "Links",
    106: "Rechts",
    107: "Ende",
    108: "Runter",
    109: "Bild↓",
    110: "Einfg",
    111: "Entf",
    113: "Stumm",
    114: "Leiser",
    115: "Lauter",
    119: "Pause",
    125: "Super",
    126: "SuperR",
    127: "Menü",
    163: "Nächster",
    164: "Play/Pause",
    165: "Vorheriger",
    166: "Stopp",
}


def key_code_to_label(code: int) -> str:
    """Return a clean human-readable label for a Linux evdev keycode."""
    raw = LINUX_KEY_NAMES.get(code)
    if raw is not None:
        return tr(raw)
    return f"Key{code}"


def macro_total_duration_ms(events: List[Dict[str, Any]]) -> int:
    """Return the total recorded macro duration in milliseconds."""
    if len(events) <= 1:
        return 0
    total = 0
    for ev in events[1:]:
        try:
            total += max(0, min(MAX_MACRO_DELAY_MS, int(ev.get("delay_ms", 0))))
        except (TypeError, ValueError):
            pass
    return total


def format_macro_summary(
    events: List[Dict[str, Any]],
    max_steps: int = 10,
    show_delays: bool = False,
) -> str:
    """Format a recorded macro event list into a readable chord/sequence string.

    Examples:
      Ctrl down, C down, C up, Ctrl up  -> 'Strg + C'
      W down, W up, Space down, Space up -> 'W → Leertaste'
      With show_delays=True and 5s pause -> 'A → (5,0 s) → B'
    """
    if not events:
        return tr("(Kein Makro aufgezeichnet)")

    held_mods: List[int] = []
    steps: List[str] = []
    gap_ms = 0

    for idx, ev in enumerate(events):
        code = int(ev.get("code", 0))
        down = bool(ev.get("down", False))
        if idx > 0 and steps:
            try:
                gap_ms += max(0, min(MAX_MACRO_DELAY_MS, int(ev.get("delay_ms", 0))))
            except (TypeError, ValueError):
                pass
        if code <= 0:
            continue
        if code in MODIFIER_CODES:
            if down and code not in held_mods:
                held_mods.append(code)
            elif not down and code in held_mods:
                held_mods.remove(code)
        else:
            if down:
                if show_delays and steps and gap_ms >= 250:
                    sec_str = f"{gap_ms / 1000.0:.1f}".replace(".", ",")
                    steps.append(f"({sec_str} s)")
                if held_mods:
                    chord = " + ".join(
                        [*(key_code_to_label(m) for m in held_mods), key_code_to_label(code)]
                    )
                    steps.append(chord)
                else:
                    steps.append(key_code_to_label(code))
                gap_ms = 0

    # Edge case: macro consists ONLY of modifier key(s) (e.g. Super key tap)
    if not steps:
        downs = [
            key_code_to_label(int(ev["code"]))
            for ev in events
            if ev.get("down") and int(ev.get("code", 0)) > 0
        ]
        steps = downs

    if not steps:
        return tr("(Leer)")

    if len(steps) > max_steps:
        shown = " → ".join(steps[:max_steps])
        return tr("{shown} … ({count} Tasten)", shown=shown, count=len(steps))
    return " → ".join(steps)


def list_standard_keyboard_evdevs_status() -> List[Tuple[str, str, bool]]:
    """Return (dev_path, device_name, readable) for all standard keyboard evdev nodes."""
    input_root = Path("/sys/class/input")
    if not input_root.is_dir():
        return []

    found: List[Tuple[int, str, str, bool]] = []
    for entry in sorted(input_root.glob("event*")):
        dev_dir = entry / "device"
        try:
            name = (dev_dir / "name").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            name = ""
        lower_name = name.lower()
        if "virtual macro keyboard" in lower_name:
            continue
        if "gaming keys" in lower_name or "lcd keypad" in lower_name:
            continue
        if "power button" in lower_name or "sleep button" in lower_name or "video bus" in lower_name:
            continue

        # Check key capability bitmask: standard keyboards support EV_KEY and letter keys (bits 16..35)
        try:
            key_caps = (dev_dir / "capabilities" / "key").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        words = key_caps.split()
        if not words:
            continue
        try:
            low_word = int(words[-1], 16)
        except ValueError:
            continue
        # Must advertise standard Q..M letter keys (bits 16..31)
        if (low_word & 0xFFFF0000) == 0:
            continue

        dev_path = f"/dev/input/{entry.name}"
        readable = os.access(dev_path, os.R_OK)

        try:
            vendor = (dev_dir / "id" / "vendor").read_text(encoding="utf-8").strip().lower()
        except OSError:
            vendor = ""
        prio = 0 if vendor == "046d" else 1
        found.append((prio, dev_path, name or entry.name, readable))

    found.sort()
    return [(p, n, r) for _, p, n, r in found]


def discover_standard_keyboard_evdevs() -> List[str]:
    """Find readable /dev/input/event* devices for standard keyboards.

    Excludes our own virtual uinput keyboard and macro-only 'Gaming Keys' nodes.
    """
    return [p for p, _, readable in list_standard_keyboard_evdevs_status() if readable]


class EvdevMacroRecorder:
    """Captures standard keyboard EV_KEY presses & releases ONLY while actively recording."""

    MAX_EVENTS = 400

    def __init__(
        self,
        on_progress: Optional[Callable[[int, str], None]] = None,
    ) -> None:
        self._on_progress = on_progress
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._events: List[Dict[str, Any]] = []
        self._opened_count: int = 0

    @property
    def opened_device_count(self) -> int:
        return self._opened_count

    def start(self) -> int:
        """Open readable keyboard evdev nodes and begin recording. Returns opened device count."""
        self.stop()
        paths = discover_standard_keyboard_evdevs()
        fds: List[int] = []
        for p in paths:
            try:
                fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
                fds.append(fd)
            except OSError as exc:
                logger.debug("Cannot open %s for macro recording: %s", p, exc)

        with self._lock:
            self._events = []
        self._opened_count = len(fds)
        if not fds:
            return 0

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, args=(fds,), name="EvdevMacroRecorder", daemon=True
        )
        self._thread.start()
        return len(fds)

    def stop(self) -> List[Dict[str, Any]]:
        """Stop recording, close all evdev handles immediately, and return recorded events."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        self._opened_count = 0
        with self._lock:
            events = list(self._events)
            # Ensure any keys still held down when MR was pressed get clean release events
            held: List[int] = []
            for ev in events:
                c = int(ev["code"])
                if ev["down"]:
                    if c not in held:
                        held.append(c)
                else:
                    if c in held:
                        held.remove(c)
            for c in reversed(held):
                events.append({"code": c, "down": False, "delay_ms": 10})
            return events

    def _run(self, fds: List[int]) -> None:
        last_ts: Optional[float] = None
        seen_downs: set[int] = set()
        try:
            while not self._stop_event.is_set():
                rlist, _, _ = select.select(fds, [], [], 0.05)
                if not rlist:
                    continue
                now = time.monotonic()
                for fd in rlist:
                    try:
                        raw = os.read(fd, _INPUT_EVENT_SIZE * 16)
                    except OSError:
                        continue
                    for offset in range(0, len(raw) - _INPUT_EVENT_SIZE + 1, _INPUT_EVENT_SIZE):
                        chunk = raw[offset : offset + _INPUT_EVENT_SIZE]
                        _, _, ev_type, code, value = struct.unpack(_INPUT_EVENT_FMT, chunk)
                        # Only record press (1) and release (0) of standard keys (1..248)
                        if ev_type != _EV_KEY or value not in (0, 1):
                            continue
                        if not (1 <= code <= 248):
                            continue

                        with self._lock:
                            # Ignore stray key-up for any key pressed BEFORE recording started
                            if value == 1:
                                seen_downs.add(int(code))
                            elif int(code) not in seen_downs:
                                continue
                            if len(self._events) >= self.MAX_EVENTS:
                                continue
                            delay_ms = (
                                0
                                if last_ts is None
                                else max(0, min(MAX_MACRO_DELAY_MS, int(round((now - last_ts) * 1000.0))))
                            )
                            last_ts = now
                            self._events.append(
                                {
                                    "code": int(code),
                                    "down": bool(value == 1),
                                    "delay_ms": delay_ms,
                                }
                            )
                            count = sum(1 for e in self._events if e["down"])
                            summary = format_macro_summary(self._events, max_steps=4)

                        if self._on_progress is not None:
                            try:
                                self._on_progress(count, summary)
                            except Exception:
                                pass
        finally:
            for fd in fds:
                try:
                    os.close(fd)
                except OSError:
                    pass


class MacroRecordController:
    """Manages MR recording state (IDLE -> ARMED -> RECORDING -> ARMED -> IDLE) and MR LED blinking."""

    BLINK_INTERVAL_S = 0.35

    def __init__(
        self,
        set_mr_led: Callable[[bool], None],
        on_state_changed: Callable[[str, Optional[str], str], None],
        on_macro_recorded: Callable[[str, List[Dict[str, Any]]], None],
    ) -> None:
        self._set_mr_led = set_mr_led
        self._on_state_changed = on_state_changed
        self._on_macro_recorded = on_macro_recorded

        self._lock = threading.Lock()
        self._state: str = MR_STATE_IDLE
        self._target_g_key: Optional[str] = None
        self._recorder = EvdevMacroRecorder(on_progress=self._on_recorder_progress)

        self._blink_stop = threading.Event()
        self._blink_thread: Optional[threading.Thread] = None

        # Live info for LCD / GUI display
        self.live_keys: str = ""
        self.key_count: int = 0
        self.saved_key: str = ""

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def target_g_key(self) -> Optional[str]:
        with self._lock:
            return self._target_g_key

    def shutdown(self) -> None:
        self._stop_blinking()
        self._recorder.stop()
        with self._lock:
            was_active = self._state != MR_STATE_IDLE
            self._state = MR_STATE_IDLE
            self._target_g_key = None
        if was_active:
            self._safe_set_led(False)

    def handle_mr_pressed(self) -> None:
        """Advance state machine when the physical MR key is pressed."""
        with self._lock:
            cur = self._state
            target = self._target_g_key

        if cur == MR_STATE_IDLE:
            # IDLE -> ARMED (MR LED solid ON)
            with self._lock:
                self._state = MR_STATE_ARMED
                self._target_g_key = None
            self.live_keys, self.key_count, self.saved_key = "", 0, ""
            self._safe_set_led(True)
            self._emit_state(
                MR_STATE_ARMED,
                None,
                tr("MR aktiv: Drücke G-Taste für Aufnahme (oder erneut MR zum Beenden)."),
            )
            return

        if cur == MR_STATE_ARMED:
            # ARMED -> IDLE (MR LED OFF)
            with self._lock:
                self._state = MR_STATE_IDLE
                self._target_g_key = None
            self.live_keys, self.key_count, self.saved_key = "", 0, ""
            self._safe_set_led(False)
            self._emit_state(MR_STATE_IDLE, None, tr("Makro-Aufnahmemodus beendet."))
            return

        if cur == MR_STATE_RECORDING:
            # RECORDING -> save macro -> back to ARMED (MR LED solid ON again!)
            self._stop_blinking()
            events = self._recorder.stop()
            with self._lock:
                self._state = MR_STATE_ARMED
                self._target_g_key = None
            self.live_keys, self.key_count = "", 0
            self.saved_key = target if (target and events) else ""
            self._safe_set_led(True)

            if target and events:
                summary = format_macro_summary(events, max_steps=6)
                try:
                    self._on_macro_recorded(target, events)
                except Exception:
                    logger.exception("Error saving recorded macro for %s", target)
                self._emit_state(
                    MR_STATE_ARMED,
                    None,
                    tr(
                        "Makro auf {target} gespeichert ({summary}). Nächste G-Taste wählen oder MR zum Beenden.",
                        target=target,
                        summary=summary,
                    ),
                )
            else:
                self._emit_state(
                    MR_STATE_ARMED,
                    None,
                    tr(
                        "Keine Tasten für {target} erkannt – nächste G-Taste wählen oder MR zum Beenden.",
                        target=target or "G",
                    ),
                )

    def handle_g_key_in_mr_mode(self, g_key: str) -> bool:
        """Intercept a G-key press if in ARMED or RECORDING mode.

        Returns True if intercepted by MR mode (caller MUST NOT execute normal G-key action).
        """
        with self._lock:
            cur = self._state

        if cur == MR_STATE_IDLE:
            return False

        if cur == MR_STATE_RECORDING:
            # Ignore G-key presses while already recording until user presses MR
            return True

        # ARMED -> RECORDING(g_key): start blinking MR LED & start evdev recorder
        opened = self._recorder.start()
        if opened <= 0:
            # Cannot read /dev/input/event* -> rapid warning flash, exit MR mode & inform user clearly
            with self._lock:
                self._state = MR_STATE_IDLE
                self._target_g_key = None
            threading.Thread(
                target=self._flash_error_led, name="MrErrorFlash", daemon=True
            ).start()
            self._emit_state(
                MR_STATE_IDLE,
                None,
                tr(
                    "FEHLER: Keine Leserechte auf Tastatur (/dev/input/event*) – "
                    "bitte udev-Regel 70-logitech-g105.rules aktualisieren (.deb oder ./install.sh)!"
                ),
            )
            return True

        with self._lock:
            self._state = MR_STATE_RECORDING
            self._target_g_key = g_key
        self.live_keys, self.key_count, self.saved_key = "", 0, ""

        self._start_blinking()
        self._emit_state(
            MR_STATE_RECORDING,
            g_key,
            tr(
                "Aufnahme für {key} läuft (MR blinkt) – Tasten tippen, dann MR zum Speichern!",
                key=g_key,
            ),
        )
        return True

    def _on_recorder_progress(self, count: int, summary: str) -> None:
        with self._lock:
            if self._state != MR_STATE_RECORDING or not self._target_g_key:
                return
            g_key = self._target_g_key
        self.live_keys, self.key_count = summary, count
        self._emit_state(
            MR_STATE_RECORDING,
            g_key,
            tr(
                "Aufnahme {key}: {summary} ({count} Tasten) – MR = Speichern",
                key=g_key,
                summary=summary,
                count=count,
            ),
        )

    def _start_blinking(self) -> None:
        self._stop_blinking()
        self._blink_stop.clear()
        self._blink_thread = threading.Thread(
            target=self._blink_loop, name="MrLedBlink", daemon=True
        )
        self._blink_thread.start()

    def _stop_blinking(self) -> None:
        self._blink_stop.set()
        if self._blink_thread is not None:
            self._blink_thread.join(timeout=1.0)
            self._blink_thread = None

    def _blink_loop(self) -> None:
        led_on = False
        while not self._blink_stop.is_set():
            self._safe_set_led(led_on)
            led_on = not led_on
            self._blink_stop.wait(self.BLINK_INTERVAL_S)

    def _flash_error_led(self) -> None:
        for state in (False, True, False, True, False, True, False):
            if self._state != MR_STATE_IDLE:
                return
            self._safe_set_led(state)
            time.sleep(0.08)

    def _safe_set_led(self, mr_on: bool) -> None:
        try:
            self._set_mr_led(mr_on)
        except Exception:
            logger.debug("set_mr_led failed", exc_info=True)

    def _emit_state(self, state: str, g_key: Optional[str], message: str) -> None:
        try:
            self._on_state_changed(state, g_key, message)
        except Exception:
            logger.exception("MR state callback failed")
