"""Presentation-only ordering of flat chapter tables."""

import unicodedata

from .providers import chapter_number


def _text(value):
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(char))


def sorted_ids(rows, index, column, descending, jobs):
    """Sort real chapter numbers/dates; blanks always trail populated values."""
    known, special, missing = [], [], []
    for identifier, values in rows:
        value = values[index]
        if column == "started":
            timestamp = jobs.get(int(identifier), {}).get("started_ns")
            if timestamp:
                known.append((timestamp, identifier))
            else:
                missing.append(identifier)
            continue
        if not value or value in {"—", "–"}:
            missing.append(identifier)
            continue
        if column == "chapter":
            number = chapter_number(value)
            # Bonus chapters without numbers stay grouped after numbered ones.
            if number is None:
                special.append((_text(value), identifier))
                continue
            key = number
        else:
            key = _text(value)
        known.append((key, identifier))
    ordered = sorted(known, key=lambda pair: pair[0], reverse=descending)
    ordered.extend(sorted(special, key=lambda pair: pair[0], reverse=descending))
    return tuple(identifier for _, identifier in ordered) + tuple(missing)


class TableOrder:
    def __init__(self, tree, *, on_change=None):
        self.tree = tree
        self.on_change = on_change
        self.labels = {column: tree.heading(column, "text") for column in tree["columns"]}
        self.column = None
        self.descending = False
        self.rows = []
        self.jobs = {}
        # Reserve marker width in every sortable header, so sorting by itself
        # never shrinks, stretches or shifts the columns.
        tree.column_widths.heading_samples.update({column: f"{label} ▼" for column, label in self.labels.items()})
        for column in self.labels:
            tree.heading(column, command=lambda key=column: self.toggle(key))

    def toggle(self, column):
        if self.column == column:
            self.descending = not self.descending
        else:
            if self.column is not None:
                self.tree.heading(self.column, text=self.labels[self.column])
            self.column = column
            self.descending = False
        self.tree.heading(column, text=f"{self.labels[column]} {'▼' if self.descending else '▲'}")
        self.apply(self.rows, self.jobs)
        self.tree.yview_moveto(0)
        if self.on_change:
            self.on_change()

    def apply(self, rows, jobs):
        self.rows, self.jobs = rows, jobs
        if self.column is None:
            order = tuple(identifier for identifier, _ in rows)
        else:
            index = tuple(self.labels).index(self.column)
            order = sorted_ids(rows, index, self.column, self.descending, jobs)
        if self.tree.get_children() != order:
            # Reorder the original rows to retain selection, focus and images.
            self.tree.set_children("", *order)
