"""Library (Games-surface) schemas.

The card payload for the Games subtab: a paginated archive where each game
carries its per-game B/M/I severity counts plus a curated, deduped set of
tag-chips, and an explicit analysis-state so chess.com / unanalyzed-lichess
games surface "no engine analysis" rather than a false 0/0/0.

GameFlawCard mirrors GameRecord's fields (so the front-end reuses the same
game-card shape) and never includes any *_hash field (V5 information
disclosure — API responses expose FEN/usernames only, never internal hashes).

FlawListItem + LibraryFlawsResponse for GET /library/flaws.
Per-flaw flat list (one row per flawed position), ordered recent-first
(g.played_at DESC, f.ply), paginated (page size 20). Never exposes
internal *_hash columns (CLAUDE.md V5).
"""

import datetime
from typing import Final, Literal

import chess
from pydantic import BaseModel, Field, field_validator

from app.schemas.normalization import TimeControlBucket
from app.services.flaw_delta_zones import FlawDeltaMetric, FlawPhaseMetric, FlawTempoMetric
from app.services.blunder_check_feedback import TypeLine
from app.services.facepalm_score import FacepalmType

# FacepalmMetric / FACEPALM_METRICS live in the registry module (same note as FlawTempoMetric).
from app.services.facepalm_zones import FacepalmMetric
from app.services.tactic_delta_zones import TacticFamily, TacticSide
from app.services.flaws_service import FlawSeverity, FlawTag, SeverityCounts


# ---------------------------------------------------------------------------
# Eval chart models — defined before GameFlawCard so
# the eval-chart fields below resolve without forward references.
# ---------------------------------------------------------------------------


class EvalPoint(BaseModel):
    """One ply's white-perspective ES datapoint for the eval chart line."""

    ply: int
    es: float | None  # white-perspective ES in (0,1); null = missing eval
    eval_cp: int | None  # raw cp for tooltip display
    eval_mate: int | None  # signed, white-perspective (positive = White has mate)
    clock_seconds: (
        float | None
    )  # mover's remaining clock AFTER this move; null = no %clk (chess.com)
    move_seconds: float | None  # time spent on this move (1dp); null when prior clock unknown
    # Engine's best move FROM the position at this ply (UCI, e.g. "e2e4" / "e7e8q").
    # None for lichess-eval-only games (no PV captured) and the final position.
    best_move: str | None = None
    # Pre-classified gem/great tier from the authoritative
    # classify_best_move (app.services.best_move_candidates), computed server-side
    # from the stored game_best_moves row. Null when no candidate row exists for
    # this ply OR the row classifies "neither" — the board never does its own
    # cp/margin math for the stored path.
    # The 'best' and 'good' tiers are computed live in
    # _build_eval_series (no stored row involved). 'best' = the played move
    # identity-equals the stored game_positions.best_move (out of book, not
    # gem/great). 'good' = the mover-POV expected-score drop is below
    # INACCURACY_DROP (out of book, not best/gem/great) — the same "clean move"
    # convention _run_all_moves_pass already uses for the flaw markers.
    # Precedence (highest wins): gem > great > best > good > null. maia_prob
    # stays None for best/good — it is a gem/great-only rarity stat.
    best_move_tier: Literal["gem", "great", "best", "good"] | None = None
    # Maia policy probability for the popover "X% of rating-peers" stat. Populated
    # ONLY alongside a non-null gem/great best_move_tier — never set from a
    # "neither" row nor for best/good (they are not a Maia
    # rarity stat).
    maia_prob: float | None = None


