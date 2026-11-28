"""Tests for POST /api/library/facepalm-score (Phase 266).

AC-1: the endpoint returns what the stored-flaw model returns for the same inputs.
AC-2: an unusable line gives 200 with nulls; bad input gives 422; no auth gives 401.
"""

from __future__ import annotations

import uuid

import chess
import httpx
import pytest

from app.main import app
from app.services.blunder_check_feedback import type_line_facts, type_line_of
from app.services.blunder_check_rules import FACEPALM_LIBRARY_LAMBDA
from app.services.facepalm_inputs import facepalm_material_inputs
from app.services.facepalm_score import FacepalmFacts, facepalm_score, facepalm_type_of
from tests.services.line_material_fixtures import LINE_FIXTURES

ENDPOINT = "/api/library/facepalm-score"

# Label 35: the blunderer takes a pawn and the opponent queens at ply 3 (a material loss).
_FIXTURE = next(f for f in LINE_FIXTURES if f.label_n == 35)
# Any legal line from the pre-blunder position works as the best line.
_BEST_PV = "b6b5 a3b2 g2e4"
_PLAYED_PROB = 0.4
_BEST_PROB = 0.2
_REPLY_PROB = 0.6


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "fen": _FIXTURE.pre_fen,
        "played_uci": _FIXTURE.played_uci,
        "best_pv": _BEST_PV,
        "refutation_pv": _FIXTURE.line,
        "played_prob": _PLAYED_PROB,
        "best_prob": _BEST_PROB,
        "reply_prob": _REPLY_PROB,
    }
    payload.update(overrides)
    return payload


async def _token() -> str:
    email = f"facepalm-live-{uuid.uuid4().hex[:12]}@example.com"
    password = "testpass123!"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        reg = await client.post("/api/auth/register", json={"email": email, "password": password})
        assert reg.status_code in (200, 201), reg.text
        login = await client.post(
            "/api/auth/jwt/login", data={"username": email, "password": password}
        )
        assert login.status_code == 200, login.text
        return str(login.json()["access_token"])


async def _post(payload: dict[str, object], token: str | None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(ENDPOINT, json=payload, headers=headers)


@pytest.mark.asyncio
async def test_score_and_type_match_the_stored_flaw_model() -> None:
    response = await _post(_payload(), await _token())
    assert response.status_code == 200, response.text

    inputs = facepalm_material_inputs(
        chess.Board(_FIXTURE.pre_fen), _FIXTURE.played_uci, _FIXTURE.line, _BEST_PV
    )
    assert inputs.loss is not None and inputs.loss > 0
    assert inputs.missed is not None
    expected = facepalm_score(
        FacepalmFacts(
            played_prob=_PLAYED_PROB,
            loss=inputs.loss,
            missed=inputs.missed,
            best_prob=_BEST_PROB,
            reply_prob=_REPLY_PROB,
        ),
        lam=FACEPALM_LIBRARY_LAMBDA,
    )
    assert expected is not None
    body = response.json()
    assert body["facepalm_score"] == pytest.approx(expected)
    assert body["facepalm_type"] == facepalm_type_of(inputs.loss, inputs.missed)
    assert body["facepalm_type"] == "allowed_loss"
    # The avatar's type line, derived as for a stored blunder in the puzzle reveal (Phase 264).
    facts = type_line_facts(
        chess.Board(_FIXTURE.pre_fen), _FIXTURE.played_uci, _FIXTURE.line, _BEST_PV, "allowed_loss"
    )
    expected_line = type_line_of(
        loss=inputs.loss, missed=inputs.missed, type_swing=facts.swing, type_mate=facts.mate
    )
    assert body["type_line"] == expected_line
    assert body["type_line"] == "allowed_material"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"refutation_pv": ""},  # no line
        {"refutation_pv": "h7h8"},  # a quiet one-move line is too short to settle depth 3
        {"played_uci": "a1a8"},  # illegal move
        {"reply_prob": None},  # an allowed loss needs the reply probability
    ],
)
async def test_unscorable_inputs_give_nulls(overrides: dict[str, object]) -> None:
    response = await _post(_payload(**overrides), await _token())
    assert response.status_code == 200, response.text
    assert response.json() == {"facepalm_score": None, "facepalm_type": None, "type_line": None}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"fen": "not a fen"},
        {"played_prob": 1.5},
        {"reply_prob": -0.1},
        {"refutation_pv": "a3b2 " * 200},
    ],
)
async def test_invalid_input_is_rejected(overrides: dict[str, object]) -> None:
    response = await _post(_payload(**overrides), await _token())
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_missed_mate_type_line() -> None:
    """A quiet move that misses a mate in one gets the "missed_mate" line."""
    # White mates with Qxh7# (queen h5 + bishop d3); Qe2 misses it and Black replies quietly.
    fen = "r1b2rk1/pppn1ppp/8/3p3Q/8/3B4/PPP2PPP/RNB1K2R w KQ - 0 1"
    response = await _post(
        _payload(
            fen=fen,
            played_uci="h5e2",
            best_pv="h5h7",
            refutation_pv="b7b6 e2e3 c8b7 e1g1 a7a6",
            played_prob=0.05,
            best_prob=0.3,
            reply_prob=0.2,
        ),
        await _token(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["facepalm_type"] == "missed_win"
    assert body["type_line"] == "missed_mate"


@pytest.mark.asyncio
async def test_requires_auth() -> None:
    response = await _post(_payload(), None)
    assert response.status_code == 401
