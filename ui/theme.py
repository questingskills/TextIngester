"""Pen-and-ink theme: warm paper, black ink, a classical serif, and the hand-drawn column.

Every colour, font and ttk style lives here; widgets refer to styles by name
(e.g. style="Muted.TLabel") and plain-tk widgets are styled with style_text()/style_listbox().
"""

import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from PIL import Image, ImageTk

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

# ---------------------------------------------------------------- palette
PAPER = "#efe8e0"        # window background: the sketchbook page
PAPER_DEEP = "#e4dad0"   # tabs, headings, matte behind photos
SHEET = "#f9f5ef"        # fresh sheet: text boxes, lists
RULE = "#cdbfb1"         # hairlines and borders
INK = "#1c1a18"          # pen ink: text, primary buttons, selections
INK_SOFT = "#4a443e"
MUTED = "#7b7168"
OK = "#3e6a3a"
WARN = "#94570f"
ERROR = "#9b2c22"

COLORS = {"paper": PAPER, "paper_deep": PAPER_DEEP, "sheet": SHEET, "rule": RULE, "ink": INK,
          "ink_soft": INK_SOFT, "muted": MUTED, "ok": OK, "warn": WARN, "error": ERROR}

# ---------------------------------------------------------------- type
SERIF = "Palatino Linotype"     # display + UI; falls back below if missing
READING = "Georgia"             # editable text: easy on the eyes for long reading
FONTS = {
    "title": (SERIF, 24),
    "tagline": (SERIF, 11, "italic"),
    "tab": (SERIF, 12),
    "heading": (SERIF, 13, "bold"),
    "page_title": (SERIF, 12, "bold"),
    "body": (SERIF, 10),
    "small": (SERIF, 9),
    "button": (SERIF, 10),
    "list": (SERIF, 11),
    "text": (READING, 12),
    "drop": (SERIF, 14),
    "drop_hint": (SERIF, 10, "italic"),
}

SAMPLE_ROW_HEIGHT = 64          # sample list rows hold a thumbnail
THUMB_SIZE = (84, 58)


def _resolve_fonts(root):
    """Swap in fallbacks if the classical fonts aren't installed."""
    global SERIF, READING
    families = set(tkfont.families(root))
    if SERIF not in families:
        SERIF = next((f for f in ("Book Antiqua", "Constantia", "Georgia", "Times New Roman") if f in families), "TkDefaultFont")
    if READING not in families:
        READING = SERIF
    for key, spec in FONTS.items():
        FONTS[key] = (READING if key == "text" else SERIF,) + tuple(spec[1:])


# ---------------------------------------------------------------- images
_image_cache = {}


def asset(name):
    return os.path.join(ASSET_DIR, name)


def ink_image(name, height=None, width=None, opacity=1.0):
    """A transparent ink asset scaled to height/width, optionally faded. Cached PhotoImage."""
    key = (name, height, width, opacity)
    if key not in _image_cache:
        img = Image.open(asset(name)).convert("RGBA")
        if height or width:
            scale = min((height or 10**6) / img.height, (width or 10**6) / img.width)
            img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))),
                             Image.Resampling.LANCZOS)
        if opacity < 1:
            img.putalpha(img.getchannel("A").point(lambda a: int(a * opacity)))
        _image_cache[key] = ImageTk.PhotoImage(img)
    return _image_cache[key]


# ---------------------------------------------------------------- plain tk widgets
def style_text(widget, font="text"):
    widget.configure(bg=SHEET, fg=INK, insertbackground=INK, selectbackground=INK, selectforeground=SHEET,
                     relief="flat", bd=0, highlightthickness=1, highlightbackground=RULE, highlightcolor=INK_SOFT,
                     font=FONTS[font], padx=14, pady=10, spacing1=2, spacing3=2)


def style_listbox(widget):
    widget.configure(bg=SHEET, fg=INK, selectbackground=INK, selectforeground=SHEET, relief="flat", bd=0,
                     highlightthickness=1, highlightbackground=RULE, highlightcolor=INK_SOFT,
                     font=FONTS["list"], activestyle="none")


