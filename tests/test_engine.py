import pytest

from core import engine


def test_messages_include_examples_with_style_hints(store, add_sample):
    add_sample("cursive text", "cursive")
    add_sample("print text", "print")
    store.set_style("dashes are bullets")
    store.record_fixes([("jog", "fog")])

    msgs = engine.build_messages("PAGE", store, num_examples=2)
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user", "assistant", "user"]
    system = msgs[0]["content"]
    assert "cursive and print" in system and "dashes are bullets" in system and '"jog" is actually "fog"' in system
    hints = [m["content"] for m in msgs if m["role"] == "user"][:2]
    assert any("cursive" in h for h in hints) and any("print" in h for h in hints)
    assert msgs[-1]["images"] == ["PAGE"]


def test_clean_output():
    assert engine.clean_output("<think>hmm</think>\n```markdown\nHello\n```") == "Hello"
    assert engine.clean_output("  plain  ") == "plain"


def test_transcribe_post_processing(store, make_image, monkeypatch):
    monkeypatch.setattr(engine, "chat", lambda messages: "my health & career, R&D, the clam")
    store.record_fixes([("clam", "claim"), ("clam", "claim")])
    assert engine.transcribe(make_image(), store) == "my health and career, R&D, the claim"

    store.set_setting("ampersand_to_and", False)
    assert "health & career" in engine.transcribe(make_image(), store)


@pytest.mark.ollama
def test_real_model_reads_printed_text(store, tmp_path):
    ok, msg = engine.check_ollama()
    if not ok:
        pytest.skip(msg)
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 300), "white")
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 48)
    ImageDraw.Draw(img).text((40, 100), "Buy milk on Friday", fill="black", font=font)
    path = tmp_path / "p.png"
    img.save(path)
    assert "milk" in engine.transcribe(str(path), store).lower()
