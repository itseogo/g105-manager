# Logitech G105, G15 & G510 Manager für Zorin OS (Linux)

Ein leichtgewichtiges Linux-Desktop-Tool in Python (PyQt5) für die **Logitech G105** (`046d:c248`), **Logitech G15 / G15 Refresh** (`046d:c227` / `046d:c222`) und **Logitech G510 / G510s** (`046d:c22d` / `046d:c22e`), optimiert für **Zorin OS (Ubuntu-Basis, GNOME, Wayland & X11)**.

## Unterstützte Tastaturen

| Modell | G-Tasten | LCD (160×43) | USB-ID (G-/M-Tasten) | Treiber / Zugriff |
|---|---|---|---|---|
| **Logitech G105** | 6 (`G1`–`G6`) | Nein | `046d:c248` (IF 1) | `hidapi` / `/dev/hidraw*` |
| **Logitech G15 Refresh (v2)** | 6 (`G1`–`G6`) | Ja | `046d:c227` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |
| **Logitech G15 Original (v1)** | 18 (`G1`–`G18`) | Ja | `046d:c222` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |
| **Logitech G510 / G510s** | 18 (`G1`–`G18`) | Ja | `046d:c22d` / `046d:c22e` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |

## Funktionen

- **Tastatur-Modell-Auswahl (gespeichert in `config.json`)**: Wähle oben in der Oberfläche oder in den Einstellungen zwischen *Automatisch erkennen*, *G105 (6G)*, *G15 v2 (6G + LCD)*, *G15 v1 (18G + LCD)* und *G510 / G510s (18G + LCD)*. Bei 18-Tasten-Modellen erscheinen automatisch **G1–G18** inkl. Gruppen-Filter (`G1–G6`, `G7–G12`, `G13–G18`).
- **Profile M1, M2, M3**: Wechsel direkt in der Oberfläche, über das System-Tray-Menü oder per echter **M1–M3-Taste** an der Tastatur (inkl. M1–M3-LED-Synchronisation).
- **Belegung der Tasten G1–G6 bzw. G1–G18** pro Profil:
  - **Programm starten** (inkl. **distributionsübergreifender Vorwahl** für Standard-Browser, E-Mail, Taschenrechner, Schreib-/Tabellenprogramm, Desktop-Ansicht, Dateimanager, Terminal, Texteditor & Einstellungen für GNOME/Zorin, KDE, XFCE, Cinnamon, MATE & Flatpak – plus **„App wählen…“**-Dialog für alle installierten Linux-Programme und Datei-Auswahl).
  - **Text einfügen** (mehrzeiliges Textfeld mit voller Unterstützung für Umlaute `äöüÄÖÜß` und Sonderzeichen).
  - **Testen-Button** pro Taste zum direkten Ausprobieren.
- **Hintergrund-Listener & System-Tray-Icon** für Zorin OS (nutzt den integrierten Zorin AppIndicator).
- **Wayland- & X11-kompatibles Einfügen**:
  - Standardmodus *Zwischenablage + Strg+V* (bzw. *Strg+Umschalt+V* für Terminals) nutzt `xclip`/`wl-copy` + eine virtuelle Kernel-Tastatur (`/dev/uinput`) unter Wayland sowie `xdotool` unter X11/XWayland.
  - Optionales Wiederherstellen der vorherigen Zwischenablage.
- **G15 / G510 160×43 LCD-Display** – direkt über `/dev/hidraw*` ohne `g15daemon`:
  - **Runde Taste links neben dem Display (`LCD1`)**: schaltet durch alle aktivierten Display-Menüs (jede Ansicht einzeln aktivier-/deaktivierbar):
    - *System-Monitor* (Uhrzeit, CPU-Frequenz, CPU-Kern-Balken, CPU-Temperatur, GPU-Temp/Auslastung, RAM-% & Balken, Netzwerk Up/Down – alle Elemente einzeln schaltbar)
    - *Profil & G-Tasten Übersicht*
    - *Große Uhr & Datum*
    - *Stoppuhr & Countdown-Timer*
    - *Spotify / Media (MPRIS2)*: zeigt aktuellen Titel, vorherigen Titel (Verlauf) sowie nächsten Titel (bei `TrackList`/Verlauf, sonst Fortschrittsbalken) inkl. Steuerung über die 4 Tasten: **Taste 1 = Play/Pause**, **Taste 2 = Stop**, **Taste 3 = Vorheriger Track (`<<`)**, **Taste 4 = Nächster Track (`>>`)**.
  - **4 Softkey-Tasten direkt unter dem Display (`LCD2`–`LCD5`)**: lösen die jeweils am unteren Displayrand angezeigte Aktion aus – z. B. bei Spotify **PLAY/PAUSE, STOP, <<, >>**, bei der Stoppuhr **START/STOP, RUNDE/+1m, RESET, TIMER/STOPP**, bei der Profil-Übersicht **M1 / M2 / M3 / Bank** und bei Uhr/Monitor **Profil / Invertieren / Lautstärke / Helligkeit**.
  - **Automatischer Lautstärke-Balken**: synchron mit der System-Lautstärke (PipeWire/PulseAudio), blendet sich bei jeder Lautstärkeänderung ein und verschwindet nach 2 Sekunden (konfigurierbar) automatisch wieder.
  - **G-Tasten-Feedback-Overlay**, **Display-Invertierung**, **Live-Vorschau inkl. virtueller 5 Display-Tasten in der GUI** und **Helligkeitsregler** für LCD- & Tastaturbeleuchtung.
