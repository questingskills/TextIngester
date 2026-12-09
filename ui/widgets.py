"""Reusable widgets and helpers shared by the tabs."""

import tkinter as tk
from tkinter import ttk, filedialog

from PIL import Image, ImageOps, ImageTk
from tkinterdnd2 import DND_FILES

from core.pages import IMAGE_EXTS
from . import theme

IMAGE_FILETYPES = [("Images", " ".join("*" + e for e in IMAGE_EXTS)), ("All files", "*.*")]


def ask_image_files(parent, title):
    return list(filedialog.askopenfilenames(parent=parent, title=title, filetypes=IMAGE_FILETYPES))


def load_photo(path, max_w, max_h):
    """Open an image (fixing phone rotation) scaled to fit max_w x max_h, as a Tk PhotoImage."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((max(50, max_w), max(50, max_h)), Image.LANCZOS)
    return ImageTk.PhotoImage(img)


def add_drop_target(widget, on_paths, on_enter=None, on_leave=None):
    """Make `widget` accept dropped files; on_paths(list_of_paths) is called on drop."""
    widget.drop_target_register(DND_FILES)

    def dropped(event):
        if on_leave:
            on_leave()
        on_paths(list(widget.tk.splitlist(event.data)))
        return event.action

    widget.dnd_bind("<<Drop>>", dropped)
    if on_enter:
        widget.dnd_bind("<<DropEnter>>", lambda e: (on_enter(), e.action)[1])
    if on_leave:
        widget.dnd_bind("<<DropLeave>>", lambda e: (on_leave(), e.action)[1])


def scrolled(parent, widget_cls, **kw):
    """Create widget_cls inside a frame with a vertical scrollbar. Returns (frame, widget)."""
    frame = ttk.Frame(parent)
    widget = widget_cls(frame, **kw)
    bar = ttk.Scrollbar(frame, command=widget.yview)
    widget.configure(yscrollcommand=bar.set)
    widget.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return frame, widget


class HatchRule(tk.Canvas):
    """A divider drawn like pen hatching: short diagonal strokes over a hairline."""

    def __init__(self, master, height=9, spacing=5, color=None, bg=None):
        super().__init__(master, height=height, bg=bg or theme.PAPER, highlightthickness=0, bd=0)
        self._h, self._spacing, self._color = height, spacing, color or theme.INK_SOFT
        self.bind("<Configure>", lambda e: self._draw(e.width))

    def _draw(self, width):
        self.delete("all")
        h = self._h
        for x in range(0, width + h, self._spacing):
            self.create_line(x, h - 2, x + h - 4, 1, fill=self._color, width=1)
        self.create_line(0, h - 1, width, h - 1, fill=theme.INK, width=1)


def split_evenly(paned, fraction=0.5):
    """Place a 2-pane PanedWindow's sash at `fraction` once it has a real size
    (otherwise the pane with the larger requested width swallows the other)."""
    def place(_event=None):
        width = paned.winfo_width()
        if width > 50:
            paned.sashpos(0, int(width * fraction))
            paned.unbind("<Configure>", bind_id)
    bind_id = paned.bind("<Configure>", place, add="+")


def section_header(parent, title, help_text=None, wraplength=600, top=0):
    """Serif heading, a short hatched rule, then optional muted help text."""
    ttk.Label(parent, text=title, style="Heading.TLabel").pack(anchor="w", pady=(top, 0))
    HatchRule(parent, height=6, spacing=4, color=theme.RULE).pack(fill="x", pady=(2, 6))
    if help_text:
        ttk.Label(parent, text=help_text, style="Muted.TLabel", wraplength=wraplength,
                  justify="left").pack(anchor="w", pady=(0, 6))


class DropZone(tk.Canvas):
    """Click-or-drop target: a dashed sheet with the hand-drawn column beside the prompt."""

    def __init__(self, master, title, hint, on_paths, on_click=None, height=150):
        super().__init__(master, height=height, bg=theme.SHEET, highlightthickness=0, bd=0,
                         cursor="hand2" if on_click else "")
        self._title, self._hint, self._hover = title, hint, False
        self._art = theme.ink_image("column.png", height=height - 28)
        self.bind("<Configure>", lambda e: self._draw())
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())
        add_drop_target(self, on_paths, on_enter=lambda: self._set_hover(True),
                        on_leave=lambda: self._set_hover(False))

    def _set_hover(self, hover):
        self._hover = hover
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        self.configure(bg=theme.PAPER_DEEP if self._hover else theme.SHEET)
        self.create_rectangle(6, 6, w - 7, h - 7, outline=theme.INK if self._hover else theme.INK_SOFT,
                              width=2 if self._hover else 1, dash=() if self._hover else (5, 4))
        art_w = self._art.width()
        self.create_image(22, h // 2, image=self._art, anchor="w")
        text_x = 22 + art_w + max(14, (w - 22 - art_w - 180) // 2)
        self.create_text(text_x, h // 2 - 12, text=self._title, font=theme.FONTS["drop"],
                         fill=theme.INK, anchor="w")
        self.create_text(text_x, h // 2 + 14, text=self._hint, font=theme.FONTS["drop_hint"],
                         fill=theme.MUTED, anchor="w")


class ImagePreview(ttk.Label):
    """Shows an image scaled to fit, re-rendering (debounced) when resized.
    With no image, shows the faded column and an optional caption."""

    def __init__(self, master, placeholder_text="", **kw):
        kw.setdefault("style", "Preview.TLabel")
        super().__init__(master, anchor="center", compound="top", **kw)
        self._path = None
        self._photo = None
        self._after = None
        self._placeholder_text = placeholder_text
        self.bind("<Configure>", lambda e: self._schedule())

    def show(self, path):
        self._path = path
        self._render()

    def _schedule(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(120, self._render)

    def _render(self):
        self._after = None
        if not self._path:
            h = max(120, min(420, self.winfo_height() - 90)) // 20 * 20   # bucketed so the cache stays small
            self._photo = theme.ink_image("column.png", height=h, opacity=0.22)
            self.configure(image=self._photo, text=self._placeholder_text, compound="top")
            return
        w, h = self.winfo_width() - 8, self.winfo_height() - 8
        if w < 50 or h < 50:
            w, h = 500, 650
        try:
            self._photo = load_photo(self._path, w, h)
            self.configure(image=self._photo, text="", compound="center")
        except Exception as e:  # noqa: BLE001 - any unreadable image just shows a message
            self.configure(image="", text=f"Can't preview image:\n{e}")


class NumberSetting(ttk.Spinbox):
    """A Spinbox bound to an integer store setting, clamped to [from_, to]."""

    def __init__(self, master, store, key, from_, to, increment=1, width=5):
        self.store, self.key, self.lo, self.hi = store, key, from_, to
        self.var = tk.IntVar(value=store.settings[key])
        super().__init__(master, from_=from_, to=to, increment=increment, width=width,
                         textvariable=self.var, command=self.commit)
        self.bind("<FocusOut>", lambda e: self.commit())
        self.bind("<Return>", lambda e: self.commit())

    def commit(self):
        """Validate the typed value and save it. Returns the saved value."""
        try:
            value = max(self.lo, min(self.hi, int(self.var.get())))
        except (tk.TclError, ValueError):
            value = self.store.settings[self.key]
        self.var.set(value)
        self.store.set_setting(self.key, value)
        return value


class CheckSetting(ttk.Checkbutton):
    """A Checkbutton bound to a boolean store setting."""

    def __init__(self, master, store, key, text):
        self.var = tk.BooleanVar(value=store.settings[key])
        super().__init__(master, text=text, variable=self.var,
                         command=lambda: store.set_setting(key, self.var.get()))

    def get(self):
        return self.var.get()
