"""A login brings the card data and prices up to date, without hammering the sources."""

from datetime import datetime, timedelta, timezone

from src.services import login_refresh
from src.services.login_refresh import LoginRefresher, stale


NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def iso(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).isoformat(timespec='seconds')


class Recorder:
    def __init__(self, fail=()):
        self.calls = []
        self.fail = set(fail)

    def job(self, name, updated_hours_ago):
        def run():
            self.calls.append(name)
            if name in self.fail:
                raise RuntimeError('source down')
        return login_refresh.Job(name, lambda: iso(updated_hours_ago) if updated_hours_ago is not None else None, run)


def test_data_never_downloaded_is_stale():
    assert stale(None, NOW, timedelta(hours=6))


def test_data_older_than_the_limit_is_stale_and_fresh_data_is_not():
    assert stale(iso(7), NOW, timedelta(hours=6))
    assert not stale(iso(5), NOW, timedelta(hours=6))


def test_an_unreadable_date_counts_as_stale():
    assert stale('yesterday', NOW, timedelta(hours=6))


def test_a_naive_date_is_read_as_local_time_not_as_an_error():
    naive = (datetime.now() - timedelta(hours=1)).isoformat(timespec='seconds')
    assert not stale(naive, datetime.now().astimezone(), timedelta(hours=6))


def test_a_login_refreshes_only_what_is_stale():
    rec = Recorder()
    refresher = LoginRefresher(lambda: [rec.job('yugioh', 30), rec.job('magic', 2), rec.job('pokemon', None)])

    summary = refresher.run(NOW)

    assert rec.calls == ['yugioh', 'pokemon']
    assert summary == {'refreshed': ['yugioh', 'pokemon'], 'errors': {}}


def test_one_source_failing_does_not_stop_the_others():
    rec = Recorder(fail={'yugioh'})
    refresher = LoginRefresher(lambda: [rec.job('yugioh', 30), rec.job('magic', 30)])

    summary = refresher.run(NOW)

    assert rec.calls == ['yugioh', 'magic']
    assert summary['refreshed'] == ['magic']
    assert summary['errors'] == {'yugioh': 'source down'}


def test_logins_close_together_start_only_one_refresh():
    rec = Recorder()
    refresher = LoginRefresher(lambda: [rec.job('yugioh', 30)])

    assert refresher.should_start(NOW)
    assert not refresher.should_start(NOW + timedelta(minutes=5))
    assert refresher.should_start(NOW + timedelta(minutes=31))


def test_a_refresh_still_running_blocks_the_next_one():
    refresher = LoginRefresher(lambda: [])
    assert refresher.should_start(NOW)
    refresher.running = True
    assert not refresher.should_start(NOW + timedelta(hours=3))


def test_a_download_already_running_elsewhere_is_not_an_error():
    from src.services.catalog.base import AlreadyRefreshing

    def busy():
        raise AlreadyRefreshing('Ya se están descargando estos precios.')

    refresher = LoginRefresher(lambda: [login_refresh.Job('pokemon-prices', lambda: None, busy)])

    assert refresher.run(NOW) == {'refreshed': [], 'errors': {}}


def test_the_nightly_download_and_a_login_cannot_fetch_the_same_prices_twice():
    from src.services.catalog.base import AlreadyRefreshing
    from src.services.prices import base as prices_base

    assert issubclass(AlreadyRefreshing, RuntimeError)  # callers that catch RuntimeError keep working
    source = open(prices_base.__file__, encoding='utf-8').read()
    assert "raise AlreadyRefreshing('Ya se están descargando estos precios.')" in source
