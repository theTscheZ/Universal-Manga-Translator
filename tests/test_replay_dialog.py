"""Compact test controls and a sized, pointer-relative dialog."""
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest import TestCase
from unittest.mock import patch

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue, job_settings
from manga_translator.replay_dialog import dialog_origin


class PlacementTests(TestCase):
    def test_prefers_the_pointer_and_stays_on_same_monitor(self):
        areas = [(0, 0, 1920, 1040), (-1600, 40, 0, 900)]
        self.assertEqual(dialog_origin((450, 260), (360, 240), areas), (464, 274))
        self.assertEqual(dialog_origin((1905, 1020), (360, 240), areas), (1531, 766))
        self.assertEqual(dialog_origin((-100, 800), (360, 240), areas), (-474, 546))
        self.assertEqual(dialog_origin((-1598, 41), (360, 240), areas), (-1584, 55))

    def test_offscreen_pointer_uses_nearest_work_area(self):
        x, y = dialog_origin((200, -900), (400, 200), [(0, 0, 800, 500)])
        self.assertEqual((x, y), (214, 10))


class ReplayDialogTkTests(TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))

        def close():
            for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.tk.call("after", "cancel", timer)
            self.root.destroy()

        self.addCleanup(close)
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name)
        service = DesktopService(folder / "jobs.db")
        with Queue(service.queue) as queue:
            self.id = queue.add("chapter.cbz", folder / "out", job_settings(replay_pages=[6]))
            queue.prepare(self.id, "example", [str(i) for i in range(1, 9)])
            queue.move(self.id, "paused", ("queued",))
        with patch("manga_translator.desktop.models.installed_models", return_value=[]):
            self.app = Desktop(self.root, service)
        self.root.geometry("1220x780+5+5")
        self.app.show("Warteschlange")
        self.app.queue_tree.selection_set(str(self.id))
        self.app._queue_show_job(str(self.id))
        self.root.update()

    def test_inline_fields_remain_compact_and_send_selected_step_and_pages(self):
        app = self.app
        self.assertEqual(app.queue_pages.get(), "6")
        self.assertEqual(app.queue_replay_step.get(), "ocr")
        self.assertLess(app.queue_pages_entry.winfo_width(), app.queue_replay_choice.winfo_width())
        def center(widget):
            return widget.winfo_rooty() + widget.winfo_height() / 2
        self.assertLessEqual(abs(center(app.queue_pages_entry) - center(app.queue_replay_choice)), 1)
        app.queue_pages.set("6–8")
        app.queue_replay_choice._select("render")
        app._queue_detail()
        self.assertEqual(app.queue_replay_step.get(), "render")
        with (patch.object(app, "_task") as task, patch.object(app.service, "restart_stage") as replay,
              patch("manga_translator.desktop.messagebox.askyesno", return_value=True)):
            app.queue_replay_button.invoke()
            task.call_args.args[0]()
            replay.assert_called_once_with(self.id, "render", "6–8")
        self.assertFalse(any(isinstance(widget, tk.Toplevel) for widget in self.root.winfo_children()))

    def test_context_repeat_opens_a_nonresizable_window_by_the_pointer(self):
        app = self.app
        anchor = 450, 260
        with patch("manga_translator.desktop.post_popup") as popup:
            tree = app.queue_tree
            x, y, _, _ = tree.bbox(str(self.id), "title")
            tree.event_generate("<ButtonPress-3>", x=x+6, y=y+6, rootx=anchor[0], rooty=anchor[1])
            self.root.update()
            popup.assert_called_once()
        (menu, *coordinates) = popup.call_args.args
        self.assertEqual(tuple(coordinates), anchor)
        menu.invoke("Schritt wiederholen …")
        self.root.update()
        [dialog] = [child for child in self.root.winfo_children() if isinstance(child, tk.Toplevel)]
        self.assertEqual(dialog.resizable(), (0, 0))
        form = dialog.winfo_children()[0]
        self.assertGreaterEqual(dialog.winfo_width(), form.winfo_reqwidth())
        self.assertGreaterEqual(dialog.winfo_height(), form.winfo_reqheight())
        self.assertLess(abs(dialog.winfo_rootx() - anchor[0]), 45)
        self.assertLess(abs(dialog.winfo_rooty() - anchor[1]), 70)
        self.assertIs(self.root.grab_current(), dialog)
        dialog.destroy()
