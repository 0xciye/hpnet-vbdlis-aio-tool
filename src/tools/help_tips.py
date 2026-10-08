"""Small "?" markers after field labels that explain what to enter.

A marker is matched to an existing label by its visible text, so no screen
layout has to change: it floats beside the label in the label's own parent.
Hovering shows the explanation as a tooltip; clicking, Enter or Space opens it
in a popup that stays until the user clicks elsewhere or presses Esc.
"""
import re

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPalette, QPen
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QFrame, QLabel, QRadioButton,
                               QStyle, QStyleOptionButton, QVBoxLayout, QWidget)

TIP_SIZE = 16
GAP = 6


def help_key(text):
    """Visible label text without markup, required-field stars or a trailing colon."""
    text = re.sub(r"<[^>]+>", "", text or "").replace("&&", "\0").replace("&", "").replace("\0", "&")
    return " ".join(text.replace("*", " ").split()).rstrip(" :：").casefold()


class HelpPopup(QFrame):
    def __init__(self, anchor, title, text):
        super().__init__(anchor.window(), Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("helpPopup")
        palette = anchor.palette()
        surface, ink = palette.color(QPalette.ToolTipBase), palette.color(QPalette.ToolTipText)
        self.setStyleSheet(
            f"QFrame#helpPopup {{ background: {surface.name()}; border: 1px solid {palette.color(QPalette.Mid).name()};"
            f" border-radius: 8px; }} QFrame#helpPopup QLabel {{ color: {ink.name()}; background: transparent; }}")
        box = QVBoxLayout(self); box.setContentsMargins(14, 12, 14, 12); box.setSpacing(6)
        heading = QLabel(title); heading_font = heading.font(); heading_font.setBold(True); heading.setFont(heading_font)
        body = QLabel(text); body.setWordWrap(True); body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for label in (heading, body):
            label.setMaximumWidth(380); box.addWidget(label)
        self.setAccessibleName(f"Giải thích: {title}")

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.close(); return
        super().keyPressEvent(event)


class HelpTip(QAbstractButton):
    def __init__(self, title, text, parent):
        super().__init__(parent)
        self.title, self.help_text = title, text
        self.setFixedSize(TIP_SIZE, TIP_SIZE)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip(text)
        self.setAccessibleName(f"Giải thích: {title}")
        self.setAccessibleDescription(text)
        self.clicked.connect(self.show_popup)

    def show_popup(self):
        popup = HelpPopup(self, self.title, self.help_text)
        popup.adjustSize()
        position = self.mapToGlobal(QPoint(0, self.height() + 6))
        screen = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        position.setX(max(screen.left() + 8, min(position.x(), screen.right() - popup.width() - 8)))
        if position.y() + popup.height() > screen.bottom() - 8:
            position.setY(self.mapToGlobal(QPoint(0, 0)).y() - popup.height() - 6)
        popup.move(position); popup.show(); popup.setFocus()

    def enterEvent(self, event):
        self.update(); super().enterEvent(event)

    def leaveEvent(self, event):
        self.update(); super().leaveEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        palette = self.palette()
        color = QColor(palette.color(QPalette.WindowText))
        if not (self.underMouse() or self.hasFocus()):
            color.setAlpha(150)
        circle = QRectF(1.0, 1.0, TIP_SIZE - 2.0, TIP_SIZE - 2.0)
        if self.hasFocus():
            painter.setPen(QPen(palette.color(QPalette.Highlight), 2.0)); painter.drawEllipse(circle.adjusted(-0.5, -0.5, 0.5, 0.5))
        else:
            painter.setPen(QPen(color, 1.2)); painter.drawEllipse(circle)
        font = QFont(self.font()); font.setBold(True); font.setPointSizeF(7.5); painter.setFont(font)
        painter.setPen(color); painter.drawText(circle, Qt.AlignCenter, "?")


class _Follower(QObject):
    """Keeps a tip beside its anchor when the anchor moves, resizes or hides."""

    def __init__(self, anchor, tip):
        super().__init__(anchor)
        self.anchor, self.tip = anchor, tip

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.FontChange, QEvent.LayoutRequest, QEvent.Polish):
            place(self.anchor, self.tip)
        elif kind == QEvent.ShowToParent:
            self.tip.show(); place(self.anchor, self.tip)
        elif kind == QEvent.HideToParent:
            self.tip.hide()
        return False


def _text_offset(anchor):
    """Left edge of the anchor's text, in anchor coordinates."""
    if isinstance(anchor, QLabel):
        return anchor.contentsRect().left()
    option = QStyleOptionButton(); option.initFrom(anchor); option.text = anchor.text()
    element = QStyle.SE_RadioButtonContents if isinstance(anchor, QRadioButton) else QStyle.SE_CheckBoxContents
    return anchor.style().subElementRect(element, option, anchor).left()


def place(anchor, tip):
    metrics = anchor.fontMetrics()
    text = re.sub(r"<[^>]+>", "", anchor.text()).replace("&&", "&")
    left = _text_offset(anchor)
    advance = max(metrics.horizontalAdvance(line) for line in (text.splitlines() or [""]))
    right_aligned = isinstance(anchor, QLabel) and bool(anchor.alignment() & Qt.AlignRight)
    if right_aligned or left + advance + GAP + TIP_SIZE > anchor.width():
        x = anchor.width() - TIP_SIZE
    else:
        x = left + advance + GAP
    y = max(0, (min(anchor.height(), metrics.height() + 6) - TIP_SIZE) // 2) if isinstance(anchor, QLabel) and anchor.wordWrap() \
        else (anchor.height() - TIP_SIZE) // 2
    tip.move(anchor.mapTo(tip.parentWidget(), QPoint(x, y)))
    tip.raise_()


def attach_help(anchor, text, title=None):
    """Put a "?" marker after ``anchor`` (a QLabel, QCheckBox or QRadioButton)."""
    existing = getattr(anchor, "_help_tip", None)
    if existing is not None:
        existing.help_text = text; existing.setToolTip(text); existing.setAccessibleDescription(text)
        return existing
    parent = anchor.parentWidget()
    if parent is None:
        raise ValueError("Nhãn chưa nằm trong cửa sổ nên chưa gắn được nút giải thích.")
    title = title or re.sub(r"<[^>]+>", "", anchor.text()).replace("*", "").strip(" :")
    tip = HelpTip(title, text, parent)
    if isinstance(anchor, QLabel):
        margins = anchor.contentsMargins()
        anchor.setContentsMargins(margins.left(), margins.top(), margins.right() + TIP_SIZE + GAP, margins.bottom())
        if anchor.wordWrap():
            # Keep short labels on one line; the reserved space would otherwise push "*" down.
            single_line = anchor.fontMetrics().horizontalAdvance(anchor.text()) + margins.left() + margins.right() + TIP_SIZE + GAP + 4
            anchor.setMinimumWidth(max(anchor.minimumWidth(), min(single_line, 240)))
    else:
        anchor.setMinimumWidth(anchor.sizeHint().width() + TIP_SIZE + GAP)
    buddy = anchor.buddy() if isinstance(anchor, QLabel) else None
    if buddy is not None:
        if not buddy.accessibleDescription():
            buddy.setAccessibleDescription(text)
        QWidget.setTabOrder(buddy, tip)
    else:
        QWidget.setTabOrder(anchor, tip)
    follower = _Follower(anchor, tip); anchor.installEventFilter(follower)
    anchor._help_tip = tip
    tip.setVisible(anchor.isVisibleTo(parent))
    place(anchor, tip)
    return tip


def install_help_tips(root, tips):
    """Attach every tip whose key matches a visible label text under ``root``.

    A key may list several spellings separated by "|" for a label whose text
    changes with a mode. Returns the keys that were attached, so callers and
    tests can catch explanations whose label was renamed.
    """
    wanted = {help_key(spelling): key for key in tips for spelling in key.split("|")}
    matched = set()
    for anchor in root.findChildren(QLabel) + root.findChildren(QCheckBox) + root.findChildren(QRadioButton):
        key = wanted.get(help_key(anchor.text()))
        if key is not None and anchor.parentWidget() is not None:
            attach_help(anchor, tips[key])
            matched.add(key)
    return matched
