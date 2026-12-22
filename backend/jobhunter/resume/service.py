"""Resume workflow: parse a PDF, store it, take edits, confirm. No resume text in errors or logs.

Concurrency rules (several requests may overlap):
- A parse retires the old masters and inserts the new one in one transaction. The partial
  unique index uq_resumes_one_master_per_user rejects a second master; the loser retries once.
- An edit or a confirm writes only if the row is still the master and nobody wrote it since
  it was read (compare-and-set on updated_at). Otherwise the owner is asked to reload.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from pydantic import ValidationError
from sqlalchemy import CursorResult, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.config import get_settings
from jobhunter.db.base import utcnow
from jobhunter.db.models.resume import Resume
from jobhunter.resume.parser import ParseResult, parse_resume, verify_grounding
from jobhunter.resume.pdf_text import PdfTooLarge, read_pdf_bytes
from jobhunter.resume.schema import FactsBank

logger = logging.getLogger(__name__)

MASTER_PDF_NAME = "master_resume.pdf"
UPLOAD_PDF_NAME = "uploaded_resume.pdf"
MASTER_JSON_NAME = "master_resume.json"
UNGROUNDED_WARNING = "Edited text is not found in the PDF (fact id: {fact_id})."
_UNGROUNDED_PREFIX = "Edited text is not found in the PDF"
_FILENAME_MAX = 255
_ONE_MICROSECOND = timedelta(microseconds=1)
_SAVE_ATTEMPTS = 2  # the first try, and one retry after losing a race to another parse
_MISSING = "No resume PDF found. Put it at data/resume/master_resume.pdf or upload it."
_PARSE_CONFLICT = "Another resume was saved at the same moment. Please try again."
_CHANGED = "The resume changed while this was being saved. Reload it and try again."


class ResumeError(Exception):
    """Base class. The message is safe to show to the owner."""


class ResumeFileMissing(ResumeError):
    """The master PDF is not on disk."""


class ResumeUnreadable(ResumeError):
    """The PDF could not be read, or has no text in it."""


class ResumeNotFound(ResumeError):
    """The user has no master resume yet."""


class ResumeConflict(ResumeError):
    """Another request changed the master resume at the same time."""


class ResumeStorageError(ResumeError):
    """A file could not be written in the data folder."""


@dataclass(frozen=True)
class _Parsed:
    text: str
    links: list[str]
    sha256: str
    result: ParseResult


def resume_dir() -> Path:
    """Folder that holds the resume files, inside the data folder."""
    return get_settings().data_dir / "resume"


def master_pdf_path() -> Path:
    """Where the owner puts the master resume PDF."""
    return resume_dir() / MASTER_PDF_NAME


def parse_and_store(
    db: Session, user_id: int, pdf_path: Path, source_filename: str | None = None
) -> Resume:
    """Parse the PDF on disk and save it as the user's only master resume."""
    parsed = _parse_bytes(_read_file(pdf_path))
    return _save_master(db, user_id, parsed, source_filename or pdf_path.name)


def parse_upload(db: Session, user_id: int, content: bytes, filename: str | None) -> Resume:
    """Parse uploaded bytes, keep a copy as uploaded_resume.pdf, save it as the master resume."""
    parsed = _parse_bytes(content)
    _write_atomic(resume_dir() / UPLOAD_PDF_NAME, content)
    return _save_master(db, user_id, parsed, filename or UPLOAD_PDF_NAME)


def get_master(db: Session, user_id: int) -> Resume | None:
    """The master resume of the user, or None."""
    query = (
        select(Resume)
        .where(Resume.user_id == user_id, Resume.is_master.is_(True))
        .order_by(Resume.id.desc())
        .limit(1)
    )
    return db.scalars(query).first()


def read_master(db: Session, user_id: int) -> Resume:
    """The master resume, checked so that it can be shown. Raises ResumeNotFound or
    ResumeUnreadable instead of letting a response check fail with resume text in its message."""
    row = _require_master(db, user_id)
    _stored_bank(row)
    return row


def save_facts(
    db: Session, user_id: int, facts: FactsBank, expected_updated_at: datetime | None = None
) -> Resume:
    """Store edited facts. Text that is not in the PDF is allowed but flagged. Status: parsed.

    expected_updated_at is the updated_at the client loaded. When it is given and the row has
    changed since (for example in another browser tab), ResumeConflict is raised."""
    row = _require_master(db, user_id, expected_updated_at)
    # Links are checked against the PDF's own link targets, never against earlier edits.
    ungrounded = verify_grounding(facts.iter_facts(), row.raw_text, row.source_links)
    kept = [w for w in row.parse_warnings if not w.startswith(_UNGROUNDED_PREFIX)]
    _update_if_current(
        db,
        row,
        facts=facts.model_dump(mode="json"),
        parse_warnings=kept + [UNGROUNDED_WARNING.format(fact_id=i) for i in ungrounded],
        status="parsed",
        confirmed_at=None,
    )
    db.commit()
    db.refresh(row)
    return row


def confirm(db: Session, user_id: int, expected_updated_at: datetime | None = None) -> Resume:
    """Mark the master resume confirmed and write master_resume.json to the data folder.
    expected_updated_at works as in save_facts."""
    row = _require_master(db, user_id, expected_updated_at)
    bank = _stored_bank(row)
    seen_id, seen_facts = row.id, row.facts
    try:
        _update_if_current(db, row, status="confirmed", confirmed_at=utcnow())
    except ResumeConflict:
        return _already_confirmed(db, user_id, seen_id, seen_facts)
    try:
        _write_atomic(resume_dir() / MASTER_JSON_NAME, bank.model_dump_json(indent=2).encode())
    except ResumeStorageError:
        db.rollback()
        raise
    db.commit()
    db.refresh(row)
    return row


