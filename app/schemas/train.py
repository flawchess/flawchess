"""Pydantic v2 schemas for the Train API.

`TrainPuzzle` is the pre-attempt payload and carries the server's answer key
(`key_move_uci`), the puzzle type and, for a sharp SR item only, the runner-up;
see its class docstring for the exact-equality contract and the display rule.
The vetted-move material ("also fine" moves, the graded-ES pair) lives on
`SolveResponse`, produced only once the attempt is already recorded, and
never on `TrainPuzzle`.

`TrainPuzzle` also carries `server_graded_moves`, the tier-only set of moves
whose grade the server owns, so a played move the server grades itself is
POSTed without the phone's engine wait. It is read only after the move and never
displayed before the attempt; it exposes nothing beyond the key already sent,
whose server-certified good band the owner accepted. This is a different,
tier-only wire type from `VettedMove`, which still never goes on `TrainPuzzle`.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Final, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
    model_validator,
)

from app.schemas.normalization import TimeControlBucket
from app.services.facepalm_score import FacepalmType
from app.services.tactic_detector import TacticMotif
from app.services.train_scheduler import (
    ALL_MODES_OFF_MESSAGE,
    BLUNDER_CHECK_PER_SESSION_MAX,
    PUZZLES_PER_SESSION_MAX,
    REMINDER_HOUR_MAX,
    REMINDER_HOUR_MIN,
    SPARRING_GAMES_PER_DAY_MAX,
    THREAT_CHECK_PER_SESSION_MAX,
    THREAT_CHECK_PER_SESSION_STEP,
    BlunderCheckLevel,
)


# Wire value of `DrillSource` (the stored SMALLINT): the single alias behind `SolvedResult`,
# `SolveResponse` and `PuzzleRevealResponse`. "foreign_blunder" is another non-guest user's blunder
# that fills a short session (Phase 263); "sharp_filler" is the retired lichess filler, kept only
# for the solved history rows.
DrillSourceWire = Literal["sr_item", "red_herring", "sharp_filler", "foreign_blunder"]

TimeControlBucketWire = Literal["bullet", "blitz", "rapid", "classical"]


class GameInfo(BaseModel):
    """Neutral facts about a stranger's game (D-09): no usernames, emails or user ids.

    Shared by the foreign footers of blunder check and Threat Check and the Train reveal of a
    foreign blunder.
    """

    time_control_str: str | None
    time_control_bucket: TimeControlBucketWire | None
    played_at: datetime | None
    mover_rating: int | None


# What a blunder allowed or missed, in words (Phase 261 D-09): the type part of the avatar's
# "Game move:" line on both drills (Phase 264 D-01).
BlunderTypeLineWire = Literal["allowed_material", "allowed_mate", "missed_material", "missed_mate"]


class TacticSlot(BaseModel):
    """One visible tactic tag of a flaw: the motif name and its stored 0-based depth.

    Only sent for a slot that passed the server's display gate (confidence floor, decided-lost
    suppression), the same gate as the analysis move strip (Phase 264 D-02).
    """

    motif: TacticMotif
    depth: int | None


class GameMoveFlaw(BaseModel):
    """The game move of a personalized puzzle as a flaw (Phase 264 D-07).

    `facepalm_score` (raw 0..1, the library's live score) and `facepalm_type` make the line's
    "??" / "???" badge open the facepalm popover, as in the analysis move strip; the client
    derives "???" from the score (264 D-23). Both None for a mistake or an unscored blunder.
    `type_line` and the tactic slots feed the rest of the line. Motif, depth, type line and
    score identify nobody, so a foreign puzzle carries the block too.
    """

    facepalm_score: float | None
    facepalm_type: FacepalmType | None
    type_line: BlunderTypeLineWire | None
    allowed_tactic: TacticSlot | None
    missed_tactic: TacticSlot | None


class ServerGradedMove(BaseModel):
    """One move whose grade the server owns.

    The wire twin of `app.services.train_pool.ServerGradedMove` (same name,
    different module, like `VettedMove`; mapped field-by-field at the router). Only the UCI and its tier cross the wire: the expected
    scores stay server-side. The tier is what the client asserts on the instant
    POST when the move has left the live set by solve time.
    """

    uci: str
    tier: Literal["good", "inaccuracy", "wrong"]


class TrainPuzzle(BaseModel):
    """One pre-attempt puzzle.

    The pre-attempt payload carries the server's answer key (`key_move_uci`),
    the puzzle type and, for a sharp SR item only, the runner-up
    (`runner_up_uci`). Why: the phone grades the played move against the key
    with its own engine on both sides, and the puzzle type lets the sharp
    disagreement re-check run before the POST. Cheating is ruled out as a
    concern (anyone can run Stockfish in another tab, and off-key
    `move_quality` is client-asserted anyway). The guess UI must still never
    DISPLAY the type or the key before the attempt. A null key means no usable
    key: the client falls back to root-search grading.
    `best_move`, `pv` and `source` remain forbidden here.

    `server_graded_moves` is the set of (uci, tier) the server grades itself (soft best + second-best, a sharp
    runner-up, a herring's good-band ladder), legal in `fen` and empty for a
    puzzle with no usable key. The client reads it only after the move, to POST
    without the ~1.5 s phone wait; it is never displayed before the attempt and
    exposes nothing beyond the key already sent. Only uci and tier are sent;
    the expected scores stay server-side.

    `last_move_uci` describes the position's ARRIVAL: the
    half-move immediately before `ply`, i.e. the opponent's (or the user's
    own) prior move — so the solve screen can animate/highlight it. It does
    not reveal what to play next.

    `game_id` is `int | None`: a red herring's
    source-game link is nullable provenance — `None` here means either the
    herring's source game has been deleted (the puzzle is still fully
    servable off its `herring_pool` row) or the pool row was never
    linked to a game in the first place. It is also `None` for a foreign
    blunder on purpose (D-10, D-21): the game is a stranger's and the client
    never opens it, so neither a current nor a stale client can deep-link it.
    Never used as an identity key client-side; a puzzle's identity within a
    session is `position`.
    """

    position: int
    game_id: int | None
    ply: int
    fen: str
    side_to_move: Literal["white", "black"]
    last_move_uci: str | None
    # The server's key move; None = no usable key.
    key_move_uci: str | None = None
    # Wire puzzle type.
    puzzle_type: Literal["sharp", "soft", "herring"] | None = None
    # The blob's second-best move, sharp SR items only.
    runner_up_uci: str | None = None
    # Read only after the move, never displayed pre-attempt.
    server_graded_moves: list[ServerGradedMove] = Field(default_factory=list)


class SolvedResult(BaseModel):
    """One recorded solve's outcome, part of `TrainSessionResponse.solved_results`.

    One entry per `drill_solves` row with `solved_at IS NOT NULL`, in
    `position` order. The client aggregates these with its own points formula
    (`frontend/src/lib/trainScore.ts`, `scorePuzzle` + `aggregateSessionScore`);
    that file is the single source of truth for per-session display. This
    response deliberately carries NO precomputed score integer. The three
    scoring constants have a deliberate server port for the weekly leaderboard
    aggregate only (`app.services.train_score`), pinned to trainScore.ts by
    `tests/services/test_train_score_parity.py`.

    Not an answer-key leak: `correct_guess`, `move_quality`, and
    `source`/`item_status`/`due_date` were ALL already
    returned by `SolveResponse` for each of these same positions at the
    moment they were attempted — this endpoint just re-serves outcomes the
    client already saw once, from the server instead of a device-local
    cache. The `PuzzleRevealResponse` 409 gate (in-game move and reveal
    payload) still protects UNSOLVED positions. Entries here carry no
    `position`, `game_id`, `ply`, or best-move field, so they reveal nothing
    about puzzles still to be attempted in the session.

    `due_date`: this is the item's CURRENT value, not a frozen
    at-solve-time snapshot — identical within one session, and arguably more
    truthful for a "when does it come back" statement across a re-composed
    one (e.g. after a later solve in the same session re-advanced the ladder).
    `item_status`/`due_date` are `None` for `source in ("red_herring",
    "sharp_filler", "foreign_blunder")`, which carry no SR bookkeeping (mirrors `SolveResponse`'s
    own nullability).
    """

    correct_guess: bool
    move_quality: Literal["good", "inaccuracy", "wrong"]
    source: DrillSourceWire
    item_status: Literal["active", "mastered", "parked"] | None
    due_date: date | None


class TrainSessionResponse(BaseModel):
    """Response for POST /train/sessions — a composed or resumed session.

    `session_id` is nullable: per the repository's explicit "write NO
    drill_sessions row when nothing qualifies" contract, a request that finds
    no eligible puzzle returns `session_id=None`, `puzzle_count=0`,
    `puzzles=[]` rather than a persisted empty session.

    `requested_count` is the settings value of N (`puzzles_per_session`);
    `blob_pending_count` is the number of the user's own qualifying blunders
    still waiting on opportunistic tier-4 analysis to populate their answer
    key. A caller seeing `puzzle_count < requested_count` MUST read
    `blob_pending_count` to tell "still analyzing" (non-zero) apart from
    "genuinely caught up" (zero) — removing either field re-hides the
    "still analyzing" signal this schema exists to surface.

    `solved_results` is one `SolvedResult` per recorded solve in
    `position` order — see that schema's docstring. Empty for a freshly
    composed session and for the no-eligible-material (`session_id is None`)
    case. This is what makes "Scored today" correct on a device that never
    saw the original solve responses (the reproduced prod bug: a
    localStorage-only tally read "0 of 18" on a second device).

    `own_puzzle_count` is derived by the server per response and never persisted: the number
    of the session's own-game puzzles (SR items, every position, solved or not). 0 means the
    session holds no puzzle from the user's own games (its puzzles are similarly rated players'
    blunders and herrings). The client reads it only as `=== 0` (Phase 263 D-12, D-13).
    """

    session_id: int | None
    session_date: date
    expires_on: date
    puzzle_count: int
    requested_count: int
    solved_count: int
    blob_pending_count: int
    puzzles: list[TrainPuzzle]
    solved_results: list[SolvedResult]
    own_puzzle_count: int


class CurrentSessionResponse(BaseModel):
    """Response for GET /train/sessions/current — the Today landing's read (Phase 269).

    `session` is today's open session or the completed session still inside its window, the
    same shape `POST /train/sessions` returns; null when there is none yet (the landing then
    shows Start with the count from `/train/progress`). The read never composes.

    `today` is the user's local calendar day, the `session_date` a Start would compose under.
    The landing's daily host persona is keyed on it, so it rotates before a session exists.
    """

    today: date
    session: TrainSessionResponse | None


# Per-puzzle telemetry boundary. Mirrored by the frontend in
# frontend/src/lib/trainTelemetry.ts (plain integer literals, regex-parity-tested).
# Schema version stamped as `v` on the SOLVE patch (a `Literal[1]` cannot reference it).
TELEMETRY_SCHEMA_VERSION: Final = 1
# The REVIEW patch's own schema version, mirrored in
# frontend/src/lib/trainTelemetry.ts. Separate from the solve constant on
# purpose: bumping TELEMETRY_SCHEMA_VERSION would make every solve
# POST send `v: 2`, which SolveTelemetry rejects (and SolveRequest then silently drops).
REVIEW_TELEMETRY_SCHEMA_VERSION: Final = 2
# A forgotten tab must not record a 9-hour think; a data-quality cap, not a security bound.
TELEMETRY_DURATION_CAP_MS: Final = 30 * 60 * 1000
# Cap on prev/next/token steps through a reveal line.
TELEMETRY_LINE_STEPS_CAP: Final = 50
# Cap on free-play moves played on the reveal board.
TELEMETRY_EXPLORE_MOVES_CAP: Final = 50
# Cap on card counts (the reveal shows at most 4 cards today).
TELEMETRY_CARDS_CAP: Final = 10

# Disagreement re-check boundary. Schema version
# stamped on the stored record (a `Literal[1]` cannot reference it).
RECHECK_SCHEMA_VERSION: Final = 1
# A data-quality bound on Stockfish's reported depth, which can run into the
# hundreds once a mate is found; clamped, not rejected.
RECHECK_DEPTH_CAP: Final = 255
# Schema version stamped as `v` on the stored phone
# grade record (a `Literal[1]` cannot reference it); mirrored in
# frontend/src/lib/trainPhoneGrade.ts.
PHONE_GRADE_SCHEMA_VERSION: Final = 1


def _clamp_to(cap: int) -> Callable[[object], object]:
    """Build a BeforeValidator that rounds and clamps a number into [0, cap].

    Clamps instead of rejecting (precedent `_clip` in app/schemas/users.py): a
    client clock delta can be fractional or marginally out of range, and a 422
    would throw away the whole record. A bool is returned unchanged (bool is an
    int subclass, strict int must still reject it), as is anything non-numeric
    (or a non-finite float) so strict validation rejects it.
    """

    def _clamp(value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        if isinstance(value, float) and not math.isfinite(value):
            return value
        return max(0, min(cap, round(value)))

    return _clamp


TelemetryDurationMs = Annotated[
    int,
    BeforeValidator(_clamp_to(TELEMETRY_DURATION_CAP_MS)),
    Field(ge=0, le=TELEMETRY_DURATION_CAP_MS, strict=True),
]
TelemetryCardCount = Annotated[
    int,
    BeforeValidator(_clamp_to(TELEMETRY_CARDS_CAP)),
    Field(ge=0, le=TELEMETRY_CARDS_CAP, strict=True),
]
TelemetryLineSteps = Annotated[
    int,
    BeforeValidator(_clamp_to(TELEMETRY_LINE_STEPS_CAP)),
    Field(ge=0, le=TELEMETRY_LINE_STEPS_CAP, strict=True),
]
TelemetryExploreMoves = Annotated[
    int,
    BeforeValidator(_clamp_to(TELEMETRY_EXPLORE_MOVES_CAP)),
    Field(ge=0, le=TELEMETRY_EXPLORE_MOVES_CAP, strict=True),
]


class SolveTelemetry(BaseModel):
    """Client-measured think-time telemetry riding on the solve POST.

    Validated at the boundary (`extra="forbid"`, typed and capped fields,
    a `v` schema-version key), so nothing unvalidated reaches the JSONB column.
    `guess_ms` is board shown -> guess pressed, `move_ms` is guess pressed
    -> move played, both measured client-side (the server cannot measure this,
    puzzles are pre-materialized at composition). Only visible time is
    counted; the hidden span is stored as `think_hidden_ms` here and as
    `review_hidden_ms` on the review patch. The two are distinct keys on purpose:
    the per-key last-write-wins merge would otherwise let the review flush
    overwrite the think value. `client` is a closed Literal. `resumed` marks a
    timer that restarted after a reload or remount. Never an input to grading,
    scoring, the SR ladder or the leaderboard.
    """

    model_config = ConfigDict(extra="forbid")

    # Must equal TELEMETRY_SCHEMA_VERSION (a Literal cannot reference the constant).
    v: Literal[1]
    client: Literal["mobile", "desktop"] | None = None
    guess_ms: TelemetryDurationMs | None = None
    move_ms: TelemetryDurationMs | None = None
    think_hidden_ms: TelemetryDurationMs | None = None
    resumed: StrictBool | None = None


RecheckExpectedScore = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False, strict=True)]
RecheckDepth = Annotated[
    int,
    BeforeValidator(_clamp_to(RECHECK_DEPTH_CAP)),
    Field(ge=0, le=RECHECK_DEPTH_CAP, strict=True),
]


class SolveRecheck(BaseModel):
    """The phone's disagreement re-check record riding on the solve POST.

    When the phone's own search disagrees with the server key
    it re-searches at a longer budget. `key_es` / `played_es` are the mover-POV
    expected scores of the key and the played move from the phone's first
    after-move searches (the 1.5 s pair); `key_es_recheck` / `played_es_recheck`
    are the same two from the longer (3 s) searches. Depths are the Stockfish
    depths those searches reached. `outcome` is "confirmed" when the longer
    search rates the played move good and "resolved" otherwise.

    Two triggers produce this record: a sharp puzzle's off-key move the 1.5 s
    pair rated good, and any keyed puzzle's off-key move the 1.5 s
    pair rated inaccuracy (rescuing short-search under-reads).
    The 1.5 s pair (`key_es - played_es`) tells the two apart.

    Validated at the boundary and stored as the `drill_solves.recheck` record.
    Whether the disagreement earns credit is decided server-side in
    `train_repository._resolve_grade`, never by this model.
    """

    model_config = ConfigDict(extra="forbid")

    # Must equal RECHECK_SCHEMA_VERSION (a Literal cannot reference the constant).
    v: Literal[1]
    outcome: Literal["confirmed", "resolved"]
    key_es: RecheckExpectedScore
    played_es: RecheckExpectedScore
    key_es_recheck: RecheckExpectedScore
    played_es_recheck: RecheckExpectedScore
    key_depth: RecheckDepth
    played_depth: RecheckDepth
    key_depth_recheck: RecheckDepth
    played_depth_recheck: RecheckDepth


class PhoneGrade(BaseModel):
    """The phone's own grading reading for one keyed solve.

    The phone's grading reading at the standard 1.5 s budget, never the 3 s
    re-check reading (that stays in `SolveRecheck`). `key_es` / `played_es` are the
    mover-POV expected scores of the phone's after-key and after-played searches and
    `key_depth` / `played_depth` the Stockfish depths they reached. `tier` is the
    phone's own grade of the played move.

    A played == key solve carries equal pairs and tier good, so accuracy
    queries filter `played_move != key`. The legacy no-key path sends no
    record. There is no device or engine hint (depth already measures a slow
    device), so `extra="forbid"` rejects any extra field and drops the whole record.

    Validated at the boundary and stored as the `drill_solves.phone_grade` record.
    Audit data only, never an input to `_resolve_grade`; `move_quality` stays
    the effective tier.
    """

    model_config = ConfigDict(extra="forbid")

    # Must equal PHONE_GRADE_SCHEMA_VERSION (a Literal cannot reference the constant).
    v: Literal[1]
    tier: Literal["good", "inaccuracy", "wrong"]
    key_es: RecheckExpectedScore
    played_es: RecheckExpectedScore
    key_depth: RecheckDepth
    played_depth: RecheckDepth


class ReviewTelemetry(BaseModel):
    """Client-measured reveal telemetry flushed once per puzzle.

    Accumulated in the reveal and flushed via the review route on Next and
    on page unload; no per-click events. `exit` is required: the abandon
    analysis derives "puzzle N was shown" from puzzle N-1's `exit == "next"`.
    `exit` is a closed enum with no third value: "next" means the user pressed
    Next on the reveal, "pagehide" means the user left the reveal WITHOUT pressing
    Next (page hidden or unloaded, in-app route change or screen unmount, leaving
    via Analyze). A reveal can be flushed with "pagehide" several times and then
    with "next" (the user came back), so every counter is a cumulative TOTAL,
    never a delta: each later flush overwrites per key via the jsonb merge.
    The closed counter set (no flip counter, no Solution-return counter),
    plus `review_board_moves`.
    `review_hidden_ms` is the hidden-tab span of the review (the solve
    patch carries `think_hidden_ms`, distinct keys so the merge cannot collide).

    Schema v2: line chips replace the cards, so v2 carries
    `review_chips_selected` (distinct line chips selected beyond the default You
    chip, by tap or by a line-matching move from the puzzle position),
    `review_chips_total` (chips shown, the largest number seen on this reveal) and
    `review_strip_expanded` (the phone verdict strip was opened at least once;
    PHONE ONLY, absent on desktop where no strip exists, so a desktop row must not
    be read as "ignored"). `review_cards_opened` / `review_cards_total` are v1-only.
    v1 stays valid forever (old bundles and open tabs keep posting it). A body
    mixing the two key sets is a plain 422 (see `_keys_match_version`), so the
    stored JSONB has exactly two shapes. Under v2 `review_explored` means "forked
    at least one sideline", while `review_explore_moves` stays every user-played
    move (board moves plus Stockfish-row clicks) and `review_board_moves` its
    hand-played subset (v1 meaning); a hand-played move that matches a known line
    counts as a board move, not a fork. `review_line_steps` counts steps through
    the move tree (prev/next, list taps, arrow keys). The stored row's top-level
    `v` is written by BOTH patches and the jsonb merge is last write wins, so it
    reflects the LAST patch merged (a v2 review flush leaves `v: 2` on a row whose
    solve keys are v1-shaped); analysis branches on `v` for the review keys only.

    No wrap validator here (unlike `SolveRequest.telemetry`): the body IS the
    telemetry, so a bad body is a normal 422.
    """

    model_config = ConfigDict(extra="forbid")

    # A member of {TELEMETRY_SCHEMA_VERSION, REVIEW_TELEMETRY_SCHEMA_VERSION} (a
    # Literal cannot reference the constants). v1 = legacy cards, v2 = chips.
    v: Literal[1, 2]
    # "next" = pressed Next on the reveal; "pagehide" = left the reveal WITHOUT
    # pressing Next (page hidden/unloaded, route change or unmount, Analyze).
    exit: Literal["next", "pagehide"]
    review_ms: TelemetryDurationMs | None = None
    review_hidden_ms: TelemetryDurationMs | None = None
    # Distinct cards inspected at least once, and the number shown.
    review_cards_opened: TelemetryCardCount | None = None
    review_cards_total: TelemetryCardCount | None = None
    # v2 only: distinct chips selected beyond the default You chip,
    # chips shown, and whether the phone verdict strip was opened (phone only).
    review_chips_selected: TelemetryCardCount | None = None
    review_chips_total: TelemetryCardCount | None = None
    review_strip_expanded: StrictBool | None = None
    review_line_steps: TelemetryLineSteps | None = None
    review_explored: StrictBool | None = None
    # Every user-played free-play move: board moves plus Stockfish engine-line clicks.
    review_explore_moves: TelemetryExploreMoves | None = None
    # Only the moves played on the board by hand (drag or tap),
    # a subset of review_explore_moves. Absent on rows from older clients.
    review_board_moves: TelemetryExploreMoves | None = None
    review_analyze_opened: StrictBool | None = None
    # The first-reveal walkthrough was active on this reveal.
    review_walkthrough: StrictBool | None = None

    @model_validator(mode="after")
    def _keys_match_version(self) -> ReviewTelemetry:
        """Keep the stored JSONB to two clean shapes.

        v1 must not carry the v2 chip/strip keys and v2 must not carry the v1 card
        keys. A plain ValueError (no variables, no Sentry): a mixed body is expected
        client drift and becomes a normal 422.
        """
        v2_keys = (self.review_chips_selected, self.review_chips_total, self.review_strip_expanded)
        v1_keys = (self.review_cards_opened, self.review_cards_total)
        if self.v == 1 and any(key is not None for key in v2_keys):
            raise ValueError("v2 review telemetry keys are not valid on a v1 body")
        if self.v == 2 and any(key is not None for key in v1_keys):
            raise ValueError("v1 review telemetry keys are not valid on a v2 body")
        return self


class ReviewRequest(ReviewTelemetry):
    """Body for the review route.

    The review telemetry plus, for a server-graded move, the phone's late 1.5 s
    reading that finished after the instant solve POST. `phone_grade` is written to
    its own `drill_solves.phone_grade` column, never merged into telemetry and never
    a grading input. A malformed record is dropped
    to None so it never costs the flush its telemetry (like `SolveRequest`).
    `extra="forbid"` is inherited, so unknown top-level keys still 422.
    """

    phone_grade: PhoneGrade | None = None

    @field_validator("phone_grade", mode="wrap")
    @classmethod
    def _drop_invalid_phone_grade(
        cls, value: object, handler: ValidatorFunctionWrapHandler
    ) -> PhoneGrade | None:
        """Drop a malformed phone grade to None instead of 422-ing the flush.

        No logging and no Sentry capture: a malformed object comes from a stale or
        tampered client and is an expected condition, not a bug.
        """
        try:
            return handler(value)
        except ValidationError:
            return None


class SolveRequest(BaseModel):
    """Body for POST /train/sessions/{session_id}/solve.

    The client asserts `move_quality`, a three-way tier that is authoritative
    for every OFF-key move. For a `played_move` matching the server-certified
    key (the soft blob's `su`, or a qualifying herring ladder entry) or a played
    sharp runner-up, the server grades the move from its own stored evals and
    discards the client's value: the client can never assert a verdict it does
    not own. `correct_guess` and `puzzle_type` are always computed server-side
    from the live `game_flaws` blob, so the sharp/soft ground truth is never
    handed to the client before the attempt; a confirmed, sanity-checked phone
    disagreement (`recheck`) can earn the guess point. The server derives the
    spaced-repetition ladder's pass/fail boolean from `move_quality`
    (`!= "wrong"`) — see `app.repositories.train_repository.record_solve`.

    `telemetry`, `recheck` and `phone_grade` are optional and dropped to None
    when malformed, so they never cost the solve (only that record is lost).
    `telemetry` and `phone_grade` are never grading inputs. `recheck` is the
    disagreement re-check record, separate from telemetry because it feeds
    grading: the server accepts a confirmed disagreement only after its own
    sanity checks. `phone_grade` is the audit record of the phone's own 1.5 s
    grading reading, sent for phone-graded moves and for played == key. Unknown
    keys are ignored so a stale bundle still solves.
    """

    position: int
    guess: Literal["critical", "several"]
    # UCI move string: 4 chars normal (e.g. "e2e4"), 5 chars promotion (e.g. "e7e8q").
    played_move: str = Field(min_length=4, max_length=5)
    move_quality: Literal["good", "inaccuracy", "wrong"]
    telemetry: SolveTelemetry | None = None
    recheck: SolveRecheck | None = None
    phone_grade: PhoneGrade | None = None

    @field_validator("telemetry", mode="wrap")
    @classmethod
    def _drop_invalid_telemetry(
        cls, value: object, handler: ValidatorFunctionWrapHandler
    ) -> SolveTelemetry | None:
        """Drop malformed telemetry to None instead of 422-ing the solve.

        No logging and no Sentry capture: a malformed object comes from a stale
        or tampered client and is an expected condition, not a bug.
        """
        try:
            return handler(value)
        except ValidationError:
            return None

    @field_validator("recheck", mode="wrap")
    @classmethod
    def _drop_invalid_recheck(
        cls, value: object, handler: ValidatorFunctionWrapHandler
    ) -> SolveRecheck | None:
        """Drop a malformed re-check to None instead of 422-ing the solve.

        Same contract as `_drop_invalid_telemetry`: no logging, no Sentry, a
        malformed object comes from a stale or tampered client.
        """
        try:
            return handler(value)
        except ValidationError:
            return None

    @field_validator("phone_grade", mode="wrap")
    @classmethod
    def _drop_invalid_phone_grade(
        cls, value: object, handler: ValidatorFunctionWrapHandler
    ) -> PhoneGrade | None:
        """Drop a malformed phone grade to None instead of 422-ing the solve.

        Same contract as `_drop_invalid_recheck`: no logging, no Sentry, a
        malformed object comes from a stale or tampered client.
        """
        try:
            return handler(value)
        except ValidationError:
            return None


class VettedMove(BaseModel):
    """One server-certified "also fine" alternative move.

    The wire twin of `app.services.train_pool.VettedMove` (same name,
    different module — mapped field-by-field at the router). Deliberately
    thin: only the UCI and its pre-classified quality tier cross the wire;
    the underlying expected scores stay server-side (the graded-ES pair on
    `SolveResponse` covers the one move that needs numbers client-side).

    POST-ATTEMPT-ONLY material: this model appears exclusively on
    `SolveResponse`, which is produced solely by `record_solve` after the
    attempt row is resolved. Never add it to `TrainPuzzle` or
    `SolveRequest`. (`TrainPuzzle.server_graded_moves` is a
    different, tier-only wire type, `ServerGradedMove`; this `VettedMove` itself
    still never goes on `TrainPuzzle`.)

    Quality "best" marks the deep best move
    itself, served first on a soft puzzle alongside the certified
    second-best (`game_positions.best_move` supplies the UCI; su-only when
    unavailable) so the "several fine moves" copy is always backed by a
    displayable alternative after the client filters its own best/played
    arrows out of the row.
    """

    uci: str
    quality: Literal["best", "good", "inaccuracy"]


class SolveResponse(BaseModel):
    """Response for POST /train/sessions/{session_id}/solve.

    `item_status`/`streak`/`due_date` are None for red-herring, foreign-blunder and
    legacy-filler puzzles, which carry no SR bookkeeping. `correct_guess` is always the
    server-computed verdict, never an echo of the client's own guess.

    `correct_move` is the
    spaced-repetition ladder's pass/fail verdict, which is also what the
    reveal's check/cross mark reads. `move_quality` is the three-way
    scoring tier the client's points formula consumes; it is NOT a synonym
    for `correct_move` (an "inaccuracy" tier still means `correct_move=True`).

    `source` mirrors `puzzle_type`'s
    shape and lands synchronously with this response — the client's
    your-game predicates read `verdict.source`, never the separate,
    asynchronously-fetched `PuzzleRevealResponse.source`, to avoid a
    post-solve window where a real SR puzzle misrenders as suppressed.

    `vetted_moves` is the
    server's certified "also fine" set for this puzzle — the deep best plus
    the blob's `su` for a soft puzzle (best-first; su-only when
    `game_positions.best_move` is unavailable), the good-band ladder entries
    for a herring, always empty for sharp — and is what the
    reveal's legend row + green arrows render (never the client engine's own
    alternatives). `graded_es_before`
    / `graded_es_after` are non-null EXACTLY when this call claimed the row
    AND the played move matched a vetted entry (the server override): they
    carry the same mover-POV expected scores the overridden `move_quality`
    was computed from, so the client can re-classify the board badge from
    the SAME numbers the score came from — display and recorded verdict can
    never diverge for a key move.

    `graded_es_*` also cover a played sharp runner-up, which the server grades
    from its own blob: the two ES values
    are that move's before/after pair (`vetted_moves` stays empty, the runner-up
    is never shown as also fine). `disagreement` is true when the
    server accepted a confirmed phone disagreement for this solve, i.e. the
    played move was credited as good and either guess earns the point.
    """

    correct_guess: bool
    correct_move: bool
    move_quality: Literal["good", "inaccuracy", "wrong"]
    puzzle_type: Literal["sharp", "soft", "herring"]
    source: DrillSourceWire
    item_status: Literal["active", "mastered", "parked"] | None
    streak: int | None
    due_date: date | None
    session_complete: bool
    vetted_moves: list[VettedMove]
    graded_es_before: float | None
    graded_es_after: float | None
    # The server accepted a confirmed phone disagreement for this solve.
    disagreement: bool


class PuzzleRevealResponse(BaseModel):
    """Response for GET /train/sessions/{session_id}/puzzles/{position}/reveal.

    Reachable ONLY after the attempt is recorded (409 otherwise):
    the puzzle type and the in-game move are unreachable before `solved_at`
    is set.

    This response is DELIBERATELY thin. The answer key
    it carries is the puzzle type, the in-game move (SAN + UCI), and a
    tactic-lines pointer — no `best_move`, `best_move_san`, or `pv` field.
    The best move, the best line, and every eval shown in the reveal panel
    are computed CLIENT-SIDE by the grading engine (`useTrainGradingEngine.ts`),
    never derived or stored here — a server-stored Stockfish eval and the
    client's own WASM search are not guaranteed to agree bit-for-bit
    (project_eval_nondeterminism), so this endpoint must never be a second,
    contradicting source of truth for a number the reveal panel displays.

    The SERVER picks every
    move the reveal shows (the pre-attempt key names the solution arrow and
    card; the soft `su` and herring ladder moves stay on
    `SolveResponse.vetted_moves`), while the phone still supplies every
    NUMBER (every eval shown is computed client-side), so this response still
    carries no best move, PV or eval.

    `played_in_game_move_uci` is the UCI counterpart of
    `played_in_game_san`, behind the identical 409 gate — the client uses it
    to dispatch its own reveal-time engine search.

    `has_tactic_lines` is a POINTER, not a payload: when True, the client
    calls the existing `GET /api/library/flaws/{game_id}/{ply}/tactic-lines`
    endpoint for the steppable PV line. Train adds no second PV-fetching
    surface.

    `game_id` is `int | None`: `None` means the
    puzzle's source game has since been deleted. The client hides the Analyze
    deep-link in that case rather than disabling it — nothing else on
    the reveal panel references the game either way. It is also `None` for a
    foreign blunder on purpose (D-21): the game is a stranger's and is never
    opened; `game_info` carries the neutral facts instead.
    """

    game_id: int | None
    ply: int
    fen: str
    played_in_game_san: str | None
    played_in_game_move_uci: str | None
    puzzle_type: Literal["sharp", "soft", "herring"]
    source: DrillSourceWire
    has_tactic_lines: bool
    # The game move as a flaw (Phase 264): the facepalm score and type for the badge, plus the
    # type line and the visible tactic tags for the avatar's game-move line. None for a herring.
    flaw: GameMoveFlaw | None = None
    # Neutral facts of a stranger's game, foreign puzzles only (D-21): time control, date, the
    # mover's rating; no usernames, emails or user ids. None for every other source.
    game_info: GameInfo | None = None


#: The path parameter for
#: POST /train/onboarding/{step}. FastAPI 422s any value outside this set
#: before the handler body runs — no hand-rolled validation, and the
#: repository maps each member through a fixed lookup (never a string
#: interpolated into SQL, never `getattr` on a request-supplied name).
#: `intro` and `sr_explained` stamp their own timestamp
#: (first-write-wins); each `reveal_tour_N` advances `reveal_tour_stage` to N,
#: forward-only. The old walkthrough step name is gone on purpose
#: (hard cut): a stale PWA bundle POSTing it gets a 422 until it reloads.
OnboardingStep = Literal["intro", "sr_explained", "reveal_tour_1", "reveal_tour_2", "reveal_tour_3"]


class TrainSettingsResponse(BaseModel):
    """Response for GET/PUT /train/settings.

    `reminder_enabled`/`reminder_hour` are the
    user-owned reminder configuration, round-tripped through this same
    settings surface.
    `reminder_last_sent_on` is deliberately absent — it is the reminder job's
    own watermark, never readable or writable by a client.
    `reminder_intent_at` is the
    OPPOSITE of `reminder_last_sent_on`: it IS client-writable (stamped when
    the user taps the iOS install affordance), so it appears here.

    `intro_seen_at`/`sr_explained_at`
    are the bot-onboarding "explanation seen" watermarks, and
    `reveal_tour_stage` is the number of completed
    reveal-tour parts (0..3). Like `reminder_last_sent_on`, each is a
    server-owned fact — but unlike it, all ARE readable here (so the client can
    branch on them without a second fetch) while remaining absent from
    `TrainSettingsUpdate`: they are written ONLY by the dedicated
    `POST /train/onboarding/{step}` endpoint on stepper completion, never by
    a settings PUT. The timestamps read back NULL for "never seen".

    `has_mobile_subscription` is a derived, read-only
    fact: whether ANY of the account's push subscriptions came from a mobile
    browser (`push_repository.MOBILE_USER_AGENT_PATTERN`). The desktop score
    screen uses it to replace the phone QR handoff with a "reminders on your
    phone" line — a per-device subscription probe can never answer that.
    """

    timezone: str
    weekday_mask: int
    puzzles_per_session: int
    # Phase 251: the second mode's size (0 = off) and the stored level a user without rated
    # games composes at (None until chosen).
    blunder_check_per_session: int
    blunder_check_level: BlunderCheckLevel | None
    # Phase 282: the third mode's size (0 = off), 0 to 18 in steps of 3.
    threat_check_per_session: int
    # Phase 288: Sparring games a day (0 = off), 0 to 3: the goal and the limit.
    sparring_games_per_day: int
    reminder_enabled: bool
    reminder_hour: int
    reminder_intent_at: datetime | None
    intro_seen_at: datetime | None
    sr_explained_at: datetime | None
    reveal_tour_stage: int
    has_mobile_subscription: bool


class TrainSettingsUpdate(BaseModel):
    """Body for PUT /train/settings.

    A separate schema from `TrainSettingsResponse` (not one schema reused for
    both directions) so a PUT body can never smuggle a server-owned field.
    `weekday_mask`/`puzzles_per_session`/`reminder_hour` bounds mirror the
    `train_settings` table's CHECK constraints exactly. `reminder_last_sent_on`
    is deliberately absent for the same reason it is absent from
    `TrainSettingsResponse` — see that class's docstring.

    `reminder_intent_at` has NO default (required-but-nullable), a deliberate
    choice: this schema is a full-replace PUT body, so a defaulted
    field would let a payload that omits the key silently clear a
    previously-recorded install intent. Omitting the key must 422 loudly
    instead. No bound validator: a timestamp has no injection surface.

    `blunder_check_per_session` and `blunder_check_level` are the documented exception to
    the full-replace rule: both are optional and an absent (or null) value keeps the stored
    one. Pre-release PWA bundles PUT without them and must keep saving instead of 422ing
    (RESEARCH Pitfall 6); a defaulted value here would silently overwrite the stored size
    with the default. Either session size may be 0 (mode off), but never both (D-05).

    `threat_check_per_session` (Phase 282) follows the same exception: optional, an absent value
    keeps the stored size, so a bundle from before the launch keeps saving. It is 0 to 18 in
    steps of 3 (D-06; the table checks only the range, D-20). Never all sizes at 0 (D-02).
    """

    timezone: str
    weekday_mask: int = Field(ge=0, le=127)
    puzzles_per_session: int = Field(ge=0, le=PUZZLES_PER_SESSION_MAX)
    blunder_check_per_session: int | None = Field(
        default=None, ge=0, le=BLUNDER_CHECK_PER_SESSION_MAX
    )
    blunder_check_level: BlunderCheckLevel | None = None
    threat_check_per_session: int | None = Field(
        default=None,
        ge=0,
        le=THREAT_CHECK_PER_SESSION_MAX,
        multiple_of=THREAT_CHECK_PER_SESSION_STEP,
    )
    # Phase 288: optional like the two above, for bundles from before the launch.
    sparring_games_per_day: int | None = Field(default=None, ge=0, le=SPARRING_GAMES_PER_DAY_MAX)
    reminder_enabled: bool
    reminder_hour: int = Field(ge=REMINDER_HOUR_MIN, le=REMINDER_HOUR_MAX)
    reminder_intent_at: datetime | None

    @model_validator(mode="after")
    def _reject_all_modes_off(self) -> TrainSettingsUpdate:
        """422 when the body switches every mode off (D-05, Phase 282 D-02); the DB CHECK is only
        the backstop.

        Only an explicit 0 in all four fields is caught here. A body that omits a mode's size
        keeps the stored one, so the service re-checks the RESOLVED sizes against the stored row.
        """
        sizes = (
            self.puzzles_per_session,
            self.blunder_check_per_session,
            self.threat_check_per_session,
            self.sparring_games_per_day,
        )
        if all(size == 0 for size in sizes):
            raise ValueError(ALL_MODES_OFF_MESSAGE)
        return self

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        """Reject an unresolvable IANA timezone with 422, never persist it.

        A stored bad zone would silently shift every future due-date and
        session-window computation (`local_today` falls back to UTC for a
        legacy bad value already on a row, but nothing new may be written
        that way).
        """
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unrecognized IANA timezone: {value!r}") from exc
        return value


TrainModeState = Literal["pending", "in_progress", "done", "off"]


class TrainModeProgress(BaseModel):
    """One Train mode's row on the Today card (Phase 251 D-09).

    `state` is `off` at session size 0, `done` once today's session is complete, `in_progress`
    once the user started it, else `pending`. `remaining` is what is left to do in the session
    (puzzles still to solve, windows still to finish). `pending` is what counts toward the nav
    badge: `remaining` on a day the mode is due, else 0 (D-13). `first_session_done` is true once
    any session of this mode ever completed (D-10, D-19).
    """

    size: int
    state: TrainModeState
    remaining: int
    pending: int
    first_session_done: bool


class TrainBlunderCheckModeProgress(TrainModeProgress):
    """The blunder-check row: the common fields plus the points earned today and the level step.

    `has_rated_games` is true when the user has any rated human game to derive a rating band
    from; `needs_level` is true when there is neither, so the client asks for a level once (D-17,
    D-20).
    """

    points_today: int
    has_rated_games: bool
    needs_level: bool


class TrainThreatCheckModeProgress(TrainModeProgress):
    """The Threat Check row (Phase 282): the common fields plus the points earned today."""

    points_today: int


class TrainSparringModeProgress(TrainModeProgress):
    """The Sparring row (Phase 288): `size` is games a day, the goal and the limit. `state` is `done`
    once the goal was reached that day, also when it is raised afterwards."""

    points_today: int
    # Games of the day that count to the goal, and games started (each used a slot).
    games_counted: int
    games_started: int


class TrainModesProgress(BaseModel):
    """The four Train modes' rows."""

    puzzles: TrainModeProgress
    blunder_check: TrainBlunderCheckModeProgress
    threat_check: TrainThreatCheckModeProgress
    sparring: TrainSparringModeProgress


class TrainProgressResponse(BaseModel):
    """Response for GET /train/progress.

    `modes` is the per-mode read model the Today card renders; `day_complete` is the any-mode
    day rule (282 D-30: one finished session of any mode); `pending_count` is the sum of the
    modes' badge counts (D-13), shown grey by the client once `day_complete` is true;
    `blunder_check_notice` is true while the one-time launch notice shows (D-21). The older
    fields keep their meaning for installed clients. Phase 282: `modes.threat_check` is the third
    row, `pending_count` covers three modes, and `threat_check_notice` is its
    launch notice (D-19). Phase 288 adds `modes.sparring` and `sparring_notice` the same way.

    A per-scheduled-day tick plus a 0-7 depletable shield:
    `session_streak_count` (completed scheduled-day SESSIONS, not settled
    weeks) and `shield_level` (the 0-7 depletable shield) come from the
    persisted tick snapshot on `train_settings`, lazily advanced by this same
    request (`app.repositories.train_repository.settle_streak_snapshot`), so
    the returned values are always exactly what is persisted.
    `current_week_required` is None when
    `weekday_mask == 0` ("train anytime" has no denominator to show);
    otherwise it is the popcount of the scheduled-day mask (no special-
    casing — nothing gates on this value).
    `mastered_count`/`parked_count` are computed on the fly from
    `drill_items` (unaffected by the tick snapshot — only the
    streak/shield portion is persisted).

    `waiting_count`/`pool_state`/`next_due_date` are the server-side signals
    the nav badge and the two empty states need: `waiting_count` is the
    unsolved remainder of the open session, 0 once today's session is done,
    else the full session size Start would compose (Phase 269 D-03; see
    `app.repositories.train_repository.get_waiting_puzzle_count`).
    `pool_state` is the single discriminant the client branches on for the
    empty states: `"no_material"` means the user has never had any
    qualifying material (cold start); `"exhausted"` means material existed
    but nothing is waiting and nothing is still analyzing; `"available"`
    covers every other case, including a zero-`drill_items` user whose own
    blunders are still being analyzed (that is "catching up", not a cold
    start). `next_due_date` is the earliest date an ACTIVE item will next
    resurface, or null when nothing will (the "All caught up!" empty state's
    date).

    `streak_reset_notice` is derived from the
    RESULTING state (never from "did this call settle the reset"), so it
    survives a page reload and self-clears once the user trains again.

    `badge_visible` is a DISPLAY HINT ONLY — it gates no
    server-side authorization, and the number the nav badge shows still
    comes from `waiting_count`. True when `waiting_count > 0` AND (today is
    a scheduled day per the user's `weekday_mask` OR an already-open
    unexpired session still has unsolved puzzles left to rescue). The client
    performs no day-of-week or timezone math of its own — it has no
    `weekday_mask` and no clean way to reproduce `local_today`, so this
    field is the single source of truth for whether the badge should show.
    """

    session_streak_count: int
    shield_level: int
    current_week_completed: int
    current_week_required: int | None
    streak_reset_notice: bool
    mastered_count: int
    parked_count: int
    waiting_count: int
    pool_state: Literal["no_material", "exhausted", "available"]
    next_due_date: date | None
    badge_visible: bool
    modes: TrainModesProgress
    day_complete: bool
    pending_count: int
    blunder_check_notice: bool
    threat_check_notice: bool
    sparring_notice: bool


ArchiveList = Literal["mastered", "parked"]
ArchiveSeverity = Literal["mistake", "blunder"]


class TrainArchiveItem(BaseModel):
    """One mastered or parked puzzle in the Archive list (GET /train/archive).

    Carries what the Flaw card on the Flaws tab draws (Phase 279): the position after
    the move the user originally played (`fen_after`, full FEN), that move, the engine's
    best move from the position before it, the opponent's best reply and the two tactic
    slots after the display gate (motif name and stored 0-based depth). Archived
    puzzles never come back to be solved, so the answer is no secret here.

    `fen_after` and `played_move_*` are null when the game's PGN cannot be replayed
    to `ply`. The row is kept (rather than dropped, as session composition does) so
    that the list length always equals `total`, which equals the toggle count from
    GET /train/progress.

    `severity` is null for an evicted puzzle whose `game_flaws` row is gone (D-14):
    it is no longer classified as a mistake, so the card marks no flaw. Its tactic
    slots are null too.

    `facepalm_score` (raw 0..1, the Flaws tab's library-lambda score), `facepalm_type` and
    `type_line` drive the "???" badge and its explanation popover, as on the Flaw card.
    They are null for a mistake, an evicted puzzle and an unscored blunder.

    `last_solved_at` is the latest SR_ITEM solve of this user for the puzzle;
    null when no such solve row exists.
    """

    game_id: int
    ply: int
    fen_after: str | None
    played_move_uci: str | None
    played_move_san: str | None
    best_move: str | None
    reply_move: str | None
    allowed_tactic_motif: TacticMotif | None
    allowed_tactic_depth: int | None
    missed_tactic_motif: TacticMotif | None
    missed_tactic_depth: int | None
    severity: ArchiveSeverity | None
    facepalm_score: float | None
    facepalm_type: FacepalmType | None
    type_line: BlunderTypeLineWire | None
    user_color: Literal["white", "black"]
    last_solved_at: datetime | None
    fail_count: int
    white_username: str | None
    black_username: str | None
    white_rating: int | None
    black_rating: int | None
    played_at: datetime | None
    time_control_bucket: TimeControlBucket | None
    time_control_str: str | None


