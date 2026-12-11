"""Sizing and pointer-relative placement for the replay dialog."""

from tkinter import font as tkfont, ttk

from .ui_widgets import SelectableLabel


def fitted_label(parent, text, *, style="TLabel", limit=None):
    """Measure while withdrawn: the configured wrap width is not mapped yet."""
    descriptor = ttk.Style(parent).lookup(style, "font") or "TkDefaultFont"
    font = tkfont.Font(root=parent, font=descriptor)
    lines = [""]
    for word in text.split():
        trial = f"{lines[-1]} {word}".lstrip()
        if limit and lines[-1] and font.measure(trial) > limit:
            lines.append(word)
        else:
            lines[-1] = trial
    number_width = max(1, font.measure("0"))
    width = max(map(font.measure, lines))
    columns = (width + number_width - 1) // number_width + 1
    return SelectableLabel(parent, text="\n".join(lines), style=style,
                           fixed_lines=len(lines), columns=columns)



def dialog_origin(anchor, size, areas, *, gap=14, border=10, titlebar=34):
    """Place near the pointer, within the work area on the same monitor."""
    x, y = anchor
    width, height = size

    def distance(area):
        left, top, right, bottom = area
        return max(left-x, 0, x-right+1)**2 + max(top-y, 0, y-bottom+1)**2

    left, top, right, bottom = min(areas, key=distance)
    max_x = max(left+border, right-width-border)
    max_y = max(top+border, bottom-height-titlebar)
    near_x, near_y = x+gap, y+gap
    if near_x > max_x and x-gap-width >= left+border:
        near_x = x-gap-width
    if near_y > max_y and y-gap-height >= top+border:
        near_y = y-gap-height
    return max(left+border, min(near_x, max_x)), max(top+border, min(near_y, max_y))
