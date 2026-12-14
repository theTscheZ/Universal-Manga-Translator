import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService
from manga_translator.exports import chapter_filename
from manga_translator.formats import write_pdf
from manga_translator.jobs import Queue, job_settings
from manga_translator.workflow import work_directory


class LibraryManagementUITests(TestCase):
    def test_select_download_and_pdf_confirm_exact_file_removal(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        self.addCleanup(lambda: [root.tk.call("after", "cancel", cb)
                                 for cb in root.tk.call("after", "info")])

        def wait_until(condition):
            deadline = time.monotonic() + 4
            while not condition() and time.monotonic() < deadline:
                root.update()
                time.sleep(.007)
            self.assertTrue(condition())
            root.update()

        with TemporaryDirectory() as work:
            folder = Path(work)
            library = folder / "Bibliothek"
            library.mkdir()
            external = folder / "Privates Original.png"
            Image.new("RGB", (36, 48), "white").save(external)
            service = DesktopService(folder / "jobs.db")
            service.save({**service.settings(), "library": str(library)})
            with Queue(service.queue) as queue:
                downloads = queue.add("https://mangadex.org/chapter/test", library / "Download",
                                      job_settings(remote={"provider": "mangadex", "chapter": "test"},
                                                   catalog={"manga": "Testreihe", "chapter_number": "1"}))
                originals = work_directory(queue.get(downloads)) / "original"
                originals.mkdir(parents=True)
                image = originals / "0001.png"
                Image.new("RGB", (36, 48), "white").save(image)
                (originals / ".mangadex-pages.json").write_text(json.dumps(["abc123", ["page.png"]]),
                                                               encoding="utf-8")
                queue.move(downloads, "waiting", ("queued",))

                export = library / "Export"
                options = job_settings(catalog={"provider": "local", "manga": "Testreihe", "chapter_number": "2"})
                translated = queue.add(external, export, options)
                export.mkdir()
                pdf = export / chapter_filename(options, external)
                write_pdf([external], pdf)
                (export / "report.json").write_text(
                    json.dumps({"job_token": queue.get(translated)["token"], "pdf": pdf.name}), encoding="utf-8")
                queue.move(translated, "completed", ("queued",))
                keep = export / "Persönliche Notiz.txt"
                keep.write_text("Diese Datei gehört nicht dem Übersetzer.", encoding="utf-8")

            app = Desktop(root, service)
            app.show("Bibliothek")
            tree = app.library_tree
            ids = tuple(map(str, (downloads, translated)))
            wait_until(lambda: set(tree.get_children()) == set(ids))
            self.assertEqual(tree.set(ids[0], "files"), "Originalbilder")
            self.assertEqual(tree.set(ids[1], "files"), "PDF")
            tree.selection_set(ids[1])
            app._library_selection_changed()
            with patch("manga_translator.desktop.ProfileDialog") as dialog:
                app.library_profile_button.invoke()
                dialog.assert_called_once_with(app, "local:testreihe", "Testreihe")
            tree.selection_remove(ids[1])

            def order_by_chapter(time):
                x, y, width, _ = tree.bbox(tree.get_children()[0], "chapter")
                tree.event_generate("<ButtonPress-1>", x=x + width // 2, y=y // 2, time=time)
                tree.event_generate("<ButtonRelease-1>", x=x + width // 2, y=y // 2, time=time+10)
                root.update()

            order_by_chapter(100)
            self.assertEqual(tree.get_children(), ids)
            order_by_chapter(1100)
            self.assertEqual(tree.get_children(), ids[::-1])
            app._apply_library_inventory(service.library_inventory())
            self.assertEqual(tree.get_children(), ids[::-1])
            order_by_chapter(2100)
            self.assertEqual(tree.get_children(), ids)

            def point(row):
                return tree.bbox(row)[1] + 8

            tree.event_generate("<ButtonPress-1>", x=30, y=point(ids[0]))
            tree.event_generate("<Motion>", x=120, y=point(ids[1]), state=0x100)
            tree.event_generate("<ButtonRelease-1>", x=120, y=point(ids[1]))
            root.update()
            self.assertEqual(tree.selection(), ids)
            self.assertEqual(app.queue_marked.get(), "2 markiert")

            with (patch("manga_translator.desktop.post_popup") as popup,
                  patch("manga_translator.ui_widgets.post_popup") as copy_popup):
                x, y, _, _ = tree.bbox(ids[0], "title")
                tree.event_generate("<ButtonPress-3>", x=x + 8, y=y + 8)
                root.update()
                popup.assert_called_once()
                copy_popup.assert_not_called()
            self.assertEqual(tree.selection(), ids)
            menu = popup.call_args.args[0]
            delete = "Dateien vom Datenträger löschen …"
            self.assertEqual(menu.entrycget(delete, "state"), "normal")

            with patch("manga_translator.desktop.messagebox.askyesno", return_value=False) as confirm:
                menu.invoke(delete)
                wait_until(lambda: confirm.called and not app.library_busy)
                prompt = confirm.call_args.args[1]
                self.assertIn("1 PDF-Datei und 1 Bilddatei", prompt)
                self.assertIn("dauerhaft", prompt)
                self.assertIn("leere Kapitelordner", prompt)
            self.assertTrue(image.is_file())
            self.assertTrue(pdf.is_file())
            self.assertTrue(external.is_file())

            with patch("manga_translator.desktop.messagebox.askyesno", return_value=True) as confirm:
                tree.focus_force()
                root.update()
                tree.event_generate("<KeyPress-Delete>")
                wait_until(lambda: confirm.called and not app.library_busy and not tree.get_children())
            self.assertFalse(image.exists())
            self.assertFalse(pdf.exists())
            self.assertTrue(external.is_file())
            self.assertTrue(keep.is_file())
            self.assertFalse(originals.exists())
            self.assertFalse(work_directory({"output": str(library / "Download"),
                                             "token": app.jobs[downloads]["token"]}).exists())