class TrainArchiveResponse(BaseModel):
    """One page of the Archive list plus the unpaged total for the chosen list."""

    items: list[TrainArchiveItem]
    total: int


# Two puzzle boards, two blunder-check boards (Phase 251, D-14), two Threat Check boards
# (Phase 282, D-05) and two Sparring boards (Phase 288, D8). The stored values of `train_weekly_standings.board`: one-way names, never
# renamed (installed PWAs cache them). The order is the page order.
LeaderboardBoardKind = Literal[
    "points",
    "accuracy",
    "blunder_check_points",
    "blunder_check_score",
    "threat_check_points",
    "threat_check_score",
    "sparring_points",
    "sparring_score",
]
LeaderboardVisibility = Literal["public", "hidden", "guest"]
MedalKind = Literal["gold", "silver", "bronze"]


class LeaderboardMedals(BaseModel):
    """Lifetime medal counts of one row's user. Counts only, no user id."""

    model_config = ConfigDict(from_attributes=True)

    gold: int
    silver: int
    bronze: int


class LeaderboardPodiumEntry(BaseModel):
    """One medal on last week's podium: the medal, a read-time masked name and a viewer flag."""

    model_config = ConfigDict(from_attributes=True)

    medal: MedalKind
    name: str
    is_viewer: bool  # True only on the viewer's own entry; carries no user id


class LeaderboardLastWeek(BaseModel):
    """Last week's podium and the viewer's own non-medal rank on one board."""

    model_config = ConfigDict(from_attributes=True)

    week_start: date  # the previous ISO Monday (UTC)
    podium: list[LeaderboardPodiumEntry]  # gold, silver, bronze; every tied name listed
    viewer_final_rank: int | None  # only when the viewer has a row with no medal


class LeaderboardRow(BaseModel):
    """One displayed row of a weekly leaderboard.

    Deliberately carries no user id or email: rows are keyed by position only,
    and the viewer's own row is marked `is_viewer`.
    """

    model_config = ConfigDict(from_attributes=True)

    rank: int | None  # None marks a tentative Accuracy / Score % entry (below every qualified row)
    name: str
    value: int  # points (Points boards) or floored percent (Accuracy and Score % boards)
    # All solves (Points) or non-filler solves (Accuracy); on the blunder-check boards the
    # number of ended windows.
    puzzles: int
    # Accuracy: puzzles < 20; blunder-check Score %: windows < 18. Always False on Points boards.
    tentative: bool
    is_viewer: bool
    # "public" on every row except the viewer's own hidden/guest row.
    visibility: LeaderboardVisibility
    gap_before: bool  # True on the first row after skipped ranks
    gap_after: bool  # True on the last shown row when ranks below it are cut
    medals: LeaderboardMedals  # lifetime tally, zero counts when the user has no medals


