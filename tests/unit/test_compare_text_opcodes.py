"""Invariants for the text opcodes the Compare view consumes.

The browser does not re-diff the two texts. It projects these opcodes onto each side, so a
malformed range would be user-visible corruption. These tests reconstruct both sides from the
recorded opcodes and assert the ordering, bounds and coverage contract.
"""
from __future__ import annotations

from core.compare import text_diff

TAGS = {"equal", "replace", "delete", "insert"}


def _assert_opcode_invariants(a: str, b: str) -> None:
    opcodes = text_diff(a, b).opcodes
    previous_a = 0
    previous_b = 0
    rebuilt_a: list[str] = []
    rebuilt_b: list[str] = []
    for raw in opcodes:
        assert isinstance(raw, tuple)
        assert len(raw) == 5
        tag, i1, i2, j1, j2 = raw
        assert tag in TAGS
        assert all(isinstance(value, int) for value in (i1, i2, j1, j2))
        assert 0 <= i1 <= i2 <= len(a)
        assert 0 <= j1 <= j2 <= len(b)
        assert i1 == previous_a
        assert j1 == previous_b
        previous_a, previous_b = i2, j2
        if tag in {"equal", "replace", "delete"}:
            rebuilt_a.append(a[i1:i2])
        if tag in {"equal", "replace", "insert"}:
            rebuilt_b.append(b[j1:j2])
    assert previous_a == len(a)
    assert previous_b == len(b)
    assert "".join(rebuilt_a) == a
    assert "".join(rebuilt_b) == b


def test_empty_texts_have_no_opcodes_and_reconstruct_exactly() -> None:
    _assert_opcode_invariants("", "")


def test_one_empty_text_reconstructs_exactly() -> None:
    _assert_opcode_invariants("", "a")
    _assert_opcode_invariants("a", "")
    _assert_opcode_invariants("", "a\nb")


def test_identical_texts_are_one_equal_range() -> None:
    report = text_diff("same text", "same text")
    assert report.opcodes == (("equal", 0, 9, 0, 9),)
    _assert_opcode_invariants("same text", "same text")


def test_insertions_at_start_middle_and_end() -> None:
    for a, b in (("bc", "abc"), ("ac", "abc"), ("ab", "abc")):
        _assert_opcode_invariants(a, b)


def test_deletions_at_start_middle_and_end() -> None:
    for a, b in (("abc", "bc"), ("abc", "ac"), ("abc", "ab")):
        _assert_opcode_invariants(a, b)


def test_replacements_and_adjacent_changed_regions() -> None:
    _assert_opcode_invariants("one two three", "one 2 three")
    _assert_opcode_invariants("aXbYc", "a1b2c")
    _assert_opcode_invariants("aaa", "bbb")


def test_astral_and_combining_text_reconstructs_exactly() -> None:
    _assert_opcode_invariants("a\U0001F600b", "a\U0001F642b")
    _assert_opcode_invariants("cafe\u0301", "cafe")
    _assert_opcode_invariants("e\u0301", "e")


def test_zwj_and_regional_indicator_text_reconstructs_exactly() -> None:
    family = "\U0001F468\u200D\U0001F469\u200D\U0001F467"
    flag = "\U0001F1EF\U0001F1F5"
    _assert_opcode_invariants(family, family + "!")
    _assert_opcode_invariants(flag, "\U0001F1FA\U0001F1F8")
    _assert_opcode_invariants("\U0001F3F3\uFE0F\u200D\U0001F308", "rainbow")


def test_crlf_and_lf_are_distinct_but_covered() -> None:
    _assert_opcode_invariants("a\r\nb", "a\nb")
    _assert_opcode_invariants("a\r\nb", "a\r\nb")
    _assert_opcode_invariants("a\rb", "a\nb")


def test_long_text_reconstructs_exactly() -> None:
    a = "".join(f"line {index}\n" for index in range(200))
    b = a.replace("line 17", "line seventeen").replace("line 120", "line one-twenty")
    _assert_opcode_invariants(a, b)
