from __future__ import annotations

import json
import logging
import signal
import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from app.core.clock import SLOT_TIMES, MarketClock, MarketPhase, decision_board_due_slot
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.services.trading_calendar_service import TradingCalendarService

if TYPE_CHECKING:
    from app.services.task_service import TaskService

logger = logging.getLogger(__name__)
STOP = False
SHANGHAI = ZoneInfo("Asia/Shanghai")
# APScheduler-style misfire grace: if the daemon is delayed by a provider call,
# coalesce all recently missed board slots to the latest one and run it once.
DECISION_BOARD_MISFIRE_GRACE_SECONDS = 180


def _stop(*_: object) -> None:
    global STOP
    STOP = True


# A disabled display host still handles stop signals. Leave its database
# engine, mappings and providers uninitialized until a real job needs them.
def session_scope():
    from app.db.session import session_scope as open_session

    return open_session()


def create_provider(settings):
    from app.providers.factory import create_provider as factory

    return factory(settings)


def _last_success(db, task_name: str) -> datetime | None:
    from sqlalchemy import select
    from app.models import TaskRun

    return db.scalar(
        select(TaskRun.finished_at)
        .where(TaskRun.task_name == task_name, TaskRun.status == "succeeded")
        .order_by(TaskRun.finished_at.desc())
        .limit(1)
    )


def _last_terminal_attempt(db, task_name: str) -> datetime | None:
    """Return the last completed attempt, regardless of success or failure."""
    from sqlalchemy import select
    from app.models import TaskRun

    return db.scalar(
        select(TaskRun.finished_at)
        .where(
            TaskRun.task_name == task_name,
            TaskRun.status.in_(("succeeded", "failed", "partial")),
            TaskRun.finished_at.is_not(None),
        )
        .order_by(TaskRun.finished_at.desc())
        .limit(1)
    )


def _last_attempt_or_success(db, task_name: str) -> datetime | None:
    """Prefer terminal attempts while preserving older success-based test/caller contracts."""

    terminal = _last_terminal_attempt(db, task_name)
    return terminal if terminal is not None else _last_success(db, task_name)


def _due(last: datetime | None, now: datetime, minutes: int) -> bool:
    if last is None:
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=now.tzinfo)
    return now - last >= timedelta(minutes=minutes)


def decision_board_due_slot_with_grace(
    now: datetime,
    *,
    is_trade_day: bool,
    grace_seconds: int = DECISION_BOARD_MISFIRE_GRACE_SECONDS,
) -> str | None:
    """Return the latest exact/recent board slot, coalescing short scheduler delays.

    The persisted slot key is the scheduled Shanghai wall-clock time, not the
    delayed execution time. This preserves idempotence and makes a delayed
    14:31 execution auditable as the 14:30 decision slot.
    """

    exact = decision_board_due_slot(now, is_trade_day=is_trade_day)
    if exact is not None or not is_trade_day or grace_seconds <= 0:
        return exact

    local = now.astimezone(SHANGHAI) if now.tzinfo is not None else now.replace(tzinfo=SHANGHAI)
    if local.weekday() >= 5:
        return None

    candidates: list[datetime] = []
    for slot_text in SLOT_TIMES:
        hour, minute = (int(value) for value in slot_text.split(":", 1))
        candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        lag_seconds = (local - candidate).total_seconds()
        if 0 <= lag_seconds <= grace_seconds:
            candidates.append(candidate)
    if not candidates:
        return None
    selected = max(candidates)
    return f"{selected:%Y%m%d-%H%M}"


def claim_decision_board_slot(db, slot_key: str, now: datetime) -> bool:
    """Durably claim one Shanghai decision-board slot; safe across restarts."""
    from app.models import DecisionBoardSlotRun

    if db.get(DecisionBoardSlotRun, slot_key) is not None:
        return False
    try:
        with db.begin_nested():
            db.add(DecisionBoardSlotRun(slot_key=slot_key, claimed_at=now))
            db.flush()
        return True
    except Exception:
        # A concurrent claimant sees the unique key; do not turn scheduler
        # deduplication into a provider/network retry.
        return False


def _release_decision_board_slot(db, slot_key: str) -> None:
    """Release a failed claim so the same slot can retry inside its grace window."""

    from app.models import DecisionBoardSlotRun

    claim = db.get(DecisionBoardSlotRun, slot_key)
    if claim is not None:
        db.delete(claim)
        db.flush()


