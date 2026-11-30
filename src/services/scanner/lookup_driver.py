"""Runs the card matching on the server, whether or not a scan page is open."""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

logger = logging.getLogger(__name__)


async def drive_lookups(get_manager: Callable[[], object], interval: float = 0.2) -> None:
    while True:
        try:
            manager = get_manager()
            if manager is not None:
                await manager.process_pending_lookups()
        except asyncio.CancelledError:
            raise
        except Exception:  # one bad card must not stop the rest of a PDF
            logger.exception('Matching a scanned card failed')
        await asyncio.sleep(interval)
