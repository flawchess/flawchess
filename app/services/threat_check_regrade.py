"""Regrade stored Threat Check windows after a rule round (SEED-261220-e4v).

Until this module every rules version bump deleted all unserved windows, and the pool was built
anew: 78 minutes of engine time on the operator's machine for 1,200 windows on 2026-12-20, to
arrive at the same key in 299 of 300 questions. The grader is pure Python on top of one search
function, so a stored window is graded again from the engine answers kept with its questions
(`threat_check_questions.evidence`), and the engine is asked only for what they lack.

What happens to one window (`regrade_window`):

- No session references it and it is of older rules: every question is graded again. All of them
  still asked and the anchor still executed by the game's reply: verdict, key, lines, evidence and
  the rules version are written in place ("regraded"). Otherwise the window is deleted, and the
  anchor recorded as rejected when its own verdict says so, as the builder does ("deleted").
- A session references it: its key and lines are history (Phase 282 D-11), and the session's
  possible points were frozen from its verdicts. It is graded in memory; with the same verdict,
  key, smaller threats and wins as strong as the key on every question it gets the current rules version and is served again
  ("confirmed"), otherwise nothing is written ("kept").
- It is of the current rules and lacks evidence (a backfill): like a referenced one. A fresh
  search may read a position a little differently, and a key of the current rules is never
  changed here: the app may be composing a session from it at this moment.
- A search failed, or (dry run, no engine) an answer is missing: nothing is written
  ("undecided").

Phase 285 (SEED-261220-s7t): a threat question is asked only when its key is not engine-only and
Maia gives it enough (`threat_check_asking.py`). The regrade judges every question by the same
`Asker` as the builder. A window with a question that is not asked no longer stands, like one
with a question outside the eval band: deleted when nothing holds it, kept on its old version
otherwise. When the anchor's own question is the one, the anchor is recorded as turned down by
the exclusions of this rules version (not for good, `repo.reject_anchor`). The asker reads the
Maia policy stored with a question and asks Maia only where none is stored (every window of
before this phase); what it reads is written back with "regraded" and "confirmed". An inference
without an answer leaves the window "undecided".

Engine work never holds a database connection: the window is read in one short session, graded,
and written in another that locks the row and checks that nothing changed in between.

No engine and no HTTP here: the search function and the asker are injected (`scripts/threat_check/
regrade_windows.py` passes its own pool and a Maia asker, tests stubs).
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Final, Literal

import chess
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories import threat_check_repository as repo
from app.repositories.threat_check_repository import NewQuestion, StoredQuestion, StoredWindow
from app.services.threat_check_asking import (
    Asker,
    MaiaPolicy,
    NotAsked,
    policy_from_json,
    policy_json,
)
from app.services.threat_check_prep import VERDICT_INT, line_json
from app.services.threat_check_rules import (
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_RULES_VERSION,
)
from app.services.threat_check_windows import is_executed
from app.services.threat_search import (
    EvidenceSearch,
    GradedQuestion,
    SearchFn,
    evidence_from_json,
    evidence_json,
    grade_question,
)

SessionMaker = async_sessionmaker[AsyncSession]

Outcome = Literal["regraded", "confirmed", "kept", "deleted", "undecided", "gone"]

# `threat_check_questions.es_before` is REAL: a stored ES is off by up to about 6e-8.
_REAL_ERROR: Final[float] = 1e-6


@dataclass(frozen=True, slots=True)
class Regrade:
    """What a regrade did, or with `write=False` would do, to one window."""

    window_id: int
    outcome: Outcome
    # Questions whose verdict, key or smaller threats differ from the stored ones.
    changed_questions: int = 0
    # Searches answered from the stored evidence, and those that were not.
    hits: int = 0
    misses: int = 0
    # "deleted": the anchor's own verdict turned it down, and it was recorded as rejected.
    anchor_rejected: bool = False
    # "deleted" (Phase 285): the anchor's question is not asked under the exclusions, and the
    # anchor was recorded as turned down by this rules version.
    anchor_excluded: bool = False
    # Why a window was deleted, kept or left undecided, for the operator's log.
    reason: str = ""


@dataclass(frozen=True, slots=True)
class _Graded:
    """The questions of a window graded again. `questions` is None when the window no longer
    stands (`reason`) or when a search failed (`undecided`)."""

    questions: tuple[NewQuestion, ...] | None
    hits: int
    misses: int
    undecided: bool = False
    anchor_rejected: bool = False
    anchor_excluded: bool = False
    reason: str = ""


def board_before(window: StoredWindow, ply: int) -> chess.Board:
    """The question position at game ply `ply`, from the window's own snapshot."""
    board = chess.Board(window.start_fen)
    for uci in window.move_ucis.split()[: ply - window.first_ply]:
        board.push_uci(uci)
    return board


