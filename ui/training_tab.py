"""Train tab: handwriting samples, the formatting note, learned word fixes."""

import tkinter as tk
from tkinter import ttk, messagebox

from PIL import Image, ImageTk

from core import engine
from core.pages import expand_paths, is_image
from . import theme
from .sample_dialog import SampleDialog
from .widgets import NumberSetting, add_drop_target, ask_image_files, scrolled

SAMPLES_HELP = (
    "Photos of your handwriting with the correct text. The app shows the model a few of these "
    "with every page so it learns your letters. Pinned samples (★) are always used first, then the "
    "newest, and the app always tries to include both a cursive and a print sample. Pages you "
    "correct before saving are added here automatically as 'mixed'; tag them via Edit. Drop "
    "photos on the list to add samples. Short crops (a few lines) work well and are faster than "
    "whole pages.")
STYLE_HELP = ("Plain notes for the model, e.g. \"A dash at the start of a line is a bullet. "
              "w/ means with. Dates are written 12/7.\"")
FIXES_HELP = ("Words the model misread and you corrected. All of them are given to the model as hints. "
              "Any fix seen 2 or more times is also applied automatically.")


class TrainingTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.store = app.store
        self._thumbs = {}

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=4, pady=4)
        pw.add(self._build_samples_panel(pw), weight=3)
        pw.add(self._build_side_panel(pw), weight=2)
        self.refresh()

    # =============================== layout ===============================
    def _build_samples_panel(self, parent):
        left = ttk.Frame(parent, padding=4)
        ttk.Label(left, text="Handwriting samples", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(left, text=SAMPLES_HELP, style="Muted.TLabel", wraplength=650,
                  justify="left").pack(anchor="w", pady=(0, 4))
        self.counts_label = ttk.Label(left, text="")
        self.counts_label.pack(anchor="w", pady=(0, 4))

        frame, t = scrolled(left, ttk.Treeview, columns=("pin", "style", "source", "text", "date"),
                            style="Samples.Treeview", selectmode="browse")
        frame.pack(fill="both", expand=True)
        self.samples_tree = t
        for col, label, width, stretch in (("#0", "Image", 90, False), ("pin", "★", 30, False),
                                           ("style", "Style", 70, False), ("source", "From", 80, False),
                                           ("text", "Text", 360, True), ("date", "Added", 120, False)):
            t.heading(col, text=label)
            t.column(col, width=width, stretch=stretch, anchor="center" if col == "pin" else "w")
        t.bind("<Double-1>", lambda e: self.edit_sample())
        add_drop_target(t, self._on_drop)

        b = ttk.Frame(left)
        b.pack(fill="x", pady=4)
        ttk.Button(b, text="Add sample…", command=self.add_samples).pack(side="left")
        ttk.Button(b, text="Edit", command=self.edit_sample).pack(side="left", padx=2)
        ttk.Button(b, text="Pin / Unpin", command=self.toggle_pin).pack(side="left", padx=2)
        ttk.Button(b, text="Delete", command=self.delete_sample).pack(side="left", padx=2)
        ttk.Label(b, text="Examples sent per page:").pack(side="left", padx=(20, 4))
        NumberSetting(b, self.store, "num_examples", 0, 8, width=4).pack(side="left")
        ttk.Label(b, text="(more = better match, slower)", style="Muted.TLabel").pack(side="left", padx=4)
        return left

    def _build_side_panel(self, parent):
        right = ttk.Frame(parent, padding=4)
        ttk.Label(right, text="How I format my notes", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(right, text=STYLE_HELP, style="Muted.TLabel", wraplength=420,
                  justify="left").pack(anchor="w", pady=(0, 4))
        self.style_text = tk.Text(right, wrap="word", height=9, font=theme.FONTS["body"], padx=6, pady=4)
        self.style_text.pack(fill="x")
        self.style_text.insert("1.0", self.store.style)
        row = ttk.Frame(right)
        row.pack(fill="x", pady=4)
        ttk.Button(row, text="Save note", command=self.save_style).pack(side="left")
        self.btn_suggest = ttk.Button(row, text="Suggest from samples", command=self.suggest_style)
        self.btn_suggest.pack(side="left", padx=4)
        self.style_status = ttk.Label(row, text="", style="Muted.TLabel")
        self.style_status.pack(side="left", padx=4)

        ttk.Label(right, text="Learned word fixes", style="Heading.TLabel").pack(anchor="w", pady=(12, 0))
        ttk.Label(right, text=FIXES_HELP, style="Muted.TLabel", wraplength=420,
                  justify="left").pack(anchor="w", pady=(0, 4))
        frame, self.fix_tree = scrolled(right, ttk.Treeview, columns=("wrong", "right", "count"),
                                        show="headings", height=8)
        frame.pack(fill="both", expand=True)
        for col, label, width in (("wrong", "Model read", 140), ("right", "Actually", 140), ("count", "Times", 60)):
            self.fix_tree.heading(col, text=label)
            self.fix_tree.column(col, width=width, stretch=col != "count")
        ttk.Button(right, text="Remove fix", command=self.remove_fix).pack(anchor="w", pady=4)
        return right

    # =============================== refresh ===============================
    def refresh(self):
        self.refresh_samples()
        self.refresh_fixes()

    def refresh_samples(self):
        t = self.samples_tree
        selected = t.selection()
        t.delete(*t.get_children())
        self._thumbs.clear()
        for s in self.store.ordered_samples():
            try:
                img = Image.open(self.store.sample_path(s)).convert("RGB")
                img.thumbnail(theme.THUMB_SIZE)
                self._thumbs[s["id"]] = ImageTk.PhotoImage(img)
            except OSError:
                self._thumbs[s["id"]] = ""
            t.insert("", "end", iid=s["id"], image=self._thumbs[s["id"]],
                     values=("★" if s.get("pinned") else "", s.get("style", "mixed"), s.get("source", ""),
                             " ".join(s["text"].split())[:140], s["created"].replace("T", " ")[:16]))
        for iid in selected:
            if t.exists(iid):
                t.selection_set(iid)
        self._refresh_counts()

    def _refresh_counts(self):
        c = self.store.style_counts()
        msg = f"{len(self.store.samples)} samples: {c['cursive']} cursive · {c['print']} print · {c['mixed']} mixed"
        style = "Muted.TLabel"
        if self.store.samples and (c["cursive"] == 0 or c["print"] == 0):
            missing = "cursive" if c["cursive"] == 0 else "print"
            msg += f"   ⚠ Add at least one {missing} sample so the model sees both of your styles."
            style = "Warn.TLabel"
        self.counts_label.configure(text=msg, style=style)

    def refresh_fixes(self):
        self.fix_tree.delete(*self.fix_tree.get_children())
        for wrong, right, count in self.store.top_fixes(limit=1000):
            self.fix_tree.insert("", "end", iid=wrong, values=(wrong, right, count))

    # =============================== samples ===============================
    def _selected_sample(self):
        sel = self.samples_tree.selection()
        return self.store.get_sample(sel[0]) if sel else None

    def _open_dialogs(self, paths):
        for p in paths:
            SampleDialog(self.app, image_path=p).wait()

    def _on_drop(self, paths):
        images = [p for p in expand_paths(paths) if is_image(p)]
        # Open dialogs after the drop handler returns, so Explorer's drag isn't left hanging.
        self.after(50, lambda: self._open_dialogs(images))

    def add_samples(self):
        self._open_dialogs(ask_image_files(self, "Choose photos of your handwriting"))

    def edit_sample(self):
        if s := self._selected_sample():
            SampleDialog(self.app, sample=s).wait()

    def toggle_pin(self):
        if s := self._selected_sample():
            self.store.update_sample(s["id"], pinned=not s.get("pinned"))
            self.refresh_samples()

    def delete_sample(self):
        s = self._selected_sample()
        if s and messagebox.askyesno("Delete sample", "Delete this handwriting sample?"):
            self.store.delete_sample(s["id"])
            self.refresh_samples()

    # =============================== style note & fixes ===============================
    def save_style(self):
        self.store.set_style(self.style_text.get("1.0", "end-1c"))
        self.style_status.configure(text="Saved.")

    def suggest_style(self):
        self.btn_suggest.configure(state="disabled")
        self.style_status.configure(text="Asking the model…")

        def done(text):
            self.btn_suggest.configure(state="normal")
            if self.style_text.get("1.0", "end-1c").strip():
                self.style_text.insert("end", "\n\nSuggested:\n" + text)
            else:
                self.style_text.insert("1.0", text)
            self.style_status.configure(text="Review it, then click Save note.")

        def failed(e):
            self.btn_suggest.configure(state="normal")
            self.style_status.configure(text="")
            messagebox.showerror("Suggest", str(e))

        self.app.run_bg(lambda: engine.suggest_style(self.store), done, failed)

    def remove_fix(self):
        for iid in self.fix_tree.selection():
            self.store.delete_fix(iid)
        self.refresh_fixes()
