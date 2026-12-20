"""threat_overlay.py - the Threat Check grader on any analysis-board position (Phase 273 D-68).

The analysis board's "Threat arrows" setting (SEED-261208-r4k, admins only since Phase 282 D-50) draws what the side that just
moved threatens if the side to move passes, by the drill's own rules (D-55 and its amendments). Unlike
`threat_search.grade_question` it grades every position, not only the drill's undecided band (D-68: a
hanging piece in a won position is shown), where the material search hits its node cap it goes by the
deepest shallower search that finishes (Phase 282 D-49; the drill asks no question there), and in check it draws the captures that pay by a static
count (D-69: no pass exists there, so the grader cannot run). Only the "threat" verdict draws: unclear lines, riders
(D-62) and delays (D-67) stay off the board. The key is not ranked: every move in it is an equally correct
arrow in the drill, and a tie-break by line order only reflected Stockfish's MultiPV order (owner UAT).
Next to the key the board gets the smaller threats (D-70): paying captures below the material tier, real
but not the answer to "what is the biggest threat", drawn translucent.

Each new position costs two engine searches and the material search, run concurrently (about 0.4 to
1.7 s on the dev box), plus one more search (up to about 0.8 s) when a threat of the material side has
no engine score yet (Phase 282 D-45, about one position in ten), so results are cached per position in an in-process LRU (cleared by a deploy, so
a rule change shows at once after it). Stage 2 of the seed moves all of this into the browser.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from typing import Final

import chess

from app.services import threat_search
from app.services.threat_grader import capture_threats, null_move_board
from app.services.threat_material import forced_wins_or_shallower
from app.services.threat_search import (
    SearchFn,
    grade_with_veto,
    search_null_lines,
    search_player_es,
)

# Positions kept in the LRU. A result is a handful of UCI strings, so this is well under 1 MB.
THREAT_OVERLAY_CACHE_SIZE: Final[int] = 4096
# Phase 282 D-45: moves the veto may search for one position, on top of one search of the position
# itself (D-48). Nearly every position needs at most three; one recorded position with a decided
# eval asked for nineteen (close review). The key is checked first; what is past the limit is drawn
# unchecked.
THREAT_OVERLAY_VETO_SEARCHES: Final[int] = 4


@dataclass(frozen=True, slots=True)
class PositionThreats:
    """What the analysis board draws for one position, as UCI moves."""

    # The drill's key: the accepted arrows, drawn solid.
    threats: tuple[str, ...] = ()
    # D-70: paying captures below the material tier, drawn translucent.
    smaller: tuple[str, ...] = ()


_NOTHING: Final = PositionThreats()
_cache: OrderedDict[str, PositionThreats] = OrderedDict()


def clear_cache() -> None:
    """Empty the LRU (tests)."""
    _cache.clear()


def _cache_key(board: chess.Board) -> str:
    # EPD: placement, side to move, castling and en passant, without the move clocks, which change
    # nothing about a threat.
    return board.epd()


async def _grade(board: chess.Board, search: SearchFn) -> PositionThreats | None:
    # The three inputs are independent, so they run at once: the two searches on separate pool
    # workers (when the pool has two), the material test (pure Python, up to ~2 s) in a thread
    # beside them. Run in sequence they took 3.1 s on a slow position, together 1.7 s (dev box).
    # No AsyncSession is involved, so gather is safe here.
    es_before, lines, material = await asyncio.gather(
        search_player_es(board, search),
        search_null_lines(board, search),
        asyncio.to_thread(forced_wins_or_shallower, null_move_board(board)),
    )
    if es_before is None or lines is None:
        return None
    verdict = await grade_with_veto(
        board, es_before, lines, material, search, max_searches=THREAT_OVERLAY_VETO_SEARCHES
    )
    if verdict is None:
        return None
    # Only the "threat" verdict draws: unclear lines are not threats.
    if verdict.verdict != "threat":
        return _NOTHING
    return PositionThreats(verdict.moves, verdict.smaller)


def _captures_in_check(board: chess.Board) -> PositionThreats:
    """D-69: the side to move is in check, so no pass exists and neither the engine nor the material
    search can run on the position after one. What is drawn instead: every capture of the checking
    side that pays by the static exchange on its own square (D-70's paying captures, the grader's
    own count), the biggest ones as the key and the rest as smaller threats.

    Overlay review 7: a knight took on g6 with check and forked the rook on f8; no arrow showed.
    Owner: that the knight can be taken is a parry, the threat is there all the same. No engine
    stands behind these arrows, so a capture that loses to a tactic is drawn too."""
    return PositionThreats(*capture_threats(null_move_board(board)))


async def position_threats(
    board: chess.Board, search: SearchFn | None = None
) -> PositionThreats | None:
    """What the side that just moved threatens at `board`, by the drill's grader: the drill's key
    and the smaller threats next to it (D-70). In check only the captures that pay by a static
    count (`_captures_in_check`); empty on a finished game. None when the engine failed (nothing is
    cached then, so the next request tries again)."""
    if board.is_game_over():
        return _NOTHING
    if board.is_check():
        return _captures_in_check(board)
    key = _cache_key(board)
    cached = _cache.get(key)
    if cached is not None:
        _cache.move_to_end(key)
        return cached
    # Looked up at call time so tests can swap the module's search.
    threats = await _grade(board, search or threat_search.interactive_search)
    if threats is None:
        return None
    _cache[key] = threats
    if len(_cache) > THREAT_OVERLAY_CACHE_SIZE:
        _cache.popitem(last=False)
    return threats
