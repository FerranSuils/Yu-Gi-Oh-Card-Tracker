"""Matching scanned cards must not depend on a browser page being open.

The scan page used to drive the matching from its own timer: with the tab closed or the
connection lost, a long PDF kept scanning while every finished page waited in memory.
"""

import asyncio

from src.services.scanner.lookup_driver import drive_lookups


class Manager:
    def __init__(self, fail_on=()):
        self.calls = 0
        self.fail_on = set(fail_on)

    async def process_pending_lookups(self):
        self.calls += 1
        if self.calls in self.fail_on:
            raise RuntimeError('bad card')


def run_for(coroutine, seconds=0.08):
    async def main():
        task = asyncio.create_task(coroutine)
        await asyncio.sleep(seconds)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(main())


def test_the_server_keeps_matching_with_no_page_open():
    manager = Manager()
    run_for(drive_lookups(lambda: manager, interval=0.005))
    assert manager.calls >= 3


def test_one_failing_card_does_not_stop_the_matching():
    manager = Manager(fail_on={1})
    run_for(drive_lookups(lambda: manager, interval=0.005))
    assert manager.calls >= 3


def test_no_scanner_installed_is_not_an_error():
    run_for(drive_lookups(lambda: None, interval=0.005))
