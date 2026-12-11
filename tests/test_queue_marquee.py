"""Pointer events exercise the real native flat queue selection widget."""

import tkinter as tk
from tkinter import ttk
from unittest import TestCase
from unittest.mock import Mock

from manga_translator.queue_selection import QueueSelection


class QueueMarqueeTests(TestCase):
    def setUp(self):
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
        self.preview = Mock()
        self.activate = Mock()
        self.context = Mock()
        self.settle_observations = []
        self.gesture = QueueSelection(self.tree, self.activate, self.context,
                                      lambda: self.tree.selection_remove(*self.tree.selection()),
                                      preview=self.preview, settled=lambda: self.settle_observations.append(
                                          (self.gesture.dragging, self.tree.selection())))
        self.root.update()

    def event(self, sequence, row=None, *, x=25, y=None, state=0):
        if row:
            y = self.tree.bbox(row)[1] + 5
        self.tree.event_generate(sequence, x=x, y=y, state=state)
        self.root.update()

    def click(self, row, state=0):
        self.event("<ButtonPress-1>", row, state=state)
        self.event("<ButtonRelease-1>", row, state=state)

    def test_mouse_down_does_not_change_selection_or_preview(self):
        self.tree.selection_set("a")
        self.event("<ButtonPress-1>", "c")
        self.assertEqual(self.tree.selection(), ("a",))
        self.preview.assert_not_called()
        self.event("<Motion>", "c", x=27, state=0x100)
        self.assertEqual(self.tree.selection(), ("a",))
        self.assertFalse(any(edge.winfo_ismapped() for edge in self.gesture.edges))
        self.event("<ButtonRelease-1>", "c")
        self.assertEqual(self.tree.selection(), ("c",))
        self.preview.assert_called_once_with("c")
        self.assertEqual(self.settle_observations, [])

    def test_drag_draws_rectangle_selects_exact_rows_and_does_not_repin(self):
        self.click("a")
        self.event("<ButtonPress-1>", "d")
        self.assertEqual(self.tree.selection(), ("a",))
        self.event("<Motion>", "b", x=91, state=0x100)
        self.assertEqual(self.tree.selection(), ("b", "c", "d"))
        top, bottom, left, right = self.gesture.edges
        self.assertTrue(all(edge.winfo_ismapped() for edge in self.gesture.edges))
        self.assertEqual(top.winfo_x(), 25)
        self.assertEqual(top.winfo_width(), 67)
        self.assertGreater(bottom.winfo_y(), top.winfo_y())
        self.assertEqual(right.winfo_x(), 90)
        self.assertEqual(left.winfo_height(), right.winfo_height())
        self.assertEqual(self.settle_observations, [])
        # If the pointer moved before the OS delivered mouse-up, use the actual endpoint.
        self.event("<ButtonRelease-1>", "e", x=120)
        self.assertEqual(self.tree.selection(), ("d", "e"))
        self.assertEqual(self.settle_observations, [(False, ("d", "e"))])
        self.assertTrue(all(not edge.winfo_ismapped() for edge in self.gesture.edges))
        self.preview.assert_called_once_with("a")

    def test_modified_clicks_keep_preview_and_blank_releases_clear(self):
        self.click("b")
        self.click("d", state=0x0001)
        self.assertEqual(self.tree.selection(), ("b", "c", "d"))
        self.click("c", state=0x0004)
        self.assertEqual(self.tree.selection(), ("b", "d"))
        blank = self.tree.winfo_height() - 6
        self.event("<ButtonPress-1>", y=blank)
        self.assertEqual(self.tree.selection(), ("b", "d"))
        self.event("<ButtonRelease-1>", y=blank)
        self.assertEqual(self.tree.selection(), ())
        self.preview.assert_called_once_with("b")

    def test_unoccupied_horizontal_area_does_not_select_rows(self):
        self.tree.column("#0", width=90, stretch=False)
        self.root.update()
        self.event("<ButtonPress-1>", "b", x=210)
        self.event("<Motion>", "d", x=300, state=0x100)
        self.event("<ButtonRelease-1>", "d", x=300)
        self.assertEqual(self.tree.selection(), ())
        self.assertEqual(self.settle_observations, [(False, ())])
        self.preview.assert_not_called()

    def test_autoscroll_keeps_the_logical_start_and_clips_the_marquee(self):
        for index in range(12):
            self.tree.insert("", "end", iid=str(index), text=str(index))
        self.root.update()
        self.event("<ButtonPress-1>", "a")
        beyond = self.tree.winfo_height() + 15
        self.event("<Motion>", x=480, y=beyond, state=0x100)
        self.tree.after_cancel(self.gesture.timer)
        self.gesture.scroll()
        self.root.update()
        self.assertGreater(self.tree.yview()[0], 0)
        self.assertIn("a", self.tree.selection())
        self.assertIn("0", self.tree.selection())
        for edge in self.gesture.edges:
            self.assertLessEqual(edge.winfo_x() + edge.winfo_width(), self.tree.winfo_width())
            self.assertLessEqual(edge.winfo_y() + edge.winfo_height(), self.tree.winfo_height())
        self.event("<ButtonRelease-1>", x=480, y=beyond)
        self.assertIsNone(self.gesture.timer)
        self.assertFalse(self.settle_observations[0][0])
        self.preview.assert_not_called()

    def test_right_click_targets_new_single_rows_without_altering_existing_groups(self):
        self.tree.selection_set("a", "b")
        self.event("<ButtonPress-3>", "b")
        self.assertEqual(self.tree.selection(), ("a", "b"))
        self.preview.assert_not_called()
        self.event("<ButtonPress-3>", "d")
        self.assertEqual(self.tree.selection(), ("d",))
        self.preview.assert_called_once_with("d")
        self.assertEqual(self.context.call_count, 2)
