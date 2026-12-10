"""English translations for the PyQt6/PyQt5 GUI, dialogs, settings, and system tray."""

EN = {
    # Diagnostics dialog
    "Logitech G105 / G15 / G510 – HID- & evdev-Diagnose": "Logitech G105 / G15 / G510 – HID & evdev Diagnostics",
    "Sucht nach <b>Logitech G105</b> (<code>{vid:04x}:{g105:04x}</code>), <b>G15</b> (<code>{vid:04x}:{g15:04x}</code>) und <b>G510</b> (<code>{vid:04x}:{g510:04x}</code>/<code>c22e</code>) und zeigt eingehende Roh-Pakete von G1–G18 / M1–M3 in Echtzeit an.": (
        "Searches for <b>Logitech G105</b> (<code>{vid:04x}:{g105:04x}</code>), "
        "<b>G15</b> (<code>{vid:04x}:{g15:04x}</code>) and "
        "<b>G510</b> (<code>{vid:04x}:{g510:04x}</code>/<code>c22e</code>) "
        "and shows incoming raw packets from G1–G18 / M1–M3 in real time."
    ),
    "System & erkannte Schnittstellen": "System & Detected Interfaces",
    "Interfaces neu scannen": "Rescan Interfaces",
    "Live-HID-Pakete (drücke G1–G6 oder M1–M3 an der Tastatur)": "Live HID Packets (press G1–G6 or M1–M3 on your keyboard)",
    "Warte auf HID-Pakete (z. B. 03 01 00 für G1, 03 00 01 für M1)…": "Waiting for HID packets (e.g. 03 01 00 for G1, 03 00 01 for M1)…",
    "Protokoll leeren": "Clear Log",
    "Sitzung: {session} | GUI: {qt} | Werkzeuge: {tools}": "Session: {session} | GUI: {qt} | Tools: {tools}",
    "Keine Logitech G105 ({vid:04x}:{g105:04x}) oder G15 ({vid:04x}:{g15:04x}) gefunden.": (
        "No Logitech G105 ({vid:04x}:{g105:04x}) or G15 ({vid:04x}:{g15:04x}) detected."
    ),
    "Tipp: Prüfe im Terminal mit `lsusb | grep -i 046d` ob die Tastatur erkannt wird.": (
        "Tip: Run `lsusb | grep -i 046d` in a terminal to verify your keyboard is connected."
    ),
    "Standard-Tastatur/Medientasten (keine G-Tasten)": "Standard keyboard/media keys (no G-keys)",
    "G-/M-Tasten (Ziel, {src})": "G-/M-keys (target, {src})",
    "Standard-Tastatur": "Standard keyboard",
    "Lesen/Schreiben OK": "Read/Write OK",
    "Lesen OK": "Read OK",
    "KEIN ZUGRIFF (udev-Regel nötig!)": "NO ACCESS (udev rule required!)",
    "WICHTIG (Logitech G15 Refresh): 046d:c226 wurde erkannt, aber das separate USB-Gerät 046d:c227 (G15 Gamepanel LCD = G1–G6 & M1–M3) fehlt!": (
        "IMPORTANT (Logitech G15 Refresh): 046d:c226 was detected, but the separate USB device 046d:c227 (G15 GamePanel LCD = G1–G6 & M1–M3) is missing!"
    ),
    "Bitte per `lsusb` prüfen, ob das zweite USB-Gerät 046d:c227 am System erkannt wird.": (
        "Please check `lsusb` to confirm that the second USB device 046d:c227 is visible."
    ),
    "MR-Makro-Aufnahme (Standard-Tastatur /dev/input/event*):": "MR Macro Recording (standard keyboard /dev/input/event*):",
    "• Keine Standard-Tastatur unter /sys/class/input/event* erkannt.": "• No standard keyboard detected under /sys/class/input/event*.",
    "Lesen OK (MR-Aufnahme bereit)": "Read OK (MR recording ready)",
    "KEIN LESEZUGRIFF (70-logitech-g105.rules prüfen)": "NO READ ACCESS (check 70-logitech-g105.rules)",
    # Installed apps & GUI macro recorder dialogs
    "Installierte Anwendung auswählen": "Select Installed Application",
    "Anwendung suchen (z. B. Firefox, Spotify, Dolphin, Kate…)": "Search application (e.g. Firefox, Spotify, Dolphin, Kate…)",
    "Tasten-Makro aufnehmen ({key})": "Record Keyboard Macro ({key})",
    "Drücke jetzt die gewünschte Tastenkombination oder Tastenfolge für <b>{key}</b>.<br>Klicke anschließend mit der Maus auf <b>OK</b>.": (
        "Press the desired shortcut or key sequence for <b>{key}</b> now.<br>Then click <b>OK</b> with your mouse."
    ),
    "Warte auf Tasteneingaben (z. B. Strg + C)…": "Waiting for keystrokes (e.g. Ctrl + C)…",
    "Zurücksetzen": "Reset",
    # G-Key cards
    "Optionale Bezeichnung (z. B. Terminal, Signatur…)": "Optional label (e.g. Terminal, Signature…)",
    "Deaktiviert": "Disabled",
    "Programm starten": "Launch Program",
    "Text einfügen": "Insert Text",
    "Tasten-Makro (MR)": "Keyboard Macro (MR)",
    "Testen": "Test",
    "Aktion testen (bei Text/Makro wird 2 Sekunden gewartet, damit du in ein Zielfenster wechseln kannst)": (
        "Test action (waits 2 seconds for text/macro so you can focus a target window)"
    ),
    "Diese G-Taste ist im aktuellen Profil nicht belegt.": "This G-key is unassigned in the active profile.",
    "Vorwahl:": "Preset:",
    "— Standard-Programm wählen oder unten eigenen Befehl eingeben —": "— Choose a standard program or enter a custom command below —",
    "Befehl oder Dateipfad, z. B. @browser, @calculator, @writer oder /pfad/skript.sh": (
        "Command or file path, e.g. @browser, @calculator, @writer or /path/script.sh"
    ),
    "App wählen…": "Pick App…",
    "Aus allen auf diesem Linux-System installierten Programmen auswählen": "Choose from all applications installed on this Linux system",
    "Durchsuchen…": "Browse…",
    "Tipp: Vorwahlen (@browser, @mail, @calculator, @writer, @calc, @files, @terminal, @show-desktop) funktionieren automatisch auf GNOME/Zorin, KDE, XFCE, Cinnamon, MATE & Flatpak.": (
        "Tip: Presets (@browser, @mail, @calculator, @writer, @calc, @files, @terminal, @show-desktop) work automatically on GNOME/Zorin, KDE, XFCE, Cinnamon, MATE & Flatpak."
    ),
    "Mehrzeiliger Text inkl. Umlauten (äöüÄÖÜß) und Sonderzeichen…": "Multiline text including Unicode and special characters…",
    "Einfüge-Methode:": "Paste method:",
    "Zwischenablage + Strg+V (empfohlen – Umlaute & Wayland)": "Clipboard + Ctrl+V (recommended – Unicode & Wayland)",
    "Zwischenablage + Strg+Umschalt+V (Terminal)": "Clipboard + Ctrl+Shift+V (Terminal)",
    "Direkt tippen via xdotool (X11 / XWayland)": "Type directly via xdotool (X11 / XWayland)",
    "Kein Makro gespeichert – drücke MR → {key} an der Tastatur oder klicke 'Aufnehmen…'": (
        "No macro recorded – press MR → {key} on your keyboard or click 'Record…'"
    ),
    "Aufnehmen…": "Record…",
    "Tastenkombination direkt hier im Fenster aufzeichnen": "Record a shortcut or key sequence directly in this window",
    "Leeren": "Clear",
    "Original-Geschwindigkeit & Pausen beim Abspielen übernehmen (1:1 wie aufgenommen)": (
        "Preserve original speed & pauses during playback (1:1 as recorded)"
    ),
    "Hardware-Aufnahme: <b>MR</b> drücken (LED an) → <b>{key}</b> drücken (MR blinkt) → Tasten tippen → <b>MR</b> drücken (gespeichert, LED wieder dauerhaft an für nächste G-Taste; nochmal <b>MR</b> beendet den Aufnahmemodus).": (
        "Hardware recording: Press <b>MR</b> (LED solid) → press <b>{key}</b> (MR blinks) → type keys → press <b>MR</b> (saved, LED stays solid for next G-key; press <b>MR</b> again to exit)."
    ),
    "Programm oder Skript für {key} auswählen": "Choose program or script for {key}",
    "Alle Dateien (*)": "All Files (*)",
    "{summary}   [{count} Tasten · {dur} s]": "{summary}   [{count} keys · {dur} s]",
    "{summary}   [{count} Tasten]": "{summary}   [{count} keys]",
    # Header & main tabs
    "Suche nach Logitech G105 / G15 / G510…": "Searching for Logitech G105 / G15 / G510…",
    "Tastatur:": "Keyboard:",
    "Wähle dein Tastatur-Modell (6 G-Tasten bei G105/G15 v2 oder 18 G-Tasten bei G510/G15 v1)": (
        "Choose your keyboard model (6 G-keys on G105/G15 v2 or 18 G-keys on G510/G15 v1)"
    ),
    "Profil:": "Profile:",
    "HID-Diagnose": "HID Diagnostics",
    "Erkannte hidraw-Interfaces & Live-HID-Pakete anzeigen": "Show detected HID interfaces & live raw packets",
    "Alle (G1–G18)": "All (G1–G18)",
    "G-Tasten (G1–G6)": "G-Keys (G1–G6)",
    "G-Tasten (G1–G18)": "G-Keys (G1–G18)",
    "LCD-Display (G15 / G510)": "LCD Display (G15 / G510)",
    "Einstellungen": "Settings",
    "Aktives Profil: <b>{prof}</b> – Belegung für die Makro-Tasten {kr}:": (
        "Active profile: <b>{prof}</b> – bindings for macro keys {kr}:"
    ),
    # Settings tab
    "Sprache / Language (Oberfläche & LCD-Display)": "Language / Sprache (UI & LCD Display)",
    "Sprache / Language:": "Language / Sprache:",
    "Sprache umgestellt (Oberfläche & LCD-Display aktualisiert).": "Language switched (UI & LCD display updated).",
    "Tastatur & Hardware (Logitech G105 / G15 / G510)": "Keyboard & Hardware (Logitech G105 / G15 / G510)",
    "Ausgewähltes Tastatur-Modell:": "Selected keyboard model:",
    "Profilwechsel per echter M1–M3-Taste an der Tastatur aktivieren": "Enable profile switching via physical M1–M3 keyboard keys",
    "M1–M3-LEDs an der Tastatur beim Profilwechsel synchronisieren": "Sync M1–M3 keyboard LEDs when switching profiles",
    "Standard-F1–F6-Belegung der G-Tasten beim Verbinden deaktivieren (empfohlen)": "Disable default F1–F6 mapping of G-keys on connect (recommended)",
    "LED-Test starten (5 Sek. alle LEDs an)": "Start LED Test (all LEDs on for 5 s)",
    "Schaltet M1, M2, M3, MR (sowie LCD- & Tastaturbeleuchtung bei G15/G510) für 5 Sekunden gleichzeitig ein und stellt danach das aktive Profil wieder her.": (
        "Turns on M1, M2, M3, MR (plus LCD & keyboard backlight on G15/G510) for 5 seconds and then restores the active profile."
    ),
    "Prüft, ob M1, M2, M3 & MR ansprechbar sind.": "Checks whether M1, M2, M3 & MR LEDs can be controlled.",
    "Text einfügen & Zwischenablage (Wayland / X11)": "Text Insertion & Clipboard (Wayland / X11)",
    "Vorherigen Inhalt der Zwischenablage nach dem Einfügen wiederherstellen": "Restore previous clipboard contents after pasting",
    "Verzögerung vor Strg+V (ms):": "Delay before Ctrl+V (ms):",
    "Erkannte Sitzung: <b>{sess}</b> – Unter Wayland nutzt das Tool automatisch die Zwischenablage + virtuelle Kernel-Tastatur (/dev/uinput) für Strg+V, sodass Umlaute und Sonderzeichen in allen Wayland- und XWayland-Programmen zuverlässig ankommen.": (
        "Detected session: <b>{sess}</b> – On Wayland, this tool automatically uses the clipboard + a virtual kernel keyboard (/dev/uinput) for Ctrl+V so Unicode and special characters work reliably in all Wayland and XWayland apps."
    ),
    "Hintergrundbetrieb & System-Tray (Zorin OS)": "Background Operation & System Tray",
    "Beim Schließen des Fensters im System-Tray weiterlaufen": "Keep running in the system tray when closing the window",
    "Desktop-Benachrichtigungen bei Profilwechsel und Fehlern anzeigen": "Show desktop notifications on profile switch and errors",
    "G-Tasten bei gesperrtem Bildschirm automatisch sperren (Sicherheit)": "Automatically block G-keys while the screen is locked (security)",
    "Beim Anmelden automatisch im System-Tray starten (~/.config/autostart)": "Start automatically in system tray at login (~/.config/autostart)",
    "Konfigurationsdatei: <code>{path}</code>": "Configuration file: <code>{path}</code>",
    # Footer
    "Konfiguration: {path}": "Config: {path}",
    "Importieren…": "Import…",
    "Einzelnes Profil (in das aktuelle Profil) oder ein komplettes Backup (.json) importieren": (
        "Import a single profile (into active profile) or a full backup (.json)"
    ),
    "Exportieren ▾": "Export ▾",
    "Aktuelles Profil oder komplettes Backup (alle Profile & Einstellungen) als .json sichern": (
        "Save active profile or full backup (all profiles & settings) as .json"
    ),
    "Aktuelles Profil ({prof}) exportieren…": "Export active profile ({prof})…",
    "Komplettes Backup (M1–M3 & Einstellungen) exportieren…": "Export full backup (M1–M3 & settings)…",
    "In Hintergrund (Tray)": "Minimize to Tray",
    "Speichern": "Save",
    # LCD tab
    "Live-Vorschau & Display-Tasten (Logitech G15 / G510 – 160×43 Pixel)": "Live Preview & Display Buttons (Logitech G15 / G510 – 160×43 px)",
    "Display-Menü wechseln (runde Taste links neben dem LCD)": "Switch display page (round button left of the LCD)",
    "Warte auf Vorschau…": "Waiting for preview…",
    "Taste {idx}": "Btn {idx}",
    "Display-Taste {idx} unter dem LCD ({lcd_id})": "Display button {idx} below the LCD ({lcd_id})",
    "Aktuelle Ansicht: <b>{title}</b>": "Current view: <b>{title}</b>",
    "Lautstärke-Balken testen (2s)": "Test Volume Bar (2s)",
    "<b>Runde Taste links (⟳):</b> schaltet durch die aktivierten Display-Menüs.<br><b>4 Tasten unter dem Display:</b> lösen die jeweils unten angezeigte Aktion aus (z. B. Stoppuhr <i>START / RUNDE / RESET / TIMER</i> oder Profilwechsel <i>M1–M3</i>).": (
        "<b>Round button on left (⟳):</b> cycles through enabled display pages.<br>"
        "<b>4 buttons below display:</b> trigger the action shown along the bottom edge "
        "(e.g. Stopwatch <i>START / LAP / RESET / TIMER</i> or profile switch <i>M1–M3</i>)."
    ),
    "Allgemein & Automatische Einblendungen (Overlays)": "General & Automatic Overlays",
    "G15 LCD-Display aktivieren": "Enable G15 / G510 LCD Display",
    "Display invertieren (heller Hintergrund)": "Invert display (bright background)",
    "Lautstärke-Balken bei Änderung automatisch einblenden (synchron mit System)": (
        "Automatically show volume bar overlay on volume changes (synced with system)"
    ),
    "Anzeigedauer Lautstärke-Balken:": "Volume bar display duration:",
    "G-Tasten-Aktion beim Auslösen kurz auf dem Display anzeigen": "Briefly show triggered G-key action on the LCD",
    "Durchschaltbare Ansichten (Display-Taste)": "Switchable Views (Display Button)",
    "System-Monitor (G15_Display-Layout)": "System Monitor (CPU / GPU / RAM / Net)",
    "Profil & G-Tasten Übersicht": "Profile & G-Keys Overview",
    "Stoppuhr & Countdown-Timer": "Stopwatch & Countdown Timer",
    "System-Monitor-Elemente (einzeln schaltbar)": "System Monitor Widgets (individually toggleable)",
    "Uhrzeit": "Clock",
    "CPU-Frequenz": "CPU Frequency",
    "CPU-Kern-Balken": "CPU Core Bars",
    "CPU-Temperatur": "CPU Temperature",
    "GPU-Temp / Auslastung": "GPU Temp / Usage",
    "RAM-% & Balken": "RAM % & Bar",
    "Netzwerk Up / Down": "Network Up / Down",
    "Netzwerkkarte:": "Network interface:",
    "Wähle die Netzwerkkarte für die Upload/Download-Anzeige im System-Monitor": (
        "Choose the network interface shown in the System Monitor"
    ),
    "Netzwerkkarten & Sensoren neu einlesen": "Rescan network interfaces & sensors",
    "G15 Beleuchtung (Helligkeit)": "G15 / G510 Backlight Brightness",
    "LCD-Helligkeit:": "LCD brightness:",
    "Tastatur-Helligkeit:": "Keyboard brightness:",
    "Alle aktiven (Automatisch)": "All active (Automatic)",
    "{iface} (nicht aktiv)": "{iface} (inactive)",
    "kein Sensor": "no sensor",
    " (Keine Hardware-Temperatursensoren unter /sys/class/hwmon oder nvidia-smi gefunden.)": (
        " (No hardware temperature sensors found under /sys/class/hwmon or nvidia-smi.)"
    ),
    "Erkannte Sensoren: CPU-Temp: {cpu} | GPU-Temp: {gpu}{extra}": (
        "Detected sensors: CPU temp: {cpu} | GPU temp: {gpu}{extra}"
    ),
    "Helligkeit konnte nicht gesetzt werden (udev-Regel via ./install.sh aktualisieren).": (
        "Could not set brightness (update udev rule via ./install.sh)."
    ),
    # Tray menu & status
    "Fenster öffnen": "Open Window",
    "Fenster verstecken": "Hide Window",
    "Profil {prof}": "Profile {prof}",
    "G15 LCD: Nächste Ansicht": "G15 LCD: Next View",
    "Listener pausieren": "Pause Listener",
    "HID-Diagnose…": "HID Diagnostics…",
    "Beenden": "Quit",
    "Pausiert": "Paused",
    "Verbunden": "Connected",
    "Getrennt": "Disconnected",
    "{app} v{ver} – Profil {prof} ({state})": "{app} v{ver} – Profile {prof} ({state})",
    "Tastatur-Modell gespeichert: {name}": "Keyboard model saved: {name}",
    "Änderungen werden gespeichert…": "Saving changes…",
    "Keine Schreibrechte für: {leds} (udev-Regel prüfen).": "No write permission for: {leds} (check udev rules).",
    "Keine G105/G15/G510-LEDs gefunden oder Tastatur nicht verbunden.": "No G105/G15/G510 LEDs found or keyboard disconnected.",
    "Fehlgeschlagen: {detail}": "Failed: {detail}",
    "LED-Test fehlgeschlagen: {detail}": "LED test failed: {detail}",
    "LED-Test läuft… ({sec} s)": "LED test running… ({sec} s)",
    " | Ohne Rechte: {leds}": " | No permission: {leds}",
    "Aktiv: {leds}{warn}": "Active: {leds}{warn}",
    "LED-Test gestartet (5 s) – {msg}": "LED test started (5 s) – {msg}",
    "LED-Test beendet – aktives Profil ({prof}) wiederhergestellt.": "LED test finished – active profile ({prof}) restored.",
    "LED-Test beendet – Profil-LED {prof} wieder aktiv.": "LED test finished – profile LED {prof} active again.",
    "Autostart aktiviert: {path}": "Autostart enabled: {path}",
    "Autostart deaktiviert.": "Autostart disabled.",
    "Autostart-Fehler: {exc}": "Autostart error: {exc}",
    "Gespeichert: {path}": "Saved: {path}",
    "Fehler beim Speichern: {exc}": "Save error: {exc}",
    "Profil gewechselt": "Profile switched",
    "Aktives Profil: {prof}": "Active profile: {prof}",
    "MR-Makro-Aufnahme nicht möglich": "MR macro recording unavailable",
    "Text eingefügt": "Text inserted",
    "Nicht belegt": "Unassigned",
    "PROFIL {prof} · {key}": "PROFILE {prof} · {key}",
    "Test {prof}/{key}: Wechsle jetzt ins Zielfenster – Ausführung in 2 Sekunden…": (
        "Test {prof}/{key}: Switch to target window now – executing in 2 seconds…"
    ),
    "pausiert": "paused",
    "aktiv": "active",
    "G-Tasten-Listener ist jetzt {state}.": "G-key listener is now {state}.",
    "Spotify / Media (Play, Stop, <<, >>)": "Spotify / Media (Play, Stop, <<, >>)",
    # Import / Export dialogs
    "Profil {prof} exportieren": "Export Profile {prof}",
    "JSON-Dateien (*.json);;Alle Dateien (*)": "JSON Files (*.json);;All Files (*)",
    "Profil {prof} exportiert: {path}": "Profile {prof} exported: {path}",
    "Export erfolgreich": "Export Successful",
    "Profil <b>{prof}</b> wurde erfolgreich gespeichert unter:\n{path}": "Profile <b>{prof}</b> was saved to:\n{path}",
    "Export fehlgeschlagen": "Export Failed",
    "Datei konnte nicht geschrieben werden:\n{exc}": "Could not write file:\n{exc}",
    "Komplettes Backup exportieren (alle Profile & Einstellungen)": "Export Full Backup (all profiles & settings)",
    "Komplettes Backup exportiert: {path}": "Full backup exported: {path}",
    "Backup erfolgreich": "Backup Successful",
    "Alle Profile (M1–M3), LCD- und Systemeinstellungen wurden gespeichert unter:\n{path}": (
        "All profiles (M1–M3), LCD and system settings were saved to:\n{path}"
    ),
    "Profil oder Backup importieren": "Import Profile or Backup",
    "Import nicht möglich": "Import Not Possible",
    "Die Datei konnte nicht gelesen werden:\n{exc}": "Could not read file:\n{exc}",
    "• … und {n} weitere Befehle": "• … and {n} more commands",
    "<br><br><b>Enthaltene Programm-Befehle (bitte prüfen!):</b><br>": "<br><br><b>Included program commands (please review!):</b><br>",
    "Einzelprofil (<b>{src}</b>, {count} belegte Tasten) erkannt.<br><br>Soll es in das aktuell gewählte Profil <b>{target}</b> geladen werden?<br>(Die bestehenden Tasten in {target} werden dabei ersetzt; andere Profile bleiben unverändert.)": (
        "Single profile (<b>{src}</b>, {count} assigned keys) detected.<br><br>"
        "Load it into the currently active profile <b>{target}</b>?<br>"
        "(Existing keys in {target} will be replaced; other profiles remain unchanged.)"
    ),
    "Komplettes Backup ({count} belegte Tasten in M1–M3) erkannt.<br><br>Sollen alle Profile (M1–M3), Tastatur-Modell, LCD- und Systemeinstellungen aus diesem Backup übernommen werden?": (
        "Full backup ({count} assigned keys across M1–M3) detected.<br><br>"
        "Restore all profiles (M1–M3), keyboard model, LCD and system settings from this backup?"
    ),
    "Import bestätigen": "Confirm Import",
    "Import fehlgeschlagen": "Import Failed",
    "Fehler beim Importieren:\n{exc}": "Error while importing:\n{exc}",
    "Import erfolgreich": "Import Successful",
}
