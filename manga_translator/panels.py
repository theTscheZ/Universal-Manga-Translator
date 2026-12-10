"""Read framed manga panels separated by clear light gutters."""

import numpy as np

from .ocr import sort_regions


def reading_order(gray, regions, right_to_left):
    """Return regions in order and label groups separated by confident gutters."""
    ink = gray < 125
    height, width = ink.shape
    groups = []

    def visit(items, x, y, w, h):
        if len(items) > 1:
            crop = ink[y:y+h, x:x+w]
            for horizontal, density in ((True, crop.mean(axis=1)), (False, crop.mean(axis=0))):
                length = len(density)
                white = np.r_[False, density <= .006, False]
                edges = np.flatnonzero(white[1:] != white[:-1])
                for first, last in zip(edges[::2], edges[1::2]):
                    if last - first < max(4, length * .008) or first < length * .09 or last > length * .91:
                        continue
                    near = max(3, round(length * .022))
                    if min(density[max(0, first-near):first].max(),
                           density[last:min(length, last+near)].max()) < .42:
                        continue
                    cut = (first + last) // 2
                    index = 1 if horizontal else 0
                    limit = (y if horizontal else x) + cut
                    before = [r for r in items if r.box[index] + r.box[index+2] <= limit]
                    after = [r for r in items if r.box[index] >= limit]
                    if not before or not after or len(before) + len(after) != len(items):
                        continue
                    if horizontal:
                        visit(before, x, y, w, cut)
                        visit(after, x, y+cut, w, h-cut)
                    elif right_to_left:
                        visit(after, x+cut, y, w-cut, h)
                        visit(before, x, y, cut, h)
                    else:
                        visit(before, x, y, cut, h)
                        visit(after, x+cut, y, w-cut, h)
                    return
        groups.append(sort_regions(items, right_to_left))

    visit(regions, 0, 0, width, height)
    return [(number if len(groups) > 1 else None, region)
            for number, group in enumerate(groups, 1) for region in group]
