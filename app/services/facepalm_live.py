"""facepalm_live.py - the facepalm score of a blunder that is not stored (Phase 266).

The analysis board grades a move the user tries in a sideline with the browser's own engines and
sends the raw inputs here: the position before the move, the move, the two engine lines and the
three Maia probabilities. This module turns them into the same score and type a stored
``game_flaws`` row gets, through the same two functions (``facepalm_material_inputs`` and
``facepalm_score``), so the model has one home (266 D-02). Pure, no I/O.

The lines come from a browser search and the probabilities from the nearest Maia rating rung, so a
live score is close to, not identical with, what the server would store for the same move.
"""

from __future__ import annotations

from typing import NamedTuple

import chess

from app.services.blunder_check_feedback import TypeLine, type_line_facts, type_line_of
from app.services.blunder_check_rules import FACEPALM_LIBRARY_LAMBDA
from app.services.facepalm_inputs import facepalm_material_inputs
from app.services.facepalm_score import (
    FacepalmFacts,
    FacepalmType,
    facepalm_score,
    facepalm_type_of,
)


class LiveFacepalm(NamedTuple):
    """Score, type and type line of one live blunder; all None when it is not scorable.

    The type line is the avatar's four-way wording (loses material, allows checkmate, missed a
    chance to win material, missed checkmate), derived exactly as for a stored blunder in the
    puzzle reveal (``type_line_facts`` + ``type_line_of``). It can be None on a scored blunder
    whose swing is below TYPE_LINE_MIN_SWING.
    """

    score: float | None
    type: FacepalmType | None
    type_line: TypeLine | None


def live_facepalm(
    pre_board: chess.Board,
    played_uci: str,
    *,
    best_pv: str,
    refutation_pv: str,
    played_prob: float,
    best_prob: float | None,
    reply_prob: float | None,
) -> LiveFacepalm:
    """Facepalm score and type of `played_uci` from `pre_board` (266 D-05).

    `best_pv` is the engine line of the position before the move (best move first),
    `refutation_pv` the line of the position after it (the opponent's reply first), both
    space-joined UCI like the stored lines. The lambda is the library's, the one behind the stored
    markers of the Analysis page. The type is None whenever the score is (the readers' rule).
    """
    inputs = facepalm_material_inputs(pre_board, played_uci, refutation_pv, best_pv)
    score = facepalm_score(
        FacepalmFacts(
            played_prob=played_prob,
            loss=inputs.loss,
            missed=inputs.missed,
            best_prob=best_prob,
            reply_prob=reply_prob,
        ),
        lam=FACEPALM_LIBRARY_LAMBDA,
    )
    if score is None or inputs.loss is None:
        return LiveFacepalm(score=None, type=None, type_line=None)
    side = facepalm_type_of(inputs.loss, 0.0 if inputs.missed is None else inputs.missed)
    if side is None:
        return LiveFacepalm(score=None, type=None, type_line=None)
    facts = type_line_facts(pre_board, played_uci, refutation_pv, best_pv, side)
    type_line = type_line_of(
        loss=inputs.loss, missed=inputs.missed, type_swing=facts.swing, type_mate=facts.mate
    )
    return LiveFacepalm(score=score, type=side, type_line=type_line)
