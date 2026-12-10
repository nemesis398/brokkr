"""A duplicate key in deck.yaml is refused, not silently resolved to the last one."""
import pytest

from brokkr import deck

TOP = "title: A\ntitle: B\n"
NESTED = "title: A\nslides:\n  - type: content\n    claim: x\n    claim: y\n"


@pytest.mark.parametrize("text, key, line", [(TOP, "title", "line 2"), (NESTED, "claim", "line 5")])
def test_the_deck_loader_refuses_a_duplicate_key(text, key, line, tmp_path):
    src = tmp_path / "deck.yaml"
    src.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError) as e:
        deck.build_pptx(src, tmp_path / "out")
    assert f"duplicate key {key!r}" in str(e.value) and line in str(e.value)


def test_load_yaml_accepts_unique_keys():
    assert deck.load_yaml("a: 1\nb: {a: 2}\n") == {"a": 1, "b": {"a": 2}}
