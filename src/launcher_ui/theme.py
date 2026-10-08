"""Shared Qt theme tokens for the launcher and every embedded tool.

Both modes are rendered from the same token template, so a colour can never be
"forgotten" by a light-to-dark string replacement. Palettes set every colour
role: an incomplete palette lets the Windows light/dark system palette leak into
labels, scroll areas and popups when it differs from the mode chosen in the app.
"""
import os
from pathlib import Path

from PySide6.QtGui import QColor, QPalette

# D1 light system shared with server/static/site.css and admin.css: ink for text
# and primary actions, neutral tints for selection, blue only for focus.
COLORS = {
    "canvas":"#F6F7F9", "surface":"#FFFFFF", "surface_elevated":"#FFFFFF", "text":"#0F1115", "muted":"#5C6370",
    "primary":"#0F1115", "hover":"#2A2E36", "pressed":"#000000", "tint":"#EEF0F3", "on_primary":"#FFFFFF",
    "secondary":"#5C6370", "border":"#DCDFE5", "focus":"#1F5EFF", "disabled":"#8A909B",
    "success":"#0F7A57", "warning":"#93560A", "error":"#BE3220",
    "hover_surface":"#FAFBFC", "disabled_surface":"#F1F2F4", "pressed_tint":"#E4E7EC",
    "success_tint":"#E6F5EE", "warning_tint":"#FDF2E1", "error_tint":"#FDEBE8",
    "note_surface":"#F1F2F5", "note_title":"#3F4654", "note_text":"#5C6370",
    "scroll_handle":"#CDD1D8", "scroll_hover":"#A9AFB9",
    "tooltip_surface":"#0F1115", "tooltip_text":"#FFFFFF", "border_strong":"#A9AFB9",
}
LIGHT_COLORS = dict(COLORS)
DARK_COLORS = {
    **COLORS,
    "canvas":"#111214", "surface":"#18191C", "surface_elevated":"#1F2024", "text":"#F2F3F5", "muted":"#A3A8B2",
    "primary":"#F2F3F5", "hover":"#D9DCE1", "pressed":"#BFC3CA", "tint":"#26282D", "on_primary":"#111214",
    "secondary":"#A3A8B2", "border":"#2E3035", "focus":"#7C9CFF", "disabled":"#6F7480",
    "success":"#4CC38A", "warning":"#F0B44C", "error":"#F2685A",
    "hover_surface":"#1D1F23", "disabled_surface":"#1A1B1E", "pressed_tint":"#2E3036",
    "success_tint":"#17291F", "warning_tint":"#2E2516", "error_tint":"#2E1A18",
    "note_surface":"#1D1F23", "note_title":"#C4C8D0", "note_text":"#A3A8B2",
    "scroll_handle":"#3A3D44", "scroll_hover":"#50545C",
    "tooltip_surface":"#F2F3F5", "tooltip_text":"#111214", "border_strong":"#50545C",
}
SPACING = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24}
FONT_FAMILY = "Be Vietnam Pro"
TYPOGRAPHY = {"family": f"'{FONT_FAMILY}'", "monospace": "'Consolas'", "caption": "8.5pt", "body": "9.5pt", "heading": "12pt", "display": "20pt"}
RADIUS = {"small": 6, "medium": 8, "large": 12}


_FONTS = Path(__file__).resolve().parent / "fonts"
_fonts_loaded = False


