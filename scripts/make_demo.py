"""Generate original comic pages and the geometry used to verify preservation."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(__file__).resolve().parents[1] / ".assets" / "fonts"
DIALOGUES = {
    "en": ("The storm is getting closer.", "We'll wait here until morning."),
    "ja": ("嵐が近づいている。", "朝までここで待とう。"),
    "ko": ("폭풍이 다가오고 있어.", "아침까지 여기서 기다리자."),
    "zh": ("暴风雨越来越近了。", "我们在这里等到早上吧。"),
}
W, H = 840, 1080
TOP_BUBBLE = (417, 89, 771, 277)
LOWER_BUBBLE = (75, 918, 505, 1026)
EXTERIOR_EFFECT = (100, 399, 329, 503)
INTERIOR_EFFECT = (600, 672, 758, 764)


def centered(draw, box, text, font, fill):
    x1, y1, x2, y2 = box
    draw.text(((x1 + x2) // 2, (y1 + y2) // 2), text, font=font, anchor="mm", fill=fill)


def scene(draw, paper, shadow, line, effect_font):
    draw.rectangle((38, 42, 801, 572), fill=paper, outline=line, width=5)
    draw.rectangle((38, 605, 801, 1047), fill=paper, outline=line, width=5)

    # Mountain ridges and rain behind the signal tower.
    draw.polygon([(43, 525), (212, 278), (288, 393), (370, 242), (545, 488),
                  (695, 359), (797, 462), (797, 568), (43, 568)], fill=shadow, outline=line, width=4)
    draw.line([(211, 290), (243, 354), (277, 388)], fill=line, width=4)
    draw.line([(373, 252), (405, 342), (439, 366), (481, 430)], fill=line, width=4)
    for x in range(72, 405, 28):
        for y in range(90, 275, 46):
            draw.line((x, y, x - 13, y + 23), fill=shadow, width=3)
    draw.polygon([(606, 567), (625, 419), (672, 419), (692, 567)], fill=(210, 210, 209), outline=line, width=4)
    draw.rectangle((621, 374, 674, 419), fill=paper, outline=line, width=5)
    draw.polygon([(611, 374), (648, 345), (685, 373)], fill=line)
    draw.line((648, 378, 648, 418), fill=line, width=4)
    draw.line((619, 467, 677, 467), fill=line, width=4)
    draw.line((616, 508, 684, 508), fill=line, width=4)

    draw.polygon([(43, 896), (263, 692), (581, 692), (796, 894), (796, 1042), (43, 1042)],
                 fill=shadow, outline=line, width=5)
    draw.rectangle((332, 765, 521, 939), fill=paper, outline=line, width=5)
    draw.rectangle((350, 783, 503, 918), fill=shadow, outline=line, width=4)
    draw.line((427, 784, 427, 918), fill=line, width=5)
    draw.line((350, 849, 503, 849), fill=line, width=5)
    for x in range(65, 789, 38):
        draw.line((x, 954, x - 14, 1000), fill=line, width=2)

    draw.polygon([(101, 465), (135, 450), (127, 414), (163, 428), (185, 400), (208, 425),
                  (259, 405), (257, 435), (306, 437), (294, 458), (321, 473), (255, 495),
                  (219, 483), (181, 499), (153, 483), (114, 492)],
                 fill=line)
    centered(draw, (133, 420, 286, 479), "KRAK!", effect_font, "white")


def bubble(draw, box, line, shape, fill="white"):
    if shape == "oval":
        draw.ellipse(box, fill=fill, outline=line, width=5)
    else:
        draw.rounded_rectangle(box, radius=18, fill=fill, outline=line, width=5)


def make_page(language, cjk_font, cjk_index):
    tones = {
        "en": ((228, 230, 234), (79, 84, 94), (22, 27, 38)),
        "ja": ((228, 228, 228), (112, 112, 112), (22, 22, 22)),
        "ko": ((221, 229, 211), (96, 114, 93), (30, 45, 37)),
        "zh": ((223, 228, 239), (99, 107, 129), (36, 44, 58)),
    }
    paper, shadow, line = tones[language]
    image = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(image)
    effect = ImageFont.truetype(str(FONT_DIR / "ComicNeue-BoldItalic.ttf"), 43)
    scene(draw, paper, shadow, line, effect)
    top = (509, 64, 712, 426) if language == "ja" else TOP_BUBBLE
    bubble(draw, top, line, "oval")
    # Use a light nonuniform paper tint in the narration block.
    bubble(draw, LOWER_BUBBLE, line, "caption")
    x1, y1, x2, y2 = LOWER_BUBBLE
    for y in range(y1 + 6, y2 - 5):
        tone = 222 + (y - y1) // 5
        draw.line((x1 + 13, y, x2 - 13, y), fill=(tone, tone, tone))
    bubble(draw, INTERIOR_EFFECT, line, "oval")
    source1, source2 = DIALOGUES[language]
    if language == "en":
        regular = ImageFont.truetype(str(FONT_DIR / "ComicNeue-Regular.ttf"), 29)
        bold = ImageFont.truetype(str(FONT_DIR / "ComicNeue-Bold.ttf"), 34)
        centered(draw, (top[0], top[1] + 45, top[2], top[1] + 103), "The storm is", bold, line)
        centered(draw, (top[0], top[1] + 86, top[2], top[1] + 144), "getting closer.", bold, line)
        centered(draw, LOWER_BUBBLE, source2, regular, line)
    else:
        regular = ImageFont.truetype(str(cjk_font), 28, index=cjk_index)
        if language == "ja":
            draw.text(((top[0] + top[2]) // 2, (top[1] + top[3]) // 2),
                      source1, font=regular, fill=line, anchor="mm", direction="ttb",
                      language="ja")
        else:
            centered(draw, top, source1, regular, line)
        centered(draw, LOWER_BUBBLE, source2, regular, line)
    centered(draw, INTERIOR_EFFECT,
             {"en": "BANG!", "ja": "ドン", "ko": "쾅!", "zh": "砰!"}[language],
             (ImageFont.truetype(str(FONT_DIR / "ComicNeue-Bold.ttf"), 32)
              if language == "en" else regular), line)
    return image, {
        "language": language, "targets": [top, LOWER_BUBBLE],
        "sfx": [EXTERIOR_EFFECT, INTERIOR_EFFECT], "dialogue": [source1, source2],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--cjk-font", type=Path, default=Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    parser.add_argument("--cjk-index", type=int, default=0, help="Index der Schrift in einer TTC-Datei")
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    truth = {}
    for language in DIALOGUES:
        name = f"{language}.png"
        image, truth[name] = make_page(language, args.cjk_font, args.cjk_index)
        image.save(args.destination / name)
    (args.destination / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
