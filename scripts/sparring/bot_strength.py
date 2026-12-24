"""How strong are the bots against humans (SEED-261224-b7s)?

Reads the stored persona games and estimates, per rung, the rating at which the Elo formula explains the
results. Read-only: the session is opened with `default_transaction_read_only`.

It compares with two ratings of `reports/data/persona-calibration.json`, never with the rating stored on
the game, which is the label of its day:

- the label: near 0 when the labels are right;
- the engine rating (`rating_vs_maia`): the shift over all rungs but the top one is
  `HUMAN_GAMES_SHIFT` in `scripts/calibration_persona_fit.py`. Refit it there and regenerate.

A bot whose engine settings change needs a new sweep, and its older games no longer count here.

    bin/prod_db_tunnel.sh
    uv run python -m scripts.sparring.bot_strength --db prod --exclude-user 28

A resignation is only a loss in a lost position. Players also press Resign to leave a game, so each
reading treats a resignation by the player differently:

- `as stored`: every resignation is a loss.
- `adjudicated` (the main one): in a lost position a loss, else the expected score of the position.
- `dropped`: resignations outside a lost position are left out.

Every player weighs the same within a band, however many games they played (a few play hundreds), and
the interval is a bootstrap over players. The report prints counts only, no accounts.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import db_url_for_target
from app.services.eval_utils import eval_cp_to_expected_score, eval_mate_to_expected_score

MIN_PLIES: Final = 20
# The player's expected score below which a resignation is a real loss: an eval of about -3.
LOST_ES: Final = 0.25
CALIBRATION: Final = (
    Path(__file__).resolve().parents[2] / "reports" / "data" / "persona-calibration.json"
)
# Humans score almost nothing against the top rung, so its shift has no upper end.
OPEN_ENDED_RUNG: Final = 1800
BOOTSTRAP: Final = 400
SEARCH_LOW, SEARCH_HIGH = -1200, 1600

Base = Literal["label", "engine rating"]
Reading = Literal["as stored", "adjudicated", "dropped"]
READINGS: Final[tuple[Reading, ...]] = ("as stored", "adjudicated", "dropped")

_SQL = text(
    """
    WITH last_eval AS (
        SELECT DISTINCT ON (p.game_id) p.game_id, p.eval_cp, p.eval_mate
        FROM game_positions p JOIN games g ON g.id = p.game_id AND g.user_id = p.user_id
        WHERE g.platform = 'flawchess' AND (p.eval_cp IS NOT NULL OR p.eval_mate IS NOT NULL)
        ORDER BY p.game_id, p.ply DESC
    ), best_anchor AS (
        SELECT DISTINCT ON (user_id) user_id, anchor_rating
        FROM user_rating_anchors ORDER BY user_id, n_chesscom_games + n_lichess_games DESC
    )
    SELECT g.user_id, g.persona_id, g.user_color::text, g.result::text, g.termination::text,
           g.time_control_bucket::text, g.ply_count,
           CASE WHEN g.user_color = 'white' THEN g.white_rating ELSE g.black_rating END AS player,
           a.anchor_rating, e.eval_cp, e.eval_mate
    FROM games g
    LEFT JOIN last_eval e ON e.game_id = g.id
    LEFT JOIN best_anchor a ON a.user_id = g.user_id
    WHERE g.platform = 'flawchess' AND g.persona_id IS NOT NULL
      AND NOT (g.user_id = ANY(:excluded))
    """
)


@dataclass(frozen=True)
class Bot:
    style: str
    rung: int
    label: float
    engine_rating: float


@dataclass(frozen=True)
class BotGame:
    user_id: int
    bot: Bot
    tc: str
    player: int
    score: float
    # The player resigned, and their expected score where they did (None without an eval).
    resigned: bool
    es_at_end: float | None


def load_bots(path: Path = CALIBRATION) -> dict[str, Bot]:
    bots: dict[str, Bot] = {}
    for persona_id, entry in json.loads(path.read_text(encoding="utf-8"))["personas"].items():
        digits = re.search(r"\d+", entry["label"])
        if digits is None:
            raise ValueError(f"no number in the label of {persona_id}")
        bots[persona_id] = Bot(
            style=persona_id.split("-")[0],
            rung=int(entry["rung"]),
            label=float(digits[0]),
            engine_rating=float(entry["rating_vs_maia"]),
        )
    return bots


def _score(result: str, color: str) -> float:
    if result == "1/2-1/2":
        return 0.5
    return 1.0 if (result == "1-0") == (color == "white") else 0.0


async def load(url: str, excluded: Sequence[int], bots: dict[str, Bot]) -> list[BotGame]:
    engine = create_async_engine(
        url, connect_args={"server_settings": {"default_transaction_read_only": "on"}}
    )
    async with engine.connect() as connection:
        rows = (await connection.execute(_SQL, {"excluded": list(excluded)})).all()
    await engine.dispose()
    games: list[BotGame] = []
    for row in rows:
        player = row.player if row.player is not None else row.anchor_rating
        bot = bots.get(row.persona_id)
        if player is None or bot is None or (row.ply_count or 0) < MIN_PLIES:
            continue
        score = _score(row.result, row.user_color)
        es: float | None = None
        if row.eval_mate is not None:
            es = eval_mate_to_expected_score(row.eval_mate, row.user_color)
        elif row.eval_cp is not None:
            es = eval_cp_to_expected_score(row.eval_cp, row.user_color)
        games.append(
            BotGame(
                user_id=row.user_id,
                bot=bot,
                tc=str(row.time_control_bucket),
                player=player,
                score=score,
                resigned=row.termination == "resignation" and score == 0.0,
                es_at_end=es,
            )
        )
    return games


def read(game: BotGame, reading: Reading) -> float | None:
    """The player's score under a reading; None leaves the game out."""
    if reading == "as stored" or not game.resigned:
        return game.score
    if game.es_at_end is None:
        return None
    if game.es_at_end < LOST_ES:
        return 0.0
    return game.es_at_end if reading == "adjudicated" else None


