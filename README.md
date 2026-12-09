# Logitech G105 Manager für Zorin OS (Linux)

Ein leichtgewichtiges Linux-Desktop-Tool in Python (PyQt5) für die **Logitech G105 Gaming-Tastatur** (`USB 046d:c248`), optimiert für **Zorin OS (Ubuntu-Basis, GNOME, Wayland & X11)**.

## Funktionen

- **Profile M1, M2, M3**: Wechsel direkt in der Oberfläche, über das System-Tray-Menü oder per echter **M1–M3-Taste** an der Tastatur (inkl. optionaler M-LED-Synchronisation).
- **Belegung der Tasten G1–G6** pro Profil:
  - **Programm starten** (inkl. Datei-Auswahldialog, Argument- und `~`/`$HOME`-Unterstützung via `subprocess.Popen`).
  - **Text einfügen** (mehrzeiliges Textfeld mit voller Unterstützung für Umlaute `äöüÄÖÜß` und Sonderzeichen).
  - **Testen-Button** pro Taste zum direkten Ausprobieren.
- **Hintergrund-Listener & System-Tray-Icon** für Zorin OS (nutzt den integrierten Zorin AppIndicator).
- **Wayland- & X11-kompatibles Einfügen**:
  - Standardmodus *Zwischenablage + Strg+V* (bzw. *Strg+Umschalt+V* für Terminals) nutzt `xclip`/`wl-copy` + eine virtuelle Kernel-Tastatur (`/dev/uinput`) unter Wayland sowie `xdotool` unter X11/XWayland.
  - Optionales Wiederherstellen der vorherigen Zwischenablage.
- **HID-Diagnose & Live-Monitor** (GUI + CLI `--probe` / `--debug-hid`).
- **Konfiguration**: wird sauber unter `~/.config/g105-manager/config.json` gespeichert.

## Installation auf Zorin OS

```bash
chmod +x install.sh
./install.sh
```

Das Skript:
1. installiert die benötigten `apt`-Pakete (`python3-pyqt5`, `python3-hid`, `xdotool`, `xclip`, `wl-clipboard`),
2. richtet die udev-Regel `/etc/udev/rules.d/99-logitech-g105.rules` ein und lädt `udev` neu,
3. legt einen Starter im Zorin-Menü an,
4. erstellt auf Wunsch den Autostart-Eintrag unter `~/.config/autostart/g105-manager.desktop`.

> **Hinweis:** Nach dem erstmaligen Einrichten der udev-Regel die Logitech G105 ggf. einmal kurz aus- und wieder einstecken.

## Starten & Diagnose

```bash
# Grafische Oberfläche starten
./g105-manager.py

# Direkt im System-Tray starten (Autostart-Modus)
./g105-manager.py --minimized

# Erkannte hidraw-Interfaces der G105 (046d:c248) anzeigen
./g105-manager.py --probe

# Live-HID-Pakete (G1–G6 / M1–M3) im Terminal anzeigen
./g105-manager.py --debug-hid
```

## Technischer Hintergrund (Logitech G105 & G15)

### Logitech G105 (`046d:c248`)
- **Interface 0**: Standard-Tastatur.
- **Interface 1** (Vendor Usage Page `0xff00`): Makro- und Profil-Tasten über HID-Input-Report `0x03` (`[0x03, G-Bitmaske, M-Bitmaske]`):
  - `G1`=`0x01`, `G2`=`0x02`, `G3`=`0x04`, `G4`=`0x08`, `G5`=`0x10`, `G6`=`0x20`
  - `M1`=`0x01`, `M2`=`0x02`, `M3`=`0x04`, `MR`=`0x08`

### Logitech G15 Refresh / v2 (`046d:c226` + `046d:c227`) & G15 v1 (`046d:c222`)
Die G15 Refresh besitzt einen internen USB-Hub mit **zwei getrennten USB-Geräten**:
- **`046d:c226`** (*G15 Refresh Keyboard*): normale Tastatur + Medientasten.
- **`046d:c227`** (*G15 Gamepanel LCD*): **G1–G6, M1–M3, MR, LCD und M-LEDs**.
  - Unter Linux (Kernel ≥ 5.5) übernimmt der Kernel-Treiber `hid-lg-g15` automatisch das Gerät und stellt `/dev/input/eventX` (`KEY_MACRO1`–`KEY_MACRO6`, `KEY_MACRO_PRESET1`–`3`) sowie `/sys/class/leds/g15::macro_preset{1,2,3}/brightness` bereit.
  - Ohne `hid-lg-g15` liest das Tool alternativ direkt vom `hidraw`-Interface (`Report 0x02`).
  - **VirtualBox-Hinweis**: Beide USB-Geräte (`046d:c226` **und** `046d:c227`) müssen an die VM durchgereicht werden!