class FlawMarker(BaseModel):
    """One flaw dot for the eval chart — both colors, B/M/I.

    is_user=True → filled circle (player); is_user=False → hollow circle (opponent).
    tags is empty for inaccuracies.
    Tactic chip fields are None when below
    MIN_TACTIC_CHIP_CONFIDENCE or when the tactic column is NULL in DB.
    Both orientation column sets are exposed, orientation-labeled.
    """

    ply: int
    severity: FlawSeverity
    tags: list[FlawTag]  # empty for inaccuracies
    is_user: bool  # True = filled dot (player), False = hollow dot (opponent)
    move_san: str | None  # SAN of the flawed move (positions[ply].move_san) — tooltip move label
    # allowed_* fields: tactic allowed to the flaw-maker's opponent (refutation PV)
    allowed_tactic_motif: str | None = None  # motif name string, or None when below confidence gate
    allowed_tactic_confidence: int | None = None  # raw confidence int (0-100), or None when gated
    # 0-based ply depth of the allowed tactic; None when its motif chip is hidden.
    allowed_tactic_depth: int | None = None
    # missed_* fields: tactic the flaw-maker missed (the "instead-of" PV, flaw_ply PV)
    missed_tactic_motif: str | None = None  # motif name string, or None when below confidence gate
    missed_tactic_confidence: int | None = None  # raw confidence int (0-100), or None when gated
    # 0-based ply depth of the missed tactic; None when its motif chip is hidden.
    missed_tactic_depth: int | None = None
    # Raw 0..1 score computed at query time by facepalm_expr(FACEPALM_LIBRARY_LAMBDA) over the
    # stored facts (254 D-01), None when the flaw row carries none (blunders of both sides are
    # scored since 260 D-24; the Flaws list and drill stay user-only). Same value and flooring as FlawListItem.facepalm_score. A ranking,
    # not a probability.
    facepalm_score: float | None = None
    # 257 D-08: missed win / allowed loss of the same row. Same source and same blunder gate as
    # facepalm_score, null whenever the score is null.
    facepalm_type: FacepalmType | None = None
    # 266 D-14: what the blunder loses or misses, in the avatar's four-way wording; the puzzle
    # reveal's rule on the same stored lines. Null without a score or below the minimum swing.
    type_line: TypeLine | None = None


# Bounds of POST /library/facepalm-score (Phase 266). A FEN is at most ~90 characters; a UCI move
# 4 or 5. The lines are browser engine PVs: the score reads 9 plies, a deep search reports a few
# dozen, so the cap only keeps a hostile payload small.
_MAX_FEN_LENGTH = 100
_MAX_UCI_LENGTH = 5
_MAX_PV_LENGTH = 600


class FacepalmScoreRequest(BaseModel):
    """Raw inputs of one live blunder from the analysis board (266 D-05)."""

    # Full FEN of the position before the move (the blunderer to move).
    fen: str = Field(max_length=_MAX_FEN_LENGTH)
    played_uci: str = Field(max_length=_MAX_UCI_LENGTH)
    # Engine line of the position before the move, best move first (space-joined UCI).
    best_pv: str = Field(max_length=_MAX_PV_LENGTH)
    # Engine line of the position after the move, the opponent's reply first.
    refutation_pv: str = Field(max_length=_MAX_PV_LENGTH)
    # Maia probabilities at the blunderer's rating: the played move, the best move, the reply.
    played_prob: float = Field(ge=0.0, le=1.0)
    best_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    reply_prob: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("fen")
    @classmethod
    def _fen_parses(cls, value: str) -> str:
        chess.Board(value)  # ValueError becomes a 422
        return value


class FacepalmScoreResponse(BaseModel):
    """Score and type of a live blunder; both null when it is not scorable."""

    facepalm_score: float | None
    facepalm_type: FacepalmType | None
    # The avatar's four-way type wording (Phase 264); None when unscored or the swing is too small.
    type_line: TypeLine | None


class PhaseTransitions(BaseModel):
    """First ply of middlegame and endgame phases — at most two phase lines."""

    middlegame_ply: int | None  # None = middlegame never reached
    endgame_ply: int | None  # None = endgame never reached


