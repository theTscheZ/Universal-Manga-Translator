import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService


class CloudUITests(TestCase):
    def make_view(self, *, configured=True):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        def stop():
            for callback in root.tk.splitlist(root.tk.call("after", "info")):
                root.tk.call("after", "cancel", callback)
            root.destroy()

        self.addCleanup(stop)
        service = DesktopService(Path(temporary.name) / "queue.sqlite3")
        state = {"configured": configured, "auto_upload": False}
        service.cloud_settings = Mock(side_effect=lambda: dict(state))
        service.set_cloud_auto = Mock(side_effect=lambda value: state.update(auto_upload=value))
        service.save_cloud_settings = Mock(side_effect=lambda values, password, key:
                                           state.update(configured=True, **values))
        service.upload_cloud = Mock(return_value=(1, 0, []))
        service.cloud_statuses = Mock(return_value={1: "Online", 2: ""})
        app = Desktop(root, service)
        root.update_idletasks()
        return root, service, app

    def test_manual_upload_confirms_pdf_only_and_preserves_pdf_open_action(self):
        _, service, app = self.make_view()
        app.show("Bibliothek")
        app.jobs = {
            identifier: {"id": identifier, "token": str(identifier), "status": status, "options": {},
                         "source": "Kapitel.png", "started_at": None}
            for identifier, status in ((1, "completed"), (2, "waiting"))
        }
        app._apply_library_inventory({
            identifier: SimpleNamespace(has_files=True, token=str(identifier), pdf=pdf, rendered=None,
                                        originals=None if pdf else Path("originals"), local_source=None)
            for identifier, pdf in ((1, Path("chapter.pdf")), (2, None))
        }, {1: "Nicht geprüft"})
        app.library_tree.selection_set("1", "2")
        app._library_selection_changed()
        self.assertEqual(app.library_tree.set("1", "cloud"), "Nicht geprüft")
        with patch("manga_translator.desktop.messagebox.askyesno", return_value=False) as confirm:
            app.library_upload_button.invoke()
        self.assertIn("1 fertige PDF", confirm.call_args.args[1])
        self.assertIn("1 ausgewählte Kapitel", confirm.call_args.args[1])
        service.upload_cloud.assert_not_called()
        with (patch("manga_translator.desktop.messagebox.askyesno", return_value=True),
              patch.object(app, "_task") as dispatch):
            app.library_upload_button.invoke()
        self.assertEqual(app.library_tree.set("1", "cloud"), "Wird hochgeladen …")
        app.library_tree.selection_set("1")
        app._library_selection_changed()
        self.assertEqual(str(app.library_open_button.cget("state")), "normal")
        self.assertEqual(str(app.library_upload_button.cget("state")), "disabled")
        action, finished, _ = dispatch.call_args.args
        with patch.object(app, "_refresh_library"):
            finished(action())
        service.upload_cloud.assert_called_once_with((1,))
        self.assertIn("1 hochgeladen", app.status.get())
        service.set_cloud_auto.assert_not_called()

    def test_setup_masks_secrets_and_keeps_auto_off_until_explicit_toggle(self):
        root, service, app = self.make_view(configured=False)
        self.assertFalse(app.cloud_auto.get())
        self.assertEqual(str(app.cloud_auto_switch.cget("state")), "disabled")
        app.cloud_setup_button.invoke()

        def descendants(widget):
            yield widget
            for child in widget.winfo_children():
                yield from descendants(child)

        dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        entries = [w for w in descendants(dialog) if isinstance(w, ttk.Entry)]
        self.assertEqual([bool(w.cget("show")) for w in entries], [False, False, False, True, False, False, True])
        for entry, text in zip(entries, ("https://p.supabase.co", "sb_publishable_fake", "a@example.org",
                                          "fake-password", "private", "fake-id", "fake-app-key")):
            entry.insert(0, text)
        button = next(w for w in descendants(dialog) if isinstance(w, ttk.Button)
                      and w.cget("text") == "Prüfen und speichern")
        with patch.object(app, "_task") as dispatch:
            button.invoke()
        action, finished, _ = dispatch.call_args.args
        finished(action())
        values, password, app_key = service.save_cloud_settings.call_args.args
        self.assertNotIn("password", values)
        self.assertNotIn("app_key", values)
        self.assertEqual((password, app_key), ("fake-password", "fake-app-key"))
        self.assertFalse(app.cloud_auto.get())
        service.set_cloud_auto.assert_not_called()
        app.cloud_auto_switch.invoke()
        self.assertTrue(app.cloud_auto.get())
        service.set_cloud_auto.assert_called_once_with(True)
