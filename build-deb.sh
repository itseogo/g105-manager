#!/usr/bin/env bash
# Baut ein fertiges Debian/Ubuntu/Zorin-OS .deb-Paket ohne Zusatz-Build-Tools (nur dpkg-deb)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_NAME="g105-manager"
VERSION="$(python3 -c "import sys; sys.path.insert(0, '${SCRIPT_DIR}'); import g105_manager; print(g105_manager.__version__)")"
ARCH="all"
BUILD_ROOT="${SCRIPT_DIR}/build/deb-staging"
OUT_DIR="${SCRIPT_DIR}/dist"
DEB_FILE="${OUT_DIR}/${PKG_NAME}_${VERSION}_${ARCH}.deb"

rm -rf "${BUILD_ROOT}"
mkdir -p \
    "${BUILD_ROOT}/DEBIAN" \
    "${BUILD_ROOT}/usr/bin" \
    "${BUILD_ROOT}/usr/lib/${PKG_NAME}/g105_manager" \
    "${BUILD_ROOT}/usr/share/applications" \
    "${BUILD_ROOT}/usr/share/icons/hicolor/scalable/apps" \
    "${BUILD_ROOT}/lib/udev/rules.d" \
    "${BUILD_ROOT}/usr/share/doc/${PKG_NAME}" \
    "${BUILD_ROOT}/usr/share/metainfo" \
    "${OUT_DIR}"

# 0. Lizenz-Angaben (Debian DEP-5 copyright + AppStream), damit Software-Center "MIT" statt "Unbekannt" anzeigt
{
    echo "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/"
    echo "Upstream-Name: ${PKG_NAME}"
    echo "Upstream-Contact: Itseogo <fifa2007won@web.de>"
    echo "Source: https://github.com/itseogo/g105-manager"
    echo
    echo "Files: *"
    echo "Copyright: 2026 Itseogo"
    echo "License: MIT"
    echo
    echo "License: MIT"
    sed -e 's/^$/./' -e 's/^/ /' "${SCRIPT_DIR}/LICENSE"
} > "${BUILD_ROOT}/usr/share/doc/${PKG_NAME}/copyright"
chmod 0644 "${BUILD_ROOT}/usr/share/doc/${PKG_NAME}/copyright"

cat > "${BUILD_ROOT}/usr/share/metainfo/${PKG_NAME}.metainfo.xml" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>${PKG_NAME}</id>
  <name>Logitech G105 / G15 / G510 Manager</name>
  <summary>Macro keys, M1-M3 profiles and LCD display for Logitech G105, G15 and G510</summary>
  <metadata_license>MIT</metadata_license>
  <project_license>MIT</project_license>
  <developer id="io.github.itseogo">
    <name>Itseogo</name>
  </developer>
  <description>
    <p>Use your Logitech G105, G15 and G510 gaming keyboards with all macro keys, profiles and the LCD display on Linux, since the manufacturer provides no Linux support.</p>
  </description>
  <launchable type="desktop-id">${PKG_NAME}.desktop</launchable>
  <url type="homepage">https://github.com/itseogo/g105-manager</url>
  <url type="bugtracker">https://github.com/itseogo/g105-manager/issues</url>
  <content_rating type="oars-1.1"/>
  <releases>
    <release version="${VERSION}" date="$(date +%Y-%m-%d)"/>
  </releases>
</component>
EOF
chmod 0644 "${BUILD_ROOT}/usr/share/metainfo/${PKG_NAME}.metainfo.xml"

