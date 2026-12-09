"""Persistent "learning" data: handwriting samples, learned word fixes, style note, settings.

Everything lives in ./data next to the app:
    data/samples/<id>.jpg   sample images (downscaled)
    data/samples.json       [{id, image, text, pinned, source, created}]
    data/corrections.json   {misread_lower: {"right": str, "count": int}}
    data/style.txt          free-text description of how the writer formats notes
    data/settings.json      small UI settings
"""

import base64
import datetime
import difflib
import json
import os
import re
import threading
import uuid

from PIL import Image, ImageOps

SAMPLE_MAX_SIDE = 1200
AUTO_FIX_MIN_COUNT = 2      # a misreading seen this many times is fixed automatically
MAX_FIX_WORDS = 3           # only learn fixes for short phrases, not whole rewritten sentences

DEFAULT_SETTINGS = {
    "num_examples": 3,
    "learn_from_corrections": True,
    "learn_percent": 100,        # % of corrected pages (most-corrected first) kept as new samples
    "include_filenames": False,
    "ampersand_to_and": True,    # write a standalone "&" (the and-shorthand) out as "and"
}

# Handwriting styles a sample can be tagged with. "mixed" = both on the same sample / unknown.
STYLES = ("cursive", "print", "mixed")

WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'&/\-]*")


