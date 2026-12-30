"""The rating estimated from bot games: pure functions, no DB."""

from __future__ import annotations

import pytest

from app.models.sparring import BELT_RUNGS
from app.services.persona_labels import PERSONA_RATINGS
from app.services.sparring_belts import rung_of
from app.services.sparring_rating import (
    PlayerRating,
    _rapid_label,
    not_ranked_reason,
    rating_from_results,
)


def _results(bot: float, wins: int, losses: int) -> list[tuple[float, float]]:
    return [(bot, 1.0)] * wins + [(bot, 0.0)] * losses


def test_an_even_score_is_the_bots_rating_and_three_quarters_190_more() -> None:
    # With many games what was assumed before the first one hardly matters.
    assert rating_from_results(_results(1200, 500, 500)) == pytest.approx(1200, abs=5)
    assert rating_from_results(_results(1200, 750, 250)) == pytest.approx(1391, abs=5)
    assert rating_from_results([(1200, 0.5)] * 1000) == pytest.approx(1200, abs=5)


def test_winning_or_losing_every_game_gives_a_rating_in_the_bots_range() -> None:
    assert 1500 < rating_from_results(_results(800, 30, 0)) < 1800
    assert 1200 < rating_from_results(_results(2400, 0, 30)) < 1500


def test_a_blitz_game_counts_on_the_rapid_scale() -> None:
    assert PERSONA_RATINGS["wall-1200"] == 1400
    assert [_rapid_label("wall-1200", tc) for tc in ("bullet", "blitz", "rapid", "classical")] == [
        1702,
        1591,
        1400,
        1400,
    ]
    # Below the conversion table.
    assert _rapid_label("wall-600", "blitz") == PERSONA_RATINGS["wall-600"]


def test_an_estimated_rating_needs_a_bot_as_strong_as_the_player() -> None:
    estimated = PlayerRating(1400, "bot_games")
    assert not_ranked_reason(estimated, 1400) is None
    assert not_ranked_reason(estimated, 1399) == "bot_too_weak"
    assert not_ranked_reason(PlayerRating(2850, "bot_games"), 2400) is None


def test_every_named_bot_has_a_rating() -> None:
    assert len(PERSONA_RATINGS) == 4 * len(BELT_RUNGS)
    assert {rung_of(persona_id) for persona_id in PERSONA_RATINGS} == set(BELT_RUNGS)