# --- reading and parsing --------------------------------------------------------------


def _read_file(pdf_path: Path) -> bytes:
    """The bytes of the PDF, read once. OS messages hold full paths, so only the kind is kept."""
    if not pdf_path.is_file():
        raise ResumeFileMissing(_MISSING)
    try:
        return pdf_path.read_bytes()
    except FileNotFoundError:
        raise ResumeFileMissing(_MISSING) from None
    except OSError as exc:
        raise ResumeUnreadable(
            f"The resume file could not be opened ({type(exc).__name__})."
        ) from None


def _parse_bytes(content: bytes) -> _Parsed:
    try:
        text, links = read_pdf_bytes(content)
    except PdfTooLarge as exc:
        raise ResumeUnreadable(str(exc)) from None
    except Exception as exc:  # pypdf raises many kinds of errors for broken files
        raise ResumeUnreadable(
            f"The file could not be read as a PDF ({type(exc).__name__})."
        ) from None
    if not text.strip():
        raise ResumeUnreadable(
            "The PDF has no text that can be read. Scanned images are not supported."
        )
    sha256 = hashlib.sha256(content).hexdigest()
    return _Parsed(text, links, sha256, parse_resume(text, links))


# --- writing rows ---------------------------------------------------------------------


def _save_master(db: Session, user_id: int, parsed: _Parsed, label: str) -> Resume:
    """Retire the old masters and insert the new one in one transaction, retrying once."""
    for attempt in range(1, _SAVE_ATTEMPTS + 1):
        _retire_masters(db, user_id)
        row = _new_master(user_id, parsed, label)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if get_master(db, user_id) is None:
                raise  # not the one-master rule (for example an unknown user): a real bug
            logger.info("resume save overlapped another parse (attempt %d)", attempt)
            continue
        logger.info("resume parsed: %d warnings", len(parsed.result.warnings))
        return row
    raise ResumeConflict(_PARSE_CONFLICT)


def _new_master(user_id: int, parsed: _Parsed, label: str) -> Resume:
    return Resume(
        user_id=user_id,
        source_filename=_safe_label(label),
        source_sha256=parsed.sha256,
        raw_text=parsed.text,
        source_links=list(parsed.links),
        facts=parsed.result.facts.model_dump(mode="json"),
        parse_warnings=list(parsed.result.warnings),
        status="parsed",
        is_master=True,
    )


def _retire_masters(db: Session, user_id: int) -> None:
    """One UPDATE in the caller's transaction: no read-then-write gap."""
    db.execute(
        update(Resume)
        .where(Resume.user_id == user_id, Resume.is_master.is_(True))
        .values(is_master=False, updated_at=utcnow())
    )


def _next_stamp(seen: datetime) -> datetime:
    """A stamp strictly later than seen. The clock can repeat within a millisecond on Windows,
    so "now" alone could let a second write carry the same stamp and pass the check."""
    return max(utcnow(), _as_utc(seen) + _ONE_MICROSECOND)


def _as_utc(stamp: datetime) -> datetime:
    """SQLite returns naive values; they are stored in UTC. A client may also send one."""
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else stamp.astimezone(UTC)


def _update_if_current(db: Session, row: Resume, **values: Any) -> None:
    """Write values only if row is still the master and unchanged since it was read."""
    statement = (
        update(Resume)
        .where(
            Resume.id == row.id,
            Resume.is_master.is_(True),
            Resume.updated_at == row.updated_at,
        )
        .values(**values, updated_at=_next_stamp(row.updated_at))
        .execution_options(synchronize_session=False)
    )
    result = cast(CursorResult[Any], db.execute(statement))
    if result.rowcount != 1:
        db.rollback()
        raise ResumeConflict(_CHANGED)


def _already_confirmed(
    db: Session, user_id: int, seen_id: int, seen_facts: dict[str, Any]
) -> Resume:
    """A confirm that lost the race to the same confirm (a double click) still succeeds."""
    fresh = get_master(db, user_id)
    if (
        fresh is not None
        and fresh.id == seen_id
        and fresh.status == "confirmed"
        and fresh.facts == seen_facts
    ):
        return fresh
    raise ResumeConflict(_CHANGED)


def _write_atomic(path: Path, data: bytes) -> None:
    """Write via a temp file and a rename, so readers never see half a file."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            os.replace(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
    except OSError as exc:  # the OS message holds the full path, so only the kind is kept
        raise ResumeStorageError(
            f"A resume file could not be saved in the data folder ({type(exc).__name__})."
        ) from None


# --- small helpers --------------------------------------------------------------------


def _require_master(
    db: Session, user_id: int, expected_updated_at: datetime | None = None
) -> Resume:
    row = get_master(db, user_id)
    if row is None:
        raise ResumeNotFound("No resume has been parsed yet.")
    if expected_updated_at is not None and _as_utc(expected_updated_at) != _as_utc(row.updated_at):
        raise ResumeConflict(_CHANGED)
    return row


def _stored_bank(row: Resume) -> FactsBank:
    """The stored facts as a FactsBank. The validation message would echo resume text."""
    try:
        return FactsBank.model_validate(row.facts)
    except ValidationError:
        raise ResumeUnreadable(
            "The stored resume does not match the facts format. Parse the PDF again."
        ) from None


def _safe_label(name: str) -> str:
    """A display label only. Never used as a path."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip() or UPLOAD_PDF_NAME
    return base[:_FILENAME_MAX]
