import asyncio
import hashlib
import os
import re
import urllib.parse
import uuid
from pathlib import Path

# Disable Sentry before any app imports — must precede app.core.config which
# reads SENTRY_DSN from env/.env.  Without this, test-triggered exceptions
# (e.g. mocked ValueError in import tests) leak to the real Sentry project.
os.environ["SENTRY_DSN"] = ""

# Use a full-length (32-byte) SECRET_KEY for tests so PyJWT does not emit
# InsecureKeyLengthWarning on every encode/decode. The production default
# "change-me-in-production" is 23 bytes, below RFC 7518 §3.2 minimum for HS256.
os.environ["SECRET_KEY"] = "test-secret-key-32-bytes-exactly-ok-for-hs256-tests"

# Pydantic-AI's built-in "test" provider prefix passes Agent(...) startup
# validation without requiring any real API key. Individual tests override
# via monkeypatch + TestModel/FunctionModel (see `fake_insights_agent`
# fixture added in a later plan). Must precede any `from app...` import so
# app/services/insights_llm module-level Agent construction (and the
# lifespan-time get_insights_agent() call in app/main.py) see the env var.
os.environ["PYDANTIC_AI_MODEL_INSIGHTS"] = "test"

import asyncpg
import chess
import fastapi_users.password
import pytest
import pytest_asyncio
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from collections.abc import AsyncGenerator
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.models.user import User

# Cheapest parameters argon2 accepts (memory in KiB, at least 8 per lane). The production
# defaults (64 MiB, 3 passes, 4 threads) cost ~50 ms per hash and per verify; nearly every router
# test registers and logs in a user, so hashing alone was about half of their run time, and more
# under xdist, where the workers compete for memory bandwidth. Same algorithm and code path, only
# the work factor changes. Patched at conftest import, before any module that builds a
# PasswordHelper at import time (app/services/guest_service.py) is loaded.
_TEST_ARGON2_TIME_COST = 1
_TEST_ARGON2_MEMORY_KIB = 8
_TEST_ARGON2_PARALLELISM = 1


def _cheap_argon2_hasher() -> Argon2Hasher:
    return Argon2Hasher(
        time_cost=_TEST_ARGON2_TIME_COST,
        memory_cost=_TEST_ARGON2_MEMORY_KIB,
        parallelism=_TEST_ARGON2_PARALLELISM,
    )


fastapi_users.password.Argon2Hasher = _cheap_argon2_hasher  # ty: ignore[invalid-assignment]  # test patch

# Expose the seeded_user fixture without requiring test modules to
# import it by name (import + parameter-name pytest fixture use triggers
# ruff F811 "redefined unused import" otherwise).
pytest_plugins = ["tests.seed_fixtures"]

# ---------------------------------------------------------------------------
# Per-run database isolation
#
# OVERVIEW
# --------
# (a) Each pytest session (and each xdist worker) gets its own database
#     "flawchess_test_<uid>_<worker>" / "flawchess_test_<pid>" cloned from the migrated template
#     "flawchess_test_template" via CREATE DATABASE ... TEMPLATE.  This removes
#     the session-start whole-schema ACCESS EXCLUSIVE lock (from the old
#     per-session table wipe) that blocked concurrent agent runs.
#
# (b) The template holds the migrated schema plus the seeded openings table, and
#     is auto-refreshed when its fingerprint (Alembic head + the openings seed's
#     sources, stored as the database comment) differs from the working tree's —
#     no manual rebuild step.
#     The refresh is serialized across concurrent runs by
#     pg_advisory_lock(_TEMPLATE_ADVISORY_LOCK_KEY): only the first run that
#     acquires the advisory lock performs the drop+remigrate; the others block
#     on the lock and then re-check drift after acquiring it, so they skip the
#     refresh and proceed directly to cloning.
#
# (c) Concurrent sessions are isolated from each other.  xdist run DBs carry
#     the session's PYTEST_XDIST_TESTRUNUID ("flawchess_test_<uid>_gw0"), so two
#     `pytest -n auto` sessions (e.g. from two worktrees) never share a name.
#     Each session holds a keeper connection to its own run DB for its whole
#     lifetime, opened while still holding the advisory lock that guards
#     creation, so a live run DB always shows at least one connection.
#
# (d) Killed runs self-heal: before creating its run DB, every session sweeps
#     flawchess_test_% databases (never the template) that have NO
#     connections — residue of a killed session, whose keeper died with it.
#     The sweep runs under the same advisory lock as creation.  It replaces
#     the old DROP-before-CREATE reaper, which dropped a concurrent session's
#     live gw0..gwN databases because names were only per-worker (SEED-201).
#
# (e) No manual template rebuild is ever needed.  After a migration the
#     template auto-refreshes on the next pytest run, paying migration and
#     seeding time once and serving all subsequent clones.
#
# Advisory lock key — reserved for flawchess test template refresh.
# This is a fixed, app-chosen 64-bit integer; any unique value is valid as a
# pg_advisory_lock key.  7_777_777_777 is reserved for this purpose
# cluster-wide.
_TEMPLATE_ADVISORY_LOCK_KEY: int = 7_777_777_777

