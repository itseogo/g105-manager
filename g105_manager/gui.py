"""PyQt5 Desktop GUI and System Tray application for Logitech G105 (046d:c248).

Matches Zorin OS (GNOME) aesthetics using the active system palette,
clean card layout, profile switcher (M1–M3), G1–G6 editors, live HID
diagnostics dialog, and persistent system tray menu.
"""

from __future__ import annotations

import html
import logging
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .qt_compat import (
    ALIGN_BOTTOM,
    ALIGN_CENTER,
    ALIGN_LEFT,
    ASPECT_IGNORE,
    BTN_CANCEL,
    BTN_CLOSE,
    BTN_OK,
    DIALOG_ACCEPTED,
    FRAME_NO_FRAME,
    FRAME_STYLED_PANEL,
    IMAGE_FORMAT_RGB888,
    MSG_NO,
    MSG_YES,
    ORIENT_HORIZONTAL,
    PALETTE_WINDOW,
    QT_API,
    ROLE_USER,
    SIZE_EXPANDING,
    SIZE_MAXIMUM,
    SLIDER_TICKS_BELOW,
    TRANSFORM_FAST,
    TRAY_DOUBLE_CLICK,
    TRAY_ICON_INFO,
    TRAY_ICON_WARNING,
    TRAY_TRIGGER,
    QAction,
    QActionGroup,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QCloseEvent,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFont,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QImage,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QObject,
    QPalette,
    QPixmap,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTabWidget,
    QTimer,
    QVBoxLayout,
    QWidget,
    pyqtSignal,
)

from . import (
    MODEL_AUTO,
    MODEL_SPECS,
    PID_G105,
    PID_G15_V2_GKEYS,
    PID_G15_V2_KBD,
    PID_G510_NO_AUDIO,
    VALID_MODELS,
    VENDOR_ID,
    __app_name__,
    __version__,
)
from .actions import (
    PROGRAM_PRESETS,
    ActionExecutor,
    discover_installed_desktop_apps,
    is_wayland_session,
)
from .config import (
    ACTION_MACRO,
    ACTION_NONE,
    ACTION_PROGRAM,
    ACTION_TEXT,
    ALL_G_KEYS,
    MAX_MACRO_DELAY_MS,
    PASTE_CLIPBOARD_CTRL_SHIFT_V,
    PASTE_CLIPBOARD_CTRL_V,
    PASTE_XDOTOOL_TYPE,
    PROFILES,
    ConfigManager,
    g_keys_for_model,
)
from .macro_recorder import (
    MR_STATE_ARMED,
    MR_STATE_IDLE,
    MR_STATE_RECORDING,
    MacroRecordController,
    format_macro_summary,
    list_standard_keyboard_evdevs_status,
    macro_total_duration_ms,
)
from .g15_lcd import (
    LCD_HEIGHT,
    LCD_PAGE_CLOCK,
    LCD_PAGE_MEDIA,
    LCD_PAGE_PROFILE,
    LCD_PAGE_STOPWATCH,
    LCD_PAGE_SYSTEM,
    LCD_WIDTH,
    G15LcdController,
    get_g15_backlight,
    set_g15_backlight,
)
from .hid_device import (
    G105BackgroundListener,
    discover_g105_interfaces,
    has_g15_keyboard_without_gkeys,
)
from .i18n import LANG_AUTO, LANGUAGE_NAMES, VALID_LANGUAGES, set_language, tr
from .icon import build_app_icon
from .sysstats import SystemStatsCollector, list_network_interfaces

logger = logging.getLogger(__name__)


def is_current_user_session_active() -> bool:
    """Return True if this Linux user owns the currently active desktop seat (multi-user safe)."""
    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        user_path = bus.call_sync(
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "GetUser",
            GLib.Variant("(u)", (os.getuid(),)),
            None,
            Gio.DBusCallFlags.NONE,
            250,
            None,
        ).unpack()[0]
        state = bus.call_sync(
            "org.freedesktop.login1",
            user_path,
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", ("org.freedesktop.login1.User", "State")),
            None,
            Gio.DBusCallFlags.NONE,
            250,
            None,
        ).unpack()[0]
        return str(state) == "active"
    except Exception:
        # Non-systemd / minimal environments: assume active
        return True


def is_screen_locked() -> bool:
    """Return True if the GNOME / freedesktop desktop lock screen is currently active."""
    try:
        from gi.repository import Gio

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        for dest, path, iface in (
            ("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver"),
            (
                "org.freedesktop.ScreenSaver",
                "/org/freedesktop/ScreenSaver",
                "org.freedesktop.ScreenSaver",
            ),
        ):
            try:
                res = bus.call_sync(
                    dest,
                    path,
                    iface,
                    "GetActive",
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    250,
                    None,
                )
                return bool(res.unpack()[0])
            except Exception:
                continue
    except Exception:
        pass
    return False


class ListenerBridge(QObject):
    """Thread-safe Qt signal bridge from background HID/LCD threads to the GUI thread."""

    g_key_pressed = pyqtSignal(str)
    m_key_pressed = pyqtSignal(str)
    mr_key_pressed = pyqtSignal()
    lcd_key_pressed = pyqtSignal(str)
    status_changed = pyqtSignal(bool, str)
    raw_packet_received = pyqtSignal(bytes)
    action_feedback = pyqtSignal(bool, str)
    lcd_preview_updated = pyqtSignal(bytes, str)
    lcd_toggle_invert_requested = pyqtSignal()
    lcd_backlight_synced = pyqtSignal(int)
    mr_state_changed = pyqtSignal(str, str, str)
    mr_macro_saved = pyqtSignal(str, object)


class HidDiagnosticsDialog(QDialog):
    """Live diagnostic window showing detected G105 hidraw interfaces and raw packets."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Logitech G105 / G15 / G510 – HID- & evdev-Diagnose"))
        self.resize(720, 500)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        info_lbl = QLabel(
            tr(
                "Sucht nach <b>Logitech G105</b> (<code>{vid:04x}:{g105:04x}</code>), "
                "<b>G15</b> (<code>{vid:04x}:{g15:04x}</code>) und "
                "<b>G510</b> (<code>{vid:04x}:{g510:04x}</code>/<code>c22e</code>) "
                "und zeigt eingehende Roh-Pakete von G1–G18 / M1–M3 in Echtzeit an.",
                vid=VENDOR_ID,
                g105=PID_G105,
                g15=PID_G15_V2_GKEYS,
                g510=PID_G510_NO_AUDIO,
            )
        )
        info_lbl.setWordWrap(True)
        layout.addWidget(info_lbl)

        # Environment & tools overview
        env_box = QGroupBox(tr("System & erkannte Schnittstellen"))
        env_layout = QVBoxLayout(env_box)
        self.env_text = QPlainTextEdit()
        self.env_text.setReadOnly(True)
        self.env_text.setMaximumHeight(165)
        self.env_text.setFont(QFont("Monospace", 9))
        env_layout.addWidget(self.env_text)

        refresh_btn = QPushButton(tr("Interfaces neu scannen"))
        refresh_btn.clicked.connect(self.refresh_interfaces)
        env_layout.addWidget(refresh_btn, alignment=ALIGN_LEFT)
        layout.addWidget(env_box)

        # Live raw packets
        pkt_box = QGroupBox(tr("Live-HID-Pakete (drücke G1–G6 oder M1–M3 an der Tastatur)"))
        pkt_layout = QVBoxLayout(pkt_box)
        self.pkt_log = QPlainTextEdit()
        self.pkt_log.setReadOnly(True)
        self.pkt_log.setFont(QFont("Monospace", 9))
        self.pkt_log.setPlaceholderText(
            tr("Warte auf HID-Pakete (z. B. 03 01 00 für G1, 03 00 01 für M1)…")
        )
        pkt_layout.addWidget(self.pkt_log)

        clear_btn = QPushButton(tr("Protokoll leeren"))
        clear_btn.clicked.connect(self.pkt_log.clear)
        pkt_layout.addWidget(clear_btn, alignment=ALIGN_LEFT)
        layout.addWidget(pkt_box)

        buttons = QDialogButtonBox(BTN_CLOSE)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

        self.refresh_interfaces()

    def refresh_interfaces(self) -> None:
        session = "Wayland" if is_wayland_session() else "X11"
        tools = []
        for tool in ("xclip", "wl-copy", "xdotool", "ydotool"):
            tools.append(f"{tool}={'OK' if shutil.which(tool) else 'fehlt'}")
        try:
            import hid  # noqa: F401

            tools.append("python3-hid=OK")
        except ImportError:
            tools.append("python3-hid=fehlt (sysfs-Fallback aktiv)")

        lines = [
            tr("Sitzung: {session} | GUI: {qt} | Werkzeuge: {tools}", session=session, qt=QT_API, tools=", ".join(tools)),
            "",
        ]
        interfaces = discover_g105_interfaces(include_companion_kbd=True)
        if not interfaces:
            lines.append(
                tr(
                    "Keine Logitech G105 ({vid:04x}:{g105:04x}) oder G15 ({vid:04x}:{g15:04x}) gefunden.",
                    vid=VENDOR_ID,
                    g105=PID_G105,
                    g15=PID_G15_V2_GKEYS,
                )
            )
            lines.append(
                tr("Tipp: Prüfe im Terminal mit `lsusb | grep -i 046d` ob die Tastatur erkannt wird.")
            )
        else:
            for iface in interfaces:
                if iface.product_id == PID_G15_V2_KBD:
                    role = tr("Standard-Tastatur/Medientasten (keine G-Tasten)")
                elif iface.is_gkey_interface:
                    role = tr("G-/M-Tasten (Ziel, {src})", src=iface.source)
                else:
                    role = tr("Standard-Tastatur")
                perm = (
                    tr("Lesen/Schreiben OK")
                    if (iface.readable and iface.writable)
                    else (tr("Lesen OK") if iface.readable else tr("KEIN ZUGRIFF (udev-Regel nötig!)"))
                )
                up = f"0x{iface.usage_page:04x}" if iface.usage_page is not None else "n/a"
                lines.append(
                    f"• {iface.dev_path} | {VENDOR_ID:04x}:{iface.product_id:04x} | "
                    f"IF {iface.interface_number} | UP {up} | {role} | {perm}"
                )
            if has_g15_keyboard_without_gkeys():
                lines.append("")
                lines.append(
                    tr(
                        "WICHTIG (Logitech G15 Refresh): 046d:c226 wurde erkannt, aber das "
                        "separate USB-Gerät 046d:c227 (G15 Gamepanel LCD = G1–G6 & M1–M3) fehlt!"
                    )
                )
                lines.append(
                    tr("Bitte per `lsusb` prüfen, ob das zweite USB-Gerät 046d:c227 am System erkannt wird.")
                )

        lines.append("")
        lines.append(tr("MR-Makro-Aufnahme (Standard-Tastatur /dev/input/event*):"))
        kbd_evdevs = list_standard_keyboard_evdevs_status()
        if not kbd_evdevs:
            lines.append(tr("• Keine Standard-Tastatur unter /sys/class/input/event* erkannt."))
        else:
            for dev_path, dev_name, readable in kbd_evdevs:
                st = tr("Lesen OK (MR-Aufnahme bereit)") if readable else tr("KEIN LESEZUGRIFF (70-logitech-g105.rules prüfen)")
                lines.append(f"• {dev_path} | {dev_name} | {st}")

        self.env_text.setPlainText("\n".join(lines))

    def append_packet(self, packet: bytes) -> None:
        ts = time.strftime("%H:%M:%S")
        hex_str = " ".join(f"{b:02x}" for b in packet)
        self.pkt_log.appendPlainText(f"[{ts}] ({len(packet):2d} B)  {hex_str}")


class InstalledAppsDialog(QDialog):
    """Searchable picker listing all installed Linux desktop applications (XDG/Flatpak/Snap)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Installierte Anwendung auswählen"))
        self.resize(520, 440)
        self.selected_name: str = ""
        self.selected_command: str = ""

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("Anwendung suchen (z. B. Firefox, Spotify, Dolphin, Kate…)"))
        self.search_edit.textChanged.connect(self._filter_list)
        layout.addWidget(self.search_edit)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._accept_selected)
        layout.addWidget(self.list_widget, stretch=1)

        buttons = QDialogButtonBox(BTN_OK | BTN_CANCEL)
        buttons.accepted.connect(self._accept_selected)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._apps = discover_installed_desktop_apps()
        self._filter_list("")

    def _filter_list(self, query: str) -> None:
        q = query.strip().lower()
        self.list_widget.clear()
        for name, cmd in self._apps:
            if q and q not in name.lower() and q not in cmd.lower():
                continue
            item = QListWidgetItem(f"{name}   ({cmd})")
            item.setData(ROLE_USER, (name, cmd))
            self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _accept_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        name, cmd = item.data(ROLE_USER)
        self.selected_name = name
        self.selected_command = cmd
        self.accept()


