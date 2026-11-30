import json
import os
import shutil
import uuid
from pathlib import Path

import pytest

from backend.app.db import connect
from tests.test_api import jpeg_bytes
from tests.test_fire_edit import client_at, fire_case, update_body


def save_workspace(client, case, *, files=(), **changes):
    edit = client.get("/api/cases/" + case["id"] + "/edit").json()
    body = update_body(edit, **changes)
    return client.post(
        "/api/cases/" + case["id"] + "/save", data={"change": json.dumps(body)}, files=list(files)
    )


def test_workspace_save_adds_reorders_roles_and_cleans_originals(tmp_path):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    old = tmp_path / "photos" / case["folder_path"]
    original = (old / case["photos"][0]["stored_name"]).read_bytes()
    response = save_workspace(
        client,
        case,
        address_code="M3-02",
        photos=[
            {"upload_index": 0, "role": "中"},
            {"photo_id": case["photos"][0]["id"], "role": "完成"},
        ],
        files=[("photos", ("new.jpg", jpeg_bytes((1, 200, 40)), "image/jpeg"))],
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["id"] == case["id"] and saved["photo_count"] == 2
    assert [p["role"] for p in saved["photos"]] == ["中", "完成"]
    assert saved["photos"][1]["id"] == case["photos"][0]["id"]
    assert client.get(saved["photos"][1]["content_url"]).content == original
    assert "photo_backup" not in saved
    assert not (tmp_path / "photos/.matlens-history").exists()
    assert not old.exists() and client.get("/api/cases").json()["total"] == 1
    removed = save_workspace(
        client, saved, photos=[{"photo_id": saved["photos"][0]["id"], "role": "中"}]
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["photo_count"] == 1
    assert not (tmp_path / "photos/.matlens-history").exists()
    assert not (tmp_path / "photos/.staging").exists()
    scan = client.post(
        "/api/cases/rescan", params={"path": str(tmp_path / "photos"), "prune": False}
    )
    assert scan.status_code == 200 and client.get("/api/cases").json()["total"] == 1


def test_unchanged_photos_are_not_renamed_or_copied(tmp_path):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    response = save_workspace(
        client, case, notes="只改備註", photos=[{"photo_id": case["photos"][0]["id"], "role": "前"}]
    )
    assert response.status_code == 200, response.text
    assert response.json()["photos"] == case["photos"]
    assert not list((tmp_path / "photos/.matlens-history").glob("*"))


def test_successful_photo_change_removes_work_directories(tmp_path):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 200, response.text
    assert "photo_backup" not in response.json()
    assert not (tmp_path / "photos/.staging").exists()
    assert not (tmp_path / "photos/.matlens-history").exists()
    assert not list((tmp_path / "case-edits").glob("*.json"))


@pytest.mark.parametrize(
    "selection",
    [
        [],
        [{"photo_id": "someone-else", "role": "前"}],
        [{"upload_index": 7, "role": "前"}],
        [{"upload_index": 0, "role": "未知角色"}],
    ],
)
def test_invalid_photo_changes_preserve_original(tmp_path, selection):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    response = save_workspace(client, case, photos=selection)
    assert response.status_code in [400, 422], response.text
    assert client.get("/api/cases/" + case["id"]).json()["photos"] == case["photos"]


def test_workspace_failure_restores_sqlite_and_files(tmp_path, monkeypatch):
    from backend.app.storage import workspace_edit

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)

    def fail(*args):
        raise OSError("injected write failure")

    monkeypatch.setattr(workspace_edit, "_write_case", fail)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 400
    assert client.get("/api/cases/" + case["id"]).json()["photos"] == case["photos"]
    assert (tmp_path / "photos" / case["folder_path"] / case["photos"][0]["stored_name"]).is_file()
    assert not (tmp_path / "photos/.staging").exists()
    assert not (tmp_path / "photos/.matlens-history").exists()


def test_photo_recovery_keeps_database_write_lock(tmp_path, monkeypatch):
    import sqlite3

    from backend.app.storage import workspace_edit

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    restore = workspace_edit.recover_photo_edit

    def fail(*args):
        raise OSError("injected failure")

    def locked_restore(connection, path, job):
        with connect(tmp_path / "matlens.db") as other:
            other.execute("PRAGMA busy_timeout=0")
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("BEGIN IMMEDIATE")
        return restore(connection, path, job)

    monkeypatch.setattr(workspace_edit, "_write_case", fail)
    monkeypatch.setattr(workspace_edit, "recover_photo_edit", locked_restore)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 400


def test_bad_image_does_not_replace_old_case(tmp_path):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    response = save_workspace(
        client,
        case,
        photos=[{"upload_index": 0, "role": "前"}],
        files=[("photos", ("bad.jpg", b"not an image", "image/jpeg"))],
    )
    assert response.status_code == 400
    assert client.get("/api/cases/" + case["id"]).json()["photos"] == case["photos"]
    assert not (tmp_path / "photos/.staging").exists()
    assert not (tmp_path / "photos/.matlens-history").exists()


def test_existing_photo_also_registered_elsewhere_can_still_change_role(tmp_path):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    old = tmp_path / "photos" / case["folder_path"]
    shutil.copytree(old, old.with_name("another-registered-copy"))
    client.post("/api/cases/rescan", params={"path": str(tmp_path / "photos"), "prune": False})
    assert client.get("/api/cases").json()["total"] == 2
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 200, response.text
    assert response.json()["photos"][0]["role"] == "中"


@pytest.mark.parametrize("phase", ["archived", "installed", "committed"])
@pytest.mark.parametrize("renamed", [False, True])
@pytest.mark.parametrize("cleanup", [False, True])
def test_photo_exchange_recovers_across_process_interruptions(tmp_path, phase, renamed, cleanup):
    from backend.app.storage.workspace_edit import _photo_journal

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    root = tmp_path / "photos"
    old = root / case["folder_path"]
    new = old.with_name("new-name") if renamed else old
    revision = uuid.uuid4().hex
    stage = root / ".staging" / revision
    archive = root / ".matlens-history" / revision
    stage.parent.mkdir(exist_ok=True)
    archive.parent.mkdir(exist_ok=True)
    shutil.copytree(old, stage)
    journal = _photo_journal(
        tmp_path / "matlens.db", case["id"], root, old, new, archive, stage, revision,
        cleanup=cleanup,
    )
    old.rename(archive)
    if phase != "archived":
        stage.rename(new)
    if phase == "committed":
        with connect(tmp_path / "matlens.db") as db:
            db.execute(
                "UPDATE cases SET folder_path=?,edit_revision=? WHERE id=?",
                (new.relative_to(root).as_posix(), revision, case["id"]),
            )
    client_at(tmp_path)
    assert not journal.exists()
    assert (new if phase == "committed" else old).is_dir()
    assert archive.exists() == (phase == "committed" and not cleanup)
    if cleanup:
        assert not stage.parent.exists()
        assert not archive.parent.exists()


def test_cleanup_preserves_other_jobs_old_backups_sources_and_non_photo_files(tmp_path):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    root = tmp_path / "photos"
    old = root / case["folder_path"]
    original = (old / case["photos"][0]["stored_name"]).read_bytes()
    source = tmp_path / "source.jpg"
    source.write_bytes(original)
    (old / "notes/empty").mkdir(parents=True)
    (old / "notes/info.txt").write_text("保留資料", encoding="utf-8")
    for name in [".staging", ".matlens-history"]:
        folder = root / name / "previous-job"
        folder.mkdir(parents=True)
        (folder / "keep.txt").write_bytes(b"keep")
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "完成"}],
        name_with_sequence=True,
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert "edit_warning" not in saved
    assert saved["photos"][0]["stored_name"] == "01_完成.jpg"
    assert client.get(saved["photos"][0]["content_url"]).content == original
    assert source.read_bytes() == original
    assert (old / "notes/info.txt").read_text("utf-8") == "保留資料"
    assert (old / "notes/empty").is_dir()
    for name in [".staging", ".matlens-history"]:
        assert sorted(p.name for p in (root / name).iterdir()) == ["previous-job"]
        assert (root / name / "previous-job/keep.txt").read_bytes() == b"keep"
    reopened = client_at(tmp_path).get("/api/cases/" + case["id"]).json()
    assert reopened["photos"] == saved["photos"]


