"""Desktop click, keyboard-menu, and marquee gestures for the flat chapter queue."""

import tkinter as tk

SHIFT = 0x0001
CONTROL = 0x0004
MARQUEE_COLOR = "#c4a0f4"
DRAG_THRESHOLD = 5


def row_span(rows, first, last):
    try:
        start, end = sorted((rows.index(first), rows.index(last)))
    except ValueError:
        return ()
    return rows[start:end + 1]


class QueueSelection:
    """Track one gesture, leaving keyboard navigation to ttk.

    Only completed plain clicks and right-clicks on new rows call preview(row).
    The transient drag selection is available to other controls after settled().
    """

    def __init__(self, tree, activate, context, clear, *, preview=None, settled=None):
        self.tree = tree
        self.activate = activate
        self.context = context
        self.clear = clear
        self.preview = preview
        self.settled = settled
        self.anchor = ""
        self.origin = None
        self.dragging = False
        self.pointer = (0, 0)
        self.timer = None
        self.edges = ()
        for seq, fn in (
            ("<ButtonPress-1>", self.press), ("<Shift-ButtonPress-1>", self.press),
            ("<Control-ButtonPress-1>", self.press), ("<Control-Shift-ButtonPress-1>", self.press),
            ("<B1-Motion>", self.motion), ("<ButtonRelease-1>", self.release),
            ("<Double-Button-1>", self.double), ("<Button-3>", self.right),
            ("<Shift-F10>", self.keyboard_menu), ("<Menu>", self.keyboard_menu),
            ("<Destroy>", self.cancel),
        ):
            tree.bind(seq, fn, add="+")
        tree.bind("<Escape>", self.cancel, add="+")

    def set_selection(self, rows, focus):
        current = self.tree.selection()
        if set(rows) != set(current):
            self.tree.selection_set(*rows)
        if focus and self.tree.exists(focus):
            self.tree.focus(focus)

    def _row_at(self, x, y):
        if self.tree.identify_region(x, y) in {"cell", "tree"}:
            return self.tree.identify_row(y)
        return ""

    def _row_geometry(self, rows):
        """Get the first visible row and its uniform geometry, without scanning large queues."""
        if not rows:
            return None
        first = min(len(rows) - 1, round(self.tree.yview()[0] * len(rows)))
        box = self.tree.bbox(rows[first])
        return (first, box) if box and box[3] else None

    def press(self, event):
        tree = self.tree
        if tree.identify_region(event.x, event.y) in {"heading", "separator"}:
            return None
        self.cancel()
        tree.focus_set()
        self.origin = self.pointer = (event.x, event.y)
        self.mode = event.state & (SHIFT | CONTROL)
        self.initial = set(tree.selection())
        self.initial_focus = tree.focus()
        self.pressed_row = self._row_at(event.x, event.y)
        self.origin_content_y = None
        self.viewport_top = 0
        if geometry := self._row_geometry(tree.get_children()):
            first, (_, top, _, height) = geometry
            self.origin_content_y = first * height + event.y - top
            self.viewport_top = max(0, top)
        return "break"

    def motion(self, event):
        if self.origin is None:
            return None
        if not self.dragging and max(abs(event.x - self.origin[0]), abs(event.y - self.origin[1])) < DRAG_THRESHOLD:
            return "break"
        self.dragging = True
        self.pointer = (event.x, event.y)
        self.update_range()
        if self.timer is None and self.scroll_direction():
            self.timer = self.tree.after(55, self.scroll)
        return "break"

    def scroll_direction(self):
        y = self.pointer[1]
        if y < self.viewport_top:
            return -1
        if y >= self.tree.winfo_height():
            return 1
        return 0

    def scroll(self):
        self.timer = None
        if self.dragging and (direction := self.scroll_direction()):
            before = self.tree.yview()
            self.tree.yview_scroll(direction, "units")
            self.update_range()
            if self.tree.yview() != before:
                self.timer = self.tree.after(55, self.scroll)

    def _rectangle(self, origin_y):
        """Clip overlay pixels to the Treeview; selection uses the full content-space span."""
        x, y = self.pointer
        width, height = self.tree.winfo_width(), self.tree.winfo_height()
        x0, x1 = sorted((self.origin[0], x))
        y0, y1 = sorted((origin_y, y))
        return (max(0, min(width - 1, x0)), max(self.viewport_top, min(height - 1, y0)),
                max(0, min(width - 1, x1)), max(self.viewport_top, min(height - 1, y1)))

    def _draw(self, bounds):
        if not self.edges:
            self.edges = tuple(tk.Frame(self.tree, background=MARQUEE_COLOR, borderwidth=0,
                                        highlightthickness=0, takefocus=False) for _ in range(4))
        left, top, right, bottom = bounds
        size_x, size_y = right - left + 1, bottom - top + 1
        thick_x, thick_y = min(2, size_x), min(2, size_y)
        for widget, (x, y, width, height) in zip(self.edges, (
            (left, top, size_x, thick_y), (left, bottom - thick_y + 1, size_x, thick_y),
            (left, top, thick_x, size_y), (right - thick_x + 1, top, thick_x, size_y),
        )):
            widget.place(x=x, y=y, width=width, height=height)
            widget.lift()

    def update_range(self):
        tree = self.tree
        rows = tree.get_children()
        geometry = self._row_geometry(rows)
        origin_y = self.origin[1]
        picked = set()
        focused = ""
        if geometry:
            first, (row_left, row_top, row_width, height) = geometry
            offset = first * height - row_top
            self.viewport_top = max(0, row_top)
            if self.origin_content_y is None:
                self.origin_content_y = origin_y + offset
            origin_y = self.origin_content_y - offset
        bounds = self._rectangle(origin_y)
        self._draw(bounds)
        if geometry and bounds[0] < row_left + row_width and bounds[2] >= row_left:
            endpoint = max(self.viewport_top, min(tree.winfo_height() - 1, self.pointer[1])) + offset
            low, high = sorted((self.origin_content_y, endpoint))
            first_row = max(0, low // height)
            last_row = min(len(rows) - 1, high // height)
            if first_row <= last_row:
                picked = set(rows[first_row:last_row + 1])
                focused = rows[last_row if endpoint >= self.origin_content_y else first_row]
        if self.mode & SHIFT:
            picked |= self.initial
        elif self.mode & CONTROL:
            picked ^= self.initial
        # The queue can refresh while dragging; never select a deleted row.
        self.set_selection(picked.intersection(rows), focused)

    def release(self, event=None):
        if self.origin is None:
            return None
        if event is None:
            self.cancel()
            return "break"
        if self.dragging:
            self.pointer = (event.x, event.y)
            self.update_range()
            self.cancel()
            if self.settled:
                self.settled()
            return "break"
        clicked = self.pressed_row
        hit = self._row_at(event.x, event.y)
        mode = self.mode
        self.cancel()
        # A click selects on release, not mouse-down; moving off the hit without dragging doesn't click it.
        if clicked != hit:
            return "break"
        if not hit:
            if not mode:
                self.clear()
            return "break"
        tree = self.tree
        if mode & SHIFT:
            anchor = self.anchor if self.anchor and tree.exists(self.anchor) else self.initial_focus
            chosen = set(row_span(tree.get_children(), anchor or hit, hit))
            if mode & CONTROL:
                chosen |= self.initial
        elif mode & CONTROL:
            self.anchor = hit
            chosen = self.initial ^ {hit}
        else:
            self.anchor = hit
            chosen = {hit}
        self.set_selection(chosen.intersection(tree.get_children()), hit)
        if not mode and self.preview:
            self.preview(hit)
        return "break"

    def cancel(self, _event=None):
        self.origin = None
        self.dragging = False
        if self.timer is not None:
            self.tree.after_cancel(self.timer)
            self.timer = None
        for widget in self.edges:
            if widget.winfo_exists():
                widget.place_forget()

    def double(self, event):
        row = self._row_at(event.x, event.y)
        if row and not event.state & (SHIFT | CONTROL) and self.tree.selection() == (row,):
            self.cancel()
            self.activate()
            return "break"
        return self.press(event)

    def right(self, event):
        row = self._row_at(event.x, event.y)
        if row and not self.dragging:
            self.tree.focus_set()
            if row not in self.tree.selection():
                self.anchor = row
                self.set_selection((row,), row)
                if self.preview and not event.state & (SHIFT | CONTROL):
                    self.preview(row)
            else:
                self.tree.focus(row)
            self.context(event.x_root, event.y_root)
        return "break"  # Don't replace the job actions with the generic text-copy menu.

    def keyboard_menu(self, _event):
        tree = self.tree
        row = tree.focus()
        if row in tree.selection():
            tree.see(row)
            tree.update_idletasks()
            if box := tree.bbox(row):
                self.context(tree.winfo_rootx() + min(35, box[2]), tree.winfo_rooty() + box[1] + box[3])
        return "break"
