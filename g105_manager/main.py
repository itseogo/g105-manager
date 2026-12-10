"""CLI & GUI entry point for Logitech G105 Manager."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path

from . import (
    PID_G105,
    PID_G15_V2_GKEYS,
    PID_G15_V2_KBD,
    VENDOR_ID,
    __app_name__,
    __version__,
)
from .config import ConfigManager
from .hid_device import (
    G105HidConnection,
    G105ReportParser,
    discover_g105_interfaces,
    has_g15_keyboard_without_gkeys,
    parse_evdev_event_full,
)
from .macro_recorder import list_standard_keyboard_evdevs_status

def single_instance_key() -> str:
    """Return a per-user QLocalServer key so multiple Linux users stay isolated."""
    return f"g105-manager-uid-{os.getuid()}"


def run_probe() -> int:
    """Print detected Logitech G105 (c248), G15 (c227/c226/c222), and G510 (c22d/c22e) interfaces."""
    print(
        f"Logitech G105 / G15 / G510 Diagnose "
        f"(G105={VENDOR_ID:04x}:{PID_G105:04x}, G15={VENDOR_ID:04x}:{PID_G15_V2_GKEYS:04x}, G510=046d:c22d/c22e)"
    )
    print("-" * 78)
    interfaces = discover_g105_interfaces(include_companion_kbd=True)
    if not interfaces:
        print("Status: Keine Logitech G105 oder G15 aktuell gefunden.")
        print("Prüfe per `lsusb | grep -i 046d`, ob die Tastatur verbunden ist.")
        return 1

    has_gkey_target = False
    for idx, iface in enumerate(interfaces, start=1):
        if iface.is_gkey_interface:
            has_gkey_target = True
            role = f"G1–G6 & M1–M3 (Ziel-Interface, {iface.source})"
        elif iface.product_id == PID_G15_V2_KBD:
            role = "G15 Standard-Tastatur/Medien (keine G-Tasten)"
        else:
            role = "Standard-Tastatur"

        perm = (
            "R/W OK"
            if (iface.readable and iface.writable)
            else ("Lesen OK" if iface.readable else "KEIN ZUGRIFF (udev-Regel prüfen)")
        )
        up = f"0x{iface.usage_page:04x}" if iface.usage_page is not None else "n/a"
        print(
            f"[{idx}] {iface.dev_path} | {VENDOR_ID:04x}:{iface.product_id:04x} | "
            f"IF {iface.interface_number} | UP {up} | {role} | {perm}"
        )

    if has_g15_keyboard_without_gkeys():
        print()
        print("HINWEIS zur Logitech G15 Refresh:")
        print(
            "  Es wurde nur 046d:c226 (Standard-Tastatur) gefunden, aber NICHT 046d:c227"
        )
        print(
            "  (G15 Gamepanel LCD). Auf der G15 Refresh senden G1–G6 und M1–M3 über 046d:c227!"
        )
        print(
            "  Bitte per `lsusb` prüfen, ob das zweite USB-Gerät 046d:c227 erkannt wird."
        )
        return 1

    print("-" * 78)
    print("MR-Live-Makro-Aufnahme (Standard-Tastatur /dev/input/event*):")
    for dev_path, dev_name, readable in list_standard_keyboard_evdevs_status():
        st = "Lesen OK (MR bereit)" if readable else "KEIN ZUGRIFF (70-logitech-g105.rules prüfen)"
        print(f"  {dev_path} | {dev_name} | {st}")

    return 0 if has_gkey_target else 1


def run_debug_hid() -> int:
    """Listen on the terminal and print raw packets & decoded G/M keys."""
    conn = G105HidConnection()
    try:
        info = conn.open()
    except Exception as exc:
        print(f"Fehler beim Öffnen der Tastatur: {exc}", file=sys.stderr)
        return 1

    parser = G105ReportParser(product_id=info.product_id)
    print(
        f"Verbunden mit {conn.device_label}. "
        "Drücke G1–G6 oder M1–M3 (Beenden mit Strg+C)…"
    )
    try:
        while True:
            pkt = conn.read(timeout_ms=100)
            if not pkt:
                continue
            hex_str = " ".join(f"{b:02x}" for b in pkt)
            if conn.mode == "evdev":
                g_keys, m_keys, lcd_keys = parse_evdev_event_full(pkt)
            else:
                g_keys, m_keys = parser.feed(pkt)
                lcd_keys = []
            decoded = []
            if g_keys:
                decoded.append("G=" + ",".join(g_keys))
            if m_keys:
                decoded.append("M=" + ",".join(m_keys))
            if lcd_keys:
                decoded.append("LCD=" + ",".join(lcd_keys))
            suffix = f"  -> {' '.join(decoded)}" if decoded else ""
            if conn.mode != "evdev" or decoded:
                print(f"[{time.strftime('%H:%M:%S')}] {hex_str}{suffix}", flush=True)
    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        conn.close()
    return 0


def run_gui(
    minimized: bool = False,
    config_path: Path | None = None,
    restart: bool = False,
) -> int:
    """Start the PyQt6/PyQt5 GUI + System Tray + background HID listener."""
    from .gui import G105MainWindow
    from .qt_compat import (
        SOCKET_USER_ACCESS,
        QApplication,
        QLocalServer,
        QLocalSocket,
        QTimer,
    )

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("g105-manager")
    app.setQuitOnLastWindowClosed(False)

    # Per-user single-instance check (multi-user safe)
    socket_key = single_instance_key()
    socket = QLocalSocket()
    socket.connectToServer(socket_key)
    if socket.waitForConnected(250):
        if restart:
            socket.write(b"QUIT")
            socket.flush()
            socket.waitForBytesWritten(250)
            socket.disconnectFromServer()
            for _ in range(15):
                time.sleep(0.1)
                probe_sock = QLocalSocket()
                probe_sock.connectToServer(socket_key)
                if not probe_sock.waitForConnected(100):
                    break
                probe_sock.disconnectFromServer()
        else:
            socket.write(b"SHOW")
            socket.flush()
            socket.waitForBytesWritten(250)
            socket.disconnectFromServer()
            print("Logitech G105 Manager läuft bereits – bestehendes Fenster wird geöffnet.")
            return 0

    QLocalServer.removeServer(socket_key)
    server = QLocalServer()
    server.setSocketOptions(SOCKET_USER_ACCESS)
    server.listen(socket_key)

    cfg = ConfigManager(path=config_path)
    from .i18n import set_language

    set_language(str(cfg.settings.get("language", "auto")))
    window = G105MainWindow(cfg)

    def _on_second_instance() -> None:
        conn = server.nextPendingConnection()
        cmd = b"SHOW"
        if conn is not None:
            conn.waitForReadyRead(200)
            cmd = bytes(conn.readAll()).strip() or b"SHOW"
            conn.close()
        if cmd == b"QUIT":
            window.quit_application()
        else:
            window.show_and_raise()

    server.newConnection.connect(_on_second_instance)

    # Allow clean Ctrl+C exit in terminal
    signal.signal(signal.SIGINT, lambda *_: window.quit_application())
    sig_timer = QTimer()
    sig_timer.start(250)
    sig_timer.timeout.connect(lambda: None)

    if not minimized:
        window.show()

    exit_code = app.exec()
    server.close()
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="g105-manager",
        description="Logitech G105 (046d:c248) Makro- & Profil-Manager für Zorin OS / Linux",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Direkt minimiert im System-Tray starten (für Autostart)",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Laufende Hintergrund-Instanz sauber beenden und neu starten (z. B. nach Update)",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Erkannte Logitech-G105-hidraw-Interfaces im Terminal anzeigen und beenden",
    )
    parser.add_argument(
        "--debug-hid",
        action="store_true",
        help="Eingehende HID-Rohdaten (G1–G6 / M1–M3) live im Terminal ausgeben",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Alternativer Pfad zur config.json (Standard: ~/.config/g105-manager/config.json)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Ausführliche Debug-Logs ausgeben"
    )

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.probe:
        return run_probe()
    if args.debug_hid:
        return run_debug_hid()
    return run_gui(
        minimized=args.minimized,
        config_path=args.config,
        restart=args.restart,
    )


if __name__ == "__main__":
    raise SystemExit(main())
