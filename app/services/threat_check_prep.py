"""Preparation of Threat Check sessions (Phase 273 D-07, D-13, D-33).

When a trainer finishes a session, a background task prepares their next one (one session ahead,
AC-6): it builds the own windows the drawn plan asks for (D-07: own games at OWN_ORIGIN_SHARE),
tops up the shared pool of foreign windows in the trainer's rating band when it runs short, and
stores the next session as 'prepared'. A first session, a guest's session and an own slot without
supply are served from the pool (`compose_windows`).

Engine work never holds a database connection: candidates and games are read in one short
session, the searches run, and the windows are written in another (prod `max_connections` is 50).
Everything runs in the API process on the shared engine pool; there is no worker-fleet job (D-13).
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal, cast

import chess
import sentry_sdk
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import database
from app.models.threat_check import QuestionVerdict
from app.repositories import blunder_check_repository, train_repository
from app.repositories import threat_check_repository as repo
from app.repositories.threat_check_repository import (
    AnchorRow,
    AvailableWindow,
    GameRow,
    NewQuestion,
    NewWindow,
    PositionRow,
)
from app.schemas.normalization import Platform, TimeControlBucket
from app.services.best_move_candidates import pinned_elo_for_mover
from app.services.blunder_check_feedback import mainline
from app.services.blunder_check_selection import (
    USER_LEVEL_SCAN_GAMES,
    level_fallback_elo,
    user_level_elo,
)
from app.services.normalization import is_correspondence_time_control
from app.services.threat_check_asking import Asker, MaiaAsker, policy_json
from app.services.threat_check_rules import (
    LANDING_PREP_COOLDOWN_S,
    MAX_ANCHOR_ATTEMPTS_PER_WINDOW,
    MAX_OWN_PREP_BATCHES,
    POOL_MIN_STOCK,
    POOL_RATING_BAND,
    POOL_RAW_PREFILTER_MARGIN,
    POOL_SAMPLE_PERCENTS,
    PREP_BATCH_GAMES,
)
from app.services.threat_check_windows import (
    AnchorCandidate,
    BuiltWindow,
    EngineGrader,
    GameStretch,
    Grader,
    SlotPlan,
    WindowKind,
    NO_STORED_WINDOW,
    build_anchored_window,
    draw_question_count,
    draw_slot_plan,
    null_replay_passes,
    order_anchor_candidates,
)
from app.services.threat_grader import GradedLine, player_es
from app.services.threat_search import evidence_json

logger = logging.getLogger(__name__)

VERDICT_INT: Mapping[str, QuestionVerdict] = {
    "none": QuestionVerdict.NONE,
    "unclear": QuestionVerdict.UNCLEAR,
    "threat": QuestionVerdict.THREAT,
}
# D-58: the kinds a session is built from. "threat_free" rows of before are never served.
_KINDS: tuple[WindowKind, ...] = ("anchored",)
_PLIES_PER_TURN = 2
# Anchor candidate rows read per preparation batch (several per game).
_CANDIDATES_PER_BATCH = 3 * PREP_BATCH_GAMES
# A pool sample is wide enough once it holds this many candidates per missing window.
_ENOUGH_PER_WINDOW = MAX_ANCHOR_ATTEMPTS_PER_WINDOW

# Users whose preparation is running (single uvicorn process; see percentile_compute_registry).
_preparing: set[int] = set()
# One pool refill at a time, so two trainers of one band do not build the same windows.
_pool_lock = asyncio.Lock()
# One trainer's session is prepared at a time (see `prepare_next_session`).
_prepare_lock = asyncio.Lock()
# Trainers with a top-up of their prepared session scheduled and not started (`schedule_top_up`).
_top_up_pending: set[int] = set()
# Strong references to the background tasks (asyncio keeps only weak ones).
_background: set[asyncio.Task[Any]] = set()
# Phase 282 D-18: when a landing load last scheduled a preparation per trainer (monotonic
# seconds). In-process like `_preparing`; a restart only allows one more early run.
_landing_scheduled_at: dict[int, float] = {}


def new_grader() -> Grader:
    """The grader of a preparation run; tests monkeypatch it to a stub that counts searches."""
    return EngineGrader()


def new_asker() -> Asker:
    """The asker of a preparation run (Phase 285: which graded threat questions are asked);
    tests monkeypatch it to a stub."""
    return MaiaAsker()


# Phase 285 D-12: the missing Maia session is reported once per process, not at every preparation.
_maia_absence_reported = False


def maia_ready(asker: Asker) -> bool:
    """Whether windows can be built at all. Every window ends on a threat question, and a threat
    question is asked only when Maia gives its key enough (the Maia cut). Without a Maia session
    (an image without the `maia-inference` group, a model that failed to load) no window can be
    judged, so none is built and no search is spent: sessions are composed from the stock that
    exists. Asking everything instead would serve the questions the cut is there to keep out."""
    global _maia_absence_reported
    if asker.available():
        return True
    if not _maia_absence_reported:
        _maia_absence_reported = True
        logger.warning("threat check: no Maia session, no sequences are prepared")
        sentry_sdk.set_tag("source", "threat_check")
        sentry_sdk.capture_message("threat check: no Maia session, no sequences are prepared")
    return False


def new_rng() -> random.Random:
    """The RNG of a preparation run or composition; tests monkeypatch it to a seeded one."""
    return random.Random()


async def plan_for_trainer(
    session: AsyncSession, *, user_id: int, plan: Sequence[SlotPlan]
) -> list[SlotPlan]:
    """The drawn plan as this trainer gets it: a guest's slots are all foreign (Phase 282 D-21).

    Guests play windows from the pool only. No own window is ever built for a guest (see
    `prepare_next_session`), so the own-stock fallback of `compose_windows` finds nothing either.
    """
    if await repo.is_guest(session, user_id=user_id):
        return [SlotPlan("foreign", slot.kind) for slot in plan]
    return list(plan)


@dataclass
class PrepStats:
    """What one preparation run spent (AC-13)."""

    searches: int = 0
    windows: int = 0
    rejected: int = 0
    wall_s: float = 0.0
    by_kind: Counter[str] = field(default_factory=Counter)


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


async def trainer_level(session: AsyncSession, *, user_id: int) -> float:
    """Blunder Check's level: median pinned Elo of recent rated games, else the stored level."""
    settings = await train_repository.get_settings(session, user_id=user_id)
    fallback = level_fallback_elo(None if settings is None else settings.blunder_check_level)
    rows = await blunder_check_repository.recent_rated_games(
        session, user_id=user_id, limit=USER_LEVEL_SCAN_GAMES
    )
    return user_level_elo(rows, fallback=fallback)


