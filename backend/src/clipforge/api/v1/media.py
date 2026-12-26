"""Sends media files to the browser."""

import mimetypes
import uuid
from pathlib import PurePosixPath
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.core.errors import NotFoundError
from clipforge.db.models import MediaAsset
from clipforge.storage.files import Storage

router = APIRouter(prefix="/media", tags=["media"])

# Windows takes these from the registry, where other programs may have changed them.
CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".wav": "audio/wav",
    ".jpg": "image/jpeg",
}


@router.get(
    "/{asset_id}/file",
    summary="Play or download a file",
    response_class=FileResponse,
    responses={206: {"description": "A part of the file, as asked for by a player."}},
)
def read_file(
    asset_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    download: Annotated[bool, Query(description="Save the file instead of playing it.")] = False,
) -> FileResponse:
    """Supports range requests.

    When you jump in the player, the browser asks for the bytes from that point
    on. It does not have to load everything before it.
    """
    asset = session.get(MediaAsset, asset_id)
    if asset is None:
        raise NotFoundError("This file does not exist.")
    path = Storage(settings.data_dir).absolute(asset.path)
    if not path.is_file():
        raise NotFoundError(
            "This file is missing from the data folder. Open the project and prepare it again."
        )
    suffix = PurePosixPath(asset.path).suffix
    guess = mimetypes.guess_type(asset.path)[0] or "application/octet-stream"
    return FileResponse(
        path,
        media_type=CONTENT_TYPES.get(suffix, guess),
        filename=f"{asset.project.title}{suffix}" if download else None,
        content_disposition_type="attachment" if download else "inline",
        # A file never changes under the same ID, so the browser may keep it.
        headers={"Cache-Control": "private, max-age=86400"},
    )