class Store:
    def __init__(self, base_dir):
        self.dir = os.path.join(base_dir, "data")
        self.sample_dir = os.path.join(self.dir, "samples")
        os.makedirs(self.sample_dir, exist_ok=True)
        self._lock = threading.RLock()
        self.samples = self._load("samples.json", [])
        self.corrections = self._load("corrections.json", {})
        self.settings = {**DEFAULT_SETTINGS, **self._load("settings.json", {})}
        style_path = os.path.join(self.dir, "style.txt")
        self.style = open(style_path, encoding="utf-8").read() if os.path.exists(style_path) else ""

    # ---------- persistence ----------
    def _load(self, name, default):
        path = os.path.join(self.dir, name)
        if not os.path.exists(path):
            return default
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return default

    def _save(self, name, data):
        path = os.path.join(self.dir, name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)

    # ---------- settings / style ----------
    def set_setting(self, key, value):
        with self._lock:
            self.settings[key] = value
            self._save("settings.json", self.settings)

    def set_style(self, text):
        with self._lock:
            self.style = text.strip()
            with open(os.path.join(self.dir, "style.txt"), "w", encoding="utf-8") as f:
                f.write(self.style)

    # ---------- samples ----------
    def sample_path(self, sample):
        return os.path.join(self.sample_dir, sample["image"])

    def get_sample(self, sample_id):
        with self._lock:
            return next((s for s in self.samples if s["id"] == sample_id), None)

    def add_sample(self, image_path, text, source="manual", style="mixed"):
        sid = uuid.uuid4().hex[:12]
        fname = f"{sid}.jpg"
        img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
        img.thumbnail((SAMPLE_MAX_SIDE, SAMPLE_MAX_SIDE), Image.LANCZOS)
        img.save(os.path.join(self.sample_dir, fname), "JPEG", quality=90)
        sample = {
            "id": sid,
            "image": fname,
            "text": text.strip(),
            "pinned": False,
            "source": source,
            "style": style if style in STYLES else "mixed",
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            self.samples.append(sample)
            self._save("samples.json", self.samples)
        return sid

    def update_sample(self, sample_id, **fields):
        with self._lock:
            s = self.get_sample(sample_id)
            if s is None:
                return False
            if "text" in fields:
                fields["text"] = fields["text"].strip()
            s.update(fields)
            self._save("samples.json", self.samples)
            return True

    def delete_sample(self, sample_id):
        with self._lock:
            s = self.get_sample(sample_id)
            if s is None:
                return
            self.samples.remove(s)
            self._save("samples.json", self.samples)
            try:
                os.remove(self.sample_path(s))
            except OSError:
                pass

    def style_counts(self):
        with self._lock:
            counts = {st: 0 for st in STYLES}
            for s in self.samples:
                counts[s.get("style", "mixed")] = counts.get(s.get("style", "mixed"), 0) + 1
            return counts

    def pick_examples(self, k, exclude_id=None):
        """Choose k examples so the model sees BOTH cursive and print whenever possible.

        Priority order is pinned first, then newest. First pass reserves a slot for each
        handwriting style that isn't covered yet (a "mixed" sample covers both); the rest
        are filled in priority order. Returns [(base64_jpeg, text, style)].
        """
        k = max(0, k)
        with self._lock:
            pool = [s for s in self.samples
                    if s["id"] != exclude_id and s["text"] and os.path.exists(self.sample_path(s))]
            pool.sort(key=lambda s: s["created"], reverse=True)
            pool.sort(key=lambda s: not s.get("pinned"))   # stable: pinned first, newest first within each

            def covers(s, style):
                return s.get("style", "mixed") in (style, "mixed")

            chosen = []
            if k >= 2:
                for style in ("cursive", "print"):
                    if len(chosen) < k and not any(covers(s, style) for s in chosen):
                        best = next((s for s in pool if s.get("style") == style and s not in chosen), None)
                        if best:
                            chosen.append(best)
            for s in pool:
                if len(chosen) >= k:
                    break
                if s not in chosen:
                    chosen.append(s)
            chosen.sort(key=pool.index)   # keep priority order in the prompt

            out = []
            for s in chosen:
                with open(self.sample_path(s), "rb") as f:
                    out.append((base64.b64encode(f.read()).decode("ascii"), s["text"],
                                s.get("style", "mixed")))
            return out

    # ---------- learned word fixes ----------
    def learn_from_edit(self, model_text, final_text):
        """Diff model output vs the user's corrected text and record short word-level fixes."""
        a = WORD_RE.findall(model_text)
        b = WORD_RE.findall(final_text)
        sm = difflib.SequenceMatcher(a=[w.lower() for w in a], b=[w.lower() for w in b], autojunk=False)
        learned = []
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op != "replace":
                continue
            wrong, right = a[i1:i2], b[j1:j2]
            if len(wrong) == len(right) and len(wrong) > 1:
                pairs = list(zip(wrong, right))   # e.g. two separate misread words
            elif len(wrong) <= MAX_FIX_WORDS and len(right) <= MAX_FIX_WORDS:
                pairs = [(" ".join(wrong), " ".join(right))]
            else:
                continue
            for w, r in pairs:
                if w.lower() != r.lower():
                    learned.append((w, r))
        with self._lock:
            for w, r in learned:
                key = w.lower()
                entry = self.corrections.get(key)
                if entry and entry["right"] == r:
                    entry["count"] += 1
                else:
                    self.corrections[key] = {"right": r, "count": 1}
            if learned:
                self._save("corrections.json", self.corrections)
        return learned

    def delete_fix(self, wrong):
        with self._lock:
            self.corrections.pop(wrong.lower(), None)
            self._save("corrections.json", self.corrections)

    def top_fixes(self, limit=40):
        with self._lock:
            items = sorted(self.corrections.items(), key=lambda kv: -kv[1]["count"])
            return [(w, e["right"], e["count"]) for w, e in items[:limit]]

    def apply_fixes(self, text):
        """Whole-word replace misreadings seen at least AUTO_FIX_MIN_COUNT times."""
        with self._lock:
            fixes = [(w, e["right"]) for w, e in self.corrections.items()
                     if e["count"] >= AUTO_FIX_MIN_COUNT]
        for wrong, right in sorted(fixes, key=lambda f: -len(f[0])):
            pattern = re.compile(r"(?<![\w'])" + re.escape(wrong).replace(r"\ ", r"\s+") + r"(?![\w'])",
                                 re.IGNORECASE)
            text = pattern.sub(lambda m, r=right: _match_case(m.group(0), r), text)
        return text


def _match_case(original, replacement):
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[:1].isupper() and not replacement[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement
