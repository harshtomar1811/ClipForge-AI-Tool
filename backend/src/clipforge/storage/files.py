"""Where files live inside the data folder.

    projects/<project id>/source    your original video, never changed
    projects/<project id>/work      files made from it, which can be made again
    projects/<project id>/work/clips/<clip id>   the same, for one clip
    projects/<project id>/exports   finished clips, deleted only by you
    tmp/uploads                     uploads that are still arriving
    tmp/jobs/<job id>               files a running job is still writing
    tmp/posts                       copies for platforms, while a post is sent
    tmp/deleted                     notes about projects whose files must go

A file is always written under tmp and moved into place when it is complete. The
move is a single step for Windows, so a half-written file never appears in a
project folder.
"""

import logging
import shutil
import time
import uuid
from contextlib import suppress
from pathlib import Path, PurePosixPath

logger = logging.getLogger(__name__)

OLD_UPLOAD_SECONDS = 24 * 60 * 60
MOVE_RETRY_SECONDS = (0.1, 0.2, 0.5, 1, 2, 4)


class Storage:
    """The only place that turns project IDs into paths."""

    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir.resolve()

    # Paths

    def project_dir(self, project_id: uuid.UUID) -> Path:
        return self.root / "projects" / str(project_id)

    def source_path(self, project_id: uuid.UUID, extension: str) -> Path:
        # Never the original file name: it could contain anything.
        return self.project_dir(project_id) / "source" / f"original{extension}"

    def work_path(self, project_id: uuid.UUID, name: str) -> Path:
        return self.project_dir(project_id) / "work" / name

    def clip_path(self, project_id: uuid.UUID, clip_id: uuid.UUID, name: str) -> Path:
        return self._clip_dir(project_id, clip_id) / name

    def export_path(self, project_id: uuid.UUID, render_id: uuid.UUID) -> Path:
        return self.project_dir(project_id) / "exports" / f"{render_id}.mp4"

    def _clip_dir(self, project_id: uuid.UUID, clip_id: uuid.UUID) -> Path:
        return self.work_path(project_id, "clips") / str(clip_id)

    def job_dir(self, job_id: uuid.UUID) -> Path:
        return self.root / "tmp" / "jobs" / str(job_id)

    def post_copy_path(self, post_id: uuid.UUID) -> Path:
        """A copy in the form that a platform wants. It lives only while the post is sent."""
        return self.root / "tmp" / "posts" / f"{post_id}.mp4"

    def relative(self, path: Path) -> str:
        """The form stored in the database: from the data folder, with forward slashes."""
        return path.resolve().relative_to(self.root).as_posix()

    def absolute(self, relative: str) -> Path:
        """The real path of a stored one. Refuses to leave the data folder."""
        path = (self.root / PurePosixPath(relative)).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"This path is outside the data folder: {relative}")
        return path

    def exists(self, relative: str) -> bool:
        return self.absolute(relative).is_file()

    # Changes

    def create_project_dirs(self, project_id: uuid.UUID) -> None:
        for name in ("source", "work"):
            (self.project_dir(project_id) / name).mkdir(parents=True, exist_ok=True)

    def new_upload_path(self) -> Path:
        folder = self.root / "tmp" / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{uuid.uuid4().hex}.part"

    def remove_clip(self, project_id: uuid.UUID, clip_id: uuid.UUID) -> None:
        """Files that are open in the player stay until the project is deleted."""
        shutil.rmtree(self._clip_dir(project_id, clip_id), ignore_errors=True)

    def remove_job_dir(self, job_id: uuid.UUID) -> None:
        shutil.rmtree(self.job_dir(job_id), ignore_errors=True)

    def delete_project(self, project_id: uuid.UUID) -> None:
        """Delete a project's files, now or as soon as Windows allows it.

        Windows refuses to delete a file that is open, for example in the video
        player. A note stays behind until every file is gone, and the CPU worker
        tries again every few seconds.
        """
        note = self._deletion_note(project_id)
        note.parent.mkdir(parents=True, exist_ok=True)
        note.touch()
        self._finish_deletion(note)

    def finish_deletions(self) -> None:
        """Try again for all projects that could not be deleted completely."""
        for note in (self.root / "tmp" / "deleted").glob("*"):
            self._finish_deletion(note)

    def clean_temporary_files(self, active_jobs: set[uuid.UUID]) -> None:
        """Remove what crashed jobs and interrupted uploads left behind."""
        for folder in (self.root / "tmp" / "jobs").glob("*"):
            with suppress(ValueError):
                if uuid.UUID(folder.name) not in active_jobs:
                    shutil.rmtree(folder, ignore_errors=True)
        limit = time.time() - OLD_UPLOAD_SECONDS
        for upload in (self.root / "tmp" / "uploads").glob("*.part"):
            with suppress(OSError):
                if upload.stat().st_mtime < limit:
                    upload.unlink()

    def clean_post_copies(self, busy: set[uuid.UUID]) -> None:
        """Remove copies of posts that are not on their way any more."""
        names = {str(post_id) for post_id in busy}
        for copy in (self.root / "tmp" / "posts").glob("*"):
            if copy.stem not in names or copy.suffix == ".part":
                with suppress(OSError):
                    copy.unlink()

    def _deletion_note(self, project_id: uuid.UUID) -> Path:
        return self.root / "tmp" / "deleted" / str(project_id)

    def _finish_deletion(self, note: Path) -> None:
        folder = self.root / "projects" / str(uuid.UUID(note.name))
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            logger.info("Some files are still open, trying again soon", extra={"folder": note.name})
        else:
            note.unlink(missing_ok=True)


def move_into_place(temporary: Path, final: Path) -> None:
    """Replace `final` with a finished file in one step.

    On Windows, a virus scanner often opens a new file for a moment, and the move
    is refused until it is done. So wait a little before giving up.
    """
    for delay in MOVE_RETRY_SECONDS:
        try:
            temporary.replace(final)
        except PermissionError:
            time.sleep(delay)
        else:
            return
    temporary.replace(final)