class GameFlawCard(BaseModel):
    """A single game card for the Games subtab archive.

    Mirrors GameRecord's display fields, extended with per-game severity counts,
    curated tag-chips, and an analysis state. Never exposes internal hashes.
    """

    game_id: int
    user_result: Literal["win", "draw", "loss"]
    played_at: datetime.datetime | None
    time_control_bucket: str | None
    platform: str
    platform_url: str | None
    white_username: str | None
    black_username: str | None
    white_rating: int | None
    black_rating: int | None
    # Nullable Lichess-Blitz-normalized ratings,
    # a pure transform of (platform, time_control_bucket, rating) for Maia ELO
    # slider conditioning. None for correspondence games, chess.com classical,
    # NULL ratings, or NULL time_control_bucket. Raw white_rating/black_rating
    # above stay unchanged — the header keeps showing the real platform rating.
    white_rating_lichess_blitz: int | None = None
    black_rating_lichess_blitz: int | None = None
    opening_name: str | None
    opening_eco: str | None
    user_color: str
    ply_count: int | None
    termination: str | None = None
    time_control_str: str | None = None
    result_fen: str | None = None
    # severity_counts is None (never 0/0/0) for unanalyzed games — discriminated
    # by analysis_state.
    severity_counts: SeverityCounts | None
    # Canonical per-color
    # accuracy (0-100), sourced ONLY from Game.white_accuracy/black_accuracy —
    # never the *_accuracy_imported columns. None when not yet computed
    # (e.g. eval-coverage gate not satisfied).
    white_accuracy: float | None = None
    black_accuracy: float | None = None
    chips: list[FlawTag]
    analysis_state: Literal["analyzed", "no_engine_analysis"]
    # Null for unanalyzed games (analysis_state === 'no_engine_analysis'):
    eval_series: list[EvalPoint] | None = None
    flaw_markers: list[FlawMarker] | None = None
    phase_transitions: PhaseTransitions | None = None
    # SAN mainline (one entry per ply, ordered) for client-side per-ply board
    # reconstruction on eval-chart hover. moves[i] is the move played at ply i, so
    # replaying moves[0..i] yields the position whose eval is eval_series[i].es.
    # Null for unanalyzed games / games without positions.
    moves: list[str] | None = None
    # The position `moves` is replayed FROM. Null means the
    # standard start, which is the overwhelming majority. Non-null for chess.com
    # thematic/custom-position games and pasted [SetUp] PGNs — replaying their
    # SANs from the standard start is illegal and used to crash the analysis
    # board outright (Sentry FLAWCHESS-96).
    initial_fen: str | None = None
    # Stored ply of moves[0]: 1 when Black moved first (Phase 293, D-18). Read from the rows,
    # so a Black-to-move game that is not repaired yet says 0, which is what its plies use.
    first_ply: int = 0
    # Active eval-job state for the on-demand analyze pill; null when no active job
    # (unanalyzed-and-unqueued, or already analyzed). The partial unique index
    # uq_eval_jobs_game_active guarantees at most one active row per game.
    active_eval_status: Literal["pending", "leased"] | None = None
    # 1-based ply depth of the deepest opening-book
    # match, computed on-read from `moves` (no column, no migration/backfill).
    # 0 means no known opening prefix matched. Gates the gem sweep and marks
    # theory plies with the book badge on every surface gems already render.
    opening_ply_count: int = 0


class FlawListItem(BaseModel):
    """One row in the Flaws subtab — one flawed position.

    Carries the full display payload for the miniboard list: board position,
    marked move, severity, reconstructed tags (from typed game_flaws columns),
    before/after raw eval (from game_positions join), and the game metadata
    needed for the row header (opponent, ratings, date, result).

    Also carries white_rating/black_rating and before/after eval fields
    (eval_cp/eval_mate). move_san is join-sourced from game_positions.
    Never exposes *_hash fields (CLAUDE.md V5).
    """

    game_id: int
    ply: int
    fen: str
    move_san: str | None  # from game_positions join at ply=N
    severity: FlawSeverity  # "mistake" | "blunder" (M+B only)
    tags: list[FlawTag]  # reconstructed from typed columns in deterministic order
    # Before/after eval from game_positions join.
    # eval_cp_before / eval_mate_before: game_positions at ply=N-1 (white-POV).
    # eval_cp_after  / eval_mate_after:  game_positions at ply=N   (white-POV).
    # All nullable: LEFT JOIN; ply=0 has no ply-1 row; a ply may lack an eval.
    eval_cp_before: int | None
    eval_mate_before: int | None
    eval_cp_after: int | None
    eval_mate_after: int | None
    # Player ratings from the games join.
    white_rating: int | None
    black_rating: int | None
    # Game metadata for the row header
    user_result: Literal["win", "draw", "loss"]
    played_at: datetime.datetime | None
    time_control_bucket: str | None
    # Game-info line parity with the Games card (raw TC string, ply count,
    # termination reason). All from the games join; nullable like the source rows.
    time_control_str: str | None
    ply_count: int | None
    termination: str | None
    platform: str
    platform_url: str | None
    # Ply of the game's first move: 1 when Black moved first (Phase 293, D-18). The platforms
    # count half-moves from the start position, so the card's deep link subtracts it.
    first_ply: int = 0
    white_username: str | None
    black_username: str | None
    user_color: str
    # Clock context for the flaw card.
    # clock_seconds: mover's remaining clock AFTER the flawed move; null = no %clk (chess.com).
    # move_seconds: time spent on the flawed move (1dp); null when prior clock unknown.
    clock_seconds: float | None
    move_seconds: float | None
    # Engine's best move FROM the pre-flaw decision position at ply=N (UCI, e.g.
    # "e2e4"). None for lichess-eval-only games (no PV captured). The Flaws-tab
    # miniboard draws it as the green should-have-played arrow.
    best_move: str | None = None
    # The position AFTER the flawed move, which the card shows (Phase 277 D-01, D-05).
    # fen_after: piece placement after the move; move_uci: the played move, for the
    # from/to tint. Both None when the move cannot be replayed on the stored board (no
    # SAN, or an unparseable one): the card then falls back to `fen`.
    # reply_move: the engine's best move FROM that position (UCI), the opponent's reply:
    # game_positions.best_move at ply=N+1. None without that row or without a PV.
    fen_after: str | None = None
    move_uci: str | None = None
    reply_move: str | None = None
    # Tactic chip fields (both orientation column sets).
    # allowed_*: tactic allowed to flaw-maker's opponent (refutation PV, flaw_ply+1).
    # missed_*:  tactic the flaw-maker missed (the "instead-of" PV, flaw_ply).
    # Each pair is None when below MIN_TACTIC_CHIP_CONFIDENCE or when the DB column is NULL.
    allowed_tactic_motif: str | None = None
    allowed_tactic_confidence: int | None = None
    # 0-based ply depth of each tactic; None when the corresponding motif chip is
    # hidden (gated identically to *_tactic_motif). Frontend renders depth+1 (1..12)
    # as a badge on the matching miniboard arrow.
    allowed_tactic_depth: int | None = None
    missed_tactic_motif: str | None = None
    missed_tactic_confidence: int | None = None
    missed_tactic_depth: int | None = None
    # Raw 0..1 score computed at query time by facepalm_expr(FACEPALM_LIBRARY_LAMBDA) (254
    # D-01), set only for the user's own blunders and None when unscored. The frontend floors
    # it to a whole percent. A ranking, not a probability (250 D-01).
    facepalm_score: float | None = None
    # 257 D-08: missed win / allowed loss of the same row, from facepalm_type_expr (D-02). Null
    # whenever facepalm_score is null, so a chip always has both.
    facepalm_type: FacepalmType | None = None
    # 266 D-15: the four-way type line the chip's popover names, as on FlawMarker.type_line.
    type_line: TypeLine | None = None


class LibraryFlawsResponse(BaseModel):
    """Response for GET /api/library/flaws — paginated per-flaw list.

    Mirrors LibraryGamesResponse's pagination shape (flaws / matched_count /
    offset / limit). matched_count reflects all matching flaw rows before
    pagination (not a game count — one game may contribute multiple rows).
    """

    flaws: list[FlawListItem]
    matched_count: int
    offset: int
    limit: int


class LibraryGamesResponse(BaseModel):
    """Response for GET /api/library/games — paginated game archive.

    Mirrors EndgameGamesResponse's pagination shape (games / matched_count /
    offset / limit); matched_count reflects all matching games before pagination.
    """

    games: list[GameFlawCard]
    matched_count: int
    offset: int
    limit: int


# ---------------------------------------------------------------------------
# Stats panel schemas — GET /api/library/flaw-stats
# ---------------------------------------------------------------------------


