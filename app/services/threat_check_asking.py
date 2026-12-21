"""Which graded threat questions are asked (Phase 285, SEED-261220-s7t).

The grader (`threat_grader.py`) says what the key of a position is. This module says whether a
sequence asks for it. Two rules, both on questions with the verdict "threat":

- Engine-only keys (`is_engine_only`): the key holds no capture that pays on its own square, no
  mate and no forced material win. It is there by the engine test alone.
- The Maia cut (`key_probability`): Maia gives the key less than THREAT_KEY_MIN_MAIA_PROB, summed
  over the accepted moves, on the null-move board, at the game player's pinned Elo.

A question that either rule hits is not asked: the window builder plays a lead position through
and builds no window that would end on one (`threat_check_windows.py`), and the regrade drops a
stored window that holds one (`threat_check_regrade.py`). Verdict, key and lines stay as the
grader gave them, so the analysis board draws these threats as before (`threat_overlay.py`).

The policy Maia gave is kept with the question (`threat_check_questions.maia_policy`, the whole
policy and the Elo it was read at): a later rule round reads it instead of asking Maia again,
whatever the cut or the key is by then.

Maia can be absent (an image without the `maia-inference` group). No question can be judged then,
and every window ends on a threat question, so nothing is built: `Asker.available` is the check a
build makes before it spends a search. It never falls back to asking everything.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, Protocol

import chess
import sentry_sdk

from app.services import maia_engine
from app.services.threat_check_rules import (
    ENGINE_ONLY_KEYS_ASKED,
    THREAT_KEY_MIN_MAIA_PROB,
    THREAT_MAIA_DEFAULT_ELO,
)
from app.services.threat_grader import ThreatVerdict, null_move_board
from app.services.threat_search import GradedQuestion

logger = logging.getLogger(__name__)

# Decimal places of a stored probability. The decision is made on the rounded values, so a
# regrade that reads them back decides as the build did.
_PROB_DECIMALS: Final[int] = 4

# Why a question is not asked. "no_maia" is no rule: the inference returned nothing, and the
# caller treats the question like one whose search failed.
NotAsked = Literal["engine_only", "maia_cut", "no_maia"]


@dataclass(frozen=True, slots=True)
class MaiaPolicy:
    """Maia's policy of one null-move position: the probability of every legal move, and the Elo
    it was read at (a regrade under another Elo rule finds no stored answer and asks again)."""

    elo: float
    probs: Mapping[str, float]

    @classmethod
    def of(cls, elo: float, probs: Mapping[str, float]) -> MaiaPolicy:
        return cls(elo, {move: round(float(p), _PROB_DECIMALS) for move, p in probs.items()})


class PolicyFn(Protocol):
    """One Maia inference: the probability of every legal move at `fen`, or None when Maia has
    no answer."""

    def __call__(self, fen: str, elo: float) -> Awaitable[Mapping[str, float] | None]: ...


async def maia_policy(fen: str, elo: float) -> Mapping[str, float] | None:
    """The process-wide Maia session (`maia_engine`), off the event loop: an inference takes about
    80 ms on its one thread."""
    return await asyncio.to_thread(maia_engine.full_policy, fen, elo)


def is_engine_only(verdict: ThreatVerdict) -> bool:
    """D-02: no key line holds a capture that pays on its own square, a mate or a forced material
    win. The key lines are the verdict's lines of kind "threat" (the accepted first moves)."""
    return not any(
        line.pays > 0 or line.mate_ply is not None or (line.material or 0) > 0
        for line in verdict.lines
        if line.kind == "threat"
    )


def key_probability(probs: Mapping[str, float], moves: Sequence[str]) -> float:
    """D-01: Maia's probability of the key, summed over the accepted moves. The moves are sorted
    first, so the sum does not depend on the order the grader listed them in."""
    return math.fsum(probs.get(move, 0.0) for move in sorted(set(moves)))


def question_elo(responder_elo: int | None) -> float:
    """The Elo Maia reads a window's questions at: the game player's pinned Elo, as the window
    stores it."""
    return THREAT_MAIA_DEFAULT_ELO if responder_elo is None else float(responder_elo)


