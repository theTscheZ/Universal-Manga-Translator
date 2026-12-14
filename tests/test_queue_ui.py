"""Presentation rules for the desktop queue, without requiring a window server."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator.desktop import Desktop, _queue_global_action, _queue_primary_action, _queue_scope
from manga_translator.jobs import Queue, job_settings
from manga_translator.queue_panel import active_ocr_backend, queue_stage_states


def job(identifier, status, stage="translate", *, scope=None):
    options = ({"replay_pages": scope, "replay_step": "ocr", "replay_origin": 10}
               if scope is not None else {})
    return {"id": identifier, "status": status, "next_stage": stage, "options": options,
            "archived": False, "source": "chapter.cbz", "output": ".", "error": None, "activity": None}


class QueuePresentationTests(TestCase):
    def test_primary_action_matches_state_and_next_step(self):
        for status, expected in {
            "waiting": ("Weiter: Übersetzen", "next"),
            "paused": ("Fortsetzen", "resume"),
            "failed": ("Erneut versuchen", "resume"),
            "queued": ("Auftrag starten", "start"),
            "running": ("Pausieren", "pause"),
            "completed": ("Fertig", None),
        }.items():
            with self.subTest(status=status):
                self.assertEqual(_queue_primary_action([job(1, status)]), expected)
        self.assertEqual(_queue_primary_action([]), ("Auftrag auswählen", None))
        self.assertEqual(_queue_primary_action([job(1, "waiting", "render"), job(2, "waiting", "ocr")]),
                         ("Weiter: Nächste Schritte", "next"))

    def test_global_button_prioritizes_persistent_dispatch_gate(self):
        running = [job(1, "running"), job(2, "queued")]
        self.assertEqual(_queue_global_action(False, []), ("Warteschlange starten", None))
        self.assertEqual(_queue_global_action(False, [job(2, "queued")]), ("Warteschlange starten", "start"))
        self.assertEqual(_queue_global_action(False, running), ("Warteschlange pausieren", "pause"))
        self.assertEqual(_queue_global_action(True, running), ("Warteschlange fortsetzen", "resume"))

    def test_test_copy_scope_uses_original_page_numbers_and_ranges(self):
        self.assertEqual(_queue_scope(job(1, "waiting", scope=[12])), "Testkopie · Seite 12")
        self.assertEqual(_queue_scope(job(1, "waiting", scope=[2, 4, 5, 6, 12, 13])),
                         "Testkopie · Seiten 2, 4–6, 12–13")
        self.assertEqual(_queue_scope(job(1, "waiting")), "Ganzes Kapitel")

    @staticmethod
    def app(jobs, selection=()):
        app = object.__new__(Desktop)
        app.queue_globally_paused = False
        app.current_tab = "Warteschlange"
        app.jobs = {value["id"]: value for value in jobs}
        app.queue_tree = Mock()
        app.queue_tree.selection.return_value = selection
        app.queue_tree.item.return_value = ()
        app._queue_selection_seen = selection
        app._queue_selection_revision = 0
        app._queue_follow_replay = None
        app._queue_preview = None
        app._queue_gesture = Mock(dragging=False)
        app.queue_marked = Mock()
        app.queue_filter = Mock()
        app.queue_filter.get.return_value = "Alle Aufträge"
        app.queue_list_empty = Mock()
        app._queue_refresh_thumbnails = Mock()
        app._queue_detail = Mock()
        app._run_selected_stage = Mock()
        app._start_queue = Mock()
        app._change = Mock()
        app.show = Mock()
        return app

    def test_next_button_runs_only_waiting_jobs_in_mixed_selection(self):
        waiting = job(1, "waiting", scope=[8])
        paused = job(2, "paused")
        app = self.app([waiting, paused], ("1", "2"))
        app._activate_queue_primary()
        app._run_selected_stage.assert_called_once_with("next", identifiers=(1,))
        app._change.assert_not_called()

    def test_waiting_test_button_runs_next_step(self):
        app = self.app([job(1, "waiting", scope=[8])], ("1",))
        app._activate_queue_primary()
        app._run_selected_stage.assert_called_once_with("next")

    def test_test_copy_does_not_replace_new_selection(self):
        app = self.app([job(1, "waiting"), job(2, "waiting")], ("1",))
        app.queue_tree.selection.return_value = ("2",)
        app._follow_test_copy(8, 0, "Warteschlange")
        app.show.assert_not_called()
        self.assertIsNone(app._queue_follow_replay)

    def test_new_test_row_is_selected_when_a_refresh_first_sees_it(self):
        base = job(1, "waiting")
        app = self.app([base], ("1",))
        app._queue_order = Mock()
        app.library_tree = Mock()
        app.service = Mock()
        app.service.jobs.return_value = [base]
        app.root = Mock()
        app.queue_tree.exists.return_value = False
        app._follow_test_copy(8, 0, "Warteschlange")
        self.assertEqual(app._queue_follow_replay, "8")
        with patch("manga_translator.desktop._set_rows"), patch("manga_translator.desktop.published_pdf"):
            app._refresh()
            app.queue_tree.selection_set.assert_not_called()
            self.assertEqual(app._queue_follow_replay, "8")
            app.service.jobs.return_value = [base, job(8, "completed", scope=[4])]
            app.queue_tree.exists.return_value = True
            app._refresh()
        app.queue_tree.selection_set.assert_called_once_with("8")
        app.queue_tree.see.assert_called_once_with("8")
        self.assertIsNone(app._queue_follow_replay)


class QueueMenuTests(TestCase):
    def test_periodic_detail_update_does_not_rebuild_a_posted_menu(self):
        app = QueuePresentationTests.app([job(1, "waiting", scope=[8])], ("1",))
        del app._queue_detail
        for key in ("queue_title", "queue_scope", "queue_detail", "queue_primary", "queue_global", "queue_details", "bar",
                    "queue_gpu", "queue_gpu_label", "queue_progress", "queue_progress_label", "queue_count",
                    "queue_rail", "queue_compare", "queue_profile",
                    "queue_pages_entry", "queue_replay_button", "queue_replay_choice", "queue_pages"):
            setattr(app, key, Mock())
        app._queue_page_job = None
        with patch.object(app, "_build_queue_menu") as build:
            for _ in range(3):
                app._queue_detail()
            build.assert_not_called()

    def test_unchanged_control_does_not_redraw(self):
        widget = Mock()
        widget.cget.side_effect = {"state": "normal", "text": "Weiter"}.__getitem__
        Desktop._queue_control(widget, state="normal", text="Weiter")
        widget.configure.assert_not_called()
        Desktop._queue_control(widget, state="disabled", text="Weiter")
        widget.configure.assert_called_once_with(state="disabled")


class QueueRailTests(TestCase):
    def test_running_uses_real_phase_and_keeps_later_stages_inactive(self):
        record = job(1, "running", "ocr")
        record["options"]["remote"] = {"provider": "mangadex"}
        record["activity"] = {"phase": "render"}
        self.assertEqual(queue_stage_states(record),
                         {"download": "complete", "ocr": "complete", "translate": "complete",
                          "render": "current", "export": "pending"})

    def test_final_local_original_does_not_claim_automatic_stages_were_run(self):
        record = job(1, "completed")
        record["options"]["passthrough"] = True
        self.assertEqual(queue_stage_states(record),
                         {"download": "skipped", "ocr": "skipped", "translate": "skipped",
                          "render": "complete", "export": "complete"})

    def test_cuda_badge_requires_worker_evidence_for_current_ocr_activity(self):
        with TemporaryDirectory() as tmp, Queue(Path(tmp) / "queue.db") as queue:
            identifier = queue.add("source.cbz", Path(tmp) / "out", job_settings(ocr_use_gpu=True))
            record = job(identifier, "running", "ocr")
            queue.update_activity(identifier, "ocr", 0, 3)
            record["activity"] = queue.activity(identifier)
            self.assertIsNone(active_ocr_backend(record))
            queue.update_activity(identifier, "ocr", 1, 3, backend="cuda")
            record["activity"] = queue.activity(identifier)
            self.assertEqual(active_ocr_backend(record), "cuda")
            record["status"] = "paused"
            self.assertIsNone(active_ocr_backend(record))
            record["status"] = "running"
            queue.update_activity(identifier, "ocr", 2, 3, backend="cpu")
            record["activity"] = queue.activity(identifier)
            self.assertEqual(active_ocr_backend(record), "cpu")
            queue.update_activity(identifier, "translate", 0, 3)
            record["activity"] = queue.activity(identifier)
            self.assertIsNone(record["activity"]["backend"])
            self.assertIsNone(active_ocr_backend(record))


class PointerSelectionTests(TestCase):
    def setUp(self):
        import tkinter as tk
        from tkinter import ttk
        from manga_translator.queue_selection import QueueSelection

        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.root.destroy)
        self.root.geometry("420x280+30+30")
        self.tree = ttk.Treeview(self.root, show="tree", height=7, selectmode="extended")
        self.tree.pack(fill="x")
        for identifier in ("a", "b", "c", "d", "e"):
            self.tree.insert("", "end", iid=identifier, text=identifier)
        self.context = Mock()
        self.activate = Mock()
        self.gesture = QueueSelection(self.tree, self.activate, self.context,
                                      lambda: self.tree.selection_remove(*self.tree.selection()))
        self.root.update()

    def event(self, sequence, row=None, *, state=0, y=None):
        top = self.tree.bbox(row)[1] + 5 if row else y
        self.tree.event_generate(sequence, x=28, y=top, state=state)
        self.root.update()

    def test_drag_selects_contiguous_rows_in_both_directions(self):
        self.event("<ButtonPress-1>", "d")
        self.event("<Motion>", "b", state=0x100)
        self.assertEqual(self.tree.selection(), ("b", "c", "d"))
        self.event("<Motion>", "e", state=0x100)
        self.event("<ButtonRelease-1>", "e")
        self.assertEqual(self.tree.selection(), ("d", "e"))

    def test_ctrl_and_shift_click_and_blank_deselect(self):
        self.event("<ButtonPress-1>", "b")
        self.event("<ButtonRelease-1>", "b")
        self.event("<ButtonPress-1>", "d", state=1)
        self.event("<ButtonRelease-1>", "d", state=1)
        self.assertEqual(self.tree.selection(), ("b", "c", "d"))
        self.event("<ButtonPress-1>", "c", state=4)
        self.event("<ButtonRelease-1>", "c", state=4)
        self.assertEqual(self.tree.selection(), ("b", "d"))
        self.event("<ButtonPress-1>", y=self.tree.winfo_height() - 6)
        self.event("<ButtonRelease-1>", y=self.tree.winfo_height() - 6)
        self.assertEqual(self.tree.selection(), ())

    def test_right_click_preserves_selected_group_and_targets_unselected_row(self):
        self.tree.selection_set("a", "b")
        self.event("<ButtonPress-3>", "b")
        self.assertEqual(self.tree.selection(), ("a", "b"))
        self.event("<ButtonPress-3>", "e")
        self.assertEqual(self.tree.selection(), ("e",))
        self.assertEqual(self.context.call_count, 2)

    def test_drag_scrolls_when_pointer_leaves_viewport(self):
        for index in range(10):
            self.tree.insert("", "end", iid=str(index), text=str(index))
        self.root.update()
        self.event("<ButtonPress-1>", "a")
        self.event("<Motion>", y=self.tree.winfo_height() + 8, state=0x100)
        self.tree.after_cancel(self.gesture.timer)
        self.gesture.scroll()
        self.assertGreater(self.tree.yview()[0], 0)
        self.assertIn("0", self.tree.selection())
        self.event("<ButtonRelease-1>", y=self.tree.winfo_height() + 8)
        self.assertIsNone(self.gesture.timer)


class DesktopQueueGestureTests(TestCase):
    def test_context_is_live_without_command_side_effect_and_panel_deselects(self):
        import tkinter as tk
        from manga_translator.desktop_service import DesktopService

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as tmp:
            service = DesktopService(Path(tmp) / "queue.sqlite3")
            with Queue(service.queue) as queue:
                title1 = queue.add("first.cbz", Path(tmp) / "first", job_settings())
                title2 = queue.add("second.cbz", Path(tmp) / "second",
                                   job_settings(catalog={"manga": "Serie", "manga_id": "online-id"}))
            app = Desktop(root, service)
            app.show("Warteschlange")
            root.update()
            tree = app.queue_tree
            for key in map(str, (title1, title2)):
                self.assertTrue(tree.exists(key))
            with (patch("manga_translator.desktop.post_popup") as popup,
                  patch("manga_translator.ui_widgets.post_popup") as copy_popup):
                # Test the text cell, not #0: the generic copy menu ignores #0.
                x, y, _, _ = tree.bbox(str(title2), "title")
                tree.event_generate("<ButtonPress-3>", x=x + 8, y=y + 10)
                root.update()
                popup.assert_called_once()
                copy_popup.assert_not_called()
            single = popup.call_args.args[0]
            self.assertEqual(tree.selection(), (str(title2),))
            self.assertEqual(single.cget("postcommand"), "")
            self.assertEqual(single.entrycget("Seiten nebeneinander prüfen", "state"), "normal")
            with patch("manga_translator.desktop.ProfileDialog") as dialog:
                single.invoke("Manga-Kontext")
                dialog.assert_called_once_with(app, "online-id", "Serie")
            self.assertEqual(single.entrycget("Pausieren", "state"), "normal")
            self.assertEqual(single.entrycget("Fortsetzen", "state"), "disabled")
            self.assertEqual(single.entrycget("Aus Warteschlange entfernen", "accelerator"), "Entf")
            self.assertEqual(single.entrycget("Aus Warteschlange entfernen", "state"), "normal")
            with patch.object(service, "change", return_value=[title2]) as changed:
                single.invoke("Pausieren")
                changed.assert_called_once_with(title2, "pause")
            tree.selection_set(str(title1), str(title2))
            group = app._build_queue_menu()
            self.assertIsNot(single, group)
            self.assertEqual(group.entrycget("Seiten nebeneinander prüfen", "state"), "disabled")
            self.assertEqual(group.entrycget("Manga-Kontext", "state"), "disabled")
            self.assertEqual(single.entrycget("Seiten nebeneinander prüfen", "state"), "normal")
            with patch.object(service, "change", return_value=[title1, title2]) as changed:
                group.invoke("Pausieren")
                changed.assert_called_once_with(tuple(map(int, tree.selection())), "pause")
            app.queue_card.event_generate("<ButtonPress-1>", x=1, y=1)
            root.update()
            self.assertEqual(tree.selection(), ())
            with patch.object(service, "change") as changed:
                group.invoke("Pausieren")
                changed.assert_not_called()
            self.assertIn("Auswahl hat sich geändert", app.status.get())
            empty = app._build_queue_menu()
            self.assertEqual(empty.entrycget("Aus Warteschlange entfernen", "state"), "disabled")
            self.assertEqual([row["status"] for row in service.jobs()], ["queued", "queued"])
            # Cancel idle work without deleting callbacks owned by child widgets.
            for callback in root.tk.call("after", "info"):
                root.tk.call("after", "cancel", callback)

    def test_popup_can_close_and_reopen_without_kept_native_menu(self):
        import tkinter as tk
        from manga_translator.ui_widgets import popup_menu, post_popup

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        if root.tk.call("tk", "windowingsystem") != "x11":
            self.skipTest("Test drives the X11 menu without real pointer input")
        root.geometry("480x360+20+20")
        root.update()
        for attempt in range(3):
            menu = popup_menu(root)
            menu.add_command(label=f"Kapitel {attempt + 1}")
            post_popup(menu, 55, 55)
            root.update()
            self.assertTrue(menu.winfo_ismapped())
            self.assertIs(root.grab_current(), menu)
            root.tk.call("tk::MenuUnpost", menu._w)
            root.update()
            self.assertFalse(menu.winfo_exists())
            self.assertIsNone(root.grab_current())

    def test_drag_only_changes_selection_and_footer_not_preview_or_pane_bounds(self):
        import tkinter as tk
        from manga_translator.desktop_service import DesktopService

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            service = DesktopService(directory / "queue.sqlite3")
            names = ("Kapitel kurz", "Sehr langer Kapitelname " * 16, "Kapitel drei", "Kapitel vier")
            with Queue(service.queue) as queue:
                identifiers = tuple(queue.add(f"{i}.cbz", directory / str(i),
                                              job_settings(catalog={"chapter": name, "manga": "Test"}))
                                    for i, name in enumerate(names))
            app = Desktop(root, service)
            app.show("Warteschlange")
            root.update()
            tree = app.queue_tree
            event_y = lambda i: tree.bbox(str(identifiers[i]))[1] + 8
            signatures = lambda: tuple((w.winfo_x(), w.winfo_y(), w.winfo_width(), w.winfo_height())
                                       for w in (app.queue_list, app.queue_card, app.queue_tree))
            def event(key, row, x=35, state=0):
                tree.event_generate(key, x=x, y=event_y(row), state=state)
                root.update()

            event("<ButtonPress-1>", 0)
            event("<ButtonRelease-1>", 0)
            self.assertEqual(app._queue_preview, identifiers[0])
            self.assertEqual(app.queue_marked.get(), "1 markiert")
            old = signatures()
            headline = app.queue_title.get()
            event("<ButtonPress-1>", 1)
            self.assertEqual(tree.selection(), (str(identifiers[0]),))
            event("<Motion>", 3, 135, 0x100)
            self.assertEqual(tree.selection(), tuple(map(str, identifiers[1:])))
            self.assertEqual(app.queue_marked.get(), "3 markiert")
            self.assertEqual(app.queue_title.get(), headline)
            self.assertEqual(signatures(), old)
            app._refresh_queue_rows()
            self.assertTrue(app._queue_refresh_deferred)
            event("<ButtonRelease-1>", 3, 135)
            self.assertFalse(app._queue_refresh_deferred)
            self.assertEqual(app._queue_preview, identifiers[0])
            self.assertEqual(app.queue_title.get(), headline)
            self.assertEqual(signatures(), old)
            with patch.object(app, "_open_compare") as compare:
                app.queue_compare.invoke()
                compare.assert_called_once_with(identifier=identifiers[0])
            event("<ButtonPress-1>", 1)
            event("<ButtonRelease-1>", 1)
            self.assertEqual(app._queue_preview, identifiers[1])
            self.assertIn("Sehr langer", app.queue_title.get())
            self.assertEqual(signatures(), old)
            root.geometry("740x450")
            root.update()
            compact = signatures()
            app._queue_show_job(str(identifiers[0]))
            root.update()
            self.assertEqual(signatures(), compact)
            self.assertEqual(app.tabs["Warteschlange"].canvas.xview(), (0.0, 1.0))
            app.show("Entdecken")
            root.update()
            self.assertEqual(app.queue_marked.get(), "")
            self.assertEqual(app.status.get(), "")
            for callback in root.tk.call("after", "info"):
                root.tk.call("after", "cancel", callback)