class FlawTrendPoint(BaseModel):
    """One ISO-week flaw-trend datapoint (oracle-sourced, per-100-moves macro).

    `date` is the Monday of the ISO week (a label for an ordinal axis, not a calendar
    bucket boundary). blunder/mistake/inaccuracy_rate are the MACRO mean over a trailing
    FLAW_TREND_WINDOW-game window of (oracle_count / user_moves * 100), from the
    games-table oracle columns (NOT game_flaws). games_in_window is the window size
    (<= FLAW_TREND_WINDOW); per_week_games is the games played that ISO week (volume bars).

    257 D-17 to D-19 (the facepalm band inside the Blunders area): facepalm_rate is the user's
    facepalm blunders per 100 of their moves, the same macro mean over the same window as
    blunder_rate, but counted from game_flaws (scored blunders at or above FACEPALM_STATS_MIN).
    facepalm_share is facepalm / scored blunders pooled over the window (sum over sum), for the
    tooltip. Both are null when fewer than FACEPALM_MIN_SCORED_COVERAGE of the window's
    game_flaws blunders are scored (D-18: unscored, freshly imported games must not fake a dip).
    """

    date: str
    blunder_rate: float
    mistake_rate: float
    inaccuracy_rate: float
    games_in_window: int
    per_week_games: int
    facepalm_rate: float | None = None
    facepalm_share: float | None = None


class FlawTrendTc(BaseModel):
    """One time control's Flaws Timeline series."""

    tc: TimeControlBucket
    points: list[FlawTrendPoint]


class FlawStatsResponse(BaseModel):
    """Response for GET /api/library/flaw-stats.

    trend_by_tc: one Flaws Timeline series per time control that has trend points,
        ordered bullet, blitz, rapid, classical; the client picks the selected TC's
        series. Games with a NULL time_control_bucket cannot be placed on the switch
        and are excluded. Empty when there is no analyzed game.
    analyzed_n: analyzed games in the filtered set (the Flaws tab's "no analyzed games"
        probe reads it). The per-TC coverage line reads FlawComparisonTc.analyzed_n /
        total_n instead. trend_window is the rolling window size (games) used for the
        trend chart.

    There are no severity counts, severity rates, tag distribution or pooled
    trend: nothing renders them (the tiles read the flaw-comparison bullets).
    """

    trend_by_tc: list[FlawTrendTc]
    trend_window: int
    analyzed_n: int


class FlawBullet(BaseModel):
    """Per-bullet data for one of the 12 flaw-delta metrics."""

    tag: FlawDeltaMetric
    delta: (
        float | None
    )  # mean per-game delta (per 100 of user's moves); None = both sides zero events
    # 99% CI on delta (per 100 moves); None for zero-event bullets and below
    # two games (score_confidence.compute_paired_difference_test n-gates).
    ci_low: float | None
    ci_high: float | None
    # Per-player rates: mean per-game flaw rate per 100 of the
    # user's moves, for player and opponent separately. Both opponent and player
    # counts are normalized by the user's move count per game so that
    # player_rate - opp_rate == delta exactly (the comparison stays paired).
    # None for zero-event bullets.
    player_rate: float | None
    opp_rate: float | None
    # Two-sided p-value vs H0: delta == 0, from the same Wald-z that produces the
    # CI (z = mean / SE, p = erfc(|z| / sqrt(2))). None for zero-event bullets and
    # below CONFIDENCE_MIN_N (10) games (compute_paired_difference_test n-gate).
    p_value: float | None
    player_events: int  # total player-side tag events across analyzed games
    opp_events: int  # total opponent-side tag events across analyzed games
    # Typical-range bounds from the per-TC FLAW_DELTA_ZONES registry: a band
    # symmetric around 0 (±IQR/2 of the measured quartiles).
    zone_lo: float
    zone_hi: float
    # Always True: every flaw metric has a band. Kept so FlawBullet and TacticBullet
    # share one shape (tactic family-sides without a viable band send False).
    has_zone: bool = True
    # True when the 99% CI on delta excludes 0. Only a significant cell
    # outside the band gets a red/green verdict; the backend owns the test.
    significant: bool


# FlawTempoMetric / FlawPhaseMetric live in app.services.flaw_delta_zones (the crossed-cell
# zone registry needs them and this module imports from there). Re-exported by import.
# Cell order of FlawComparisonTc.tempo_phase_cells: phase-major (game order), tempo order
# (Clock-card order) inside each phase.
TEMPO_PHASE_TEMPOS: Final[tuple[FlawTempoMetric, ...]] = ("low_clock", "hasty", "unrushed")
TEMPO_PHASE_PHASES: Final[tuple[FlawPhaseMetric, ...]] = (
    "opening",
    "middlegame",
    "endgame_phase",
)


