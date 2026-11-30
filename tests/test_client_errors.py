"""The browser reports its errors to /client-log; the server keeps them bounded."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core import logging_setup
from src.services.auth_middleware import is_public_path
from src.ui.client_errors import RateLimiter, build_router


@pytest.fixture
def lines(monkeypatch):
    seen = []
    monkeypatch.setattr(logging_setup, 'record_client_error',
                        lambda report, user=None, agent=None: seen.append((report, user, agent)))
    return seen


def client(limiter=None):
    app = FastAPI()
    app.include_router(build_router(limiter))
    return TestClient(app)


def test_a_report_is_recorded_with_the_browser_that_sent_it(lines):
    answer = client().post('/client-log', json={'kind': 'error', 'message': 'boom', 'page': '/scan'},
                           headers={'user-agent': 'Firefox'})
    assert answer.status_code == 204
    assert lines == [({'kind': 'error', 'message': 'boom', 'page': '/scan'}, None, 'Firefox')]


def test_the_login_page_can_report_too():
    assert is_public_path('/client-log')


def test_a_body_that_is_not_a_json_object_is_refused(lines):
    assert client().post('/client-log', content=b'not json').status_code == 400
    assert client().post('/client-log', json=['a']).status_code == 400
    assert lines == []


def test_an_oversized_report_is_refused(lines):
    answer = client().post('/client-log', json={'message': 'x' * 20000})
    assert answer.status_code == 413
    assert lines == []


def test_one_address_cannot_flood_the_log(lines):
    api = client(RateLimiter(per_minute=2))
    codes = [api.post('/client-log', json={'message': 'm'}).status_code for _ in range(3)]
    assert codes == [204, 204, 429]
    assert len(lines) == 2


def test_the_limit_is_per_address_and_frees_up_after_a_minute():
    now = [0.0]
    limiter = RateLimiter(per_minute=1, clock=lambda: now[0])
    assert limiter.allow('a') and not limiter.allow('a')
    assert limiter.allow('b')
    now[0] = 61
    assert limiter.allow('a')