def pinned_responder_elo(
    *,
    owner_rating: int | None,
    platform: str,
    time_control_bucket: str | None,
    time_control_str: str | None,
) -> int | None:
    """The pinned Elo a window of this game is stored and drawn by (`responder_elo`)."""
    if owner_rating is None:
        return None
    return round(
        pinned_elo_for_mover(
            raw_rating=owner_rating,
            platform=cast(Platform, platform),
            time_control_bucket=cast(TimeControlBucket | None, time_control_bucket),
            is_correspondence=is_correspondence_time_control(time_control_str),
        )
    )


def _responder_elo(game: GameRow) -> int | None:
    return pinned_responder_elo(
        owner_rating=game.owner_rating,
        platform=game.platform,
        time_control_bucket=game.time_control_bucket,
        time_control_str=game.time_control_str,
    )


@dataclass(frozen=True)
class _LoadedGame:
    game: GameRow
    stretch: GameStretch
    positions: Mapping[int, PositionRow]


def _stretch(game: GameRow, positions: Sequence[PositionRow]) -> _LoadedGame | None:
    """The game seen from its owner (the responding side), ES from stored post-move evals."""
    parsed = mainline(game.pgn)
    if parsed is None:
        return None
    board, moves = parsed
    responder_is_white = game.user_color == "white"
    color = chess.WHITE if responder_is_white else chess.BLACK
    by_ply = {p.ply: p for p in positions}
    es_before: dict[int, float] = {}
    for ply in range(1, len(moves)):
        # Row ply - 1 holds the eval after the move played from it: the board before `ply`.
        prev = by_ply.get(ply - 1)
        if (ply % _PLIES_PER_TURN == 0) != responder_is_white or prev is None:
            continue
        es = player_es(prev.eval_cp, prev.eval_mate, color)
        if es is not None:
            es_before[ply] = es
    stretch = GameStretch(
        game_id=game.game_id,
        moves=tuple(m.uci() for m in moves),
        responder_is_white=responder_is_white,
        es_before=es_before,
        initial_fen=board.fen(),
        # Phase 285: the level Maia reads the questions at, the value the window stores.
        responder_elo=_responder_elo(game),
    )
    return _LoadedGame(game=game, stretch=stretch, positions=by_ply)


