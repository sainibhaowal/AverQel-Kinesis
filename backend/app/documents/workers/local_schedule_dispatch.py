"""In-process document automation schedule dispatch for the standalone desktop runtime.

The packaged Kinesis app runs without Celery beat, so the cron entry that
would normally call ``documents.apply_classification_schedules`` never fires.
This module starts a small poller inside the API process when the desktop
runtime is detected, and runs ``apply_classification_schedules`` on the same
five-minute cadence.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.averqel_home import is_averqel_desktop_runtime
from app.documents.workers.tasks_classification import apply_classification_schedules

logger = logging.getLogger(__name__)

#: How often the desktop poller looks for due document automation schedules.
POLL_INTERVAL_SECONDS = 300.0


class LocalDocumentScheduleDispatcher:
    """Run due document automation schedules inside the desktop API process."""

    def __init__(self, *, poll_interval_seconds: float = POLL_INTERVAL_SECONDS) -> None:
        self.poll_interval_seconds = poll_interval_seconds
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._warned = False

    @property
    def running(self) -> bool:
        """Return whether the poller task is alive."""
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        """Start the poller when this process is the desktop runtime."""
        if not is_averqel_desktop_runtime():
            return
        if self.running:
            return
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="documents-local-schedules")

    async def stop(self) -> None:
        """Stop the poller and wait briefly for an in-flight dispatch."""
        task = self._task
        if task is None:
            return
        self._stop.set()
        try:
            await asyncio.wait_for(task, timeout=5)
        except TimeoutError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        finally:
            self._task = None

    async def _run(self) -> None:
        """Poll for due document automation schedules until stopped."""
        while not self._stop.is_set():
            try:
                dispatched = await asyncio.to_thread(apply_classification_schedules)
                if dispatched:
                    logger.info("Dispatched %d due document automation schedule(s)", dispatched)
            except Exception:  # noqa: BLE001 - the poller must survive one bad cycle
                if not self._warned:
                    logger.warning(
                        "Local document automation schedule dispatch failed", exc_info=True
                    )
                    self._warned = True
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.poll_interval_seconds)
            except TimeoutError:
                continue


__all__ = ["LocalDocumentScheduleDispatcher", "POLL_INTERVAL_SECONDS"]