def policy_json(policy: MaiaPolicy | None) -> dict[str, Any] | None:
    """The stored shape (`threat_check_questions.maia_policy`)."""
    if policy is None:
        return None
    return {"elo": policy.elo, "probs": dict(policy.probs)}


def policy_from_json(raw: Mapping[str, Any] | None) -> MaiaPolicy | None:
    """The policy of a stored question; None for a question that never reached the Maia cut and
    for one stored before the column existed."""
    if not raw:
        return None
    return MaiaPolicy(
        elo=float(raw["elo"]), probs={str(m): float(p) for m, p in raw["probs"].items()}
    )


@dataclass(frozen=True, slots=True)
class Asking:
    """The decision for one graded question."""

    not_asked: NotAsked | None = None
    # The policy the decision read: set for a threat question that reached the Maia cut.
    policy: MaiaPolicy | None = None

    @property
    def asked(self) -> bool:
        return self.not_asked is None


class Asker(Protocol):
    """Decides whether a graded question is asked. `excluded` counts the questions the two rules
    turned down so far and `unanswered` the inferences that returned nothing, as a `Grader`
    counts its searches: a build reads them before and after a candidate."""

    @property
    def excluded(self) -> int: ...

    @property
    def unanswered(self) -> int: ...

    @property
    def failures(self) -> int:
        """Inferences that raised (each is also one of `unanswered`). An operator script ends
        its run on one; the app goes on with what it has built."""
        ...

    def available(self) -> bool: ...

    async def decide(
        self,
        board: chess.Board,
        graded: GradedQuestion,
        responder_elo: int | None,
        stored: MaiaPolicy | None = None,
    ) -> Asking: ...


@dataclass
class MaiaAsker:
    """The production asker. `stored` policies (a regrade) are read instead of asking Maia.

    `inferences` counts the calls of `policy`, `stored_hits` the decisions answered from a
    stored policy."""

    policy: PolicyFn = maia_policy
    is_available: Callable[[], bool] = maia_engine.is_maia_available
    excluded: int = 0
    unanswered: int = 0
    inferences: int = 0
    stored_hits: int = 0
    failures: int = 0
    # The last inference that raised, for the operator scripts' closing line.
    last_failure: str = ""

    def available(self) -> bool:
        return self.is_available()

    async def _policy(
        self, board: chess.Board, elo: float, stored: MaiaPolicy | None
    ) -> MaiaPolicy | None:
        if stored is not None and stored.elo == elo:
            self.stored_hits += 1
            return stored
        self.inferences += 1
        fen = null_move_board(board).fen()
        try:
            probs = await self.policy(fen, elo)
        except Exception as exc:
            # Review fix (Phase 285): an inference that raised (the ONNX run, the board
            # encoding) left the build through the caller, and a preparation or a fill batch
            # lost every window it had built so far. It is an inference without an answer
            # (D-12): the candidate builds nothing and is not rejected. It is counted and
            # logged as well, because the operator scripts have no Sentry: they end their run
            # on `failures` instead of reading it as "no supply" (second review).
            self.failures += 1
            self.last_failure = f"{type(exc).__name__}: {exc}"
            logger.error("threat check: a Maia inference raised", exc_info=exc)
            sentry_sdk.set_tag("source", "threat_check")
            sentry_sdk.set_context("threat_check_maia", {"fen": fen, "elo": elo})
            sentry_sdk.capture_exception(exc)
            return None
        return None if probs is None else MaiaPolicy.of(elo, probs)

    async def decide(
        self,
        board: chess.Board,
        graded: GradedQuestion,
        responder_elo: int | None,
        stored: MaiaPolicy | None = None,
    ) -> Asking:
        """`board` is the question position (the player to move). Only a "threat" verdict is
        judged; the engine-only rule comes first, since it needs no inference."""
        verdict = graded.verdict
        if verdict.verdict != "threat":
            return Asking()
        if not ENGINE_ONLY_KEYS_ASKED and is_engine_only(verdict):
            self.excluded += 1
            return Asking("engine_only")
        policy = await self._policy(board, question_elo(responder_elo), stored)
        if policy is None:
            self.unanswered += 1
            return Asking("no_maia")
        if key_probability(policy.probs, verdict.moves) < THREAT_KEY_MIN_MAIA_PROB:
            self.excluded += 1
            return Asking("maia_cut", policy)
        return Asking(policy=policy)
