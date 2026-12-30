"""The player's rating in Sparring: which bots count for the leaderboards (Phase 288 D8), and how hard the
threats are that they are asked for.

It comes from the imported games. A player without a rating there gets one from their games against the named
bots, whose labels are on the players' scale (`reports/bots/bot-strength-2026-12-24.md`). It is less exact, so
only bots at least as strong as the player count then.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user_rating_anchors import TimeControlBucket
from app.repositories import sparring_repository, user_rating_anchors_repository
from app.repositories.user_rating_anchors_repository import RatingAnchorRow
from app.schemas.sparring import NotRankedReason, SparringRatingSource
from app.services.chesscom_to_lichess import lichess_rapid_equivalent
from app.services.persona_labels import PERSONA_RATINGS
from app.services.sparring_rules import (
    BOARD_ALWAYS_COUNTS_FROM,
    BOARD_MAX_RATING_DEFICIT,
    BOARD_MAX_RATING_DEFICIT_ESTIMATED,
    BOT_RATING_MAX_GAMES,
    BOT_RATING_MIN_GAMES,
    BOT_RATING_MIN_PLIES,
    BOT_RATING_PRIOR_MEAN,
    BOT_RATING_PRIOR_SD,
)

# Points of the Elo scale at which the stronger player is expected to score ten times as much.
_ELO_SCALE: Final = 400.0
# Wide enough for every estimate; halved until it is exact to a fraction of a point.
_SEARCH_RANGE: Final = (0.0, 4000.0)
_SEARCH_STEPS: Final = 20


@dataclass(frozen=True)
class PlayerRating:
    """A Lichess rapid rating."""

    value: int
    source: SparringRatingSource


def not_ranked_reason(rating: PlayerRating | None, bot_rating: int) -> NotRankedReason | None:
    """D8: why the game does not count on the boards; None when it does."""
    if rating is None:
        return "no_rating"
    if bot_rating >= BOARD_ALWAYS_COUNTS_FROM:
        return None
    estimated = rating.source == "bot_games"
    deficit = BOARD_MAX_RATING_DEFICIT_ESTIMATED if estimated else BOARD_MAX_RATING_DEFICIT
    return "bot_too_weak" if bot_rating < rating.value - deficit else None


def rating_from_anchors(anchors: Mapping[TimeControlBucket, RatingAnchorRow]) -> int | None:
    """D-53: the player's Lichess rapid rating for the rule above, the same for every Sparring game:
    the rapid anchor, else the one with the most games, converted. The setup shows it before a time
    control is chosen.

    Not a blitz equivalent: in rapid games, and Sparring has no faster ones, the bots' labels fit the
    players' rapid ratings (`reports/bots/bot-strength-2026-12-24.md`, "Blitz or rapid?")."""
    if not anchors:
        return None
    rapid = anchors.get("rapid")
    if rapid is not None:
        return rapid.anchor_rating
    bucket, anchor = max(
        anchors.items(), key=lambda item: item[1].n_chesscom_games + item[1].n_lichess_games
    )
    converted = lichess_rapid_equivalent(anchor.anchor_rating, bucket)
    # Outside the published range (1 of 104 such players on prod) an unconverted rating beats none,
    # which would keep the player off the boards.
    return anchor.anchor_rating if converted is None else converted


def rating_from_results(results: Sequence[tuple[float, float]]) -> int:
    """The rating that fits these results best, given as (bot's rating, score). The slope of the likelihood
    falls with the rating, so bisect for its zero."""

    def slope(rating: float) -> float:
        surplus = sum(
            score - 1.0 / (1.0 + 10 ** ((bot - rating) / _ELO_SCALE)) for bot, score in results
        )
        prior = (rating - BOT_RATING_PRIOR_MEAN) / BOT_RATING_PRIOR_SD**2
        return surplus * math.log(10) / _ELO_SCALE - prior

    low, high = _SEARCH_RANGE
    for _ in range(_SEARCH_STEPS):
        middle = (low + high) / 2
        low, high = (middle, high) if slope(middle) > 0 else (low, middle)
    return round((low + high) / 2)


def _rapid_label(persona_id: str, bucket: TimeControlBucket) -> float:
    """The bot's rating on the rapid scale. A label is a rating in the time control of the game: in a blitz
    game a bot of 1400 is as strong as a player with 1400 in blitz, who has about 1600 in rapid. Classical
    labels stay: the few games there are say nothing against them. So do the ones below the table, which
    ends at about 1050 in blitz: that is the bottom row and one more bot."""
    label = PERSONA_RATINGS[persona_id]
    if bucket not in ("bullet", "blitz"):
        return label
    return lichess_rapid_equivalent(label, bucket) or label


async def _rating_from_bot_games(session: AsyncSession, *, user_id: int) -> int | None:
    games = await sparring_repository.recent_bot_results(
        session,
        user_id=user_id,
        persona_ids=PERSONA_RATINGS.keys(),
        min_plies=BOT_RATING_MIN_PLIES,
        limit=BOT_RATING_MAX_GAMES,
    )
    if len(games) < BOT_RATING_MIN_GAMES:
        return None
    return rating_from_results(
        [(_rapid_label(persona_id, bucket), score) for persona_id, bucket, score in games]
    )


async def player_rating(
    session: AsyncSession,
    *,
    user_id: int,
    anchors: Mapping[TimeControlBucket, RatingAnchorRow] | None = None,
) -> PlayerRating | None:
    """The player's rating and where it comes from. `anchors` saves a query where they are loaded already."""
    if anchors is None:
        anchors = await user_rating_anchors_repository.fetch_anchors_for_user(
            session, user_id=user_id
        )
    imported = rating_from_anchors(anchors)
    if imported is not None:
        return PlayerRating(imported, "imported_games")
    estimated = await _rating_from_bot_games(session, user_id=user_id)
    return None if estimated is None else PlayerRating(estimated, "bot_games")