def test_partial_cleanup_resumes_after_restart_and_blocks_same_case_edits(tmp_path, monkeypatch):
    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    root = tmp_path / "photos"
    (root / case["folder_path"] / "info.txt").write_bytes(b"keep in new case")
    unlink = Path.unlink
    removed = []

    def interrupt(path, *args, **kwargs):
        if ".matlens-history" in path.parts:
            if removed:
                raise PermissionError("file is in use")
            removed.append(path.name)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", interrupt)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 200, response.text
    assert "暫存清理未完成" in response.json()["edit_warning"]
    assert removed
    journal, = (tmp_path / "case-edits").glob("*.json")
    job = json.loads(journal.read_text("utf-8"))
    assert job["phase"] == "cleanup_committed"
    assert len(list(Path(job["archive"]).iterdir())) == 1
    # A locked leftover must not prevent the saved case from loading after restart.
    restarted = client_at(tmp_path)
    saved = restarted.get("/api/cases/" + case["id"]).json()
    assert saved["photos"][0]["role"] == "中"
    assert restarted.get(saved["photos"][0]["content_url"]).status_code == 200
    assert "edit_warning" in restarted.get("/api/cases/" + case["id"] + "/edit").json()
    blocked = save_workspace(restarted, saved, notes="not yet")
    assert blocked.status_code == 409, blocked.text
    assert restarted.get("/api/cases/" + case["id"]).json()["notes"] != "not yet"
    monkeypatch.setattr(Path, "unlink", unlink)
    reopened = client_at(tmp_path)
    assert not journal.exists()
    assert not (root / ".staging").exists()
    assert not (root / ".matlens-history").exists()
    assert (root / saved["folder_path"] / "info.txt").read_bytes() == b"keep in new case"
    assert save_workspace(reopened, saved, notes="now saved").status_code == 200


