"""Model catalog and translation sample feedback for the settings page."""

from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator import chatgpt, desktop


def item(model, low=True, hidden=False):
    return {"model": model, "displayName": model.upper(), "hidden": hidden,
            "supportedReasoningEfforts": [{"reasoningEffort": "low" if low else "medium"}]}


class ChatGPTPickerTests(TestCase):
    def test_reads_account_catalog_and_filters_hidden_and_incompatible_models(self):
        with patch.object(chatgpt, "AppServer") as make:
            server = make.return_value.__enter__.return_value
            server.model_options.return_value = (("gpt-6-luna", "GPT-6 Luna"),)
            self.assertEqual(chatgpt.model_options(), (("gpt-6-luna", "GPT-6 Luna"),))
            server.account.assert_called_once()
            server.included_quota.assert_not_called()
            server.respond.assert_not_called()
        server = chatgpt.AppServer()
        server.call = Mock(side_effect=[
            {"data": [item("hidden", hidden=True), item("medium-only", low=False)], "nextCursor": "next"},
            {"data": [item("gpt-6-luna"), item("gpt-6.2-sol")], "nextCursor": None},
        ])
        self.assertEqual(server.model_options(), (("gpt-6-luna", "GPT-6-LUNA"), ("gpt-6.2-sol", "GPT-6.2-SOL")))
        self.assertEqual(server.call.call_args.args[1]["cursor"], "next")

    def test_picker_preserves_existing_model_and_has_no_implicit_save_or_inference(self):
        view = object.__new__(desktop.Desktop)
        view.chatgpt_catalog_loading = False
        for key in ("chatgpt_catalog_button", "chatgpt_catalog_hint", "chatgpt_model",
                    "chatgpt_model_picker", "save_hint", "_task", "_save_settings"):
            setattr(view, key, Mock())
        view.chatgpt_model.get.return_value = "GPT-6 Luna"
        view._load_chatgpt_models()
        self.assertIs(view._task.call_args.args[0], chatgpt.model_options)
        view._task.call_args.args[1]((("gpt-6-luna", "GPT-6 Luna"), ("gpt-6.2-sol", "GPT-6.2 Sol")))
        view.chatgpt_model.set.assert_called_once_with("gpt-6-luna")
        view.chatgpt_model_picker.set_values.assert_called_once_with(
            (("gpt-6-luna", "GPT-6 Luna"), ("gpt-6.2-sol", "GPT-6.2 Sol")))
        view.chatgpt_model.get.return_value = "gpt-6.2-sol"
        self.assertEqual(view._selected_chatgpt_model(), "gpt-6.2-sol")
        view._save_settings.assert_not_called()

    def test_menu_deduplicates_ids_and_does_not_repeat_names_as_ids(self):
        self.assertEqual(desktop._chatgpt_menu_choices((
            ("gpt-5.6-luna", "GPT-5.6-Luna"),
            ("GPT-5.6-LUNA", "Same ID"),
            ("gpt-5.6-luna-preview", "GPT-5.6-Luna"),
            ("gpt-6.2-sol", "GPT-6.2 Sol"),
        )), (
            ("gpt-5.6-luna", "GPT-5.6-Luna"),
            ("gpt-5.6-luna-preview", "GPT-5.6-Luna (gpt-5.6-luna-preview)"),
            ("gpt-6.2-sol", "GPT-6.2 Sol"),
        ))

    def test_install_completion_does_not_set_back_a_model_chosen_in_the_meantime(self):
        view = object.__new__(desktop.Desktop)
        for key in ("model", "model_install", "model_hint", "_save_settings", "_selected_model", "_task"):
            setattr(view, key, Mock())
        view._selected_model.side_effect = ("gemma3:4b", "gemma3:12b")
        view._install_model()
        view._task.call_args.args[1](None)
        view.model.set.assert_not_called()
        view._save_settings.assert_not_called()
        self.assertIn("aktuelle Auswahl bleibt unverändert", view.model_hint.set.call_args.args[0])

    def test_selecting_model_marks_settings_as_unsaved_without_changing_provider(self):
        view = object.__new__(desktop.Desktop)
        view.model, view.save_hint = Mock(), Mock()
        view._chatgpt_model_selected("gpt-6-luna")
        view.save_hint.set.assert_called_once_with("Änderungen noch nicht gespeichert.")
        view.model.set.assert_not_called()

    def test_successful_sample_labels_source_and_translation(self):
        view = object.__new__(desktop.Desktop)
        view._selected_model = Mock(return_value=chatgpt.LABEL)
        view._selected_chatgpt_model = Mock(return_value="gpt-6-luna")
        view.model_hint, view._task = Mock(), Mock()
        view._test_model()
        view._task.call_args.args[1]("Die Laterne brennt noch.")
        message = view.model_hint.set.call_args.args[0]
        self.assertIn("Test erfolgreich · gpt-6-luna", message)
        self.assertIn(chatgpt.TEST_SENTENCE, message)
        self.assertIn("Die Laterne brennt noch.", message)
