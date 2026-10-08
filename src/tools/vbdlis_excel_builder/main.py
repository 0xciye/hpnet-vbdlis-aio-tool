from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication

from tools.vbdlis_excel_builder.ui import MainWindow
from tools.vbdlis_excel_builder.utils.paths import app_data_dir, resource_path
from tools.vbdlis_excel_builder.ui.theme import is_dark, render_style
from launcher_ui.theme import apply_app_theme, palette as shared_palette
from launcher_ui.components import polish_window


def configure_logging() -> None:
    log_path = app_data_dir() / "logs" / "app.log"
    root = logging.getLogger()
    if not any(getattr(handler, "baseFilename", None) == str(log_path.resolve()) for handler in root.handlers):
        handler = RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        root.addHandler(handler)
    root.setLevel(logging.INFO)


def main() -> int:
    configure_logging()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VBDLIS.ExcelBuilder.Desktop")
    app = QApplication(sys.argv)
    configure_appearance(app)
    window = MainWindow()
    window.setWindowIcon(app.windowIcon())
    if "--smoke-test" in sys.argv:
        if app.windowIcon().isNull():
            raise RuntimeError("Thiếu icon ứng dụng trong bản đóng gói.")
        QTimer.singleShot(250, app.quit)
    else:
        window.show()
    return app.exec()


def light_palette() -> QPalette:
    """Palette for the active mode (name kept for existing callers)."""
    return shared_palette(is_dark())


def window_stylesheet() -> str:
    dark = is_dark()
    suffix = "_dark" if dark else ""
    icons = {
        "__CHEVRON_UP__": resource_path(f"resources/chevron_up{suffix}.svg").as_posix(),
        "__CHEVRON__": resource_path(f"resources/chevron_down{suffix}.svg").as_posix(),
        "__CHECK__": resource_path(f"resources/check{suffix}.svg").as_posix(),
    }
    return render_style(dark, icons)


def configure_window_appearance(window) -> None:
    """Style the builder window for the active mode (launcher or standalone)."""
    dark = is_dark()
    from launcher_ui.theme import ensure_fonts
    ensure_fonts()
    window.setPalette(shared_palette(dark))
    window.setStyleSheet(window_stylesheet())
    window.setWindowIcon(QIcon(str(resource_path("resources/app_icon.ico"))))
    # Pages that paint explicit cell colours refresh them for the new mode.
    for page_name in ("mapping_page", "advanced_page", "export_page"):
        page = getattr(window, page_name, None)
        if page is not None and hasattr(page, "apply_theme"):
            page.apply_theme(dark)
    polish_window(window)


def configure_appearance(app: QApplication) -> None:
    app.setApplicationName("VBDLIS Excel Builder")
    app.setOrganizationName("VBDLIS Tools")
    app.setStyle("Fusion")
    apply_app_theme(app, is_dark())
    app.setStyleSheet(window_stylesheet())
    app.setWindowIcon(QIcon(str(resource_path("resources/app_icon.ico"))))


if __name__ == "__main__":
    raise SystemExit(main())
