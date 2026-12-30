"""The rules version cannot be forgotten (Phase 282 D-11, AC-1).

Stored keys carry `THREAT_RULES_VERSION`, bumped by hand with every rule change. This test pins a
fingerprint of the rule registry per version: every constant of `threat_check_rules.py` that can
alter a key or a verdict, and every default of `GraderRules`. Changing one of them without bumping
the version fails here; after a bump the new version's fingerprint is added to `_PINNED` (the
failure message prints it).

What it cannot see: a change to grader code that is not behind a `GraderRules` switch. The project
convention covers that (every rule change is a switch measured against the labels,
`scripts/threat_check/measure_rules.py`), and the comment on the constant says so.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json

from app.services import threat_check_rules as rules
from app.services.threat_check_rules import THREAT_REGRADE_FROM_VERSION, THREAT_RULES_VERSION
from app.services.threat_grader import DEFAULT_RULES

# Constants that cannot change a stored key or verdict: the version itself, the timer and points
# (points are frozen per served window when a session is composed), session composition, the pool
# and the preparation budget. Every other UPPER_CASE name of the registry is fingerprinted, so a
# new constant is in the fingerprint unless it is listed here on purpose.
_NOT_KEY_RELEVANT = frozenset(
    {
        "THREAT_RULES_VERSION",
        # SEED-261220-e4v: which stored windows are regraded, not how a key is graded.
        "THREAT_REGRADE_FROM_VERSION",
        "QUESTION_SECONDS",
        "THREAT_POINTS",
        "SMALLER_THREAT_POINTS",
        "NO_THREAT_POINTS",
        "UNCLEAR_POINTS",
        "BETTER_MOVE_POINTS",
        "MOVE_ANIMATION_MS",
        "FEEDBACK_HOLD_MS",
        "ANSWER_GRACE_MS",
        "THREAT_CHECK_SESSION_WINDOWS",
        "WINDOW_MIN_QUESTIONS",
        "WINDOW_MAX_QUESTIONS",
        "MAX_PLAYED_THROUGH_MOVES",
        "OWN_ORIGIN_SHARE",
        "POOL_RATING_BAND",
        "POOL_MIN_STOCK",
        "MAX_ANCHOR_ATTEMPTS_PER_WINDOW",
        "PREP_BATCH_GAMES",
        "MAX_OWN_PREP_BATCHES",
        "POOL_SAMPLE_PERCENTS",
        "POOL_RAW_PREFILTER_MARGIN",
        # Phase 282 D-17, D-18: the operator fill's grid and the landing-load cooldown.
        "POOL_FILL_MIN_ELO",
        "POOL_FILL_MAX_ELO",
        "POOL_FILL_CELL_WIDTH",
        "POOL_FILL_CELL_TARGET",
        "THREAT_CHECK_SIZE_MAX",
        "LANDING_PREP_COOLDOWN_S",
    }
)
# Imported into the registry module, not defined there.
_FOREIGN_NAMES = frozenset(
    {
        "BLUNDER_CHECK_SESSION_WINDOWS",
        "BLUNDER_ES_LOW",
        "FOREIGN_RATING_BAND",
        # Phase 285: fingerprinted under its registry name, THREAT_MAIA_DEFAULT_ELO.
        "DEFAULT_USER_LEVEL_ELO",
    }
)

# rules version -> fingerprint of the registry at that version. Append, never edit an old entry.
_PINNED: dict[int, str] = {
    1: "5e181e4b57283ca7",
    # Rule round 5 (Phase 282 D-10): three new `GraderRules` switches.
    2: "fb5505e492b69c15",
    # Rule round 6 (Phase 282 D-45, D-46): the veto's two bars and three new `GraderRules` fields.
    3: "bfdd1aa8349907e7",
    # The veto covers the smaller threats (Phase 282 D-47).
    4: "65fd595c3e8b3ca5",
    # One veto bar and the deeper searches behind it (Phase 282 D-48).
    5: "0d15108930e276c7",
    # Questions up to an eval of +4.5 (QUESTION_MAX_EVAL_CP, 2026-12-20).
    6: "69dcfd8981647f45",
    # Rule round 7 (2026-12-20): pins in the capture count (`exchange_pins`).
    7: "477b63a2774f7eae",
    # Rule round 8 (Phase 285, SEED-261220-s7t): two question exclusions in the preparation, the
    # Maia cut (THREAT_KEY_MIN_MAIA_PROB, THREAT_MAIA_DEFAULT_ELO) and engine-only keys
    # (ENGINE_ONLY_KEYS_ASKED). They change which questions exist, not a key.
    8: "57e86291fa927990",
    # Rule round 9 (2026-12-25): an engine-only key is asked when its loss is forced
    # (FORCED_LOSS_MIN_MATERIAL, FORCED_LOSS_DEFENCES, FORCED_LOSS_ES_MARGIN).
    9: "67968d4a35462f5a",
    # Rule round 10 (2026-12-30), the Disagree reports 5, 10, 17 and 22: a win about as strong as the
    # key (THREAT_CLOSE_WIN_MARGIN), a pawn win that a good defence holds (PAWN_HELD_ES_MARGIN)
    # unless it costs clearly more than the threats beside it (HELD_STAYS_ES_MARGIN).
    10: "f1fcbc420743098c",
}


def _registry() -> dict[str, object]:
    return {
        name: getattr(rules, name)
        for name in sorted(vars(rules))
        if name.isupper() and name not in _NOT_KEY_RELEVANT and name not in _FOREIGN_NAMES
    }


def rules_fingerprint() -> str:
    payload = {"registry": _registry(), "grader_rules": dataclasses.asdict(DEFAULT_RULES)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def test_registry_change_needs_a_version_bump() -> None:
    fingerprint = rules_fingerprint()
    assert THREAT_RULES_VERSION in _PINNED, (
        f"THREAT_RULES_VERSION is {THREAT_RULES_VERSION}: pin its fingerprint, "
        f'_PINNED[{THREAT_RULES_VERSION}] = "{fingerprint}"'
    )
    assert _PINNED[THREAT_RULES_VERSION] == fingerprint, (
        "The Threat Check rule registry changed without a version bump. Bump "
        "THREAT_RULES_VERSION in app/services/threat_check_rules.py and pin "
        f'_PINNED[<new version>] = "{fingerprint}". Stored keys of the old version are then '
        "prepared again (Phase 282 D-12)."
    )


def test_version_is_the_newest_pin_and_every_version_differs() -> None:
    assert THREAT_RULES_VERSION == max(_PINNED)
    assert len(set(_PINNED.values())) == len(_PINNED)


def test_exclusions_name_real_constants() -> None:
    # A renamed constant must not drop out of (or into) the fingerprint unnoticed.
    registry_names = {name for name in vars(rules) if name.isupper()}
    assert _NOT_KEY_RELEVANT <= registry_names
    assert _FOREIGN_NAMES <= registry_names
    assert _registry(), "nothing is fingerprinted"


def test_the_regrade_floor_is_not_above_the_rules_version() -> None:
    # SEED-261220-e4v: the app deletes unserved windows below the floor. A floor above the
    # current version would make that every unserved window of the current rules.
    assert 1 <= THREAT_REGRADE_FROM_VERSION <= THREAT_RULES_VERSION
