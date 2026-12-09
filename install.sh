#!/usr/bin/env bash
# Installationsskript für Logitech G105 Manager auf Zorin OS (Ubuntu-Basis)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UDEV_SRC="${SCRIPT_DIR}/udev/70-logitech-g105.rules"
UDEV_DEST="/etc/udev/rules.d/70-logitech-g105.rules"
APP_EXEC="${SCRIPT_DIR}/g105-manager.py"
APP_ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"
APP_ICON_PATH="${APP_ICON_DIR}/g105-manager.svg"
DESKTOP_DIR="${HOME}/.local/share/applications"
DESKTOP_FILE="${DESKTOP_DIR}/g105-manager.desktop"
AUTOSTART_DIR="${HOME}/.config/autostart"
AUTOSTART_FILE="${AUTOSTART_DIR}/g105-manager.desktop"

AUTOSTART_MODE="ask"
for arg in "$@"; do
    case "$arg" in
        --autostart)
            AUTOSTART_MODE="yes"
            ;;
        --no-autostart)
            AUTOSTART_MODE="no"
            ;;
        -h|--help)
            echo "Verwendung: $0 [--autostart | --no-autostart]"
            exit 0
            ;;
        *)
            echo "Unbekannte Option: $arg" >&2
            exit 1
            ;;
    esac
done

echo "============================================================"
echo "  Logitech G105 Manager – Installation für Zorin OS"
echo "============================================================"
echo

# 1. Benötigte apt-Pakete installieren (PyQt6 oder PyQt5 – bereits installiertes bevorzugen)
APT_PACKAGES=(
    python3-hid
    xdotool
    xclip
    wl-clipboard
)
if ! python3 -c "import PyQt6" >/dev/null 2>&1 && ! python3 -c "import PyQt5" >/dev/null 2>&1; then
    if apt-cache show python3-pyqt6 >/dev/null 2>&1; then
        APT_PACKAGES=(python3-pyqt6 "${APT_PACKAGES[@]}")
    else
        APT_PACKAGES=(python3-pyqt5 "${APT_PACKAGES[@]}")
    fi
fi

echo "[1/5] Installiere benötigte apt-Pakete: ${APT_PACKAGES[*]}"
sudo apt-get update
sudo apt-get install -y "${APT_PACKAGES[@]}"

# 2. udev-Regel installieren & aktivieren
echo
echo "[2/5] Installiere udev-Regel nach ${UDEV_DEST} ..."
if [[ ! -f "${UDEV_SRC}" ]]; then
    echo "Fehler: ${UDEV_SRC} nicht gefunden!" >&2
    exit 1
fi

sudo rm -f /etc/udev/rules.d/99-logitech-g105.rules /lib/udev/rules.d/99-logitech-g105.rules
sudo install -m 0644 "${UDEV_SRC}" "${UDEV_DEST}"
sudo udevadm control --reload-rules
sudo udevadm trigger --action=change --subsystem-match=hidraw --subsystem-match=usb --subsystem-match=input --subsystem-match=leds --subsystem-match=misc || true
sudo udevadm settle --timeout=3 || true
echo "udev-Regel installiert und neu geladen."

# 3. Ausführbarkeit & Icon einrichten
echo
echo "[3/5] Richte Starter und Menü-Eintrag ein ..."
chmod +x "${APP_EXEC}"

mkdir -p "${APP_ICON_DIR}" "${DESKTOP_DIR}"
cat > "${APP_ICON_PATH}" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2563EB"/>
      <stop offset="100%" stop-color="#1D4ED8"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" rx="13" fill="url(#bg)"/>
  <text x="32" y="39" text-anchor="middle" fill="#FFFFFF"
        font-family="DejaVu Sans, sans-serif" font-size="22" font-weight="700">G105</text>
  <circle cx="51" cy="51" r="6" fill="#22C55E" stroke="#0F172A" stroke-width="2"/>
</svg>
EOF

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=Logitech G105 / G15 / G510 Manager
Comment=Makro-Tasten (G1–G18), Profile (M1–M3) und LCD-Display für Logitech G105, G15 & G510
Keywords=Logitech;G105;G15;G510;Makro;Tastatur;Profile;LCD;
Exec=${APP_EXEC}
Icon=${APP_ICON_PATH}
Terminal=false
Categories=Utility;Settings;HardwareSettings;
StartupNotify=false
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${DESKTOP_DIR}" >/dev/null 2>&1 || true
fi

# 4. Optionaler Autostart-Eintrag unter ~/.config/autostart/
echo
echo "[4/5] Autostart-Eintrag (~/.config/autostart/g105-manager.desktop)"
CREATE_AUTOSTART="no"
if [[ "${AUTOSTART_MODE}" == "yes" ]]; then
    CREATE_AUTOSTART="yes"
elif [[ "${AUTOSTART_MODE}" == "ask" ]]; then
    read -r -p "Soll der G105 Manager beim Anmelden automatisch im System-Tray starten? [J/n] " reply
    case "${reply:-J}" in
        [JjYy]*)
            CREATE_AUTOSTART="yes"
            ;;
        *)
            CREATE_AUTOSTART="no"
            ;;
    esac
fi

if [[ "${CREATE_AUTOSTART}" == "yes" ]]; then
    mkdir -p "${AUTOSTART_DIR}"
    cat > "${AUTOSTART_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=Logitech G105 Manager
Comment=Hintergrund-Listener für Logitech G105 (G1–G6, M1–M3)
Exec=${APP_EXEC} --minimized
Icon=${APP_ICON_PATH}
Terminal=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=2
EOF
    echo "Autostart angelegt: ${AUTOSTART_FILE}"
else
    echo "Autostart übersprungen."
fi

# 5. Hardware-Prüfung
echo
echo "[5/5] Prüfe Logitech G105 / G15 / G510 Verbindung ..."
if lsusb | grep -qiE "046d:(c248|c227|c226|c222|c22d|c22e)"; then
    lsusb | grep -iE "046d:(c248|c227|c226|c222|c22d|c22e)"
    python3 "${APP_EXEC}" --probe || true
    echo
    echo "Hinweis: Falls die Rechte noch nicht greifen, die Tastatur einmal kurz ab- und wieder anstecken."
else
    echo "Keine Logitech G105 (046d:c248), G15 (046d:c227) oder G510 (046d:c22d/c22e) angeschlossen."
    echo "Sobald du die Tastatur ansteckst, wird sie automatisch erkannt."
fi

echo
echo "Installation abgeschlossen! Starten über das Zorin-Menü oder mit:"
echo "  ${APP_EXEC}"
