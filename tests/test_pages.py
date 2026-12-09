from core.pages import Page, PageQueue, PageStatus


def test_add_dedupes_skips_non_images_and_expands_folders(tmp_path, make_image):
    a, b = make_image("a.png"), make_image("b.jpg")
    (tmp_path / "notes.txt").write_text("x")
    q = PageQueue()
    assert q.add([a, str(tmp_path / "notes.txt")]) == (1, 1)
    assert q.add([a]) == (0, 0)
    added, skipped = q.add([str(tmp_path)])            # folder: b.jpg new, a.png known, notes.txt skipped
    assert (added, skipped) == (1, 1)
    assert [p.name for p in q] == ["a.png", "b.jpg"]


def test_move_and_remove(make_image):
    q = PageQueue()
    q.add([make_image("1.png"), make_image("2.png"), make_image("3.png")])
    first = q.pages[0]
    assert q.move(first, -1) is False
    assert q.move(first, 1) is True
    assert [p.name for p in q] == ["2.png", "1.png", "3.png"]
    q.remove(first)
    assert first not in q and len(q) == 2


def test_lifecycle_and_unsaved(make_image):
    q = PageQueue()
    q.add([make_image("1.png"), make_image("2.png")])
    p1, p2 = q.pages
    assert q.needing_work() == [p1, p2] and q.finished() == []

    p1.start()
    assert p1.status is PageStatus.WORKING and q.needing_work() == [p2]
    p1.finish("hello")
    p2.start()
    p2.fail(RuntimeError("boom"))
    assert q.finished() == [p1, p2] and q.errors() == [p2] and q.needing_work() == [p2]

    assert q.has_unsaved()
    q.mark_saved(q.finished())
    assert not q.has_unsaved()
    p1.text = "hello!"
    assert p1.edited and q.has_unsaved()
    p1.revert()
    assert not p1.edited


def test_pages_compare_by_identity():
    assert Page("x") != Page("x")
