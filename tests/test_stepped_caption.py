"""Only right-to-left stepped captions start in their upper-right lobe."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

from manga_translator import ocr, render


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"


class SteppedCaptionTests(TestCase):
    def setUp(self):
        self.mask = np.zeros((204, 160), np.uint8)
        self.mask[4:133, 82:156] = 255
        self.mask[62:200, 4:104] = 255

    def test_only_stable_rectangular_lobes_activate_stepped_typesetting(self):
        self.assertTrue(render._stepped_caption(self.mask))
        self.assertFalse(render._stepped_caption(np.full_like(self.mask, 255)))
        oval = cv2.ellipse(np.zeros_like(self.mask), (80, 102), (76, 96), 0, 0, 360, 255, cv2.FILLED)
        self.assertFalse(render._stepped_caption(oval))
        self.assertFalse(render._stepped_caption(np.fliplr(self.mask)))

    def assert_two_blocks(self, placements, boxes):
        groups = [[], []]
        for runs, x, baseline in placements:
            rects = [(x + offset + left, baseline + top, x + offset + right, baseline + bottom)
                     for text, offset, font in runs
                     for left, top, right, bottom in [font.getbbox(text, anchor="ls")]]
            matches = [i for i, (x0, y0, x1, y1) in enumerate(boxes)
                       if all(x0 <= left <= right < x1 and y0 <= top <= bottom < y1
                              for left, top, right, bottom in rects)]
            self.assertEqual(len(matches), 1, "A line spans the hidden seam or leaves its own rectangle")
            groups[matches[0]].extend(word for text, _, _ in runs for word in text.split())
        self.assertTrue(all(len(group) >= 2 for group in groups))
        return groups

    def test_draw_starts_in_top_right_then_flows_to_lower_left_without_touching_art(self):
        gray = np.where(self.mask > 0, 255, 25).astype(np.uint8)
        gray[84:95, 31:90] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        original = rgb.copy()
        region = ocr.Region((0, 0, 160, 204), self.mask)
        reading = ocr.Reading("en", "Original", 0.0, [(31, 84, 59, 11)], False)
        text = "Ein freundlicher junger Mann, der äußerst gut aussah."
        with patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw:
            self.assertEqual(render.replace(rgb, gray, region, reading, text, FONTS)[0], "übersetzt")
        lines = draw.call_args.args[1]
        first_runs, first_x, first_y = lines[0]
        self.assertTrue(first_runs[0][0].startswith("Ein"))
        self.assertGreater(first_x, 82)
        self.assertLessEqual(first_y, 66)
        self.assertLess(lines[-1][1], 82)
        self.assert_two_blocks(lines, render._stepped_caption(self.mask))
        self.assertTrue(np.array_equal(rgb[self.mask == 0], original[self.mask == 0]))

    def test_long_caption_without_dictionary_uses_both_lobes_not_only_join(self):
        # A long second word cannot fill the upper lobe without a dictionary,
        # but that is no reason to squeeze the whole caption into its middle.
        gray = np.where(self.mask > 0, 255, 25).astype(np.uint8)
        gray[85:93, 26:80] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        original = rgb.copy()
        region = ocr.Region((0, 0, 160, 204), self.mask)
        reading = ocr.Reading("en", "Original", 0.0, [(26, 85, 54, 8)], False)
        text = "ein freundlicher, junger, junger Mann, der äußerst gutaussehend,"
        with (patch.object(render, "_word_breaks", return_value=()),
              patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw):
            self.assertEqual(render.replace(rgb, gray, region, reading, text, FONTS)[0], "übersetzt")
        lines = draw.call_args.args[1]
        first_runs, first_x, first_y = lines[0]
        self.assertEqual(first_runs[0][0], "ein")
        self.assertGreater(first_x, 82)
        # Vertically center the blocks in their full overlapping lobes, not
        # in two artificially short boxes separated by a large empty gutter.
        self.assertLess(first_y, 83)
        last_runs, last_x, last_y = lines[-1]
        self.assertIn("gutaussehend,", last_runs[0][0])
        self.assertLess(last_x, 82)
        self.assertGreater(last_y, 133)
        upper, lower = self.assert_two_blocks(lines, render._stepped_caption(self.mask))
        self.assertEqual(" ".join(upper + lower), text)
        sizes = {font.size for runs, _, _ in lines for _, _, font in runs}
        self.assertEqual(len(sizes), 1)
        self.assertGreaterEqual(next(iter(sizes)), 14)
        upper_lines = []
        word_count = 0
        for line in lines:
            if word_count == len(upper):
                break
            upper_lines.append(line)
            word_count += sum(len(text.split()) for text, _, _ in line[0])
        lower_lines = lines[len(upper_lines):]
        self.assertTrue(render._separate_blocks(upper_lines, lower_lines, gap=3))
        for group, box in zip((upper_lines, lower_lines), render._stepped_caption(self.mask), strict=True):
            extents = render._placement_bounds(group)
            block_center = (extents[0][1] + extents[-1][3]) / 2
            box_center = (box[1] + box[3]) / 2
            self.assertLess(abs(block_center - box_center), 8)
        self.assertTrue(np.array_equal(rgb[self.mask == 0], original[self.mask == 0]))

    def test_short_caption_is_not_split_into_single_words(self):
        boxes = render._stepped_caption(self.mask)
        paths = tuple(FONTS / f"ComicNeue-{style}.ttf" for style in ("Regular", "Bold"))
        layout = render._stepped_layout(render._words("Oh nein!"), self.mask, boxes, paths, 16, 11)
        self.assertEqual(layout[0][0][0][0], "Oh nein!")
        self.assertLess(layout[-1][2], boxes[0][3])
