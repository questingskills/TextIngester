import itertools

import pytest
from PIL import Image

from core.store import Store

_counter = itertools.count()


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path))


@pytest.fixture
def make_image(tmp_path):
    def make(name=None, size=(200, 100)):
        path = tmp_path / (name or f"img{next(_counter)}.png")
        Image.new("RGB", size, "white").save(path)
        return str(path)
    return make


@pytest.fixture
def add_sample(store, make_image):
    """add_sample(text, style, pinned=False) with strictly increasing creation times."""
    def add(text, style="mixed", pinned=False):
        sid = store.add_sample(make_image(), text, style=style)
        store.update_sample(sid, pinned=pinned, created=f"2026-01-01T00:00:{len(store.samples):02d}")
        return sid
    return add
