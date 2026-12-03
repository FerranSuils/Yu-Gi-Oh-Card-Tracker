"""Server errors and browser errors each go to their own file, besides app.log."""

import logging

from src.core import logging_setup
from src.core.logging_setup import client_error_line, record_client_error, setup_error_logs


def flush(logger):
    for handler in logger.handlers:
        handler.flush()


def test_server_errors_go_to_errors_log_and_info_does_not(tmp_path):
    root = logging.Logger('root-under-test')
    setup_error_logs(str(tmp_path), root=root)

    root.info('all good')
    root.error('disk full')
    flush(root)

    text = (tmp_path / 'errors.log').read_text(encoding='utf-8')
    assert 'disk full' in text
    assert 'all good' not in text


def test_an_event_loop_stall_counts_as_a_server_error(tmp_path):
    root = logging.Logger('root-under-test')
    setup_error_logs(str(tmp_path), root=root)

    root.warning('Event loop stalled for 5.0 s. Threads:\n...')
    root.warning('image not found')
    flush(root)

    text = (tmp_path / 'errors.log').read_text(encoding='utf-8')
    assert 'Event loop stalled' in text
    assert 'image not found' not in text


def test_browser_errors_go_to_frontend_log_only(tmp_path):
    root = logging.Logger('root-under-test')
    setup_error_logs(str(tmp_path), root=root)

    record_client_error({'kind': 'error', 'message': 'x is not defined', 'page': '/scan',
                         'source': 'app.js:10:2'}, user='kkdbb', agent='Firefox')
    flush(logging.getLogger(logging_setup.FRONTEND_LOGGER))
    flush(root)

    assert 'x is not defined' in (tmp_path / 'frontend.log').read_text(encoding='utf-8')
    assert 'x is not defined' not in (tmp_path / 'errors.log').read_text(encoding='utf-8')


def test_a_client_line_names_who_where_and_what():
    line = client_error_line({'kind': 'disconnect', 'message': 'transport close', 'page': '/scan'},
                             user='kkdbb', agent='Firefox')
    assert line == '[disconnect] user=kkdbb page=/scan transport close | Firefox'


def test_a_client_line_cannot_forge_new_log_lines_and_is_cut_short():
    line = client_error_line({'kind': 'error\n2026 - fake', 'message': 'a\r\nb' + 'x' * 5000, 'page': '/'},
                             user=None, agent='')
    assert '\n' not in line and '\r' not in line
    assert len(line) < 2500
    assert 'user=-' in line


def test_a_client_line_survives_junk_instead_of_text():
    assert client_error_line({'message': {'a': 1}, 'page': 7}, user=None, agent=None).startswith('[error] ')


def test_a_page_closing_under_a_running_timer_stays_out_of_errors_log(tmp_path):
    root = logging.Logger('root-under-test')
    setup_error_logs(str(tmp_path), root=root)

    root.error('The parent slot of the element has been deleted.')
    root.error('The parent element this slot belongs to has been deleted.')
    root.error('disk full')
    flush(root)

    text = (tmp_path / 'errors.log').read_text(encoding='utf-8')
    assert 'disk full' in text
    assert 'has been deleted' not in text