class LeaderboardViewer(BaseModel):
    """The viewer's standing on one board."""

    model_config = ConfigDict(from_attributes=True)

    rank: int | None  # None while the viewer is a tentative Accuracy / Score % entry (unranked)
    # Rank without the current session's solves. Null when no session_id
    # was supplied, the viewer had no entry before the session, or the viewer is
    # tentative with or without the session (no delta across the cutoff). Always null on the
    # blunder-check boards (the blunder-check score screen links to the boards instead, D-24).
    rank_without_session: int | None
    tentative: bool
    # Puzzles still needed on Accuracy, windows still needed on blunder-check Score %;
    # 0 on the Points boards and once qualified.
    puzzles_to_qualify: int
    visibility: LeaderboardVisibility


class LeaderboardBoard(BaseModel):
    """One board: sliced rows, the viewer's standing, and last week's result."""

    model_config = ConfigDict(from_attributes=True)

    rows: list[LeaderboardRow]
    viewer: LeaderboardViewer | None
    # The immediately previous ISO week only; null when that board awarded no
    # medal and the viewer has no non-medal row there.
    last_week: LeaderboardLastWeek | None


class TrainLeaderboardResponse(BaseModel):
    """Response for GET /train/leaderboard: the weekly boards for the viewer.

    The two blunder-check boards are additive (Phase 251): installed PWAs ignore unknown fields.
    No user ids or emails, by design; rows key only by position.
    """

    model_config = ConfigDict(from_attributes=True)

    week_start: datetime
    week_end: datetime
    seconds_remaining: int
    points: LeaderboardBoard
    accuracy: LeaderboardBoard
    blunder_check_points: LeaderboardBoard
    blunder_check_score: LeaderboardBoard
    threat_check_points: LeaderboardBoard
    threat_check_score: LeaderboardBoard
    # Phase 288; the count column is games.
    sparring_points: LeaderboardBoard
    sparring_score: LeaderboardBoard