@pytest.mark.parametrize("external", ["modified", "added", "empty_directory"])
def test_cleanup_refuses_external_changes_without_deleting_them(tmp_path, monkeypatch, external):
    from backend.app.storage import workspace_edit

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    remove = workspace_edit.remove_working_files
    changed = []

    def change_then_remove(root, folder, files, folders):
        if folder.parent.name == ".matlens-history" and not changed:
            if external == "modified":
                target = folder / case["photos"][0]["stored_name"]
                target.write_bytes(b"external change")
            elif external == "added":
                target = folder / "external.txt"
                target.write_bytes(b"external change")
            else:
                target = folder / "external-directory"
                target.mkdir()
            changed.append(target)
        remove(root, folder, files, folders)

    monkeypatch.setattr(workspace_edit, "remove_working_files", change_then_remove)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 200, response.text
    assert "edit_warning" in response.json()
    assert changed[0].exists()
    assert list((tmp_path / "case-edits").glob("*.json"))
    assert client.get(response.json()["photos"][0]["content_url"]).status_code == 200
    client_at(tmp_path)
    assert changed[0].exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and hidden attributes")
def test_windows_workdirs_hidden_and_open_file_delays_cleanup(tmp_path, monkeypatch):
    import stat

    from backend.app.storage import workspace_edit

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    root = tmp_path / "photos"
    remove = workspace_edit.remove_working_files

    def locked_remove(root, folder, files, folders):
        if folder.parent.name == ".matlens-history":
            assert folder.parent.stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
            assert (root / ".staging").stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
            with (folder / files[0][0]).open("rb"):
                return remove(root, folder, files, folders)
        return remove(root, folder, files, folders)

    monkeypatch.setattr(workspace_edit, "remove_working_files", locked_remove)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 200, response.text
    assert "edit_warning" in response.json()
    monkeypatch.setattr(workspace_edit, "remove_working_files", remove)
    client_at(tmp_path)
    assert not (root / ".matlens-history").exists()