# Name of the shared migrated template database.  All per-run clones are
# created from this template via CREATE DATABASE <run_db> TEMPLATE <template>.
_TEMPLATE_DB_NAME: str = "flawchess_test_template"

# Everything the seeded openings rows depend on. Part of the template fingerprint, so editing
# the TSV, the seed script or the hash function rebuilds the template.
_REPO_ROOT = Path(__file__).resolve().parent.parent
_OPENINGS_SEED_SOURCES: tuple[Path, ...] = (
    _REPO_ROOT / "app" / "data" / "openings.tsv",
    _REPO_ROOT / "scripts" / "seed_openings.py",
    _REPO_ROOT / "app" / "services" / "zobrist.py",
)

# Valid PostgreSQL identifier for a database name (lower-case, digits,
# underscore; must start with a letter or underscore; <=63 bytes).  DB names
# cannot be parameter-bound in DDL, so they are interpolated as raw SQL
# identifiers — this guard ensures an explicit TEST_DB_NAME override cannot
# carry a statement-injection payload.
_DB_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

# Prefix shared by every per-run DB; the orphan sweep matches on it.
_RUN_DB_PREFIX: str = "flawchess_test_"

# First id the users sequence hands out in a run DB. Must stay above every
# hard-coded test user id below it (see _run_db); hard-coded ids go below
# 10M or far above it (a run registers well under 10k users).
_REGISTERED_USER_ID_START: int = 10_000_000

# Characters of PYTEST_XDIST_TESTRUNUID (a uuid4 hex) kept in xdist run DB
# names: 48 bits is plenty to keep concurrent sessions apart, and
# prefix + uid + "_gwNNN" stays far below the 63-byte identifier limit.
_RUN_UID_LEN: int = 12


def _get_run_db_name() -> str:
    """Derive the per-run / per-worker database name.

    Priority order:
      1. TEST_DB_NAME env var — explicit override
      2. PYTEST_XDIST_WORKER env var — set by pytest-xdist to "gw0", "gw1", …,
         prefixed with the session's PYTEST_XDIST_TESTRUNUID (same in every
         worker of one run, different per run) so concurrent sessions never
         collide.  The worker name alone made a second `pytest -n auto` drop
         the first session's live DBs (SEED-201).
      3. os.getpid() fallback for serial (non-xdist) runs

    Returns a name like "flawchess_test_<uid>_gw0" or "flawchess_test_<pid>".
    DB names derive only from trusted sources (fixed prefix + xdist-set env
    var / PID / dev-controlled env var) — never from user/request input.
    The dev-controlled TEST_DB_NAME override is validated as a PostgreSQL
    identifier before it is interpolated into DDL.
    """
    explicit = os.environ.get("TEST_DB_NAME")
    if explicit:
        if not _DB_NAME_RE.match(explicit):
            raise ValueError(
                f"TEST_DB_NAME={explicit!r} is not a valid PostgreSQL identifier "
                r"(expected ^[a-z_][a-z0-9_]{0,62}$)"
            )
        return explicit
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        raw_uid = os.environ.get("PYTEST_XDIST_TESTRUNUID", "")
        uid = re.sub(r"[^a-z0-9]", "", raw_uid.lower())[:_RUN_UID_LEN] or str(os.getpid())
        name = f"{_RUN_DB_PREFIX}{uid}_{worker.lower()}"
        if not _DB_NAME_RE.match(name):
            raise ValueError(f"Derived xdist run DB name {name!r} is not a valid identifier")
        return name
    return f"{_RUN_DB_PREFIX}{os.getpid()}"


def _maint_dsn(test_db_url: str) -> str:
    """Return an asyncpg plain DSN pointing at the 'postgres' maintenance DB.

    asyncpg.connect() requires a plain postgresql:// URL (no +asyncpg scheme
    prefix).  DDL statements (CREATE/DROP DATABASE) must run outside a
    transaction — asyncpg connections are autocommit by default, which is
    exactly what we need (SQLAlchemy wraps every connection in a transaction
    and raises ActiveSQLTransactionError for these DDL statements).
    """
    p = urllib.parse.urlparse(test_db_url)
    return f"postgresql://{p.username}:{p.password}@{p.hostname}:{p.port}/postgres"


def _migrate_and_seed_template(template_url: str, original_url: str) -> None:
    """Migrate the template DB to Alembic head and seed openings (sync; run via asyncio.to_thread).

    Seeding the template rather than every clone: the seed replays 3641 PGNs and
    upserts row by row, 2-10 s that each xdist worker used to pay separately.

    Runs in a worker thread so Alembic's env.py — which calls asyncio.run()
    internally — gets a clean event loop.  Calling it directly from the running
    _ensure_template_fresh loop would raise RuntimeError; calling it from the
    sync test_engine fixture (the previous approach) released the advisory lock
    before migration finished, letting a concurrent worker drop the half-migrated
    template.  Threading keeps the migration inside the locked
    critical section.

    MANDATORY: patch settings.DATABASE_URL because alembic/env.py overwrites
    AlembicConfig's sqlalchemy.url from settings.DATABASE_URL at load time, and
    seed_openings() connects to it. Restored in finally.
    """
    from scripts.seed_openings import seed_openings

    settings.DATABASE_URL = template_url
    try:
        cfg = AlembicConfig("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", template_url)
        alembic_command.upgrade(cfg, "head")
        asyncio.run(seed_openings())
    finally:
        settings.DATABASE_URL = original_url


