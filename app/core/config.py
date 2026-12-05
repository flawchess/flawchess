from typing import Literal

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Populate os.environ from .env so third-party libraries that read provider
# API keys directly (e.g. pydantic-ai's GoogleProvider reading GOOGLE_API_KEY)
# can see them. pydantic-settings only loads .env into the Settings object,
# not into the process environment.
load_dotenv()

# Insecure placeholder SECRET_KEY. Booting a non-development environment with this
# value is a deploy-blocker (see assert_secret_key_configured); JWTs signed with a
# publicly-known key are trivially forgeable.
DEFAULT_SECRET_KEY = "change-me-in-production"


class Settings(BaseSettings):
    # DATABASE_URL is what the running app (and Alembic) connect to. The four
    # DATABASE_URL_* variants are the single source of truth for the per-target
    # URLs used by maintenance scripts that take a `--db dev|benchmark|prod`
    # flag; resolve them via db_url_for_target() rather than port-swapping
    # DATABASE_URL. All are reached over localhost (dev/benchmark via Docker,
    # prod via the SSH tunnel from bin/prod_db_tunnel.sh). Override in .env.
    DATABASE_URL: str = "postgresql+asyncpg://flawchess:flawchess@localhost:5432/flawchess"
    DATABASE_URL_DEV: str = "postgresql+asyncpg://flawchess:flawchess@localhost:5432/flawchess"
    DATABASE_URL_TEST: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/flawchess_test"
    DATABASE_URL_PROD: str = "postgresql+asyncpg://flawchess:flawchess@localhost:15432/flawchess"
    DATABASE_URL_BENCHMARK: str = "postgresql+asyncpg://flawchess_benchmark:flawchess_benchmark@localhost:5433/flawchess_benchmark"
    DB_ECHO: bool = False
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    GOOGLE_OAUTH_CLIENT_ID: str = ""
    GOOGLE_OAUTH_CLIENT_SECRET: str = ""
    BACKEND_URL: str = "http://localhost:8000"
    # Frontend base URL — used to build OAuth redirect back to SPA
    FRONTEND_URL: str = "http://localhost:5173"
    # Same-origin dev tunnels (Tailscale/ngrok) allowed to drive the Google OAuth
    # round-trip, in addition to FRONTEND_URL. Comma-separated origins. For these
    # the SPA and /api share one HTTPS host, so the OAuth redirect base == origin.
    OAUTH_TUNNEL_ORIGINS: str = ""
    # "development" enables CORS for localhost:5173 and drops the Secure flag on auth cookies (so cookies work over plain HTTP in local dev)
    ENVIRONMENT: str = "production"
    SENTRY_DSN: str = ""  # Empty string = Sentry disabled (dev default)
    SENTRY_TRACES_SAMPLE_RATE: float = 0.0  # 0.0 = no traces (dev default)

    # Pydantic-AI model string for endgame insights. Empty string
    # is treated as "unconfigured" — app/main.py lifespan calls
    # get_insights_agent() which raises UserError on the empty string, aborting
    # startup. Accepts any pydantic-ai model string, e.g.
    # "anthropic:claude-haiku-4-5-20251001", "google:gemini-3.5-flash".
    # Tests use the built-in "test" provider (see tests/conftest.py).
    PYDANTIC_AI_MODEL_INSIGHTS: str = ""
    # When true, insights service strips `report.overview = ""` before
    # returning to client. Full overview still persists in llm_logs.response_json
    # for offline analysis — log is source of truth, response is policy-gated
    # view.
    INSIGHTS_HIDE_OVERVIEW: bool = False

    # Google Gemini thinking controls. Only applied when PYDANTIC_AI_MODEL_INSIGHTS
    # starts with "google:" or "google-cloud:". Silently ignored for other
    # providers (Anthropic, OpenAI, test).
    #
    # GEMINI_THINKING_LEVEL:  Gemini 3+ knob — "minimal", "low", "medium", or
    #   "high", in increasing reasoning depth / token cost / latency. "minimal"
    #   is the cheapest/fastest (Google's equivalent of the old 2.5
    #   thinking_budget=0). Gemini 3.5's own default is "medium"; we default to
    #   "low" to keep insights cheap and fast.
    # GEMINI_THINKING_BUDGET: Gemini 2.5 knob — explicit token cap. 0 disables
    #   thinking entirely. Ignored on Gemini 3 (which uses thinking_level).
    # GEMINI_INCLUDE_THOUGHTS: when True, Google returns thoughts_token_count in
    #   usage metadata so the insights service can persist them to
    #   llm_logs.thinking_tokens for cost attribution.
    GEMINI_THINKING_LEVEL: Literal["minimal", "low", "medium", "high"] = "low"
    GEMINI_THINKING_BUDGET: int = 0
    GEMINI_INCLUDE_THOUGHTS: bool = True

    # Automatic background full-eval toggle. When False, the automatic picks (tier-3
    # idle backlog and the tier-4/4b spare-capacity backfills on the bundled claim
    # path) are suppressed. Tier-1 (explicit, on-demand single-game request) is
    # UNAFFECTED, so on-demand analysis still works.
    # Default False (safe for dev/CI so a local backend doesn't pin every core on the
    # hundreds-of-thousands-game backlog). Prod opts in explicitly via its .env.
    EVAL_AUTO_DRAIN_ENABLED: bool = False

    # Best-move backfill toggle. When False (default),
    # the tier-4b spare-capacity lottery is suppressed even when
    # EVAL_AUTO_DRAIN_ENABLED is True (BOTH gates are checked — see
    # claim_eval_job's bundled scope=None path). Independent from
    # EVAL_AUTO_DRAIN_ENABLED so prod can pause best-move backfill without
    # disabling all idle drain. A dedicated /bestmove-lease + /bestmove-submit
    # endpoint pair (mirroring the flaw-blob isolation pattern) makes best-move
    # backfill shed-able to the remote worker fleet, so this flag gates BOTH the
    # in-process backend drain AND the worker-facing lease endpoint (single
    # switch), not just backend load.
    # Default False; enable in prod deliberately after observing backend RSS/CPU.
    BEST_MOVE_BACKFILL_ENABLED: bool = False

    # Serve the tier-4 flaw-blob backfill BEFORE the tier-3 idle backlog (Phase 252).
    # Default False: on prod tier-3 is new user games and must stay ahead. The
    # benchmark instance on :8001 sets it True (bin/run_benchmark_backend.sh),
    # because there tier-3 is a weeks-long analysis tranche nobody waits on, and
    # with the default order it starved the flaw-line re-walk completely. See
    # claim_eval_job: the idle scope answers "no work" while blob work is pending
    # (so remote workers fall through to /flaw-blob-lease), and the bundled path
    # tries tier-4 first.
    BLOB_BACKFILL_BEFORE_IDLE: bool = False

    # Benchmark full-game-analysis lane selection gate. When True, every
    # lottery/claim lane the worker fleet can reach --
    # tier-3 derived, tier-4 blob, tier-4b bestmove (eval_queue_service.py), and
    # the entry-ply probe + canonical claim (eval_remote.py / eval_entry.py,
    # which also covers the in-process server-pool drain since it shares
    # the same claim) -- narrows its candidate query to games present in
    # benchmark_selection. See app/services/eval_utils.py's selection_gate_clause().
    # The explicit tier-1/2 queue (eval_jobs) is deliberately NOT gated: it is fed
    # only by explicit user-requested enqueue, never a lottery, and is out of reach
    # on the benchmark instance for a structural reason (no enqueue surface there) --
    # see docs/benchmark-lane-runbook.md's per-rung table. This flag exists ONLY
    # for the benchmark backend instance running on :8001 against the benchmark
    # Postgres on :5433. Unlike
    # EVAL_AUTO_DRAIN_ENABLED and BEST_MOVE_BACKFILL_ENABLED above (which prod
    # DOES enable), prod's .env must NEVER set this true -- doing so would
    # silently change what prod's lottery claims, gating prod's live traffic
    # against a benchmark-only table that does not exist on prod's DB. Default
    # False (safe for dev/CI/prod).
    BENCHMARK_SELECTION_GATE_ENABLED: bool = False

    # Eval-source homogenization for the benchmark full-game-analysis lane.
    # When True, the derived
    # is_lichess_eval_game boolean is forced False everywhere it is computed
    # (see app/services/eval_utils.py's derive_is_lichess_eval_game -- the
    # SINGLE derivation point all seven call sites route through). This makes
    # the drain write path store our own engine's eval_cp instead of
    # preserving lichess's, writes the terminal's eval as the last move's
    # after-eval (lichess-eval games search the terminal for its pv only), and lets
    # game_flaws classify from our Stockfish rather than lichess's imported
    # evals -- so a §6-style analyzed-vs-unanalyzed comparison is not
    # confounded by eval source. games.lichess_evals_at itself is
    # deliberately left untouched by this flag and remains the §6 selection
    # marker -- only the derived boolean is overridden. Accepted
    # knock-on: this also drops the eval_drain.py best-move identity-key
    # substitution that keeps lichess's stored best_move as the candidate
    # identity key, so the engine's own best move becomes the identity key
    # instead -- which is the intended, more correct behavior. Like
    # BENCHMARK_SELECTION_GATE_ENABLED above, this flag exists ONLY for the
    # benchmark backend instance; prod's .env must NEVER set this true.
    # Default False (safe for dev/CI/prod).
    BENCHMARK_HOMOGENIZE_EVAL_SOURCE: bool = False

    # Operator token for the remote eval worker.
    # Empty string = endpoints return 403 (disabled in dev/CI).
    # Prod sets a strong random secret in .env.
    EVAL_OPERATOR_TOKEN: str = ""

    # Operator token the remote eval worker presents to its FALLBACK backend,
    # i.e. the benchmark instance's own EVAL_OPERATOR_TOKEN.
    # Read ONLY by scripts/remote_eval_worker.py as the default for
    # --fallback-token; no backend ever reads this name, so unlike the benchmark
    # gate flags it is safe to keep in .env -- a dev backend loading the same
    # .env is unaffected by it. Empty = no default, so --fallback-token (or,
    # failing that, the primary token) applies as before.
    EVAL_FALLBACK_OPERATOR_TOKEN: str = ""

    # Name the remote eval worker reports as (X-Worker-Id; shows up in
    # worker_heartbeats and the leased_by columns). Read ONLY by
    # scripts/remote_eval_worker.py as the default for --worker-id, which
    # overrides it; no backend reads this name. At most 16 chars. Empty = a
    # random id is generated at each start, as before.
    EVAL_WORKER_ID: str = ""

    # ONNX Runtime intra-op threads for the backend's one Maia session. 1 = each
    # inference call runs on its caller's thread. 0 = ORT's own default (one thread
    # per core), which was the behaviour until 2026-11-19: on the 8-core prod box
    # every flaw-blob submit's inline Maia re-score then spread over all cores,
    # concurrent submits fought over them, and the backend sat at 100% CPU with a
    # 1.9 s median submit. Measured on 16 cores: same wall time per call (~78 ms),
    # 78 ms CPU per position at 1 thread vs ~610 ms at the default, and 36 vs 24
    # positions/s with three concurrent callers.
    MAIA_INTRA_OP_THREADS: int = 1

    # The benchmark :8001 instance's OWN operator token. Read by
    # bin/run_benchmark_backend.sh, which passes it as that process's
    # EVAL_OPERATOR_TOKEN on the command line; declared here so it is documented
    # alongside the other two rather than being an undeclared .env key. No
    # backend reads this name directly, so -- like EVAL_FALLBACK_OPERATOR_TOKEN
    # and unlike the BENCHMARK_* flags -- it is safe to keep in .env. Worker
    # boxes present the same value as EVAL_FALLBACK_OPERATOR_TOKEN.
    EVAL_BENCHMARK_OPERATOR_TOKEN: str = ""

    # Expected Stockfish version string (version gate).
    # e.g. "Stockfish 18". Empty = any version accepted (dev/CI).
    # Prod sets to the version installed on the server.
    EXPECTED_SF_VERSION: str = ""

    # VAPID keypair for Web Push. Empty PUBLIC or
    # PRIVATE key means push is disabled: GET /push/vapid-public-key 404s,
    # POST /push/subscribe 503s, no send is ever attempted. Every dev/test/CI
    # run works with zero setup. Generate a real pair with
    # `uv run python scripts/gen_vapid_keys.py` and paste into
    # /opt/flawchess/.env only — never committed, never auto-generated into
    # the database (that would put the private key in every DB dump).
    # Rotating the key invalidates every existing subscription — rotate
    # only on key compromise, and truncate push_subscriptions when you do.
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_SUBJECT: str = "push@flawchess.com"

    # Resend transactional email. Empty string = unconfigured:
    # email_service.is_email_configured() returns False and every send is a
    # no-op, mirroring the VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY "empty = disabled"
    # contract above. Every dev/test/CI run works with zero setup.
    RESEND_API_KEY: str = ""
    MAIL_FROM: str = "noreply@flawchess.com"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()


