"""Automated unit and GUI smoke tests for Logitech G105 Manager."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from g105_manager import (
    MODEL_AUTO,
    MODEL_G105,
    MODEL_G15_V2,
    MODEL_G510,
    PID_G105,
    PID_G15_V2_GKEYS,
    PID_G510_NO_AUDIO,
)
from g105_manager.actions import (
    PROGRAM_PRESETS,
    ActionExecutor,
    discover_installed_desktop_apps,
    parse_command_args,
)
from g105_manager.config import (
    ACTION_MACRO,
    ACTION_NONE,
    ACTION_PROGRAM,
    ACTION_TEXT,
    ALL_G_KEYS,
    G_KEYS,
    PASTE_CLIPBOARD_CTRL_SHIFT_V,
    PASTE_CLIPBOARD_CTRL_V,
    PROFILES,
    ConfigManager,
    g_keys_for_model,
)
from g105_manager.g15_lcd import (
    LCD_PACKET_SIZE,
    LCD_PAGE_CLOCK,
    LCD_PAGE_MEDIA,
    LCD_PAGE_PROFILE,
    LCD_PAGE_STOPWATCH,
    LCD_PAGE_SYSTEM,
    G15LcdController,
    LcdCanvas,
)
from g105_manager.macro_recorder import (
    MR_STATE_ARMED,
    MR_STATE_IDLE,
    MR_STATE_RECORDING,
    MacroRecordController,
    format_macro_summary,
)
from g105_manager.media import MediaController, MediaState
from g105_manager.hid_device import (
    EV_KEY,
    G105ReportParser,
    parse_evdev_event,
    parse_evdev_event_full,
)
from g105_manager.sysstats import (
    SystemStatsCollector,
    list_network_interfaces,
    read_system_volume,
)


class TestConfigManager(unittest.TestCase):
    def test_defaults_and_roundtrip_unicode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "g105-manager" / "config.json"
            mgr = ConfigManager(path=cfg_path)
            self.assertEqual(mgr.active_profile, "M1")
            for prof in PROFILES:
                for g_key in G_KEYS:
                    self.assertEqual(mgr.get_binding(prof, g_key)["type"], ACTION_NONE)

            mgr.active_profile = "M2"
            mgr.set_binding(
                "M2",
                "G1",
                {
                    "label": "Grußformel",
                    "type": ACTION_TEXT,
                    "text": "Mit freundlichen Grüßen,\nÄÖÜ äöü ß €!",
                    "paste_mode": PASTE_CLIPBOARD_CTRL_V,
                },
            )
            mgr.set_binding(
                "M2",
                "G3",
                {
                    "label": "Terminal",
                    "type": ACTION_PROGRAM,
                    "command": "gnome-terminal --working-directory=~",
                },
            )
            mgr.save()
            self.assertTrue(cfg_path.is_file())
            self.assertEqual(cfg_path.stat().st_mode & 0o777, 0o600)

            reloaded = ConfigManager(path=cfg_path)
            self.assertEqual(reloaded.active_profile, "M2")
            g1 = reloaded.get_binding("M2", "G1")
            self.assertEqual(g1["type"], ACTION_TEXT)
            self.assertEqual(g1["text"], "Mit freundlichen Grüßen,\nÄÖÜ äöü ß €!")
            g3 = reloaded.get_binding("M2", "G3")
            self.assertEqual(g3["type"], ACTION_PROGRAM)
            self.assertEqual(g3["command"], "gnome-terminal --working-directory=~")

    def test_corrupt_json_recovers_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text("{invalid json", encoding="utf-8")
            mgr = ConfigManager(path=cfg_path)
            self.assertEqual(mgr.active_profile, "M1")
            self.assertIn("G6", mgr.data["profiles"]["M3"])

    def test_export_and_import_single_profile_and_full_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_mgr = ConfigManager(path=tmp_dir / "src.json")
            src_mgr.keyboard_model = MODEL_G510
            src_mgr.active_profile = "M1"
            src_mgr.lcd["invert"] = True
            src_mgr.set_binding(
                "M1",
                "G1",
                {"label": "Gruß", "type": ACTION_TEXT, "text": "Hallo ÄÖÜß!"},
            )
            src_mgr.set_binding(
                "M1",
                "G18",
                {"label": "Rechner", "type": ACTION_PROGRAM, "command": "gnome-calculator"},
            )
            src_mgr.set_binding(
                "M2",
                "G2",
                {"label": "Browser", "type": ACTION_PROGRAM, "command": "firefox"},
            )

            # 1. Single-profile export (M1) -> inspect lists commands -> import into M3
            single_file = tmp_dir / "m1.json"
            src_mgr.export_single_profile("M1", single_file)
            inspected = ConfigManager.inspect_import_file(single_file)
            self.assertEqual(inspected["commands"], [("M1", "G18", "gnome-calculator")])

            dst_mgr = ConfigManager(path=tmp_dir / "dst.json")
            dst_mgr.set_binding(
                "M1", "G1", {"label": "Bleibt", "type": ACTION_PROGRAM, "command": "gedit"}
            )
            kind, msg = dst_mgr.import_from_file(single_file, target_profile="M3")
            self.assertEqual(kind, "single_profile")
            self.assertIn("M3", msg)
            self.assertEqual(dst_mgr.get_binding("M3", "G1")["text"], "Hallo ÄÖÜß!")
            self.assertEqual(dst_mgr.get_binding("M3", "G18")["command"], "gnome-calculator")
            # M1 in destination must remain untouched
            self.assertEqual(dst_mgr.get_binding("M1", "G1")["command"], "gedit")

            # 2. Full backup export -> import into fresh config
            backup_file = tmp_dir / "full.json"
            src_mgr.export_full_backup(backup_file)
            fresh_mgr = ConfigManager(path=tmp_dir / "fresh.json")
            kind2, _ = fresh_mgr.import_from_file(backup_file)
            self.assertEqual(kind2, "full_backup")
            self.assertEqual(fresh_mgr.keyboard_model, MODEL_G510)
            self.assertTrue(fresh_mgr.lcd["invert"])
            self.assertEqual(fresh_mgr.get_binding("M2", "G2")["command"], "firefox")
            self.assertEqual(fresh_mgr.get_binding("M1", "G18")["command"], "gnome-calculator")

            # 3. Invalid JSON rejected cleanly
            bad_file = tmp_dir / "bad.json"
            bad_file.write_text('{"foo": "bar"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                fresh_mgr.import_from_file(bad_file)


class TestG105ReportParser(unittest.TestCase):
    def test_single_keys_and_rising_edge(self) -> None:
        parser = G105ReportParser()

        # Press G1
        self.assertEqual(parser.feed(bytes([0x03, 0x01, 0x00])), (["G1"], []))
        # Still held -> must not re-fire
        self.assertEqual(parser.feed(bytes([0x03, 0x01, 0x00])), ([], []))
        # Press G6 while G1 still held -> only G6 fires
        self.assertEqual(parser.feed(bytes([0x03, 0x21, 0x00])), (["G6"], []))
        # Release all
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x00])), ([], []))
        # Press G1 again -> fires again
        self.assertEqual(parser.feed(bytes([0x03, 0x01, 0x00])), (["G1"], []))

    def test_m_keys_and_all_g_keys(self) -> None:
        parser = G105ReportParser()
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x01])), ([], ["M1"]))
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x00])), ([], []))
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x02])), ([], ["M2"]))
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x00])), ([], []))
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x04])), ([], ["M3"]))
        self.assertEqual(parser.feed(bytes([0x03, 0x00, 0x00])), ([], []))
        self.assertEqual(
            parser.feed(bytes([0x03, 0x3F, 0x08])),
            (["G1", "G2", "G3", "G4", "G5", "G6"], ["MR"]),
        )

    def test_ignores_unrelated_reports(self) -> None:
        parser = G105ReportParser(product_id=PID_G105)
        self.assertEqual(parser.feed(bytes([0x01, 0x01, 0x00])), ([], []))
        self.assertEqual(parser.feed(bytes([0x03, 0x01])), ([], []))
        self.assertEqual(parser.feed(b""), ([], []))

    def test_g15_v2_hidraw_report_0x02(self) -> None:
        parser = G105ReportParser(product_id=PID_G15_V2_GKEYS)
        # G1 (0x01) + M1 (0x40) in byte 1
        self.assertEqual(parser.feed(bytes([0x02, 0x41, 0x00, 0x00, 0x00])), (["G1"], ["M1"]))
        # Held -> no repeat
        self.assertEqual(parser.feed(bytes([0x02, 0x41, 0x00, 0x00, 0x00])), ([], []))
        # Release all
        self.assertEqual(parser.feed(bytes([0x02, 0x00, 0x00, 0x00, 0x00])), ([], []))
        # G6 (0x20) + M2 (0x80) in byte 1, M3 (0x20) in byte 2
        self.assertEqual(
            parser.feed(bytes([0x02, 0xA0, 0x20, 0x00, 0x00])),
            (["G6"], ["M2", "M3"]),
        )

    def test_g15_evdev_hid_lg_g15_events(self) -> None:
        import struct

        # KEY_MACRO1 (0x290) press -> G1
        ev_g1_down = struct.pack("llHHi", 0, 0, EV_KEY, 0x290, 1)
        self.assertEqual(parse_evdev_event(ev_g1_down), (["G1"], []))
        # KEY_MACRO1 release -> ignored
        ev_g1_up = struct.pack("llHHi", 0, 0, EV_KEY, 0x290, 0)
        self.assertEqual(parse_evdev_event(ev_g1_up), ([], []))
        # KEY_MACRO6 (0x295) press -> G6
        ev_g6_down = struct.pack("llHHi", 0, 0, EV_KEY, 0x295, 1)
        self.assertEqual(parse_evdev_event(ev_g6_down), (["G6"], []))
        # KEY_MACRO_PRESET2 (0x2b4) press -> M2
        ev_m2_down = struct.pack("llHHi", 0, 0, EV_KEY, 0x2B4, 1)
        self.assertEqual(parse_evdev_event(ev_m2_down), ([], ["M2"]))
        # KEY_KBD_LCD_MENU1 (0x2b8) press -> LCD1
        ev_lcd1_down = struct.pack("llHHi", 0, 0, EV_KEY, 0x2B8, 1)
        self.assertEqual(parse_evdev_event_full(ev_lcd1_down), ([], [], ["LCD1"]))
        # KEY_MACRO18 (0x2a1) press -> G18 (Logitech G510 / G15 v1)
        ev_g18_down = struct.pack("llHHi", 0, 0, EV_KEY, 0x2A1, 1)
        self.assertEqual(parse_evdev_event_full(ev_g18_down), (["G18"], [], []))

    def test_keyboard_model_gkey_counts(self) -> None:
        self.assertEqual(len(g_keys_for_model(MODEL_G105)), 6)
        self.assertEqual(len(g_keys_for_model(MODEL_G15_V2)), 6)
        self.assertEqual(len(g_keys_for_model(MODEL_G510)), 18)
        self.assertEqual(len(g_keys_for_model(MODEL_AUTO, PID_G510_NO_AUDIO)), 18)
        self.assertEqual(len(g_keys_for_model(MODEL_AUTO, PID_G15_V2_GKEYS)), 6)

    def test_g105_all_leds_test_feature_report(self) -> None:
        from g105_manager.hid_device import G105HidConnection

        conn = G105HidConnection()
        with mock.patch.object(
            G105HidConnection, "_has_g15_sysfs_leds", return_value=False
        ), mock.patch.object(
            conn, "send_feature_report", return_value=True
        ) as m_feat:
            ok, ok_names, failed_names = conn.set_all_leds(True)
            self.assertTrue(ok)
            self.assertEqual(ok_names, ["M1", "M2", "M3", "MR"])
            self.assertEqual(failed_names, [])
            m_feat.assert_called_once_with(bytes([0x06, 0x0F]))

            m_feat.reset_mock()
            self.assertTrue(conn.set_profile_led("M1"))
            m_feat.assert_called_once_with(bytes([0x06, 0x01]))

            m_feat.reset_mock()
            self.assertTrue(conn.disable_default_gkey_mapping())
            m_feat.assert_called_once_with(bytes([0x08, 0, 0, 0, 0, 0, 0]))


class TestG15Lcd(unittest.TestCase):
    def test_canvas_992_byte_packet_and_invert(self) -> None:
        c = LcdCanvas()
        c.set_pixel(0, 0, True)   # page 0, col 0, bit 0 -> 0x01
        c.set_pixel(0, 7, True)   # page 0, col 0, bit 7 -> 0x80
        c.set_pixel(159, 42, True)  # page 5, col 159, bit 2 -> 0x04
        pkt = c.to_g15_packet(invert=False)
        self.assertEqual(len(pkt), LCD_PACKET_SIZE)
        self.assertEqual(pkt[0], 0x03)
        self.assertEqual(pkt[32], 0x81)
        self.assertEqual(pkt[32 + 5 * 160 + 159], 0x04)

        inv = c.to_g15_packet(invert=True)
        self.assertEqual(inv[0], 0x03)
        self.assertEqual(inv[32], 0x7E)

    def test_controller_page_cycling_and_volume_overlay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(path=Path(tmp) / "config.json")
            ctrl = G15LcdController(get_config=lambda: cfg.data)
            self.assertEqual(ctrl.current_page, LCD_PAGE_SYSTEM)

            # Cycle with physical LCD1 button
            ctrl.handle_lcd_button("LCD1")
            self.assertEqual(ctrl.current_page, LCD_PAGE_PROFILE)
            ctrl.handle_lcd_button("LCD1")
            self.assertEqual(ctrl.current_page, LCD_PAGE_CLOCK)
            ctrl.handle_lcd_button("LCD1")
            self.assertEqual(ctrl.current_page, LCD_PAGE_STOPWATCH)
            ctrl.handle_lcd_button("LCD1")
            self.assertEqual(ctrl.current_page, LCD_PAGE_MEDIA)
            ctrl.handle_lcd_button("LCD1")
            self.assertEqual(ctrl.current_page, LCD_PAGE_SYSTEM)

            # Disable profile page -> LCD1 skips straight to clock
            cfg.lcd["pages"][LCD_PAGE_PROFILE] = False
            ctrl.handle_lcd_button("LCD1")
            self.assertEqual(ctrl.current_page, LCD_PAGE_CLOCK)

            # Test Stopwatch & Timer 4 softkeys (LCD2..LCD5)
            ctrl.set_page(LCD_PAGE_STOPWATCH)
            self.assertEqual(ctrl.current_softkey_labels(), ("START", "RUNDE", "RESET", "TIMER"))
            ctrl.handle_lcd_button("LCD2")  # Start
            self.assertEqual(ctrl.current_softkey_labels()[0], "STOP")
            ctrl.handle_lcd_button("LCD3")  # Lap
            ctrl.handle_lcd_button("LCD4")  # Reset
            self.assertEqual(ctrl.current_softkey_labels()[0], "START")
            ctrl.handle_lcd_button("LCD5")  # Switch to Countdown Timer
            self.assertEqual(ctrl.current_softkey_labels(), ("START", "+1m", "RESET", "STOPP"))
            ctrl.handle_lcd_button("LCD3")  # +1m
            sw_canvas, sw_title = ctrl.render_current_frame()
            self.assertEqual(sw_title, "Stoppuhr & Timer")
            self.assertEqual(len(sw_canvas.to_g15_packet()), LCD_PACKET_SIZE)

            # Trigger volume bar overlay and verify rendering
            ctrl.trigger_volume_overlay(percent=65, muted=False)
            canvas, title = ctrl.render_current_frame()
            self.assertEqual(title, "Lautstärke")
            self.assertEqual(len(canvas.to_g15_packet()), LCD_PACKET_SIZE)

            # System stats collector runs cleanly on Linux (auto & specific interface)
            ifaces = list_network_interfaces()
            self.assertIsInstance(ifaces, list)
            collector = SystemStatsCollector()
            stats = collector.sample(net_interface=ifaces[0] if ifaces else "auto")
            self.assertGreaterEqual(stats.ram_used_pct, 0.0)
            vol, _ = read_system_volume()
            if vol is not None:
                self.assertGreaterEqual(vol, 0)

    def test_media_page_softkeys_and_history(self) -> None:
        mc = MediaController()
        # Track 1 -> Track 2 -> Previous -> Track 1 (gives both prev and next history!)
        self.assertEqual(mc._update_history("t1", "Song Eins"), ("", ""))
        self.assertEqual(mc._update_history("t2", "Song Zwei"), ("Song Eins", ""))
        mc._last_action = "previous"
        self.assertEqual(mc._update_history("t1", "Song Eins"), ("", "Song Zwei"))

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(path=Path(tmp) / "config.json")
            ctrl = G15LcdController(get_config=lambda: cfg.data)
            ctrl.set_page(LCD_PAGE_MEDIA)
            ctrl._last_media = MediaState(
                available=True,
                player_name="SPOTIFY",
                status="Playing",
                title="Bohemian Rhapsody",
                artist="Queen",
                position_s=84,
                length_s=354,
                prev_title="Don't Stop Me Now",
                next_title="Another One Bites the Dust",
            )
            ctrl._last_media_ts = __import__("time").monotonic()
            self.assertEqual(ctrl.current_softkey_labels(), ("PAUSE", "STOP", "<<", ">>"))

            with mock.patch.object(
                ctrl._media_controller, "play_pause", return_value=(True, "SPOTIFY: Play/Pause")
            ) as m_pp, mock.patch.object(
                ctrl._media_controller, "stop", return_value=(True, "SPOTIFY: Stopp")
            ) as m_stop, mock.patch.object(
                ctrl._media_controller, "previous_track", return_value=(True, "SPOTIFY: Vorheriger Titel")
            ) as m_prev, mock.patch.object(
                ctrl._media_controller, "next_track", return_value=(True, "SPOTIFY: Nächster Titel")
            ) as m_next:
                ctrl.handle_lcd_button("LCD2")
                ctrl.handle_lcd_button("LCD3")
                ctrl.handle_lcd_button("LCD4")
                ctrl.handle_lcd_button("LCD5")
                m_pp.assert_called_once()
                m_stop.assert_called_once()
                m_prev.assert_called_once()
                m_next.assert_called_once()

            c = LcdCanvas()
            ctrl._draw_media_page(c, ctrl._last_media)
            self.assertEqual(len(c.to_g15_packet()), LCD_PACKET_SIZE)


class TestActions(unittest.TestCase):
    def test_parse_command_args(self) -> None:
        self.assertEqual(parse_command_args("echo 'Hallo Welt'"), ["echo", "Hallo Welt"])
        self.assertEqual(parse_command_args("   "), [])
        home_expanded = parse_command_args("~/test.sh")
        self.assertEqual(home_expanded, [os.path.expanduser("~/test.sh")])

    def test_launch_program_success_and_missing(self) -> None:
        executor = ActionExecutor()
        try:
            ok, msg = executor.launch_program("/bin/true")
            self.assertTrue(ok, msg)

            ok2, msg2 = executor.launch_program("/nonexistent/binary_xyz_12345")
            self.assertFalse(ok2)
            self.assertIn("nicht gefunden", msg2)

            # Built-in presets: @browser, @mail, @show-desktop
            self.assertGreaterEqual(len(PROGRAM_PRESETS), 7)
            with mock.patch.object(
                executor, "_launch_default_mime_app", return_value=(True, "Standard-Browser gestartet")
            ) as m_mime:
                ok_b, _ = executor.launch_program("@browser")
                self.assertTrue(ok_b)
                m_mime.assert_called_once()

            with mock.patch.object(
                executor.uinput, "send_show_desktop", return_value=True
            ) as m_desk:
                with mock.patch("g105_manager.actions.is_wayland_session", return_value=True):
                    ok_d, msg_d = executor.launch_program("@show-desktop")
                    self.assertTrue(ok_d, msg_d)
                    m_desk.assert_called_once()

            # Cross-distro preset fallback (e.g. KDE kcalc when gnome-calculator absent)
            with mock.patch(
                "g105_manager.actions.shutil.which",
                side_effect=lambda name: "/usr/bin/kcalc" if name == "kcalc" else None,
            ), mock.patch("g105_manager.actions.subprocess.Popen") as m_popen:
                ok_c, msg_c = executor.launch_program("@calculator")
                self.assertTrue(ok_c, msg_c)
                self.assertIn("kcalc", msg_c)
                m_popen.assert_called_once()

            # Installed desktop apps discovery finds apps on Linux
            apps = discover_installed_desktop_apps()
            self.assertIsInstance(apps, list)
            self.assertGreater(len(apps), 0)
        finally:
            executor.close()

    def test_insert_text_clipboard_flow(self) -> None:
        clip_store = {"text": "Alter Inhalt"}
        executor = ActionExecutor(
            qt_set_clipboard=lambda t: clip_store.__setitem__("text", t),
            qt_get_clipboard=lambda: clip_store["text"],
        )
        try:
            with mock.patch.object(
                executor.clipboard, "set_text", return_value=(True, "xclip")
            ) as mock_set, mock.patch.object(
                executor.clipboard, "get_text", return_value="Alter Inhalt"
            ), mock.patch.object(
                executor, "_trigger_paste_shortcut", return_value=(True, "uinput")
            ) as mock_paste:
                ok, msg = executor.execute(
                    {
                        "type": ACTION_TEXT,
                        "text": "Zeile 1\nZeile 2 mit Umlauten: äöüß",
                        "paste_mode": PASTE_CLIPBOARD_CTRL_SHIFT_V,
                    },
                    {"restore_clipboard": False, "paste_delay_ms": 0},
                )
                self.assertTrue(ok, msg)
                mock_set.assert_called_once_with("Zeile 1\nZeile 2 mit Umlauten: äöüß")
                mock_paste.assert_called_once_with(with_shift=True)
                self.assertIn("Strg+Umschalt+V", msg)
        finally:
            executor.close()


class TestGuiSmoke(unittest.TestCase):
    def test_mainwindow_profiles_and_saving(self) -> None:
        from g105_manager.gui import G105MainWindow
        from g105_manager.qt_compat import QT_API, QApplication

        self.assertIn(QT_API, ("PyQt5", "PyQt6"))
        app = QApplication.instance() or QApplication(sys.argv)
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = ConfigManager(path=cfg_path)
            win = G105MainWindow(cfg)
            try:
                # Edit G1 in M1
                card_g1 = win.key_cards["G1"]
                card_g1.label_edit.setText("Firefox")
                idx_prog = card_g1.mode_combo.findData(ACTION_PROGRAM)
                card_g1.mode_combo.setCurrentIndex(idx_prog)
                card_g1.command_edit.setText("firefox https://zorin.com")

                # Switch profile via hardware M2 signal
                win._on_hardware_m_key("M2")
                self.assertEqual(cfg.active_profile, "M2")

                # Edit G2 in M2
                card_g2 = win.key_cards["G2"]
                idx_text = card_g2.mode_combo.findData(ACTION_TEXT)
                card_g2.mode_combo.setCurrentIndex(idx_text)
                card_g2.text_edit.setPlainText("Hallo Zorin OS!\nUmlaute: äöüß")

                # Switch to G510 (18 G-keys) and edit G18 in M2
                win.select_keyboard_model(MODEL_G510)
                self.assertEqual(len(win._active_g_keys()), 18)
                card_g18 = win.key_cards["G18"]
                idx_prog2 = card_g18.mode_combo.findData(ACTION_PROGRAM)
                card_g18.mode_combo.setCurrentIndex(idx_prog2)
                card_g18.command_edit.setText("gnome-calculator")

                win._save_config_explicit()
                saved = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["keyboard_model"], MODEL_G510)
                self.assertEqual(saved["active_profile"], "M2")
                self.assertEqual(
                    saved["profiles"]["M1"]["G1"]["command"],
                    "firefox https://zorin.com",
                )
                self.assertEqual(
                    saved["profiles"]["M2"]["G2"]["text"],
                    "Hallo Zorin OS!\nUmlaute: äöüß",
                )
                self.assertEqual(
                    saved["profiles"]["M2"]["G18"]["command"],
                    "gnome-calculator",
                )
            finally:
                win._is_quitting = True
                win._shutdown()
                win.close()
                app.processEvents()


class TestMacroRecorder(unittest.TestCase):
    def test_format_macro_summary_chords_and_sequence(self) -> None:
        ctrl_c = [
            {"code": 29, "down": True, "delay_ms": 0},
            {"code": 46, "down": True, "delay_ms": 15},
            {"code": 46, "down": False, "delay_ms": 30},
            {"code": 29, "down": False, "delay_ms": 10},
        ]
        self.assertEqual(format_macro_summary(ctrl_c), "Strg + C")

        seq = [
            {"code": 17, "down": True, "delay_ms": 0},
            {"code": 17, "down": False, "delay_ms": 20},
            {"code": 57, "down": True, "delay_ms": 40},
            {"code": 57, "down": False, "delay_ms": 20},
        ]
        self.assertEqual(format_macro_summary(seq), "W → Leertaste")

    def test_mr_state_machine_full_multi_macro_cycle(self) -> None:
        led_states: list[bool] = []
        saved_macros: list[tuple[str, list[dict]]] = []

        ctrl = MacroRecordController(
            set_mr_led=lambda on: led_states.append(on),
            on_state_changed=lambda st, gk, msg: None,
            on_macro_recorded=lambda gk, evs: saved_macros.append((gk, evs)),
        )
        ctrl.BLINK_INTERVAL_S = 0.04
        sample_events = [
            {"code": 29, "down": True, "delay_ms": 0},
            {"code": 46, "down": True, "delay_ms": 10},
            {"code": 46, "down": False, "delay_ms": 10},
            {"code": 29, "down": False, "delay_ms": 10},
        ]
        try:
            self.assertEqual(ctrl.state, MR_STATE_IDLE)

            # 1. Press MR -> ARMED (MR LED solid ON)
            ctrl.handle_mr_pressed()
            self.assertEqual(ctrl.state, MR_STATE_ARMED)
            self.assertIs(led_states[-1], True)

            # 2. Press G1 -> RECORDING (MR LED starts blinking)
            with mock.patch.object(ctrl._recorder, "start", return_value=1), mock.patch.object(
                ctrl._recorder, "stop", return_value=sample_events
            ):
                self.assertTrue(ctrl.handle_g_key_in_mr_mode("G1"))
                self.assertEqual(ctrl.state, MR_STATE_RECORDING)
                self.assertEqual(ctrl.target_g_key, "G1")
                __import__("time").sleep(0.10)

                # 3. Press MR -> saves G1 macro and returns to ARMED (MR LED solid ON!)
                ctrl.handle_mr_pressed()
                self.assertEqual(ctrl.state, MR_STATE_ARMED)
                self.assertIs(led_states[-1], True)
                self.assertEqual(len(saved_macros), 1)
                self.assertEqual(saved_macros[0][0], "G1")

                # 4. Press G6 immediately -> RECORDING second macro
                self.assertTrue(ctrl.handle_g_key_in_mr_mode("G6"))
                self.assertEqual(ctrl.state, MR_STATE_RECORDING)
                self.assertEqual(ctrl.target_g_key, "G6")

                # 5. Press MR -> saves G6 and returns to ARMED (solid ON)
                ctrl.handle_mr_pressed()
                self.assertEqual(ctrl.state, MR_STATE_ARMED)
                self.assertIs(led_states[-1], True)
                self.assertEqual(len(saved_macros), 2)
                self.assertEqual(saved_macros[1][0], "G6")

            # 6. Press MR once more in ARMED -> exits to IDLE (MR LED OFF)
            ctrl.handle_mr_pressed()
            self.assertEqual(ctrl.state, MR_STATE_IDLE)
            self.assertIs(led_states[-1], False)
        finally:
            ctrl.shutdown()

    def test_mr_no_evdev_permission_flashes_and_exits(self) -> None:
        messages: list[str] = []
        ctrl = MacroRecordController(
            set_mr_led=lambda on: None,
            on_state_changed=lambda st, gk, msg: messages.append(msg),
            on_macro_recorded=lambda gk, evs: None,
        )
        try:
            ctrl.handle_mr_pressed()
            self.assertEqual(ctrl.state, MR_STATE_ARMED)
            with mock.patch.object(ctrl._recorder, "start", return_value=0):
                self.assertTrue(ctrl.handle_g_key_in_mr_mode("G1"))
            self.assertEqual(ctrl.state, MR_STATE_IDLE)
            self.assertTrue(any(m.startswith("FEHLER:") for m in messages))
        finally:
            ctrl.shutdown()

    def test_udev_rule_priority_before_73_seat_late(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        rule_70 = repo_root / "udev" / "70-logitech-g105.rules"
        rule_99 = repo_root / "udev" / "99-logitech-g105.rules"
        self.assertTrue(rule_70.is_file())
        self.assertFalse(rule_99.exists())
        text = rule_70.read_text(encoding="utf-8")
        self.assertIn('TAG+="uaccess"', text)
        self.assertIn("c248", text)

    def test_macro_playback_and_config_roundtrip(self) -> None:
        events = [
            {"code": 29, "down": True, "delay_ms": 0},
            {"code": 46, "down": True, "delay_ms": 12},
            {"code": 46, "down": False, "delay_ms": 12},
            {"code": 29, "down": False, "delay_ms": 12},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(path=Path(tmp) / "config.json")
            cfg.set_binding(
                "M1",
                "G1",
                {"type": ACTION_MACRO, "macro_events": events, "macro_use_delays": True},
            )
            cfg.save()
            reloaded = ConfigManager(path=Path(tmp) / "config.json")
            b = reloaded.get_binding("M1", "G1")
            self.assertEqual(b["type"], ACTION_MACRO)
            self.assertEqual(b["macro_events"], events)
            self.assertTrue(b["macro_use_delays"])

        executor = ActionExecutor()
        try:
            with mock.patch.object(
                executor.uinput, "play_macro_events", return_value=True
            ) as m_play:
                ok, msg = executor.execute(b)
                self.assertTrue(ok, msg)
                self.assertIn("Strg + C", msg)
                m_play.assert_called_once_with(events, use_delays=True)
        finally:
            executor.close()

    def test_macro_default_1to1_timing_and_long_delays(self) -> None:
        from g105_manager.config import default_key_binding, normalize_config
        from g105_manager.macro_recorder import macro_total_duration_ms

        # 1. Default binding has 1:1 timing enabled by default
        self.assertTrue(default_key_binding()["macro_use_delays"])

        # 2. 5+ second pauses (e.g. 5200 ms & 12500 ms) are preserved without 5s truncation
        long_events = [
            {"code": 30, "down": True, "delay_ms": 0},       # A down
            {"code": 30, "down": False, "delay_ms": 80},     # A up
            {"code": 48, "down": True, "delay_ms": 5200},    # 5.2s pause -> B down
            {"code": 48, "down": False, "delay_ms": 70},     # B up
            {"code": 46, "down": True, "delay_ms": 12500},   # 12.5s pause -> C down
            {"code": 46, "down": False, "delay_ms": 60},     # C up
        ]
        # Legacy v2 config with macro_use_delays=False auto-migrates to True in v3
        v2_raw = {
            "version": 2,
            "profiles": {
                "M1": {
                    "G1": {
                        "type": ACTION_MACRO,
                        "macro_events": long_events,
                        "macro_use_delays": False,
                    }
                }
            },
        }
        migrated = normalize_config(v2_raw)
        g1 = migrated["profiles"]["M1"]["G1"]
        self.assertEqual(migrated["version"], 3)
        self.assertTrue(g1["macro_use_delays"])
        self.assertEqual(g1["macro_events"][2]["delay_ms"], 5200)
        self.assertEqual(g1["macro_events"][4]["delay_ms"], 12500)
        self.assertEqual(macro_total_duration_ms(g1["macro_events"]), 17910)

        summary_with_pauses = format_macro_summary(g1["macro_events"], show_delays=True)
        self.assertIn("(5,3 s)", summary_with_pauses)
        self.assertIn("(12,6 s)", summary_with_pauses)

        # 3. Verify real playback timing honors recorded pause
        timed_events = [
            {"code": 30, "down": True, "delay_ms": 0},
            {"code": 30, "down": False, "delay_ms": 20},
            {"code": 48, "down": True, "delay_ms": 180},
            {"code": 48, "down": False, "delay_ms": 20},
        ]
        executor = ActionExecutor()
        try:
            executor.uinput._fd = 999  # fake fd since _emit is mocked
            with mock.patch.object(executor.uinput, "_ensure_open", return_value=True), mock.patch.object(
                executor.uinput, "_emit"
            ):
                t0 = __import__("time").monotonic()
                self.assertTrue(executor.uinput.play_macro_events(timed_events))
                elapsed = __import__("time").monotonic() - t0
                self.assertGreaterEqual(elapsed, 0.20)
        finally:
            executor.uinput._fd = None
            executor.close()


class TestI18nAndMrLcd(unittest.TestCase):
    def tearDown(self) -> None:
        from g105_manager.i18n import set_language

        set_language("de")

    def test_zero_missing_english_translations(self) -> None:
        import ast
        from g105_manager import i18n

        i18n.set_language("en")
        pkg_dir = Path(__file__).resolve().parent.parent / "g105_manager"
        missing = []
        for py in sorted(pkg_dir.glob("*.py")):
            if py.name.startswith("i18n"):
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "tr"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    s = node.args[0].value
                    if s not in i18n._EN:
                        missing.append((py.name, node.lineno, s))
        self.assertEqual(missing, [], f"Missing English translations: {missing}")

    def test_mr_lcd_overlay_german_and_english(self) -> None:
        from g105_manager.config import default_config
        from g105_manager.g15_lcd import G15LcdController, LCD_PAGE_STOPWATCH
        from g105_manager.i18n import set_language

        cfg_data = default_config()
        ctrl = G15LcdController(get_config=lambda: cfg_data)

        # German MR armed & recording on M1/G1
        set_language("de")
        ctrl.set_mr_overlay("armed", profile="M1")
        canvas_de, title_de = ctrl.render_current_frame()
        self.assertEqual(title_de, "MAKRO-AUFNAHME AKTIV")
        self.assertEqual(len(canvas_de.to_g15_packet()), 992)

        ctrl.set_mr_overlay("recording", profile="M1", g_key="G1", live_keys="Strg + C", key_count=2)
        _, title_rec_de = ctrl.render_current_frame()
        self.assertEqual(title_rec_de, "Aufnahme: M1/G1")

        # Switch to English -> LCD MR screen, titles & softkeys switch immediately
        set_language("en")
        ctrl.set_mr_overlay("armed", profile="M1")
        _, title_en = ctrl.render_current_frame()
        self.assertEqual(title_en, "MACRO RECORDING ACTIVE")

        ctrl.set_mr_overlay("recording", profile="M1", g_key="G1", live_keys="Ctrl + C", key_count=2)
        _, title_rec_en = ctrl.render_current_frame()
        self.assertEqual(title_rec_en, "Recording: M1/G1")

        ctrl.set_mr_overlay(None)
        ctrl.set_page(LCD_PAGE_STOPWATCH)
        _, sw_title = ctrl.render_current_frame()
        self.assertEqual(sw_title, "Stopwatch & Timer")
        self.assertEqual(ctrl.current_softkey_labels(), ("START", "LAP", "RESET", "TIMER"))

        # Macro key formatting also follows language
        ctrl_c = [
            {"code": 29, "down": True, "delay_ms": 0},
            {"code": 46, "down": True, "delay_ms": 10},
            {"code": 46, "down": False, "delay_ms": 10},
            {"code": 29, "down": False, "delay_ms": 10},
        ]
        self.assertEqual(format_macro_summary(ctrl_c), "Ctrl + C")

    def test_gui_live_language_switch(self) -> None:
        from g105_manager.gui import G105MainWindow
        from g105_manager.qt_compat import QApplication

        app = QApplication.instance() or QApplication(sys.argv)
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = ConfigManager(path=cfg_path)
            cfg.settings["language"] = "de"
            win = G105MainWindow(cfg)
            try:
                self.assertEqual(win.tabs.tabText(2), "Einstellungen")
                idx_en = win.lang_combo.findData("en")
                self.assertGreaterEqual(idx_en, 0)
                win.lang_combo.setCurrentIndex(idx_en)
                self.assertEqual(win.tabs.tabText(2), "Settings")
                self.assertEqual(win.tabs.tabText(0), "G-Keys (G1–G6)")
                saved = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["settings"]["language"], "en")

                idx_de = win.lang_combo.findData("de")
                win.lang_combo.setCurrentIndex(idx_de)
                self.assertEqual(win.tabs.tabText(2), "Einstellungen")
            finally:
                win._is_quitting = True
                win._shutdown()
                win.close()
                app.processEvents()


if __name__ == "__main__":
    unittest.main()