def stored_es(es_before: float) -> float:
    """The ES a question was graded with, from its single-precision column.

    Bug fix (review of SEED-261220-e4v): the band's upper edge is the ES of an eval of exactly
    +4.5, and that value comes back from the REAL column a hair ABOVE the edge
    (0.83982629 for 0.83982627). A question asked at exactly +4.5 then read as "no longer asked"
    and its window was deleted by every regrade, with no rule changed: about 1 question in 1,100
    on dev, so a few windows of the pool per round. A stored ES within the column's rounding of
    an edge was at or inside it when the question was asked, so it is read as the edge."""
    for edge in (QUESTION_ES_LOW, QUESTION_ES_HIGH):
        if abs(es_before - edge) < _REAL_ERROR:
            return edge
    return es_before


def _key(verdict: int, key_ucis: str, lines: Sequence[dict[str, object]]) -> tuple[object, ...]:
    """What a served answer is scored against: the verdict, the accepted arrows, the smaller
    threats and the wins about as strong as the key (`threat_check_service` reads the last two off
    the lines). Without the last one, a played window of before rule round 10 would be served again
    with its old lines, and mark such an arrow wrong."""
    smaller, close = (
        frozenset(str(line["move"]) for line in lines if line.get(flag))
        for flag in ("smaller", "close")
    )
    return (verdict, frozenset(key_ucis.split()), smaller, close)


def same_key(stored: StoredQuestion, new: NewQuestion) -> bool:
    return _key(stored.verdict, stored.key_ucis, stored.lines) == _key(
        new.verdict, new.key_ucis, new.lines
    )


def _new_question(
    stored: StoredQuestion, graded: GradedQuestion, policy: MaiaPolicy | None
) -> NewQuestion:
    return NewQuestion(
        idx=stored.idx,
        ply=stored.ply,
        es_before=stored.es_before,
        verdict=int(VERDICT_INT[graded.verdict.verdict]),
        key_ucis=" ".join(sorted(graded.verdict.moves)),
        lines=[line_json(line) for line in graded.verdict.lines],
        evidence=evidence_json(graded.evidence),
        maia_policy=policy_json(policy),
    )


# Why a graded question is not asked (Phase 285), for the operator's log.
_NOT_ASKED_REASON: Final[dict[NotAsked, str]] = {
    "engine_only": "its key is engine-only",
    "maia_cut": "Maia gives its key less than the cut",
    "no_maia": "Maia has no answer",
}


def _anchor_first(window: StoredWindow) -> list[StoredQuestion]:
    """The anchor's question first: when it no longer holds, the others cost nothing."""
    return sorted(window.questions, key=lambda q: q.ply != window.anchor_ply)


async def grade_window(
    window: StoredWindow,
    search: SearchFn | None,
    *,
    asker: Asker,
    executor: Executor | None = None,
) -> _Graded:
    """Grade every question of `window` again by the rules of this process, from its stored
    evidence, asking `search` for what the evidence lacks (None: nothing is asked). `asker`
    says which graded threat questions are asked (Phase 285), from the stored Maia policy where
    there is one. `executor`: where the grader's CPU-bound Python runs
    (`threat_search.off_loop`)."""
    hits = misses = 0
    graded_by_idx: dict[int, NewQuestion] = {}
    for stored in _anchor_first(window):
        evidence = EvidenceSearch(evidence_from_json(stored.evidence), fallback=search)
        board = board_before(window, stored.ply)
        graded = await grade_question(
            board, stored_es(stored.es_before), evidence, executor=executor
        )
        hits += evidence.hits
        misses += evidence.misses
        is_anchor = stored.ply == window.anchor_ply
        if evidence.failed:
            # No answer, so no verdict (D-44): the window is neither kept nor dropped on it. Also
            # when a grading came back: an empty answer for the null-move lines leaves the
            # material side alone, and that key is not the one the rules give.
            return _Graded(None, hits, misses, undecided=True, reason="a search has no answer")
        if graded is None:
            return _Graded(None, hits, misses, reason=f"question {stored.idx} is no longer asked")
        if is_anchor and not is_executed(graded, window.refutation_uci):
            return _Graded(
                None,
                hits,
                misses,
                anchor_rejected=True,
                reason="the game's reply no longer executes a threat at the anchor",
            )
        asking = await asker.decide(
            board, graded, window.responder_elo, policy_from_json(stored.maia_policy)
        )
        if asking.not_asked is not None:
            reason = f"question {stored.idx} is not asked: {_NOT_ASKED_REASON[asking.not_asked]}"
            # No answer from Maia is no verdict on the window, like a failed search.
            return _Graded(
                None,
                hits,
                misses,
                undecided=asking.not_asked == "no_maia",
                anchor_excluded=is_anchor and asking.not_asked != "no_maia",
                reason=reason,
            )
        graded_by_idx[stored.idx] = _new_question(stored, graded, asking.policy)
    return _Graded(tuple(graded_by_idx[q.idx] for q in window.questions), hits, misses)


