"""Integration tests for GET/PUT /users/me/profile endpoints.

Uses httpx.AsyncClient with ASGITransport to test the FastAPI app directly.
Each test class uses a module-scoped user so registration only happens once per module.
"""

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import get_async_session
from app.main import app
from app.models.user import User


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def unique_email(prefix: str = "user") -> str:
    """Generate a unique email address for each test run."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register_and_login(client: httpx.AsyncClient, email: str, password: str) -> str:
    """Register a user and return their JWT access token."""
    await client.post("/api/auth/register", json={"email": email, "password": password})
    login_resp = await client.post(
        "/api/auth/jwt/login",
        data={"username": email, "password": password},
    )
    return login_resp.json()["access_token"]


async def _register_login_and_get_id(
    client: httpx.AsyncClient, email: str, password: str
) -> tuple[int, str]:
    """Register a user, login, and return (user_id, access_token).

    Used by tests that need to flip `beta_enabled` via a direct DB
    UPDATE — matches the "direct DB op only" contract.
    """
    reg = await client.post("/api/auth/register", json={"email": email, "password": password})
    user_id = int(reg.json()["id"])
    login_resp = await client.post(
        "/api/auth/jwt/login",
        data={"username": email, "password": password},
    )
    return user_id, login_resp.json()["access_token"]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="module")
async def auth_headers() -> dict[str, str]:
    """Register a user once per module and return auth headers."""
    email = unique_email("profile")
    password = "testpassword123"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, email, password)

    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# GET /users/me/profile
# ---------------------------------------------------------------------------


class TestGetProfile:
    @pytest.mark.asyncio
    async def test_get_profile_returns_null_usernames(self, auth_headers):
        """GET /users/me/profile returns 200 with null usernames for a new user."""
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/api/users/me/profile", headers=auth_headers)

        assert resp.status_code == 200
        body = resp.json()
        assert "chess_com_username" in body
        assert "lichess_username" in body
        assert body["chess_com_username"] is None
        assert body["lichess_username"] is None

    @pytest.mark.asyncio
    async def test_get_profile_unauthenticated(self):
        """GET /users/me/profile without auth returns 401."""
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/api/users/me/profile")

        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# PUT /users/me/profile
# ---------------------------------------------------------------------------


class TestPutProfile:
    @pytest.mark.asyncio
    async def test_put_profile_updates_usernames(self):
        """PUT /users/me/profile updates both usernames and GET confirms the values."""
        email = unique_email("profile_update")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, password)
            headers = {"Authorization": f"Bearer {token}"}

            # Update both usernames
            put_resp = await client.put(
                "/api/users/me/profile",
                json={
                    "chess_com_username": "magnus2024",
                    "lichess_username": "magnus_lichess",
                },
                headers=headers,
            )
            assert put_resp.status_code == 200
            put_body = put_resp.json()
            assert put_body["chess_com_username"] == "magnus2024"
            assert put_body["lichess_username"] == "magnus_lichess"

            # GET confirms updates persisted
            get_resp = await client.get("/api/users/me/profile", headers=headers)
            assert get_resp.status_code == 200
            get_body = get_resp.json()
            assert get_body["chess_com_username"] == "magnus2024"
            assert get_body["lichess_username"] == "magnus_lichess"

    @pytest.mark.asyncio
    async def test_put_profile_unauthenticated(self):
        """PUT /users/me/profile without auth returns 401."""
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.put(
                "/api/users/me/profile",
                json={"chess_com_username": "testuser"},
            )

        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# User isolation — profile returns the authenticated user's own data
# ---------------------------------------------------------------------------


class TestProfileUserIsolation:
    @pytest.mark.asyncio
    async def test_profile_returns_own_email(self):
        """Each user's GET /users/me/profile must return their own email, not another user's."""
        email_a = unique_email("iso_a")
        email_b = unique_email("iso_b")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token_a = await _register_and_login(client, email_a, password)
            token_b = await _register_and_login(client, email_b, password)

            profile_a = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token_a}"},
            )
            profile_b = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token_b}"},
            )

        assert profile_a.status_code == 200
        assert profile_b.status_code == 200
        assert profile_a.json()["email"] == email_a
        assert profile_b.json()["email"] == email_b


# ---------------------------------------------------------------------------
# beta_enabled flag round-trip through /users/me/profile
# ---------------------------------------------------------------------------


class TestProfileBetaEnabled:
    @pytest.mark.asyncio
    async def test_profile_returns_beta_enabled_default_false(self):
        """A newly registered user has beta_enabled=False by default."""
        email = unique_email("beta_default")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, password)
            resp = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert "beta_enabled" in body
        assert body["beta_enabled"] is False

    @pytest.mark.asyncio
    async def test_profile_returns_beta_enabled_true_after_db_flip(self):
        """Direct DB UPDATE is the only way to enable the flag — verified by round-trip."""
        from sqlalchemy import update

        from app.core.database import async_session_maker

        email = unique_email("beta_flip")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)

            # Flip beta_enabled via direct DB op (the only legitimate path).
            async with async_session_maker() as session:
                await session.execute(
                    update(User).where(User.id == user_id).values(beta_enabled=True)
                )
                await session.commit()

            resp = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        assert resp.json()["beta_enabled"] is True

    @pytest.mark.asyncio
    async def test_user_profile_update_does_not_change_beta_enabled(self):
        """UserProfileUpdate must not include beta_enabled.

        PUT /users/me/profile with a payload carrying beta_enabled=false leaves the
        DB-flipped True value unchanged because Pydantic v2 silently drops unknown
        fields via its default extra="ignore".
        """
        from sqlalchemy import update

        from app.core.database import async_session_maker

        email = unique_email("beta_mass_assign")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)
            headers = {"Authorization": f"Bearer {token}"}

            # Set the flag via direct DB op (the only legitimate path).
            async with async_session_maker() as session:
                await session.execute(
                    update(User).where(User.id == user_id).values(beta_enabled=True)
                )
                await session.commit()

            # Attempt to disable via PUT with a malicious payload.
            put_resp = await client.put(
                "/api/users/me/profile",
                json={"chess_com_username": "legit", "beta_enabled": False},
                headers=headers,
            )
            assert put_resp.status_code == 200
            # beta_enabled stays True because UserProfileUpdate ignores unknown fields.
            assert put_resp.json()["beta_enabled"] is True

            # GET confirms persistence — the flag was not silently flipped.
            get_resp = await client.get("/api/users/me/profile", headers=headers)
            assert get_resp.status_code == 200
            assert get_resp.json()["beta_enabled"] is True


# ---------------------------------------------------------------------------
# leaderboard_hidden round-trip through /users/me/profile
# ---------------------------------------------------------------------------


class TestProfileLeaderboardHidden:
    @pytest.mark.asyncio
    async def test_profile_leaderboard_hidden_defaults_false(self):
        email = unique_email("lb_default")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            resp = await client.get(
                "/api/users/me/profile", headers={"Authorization": f"Bearer {token}"}
            )
        assert resp.status_code == 200
        assert resp.json()["leaderboard_hidden"] is False

    @pytest.mark.asyncio
    async def test_put_leaderboard_hidden_true_persists(self):
        email = unique_email("lb_put_true")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            headers = {"Authorization": f"Bearer {token}"}
            put_resp = await client.put(
                "/api/users/me/profile", json={"leaderboard_hidden": True}, headers=headers
            )
            get_resp = await client.get("/api/users/me/profile", headers=headers)
        assert put_resp.status_code == 200
        assert put_resp.json()["leaderboard_hidden"] is True
        assert get_resp.json()["leaderboard_hidden"] is True

    @pytest.mark.asyncio
    async def test_put_without_leaderboard_field_leaves_it_unchanged(self):
        email = unique_email("lb_unchanged")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            headers = {"Authorization": f"Bearer {token}"}
            await client.put(
                "/api/users/me/profile", json={"leaderboard_hidden": True}, headers=headers
            )
            omitted = await client.put(
                "/api/users/me/profile", json={"chess_com_username": "x"}, headers=headers
            )
            explicit_null = await client.put(
                "/api/users/me/profile", json={"leaderboard_hidden": None}, headers=headers
            )
        assert omitted.status_code == 200
        assert omitted.json()["leaderboard_hidden"] is True
        assert explicit_null.json()["leaderboard_hidden"] is True

    @pytest.mark.asyncio
    async def test_put_leaderboard_hidden_false_unhides(self):
        email = unique_email("lb_put_false")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            headers = {"Authorization": f"Bearer {token}"}
            await client.put(
                "/api/users/me/profile", json={"leaderboard_hidden": True}, headers=headers
            )
            resp = await client.put(
                "/api/users/me/profile", json={"leaderboard_hidden": False}, headers=headers
            )
            get_resp = await client.get("/api/users/me/profile", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["leaderboard_hidden"] is False
        assert get_resp.json()["leaderboard_hidden"] is False

    @pytest.mark.asyncio
    async def test_put_leaderboard_hidden_non_boolean_is_422(self):
        email = unique_email("lb_bad_value")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            resp = await client.put(
                "/api/users/me/profile",
                json={"leaderboard_hidden": "maybe"},
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Bot-games settings round-trip through /users/me/profile (Phase 278 AC-2)
# ---------------------------------------------------------------------------


class TestProfileBotGamesSettings:
    @pytest.mark.asyncio
    async def test_defaults_lists_on_statistics_off(self):
        email = unique_email("bg_default")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            resp = await client.get(
                "/api/users/me/profile", headers={"Authorization": f"Bearer {token}"}
            )
        assert resp.status_code == 200
        assert resp.json()["bot_games_in_lists"] is True
        assert resp.json()["bot_games_in_statistics"] is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("field", "other", "value"),
        [
            ("bot_games_in_lists", "bot_games_in_statistics", False),
            ("bot_games_in_statistics", "bot_games_in_lists", True),
        ],
    )
    async def test_put_one_setting_leaves_the_other(self, field: str, other: str, value: bool):
        email = unique_email("bg_put")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            headers = {"Authorization": f"Bearer {token}"}
            before = await client.get("/api/users/me/profile", headers=headers)
            put_resp = await client.put(
                "/api/users/me/profile", json={field: value}, headers=headers
            )
            get_resp = await client.get("/api/users/me/profile", headers=headers)
        assert put_resp.status_code == 200
        assert put_resp.json()[field] is value
        assert get_resp.json()[field] is value
        assert get_resp.json()[other] is before.json()[other]

    @pytest.mark.asyncio
    async def test_put_commits_before_it_answers(self, monkeypatch, test_engine):
        """The refetch after a save must not depend on the commit that follows the response.

        ASGITransport hides that order, so the session dependency here never commits: only
        a commit inside the route makes the new value visible to the next request.
        """
        session_maker = async_sessionmaker(test_engine, expire_on_commit=False)

        async def _session_without_commit() -> AsyncIterator[AsyncSession]:
            async with session_maker() as session:
                yield session

        email = unique_email("bg_commit")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            headers = {"Authorization": f"Bearer {token}"}
            with monkeypatch.context() as patch:
                patch.setitem(app.dependency_overrides, get_async_session, _session_without_commit)
                await client.put(
                    "/api/users/me/profile", json={"bot_games_in_statistics": True}, headers=headers
                )
            resp = await client.get("/api/users/me/profile", headers=headers)
        assert resp.json()["bot_games_in_statistics"] is True

    @pytest.mark.asyncio
    async def test_put_non_boolean_is_422(self):
        email = unique_email("bg_bad_value")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, "testpassword123")
            resp = await client.put(
                "/api/users/me/profile",
                json={"bot_games_in_lists": "maybe"},
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# current_strength
# ---------------------------------------------------------------------------


class TestProfileCurrentStrength:
    @pytest.mark.asyncio
    async def test_profile_returns_null_current_strength_when_no_games_or_anchors(self):
        """A freshly registered user (no games, no anchors) gets field=None, present."""
        email = unique_email("current_strength_none")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, password)
            resp = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert "current_strength" in body
        assert body["current_strength"] is None
        assert "lichess_blitz_equivalent_rating" not in body

    @pytest.mark.asyncio
    async def test_profile_falls_back_to_blitz_anchor_when_no_qualifying_games(self):
        """Blitz anchor only, no games -> {rating, source: rating_anchor, rung: null}."""
        from app.core.database import async_session_maker
        from app.repositories.user_rating_anchors_repository import upsert_anchor

        email = unique_email("current_strength_anchor_only")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)

            async with async_session_maker() as session:
                await upsert_anchor(
                    session,
                    user_id=user_id,
                    time_control_bucket="blitz",
                    anchor_rating=1740,
                    n_chesscom_games=0,
                    n_lichess_games=25,
                    chesscom_median_native=None,
                    lichess_median_native=1740,
                )
                await session.commit()

            resp = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["current_strength"] == {
            "rating": 1740,
            "source": "rating_anchor",
            "rung": None,
        }

    @pytest.mark.asyncio
    async def test_profile_returns_null_when_only_non_blitz_anchors_and_no_games(self):
        """A user with only rapid/classical anchors (no blitz), no games -> None -- the
        blitz-bucket-only semantic is deliberate, not a bug."""
        from app.core.database import async_session_maker
        from app.repositories.user_rating_anchors_repository import upsert_anchor

        email = unique_email("current_strength_nonblitz")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)

            async with async_session_maker() as session:
                await upsert_anchor(
                    session,
                    user_id=user_id,
                    time_control_bucket="rapid",
                    anchor_rating=1600,
                    n_chesscom_games=0,
                    n_lichess_games=20,
                    chesscom_median_native=None,
                    lichess_median_native=1600,
                )
                await upsert_anchor(
                    session,
                    user_id=user_id,
                    time_control_bucket="classical",
                    anchor_rating=1550,
                    n_chesscom_games=0,
                    n_lichess_games=15,
                    chesscom_median_native=None,
                    lichess_median_native=1550,
                )
                await session.commit()

            resp = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["current_strength"] is None

    @pytest.mark.asyncio
    async def test_put_profile_returns_same_current_strength_as_get(self):
        """PUT /me/profile returns the same current_strength object as GET."""
        from app.core.database import async_session_maker
        from app.repositories.user_rating_anchors_repository import upsert_anchor

        email = unique_email("current_strength_put")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)

            async with async_session_maker() as session:
                await upsert_anchor(
                    session,
                    user_id=user_id,
                    time_control_bucket="blitz",
                    anchor_rating=1680,
                    n_chesscom_games=10,
                    n_lichess_games=0,
                    chesscom_median_native=1700,
                    lichess_median_native=None,
                )
                await session.commit()

            get_resp = await client.get(
                "/api/users/me/profile",
                headers={"Authorization": f"Bearer {token}"},
            )
            put_resp = await client.put(
                "/api/users/me/profile",
                json={"chess_com_username": "someuser"},
                headers={"Authorization": f"Bearer {token}"},
            )

        assert get_resp.status_code == 200
        assert put_resp.status_code == 200
        assert get_resp.json()["current_strength"] == put_resp.json()["current_strength"]
        assert put_resp.json()["current_strength"] == {
            "rating": 1680,
            "source": "rating_anchor",
            "rung": None,
        }

    @pytest.mark.asyncio
    async def test_recent_games_path_end_to_end(self):
        """25 committed rated human lichess blitz games outrank a differing blitz anchor."""
        import datetime

        from app.core.database import async_session_maker
        from app.models.game import Game
        from app.repositories.user_rating_anchors_repository import upsert_anchor

        email = unique_email("current_strength_recent_games")
        password = "testpassword123"
        now = datetime.datetime.now(datetime.timezone.utc)
        game_ids: list[int] = []

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)

            async with async_session_maker() as session:
                # Blitz anchor differs from the games' 1500 median -- the
                # recent-games path must win, not the anchor.
                await upsert_anchor(
                    session,
                    user_id=user_id,
                    time_control_bucket="blitz",
                    anchor_rating=1200,
                    n_chesscom_games=0,
                    n_lichess_games=30,
                    chesscom_median_native=None,
                    lichess_median_native=1200,
                )
                for i in range(25):
                    game = Game(
                        user_id=user_id,
                        platform="lichess",
                        platform_game_id=f"router-recent-{i}",
                        pgn="1. e4 e5 1-0",
                        result="1-0",
                        user_color="white",
                        rated=True,
                        is_computer_game=False,
                        white_rating=1500,
                        black_rating=1400,
                        time_control_str="180+2",
                        time_control_bucket="blitz",
                        played_at=now - datetime.timedelta(days=i),
                    )
                    session.add(game)
                    await session.flush()
                    game_ids.append(game.id)
                await session.commit()

            try:
                resp = await client.get(
                    "/api/users/me/profile",
                    headers={"Authorization": f"Bearer {token}"},
                )
            finally:
                # Committed non-guest games are tier-3 eval-lottery candidates
                # -- delete them again so they don't leak into unrelated tests.
                async with async_session_maker() as cleanup_session:
                    for game_id in game_ids:
                        game_row = await cleanup_session.get(Game, game_id)
                        if game_row is not None:
                            await cleanup_session.delete(game_row)
                    await cleanup_session.commit()

        assert resp.status_code == 200
        body = resp.json()
        current_strength = body["current_strength"]
        assert current_strength is not None
        assert current_strength["rating"] == 1500
        assert current_strength["source"] == "recent_games"
        rung = current_strength["rung"]
        assert rung is not None
        assert rung["platform"] == "lichess"
        assert rung["time_control_bucket"] == "blitz"
        assert rung["n_games"] == 25
        assert rung["window_days"] == 90
        assert rung["converted"] is False


# ---------------------------------------------------------------------------
# GET/PATCH /users/me/import-settings
# ---------------------------------------------------------------------------


class TestGetImportSettings:
    @pytest.mark.asyncio
    async def test_import_settings_defaults_for_new_user(self):
        """A user with no settings row gets app-layer defaults on first GET
        (bullet=false, blitz/rapid/classical=true, cap=1000) -- create-on-first-touch,
        same code path for guests and registered users.
        """
        email = unique_email("import_settings_default")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, password)
            resp = await client.get(
                "/api/users/me/import-settings",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["tc_bullet"] is False
        assert body["tc_blitz"] is True
        assert body["tc_rapid"] is True
        assert body["tc_classical"] is True
        assert body["game_cap"] == 1000
        assert body["imported_counts"] == {}


class TestImportSettingsImportedCounts:
    @pytest.mark.asyncio
    async def test_imported_counts_include_all_games_for_own_user_only(
        self, games_cleanup: list[int]
    ):
        """GET returns imported_counts matching ALL of the authenticated user's
        games -- including post-signup ones -- not just the pre-anchor backlog.

        The chips must read as an honest breakdown of
        the total game count. The seeded set includes a post-anchor rapid game;
        the old pre-anchor backlog count would have reported rapid:1, this must
        report rapid:2.
        """
        import datetime

        from app.core.database import async_session_maker
        from app.repositories.game_repository import bulk_insert_games

        def _row(
            user_id: int,
            platform_game_id: str,
            tc_bucket: str,
            played_at: datetime.datetime,
        ) -> dict:
            return {
                "user_id": user_id,
                "platform": "chess.com",
                "platform_game_id": platform_game_id,
                "platform_url": None,
                "pgn": '[Event "Test"]\n\n1. e4 *',
                "result": "1-0",
                "user_color": "white",
                "time_control_str": "600+0",
                "time_control_bucket": tc_bucket,
                "time_control_seconds": 600,
                "rated": True,
                "white_username": "u",
                "black_username": "o",
                "white_rating": 1600,
                "black_rating": 1550,
                "opening_name": None,
                "opening_eco": None,
                "played_at": played_at,
            }

        pre_anchor = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)
        # Well after account creation -> excluded from the pre-anchor backlog
        # count, but MUST be included in imported_counts.
        post_anchor = datetime.datetime(2099, 1, 1, tzinfo=datetime.timezone.utc)

        email_a = unique_email("import_settings_imported_a")
        email_b = unique_email("import_settings_imported_b")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id_a, token_a = await _register_login_and_get_id(client, email_a, password)
            games_cleanup.append(user_id_a)
            token_b = await _register_and_login(client, email_b, password)

            async with async_session_maker() as session:
                await bulk_insert_games(
                    session,
                    [
                        _row(user_id_a, f"blitz-{uuid.uuid4().hex}", "blitz", pre_anchor),
                        _row(user_id_a, f"blitz-{uuid.uuid4().hex}", "blitz", pre_anchor),
                        _row(user_id_a, f"rapid-{uuid.uuid4().hex}", "rapid", pre_anchor),
                        _row(user_id_a, f"rapid-{uuid.uuid4().hex}", "rapid", post_anchor),
                    ],
                )
                await session.commit()

            resp_a = await client.get(
                "/api/users/me/import-settings",
                headers={"Authorization": f"Bearer {token_a}"},
            )
            resp_b = await client.get(
                "/api/users/me/import-settings",
                headers={"Authorization": f"Bearer {token_b}"},
            )

        assert resp_a.status_code == 200
        assert resp_a.json()["imported_counts"] == {"chess.com": {"blitz": 2, "rapid": 2}}

        # User B has no games -- must not see user A's imported counts.
        assert resp_b.status_code == 200
        assert resp_b.json()["imported_counts"] == {}


class TestPatchImportSettings:
    @pytest.mark.asyncio
    async def test_import_settings_patch_then_get_roundtrip(self):
        """Persistence contract: PATCH persists and a subsequent GET returns
        exactly those values for that user only.
        """
        email = unique_email("import_settings_roundtrip")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, password)
            headers = {"Authorization": f"Bearer {token}"}

            patch_resp = await client.patch(
                "/api/users/me/import-settings",
                json={
                    "tc_bullet": False,
                    "tc_blitz": True,
                    "tc_rapid": True,
                    "tc_classical": True,
                    "game_cap": 3000,
                },
                headers=headers,
            )
            assert patch_resp.status_code == 200
            assert patch_resp.json()["game_cap"] == 3000

            get_resp = await client.get("/api/users/me/import-settings", headers=headers)

        assert get_resp.status_code == 200
        get_body = get_resp.json()
        assert get_body["tc_bullet"] is False
        assert get_body["tc_blitz"] is True
        assert get_body["tc_rapid"] is True
        assert get_body["tc_classical"] is True
        assert get_body["game_cap"] == 3000

    @pytest.mark.asyncio
    async def test_import_settings_patch_invalid_game_cap_returns_422(self):
        """game_cap=2500 (not in {1000,3000,5000}) is rejected by Pydantic's Literal
        before it can reach the DB.
        """
        email = unique_email("import_settings_invalid_cap")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token = await _register_and_login(client, email, password)
            resp = await client.patch(
                "/api/users/me/import-settings",
                json={
                    "tc_bullet": False,
                    "tc_blitz": True,
                    "tc_rapid": True,
                    "tc_classical": True,
                    "game_cap": 2500,
                },
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 422


class TestPatchImportSettingsCursorReset:
    """UAT-186 regression: the per-platform backfill cursor has already walked
    past months/chunks the OLD scope skipped, so a PATCH that EXPANDS scope
    (a TC turned on, or the cap raised) must reset the cursors -- otherwise a
    newly enabled TC's games in already-walked months are never fetched.
    Narrowing or no-op saves must NOT throw away walk progress.
    """

    _DEFAULTS = {
        "tc_bullet": False,
        "tc_blitz": True,
        "tc_rapid": True,
        "tc_classical": True,
        "game_cap": 1000,
    }

    async def _seed_settings_and_cursors(self, user_id: int) -> None:
        from app.core.database import async_session_maker
        from app.repositories import user_import_settings_repository

        async with async_session_maker() as session:
            await user_import_settings_repository.get_or_create_settings(session, user_id=user_id)
            await user_import_settings_repository.update_chesscom_backfill_cursor(
                session, user_id=user_id, year=2020, month=5
            )
            await user_import_settings_repository.update_lichess_backfill_cursor(
                session, user_id=user_id, until_ms=1_500_000_000_000
            )
            await session.commit()

    async def _read_cursors(self, user_id: int) -> tuple[tuple[int, int] | None, int | None]:
        from app.core.database import async_session_maker
        from app.repositories import user_import_settings_repository

        async with async_session_maker() as session:
            chesscom = await user_import_settings_repository.get_chesscom_backfill_cursor(
                session, user_id=user_id
            )
            lichess = await user_import_settings_repository.get_lichess_backfill_cursor(
                session, user_id=user_id
            )
        return chesscom, lichess

    @pytest.mark.asyncio
    async def test_enabling_a_tc_resets_backfill_cursors(self):
        email = unique_email("import_settings_cursor_tc")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)
            await self._seed_settings_and_cursors(user_id)

            resp = await client.patch(
                "/api/users/me/import-settings",
                json={**self._DEFAULTS, "tc_bullet": True},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200

        chesscom, lichess = await self._read_cursors(user_id)
        assert chesscom is None, f"chess.com cursor must reset on TC enable, got {chesscom}"
        assert lichess is None, f"lichess cursor must reset on TC enable, got {lichess}"

    @pytest.mark.asyncio
    async def test_raising_cap_resets_backfill_cursors(self):
        email = unique_email("import_settings_cursor_cap")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)
            await self._seed_settings_and_cursors(user_id)

            resp = await client.patch(
                "/api/users/me/import-settings",
                json={**self._DEFAULTS, "game_cap": 3000},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200

        chesscom, lichess = await self._read_cursors(user_id)
        assert chesscom is None, f"chess.com cursor must reset on cap raise, got {chesscom}"
        assert lichess is None, f"lichess cursor must reset on cap raise, got {lichess}"

    @pytest.mark.asyncio
    async def test_narrowing_and_noop_keep_backfill_cursors(self):
        email = unique_email("import_settings_cursor_keep")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            user_id, token = await _register_login_and_get_id(client, email, password)
            await self._seed_settings_and_cursors(user_id)
            headers = {"Authorization": f"Bearer {token}"}

            # Narrowing: disable a TC (rapid). Nothing previously skipped
            # becomes wanted, so walk progress must survive.
            narrowed = {**self._DEFAULTS, "tc_rapid": False}
            resp = await client.patch(
                "/api/users/me/import-settings", json=narrowed, headers=headers
            )
            assert resp.status_code == 200

            chesscom, lichess = await self._read_cursors(user_id)
            assert chesscom == (2020, 5), f"cursor must survive narrowing, got {chesscom}"
            assert lichess == 1_500_000_000_000, f"cursor must survive narrowing, got {lichess}"

            # No-op save of identical settings must also keep the cursors.
            resp = await client.patch(
                "/api/users/me/import-settings", json=narrowed, headers=headers
            )
            assert resp.status_code == 200

        chesscom, lichess = await self._read_cursors(user_id)
        assert chesscom == (2020, 5), f"cursor must survive a no-op save, got {chesscom}"
        assert lichess == 1_500_000_000_000, f"cursor must survive a no-op save, got {lichess}"


class TestImportSettingsUserIsolation:
    @pytest.mark.asyncio
    async def test_import_settings_cannot_read_or_write_another_users(self):
        """A GET/PATCH can never read or write another user's settings."""
        email_a = unique_email("import_settings_iso_a")
        email_b = unique_email("import_settings_iso_b")
        password = "testpassword123"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            token_a = await _register_and_login(client, email_a, password)
            token_b = await _register_and_login(client, email_b, password)

            # User A sets a distinctive game_cap.
            patch_resp = await client.patch(
                "/api/users/me/import-settings",
                json={
                    "tc_bullet": True,
                    "tc_blitz": True,
                    "tc_rapid": True,
                    "tc_classical": True,
                    "game_cap": 5000,
                },
                headers={"Authorization": f"Bearer {token_a}"},
            )
            assert patch_resp.status_code == 200

            # User B's GET must still see their own defaults, not A's values.
            resp_b = await client.get(
                "/api/users/me/import-settings",
                headers={"Authorization": f"Bearer {token_b}"},
            )

        assert resp_b.status_code == 200
        body_b = resp_b.json()
        assert body_b["tc_bullet"] is False
        assert body_b["game_cap"] == 1000
