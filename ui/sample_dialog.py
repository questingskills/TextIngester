"""Add/edit one handwriting sample: the image on the left, its correct text and style on the right."""

import tkinter as tk
from tkinter import ttk, messagebox

from core import engine
from . import theme
from .widgets import HatchRule, ImagePreview, section_header, split_evenly

HELP = ("Type exactly what this handwriting says, using the same layout as the page "
        "(# heading, - bullet, 1. numbered). Or click Auto-draft and just fix the mistakes.")
STYLE_CHOICES = (("cursive", "Cursive"), ("print", "Print"), ("mixed", "Both / mixed"))


class SampleDialog(tk.Toplevel):
    """Modal. Pass image_path to add a new sample, or sample to edit an existing one."""

    def __init__(self, app, image_path=None, sample=None):
        super().__init__(app.root)
        self.app = app
        self.store = app.store
        self.sample = sample
        self.path = image_path or self.store.sample_path(sample)
        self.title("Handwriting sample")
        self.geometry("1120x720")
        self.configure(bg=theme.PAPER)
        self.transient(app.root)

        bar = ttk.Frame(self, padding=(14, 8, 14, 12))
        bar.pack(side="bottom", fill="x")
        HatchRule(self, height=7, spacing=6, color=theme.RULE).pack(side="bottom", fill="x", padx=14)

        split = ttk.PanedWindow(self, orient="horizontal")
        split.pack(fill="both", expand=True, padx=14, pady=(14, 6))
        preview = ImagePreview(split)
        split.add(preview, weight=1)
        right = ttk.Frame(split, padding=(10, 0, 0, 0))
        split.add(right, weight=1)
        split_evenly(split)
        section_header(right, "Edit sample" if sample else "New sample", HELP, wraplength=480)
        self.text = tk.Text(right, wrap="word", undo=True, width=30, height=10)
        theme.style_text(self.text)
        self.text.pack(fill="both", expand=True, pady=(0, 8))
        if sample:
            self.text.insert("1.0", sample["text"])

        style_row = ttk.Frame(right)
        style_row.pack(fill="x")
        ttk.Label(style_row, text="Written in:").pack(side="left")
        self.style_var = tk.StringVar(value=sample.get("style", "mixed") if sample else "mixed")
        for value, label in STYLE_CHOICES:
            ttk.Radiobutton(style_row, text=label, value=value, variable=self.style_var).pack(side="left", padx=6)

        self.status = ttk.Label(bar, text="", style="Muted.TLabel")
        self.status.pack(side="left")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Save sample", style="Primary.TButton", command=self.save).pack(side="right", padx=6)
        self.btn_draft = ttk.Button(bar, text="Auto-draft", command=self.autodraft)
        self.btn_draft.pack(side="right")

        preview.after(50, lambda: preview.show(self.path))
        self.grab_set()
        self.text.focus_set()

    def wait(self):
        self.app.root.wait_window(self)

    def autodraft(self):
        if self.text.get("1.0", "end-1c").strip() and not messagebox.askyesno(
                "Auto-draft", "Replace the current text with the model's reading?", parent=self):
            return
        self.btn_draft.configure(state="disabled")
        self.status.configure(text="Reading handwriting…")

        def done(text):
            if not self.winfo_exists():
                return
            self.btn_draft.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", text)
            self.status.configure(text="Now fix any mistakes, then Save.")

        def failed(e):
            if not self.winfo_exists():
                return
            self.btn_draft.configure(state="normal")
            self.status.configure(text="")
            messagebox.showerror("Auto-draft", str(e), parent=self)

        exclude = self.sample["id"] if self.sample else None
        self.app.run_bg(lambda: engine.transcribe(self.path, self.store, exclude_id=exclude), done, failed)

    def save(self):
        text = self.text.get("1.0", "end-1c").strip()
        if not text:
            messagebox.showwarning("Sample", "Type the text for this sample first.", parent=self)
            return
        try:
            if self.sample:
                self.store.update_sample(self.sample["id"], text=text, style=self.style_var.get())
            else:
                self.store.add_sample(self.path, text, source="manual", style=self.style_var.get())
        except OSError as e:
            messagebox.showerror("Sample", f"Couldn't save sample:\n{e}", parent=self)
            return
        self.app.learning_changed()
        self.destroy()
