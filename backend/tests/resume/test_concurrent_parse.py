"""Overlapping parses leave exactly one master row (the one-master unique index, migration 0002)."""

from __future__ import annotations

import threading
from pathlib import Path

from sqlalchemy import func, select

import jobhunter.db.models  # noqa: F401  (registers all tables on Base.metadata)
from jobhunter.db.base import Base
from jobhunter.db.models.resume import Resume
from jobhunter.db.session import SessionLocal, create_db_engine, ensure_default_user
from jobhunter.resume import service
from tests.resume.pdf_builder import build_fixture_pdf

THREADS = 4
USER_ID = 1


def test_overlapping_parses_leave_exactly_one_master(tmp_path: Path) -> None:
    pdf = build_fixture_pdf(tmp_path / "master.pdf")
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'overlap.db').as_posix()}")
    Base.metadata.create_all(engine)
    with SessionLocal(bind=engine) as session:
        ensure_default_user(session, USER_ID)

    barrier = threading.Barrier(THREADS)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            with SessionLocal(bind=engine) as session:
                barrier.wait(timeout=30)
                service.parse_and_store(session, USER_ID, pdf)
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    try:
        assert [type(error).__name__ for error in errors] == []
        with SessionLocal(bind=engine) as session:
            masters = session.scalar(
                select(func.count())
                .select_from(Resume)
                .where(Resume.user_id == USER_ID, Resume.is_master.is_(True))
            )
        assert masters == 1
    finally:
        engine.dispose()
