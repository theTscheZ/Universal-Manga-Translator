import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator.window_geometry import WindowGeometry, fit_geometry


class WindowPositionTests(TestCase):
    primary = (0, 0, 1920, 1040)
    secondary = (-1600, 50, 0, 900)

    def test_remembers_negative_origin_and_pixel_size(self):
        self.assertEqual(fit_geometry((-1500, 80, 1100, 760),
                                      [self.primary, self.secondary], decoration=(16, 40)),
                         (-1500, 80, 1100, 760))

    def test_lost_monitor_centers_and_clamps_to_current_work_area(self):
        self.assertEqual(fit_geometry((-3200, 80, 2000, 1200), [self.primary], decoration=(16, 40)),
                         (0, 0, 1904, 1000))

    def test_partially_visible_position_is_brought_onto_same_monitor(self):
        self.assertEqual(fit_geometry((1800, 800, 900, 600), [self.primary], decoration=(16, 40)),
                         (1004, 400, 900, 600))

    def test_unusable_state_falls_back_to_default(self):
        for invalid in ("1920x1080+0+0", (0, 0, -1, 200), (0, False, 745, 450), (0, 0, 10**10, 200)):
            with self.subTest(invalid=invalid):
                self.assertEqual(fit_geometry(invalid, [self.primary]), fit_geometry(None, [self.primary]))


class WindowStartupTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "desktop-window.json"
        self.root = Mock()
        self.root.minsize.return_value = (740, 450)
        self.root.winfo_screenwidth.return_value = 1920
        self.root.winfo_screenheight.return_value = 1080

    def test_first_start_requests_window_manager_maximize(self):
        with patch("manga_translator.window_geometry.os.name", "posix"):
            layout = WindowGeometry(self.root, self.path)
            layout.show()
        self.root.state.assert_called_once_with("zoomed")
        self.root.overrideredirect.assert_not_called()
        self.assertNotIn("-fullscreen", [call.args[0] for call in self.root.attributes.call_args_list])

    def test_last_normal_window_round_trip_in_tk(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display not available: {exc}")
        try:
            root.withdraw()
            root.minsize(740, 450)
            self.path.write_text(json.dumps({"maximized": False, "normal": [48, 71, 920, 600]}), encoding="utf-8")
            prefs = self.path.with_name("desktop.json")
            prefs.write_text('{"keep_pages": true}', encoding="utf-8")
            layout = WindowGeometry(root, self.path)
            layout.show()
            root.update()
            self.assertEqual(root.state(), "normal")
            self.assertEqual(root.geometry().split("+")[0], "920x600")
            root.geometry("900x550+93+114")
            root.update()
            layout.close()
            self.assertEqual(json.loads(self.path.read_text()),
                             {"maximized": False, "normal": [93, 114, 900, 550]})
            self.assertEqual(prefs.read_text(), '{"keep_pages": true}')
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass
