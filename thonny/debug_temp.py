"""Temporary source files for debugging untitled editors."""

import errno
import logging
import os
import shutil
import tempfile
import time

from thonny import get_thonny_user_dir

logger = logging.getLogger(__name__)
_MAX_AGE = 24 * 60 * 60


def _process_exists(pid):
    if os.name == "nt":
        # os.kill is not a safe liveness probe on Windows: it can terminate a process.
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER
        try:
            return kernel.WaitForSingleObject(handle, 0) != 0  # WAIT_OBJECT_0
        finally:
            kernel.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError as e:
        # Permission errors and unknown failures must not delete a live session.
        return e.errno != errno.ESRCH
    return True


class DebugTempFiles:
    def __init__(self):
        self._root = os.path.join(get_thonny_user_dir(), "debug-temp")
        self._session_dir = None
        self._paths = {}
        self._active_path = None
        self._sweep()

    def _sweep(self):
        try:
            names = os.listdir(self._root)
        except FileNotFoundError:
            return
        except OSError:
            logger.warning("Could not list debug temp files", exc_info=True)
            return
        for name in names:
            try:
                pid_text, _ = name.split("-", 1)
                pid = int(pid_text)
                path = os.path.join(self._root, name)
                if pid > 0 and not os.path.islink(path) and os.path.isdir(path):
                    if time.time() - os.path.getmtime(path) > _MAX_AGE and not _process_exists(pid):
                        shutil.rmtree(path)
            except (ValueError, OSError):
                logger.warning("Could not clean debug temp entry %s", name, exc_info=True)

    def write(self, editor):
        if self._session_dir is None:
            os.makedirs(self._root, exist_ok=True)
            self._session_dir = tempfile.mkdtemp(prefix=f"{os.getpid()}-", dir=self._root)
        if editor not in self._paths:
            directory = tempfile.mkdtemp(dir=self._session_dir)
            self._paths[editor] = os.path.join(directory, "untitled.py")
        path = self._paths[editor]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fp:
            fp.write(editor.get_code_view().get_content_as_bytes())
        self._active_path = path
        return path

    def path_for_editor(self, editor):
        return self._paths.get(editor)

    def editor_for_path(self, path):
        path = os.path.normcase(os.path.abspath(path))
        for editor, candidate in self._paths.items():
            if os.path.normcase(os.path.abspath(candidate)) == path:
                return editor
        return None

    def finish(self):
        self._remove_file(self._active_path)
        self._active_path = None

    def close_editor(self, editor):
        path = self._paths.pop(editor, None)
        if path != self._active_path:
            self._remove_file(path)

    def _remove_file(self, path):
        if path:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError:
                logger.warning("Could not remove debug temp file %s", path, exc_info=True)

    def close(self):
        if self._session_dir:
            try:
                shutil.rmtree(self._session_dir)
            except OSError:
                logger.warning("Could not remove debug temp directory", exc_info=True)


manager = DebugTempFiles()