def _alembic_head() -> str:
    """Return the current Alembic head revision from migration scripts.

    Pure-Python call — no DB connection required.
    """
    cfg = AlembicConfig("alembic.ini")
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None, "No alembic head found — broken migration chain"
    return head


def _template_fingerprint() -> str:
    """Identify the template's contents: Alembic head plus a digest of the openings seed sources.

    Hex digits and the revision id only, so it is safe to interpolate into COMMENT ON DATABASE
    (which takes no bind parameters).
    """
    digest = hashlib.sha256()
    for path in _OPENINGS_SEED_SOURCES:
        digest.update(path.read_bytes())
    return f"{_alembic_head()}-{digest.hexdigest()}"


async def _ensure_template_fresh(maint_dsn: str) -> None:
    """Bootstrap flawchess_test_template under an advisory lock.

    Compares the working tree's fingerprint against the one stored as the template's
    database comment. On drift (or if the template is missing), terminates lingering
    connections, drops the old template, creates a fresh empty one from template1,
    migrates it to Alembic head and seeds openings — all inside the advisory-locked
    critical section. The comment is written last, so a refresh killed halfway
    leaves no fingerprint and is redone.

    The advisory lock serializes concurrent refreshes cluster-wide: only the
    first run performs the drop+recreate+migrate; the others block on the lock,
    then re-check drift after acquiring it and find the template already up to
    date.

    The Alembic migration runs INSIDE the lock (via asyncio.to_thread
    so Alembic's internal asyncio.run() gets a clean worker-thread loop).  The
    previous approach returned the template URL and migrated in the sync caller
    AFTER this coroutine closed its lock-holding connection — that released the
    lock before migration finished, letting a second worker observe a template
    with no alembic_version table, judge it stale, and DROP it mid-migration.
    Holding the lock across the migration closes that race.

    asyncpg connections are autocommit by default — no BEGIN is injected, so
    CREATE DATABASE / DROP DATABASE work natively.
    """
    fingerprint = _template_fingerprint()
    original_url = settings.DATABASE_URL
    p = urllib.parse.urlparse(maint_dsn)
    template_url = (
        f"postgresql+asyncpg://{p.username}:{p.password}@{p.hostname}:{p.port}/{_TEMPLATE_DB_NAME}"
    )
    admin = await asyncpg.connect(maint_dsn)
    try:
        await admin.execute(f"SELECT pg_advisory_lock({_TEMPLATE_ADVISORY_LOCK_KEY})")
        try:
            # Re-check AFTER acquiring the lock — a concurrent run may have
            # already refreshed the template while we were waiting.
            stored = await admin.fetchval(
                "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = $1",
                _TEMPLATE_DB_NAME,
            )

            if stored != fingerprint:
                # Terminate lingering connections to the template before DROP
                # (ObjectInUseError otherwise).
                await admin.execute(
                    """SELECT pg_terminate_backend(pid) FROM pg_stat_activity
                       WHERE datname = $1 AND pid <> pg_backend_pid()""",
                    _TEMPLATE_DB_NAME,
                )
                await admin.execute(f"DROP DATABASE IF EXISTS {_TEMPLATE_DB_NAME}")
                await admin.execute(f"CREATE DATABASE {_TEMPLATE_DB_NAME} TEMPLATE template1")
                # Migrate and seed INSIDE the lock.  asyncio.to_thread gives
                # Alembic's env.py asyncio.run() a fresh loop while the
                # lock-holding `admin` connection stays open in this loop.
                await asyncio.to_thread(_migrate_and_seed_template, template_url, original_url)
                await admin.execute(f"COMMENT ON DATABASE {_TEMPLATE_DB_NAME} IS '{fingerprint}'")
        finally:
            await admin.execute(f"SELECT pg_advisory_unlock({_TEMPLATE_ADVISORY_LOCK_KEY})")
    finally:
        await admin.close()


async def _sweep_orphan_run_dbs(admin: asyncpg.Connection) -> None:
    """Drop per-run DBs left behind by killed sessions.

    Caller MUST hold the advisory lock.  A DB counts as orphaned when no
    backend is connected to it: every live session keeps a keeper connection
    on its run DB (opened under this same lock in _create_run_db), so a
    zero-connection flawchess_test_% DB can only belong to a dead session.
    The template is excluded by name and by datistemplate.
    """
    rows = await admin.fetch(
        """SELECT d.datname FROM pg_database d
           WHERE d.datname LIKE $1 AND d.datname <> $2 AND NOT d.datistemplate
             AND NOT EXISTS (SELECT 1 FROM pg_stat_activity a WHERE a.datname = d.datname)""",
        _RUN_DB_PREFIX.replace("_", r"\_") + "%",
        _TEMPLATE_DB_NAME,
    )
    for row in rows:
        name: str = row["datname"]
        if not _DB_NAME_RE.match(name):
            continue
        try:
            await admin.execute(f"DROP DATABASE IF EXISTS {name}")
        except asyncpg.exceptions.ObjectInUseError:
            # Someone connected between the check and the drop: not an orphan.
            continue


