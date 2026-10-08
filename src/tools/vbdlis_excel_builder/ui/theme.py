"""Light/dark design tokens for VBDLIS Excel Builder.

Both modes render the same token template; there are no light-to-dark string
replacements, so every rule always has a colour that belongs to its mode.
"""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from launcher_ui.theme import resolve_dark

# D1 system, shared with launcher_ui/theme.py and the website.
LIGHT = {
    "text": "#0f1115", "muted": "#5c6370", "canvas": "#f6f7f9", "surface": "#ffffff", "surface_alt": "#fafbfc",
    "border": "#d4d8df", "border_soft": "#e7e9ee",
    "tab": "#eef0f3", "tab_text": "#3f4654", "tab_hover": "#f4f5f7",
    "primary": "#0f1115", "primary_hover": "#2a2e36", "primary_pressed": "#000000", "primary_border": "#0f1115",
    "on_primary": "#ffffff", "focus_surface": "#f7f9ff", "selection": "#d6e2ff",
    "row_selected": "#eef3ff", "row_selected_text": "#0f1115",
    "button": "#f4f5f7", "button_hover": "#eef0f3", "button_pressed": "#e4e7ec", "button_border_hover": "#a9afb9",
    "disabled_text": "#8a909b", "disabled_surface": "#f1f2f4",
    "header": "#f3f4f6", "header_text": "#3f4654", "header_border": "#e7e9ee", "header_hover": "#eceef2",
    "grid": "#e7e9ee",
    "warning_surface": "#fdf2e1", "warning_text": "#93560a", "warning_border": "#f2d3a2", "warning_accent": "#d9891a",
    "info_surface": "#eef3ff", "info_text": "#1748d1", "info_border": "#d7e2ff", "info_accent": "#1f5eff",
    "success_surface": "#e6f5ee", "success_text": "#0f7a57", "success_border": "#b5dec9",
    "error_surface": "#fdebe8", "error_text": "#be3220", "error_border": "#f5c9c1",
    "status": "#ffffff", "status_text": "#5c6370",
    "tooltip": "#0f1115", "tooltip_text": "#ffffff",
    "scroll_track": "#f6f7f9", "scroll_handle": "#cdd1d8", "scroll_hover": "#a9afb9",
    "check_border": "#a9afb9", "check_surface": "#ffffff",
    "required_surface": "#eef3ff", "required_text": "#1748d1",
}

DARK = {
    "text": "#f2f3f5", "muted": "#a3a8b2", "canvas": "#111214", "surface": "#18191c", "surface_alt": "#1d1f23",
    "border": "#2e3035", "border_soft": "#25272b",
    "tab": "#1d1f23", "tab_text": "#a3a8b2", "tab_hover": "#26282d",
    "primary": "#f2f3f5", "primary_hover": "#d9dce1", "primary_pressed": "#bfc3ca", "primary_border": "#f2f3f5",
    "on_primary": "#111214", "focus_surface": "#1a1d26", "selection": "#2b3a66",
    "row_selected": "#23293a", "row_selected_text": "#f2f3f5",
    "button": "#1f2024", "button_hover": "#26282d", "button_pressed": "#2e3036", "button_border_hover": "#50545c",
    "disabled_text": "#6f7480", "disabled_surface": "#1a1b1e",
    "header": "#1d1f24", "header_text": "#c4c8d0", "header_border": "#2e3035", "header_hover": "#26282e",
    "grid": "#25272b",
    "warning_surface": "#2e2516", "warning_text": "#f0b44c", "warning_border": "#5a4520", "warning_accent": "#f0b44c",
    "info_surface": "#1a2340", "info_text": "#c9d6ff", "info_border": "#2f3f6e", "info_accent": "#7c9cff",
    "success_surface": "#17291f", "success_text": "#4cc38a", "success_border": "#2a5a40",
    "error_surface": "#2e1a18", "error_text": "#f2685a", "error_border": "#6a2e26",
    "status": "#111214", "status_text": "#a3a8b2",
    "tooltip": "#f2f3f5", "tooltip_text": "#111214",
    "scroll_track": "#111214", "scroll_handle": "#3a3d44", "scroll_hover": "#50545c",
    "check_border": "#50545c", "check_surface": "#18191c",
    "required_surface": "#1a2340", "required_text": "#c9d6ff",
}

STYLE_TEMPLATE = """
/* ── Base ── */
QWidget {
    font-family: "Be Vietnam Pro";
    font-size: 9.5pt;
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
