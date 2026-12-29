"""The rule of the Sparring belts (Phase 291 AC-1), without a database."""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from app.models.sparring import BELT_RUNGS, BELTS
from app.services.sparring_belts import judge, next_belt, rung_of, score_percent
from app.services.sparring_rules import BELT_LADDER, SCORE_FULL_GAME_POINTS, BeltColor
from app.services.sparring_scoring import Part

_REGISTRY = (
    Path(__file__).resolve().parents[2] / "frontend/src/lib/personas/personaRegistry.ts"
).read_text(encoding="utf-8")


def test_the_ladder_is_the_one_the_table_knows() -> None:
    assert tuple(belt for belt, _ in BELT_LADDER) == BELTS == get_args(BeltColor)
    assert [needed for _, needed in BELT_LADDER] == [60, 65, 70, 75, 80, 85, 90, 95]


def test_the_rows_are_those_of_the_registry() -> None:
    match = re.search(r"RUNGS: readonly Rung\[\] = \[([\d, ]+)\]", _REGISTRY)
    assert match is not None
    assert tuple(int(rung) for rung in match.group(1).split(",")) == BELT_RUNGS


@pytest.mark.parametrize(
    ("persona_id", "rung"),
    [
        ("wall-1400", 1400),
        ("attacker-600", 600),
        ("wall-1450", None),
        ("dragon-1400", None),
        ("wall-1400x", None),
        ("", None),
        (None, None),
    ],
)
def test_the_row_of_a_bot(persona_id: str | None, rung: int | None) -> None:
    assert rung_of(persona_id) == rung


def test_the_next_colour() -> None:
    assert next_belt(()) == ("yellow", 60)
    assert next_belt({"yellow", "orange"}) == ("green", 70)
    assert next_belt(BELTS) is None


@pytest.mark.parametrize(
    ("scored", "possible", "outcome"),
    [
        (13, 20, "earned"),
        # 64.7%: floored, not rounded.
        (11, 17, "too_low"),
        (SCORE_FULL_GAME_POINTS, SCORE_FULL_GAME_POINTS, "earned"),
        (SCORE_FULL_GAME_POINTS - 1, SCORE_FULL_GAME_POINTS - 1, "too_short"),
        (0, 0, "too_short"),
    ],
)
def test_what_a_win_needs(scored: int, possible: int, outcome: str) -> None:
    assert judge(Part(scored, possible), needed=65, all_checks=True) == outcome


def test_every_check_has_to_be_on() -> None:
    assert judge(Part(20, 20), needed=50, all_checks=False) == "checks_off"
    assert judge(Part(2, 2), needed=50, all_checks=False) == "checks_off"


def test_nothing_scored_has_no_percentage() -> None:
    assert score_percent(Part(0, 0)) is None