SessionMaker = async_sessionmaker[AsyncSession]


def _maker(session_maker: SessionMaker | None) -> SessionMaker:
    """The app's session maker unless the caller brings its own (`fill_pool.py`, Phase 282
    D-17: an operator script on another database)."""
    return database.async_session_maker if session_maker is None else session_maker


async def _load_games(
    game_ids: Sequence[int], *, session_maker: SessionMaker | None = None
) -> dict[int, _LoadedGame]:
    """Read the games and their positions in one short session."""
    loaded: dict[int, _LoadedGame] = {}
    async with _maker(session_maker)() as session:
        for game in await repo.load_games(session, game_ids=list(dict.fromkeys(game_ids))):
            positions = await repo.load_positions(
                session, owner_id=game.owner_id, game_id=game.game_id
            )
            item = _stretch(game, positions)
            if item is not None:
                loaded[game.game_id] = item
    return loaded


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


def line_json(line: GradedLine) -> dict[str, Any]:
    """The stored shape of a graded line (threat_check_questions.lines, answers.arrow_line)."""
    return {
        "move": line.move,
        "pv": list(line.pv),
        # None for a forced win outside the engine's lines (D-55): no engine score exists.
        "es_after": None if line.es_after is None else round(line.es_after, 4),
        "gain": None if line.gain is None else round(line.gain, 4),
        "material": line.material,
        "mate_ply": line.mate_ply,
        "win_depth": line.win_depth,
        "kind": line.kind,
        "forced": line.forced,
        "parry": line.parry,
        "delay": line.delay,
        "pays": line.pays,
        "smaller": line.smaller,
        "refuted": line.refuted,
    }


def _new_window(
    built: BuiltWindow,
    loaded: _LoadedGame,
    *,
    best_move_uci: str,
    prepared_for: int | None,
    searches: int,
) -> NewWindow:
    anchor_es_after: float | None = None
    if built.anchor_ply is not None:
        row = loaded.positions.get(built.anchor_ply)
        color = chess.WHITE if built.responder_is_white else chess.BLACK
        if row is not None:
            anchor_es_after = player_es(row.eval_cp, row.eval_mate, color)
    return NewWindow(
        kind=built.kind,
        prepared_for_user_id=prepared_for,
        game_id=built.game_id,
        responder_is_white=built.responder_is_white,
        responder_elo=_responder_elo(loaded.game),
        start_fen=built.start_fen,
        move_ucis=" ".join(built.move_ucis),
        first_ply=built.first_ply,
        prior_uci=built.prior_uci,
        anchor_ply=built.anchor_ply,
        refutation_uci=built.refutation_uci,
        best_move_uci=best_move_uci,
        anchor_es_after=anchor_es_after,
        searches=searches,
        questions=tuple(
            NewQuestion(
                idx=idx,
                ply=q.ply,
                es_before=q.graded.es_before,
                verdict=int(VERDICT_INT[q.graded.verdict.verdict]),
                key_ucis=" ".join(sorted(q.graded.verdict.moves)),
                lines=[line_json(line) for line in q.graded.verdict.lines],
                # SEED-261220-e4v: the engine answers behind the key, for a later regrade. None
                # from a grader that kept none, so the row reads as "no evidence".
                evidence=evidence_json(q.graded.evidence) if q.graded.evidence else None,
                # Phase 285: Maia's policy behind the Maia cut, for a later rule round.
                maia_policy=policy_json(q.policy),
            )
            for idx, q in enumerate(built.questions, start=1)
        ),
    )


@dataclass
class Built:
    """What one build produced: the windows to store and the candidates rejected for good."""

    windows: list[NewWindow] = field(default_factory=list)
    rejections: list[tuple[int, int]] = field(default_factory=list)
    # Phase 285: candidates that only the question exclusions turned down. Recorded with the
    # rules version, so they are candidates again once it changes (`repo.reject_anchor`).
    exclusions: list[tuple[int, int]] = field(default_factory=list)
    # Candidates that cost a search, over every `build_anchored` call that filled this build.
    attempts: int = 0


def _anchored(out: Built) -> int:
    return sum(1 for w in out.windows if w.kind == "anchored")


