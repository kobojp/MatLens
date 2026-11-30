"""Hidden working directories; never recursively remove a shared parent."""

from __future__ import annotations

import ctypes
import errno
import logging
import os
from pathlib import Path

from .errors import StorageError

logger = logging.getLogger(__name__)


def work_directory(root: Path, name: str) -> Path:
    folder = root / name
    if name not in {".staging", ".matlens-history"}:
        raise StorageError("工作目錄名稱不正確")
    if root.is_symlink() or root.is_junction() or folder.is_symlink() or folder.is_junction():
        raise StorageError("工作目錄包含連結或重新導向")
    folder.mkdir(exist_ok=True)
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetFileAttributesW.argtypes = [ctypes.c_wchar_p]
        kernel.GetFileAttributesW.restype = ctypes.c_uint32
        kernel.SetFileAttributesW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
        kernel.SetFileAttributesW.restype = ctypes.c_int
        attributes = kernel.GetFileAttributesW(str(folder))
        if attributes == 0xFFFFFFFF or not kernel.SetFileAttributesW(str(folder), attributes | 2):
            logger.warning("無法隱藏工作目錄 %s：%s", folder, ctypes.WinError())
    return folder


def remove_empty_work_directory(folder: Path) -> None:
    if folder.is_symlink() or folder.is_junction():
        raise StorageError("工作目錄包含連結或重新導向")
    try:
        folder.rmdir()
    except OSError as error:
        if error.errno not in {errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST}:
            raise
