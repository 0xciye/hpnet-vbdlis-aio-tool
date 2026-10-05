"""Small V2 presentation helpers shared by every Qt tool.

These helpers only decorate existing widgets. Models, signals and services are
left untouched so a tool can adopt the visual system incrementally.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QAbstractSpinBox, QComboBox, QLineEdit, QPushButton, QTableWidget


_PRIMARY_WORDS = ("quét", "kiểm tra", "tạo", "chạy", "đọc dữ liệu", "áp dụng", "xuất", "lưu")
_DANGER_WORDS = ("xóa", "xoá", "clear", "gỡ bỏ", "hủy", "huỷ")


def polish_window(window):
    """Apply shared interaction affordances to an existing tool window."""
    window.setProperty("uiVersion", "2")
    for button in window.findChildren(QPushButton):
        button.setCursor(Qt.PointingHandCursor)
        if not button.accessibleName():
            button.setAccessibleName(button.text().replace("&", "").strip())
        text = button.text().casefold()
        if any(word in text for word in _DANGER_WORDS):
            button.setProperty("role", "danger")
        elif any(word in text for word in _PRIMARY_WORDS):
            button.setProperty("role", "primary")
        button.style().unpolish(button)
        button.style().polish(button)
    for field in window.findChildren(QLineEdit):
        field.setMinimumWidth(0)
        # Spin boxes and editable combos own an inner QLineEdit; a clear button
        # there collides with the step arrows / drop-down.
        if not isinstance(field.parentWidget(), (QAbstractSpinBox, QComboBox)):
            field.setClearButtonEnabled(True)
    for table in window.findChildren(QTableWidget):
        table.setAlternatingRowColors(True)
        table.setWordWrap(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.verticalHeader().setDefaultSectionSize(max(32, table.verticalHeader().defaultSectionSize()))
        table.horizontalHeader().setMinimumHeight(36)
        table.setAccessibleName(table.accessibleName() or "Bảng kết quả")
    return window
