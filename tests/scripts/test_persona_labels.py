"""The bots' labels: from the engine rating to the displayed one, and the fit against humans.

Pure functions over the committed calibration, no DB.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# The calibration scripts import each other by bare name (they run as `python scripts/<name>.py`).
_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from calibration_persona_fit import HUMAN_GAMES_SHIFT  # noqa: E402
from gen_persona_calibration import (  # noqa: E402
    _INPUT,
    OPEN_ENDED_RATING,
    OPEN_ENDED_RUNG,
    compute_artifact,
    label_for,
    load_persona_calibration,
)

from scripts.sparring.bot_strength import (  # noqa: E402
    Bot,
    BotGame,
    _expected,
    _offset,
    load_bots,
    read,
)


def test_a_label_is_rounded_and_the_top_rung_a_lower_limit() -> None:
    assert label_for(800, 1026.0) == "~1050"
    assert label_for(1600, 2024.0) == "~2000"
    assert label_for(OPEN_ENDED_RUNG, 2468.0) == f"{OPEN_ENDED_RATING}+"


def test_a_rung_that_reaches_the_top_ones_limit_is_refused() -> None:
    with pytest.raises(ValueError, match="lower limit"):
        label_for(1600, OPEN_ENDED_RATING - 10.0)


def test_the_labels_are_the_engine_rating_plus_one_shift() -> None:
    """Search or not makes no difference: a discount for the bots that search put them 200 too low."""
    personas = load_persona_calibration(str(_INPUT))
    for persona_id, entry in personas.items():
        assert entry["approx_blitz"] == pytest.approx(entry["rating_vs_maia"] + HUMAN_GAMES_SHIFT)
        assert compute_artifact(personas)[persona_id]["label"] == entry["label"]


def test_the_shift_is_recovered_from_games_of_known_strength() -> None:
    """Players who score what the Elo formula says against a bot 225 above its engine rating."""
    players = [[(float(diff), _expected(diff, HUMAN_GAMES_SHIFT))] for diff in range(-300, 500, 50)]
    assert _offset(players) == pytest.approx(HUMAN_GAMES_SHIFT, abs=1)
    # Someone who plays a hundred games weighs no more than the others.
    regular = players[:-1] + [players[-1] * 100]
    assert _offset(regular) == pytest.approx(_offset(players), abs=1)


def test_a_resignation_is_a_loss_only_in_a_lost_position() -> None:
    def resigned(es: float | None) -> BotGame:
        bot = Bot(style="wall", rung=800, label=1050, engine_rating=845)
        return BotGame(1, bot, "blitz", 1200, 0.0, True, es)

    assert read(resigned(0.1), "adjudicated") == 0.0
    assert read(resigned(0.5), "adjudicated") == 0.5
    assert read(resigned(0.5), "as stored") == 0.0
    assert read(resigned(0.5), "dropped") is None
    assert read(resigned(None), "adjudicated") is None


def test_the_bots_come_with_their_current_label() -> None:
    bots = load_bots()
    assert len(bots) == 24
    assert bots["wall-1800"].label == OPEN_ENDED_RATING
    assert bots["wall-1800"].engine_rating != bots["wall-1800"].label
