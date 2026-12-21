"""Stub askers for Threat Check tests (Phase 285).

The production asker (`threat_check_asking.MaiaAsker`) reads Maia, which the test suite does not
start. A test that is not about the question exclusions uses `AskAll`; the preparation gets it
through the autouse fixture `_threat_check_asks_every_question` in `tests/conftest.py`.
"""

from __future__ import annotations

from collections.abc import Mapping

import chess

from app.services.threat_check_asking import Asking, MaiaPolicy, NotAsked, question_elo
from app.services.threat_grader import GradedLine
from app.services.threat_search import GradedQuestion


class AskAll:
    """Asks every graded question. A threat question gets a policy that gives its key 1.0, so a
    stored window reads as one that passed the Maia cut."""

    def __init__(self) -> None:
        self.excluded = 0
        self.unanswered = 0
        self.failures = 0
        self.decisions = 0

    def available(self) -> bool:
        return True

    async def decide(
        self,
        board: chess.Board,
        graded: GradedQuestion,
        responder_elo: int | None,
        stored: MaiaPolicy | None = None,
    ) -> Asking:
        self.decisions += 1
        if graded.verdict.verdict != "threat":
            return Asking()
        probs = {move: 1.0 for move in graded.verdict.moves}
        return Asking(policy=MaiaPolicy(question_elo(responder_elo), probs))


class AskExcept(AskAll):
    """Asks every question but the threat questions at the given game plies, which it turns down
    for the given reason ("no_maia": Maia had no answer, which is no exclusion)."""

    def __init__(self, not_asked: Mapping[int, NotAsked]) -> None:
        super().__init__()
        self.not_asked = dict(not_asked)

    async def decide(
        self,
        board: chess.Board,
        graded: GradedQuestion,
        responder_elo: int | None,
        stored: MaiaPolicy | None = None,
    ) -> Asking:
        reason = self.not_asked.get(len(board.move_stack))
        if reason is None or graded.verdict.verdict != "threat":
            return await super().decide(board, graded, responder_elo, stored)
        self.decisions += 1
        if reason == "no_maia":
            self.unanswered += 1
        else:
            self.excluded += 1
        return Asking(reason)


def paying_line(move: str) -> GradedLine:
    """A key line with a capture that pays on its own square: not an engine-only key."""
    return GradedLine(
        move=move,
        pv=(move,),
        es_after=0.2,
        gain=0.3,
        material=1,
        mate_ply=None,
        win_depth=None,
        kind="threat",
        pays=1,
    )


class FixedPolicy:
    """A `PolicyFn` for `MaiaAsker`: the same probabilities for every position, and a count of
    the inferences asked of it. `probs=None` is a Maia that has no answer."""

    def __init__(self, probs: Mapping[str, float] | None) -> None:
        self.probs = probs
        self.calls: list[tuple[str, float]] = []

    async def __call__(self, fen: str, elo: float) -> Mapping[str, float] | None:
        self.calls.append((fen, elo))
        return self.probs
