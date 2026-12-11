"""Explorer-style pointer selection for the flat chapter queue."""

SHIFT = 0x0001
CONTROL = 0x0004


def row_span(rows, first, last):
    try:
        start, end = sorted((rows.index(first), rows.index(last)))
    except ValueError:
        return ()
    return rows[start:end + 1]


class QueueSelection:
    """Track one gesture, leaving keyboard navigation to ttk."""

    def __init__(self, tree, activate, context, clear):
        self.tree = tree
        self.activate = activate
        self.context = context
        self.clear = clear
        self.anchor = ""
        self.origin = None
        self.dragging = False
        self.last_y = 0
        self.timer = None
        for seq, fn in (
            ("<ButtonPress-1>", self.press), ("<Shift-ButtonPress-1>", self.press),
            ("<Control-ButtonPress-1>", self.press), ("<Control-Shift-ButtonPress-1>", self.press),
            ("<B1-Motion>", self.motion), ("<ButtonRelease-1>", self.release),
            ("<Double-Button-1>", self.double), ("<Button-3>", self.right),
            ("<Shift-F10>", self.keyboard_menu), ("<Menu>", self.keyboard_menu),
            ("<Destroy>", self.release),
        ):
            tree.bind(seq, fn)

    def set_selection(self, rows, focus):
        current = self.tree.selection()
        if set(rows) != set(current):
            self.tree.selection_set(*rows)
        if focus and self.tree.exists(focus):
            self.tree.focus(focus)

    def press(self, event):
        tree = self.tree
        region = tree.identify_region(event.x, event.y)
        if region in {"heading", "separator"}:
            return None
        self.release()
        tree.focus_set()
        hit = tree.identify_row(event.y)
        self.origin = (event.x, event.y)
        self.mode = event.state & (SHIFT | CONTROL)
        self.initial = set(tree.selection())
        focus = tree.focus()
        self.start = (self.anchor if self.anchor and tree.exists(self.anchor) else focus) if self.mode & SHIFT else hit
        if not hit:
            if not self.mode:
                self.clear()
            self.start = self.start or self.visible_edge(event.y)
            return "break"
        if not self.mode & SHIFT:
            self.anchor = hit
        self.start = self.start or hit
        if self.mode & SHIFT:
            chosen = set(row_span(tree.get_children(), self.start, hit))
            if self.mode & CONTROL:
                chosen |= self.initial
        elif self.mode & CONTROL:
            chosen = self.initial ^ {hit}
        else:
            chosen = {hit}
        self.set_selection(chosen, hit)
        return "break"

    def motion(self, event):
        if self.origin is None:
            return None
        if not self.dragging and max(abs(event.x - self.origin[0]), abs(event.y - self.origin[1])) < 5:
            return "break"
        self.dragging = True
        self.last_y = event.y
        self.update_range()
        if self.timer is None and self.scroll_direction():
            self.timer = self.tree.after(55, self.scroll)
        return "break"

    def scroll_direction(self):
        if self.last_y < 0:
            return -1
        if self.last_y >= self.tree.winfo_height():
            return 1
        return 0

    def scroll(self):
        self.timer = None
        if self.dragging and (direction := self.scroll_direction()):
            self.tree.yview_scroll(direction, "units")
            self.update_range()
            self.timer = self.tree.after(55, self.scroll)

    def visible_edge(self, y):
        visible = [box for row in self.tree.get_children() if (box := self.tree.bbox(row))]
        if visible:
            box = visible[0] if y < visible[0][1] else visible[-1]
            return self.tree.identify_row(box[1] + max(0, min(box[3] // 2, self.tree.winfo_height() - 2 - box[1])))
        return ""

    def update_range(self):
        tree = self.tree
        rows = tree.get_children()
        y = max(0, min(self.last_y, tree.winfo_height() - 2))
        hit = tree.identify_row(y) or self.visible_edge(y)
        if not hit:
            return
        if self.start not in rows:
            self.start = hit
            self.anchor = hit
        picked = set(row_span(rows, self.start, hit))
        if self.mode & CONTROL:
            picked = self.initial | picked if self.mode & SHIFT else self.initial ^ picked
            picked &= set(rows)
        self.set_selection(picked, hit)

    def release(self, _event=None):
        self.origin = None
        self.dragging = False
        if self.timer is not None:
            self.tree.after_cancel(self.timer)
            self.timer = None

    def double(self, event):
        row = self.tree.identify_row(event.y)
        if row and row in self.tree.selection() and len(self.tree.selection()) == 1:
            self.release()
            self.activate()
        elif not row and self.tree.identify_region(event.x, event.y) not in {"heading", "separator"}:
            self.clear()
        return "break"

    def right(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.focus_set()
            if row not in self.tree.selection():
                self.anchor = row
                self.set_selection((row,), row)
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
