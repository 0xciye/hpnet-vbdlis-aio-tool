from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QListView
from launcher_ui.theme import palette as theme_palette

from .theme import is_dark


class ComboBox(QComboBox):
    """Use a styled list popup consistently, including on dark Windows themes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        view = QListView(self)
        view.setUniformItemSizes(True)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setView(view)
        view.setPalette(theme_palette(is_dark()))
        self.setMaxVisibleItems(12)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event):
        # Scrolling a form/table must not silently change its configuration.
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()
