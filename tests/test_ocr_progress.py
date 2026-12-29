"""Immediate OCR preview progress and reset on both completion paths."""

from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator import desktop


class OCRProgressTests(TestCase):
    def make_view(self):
        view = object.__new__(desktop.Desktop)
        view.import_path = Mock()
        view.import_path.get.return_value = "test-page.png"
        view.import_source = Mock()
        view.import_ltr = Mock()
        view.import_ltr.get.return_value = True
        view.import_source.get.return_value = "Automatisch"
        view.service = Mock()
        view.service.settings.return_value = {}
        view.ocr_preview_button = Mock()
        view.ocr_preview_progress = Mock()
        view.ocr_preview_busy = False
        view.status = Mock()
        view.root = Mock()
        view._error = Mock()
        view._task = Mock()
        return view

    def assert_idle(self, view):
        self.assertFalse(view.ocr_preview_busy)
        view.ocr_preview_progress.stop.assert_called_once()
        view.ocr_preview_progress.pack_forget.assert_called_once()
        view.ocr_preview_button.configure.assert_called_with(
            state="normal", text="Texterkennung prüfen")

    def test_feedback_starts_before_worker_and_resets_on_success(self):
        view = self.make_view()

        def dispatch(_action, _success, _failure):
            self.assertTrue(view.ocr_preview_busy)
            view.ocr_preview_progress.start.assert_called_once()
            view.ocr_preview_button.configure.assert_called_with(
                state="disabled", text="Texterkennung läuft …")

        view._task.side_effect = dispatch
        view._preview_ocr()
        view._preview_ocr()
        view._task.assert_called_once()
        with patch.object(desktop.ocr_preview, "show") as show:
            view._task.call_args.args[1](("page", "image", {}))
            show.assert_called_once_with(view.root, "page", "image", {},
                                         assets=desktop.ASSETS, run_task=view._task)
        self.assert_idle(view)

    def test_preview_keeps_direction_selected_before_dispatch(self):
        view = self.make_view()
        view._preview_ocr()
        view.import_ltr.get.return_value = False
        with patch.object(desktop.ocr_preview, "analyze") as analyze:
            view._task.call_args.args[0]()
            self.assertFalse(analyze.call_args.kwargs["right_to_left"])

    def test_feedback_resets_on_worker_failure(self):
        view = self.make_view()
        view._preview_ocr()
        view._task.call_args.args[2]("Testfehler")
        view._error.assert_called_once_with("Testfehler")
        self.assert_idle(view)
