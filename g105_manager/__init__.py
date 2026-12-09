"""Logitech G105, G15 & G510 Macro, Profile & LCD Manager for Linux / Zorin OS."""

__app_name__ = "Logitech G-Series Manager"
__version__ = "1.3.2"

VENDOR_ID = 0x046D
PRODUCT_ID = 0xC248  # Logitech G105 (legacy constant)

PID_G105 = 0xC248            # Logitech G105 (6 G-keys, no LCD)
PID_G15_V2_KBD = 0xC226      # Logitech G15 Refresh standard keyboard + media keys
PID_G15_V2_GKEYS = 0xC227    # Logitech G15 Refresh (v2) LCD + 6 G-keys (hid-lg-g15)
PID_G15_V1_GKEYS = 0xC222    # Logitech G15 Original (v1) LCD + 18 G-keys (hid-lg-g15)
PID_G510_NO_AUDIO = 0xC22D   # Logitech G510 / G510s (no audio) LCD + 18 G-keys (hid-lg-g15)
PID_G510_AUDIO = 0xC22E      # Logitech G510 / G510s (with audio) LCD + 18 G-keys (hid-lg-g15)

MODEL_AUTO = "auto"
MODEL_G105 = "g105"
MODEL_G15_V2 = "g15_v2"
MODEL_G15_V1 = "g15_v1"
MODEL_G510 = "g510"

VALID_MODELS = (MODEL_AUTO, MODEL_G105, MODEL_G15_V2, MODEL_G15_V1, MODEL_G510)

MODEL_SPECS = {
    MODEL_AUTO: {
        "name": "Automatisch erkennen",
        "short": "Auto",
        "g_keys": 6,
        "has_lcd": True,
    },
    MODEL_G105: {
        "name": "Logitech G105 (6 G-Tasten)",
        "short": "G105 (6G)",
        "g_keys": 6,
        "has_lcd": False,
    },
    MODEL_G15_V2: {
        "name": "Logitech G15 Refresh / v2 (6 G-Tasten + LCD)",
        "short": "G15 v2 (6G + LCD)",
        "g_keys": 6,
        "has_lcd": True,
    },
    MODEL_G15_V1: {
        "name": "Logitech G15 Original / v1 (18 G-Tasten + LCD)",
        "short": "G15 v1 (18G + LCD)",
        "g_keys": 18,
        "has_lcd": True,
    },
    MODEL_G510: {
        "name": "Logitech G510 / G510s (18 G-Tasten + LCD)",
        "short": "G510 (18G + LCD)",
        "g_keys": 18,
        "has_lcd": True,
    },
}

PID_TO_MODEL = {
    PID_G105: MODEL_G105,
    PID_G15_V2_GKEYS: MODEL_G15_V2,
    PID_G15_V1_GKEYS: MODEL_G15_V1,
    PID_G510_NO_AUDIO: MODEL_G510,
    PID_G510_AUDIO: MODEL_G510,
}

SUPPORTED_GKEY_PIDS = {
    PID_G105: "Logitech G105",
    PID_G15_V2_GKEYS: "Logitech G15 Refresh (v2)",
    PID_G15_V1_GKEYS: "Logitech G15 (v1)",
    PID_G510_NO_AUDIO: "Logitech G510",
    PID_G510_AUDIO: "Logitech G510 (Audio)",
}

LCD_CAPABLE_PIDS = (
    PID_G15_V2_GKEYS,
    PID_G15_V1_GKEYS,
    PID_G510_NO_AUDIO,
    PID_G510_AUDIO,
)

EVDEV_LG_G15_PIDS = LCD_CAPABLE_PIDS
