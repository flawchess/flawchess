"""Threshold registry of the Threat Check drill (Phase 273, SEED-261204-z0n).

The single home of every Threat Check number: the grader rules (D-55), the engine budget (D-22),
the question eligibility band (D-18, D-56) and the timer and points (D-11, D-12, D-16, D-70).
`scripts/gen_threat_check_ts.py` mirrors the values into `frontend/src/generated/threatCheck.ts`
(D-14); CI blocks drift. No I/O, constants only.

Ply convention of the grader: the threat move is line ply 0, so "within 4 plies" is the threat move
plus THREAT_LINE_DEPTH (3) more plies.
"""

from __future__ import annotations

from typing import Final

from app.services.blunder_check_rules import (
    BLUNDER_CHECK_SESSION_WINDOWS,
    BLUNDER_ES_LOW,
    FOREIGN_RATING_BAND,
)
from app.services.blunder_check_selection import DEFAULT_USER_LEVEL_ELO
from app.services.eval_utils import eval_cp_to_expected_score

# ---------------------------------------------------------------------------
# Rules version (Phase 282 D-03, D-11)
# ---------------------------------------------------------------------------

# The version of the rules a stored key was graded under (`threat_check_windows.rules_version`).
# Bump it BY HAND with every change that can alter a key or a verdict: a number in the grader-rules,
# engine-budget or eligibility sections below, a `GraderRules` default, or grader code. Unserved
# windows of an older version are then never served again (D-12); served history keeps its key and
# its points. `tests/services/test_threat_rules_version.py` pins a fingerprint of the registry per
# version and fails when the registry changes without a bump.
# After the deploy of a bump (SEED-261220-e4v): run `scripts/threat_check/regrade_windows.py`,
# which grades the unserved windows again from their stored engine answers, and only then
# `fill_pool.py` for what the regrade dropped. See THREAT_REGRADE_FROM_VERSION below.
# 1 = the D-73 rules (Phase 273 close).
# 2 = rule round 5 (Phase 282 D-10): the material search's fixed move order (G1), the deeper
#     confirmation's node cap makes a verdict incomplete (G2), a forced mate is above every tier (G3).
# 3 = rule round 6 (Phase 282 D-45, D-46): the engine vetoes a key move that leaves the opponent worse
#     off, and a win the engine rates higher is no delay of a smaller one.
# 4 = the veto covers the smaller threats too (Phase 282 D-47).
# 5 = one veto bar of 0.06 and a deeper search behind it (Phase 282 D-48).
# 6 = questions up to an eval of +4.5 (QUESTION_MAX_EVAL_CP, 2026-12-20). The same release lets a
#     window run past an earlier flaw of the responder (`threat_check_windows._lead_plies`); that
#     changes which windows exist, not a key.
# 7 = rule round 7 (2026-12-20): the count that prices a capture leaves out pieces pinned to their
#     king (`GraderRules.exchange_pins`), from a Disagree report.
# 8 = rule round 8 (Phase 285, SEED-261220-s7t): two kinds of threat question are no longer asked,
#     a key Maia gives less than THREAT_KEY_MIN_MAIA_PROB and an engine-only key
#     (ENGINE_ONLY_KEYS_ASKED). No key or verdict changes: the rules sit in the preparation, after
#     the grader (`threat_check_asking.py`). The regrade needs Maia for the windows of version 7,
#     which hold no stored policy (`regrade_windows.py` starts it).
# 9 = rule round 9 (owner, 2026-12-25): an engine-only key is asked after all when the loss behind it
#     is forced (FORCED_LOSS_MIN_MATERIAL). No key or verdict changes. No stored window of version
#     8 holds an engine-only key, so the regrade confirms those from their evidence, and the
#     anchors version 8 turned down are candidates again for the fill.
# 10 = rule round 10 (2026-12-30), from the Disagree reports 5, 10, 17 and 22: a pawn win that only
#     the material search sees and that a good defence holds is a near-threat (PAWN_HELD_ES_MARGIN,
#     HELD_STAYS_ES_MARGIN), and an arrow on a win about as strong as the key earns a smaller
#     threat's points (THREAT_CLOSE_WIN_MARGIN).
THREAT_RULES_VERSION: Final[int] = 10

