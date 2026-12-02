"""Tests for the suggested password (random, 14 characters, all character types)."""

import re
import app as A

SAMPLES = 500


def test_suggestion_has_14_characters():
    for _ in range(SAMPLES):
        assert len(A.suggest_password()) == 14


def test_suggestion_has_all_character_types():
    for _ in range(SAMPLES):
        pw = A.suggest_password()
        assert re.search(r"[a-z]", pw), pw
        assert re.search(r"[A-Z]", pw), pw
        assert re.search(r"\d", pw), pw
        assert re.search(r"[^\w\s]", pw), pw


def test_suggestion_is_accepted_by_the_password_rules():
    for _ in range(SAMPLES):
        assert A.password_problems(A.suggest_password()) == []


def test_suggestion_is_random_not_from_a_word_list():
    suggestions = {A.suggest_password() for _ in range(SAMPLES)}
    assert len(suggestions) == SAMPLES  # no repeats
    for pw in suggestions:
        assert not re.match(r"^[A-Z][a-z]+-[A-Z][a-z]+-", pw)


def test_suggestion_has_no_characters_that_break_html():
    for _ in range(SAMPLES):
        pw = A.suggest_password()
        assert not any(c in pw for c in "\"'<>\\ ")