async def _create_run_db(maint_dsn: str, run_db_name: str) -> asyncpg.Connection:
    """Sweep orphaned run DBs, clone a fresh run DB, and return its keeper.

    Sweep, CREATE and the keeper connection all happen under the advisory
    lock, so another session's sweep can never observe this run DB in its
    connection-less window between CREATE and first use.  The caller keeps the
    returned connection open for the session's lifetime and closes it before
    dropping the run DB.  asyncpg autocommit runs the DDL outside a
    transaction.
    """
    admin = await asyncpg.connect(maint_dsn)
    try:
        await admin.execute(f"SELECT pg_advisory_lock({_TEMPLATE_ADVISORY_LOCK_KEY})")
        try:
            await _sweep_orphan_run_dbs(admin)
            await admin.execute(f"CREATE DATABASE {run_db_name} TEMPLATE {_TEMPLATE_DB_NAME}")
            # A run DB never has to survive a crash, so commits need not wait for the disk.
            # Per database: the dev DB in the same cluster keeps its durability.
            await admin.execute(f"ALTER DATABASE {run_db_name} SET synchronous_commit = off")
            p = urllib.parse.urlparse(maint_dsn)
            return await asyncpg.connect(
                host=p.hostname,
                port=p.port,
                user=p.username,
                password=p.password,
                database=run_db_name,
            )
        finally:
            await admin.execute(f"SELECT pg_advisory_unlock({_TEMPLATE_ADVISORY_LOCK_KEY})")
    finally:
        await admin.close()


async def _drop_run_db(maint_dsn: str, run_db_name: str) -> None:
    """Drop the per-run database at session teardown.

    Called AFTER engine.sync_engine.dispose() to close the SQLAlchemy pool.
    Uses WITH (FORCE) (PostgreSQL 14+) to terminate any residual connections
    that survived the pool dispose — e.g. async connections from session-scoped
    pytest-asyncio fixtures that outlive the sync test_engine teardown point.
    """
    admin = await asyncpg.connect(maint_dsn)
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {run_db_name} WITH (FORCE)")
    finally:
        await admin.close()


def _quiet_connection_lost(loop: asyncio.AbstractEventLoop, context: dict[str, object]) -> None:
    """Swallow the benign 'unexpected connection_lost() call' teardown noise.

    Per-run DB teardown drops the database WITH (FORCE) (see _drop_run_db),
    which server-side terminates any asyncpg connection still attached to it —
    e.g. the per-run engine's pool connections (sync dispose doesn't send a
    graceful Terminate) or a session-scoped fixture connection that outlived
    dispose.  asyncpg raises
    ConnectionError('unexpected connection_lost() call') into that connection's
    orphaned waiter future; with nothing awaiting it, asyncio's default handler
    logs it to stderr at loop close.  The drop is intentional and the session
    is already over, so this is pure teardown noise — suppress exactly this
    error and defer everything else to the default handler.
    """
    exc = context.get("exception")
    if isinstance(exc, ConnectionError) and "connection_lost" in str(exc):
        return
    loop.default_exception_handler(context)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _silence_connection_lost_noise() -> AsyncGenerator[None, None]:
    """Install the connection_lost teardown-noise filter on the session loop.

    Session-scoped + autouse so it runs on the same session event loop that
    owns the connections the per-run-DB WITH (FORCE) drop terminates
    (asyncio_default_*_loop_scope = "session").  The handler stays set for the
    loop's lifetime, including the loop-close pass where the orphaned
    connection_lost futures would otherwise be logged to stderr.
    """
    asyncio.get_running_loop().set_exception_handler(_quiet_connection_lost)
    yield


@pytest_asyncio.fixture(scope="session")
async def _run_db() -> AsyncGenerator[str, None]:
    """Create this session's run DB, keep it alive, drop it at teardown.

    Setup:
      1. Ensure flawchess_test_template is up to date with Alembic head
         (advisory-lock-guarded refresh; re-checked after lock acquisition).
      2. Under the same advisory lock: sweep orphaned run DBs, CREATE DATABASE
         <run_db> TEMPLATE <template>, and open the keeper connection.
      3. Yield the run DB name.

    Teardown (runs after test_engine's, which disposes the pool first): close
    the keeper, then DROP DATABASE ... WITH (FORCE).

    Async on the session loop (asyncio_default_fixture_loop_scope =
    "session") so the keeper connection lives for the whole session; an
    asyncio.run() throwaway loop would close it on return.
    """
    run_db_name = _get_run_db_name()
    maint = _maint_dsn(settings.DATABASE_URL_TEST)
    await _ensure_template_fresh(maint)
    keeper = await _create_run_db(maint, run_db_name)
    # Bug fix: tests hard-code user ids (1, 2, 601, ...) and call ensure_test_user,
    # which silently reuses an existing row. Users registered through the real
    # auth endpoint commit past the db_session rollback and took sequence ids
    # 1..~800, so in serial CI the seeded-portfolio user (committed games) landed
    # on a hard-coded id and its games leaked into that test (802 in
    # test_stats_service.py, 801 in test_game_repository.py). Starting the
    # sequence far above every hard-coded id keeps registered users out of reach.
    await keeper.execute(
        "SELECT setval(pg_get_serial_sequence('users', 'id'), $1, false)",
        _REGISTERED_USER_ID_START,
    )
    try:
        yield run_db_name
    finally:
        try:
            await keeper.close()
        finally:
            await _drop_run_db(maint, run_db_name)