# SEED-261220-e4v: the oldest rules version whose unserved windows are kept for a regrade. The app
# deletes unserved windows below it (the rebuild of before). Raise it to the new version in a round
# that changes which positions a window asks (the lead walk, the played-through limit): a regrade
# keeps a window's questions, so it cannot give such a round its new windows. A round that only
# changes keys, the question band or a search budget leaves it alone: the regrade drops a window
# with a question that is no longer asked, and searches again where a budget changed.
# Phase 285 (owner, D-13): rule round 8 leaves it at 7. Its two exclusions are "a question that is
# no longer asked", so the regrade drops such a window and the fill builds it anew.
# Rule round 9 leaves it at 7 too: it only asks more. A stored window may play a forced engine-only
# threat in its lead through, as it did before.
# Rule round 10 leaves it at 7: it only changes keys.
THREAT_REGRADE_FROM_VERSION: Final[int] = 7

# ---------------------------------------------------------------------------
# Grader rules (D-55, which replaces D-02, D-03, D-26, D-28, D-32 and D-45). Everything is judged on
# the position after the player passes, the opponent to move. A move is a threat when it passes the
# material test or the engine test; see `threat_grader.py` for the steps.
# ---------------------------------------------------------------------------

# Material test: the opponent must force a net win of at least this much (pawn units, 1 / 3 / 3 / 5
# / 9) or a mate. One pawn counts: the owner's spot-check called clean pawn wins threats.
THREAT_MIN_MATERIAL: Final[int] = 1
# Material test (D-62): a forced win is a threat only when it wins at most this much less than the
# heaviest forced win of the position (a mate always counts). UAT: with a queen en prise every move
# that added a second attack "won material" (a pawn push hitting a bishop, a pawn capture) and was
# accepted next to the queen capture, though it only rode on that threat. One pawn of slack keeps
# near-equal wins (a piece, or a piece for a pawn) side by side.
THREAT_MATERIAL_TIER_MARGIN: Final[int] = 1
# Material test: plies searched after the threat move ("within the move plus three plies"), before
# the capture quiescence. Also the depth of the anchor prefilter's quiet walk.
THREAT_LINE_DEPTH: Final[int] = 3
# Material test: captures (and queen promotions) are played out for at most this many plies at the
# end of a line, so a win is not read in the middle of an exchange.
MATERIAL_SEARCH_QUIESCENCE_PLIES: Final[int] = 8
# Material test: a side in check gets one more ply, at most this often per line.
MATERIAL_SEARCH_CHECK_EXTENSIONS: Final[int] = 2
# Material test: node budget of the pure-Python search. Measured on 2,535 positions: median 21k
# nodes (0.7 s), 99.5% under 285k, the worst 3.0M (90 s). A search that hits the cap asks no
# question (the key could miss a threat).
MATERIAL_SEARCH_NODE_CAP: Final[int] = 300_000
# Engine test: a move of the null-move MultiPV search costs the player at least this much expected
# score (their ES before the question minus their ES at the end of the line) ...
THREAT_ES_DROP: Final[float] = 0.15
# ... and at least this much more than the last MultiPV line does (the fourth-best move; costs
# below zero count as zero). The comparison separates "this move is dangerous" from "any move is
# good for the opponent because the player needed their own move" (the UAT puzzle: four moves each
# cost 0.4 to 0.5 because they parried the player's own threat).
THREAT_STANDOUT_ES_MARGIN: Final[float] = 0.15
# Rule round 10: a forced win outside the key counts as about as strong as the key when it costs the
# player at most this much less than the costliest key move does (`threat_grader._is_close_win`).
# About the spread between two searches of one move (report 16: 0.047 to 0.081).
THREAT_CLOSE_WIN_MARGIN: Final[float] = 0.05
# The engine test has one more condition without a number (D-65): a move that only takes away a
# capture the player could have made with profit (a parry) never passes it. See
# `threat_grader._is_parry`.
# The material test has one more condition without a number (D-67): a forced win that another one
# makes redundant (it wins as much, or takes the same pieces, sooner) is a delay and leaves the
# key. See `threat_grader._delays`.
# Engine veto (Phase 282 D-45, D-47, D-48): a key move or smaller threat that only the material side
# found is scored by the engine, and it is no threat when it costs the player less than this, so when
# the opponent is worse off for playing it although the player passed. One bar for every move, set by
# the owner's labels on the round 6 sheet, read with repeated deep searches: gxh4 (-0.08) and Qxe5+
# (-0.07) are none, dxe5 and Nxb2 (-0.04 to -0.05) stay. Not zero: in a decided position every cost is
# near zero (a bar of zero took b7, the owner's answer, out of a won pawn ending at a cost of -0.002,
# `anchor-404989-117`).
THREAT_VETO_COST: Final[float] = -0.06
# Anchor prefilter (D-33, engine-free candidate order in `threat_check_windows.py`): the stored
# refutation replayed after a pass must still win this much in the facepalm quiet walk. Its
# desperado exclusion is off: on the null-move board the mover is the threatening side, so the
# exclusion credits it with every trade it starts by a quiet move (D-31).
ANCHOR_REPLAY_MIN_MATERIAL: Final[int] = 2
THREAT_WALK_DESPERADO_EXCLUSION: Final[bool] = False

