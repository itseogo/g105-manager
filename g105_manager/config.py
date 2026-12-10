"""Configuration persistence for Logitech G105 Manager.

Stores user profiles (M1, M2, M3) and G1–G6 actions as JSON in:
    ~/.config/g105-manager/config.json
"""

from __future__ import annotations

import copy
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Tuple

from . import MODEL_AUTO, MODEL_SPECS, PID_TO_MODEL, VALID_MODELS
from .i18n import tr

PROFILES = ("M1", "M2", "M3")
ALL_G_KEYS: Tuple[str, ...] = tuple(f"G{i}" for i in range(1, 19))  # G1..G18
G_KEYS = ALL_G_KEYS[:6]  # Legacy alias for G1..G6


def g_keys_for_model(model: str, detected_pid: int | None = None) -> Tuple[str, ...]:
    """Return ('G1'..'G6') or ('G1'..'G18') for the chosen or auto-detected model."""
    resolved = model
    if resolved == MODEL_AUTO and detected_pid is not None:
        resolved = PID_TO_MODEL.get(detected_pid, MODEL_AUTO)
    count = int(MODEL_SPECS.get(resolved, MODEL_SPECS[MODEL_AUTO])["g_keys"])
    return ALL_G_KEYS[:count]


def model_has_lcd(model: str, detected_pid: int | None = None) -> bool:
    """Return True if the selected/detected keyboard model features a 160x43 LCD."""
    resolved = model
    if resolved == MODEL_AUTO and detected_pid is not None:
        resolved = PID_TO_MODEL.get(detected_pid, MODEL_AUTO)
    return bool(MODEL_SPECS.get(resolved, MODEL_SPECS[MODEL_AUTO])["has_lcd"])

ACTION_NONE = "none"
ACTION_PROGRAM = "program"
ACTION_TEXT = "text"
ACTION_MACRO = "macro"
VALID_ACTION_TYPES = (ACTION_NONE, ACTION_PROGRAM, ACTION_TEXT, ACTION_MACRO)

MAX_MACRO_DELAY_MS = 60000  # up to 60 seconds pause between individual macro events

PASTE_CLIPBOARD_CTRL_V = "clipboard_ctrl_v"
PASTE_CLIPBOARD_CTRL_SHIFT_V = "clipboard_ctrl_shift_v"
PASTE_XDOTOOL_TYPE = "xdotool_type"
VALID_PASTE_MODES = (
    PASTE_CLIPBOARD_CTRL_V,
    PASTE_CLIPBOARD_CTRL_SHIFT_V,
    PASTE_XDOTOOL_TYPE,
)