# ---------------------------------------------------------------- ttk
def apply(root):
    _resolve_fonts(root)
    root.configure(bg=PAPER)
    # Note: no option_add("*Font"): it would override every ttk style's font.
    try:
        root.iconbitmap(default=asset("icon.ico"))
    except tk.TclError:
        pass

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=PAPER, foreground=INK, font=FONTS["body"], bordercolor=RULE,
                lightcolor=PAPER, darkcolor=PAPER, troughcolor=PAPER_DEEP, focuscolor=INK_SOFT,
                selectbackground=INK, selectforeground=SHEET, fieldbackground=SHEET, insertcolor=INK,
                arrowcolor=INK_SOFT)

    # labels
    s.configure("TLabel", background=PAPER, foreground=INK)
    s.configure("Title.TLabel", font=FONTS["title"])
    s.configure("Tagline.TLabel", font=FONTS["tagline"], foreground=MUTED)
    s.configure("Heading.TLabel", font=FONTS["heading"])
    s.configure("PageTitle.TLabel", font=FONTS["page_title"])
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Small.TLabel", foreground=MUTED, font=FONTS["small"])
    s.configure("Ok.TLabel", foreground=OK)
    s.configure("Warn.TLabel", foreground=WARN)
    s.configure("Error.TLabel", foreground=ERROR)
    s.configure("Preview.TLabel", background=PAPER_DEEP, foreground=MUTED, font=FONTS["tagline"])

    # buttons: ink outline on paper; primary = solid ink
    s.configure("TButton", background=PAPER, foreground=INK, bordercolor=INK_SOFT, lightcolor=PAPER,
                darkcolor=PAPER, font=FONTS["button"], padding=(12, 5), focusthickness=0)
    s.map("TButton",
          background=[("disabled", PAPER), ("pressed", RULE), ("active", PAPER_DEEP)],
          foreground=[("disabled", RULE)],
          bordercolor=[("disabled", RULE)],
          lightcolor=[("pressed", RULE), ("active", PAPER_DEEP)],
          darkcolor=[("pressed", RULE), ("active", PAPER_DEEP)])
    s.configure("Primary.TButton", background=INK, foreground=SHEET, bordercolor=INK, lightcolor=INK, darkcolor=INK)
    s.map("Primary.TButton",
          background=[("disabled", PAPER_DEEP), ("pressed", INK), ("active", INK_SOFT)],
          foreground=[("disabled", MUTED)],
          bordercolor=[("disabled", RULE)],
          lightcolor=[("disabled", PAPER_DEEP), ("active", INK_SOFT)],
          darkcolor=[("disabled", PAPER_DEEP), ("active", INK_SOFT)])

    # notebook tabs like paper index tabs
    s.configure("TNotebook", background=PAPER, borderwidth=0, tabmargins=(12, 6, 12, 0))
    s.configure("TNotebook.Tab", background=PAPER_DEEP, foreground=MUTED, font=FONTS["tab"], padding=(20, 7),
                bordercolor=RULE, lightcolor=PAPER_DEEP)
    s.map("TNotebook.Tab",
          background=[("selected", PAPER), ("active", PAPER)],
          foreground=[("selected", INK), ("active", INK_SOFT)],
          lightcolor=[("selected", PAPER)],
          expand=[("selected", (1, 2, 1, 0))])

    # lists / tables
    s.configure("Treeview", background=SHEET, fieldbackground=SHEET, foreground=INK, bordercolor=RULE,
                lightcolor=SHEET, darkcolor=SHEET, font=FONTS["body"], rowheight=26)
    s.map("Treeview", background=[("selected", INK)], foreground=[("selected", SHEET)])
    s.configure("Treeview.Heading", background=PAPER_DEEP, foreground=INK_SOFT, font=(SERIF, 10, "bold"),
                bordercolor=RULE, lightcolor=PAPER_DEEP, darkcolor=PAPER_DEEP, relief="flat", padding=(6, 4))
    s.map("Treeview.Heading", background=[("active", RULE)])
    s.configure("Samples.Treeview", rowheight=SAMPLE_ROW_HEIGHT)

    # inputs
    for widget in ("TSpinbox", "TEntry"):
        s.configure(widget, fieldbackground=SHEET, foreground=INK, bordercolor=RULE, lightcolor=SHEET,
                    darkcolor=SHEET, arrowcolor=INK_SOFT, padding=(4, 2))
        s.map(widget, bordercolor=[("focus", INK_SOFT)])
    for widget in ("TCheckbutton", "TRadiobutton"):
        s.configure(widget, background=PAPER, foreground=INK, indicatorbackground=SHEET,
                    indicatorforeground=INK, indicatormargin=(0, 0, 6, 0), focusthickness=0)
        s.map(widget, background=[("active", PAPER)], indicatorbackground=[("pressed", RULE), ("selected", SHEET)])

    # chrome
    s.configure("Vertical.TScrollbar", background=PAPER_DEEP, troughcolor=PAPER, bordercolor=PAPER,
                lightcolor=PAPER_DEEP, darkcolor=PAPER_DEEP, arrowcolor=INK_SOFT, gripcount=0)
    s.map("Vertical.TScrollbar", background=[("active", RULE)])
    s.configure("Horizontal.TProgressbar", background=INK, troughcolor=PAPER_DEEP, bordercolor=PAPER_DEEP,
                lightcolor=INK, darkcolor=INK, thickness=5)
    s.configure("TPanedwindow", background=PAPER)
    s.configure("Sash", sashthickness=8, background=PAPER, gripcount=0)
    s.configure("TSeparator", background=RULE)
    return s
