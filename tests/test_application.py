"""Application failure recovery with temporary preferences and no GTK windows."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from mandelbot.application import MandelbotApplication
from mandelbot.config import Settings, load_settings, save_settings
from mandelbot.integration import autostart_path, write_autostart


class ApplicationTests(unittest.TestCase):
    def test_failed_login_update_preserves_preferences_and_watcher(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}):
            old = Settings(automatic=True, autostart=True)
            save_settings(old)
            autostart_path().mkdir(parents=True)
            app = MandelbotApplication()
            app.settings, app.watcher = old, Mock()
            complete = Mock()

            app.save_preferences(Settings(), complete)

            self.assertEqual(load_settings(), old)
            self.assertEqual(app.settings, old)
            app.watcher.close.assert_not_called()
            self.assertIsInstance(complete.call_args.args[0], OSError)

    def test_failed_settings_commit_restores_login_entry(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}):
            old = Settings(automatic=True, autostart=True)
            save_settings(old)
            write_autostart(True)
            login_entry = autostart_path().read_bytes()
            app = MandelbotApplication()
            app.settings, app.watcher = old, Mock()
            complete = Mock()

            with patch('mandelbot.application.save_settings', side_effect=OSError('write failed')):
                app.save_preferences(Settings(), complete)

            self.assertEqual(load_settings(), old)
            self.assertEqual(autostart_path().read_bytes(), login_entry)
            app.watcher.close.assert_not_called()
            self.assertIsInstance(complete.call_args.args[0], OSError)

    def test_failed_watcher_start_still_shows_settings(self):
        app = MandelbotApplication()
        with patch('mandelbot.application.load_settings', return_value=Settings(automatic=True)), \
                patch('mandelbot.application.SettingsWindow') as window, \
                patch.object(app, 'start_watcher', side_effect=RuntimeError('watcher unavailable')), \
                patch.object(app, 'report_error') as report:
            app.do_activate()
        window.return_value.present.assert_called_once()
        report.assert_called_once()

    def test_late_desktop_reply_cannot_reenable_automatic_mode(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}):
            app = MandelbotApplication()
            app.desktop = Mock()
            first, second = Mock(), Mock()
            app.save_preferences(Settings(automatic=True), first)
            reply, = app.desktop.blocked.call_args.args

            newer = Settings(palette="Ocean")
            app.save_preferences(newer, second)
            reply(False, None)

            self.assertEqual(load_settings(), newer)
            self.assertIsNone(app.watcher)
            second.assert_called_once_with(None)
            self.assertIsInstance(first.call_args.args[0], RuntimeError)