@pytest.fixture(scope="session")
def test_engine(_run_db: str):
    """Create a per-run async engine on this session's run DB.

    Session-scoped: created once per pytest session (and once per xdist worker
    subprocess), disposed at teardown.  The run DB itself is created and
    dropped by the _run_db fixture.

    Setup:
      1. Patch settings.DATABASE_URL to the per-run DB URL so all code that
         opens its own sessions (on_after_login, LastActivityMiddleware, etc.)
         also hits the per-run DB.
      2. Yield the async engine.

    Teardown ordering is STRICT:
      - engine.sync_engine.dispose() FIRST (releases SQLAlchemy pool connections)
      - Restore settings.DATABASE_URL
      - _run_db teardown then closes its keeper and drops the run DB
    """
    original_url = settings.DATABASE_URL
    run_db_name = _run_db

    p = urllib.parse.urlparse(settings.DATABASE_URL_TEST)
    run_db_url = (
        f"postgresql+asyncpg://{p.username}:{p.password}@{p.hostname}:{p.port}/{run_db_name}"
    )

    # Patch settings.DATABASE_URL to the per-run DB.  All downstream code that
    # opens its own sessions flows through this single patch point unchanged —
    # override_get_async_session, db_session, and fresh_test_user all resolve
    # through the engine yielded here.
    settings.DATABASE_URL = run_db_url
    engine = create_async_engine(run_db_url, echo=False)

    try:
        yield engine
    finally:
        # Teardown: dispose engine BEFORE _run_db drops the DB.  Wrapped so
        # settings.DATABASE_URL is always restored even if dispose raises.
        try:
            engine.sync_engine.dispose()
        finally:
            settings.DATABASE_URL = original_url


@pytest.fixture(autouse=True, scope="session")
def override_get_async_session(test_engine):
    """Route all DB sessions to the test DB.

    Session-scoped autouse: active for the entire test session.
    Overrides both the FastAPI DI dependency AND the module-level
    async_session_maker so that code bypassing DI (e.g. on_after_login)
    also hits the test DB.
    """
    import app.core.database as db_module
    import app.middleware.last_activity as activity_module
    import app.repositories.llm_log_repository as llm_log_repo_module
    import app.routers.auth as auth_router_module
    import app.services.eval_queue_service as eval_queue_module
    import app.users as users_module
    from app.core.database import get_async_session, get_engine
    from app.main import app as fastapi_app

    test_session_maker = async_sessionmaker(test_engine, expire_on_commit=False)

    # Patch async_session_maker everywhere it's imported, so non-DI code
    # (e.g. UserManager.on_after_login, LastActivityMiddleware, create_llm_log's
    # own-session write path, enqueue_tier1_game) also uses the test DB.
    original_db_session_maker = db_module.async_session_maker
    original_users_session_maker = users_module.async_session_maker
    original_activity_session_maker = activity_module.async_session_maker
    original_llm_log_repo_session_maker = llm_log_repo_module.async_session_maker
    # enqueue_tier1_game opens its own session via async_session_maker
    # captured at module import time.  Patch the service module binding so enqueue
    # calls during router tests hit the test DB.
    original_eval_queue_session_maker = eval_queue_module.async_session_maker
    # google_callback writes last_login through its own import-time binding. Unpatched,
    # the Google-link tests passed locally against the dev DB but failed in CI (no dev DB).
    original_auth_router_session_maker = auth_router_module.async_session_maker
    db_module.async_session_maker = test_session_maker
    users_module.async_session_maker = test_session_maker
    activity_module.async_session_maker = test_session_maker
    llm_log_repo_module.async_session_maker = test_session_maker
    eval_queue_module.async_session_maker = test_session_maker
    auth_router_module.async_session_maker = test_session_maker

    async def _test_session_generator():
        async with test_session_maker() as session:
            yield session
            await session.commit()

    fastapi_app.dependency_overrides[get_async_session] = _test_session_generator
    # /api/health probes the DB through the ``get_engine`` dependency
    # (its own bounded connection, not the request session), so it must be routed
    # to the per-run test engine too. Without this, any test that touches
    # /api/health outside tests/test_health.py hits the app's configured engine,
    # which exists locally (dev DB) but not in CI, where it returned 503.
    fastapi_app.dependency_overrides[get_engine] = lambda: test_engine
    yield
    fastapi_app.dependency_overrides.pop(get_async_session, None)
    fastapi_app.dependency_overrides.pop(get_engine, None)
    db_module.async_session_maker = original_db_session_maker
    users_module.async_session_maker = original_users_session_maker
    activity_module.async_session_maker = original_activity_session_maker
    llm_log_repo_module.async_session_maker = original_llm_log_repo_session_maker
    eval_queue_module.async_session_maker = original_eval_queue_session_maker
    auth_router_module.async_session_maker = original_auth_router_session_maker


