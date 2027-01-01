"""The Sparring cards of the Activity Pulse dashboard: is the mode used, and is its tuning right?

- `fetch_sparring_sessions`: games per day by outcome.
- `fetch_sparring_return`: how many finish their first game, and how many come back.
- `fetch_sparring_checks`: points by day and question type, for the Score % overall and per check.
- `fetch_sparring_game_scores`: how the games spread over the belts' Score % thresholds.
- `fetch_sparring_switches`: how often each check is switched off.

Everything is dated by the game's `session_date`, the player's local day at the start, so that a game
and its points sit on one day.
"""

import datetime
from collections import defaultdict
from typing import Any, Final, Literal

from sqlalchemy.ext.asyncio import AsyncConnection

from app.models.threat_check import AnswerResult, QuestionVerdict
from app.services.activity_queries import _end_exclusive, _rows, _table
from app.services.sparring_rules import (
    BELT_LADDER,
    MOVE_BLUNDER_DROP,
    MOVE_GOOD_MAX_DROP,
    MOVE_INACCURACY_MAX_DROP,
    SCORE_FULL_GAME_POINTS,
)
from app.services.sparring_scoring import Part, TurnFacts, TurnScore, score_turn

# An open game has no expiry: it stays 'open' until the player starts the next one, so whoever never
# returns keeps an open row for good. For the chart a game is open on its own day and the one after
# (`session_date` is the player's local day, `today` the UTC one), then abandoned.
OPEN_GAME_DAYS: Final[int] = 1

# One row of the results by question type. The threat question is split by its right answer.
QuestionType = Literal[
    "threat", "no_threat", "unclear", "one_critical", "several_good", "critical_move", "move"
]
_VERDICT_TYPES: Final[dict[QuestionVerdict, QuestionType]] = {
    QuestionVerdict.THREAT: "threat",
    QuestionVerdict.NONE: "no_threat",
    QuestionVerdict.UNCLEAR: "unclear",
}

# The checks a player can switch off in the setup, and the live feedback.
SwitchKey = Literal["check_threat", "check_critical", "check_blunder", "live_feedback"]
_SWITCHES: Final[tuple[SwitchKey, ...]] = (
    "check_threat",
    "check_critical",
    "check_blunder",
    "live_feedback",
)