def _usable_best_move(board: chess.Board, best_move: str | None, blunder_uci: str) -> str | None:
    """The stored best move as the better-move step's key (D-33), None when the step cannot use it.

    Not stored, not legal, or the blunder itself (1 of 325 dev windows): the key is checked first
    when a move is graded, so the trainer would read "Well played" for the move the solution calls
    a blunder."""
    if best_move is None or best_move == blunder_uci:
        return None
    try:
        return best_move if chess.Move.from_uci(best_move) in board.legal_moves else None
    except ValueError:
        return None


def _anchor_candidates(
    rows: Sequence[AnchorRow], games: Mapping[int, _LoadedGame]
) -> list[AnchorCandidate]:
    """The anchors a window can be built on. One without a usable best move is left out, not
    rejected: no search was spent on it, and a repaired analysis can make it usable."""
    out: list[AnchorCandidate] = []
    for row in rows:
        loaded = games.get(row.game_id)
        if loaded is None or row.ply >= len(loaded.stretch.moves):
            continue
        board = loaded.stretch.board_before(row.ply)
        if _usable_best_move(board, row.best_move, loaded.stretch.moves[row.ply]) is None:
            continue
        out.append(
            AnchorCandidate(
                game_id=row.game_id,
                ply=row.ply,
                material_loss=row.material_loss,
                refutation_pv=row.refutation_pv,
                passes_null_replay=null_replay_passes(board, row.refutation_pv),
            )
        )
    return out


def _record_failed(out: Built, candidate: AnchorCandidate, *, by_exclusion: bool) -> None:
    """A searched candidate that built nothing. Phase 285: when a question exclusion fired on
    the way (the anchor's own question, or a lead question whose absence left the window too
    short), the grader's verdict did not turn the anchor down by itself, so it is no permanent
    rejection: a later cut may ask that question. A candidate without an executed threat never
    reaches an exclusion, so it stays a rejection by verdict."""
    target = out.exclusions if by_exclusion else out.rejections
    target.append((candidate.game_id, candidate.ply))


def _free_after(spans: Sequence[tuple[int, int]], ply: int) -> int | None:
    """The last ply of the nearest stored window below an anchor at `ply` (`after_ply` of
    `build_anchored_window`), or None when the anchor lies inside a stored window. The candidate
    queries leave such anchors out; one can still arrive when a window was stored since."""
    if any(first < ply <= last for first, last in spans):
        return None
    return max((last for _, last in spans if last < ply), default=NO_STORED_WINDOW)


async def build_anchored(
    rows: Sequence[AnchorRow],
    *,
    count: int,
    prepared_for: int | None,
    grader: Grader,
    asker: Asker,
    rng: random.Random,
    out: Built,
    session_maker: SessionMaker | None = None,
) -> None:
    """Up to `count` anchored windows, one per game, in the D-33 order; failed candidates are
    recorded as rejections (D-36) so they are never searched again.

    Phase 285: `asker` decides which graded threat questions are asked. Without Maia nothing is
    built and no search is spent (`maia_ready`). A candidate that only the exclusions turned down
    goes to `out.exclusions`, not to the permanent rejections.

    `count` and the search budget (`out.attempts`) are those of `out` as a whole: a caller that
    passes the same `out` again with more candidates goes on where the last call stopped, still
    with one window per game.

    A window never shares a position with one already stored for the same audience (`spans`):
    its questions start above the stored window below its anchor."""
    if count <= 0 or not rows or not maia_ready(asker):
        return
    games = await _load_games([r.game_id for r in rows], session_maker=session_maker)
    async with _maker(session_maker)() as session:
        spans = await repo.window_spans(session, game_ids=list(games), own_for=prepared_for)
    best_moves = {(row.game_id, row.ply): row.best_move for row in rows}
    used_games = {w.game_id for w in out.windows}
    spent = 0
    for candidate in order_anchor_candidates(_anchor_candidates(rows, games), rng):
        if _anchored(out) >= count or out.attempts >= count * MAX_ANCHOR_ATTEMPTS_PER_WINDOW:
            break
        if candidate.game_id in used_games:
            continue
        after_ply = _free_after(spans.get(candidate.game_id, ()), candidate.ply)
        if after_ply is None:
            continue
        loaded = games[candidate.game_id]
        before = grader.searches
        failed_before = grader.failed_searches
        excluded_before = asker.excluded
        unanswered_before = asker.unanswered
        built = await build_anchored_window(
            loaded.stretch, candidate, draw_question_count(rng), grader, after_ply, asker=asker
        )
        spent += grader.searches - before
        if built is None:
            if grader.searches > before:
                out.attempts += 1
            # A candidate is rejected for good (D-36) only on a verdict. A search that returned
            # nothing says nothing about the anchor: without this guard a run without a working
            # engine recorded every candidate it touched as rejected. The same holds for a Maia
            # inference without an answer (Phase 285).
            answered = (
                grader.failed_searches == failed_before and asker.unanswered == unanswered_before
            )
            if grader.searches > before and answered:
                _record_failed(out, candidate, by_exclusion=asker.excluded > excluded_before)
            if asker.unanswered > unanswered_before:
                # Review fix (Phase 285): Maia stopped answering in the middle of a run (a
                # shutdown). Every further candidate would cost a search and build nothing.
                break
            continue
        out.attempts += 1
        used_games.add(candidate.game_id)
        best_move = best_moves[(candidate.game_id, candidate.ply)]
        assert best_move is not None  # `_anchor_candidates` keeps only anchors with a usable one
        out.windows.append(
            _new_window(
                built,
                loaded,
                best_move_uci=best_move,
                prepared_for=prepared_for,
                searches=spent,
            )
        )
        spent = 0


