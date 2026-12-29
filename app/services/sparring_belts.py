"""Belts of Sparring (Phase 291, SEED-261228-b3t): a ladder of eight colours on each row of bots, above
the white belt everyone starts with (D-12).

A win with all three checks on, a full game's possible points and the Score % of the row's next colour
earns that colour. One game raises a row by one colour at most, and a belt is never taken away.

A win is judged once (`belt_checked_at`), when its score or the player's belts are read, whichever comes
first. So a player who left right after the game, or was offline, still gets the belt (D-02).
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Collection, Sequence
from typing import Final, cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sparring import BELT_RUNGS, SparringBelt, SparringGame, SparringTurn
from app.repositories import sparring_repository as repo, threat_check_repository
from app.schemas.sparring import BeltKey, BeltOutcome, BeltWire, GameBelt, SparringBeltsResponse
from app.services import sparring_live
from app.services.sparring_live import is_pending, score_of
from app.services.sparring_rules import (
    BELT_GRADE_WAIT_S,
    BELT_LADDER,
    SCORE_FULL_GAME_POINTS,
    BeltColor,
)
from app.services.sparring_scoring import Part, total

# `PersonaId` in `personaRegistry.ts`: the bot's style and its row.
_PERSONA_ID: Final = re.compile(r"(?:attacker|trickster|grinder|wall)-(\d+)")


def rung_of(persona_id: str | None) -> int | None:
    """The bot's row; None for an id that is none of the named bots."""
    match = _PERSONA_ID.fullmatch(persona_id or "")
    rung = int(match.group(1)) if match else None
    return rung if rung in BELT_RUNGS else None


def next_belt(earned: Collection[str]) -> tuple[BeltColor, int] | None:
    """The row's next colour with the Score % it needs; None with black earned."""
    return next(((belt, needed) for belt, needed in BELT_LADDER if belt not in earned), None)


def score_percent(points: Part) -> int | None:
    """Floored, as everywhere. None when nothing could be scored."""
    return points.scored * 100 // points.possible if points.possible else None


def judge(points: Part, *, needed: int, all_checks: bool) -> BeltOutcome:
    """Whether a won game earns the colour that needs this Score %, or what it lacks."""
    if not all_checks:
        return "checks_off"
    if points.possible < SCORE_FULL_GAME_POINTS:
        return "too_short"
    score = score_percent(points)
    return "earned" if score is not None and score >= needed else "too_low"


def _judge_game(game: SparringGame, points: Part, needed: int) -> BeltOutcome:
    all_checks = game.check_threat and game.check_critical and game.check_blunder
    return judge(points, needed=needed, all_checks=all_checks)


def points_of(game: SparringGame, turns: Sequence[SparringTurn]) -> Part:
    return total(part for turn in turns for part in score_of(game, turn).parts)


def _is_due(game: SparringGame | None) -> bool:
    return game is not None and game.outcome == "win" and game.belt_checked_at is None


async def _settle_one(
    session: AsyncSession, *, user_id: int, game_uuid: str, now_utc: datetime.datetime
) -> list[int]:
    """Judge a won game once and store its belt. Returns the turns it still waits for: a grade can come
    after the end of the game (D-03). The caller commits."""
    await threat_check_repository.lock_trainer(session, user_id=user_id)
    # Read again under the lock: another request may have judged the game.
    game = await repo.game_by_uuid(session, user_id=user_id, game_uuid=game_uuid, lock=True)
    if game is None or not _is_due(game):
        return []
    turns = await repo.turns_of(session, sparring_game_id=game.id)
    pending = [turn.id for turn in turns if is_pending(game, turn)]
    finished_at = game.finished_at or now_utc
    if pending and (now_utc - finished_at).total_seconds() < BELT_GRADE_WAIT_S:
        return pending
    game.belt_checked_at = now_utc
    rung = rung_of(game.persona_id)
    if rung is not None:
        await _award(session, game=game, rung=rung, points=points_of(game, turns))
    await session.flush()
    return []


async def settle(session: AsyncSession, *, user_id: int, now_utc: datetime.datetime) -> list[int]:
    """Judge the player's won games nobody has judged yet, the oldest first. Returns the turns that still
    miss their grade. The caller commits.

    Bug fix (Phase 291 review): the order decides what the wins of a row earn. Judged after a newer 65%, a
    win with 60% was measured against orange instead of yellow and lost its belt for good. So reading one
    game's score judges the older ones too, and a win that waits for a grade (D-03) holds back the newer
    ones of its row."""
    waiting: list[int] = []
    held: set[int | None] = set()
    for game in await repo.unjudged_wins(session, user_id=user_id):
        rung = rung_of(game.persona_id)
        if rung in held:
            continue
        missing = await _settle_one(
            session, user_id=user_id, game_uuid=game.game_uuid, now_utc=now_utc
        )
        if missing:
            held.add(rung)
            waiting += missing
    return waiting


async def _award(session: AsyncSession, *, game: SparringGame, rung: int, points: Part) -> None:
    earned = await repo.belts_of(session, user_id=game.user_id, rung=rung)
    aim = next_belt({belt.belt for belt in earned})
    score = score_percent(points)
    if aim is None or score is None or _judge_game(game, points, aim[1]) != "earned":
        return
    session.add(
        SparringBelt(
            user_id=game.user_id,
            rung=rung,
            belt=aim[0],
            score=score,
            sparring_game_id=game.id,
            earned_at=game.finished_at,
        )
    )


async def belt_of_game(
    session: AsyncSession, *, game: SparringGame, points: Part
) -> GameBelt | None:
    """What the result says about the belt: the one the game earned, or the one it missed and why. None
    for a game that was not won or not judged yet, and with nothing left to earn on the row."""
    rung = rung_of(game.persona_id)
    if rung is None or game.outcome != "win" or game.belt_checked_at is None:
        return None
    belts = await repo.belts_of(session, user_id=game.user_id, rung=rung)
    own = next((belt for belt in belts if belt.sparring_game_id == game.id), None)
    if own is not None:
        return GameBelt(outcome="earned", rung=rung, belt=cast(BeltColor, own.belt))
    aim = next_belt({belt.belt for belt in belts})
    if aim is None:
        return None
    outcome = _judge_game(game, points, aim[1])
    # Judged before a change of the scoring that would let it pass now: it stays without a belt.
    return None if outcome == "earned" else GameBelt(outcome=outcome, rung=rung, belt=aim[0])


async def belts(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> SparringBeltsResponse:
    """The player's belts, after judging the wins nobody has judged yet."""
    waiting = await settle(session, user_id=user_id, now_utc=now_utc)
    earned = await repo.belts_of(session, user_id=user_id)
    response = SparringBeltsResponse(
        belts=[
            BeltWire(
                rung=row.rung,
                belt=cast(BeltColor, row.belt),
                score=row.score,
                celebrated=row.celebrated_at is not None,
            )
            for row in earned
        ]
    )
    if waiting:
        # A grading task may have been lost with a restart of the server; the next read judges the game.
        await session.commit()
        for turn_id in waiting:
            sparring_live.kick(turn_id, now_utc=now_utc)
    return response


async def celebrate(
    session: AsyncSession, *, user_id: int, keys: Sequence[BeltKey], now_utc: datetime.datetime
) -> None:
    """The player has seen the modal of these belts. Belts of others and unknown ones change nothing."""
    await repo.mark_belts_celebrated(
        session, user_id=user_id, keys=[(key.rung, key.belt) for key in keys], at=now_utc
    )