def _run_guarded(
    tasks: TaskService,
    db,
    task_name: str,
    *,
    executed: list[str],
    failures: list[dict[str, str]],
    **kwargs,
) -> bool:
    """Attempt and durably finish one task without killing the whole scheduler tick.

    `executed` keeps the historical meaning "attempted this tick"; `failures` is
    the failed subset. TaskService owns caller rollback and durable failure audit
    recovery. The scheduler commits each success so a later independent task
    failure cannot erase earlier quote/snapshot/after-close work from this tick.
    """

    if STOP:
        return False
    from app.services.runtime_observation import stage_sample
    from app.services.task_service import TaskBusyError, TaskExecutionError

    started_clock = time.monotonic()
    logger.info("scheduler_stage %s", json.dumps(stage_sample(task_name, "started")))
    terminal_state = "failed"
    executed.append(task_name)
    try:
        result = tasks.run(db, task_name, **kwargs)
        db.commit()
        terminal_state = result.get("status", "unknown") if isinstance(result, dict) else "unknown"
        if isinstance(result, dict) and result.get("status") in {"failed", "partial", "cancelled"}:
            failures.append({"task": task_name, "failure_class": "incomplete_task_result"})
            return False
    except (TaskExecutionError, TaskBusyError) as exc:
        failure_class = str(getattr(exc, "failure_class", type(exc).__name__))[:128]
        failures.append({"task": task_name, "failure_class": failure_class})
        logger.warning("scheduler task %s failed: %s", task_name, failure_class)
        return False
    finally:
        logger.info("scheduler_stage %s", json.dumps(stage_sample(
            task_name, terminal_state, elapsed_seconds=time.monotonic() - started_clock)))
    return True


# Retry each stage by its own target session, not just by the upstream bars job.
DAILY_DEPENDENCIES = {
    "refresh_bars": (),
    "refresh_indicators": ("refresh_bars",),
    "refresh_forecasts": ("refresh_bars", "refresh_indicators"),
    "refresh_signals": ("refresh_bars", "refresh_indicators", "refresh_forecasts"),
    "refresh_sector_snapshots": (),
    "refresh_decision_board": ("refresh_bars", "refresh_indicators", "refresh_forecasts", "refresh_signals", "refresh_sector_snapshots"),
    "generate_report": ("refresh_decision_board",),
}


def settled_pipeline_tasks(db, settings, now):
    from datetime import time as wall_time
    local = now.astimezone(settings.timezone) if now.tzinfo else now.replace(tzinfo=settings.timezone)
    # Long historical repairs hold the shared pipeline lock. Reserve this
    # window for quotes and board publication, including the lunch catch-up.
    if wall_time(9, 15) <= local.time().replace(tzinfo=None) < wall_time(15, 15):
        return []
    from app.services.settlement import session_refresh_due
    due = {name for name, dependencies in DAILY_DEPENDENCIES.items()
           if session_refresh_due(db, settings, name, now, dependencies=dependencies)}
    # Include descendants of a scheduled recompute, even before that recompute
    # has committed. Repeat until stable so dict order cannot drop board/report
    # catch-up when only an upstream layer is newly due.
    changed = True
    while changed:
        changed = False
        for name, dependencies in DAILY_DEPENDENCIES.items():
            if name not in due and due.intersection(dependencies):
                due.add(name)
                changed = True
    return [name for name in DAILY_DEPENDENCIES if name in due]


def tick() -> dict:
    settings = get_settings()
    from app.services.research_write_guard import require_research_write
    require_research_write(settings, "scheduler_tick")
    provider = create_provider(settings)
    task_holder: list[object | None] = [None]
    try:
        return _tick_impl(settings, provider, task_holder)
    finally:
        task_service = task_holder[0]
        close = getattr(task_service, "close", None)
        try:
            if callable(close):
                close()
        finally:
            # Preserve original provider cleanup even when a rebound provider's
            # close path reports an error.
            provider.close()


