"""Light/dark design tokens for VBDLIS Excel Builder.

Both modes render the same token template; there are no light-to-dark string
replacements, so every rule always has a colour that belongs to its mode.
"""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from launcher_ui.theme import resolve_dark

LIGHT = {
    "text": "#1e293b", "muted": "#5b6b80", "canvas": "#f1f5f9", "surface": "#ffffff", "surface_alt": "#f8fafc",
    "border": "#cbd5e1", "border_soft": "#e2e8f0",
    "tab": "#e2e8f0", "tab_text": "#475569", "tab_hover": "#f0f4fa",
    "primary": "#0b63ce", "primary_hover": "#0d74ef", "primary_pressed": "#0846a0", "primary_border": "#0950a8",
    "on_primary": "#ffffff", "focus_surface": "#f8fbff", "selection": "#bfdbfe",
    "row_selected": "#dbeafe", "row_selected_text": "#15395c",
    "button": "#f1f5f9", "button_hover": "#e2e8f0", "button_pressed": "#cbd5e1", "button_border_hover": "#94a3b8",
    "disabled_text": "#94a3b8", "disabled_surface": "#f1f5f9",
    "header": "#1e3a5f", "header_text": "#ffffff", "header_border": "#2c4f7a", "header_hover": "#2c4f7a",
    "grid": "#e8edf3",
    "warning_surface": "#fffbeb", "warning_text": "#78350f", "warning_border": "#fcd34d", "warning_accent": "#f59e0b",
    "info_surface": "#eff6ff", "info_text": "#1e3a5f", "info_border": "#bfdbfe", "info_accent": "#3b82f6",
    "success_surface": "#f0fdf4", "success_text": "#166534", "success_border": "#86efac",
    "error_surface": "#fef2f2", "error_text": "#b91c1c", "error_border": "#fca5a5",
    "status": "#1e3a5f", "status_text": "#e2e8f0",
    "tooltip": "#15395c", "tooltip_text": "#ffffff",
    "scroll_track": "#f1f5f9", "scroll_handle": "#cbd5e1", "scroll_hover": "#94a3b8",
    "check_border": "#94a3b8", "check_surface": "#ffffff",
    "required_surface": "#eff6ff", "required_text": "#1e3a5f",
}

DARK = {
    "text": "#f2f4f7", "muted": "#aab3c0", "canvas": "#1b1d21", "surface": "#25282d", "surface_alt": "#2a2d33",
    "border": "#454b55", "border_soft": "#363a41",
    "tab": "#2a2d33", "tab_text": "#b8c0cc", "tab_hover": "#30343b",
    "primary": "#7aa9ff", "primary_hover": "#9abfff", "primary_pressed": "#5a8be0", "primary_border": "#5a8be0",
    "on_primary": "#0d1a30", "focus_surface": "#2a2f38", "selection": "#355a9c",
    "row_selected": "#2c4470", "row_selected_text": "#f2f4f7",
    "button": "#2e3238", "button_hover": "#383c44", "button_pressed": "#454b55", "button_border_hover": "#6b7380",
    "disabled_text": "#7b8492", "disabled_surface": "#22252a",
    "header": "#2e3a4f", "header_text": "#f2f4f7", "header_border": "#3d4a60", "header_hover": "#3d4a60",
    "grid": "#33373e",
    "warning_surface": "#3a3020", "warning_text": "#ffd58a", "warning_border": "#6e5527", "warning_accent": "#f2b544",
    "info_surface": "#1f2e45", "info_text": "#cfe0ff", "info_border": "#34507a", "info_accent": "#7aa9ff",
    "success_surface": "#1f3527", "success_text": "#8fe0a0", "success_border": "#3e7a4f",
    "error_surface": "#3e2529", "error_text": "#ff9aa2", "error_border": "#8a3e46",
    "status": "#14161a", "status_text": "#c9d1dc",
    "tooltip": "#f2f4f7", "tooltip_text": "#172b42",
    "scroll_track": "#1b1d21", "scroll_handle": "#4e5562", "scroll_hover": "#6b7380",
    "check_border": "#6b7380", "check_surface": "#25282d",
    "required_surface": "#22324a", "required_text": "#dbe7ff",
}

