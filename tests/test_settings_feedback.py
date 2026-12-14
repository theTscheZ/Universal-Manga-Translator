"""Model readiness and persisted settings are separate signals."""

from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator import desktop, koharu


class SettingsFeedbackTests(TestCase):
    def make_view(self):
        view = object.__new__(desktop.Desktop)
        for key in ("text_detector", "install_detector", "detector_picker", "detector_hint",
                    "status", "events", "save_hint", "service", "library_path", "preferred_lang",
                    "chatgpt_model", "german", "keep_pages", "_selected_model", "_task", "_error"):
            setattr(view, key, Mock())
        view.library_path.get.return_value = "Mangas"
        view.text_detector.get.return_value = koharu.LABEL
        view.chatgpt_model.get.return_value = "GPT-6 Luna"
        view.ocr_reader = Mock()
        view.ocr_reader.get.return_value = "Baberu wenn eingerichtet"
        view.ocr_use_gpu = Mock()
        view.ocr_use_gpu.get.return_value = True
        view.ocr_exhaustive = Mock()
        view.ocr_exhaustive.get.return_value = False
        view.force_text_at_edge = Mock()
        view.force_text_at_edge.get.return_value = True
        view.detector_installing = False
        return view

    def test_detector_progress_and_success_are_inline(self):
        view = self.make_view()
        with patch.object(koharu, "install", side_effect=lambda _, progress: progress("50 MB")):
            view._install_comic_detector()
            self.assertTrue(view.detector_installing)
            self.assertIn("Richte Koharu", view.detector_hint.set.call_args.args[0])
            run, success, _ = view._task.call_args.args
            run()
        view.events.put.assert_called_once_with((view.detector_hint.set, "50 MB"))
        success(None)
        self.assertFalse(view.detector_installing)
        view.detector_picker.configure.assert_called_with(state="normal")
        self.assertEqual(view.save_hint.set.call_args.args[0], "Gespeichert ✓")
        self.assertIn("Auswahl gespeichert", view.detector_hint.set.call_args.args[0])
        self.assertTrue(view.service.save.call_args.args[0]["koharu_detector"])
        self.assertIs(view.service.save.call_args.args[0]["force_text_at_edge"], True)

    def test_install_success_does_not_claim_failed_save(self):
        view = self.make_view()
        view.service.save.side_effect = OSError("Schreibfehler")
        view._install_comic_detector()
        view._task.call_args.args[1](None)
        view.save_hint.set.assert_called_with("Nicht gespeichert.")
        self.assertIn("Auswahl nicht gespeichert", view.detector_hint.set.call_args.args[0])

    def test_edit_and_install_failure_are_distinguishable(self):
        view = self.make_view()
        view._settings_edited()
        view.save_hint.set.assert_called_once_with("Änderungen noch nicht gespeichert.")
        view._install_comic_detector()
        view._task.call_args.args[2]("Downloadfehler")
        self.assertFalse(view.detector_installing)
        self.assertIn("fehlgeschlagen", view.detector_hint.set.call_args.args[0])
        view.service.save.assert_not_called()
