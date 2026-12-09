from core.learning import apply_fixes, find_word_fixes, learn_from_pages
from core.pages import Page


def done_page(path, model, final):
    page = Page(path)
    page.finish(model)
    page.text = final
    return page


def test_find_word_fixes():
    assert find_word_fixes("the clam was big", "the claim was big") == [("clam", "claim")]
    assert find_word_fixes("from the jog that", "from the fog that") == [("jog", "fog")]
    assert find_word_fixes("Same text", "same text") == []          # case-only edits are ignored
    long_a = "one two three four five"
    assert find_word_fixes(long_a, "six seven eight nine") == []    # whole rewrites aren't word fixes


def test_apply_fixes_whole_word_and_case():
    fixes = [("clam", "claim")]
    assert apply_fixes("a clam. Clam! CLAM", fixes) == "a claim. Claim! CLAIM"
    assert apply_fixes("clammy", fixes) == "clammy"


def test_learn_keeps_most_corrected_percent(store, make_image):
    pages = [done_page(make_image(), m, f) for m, f in [
        ("one two three", "one two three"),   # unchanged: ignored
        ("the cat sat", "the cat sad"),       # small edit
        ("hello world", "jello wild"),        # big edit
        ("a b c d", "a b c e"),               # small edit
        ("foo bar", "quux baz"),              # big edit
    ]]
    result = learn_from_pages(store, pages, keep_percent=50)
    assert result.samples_added == 2
    assert {s["text"] for s in store.samples} == {"jello wild", "quux baz"}
    assert result.fixes_learned == 6
    assert all(s["source"] == "correction" for s in store.samples)

    again = learn_from_pages(store, pages, keep_percent=50)   # re-saving learns nothing new
    assert (again.samples_added, again.fixes_learned) == (0, 0)


def test_learn_zero_percent_still_learns_fixes(store, make_image):
    pages = [done_page(make_image(), "the clam", "the claim")]
    result = learn_from_pages(store, pages, keep_percent=0)
    assert (result.samples_added, result.fixes_learned) == (0, 1)
    assert store.samples == []


def test_re_edit_updates_existing_sample(store, make_image):
    page = done_page(make_image(), "the clam", "the claim")
    learn_from_pages(store, [page], keep_percent=100)
    page.text = "the claim!"
    result = learn_from_pages(store, [page], keep_percent=100)
    assert result.samples_added == 0 and len(store.samples) == 1
    assert store.get_sample(page.sample_id)["text"] == "the claim!"