- **HID-/evdev-Diagnose & Live-Monitor** (in der GUI sowie im Terminal per `--probe` / `--debug-hid`).
- **Konfiguration & Umzug (Import / Export)**: wird unter `~/.config/g105-manager/config.json` gespeichert. Über die Buttons **Importieren…** und **Exportieren ▾** in der Fußleiste lassen sich sowohl **einzelne Profile (M1/M2/M3)** als auch ein **komplettes Backup** (alle Profile, Tastatur-Modell, LCD- & Systemeinstellungen) als `.json` sichern und wieder einlesen.

---

## Installation auf Zorin OS / Ubuntu / Linux Mint / Debian

### Option 1 – Am einfachsten: Fertiges `.deb`-Paket (kein `git`, keine Zusatz-Tools nötig!)
1. Auf der [GitHub-Releases-Seite](https://github.com/itseogo/g105-manager/releases) die Datei **`g105-manager_1.2.0_all.deb`** (~55 KB) herunterladen.
2. **Doppelklick** auf die `.deb`-Datei im Dateimanager → **Installieren** *(oder im Terminal: `sudo apt install ./g105-manager_1.2.0_all.deb`)*.
3. Fertig! Die `udev`-Regeln, Rechte und der Startmenü-Eintrag werden vollautomatisch eingerichtet. Den **Autostart** kannst du anschließend direkt in der App unter *Einstellungen* per Häkchen aktivieren.

### Option 2 – Direkt aus dem Git-Repository

Terminal öffnen und folgende Befehle ausführen:

```bash
# 1. Repository herunterladen
git clone https://github.com/itseogo/g105-manager.git
cd g105-manager

# 2. Installationsskript ausführen
chmod +x install.sh
./install.sh
```

Was `install.sh` automatisch erledigt:
1. Installiert die benötigten `apt`-Pakete (`python3-pyqt5`, `python3-hid`, `xdotool`, `xclip`, `wl-clipboard`).
2. Richtet die udev-Regel `/etc/udev/rules.d/99-logitech-g105.rules` ein (Zugriff ohne dauerhafte Root-Rechte für G105, G15, G15-LEDs und `/dev/uinput`) und lädt `udev` neu.
3. Legt einen Programmstarter im **Zorin-Menü** an.
4. Fragt optional, ob ein **Autostart-Eintrag** unter `~/.config/autostart/g105-manager.desktop` (startet minimiert im System-Tray) angelegt werden soll.

> **Hinweis:** Nach dem erstmaligen Einrichten der udev-Regel die Tastatur ggf. einmal kurz ab- und wieder anstecken, falls der Zugriff nicht sofort aktiv ist.

---

## Starten & Diagnose

Nach der Installation einfach über das **Zorin-Menü („Logitech G105 Manager“)** starten oder im Terminal:

```bash
# Grafische Oberfläche starten
./g105-manager.py

# Direkt minimiert im System-Tray starten (Autostart-Modus)
./g105-manager.py --minimized

# Erkannte G105-/G15-Interfaces und Zugriffsrechte prüfen
./g105-manager.py --probe

# Live-Test: Tastendrücke (G1–G6 / M1–M3) direkt im Terminal anzeigen
./g105-manager.py --debug-hid
```

## Updates holen

```bash
cd g105-manager
git pull
```

## Technischer Hintergrund

### Logitech G105 (`046d:c248`)
- **Interface 0**: Standard-Tastatur.
- **Interface 1** (Vendor Usage Page `0xff00`): Makro- und Profil-Tasten über HID-Input-Report `0x03` (`[0x03, G-Bitmaske, M-Bitmaske]`):
  - `G1`=`0x01`, `G2`=`0x02`, `G3`=`0x04`, `G4`=`0x08`, `G5`=`0x10`, `G6`=`0x20`
  - `M1`=`0x01`, `M2`=`0x02`, `M3`=`0x04`, `MR`=`0x08`

### Logitech G15 Refresh / v2 (`046d:c226` + `046d:c227`) & G15 v1 (`046d:c222`)
Die G15 Refresh besitzt einen internen USB-Hub mit **zwei getrennten USB-Geräten**:
- **`046d:c226`** (*G15 Refresh Keyboard*): normale Tastatur + Medientasten.
- **`046d:c227`** (*G15 GamePanel LCD*): **G1–G6, M1–M3, MR, LCD und M-LEDs**.
  - Unter Linux (Kernel ≥ 5.5) übernimmt der Kernel-Treiber `hid-lg-g15` automatisch das Gerät und stellt `/dev/input/eventX` (`KEY_MACRO1`–`KEY_MACRO6`, `KEY_MACRO_PRESET1`–`3`) sowie `/sys/class/leds/g15::macro_preset{1,2,3}/brightness` bereit.
  - Ohne `hid-lg-g15` liest das Tool alternativ direkt vom `hidraw`-Interface (`Report 0x02`).

## Deinstallation

```bash
rm -f ~/.local/share/applications/g105-manager.desktop \
      ~/.config/autostart/g105-manager.desktop \
      ~/.local/share/icons/hicolor/scalable/apps/g105-manager.svg
sudo rm -f /etc/udev/rules.d/99-logitech-g105.rules
sudo udevadm control --reload-rules
# Optional Konfiguration löschen:
rm -rf ~/.config/g105-manager
```

## Lizenz

Dieses Projekt steht unter der **MIT-Lizenz** – siehe [LICENSE](LICENSE).
Jeder darf die Software und Teile davon frei nutzen, verändern und weitergeben, solange der Copyright-Hinweis (`Copyright (c) 2026 Itseogo`) und der Lizenztext erhalten bleiben.

