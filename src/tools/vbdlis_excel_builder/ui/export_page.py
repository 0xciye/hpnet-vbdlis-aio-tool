from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme

_SEVERITY_ROLE = Qt.UserRole + 1

PREVIEW_COLUMNS = [
    ("A", "STT"), ("H", "Họ tên"), ("I", "CCCD"), ("J", "Ngày sinh"),
    ("N", "Vai trò"), ("T", "Số tờ"), ("U", "Số thửa"), ("Y", "Diện tích"),
    ("X", "Xứ đồng"), ("C", "Mục 2"), ("AX", "Mục 49"),
]

# (background token, foreground token) per severity; resolved for the active mode.
_SEV_TOKENS = {
    "ERROR":   ("error_surface", "error_text"),
    "WARNING": ("warning_surface", "warning_text"),
    "INFO":    ("info_surface", "info_text"),
}


def _severity_colors(severity: str, dark: bool | None = None) -> tuple[QColor, QColor]:
    background, foreground = _SEV_TOKENS.get(severity, ("surface", "text"))
    return theme.color(background, dark), theme.color(foreground, dark)

_SEV_LABELS = {
    "ERROR":   "LỖI",
    "WARNING": "CẢNH BÁO",
    "INFO":    "THÔNG TIN",
}


class ExportPage(QWidget):
    action_requested = Signal(str)

    def __init__(self):
        super().__init__()

        # Cấu hình file xuất
        self.filename = QLineEdit("VBDLIS_Output.xlsx")
        self.filename.setPlaceholderText("Tên file kết quả (.xlsx tự thêm nếu thiếu)")
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Chưa chọn thư mục…")
        choose_folder = QPushButton("📁  Chọn thư mục…")
        choose_folder.clicked.connect(self._choose_folder)
        self.report = QCheckBox("Xuất báo cáo kiểm tra (5 trang tính)")
        self.report.setChecked(True)

        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(choose_folder)

        form = QGridLayout()
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(16)
        form.setColumnMinimumWidth(0, 90)
        form.addWidget(QLabel("Tên file"), 0, 0, Qt.AlignRight | Qt.AlignVCenter)
        form.addWidget(self.filename, 0, 1)
        form.addWidget(QLabel("Thư mục"), 1, 0, Qt.AlignRight | Qt.AlignVCenter)
        form.addLayout(folder_row, 1, 1)
        form.addWidget(self.report, 2, 1)

        # Các nút thao tác
        self.validate_button = QPushButton("🔍  Kiểm tra")
        self.preview_button  = QPushButton("👁  Xem trước")
        self.export_button   = QPushButton("✅  Tạo file VBDLIS")
        self.export_button.setProperty("accent", True)
        self.export_button.setMinimumHeight(34)
        self.export_button.setEnabled(False)
        self._last_can_export = False

        for btn, action in ((self.validate_button, "validate"), (self.preview_button, "preview"), (self.export_button, "export")):
            btn.clicked.connect(lambda _=False, v=action: self.action_requested.emit(v))

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.validate_button)
        buttons.addWidget(self.preview_button)
        buttons.addStretch(1)
        buttons.addWidget(self.export_button)

        self.log_paths = []
        self.log_status = QLabel("Báo cáo lỗi tự động được lưu sau mỗi lần kiểm tra, kể cả khi chưa xuất được.")
        self.log_status.setWordWrap(True)
        self.log_status.setTextFormat(Qt.PlainText)
        self.open_log = QPushButton("Mở báo cáo lỗi")
        self.open_log_folder = QPushButton("Thư mục báo cáo")
        self.open_log.setEnabled(False)
        self.open_log_folder.setEnabled(False)
        self.open_log.clicked.connect(lambda: self.action_requested.emit("open_log"))
        self.open_log_folder.clicked.connect(lambda: self.action_requested.emit("open_log_folder"))
        log_row = QHBoxLayout()
        log_row.addWidget(self.log_status, 1)
        log_row.addWidget(self.open_log)
        log_row.addWidget(self.open_log_folder)

        # Thanh tiến trình & thống kê
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFixedHeight(20)
        self.progress.setTextVisible(True)
        self.progress.setAlignment(Qt.AlignCenter)
        self.progress.setFormat("%p%")

        self.stats = QLabel("Chưa kiểm tra dữ liệu.")
        self.stats.setWordWrap(True)
        self.stats.setProperty("stats", True)
        self.stats.setProperty("state", "neutral")

        # Đường kẻ phân cách
        sep = QFrame()
        sep.setFrameShape(QFrame.NoFrame)
        sep.setProperty("separator", True)

        # Bảng xem trước kết quả
        self.preview_table = QTableWidget()
        self.preview_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.preview_table.verticalHeader().setDefaultSectionSize(26)

        preview_label = QLabel("Xem trước dữ liệu sau xử lý")
        preview_label.setProperty("panelTitle", True)
        preview_box = QWidget()
        pv_layout = QVBoxLayout(preview_box)
        pv_layout.setContentsMargins(0, 0, 0, 0)
        pv_layout.setSpacing(6)
        pv_layout.addWidget(preview_label)
        pv_layout.addWidget(self.preview_table)

        # Bảng lỗi / cảnh báo
        self.issues_table = QTableWidget()
        self.issues_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.issues_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.issues_table.verticalHeader().setDefaultSectionSize(26)

        issues_label = QLabel("Lỗi / Cảnh báo / Thông tin")
        issues_label.setProperty("panelTitle", True)
        issue_box = QWidget()
        iss_layout = QVBoxLayout(issue_box)
        iss_layout.setContentsMargins(0, 0, 0, 0)
        iss_layout.setSpacing(6)
        iss_layout.addWidget(issues_label)
        iss_layout.addWidget(self.issues_table)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(preview_box)
        splitter.addWidget(issue_box)
        splitter.setSizes([500, 500])

        # Bố cục chính
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addLayout(form)
        layout.addLayout(buttons)
        layout.addWidget(self.progress)
        layout.addWidget(self.stats)
        layout.addLayout(log_row)
        layout.addWidget(sep)
        layout.addWidget(splitter, 1)

    @staticmethod
    def _set_state(label: QLabel, state: str) -> None:
        label.setProperty("state", state)
        theme.repolish(label)

    def apply_theme(self, dark: bool) -> None:
        """Recolour severity rows already in the table for the new mode."""
        for row in range(self.issues_table.rowCount()):
            for col in range(self.issues_table.columnCount()):
                item = self.issues_table.item(row, col)
                if item is None:
                    continue
                bg, fg = _severity_colors(str(item.data(_SEVERITY_ROLE) or ""), dark)
                item.setBackground(bg)
                item.setForeground(fg)

    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất")
        if path:
            self.folder.setText(path)

    def set_busy(self, busy: bool, text: str = "") -> None:
        for button in (self.validate_button, self.preview_button, self.export_button):
            button.setEnabled(not busy)
        self.open_log.setEnabled(not busy and bool(self.log_paths))
        self.open_log_folder.setEnabled(not busy and bool(self.log_paths))
        self.progress.setVisible(busy)
        if busy:
            self._last_can_export = False
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            if text:
                self.stats.setText(f"⏳  {text} (0%)")
        else:
            self.progress.setRange(0, 100)
            self.export_button.setEnabled(self._last_can_export)

    def set_progress(self, value: int, text: str = "") -> None:
        value = max(0, min(100, int(value)))
        self.progress.setValue(value)
        if text:
            self.stats.setText(f"⏳  {text} ({value}%)")

    def invalidate_result(self) -> None:
        self._last_can_export = False
        self.export_button.setEnabled(False)

    def set_diagnostic_files(self, files) -> None:
        self.log_paths = list(files.paths)
        self.open_log.setEnabled(bool(self.log_paths))
        self.open_log_folder.setEnabled(bool(self.log_paths))
        if files.error:
            self.log_status.setText(files.error + (" Bản chữ đã lưu; dùng nút Mở báo cáo." if self.log_paths else ""))
            self._set_state(self.log_status, "errorText")
        elif self.log_paths:
            self.log_status.setText("Đã lưu báo cáo chi tiết. Bấm Mở báo cáo lỗi để tìm ô cần sửa và cách xử lý.")
            self._set_state(self.log_status, "okText")
        else:
            self.log_status.setText("Chưa có báo cáo của lần chạy này.")
            self._set_state(self.log_status, "")
        self.log_status.setToolTip("\n".join(str(p) for p in self.log_paths))

    def show_result(self, result, preview_limit: int = 100) -> None:
        self._last_can_export = bool(result.can_export)
        self.export_button.setEnabled(self._last_can_export)
        self.set_diagnostic_files(result.diagnostic_files)
        stats = result.stats
        error_count   = stats.get("errors", 0)
        warning_count = stats.get("warnings", 0)

        status_icon = "✅" if result.can_export else "❌"
        status_text = (
            "Sẵn sàng xuất file"
            if result.can_export
            else f"Còn {error_count} lỗi — phải sửa trước khi xuất"
        )

        parts = [
            f"Hộ: {stats.get('households', 0)}",
            f"Người: {stats.get('people', 0)}",
            f"Thửa: {stats.get('parcels', 0)}",
            f"Dòng kết quả: {stats.get('output_rows', 0)}",
            f"CCCD/CMND hợp lệ: {stats.get('valid_cccd', 0)}",
            f"Có GCN: {stats.get('with_gcn', 0)}",
            f"Chưa có GCN: {stats.get('without_gcn', 0)}",
            f"Tên tài liệu đã xử lý: {stats.get('documents_processed', 0)}",
            f"Tài liệu tùy chọn bỏ qua: {stats.get('optional_documents_skipped', 0)}",
            f"Tên tài liệu bắt buộc thiếu: {stats.get('missing_required_documents', 0)}",
            f"Dùng địa chỉ thay xứ đồng: {stats.get('location_fallbacks', 0)}",
            f"Lỗi: {error_count}",
            f"Cảnh báo: {warning_count}",
        ]
        if stats.get("summary_rows_skipped", 0):
            parts.append(f"Dòng tổng hợp đã bỏ qua: {stats['summary_rows_skipped']}")
        if stats.get("households_skipped", 0) or stats.get("people_skipped", 0):
            parts.append(f"Đã bỏ: {stats.get('households_skipped', 0)} hộ / {stats.get('people_skipped', 0)} người / {stats.get('parcels_skipped', 0)} thửa")
        self.stats.setText(f"{status_icon}  {status_text}\n{' | '.join(parts)}")
        self._set_state(self.stats, "ok" if result.can_export else "error")

        # Bảng xem trước
        rows = result.rows[:preview_limit]
        self.preview_table.setColumnCount(len(PREVIEW_COLUMNS))
        self.preview_table.setHorizontalHeaderLabels([label for _, label in PREVIEW_COLUMNS])
        self.preview_table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            for col_idx, (key, _) in enumerate(PREVIEW_COLUMNS):
                value = row.get(key, "")
                self.preview_table.setItem(row_idx, col_idx, QTableWidgetItem("" if value is None else str(value)))
        self.preview_table.resizeColumnsToContents()

        # Bảng lỗi/cảnh báo với màu theo mức độ
        self.issues_table.setColumnCount(7)
        self.issues_table.setHorizontalHeaderLabels(
            ["Mức độ", "Mã", "Dòng nguồn", "Hộ", "Người", "Thông báo", "Giá trị"]
        )
        visible_issues = result.issues[:1000]
        self.issues_table.setRowCount(len(visible_issues))
        if len(result.issues) > len(visible_issues) and not result.diagnostic_files.error:
            self.log_status.setText(self.log_status.text() + f" Bảng chỉ hiện 1.000/{len(result.issues)} mục; báo cáo lưu đủ tất cả.")
        bold = QFont()
        bold.setBold(True)
        for row_idx, issue in enumerate(visible_issues):
            sev = str(issue.severity.value)
            sev_display = _SEV_LABELS.get(sev, sev)
            values = [sev_display, issue.code, issue.source_row, issue.household,
                      issue.person, issue.message, issue.value]
            bg, fg = _severity_colors(sev)
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem("" if value is None else str(value))
                item.setData(_SEVERITY_ROLE, sev)
                item.setBackground(bg)
                item.setForeground(fg)
                if col_idx == 0:
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setFont(bold)
                self.issues_table.setItem(row_idx, col_idx, item)
        self.issues_table.resizeColumnsToContents()