# What a refused insert may mean without being a defect: the anchor is stored already (the
# operator's fill script or another trainer's refill got there first), or the game is gone.
_EXPECTED_REFUSALS: Final = frozenset({"23505", "23503"})  # unique_violation, foreign_key_violation


def _note_refusal(exc: IntegrityError) -> None:
    """A refused row of a build is skipped; any constraint but the two expected ones is a defect
    and is reported."""
    if getattr(exc.orig, "sqlstate", None) in _EXPECTED_REFUSALS:
        return
    sentry_sdk.set_tag("source", "threat_check")
    sentry_sdk.capture_exception(exc)


async def _write(built: Built) -> int:
    """Store a build; returns how many of its windows were stored.

    Bug fix (Phase 282 review, two reviewers): the batch was one transaction without a savepoint,
    so ONE refused row lost all of it and failed the trainer's preparation: a pool anchor the
    operator's fill script (or another trainer's refill) stored first, or a game deleted since
    the candidates were read. Each row has its own savepoint now and a refused one is skipped.
    """
    stored = 0
    async with database.async_session_maker() as session, session.begin():
        for window in built.windows:
            try:
                async with session.begin_nested():
                    await repo.insert_window(session, window)
            except IntegrityError as exc:
                _note_refusal(exc)
                continue
            stored += 1
        failed = [(pair, False) for pair in built.rejections]
        failed += [(pair, True) for pair in built.exclusions]
        for (game_id, ply), by_exclusion in failed:
            try:
                async with session.begin_nested():
                    await repo.reject_anchor(
                        session, game_id=game_id, ply=ply, by_exclusion=by_exclusion
                    )
            except IntegrityError as exc:
                _note_refusal(exc)
    return stored


# ---------------------------------------------------------------------------
# The shared pool (D-07, D-13)
# ---------------------------------------------------------------------------


def _stock_target(kind: WindowKind) -> int:
    return POOL_MIN_STOCK if kind in _KINDS else 0


async def refill_pool(
    *, user_id: int, level: float, need: Mapping[WindowKind, int], stats: PrepStats
) -> None:
    """Top the trainer's band up to the minimum stock (and at least `need`) per kind, building
    foreign windows from sampled games of other users around `level`."""
    if not maia_ready(new_asker()):
        return
    async with _pool_lock:
        async with database.async_session_maker() as session:
            short = {
                kind: max(need.get(kind, 0), _stock_target(kind))
                - await repo.count_pool_in_band(
                    session, user_id=user_id, level=level, band=POOL_RATING_BAND, kind=kind
                )
                for kind in _KINDS
            }
            margin = POOL_RATING_BAND + POOL_RAW_PREFILTER_MARGIN
            bounds = {"raw_low": int(level - margin), "raw_high": int(level + margin)}
            rows: list[AnchorRow] = []
            for percent in POOL_SAMPLE_PERCENTS:
                if short["anchored"] > 0 and len(rows) < short["anchored"] * _ENOUGH_PER_WINDOW:
                    rows = await repo.pool_anchor_candidates(
                        session,
                        exclude_user_id=user_id,
                        sample_percent=percent,
                        limit=_CANDIDATES_PER_BATCH,
                        **bounds,
                    )
        await _build_and_write(rows, short=short, prepared_for=None, stats=stats)