def _replaceable(window: StoredWindow) -> bool:
    """The window's key may be written over: older rules, and no session holds it."""
    return window.rules_version < THREAT_RULES_VERSION and not window.referenced


def _decide(window: StoredWindow, graded: _Graded) -> Regrade:
    """The outcome for a graded window; nothing is written here."""
    wid, hits, misses = window.window_id, graded.hits, graded.misses
    if graded.undecided:
        return Regrade(wid, "undecided", hits=hits, misses=misses, reason=graded.reason)
    replaceable = _replaceable(window)
    if graded.questions is None:
        recordable = replaceable and window.game_id is not None
        return Regrade(
            wid,
            "deleted" if replaceable else "kept",
            hits=hits,
            misses=misses,
            anchor_rejected=graded.anchor_rejected and recordable,
            anchor_excluded=graded.anchor_excluded and recordable,
            reason=graded.reason,
        )
    changed = sum(
        not same_key(stored, new)
        for stored, new in zip(window.questions, graded.questions, strict=True)
    )
    if replaceable:
        return Regrade(wid, "regraded", changed_questions=changed, hits=hits, misses=misses)
    if changed:
        held = "a session holds it" if window.referenced else "it is of the current rules"
        return Regrade(
            wid,
            "kept",
            changed_questions=changed,
            hits=hits,
            misses=misses,
            reason=f"the key differs and {held}",
        )
    return Regrade(wid, "confirmed", hits=hits, misses=misses)


async def _write(
    session: AsyncSession, window: StoredWindow, graded: _Graded, result: Regrade
) -> None:
    if result.outcome == "deleted":
        recorded = result.anchor_rejected or result.anchor_excluded
        if recorded and window.game_id is not None and window.anchor_ply is not None:
            await repo.reject_anchor(
                session,
                game_id=window.game_id,
                ply=window.anchor_ply,
                by_exclusion=result.anchor_excluded,
            )
        await repo.delete_window(session, window_id=window.window_id)
    elif result.outcome == "regraded" and graded.questions is not None:
        await repo.store_regrade(session, window_id=window.window_id, questions=graded.questions)
    elif result.outcome == "confirmed" and graded.questions is not None:
        await repo.confirm_window(
            session,
            window_id=window.window_id,
            evidence={q.idx: q.evidence or [] for q in graded.questions},
            policies={q.idx: q.maia_policy for q in graded.questions},
        )


def _unchanged(read: StoredWindow, now: StoredWindow) -> bool:
    """The window is as it was when it was read: the regrade was computed for this state."""
    return (
        now.rules_version == read.rules_version
        and now.referenced == read.referenced
        and now.game_id == read.game_id
    )


async def regrade_window(
    session_maker: SessionMaker,
    window_id: int,
    *,
    search: SearchFn | None,
    write: bool,
    asker: Asker,
    executor: Executor | None = None,
) -> Regrade:
    """Regrade one stored window (see the module docstring). `write=False` decides and reports
    without writing; with `search=None` as well it starts no engine (the operator's dry run).
    `asker` (Phase 285) asks Maia outside every transaction, as `search` asks the engine."""
    async with session_maker() as session:
        window = await repo.load_stored_window(session, window_id=window_id)
    if window is None:
        return Regrade(window_id, "gone")
    if window.game_id is None:
        # Its game was deleted: it can never be served (the pool and the own stock skip it), so
        # it is not worth a search. Deleted when nothing holds it, as the app did before.
        graded = _Graded(None, 0, 0, reason="its game is gone")
    else:
        graded = await grade_window(window, search, asker=asker, executor=executor)
    result = _decide(window, graded)
    if not write or result.outcome in ("kept", "undecided"):
        return result
    async with session_maker() as session, session.begin():
        now = await repo.load_stored_window(session, window_id=window_id, lock=True)
        if now is None:
            return Regrade(window_id, "gone")
        if not _unchanged(window, now):
            # The app got there first (a session took it, a preparation deleted it): the next
            # run reads it again.
            return Regrade(window_id, "undecided", reason="the window changed while it was graded")
        await _write(session, window, graded, result)
    return result