STYLE_TEMPLATE = """
/* ── Base ── */
QWidget {
    font-family: "Segoe UI";
    font-size: 10pt;
    color: @text;
}
QMainWindow, QDialog, QMessageBox {
    background: @canvas;
}
QLabel { background: transparent; }

/* ── Tab bar ── */
QTabWidget::pane {
    background: @surface;
    border: 1px solid @border;
    border-top: none;
}
QTabWidget::tab-bar { left: 0px; }
QTabBar { qproperty-drawBase: 0; background: @canvas; }
QTabBar::tab {
    padding: 10px 20px;
    background: @tab;
    color: @tab_text;
    border: 1px solid @border;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
    font-size: 9.5pt;
}
QTabBar::tab:selected {
    background: @surface;
    color: @primary;
    font-weight: 600;
}
QTabBar::tab:hover:!selected {
    background: @tab_hover;
    color: @text;
}
QTabBar::tear { width: 0px; border: none; }
QTabBar QToolButton { background: @tab; border: 1px solid @border; }

/* ── Inputs ── */
QLineEdit, QComboBox, QSpinBox {
    background: @surface;
    color: @text;
    border: 1px solid @border;
    border-radius: 5px;
    padding: 5px 8px;
    min-height: 24px;
    selection-background-color: @selection;
    selection-color: @text;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid @primary;
    background: @focus_surface;
}
QLineEdit:read-only {
    background: @surface_alt;
    color: @muted;
}
QComboBox::drop-down {
    border: none;
    width: 26px;
}
QComboBox::down-arrow {
    image: url(__CHEVRON__);
    width: 16px;
    height: 16px;
}
QComboBox {
    padding-right: 28px;
    combobox-popup: 0;
}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    color: @disabled_text;
    background-color: @disabled_surface;
}
QComboBox QAbstractItemView {
    background-color: @surface;
    color: @text;
    border: 1px solid @border;
    selection-background-color: @row_selected;
    selection-color: @row_selected_text;
    outline: none;
}
QComboBox QAbstractItemView::item {
    min-height: 30px;
    padding: 3px 8px;
}
QComboBox QAbstractItemView::item:selected {
    background-color: @row_selected;
    color: @row_selected_text;
}
QTableWidget QComboBox, QTableWidget QLineEdit {
    min-height: 0px;
    padding: 3px 6px;
    margin: 2px;
    border-radius: 4px;
}
QTableWidget QComboBox { padding-right: 26px; }
QToolTip {
    background-color: @tooltip;
    color: @tooltip_text;
    border: none;
    padding: 6px;
}
QSpinBox::up-button, QSpinBox::down-button {
    width: 16px;
    border: none;
    background: transparent;
}
QSpinBox::up-arrow { image: url(__CHEVRON_UP__); width: 10px; height: 10px; }
QSpinBox::down-arrow { image: url(__CHEVRON__); width: 10px; height: 10px; }

/* ── Buttons ── */
QToolButton {
    background: @button;
    color: @text;
    border: 1px solid @border;
    border-radius: 5px;
    padding: 6px 12px;
    min-height: 26px;
}
QToolButton:hover { background: @button_hover; border-color: @button_border_hover; }
QToolButton:checked { background: @row_selected; color: @row_selected_text; }
QPushButton {
    background: @button;
    color: @text;
    border: 1px solid @border;
    border-radius: 5px;
    padding: 6px 14px;
    min-height: 28px;
    font-weight: 500;
}
QPushButton:hover {
    background: @button_hover;
    border-color: @button_border_hover;
}
QPushButton:pressed {
    background: @button_pressed;
}
QPushButton:focus {
    border-color: @primary;
}
QPushButton:disabled {
    color: @disabled_text;
    background: @disabled_surface;
    border-color: @border_soft;
}
QPushButton[accent="true"] {
    background: @primary;
    color: @on_primary;
    font-weight: 600;
    border: 1px solid @primary_border;
}
QPushButton[accent="true"]:hover {
    background: @primary_hover;
    border-color: @primary;
}
QPushButton[accent="true"]:pressed {
    background: @primary_pressed;
}
QPushButton[accent="true"]:disabled {
    color: @disabled_text;
    background: @disabled_surface;
    border-color: @border_soft;
}

/* ── Labels ── */
QLabel[warning="true"] {
    background: @warning_surface;
    color: @warning_text;
    border: 1px solid @warning_border;
    border-left: 4px solid @warning_accent;
    border-radius: 4px;
    padding: 8px 12px;
}
QLabel[info="true"] {
    background: @info_surface;
    color: @info_text;
    border: 1px solid @info_border;
    border-left: 4px solid @info_accent;
    border-radius: 4px;
    padding: 6px 12px;
}
QLabel[hint="true"] { color: @muted; }
QLabel[sectionTitle="true"] {
    color: @muted;
    font-weight: 600;
    font-size: 9pt;
    border-bottom: 1px solid @border_soft;
    padding-bottom: 4px;
    margin-top: 8px;
}
QLabel[panelTitle="true"] { font-weight: 600; color: @text; padding-bottom: 4px; }
QFrame[separator="true"] { background: @border_soft; border: none; max-height: 1px; min-height: 1px; }
QLabel[stats="true"] {
    background: @surface_alt;
    border: 1px solid @border_soft;
    border-radius: 4px;
    padding: 8px 12px;
    color: @text;
    font-size: 9pt;
}
QLabel[stats="true"][state="ok"] { background: @success_surface; border-color: @success_border; }
QLabel[stats="true"][state="error"] { background: @error_surface; border-color: @error_border; }
QLabel[state="okText"] { color: @success_text; }
QLabel[state="errorText"] { color: @error_text; }

/* ── Scroll areas ── */
QScrollArea, QScrollArea > QWidget > QWidget#settingsContent { background: @surface; border: none; }

/* ── Tables ── */
QTableWidget {
    background: @surface;
    color: @text;
    border: 1px solid @border_soft;
    gridline-color: @grid;
    selection-background-color: @row_selected;
    selection-color: @row_selected_text;
    alternate-background-color: @surface_alt;
}
QTableWidget::item {
    padding: 4px 8px;
}
QTableWidget::item:selected {
    background: @row_selected;
    color: @row_selected_text;
}
QHeaderView { background: @header; }
QHeaderView::section {
    background: @header;
    color: @header_text;
    padding: 7px 10px;
    border: none;
    border-right: 1px solid @header_border;
    font-weight: 600;
    font-size: 9pt;
}
QHeaderView::section:last {
    border-right: none;
}
QHeaderView::section:horizontal:hover {
    background: @header_hover;
}
QTableCornerButton::section { background: @header; border: none; }

/* ── Progress bar ── */
QProgressBar {
    border: 1px solid @border;
    border-radius: 4px;
    background: @surface_alt;
    color: @text;
    text-align: center;
    height: 18px;
}
QProgressBar::chunk {
    background: @primary;
    border-radius: 3px;
}

/* ── Scrollbars ── */
QScrollBar:vertical {
    background: @scroll_track;
    width: 10px;
    border: none;
}
QScrollBar::handle:vertical {
    background: @scroll_handle;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: @scroll_hover;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal {
    background: @scroll_track;
    height: 10px;
    border: none;
}
QScrollBar::handle:horizontal {
    background: @scroll_handle;
    border-radius: 5px;
    min-width: 30px;
}
QScrollBar::handle:horizontal:hover {
    background: @scroll_hover;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

/* ── CheckBox ── */
QCheckBox {
    spacing: 8px;
    background: transparent;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid @check_border;
    border-radius: 3px;
    background: @check_surface;
}
QCheckBox::indicator:checked {
    background: @primary;
    border-color: @primary;
    image: url(__CHECK__);
}
QCheckBox::indicator:hover {
    border-color: @primary;
}
QCheckBox::indicator:disabled {
    background: @disabled_surface;
    border-color: @border_soft;
}
QCheckBox:disabled { color: @disabled_text; }

/* ── Splitter ── */
QSplitter::handle {
    background: @border_soft;
    width: 4px;
    height: 4px;
}
QSplitter::handle:hover {
    background: @scroll_hover;
}

/* ── Status bar ── */
QStatusBar {
    background: @status;
    color: @status_text;
    font-size: 9pt;
    padding: 2px 8px;
}
QStatusBar QLabel { color: @status_text; }
"""