async def fetch_sparring_sessions(
    conn: AsyncConnection,
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> list[list[Any]]:
    """Sparring games per day by outcome: [day, games, users, completed, abandoned, open, wins, draws].

    Completed = counts to the daily goal, as in `fetch_train_tenure`. Abandoned = left unfinished, or
    resigned too early to count. Wins and draws are those of the completed games.
    """
    return _table(
        await _rows(
            conn,
            """
            SELECT session_date AS day, count(*) AS games, count(DISTINCT user_id) AS users,
                   count(*) FILTER (WHERE counts_to_goal) AS completed,
                   count(*) FILTER (WHERE NOT counts_to_goal AND NOT
                       (status = 'open' AND session_date >= CAST(:open_from AS date))) AS abandoned,
                   count(*) FILTER (WHERE status = 'open'
                       AND session_date >= CAST(:open_from AS date)) AS open,
                   count(*) FILTER (WHERE counts_to_goal AND outcome = 'win') AS wins,
                   count(*) FILTER (WHERE counts_to_goal AND outcome = 'draw') AS draws
            FROM sparring_games
            WHERE session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
            open_from=today - datetime.timedelta(days=OPEN_GAME_DAYS),
        )
    )


async def fetch_sparring_return(
    conn: AsyncConnection,
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> dict[str, int]:
    """The players whose first-ever Sparring game started in the window.

    `completed_first` of `players`: finished that game (it counts to the goal). `returned` of
    `eligible`: started another one on a later day; eligible are those whose first day is over, so
    that today's newcomers do not lower the share. Later games count beyond the window's end too.
    """
    rows = await _rows(
        conn,
        """
        WITH first_game AS (
            SELECT DISTINCT ON (user_id) user_id, session_date, counts_to_goal
            FROM sparring_games ORDER BY user_id, session_date, id
        ),
        cohort AS (
            SELECT f.*, EXISTS (
                SELECT 1 FROM sparring_games g
                WHERE g.user_id = f.user_id AND g.session_date > f.session_date
            ) AS returned
            FROM first_game f
            WHERE f.session_date >= CAST(:cutoff AS date) AND f.session_date < CAST(:last AS date)
        )
        SELECT count(*) AS players,
               count(*) FILTER (WHERE counts_to_goal) AS completed_first,
               count(*) FILTER (WHERE session_date < CAST(:today AS date)) AS eligible,
               count(*) FILTER (WHERE returned AND session_date < CAST(:today AS date)) AS returned
        FROM cohort
        """,
        cutoff=window_start,
        last=_end_exclusive(window_end),
        today=today,
    )
    players, completed_first, eligible, returned = rows[0]
    return {
        "players": int(players),
        "completed_first": int(completed_first),
        "eligible": int(eligible),
        "returned": int(returned),
    }


def _typed_parts(facts: TurnFacts, score: TurnScore) -> list[tuple[QuestionType, Part, bool]]:
    """The turn's scored parts as (type, points, full marks). A judged move can be 0 of 0 whether it
    was safe or not (D-90), so its full mark is "no blunder"."""
    parts: list[tuple[QuestionType, Part, bool]] = []
    if score.threat is not None and facts.verdict is not None:
        threat = score.threat
        parts.append((_VERDICT_TYPES[facts.verdict], threat, threat.scored == threat.possible))
    if score.guess is not None:
        kind: QuestionType = "one_critical" if facts.is_critical else "several_good"
        parts.append((kind, score.guess, score.guess.scored > 0))
    if score.critical_move is not None:
        move = score.critical_move
        parts.append(("critical_move", move, move.scored == move.possible))
    if score.safe_move is not None:
        parts.append(("move", score.safe_move, not score.is_blunder))
    return parts


async def fetch_sparring_checks(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Answers and points per day and question type: [day, type, count, full, part, scored, possible].

    `full` got every point, `part` some of them. The rows of a day add up to its
    Score %: scored / possible over all types. The "move" row holds the blunder
    check: its points are the ones blunders took back (negative), so read `full` / `count` there.

    Only the points of a whole turn are stored, so the parts come from the mode's own `score_turn`.
    It runs once per distinct combination of facts, not once per turn: SQL groups the turns first.
    So a change of the point rules rescores the older games here, which keeps the days comparable,
    while the stored points (boards, belts, `fetch_sparring_game_scores`) stay as they were.
    """
    groups = await _rows(
        conn,
        """
        SELECT g.session_date, g.check_blunder, g.check_threat, t.verdict, t.threat_result,
               -- `hidden_threat` in sparring_live.py: the arrow found a threat too hard to ask for.
               coalesce(t.threat_result = :accepted AND t.unclear_reason = 'maia_cut'
                   AND EXISTS (SELECT 1 FROM unnest(string_to_array(t.key_ucis, ' ')) AS k(uci)
                               WHERE left(k.uci, 4) = left(t.arrow_uci, 4)), false) AS spotted,
               t.answer_void, t.is_critical, t.guessed_critical,
               -- One value stands for its whole tier.
               min(t.move_drop) AS move_drop, count(*) AS turns
        FROM sparring_turns t JOIN sparring_games g ON g.id = t.sparring_game_id
        WHERE g.session_date >= CAST(:cutoff AS date) AND g.session_date < CAST(:last AS date)
          AND (g.banked_at_ply IS NULL OR t.ply < g.banked_at_ply)
        GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9,
                 CASE WHEN t.move_drop IS NULL THEN 0
                      WHEN t.move_drop < CAST(:good AS float8) THEN 1
                      WHEN t.move_drop < CAST(:inaccuracy AS float8) THEN 2
                      WHEN t.move_drop < CAST(:blunder AS float8) THEN 3
                      ELSE 4 END
        """,
        cutoff=window_start,
        last=_end_exclusive(window_end),
        accepted=int(AnswerResult.ACCEPTED_UNCLEAR),
        good=MOVE_GOOD_MAX_DROP,
        inaccuracy=MOVE_INACCURACY_MAX_DROP,
        blunder=MOVE_BLUNDER_DROP,
    )
    sums: defaultdict[tuple[datetime.date, QuestionType], list[int]] = defaultdict(lambda: [0] * 5)
    for (
        day,
        blunder_on,
        threat_on,
        verdict,
        result,
        spotted,
        void,
        critical,
        guess,
        drop,
        n,
    ) in groups:
        facts = TurnFacts(
            check_blunder=blunder_on,
            check_threat=threat_on,
            verdict=None if verdict is None else QuestionVerdict(verdict),
            threat_result=None if result is None else AnswerResult(result),
            spotted_hidden_threat=spotted,
            answer_void=void,
            is_critical=critical,
            guessed_critical=guess,
            move_drop=drop,
        )
        for kind, part, is_full in _typed_parts(facts, score_turn(facts)):
            is_partial = not is_full and part.scored > 0
            added = (n, n * is_full, n * is_partial, n * part.scored, n * part.possible)
            row = sums[(day, kind)]
            sums[(day, kind)] = [a + b for a, b in zip(row, added, strict=True)]
    return [[day.isoformat(), kind, *row] for (day, kind), row in sorted(sums.items())]


async def fetch_sparring_game_scores(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Completed games by the belt their Score % is good for: [belt, from_score, games, wins, draws].

    Always one row per belt, "white" (below the first threshold) first. Only games that could earn a
    belt by their setup and length: all three checks on and `SCORE_FULL_GAME_POINTS` possible points.
    A lost or drawn game is in the count, because its Score % says as much about the tuning.
    """
    rows = await _rows(
        conn,
        """
        SELECT s.score, count(*) AS games, count(*) FILTER (WHERE s.outcome = 'win') AS wins,
               count(*) FILTER (WHERE s.outcome = 'draw') AS draws
        FROM (
            SELECT g.outcome,
                   sum(t.points_scored) * 100 / sum(t.points_possible) AS score
            FROM sparring_games g JOIN sparring_turns t ON t.sparring_game_id = g.id
            WHERE g.counts_to_goal AND g.check_threat AND g.check_critical AND g.check_blunder
              AND g.session_date >= CAST(:cutoff AS date) AND g.session_date < CAST(:last AS date)
            GROUP BY g.id HAVING sum(t.points_possible) >= :full_game
        ) s
        GROUP BY 1
        """,
        cutoff=window_start,
        last=_end_exclusive(window_end),
        full_game=SCORE_FULL_GAME_POINTS,
    )
    bands: list[list[Any]] = [
        ["white", 0, 0, 0, 0],
        *([b, needed, 0, 0, 0] for b, needed in BELT_LADDER),
    ]
    for score, games, wins, draws in rows:
        band = next(b for b in reversed(bands) if score >= b[1])
        band[2] += int(games)
        band[3] += int(wins)
        band[4] += int(draws)
    return bands


async def fetch_sparring_switches(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Games with a check or the live feedback off: [switch, games, games_off, users_off]."""
    columns = ", ".join(
        f"count(*) FILTER (WHERE NOT {key}), count(DISTINCT user_id) FILTER (WHERE NOT {key})"
        for key in _SWITCHES
    )
    row = (
        await _rows(
            conn,
            f"""
            SELECT count(*), {columns} FROM sparring_games
            WHERE session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
        )
    )[0]
    return [
        [key, int(row[0]), int(row[1 + 2 * i]), int(row[2 + 2 * i])]
        for i, key in enumerate(_SWITCHES)
    ]
