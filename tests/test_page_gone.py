"""An upload that finishes after its page was closed is not an error: the pages are already queued."""

from src.ui.page_lifecycle import page_is_gone


def test_nicegui_errors_about_a_closed_page_are_recognised():
    assert page_is_gone(RuntimeError('The parent element this slot belongs to has been deleted.'))
    assert page_is_gone(RuntimeError('The client this element belongs to has been deleted.'))


def test_any_other_error_is_still_an_error():
    assert not page_is_gone(RuntimeError('disk full'))
    assert not page_is_gone(ValueError('has been deleted'))


def test_the_upload_handler_does_not_report_a_closed_page_as_a_failure():
    source = open('src/ui/scan.py', encoding='utf-8').read()
    handler = source.split('async def handle_debug_upload', 1)[1].split('async def handle_debug_capture', 1)[0]
    assert 'if page_is_gone(err):' in handler