@pytest_asyncio.fixture(autouse=True, scope="module")
async def _no_committed_games_left_behind(
    override_get_async_session: None, test_engine
) -> AsyncGenerator[None, None]:
    """Fail the module that leaves committed games behind.

    Bug fix: the eval lanes (entry backlog, tier-3 and tier-4 lotteries) read the whole games
    table, so a leftover game made an unrelated test on the same xdist worker fail, only for
    some splits (test_entry_lease_gate_below_threshold got 200 instead of 204). Autouse at
    module scope: set up before the module's own fixtures, so it checks after their teardown.
    """
    yield
    async with test_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT u.email, count(*) FROM games g JOIN users u ON u.id = g.user_id "
                "GROUP BY u.email ORDER BY u.email"
            )
        )
        left = {email: count for email, count in rows}
    assert not left, f"committed games left behind (use the games_cleanup fixture): {left}"


@pytest.fixture(autouse=True)
def reset_in_process_rate_limiters() -> None:
    """Clear the in-process sliding-window limiters before every test.

    `guest_create_limiter` (per-IP), `feedback_limiter` (per-user), and
    `reset_password_limiter` (per-email) are all module-level
    singletons that persist for the whole process. Under serial execution
    every test shares one process and one ASGI test-client IP, so
    guest-create / feedback / reset-password calls accumulate across unrelated
    tests until the limit trips and an endpoint returns 429 instead of its
    success body (e.g. KeyError: 'access_token'). Under xdist each worker is a
    separate process so the bleed stays under the cap, which is why this only
    flaked in CI. Resetting per-test makes both modes deterministic.
    """
    from app.core.feedback_rate_limiter import feedback_limiter
    from app.core.ip_rate_limiter import guest_create_limiter
    from app.core.reset_password_rate_limiter import reset_password_limiter

    guest_create_limiter._timestamps.clear()
    feedback_limiter._timestamps.clear()
    reset_password_limiter._timestamps.clear()


@pytest.fixture(autouse=True)
def reset_blob_claim_leases() -> None:
    """Clear the in-process tier-4 claim leases before every test (SEED-261119-c7l).

    Module-level state, like the limiters above: a test that leases a game through
    /flaw-blob-lease or claim_eval_job without submitting would otherwise leave it
    excluded from the lottery in later tests sharing the process.
    """
    from app.services import blob_claim_lease

    blob_claim_lease.reset_for_tests()