# ---------------------------------------------------------------------------
# Engine budget (D-22): the grader's own, separate from engine._NODES_BUDGET (1M).
# ---------------------------------------------------------------------------

THREAT_SEARCH_NODES: Final[int] = 400_000
# The veto's own searches (Phase 282 D-48). At 400k nodes re-recording the scores moved four keys near
# the bar. The cost is a difference of two evals, so the question's own position is searched as deep
# as the move: on 44 moves near the bar the mean error against 4M nodes fell from 0.020 to 0.011, and
# only to 0.018 with the move alone. These searches also start from a cleared hash
# (`threat_search.SearchFn`), so they repeat exactly.
THREAT_VETO_NODES: Final[int] = 1_500_000
THREAT_SEARCH_MULTIPV: Final[int] = 4

# ---------------------------------------------------------------------------
# Question eligibility (D-18, tightened by D-56): the player's ES before the question, an engine
# eval between -2 and +4.5 from their side (about 0.32 to 0.84). Outside it expected score is flat,
# so the engine test is blind, and a threat in a decided game teaches little.
# The lower bound is Blunder Check's undecided-position rule. The upper bound was Blunder Check's
# +3 until 2026-12-20 (owner: an overlooked threat can still give away or reverse an advantage).
# Blunder Check's own cap went to +4.5 the same day; the two are separate numbers on purpose,
# since this one is set by what the grader can see.
# Measured on 2,500 own blunders of one account (`reports/threat-check/supply-rules-2026-12-20.md`):
# the +3 cap dropped 28 of 100 anchor candidates before any search. Anchors between +3 and +4.5
# build like those below +3 (23% of the searched ones against 21%, same verdict mix). Between +4.5
# and +6 the "unclear" verdicts triple (27% against 9%), which is the flat-ES blindness, for less
# than one more window per 100 blunders, so the cap stops at +4.5. A cap on the eval after the
# blunder instead adds nothing below +6: a blunder is a 0.15 ES drop, so from +6 it lands under +3.
# ---------------------------------------------------------------------------

QUESTION_MAX_EVAL_CP: Final[int] = 450
QUESTION_ES_LOW: Final[float] = BLUNDER_ES_LOW
# Player point of view, like every ES here ("white" only means "no sign flip").
QUESTION_ES_HIGH: Final[float] = eval_cp_to_expected_score(QUESTION_MAX_EVAL_CP, "white")

# ---------------------------------------------------------------------------
# Threat questions that are not asked (Phase 285, SEED-261220-s7t). Both rules read a graded
# question and leave its verdict and key alone (`threat_check_asking.py`): a lead position that is
# hit is played through like one outside the eval band, and a window whose last question is hit is
# not built. The analysis board keeps drawing every graded threat.
# ---------------------------------------------------------------------------

# The Maia cut (owner, 2026-12-21): a threat question is asked only when Maia gives its key at least
# this much, summed over the accepted moves, on the null-move board, at the game player's pinned
# Elo. Prod, 924 threat answers: under 15% trainers caught the threat 7 to 8% of the time (69
# answers), at 15 to 30% 27%, from 60% up 78%.
# Personalized Puzzles has a 15% floor of its own (`train_pool.HARD_SHARP_BEST_PROB_MIN`, Phase
# 284). The two are separate numbers on purpose: they were set on different data (the best move of
# a puzzle, the key of a threat question) and each moves with its own answers.
THREAT_KEY_MIN_MAIA_PROB: Final[float] = 0.15
# Engine-only keys (owner, 2026-12-21): a key with no capture that pays on its own square, no mate
# and no forced material win is there by the engine test alone. Trainers caught it 15% of the
# time at every level, the solution has no material and no mate to show, and all three Disagree
# reports on such keys were justified. A one-pawn win found by the material search stays asked
# ("clean pawn wins are threats", THREAT_MIN_MATERIAL).
ENGINE_ONLY_KEYS_ASKED: Final[bool] = False
# The exception (rule round 9; owner, 2026-12-25: "if it's hard to find but clearly forced, I want
# to keep it in"). The material search sees THREAT_LINE_DEPTH plies past the threat, so a queen
# trapped now and taken three moves later was engine-only and left out. One more search of the
# position after the threat reads the defender's best FORCED_LOSS_DEFENCES moves. The loss is
# forced when every defence within FORCED_LOSS_ES_MARGIN of the best one ends at least
# FORCED_LOSS_MIN_MATERIAL down, or mated. Only the main line is not enough: there the defender
# may give material up although they need not. The line then carries that material and the best
# defence, so its key is no longer engine-only (`threat_grader.with_forced_loss`).
# Measured on 125 engine-only questions (recordings, answered prod questions, reports): two queen
# traps stay in, the three disputed keys (reports 12 to 14) and the owner's one "no threat" label
# stay out, and 11 of 51 recorded ones come back. At 1 instead of 2 points vague one-pawn endings
# came back too. The search has the veto's budget (THREAT_VETO_NODES), about 1.3 s on the dev box,
# and 2.5% of the questions need it.
FORCED_LOSS_MIN_MATERIAL: Final[int] = 2
FORCED_LOSS_DEFENCES: Final[int] = 6
FORCED_LOSS_ES_MARGIN: Final[float] = 0.10
# Rule round 10: the same search, of the same number of defences, settles a pawn win that only the
# material search sees and that the engine's own line does not end with. A defence within this much of
# the best one that keeps the pawn takes the move out of the key (`threat_grader._is_held`). Narrower
# than the margin above: a defence that costs 0.10 is worth about the pawn it keeps.
PAWN_HELD_ES_MARGIN: Final[float] = 0.05
# Such a win stays in the key all the same when it costs the player this much more than every threat
# left beside it (`threat_grader._strongest_held`). Owner's spot-check of round 10: Rd3 costs 0.15 more
# than Nd3 and has to stay (window 4644), Bxe2 0.001 more than Bxa2 and may leave (window 4292).
HELD_STAYS_ES_MARGIN: Final[float] = 0.05
# The Elo Maia reads a question at when the game has no rating to pin (10 of 326 own windows on
# prod, never a pool window): Blunder Check's default level.
THREAT_MAIA_DEFAULT_ELO: Final[float] = DEFAULT_USER_LEVEL_ELO