def _tick_impl(settings, provider, task_holder: list[object | None]) -> dict:
    from sqlalchemy import select
    from app.models import TaskRun
    from app.services.runtime_service import RuntimeService
    from app.services.task_service import TaskService

    clock = MarketClock(settings.timezone)
    now = clock.now()
    calendar_decision = TradingCalendarService(settings, provider).decision(now.date())
    is_trade_day = calendar_decision.is_trade_day
    phase = clock.phase(now, is_trade_day)
    from app.workspace.refresh_policy import (
            balanced_plan,
            daily_due,
            intraday_refresh_minutes,
            session_quote_window_open,
        )
    balanced = balanced_plan(now, is_trade_day=is_trade_day) if settings.balanced_refresh_enabled else None
    executed: list[str] = []
    failures: list[dict[str, str]] = []

    with session_scope() as db:
        runtime = RuntimeService(settings)
        intervals = runtime.get_all(db)
        # Persist runtime defaults before any later TaskService failure can reset
        # the caller transaction.
        db.commit()
        # Share the already-created provider with the task service; tick owns
        # this provider and closes it at the request boundary below.
        tasks = TaskService(settings, provider=provider)
        task_holder[0] = tasks

        # The first scheduler tick builds the minimum research dataset. A
        # provider failure is durable in TaskRun and must not permanently stop
        # the daemon from reaching later independent work.
        if (_last_success(db, "sync_instruments") is None and
            (balanced is None or _due(_last_attempt_or_success(db, "sync_instruments"), now, 60))) or (
            balanced is not None and 8 <= now.hour < 22 and daily_due(
                _last_success(db, "sync_instruments"), _last_attempt_or_success(db, "sync_instruments"), now
            )
        ):
            _run_guarded(
                tasks,
                db,
                "sync_instruments",
                executed=executed,
                failures=failures,
            )

        signal_minutes = int(intervals["signal_refresh_minutes"])
        quote_minutes = int(intervals["quote_refresh_minutes"])
        news_minutes = int(
            intervals["lunch_news_refresh_minutes"]
            if phase == MarketPhase.LUNCH
            else intervals["news_refresh_minutes"]
        )

        if balanced is not None:
            quote_minutes, signal_minutes, news_minutes = balanced.quote_minutes, balanced.signal_minutes, balanced.news_minutes
        session_minutes = intraday_refresh_minutes(now, is_trade_day=is_trade_day)
        if session_minutes is not None:
            quote_minutes = session_minutes
            signal_minutes = session_minutes

        # Critical path first. Coalesce a short scheduler delay to the latest
        # unclaimed decision slot before optional market-context/news work.
        slot_key = decision_board_due_slot_with_grace(now, is_trade_day=is_trade_day)
        queued = db.scalar(
            select(TaskRun.run_id)
            .where(TaskRun.task_name == "refresh_decision_board", TaskRun.status == "queued")
            .order_by(TaskRun.started_at)
            .limit(1)
        )
        board_refresh_window = slot_key is not None or queued is not None
        if slot_key is not None and claim_decision_board_slot(db, slot_key, now):
            succeeded = _run_guarded(
                tasks,
                db,
                "refresh_decision_board",
                executed=executed,
                failures=failures,
                refresh_input=True,
                **({"run_id": queued} if queued else {}),
            )
            if not succeeded:
                # TaskService rolls back a failed task, which normally removes an
                # uncommitted claim. Keep this explicit release for TaskBusy and
                # future claim implementations, then persist the release boundary.
                _release_decision_board_slot(db, slot_key)
                db.commit()
        elif queued is not None:
            # Manual refreshes use the same quote → provisional → snapshot path.
            _run_guarded(
                tasks,
                db,
                "refresh_decision_board",
                executed=executed,
                failures=failures,
                run_id=queued,
                refresh_input=True,
            )

        # Honor the session cadence between board slots. Open auction and lunch
        # are not quote windows; a board refresh already fetches quotes itself.
        if (
            session_quote_window_open(now, is_trade_day=is_trade_day)
            and not board_refresh_window
            and _due(_last_attempt_or_success(db, "refresh_quotes"), now, quote_minutes)
        ):
            _run_guarded(
                tasks,
                db,
                "refresh_quotes",
                executed=executed,
                failures=failures,
            )

        from app.services.settlement import SETTLEMENT_CUTOFF, session_refresh_due
        daily_window = (now.time().replace(tzinfo=None) >= SETTLEMENT_CUTOFF
                        or (is_trade_day and 8 <= now.hour < 15))
        daily_due_tasks = settled_pipeline_tasks(db, settings, now) if daily_window else []
        after_close_due = bool(daily_due_tasks)

        def refresh_optional_context():
            # Preserve intraday order, but never precede a due settled publication.
            market_context_minutes = balanced.context_minutes if balanced else int(settings.market_context_refresh_minutes)
            context_window = balanced is None or balanced.market_open or (
                balanced.after_close and daily_due(_last_success(db, "refresh_market_context"),
                                                   _last_attempt_or_success(db, "refresh_market_context"), now)
            )
            if context_window and _due(
                _last_attempt_or_success(db, "refresh_market_context"), now, market_context_minutes
            ):
                _run_guarded(
                    tasks,
                    db,
                    "refresh_market_context",
                    executed=executed,
                    failures=failures,
                )

        if not after_close_due:
            if (session_quote_window_open(now, is_trade_day=is_trade_day)
                and _due(_last_attempt_or_success(db, "refresh_sector_snapshots"), now,
                         int(settings.market_context_refresh_minutes))):
                _run_guarded(tasks, db, "refresh_sector_snapshots", executed=executed, failures=failures)
                # Publish the new board evidence even when no ETF slot is due.
                _run_guarded(tasks, db, "refresh_decision_board", executed=executed, failures=failures)
            refresh_optional_context()

        if (
            not after_close_due
            and (balanced.market_open if balanced is not None else clock.signals_allowed(now, is_trade_day))
            and _due(_last_success(db, "refresh_signals"), now, signal_minutes)
        ):
            # Intraday indicators still use the most recently settled daily bars;
            # live quotes are a separate state-machine input.
            _run_guarded(
                tasks,
                db,
                "refresh_signals",
                executed=executed,
                failures=failures,
            )

        # Refresh official daily bars and derived layers once after market close.
        # Each task owns a durable failure record; one failed layer no longer
        # prevents all remaining independent cleanup/report work in this tick.
        if after_close_due:
            # Each settled layer is independent. Bars/indicator/forecast success
            # must not skip a missing board: membership in daily_due_tasks is the
            # only skip gate, and refresh_decision_board is due whenever today's
            # settled receipt is absent (an early same-day slot cannot complete
            # that receipt; see settlement.session_refresh_due).
            for task_name, kwargs in (
                ("refresh_bars", {"lookback_days": 120}),
                ("refresh_indicators", {}),
                ("refresh_forecasts", {}),
                ("refresh_signals", {}),
                ("refresh_sector_snapshots", {}),
                ("refresh_decision_board", {}),
                ("generate_report", {}),
            ):
                if task_name not in daily_due_tasks:
                    continue
                _run_guarded(
                    tasks,
                    db,
                    task_name,
                    executed=executed,
                    failures=failures,
                    **kwargs,
                )

        if after_close_due:
            refresh_optional_context()

        # Balanced mode adds board updates between close chains and daily index history.
        # TaskService remains the only writer/lock authority; this is not a second daemon.
        if balanced is not None:
            if ((balanced.market_open and _due(_last_attempt_or_success(db, "refresh_sector_snapshots"), now, 30))
                or (balanced.after_close and daily_due(_last_success(db, "refresh_sector_snapshots"),
                    _last_attempt_or_success(db, "refresh_sector_snapshots"), now))):
                _run_guarded(tasks, db, "refresh_sector_snapshots", executed=executed, failures=failures)
        # Index OHLC is required regardless of the optional balanced profile.
        if daily_window and session_refresh_due(db, settings, "refresh_index_history", now, retry_minutes=30):
            _run_guarded(tasks, db, "refresh_index_history", executed=executed, failures=failures)

        # News is additive/optional. Gate by the latest terminal attempt so an
        # upstream outage is retried at the configured cadence instead of every
        # 30 seconds; the success fallback preserves existing scheduler callers.
        if _due(_last_attempt_or_success(db, "refresh_news"), now, news_minutes):
            _run_guarded(
                tasks,
                db,
                "refresh_news",
                executed=executed,
                failures=failures,
                since_hours=72,
            )

    return {
        "now": now.isoformat(),
        "trade_day": is_trade_day,
        "trade_day_verified": calendar_decision.verified,
        "calendar_source": calendar_decision.source,
        "phase": phase.value,
        "executed": executed,
        "failures": failures,
    }


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.scheduler_enabled:
        logger.warning("scheduler disabled by SCHEDULER_ENABLED=false; waiting without running jobs")
        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        while not STOP:
            time.sleep(5)
        return
    if settings.auto_create_schema:
        from app.db.session import init_db

        init_db()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    logger.info("scheduler started; tick=%ss", settings.scheduler_tick_seconds)
    while not STOP:
        try:
            result = tick()
            if result["executed"] or result["failures"]:
                logger.info("scheduler tick: %s", result)
        except Exception:
            logger.exception("scheduler tick failed")
        for _ in range(max(1, int(settings.scheduler_tick_seconds))):
            if STOP:
                break
            time.sleep(1)
    logger.info("scheduler stopped")


if __name__ == "__main__":
    main()
