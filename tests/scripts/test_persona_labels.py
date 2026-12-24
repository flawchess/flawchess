"""The bots' labels: from the engine rating to the displayed one, and the fit against humans.

Pure functions over the committed calibration, no DB.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

# The calibration scripts import each other by bare name (they run as `python scripts/<name>.py`).
_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from calibration_persona_fit import HUMAN_GAMES_SHIFT, _PersonaAccum, fit_all_personas  # noqa: E402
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


def test_a_bot_out_of_order_is_refused_instead_of_moving_its_neighbours_label() -> None:
    """They used to be pooled: a new bot too strong for its row changed the label of the old one above it."""
    personas = load_persona_calibration(str(_INPUT))
    neighbour = personas["attacker-1600"]["approx_blitz"]
    for rating in (neighbour + 1, neighbour):  # stronger, or with the same label
        too_strong = {**personas["attacker-1500"], "approx_blitz": rating}
        with pytest.raises(ValueError, match="attacker-1500 .* is not weaker than attacker-1600"):
            compute_artifact({**personas, "attacker-1500": too_strong})


def test_a_bot_measured_against_another_bot_is_rated_on_that_bots_scale() -> None:
    """The order in the file does not matter, and a bot without games against Stockfish has no rating there."""

    bot = _PersonaAccum(style="Wall", rung=800, blend=0.0, bot_elo=700)
    fits = fit_all_personas(
        {
            "wall-600": replace(bot, wdl_vs_personas={"wall-800": (25, 0, 75)}),
            "wall-800": replace(
                bot, wdl_vs_maia={"maia700": (50, 0, 50)}, wdl_vs_sf={"sf0": (50, 0, 50)}
            ),
        },
        {"maia700": 1100.0, "sf0": 1300.0},
    )
    assert fits["wall-800"]["rating_vs_maia"] == pytest.approx(1100, abs=1)
    assert fits["wall-600"]["rating_vs_maia"] == pytest.approx(1100 - 191, abs=2)
    assert fits["wall-600"]["rating_vs_sf"] is None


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
    assert len(bots) == 36
    assert bots["wall-1800"].label == OPEN_ENDED_RATING
    assert bots["wall-1800"].engine_rating != bots["wall-1800"].label
