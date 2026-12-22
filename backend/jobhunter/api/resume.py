"""Resume routes: parse, read, edit, confirm."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.schemas import ConfirmIn, FactsIn, ResumeOut
from jobhunter.db.models.resume import Resume
from jobhunter.resume import service
from jobhunter.resume.pdf_text import MAX_UPLOAD_BYTES

router = APIRouter(prefix="/resume")

Db = Annotated[Session, Depends(get_db)]
UserId = Annotated[int, Depends(get_current_user_id)]


def _http_error(error: service.ResumeError) -> HTTPException:
    if isinstance(error, service.ResumeFileMissing | service.ResumeNotFound):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, service.ResumeConflict):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, service.ResumeStorageError):
        return HTTPException(status_code=500, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


def _read_upload(upload: UploadFile) -> bytes:
    """Check the type and size of an upload and return its bytes."""
    name = (upload.filename or "").lower()
    if upload.content_type != "application/pdf" and not name.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")
    content = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="The file is too big. The limit is 5 MB.")
    return content


def _parse(db: Session, user_id: int, upload: UploadFile | None) -> Resume:
    try:
        if upload is None:
            return service.parse_and_store(db, user_id, service.master_pdf_path())
        return service.parse_upload(db, user_id, _read_upload(upload), upload.filename)
    except service.ResumeError as error:
        raise _http_error(error) from None


@router.post("/parse", response_model=ResumeOut)
def parse_resume(
    db: Db, user_id: UserId, file: Annotated[UploadFile | None, File()] = None
) -> Resume:
    """Parse the PDF on disk, or the uploaded PDF, and save it as the master resume."""
    return _parse(db, user_id, file)


@router.get("", response_model=ResumeOut)
def get_resume(db: Db, user_id: UserId) -> Resume:
    """The current master resume."""
    try:
        return service.read_master(db, user_id)
    except service.ResumeError as error:
        raise _http_error(error) from None


@router.put("/facts", response_model=ResumeOut)
def put_facts(body: FactsIn, db: Db, user_id: UserId) -> Resume:
    """Save the facts the owner edited. The status goes back to parsed. 409 when the row
    changed after the client loaded it."""
    try:
        return service.save_facts(db, user_id, body.facts, body.expected_updated_at)
    except service.ResumeError as error:
        raise _http_error(error) from None


@router.post("/confirm", response_model=ResumeOut)
def confirm_resume(body: ConfirmIn, db: Db, user_id: UserId) -> Resume:
    """Mark the resume confirmed and write master_resume.json."""
    try:
        return service.confirm(db, user_id, body.expected_updated_at)
    except service.ResumeError as error:
        raise _http_error(error) from None
