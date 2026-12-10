# Logitech Keyboard G105, G15 & G510 Manager for Linux

**[English](#english) | [Deutsch](#deutsch)**

---

<a id="english"></a>
## English

A lightweight Linux desktop tool written in Python (**PyQt6 / PyQt5**) that lets you keep using your **Logitech G105** (`046d:c248`), **Logitech G15 / G15 Refresh** (`046d:c227` / `046d:c222`), and **Logitech G510 / G510s** (`046d:c22d` / `046d:c22e`) gaming keyboards with all their macro keys, profiles, and LCD display under Linux — **because the manufacturer does not provide official Linux support**.

Optimized for **Zorin OS, Ubuntu, Linux Mint, Debian** and other Linux desktops (**GNOME, KDE, XFCE, Cinnamon, MATE** on **Wayland & X11**).

### Supported Keyboards

| Model | G-Keys | 160×43 LCD | USB ID (G-/M-Keys) | Driver / Backend |
|---|---|---|---|---|
| **Logitech G105** | 6 (`G1`–`G6`) | No | `046d:c248` (IF 1) | `hidapi` / `/dev/hidraw*` |
| **Logitech G15 Refresh (v2)** | 6 (`G1`–`G6`) | Yes | `046d:c227` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |
| **Logitech G15 Original (v1)** | 18 (`G1`–`G18`) | Yes | `046d:c222` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |
| **Logitech G510 / G510s** | 18 (`G1`–`G18`) | Yes | `046d:c22d` / `046d:c22e` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |

### Features

- **Persistent Keyboard Model Selector**: Choose between *Auto-detect*, *G105 (6G)*, *G15 v2 (6G + LCD)*, *G15 v1 (18G + LCD)*, and *G510 / G510s (18G + LCD)*. 18-key models automatically unlock `G1`–`G18` with bank filters (`G1–G6`, `G7–G12`, `G13–G18`).
- **Profiles M1, M2, M3**: Switch via the GUI, system tray menu, or physical **M1–M3** keys on the keyboard (including M1–M3 LED sync and a **5-second All-LED test** in Settings).
- **Per-Key Actions (`G1`–`G6` / `G1`–`G18`)**:
  - **Launch Program**: Cross-distro standard presets (Default Browser, Email, Calculator, Writer, Calc, Show Desktop, File Manager, Terminal, Text Editor, System Settings across GNOME/Zorin, KDE, XFCE, Cinnamon, MATE & Flatpak), plus an **Installed Apps picker** and file browser.
  - **Insert Text**: Multiline text editor with full Unicode / special character support (`äöüÄÖÜß`), using clipboard + `Ctrl+V` (or `Ctrl+Shift+V` for terminals) via a virtual kernel keyboard (`/dev/uinput`) on Wayland and `xdotool` on X11, with optional clipboard restoration.
  - **Live Hardware `MR` Macro Recording & GUI Recorder**: Authentic Logitech `MR` workflow — press **`MR`** (MR LED lights up solid) → press **`G1`–`G18`** (MR LED blinks while recording your keystrokes) → press **`MR`** (macro is saved, MR LED stays solid so you can record the next G-key right away, or press **`MR`** once more to turn it off and exit). Recorded shortcuts/sequences are clearly displayed in the GUI (with optional original timing playback and an in-window recorder) and replayed natively via `/dev/uinput`.
- **160×43 LCD Display (G15 / G510)** — directly via `/dev/hidraw*`, no `g15daemon` required:
  - **Round button left of the display (`LCD1`)**: Cycles through all enabled LCD views:
    - *System Monitor* (Clock, CPU frequency, per-core CPU bars, CPU temp, GPU temp/usage, RAM % & bar, Network Up/Down with selectable network interface — every widget individually toggleable)
    - *Profile & G-Keys Overview*
    - *Large Digital Clock & Date*
    - *Stopwatch & Countdown Timer*
    - *Spotify / Media (MPRIS2)*: Displays current track, previous track (from history), and next track (if supported via `TrackList`/history, otherwise playback progress bar) with 4-button controls: **Button 1 = Play/Pause**, **Button 2 = Stop**, **Button 3 = Previous (`<<`)**, **Button 4 = Next (`>>`)**.
  - **4 softkey buttons directly beneath the display (`LCD2`–`LCD5`)**: Context-sensitive actions matching the labels shown along the bottom edge of the LCD.
  - **Automatic Volume Bar Overlay**: Synced with system volume (PipeWire/PulseAudio), pops up on volume/mute changes and auto-hides after 2 seconds (configurable).
  - **Live GUI Preview** (including interactive virtual bezel buttons) & **LCD/Keyboard backlight brightness controls**.
- **Background Listener, System Tray & Lock-Screen Protection**: Runs quietly in the tray, automatically blocks G-keys and notifications while the screen is locked, and includes a 1-click **Autostart** toggle in Settings.
- **Language Switcher (Deutsch / English)**: Switch between German, English, or automatic system locale in *Settings* — instantly updates the GUI, system tray, and the **G15 / G510 LCD display** (including blinking MR macro-recording instructions on the LCD).
- **Profile Import & Export**: Export/import single profiles (`M1`/`M2`/`M3`) or a full backup (`.json`) for easy backup or migration to another PC.

### Installation (Zorin OS / Ubuntu / Linux Mint / Debian)

#### Option 1 – Easiest: Prebuilt `.deb` Package (no `git`, no build tools required)
1. Download **`g105-manager_1.4.0_all.deb`** (~72 KB) from the [GitHub Releases](https://github.com/itseogo/g105-manager/releases/latest) page.
2. **Double-click** the `.deb` file to install via Software Center *(or run `sudo apt install ./g105-manager_1.4.0_all.deb` in a terminal)*.
3. Done! `udev` rules, permissions, and the application menu entry are configured automatically. You can enable **Autostart** directly inside the app under *Settings*.

#### Option 2 – From Git Repository

```bash
git clone https://github.com/itseogo/g105-manager.git
cd g105-manager
chmod +x install.sh
./install.sh
```

### Usage & Diagnostics

```bash
# Launch GUI (or open from your desktop application menu)
g105-manager               # when installed via .deb
./g105-manager.py          # when running from git checkout

# Start minimized in system tray
./g105-manager.py --minimized

# Inspect detected G105/G15/G510 interfaces & permissions
./g105-manager.py --probe

# Live-test raw key presses (G1–G18 / M1–M3 / LCD1–LCD5) in terminal
./g105-manager.py --debug-hid
```

### License

Licensed under the **MIT License** — see [LICENSE](LICENSE).
Anyone is free to use, modify, and share this software or parts of it, provided the copyright notice (`Copyright (c) 2026 Itseogo`) and license notice are preserved.

---

<a id="deutsch"></a>
## Deutsch

Ein leichtgewichtiges Linux-Desktop-Tool in Python (**PyQt6 / PyQt5**), mit dem du deine **Logitech G105** (`046d:c248`), **Logitech G15 / G15 Refresh** (`046d:c227` / `046d:c222`) und **Logitech G510 / G510s** (`046d:c22d` / `046d:c22e`) inklusive Makro-Tasten, Profilen und LCD-Display weiter unter Linux nutzen kannst – **da der Hersteller keinen offiziellen Linux-Support bietet**.

Optimiert für **Zorin OS, Ubuntu, Linux Mint, Debian** und weitere Linux-Desktops (**GNOME, KDE, XFCE, Cinnamon, MATE** unter **Wayland & X11**).

### Unterstützte Tastaturen

| Modell | G-Tasten | LCD (160×43) | USB-ID (G-/M-Tasten) | Treiber / Zugriff |
|---|---|---|---|---|
| **Logitech G105** | 6 (`G1`–`G6`) | Nein | `046d:c248` (IF 1) | `hidapi` / `/dev/hidraw*` |
| **Logitech G15 Refresh (v2)** | 6 (`G1`–`G6`) | Ja | `046d:c227` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |
| **Logitech G15 Original (v1)** | 18 (`G1`–`G18`) | Ja | `046d:c222` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |
| **Logitech G510 / G510s** | 18 (`G1`–`G18`) | Ja | `046d:c22d` / `046d:c22e` | Kernel `hid-lg-g15` (`evdev`) + `hidraw` |

### Funktionen

- **Tastatur-Modell-Auswahl (gespeichert in `config.json`)**: Wähle zwischen *Automatisch erkennen*, *G105 (6G)*, *G15 v2 (6G + LCD)*, *G15 v1 (18G + LCD)* und *G510 / G510s (18G + LCD)*. Bei 18-Tasten-Modellen erscheinen automatisch **G1–G18** inkl. Gruppen-Filter (`G1–G6`, `G7–G12`, `G13–G18`).
- **Profile M1, M2, M3**: Wechsel direkt in der Oberfläche, über das System-Tray-Menü oder per echter **M1–M3-Taste** an der Tastatur (inkl. M1–M3-LED-Synchronisation und **5-Sekunden-LED-Test** in den Einstellungen).
- **Belegung der Tasten G1–G6 bzw. G1–G18** pro Profil:
  - **Programm starten**: distributionsübergreifende Vorwahl für Standard-Browser, E-Mail, Taschenrechner, Schreib-/Tabellenprogramm, Desktop-Ansicht, Dateimanager, Terminal, Texteditor & Einstellungen (GNOME/Zorin, KDE, XFCE, Cinnamon, MATE & Flatpak) – plus **„App wählen…“**-Dialog für alle installierten Linux-Programme und Datei-Auswahl.
  - **Text einfügen**: mehrzeiliges Textfeld mit voller Unterstützung für Umlaute (`äöüÄÖÜß`) und Sonderzeichen über *Zwischenablage + Strg+V* (bzw. *Strg+Umschalt+V* für Terminals) via `/dev/uinput` unter Wayland sowie `xdotool` unter X11/XWayland, inkl. optionaler Wiederherstellung der Zwischenablage.
  - **Live-Makro-Aufnahme über die `MR`-Taste & in der GUI**: Originalgetreuer Logitech-Workflow – **`MR`** drücken (`MR`-LED leuchtet dauerhaft) → gewünschte **`G`-Taste** drücken (`MR`-LED blinkt während der Tastatur-Aufnahme) → **`MR`** drücken (Makro wird gespeichert, `MR`-LED leuchtet wieder dauerhaft für die nächste G-Taste; erneutes Drücken auf **`MR`** schaltet die LED aus und beendet den Aufnahmemodus). Gespeicherte Tastenkombinationen werden in der GUI klar lesbar angezeigt (inkl. optionaler Original-Zeitabstände & Fenster-Aufnahme) und über `/dev/uinput` abgespielt.
- **G15 / G510 160×43 LCD-Display** – direkt über `/dev/hidraw*` ohne `g15daemon`:
  - **Runde Taste links neben dem Display (`LCD1`)**: schaltet durch alle aktivierten Display-Menüs (jede Ansicht einzeln aktivier-/deaktivierbar):
    - *System-Monitor* (Uhrzeit, CPU-Frequenz, CPU-Kern-Balken, CPU-Temperatur, GPU-Temp/Auslastung, RAM-% & Balken, Netzwerk Up/Down mit wählbarer Netzwerkkarte – alle Elemente einzeln schaltbar)
    - *Profil & G-Tasten Übersicht*
    - *Große Uhr & Datum*
    - *Stoppuhr & Countdown-Timer*
    - *Spotify / Media (MPRIS2)*: zeigt aktuellen Titel, vorherigen Titel (Verlauf) sowie nächsten Titel (bei `TrackList`/Verlauf, sonst Fortschrittsbalken) inkl. Steuerung über die 4 Tasten: **Taste 1 = Play/Pause**, **Taste 2 = Stop**, **Taste 3 = Vorheriger Track (`<<`)**, **Taste 4 = Nächster Track (`>>`)**.
  - **4 Softkey-Tasten direkt unter dem Display (`LCD2`–`LCD5`)**: lösen die jeweils am unteren Displayrand angezeigte Aktion aus.
  - **Automatischer Lautstärke-Balken**: synchron mit der System-Lautstärke (PipeWire/PulseAudio), blendet sich bei jeder Lautstärkeänderung ein und verschwindet nach 2 Sekunden (konfigurierbar) automatisch wieder.
  - **Live-Vorschau inkl. virtueller 5 Display-Tasten in der GUI** und **Helligkeitsregler** für LCD- & Tastaturbeleuchtung.
- **Hintergrund-Listener, System-Tray & Sperrbildschirm-Schutz**: läuft im System-Tray, sperrt G-Tasten & Benachrichtigungen automatisch bei gesperrtem Bildschirm und bietet 1-Klick-Autostart in den Einstellungen.
- **Sprachumschaltung (Deutsch / English)**: Direkt in den *Einstellungen* zwischen Deutsch, Englisch und System-Automatik umschaltbar – stellt Oberfläche, Tray-Menü **und das G15-/G510-LCD-Display** (inkl. blinkender `MR`-Makro-Aufnahme-Anzeige am LCD) sofort um.
- **Konfiguration & Umzug (Import / Export)**: gespeichert unter `~/.config/g105-manager/config.json`; Einzelprofile (`M1`/`M2`/`M3`) und Komplett-Backups lassen sich als `.json` exportieren und wieder importieren.

### Installation auf Zorin OS / Ubuntu / Linux Mint / Debian

#### Option 1 – Am einfachsten: Fertiges `.deb`-Paket (kein `git`, keine Zusatz-Tools nötig!)
1. Auf der [GitHub-Releases-Seite](https://github.com/itseogo/g105-manager/releases/latest) die Datei **`g105-manager_1.4.0_all.deb`** (~72 KB) herunterladen.
2. **Doppelklick** auf die `.deb`-Datei im Dateimanager → **Installieren** *(oder im Terminal: `sudo apt install ./g105-manager_1.4.0_all.deb`)*.
3. Fertig! Die `udev`-Regeln, Rechte und der Startmenü-Eintrag werden vollautomatisch eingerichtet. Den **Autostart** kannst du anschließend direkt in der App unter *Einstellungen* per Häkchen aktivieren.

#### Option 2 – Direkt aus dem Git-Repository

```bash
git clone https://github.com/itseogo/g105-manager.git
cd g105-manager
chmod +x install.sh
./install.sh
```

> **Hinweis:** Nach dem erstmaligen Einrichten der udev-Regel die Tastatur ggf. einmal kurz ab- und wieder anstecken, falls der Zugriff nicht sofort aktiv ist.

### Starten, Updates & Deinstallation

```bash
# Grafische Oberfläche starten (oder über das Startmenü)
./g105-manager.py

# Direkt minimiert im System-Tray starten
./g105-manager.py --minimized

# Erkannte Interfaces & Zugriffsrechte prüfen / Live-Test
./g105-manager.py --probe
./g105-manager.py --debug-hid

# Updates holen (bei Git-Installation)
git pull
```

Deinstallation (bei `.deb`: `sudo apt remove g105-manager`, bei `install.sh`):
```bash
rm -f ~/.local/share/applications/g105-manager.desktop \
      ~/.config/autostart/g105-manager.desktop \
      ~/.local/share/icons/hicolor/scalable/apps/g105-manager.svg
sudo rm -f /etc/udev/rules.d/70-logitech-g105.rules /etc/udev/rules.d/99-logitech-g105.rules
sudo udevadm control --reload-rules
# Optional Konfiguration löschen:
rm -rf ~/.config/g105-manager
```

### Technischer Hintergrund

- **Logitech G105 (`046d:c248`)**: Interface 0 = Standard-Tastatur, Interface 1 (Usage Page `0xff00`) = Makro-/Profil-Tasten über HID-Input-Report `0x03` (`[0x03, G-Maske, M-Maske]`).
- **Logitech G15 Refresh (`046d:c226` + `046d:c227`), G15 v1 (`046d:c222`) & G510 (`046d:c22d` / `046d:c22e`)**: Unter Linux (Kernel ≥ 5.5) übernimmt der Kernel-Treiber `hid-lg-g15` die G-Tasten (`KEY_MACRO1`–`KEY_MACRO18`), M-Tasten (`KEY_MACRO_PRESET1`–`3`), LCD-Tasten (`KEY_KBD_LCD_MENU1`–`5`) und `/sys/class/leds/g15::*`; das 160×43-LCD wird direkt über `/dev/hidraw*` (`Report 0x03`, 992 Bytes) beschrieben.

### Lizenz

Dieses Projekt steht unter der **MIT-Lizenz** – siehe [LICENSE](LICENSE).
Jeder darf die Software und Teile davon frei nutzen, verändern und weitergeben, solange der Copyright-Hinweis (`Copyright (c) 2026 Itseogo`) und der Lizenztext erhalten bleiben.