def is_dark() -> bool:
    app = QApplication.instance()
    mode = app.property("darkMode") if app else None
    return resolve_dark(None if mode is None else bool(mode))


def tokens(dark: bool | None = None) -> dict[str, str]:
    return DARK if (is_dark() if dark is None else dark) else LIGHT


def color(name: str, dark: bool | None = None) -> QColor:
    return QColor(tokens(dark)[name])


def render_style(dark: bool, icons: dict[str, str]) -> str:
    style = STYLE_TEMPLATE
    colors = DARK if dark else LIGHT
    for key in sorted(colors, key=len, reverse=True):
        style = style.replace("@" + key, colors[key])
    for placeholder, path in icons.items():
        style = style.replace(placeholder, path)
    return style


def repolish(widget) -> None:
    """Re-evaluate property selectors after a dynamic property change."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def align_form_labels(form) -> None:
    """Centre each QFormLayout label on its (taller) input instead of the top edge."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFormLayout, QLabel

    for row in range(form.rowCount()):
        label_item = form.itemAt(row, QFormLayout.LabelRole)
        field_item = form.itemAt(row, QFormLayout.FieldRole)
        label = label_item.widget() if label_item else None
        if not isinstance(label, QLabel) or field_item is None:
            continue
        field = field_item.widget() or field_item.layout()
        height = field.sizeHint().height() if field is not None else 0
        if height:
            label.setMinimumHeight(height)
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
