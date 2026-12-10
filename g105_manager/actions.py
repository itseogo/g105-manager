"""Action execution for Logitech G105 Manager (Program Launch & Text Paste).

Designed for Zorin OS (Ubuntu base, GNOME on Wayland and X11):
  - Launching programs via subprocess.Popen (detached session, ~ and $VAR support).
  - Inserting multiline/Unicode/Umlaut text cleanly via Clipboard + Ctrl+V
    (or Ctrl+Shift+V for terminals), with automatic Wayland /dev/uinput
    virtual keyboard injection as well as ydotool and xdotool support.
"""

from __future__ import annotations

import atexit
import fcntl
import logging
import os
import shlex
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import (
    ACTION_MACRO,
    ACTION_NONE,
    ACTION_PROGRAM,
    ACTION_TEXT,
    MAX_MACRO_DELAY_MS,
    PASTE_CLIPBOARD_CTRL_SHIFT_V,
    PASTE_CLIPBOARD_CTRL_V,
    PASTE_XDOTOOL_TYPE,
)
from .i18n import tr
from .macro_recorder import format_macro_summary

logger = logging.getLogger(__name__)

# Linux uinput / input-event constants (x86_64 & aarch64 compatible)
_UI_SET_EVBIT = 0x40045564
_UI_SET_KEYBIT = 0x40045565
_UI_DEV_SETUP = 0x405C5503
_UI_DEV_CREATE = 0x5501
_UI_DEV_DESTROY = 0x5502

_EV_SYN = 0x00
_EV_KEY = 0x01
_SYN_REPORT = 0x00

_KEY_LEFTCTRL = 29
_KEY_D = 32
_KEY_LEFTSHIFT = 42
_KEY_V = 47
_KEY_LEFTMETA = 125

# Curated cross-distro standard program presets (GNOME / Zorin / KDE / XFCE / Mint / MATE / Flatpak)
PROGRAM_PRESETS: Tuple[Tuple[str, str, str], ...] = (
    # (Dropdown title, short key/LCD label, smart preset command)
    ("Browser (Standard-Browser)", "Browser", "@browser"),
    ("E-Mail-Programm (Standard)", "E-Mail", "@mail"),
    ("Taschenrechner (GNOME / KDE / XFCE / …)", "Rechner", "@calculator"),
    ("Schreibprogramm (Writer / OnlyOffice / …)", "Writer", "@writer"),
    ("Tabellenprogramm (Calc / Gnumeric / …)", "Calc", "@calc"),
    ("Desktop-Ansicht (Desktop anzeigen)", "Desktop", "@show-desktop"),
    ("Dateimanager / Explorer", "Dateien", "@files"),
    ("Terminal (System-Standard)", "Terminal", "@terminal"),
    ("Texteditor (System-Standard)", "Editor", "@editor"),
    ("System-Einstellungen (GNOME / KDE / XFCE / …)", "Einstell.", "@settings"),
)

# Fallback binary chains for cross-distro built-in presets
_PRESET_FALLBACKS: Dict[str, Tuple[Optional[str], Tuple[Tuple[str, ...], ...], str]] = {
    "@calculator": (
        None,
        (
            ("gnome-calculator",),
            ("kcalc",),
            ("mate-calc",),
            ("galculator",),
            ("qalculate-gtk",),
            ("speedcrunch",),
            ("xcalc",),
        ),
        "Taschenrechner",
    ),
    "@writer": (
        "application/vnd.oasis.opendocument.text",
        (
            ("libreoffice", "--writer"),
            ("onlyoffice-desktopeditors",),
            ("abiword",),
            ("calligrawords",),
        ),
        "Schreibprogramm",
    ),
    "@calc": (
        "application/vnd.oasis.opendocument.spreadsheet",
        (
            ("libreoffice", "--calc"),
            ("gnumeric",),
            ("onlyoffice-desktopeditors",),
            ("calligrasheets",),
        ),
        "Tabellenprogramm",
    ),
    "@terminal": (
        None,
        (
            ("x-terminal-emulator",),
            ("gnome-terminal",),
            ("konsole",),
            ("xfce4-terminal",),
            ("mate-terminal",),
            ("tilix",),
            ("alacritty",),
            ("kitty",),
            ("lxterminal",),
            ("xterm",),
        ),
        "Terminal",
    ),
    "@editor": (
        "text/plain",
        (
            ("gnome-text-editor",),
            ("gedit",),
            ("kate",),
            ("kwrite",),
            ("xed",),
            ("mousepad",),
            ("pluma",),
            ("leafpad",),
        ),
        "Texteditor",
    ),
    "@settings": (
        None,
        (
            ("gnome-control-center",),
            ("systemsettings",),
            ("systemsettings5",),
            ("cinnamon-settings",),
            ("xfce4-settings-manager",),
            ("mate-control-center",),
        ),
        "System-Einstellungen",
    ),
}