class TempoPhaseCell(BaseModel):
    """One crossed tempo x game-phase cell of the flaw comparison.

    Counts only flaws carrying BOTH the tempo tag and the phase tag, on the same
    paired per-100-user-moves basis as FlawBullet (same CI, p-value, significance).
    8 of the 9 cells carry a per-TC benchmark band from
    TEMPO_PHASE_ZONES (has_zone True, symmetric zone bounds). low_clock x opening is not
    zone-viable and has none (has_zone False, zone bounds 0). Flaws with NULL tempo (no
    clock data) are in no cell. Deliberately NOT part of FLAW_DELTA_METRICS, which drives
    the 12-bullet zone registry.
    """

    tempo: FlawTempoMetric
    phase: FlawPhaseMetric
    delta: float | None
    ci_low: float | None
    ci_high: float | None
    player_rate: float | None
    opp_rate: float | None
    p_value: float | None
    player_events: int
    opp_events: int
    zone_lo: float
    zone_hi: float
    has_zone: bool
    significant: bool


class FacepalmBullet(BaseModel):
    """One facepalm row of the flaw comparison: you vs your opponents, per 100 of your moves.

    FlawBullet's fields exactly, on the same paired basis (both sides divided by the user's move
    count per game, so player_rate - opp_rate == delta). The zone bounds come from the
    provisional per-TC FACEPALM_ZONES registry (quick 261121-ha7, prod-derived, replaced by
    SEED-261120-bzq), symmetric around 0; only a significant gap outside the band gets a
    verdict, exactly like FlawBullet.
    """

    tag: FacepalmMetric
    delta: float | None
    ci_low: float | None
    ci_high: float | None
    player_rate: float | None
    opp_rate: float | None
    p_value: float | None
    player_events: int
    opp_events: int
    zone_lo: float
    zone_hi: float
    has_zone: bool = True
    significant: bool


class FacepalmComparisonTc(BaseModel):
    """One time control's facepalm rows of "You vs. your opponents" (257 D-11 to D-13).

    bullets: the three FACEPALM_METRICS rows (total, missed wins, allowed losses), banded per TC
             from FACEPALM_ZONES, computed on the analyzed games of the same recent window as
             FlawComparisonTc (258 D-06). Empty when low_coverage is True.
    low_coverage: True when too few of either side's blunders in this TC carry a facepalm
                  score for the two rates to be comparable (evaluated on the window rows,
                  258 D-10); the rows are then withheld.
    """

    tc: TimeControlBucket
    bullets: list[FacepalmBullet]
    low_coverage: bool = False


class FacepalmComparisonResponse(BaseModel):
    """Response for GET /api/library/facepalm-comparison (257 D-21: split from /flaw-comparison).

    tcs: one entry per time control with at least one game (analyzed or not) in the recent
         window (258 D-15), ordered bullet, blitz, rapid, classical; a time control without a
         window game is absent. A listed TC with no analyzed window game carries three
         zero-event rows. The analyzed-games gate is FlawComparisonResponse.analyzed_gate; the
         card sits behind that section's gate.
    """

    tcs: list[FacepalmComparisonTc]


class FlawComparisonTc(BaseModel):
    """One time control's you-vs-opponent flaw comparison, computed on the recent window.

    The window (258) is the newest RECENT_GAMES_PER_TC_CAP games of this TC within
    RECENCY_WINDOW_MONTHS (or within the selected period), taken from the games the sidebar
    filters leave.

    tc: the time control bucket these bullets were computed over.
    analyzed_n: analyzed games of this TC in the recent window (the gate basis).
    total_n: all games of this TC in the recent window, analyzed or not; the coverage
             denominator of the Flaw Stats basis line (analyzed_n <= total_n). 0 means the TC
             has no game in the window (the quiet TC; its bullets are zero-event placeholders).
    below_gate: True when analyzed_n < FLAW_COMPARISON_GATE; the bullets are still
                populated so tiles can show rates.
    sample_since: date of the oldest game in the window; None when total_n is 0.
    cap_reached: True when the window hit the games cap (the basis line then says "most recent").
    history_analyzed_n: analyzed games of this TC in the unwindowed filtered set; why a quiet
                        TC stays offered on the switch (258 D-15).
    bullets: always the 12 flaw-delta metrics in FLAW_DELTA_METRICS order.
    tempo_phase_cells: always 9 crossed tempo x phase cells, phase-major (opening,
                       middlegame, endgame_phase; low_clock, hasty, unrushed inside each).
                       Computed also below the gate, like bullets.
    """

    tc: TimeControlBucket
    analyzed_n: int
    total_n: int
    below_gate: bool
    sample_since: datetime.date | None
    cap_reached: bool
    history_analyzed_n: int
    bullets: list[FlawBullet]
    tempo_phase_cells: list[TempoPhaseCell]


