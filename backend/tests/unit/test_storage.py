import os
import shutil
import time
import uuid
from pathlib import Path

import pytest

from clipforge.storage import files
from clipforge.storage.files import OLD_UPLOAD_SECONDS, Storage


@pytest.fixture
def storage(tmp_path: Path) -> Storage:
    return Storage(tmp_path)


def test_stored_paths_are_relative_and_come_back(storage: Storage) -> None:
    path = storage.work_path(uuid.UUID(int=1), "audio.wav")
    stored = storage.relative(path)
    assert stored == "projects/00000000-0000-0000-0000-000000000001/work/audio.wav"
    assert storage.absolute(stored) == path


@pytest.mark.parametrize("path", ["../secret.txt", "projects/../../secret.txt", "/etc/passwd"])
def test_a_path_can_never_leave_the_data_folder(storage: Storage, path: str) -> None:
    with pytest.raises(ValueError, match="outside the data folder"):
        storage.absolute(path)


def test_deleting_is_repeated_until_every_file_is_gone(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_id = uuid.uuid4()
    storage.create_project_dirs(project_id)
    # Windows refuses to delete a file that the player still has open.
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", lambda *_, **__: None)
        storage.delete_project(project_id)
    assert storage.project_dir(project_id).exists()
    storage.finish_deletions()
    assert not storage.project_dir(project_id).exists()
    assert list((storage.root / "tmp" / "deleted").iterdir()) == []


def test_cleaning_keeps_what_is_still_in_use(storage: Storage) -> None:
    running, crashed = uuid.uuid4(), uuid.uuid4()
    for job_id in (running, crashed):
        storage.job_dir(job_id).mkdir(parents=True)
    arriving, forgotten = storage.new_upload_path(), storage.new_upload_path()
    arriving.touch()
    forgotten.touch()
    old = time.time() - OLD_UPLOAD_SECONDS - 60
    os.utime(forgotten, (old, old))

    storage.clean_temporary_files({running})
    assert storage.job_dir(running).exists()
    assert not storage.job_dir(crashed).exists()
    assert arriving.exists()
    assert not forgotten.exists()


def test_a_move_waits_for_the_virus_scanner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(files, "MOVE_RETRY_SECONDS", (0, 0, 0))
    really_replace, refusals = Path.replace, [PermissionError(), PermissionError()]

    def replace(source: Path, target: Path) -> Path:
        if refusals:
            raise refusals.pop()
        return really_replace(source, target)

    monkeypatch.setattr(Path, "replace", replace)
    source, target = tmp_path / "new.part", tmp_path / "original.mp4"
    source.write_bytes(b"video")
    files.move_into_place(source, target)
    assert target.read_bytes() == b"video"
    assert not source.exists()