def default_config_path() -> Path:
    """Return the XDG-compliant config file path (~/.config/g105-manager/config.json)."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base / "g105-manager" / "config.json"


def default_key_binding() -> Dict[str, Any]:
    """Return a clean default configuration for a single G-key."""
    return {
        "label": "",
        "type": ACTION_NONE,
        "command": "",
        "text": "",
        "paste_mode": PASTE_CLIPBOARD_CTRL_V,
        "macro_events": [],
        "macro_use_delays": True,
    }


def normalize_macro_events(raw_events: Any) -> list[Dict[str, Any]]:
    """Validate and sanitize a list of recorded macro key events."""
    if not isinstance(raw_events, list):
        return []
    cleaned: list[Dict[str, Any]] = []
    for item in raw_events[:400]:
        if not isinstance(item, dict):
            continue
        try:
            code = int(item.get("code", 0))
            delay_ms = max(0, min(MAX_MACRO_DELAY_MS, int(item.get("delay_ms", 0))))
        except (TypeError, ValueError):
            continue
        if not (1 <= code <= 248):
            continue
        cleaned.append(
            {
                "code": code,
                "down": bool(item.get("down", False)),
                "delay_ms": delay_ms,
            }
        )
    return cleaned


def default_lcd_config() -> Dict[str, Any]:
    """Return default Logitech G15 160x43 LCD settings."""
    return {
        "enabled": True,
        "invert": False,
        "volume_overlay": True,
        "volume_overlay_sec": 2.0,
        "gkey_overlay": True,
        "network_interface": "auto",
        "pages": {
            "system": True,
            "profile": True,
            "clock": True,
            "stopwatch": True,
            "media": True,
        },
        "system_widgets": {
            "clock": True,
            "cpu_freq": True,
            "cpu_bars": True,
            "cpu_temp": True,
            "gpu": True,
            "ram": True,
            "network": True,
        },
    }


def default_config() -> Dict[str, Any]:
    """Return the full default configuration dictionary (stores all G1–G18 safely)."""
    profiles: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for profile in PROFILES:
        profiles[profile] = {g_key: default_key_binding() for g_key in ALL_G_KEYS}

    return {
        "version": 3,
        "keyboard_model": MODEL_AUTO,
        "active_profile": "M1",
        "settings": {
            "hardware_m_keys_enabled": True,
            "sync_m_leds": True,
            "unbind_default_f_keys": True,
            "restore_clipboard": True,
            "paste_delay_ms": 60,
            "minimize_to_tray_on_close": True,
            "show_notifications": False,
            "block_on_lock_screen": True,
            "language": "auto",
        },
        "lcd": default_lcd_config(),
        "profiles": profiles,
    }


def normalize_config(raw: Any) -> Dict[str, Any]:
    """Validate and merge a loaded config dict with defaults so missing keys never crash."""
    cfg = default_config()
    if not isinstance(raw, dict):
        return cfg

    model = raw.get("keyboard_model")
    if model in VALID_MODELS:
        cfg["keyboard_model"] = model

    active = raw.get("active_profile")
    if active in PROFILES:
        cfg["active_profile"] = active

    raw_settings = raw.get("settings")
    if isinstance(raw_settings, dict):
        for key, default_val in cfg["settings"].items():
            if key in raw_settings:
                val = raw_settings[key]
                if isinstance(default_val, bool):
                    cfg["settings"][key] = bool(val)
                elif isinstance(default_val, int):
                    try:
                        cfg["settings"][key] = max(0, min(2000, int(val)))
                    except (TypeError, ValueError):
                        pass
                elif key == "language":
                    cfg["settings"][key] = val if val in ("auto", "de", "en") else "auto"

    raw_lcd = raw.get("lcd")
    if isinstance(raw_lcd, dict):
        lcd_cfg = cfg["lcd"]
        for bool_key in ("enabled", "invert", "volume_overlay", "gkey_overlay"):
            if bool_key in raw_lcd:
                lcd_cfg[bool_key] = bool(raw_lcd[bool_key])
        if "volume_overlay_sec" in raw_lcd:
            try:
                lcd_cfg["volume_overlay_sec"] = max(
                    0.5, min(10.0, float(raw_lcd["volume_overlay_sec"]))
                )
            except (TypeError, ValueError):
                pass
        if isinstance(raw_lcd.get("network_interface"), str):
            val = raw_lcd["network_interface"].strip()
            lcd_cfg["network_interface"] = val or "auto"
        if isinstance(raw_lcd.get("pages"), dict):
            for p_key in lcd_cfg["pages"]:
                if p_key in raw_lcd["pages"]:
                    lcd_cfg["pages"][p_key] = bool(raw_lcd["pages"][p_key])
        if isinstance(raw_lcd.get("system_widgets"), dict):
            for w_key in lcd_cfg["system_widgets"]:
                if w_key in raw_lcd["system_widgets"]:
                    lcd_cfg["system_widgets"][w_key] = bool(raw_lcd["system_widgets"][w_key])

    try:
        raw_version = int(raw.get("version", 1) or 1)
    except (TypeError, ValueError):
        raw_version = 1

    raw_profiles = raw.get("profiles")
    if isinstance(raw_profiles, dict):
        for profile in PROFILES:
            raw_prof = raw_profiles.get(profile)
            if not isinstance(raw_prof, dict):
                continue
            for g_key in ALL_G_KEYS:
                raw_binding = raw_prof.get(g_key)
                if not isinstance(raw_binding, dict):
                    continue
                binding = default_key_binding()
                binding["label"] = str(raw_binding.get("label", ""))
                action_type = raw_binding.get("type", ACTION_NONE)
                binding["type"] = (
                    action_type if action_type in VALID_ACTION_TYPES else ACTION_NONE
                )
                binding["command"] = str(raw_binding.get("command", ""))
                binding["text"] = str(raw_binding.get("text", ""))
                paste_mode = raw_binding.get("paste_mode", PASTE_CLIPBOARD_CTRL_V)
                binding["paste_mode"] = (
                    paste_mode
                    if paste_mode in VALID_PASTE_MODES
                    else PASTE_CLIPBOARD_CTRL_V
                )
                binding["macro_events"] = normalize_macro_events(
                    raw_binding.get("macro_events")
                )
                if raw_version < 3 or not binding["macro_events"]:
                    # Migrate v1/v2 configs (where macro_use_delays defaulted to False)
                    # and keep empty slots defaulting to 1:1 original recording speed.
                    binding["macro_use_delays"] = True
                else:
                    binding["macro_use_delays"] = bool(
                        raw_binding.get("macro_use_delays", True)
                    )
                cfg["profiles"][profile][g_key] = binding

    return cfg


class ConfigManager:
    """Loads, validates, mutates, and atomically saves G105 configuration."""

    def __init__(self, path: Path | None = None) -> None:
        self.path: Path = Path(path) if path is not None else default_config_path()
        self.data: Dict[str, Any] = self.load()

    def load(self) -> Dict[str, Any]:
        """Load configuration from disk, returning defaults if missing or corrupt."""
        if not self.path.exists():
            return default_config()
        try:
            with self.path.open("r", encoding="utf-8") as f:
                raw = json.load(f)
            return normalize_config(raw)
        except (OSError, json.JSONDecodeError):
            return default_config()

    def save(self) -> Path:
        """Atomically persist configuration to disk with private 0600 permissions."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        tmp_path = self.path.with_suffix(".json.tmp")
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, self.path)
        return self.path

    @property
    def keyboard_model(self) -> str:
        return self.data["keyboard_model"]

    @keyboard_model.setter
    def keyboard_model(self, model: str) -> None:
        if model not in VALID_MODELS:
            raise ValueError(f"Ungültiges Tastatur-Modell: {model}")
        self.data["keyboard_model"] = model

    @property
    def active_profile(self) -> str:
        return self.data["active_profile"]

    @active_profile.setter
    def active_profile(self, profile: str) -> None:
        if profile not in PROFILES:
            raise ValueError(f"Ungültiges Profil: {profile}")
        self.data["active_profile"] = profile

    @property
    def settings(self) -> Dict[str, Any]:
        return self.data["settings"]

    @property
    def lcd(self) -> Dict[str, Any]:
        return self.data["lcd"]

    def get_binding(self, profile: str, g_key: str) -> Dict[str, Any]:
        """Return a deep copy of the action binding for (profile, g_key)."""
        return copy.deepcopy(self.data["profiles"][profile][g_key])

    def set_binding(self, profile: str, g_key: str, binding: Dict[str, Any]) -> None:
        """Update the action binding for (profile, g_key)."""
        normalized = default_key_binding()
        normalized["label"] = str(binding.get("label", ""))
        action_type = binding.get("type", ACTION_NONE)
        normalized["type"] = (
            action_type if action_type in VALID_ACTION_TYPES else ACTION_NONE
        )
        normalized["command"] = str(binding.get("command", ""))
        normalized["text"] = str(binding.get("text", ""))
        paste_mode = binding.get("paste_mode", PASTE_CLIPBOARD_CTRL_V)
        normalized["paste_mode"] = (
            paste_mode if paste_mode in VALID_PASTE_MODES else PASTE_CLIPBOARD_CTRL_V
        )
        normalized["macro_events"] = normalize_macro_events(
            binding.get("macro_events")
        )
        normalized["macro_use_delays"] = bool(binding.get("macro_use_delays", True))
        self.data["profiles"][profile][g_key] = normalized

    def export_full_backup(self, dest_path: Path) -> Path:
        """Export the complete configuration (all profiles M1–M3, settings, LCD, model)."""
        target = Path(dest_path)
        payload = copy.deepcopy(self.data)
        payload["export_type"] = "full_backup"
        payload["exported_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.write("\n")
        return target

    def export_single_profile(self, profile: str, dest_path: Path) -> Path:
        """Export a single profile (M1, M2, or M3) with all its G1–G18 bindings."""
        if profile not in PROFILES:
            raise ValueError(f"Ungültiges Profil: {profile}")
        target = Path(dest_path)
        payload = {
            "version": self.data.get("version", 2),
            "export_type": "single_profile",
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "keyboard_model": self.keyboard_model,
            "profile_name": profile,
            "bindings": copy.deepcopy(self.data["profiles"][profile]),
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.write("\n")
        return target

    @staticmethod
    def inspect_import_file(src_path: Path) -> Dict[str, Any]:
        """Parse and classify an import JSON file before applying it."""
        path = Path(src_path)
        try:
            with path.open("r", encoding="utf-8") as f:
                raw = json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Ungültige JSON-Datei: {exc}") from exc

        if not isinstance(raw, dict):
            raise ValueError("Die ausgewählte Datei enthält kein gültiges Konfigurations-Objekt.")

        if raw.get("export_type") == "single_profile" or (
            isinstance(raw.get("bindings"), dict) and "profiles" not in raw
        ):
            bindings = raw.get("bindings", {})
            if not isinstance(bindings, dict):
                raise ValueError("Ungültiges Profil-Format (Feld 'bindings' fehlt).")
            active_count = 0
            commands: list[Tuple[str, str, str]] = []
            src_prof = str(raw.get("profile_name", "") or "Profil")
            for k in ALL_G_KEYS:
                v = bindings.get(k)
                if isinstance(v, dict) and v.get("type", ACTION_NONE) != ACTION_NONE:
                    active_count += 1
                    if v.get("type") == ACTION_PROGRAM and str(v.get("command", "")).strip():
                        commands.append((src_prof, k, str(v.get("command", "")).strip()))
            return {
                "kind": "single_profile",
                "source_profile": str(raw.get("profile_name", "")),
                "configured_keys": active_count,
                "commands": commands,
                "raw": raw,
            }

        if isinstance(raw.get("profiles"), dict):
            active_count = 0
            commands = []
            for prof in PROFILES:
                p_dict = raw["profiles"].get(prof, {})
                if isinstance(p_dict, dict):
                    for k in ALL_G_KEYS:
                        v = p_dict.get(k)
                        if isinstance(v, dict) and v.get("type", ACTION_NONE) != ACTION_NONE:
                            active_count += 1
                            if v.get("type") == ACTION_PROGRAM and str(v.get("command", "")).strip():
                                commands.append((prof, k, str(v.get("command", "")).strip()))
            return {
                "kind": "full_backup",
                "source_profile": "",
                "configured_keys": active_count,
                "commands": commands,
                "raw": raw,
            }

        raise ValueError(
            "Unbekanntes Dateiformat: Es wurden weder 'profiles' noch 'bindings' gefunden."
        )

    def import_from_file(
        self, src_path: Path, target_profile: str | None = None
    ) -> Tuple[str, str]:
        """Import either a single profile (into target_profile) or a full backup and save."""
        info = self.inspect_import_file(src_path)
        raw = info["raw"]

        if info["kind"] == "single_profile":
            dest_prof = target_profile if target_profile in PROFILES else self.active_profile
            bindings = raw.get("bindings", {})
            for g_key in ALL_G_KEYS:
                raw_b = bindings.get(g_key)
                if isinstance(raw_b, dict):
                    self.set_binding(dest_prof, g_key, raw_b)
                else:
                    self.set_binding(dest_prof, g_key, default_key_binding())
            self.save()
            return (
                "single_profile",
                tr(
                    "Profil nach {dest} importiert ({count} belegte Tasten).",
                    dest=dest_prof,
                    count=info["configured_keys"],
                ),
            )

        self.data = normalize_config(raw)
        self.save()
        return (
            "full_backup",
            tr(
                "Komplettes Backup importiert ({count} belegte Tasten in M1–M3).",
                count=info["configured_keys"],
            ),
        )
