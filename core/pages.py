"""The pages being transcribed: one Page per dropped photo, kept in document order by PageQueue."""

import os
from dataclasses import dataclass
from enum import Enum

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")


def is_image(path):
    return os.path.isfile(path) and os.path.splitext(path)[1].lower() in IMAGE_EXTS


def expand_paths(paths):
    """Replace any folder in `paths` with the files inside it (sorted)."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += sorted(os.path.join(p, f) for f in os.listdir(p))
        else:
            out.append(p)
    return out


class PageStatus(Enum):
    PENDING = "pending"     # not transcribed yet
    WORKING = "working"     # model is reading it
    DONE = "done"
    ERROR = "error"


@dataclass(eq=False)        # identity equality: two pages are only "the same" if they are the same object
class Page:
    path: str
    status: PageStatus = PageStatus.PENDING
    model_text: str = ""            # what the model produced
    text: str = ""                  # current text, possibly edited by the user
    error: str | None = None
    saved_text: str | None = None   # text at the last Word export (for the unsaved-changes warning)
    learned_text: str | None = None # text last fed into learning (so a correction isn't learned twice)
    sample_id: str | None = None    # sample created from this page's correction, if any

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def edited(self):
        return self.status is PageStatus.DONE and self.text.strip() != self.model_text.strip()

    @property
    def unsaved(self):
        return self.status is PageStatus.DONE and self.text != self.saved_text

    def start(self):
        self.status = PageStatus.WORKING
        self.model_text = self.text = ""
        self.error = None
        self.learned_text = None

    def finish(self, text):
        self.status = PageStatus.DONE
        self.model_text = self.text = text

    def fail(self, error):
        self.status = PageStatus.ERROR
        self.model_text = self.text = ""
        self.error = str(error)

    def revert(self):
        self.text = self.model_text


class PageQueue:
    """Pages in document order."""

    def __init__(self):
        self.pages: list[Page] = []

    def __len__(self):
        return len(self.pages)

    def __iter__(self):
        return iter(self.pages)

    def __contains__(self, page):
        return any(p is page for p in self.pages)

    def index(self, page):
        return next(i for i, p in enumerate(self.pages) if p is page)

    def add(self, paths):
        """Add image files (folders are expanded). Returns (added, skipped_non_images)."""
        known = {os.path.normcase(p.path) for p in self.pages}
        added = skipped = 0
        for path in expand_paths(paths):
            path = os.path.normpath(path)
            if not is_image(path):
                skipped += 1
            elif os.path.normcase(path) not in known:
                self.pages.append(Page(path))
                known.add(os.path.normcase(path))
                added += 1
        return added, skipped

    def move(self, page, delta):
        i = self.index(page)
        j = i + delta
        if not 0 <= j < len(self.pages):
            return False
        self.pages[i], self.pages[j] = self.pages[j], self.pages[i]
        return True

    def remove(self, page):
        self.pages = [p for p in self.pages if p is not page]

    def clear(self):
        self.pages = []

    def needing_work(self):
        return [p for p in self.pages if p.status in (PageStatus.PENDING, PageStatus.ERROR)]

    def finished(self):
        """Pages that go into the document: read successfully, or failed (written as an error note)."""
        return [p for p in self.pages if p.status in (PageStatus.DONE, PageStatus.ERROR)]

    def errors(self):
        return [p for p in self.pages if p.status is PageStatus.ERROR]

    def has_unsaved(self):
        return any(p.unsaved for p in self.pages)

    def mark_saved(self, pages):
        for p in pages:
            p.saved_text = p.text