async def _build_and_write(
    rows: Sequence[AnchorRow],
    *,
    short: Mapping[WindowKind, int],
    prepared_for: int | None,
    stats: PrepStats,
) -> None:
    grader = new_grader()
    rng = new_rng()
    built = Built()
    await build_anchored(
        rows,
        count=short.get("anchored", 0),
        prepared_for=prepared_for,
        grader=grader,
        asker=new_asker(),
        rng=rng,
        out=built,
    )
    await _write_and_count(built, grader, stats)


async def _write_and_count(built: Built, grader: Grader, stats: PrepStats) -> None:
    await _write(built)
    stats.searches += grader.searches
    stats.windows += len(built.windows)
    stats.rejected += len(built.rejections) + len(built.exclusions)
    stats.by_kind.update(w.kind for w in built.windows)


async def _build_own_windows(*, user_id: int, count: int, stats: PrepStats) -> None:
    """Up to `count` windows from the trainer's own games, from up to MAX_OWN_PREP_BATCHES random
    batches of their blunders.

    Bug fix (2026-12-20): a preparation drew one batch and never a second. Most candidates fail
    the engine-free checks or the anchor search (about 13 of 100 build, 6 of 100 before the rule
    changes of the same day), so a long session got far fewer own windows than its plan drew and
    the pool filled the rest: on prod 24% of the windows of an 18-window session were own, against
    the 50% of OWN_ORIGIN_SHARE (`reports/threat-check/supply-rules-2026-12-20.md`). Now further
    batches are drawn while windows are missing and the search budget lasts.

    A candidate is drawn once per run (`exclude`): one that failed an engine-free check would
    fail it again, and for a trainer with few blunders a second random batch would be the first
    one over again. Nothing is stored about those candidates, so a later rule change reaches them.
    """
    grader = new_grader()
    asker = new_asker()
    if not maia_ready(asker):
        return
    rng = new_rng()
    built = Built()
    drawn: list[tuple[int, int]] = []
    for _ in range(MAX_OWN_PREP_BATCHES):
        if _anchored(built) >= count or built.attempts >= count * MAX_ANCHOR_ATTEMPTS_PER_WINDOW:
            break
        async with database.async_session_maker() as session:
            rows = await repo.own_anchor_candidates(
                session, user_id=user_id, limit=_CANDIDATES_PER_BATCH, exclude=drawn
            )
        if not rows:
            break
        drawn.extend((row.game_id, row.ply) for row in rows)
        await build_anchored(
            rows, count=count, prepared_for=user_id, grader=grader, asker=asker, rng=rng, out=built
        )
        if asker.unanswered:
            # Review fix (Phase 285): the build stopped because Maia gave no answer. A further
            # batch would spend one more search (and one more report) to learn the same.
            break
    await _write_and_count(built, grader, stats)


# ---------------------------------------------------------------------------
# Composition (shared by the prepared session and a session started without one)
# ---------------------------------------------------------------------------


async def compose_windows(
    session: AsyncSession, *, user_id: int, plan: Sequence[SlotPlan], level: float
) -> list[tuple[AvailableWindow, bool]]:
    """Fill the drawn slots: an own slot takes a prepared own window of its kind, a foreign slot
    a pool window of its kind, and a slot whose source has run dry takes one from the other source
    (D-64). Returns (window, is_own) in slot order; shorter than the plan only when both sources
    together hold fewer windows than it has slots."""
    own: dict[str, list[AvailableWindow]] = {kind: [] for kind in _KINDS}
    for window in await repo.own_prepared_windows(session, user_id=user_id):
        if window.kind in own:
            own[window.kind].append(window)
    pool: dict[str, list[AvailableWindow]] = {}
    for kind in _KINDS:
        pool[kind] = await repo.pool_windows(
            session,
            user_id=user_id,
            kind=kind,
            level=level,
            band=POOL_RATING_BAND,
            limit=len(plan),
        )
    picked: list[tuple[AvailableWindow, bool]] = []
    for slot in plan:
        # Bug fix (D-64): a foreign slot never fell back to an own window, so a thin band (few
        # players near the trainer's rating) gave sessions of one or two windows.
        prefer_own = slot.origin == "own"
        take_own = bool(own[slot.kind]) and (prefer_own or not pool[slot.kind])
        source = own[slot.kind] if take_own else pool[slot.kind]
        if source:
            picked.append((source.pop(0), take_own))
    return picked