def ensure_fonts():
    """Register the bundled Be Vietnam Pro faces once per process.

    Qt falls back to the platform UI font when the files are missing, so a
    broken install still renders, only in Segoe UI.
    """
    global _fonts_loaded
    if _fonts_loaded:
        return
    try:
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    if QApplication.instance() is None:
        return
    for path in sorted(_FONTS.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    _fonts_loaded = True


def system_dark_mode():
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app and app.property("darkMode") is not None:
            return bool(app.property("darkMode"))
    except RuntimeError:
        pass
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return int(winreg.QueryValueEx(key, "AppsUseLightTheme")[0]) == 0
        except (OSError, ValueError):
            pass
    return False


def colors_for_mode(dark=False):
    return DARK_COLORS if dark else LIGHT_COLORS


def palette(dark=None):
    """Complete palette for the mode; no role falls back to the OS palette."""
    dark = system_dark_mode() if dark is None else bool(dark)
    c = colors_for_mode(dark)
    result = QPalette()
    roles = {
        QPalette.Window: c["canvas"], QPalette.WindowText: c["text"],
        QPalette.Base: c["surface"], QPalette.AlternateBase: c["canvas"],
        QPalette.Text: c["text"], QPalette.PlaceholderText: c["muted"],
        QPalette.Button: c["surface"], QPalette.ButtonText: c["text"], QPalette.BrightText: c["error"],
        QPalette.ToolTipBase: c["tooltip_surface"], QPalette.ToolTipText: c["tooltip_text"],
        QPalette.Highlight: c["primary"], QPalette.HighlightedText: c["on_primary"],
        QPalette.Link: c["primary"], QPalette.LinkVisited: c["pressed"],
        QPalette.Light: c["surface_elevated"], QPalette.Midlight: c["border"],
        QPalette.Mid: c["muted"], QPalette.Dark: c["scroll_handle"], QPalette.Shadow: "#000000",
    }
    for role, value in roles.items():
        result.setColor(role, QColor(value))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        result.setColor(QPalette.Disabled, role, QColor(c["disabled"]))
    for role in (QPalette.Base, QPalette.Button):
        result.setColor(QPalette.Disabled, role, QColor(c["disabled_surface"]))
    if hasattr(QPalette, "Accent"):
        result.setColor(QPalette.Accent, QColor(c["primary"]))
    return result


def apply_app_theme(app, dark):
    """Make the whole QApplication follow the mode chosen in the launcher.

    Dialogs, combo popups, menus and tooltips are separate windows that do not
    inherit a tool window's palette, so they must see the chosen mode too.
    """
    dark = bool(dark)
    ensure_fonts()
    app.setProperty("darkMode", dark)
    app.setPalette(palette(dark))
    try:
        from PySide6.QtCore import Qt
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    except (AttributeError, RuntimeError):
        pass  # Qt < 6.8 cannot override the scheme; the palette is still complete.
    return dark


def resolve_dark(dark=None):
    """The launcher's choice wins; standalone tools fall back to Windows."""
    return system_dark_mode() if dark is None else bool(dark)


_TEMPLATE = """
QMainWindow, QWidget#launcherView { background: @canvas; }
QWidget { font-family: @font_family; font-size: @font_body; color: @text; }
QLabel { background: transparent; border: none; }
QFrame#appHeader { background: @surface; border: none; border-bottom: 1px solid @border; border-radius: 0; }
QFrame#headerDivider { background: @border; border: none; }
QLabel#brandTile { background: @primary; color: @on_primary; border-radius: 7px; font-size: 11pt; font-weight: 700; }
QPushButton#headerLicense { padding: 6px 12px; min-height: 20px; font-size: 9pt; border: 1px solid @border; }
QPushButton#headerUpdate, QPushButton#headerHelp { padding: 6px 12px; min-height: 20px; font-size: 9pt; border: 1px solid transparent; background: transparent; }
QPushButton#headerUpdate:hover, QPushButton#headerHelp:hover { background: @tint; color: @text; }
QPushButton#headerLicense[licenseState="active"] { color: @success; }
QPushButton#headerLicense[licenseState="warning"] { color: @warning; }
QPushButton#headerLicense[licenseState="error"] { color: @error; }
QFrame#licenseExpiryBanner { background: @warning_tint; border: 1px solid @warning; border-radius: @radius_medium; }
QLabel#licenseExpiryText { color: @warning; font-weight: 650; }
QPushButton#licenseWarningHide { padding: 5px 9px; min-height: 18px; color: @warning; }
QLabel#brandMark { color: @text; font-size: 11pt; font-weight: 700; }
QLabel#brandCaption { color: @muted; font-size: 9pt; }
QLabel#brand { font-size: 17pt; font-weight: 700; }
QLabel#subtitle, QLabel#muted { color: @muted; }
QLabel#hintText { color: @muted; font-size: @font_caption; }
QLabel#errorText { color: @error; }
QLabel#pageTitle { font-size: @font_display; font-weight: 700; }
QLabel#sectionTitle { font-size: @font_heading; font-weight: 700; }
QLabel#cardTitle { font-size: 11pt; font-weight: 600; }
QLabel#eyebrow { font-size: 9pt; font-weight: 700; color: @primary; }
QLabel#versionStatus { color: @muted; font-size: 8pt; padding: 0 6px; }
QPushButton#updateNow { padding: 3px 9px; min-height: 18px; font-size: 8pt; }
QLabel#badge { color: @muted; background: @canvas; border: 1px solid @border; border-radius: 6px; padding: 3px 8px; font-size: 8pt; font-weight: 600; }
QLabel#toolIcon { background: @canvas; border: 1px solid @border; border-radius: 9px; }
QPushButton#toolCard { background: @surface; border: 1px solid @border; border-radius: @radius_large; padding: 0; text-align: left; }
QPushButton#toolCard:hover, QPushButton#toolCard[hovered="true"] { border-color: @border_strong; background: @surface; }
QPushButton#toolCard:pressed { background: @hover_surface; border-color: @primary; }
QPushButton#toolCard:focus { border: 2px solid @focus; }
QPushButton#toolCard:disabled { background: @hover_surface; color: @text; }
QPushButton#toolCard[cardState="busy"] { border: 2px solid @border_strong; background: @hover_surface; }
QPushButton#toolCard[cardState="success"] { border: 2px solid @success; background: @success_tint; }
QPushButton#toolCard[cardState="error"] { border: 2px solid @error; background: @error_tint; }
QPushButton#toolCard QLabel#cardTitle { color: @text; }
QPushButton#toolCard QLabel#muted { color: @muted; }
QLabel#cardStatus { color: @muted; font-size: 9pt; font-weight: 600; }
QPushButton#toolCard[cardState="success"] QLabel#cardStatus { color: @success; }
QPushButton#toolCard[cardState="error"] QLabel#cardStatus { color: @error; }
QProgressBar#cardProgress { border: none; border-radius: 3px; background: @pressed_tint; text-align: center; }
QProgressBar#cardProgress::chunk { border-radius: 3px; background: @primary; }
QFrame#safetyNote { background: @note_surface; border: none; border-radius: @radius_medium; }
QFrame#sidebarNote { background: transparent; border: none; }
QLabel#sidebarNoteTitle { color: @note_title; font-size: 9pt; font-weight: 600; }
QLabel#sidebarNoteText { color: @note_text; font-size: 9pt; }
QPushButton { background: @surface; color: @text; border: 1px solid @border; border-radius: @radius_medium;
 padding: 8px 14px; font-weight: 600; min-height: 22px; }
QPushButton:hover { background: @canvas; color: @text; border-color: @border_strong; }
QPushButton:pressed { background: @pressed_tint; }
QPushButton:focus { border: 2px solid @focus; padding: 7px 13px; }
QPushButton:disabled { color: @disabled; background: @disabled_surface; }
QPushButton[role="primary"] { background: @primary; color: @on_primary; border-color: @primary; }
QPushButton[role="primary"]:focus { border-color: @focus; }
QPushButton[role="primary"]:hover { background: @hover; color: @on_primary; }
QPushButton[role="danger"] { color: @error; border-color: @border; }
QPushButton[role="danger"]:hover { background: @error_tint; }
QDialog { background: @canvas; }
QDialog QLabel#dialogTitle { font-size: 18pt; font-weight: 700; }
QGroupBox { border: 1px solid @border; border-radius: @radius_medium; margin-top: 12px; padding: 14px 10px 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: @muted; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox, QDateEdit, QPlainTextEdit { background: @surface; color: @text; border: 1px solid @border; border-radius: @radius_medium; padding: 9px 11px; min-height: 23px; selection-background-color: @primary; selection-color: @on_primary; }
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDateEdit:hover, QPlainTextEdit:hover { border-color: @border_strong; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus { border: 2px solid @focus; padding: 8px 10px; }
QLineEdit:read-only, QPlainTextEdit:read-only { background: @canvas; }
QCheckBox, QRadioButton { spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid @border_strong; background: @surface; }
QCheckBox::indicator { border-radius: 4px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: @primary; }
QCheckBox::indicator:checked { background: @primary; border-color: @primary; image: url(@icon_check); }
QRadioButton::indicator:checked { background: @surface; border: 5px solid @primary; width: 8px; height: 8px; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { background: @disabled_surface; border-color: @border; }
QCheckBox:disabled, QRadioButton:disabled { color: @disabled; }
QComboBox { padding-right: 30px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: center right; width: 28px; border: none; background: transparent; }
QComboBox::down-arrow { image: url(@icon_down); width: 14px; height: 14px; }
QComboBox::down-arrow:disabled { image: none; }
QComboBox QAbstractItemView { background: @surface; color: @text; border: 1px solid @border; selection-background-color: @tint; selection-color: @text; outline: 0; }
QSpinBox, QDateEdit { padding-right: 24px; }
QSpinBox::up-button, QDateEdit::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none; background: transparent; }
QSpinBox::down-button, QDateEdit::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none; background: transparent; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDateEdit::up-button:hover, QDateEdit::down-button:hover { background: @tint; }
QSpinBox::up-arrow, QDateEdit::up-arrow { image: url(@icon_up); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDateEdit::down-arrow { image: url(@icon_down); width: 10px; height: 10px; }
QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled { image: none; }
QProgressBar { border: 1px solid @border; border-radius: 6px; background: @surface; color: @text; text-align: center; min-height: 24px; }
QProgressBar::chunk { background: @primary; border-radius: 5px; }
QDialogButtonBox QPushButton { min-width: 96px; }
QMessageBox { background: @canvas; }
QMessageBox QLabel { min-width: 280px; }
QProgressDialog { background: @canvas; }
QTabWidget::pane { background: @surface; border: 1px solid @border; border-radius: @radius_medium; }
QTabBar::tab { background: @canvas; color: @muted; border: 1px solid @border; padding: 9px 14px; min-width: 90px; }
QTabBar::tab:selected { background: @surface; color: @text; font-weight: 700; border-bottom: 2px solid @primary; }
QTabBar::tab:hover:!selected { background: @tint; color: @text; }
QMenu { background: @surface; color: @text; border: 1px solid @border; padding: 5px; }
QMenu::item { padding: 7px 24px 7px 10px; border-radius: @radius_small; }
QMenu::item:selected { background: @tint; color: @text; }
QPushButton#navButton { text-align: left; padding: 7px 12px; min-height: 20px; border: 1px solid transparent; background: transparent; color: @muted; }
QPushButton#navButton:hover { background: @tint; color: @text; border-color: transparent; }
QPushButton#navButton:checked { background: @surface; color: @text; border: 1px solid @border; }
QPushButton#navButton:focus { border: 2px solid @focus; padding: 6px 11px; }
QLineEdit { background: @surface; color: @text; border: 1px solid @border; border-radius: @radius_medium;
 padding: 9px 11px; min-height: 23px; selection-background-color: @primary; selection-color: @on_primary; }
QLineEdit:focus { border: 2px solid @focus; padding: 8px 10px; }
QScrollArea, QStackedWidget { border: none; background: @canvas; }
QWidget#toolContent { background: @canvas; }
QTextBrowser { background: @surface; border: 1px solid @border; border-radius: @radius_large; padding: @space_lg;
 selection-background-color: @primary; selection-color: @on_primary; }
QTextBrowser:focus, QListWidget:focus { border: 2px solid @focus; }
QListWidget { background: @surface; border: 1px solid @border; border-radius: @radius_medium; padding: @radius_small; outline: 0; }
QListWidget::item { padding: 10px 8px; border-radius: 5px; }
QListWidget::item:selected { background: @tint; color: @text; }
QListWidget::item:hover { background: @hover_surface; }
QTableWidget { background: @surface; color: @text; alternate-background-color: @canvas;
 border: 1px solid @border; gridline-color: @border; selection-background-color: @tint; selection-color: @text; }
QTableWidget::item { padding: 4px 6px; }
QTableWidget::item:selected { background: @tint; color: @text; }
QHeaderView::section { background: @canvas; color: @muted; border: none; border-bottom: 1px solid @border; border-right: 1px solid @border;
 padding: 7px 8px; font-weight: 600; }
QTableCornerButton::section { background: @canvas; border: none; }
QStatusBar { background: @surface; color: @muted; border-top: 1px solid @border; padding: 5px 16px; }
QScrollBar:vertical { background: @canvas; width: 12px; border: none; }
QScrollBar::handle:vertical { background: @scroll_handle; border-radius: 5px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: @scroll_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: @tooltip_surface; color: @tooltip_text; border: none; padding: 6px 8px; border-radius: 6px; }
QFrame#toast { background: @surface_elevated; border: 1px solid @border; border-radius: @radius_large; }
QFrame#toast[toastState="success"] { border-color: @success; }
QFrame#toast[toastState="error"] { border-color: @error; }
QLabel#toastText { color: @text; font-size: 9.5pt; font-weight: 600; }
QFrame#toast[toastState="success"] QLabel#toastMarker { background: @success; border-radius: 4px; }
QFrame#toast[toastState="error"] QLabel#toastMarker { background: @error; border-radius: 4px; }
"""


_ASSETS = Path(__file__).resolve().parent / "assets"


def _icons(dark):
    suffix = "_dark" if dark else ""
    return {name: (_ASSETS / f"{file}{suffix}.svg").as_posix()
            for name, file in (("icon_check", "check"), ("icon_down", "chevron_down"), ("icon_up", "chevron_up"))}


def _render(colors, dark=False):
    style = _TEMPLATE
    for key, path in _icons(dark).items():
        style = style.replace("@" + key, path)
    for key in sorted(colors, key=len, reverse=True):
        style = style.replace("@" + key, colors[key])
    for key, value in SPACING.items():
        style = style.replace("@space_" + key, f"{value}px")
    for key, value in TYPOGRAPHY.items():
        style = style.replace("@font_" + key, value)
    for key, value in RADIUS.items():
        style = style.replace("@radius_" + key, f"{value}px")
    return style


STYLE = _render(LIGHT_COLORS)
DARK_STYLE = _render(DARK_COLORS, dark=True)


def style_for_mode(dark=False):
    return DARK_STYLE if dark else STYLE


def apply_shared_theme(window, dark=None):
    """Apply V2 tokens to an existing Qt window without touching its logic."""
    resolved = resolve_dark(dark)
    ensure_fonts()
    window.setPalette(palette(resolved))
    window.setStyleSheet(style_for_mode(resolved))
    window.setProperty("uiVersion", "2")
    return window
