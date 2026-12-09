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


class DropZone(tk.Label):
    """Large click-or-drop target for image files."""

    def __init__(self, master, text, on_paths, on_click=None, height=6):
        super().__init__(master, text=text, relief="groove", bd=2, height=height,
                         bg=theme.COLORS["drop_bg"], fg=theme.COLORS["drop_fg"],
                         font=theme.FONTS["drop"], cursor="hand2" if on_click else "")
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())
        add_drop_target(self, on_paths,
                        on_enter=lambda: self.configure(bg=theme.COLORS["drop_hover"]),
                        on_leave=lambda: self.configure(bg=theme.COLORS["drop_bg"]))


class ImagePreview(ttk.Label):
    """Shows an image scaled to fit, re-rendering (debounced) when resized."""

    def __init__(self, master, **kw):
        super().__init__(master, anchor="center", **kw)
        self._path = None
        self._photo = None
        self._after = None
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
            self._photo = None
            self.configure(image="", text="")
            return
        w, h = self.winfo_width() - 8, self.winfo_height() - 8
        if w < 50 or h < 50:
            w, h = 500, 650
        try:
            self._photo = load_photo(self._path, w, h)
            self.configure(image=self._photo, text="")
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
