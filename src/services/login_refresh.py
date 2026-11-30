"""Brings card data and prices up to date when somebody logs in.

The nightly schedulers only run after 05:00 and once a day. A login is the moment somebody is
about to look at the data, so anything stale is refreshed then, in the background. Logins close
together share one run, and a source that fails never stops the others.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Optional

from src.services.catalog.base import AlreadyRefreshing

logger = logging.getLogger(__name__)

MAX_AGE = timedelta(hours=6)            # prices and set references
CATALOG_MAX_AGE = timedelta(hours=24)   # full card catalogs are large downloads
MIN_INTERVAL = timedelta(minutes=30)    # between two runs started by logins


@dataclass
class Job:
    name: str
    updated_at: Callable[[], Optional[str]]
    run: Callable[[], object]
    max_age: timedelta = MAX_AGE


def stale(updated_at: Optional[str], now: datetime, max_age: timedelta) -> bool:
    if not updated_at:
        return True
    try:
        when = datetime.fromisoformat(updated_at)
    except (TypeError, ValueError):
        return True
    if when.tzinfo is None:
        when = when.astimezone()
    return now - when > max_age


class LoginRefresher:
    def __init__(self, jobs: Callable[[], list[Job]]):
        self._jobs = jobs
        self._guard = threading.Lock()
        self._last_start: Optional[datetime] = None
        self.running = False

    def should_start(self, now: datetime) -> bool:
        with self._guard:
            if self.running:
                return False
            if self._last_start is not None and now - self._last_start < MIN_INTERVAL:
                return False
            self._last_start = now
            return True

    def run(self, now: datetime) -> dict:
        """Blocking: refresh every stale job, one after another."""
        summary: dict = {'refreshed': [], 'errors': {}}
        self.running = True
        try:
            for job in self._jobs():
                try:
                    if not stale(job.updated_at(), now, job.max_age):
                        continue
                    job.run()
                    summary['refreshed'].append(job.name)
                except AlreadyRefreshing:
                    logger.info('Login refresh of %s skipped: already downloading', job.name)
                except Exception as exc:
                    summary['errors'][job.name] = str(exc)
                    logger.error('Login refresh of %s failed: %s', job.name, exc)
        finally:
            self.running = False
        if summary['refreshed'] or summary['errors']:
            logger.info('Login refresh: %s', summary)
        return summary


def _mtime_iso(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    return datetime.fromtimestamp(os.path.getmtime(path)).astimezone().isoformat(timespec='seconds')


def _yugioh_database(loop: asyncio.AbstractEventLoop) -> Job:
    from src.services.ygo_api import ygo_service

    def run():
        # The service is async and keeps its caches on the server loop.
        asyncio.run_coroutine_threadsafe(ygo_service.fetch_card_database('en'), loop).result(timeout=900)

    return Job('yugioh-database', lambda: _mtime_iso(ygo_service._get_db_file('en')), run, CATALOG_MAX_AGE)


def default_jobs(loop: asyncio.AbstractEventLoop, base: str = 'data') -> list[Job]:
    from src.services.catalog import game_ids, get_provider
    from src.services.prices import sources
    from src.services.prices.scheduler import account_roots, auto_reprice, markets_in_use
    from src.services.reference import scheduler as reference

    # The Yu-Gi-Oh catalog is rebuilt from its database, so the database goes first.
    jobs = [_yugioh_database(loop)]
    for game in game_ids():
        provider = get_provider(game)
        jobs.append(Job(f'{game}-catalog', lambda p=provider: p.store.info().get('updated_at'),
                        provider.refresh, CATALOG_MAX_AGE))

    # Quick one first: a price source that is down retries for minutes.
    jobs.append(Job('references', lambda: None if reference.is_due(reference.DEFAULT_ROOT) else
                    datetime.now().astimezone().isoformat(), lambda: reference.refresh_all(reference.DEFAULT_ROOT)))

    roots = account_roots(base)
    markets = markets_in_use(roots)
    refreshed_prices = []
    for source in sources():
        if source.market not in markets:
            continue

        def run(s=source):
            s.refresh()
            refreshed_prices.append(s)

        jobs.append(Job(f'{source.game}-{source.market}-prices',
                        lambda s=source: s.store.info().get('updated_at'), run))

    def reprice():
        if refreshed_prices:
            for root in roots:
                auto_reprice(root)

    # Always "stale": it only does work when a price source was refreshed just before it.
    jobs.append(Job('auto-reprice', lambda: None, reprice))
    return jobs


_refresher: Optional[LoginRefresher] = None


def refresh_on_login() -> bool:
    """Call from the server loop after a successful login. Returns whether a run was started."""
    global _refresher
    if os.environ.get('OPENYUGI_DISABLE_PRICE_SCHEDULER', '').lower() in {'1', 'true', 'yes'}:
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False
    if _refresher is None:
        _refresher = LoginRefresher(lambda: default_jobs(loop))
    now = datetime.now().astimezone()
    if not _refresher.should_start(now):
        return False
    task = loop.create_task(asyncio.to_thread(_refresher.run, now))
    task.add_done_callback(lambda t: t.exception())  # run() logs its own errors
    return True