# ---------------------------------------------------------------------------
# One session ahead (D-13, AC-6)
# ---------------------------------------------------------------------------


async def _own_short(
    session: AsyncSession, *, user_id: int, plan: Sequence[SlotPlan], level: float
) -> dict[WindowKind, int]:
    """Own windows still to build per kind: the drawn own slots, plus the foreign slots the pool
    cannot fill (D-64), less the own windows already prepared."""
    have = Counter(w.kind for w in await repo.own_prepared_windows(session, user_id=user_id))
    short: dict[WindowKind, int] = {}
    for kind in _KINDS:
        slots = sum(1 for slot in plan if slot.kind == kind)
        own_slots = sum(1 for slot in plan if slot.kind == kind and slot.origin == "own")
        in_pool = len(
            await repo.pool_windows(
                session, user_id=user_id, kind=kind, level=level, band=POOL_RATING_BAND, limit=slots
            )
        )
        short[kind] = max(0, max(own_slots, slots - in_pool) - have[kind])
    return short


async def prepare_next_session(user_id: int) -> PrepStats | None:
    """Prepare the trainer's next session: a pool top-up, own windows for the drawn own slots and
    for the slots the pool cannot fill, then a 'prepared' session. A prepared session shorter than
    the trainer's size is brought up to it the same way. None when a full one is already prepared
    or a run is in progress."""
    if user_id in _preparing:
        return None
    _preparing.add(user_id)
    try:
        # One preparation at a time (Phase 282 review): the runs of different trainers were not
        # serialized, and each searches on the shared engine pool and runs the material search
        # in this process, next to the players' own answers.
        async with _prepare_lock:
            return await _prepare_next_session(user_id)
    finally:
        _preparing.discard(user_id)


async def _prepare_next_session(user_id: int) -> PrepStats | None:
    started = time.monotonic()
    stats = PrepStats()
    async with database.async_session_maker() as session, session.begin():
        # Phase 282 D-12: keys of older rules leave here. A prepared session that holds one
        # is dropped (so this run prepares it again). The unreferenced windows of rules below
        # the regrade floor are deleted, which frees their anchors for the builds below; the
        # others wait, unserved, for the operator's regrade (SEED-261220-e4v).
        await repo.lock_trainer(session, user_id=user_id)
        await repo.drop_stale_prepared_session(session, user_id=user_id)
        await repo.delete_stale_unserved_windows(session)
        # Phase 282 D-16: the next session is built at the trainer's current size. Nothing
        # is prepared while the mode is switched off.
        settings = await train_repository.get_or_create_settings(session, user_id=user_id)
        size = settings.threat_check_per_session
        prepared = await repo.session_with_status(session, user_id=user_id, status="prepared")
        have = 0 if prepared is None else prepared.window_count
        if have >= size:
            return None
        # A prepared session shorter than the size (2026-12-20: the size was raised since, or the
        # supply was short) gets the slots it lacks, own windows included. Until then it took them
        # when it opened (`threat_check_service._fit_prepared`), from own leftovers and the pool:
        # a trainer who raised the size from 6 to 18 before a start got 12 foreign windows.
        top_up_id = None if prepared is None else prepared.id
        level = await trainer_level(session, user_id=user_id)
        guest = await repo.is_guest(session, user_id=user_id)
        plan = await plan_for_trainer(
            session, user_id=user_id, plan=draw_slot_plan(new_rng(), size - have)
        )
    # The pool first: what it cannot supply is built from the trainer's own games (D-64).
    foreign_need = Counter(slot.kind for slot in plan)
    await refill_pool(user_id=user_id, level=level, need=foreign_need, stats=stats)
    async with database.async_session_maker() as session:
        short = await _own_short(session, user_id=user_id, plan=plan, level=level)
    # Phase 282 D-21: a guest's games (a guest can import) never become windows, so a pool that
    # runs short leaves the guest's session short instead.
    if not guest:
        await _build_own_windows(user_id=user_id, count=short["anchored"], stats=stats)
    async with database.async_session_maker() as session, session.begin():
        # The same lock as a Start (`repo.lock_trainer`): a Start composing a session from
        # the very windows built above would serve them twice.
        await repo.lock_trainer(session, user_id=user_id)
        await _store_prepared(session, user_id=user_id, plan=plan, level=level, top_up_id=top_up_id)
    stats.wall_s = time.monotonic() - started
    logger.info(
        "threat check prepared: %d windows, %d searches, %d rejected, %.1f s",
        stats.windows,
        stats.searches,
        stats.rejected,
        stats.wall_s,
    )
    return stats


