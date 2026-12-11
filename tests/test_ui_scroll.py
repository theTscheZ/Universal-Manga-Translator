"""Scrollbars only reserve space when Tk reports actual overflow."""

from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator.ui_widgets import AutoScrollbar


class AutoScrollbarTests(TestCase):
    def test_autohide_and_restore_saved_grid_slot(self):
        bar = object.__new__(AutoScrollbar)
        bar.winfo_manager = Mock(side_effect=["grid", "", "", "grid"])
        bar.grid_remove = Mock()
        bar.grid = Mock()
        with patch("manga_translator.ui_widgets.ttk.Scrollbar.set") as thumb:
            bar.set("0.0", "1.0")
            bar.set("0.0", "0.9999999")
            bar.set("0.0", "0.8")
            bar.set("0.2", "1.0")
        bar.grid_remove.assert_called_once_with()
        bar.grid.assert_called_once_with()
        self.assertEqual(thumb.call_count, 4)
