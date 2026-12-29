"""Entry point for the MediaDownloader desktop application with single-instance guard."""

from __future__ import annotations

import os
import sys

# Ensure project root is importable when launched directly via script path
if not getattr(sys, "frozen", False):
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

from app.config import APP_DISPLAY_NAME, APP_NAME


def _acquire_single_instance() -> object | None:
    """Return a Windows mutex handle if this is the first instance, or None if already running."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        mutex = kernel32.CreateMutexW(None, False, f"Global\\{APP_NAME}_SingleInstance_Mutex")
        if not mutex:
            return True
        ERROR_ALREADY_EXISTS = 183
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(mutex)
            _focus_existing_window()
            return None
        return mutex
    except Exception:
        return True


def _focus_existing_window() -> None:
    """Bring the already-running MediaDownloader window to the foreground."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        target_title = APP_DISPLAY_NAME
        matched_hwnd: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value.startswith(target_title):
                    matched_hwnd.append(hwnd)
                    return False
            return True

        user32.EnumWindows(enum_cb, 0)
        if matched_hwnd:
            hwnd = matched_hwnd[0]
            SW_RESTORE = 9
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def main() -> None:
    mutex = _acquire_single_instance()
    if mutex is None:
        return
    from app.ui.app_window import MediaDownloaderApp

    app = MediaDownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
