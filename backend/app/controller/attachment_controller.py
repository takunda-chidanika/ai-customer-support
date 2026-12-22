"""Attachment files for the dashboard. Logged-in staff only."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from app.repository import attachment_repository
from app.security.auth import require_role
from app.service import attachment_service
from app.util import media_types

router = APIRouter(prefix="/api/attachments", tags=["attachments"],
                   dependencies=[Depends(require_role("admin", "agent"))])


@router.get("/{attachment_id}")
def download(attachment_id: int) -> FileResponse:
    found = attachment_repository.get(attachment_id)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    try:
        path = attachment_service.path_of(found["storage_path"])
    except attachment_service.Refused:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found") from None
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="The file is missing from storage")
    # Media opens in the page; anything else (PDF) downloads. The browser must never guess the
    # type or run anything: nosniff plus a sandbox CSP.
    disposition = "inline" if found["content_type"] in media_types.INLINE else "attachment"
    return FileResponse(
        path, media_type=found["content_type"],
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(found['filename'])}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, max-age=3600",
        },
    )
