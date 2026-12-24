"""The daily in-process jobs run although prod restarts more than once a day.

Regression test (2026-12-24): both loops slept 24 hours before their first run, and every
deploy or reboot began that wait again, so frequent releases skipped the jobs for days.
"""

import asyncio
import importlib

import pytest

_HOUR_SECONDS = 60 * 60

_DAILY_LOOPS = [
    pytest.param(
        "app.services.eval_drain",
        "run_periodic_holed_game_resweep",
        "resweep_holed_games",
        id="holed_game_resweep",
    ),
    pytest.param(
        "app.services.guest_cleanup_service",
        "run_periodic_guest_cleanup",
        "cleanup_inactive_guests",
        id="guest_cleanup",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("module_path", "loop_attr", "job_attr"), _DAILY_LOOPS)
@pytest.mark.parametrize(
    ("uptime_hours", "expected_run_hours"),
    [
        pytest.param(0.5, [], id="not_during_boot"),
        pytest.param(6, [1], id="restarted_the_same_day"),
        pytest.param(50, [1, 25, 49], id="daily_after_the_first_run"),
    ],
)
async def test_daily_job_runs_soon_after_start_then_daily(
    monkeypatch: pytest.MonkeyPatch,
    module_path: str,
    loop_attr: str,
    job_attr: str,
    uptime_hours: float,
    expected_run_hours: list[int],
) -> None:
    """Drives the loop on a fake clock and stops it when the process would restart."""
    module = importlib.import_module(module_path)
    clock_seconds = 0.0
    run_hours: list[float] = []

    async def _fake_sleep(seconds: float) -> None:
        nonlocal clock_seconds
        clock_seconds += seconds
        if clock_seconds > uptime_hours * _HOUR_SECONDS:
            raise asyncio.CancelledError()

    async def _record_run(**_kwargs: object) -> int:
        run_hours.append(clock_seconds / _HOUR_SECONDS)
        return 0

    monkeypatch.setattr(f"{module_path}.asyncio.sleep", _fake_sleep)
    monkeypatch.setattr(module, job_attr, _record_run)

    with pytest.raises(asyncio.CancelledError):
        await getattr(module, loop_attr)()

    assert run_hours == expected_run_hours