# ---------------------------------------------------------------------------
# Timer and points (D-11, D-12, D-16)
# ---------------------------------------------------------------------------

# 282 D-41: 10 -> 12 s, the same as Blunder Check's MOVE_TIMER_SECONDS.
QUESTION_SECONDS: Final[int] = 12
THREAT_POINTS: Final[int] = 3
# D-70: an arrow on a smaller threat next to a bigger one (the drill asks for the biggest): a real
# threat was seen, the main one missed. The window goes on.
SMALLER_THREAT_POINTS: Final[int] = 1
NO_THREAT_POINTS: Final[int] = 1
UNCLEAR_POINTS: Final[int] = 1
# D-33: the move played after a sequence's last question, graded as in Blunder Check: all points for
# a good or decent move, none otherwise. As much as the biggest threat since 2026-12-27 (owner; was
# 1, as in Blunder Check): a threat that is seen and not met has not been understood. On prod 37% of
# these moves were a mistake or worse, and of 77 such moves after a caught threat about half ran
# into that very threat. A served window keeps the worth it was composed with
# (`threat_check_service._better_move_worth`).
BETTER_MOVE_POINTS: Final[int] = THREAT_POINTS
# D-09: the client animates each game move toward a question at this pace; the question's clock
# starts once the moves have played (the server adds the same allowance to the prompt time).
MOVE_ANIMATION_MS: Final[int] = 400
# 283 D-19: every graded answer keeps its feedback on the board this long before the moves toward
# the next question play: the grade line, the points badge and a drawn arrow in its grade's colour.
# The server adds it to the prompt time after every answer. Until Phase 283 only a drawn arrow was
# held (282 D-39, 900 ms) and "No threat" played on at once, which was too fast to follow once a
# wrong answer no longer ended the sequence.
FEEDBACK_HOLD_MS: Final[int] = 1_200
# A client answer is accepted up to this long after the deadline (network and animation latency);
# past it the server settles the question as a timeout.
ANSWER_GRACE_MS: Final[int] = 2_000

# ---------------------------------------------------------------------------
# Windows and sessions (D-05, D-06, D-07, D-21, D-39, D-23, D-34)
# ---------------------------------------------------------------------------

# D-23: Blunder Check's session size, not configurable in this phase.
THREAT_CHECK_SESSION_WINDOWS: Final[int] = BLUNDER_CHECK_SESSION_WINDOWS
# D-39: questions in a window, the anchor included: Blunder Check's lengths, one range for every
# window. An anchored window may run shorter than its drawn count (the askable positions between
# the ply floor and the anchor) but never below the minimum; such an anchor is dropped.
WINDOW_MIN_QUESTIONS: Final[int] = 3
WINDOW_MAX_QUESTIONS: Final[int] = 5
# Moves of the responder in a row that a window may play through without a question (in check or
# outside the eval band, D-18; since Phase 285 also a threat question that is not asked). The lead
# questions stop at a longer run. Added 2026-12-20 with the
# end of the flaw stop: that stop also ended the walk before a long decided stretch, and without
# it 8 of 100 candidates replayed three or more such moves between two questions (4 of 100 six or
# more; 2 of 100 and 1 of 100 under the old rules). Two keeps what 98% of the old windows had.
MAX_PLAYED_THROUGH_MOVES: Final[int] = 2
# D-58 (drops D-21): no threat-free windows. Every window ends at a real blunder; under D-55 nearly
# half of all questions hold a threat anyway, and a stretch of three to five questions without one
# is rare (13% of five-question stretches hold three in a row), slow to find and dull to play.
# D-07: share of windows drawn from the trainer's own games (the rest from the shared pool).
OWN_ORIGIN_SHARE: Final[float] = 0.5
# D-07: half-width of the pinned-Elo band around the trainer's level (Blunder Check's band).
POOL_RATING_BAND: Final[int] = FOREIGN_RATING_BAND
# No question before this ply (opening theory); the calibration's floor.
MIN_QUESTION_PLY: Final[int] = 16

