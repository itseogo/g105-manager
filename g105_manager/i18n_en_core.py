"""English translations for core modules (actions, macro recorder, HID, media, config)."""

EN = {
    # Key labels (macro_recorder.py)
    "Rücktaste": "Backspace",
    "Eingabe": "Enter",
    "Strg": "Ctrl",
    "StrgR": "RCtrl",
    "Umschalt": "Shift",
    "UmschaltR": "RShift",
    "Leertaste": "Space",
    "Feststell": "CapsLock",
    "Rollen": "ScrollLock",
    "Druck": "PrtSc",
    "Pos1": "Home",
    "Hoch": "Up",
    "Bild↑": "PgUp",
    "Links": "Left",
    "Rechts": "Right",
    "Ende": "End",
    "Runter": "Down",
    "Bild↓": "PgDn",
    "Einfg": "Ins",
    "Entf": "Del",
    "Stumm": "Mute",
    "Leiser": "Vol-",
    "Lauter": "Vol+",
    "Menü": "Menu",
    "Nächster": "Next",
    "Vorheriger": "Prev",
    "Stopp": "Stop",
    "(Kein Makro aufgezeichnet)": "(No macro recorded)",
    "(Leer)": "(Empty)",
    "{shown} … ({count} Tasten)": "{shown} … ({count} keys)",
    # MR controller status messages
    "MR aktiv: Drücke G-Taste für Aufnahme (oder erneut MR zum Beenden).": (
        "MR active: Press a G-key to record (or press MR again to exit)."
    ),
    "Makro-Aufnahmemodus beendet.": "Macro recording mode ended.",
    "Makro auf {target} gespeichert ({summary}). Nächste G-Taste wählen oder MR zum Beenden.": (
        "Macro saved to {target} ({summary}). Press next G-key or MR to exit."
    ),
    "Keine Tasten für {target} erkannt – nächste G-Taste wählen oder MR zum Beenden.": (
        "No keys detected for {target} – press next G-key or MR to exit."
    ),
    "FEHLER: Keine Leserechte auf Tastatur (/dev/input/event*) – bitte udev-Regel 70-logitech-g105.rules aktualisieren (.deb oder ./install.sh)!": (
        "ERROR: No read permission on keyboard (/dev/input/event*) – please update udev rule 70-logitech-g105.rules (.deb or ./install.sh)!"
    ),
    "Aufnahme für {key} läuft (MR blinkt) – Tasten tippen, dann MR zum Speichern!": (
        "Recording {key} (MR blinking) – press keys, then press MR to save!"
    ),
    "Aufnahme {key}: {summary} ({count} Tasten) – MR = Speichern": (
        "Recording {key}: {summary} ({count} keys) – MR = Save"
    ),
    # Model names (__init__.py)
    "Automatisch erkennen": "Auto-detect",
    "Logitech G105 (6 G-Tasten)": "Logitech G105 (6 G-keys)",
    "Logitech G15 Refresh / v2 (6 G-Tasten + LCD)": "Logitech G15 Refresh / v2 (6 G-keys + LCD)",
    "Logitech G15 Original / v1 (18 G-Tasten + LCD)": "Logitech G15 Original / v1 (18 G-keys + LCD)",
    "Logitech G510 / G510s (18 G-Tasten + LCD)": "Logitech G510 / G510s (18 G-keys + LCD)",
    # Program presets (actions.py)
    "Browser (Standard-Browser)": "Browser (Default Browser)",
    "E-Mail-Programm (Standard)": "Email Client (Default)",
    "Taschenrechner (GNOME / KDE / XFCE / …)": "Calculator (GNOME / KDE / XFCE / …)",
    "Schreibprogramm (Writer / OnlyOffice / …)": "Word Processor (Writer / OnlyOffice / …)",
    "Tabellenprogramm (Calc / Gnumeric / …)": "Spreadsheet (Calc / Gnumeric / …)",
    "Desktop-Ansicht (Desktop anzeigen)": "Show Desktop",
    "Dateimanager / Explorer": "File Manager",
    "Terminal (System-Standard)": "Terminal (System Default)",
    "Texteditor (System-Standard)": "Text Editor (System Default)",
    "System-Einstellungen (GNOME / KDE / XFCE / …)": "System Settings (GNOME / KDE / XFCE / …)",
    "Rechner": "Calc",
    "Dateien": "Files",
    "Einstell.": "Settings",
    "Standard-Browser": "Default Browser",
    "E-Mail-Programm": "Email Client",
    # Action executor feedback (actions.py)
    "Keine Aktion zugewiesen.": "No action assigned.",
    "Unbekannter Aktionstyp: {t}": "Unknown action type: {t}",
    "Kein Makro aufgezeichnet (bitte mit MR oder in der GUI aufnehmen).": (
        "No macro recorded (record with MR or in the GUI)."
    ),
    "Makro abgespielt: {summary}": "Macro played: {summary}",
    "Makro-Wiedergabe fehlgeschlagen (/dev/uinput nicht verfügbar – udev-Regel prüfen).": (
        "Macro playback failed (/dev/uinput unavailable – check udev rules)."
    ),
    "Ungültiger Befehl: {exc}": "Invalid command: {exc}",
    "Kein Programm oder Befehl angegeben.": "No program or command specified.",
    "Gestartet: {cmd}": "Launched: {cmd}",
    "Programm nicht gefunden: {cmd}": "Program not found: {cmd}",
    "Programm nicht ausführbar: {cmd}": "Program not executable: {cmd}",
    "Start fehlgeschlagen: {exc}": "Launch failed: {exc}",
    "Kein Text zum Einfügen konfiguriert.": "No text configured to insert.",
    "Strg+V": "Ctrl+V",
    "Strg+Umschalt+V": "Ctrl+Shift+V",
    "Text eingefügt ({clip} + {shortcut} via {paste})": "Text inserted ({clip} + {shortcut} via {paste})",
    "Kein Zwischenablage-Tool gefunden (bitte xclip oder wl-clipboard via ./install.sh installieren).": (
        "No clipboard tool found (install xclip or wl-clipboard via ./install.sh)."
    ),
    # Media (media.py)
    "Kein Spotify/Media-Player aktiv": "No Spotify/media player active",
    "Vorheriger Titel": "Previous track",
    "Nächster Titel": "Next track",
    # HID connection status (hid_device.py)
    "Logitech G15 Refresh Tastatur (046d:c226) erkannt, aber das G-Tasten/LCD-Gerät (046d:c227) fehlt. Bitte USB-Verbindung prüfen (lsusb).": (
        "Logitech G15 Refresh keyboard (046d:c226) detected, but G-keys/LCD device (046d:c227) is missing. Check USB connection (lsusb)."
    ),
    "Keine Logitech G105 (046d:c248), G15 (046d:c227/c222) oder G510 (046d:c22d/c22e) gefunden.": (
        "No Logitech G105 (046d:c248), G15 (046d:c227/c222) or G510 (046d:c22d/c22e) found."
    ),
    "Keine Zugriffsrechte für {path}. Bitte udev-Regel (/lib/udev/rules.d/70-logitech-g105.rules) via ./install.sh installieren und Tastatur neu anstecken.": (
        "No permissions for {path}. Install udev rule (/lib/udev/rules.d/70-logitech-g105.rules) via ./install.sh and replug keyboard."
    ),
    "Verbunden: {label}": "Connected: {label}",
    "Verbindungsfehler: {exc}": "Connection error: {exc}",
    "Verbindung getrennt – suche erneut…": "Disconnected – searching again…",
    # Config import summaries (config.py)
    "Profil nach {dest} importiert ({count} belegte Tasten).": (
        "Profile imported to {dest} ({count} assigned keys)."
    ),
    "Komplettes Backup importiert ({count} belegte Tasten in M1–M3).": (
        "Full backup imported ({count} assigned keys across M1–M3)."
    ),
}
