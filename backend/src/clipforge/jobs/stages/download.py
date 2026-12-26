"""The stage that fetches a video from a pasted link."""

import uuid
from typing import Any

from clipforge.engines.media.inspect import inspect_video
from clipforge.engines.media.tools import Tools
from clipforge.engines.media.youtube import download_video
from clipforge.jobs.stages.base import Stage, StageContext
from clipforge.jobs.stages.prepare import fingerprint
from clipforge.services.assets import describe_video
from clipforge.storage.files import move_into_place


def run(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    tools = Tools.from_settings(context.settings)
    context.progress(0.0, "Asking YouTube about this video")
    download = download_video(
        tools,
        params["video_id"],
        context.temporary_dir / "download",
        max_height=params["max_height"],
        max_bytes=context.settings.max_upload_bytes,
        on_progress=context.progress,
    )
    context.progress(0.96, "Checking the video")
    facts = inspect_video(tools, download.path)
    sha256 = fingerprint(download.path)
    output = context.storage.source_path(uuid.UUID(params["project_id"]), download.path.suffix)
    move_into_place(download.path, output)
    result = describe_video(context.storage, output, facts, sha256=sha256)
    result.title = download.title
    return result.model_dump()


STAGE = Stage("download", run)
