"""Delete only journaled working files, with resumable partial cleanup."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .editing import _checked_folder, _files
from .errors import StorageError


def write_photo_journal(path: Path, job: dict) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(job, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def directories(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_dir())


def remove_working_files(root: Path, folder: Path, files: list, folders: list[str]) -> None:
    relative = folder.relative_to(root).as_posix()
    _checked_folder(root, relative, must_exist=False)
    if not folder.exists():
        return
    expected = {item[0]: item for item in files}
    current = _files(folder)
    if any(expected.get(item[0]) != item for item in current):
        raise StorageError("暫存內容已變更，停止清理並保留作業紀錄")
    remaining_dirs = directories(folder)
    if not set(remaining_dirs) <= set(folders):
        raise StorageError("暫存出現未登錄目錄，停止清理並保留作業紀錄")
    # Check the whole tree before deleting anything, then revalidate each exact target.
    for item in current:
        target = _checked_folder(root, (folder / item[0]).relative_to(root).as_posix(),
                                 must_exist=False)
        stat = target.stat()
        with target.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if [item[0], stat.st_size, stat.st_mtime_ns, digest] != item:
            raise StorageError("暫存檔案已變更，停止清理")
        target.unlink()
    for name in sorted(remaining_dirs, key=lambda name: len(Path(name).parts), reverse=True):
        target = _checked_folder(root, (folder / name).relative_to(root).as_posix())
        target.rmdir()
    folder.rmdir()
