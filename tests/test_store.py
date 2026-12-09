from core.store import Store


def texts(store, k):
    return [text for _, text, _ in store.pick_examples(k)]


def test_examples_cover_both_styles_even_when_pinned_are_all_cursive(store, add_sample):
    add_sample("c-old", "cursive")
    add_sample("p-old", "print")
    add_sample("c-new1", "cursive")
    add_sample("c-new2", "cursive")
    add_sample("c-pinned", "cursive", pinned=True)

    assert texts(store, 1) == ["c-pinned"]
    assert texts(store, 2) == ["c-pinned", "p-old"]
    assert texts(store, 3) == ["c-pinned", "c-new2", "p-old"]


def test_examples_returned_with_style(store, add_sample):
    add_sample("hello", "print")
    [(b64, text, style)] = store.pick_examples(1)
    assert b64 and text == "hello" and style == "print"


def test_exclude_id_and_zero_examples(store, add_sample):
    sid = add_sample("only", "print")
    assert store.pick_examples(3, exclude_id=sid) == []
    assert store.pick_examples(0) == []


def test_ordered_samples_pinned_first_then_newest(store, add_sample):
    add_sample("a")
    add_sample("b", pinned=True)
    add_sample("c")
    assert [s["text"] for s in store.ordered_samples()] == ["b", "c", "a"]


def test_style_counts(store, add_sample):
    add_sample("x", "cursive")
    add_sample("y", "cursive")
    add_sample("z", "print")
    assert store.style_counts() == {"cursive": 2, "print": 1, "mixed": 0}


def test_fixes_count_and_auto_apply_threshold(store):
    store.record_fixes([("clam", "claim")])
    assert store.auto_fixes() == []
    store.record_fixes([("Clam", "claim")])
    assert store.auto_fixes() == [("clam", "claim")]
    store.record_fixes([("clam", "calm")])          # a different correction restarts the count
    assert store.top_fixes() == [("clam", "calm", 1)]


def test_data_persists_across_reload(tmp_path, make_image):
    s1 = Store(str(tmp_path))
    sid = s1.add_sample(make_image(), "  text  ", style="cursive")
    s1.record_fixes([("jog", "fog")])
    s1.set_style("dashes are bullets")
    s1.set_setting("num_examples", 5)

    s2 = Store(str(tmp_path))
    assert s2.get_sample(sid)["text"] == "text"
    assert s2.get_sample(sid)["style"] == "cursive"
    assert s2.top_fixes() == [("jog", "fog", 1)]
    assert s2.style == "dashes are bullets"
    assert s2.settings["num_examples"] == 5
    assert s2.settings["learn_percent"] == 100     # defaults fill in missing keys


def test_delete_sample_removes_image(store, add_sample):
    import os
    sid = add_sample("bye")
    path = store.sample_path(store.get_sample(sid))
    store.delete_sample(sid)
    assert store.get_sample(sid) is None and not os.path.exists(path)