class GuiMacroRecordDialog(QDialog):
    """Interactive dialog for recording a keyboard shortcut/sequence directly inside the GUI."""

    def __init__(self, g_key: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Tasten-Makro aufnehmen ({key})", key=g_key))
        self.resize(480, 230)
        self.recorded_events: List[Dict[str, Any]] = []
        self._last_ts: Optional[float] = None
        self._held_codes: set[int] = set()

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        info = QLabel(
            tr(
                "Drücke jetzt die gewünschte Tastenkombination oder Tastenfolge für <b>{key}</b>.<br>"
                "Klicke anschließend mit der Maus auf <b>OK</b>.",
                key=g_key,
            )
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.preview_box = QPlainTextEdit()
        self.preview_box.setReadOnly(True)
        self.preview_box.setFocusPolicy(
            self.focusPolicy()  # keep dialog itself receiving key events
        )
        self.preview_box.setPlaceholderText(tr("Warte auf Tasteneingaben (z. B. Strg + C)…"))
        self.preview_box.setMaximumHeight(85)
        layout.addWidget(self.preview_box)

        btn_row = QHBoxLayout()
        clear_btn = QPushButton(tr("Zurücksetzen"))
        clear_btn.clicked.connect(self._reset_events)
        btn_row.addWidget(clear_btn)
        btn_row.addStretch(1)

        buttons = QDialogButtonBox(BTN_OK | BTN_CANCEL)
        buttons.accepted.connect(self._finish_accept)
        buttons.rejected.connect(self.reject)
        btn_row.addWidget(buttons)
        layout.addLayout(btn_row)
        self.setFocus()

    def _reset_events(self) -> None:
        self.recorded_events.clear()
        self._held_codes.clear()
        self._last_ts = None
        self.preview_box.clear()
        self.setFocus()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.isAutoRepeat():
            return
        evdev_code = int(event.nativeScanCode()) - 8
        if 1 <= evdev_code <= 248:
            now = time.monotonic()
            delay_ms = (
                0
                if self._last_ts is None
                else max(0, min(MAX_MACRO_DELAY_MS, int(round((now - self._last_ts) * 1000.0))))
            )
            self._last_ts = now
            self.recorded_events.append(
                {"code": evdev_code, "down": True, "delay_ms": delay_ms}
            )
            self._held_codes.add(evdev_code)
            self.preview_box.setPlainText(
                format_macro_summary(self.recorded_events, max_steps=16, show_delays=True)
            )
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.isAutoRepeat():
            return
        evdev_code = int(event.nativeScanCode()) - 8
        if 1 <= evdev_code <= 248 and self.recorded_events:
            now = time.monotonic()
            delay_ms = (
                0
                if self._last_ts is None
                else max(0, min(MAX_MACRO_DELAY_MS, int(round((now - self._last_ts) * 1000.0))))
            )
            self._last_ts = now
            self.recorded_events.append(
                {"code": evdev_code, "down": False, "delay_ms": delay_ms}
            )
            self._held_codes.discard(evdev_code)
            self.preview_box.setPlainText(
                format_macro_summary(self.recorded_events, max_steps=16, show_delays=True)
            )
            event.accept()
            return
        super().keyReleaseEvent(event)

    def _finish_accept(self) -> None:
        for code in list(self._held_codes):
            self.recorded_events.append({"code": code, "down": False, "delay_ms": 10})
        self._held_codes.clear()
        self.accept()


class GKeyCard(QFrame):
    """Configuration card for a single G-key (G1–G6)."""

    changed = pyqtSignal(str)
    test_requested = pyqtSignal(str)

    def __init__(self, g_key: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.g_key = g_key
        self._loading = False
        self._macro_events: List[Dict[str, Any]] = []
        self.setObjectName("GKeyCard")
        self.setFrameShape(FRAME_STYLED_PANEL)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Top row: Badge + Label + Mode selector + Test button
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        badge = QLabel(g_key)
        badge.setObjectName("KeyBadge")
        badge.setAlignment(ALIGN_CENTER)
        badge.setFixedSize(44, 30)
        top_row.addWidget(badge)

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(tr("Optionale Bezeichnung (z. B. Terminal, Signatur…)"))
        self.label_edit.textChanged.connect(self._on_any_change)
        top_row.addWidget(self.label_edit, stretch=1)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem(tr("Deaktiviert"), ACTION_NONE)
        self.mode_combo.addItem(tr("Programm starten"), ACTION_PROGRAM)
        self.mode_combo.addItem(tr("Text einfügen"), ACTION_TEXT)
        self.mode_combo.addItem(tr("Tasten-Makro (MR)"), ACTION_MACRO)
        self.mode_combo.setMinimumWidth(175)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        top_row.addWidget(self.mode_combo)

        self.test_btn = QPushButton(tr("Testen"))
        self.test_btn.setToolTip(
            tr("Aktion testen (bei Text/Makro wird 2 Sekunden gewartet, damit du in ein Zielfenster wechseln kannst)")
        )
        self.test_btn.setMinimumWidth(78)
        self.test_btn.clicked.connect(lambda: self.test_requested.emit(self.g_key))
        top_row.addWidget(self.test_btn)

        root.addLayout(top_row)

        # Stacked content area depending on action mode
        self.stack = QStackedWidget()
        self.stack.setSizePolicy(SIZE_EXPANDING, SIZE_MAXIMUM)

        # Page 0: Disabled
        empty_page = QWidget()
        empty_layout = QHBoxLayout(empty_page)
        empty_layout.setContentsMargins(54, 0, 0, 0)
        hint_lbl = QLabel(tr("Diese G-Taste ist im aktuellen Profil nicht belegt."))
        hint_lbl.setObjectName("MutedHint")
        empty_layout.addWidget(hint_lbl)
        self.stack.addWidget(empty_page)

        # Page 1: Program launcher
        prog_page = QWidget()
        prog_layout = QVBoxLayout(prog_page)
        prog_layout.setContentsMargins(54, 2, 0, 0)
        prog_layout.setSpacing(6)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_row.addWidget(QLabel(tr("Vorwahl:")))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem(tr("— Standard-Programm wählen oder unten eigenen Befehl eingeben —"), None)
        for title, short_lbl, cmd in PROGRAM_PRESETS:
            self.preset_combo.addItem(tr(title), (tr(short_lbl), cmd))
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self.preset_combo, stretch=1)
        prog_layout.addLayout(preset_row)

        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(8)
        self.command_edit = QLineEdit()
        self.command_edit.setPlaceholderText(
            tr("Befehl oder Dateipfad, z. B. @browser, @calculator, @writer oder /pfad/skript.sh")
        )
        self.command_edit.textChanged.connect(self._on_command_text_changed)
        cmd_row.addWidget(self.command_edit, stretch=1)

        pick_app_btn = QPushButton(tr("App wählen…"))
        pick_app_btn.setToolTip(tr("Aus allen auf diesem Linux-System installierten Programmen auswählen"))
        pick_app_btn.clicked.connect(self._pick_installed_app)
        cmd_row.addWidget(pick_app_btn)

        browse_btn = QPushButton(tr("Durchsuchen…"))
        browse_btn.clicked.connect(self._browse_program)
        cmd_row.addWidget(browse_btn)
        prog_layout.addLayout(cmd_row)

        prog_hint = QLabel(
            tr(
                "Tipp: Vorwahlen (@browser, @mail, @calculator, @writer, @calc, @files, @terminal, @show-desktop) "
                "funktionieren automatisch auf GNOME/Zorin, KDE, XFCE, Cinnamon, MATE & Flatpak."
            )
        )
        prog_hint.setWordWrap(True)
        prog_hint.setObjectName("MutedHint")
        prog_layout.addWidget(prog_hint)
        self.stack.addWidget(prog_page)

        # Page 2: Text insertion
        text_page = QWidget()
        text_layout = QVBoxLayout(text_page)
        text_layout.setContentsMargins(54, 2, 0, 0)
        text_layout.setSpacing(6)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText(
            tr("Mehrzeiliger Text inkl. Umlauten (äöüÄÖÜß) und Sonderzeichen…")
        )
        self.text_edit.setFixedHeight(86)
        self.text_edit.textChanged.connect(self._on_any_change)
        text_layout.addWidget(self.text_edit)

        paste_row = QHBoxLayout()
        paste_row.setSpacing(8)
        paste_lbl = QLabel(tr("Einfüge-Methode:"))
        paste_row.addWidget(paste_lbl)

        self.paste_mode_combo = QComboBox()
        self.paste_mode_combo.addItem(
            tr("Zwischenablage + Strg+V (empfohlen – Umlaute & Wayland)"),
            PASTE_CLIPBOARD_CTRL_V,
        )
        self.paste_mode_combo.addItem(
            tr("Zwischenablage + Strg+Umschalt+V (Terminal)"),
            PASTE_CLIPBOARD_CTRL_SHIFT_V,
        )
        self.paste_mode_combo.addItem(
            tr("Direkt tippen via xdotool (X11 / XWayland)"),
            PASTE_XDOTOOL_TYPE,
        )
        self.paste_mode_combo.currentIndexChanged.connect(self._on_any_change)
        paste_row.addWidget(self.paste_mode_combo, stretch=1)
        text_layout.addLayout(paste_row)

        self.stack.addWidget(text_page)

        # Page 3: Recorded Keyboard Macro (MR or GUI recorded)
        macro_page = QWidget()
        macro_layout = QVBoxLayout(macro_page)
        macro_layout.setContentsMargins(54, 2, 0, 0)
        macro_layout.setSpacing(6)

        macro_top = QHBoxLayout()
        macro_top.setSpacing(8)
        self.macro_summary_edit = QLineEdit()
        self.macro_summary_edit.setReadOnly(True)
        self.macro_summary_edit.setPlaceholderText(
            tr("Kein Makro gespeichert – drücke MR → {key} an der Tastatur oder klicke 'Aufnehmen…'", key=g_key)
        )
        macro_top.addWidget(self.macro_summary_edit, stretch=1)

        rec_btn = QPushButton(tr("Aufnehmen…"))
        rec_btn.setToolTip(tr("Tastenkombination direkt hier im Fenster aufzeichnen"))
        rec_btn.clicked.connect(self._record_macro_in_gui)
        macro_top.addWidget(rec_btn)

        clr_btn = QPushButton(tr("Leeren"))
        clr_btn.clicked.connect(self._clear_macro)
        macro_top.addWidget(clr_btn)
        macro_layout.addLayout(macro_top)

        self.chk_macro_delays = QCheckBox(
            tr("Original-Geschwindigkeit & Pausen beim Abspielen übernehmen (1:1 wie aufgenommen)")
        )
        self.chk_macro_delays.setChecked(True)
        self.chk_macro_delays.stateChanged.connect(self._on_macro_delays_toggled)
        macro_layout.addWidget(self.chk_macro_delays)

        macro_hint = QLabel(
            tr(
                "Hardware-Aufnahme: <b>MR</b> drücken (LED an) → <b>{key}</b> drücken (MR blinkt) → "
                "Tasten tippen → <b>MR</b> drücken (gespeichert, LED wieder dauerhaft an für nächste G-Taste; "
                "nochmal <b>MR</b> beendet den Aufnahmemodus).",
                key=g_key,
            )
        )
        macro_hint.setWordWrap(True)
        macro_hint.setObjectName("MutedHint")
        macro_layout.addWidget(macro_hint)

        self.stack.addWidget(macro_page)
        root.addWidget(self.stack)

    def _pick_installed_app(self) -> None:
        dlg = InstalledAppsDialog(self)
        if dlg.exec() == DIALOG_ACCEPTED and dlg.selected_command:
            self._loading = True
            try:
                self.command_edit.setText(dlg.selected_command)
                if not self.label_edit.text().strip():
                    self.label_edit.setText(dlg.selected_name[:18])
                self._sync_preset_combo_from_command(dlg.selected_command)
            finally:
                self._loading = False
            self._on_any_change()

    def _browse_program(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Programm oder Skript für {key} auswählen", key=self.g_key),
            "/usr/bin",
            tr("Alle Dateien (*)"),
        )
        if file_path:
            self.command_edit.setText(file_path)

    def _on_preset_selected(self) -> None:
        if self._loading:
            return
        data = self.preset_combo.currentData()
        if not data:
            return
        short_lbl, cmd = data
        preset_labels = {lbl for _, lbl, _ in PROGRAM_PRESETS}
        cur_lbl = self.label_edit.text().strip()
        self._loading = True
        try:
            self.command_edit.setText(cmd)
            if not cur_lbl or cur_lbl in preset_labels:
                self.label_edit.setText(short_lbl)
        finally:
            self._loading = False
        self._on_any_change()

    def _sync_preset_combo_from_command(self, cmd: str) -> None:
        cleaned = cmd.strip()
        target_idx = 0
        for i in range(1, self.preset_combo.count()):
            data = self.preset_combo.itemData(i)
            if data and data[1] == cleaned:
                target_idx = i
                break
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(target_idx)
        self.preset_combo.blockSignals(False)

    def _on_command_text_changed(self, text: str) -> None:
        if not self._loading:
            self._sync_preset_combo_from_command(text)
            self._on_any_change()

    def _on_mode_changed(self) -> None:
        self._sync_stack_page()
        self._on_any_change()

    def _on_macro_delays_toggled(self) -> None:
        self._refresh_macro_summary()
        self._on_any_change()

    def _record_macro_in_gui(self) -> None:
        had_events = bool(self._macro_events)
        dlg = GuiMacroRecordDialog(self.g_key, self)
        if dlg.exec() == DIALOG_ACCEPTED and dlg.recorded_events:
            self._macro_events = dlg.recorded_events
            if not had_events:
                self.chk_macro_delays.blockSignals(True)
                self.chk_macro_delays.setChecked(True)
                self.chk_macro_delays.blockSignals(False)
            self._refresh_macro_summary()
            self._on_any_change()

    def _clear_macro(self) -> None:
        if not self._macro_events:
            return
        self._macro_events = []
        self._refresh_macro_summary()
        self._on_any_change()

    def _refresh_macro_summary(self) -> None:
        if self._macro_events:
            use_delays = self.chk_macro_delays.isChecked()
            press_count = sum(1 for e in self._macro_events if e.get("down"))
            summary = format_macro_summary(
                self._macro_events, max_steps=14, show_delays=use_delays
            )
            dur_ms = macro_total_duration_ms(self._macro_events)
            if use_delays and dur_ms >= 200:
                dur_txt = f"{dur_ms / 1000.0:.1f}".replace(".", ",")
                self.macro_summary_edit.setText(
                    tr("{summary}   [{count} Tasten · {dur} s]", summary=summary, count=press_count, dur=dur_txt)
                )
            else:
                self.macro_summary_edit.setText(
                    tr("{summary}   [{count} Tasten]", summary=summary, count=press_count)
                )
        else:
            self.macro_summary_edit.clear()

    def _sync_stack_page(self) -> None:
        mode = self.mode_combo.currentData()
        if mode == ACTION_PROGRAM:
            self.stack.setCurrentIndex(1)
            self.test_btn.setEnabled(True)
        elif mode == ACTION_TEXT:
            self.stack.setCurrentIndex(2)
            self.test_btn.setEnabled(True)
        elif mode == ACTION_MACRO:
            self.stack.setCurrentIndex(3)
            self.test_btn.setEnabled(True)
        else:
            self.stack.setCurrentIndex(0)
            self.test_btn.setEnabled(False)

    def _on_any_change(self) -> None:
        if not self._loading:
            self.changed.emit(self.g_key)

    def set_binding(self, binding: Dict[str, object]) -> None:
        self._loading = True
        try:
            self.label_edit.setText(str(binding.get("label", "")))
            action_type = str(binding.get("type", ACTION_NONE))
            idx = self.mode_combo.findData(action_type)
            self.mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
            cmd_val = str(binding.get("command", ""))
            self.command_edit.setText(cmd_val)
            self._sync_preset_combo_from_command(cmd_val)
            self.text_edit.setPlainText(str(binding.get("text", "")))

            paste_mode = str(binding.get("paste_mode", PASTE_CLIPBOARD_CTRL_V))
            p_idx = self.paste_mode_combo.findData(paste_mode)
            self.paste_mode_combo.setCurrentIndex(p_idx if p_idx >= 0 else 0)

            raw_evs = binding.get("macro_events", [])
            self._macro_events = list(raw_evs) if isinstance(raw_evs, list) else []
            self.chk_macro_delays.setChecked(bool(binding.get("macro_use_delays", True)))
            self._refresh_macro_summary()
            self._sync_stack_page()
        finally:
            self._loading = False

    def get_binding(self) -> Dict[str, Any]:
        return {
            "label": self.label_edit.text().strip(),
            "type": str(self.mode_combo.currentData() or ACTION_NONE),
            "command": self.command_edit.text().strip(),
            "text": self.text_edit.toPlainText(),
            "paste_mode": str(
                self.paste_mode_combo.currentData() or PASTE_CLIPBOARD_CTRL_V
            ),
            "macro_events": list(self._macro_events),
            "macro_use_delays": self.chk_macro_delays.isChecked(),
        }


class G105MainWindow(QMainWindow):
    """Main window + System Tray controller for Logitech G105 Manager."""

    def __init__(self, config_manager: ConfigManager) -> None:
        super().__init__()
        self.cfg = config_manager
        set_language(str(self.cfg.settings.get("language", LANG_AUTO)))
        self._connected = False
        self._status_text = tr("Suche nach Logitech G105 / G15 / G510…")
        self._diag_dialog: Optional[HidDiagnosticsDialog] = None
        self._is_quitting = False
        self._dirty = False
        self._key_bank_filter = "all"  # "all", "1-6", "7-12", "13-18"
        self._led_test_remaining_s = 0
        self._led_test_snapshot: Dict[str, str] = {}

        self.setWindowTitle(f"{__app_name__} (G105 / G15 / G510)")
        self.resize(920, 760)
        self.setMinimumSize(760, 580)

        # Bridge & executor
        self.bridge = ListenerBridge()
        self.bridge.g_key_pressed.connect(self._on_hardware_g_key)
        self.bridge.m_key_pressed.connect(self._on_hardware_m_key)
        self.bridge.mr_key_pressed.connect(self._on_hardware_mr_key)
        self.bridge.lcd_key_pressed.connect(self._on_hardware_lcd_key)
        self.bridge.status_changed.connect(self._on_connection_status)
        self.bridge.raw_packet_received.connect(self._on_raw_packet)
        self.bridge.action_feedback.connect(self._on_action_feedback)
        self.bridge.lcd_preview_updated.connect(self._on_lcd_preview_updated)
        self.bridge.lcd_toggle_invert_requested.connect(self._on_lcd_toggle_invert)
        self.bridge.lcd_backlight_synced.connect(self._on_lcd_backlight_synced)
        self.bridge.mr_state_changed.connect(self._on_mr_state_changed)
        self.bridge.mr_macro_saved.connect(self._on_mr_macro_saved)

        self.executor = ActionExecutor(
            qt_set_clipboard=self._qt_set_clipboard,
            qt_get_clipboard=self._qt_get_clipboard,
        )

        self.lcd_controller = G15LcdController(
            get_config=lambda: self.cfg.data,
            on_preview_frame=self.bridge.lcd_preview_updated.emit,
            on_select_profile=lambda p: self.bridge.m_key_pressed.emit(p),
            on_toggle_invert=self.bridge.lcd_toggle_invert_requested.emit,
            on_backlight_changed=self.bridge.lcd_backlight_synced.emit,
            is_session_active=is_current_user_session_active,
        )

        self.listener = G105BackgroundListener(
            on_g_key=self.bridge.g_key_pressed.emit,
            on_m_key=self.bridge.m_key_pressed.emit,
            on_mr_key=self.bridge.mr_key_pressed.emit,
            on_lcd_key=self.bridge.lcd_key_pressed.emit,
            on_status_change=self.bridge.status_changed.emit,
            on_raw_packet=self.bridge.raw_packet_received.emit,
            get_active_profile=lambda: self.cfg.active_profile,
            should_unbind_f_keys=lambda: bool(
                self.cfg.settings.get("unbind_default_f_keys", True)
            ),
            should_sync_leds=lambda: bool(self.cfg.settings.get("sync_m_leds", True)),
        )

        self.mr_controller = MacroRecordController(
            set_mr_led=lambda mr_on: self.listener.set_mr_led(mr_on, self.cfg.active_profile),
            on_state_changed=lambda st, gk, msg: self.bridge.mr_state_changed.emit(
                st, gk or "", msg
            ),
            on_macro_recorded=lambda gk, evs: self.bridge.mr_macro_saved.emit(gk, evs),
        )

        self._apply_theme_styles()
        self._build_ui()
        self._build_tray()
        self._load_model_into_ui()
        self._load_active_profile_into_ui()
        self._load_settings_into_ui()
        self._load_lcd_settings_into_ui()
        self._refresh_icons()

        # Debounced auto-save timer (saves cleanly 600ms after edits)
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(600)
        self._autosave_timer.timeout.connect(self._save_config)

        # 1-second tick timer for the 5-second hardware LED test
        self._led_test_timer = QTimer(self)
        self._led_test_timer.setInterval(1000)
        self._led_test_timer.timeout.connect(self._on_led_test_tick)

        # Start HID background listener & G15 LCD controller
        self.listener.start()
        self.lcd_controller.start()

        # Multi-user seat watcher: re-sync active user's M-LED & LCD when switching back
        self._was_user_active = is_current_user_session_active()
        self._session_timer = QTimer(self)
        self._session_timer.setInterval(2000)
        self._session_timer.timeout.connect(self._poll_user_session_switch)
        self._session_timer.start()

    def _qt_set_clipboard(self, text: str) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)

    def _qt_get_clipboard(self) -> str:
        cb = QApplication.clipboard()
        return cb.text() if cb is not None else ""

    def _apply_theme_styles(self) -> None:
        """Apply clean, subtle styling adapting automatically to Zorin light/dark themes."""
        pal = QApplication.palette()
        bg = pal.color(PALETTE_WINDOW)
        is_dark = bg.lightness() < 128

        card_bg = "#252932" if is_dark else "#FFFFFF"
        card_border = "#374151" if is_dark else "#D8DEE9"
        muted_color = "#9CA3AF" if is_dark else "#64748B"
        header_bg = "#1E222A" if is_dark else "#F1F5F9"
        accent = "#2563EB"
        accent_hover = "#1D4ED8"

        self.setStyleSheet(
            f"""
            QFrame#HeaderBar {{
                background-color: {header_bg};
                border-bottom: 1px solid {card_border};
            }}
            QFrame#GKeyCard {{
                background-color: {card_bg};
                border: 1px solid {card_border};
                border-radius: 10px;
            }}
            QLabel#KeyBadge {{
                background-color: {accent};
                color: #FFFFFF;
                font-weight: 700;
                font-size: 13px;
                border-radius: 6px;
            }}
            QLabel#MutedHint {{
                color: {muted_color};
                font-size: 11px;
            }}
            QPushButton#ProfileBtn {{
                padding: 6px 18px;
                border-radius: 7px;
                border: 1px solid {card_border};
                font-weight: 600;
                min-width: 58px;
            }}
            QPushButton#ProfileBtn:checked {{
                background-color: {accent};
                color: #FFFFFF;
                border-color: {accent_hover};
            }}
            QPushButton#PrimaryBtn {{
                background-color: {accent};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 7px 16px;
                font-weight: 600;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: {accent_hover};
            }}
            """
        )

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 12, 18, 12)
        header_layout.setSpacing(14)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel(f"<b>{__app_name__}</b>")
        title_lbl.setStyleSheet("font-size: 16px;")
        title_col.addWidget(title_lbl)

        self.status_lbl = QLabel(self._status_text)
        self.status_lbl.setObjectName("MutedHint")
        title_col.addWidget(self.status_lbl)
        header_layout.addLayout(title_col, stretch=1)

        # Keyboard model selector (saved in config.json)
        model_lbl = QLabel(tr("Tastatur:"))
        model_lbl.setStyleSheet("font-weight: 600;")
        header_layout.addWidget(model_lbl)

        self.model_combo = QComboBox()
        self.model_combo.setToolTip(
            tr("Wähle dein Tastatur-Modell (6 G-Tasten bei G105/G15 v2 oder 18 G-Tasten bei G510/G15 v1)")
        )
        for m_id in VALID_MODELS:
            self.model_combo.addItem(str(MODEL_SPECS[m_id]["short"]), m_id)
        self.model_combo.setMinimumWidth(145)
        self.model_combo.currentIndexChanged.connect(self._on_model_combo_changed)
        header_layout.addWidget(self.model_combo)

        # Profile selector (M1 / M2 / M3)
        prof_label = QLabel(tr("Profil:"))
        prof_label.setStyleSheet("font-weight: 600;")
        header_layout.addWidget(prof_label)

        self.profile_btn_group = QButtonGroup(self)
        self.profile_btn_group.setExclusive(True)
        self.profile_buttons: Dict[str, QPushButton] = {}
        for prof in PROFILES:
            btn = QPushButton(prof)
            btn.setObjectName("ProfileBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked, p=prof: self.select_profile(p))
            self.profile_btn_group.addButton(btn)
            self.profile_buttons[prof] = btn
            header_layout.addWidget(btn)

        diag_btn = QPushButton(tr("HID-Diagnose"))
        diag_btn.setToolTip(tr("Erkannte hidraw-Interfaces & Live-HID-Pakete anzeigen"))
        diag_btn.clicked.connect(self._open_diagnostics)
        header_layout.addWidget(diag_btn)

        main_layout.addWidget(header)

        # Tabs: G-Tasten, LCD & Einstellungen
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        main_layout.addWidget(self.tabs, stretch=1)

        # Tab 1: G-Tasten bindings (dynamically G1–G6 or G1–G18)
        keys_container = QWidget()
        keys_outer = QVBoxLayout(keys_container)
        keys_outer.setContentsMargins(16, 12, 16, 12)
        keys_outer.setSpacing(10)

        banner_row = QHBoxLayout()
        banner_row.setSpacing(10)
        self.profile_banner = QLabel()
        self.profile_banner.setObjectName("MutedHint")
        banner_row.addWidget(self.profile_banner, stretch=1)

        # Bank filter bar (only visible for 18-key models like G510 / G15 v1)
        self.bank_filter_widget = QWidget()
        bank_layout = QHBoxLayout(self.bank_filter_widget)
        bank_layout.setContentsMargins(0, 0, 0, 0)
        bank_layout.setSpacing(4)
        self.bank_btn_group = QButtonGroup(self)
        self.bank_btn_group.setExclusive(True)
        self.bank_buttons: Dict[str, QPushButton] = {}
        for bank_id, bank_label in (
            ("all", tr("Alle (G1–G18)")),
            ("1-6", "G1–G6"),
            ("7-12", "G7–G12"),
            ("13-18", "G13–G18"),
        ):
            b = QPushButton(bank_label)
            b.setCheckable(True)
            b.setChecked(bank_id == "all")
            b.clicked.connect(lambda checked, bid=bank_id: self._set_key_bank_filter(bid))
            self.bank_btn_group.addButton(b)
            self.bank_buttons[bank_id] = b
            bank_layout.addWidget(b)
        banner_row.addWidget(self.bank_filter_widget)
        keys_outer.addLayout(banner_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(FRAME_NO_FRAME)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 6, 0)
        scroll_layout.setSpacing(10)

        self.key_cards: Dict[str, GKeyCard] = {}
        for g_key in ALL_G_KEYS:
            card = GKeyCard(g_key)
            card.changed.connect(self._on_card_changed)
            card.test_requested.connect(self._on_test_key)
            self.key_cards[g_key] = card
            scroll_layout.addWidget(card)

        scroll_layout.addStretch(1)
        scroll.setWidget(scroll_content)
        keys_outer.addWidget(scroll, stretch=1)
        self.tabs.addTab(keys_container, tr("G-Tasten (G1–G6)"))

        # Tab 2: G15 / G510 LCD Display
        self.tabs.addTab(self._build_lcd_tab(), tr("LCD-Display (G15 / G510)"))

        # Tab 3: Settings
        settings_scroll = QScrollArea()
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setFrameShape(FRAME_NO_FRAME)
        settings_page = QWidget()
        settings_layout = QVBoxLayout(settings_page)
        settings_layout.setContentsMargins(20, 18, 20, 18)
        settings_layout.setSpacing(14)

        # Language selector (GUI + Tray + G15/G510 LCD)
        lang_group = QGroupBox(tr("Sprache / Language (Oberfläche & LCD-Display)"))
        lang_row = QHBoxLayout(lang_group)
        lang_row.setSpacing(10)
        lang_row.addWidget(QLabel(tr("Sprache / Language:")))
        self.lang_combo = QComboBox()
        for lang_id in VALID_LANGUAGES:
            self.lang_combo.addItem(LANGUAGE_NAMES[lang_id], lang_id)
        self.lang_combo.currentIndexChanged.connect(self._on_language_combo_changed)
        lang_row.addWidget(self.lang_combo, stretch=1)
        settings_layout.addWidget(lang_group)

        hw_group = QGroupBox(tr("Tastatur & Hardware (Logitech G105 / G15 / G510)"))
        hw_layout = QVBoxLayout(hw_group)
        hw_layout.setSpacing(8)

        model_settings_row = QHBoxLayout()
        model_settings_row.addWidget(QLabel(tr("Ausgewähltes Tastatur-Modell:")))
        self.settings_model_combo = QComboBox()
        for m_id in VALID_MODELS:
            self.settings_model_combo.addItem(tr(str(MODEL_SPECS[m_id]["name"])), m_id)
        self.settings_model_combo.currentIndexChanged.connect(
            self._on_settings_model_combo_changed
        )
        model_settings_row.addWidget(self.settings_model_combo, stretch=1)
        hw_layout.addLayout(model_settings_row)

        self.chk_hw_m_keys = QCheckBox(
            tr("Profilwechsel per echter M1–M3-Taste an der Tastatur aktivieren")
        )
        self.chk_hw_m_keys.stateChanged.connect(self._on_settings_changed)
        hw_layout.addWidget(self.chk_hw_m_keys)

        self.chk_sync_leds = QCheckBox(
            tr("M1–M3-LEDs an der Tastatur beim Profilwechsel synchronisieren")
        )
        self.chk_sync_leds.stateChanged.connect(self._on_settings_changed)
        hw_layout.addWidget(self.chk_sync_leds)

        self.chk_unbind_fkeys = QCheckBox(
            tr("Standard-F1–F6-Belegung der G-Tasten beim Verbinden deaktivieren (empfohlen)")
        )
        self.chk_unbind_fkeys.stateChanged.connect(self._on_settings_changed)
        hw_layout.addWidget(self.chk_unbind_fkeys)

        led_test_row = QHBoxLayout()
        led_test_row.setSpacing(10)
        self.btn_led_test = QPushButton(tr("LED-Test starten (5 Sek. alle LEDs an)"))
        self.btn_led_test.setToolTip(
            tr(
                "Schaltet M1, M2, M3, MR (sowie LCD- & Tastaturbeleuchtung bei G15/G510) "
                "für 5 Sekunden gleichzeitig ein und stellt danach das aktive Profil wieder her."
            )
        )
        self.btn_led_test.clicked.connect(self._start_led_test)
        led_test_row.addWidget(self.btn_led_test)

        self.lbl_led_test_status = QLabel(tr("Prüft, ob M1, M2, M3 & MR ansprechbar sind."))
        self.lbl_led_test_status.setObjectName("MutedHint")
        self.lbl_led_test_status.setWordWrap(True)
        led_test_row.addWidget(self.lbl_led_test_status, stretch=1)
        hw_layout.addLayout(led_test_row)

        settings_layout.addWidget(hw_group)

        paste_group = QGroupBox(tr("Text einfügen & Zwischenablage (Wayland / X11)"))
        paste_grid = QGridLayout(paste_group)
        paste_grid.setSpacing(10)

        self.chk_restore_clip = QCheckBox(
            tr("Vorherigen Inhalt der Zwischenablage nach dem Einfügen wiederherstellen")
        )
        self.chk_restore_clip.stateChanged.connect(self._on_settings_changed)
        paste_grid.addWidget(self.chk_restore_clip, 0, 0, 1, 2)

        paste_grid.addWidget(QLabel(tr("Verzögerung vor Strg+V (ms):")), 1, 0)
        self.spin_paste_delay = QSpinBox()
        self.spin_paste_delay.setRange(0, 500)
        self.spin_paste_delay.setSingleStep(10)
        self.spin_paste_delay.setSuffix(" ms")
        self.spin_paste_delay.valueChanged.connect(self._on_settings_changed)
        paste_grid.addWidget(self.spin_paste_delay, 1, 1, alignment=ALIGN_LEFT)

        session_info = QLabel(
            tr(
                "Erkannte Sitzung: <b>{sess}</b> – "
                "Unter Wayland nutzt das Tool automatisch die Zwischenablage + "
                "virtuelle Kernel-Tastatur (/dev/uinput) für Strg+V, sodass Umlaute und "
                "Sonderzeichen in allen Wayland- und XWayland-Programmen zuverlässig ankommen.",
                sess="Wayland" if is_wayland_session() else "X11",
            )
        )
        session_info.setWordWrap(True)
        session_info.setObjectName("MutedHint")
        paste_grid.addWidget(session_info, 2, 0, 1, 2)
        settings_layout.addWidget(paste_group)

        app_group = QGroupBox(tr("Hintergrundbetrieb & System-Tray (Zorin OS)"))
        app_layout = QVBoxLayout(app_group)
        app_layout.setSpacing(8)

        self.chk_minimize_tray = QCheckBox(
            tr("Beim Schließen des Fensters im System-Tray weiterlaufen")
        )
        self.chk_minimize_tray.stateChanged.connect(self._on_settings_changed)
        app_layout.addWidget(self.chk_minimize_tray)

        self.chk_notifications = QCheckBox(
            tr("Desktop-Benachrichtigungen bei Profilwechsel und Fehlern anzeigen")
        )
        self.chk_notifications.stateChanged.connect(self._on_settings_changed)
        app_layout.addWidget(self.chk_notifications)

        self.chk_block_locked = QCheckBox(
            tr("G-Tasten bei gesperrtem Bildschirm automatisch sperren (Sicherheit)")
        )
        self.chk_block_locked.stateChanged.connect(self._on_settings_changed)
        app_layout.addWidget(self.chk_block_locked)

        self.chk_autostart = QCheckBox(
            tr("Beim Anmelden automatisch im System-Tray starten (~/.config/autostart)")
        )
        self.chk_autostart.stateChanged.connect(self._on_autostart_toggled)
        app_layout.addWidget(self.chk_autostart)

        cfg_path_lbl = QLabel(tr("Konfigurationsdatei: <code>{path}</code>", path=self.cfg.path))
        cfg_path_lbl.setObjectName("MutedHint")
        app_layout.addWidget(cfg_path_lbl)
        settings_layout.addWidget(app_group)

        settings_layout.addStretch(1)
        settings_scroll.setWidget(settings_page)
        self.tabs.addTab(settings_scroll, tr("Einstellungen"))

        # Footer bar
        footer = QFrame()
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(18, 10, 18, 10)
        footer_layout.setSpacing(10)

        self.feedback_lbl = QLabel(tr("Konfiguration: {path}", path=self.cfg.path))
        self.feedback_lbl.setObjectName("MutedHint")
        footer_layout.addWidget(self.feedback_lbl, stretch=1)

        import_btn = QPushButton(tr("Importieren…"))
        import_btn.setToolTip(
            tr("Einzelnes Profil (in das aktuelle Profil) oder ein komplettes Backup (.json) importieren")
        )
        import_btn.clicked.connect(self._import_config_dialog)
        footer_layout.addWidget(import_btn)

        self.export_btn = QPushButton(tr("Exportieren ▾"))
        self.export_btn.setToolTip(
            tr("Aktuelles Profil oder komplettes Backup (alle Profile & Einstellungen) als .json sichern")
        )
        self.export_menu = QMenu(self)
        self.act_export_single = QAction(tr("Aktuelles Profil ({prof}) exportieren…", prof="M1"), self)
        self.act_export_single.triggered.connect(self._export_single_profile_dialog)
        self.export_menu.addAction(self.act_export_single)

        act_export_full = QAction(
            tr("Komplettes Backup (M1–M3 & Einstellungen) exportieren…"), self
        )
        act_export_full.triggered.connect(self._export_full_backup_dialog)
        self.export_menu.addAction(act_export_full)
        self.export_btn.setMenu(self.export_menu)
        footer_layout.addWidget(self.export_btn)

        tray_btn = QPushButton(tr("In Hintergrund (Tray)"))
        tray_btn.clicked.connect(self.hide)
        footer_layout.addWidget(tray_btn)

        save_btn = QPushButton(tr("Speichern"))
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._save_config_explicit)
        footer_layout.addWidget(save_btn)

        main_layout.addWidget(footer)

    def _build_lcd_tab(self) -> QWidget:
        """Build the G15 160x43 LCD configuration & live preview tab."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(FRAME_NO_FRAME)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(14)

        # Live Preview card (mirrors the real G15 bezel: round button left + 4 buttons below)
        preview_group = QGroupBox(tr("Live-Vorschau & Display-Tasten (Logitech G15 / G510 – 160×43 Pixel)"))
        preview_layout = QVBoxLayout(preview_group)
        preview_layout.setSpacing(10)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(14)

        # Left side: authentic G15 bezel layout (display + round menu button + 4 softkeys)
        bezel_col = QVBoxLayout()
        bezel_col.setSpacing(6)

        screen_row = QHBoxLayout()
        screen_row.setSpacing(8)

        btn_lcd_menu = QPushButton("⟳")
        btn_lcd_menu.setFixedSize(34, 34)
        btn_lcd_menu.setToolTip(tr("Display-Menü wechseln (runde Taste links neben dem LCD)"))
        btn_lcd_menu.setStyleSheet(
            "border-radius: 17px; font-weight: 700; font-size: 15px;"
        )
        btn_lcd_menu.clicked.connect(lambda: self._on_hardware_lcd_key("LCD1"))
        screen_row.addWidget(btn_lcd_menu, alignment=ALIGN_BOTTOM)

        self.lcd_preview_lbl = QLabel(tr("Warte auf Vorschau…"))
        self.lcd_preview_lbl.setFixedSize(LCD_WIDTH * 2 + 8, LCD_HEIGHT * 2 + 8)
        self.lcd_preview_lbl.setAlignment(ALIGN_CENTER)
        self.lcd_preview_lbl.setStyleSheet(
            "background-color: #140E06; border: 3px solid #374151; border-radius: 6px;"
        )
        screen_row.addWidget(self.lcd_preview_lbl)
        bezel_col.addLayout(screen_row)

        # 4 softkey buttons directly beneath the 328px preview
        softkey_row = QHBoxLayout()
        softkey_row.setContentsMargins(42, 0, 0, 0)
        softkey_row.setSpacing(6)
        self.lcd_softkey_buttons: list[QPushButton] = []
        for idx, lcd_id in enumerate(("LCD2", "LCD3", "LCD4", "LCD5"), start=1):
            sk_btn = QPushButton(tr("Taste {idx}", idx=idx))
            sk_btn.setFixedWidth(77)
            sk_btn.setToolTip(tr("Display-Taste {idx} unter dem LCD ({lcd_id})", idx=idx, lcd_id=lcd_id))
            sk_btn.clicked.connect(lambda checked, bid=lcd_id: self._on_hardware_lcd_key(bid))
            self.lcd_softkey_buttons.append(sk_btn)
            softkey_row.addWidget(sk_btn)
        bezel_col.addLayout(softkey_row)
        preview_row.addLayout(bezel_col)

        ctrl_col = QVBoxLayout()
        ctrl_col.setSpacing(6)
        self.lcd_page_lbl = QLabel(tr("Aktuelle Ansicht: <b>{title}</b>", title=tr("System-Monitor")))
        ctrl_col.addWidget(self.lcd_page_lbl)

        btn_vol = QPushButton(tr("Lautstärke-Balken testen (2s)"))
        btn_vol.clicked.connect(lambda: self.lcd_controller.trigger_volume_overlay())
        ctrl_col.addWidget(btn_vol)

        hint = QLabel(
            tr(
                "<b>Runde Taste links (⟳):</b> schaltet durch die aktivierten Display-Menüs.<br>"
                "<b>4 Tasten unter dem Display:</b> lösen die jeweils unten angezeigte Aktion aus "
                "(z. B. Stoppuhr <i>START / RUNDE / RESET / TIMER</i> oder Profilwechsel <i>M1–M3</i>)."
            )
        )
        hint.setWordWrap(True)
        hint.setObjectName("MutedHint")
        ctrl_col.addWidget(hint)
        ctrl_col.addStretch(1)

        preview_row.addLayout(ctrl_col, stretch=1)
        preview_layout.addLayout(preview_row)
        layout.addWidget(preview_group)

        # General & Overlays
        gen_group = QGroupBox(tr("Allgemein & Automatische Einblendungen (Overlays)"))
        gen_grid = QGridLayout(gen_group)
        gen_grid.setSpacing(8)

        self.chk_lcd_enabled = QCheckBox(tr("G15 LCD-Display aktivieren"))
        self.chk_lcd_enabled.stateChanged.connect(self._on_lcd_settings_changed)
        gen_grid.addWidget(self.chk_lcd_enabled, 0, 0)

        self.chk_lcd_invert = QCheckBox(tr("Display invertieren (heller Hintergrund)"))
        self.chk_lcd_invert.stateChanged.connect(self._on_lcd_settings_changed)
        gen_grid.addWidget(self.chk_lcd_invert, 0, 1)

        self.chk_lcd_vol_overlay = QCheckBox(
            tr("Lautstärke-Balken bei Änderung automatisch einblenden (synchron mit System)")
        )
        self.chk_lcd_vol_overlay.stateChanged.connect(self._on_lcd_settings_changed)
        gen_grid.addWidget(self.chk_lcd_vol_overlay, 1, 0, 1, 2)

        vol_dur_row = QHBoxLayout()
        vol_dur_row.addWidget(QLabel(tr("Anzeigedauer Lautstärke-Balken:")))
        self.spin_vol_sec = QDoubleSpinBox()
        self.spin_vol_sec.setRange(0.5, 10.0)
        self.spin_vol_sec.setSingleStep(0.5)
        self.spin_vol_sec.setDecimals(1)
        self.spin_vol_sec.setSuffix(" s")
        self.spin_vol_sec.valueChanged.connect(self._on_lcd_settings_changed)
        vol_dur_row.addWidget(self.spin_vol_sec)
        vol_dur_row.addStretch(1)
        gen_grid.addLayout(vol_dur_row, 2, 0, 1, 2)

        self.chk_lcd_gkey_overlay = QCheckBox(
            tr("G-Tasten-Aktion beim Auslösen kurz auf dem Display anzeigen")
        )
        self.chk_lcd_gkey_overlay.stateChanged.connect(self._on_lcd_settings_changed)
        gen_grid.addWidget(self.chk_lcd_gkey_overlay, 3, 0, 1, 2)
        layout.addWidget(gen_group)

        # Two side-by-side groups: Switchable Pages & System-Monitor widgets
        split_row = QHBoxLayout()
        split_row.setSpacing(12)

        pages_group = QGroupBox(tr("Durchschaltbare Ansichten (Display-Taste)"))
        pages_layout = QVBoxLayout(pages_group)
        pages_layout.setSpacing(6)
        self.chk_page_system = QCheckBox(tr("System-Monitor (G15_Display-Layout)"))
        self.chk_page_profile = QCheckBox(tr("Profil & G-Tasten Übersicht"))
        self.chk_page_clock = QCheckBox(tr("Große Uhr & Datum"))
        self.chk_page_stopwatch = QCheckBox(tr("Stoppuhr & Countdown-Timer"))
        self.chk_page_media = QCheckBox(tr("Spotify / Media (Play, Stop, <<, >>)"))
        for chk in (
            self.chk_page_system,
            self.chk_page_profile,
            self.chk_page_clock,
            self.chk_page_stopwatch,
            self.chk_page_media,
        ):
            chk.stateChanged.connect(self._on_lcd_settings_changed)
            pages_layout.addWidget(chk)
        pages_layout.addStretch(1)
        split_row.addWidget(pages_group, stretch=1)

        widgets_group = QGroupBox(tr("System-Monitor-Elemente (einzeln schaltbar)"))
        widgets_grid = QGridLayout(widgets_group)
        widgets_grid.setSpacing(6)
        self.lcd_widget_checks: Dict[str, QCheckBox] = {
            "clock": QCheckBox(tr("Uhrzeit")),
            "cpu_freq": QCheckBox(tr("CPU-Frequenz")),
            "cpu_bars": QCheckBox(tr("CPU-Kern-Balken")),
            "cpu_temp": QCheckBox(tr("CPU-Temperatur")),
            "gpu": QCheckBox(tr("GPU-Temp / Auslastung")),
            "ram": QCheckBox(tr("RAM-% & Balken")),
            "network": QCheckBox(tr("Netzwerk Up / Down")),
        }
        for idx, chk in enumerate(self.lcd_widget_checks.values()):
            chk.stateChanged.connect(self._on_lcd_settings_changed)
            widgets_grid.addWidget(chk, idx // 2, idx % 2)

        # Network interface selector for System-Monitor
        net_row = QHBoxLayout()
        net_row.setSpacing(6)
        net_row.addWidget(QLabel(tr("Netzwerkkarte:")))
        self.net_iface_combo = QComboBox()
        self.net_iface_combo.setToolTip(
            tr("Wähle die Netzwerkkarte für die Upload/Download-Anzeige im System-Monitor")
        )
        self.net_iface_combo.currentIndexChanged.connect(self._on_lcd_settings_changed)
        net_row.addWidget(self.net_iface_combo, stretch=1)

        btn_refresh_net = QPushButton("⟳")
        btn_refresh_net.setFixedWidth(30)
        btn_refresh_net.setToolTip(tr("Netzwerkkarten & Sensoren neu einlesen"))
        btn_refresh_net.clicked.connect(self._refresh_net_and_sensors)
        net_row.addWidget(btn_refresh_net)
        widgets_grid.addLayout(net_row, 4, 0, 1, 2)

        self.sensor_status_lbl = QLabel()
        self.sensor_status_lbl.setWordWrap(True)
        self.sensor_status_lbl.setObjectName("MutedHint")
        widgets_grid.addWidget(self.sensor_status_lbl, 5, 0, 1, 2)

        split_row.addWidget(widgets_group, stretch=1)
        layout.addLayout(split_row)

        # Backlight controls (G15 LEDs)
        bl_group = QGroupBox(tr("G15 Beleuchtung (Helligkeit)"))
        bl_grid = QGridLayout(bl_group)
        bl_grid.setSpacing(10)

        bl_grid.addWidget(QLabel(tr("LCD-Helligkeit:")), 0, 0)
        self.slider_lcd_bl = QSlider(ORIENT_HORIZONTAL)
        self.slider_lcd_bl.setRange(0, 2)
        self.slider_lcd_bl.setTickInterval(1)
        self.slider_lcd_bl.setTickPosition(SLIDER_TICKS_BELOW)
        self.slider_lcd_bl.valueChanged.connect(
            lambda val: self._on_backlight_changed("lcd", val)
        )
        bl_grid.addWidget(self.slider_lcd_bl, 0, 1)
        self.lbl_lcd_bl = QLabel(tr("Hell"))
        self.lbl_lcd_bl.setMinimumWidth(48)
        bl_grid.addWidget(self.lbl_lcd_bl, 0, 2)

        bl_grid.addWidget(QLabel(tr("Tastatur-Helligkeit:")), 1, 0)
        self.slider_kbd_bl = QSlider(ORIENT_HORIZONTAL)
        self.slider_kbd_bl.setRange(0, 2)
        self.slider_kbd_bl.setTickInterval(1)
        self.slider_kbd_bl.setTickPosition(SLIDER_TICKS_BELOW)
        self.slider_kbd_bl.valueChanged.connect(
            lambda val: self._on_backlight_changed("kbd", val)
        )
        bl_grid.addWidget(self.slider_kbd_bl, 1, 1)
        self.lbl_kbd_bl = QLabel(tr("Hell"))
        self.lbl_kbd_bl.setMinimumWidth(48)
        bl_grid.addWidget(self.lbl_kbd_bl, 1, 2)
        layout.addWidget(bl_group)

        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _build_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_menu = QMenu()

        self.act_show_hide = QAction(tr("Fenster öffnen"), self)
        self.act_show_hide.triggered.connect(self._toggle_window_visibility)
        self.tray_menu.addAction(self.act_show_hide)

        self.tray_menu.addSeparator()

        self.act_status = QAction(self._status_text, self)
        self.act_status.setEnabled(False)
        self.tray_menu.addAction(self.act_status)

        self.tray_menu.addSeparator()

        # Profile switching submenu / radio actions
        self.tray_profile_group = QActionGroup(self)
        self.tray_profile_group.setExclusive(True)
        self.tray_profile_actions: Dict[str, QAction] = {}
        for prof in PROFILES:
            act = QAction(tr("Profil {prof}", prof=prof), self)
            act.setCheckable(True)
            act.triggered.connect(lambda checked, p=prof: self.select_profile(p))
            self.tray_profile_group.addAction(act)
            self.tray_profile_actions[prof] = act
            self.tray_menu.addAction(act)

        self.tray_menu.addSeparator()

        act_next_lcd = QAction(tr("G15 LCD: Nächste Ansicht"), self)
        act_next_lcd.triggered.connect(lambda: self._on_hardware_lcd_key("LCD1"))
        self.tray_menu.addAction(act_next_lcd)

        self.act_pause = QAction(tr("Listener pausieren"), self)
        self.act_pause.setCheckable(True)
        self.act_pause.toggled.connect(self._on_toggle_pause)
        self.tray_menu.addAction(self.act_pause)

        act_diag = QAction(tr("HID-Diagnose…"), self)
        act_diag.triggered.connect(self._open_diagnostics)
        self.tray_menu.addAction(act_diag)

        self.tray_menu.addSeparator()

        act_quit = QAction(tr("Beenden"), self)
        act_quit.triggered.connect(self.quit_application)
        self.tray_menu.addAction(act_quit)

        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self._refresh_icons()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

    def _refresh_icons(self) -> None:
        prof = self.cfg.active_profile
        paused = self.listener.is_paused
        icon = build_app_icon(profile=prof, connected=self._connected, paused=paused)
        self.setWindowIcon(icon)
        self.tray_icon.setIcon(icon)
        state = tr("Pausiert") if paused else (tr("Verbunden") if self._connected else tr("Getrennt"))
        self.tray_icon.setToolTip(
            tr("{app} v{ver} – Profil {prof} ({state})", app=__app_name__, ver=__version__, prof=prof, state=state)
        )

    def _active_g_keys(self) -> tuple[str, ...]:
        return g_keys_for_model(self.cfg.keyboard_model, self.listener.detected_pid)

    def _load_model_into_ui(self) -> None:
        model = self.cfg.keyboard_model
        for combo in (self.model_combo, self.settings_model_combo):
            combo.blockSignals(True)
            idx = combo.findData(model)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
            combo.blockSignals(False)
        self._apply_visible_g_keys()

    def _on_model_combo_changed(self) -> None:
        model = str(self.model_combo.currentData() or MODEL_AUTO)
        self.select_keyboard_model(model)

    def _on_settings_model_combo_changed(self) -> None:
        model = str(self.settings_model_combo.currentData() or MODEL_AUTO)
        self.select_keyboard_model(model)

    def select_keyboard_model(self, model: str) -> None:
        if model not in VALID_MODELS:
            return
        changed = self.cfg.keyboard_model != model
        self.cfg.keyboard_model = model
        self._load_model_into_ui()
        if changed:
            self._dirty = True
            self._autosave_timer.start()
            self.lcd_controller.request_redraw()
            self.feedback_lbl.setText(
                tr("Tastatur-Modell gespeichert: {name}", name=tr(str(MODEL_SPECS[model]["name"])))
            )

    def _on_language_combo_changed(self) -> None:
        lang = str(self.lang_combo.currentData() or LANG_AUTO)
        if self.cfg.settings.get("language", LANG_AUTO) == lang:
            return
        self.cfg.settings["language"] = lang
        set_language(lang)
        self._save_config()
        self._rebuild_ui_for_language()

    def _rebuild_ui_for_language(self) -> None:
        """Rebuild GUI & tray immediately in the newly selected language and redraw LCD."""
        cur_tab = self.tabs.currentIndex() if hasattr(self, "tabs") else 0
        was_paused = self.listener.is_paused
        if self._diag_dialog is not None:
            self._diag_dialog.close()
            self._diag_dialog = None
        if hasattr(self, "tray_icon"):
            self.tray_icon.hide()
            self.tray_icon.deleteLater()

        self._build_ui()
        self._build_tray()
        self._load_model_into_ui()
        self._load_active_profile_into_ui()
        self._load_settings_into_ui()
        self._load_lcd_settings_into_ui()
        self.act_pause.blockSignals(True)
        self.act_pause.setChecked(was_paused)
        self.act_pause.blockSignals(False)
        self._on_connection_status(self._connected, self._status_text)
        self._refresh_icons()
        if 0 <= cur_tab < self.tabs.count():
            self.tabs.setCurrentIndex(cur_tab)
        self.lcd_controller.request_redraw()
        self.feedback_lbl.setText(tr("Sprache umgestellt (Oberfläche & LCD-Display aktualisiert)."))

    def _set_key_bank_filter(self, bank_id: str) -> None:
        self._key_bank_filter = bank_id
        self._apply_visible_g_keys()

    def _apply_visible_g_keys(self) -> None:
        active_keys = self._active_g_keys()
        is_18 = len(active_keys) > 6
        self.bank_filter_widget.setVisible(is_18)
        self.tabs.setTabText(0, tr("G-Tasten (G1–G18)") if is_18 else tr("G-Tasten (G1–G6)"))

        if is_18:
            if self._key_bank_filter == "1-6":
                shown = set(ALL_G_KEYS[0:6])
            elif self._key_bank_filter == "7-12":
                shown = set(ALL_G_KEYS[6:12])
            elif self._key_bank_filter == "13-18":
                shown = set(ALL_G_KEYS[12:18])
            else:
                shown = set(ALL_G_KEYS)
        else:
            shown = set(active_keys)

        for g_key, card in self.key_cards.items():
            card.setVisible(g_key in shown)

        prof = self.cfg.active_profile
        key_range = "G1–G18" if is_18 else "G1–G6"
        self.profile_banner.setText(
            tr("Aktives Profil: <b>{prof}</b> – Belegung für die Makro-Tasten {kr}:", prof=prof, kr=key_range)
        )

    def _load_active_profile_into_ui(self) -> None:
        prof = self.cfg.active_profile
        for p, btn in self.profile_buttons.items():
            btn.setChecked(p == prof)
        for p, act in self.tray_profile_actions.items():
            act.setChecked(p == prof)

        for g_key, card in self.key_cards.items():
            card.set_binding(self.cfg.get_binding(prof, g_key))
        if hasattr(self, "act_export_single"):
            self.act_export_single.setText(tr("Aktuelles Profil ({prof}) exportieren…", prof=prof))
        self._apply_visible_g_keys()

    def _load_settings_into_ui(self) -> None:
        s = self.cfg.settings
        widgets = (
            self.lang_combo,
            self.chk_hw_m_keys,
            self.chk_sync_leds,
            self.chk_unbind_fkeys,
            self.chk_restore_clip,
            self.spin_paste_delay,
            self.chk_minimize_tray,
            self.chk_notifications,
            self.chk_block_locked,
            self.chk_autostart,
        )
        for w in widgets:
            w.blockSignals(True)
        try:
            lang_idx = self.lang_combo.findData(str(s.get("language", LANG_AUTO)))
            self.lang_combo.setCurrentIndex(lang_idx if lang_idx >= 0 else 0)
            self.chk_hw_m_keys.setChecked(bool(s.get("hardware_m_keys_enabled", True)))
            self.chk_sync_leds.setChecked(bool(s.get("sync_m_leds", True)))
            self.chk_unbind_fkeys.setChecked(bool(s.get("unbind_default_f_keys", True)))
            self.chk_restore_clip.setChecked(bool(s.get("restore_clipboard", True)))
            self.spin_paste_delay.setValue(int(s.get("paste_delay_ms", 60)))
            self.chk_minimize_tray.setChecked(
                bool(s.get("minimize_to_tray_on_close", True))
            )
            self.chk_notifications.setChecked(bool(s.get("show_notifications", False)))
            self.chk_block_locked.setChecked(bool(s.get("block_on_lock_screen", True)))
            self.chk_autostart.setChecked(self._autostart_file_path().is_file())
        finally:
            for w in widgets:
                w.blockSignals(False)

    def _load_lcd_settings_into_ui(self) -> None:
        lcd = self.cfg.lcd
        pages = lcd.get("pages", {})
        sw = lcd.get("system_widgets", {})

        all_widgets = [
            self.chk_lcd_enabled,
            self.chk_lcd_invert,
            self.chk_lcd_vol_overlay,
            self.spin_vol_sec,
            self.chk_lcd_gkey_overlay,
            self.chk_page_system,
            self.chk_page_profile,
            self.chk_page_clock,
            self.chk_page_stopwatch,
            self.chk_page_media,
            self.net_iface_combo,
            self.slider_lcd_bl,
            self.slider_kbd_bl,
            *self.lcd_widget_checks.values(),
        ]
        for w in all_widgets:
            w.blockSignals(True)
        try:
            self.chk_lcd_enabled.setChecked(bool(lcd.get("enabled", True)))
            self.chk_lcd_invert.setChecked(bool(lcd.get("invert", False)))
            self.chk_lcd_vol_overlay.setChecked(bool(lcd.get("volume_overlay", True)))
            self.spin_vol_sec.setValue(float(lcd.get("volume_overlay_sec", 2.0)))
            self.chk_lcd_gkey_overlay.setChecked(bool(lcd.get("gkey_overlay", True)))

            self.chk_page_system.setChecked(bool(pages.get(LCD_PAGE_SYSTEM, True)))
            self.chk_page_profile.setChecked(bool(pages.get(LCD_PAGE_PROFILE, True)))
            self.chk_page_clock.setChecked(bool(pages.get(LCD_PAGE_CLOCK, True)))
            self.chk_page_stopwatch.setChecked(bool(pages.get(LCD_PAGE_STOPWATCH, True)))
            self.chk_page_media.setChecked(bool(pages.get(LCD_PAGE_MEDIA, True)))

            for key, chk in self.lcd_widget_checks.items():
                chk.setChecked(bool(sw.get(key, True)))

            self._populate_network_interfaces(str(lcd.get("network_interface", "auto")))
            self._update_sensor_status_label()

            bl_names = {0: "Aus", 1: "Mittel", 2: "Hell"}
            lcd_bl = get_g15_backlight("lcd")
            if lcd_bl is not None:
                cur, mx = lcd_bl
                lvl = 0 if cur <= 0 else (2 if cur >= mx else 1)
                self.slider_lcd_bl.setValue(lvl)
                self.lbl_lcd_bl.setText(bl_names.get(lvl, str(lvl)))
            kbd_bl = get_g15_backlight("kbd")
            if kbd_bl is not None:
                cur, mx = kbd_bl
                lvl = 0 if cur <= 0 else (2 if cur >= mx else 1)
                self.slider_kbd_bl.setValue(lvl)
                self.lbl_kbd_bl.setText(bl_names.get(lvl, str(lvl)))
        finally:
            for w in all_widgets:
                w.blockSignals(False)

    def _on_lcd_settings_changed(self) -> None:
        lcd = self.cfg.lcd
        lcd["enabled"] = self.chk_lcd_enabled.isChecked()
        lcd["invert"] = self.chk_lcd_invert.isChecked()
        lcd["volume_overlay"] = self.chk_lcd_vol_overlay.isChecked()
        lcd["volume_overlay_sec"] = round(self.spin_vol_sec.value(), 1)
        lcd["gkey_overlay"] = self.chk_lcd_gkey_overlay.isChecked()

        lcd["pages"][LCD_PAGE_SYSTEM] = self.chk_page_system.isChecked()
        lcd["pages"][LCD_PAGE_PROFILE] = self.chk_page_profile.isChecked()
        lcd["pages"][LCD_PAGE_CLOCK] = self.chk_page_clock.isChecked()
        lcd["pages"][LCD_PAGE_STOPWATCH] = self.chk_page_stopwatch.isChecked()
        lcd["pages"][LCD_PAGE_MEDIA] = self.chk_page_media.isChecked()

        for key, chk in self.lcd_widget_checks.items():
            lcd["system_widgets"][key] = chk.isChecked()

        lcd["network_interface"] = str(self.net_iface_combo.currentData() or "auto")

        self._dirty = True
        self._autosave_timer.start()
        self.lcd_controller.request_redraw()

    def _populate_network_interfaces(self, selected: str = "auto") -> None:
        self.net_iface_combo.blockSignals(True)
        try:
            self.net_iface_combo.clear()
            self.net_iface_combo.addItem(tr("Alle aktiven (Automatisch)"), "auto")
            ifaces = list_network_interfaces()
            for iface in ifaces:
                self.net_iface_combo.addItem(iface, iface)
            if selected and selected != "auto" and selected not in ifaces:
                self.net_iface_combo.addItem(tr("{iface} (nicht aktiv)", iface=selected), selected)
            idx = self.net_iface_combo.findData(selected)
            self.net_iface_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self.net_iface_combo.blockSignals(False)

    def _update_sensor_status_label(self) -> None:
        sample = SystemStatsCollector().sample()
        cpu_txt = f"{int(round(sample.cpu_temp_c))}°C" if sample.cpu_temp_c is not None else tr("kein Sensor")
        gpu_txt = f"{int(round(sample.gpu_temp_c))}°C" if sample.gpu_temp_c is not None else tr("kein Sensor")
        extra = ""
        if sample.gpu_temp_c is None and sample.cpu_temp_c is None:
            extra = tr(" (Keine Hardware-Temperatursensoren unter /sys/class/hwmon oder nvidia-smi gefunden.)")
        self.sensor_status_lbl.setText(
            tr("Erkannte Sensoren: CPU-Temp: {cpu} | GPU-Temp: {gpu}{extra}", cpu=cpu_txt, gpu=gpu_txt, extra=extra)
        )

    def _refresh_net_and_sensors(self) -> None:
        cur = str(self.cfg.lcd.get("network_interface", "auto"))
        self._populate_network_interfaces(cur)
        self._update_sensor_status_label()
        self.lcd_controller.request_redraw()

    def _on_backlight_changed(self, kind: str, level: int) -> None:
        bl_names = {0: tr("Aus"), 1: tr("Mittel"), 2: tr("Hell")}
        label = bl_names.get(level, str(level))
        if kind == "lcd":
            self.lbl_lcd_bl.setText(label)
        else:
            self.lbl_kbd_bl.setText(label)
        ok = set_g15_backlight(kind, level)
        if not ok:
            self.feedback_lbl.setText(
                tr("Helligkeit konnte nicht gesetzt werden (udev-Regel via ./install.sh aktualisieren).")
            )

    def _on_lcd_toggle_invert(self) -> None:
        self.chk_lcd_invert.setChecked(not self.chk_lcd_invert.isChecked())

    def _on_lcd_backlight_synced(self, level: int) -> None:
        bl_names = {0: tr("Aus"), 1: tr("Mittel"), 2: tr("Hell")}
        self.slider_lcd_bl.blockSignals(True)
        self.slider_lcd_bl.setValue(level)
        self.slider_lcd_bl.blockSignals(False)
        self.lbl_lcd_bl.setText(bl_names.get(level, str(level)))

    def _poll_user_session_switch(self) -> None:
        """When switching back to this user on a multi-user PC, re-apply this user's profile & LCD."""
        active = is_current_user_session_active()
        if active and not self._was_user_active:
            if self.cfg.settings.get("sync_m_leds", True):
                self.listener.sync_profile_led(self.cfg.active_profile)
            self.lcd_controller.request_redraw()
        self._was_user_active = active

    def _on_hardware_lcd_key(self, btn_name: str) -> None:
        if not is_current_user_session_active():
            return
        note = self.lcd_controller.handle_lcd_button(btn_name)
        if note:
            self.feedback_lbl.setText(note)

    def _on_lcd_preview_updated(self, rgb_bytes: bytes, title: str) -> None:
        img = QImage(rgb_bytes, LCD_WIDTH, LCD_HEIGHT, LCD_WIDTH * 3, IMAGE_FORMAT_RGB888)
        pix = QPixmap.fromImage(img.copy()).scaled(
            LCD_WIDTH * 2,
            LCD_HEIGHT * 2,
            ASPECT_IGNORE,
            TRANSFORM_FAST,
        )
        self.lcd_preview_lbl.setPixmap(pix)
        self.lcd_page_lbl.setText(tr("Aktuelle Ansicht: <b>{title}</b>", title=title))
        labels = self.lcd_controller.current_softkey_labels()
        for btn, lbl in zip(self.lcd_softkey_buttons, labels):
            btn.setText(lbl)

    def _on_card_changed(self, g_key: str) -> None:
        prof = self.cfg.active_profile
        self.cfg.set_binding(prof, g_key, self.key_cards[g_key].get_binding())
        self._dirty = True
        self.feedback_lbl.setText(tr("Änderungen werden gespeichert…"))
        self._autosave_timer.start()
        self.lcd_controller.request_redraw()

    def _on_settings_changed(self) -> None:
        s = self.cfg.settings
        s["hardware_m_keys_enabled"] = self.chk_hw_m_keys.isChecked()
        s["sync_m_leds"] = self.chk_sync_leds.isChecked()
        s["unbind_default_f_keys"] = self.chk_unbind_fkeys.isChecked()
        s["restore_clipboard"] = self.chk_restore_clip.isChecked()
        s["paste_delay_ms"] = self.spin_paste_delay.value()
        s["minimize_to_tray_on_close"] = self.chk_minimize_tray.isChecked()
        s["show_notifications"] = self.chk_notifications.isChecked()
        s["block_on_lock_screen"] = self.chk_block_locked.isChecked()
        self._dirty = True
        self._autosave_timer.start()

    def _start_led_test(self) -> None:
        """Light up all addressable keyboard LEDs (M1, M2, M3, MR + backlights) for 5 seconds."""
        if self._led_test_remaining_s > 0:
            return
        ok, ok_leds, failed_leds, snapshot = self.listener.start_led_test()
        if not ok:
            detail = (
                tr("Keine Schreibrechte für: {leds} (udev-Regel prüfen).", leds=", ".join(failed_leds))
                if failed_leds
                else tr("Keine G105/G15/G510-LEDs gefunden oder Tastatur nicht verbunden.")
            )
            self.lbl_led_test_status.setText(tr("Fehlgeschlagen: {detail}", detail=detail))
            self.feedback_lbl.setText(tr("LED-Test fehlgeschlagen: {detail}", detail=detail))
            return

        self._led_test_snapshot = snapshot
        self._led_test_remaining_s = 5
        self.btn_led_test.setEnabled(False)
        self.btn_led_test.setText(tr("LED-Test läuft… ({sec} s)", sec=5))
        warn = (
            tr(" | Ohne Rechte: {leds}", leds=", ".join(failed_leds))
            if failed_leds
            else ""
        )
        status_msg = tr("Aktiv: {leds}{warn}", leds=", ".join(ok_leds), warn=warn)
        self.lbl_led_test_status.setText(status_msg)
        self.feedback_lbl.setText(tr("LED-Test gestartet (5 s) – {msg}", msg=status_msg))
        self._led_test_timer.start()

    def _on_led_test_tick(self) -> None:
        self._led_test_remaining_s -= 1
        if self._led_test_remaining_s > 0:
            self.btn_led_test.setText(tr("LED-Test läuft… ({sec} s)", sec=self._led_test_remaining_s))
            return

        self._led_test_timer.stop()
        self._led_test_remaining_s = 0
        self.listener.finish_led_test(self._led_test_snapshot, self.cfg.active_profile)
        self._led_test_snapshot = {}
        self.btn_led_test.setEnabled(True)
        self.btn_led_test.setText(tr("LED-Test starten (5 Sek. alle LEDs an)"))
        self.lbl_led_test_status.setText(
            tr("LED-Test beendet – aktives Profil ({prof}) wiederhergestellt.", prof=self.cfg.active_profile)
        )
        self.feedback_lbl.setText(
            tr("LED-Test beendet – Profil-LED {prof} wieder aktiv.", prof=self.cfg.active_profile)
        )

    @staticmethod
    def _autostart_file_path() -> Path:
        return Path.home() / ".config" / "autostart" / "g105-manager.desktop"

    def _on_autostart_toggled(self) -> None:
        desktop_path = self._autostart_file_path()
        if self.chk_autostart.isChecked():
            exec_bin = shutil.which("g105-manager") or str(Path(sys.argv[0]).resolve())
            icon_name = (
                "g105-manager"
                if Path("/usr/share/icons/hicolor/scalable/apps/g105-manager.svg").is_file()
                else str(
                    Path.home()
                    / ".local"
                    / "share"
                    / "icons"
                    / "hicolor"
                    / "scalable"
                    / "apps"
                    / "g105-manager.svg"
                )
            )
            try:
                desktop_path.parent.mkdir(parents=True, exist_ok=True)
                desktop_path.write_text(
                    "[Desktop Entry]\n"
                    "Type=Application\n"
                    "Name=Logitech G105 / G15 / G510 Manager\n"
                    "Comment=Hintergrund-Listener für Logitech G105, G15 & G510\n"
                    f"Exec={exec_bin} --minimized\n"
                    f"Icon={icon_name}\n"
                    "Terminal=false\n"
                    "X-GNOME-Autostart-enabled=true\n"
                    "X-GNOME-Autostart-Delay=2\n",
                    encoding="utf-8",
                )
                self.feedback_lbl.setText(tr("Autostart aktiviert: {path}", path=desktop_path))
            except OSError as exc:
                self.feedback_lbl.setText(tr("Autostart-Fehler: {exc}", exc=exc))
        else:
            try:
                if desktop_path.exists():
                    desktop_path.unlink()
                self.feedback_lbl.setText(tr("Autostart deaktiviert."))
            except OSError as exc:
                self.feedback_lbl.setText(tr("Autostart-Fehler: {exc}", exc=exc))

    def _save_config(self) -> None:
        try:
            saved_path = self.cfg.save()
            self._dirty = False
            self.feedback_lbl.setText(tr("Gespeichert: {path}", path=saved_path))
        except OSError as exc:
            self.feedback_lbl.setText(tr("Fehler beim Speichern: {exc}", exc=exc))

    def _save_config_explicit(self) -> None:
        self._autosave_timer.stop()
        self._save_config()

    def _export_single_profile_dialog(self) -> None:
        if self._dirty:
            self._save_config()
        prof = self.cfg.active_profile
        default_name = str(
            Path.home() / f"logitech-profil-{prof}-{time.strftime('%Y-%m-%d')}.json"
        )
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Profil {prof} exportieren", prof=prof),
            default_name,
            tr("JSON-Dateien (*.json);;Alle Dateien (*)"),
        )
        if not file_path:
            return
        if not file_path.lower().endswith(".json"):
            file_path += ".json"
        try:
            saved = self.cfg.export_single_profile(prof, Path(file_path))
            self.feedback_lbl.setText(tr("Profil {prof} exportiert: {path}", prof=prof, path=saved))
            QMessageBox.information(
                self,
                tr("Export erfolgreich"),
                tr("Profil <b>{prof}</b> wurde erfolgreich gespeichert unter:\n{path}", prof=prof, path=saved),
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("Export fehlgeschlagen"),
                tr("Datei konnte nicht geschrieben werden:\n{exc}", exc=exc),
            )

    def _export_full_backup_dialog(self) -> None:
        if self._dirty:
            self._save_config()
        default_name = str(
            Path.home() / f"logitech-g-manager-backup-{time.strftime('%Y-%m-%d')}.json"
        )
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Komplettes Backup exportieren (alle Profile & Einstellungen)"),
            default_name,
            tr("JSON-Dateien (*.json);;Alle Dateien (*)"),
        )
        if not file_path:
            return
        if not file_path.lower().endswith(".json"):
            file_path += ".json"
        try:
            saved = self.cfg.export_full_backup(Path(file_path))
            self.feedback_lbl.setText(tr("Komplettes Backup exportiert: {path}", path=saved))
            QMessageBox.information(
                self,
                tr("Backup erfolgreich"),
                tr("Alle Profile (M1–M3), LCD- und Systemeinstellungen wurden gespeichert unter:\n{path}", path=saved),
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("Export fehlgeschlagen"),
                tr("Datei konnte nicht geschrieben werden:\n{exc}", exc=exc),
            )

    def _import_config_dialog(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Profil oder Backup importieren"),
            str(Path.home()),
            tr("JSON-Dateien (*.json);;Alle Dateien (*)"),
        )
        if not file_path:
            return
        src = Path(file_path)
        try:
            info = self.cfg.inspect_import_file(src)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                tr("Import nicht möglich"),
                tr("Die Datei konnte nicht gelesen werden:\n{exc}", exc=exc),
            )
            return

        commands = info.get("commands", [])
        cmd_block = ""
        if commands:
            preview_lines = [
                f"• <b>{html.escape(p)}/{html.escape(k)}</b>: <code>{html.escape(c)}</code>"
                for p, k, c in commands[:12]
            ]
            if len(commands) > 12:
                preview_lines.append(
                    tr("• … und {n} weitere Befehle", n=len(commands) - 12)
                )
            cmd_block = (
                tr("<br><br><b>Enthaltene Programm-Befehle (bitte prüfen!):</b><br>")
                + "<br>".join(preview_lines)
            )

        if info["kind"] == "single_profile":
            src_prof = html.escape(info["source_profile"] or "Export")
            target_prof = self.cfg.active_profile
            prompt = (
                tr(
                    "Einzelprofil (<b>{src}</b>, {count} belegte Tasten) erkannt.<br><br>"
                    "Soll es in das aktuell gewählte Profil <b>{target}</b> geladen werden?<br>"
                    "(Die bestehenden Tasten in {target} werden dabei ersetzt; andere Profile bleiben unverändert.)",
                    src=src_prof,
                    count=info["configured_keys"],
                    target=target_prof,
                )
                + cmd_block
            )
        else:
            prompt = (
                tr(
                    "Komplettes Backup ({count} belegte Tasten in M1–M3) erkannt.<br><br>"
                    "Sollen alle Profile (M1–M3), Tastatur-Modell, LCD- und Systemeinstellungen "
                    "aus diesem Backup übernommen werden?",
                    count=info["configured_keys"],
                )
                + cmd_block
            )

        answer = QMessageBox.question(
            self,
            tr("Import bestätigen"),
            prompt,
            MSG_YES | MSG_NO,
            MSG_YES,
        )
        if answer != MSG_YES:
            return

        try:
            _, summary = self.cfg.import_from_file(src, target_profile=self.cfg.active_profile)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self,
                tr("Import fehlgeschlagen"),
                tr("Fehler beim Importieren:\n{exc}", exc=exc),
            )
            return

        self._dirty = False
        self._load_model_into_ui()
        self._load_active_profile_into_ui()
        self._load_settings_into_ui()
        self._load_lcd_settings_into_ui()
        self._refresh_icons()
        if self.cfg.settings.get("sync_m_leds", True):
            self.listener.sync_profile_led(self.cfg.active_profile)
        self.lcd_controller.request_redraw()
        self.feedback_lbl.setText(summary)
        QMessageBox.information(self, tr("Import erfolgreich"), summary)

    def select_profile(self, profile: str, from_hardware: bool = False) -> None:
        if profile not in PROFILES:
            return
        if self._dirty:
            self._save_config()

        changed = self.cfg.active_profile != profile
        self.cfg.active_profile = profile
        self._load_active_profile_into_ui()
        self._refresh_icons()

        if self.cfg.settings.get("sync_m_leds", True):
            mr_solid = self.mr_controller.state == MR_STATE_ARMED
            self.listener.sync_profile_led(profile, mr_on=mr_solid)

        self.lcd_controller.request_redraw()

        if changed:
            self._save_config()
            if from_hardware and self.cfg.settings.get("show_notifications", True):
                self._notify(tr("Profil gewechselt"), tr("Aktives Profil: {prof}", prof=profile))

    def _on_hardware_m_key(self, m_key: str) -> None:
        if not is_current_user_session_active():
            return
        if self.cfg.settings.get("block_on_lock_screen", True) and is_screen_locked():
            return
        if not self.cfg.settings.get("hardware_m_keys_enabled", True):
            return
        if m_key in PROFILES:
            self.select_profile(m_key, from_hardware=True)

    def _on_hardware_mr_key(self) -> None:
        if not is_current_user_session_active():
            return
        if self.cfg.settings.get("block_on_lock_screen", True) and is_screen_locked():
            return
        self.mr_controller.handle_mr_pressed()

    def _on_mr_state_changed(self, state: str, g_key: str, message: str) -> None:
        self.feedback_lbl.setText(message)
        is_error = "70-logitech-g105.rules" in message
        if is_error:
            self._notify(tr("MR-Makro-Aufnahme nicht möglich"), message, is_error=True)
            self.lcd_controller.trigger_gkey_overlay(
                tr("MAKRO-AUFNAHME FEHLER"), tr("Keine Leserechte auf Tastatur!")
            )
        prof = self.cfg.active_profile
        ctrl = self.mr_controller
        if state == MR_STATE_ARMED:
            self.lcd_controller.set_mr_overlay(
                "armed", profile=prof, saved_key=ctrl.saved_key
            )
        elif state == MR_STATE_RECORDING:
            self.lcd_controller.set_mr_overlay(
                "recording",
                profile=prof,
                g_key=g_key,
                live_keys=ctrl.live_keys,
                key_count=ctrl.key_count,
            )
        else:
            self.lcd_controller.set_mr_overlay(None)

    def _on_mr_macro_saved(self, g_key: str, events: object) -> None:
        prof = self.cfg.active_profile
        existing = self.cfg.get_binding(prof, g_key)
        if existing.get("type") != ACTION_MACRO or not existing.get("macro_events"):
            existing["macro_use_delays"] = True
        existing["type"] = ACTION_MACRO
        existing["macro_events"] = list(events) if isinstance(events, list) else []
        self.cfg.set_binding(prof, g_key, existing)
        self._save_config()
        if g_key in self.key_cards:
            self.key_cards[g_key].set_binding(self.cfg.get_binding(prof, g_key))
        self.lcd_controller.request_redraw()

    def _on_hardware_g_key(self, g_key: str) -> None:
        if not is_current_user_session_active():
            logger.info("Ignoriere %s, da ein anderer Benutzer aktiv ist.", g_key)
            return
        if self.cfg.settings.get("block_on_lock_screen", True) and is_screen_locked():
            logger.info("Ignoriere %s, da der Bildschirm gesperrt ist.", g_key)
            return
        if self.mr_controller.handle_g_key_in_mr_mode(g_key):
            return
        prof = self.cfg.active_profile
        binding = self.cfg.get_binding(prof, g_key)
        settings = dict(self.cfg.settings)
        btype = binding.get("type")
        if btype == ACTION_MACRO:
            fallback = format_macro_summary(binding.get("macro_events", []), max_steps=3)
        elif btype == ACTION_TEXT:
            fallback = tr("Text eingefügt")
        else:
            fallback = tr("Nicht belegt")
        detail = binding.get("label") or binding.get("command") or fallback
        self.lcd_controller.trigger_gkey_overlay(tr("PROFIL {prof} · {key}", prof=prof, key=g_key), str(detail))
        self._run_binding_async(f"{prof}/{g_key}", binding, settings, delay_s=0.0)

    def _on_test_key(self, g_key: str) -> None:
        prof = self.cfg.active_profile
        binding = self.key_cards[g_key].get_binding()
        settings = dict(self.cfg.settings)
        delay_s = (
            2.0
            if binding.get("type") in (ACTION_TEXT, ACTION_MACRO)
            else 0.0
        )
        if delay_s > 0:
            self.feedback_lbl.setText(
                tr("Test {prof}/{key}: Wechsle jetzt ins Zielfenster – Ausführung in 2 Sekunden…", prof=prof, key=g_key)
            )
        self._run_binding_async(f"Test {prof}/{g_key}", binding, settings, delay_s=delay_s)

    def _run_binding_async(
        self,
        label: str,
        binding: Dict[str, object],
        settings: Dict[str, object],
        delay_s: float = 0.0,
    ) -> None:
        def worker() -> None:
            if delay_s > 0:
                time.sleep(delay_s)
            ok, msg = self.executor.execute(binding, settings)
            self.bridge.action_feedback.emit(ok, f"[{label}] {msg}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_action_feedback(self, ok: bool, message: str) -> None:
        self.feedback_lbl.setText(message)
        if not ok and self.cfg.settings.get("show_notifications", True):
            self._notify("Aktion fehlgeschlagen", message, is_error=True)

    def _on_connection_status(self, connected: bool, message: str) -> None:
        self._connected = connected
        self._status_text = message
        color = "#16A34A" if connected else "#D97706"
        self.status_lbl.setText(f"<span style='color:{color}; font-weight:600;'>●</span> {message}")
        self.act_status.setText(message)
        if self.cfg.keyboard_model == MODEL_AUTO:
            self._apply_visible_g_keys()
        self._refresh_icons()

    def _on_raw_packet(self, packet: bytes) -> None:
        if self._diag_dialog is not None and self._diag_dialog.isVisible():
            self._diag_dialog.append_packet(packet)

    def _on_toggle_pause(self, paused: bool) -> None:
        self.listener.set_paused(paused)
        self._refresh_icons()
        state = tr("pausiert") if paused else tr("aktiv")
        self.feedback_lbl.setText(tr("G-Tasten-Listener ist jetzt {state}.", state=state))

    def _open_diagnostics(self) -> None:
        if self._diag_dialog is None:
            self._diag_dialog = HidDiagnosticsDialog(self)
        self._diag_dialog.refresh_interfaces()
        self._diag_dialog.show()
        self._diag_dialog.raise_()
        self._diag_dialog.activateWindow()

    def _toggle_window_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_and_raise()

    def show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.act_show_hide.setText(tr("Fenster verstecken"))

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self.act_show_hide.setText(tr("Fenster öffnen"))
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # type: ignore[override]
        self.act_show_hide.setText(tr("Fenster verstecken"))
        super().showEvent(event)

    def _on_tray_activated(self, reason) -> None:
        if reason in (TRAY_TRIGGER, TRAY_DOUBLE_CLICK):
            self._toggle_window_visibility()

    def _notify(self, title: str, message: str, is_error: bool = False) -> None:
        if is_screen_locked():
            return
        if QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages():
            icon = TRAY_ICON_WARNING if is_error else TRAY_ICON_INFO
            self.tray_icon.showMessage(title, message, icon, 2500)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._dirty:
            self._save_config()

        if (
            not self._is_quitting
            and self.cfg.settings.get("minimize_to_tray_on_close", True)
            and QSystemTrayIcon.isSystemTrayAvailable()
        ):
            event.ignore()
            self.hide()
            return

        self._shutdown()
        event.accept()

    def quit_application(self) -> None:
        self._is_quitting = True
        if self._dirty:
            self._save_config()
        self._shutdown()
        QApplication.quit()

    def _shutdown(self) -> None:
        self._autosave_timer.stop()
        if hasattr(self, "mr_controller"):
            self.mr_controller.shutdown()
        if self._led_test_remaining_s > 0:
            self._led_test_timer.stop()
            self._led_test_remaining_s = 0
            self.listener.finish_led_test(self._led_test_snapshot, self.cfg.active_profile)
            self._led_test_snapshot = {}
        if hasattr(self, "_session_timer"):
            self._session_timer.stop()
        self.listener.stop()
        self.lcd_controller.stop()
        self.executor.close()
        self.tray_icon.hide()
