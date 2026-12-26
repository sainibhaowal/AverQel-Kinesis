from __future__ import annotations

import asyncio
import threading
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.query.api import queries
from app.query.services.agent.query_service import QueryService


@pytest.mark.unit_no_db
def test_query_failure_notification_is_scheduled_off_the_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completed = threading.Event()
    worker_thread_ids: list[int] = []

    def record_failure(*, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        assert tenant_id.int
        assert user_id.int
        worker_thread_ids.append(threading.get_ident())
        completed.set()

    monkeypatch.setattr(queries, "_record_query_failure", record_failure)

    async def run() -> None:
        event_loop_thread_id = threading.get_ident()
        queries._schedule_query_failure_notification(
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
        )
        assert await asyncio.to_thread(completed.wait, 1.0)
        await asyncio.sleep(0)
        assert worker_thread_ids
        assert worker_thread_ids[0] != event_loop_thread_id

    asyncio.run(run())


@pytest.mark.unit_no_db
def test_query_stream_failure_returns_a_client_readable_sse_error() -> None:
    event = queries._query_stream_failure_event()

    assert event.startswith("event: error\n")
    assert '"code":"QUERY_STREAM_FAILED"' in event
    assert "Please retry" in event


@pytest.mark.unit_no_db
def test_query_stream_sqlite_lock_timeout_is_bounded_and_restored() -> None:
    assert queries.QUERY_STREAM_SQLITE_BUSY_TIMEOUT_MS == 30_000
    engine = create_engine("sqlite:///:memory:")
    with Session(engine) as db:
        db.connection().exec_driver_sql("PRAGMA busy_timeout = 30000")
        db.commit()
        original_timeout = int(db.connection().exec_driver_sql("PRAGMA busy_timeout").scalar_one())
        previous_timeout = queries._set_query_stream_sqlite_busy_timeout(db)

        assert previous_timeout == original_timeout
        assert (
            int(db.connection().exec_driver_sql("PRAGMA busy_timeout").scalar_one())
            == queries.QUERY_STREAM_SQLITE_BUSY_TIMEOUT_MS
        )

        queries._restore_query_stream_sqlite_busy_timeout(db, previous_timeout)

        assert (
            int(db.connection().exec_driver_sql("PRAGMA busy_timeout").scalar_one())
            == original_timeout
        )
    engine.dispose()


@pytest.mark.unit_no_db
def test_query_releases_stale_sqlite_read_snapshot_before_conversation_write(
    tmp_path,
) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'query-lock.db'}",
        connect_args={"check_same_thread": False, "timeout": 0.1},
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        connection.execute(text("CREATE TABLE query_lock_probe (id INTEGER PRIMARY KEY)"))

    service = object.__new__(QueryService)
    with Session(engine) as reader, Session(engine) as writer:
        reader.execute(text("SELECT id FROM query_lock_probe")).all()
        writer.execute(text("INSERT INTO query_lock_probe (id) VALUES (1)"))
        writer.commit()

        service.db = reader
        service._commit_sqlite_read_before_conversation_write()

        reader.execute(text("INSERT INTO query_lock_probe (id) VALUES (2)"))
        reader.commit()

    with engine.connect() as connection:
        ids = (
            connection.execute(text("SELECT id FROM query_lock_probe ORDER BY id")).scalars().all()
        )
    assert ids == [1, 2]
    engine.dispose()