@pytest.fixture(autouse=True)
def _no_landing_preparation(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No Threat Check preparation is spawned by the landing's prepare request in tests (Phase 282
    D-18).

    The landing schedules a background run that samples games across the whole database and
    searches with the engine, on connections that outlive the test. A test of the landing-load
    preparation itself requests `real_landing_preparation` and patches what it needs.
    """
    if "real_landing_preparation" in request.fixturenames:
        return
    from app.services import threat_check_prep

    monkeypatch.setattr(threat_check_prep, "schedule_landing_preparation", lambda user_id: False)


@pytest.fixture
def real_landing_preparation() -> None:
    """Opt out of `_no_landing_preparation`: the test exercises the landing-load scheduling."""


@pytest.fixture
def threat_check_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """A settings row created on first touch gets Threat Check switched off (Phase 282).

    For the tests of the puzzle and blunder-check day rules that were written before the third
    mode: at the default size of 3 every scheduled day of theirs would also need a finished
    Threat Check session. A module asks for it with
    `pytestmark = pytest.mark.usefixtures("threat_check_off")`. Rows a test inserts by hand (the
    table's default applies there) set `threat_check_per_session=0` themselves. The three-mode
    rule has its own tests, which do not use this fixture. Sparring (Phase 288) is off here too.
    """
    from app.repositories import train_repository

    monkeypatch.setattr(train_repository, "DEFAULT_THREAT_CHECK_PER_SESSION", 0)
    monkeypatch.setattr(train_repository, "DEFAULT_SPARRING_GAMES_PER_DAY", 0)


@pytest.fixture
def sparring_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """A settings row created on first touch gets Sparring switched off (Phase 288): for the tests
    of the three modes before it, as `threat_check_off` above. Rows inserted by hand set
    `sparring_games_per_day=0` themselves."""
    from app.repositories import train_repository

    monkeypatch.setattr(train_repository, "DEFAULT_SPARRING_GAMES_PER_DAY", 0)


@pytest.fixture(autouse=True)
def _no_sparring_helper_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live Sparring grading runs in threads under test (Phase 288): a game started over HTTP would
    otherwise spawn two helper processes per xdist worker. Tests of the helpers import the module's
    functions themselves."""
    from app.services import sparring_workers

    monkeypatch.setattr(sparring_workers, "live_executor", lambda: None)


@pytest.fixture(autouse=True)
def _no_onboarding_sessions(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compose every Train session as a normal one unless the test opts in (Phase 284).

    A fresh test user has an unfinished reveal tour and no earlier session, so without this
    stub every composition test would run as an onboarding session: no red herrings, own
    blunders only above the onboarding cut. The tests about normal composition (herring share,
    recency order, the per-game cap) would then all need a finished tour in their setup. A test
    about onboarding requests the `onboarding_sessions` fixture and gets the real rule.
    """
    if "onboarding_sessions" in request.fixturenames:
        return
    from app.services import train_onboarding

    def _never(*, reveal_tour_stage: int, prior_sessions: int) -> bool:
        return False

    monkeypatch.setattr(train_onboarding, "is_onboarding_session", _never)


@pytest.fixture
def onboarding_sessions() -> None:
    """Opt in to the real onboarding rule (disables the autouse `_no_onboarding_sessions`)."""


@pytest.fixture(autouse=True)
def _threat_check_asks_every_question(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the Threat Check preparation an asker that asks every graded question (Phase 285).

    The production asker reads Maia, and the suite starts no Maia session: without this stub
    every preparation would find Maia absent and build nothing, and each of the many tests about
    building, composing and serving windows would have to bring its own asker. A test about the
    exclusions or about a missing Maia sets `threat_check_prep.new_asker` itself (a later
    `monkeypatch.setattr` wins).
    """
    from app.services import threat_check_prep
    from tests.threat_check_stubs import AskAll

    monkeypatch.setattr(threat_check_prep, "new_asker", AskAll)


@pytest.fixture(autouse=True)
def _stub_foreign_draw(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the Train foreign-blunder draw with an empty stub (Phase 263).

    The draw samples OTHER users' games across the whole database, so without this stub any
    composition test would fill its short session from another test's committed games (research
    Pitfall 4) and the suite would depend on what happens to be committed. A test that exercises
    the real draw requests the `real_foreign_draw` fixture, seeds its own strangers and pins the
    solver level to 2600 (raw 2700), where no other test seeds.
    """
    if "real_foreign_draw" in request.fixturenames:
        return
    from app.repositories import train_repository

    async def _no_foreign_candidates(*args: object, **kwargs: object) -> list[object]:
        return []

    monkeypatch.setattr(train_repository, "_draw_foreign_candidates", _no_foreign_candidates)


@pytest.fixture
def real_foreign_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    """Opt in to the real foreign draw, sampling every game (TABLESAMPLE 100) so tests are exact.

    Requesting this fixture disables the autouse `_stub_foreign_draw`. The draw stays global
    across users: the test seeds its own non-guest strangers, deletes committed rows in
    `finally`, and pins the solver level to 2600 (three rated games at raw 2700) where no other
    test seeds. That pin isolates the band step only: the nearest-first step has no distance
    cap (review IN-07), so a test asserting an exact count uses `real_foreign_band_draw`.
    """
    from app.services import train_foreign

    steps = tuple(
        train_foreign.ForeignDrawStep(sample_percent=100.0, nearest=step.nearest)
        for step in train_foreign.FOREIGN_FILLER_DRAW_STEPS
    )
    monkeypatch.setattr(train_foreign, "FOREIGN_FILLER_DRAW_STEPS", steps)


@pytest.fixture
def real_foreign_band_draw(real_foreign_draw: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real foreign draw restricted to its band step, for tests asserting an exact result.

    Review IN-07: pinning the solver to level 2600 keeps other tests' rows out of the BAND step
    only. The nearest-first step has no distance cap, so with one seeded game it would also draw
    any committed non-guest game with a servable blunder left in the worker database, at any
    rating, and break an exact-count assertion. A test that asserts how many puzzles were
    composed (or that none were) requests this fixture; the nearest statement keeps its own
    direct tests in tests/repositories/test_train_foreign.py.
    """
    from app.services import train_foreign

    band_steps = tuple(step for step in train_foreign.FOREIGN_FILLER_DRAW_STEPS if not step.nearest)
    monkeypatch.setattr(train_foreign, "FOREIGN_FILLER_DRAW_STEPS", band_steps)


# Games of the committed stranger pool below: enough that a default 6-puzzle session, the
# reconstruction slack and a few extra draws are all covered.
FOREIGN_FILLER_POOL_GAMES = 8
# A user with no rated games composes at the 1500 fallback level, so the pool sits at raw 1500.
FOREIGN_FILLER_POOL_RATING = 1500


@pytest_asyncio.fixture
async def foreign_filler_pool(real_foreign_draw: None, test_engine) -> AsyncGenerator[None, None]:
    """Commit a pool of a stranger's qualifying blunders (Phase 263), then delete it.

    For tests that need a user WITHOUT games to compose a full session: with the lichess filler
    gone, the foreign draw is the only filler, and the autouse `_stub_foreign_draw` returns
    nothing. Requests `real_foreign_draw`, so the real draw runs against these rows.

    It commits rows (the router tests run the app on its own sessions), so it cleans up in
    `finally`. A test using it may assert how many puzzles were composed but never WHICH games
    were drawn: leaked committed rows from other modules at raw 1500 could join the draw (tests
    that need membership pin the solver to 2600 as in tests/repositories/test_train_foreign.py).
    """
    from tests.blunder_check_seed import delete_games
    from tests.train_foreign_seed import add_foreign_blunder_game, add_stranger

    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    game_ids: list[int] = []
    async with maker() as session, session.begin():
        stranger_id = await add_stranger(session, label="foreign-filler-pool")
        for _ in range(FOREIGN_FILLER_POOL_GAMES):
            game_ids.append(
                await add_foreign_blunder_game(
                    session, owner_id=stranger_id, owner_rating=FOREIGN_FILLER_POOL_RATING
                )
            )
    try:
        yield
    finally:
        await delete_games(test_engine, game_ids)
        async with maker() as session, session.begin():
            await session.execute(delete(User).where(User.id == stranger_id))


@pytest.fixture
def starting_board() -> chess.Board:
    """Return a fresh starting-position chess board."""
    return chess.Board()


@pytest.fixture
def empty_board() -> chess.Board:
    """Return an empty chess board (no pieces)."""
    board = chess.Board()
    board.clear()
    return board


async def ensure_test_user(session: AsyncSession, user_id: int) -> None:
    """Create a test user with the given ID if it doesn't already exist.

    Needed because user_id columns have FK constraints to the users table.
    """
    existing = (await session.execute(select(User).where(User.id == user_id))).unique()
    if existing.scalar_one_or_none() is None:
        session.add(
            User(id=user_id, email=f"test-{user_id}@example.com", hashed_password="fakehash")
        )
        await session.flush()


@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Provide an AsyncSession wrapped in a transaction that is rolled back after each test.

    Uses the per-run test DB engine (the flawchess_test_<pid|worker> clone)
    bound by the test_engine fixture. Each test runs inside a transaction that
    is always rolled back, so tests do not pollute each other even without
    cleanup code.
    """
    async with test_engine.connect() as conn:
        # Begin a transaction that we'll roll back at the end
        await conn.begin()
        # Bind a session to this connection
        session = AsyncSession(bind=conn, expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            await conn.rollback()


@pytest_asyncio.fixture
async def fresh_test_user(test_engine) -> AsyncGenerator[User, None]:
    """A committed User that survives outside the db_session rollback scope.

    Required because create_llm_log opens its OWN async session
    via async_session_maker() and commits independently — the rollback-scoped
    db_session fixture cannot observe its writes, and rows inserted against a
    user_id FK must point at a user that actually exists in the DB, not one
    that will disappear at transaction rollback.

    On teardown, the user is deleted (not rolled back). ON DELETE CASCADE on
    llm_logs.user_id removes any log rows created during
    the test in the same teardown step.
    """
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        user = User(
            email=f"llm-log-test-{uuid.uuid4()}@example.com",
            hashed_password="x",
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
    yield user
    async with session_maker() as session:
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()


@pytest_asyncio.fixture(scope="module")
async def engine_started():
    """Start Stockfish once per requesting test module.

    Module-scoped so the UCI process is shared across the engine wrapper tests
    instead of restarting per test. Not session-scoped, and the only place tests
    start the module-level pool: a pool left running serves every later test in
    the process, and tests that expect no engine then silently run real searches
    (two in tests/test_eval_worker_endpoints.py took 4 s instead of 0.1 s each). Skips silently if the resolved Stockfish
    binary is missing (the individual tests handle the skipif marker). Keys on
    the same path the engine resolves so it works with a dev install at
    ~/.local/stockfish/sf, not only a binary literally named `stockfish` on PATH.
    """
    import os

    from app.services.engine import _STOCKFISH_PATH, start_engine, stop_engine

    if not (os.path.isfile(_STOCKFISH_PATH) and os.access(_STOCKFISH_PATH, os.X_OK)):
        yield
        return
    await start_engine()
    try:
        yield
    finally:
        await stop_engine()


@pytest.fixture
def fake_insights_agent(monkeypatch: pytest.MonkeyPatch):
    """Factory fixture that monkeypatches get_insights_agent() with a TestModel.

    Usage:
        def test_x(fake_insights_agent, sample_report):
            fake_insights_agent(sample_report)  # any subsequent call to
            # get_insights_agent() returns an Agent wrapping TestModel
            # that yields sample_report.

    Also clears the lru_cache on entry so prior cached Agents don't leak.
    """
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel
    from app.schemas.insights import EndgameInsightsReport
    from app.services import insights_llm

    # Save reference to the real cached function BEFORE monkeypatching so
    # teardown can clear it (monkeypatch restores AFTER our yield teardown runs,
    # so insights_llm.get_insights_agent would still be the lambda during teardown).
    original_get_insights_agent = insights_llm.get_insights_agent

    def _install(report: EndgameInsightsReport) -> None:
        original_get_insights_agent.cache_clear()
        fake = Agent(
            TestModel(custom_output_args=report.model_dump()),
            output_type=EndgameInsightsReport,
        )
        monkeypatch.setattr(
            "app.services.insights_llm.get_insights_agent",
            lambda: fake,
        )

    yield _install

    # Teardown: clear cache on the original lru_cache function so the real
    # Agent is rebuilt on next use. (monkeypatch restores the name binding
    # after this teardown, so we must use the saved reference.)
    original_get_insights_agent.cache_clear()