class FlawComparisonResponse(BaseModel):
    """Response for GET /api/library/flaw-comparison.

    tcs: one entry per time control that the sidebar time-control filter allows and
         that has at least one analyzed game in the unwindowed filtered set, ordered
         bullet, blitz, rapid, classical. The numbers inside each entry are windowed (see
         FlawComparisonTc). Zero-analyzed TCs are omitted, so an empty list means no
         analyzed games at all. Below-gate TCs keep their bullets.
         No request parameter selects a TC: the switch is client-side.
    analyzed_gate: minimum analyzed games per TC (library_service.FLAW_COMPARISON_GATE),
        exposed so the frontend can render "X of N" without hardcoding the gate.
    total_n: all games (analyzed or not) under the current filters, summed over the TCs
        the sidebar filter allows; NOT windowed. Lets the frontend tell "nothing analyzed yet"
        (tcs=[] and total_n > 0, show the coverage line) apart from "no games in these filters".
    recency_filtered: True when from_date or to_date is set, so an explicit period replaced the
        default 36-month bound; names the bound in the basis line.
    window_months: the default window length (RECENCY_WINDOW_MONTHS), so the frontend does not
        mirror the constant.
    games_cap: the per-TC games cap of the window (RECENT_GAMES_PER_TC_CAP).
    """

    tcs: list[FlawComparisonTc]
    analyzed_gate: int
    total_n: int
    recency_filtered: bool
    window_months: int
    games_cap: int


# ---------------------------------------------------------------------------
# Tactic comparison schemas
# ---------------------------------------------------------------------------


class TacticBullet(BaseModel):
    """Per-family, per-side data for one tactic motif cell.

    Rates are mean tactic counts per 100 games: a 1-vs-0 single-game
    difference reads 100.0. The p-value is scale-invariant and unchanged by the scaling.
    Sign convention: positive delta = you have MORE of these tactics than the opponent
    (mirrors FlawBullet; for both Missed and Allowed that is the bad direction).
    """

    family: TacticFamily
    orientation: TacticSide  # missed (you did not play it) or allowed (you let the opponent)
    you_rate: float | None  # mean count per 100 games (player side); None = zero events
    opp_rate: float | None  # mean count per 100 games (opponent side); None = zero events
    delta: float | None  # you_rate - opp_rate per 100 games; None = both sides zero events
    # 99% CI on delta (per 100 games) and the two-sided p vs H0: delta == 0.
    # None for zero events; the CI below two games and p below CONFIDENCE_MIN_N (10)
    # games (score_confidence.compute_paired_difference_test n-gates).
    ci_low: float | None
    ci_high: float | None
    p_value: float | None
    you_events: int  # raw event count (player side)
    opp_events: int  # raw event count (opponent side)
    # Typical-range bounds from the tactic zone registry (per 100 games), via the zone TC
    # (blitz/bullet read rapid, silently): symmetric ±IQR/2 around 0.
    # 0.0 / 0.0 / False when the family-side has no viable band.
    zone_lo: float
    zone_hi: float
    has_zone: bool
    # True when the 99% CI on delta excludes 0. With a band, only a
    # significant cell outside the band gets a red/green verdict; without one
    # (has_zone False) the cell is judged on this flag alone. The backend owns
    # the test.
    significant: bool


