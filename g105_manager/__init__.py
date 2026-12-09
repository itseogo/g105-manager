"""Logitech G105 & G15 Macro & Profile Manager for Linux / Zorin OS."""

__app_name__ = "Logitech G105 / G15 Manager"
__version__ = "1.1.0"

VENDOR_ID = 0x046D
PRODUCT_ID = 0xC248  # Logitech G105 (default legacy constant)

PID_G105 = 0xC248
PID_G15_V2_KBD = 0xC226      # G15 Refresh standard keyboard + media keys
PID_G15_V2_GKEYS = 0xC227    # G15 Refresh LCD + G1–G6 + M1–M3 + MR
PID_G15_V1_GKEYS = 0xC222    # G15 Original LCD + G-keys + M1–M3 + MR

SUPPORTED_GKEY_PIDS = {
    PID_G105: "Logitech G105",
    PID_G15_V2_GKEYS: "Logitech G15 Refresh (v2)",
    PID_G15_V1_GKEYS: "Logitech G15 (v1)",
}
