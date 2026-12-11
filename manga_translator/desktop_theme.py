"""Graphite native desktop theme with DPI-sized, antialiased ttk surfaces."""

import os
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from .queue_panel import ACCENT, ACTIVE, BG, EDGE, FIELD, GREEN, MUTED, PANEL, RED, TEXT
from .ui_widgets import SelectableLabel

HOVER = "#302e3d"
PRESS = "#474052"
FOCUS = "#b58ce8"
ON_ACCENT = "#1a1424"
ACCENT_HOVER = "#d6b7fb"
ACCENT_PRESS = "#ad83e5"
DISABLED = "#242532"
DISABLED_TEXT = "#858595"
UI_FONT = "Segoe UI" if os.name == "nt" else "Helvetica"


def enable_system_dpi_awareness():
    """Request crisp system-DPI rendering before the first Windows HWND exists."""
    if os.name != "nt":
        return
    try:
        # Keep Tk's coordinates/system menu behavior on its system-DPI path.
        # If the launcher already declared DPI awareness Windows keeps that setting.
        from ctypes import windll
        windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


class DesktopTheme:
    def __init__(self, root):
        self.root = root
        self.scale = max(.9, min(3., root.winfo_fpixels("1i") / 96.))
        self.images = []
        self.surfaces = {}

    def px(self, value):
        return max(1, round(value * self.scale))

    def rounded(self, fill, edge, radius):
        """Generate small nine-slice stamps; Tk stretches their center without stretching corners."""
        key = (fill, edge, radius)
        if key in self.surfaces:
            return self.surfaces[key]
        r = self.px(radius)
        pad = r + self.px(2)
        # Tk tiles the middle of its nine-slice image. A wide tile avoids
        # hundreds of tiny blits for each large entry and button.
        size = 2 * pad + self.px(64)
        aa = 4
        raster = Image.new("RGBA", (size * aa, size * aa))
        draw = ImageDraw.Draw(raster)
        draw.rounded_rectangle((aa, aa, (size - 1) * aa - 1, (size - 1) * aa - 1),
                               radius=r * aa, fill=fill, outline=edge, width=aa)
        # Blend tiny corner pixels once. Repeating alpha over a stretched ttk
        # element makes Tk composite the whole control again on every expose.
        backing = Image.new("RGBA", raster.size, PANEL)
        bitmap = Image.alpha_composite(backing, raster).resize((size, size), Image.Resampling.LANCZOS)
        image = ImageTk.PhotoImage(bitmap.convert("RGB"), master=self.root)
        self.images.append(image)
        self.surfaces[key] = (image, pad)
        return image, pad

    def indicator(self, selected=False, disabled=False, focused=False, switch=False):
        aa = 4
        width, height = self.px(34 if switch else 16), self.px(18 if switch else 16)
        image = Image.new("RGBA", (width * aa, height * aa))
        draw = ImageDraw.Draw(image)
        fill = (ACCENT if selected else FIELD) if not disabled else DISABLED
        border = (FOCUS if focused else ACCENT if selected and not disabled else EDGE)
        draw.rounded_rectangle((aa, aa, (width - 1) * aa - 1, (height - 1) * aa - 1),
                               radius=(height // 2 if switch else self.px(4)) * aa,
                               outline=border, fill=fill, width=aa)
        if switch:
            r = max(3, height // 2 - self.px(3))
            center = width - height / 2 if selected else height / 2
            y = height / 2
            draw.ellipse(((center-r)*aa, (y-r)*aa, (center+r)*aa-1, (y+r)*aa-1),
                         fill=ON_ACCENT if selected and not disabled else MUTED)
        elif selected:
            x, y = width * aa, height * aa
            draw.line([(x*.25,y*.51),(x*.43,y*.68),(x*.74,y*.34)],
                      fill=ON_ACCENT if not disabled else MUTED, width=aa * 2, joint="curve")
        photo = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS), master=self.root)
        self.images.append(photo)
        return photo

    def chevron(self, color):
        aa = 4
        width, height = self.px(21), self.px(12)
        image = Image.new("RGBA", (width * aa, height * aa))
        draw = ImageDraw.Draw(image)
        w, h = width * aa, height * aa
        draw.line(((w * .27, h * .38), (w * .5, h * .68), (w * .73, h * .38)),
                  fill=color, width=max(1, self.px(2)) * aa, joint="curve")
        photo = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS), master=self.root)
        self.images.append(photo)
        return photo

    @staticmethod
    def replace(layout, old, new):
        return [(new if element == old else element, {
                    **options,
                    **({"children": DesktopTheme.replace(options["children"], old, new)}
                       if "children" in options else {}),
                }) for element, options in layout]

    def _surface(self, style, element, factory, states, radius=8):
        normal, pad = self.rounded(*factory, radius)
        variants = [(*state, self.rounded(*colors, radius)[0]) for state, colors in states]
        style.element_create(element, "image", normal, *variants, border=pad, padding=self.px(2),
                             width=2 * pad, height=2 * pad, sticky="nsew")

    def paint(self):
        root = self.root
        root.configure(background=BG)
        theme = ttk.Style(root)
        # Native Tk widgets, with a clam-derived theme so entry bindings and OS dialogs stay intact.
        name = "MangaGraphite"
        if name in theme.theme_names():
            theme.theme_use(name)
            theme = ttk.Style(root)
            if getattr(root, "_manga_theme", None) is not None:
                return
        else:
            theme.theme_create(name, parent="clam")
            theme.theme_use(name)
        root._manga_theme = self
        font = UI_FONT
        if os.name == "nt" and "Segoe UI Variable Text" in tkfont.families(root):
            font = "Segoe UI Variable Text"
        for alias in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkCaptionFont"):
            tkfont.nametofont(alias, root=root).configure(family=font, size=10)
        if os.name != "nt":
            tkfont.nametofont("TkMenuFont", root=root).configure(family=font, size=10)
        theme.configure(".", font=(font, 10), background=BG, foreground=TEXT, troughcolor=BG,
                        bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE, focuscolor=FOCUS)
        theme.configure("Panel.TFrame", background=PANEL)
        theme.configure("Sidebar.TFrame", background=PANEL)
        # A scroll viewport may briefly clip a section to a line. Keep card
        # containers native; reserve image borders for controls with a minimum size.
        theme.configure("Card.TFrame", background=PANEL, bordercolor=EDGE, borderwidth=1, relief="solid")

        for name, background, foreground in (
                ("TLabel", BG, TEXT), ("Panel.TLabel", PANEL, TEXT), ("Muted.TLabel", BG, MUTED),
                ("PanelMuted.TLabel", PANEL, MUTED), ("PanelTitle.TLabel", PANEL, TEXT),
                ("Gpu.TLabel", PANEL, GREEN), ("Chip.TLabel", PANEL, ACCENT)):
            theme.configure(name, background=background, foreground=foreground)
        theme.configure("Title.TLabel", font=(font, 25, "bold"))
        theme.configure("Brand.TLabel", background=PANEL, foreground=ACCENT, font=(font, 16, "bold"))
        theme.configure("Section.TLabel", font=(font, 13, "bold"))
        theme.configure("PanelTitle.TLabel", font=(font, 13, "bold"))
        theme.configure("Gpu.TLabel", font=(font, 10, "bold"))
        theme.configure("Chip.TLabel", font=(font, 10, "bold"))
        theme.configure("TSeparator", background=EDGE, borderwidth=0)

        for style_name, normal, hover, pressed, foreground, anchored in (
                ("TButton", (FIELD, EDGE), (HOVER, FOCUS), (PRESS, FOCUS), TEXT, False),
                ("Choice.TButton", (FIELD, EDGE), (HOVER, FOCUS), (PRESS, FOCUS), TEXT, True),
                ("Accent.TButton", (ACCENT, ACCENT), (ACCENT_HOVER, ACCENT_HOVER), (ACCENT_PRESS, ACCENT_PRESS), ON_ACCENT, False),
                ("Nav.TButton", (PANEL, PANEL), (HOVER, HOVER), (PRESS, PRESS), TEXT, True),
                ("Selected.Nav.TButton", (ACCENT, ACCENT), (ACCENT_HOVER, ACCENT_HOVER),
                 (ACCENT_PRESS, ACCENT_PRESS), ON_ACCENT, True),
                ("Danger.TButton", (FIELD, EDGE), ("#44313d", RED), ("#583741", RED), RED, False)):
            element = "Manga." + style_name.replace(".", "_")
            self._surface(theme, element, normal, (
                (("disabled",), (DISABLED, DISABLED)), (("pressed",), pressed),
                (("focus", "active"), (hover[0], TEXT)), (("focus",), (normal[0], TEXT)),
                (("active",), hover),
            ))
            theme.layout(style_name, [(element, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})
            ]})])
            theme.configure(style_name, foreground=foreground, background=PANEL,
                            anchor="w" if anchored else "center", padding=(self.px(13), self.px(8)),
                            width=0,  # Tk measures the whole label, including textvariable changes.
                            font=(font, 10, "bold" if style_name in {"Accent.TButton", "Selected.Nav.TButton"} else "normal"))
            theme.map(style_name, foreground=[("disabled", DISABLED_TEXT)])

        entry_states = ((("disabled",), (DISABLED, EDGE)), (("invalid",), (FIELD, RED)),
                        (("focus",), (FIELD, FOCUS)), (("active",), (FIELD, MUTED)))
        for kind, field in (("TEntry", "Entry.field"), ("TCombobox", "Combobox.field"),
                            ("TMenubutton", "Menubutton.border"), ("TSpinbox", "Spinbox.field")):
            element = "Manga." + kind
            self._surface(theme, element, (FIELD, EDGE), entry_states, radius=7)
            theme.layout(kind, self.replace(theme.layout(kind), field, element))
            theme.configure(kind, fieldbackground=FIELD, background=PANEL, foreground=TEXT,
                            insertcolor=TEXT, selectbackground=ACTIVE, selectforeground=TEXT,
                            arrowcolor=TEXT, padding=(self.px(9), self.px(7)))
            theme.map(kind, fieldbackground=[("readonly", FIELD), ("disabled", DISABLED)],
                      foreground=[("disabled", DISABLED_TEXT), ("readonly", TEXT)])
        arrow, dim_arrow = self.chevron(TEXT), self.chevron(DISABLED_TEXT)
        theme.element_create("Manga.Combobox.downarrow", "image", arrow, ("disabled", dim_arrow))
        theme.element_create("Manga.Menubutton.indicator", "image", arrow, ("disabled", dim_arrow))
        theme.layout("TCombobox", [("Manga.TCombobox", {"sticky": "nsew", "children": [
            ("Manga.Combobox.downarrow", {"side": "right", "sticky": ""}),
            ("Combobox.padding", {"sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]}),
        ]})])
        theme.layout("TMenubutton", [("Manga.TMenubutton", {"sticky": "nsew", "children": [
            ("Manga.Menubutton.indicator", {"side": "right", "sticky": "e"}),
            ("Menubutton.padding", {"sticky": "nsew", "children": [
                ("Menubutton.label", {"side": "left", "sticky": "w"})
            ]}),
        ]})])
        theme.configure("Model.TMenubutton", anchor="w")

        check_base = theme.layout("TCheckbutton")
        for style_name, switch in (("TCheckbutton", False), ("Switch.TCheckbutton", True)):
            element = "Manga." + style_name.replace(".", "_")
            theme.element_create(element, "image", self.indicator(switch=switch),
                                 ("disabled", "selected", self.indicator(True, True, switch=switch)),
                                 ("disabled", self.indicator(disabled=True, switch=switch)),
                                 ("focus", "selected", self.indicator(True, focused=True, switch=switch)),
                                 ("focus", self.indicator(focused=True, switch=switch)),
                                 ("selected", self.indicator(True, switch=switch)),
                                 padding=(0, 0, self.px(8), 0), sticky="w")
            theme.layout(style_name, self.replace(check_base, "Checkbutton.indicator", element))
            supported_background = PANEL if switch else BG
            theme.configure(style_name, indicatorcolor=FIELD, background=supported_background, foreground=TEXT,
                            padding=(0, self.px(6)))
            theme.map(style_name, background=[("active", supported_background)],
                      foreground=[("disabled", DISABLED_TEXT)])

        theme.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                        borderwidth=0, rowheight=self.px(33))
        theme.configure("Treeview.Heading", background=FIELD, foreground=MUTED,
                        padding=(self.px(8), self.px(7)), font=(font, 9, "bold"))
        theme.map("Treeview.Heading", background=[("active", HOVER)])
        theme.map("Treeview", background=[("selected", ACTIVE)], foreground=[("selected", TEXT)])
        theme.configure("Queue.Treeview", background=BG, fieldbackground=BG,
                        font=(font, 11), rowheight=self.px(58))
        theme.configure("Queue.Treeview.Heading", background=FIELD, foreground=MUTED,
                        borderwidth=1, bordercolor=EDGE, lightcolor=FIELD, darkcolor=EDGE,
                        padding=(self.px(7), self.px(6)))
        theme.map("Queue.Treeview.Heading", background=[("active", ACTIVE)])
        for orientation in ("Horizontal", "Vertical"):
            style_name = f"{orientation}.TScrollbar"
            theme.configure(style_name, background=FIELD, troughcolor=BG, arrowcolor=MUTED, borderwidth=0)
            theme.map(style_name, background=[("active", HOVER)])
        theme.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD, borderwidth=0,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        for pattern, color in (
                ("*TCombobox*Listbox.background", FIELD), ("*TCombobox*Listbox.foreground", TEXT),
                ("*TCombobox*Listbox.selectBackground", ACTIVE), ("*TCombobox*Listbox.selectForeground", TEXT)):
            root.option_add(pattern, color)
        # Native Windows menus should not be owner-styled by the app theme.
        if os.name != "nt":
            for pattern, color in (
                    ("*Menu.background", PANEL), ("*Menu.foreground", TEXT), ("*Menu.activeBackground", ACTIVE),
                    ("*Menu.activeForeground", TEXT), ("*Menu.disabledForeground", DISABLED_TEXT)):
                root.option_add(pattern, color)


def apply_theme(root):
    DesktopTheme(root).paint()


def section_card(parent, title, caption=None, *, expand=False):
    """Common framed form section with an in-card selectable heading and description."""
    card = ttk.Frame(parent, style="Card.TFrame", padding=(16, 13))
    card.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
    section_heading(card, title, caption)
    return card


def section_heading(parent, title, caption=None):
    SelectableLabel(parent, text=title, style="PanelTitle.TLabel").pack(fill="x", pady=(1, 5))
    if caption:
        SelectableLabel(parent, text=caption, style="PanelMuted.TLabel", wraplength=480).pack(fill="x", pady=(0, 10))