class TacticComparisonTc(BaseModel):
    """One time control's tactic comparison.

    tc: the time control bucket these bullets were computed over.
    analyzed_n: tactic-ready games of this TC in the recent window (analyzed and tactic blobs
        done, 258 D-06): the games the bullets aggregate over.
    below_gate: True when analyzed_n < TACTIC_COMPARISON_GATE; the bullets are still
                populated so the UI can decide what to show.
    bullets: always 38 entries: every family in FAMILY_TO_MOTIF_INTS order, missed
             before allowed.
    """

    tc: TimeControlBucket
    analyzed_n: int
    below_gate: bool
    bullets: list[TacticBullet]


class TacticComparisonResponse(BaseModel):
    """Response for GET /api/library/tactic-comparison.

    tcs: one entry per time control that the sidebar time-control filter allows and
         that has at least one tactic-ready game in the recent window (258), ordered
         bullet, blitz, rapid, classical. A TC without one (a quiet TC, D-15) is absent:
         the TC switch reads the flaw list. An empty list means no tactic-ready window
         game at all. Below-gate TCs keep their bullets.
         No request parameter selects a TC: the switch is client-side.
    Each TC carries all 19 families x 2 sides in fixed FAMILY_TO_MOTIF_INTS order,
    missed before allowed. There is no ranking or top-N selection.
    analyzed_gate: minimum analyzed games per TC (library_service.TACTIC_COMPARISON_GATE),
        exposed so the frontend can render "X of N" without hardcoding the gate.
    """

    tcs: list[TacticComparisonTc]
    analyzed_gate: int


# ---------------------------------------------------------------------------
# Tactic Line Explorer schema
# ---------------------------------------------------------------------------


class TacticLinesResponse(BaseModel):
    """PV walk data for the TacticLineExplorer.

    Both orientations' SAN move lists, raw 0-based depths, motif strings, and
    the decision-position FEN for chess.js board initialization.

    missed_moves: SAN from the decision position (flaw_ply PV). None when
                  game_positions[ply].pv is NULL or unparseable.
    allowed_moves: SAN starting with the flaw move itself (prepended, index 0)
                   then the opponent's refutation PV from game_positions[ply+1].pv.
                   None when game_positions[ply+1].pv is NULL.
    position_fen: full FEN (piece placement + side-to-move from ply parity) for
                  chess.js root board initialization.
    missed_tactic_ply_index: same as missed_depth (no prepend); the SAN ladder
                  uses this to highlight the tactic punchline move.
    allowed_tactic_ply_index: allowed_depth + 1 — allowed_moves prepends the flaw
                  move at index 0, so the refutation punchline lands one index
                  deeper (at flaw_ply+1). The SAN ladder highlights that move.

    Never exposes internal Zobrist hashes (CLAUDE.md V5).
    """

    # Missed line: SAN from the decision position (flaw_ply PV).
    missed_moves: list[str] | None = None
    missed_depth: int | None = None  # raw 0-based detector-loop index (DB value)
    missed_tactic_ply_index: int | None = None  # same as missed_depth; for SAN ladder highlight
    missed_motif: str | None = None  # TacticMotif name string or None
    # Engine eval of the missed-line root (decision position), white-POV. eval_cp is
    # post-move, so the decision position's eval lives on game_positions[ply-1].
    missed_eval_cp: int | None = None
    missed_eval_mate: int | None = None

    # Allowed line: SAN starting with the flaw move (prepended) then opponent PV.
    allowed_moves: list[str] | None = None
    allowed_depth: int | None = None  # raw 0-based detector-loop index (DB value)
    allowed_tactic_ply_index: int | None = None  # allowed_depth + 1 (flaw prepended)
    allowed_motif: str | None = None  # TacticMotif name string or None
    # Engine eval of the allowed-line root (position after the flaw move), white-POV.
    # That post-flaw position's eval is the post-move eval of the flaw move itself,
    # stored on game_positions[ply].
    allowed_eval_cp: int | None = None
    allowed_eval_mate: int | None = None

    # Decision-position metadata
    position_fen: str  # full FEN (with side-to-move) from game_flaws.fen + ply parity
    flaw_move_san: str | None = None  # move played (game_positions[n].move_san)
    best_move_uci: str | None = None  # engine best move (game_positions[n].best_move)
    flaw_ply: int  # real game ply of the flaw (for move-number labeling in SAN ladder)
    flaw_severity: FlawSeverity  # "mistake" | "blunder" — drives the SAN-ladder flaw-move glyph