def test_failed_upload_cleans_its_partial_files_and_keeps_old_case(tmp_path, monkeypatch):
    from backend.app.storage import workspace_edit

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)

    async def disk_full(upload, target):
        target.write_bytes(b"partial upload")
        raise OSError("disk full")

    monkeypatch.setattr(workspace_edit, "_save_upload", disk_full)
    response = save_workspace(
        client, case, photos=[{"upload_index": 0, "role": "前"}],
        files=[("photos", ("new.jpg", jpeg_bytes((1, 2, 3)), "image/jpeg"))],
    )
    assert response.status_code == 400
    assert client.get("/api/cases/" + case["id"]).json()["photos"] == case["photos"]
    assert not (tmp_path / "photos/.staging").exists()
    assert not (tmp_path / "photos/.matlens-history").exists()


def test_cleanup_rejects_workdir_redirection_without_touching_external_files(tmp_path):
    from backend.app.storage.errors import StorageError
    from backend.app.storage.photo_cleanup import remove_working_files
    from backend.app.storage.workdirs import work_directory

    root = tmp_path / "photos"
    root.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    (external / "keep.txt").write_bytes(b"source must survive")
    redirected = root / ".matlens-history"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(external), str(redirected))
    else:
        redirected.symlink_to(external, target_is_directory=True)
    with pytest.raises(StorageError):
        work_directory(root, ".matlens-history")
    with pytest.raises(StorageError):
        remove_working_files(root, redirected / uuid.uuid4().hex, [], [])
    assert (external / "keep.txt").read_bytes() == b"source must survive"


def test_interrupted_preparation_keeps_unverified_files_and_original_case(tmp_path):
    from backend.app.storage.workspace_edit import _photo_journal

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    root = tmp_path / "photos"
    old = root / case["folder_path"]
    revision = uuid.uuid4().hex
    stage = root / ".staging" / revision
    archive = root / ".matlens-history" / revision
    stage.mkdir(parents=True)
    journal = _photo_journal(
        tmp_path / "matlens.db", case["id"], root, old, old, archive, stage, revision,
        cleanup=True,
    )
    (stage / "unverified.bin").write_bytes(b"incomplete or external contents")
    reopened = client_at(tmp_path)
    assert journal.exists()
    assert (stage / "unverified.bin").read_bytes() == b"incomplete or external contents"
    assert reopened.get("/api/cases/" + case["id"]).json()["photos"] == case["photos"]
    assert "edit_warning" in reopened.get("/api/cases/" + case["id"] + "/edit").json()


def test_journal_write_failure_removes_empty_workdirs_before_any_upload(tmp_path, monkeypatch):
    from backend.app.storage import workspace_edit

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)

    def fail(*args, **kwargs):
        raise OSError("journal disk full")

    monkeypatch.setattr(workspace_edit, "_photo_journal", fail)
    response = save_workspace(
        client, case, photos=[{"photo_id": case["photos"][0]["id"], "role": "中"}]
    )
    assert response.status_code == 400
    assert client.get("/api/cases/" + case["id"]).json()["photos"] == case["photos"]
    assert not (tmp_path / "photos/.staging").exists()
    assert not (tmp_path / "photos/.matlens-history").exists()


def test_simultaneous_saves_of_same_revision_only_commit_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    client = client_at(tmp_path)
    case = fire_case(client, tmp_path)
    edit = client.get("/api/cases/" + case["id"] + "/edit").json()
    ready = Barrier(2)

    def save(role):
        change = update_body(edit, photos=[{"photo_id": case["photos"][0]["id"], "role": role}])
        ready.wait(timeout=10)
        return client.post("/api/cases/" + case["id"] + "/save",
                           data={"change": json.dumps(change)})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(save, ["中", "完成"]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    saved = client.get("/api/cases/" + case["id"]).json()
    successful, = [response.json() for response in responses if response.status_code == 200]
    assert saved["photos"] == successful["photos"]
    assert client.get(saved["photos"][0]["content_url"]).status_code == 200
    assert not (tmp_path / "photos/.staging").exists()
    assert not (tmp_path / "photos/.matlens-history").exists()
    assert not list((tmp_path / "case-edits").glob("*.json"))