# About a year of both boards. Caps the unclaimed read and the claim body, so a dialog's
# POST built from a GET is always valid.
MEDAL_CLAIM_MAX_ITEMS: Final = 100


class UnclaimedMedal(BaseModel):
    """One medal the caller has not yet seen celebrated.

    Carries no row id or user id: a medal is identified by its (week_start, board) pair,
    the per-user natural key the claim POST echoes back.
    """

    model_config = ConfigDict(from_attributes=True)

    week_start: date  # the Monday (UTC)
    board: LeaderboardBoardKind
    medal: MedalKind
    value: int  # final points, or floored percent
    shared: bool  # another row of the same week, board and medal exists (a tie)


class UnclaimedMedalsResponse(BaseModel):
    """Response for GET /train/medals/unclaimed: newest week first, puzzle boards before blunder-check boards."""

    model_config = ConfigDict(from_attributes=True)

    medals: list[UnclaimedMedal]


class MedalKey(BaseModel):
    """The natural key of one medal in a claim request: no row id, no user id."""

    week_start: date
    board: LeaderboardBoardKind


class ClaimMedalsRequest(BaseModel):
    """Body of POST /train/medals/claim: the shown medals' keys, never "all unclaimed"."""

    medals: list[MedalKey] = Field(min_length=1, max_length=MEDAL_CLAIM_MAX_ITEMS)


__all__ = [
    "MEDAL_CLAIM_MAX_ITEMS",
    "ArchiveList",
    "ClaimMedalsRequest",
    "LeaderboardBoard",
    "LeaderboardBoardKind",
    "LeaderboardLastWeek",
    "LeaderboardMedals",
    "LeaderboardPodiumEntry",
    "LeaderboardRow",
    "LeaderboardViewer",
    "LeaderboardVisibility",
    "MedalKey",
    "MedalKind",
    "PuzzleRevealResponse",
    "SolveRequest",
    "SolveResponse",
    "SolvedResult",
    "TrainArchiveItem",
    "TrainArchiveResponse",
    "TrainLeaderboardResponse",
    "TrainProgressResponse",
    "TrainPuzzle",
    "TrainSessionResponse",
    "TrainSettingsResponse",
    "TrainSettingsUpdate",
    "UnclaimedMedal",
    "UnclaimedMedalsResponse",
    "VettedMove",
]