async def _store_prepared(
    session: AsyncSession,
    *,
    user_id: int,
    plan: Sequence[SlotPlan],
    level: float,
    top_up_id: int | None,
) -> None:
    """Compose the plan into a new 'prepared' session, or append it to the prepared session this
    run set out to top up. Nothing is stored when the state changed during the run: the windows
    built stay in the trainer's stock for the next session. The caller holds the trainer lock."""
    prepared = await repo.session_with_status(session, user_id=user_id, status="prepared")
    if top_up_id is None:
        if prepared is not None:
            return
        windows = await compose_windows(session, user_id=user_id, plan=plan, level=level)
        if windows:
            await repo.insert_session(
                session, user_id=user_id, status="prepared", windows=windows, now_utc=None
            )
        return
    # A Start opened the session meanwhile (and filled it up itself), or it was dropped.
    if prepared is None or prepared.id != top_up_id:
        return
    windows = await compose_windows(session, user_id=user_id, plan=plan, level=level)
    await repo.append_slots(session, header=prepared, windows=windows)


_TaskKind = Literal["prepare", "top_up", "refill"]


async def top_up_prepared_session(user_id: int) -> PrepStats | None:
    """Bring the trainer's prepared session up to their size (`_prepare_next_session`). Unlike
    `prepare_next_session` it waits for a run in progress instead of giving way to it: that run
    read the size before it was raised."""
    try:
        async with _prepare_lock:
            # From here on a further raise of the size schedules a run of its own.
            _top_up_pending.discard(user_id)
            return await _prepare_next_session(user_id)
    finally:
        _top_up_pending.discard(user_id)


async def _run_guarded(user_id: int, kind: _TaskKind, level: float) -> None:
    with sentry_sdk.isolation_scope():
        try:
            if kind == "prepare":
                await prepare_next_session(user_id)
            elif kind == "top_up":
                await top_up_prepared_session(user_id)
            else:
                await refill_pool(user_id=user_id, level=level, need={}, stats=PrepStats())
        except Exception:
            sentry_sdk.set_tag("source", "threat_check")
            sentry_sdk.set_context("threat_check", {"user_id": str(user_id), "task": kind})
            sentry_sdk.capture_exception()


def _spawn(user_id: int, kind: _TaskKind, level: float = 0.0) -> None:
    task = asyncio.create_task(_run_guarded(user_id, kind, level), name=f"threat-check-{kind}")
    _background.add(task)
    task.add_done_callback(_background.discard)


def schedule_preparation(user_id: int) -> None:
    """Finishing a session prepares exactly one further session (D-13, AC-6)."""
    _spawn(user_id, "prepare")


def schedule_landing_preparation(user_id: int) -> bool:
    """The landing prepares a first session (Phase 282 D-18): the caller found the mode on and
    neither an open nor a prepared session. True when a run was scheduled.

    At most one run per trainer per LANDING_PREP_COOLDOWN_S, and none while one is in progress:
    every visit of the Train landing asks (`POST /sessions/prepare`), and a preparation that
    leaves no session (nothing to build from) must not search again each time. The run itself is
    idempotent under the trainer lock (`prepare_next_session`). A Start that finds no
    supply still schedules its own run (`schedule_preparation`), without this limit.
    """
    now = time.monotonic()
    last = _landing_scheduled_at.get(user_id)
    if user_id in _preparing or (last is not None and now - last < LANDING_PREP_COOLDOWN_S):
        return False
    _landing_scheduled_at[user_id] = now
    _spawn(user_id, "prepare")
    return True


def is_preparing(user_id: int) -> bool:
    """Whether a preparation of the trainer's next session is scheduled or running."""
    return user_id in _preparing


def schedule_top_up(user_id: int) -> None:
    """The size was raised above the trainer's prepared session: build what it lacks in the
    background. One run per trainer waits at a time; it reads the size when it starts."""
    if user_id in _top_up_pending:
        return
    _top_up_pending.add(user_id)
    _spawn(user_id, "top_up")


def schedule_pool_refill(user_id: int, level: float) -> None:
    """A session composed on the spot tops up the trainer's band in the background."""
    _spawn(user_id, "refill", level)