def _expected(player: float, bot: float) -> float:
    return 1.0 / (1.0 + 10 ** ((bot - player) / 400))


# One player's games against some bots: (rating difference player - base, score).
PlayerGames = list[tuple[float, float]]


def _offset(players: Iterable[PlayerGames]) -> float:
    """How far above the base the bots play: where the expected scores add up to the scored ones,
    every player weighing the same. The expected score falls with the offset, so bisect."""
    players = list(players)
    target = sum(sum(s for _, s in games) / len(games) for games in players)
    low, high = float(SEARCH_LOW), float(SEARCH_HIGH)
    for _ in range(40):
        middle = (low + high) / 2
        expected = sum(
            sum(_expected(diff, middle) for diff, _ in games) / len(games) for games in players
        )
        low, high = (middle, high) if expected > target else (low, middle)
    return (low + high) / 2


def estimate(games: Sequence[BotGame], reading: Reading, base: Base, rng: random.Random) -> str:
    by_player: dict[int, PlayerGames] = defaultdict(list)
    for game in games:
        score = read(game, reading)
        if score is not None:
            rating = game.bot.label if base == "label" else game.bot.engine_rating
            by_player[game.user_id].append((game.player - rating, score))
    players = list(by_player.values())
    if len(players) < 5:
        return f"{reading:>12}: too few players ({len(players)})"
    offset = _offset(players)
    draws = sorted(_offset(rng.choices(players, k=len(players))) for _ in range(BOOTSTRAP))
    low, high = draws[int(0.05 * BOOTSTRAP)], draws[int(0.95 * BOOTSTRAP)]
    mean = sum(sum(s for _, s in g) / len(g) for g in players) / len(players)
    return (
        f"{reading:>12}: {sum(map(len, players)):4d} games, {len(players):2d} players, score "
        f"{mean:.2f}, plays {offset:+5.0f} against its {base} (90% {low:+.0f} to {high:+.0f})"
    )


def report(games: Sequence[BotGame], keep: Callable[[BotGame], bool], title: str) -> None:
    rng = random.Random(1)
    print(f"\n## {title}")
    for rung in sorted({g.bot.rung for g in games}):
        row = [g for g in games if g.bot.rung == rung and keep(g)]
        if not row:
            continue
        players = {g.user_id: g.player for g in row}
        print(
            f"\nRung {rung}: average label {sum(g.bot.label for g in row) / len(row):.0f}, "
            f"average player {sum(players.values()) / len(players):.0f}"
        )
        for reading in READINGS:
            print("  " + estimate(row, reading, "label", rng))


def report_shift(games: Sequence[BotGame]) -> None:
    """The one shift from engine rating to the players' scale, and whether the rungs agree on it."""
    rng = random.Random(1)
    print("\n## Shift on the engine rating")
    for rung in sorted({g.bot.rung for g in games}):
        row = [g for g in games if g.bot.rung == rung]
        print(f"  rung {rung:4d} " + estimate(row, "adjudicated", "engine rating", rng))
    measured = [g for g in games if g.bot.rung != OPEN_ENDED_RUNG]
    print("  all but top " + estimate(measured, "adjudicated", "engine rating", rng))


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", choices=("dev", "prod"), default="dev")
    parser.add_argument("--exclude-user", type=int, action="append", default=[])
    args = parser.parse_args()
    games = await load(db_url_for_target(args.db), args.exclude_user, load_bots())
    resigned = [g for g in games if g.resigned]
    lost = sum(g.es_at_end is not None and g.es_at_end < LOST_ES for g in resigned)
    print(
        f"{len(games)} rated games of {len({g.user_id for g in games})} players; the player "
        f"resigned {len(resigned)}, {lost} of them in a lost position"
    )
    report_shift(games)
    report(games, lambda g: True, "All")
    report(games, lambda g: abs(g.player - g.bot.label) <= 400, "Rating difference up to 400")
    for tc in ("blitz", "rapid", "classical"):
        report(games, lambda g, tc=tc: g.tc == tc, f"Time control {tc}")
    for style in sorted({g.bot.style for g in games}):
        report(games, lambda g, style=style: g.bot.style == style, f"Style {style}")


if __name__ == "__main__":
    asyncio.run(main())