# 1. Python-Paket kopieren (ohne __pycache__)
cp "${SCRIPT_DIR}"/g105_manager/*.py "${BUILD_ROOT}/usr/lib/${PKG_NAME}/g105_manager/"

# 2. Globaler Starter /usr/bin/g105-manager
cat > "${BUILD_ROOT}/usr/bin/${PKG_NAME}" <<'EOF'
#!/usr/bin/env python3
import sys
sys.path.insert(0, "/usr/lib/g105-manager")
from g105_manager.main import main

if __name__ == "__main__":
    raise SystemExit(main())
EOF
chmod 0755 "${BUILD_ROOT}/usr/bin/${PKG_NAME}"

# 3. udev-Regel (< 73-seat-late.rules, damit TAG+="uaccess" greift!)
cp "${SCRIPT_DIR}/udev/70-logitech-g105.rules" "${BUILD_ROOT}/lib/udev/rules.d/70-logitech-g105.rules"
chmod 0644 "${BUILD_ROOT}/lib/udev/rules.d/70-logitech-g105.rules"

# 4. Icon & Zorin/GNOME/KDE Menü-Eintrag
cat > "${BUILD_ROOT}/usr/share/icons/hicolor/scalable/apps/${PKG_NAME}.svg" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2563EB"/>
      <stop offset="100%" stop-color="#1D4ED8"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" rx="13" fill="url(#bg)"/>
  <text x="32" y="39" text-anchor="middle" fill="#FFFFFF"
        font-family="DejaVu Sans, sans-serif" font-size="20" font-weight="700">G15</text>
  <circle cx="51" cy="51" r="6" fill="#22C55E" stroke="#0F172A" stroke-width="2"/>
</svg>
EOF
chmod 0644 "${BUILD_ROOT}/usr/share/icons/hicolor/scalable/apps/${PKG_NAME}.svg"

cat > "${BUILD_ROOT}/usr/share/applications/${PKG_NAME}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Logitech G105 / G15 / G510 Manager
Comment=Makro-Tasten (G1–G18), Profile (M1–M3) und LCD-Display für Logitech G105, G15 & G510
Keywords=Logitech;G105;G15;G510;Makro;Tastatur;Profile;LCD;
Exec=/usr/bin/${PKG_NAME}
Icon=${PKG_NAME}
Terminal=false
Categories=Utility;Settings;HardwareSettings;
StartupNotify=false
EOF
chmod 0644 "${BUILD_ROOT}/usr/share/applications/${PKG_NAME}.desktop"

# 5. DEBIAN/control
INSTALLED_SIZE="$(du -sk "${BUILD_ROOT}/usr" "${BUILD_ROOT}/lib" | awk '{s+=$1} END {print s}')"
cat > "${BUILD_ROOT}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Itseogo <fifa2007won@web.de>
Homepage: https://github.com/itseogo/g105-manager
License: MIT
Depends: python3 (>= 3.10), python3-pyqt6 | python3-pyqt5, xclip
Recommends: xdotool, wl-clipboard, python3-hid
Description: Logitech G105, G15 & G510 Macro, Profile and LCD Manager
 Linux desktop GUI and background listener for Logitech G105 (046d:c248),
 G15 Refresh / Original (046d:c227 / c222) and G510 / G510s (046d:c22d / c22e).
 Supports M1-M3 profiles, G1-G18 macro keys, Wayland & X11 text pasting,
 160x43 GamePanel LCD (System Monitor, Clock, Stopwatch/Timer, Spotify/Media),
 synchronized live volume bar overlay, and profile import/export.
EOF

# 6. DEBIAN/postinst & postrm (alte 99-Regeln aufräumen, udev-Regeln & Menü-Cache automatisch aktualisieren)
cat > "${BUILD_ROOT}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
rm -f /etc/udev/rules.d/99-logitech-g105.rules /lib/udev/rules.d/99-logitech-g105.rules || true
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --action=change --subsystem-match=hidraw --subsystem-match=usb --subsystem-match=input --subsystem-match=leds --subsystem-match=misc || true
    udevadm settle --timeout=3 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
EOF
chmod 0755 "${BUILD_ROOT}/DEBIAN/postinst"

cat > "${BUILD_ROOT}/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
EOF
chmod 0755 "${BUILD_ROOT}/DEBIAN/postrm"

# 7. .deb bauen
dpkg-deb --build --root-owner-group "${BUILD_ROOT}" "${DEB_FILE}"
rm -rf "${BUILD_ROOT}"

echo
echo "Fertig gebaut: ${DEB_FILE} ($(du -h "${DEB_FILE}" | cut -f1))"