def discover_installed_desktop_apps() -> List[Tuple[str, str]]:
    """Scan standard Linux XDG/Flatpak/Snap desktop entries -> sorted [(DisplayName, ExecCmd)]."""
    search_dirs = [
        Path.home() / ".local" / "share" / "applications",
        Path("/usr/local/share/applications"),
        Path("/usr/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "applications",
        Path("/var/lib/snapd/desktop/applications"),
    ]
    seen_names: dict[str, str] = {}
    for d in search_dirs:
        if not d.is_dir():
            continue
        for desktop_file in d.glob("*.desktop"):
            name = ""
            name_de = ""
            exec_cmd = ""
            no_display = False
            hidden = False
            in_main = False
            try:
                for raw_line in desktop_file.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("["):
                        in_main = line == "[Desktop Entry]"
                        continue
                    if not in_main or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip()
                    if k == "Name" and not name:
                        name = v
                    elif k == "Name[de]" and not name_de:
                        name_de = v
                    elif k == "Exec" and not exec_cmd:
                        exec_cmd = v
                    elif k == "NoDisplay" and v.lower() == "true":
                        no_display = True
                    elif k == "Hidden" and v.lower() == "true":
                        hidden = True
            except OSError:
                continue

            if no_display or hidden or not exec_cmd:
                continue
            display = name_de or name
            if not display:
                continue
            # Strip XDG field codes (%u, %U, %f, %F, %i, %c, %k, etc.)
            cleaned_parts = [
                tok for tok in shlex.split(exec_cmd) if not (len(tok) == 2 and tok.startswith("%"))
            ]
            if not cleaned_parts:
                continue
            # If gtk-launch is available and desktop_file is a standard ID, gtk-launch handles Flatpak/Snap seamlessly
            cmd_str = " ".join(
                shlex.quote(p) if (" " in p or any(c in p for c in "'\"$&;()")) else p
                for p in cleaned_parts
            )
            if display not in seen_names:
                seen_names[display] = cmd_str

    return sorted(seen_names.items(), key=lambda item: item[0].lower())

# struct input_event on 64-bit Linux: long tv_sec, long tv_usec, uint16 type, uint16 code, int32 value
_INPUT_EVENT_FORMAT = "llHHi"


def is_wayland_session() -> bool:
    """Return True if running under a Wayland session (e.g. Zorin OS default)."""
    return (
        os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        or bool(os.environ.get("WAYLAND_DISPLAY"))
    )


class UInputKeyboard:
    """Persistent Linux /dev/uinput virtual keyboard for Wayland-native Ctrl+V injection."""

    def __init__(self) -> None:
        self._fd: Optional[int] = None
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._failed_reason: Optional[str] = None
        atexit.register(self.close)

    def _ensure_open(self) -> bool:
        if self._fd is not None:
            return True
        if not os.path.exists("/dev/uinput"):
            self._failed_reason = "/dev/uinput nicht vorhanden"
            return False
        try:
            fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
            try:
                fcntl.ioctl(fd, _UI_SET_EVBIT, _EV_KEY)
                for key_code in range(1, 249):
                    fcntl.ioctl(fd, _UI_SET_KEYBIT, key_code)
                # struct uinput_setup: bustype(BUS_USB=3), vid, pid, version, name[80], ff_effects_max
                setup = struct.pack(
                    "HHHH80sI",
                    0x03,
                    0x046D,
                    0xC248,
                    1,
                    b"Logitech G105 Virtual Macro Keyboard",
                    0,
                )
                fcntl.ioctl(fd, _UI_DEV_SETUP, setup)
                fcntl.ioctl(fd, _UI_DEV_CREATE)
                # Give libinput/Mutter a brief moment to register the new virtual keyboard once
                time.sleep(0.12)
                self._fd = fd
                self._failed_reason = None
                return True
            except OSError:
                os.close(fd)
                raise
        except OSError as exc:
            self._failed_reason = str(exc)
            logger.debug("Could not initialize /dev/uinput: %s", exc)
            return False

    def _emit(self, ev_type: int, code: int, value: int) -> None:
        assert self._fd is not None
        now = time.time()
        sec = int(now)
        usec = int((now - sec) * 1_000_000)
        os.write(self._fd, struct.pack(_INPUT_EVENT_FORMAT, sec, usec, ev_type, code, value))

    def send_combo(self, key_codes: Tuple[int, ...]) -> bool:
        """Press a key combination in order, then release in reverse order via /dev/uinput."""
        with self._lock:
            if not self._ensure_open():
                return False
            try:
                for kc in key_codes[:-1]:
                    self._emit(_EV_KEY, kc, 1)
                    self._emit(_EV_SYN, _SYN_REPORT, 0)
                time.sleep(0.012)

                self._emit(_EV_KEY, key_codes[-1], 1)
                self._emit(_EV_SYN, _SYN_REPORT, 0)
                time.sleep(0.015)
                self._emit(_EV_KEY, key_codes[-1], 0)
                self._emit(_EV_SYN, _SYN_REPORT, 0)
                time.sleep(0.012)

                for kc in reversed(key_codes[:-1]):
                    self._emit(_EV_KEY, kc, 0)
                    self._emit(_EV_SYN, _SYN_REPORT, 0)
                return True
            except OSError as exc:
                logger.warning("uinput write failed: %s", exc)
                self.close()
                return False

    def send_paste(self, with_shift: bool = False) -> bool:
        """Send Ctrl+V (or Ctrl+Shift+V) via the virtual kernel keyboard."""
        combo = (
            (_KEY_LEFTCTRL, _KEY_LEFTSHIFT, _KEY_V)
            if with_shift
            else (_KEY_LEFTCTRL, _KEY_V)
        )
        return self.send_combo(combo)

    def send_show_desktop(self) -> bool:
        """Send Super+D (Show Desktop on Zorin OS / GNOME) via /dev/uinput."""
        return self.send_combo((_KEY_LEFTMETA, _KEY_D))

    def play_macro_events(
        self, events: List[Dict[str, Any]], use_delays: bool = True
    ) -> bool:
        """Replay a recorded sequence of Linux evdev key press/release events at 1:1 recorded timing."""
        if not events:
            return False
        self._cancel_event.clear()
        with self._lock:
            if not self._ensure_open():
                return False
            held: set[int] = set()
            start_clock = time.monotonic()
            scheduled_offset_s = 0.0
            try:
                for idx, ev in enumerate(events):
                    if self._cancel_event.is_set():
                        break
                    code = int(ev.get("code", 0))
                    if not (1 <= code <= 248):
                        continue
                    down = bool(ev.get("down", False))
                    if idx > 0:
                        if use_delays:
                            raw_ms = max(0, min(MAX_MACRO_DELAY_MS, int(ev.get("delay_ms", 0))))
                            step_s = max(0.001, raw_ms / 1000.0)
                        else:
                            step_s = 0.012
                        scheduled_offset_s += step_s
                        remaining = (start_clock + scheduled_offset_s) - time.monotonic()
                        if remaining > 0 and self._cancel_event.wait(remaining):
                            break

                    self._emit(_EV_KEY, code, 1 if down else 0)
                    self._emit(_EV_SYN, _SYN_REPORT, 0)
                    if down:
                        held.add(code)
                    else:
                        held.discard(code)
                return True
            except OSError as exc:
                logger.warning("uinput macro playback failed: %s", exc)
                self.close()
                return False
            finally:
                # Safety net: guarantee no modifier/key remains stuck down
                if self._fd is not None and held:
                    for code in list(held):
                        try:
                            self._emit(_EV_KEY, code, 0)
                            self._emit(_EV_SYN, _SYN_REPORT, 0)
                        except OSError:
                            break

    def close(self) -> None:
        self._cancel_event.set()
        if self._fd is not None:
            try:
                fcntl.ioctl(self._fd, _UI_DEV_DESTROY)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


class ClipboardBridge:
    """Sets and reads the desktop clipboard cleanly on both Wayland and X11."""

    def __init__(
        self,
        qt_set_clipboard: Optional[Callable[[str], None]] = None,
        qt_get_clipboard: Optional[Callable[[], str]] = None,
    ) -> None:
        self._qt_set = qt_set_clipboard
        self._qt_get = qt_get_clipboard

    def get_text(self) -> Optional[str]:
        """Best-effort read of current clipboard text (for restoring after paste)."""
        # Prefer xclip on X11 or GNOME Wayland (XWayland bridge works without focus)
        if shutil.which("xclip") and os.environ.get("DISPLAY"):
            try:
                proc = subprocess.run(
                    ["xclip", "-o", "-selection", "clipboard"],
                    capture_output=True,
                    timeout=1.0,
                    check=False,
                )
                if proc.returncode == 0:
                    return proc.stdout.decode("utf-8", errors="replace")
            except (OSError, subprocess.SubprocessError):
                pass

        if is_wayland_session() and shutil.which("wl-paste"):
            try:
                proc = subprocess.run(
                    ["wl-paste", "--no-newline"],
                    capture_output=True,
                    timeout=1.0,
                    check=False,
                )
                if proc.returncode == 0:
                    return proc.stdout.decode("utf-8", errors="replace")
            except (OSError, subprocess.SubprocessError):
                pass

        if shutil.which("xsel") and os.environ.get("DISPLAY"):
            try:
                proc = subprocess.run(
                    ["xsel", "--clipboard", "--output"],
                    capture_output=True,
                    timeout=1.0,
                    check=False,
                )
                if proc.returncode == 0:
                    return proc.stdout.decode("utf-8", errors="replace")
            except (OSError, subprocess.SubprocessError):
                pass

        if self._qt_get is not None:
            try:
                return self._qt_get()
            except Exception:
                pass

        return None

    def set_text(self, text: str) -> Tuple[bool, str]:
        """Set clipboard text. Never hangs on xclip/wl-copy daemonization."""
        encoded = text.encode("utf-8")

        # 1. xclip works on X11 AND unfocused via GNOME Mutter's XWayland bridge!
        #    Important: stdout/stderr MUST be DEVNULL so xclip's background child doesn't block.
        if shutil.which("xclip") and os.environ.get("DISPLAY"):
            try:
                proc = subprocess.run(
                    ["xclip", "-i", "-selection", "clipboard"],
                    input=encoded,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                    check=True,
                )
                if proc.returncode == 0:
                    return True, "xclip"
            except (OSError, subprocess.SubprocessError) as exc:
                logger.debug("xclip failed: %s", exc)

        # 2. wl-copy on Wayland
        if is_wayland_session() and shutil.which("wl-copy"):
            try:
                proc = subprocess.run(
                    ["wl-copy"],
                    input=encoded,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                    check=True,
                )
                if proc.returncode == 0:
                    return True, "wl-copy"
            except (OSError, subprocess.SubprocessError) as exc:
                logger.debug("wl-copy failed: %s", exc)

        # 3. xsel fallback
        if shutil.which("xsel") and os.environ.get("DISPLAY"):
            try:
                proc = subprocess.run(
                    ["xsel", "--clipboard", "--input"],
                    input=encoded,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                    check=True,
                )
                if proc.returncode == 0:
                    return True, "xsel"
            except (OSError, subprocess.SubprocessError) as exc:
                logger.debug("xsel failed: %s", exc)

        # 4. In-process Qt clipboard fallback
        if self._qt_set is not None:
            try:
                self._qt_set(text)
                return True, "qt-clipboard"
            except Exception as exc:
                logger.debug("Qt clipboard fallback failed: %s", exc)

        return (
            False,
            tr("Kein Zwischenablage-Tool gefunden (bitte xclip oder wl-clipboard via ./install.sh installieren)."),
        )


def parse_command_args(command: str) -> list[str]:
    """Parse a user command string into argv list, supporting paths with spaces and ~/env vars."""
    cleaned = command.strip()
    if not cleaned:
        return []

    expanded_whole = os.path.expandvars(os.path.expanduser(cleaned))
    if os.path.isfile(expanded_whole):
        return [expanded_whole]

    parts = shlex.split(cleaned)
    return [os.path.expandvars(os.path.expanduser(part)) for part in parts]


class ActionExecutor:
    """Executes configured G-key actions (program launch or text insertion)."""

    def __init__(
        self,
        qt_set_clipboard: Optional[Callable[[str], None]] = None,
        qt_get_clipboard: Optional[Callable[[], str]] = None,
    ) -> None:
        self.uinput = UInputKeyboard()
        self.clipboard = ClipboardBridge(
            qt_set_clipboard=qt_set_clipboard,
            qt_get_clipboard=qt_get_clipboard,
        )
        self._restore_timer: Optional[threading.Timer] = None

    def close(self) -> None:
        if self._restore_timer is not None:
            self._restore_timer.cancel()
            self._restore_timer = None
        self.uinput.close()

    def execute(
        self, binding: Dict[str, Any], settings: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, str]:
        """Run a binding dictionary and return (success, human_readable_message)."""
        settings = settings or {}
        action_type = binding.get("type", ACTION_NONE)

        if action_type == ACTION_NONE:
            return True, tr("Keine Aktion zugewiesen.")

        if action_type == ACTION_PROGRAM:
            return self.launch_program(binding.get("command", ""))

        if action_type == ACTION_TEXT:
            return self.insert_text(
                text=binding.get("text", ""),
                paste_mode=binding.get("paste_mode", PASTE_CLIPBOARD_CTRL_V),
                restore_clipboard=bool(settings.get("restore_clipboard", True)),
                paste_delay_ms=int(settings.get("paste_delay_ms", 60)),
            )

        if action_type == ACTION_MACRO:
            return self.play_macro(
                events=binding.get("macro_events", []),
                use_delays=bool(binding.get("macro_use_delays", True)),
            )

        return False, tr("Unbekannter Aktionstyp: {t}", t=action_type)

    def play_macro(
        self, events: List[Dict[str, Any]], use_delays: bool = True
    ) -> Tuple[bool, str]:
        """Replay a recorded keyboard macro via /dev/uinput."""
        if not events:
            return False, tr("Kein Makro aufgezeichnet (bitte mit MR oder in der GUI aufnehmen).")
        if self.uinput.play_macro_events(events, use_delays=use_delays):
            summary = format_macro_summary(events, max_steps=5)
            return True, tr("Makro abgespielt: {summary}", summary=summary)
        return (
            False,
            tr("Makro-Wiedergabe fehlgeschlagen (/dev/uinput nicht verfügbar – udev-Regel prüfen)."),
        )

    def launch_program(self, command: str) -> Tuple[bool, str]:
        """Start an application, command, or built-in preset (@browser/@mail/@show-desktop)."""
        cleaned = command.strip()
        if cleaned == "@browser":
            return self._launch_default_mime_app(
                "x-scheme-handler/http", fallback_uri="https://", friendly=tr("Standard-Browser")
            )
        if cleaned == "@mail":
            return self._launch_default_mime_app(
                "x-scheme-handler/mailto", fallback_uri="mailto:", friendly=tr("E-Mail-Programm")
            )
        if cleaned == "@show-desktop":
            return self._trigger_show_desktop()
        if cleaned == "@files":
            return self._launch_file_manager()
        if cleaned in _PRESET_FALLBACKS:
            return self._launch_cross_distro_preset(cleaned)

        try:
            args = parse_command_args(cleaned)
        except ValueError as exc:
            return False, tr("Ungültiger Befehl: {exc}", exc=exc)

        if not args:
            return False, tr("Kein Programm oder Befehl angegeben.")

        try:
            subprocess.Popen(
                args,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, tr("Gestartet: {cmd}", cmd=args[0])
        except FileNotFoundError:
            return False, tr("Programm nicht gefunden: {cmd}", cmd=args[0])
        except PermissionError:
            return False, tr("Programm nicht ausführbar: {cmd}", cmd=args[0])
        except OSError as exc:
            return False, tr("Start fehlgeschlagen: {exc}", exc=exc)

    @staticmethod
    def _launch_default_mime_app(
        mime_type: str, fallback_uri: str, friendly: str
    ) -> Tuple[bool, str]:
        """Launch the system's default desktop app (supports Flatpak/Snap/native via gtk-launch)."""
        if shutil.which("xdg-mime") and shutil.which("gtk-launch"):
            try:
                proc = subprocess.run(
                    ["xdg-mime", "query", "default", mime_type],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                desktop_id = proc.stdout.strip()
                if proc.returncode == 0 and desktop_id:
                    subprocess.Popen(
                        ["gtk-launch", desktop_id],
                        start_new_session=True,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return True, f"{friendly} gestartet ({desktop_id})"
            except (OSError, subprocess.SubprocessError) as exc:
                logger.debug("gtk-launch failed for %s: %s", mime_type, exc)

        if shutil.which("xdg-open"):
            try:
                subprocess.Popen(
                    ["xdg-open", fallback_uri],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True, f"{friendly} gestartet"
            except OSError as exc:
                return False, f"{friendly} konnte nicht gestartet werden: {exc}"

        return False, f"Kein Starter (gtk-launch / xdg-open) für {friendly} gefunden."

    def _launch_file_manager(self) -> Tuple[bool, str]:
        """Open the home directory in the active Linux desktop's default file manager."""
        home_dir = str(Path.home())
        if shutil.which("xdg-open"):
            try:
                subprocess.Popen(
                    ["xdg-open", home_dir],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True, "Dateimanager gestartet"
            except OSError:
                pass
        for fm in ("nautilus", "dolphin", "thunar", "nemo", "caja", "pcmanfm"):
            if shutil.which(fm):
                subprocess.Popen(
                    [fm, home_dir],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True, f"Dateimanager gestartet ({fm})"
        return False, "Kein Dateimanager gefunden."

    def _launch_cross_distro_preset(self, preset_key: str) -> Tuple[bool, str]:
        """Launch a standard desktop app across GNOME, KDE, XFCE, Cinnamon, MATE, etc."""
        mime_type, candidates, friendly = _PRESET_FALLBACKS[preset_key]

        # 1. Try explicit installed binaries first for writer/calc/terminal/settings/calc
        #    (or XDG default MIME handler first for editor/writer/calc when configured)
        if mime_type and shutil.which("xdg-mime") and shutil.which("gtk-launch"):
            try:
                proc = subprocess.run(
                    ["xdg-mime", "query", "default", mime_type],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                desktop_id = proc.stdout.strip()
                if proc.returncode == 0 and desktop_id:
                    subprocess.Popen(
                        ["gtk-launch", desktop_id],
                        start_new_session=True,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return True, f"{friendly} gestartet ({desktop_id})"
            except (OSError, subprocess.SubprocessError):
                pass

        for argv in candidates:
            if shutil.which(argv[0]):
                try:
                    subprocess.Popen(
                        list(argv),
                        start_new_session=True,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return True, f"{friendly} gestartet ({argv[0]})"
                except OSError as exc:
                    logger.debug("Preset candidate %s failed: %s", argv, exc)

        return False, f"Kein installiertes Programm für '{friendly}' gefunden."

    def _trigger_show_desktop(self) -> Tuple[bool, str]:
        """Toggle Show Desktop (Super+D) natively on Wayland (uinput) or X11 (xdotool)."""
        wayland = is_wayland_session()
        if wayland:
            if self.uinput.send_show_desktop():
                return True, "Desktop-Ansicht umgeschaltet (Super+D via uinput)"
            if shutil.which("xdotool") and os.environ.get("DISPLAY"):
                proc = subprocess.run(
                    ["xdotool", "key", "--clearmodifiers", "super+d"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                    check=False,
                )
                if proc.returncode == 0:
                    return True, "Desktop-Ansicht umgeschaltet (xdotool)"
            return False, "Desktop-Ansicht fehlgeschlagen (/dev/uinput nicht verfügbar)."
        else:
            if shutil.which("xdotool") and os.environ.get("DISPLAY"):
                proc = subprocess.run(
                    ["xdotool", "key", "--clearmodifiers", "super+d"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                    check=False,
                )
                if proc.returncode == 0:
                    return True, "Desktop-Ansicht umgeschaltet (xdotool)"
            if self.uinput.send_show_desktop():
                return True, "Desktop-Ansicht umgeschaltet (uinput)"
            return False, "Desktop-Ansicht fehlgeschlagen (xdotool / uinput nicht verfügbar)."

    def insert_text(
        self,
        text: str,
        paste_mode: str = PASTE_CLIPBOARD_CTRL_V,
        restore_clipboard: bool = True,
        paste_delay_ms: int = 60,
    ) -> Tuple[bool, str]:
        """Insert text into the currently focused application."""
        if text == "":
            return False, tr("Kein Text zum Einfügen konfiguriert.")

        if paste_mode == PASTE_XDOTOOL_TYPE:
            return self._type_with_xdotool(text)

        with_shift = paste_mode == PASTE_CLIPBOARD_CTRL_SHIFT_V
        previous_clip = self.clipboard.get_text() if restore_clipboard else None

        ok, clip_backend = self.clipboard.set_text(text)
        if not ok:
            return False, clip_backend

        # Wait briefly so Wayland/XWayland clipboard selection settles before Ctrl+V
        if paste_delay_ms > 0:
            time.sleep(paste_delay_ms / 1000.0)

        pasted, paste_backend = self._trigger_paste_shortcut(with_shift=with_shift)
        if not pasted:
            return False, paste_backend

        if restore_clipboard and previous_clip is not None and previous_clip != text:
            self._schedule_clipboard_restore(previous_clip, delay_s=0.35)

        shortcut_name = tr("Strg+Umschalt+V") if with_shift else tr("Strg+V")
        return True, tr(
            "Text eingefügt ({clip} + {shortcut} via {paste})",
            clip=clip_backend,
            shortcut=shortcut_name,
            paste=paste_backend,
        )

    def _schedule_clipboard_restore(self, previous_text: str, delay_s: float = 0.35) -> None:
        if self._restore_timer is not None:
            self._restore_timer.cancel()
        timer = threading.Timer(delay_s, self.clipboard.set_text, args=(previous_text,))
        timer.daemon = True
        self._restore_timer = timer
        timer.start()

    def _trigger_paste_shortcut(self, with_shift: bool = False) -> Tuple[bool, str]:
        """Trigger Ctrl+V (or Ctrl+Shift+V) using the best backend for Wayland or X11."""
        wayland = is_wayland_session()

        if wayland:
            # 1. Native kernel uinput works in ALL Wayland & XWayland windows on GNOME/Zorin OS
            if self.uinput.send_paste(with_shift=with_shift):
                return True, "uinput"
            # 2. ydotool fallback
            if self._paste_with_ydotool(with_shift=with_shift):
                return True, "ydotool"
            # 3. xdotool fallback (works in XWayland windows)
            if self._paste_with_xdotool(with_shift=with_shift):
                return True, "xdotool"
            return (
                False,
                "Strg+V fehlgeschlagen (weder /dev/uinput noch ydotool/xdotool verfügbar).",
            )
        else:
            # X11 session: prefer xdotool, fall back to uinput / ydotool
            if self._paste_with_xdotool(with_shift=with_shift):
                return True, "xdotool"
            if self.uinput.send_paste(with_shift=with_shift):
                return True, "uinput"
            if self._paste_with_ydotool(with_shift=with_shift):
                return True, "ydotool"
            return (
                False,
                "Strg+V fehlgeschlagen (bitte xdotool via ./install.sh installieren).",
            )

    @staticmethod
    def _paste_with_xdotool(with_shift: bool = False) -> bool:
        if not shutil.which("xdotool") or not os.environ.get("DISPLAY"):
            return False
        combo = "ctrl+shift+v" if with_shift else "ctrl+v"
        try:
            proc = subprocess.run(
                ["xdotool", "key", "--clearmodifiers", combo],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    @staticmethod
    def _paste_with_ydotool(with_shift: bool = False) -> bool:
        if not shutil.which("ydotool"):
            return False
        # Linux keycodes: 29=LEFTCTRL, 42=LEFTSHIFT, 47=V
        seq = (
            ["29:1", "42:1", "47:1", "47:0", "42:0", "29:0"]
            if with_shift
            else ["29:1", "47:1", "47:0", "29:0"]
        )
        try:
            proc = subprocess.run(
                ["ydotool", "key", *seq],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    @staticmethod
    def _type_with_xdotool(text: str) -> Tuple[bool, str]:
        if not shutil.which("xdotool"):
            return (
                False,
                "xdotool nicht installiert (bitte ./install.sh ausführen oder Zwischenablage+Strg+V wählen).",
            )
        if not os.environ.get("DISPLAY"):
            return False, "Kein X11/XWayland-DISPLAY für xdotool verfügbar."
        try:
            proc = subprocess.run(
                ["xdotool", "type", "--clearmodifiers", "--delay", "12", "--", text],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15.0,
                check=False,
            )
            if proc.returncode == 0:
                return True, "Text direkt via xdotool getippt"
            return False, f"xdotool beendet mit Code {proc.returncode}"
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"xdotool Fehler: {exc}"