def assert_secret_key_configured() -> None:
    """Fail closed if a non-development environment still uses the default SECRET_KEY.

    Mirrors the deploy-blocker pattern in get_insights_agent(): called from the
    app lifespan at startup (NOT at import time) so maintenance scripts and Alembic —
    which import ``settings`` but never sign tokens — are unaffected. A default
    SECRET_KEY in production means every JWT is forgeable, so we abort startup rather
    than serve auth with a publicly-known signing key (code-review 2026-07-02, #1.2).

    Raises:
        RuntimeError: ENVIRONMENT is not "development" and SECRET_KEY is the default.
    """
    if settings.ENVIRONMENT != "development" and settings.SECRET_KEY == DEFAULT_SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY is still the insecure default in a non-development environment "
            f"(ENVIRONMENT={settings.ENVIRONMENT!r}). Set a strong random SECRET_KEY in "
            ".env before starting the server."
        )


# Maintenance scripts (reindex_table, gen_benchmarks, …) accept a
# `--db` flag and resolve the connection URL through here, so the DATABASE_URL_*
# settings above are the one place credentials/hosts/ports are configured.
DbTarget = Literal["dev", "test", "prod", "benchmark"]


def db_url_for_target(target: str) -> str:
    """Resolve a script ``--db`` target to its configured async DB URL.

    ``target`` is one of ``DbTarget`` (typed loosely as ``str`` because callers
    pass argparse values). Reads the matching ``DATABASE_URL_*`` setting (sourced
    from ``.env``). Raises ``ValueError`` for an unknown target.
    """
    urls: dict[str, str] = {
        "dev": settings.DATABASE_URL_DEV,
        "test": settings.DATABASE_URL_TEST,
        "prod": settings.DATABASE_URL_PROD,
        "benchmark": settings.DATABASE_URL_BENCHMARK,
    }
    try:
        return urls[target]
    except KeyError:
        raise ValueError(f"Unknown DB target: {target!r}. Must be one of: {sorted(urls)}") from None