# ---------------------------------------------------------------------------
# Preparation budget (D-13, D-33)
# ---------------------------------------------------------------------------

# D-13: unserved pool windows a trainer's band keeps; a refill tops the band up to this.
POOL_MIN_STOCK: Final[int] = 2 * THREAT_CHECK_SESSION_WINDOWS
# Anchor candidates searched per prepared window before the slot is given up (D-33: a candidate
# that does not confirm costs one search). The calibration measured 2.0 searches per executed
# anchor with the null-replay order, so this leaves room for a run of misses.
MAX_ANCHOR_ATTEMPTS_PER_WINDOW: Final[int] = 8
# Candidate games loaded per preparation batch (own games, or a pool refill's foreign games).
PREP_BATCH_GAMES: Final[int] = 40
# Batches of own candidates one preparation may draw while own windows are missing. The search
# budget stays MAX_ANCHOR_ATTEMPTS_PER_WINDOW per missing window over all batches: more batches
# only supply more candidates. One batch was the rule until 2026-12-20 (see
# `threat_check_prep._build_own_windows`).
MAX_OWN_PREP_BATCHES: Final[int] = 4
# TABLESAMPLE SYSTEM percentages of the games table for a pool refill, tried in order until the
# sample holds enough candidates (Blunder Check's foreign pick starts at 2%). The wider step serves
# thin bands; it runs in the background preparation, never in a request.
POOL_SAMPLE_PERCENTS: Final[tuple[float, ...]] = (2.0, 20.0)
# Phase 282 D-17: the grid `scripts/threat_check/fill_pool.py` fills, from the supply measurement
# (`reports/threat-check/supply-2026-12-12.md`). Cells of pinned Elo over the ladder a window's
# `responder_elo` is clamped to (the Maia ladder, 600 to 2600); the last cell includes its upper
# bound. A trainer's band (level +/- POOL_RATING_BAND) is three cells wide, so it holds about
# three cell targets: 180 windows, ten sessions of the slider maximum (18) for a trainer who
# plays pool windows only. Near the ladder's ends the ladder cuts the band, down to one and a
# half cells (about 90 windows, five such sessions) at 600 or 2600; the in-app refill covers it.
POOL_FILL_MIN_ELO: Final[int] = 600
POOL_FILL_MAX_ELO: Final[int] = 2600
POOL_FILL_CELL_WIDTH: Final[int] = 100
POOL_FILL_CELL_TARGET: Final[int] = 60
# The slider maximum the supply was measured against (`train_scheduler` owns the setting).
THREAT_CHECK_SIZE_MAX: Final[int] = 18


def pool_fill_cells() -> list[tuple[int, int]]:
    """The (low, high) pinned-Elo cells of the fill grid, low inclusive and high exclusive
    except in the last cell, which takes the ladder's top value too."""
    return [
        (low, low + POOL_FILL_CELL_WIDTH)
        for low in range(POOL_FILL_MIN_ELO, POOL_FILL_MAX_ELO, POOL_FILL_CELL_WIDTH)
    ]


# Phase 282 D-18: a landing load prepares a first session at most once per this many seconds per
# trainer. A preparation that leaves no session (nothing to build from) would otherwise run again
# on every visit.
LANDING_PREP_COOLDOWN_S: Final[int] = 600
# Raw-rating prefilter margin beyond the band (platform scales differ; the band is checked on the
# pinned Elo). Blunder Check's FOREIGN_RAW_PREFILTER_MARGIN.
POOL_RAW_PREFILTER_MARGIN: Final[int] = 500
