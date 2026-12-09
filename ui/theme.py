"""All colours, fonts and ttk styles live here. Restyle the app by editing this file.

Widgets refer to styles by name (e.g. style="Muted.TLabel") and to COLORS/FONTS for the
few plain-tk widgets (drop zone, text boxes) that ttk styles can't reach.
"""

from tkinter import ttk

FONT_FAMILY = "Segoe UI"

COLORS = {
    "muted": "#666666",
    "ok": "#1a7f37",
    "warn": "#b35c00",
    "error": "#c00000",
    "drop_bg": "#f3f6fb",
    "drop_hover": "#dce8fb",
    "drop_fg": "#334455",
}

FONTS = {
    "body": (FONT_FAMILY, 10),
    "text": (FONT_FAMILY, 11),          # transcription / sample text boxes
    "list": (FONT_FAMILY, 10),
    "heading": (FONT_FAMILY, 11, "bold"),
    "page_title": (FONT_FAMILY, 10, "bold"),
    "drop": (FONT_FAMILY, 11),
}

SAMPLE_ROW_HEIGHT = 64                  # sample list rows hold a thumbnail
THUMB_SIZE = (84, 58)


def apply(root):
    style = ttk.Style(root)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    style.configure("Samples.Treeview", rowheight=SAMPLE_ROW_HEIGHT)
    style.configure("Heading.TLabel", font=FONTS["heading"])
    style.configure("PageTitle.TLabel", font=FONTS["page_title"])
    style.configure("Muted.TLabel", foreground=COLORS["muted"])
    style.configure("Ok.TLabel", foreground=COLORS["ok"])
    style.configure("Warn.TLabel", foreground=COLORS["warn"])
    style.configure("Error.TLabel", foreground=COLORS["error"])
    return style
