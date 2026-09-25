from __future__ import annotations

import threading
import tempfile
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QComboBox, QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QCheckBox, QHeaderView, QPlainTextEdit,
)

from launcher_ui.components import polish_window
from launcher_ui.theme import apply_shared_theme
from .core import GenerationOptions, RecordStatus, RegistrationService, SYSTEM_FIELDS
from .paths import default_template_path


# Keep Word's machine-readable tokens internal; show clear Vietnamese labels
# to cán bộ using the mapping screen.
PLACEHOLDER_LABELS = {
    "DIEN_TICH": "Diện tích",
    "HO_TEN": "Họ và tên",
    "NGAY_SINH": "Ngày sinh",
    "SO_CCCD": "Số CCCD",
    "SO_THUA": "Số thửa",
    "SO_TO": "Số tờ",
    "XA": "Xã / phường",
    "XU_DONG": "Xứ đồng",
}


class _Signals(QObject):
    finished = Signal(object)
    failed = Signal(object)
    progress = Signal(int, str)


class _Worker(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = _Signals()

    @Slot()
    def run(self):
        try:
            self.signals.finished.emit(self.function(self.signals.progress.emit))
        except Exception as exc:
            self.signals.failed.emit(exc)


class RegistrationWindow(QWidget):
    """Unified-launcher window for the Excel → Đơn đăng ký workflow."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Excel → Đơn đăng ký")
        icon_path = Path(__file__).resolve().parents[1] / "vbdlis_excel_builder" / "resources" / "app_icon.ico"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1260, 820)
        self.setMinimumSize(1060, 700)
        apply_shared_theme(self)
        polish_window(self)
        self.service = RegistrationService()
        self.pool = QThreadPool(self)
        self.worker = None
        self.cancel_event = threading.Event()
        self.mapping_combos: dict[str, QComboBox] = {}
        self.placeholder_rows: list[tuple[str, QComboBox, QLineEdit]] = []
        self._build_ui()
        self._load_default_template()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        title = QLabel("Tạo Đơn đăng ký từ Excel")
        title.setObjectName("pageTitle")
        outer.addWidget(title)
        subtitle = QLabel("Làm theo 4 bước: chọn Excel, kiểm tra cột, chọn mẫu Word và tạo file cho từng thửa đất.")
        subtitle.setObjectName("muted")
        outer.addWidget(subtitle)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self._build_data_tab()
        self._build_mapping_tab()
        self._build_template_tab()
        self._build_output_tab()
        self.status = QLabel("Chưa chọn file Excel.")
        self.status.setObjectName("muted")
        outer.addWidget(self.status)
        polish_window(self)

    def _build_data_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        info = QLabel("Chọn file Excel có danh sách thửa đất. Phần mềm sẽ tự tìm dòng tiêu đề và đọc trang dữ liệu đầu tiên."); info.setObjectName("info"); info.setWordWrap(True); layout.addWidget(info)
        form = QFormLayout(); form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.source = QLineEdit(); self.source.setReadOnly(True)
        choose = QPushButton("Chọn file Excel…"); choose.clicked.connect(self._choose_source)
        row = QHBoxLayout(); row.addWidget(self.source, 1); row.addWidget(choose)
        form.addRow("File Excel dữ liệu", row)
        self.sheet = QComboBox(); self.sheet.currentTextChanged.connect(self._sheet_changed)
        form.addRow("Trang dữ liệu", self.sheet)
        self.header_start = QSpinBox(); self.header_start.setRange(1, 100000); self.header_start.setValue(1)
        self.header_count = QSpinBox(); self.header_count.setRange(1, 20); self.header_count.setValue(1)
        self.data_start = QSpinBox(); self.data_start.setRange(1, 100000); self.data_start.setValue(2)
        header_row = QHBoxLayout(); header_row.addWidget(self.header_start); header_row.addWidget(QLabel("Số dòng tiêu đề")); header_row.addWidget(self.header_count); header_row.addWidget(QLabel("Dữ liệu bắt đầu từ dòng")); header_row.addWidget(self.data_start); header_row.addStretch(1)
        form.addRow("Dòng tiêu đề", header_row)
        layout.addLayout(form)
        buttons = QHBoxLayout(); self.detect_button = QPushButton("Tự tìm dòng tiêu đề"); self.detect_button.setToolTip("Dùng khi bảng có tiêu đề nhiều dòng hoặc có dòng giới thiệu ở phía trên."); self.detect_button.clicked.connect(self._detect_header); buttons.addWidget(self.detect_button); buttons.addStretch(1); layout.addLayout(buttons)
        self.header_preview = QTableWidget(); self.header_preview.setColumnCount(4); self.header_preview.setHorizontalHeaderLabels(["Cột", "Tên cột trong Excel", "Tên dùng để nhận diện", "Nội dung mẫu"]); self.header_preview.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch); self.header_preview.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch); self.header_preview.setEditTriggers(QTableWidget.NoEditTriggers); layout.addWidget(self.header_preview, 1)
        self.tabs.addTab(page, "1. Chọn file Excel")

    def _build_mapping_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        info = QLabel("Phần mềm đã tự chọn cột phù hợp. Bạn chỉ cần kiểm tra các dòng có dấu * rồi bấm xác nhận."); info.setObjectName("info"); info.setWordWrap(True); layout.addWidget(info)
        self.mapping_table = QTableWidget(); self.mapping_table.setColumnCount(4); self.mapping_table.setHorizontalHeaderLabels(["Nội dung cần lấy", "Cột Excel", "Độ khớp", "Giải thích"]); self.mapping_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents); self.mapping_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch); self.mapping_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch); layout.addWidget(self.mapping_table, 1)
        row = QHBoxLayout(); self.auto_map = QPushButton("Dùng lại gợi ý tự động"); self.auto_map.setToolTip("Khôi phục các cột mà phần mềm nhận diện được."); self.auto_map.clicked.connect(self._apply_suggestions); row.addWidget(self.auto_map); self.confirm_map = QPushButton("Xác nhận các cột"); self.confirm_map.setProperty("role", "primary"); self.confirm_map.clicked.connect(self._confirm_mapping); row.addWidget(self.confirm_map); row.addStretch(1); layout.addLayout(row)
        self.tabs.addTab(page, "2. Kiểm tra cột")

    def _build_template_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        info = QLabel("Mẫu số 21 đã được nạp sẵn. Các mục có thể lấy từ Excel đã được chọn tự động; chỉ điền tay những mục còn trống."); info.setObjectName("info"); info.setWordWrap(True); layout.addWidget(info)
        form = QFormLayout(); self.template = QLineEdit(); self.template.setReadOnly(True); choose = QPushButton("Đổi mẫu Word…"); choose.clicked.connect(self._choose_template); row = QHBoxLayout(); row.addWidget(self.template, 1); row.addWidget(choose); form.addRow("Mẫu Word sử dụng", row); layout.addLayout(form)
        self.placeholder_table = QTableWidget(); self.placeholder_table.setColumnCount(3); self.placeholder_table.setHorizontalHeaderLabels(["Mục cần điền", "Lấy dữ liệu từ", "Nếu không lấy từ Excel, điền tại đây"]); self.placeholder_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents); self.placeholder_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch); self.placeholder_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch); self.placeholder_table.verticalHeader().setDefaultSectionSize(52); self.placeholder_table.verticalHeader().setMinimumSectionSize(52); self.placeholder_table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed); self.placeholder_table.setStyleSheet("QTableWidget QComboBox, QTableWidget QLineEdit { padding: 5px 8px; min-height: 20px; } QTableWidget QComboBox { padding-right: 30px; }"); layout.addWidget(self.placeholder_table, 1)
        self.static_value_hint = QLabel("Lưu ý: giá trị nhập tay là giá trị dùng chung cho tất cả các file Word được tạo.")
        self.static_value_hint.setObjectName("info")
        self.static_value_hint.setWordWrap(True)
        layout.addWidget(self.static_value_hint)
        self.tabs.addTab(page, "3. Chọn mẫu Word")

    def _build_output_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        info = QLabel("Kiểm tra bảng dữ liệu, xem thử một file Word rồi mới tạo toàn bộ hồ sơ."); info.setObjectName("info"); info.setWordWrap(True); layout.addWidget(info)
        form = QFormLayout(); self.output = QLineEdit(); choose = QPushButton("Chọn nơi lưu…"); choose.clicked.connect(self._choose_output); row = QHBoxLayout(); row.addWidget(self.output, 1); row.addWidget(choose); form.addRow("Nơi lưu file Word", row)
        self.filename = QLineEdit("{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}"); self.filename.setToolTip("Tên file sẽ tự thay bằng số thứ tự, họ tên, số tờ và số thửa."); form.addRow("Cách đặt tên file", self.filename)
        self.separate = QCheckBox("Tạo từng file cho từng thửa (khuyên dùng)"); self.separate.setChecked(True); self.merged = QCheckBox("Tạo thêm một file gộp toàn bộ"); self.merged_filename = QLineEdit("don_dang_ky_gop.docx"); options = QHBoxLayout(); options.addWidget(self.separate); options.addWidget(self.merged); options.addWidget(QLabel("Tên file gộp")); options.addWidget(self.merged_filename); form.addRow("Cách tạo file", options); layout.addLayout(form)
        actions = QHBoxLayout(); self.validate = QPushButton("Kiểm tra dữ liệu"); self.validate.clicked.connect(self._parse); actions.addWidget(self.validate); self.preview_word = QPushButton("Xem trước 1 file Word"); self.preview_word.setToolTip("Tạo tạm hồ sơ đầu tiên để mở xem, chưa tạo toàn bộ hồ sơ."); self.preview_word.clicked.connect(self._preview_one); actions.addWidget(self.preview_word); self.generate = QPushButton("Tạo toàn bộ file Word"); self.generate.setProperty("role", "primary"); self.generate.clicked.connect(self._generate); actions.addWidget(self.generate); self.cancel = QPushButton("Dừng"); self.cancel.setEnabled(False); self.cancel.clicked.connect(self._cancel); actions.addWidget(self.cancel); actions.addStretch(1); layout.addLayout(actions)
        self.progress = QLabel(""); self.progress.setObjectName("muted"); layout.addWidget(self.progress)
        self.stats = QLabel("Chưa phân tích dữ liệu."); self.stats.setWordWrap(True); layout.addWidget(self.stats)
        self.preview = QTableWidget(); self.preview.setColumnCount(11); self.preview.setHorizontalHeaderLabels(["Dòng Excel", "STT", "Họ tên", "Ngày sinh", "Số CCCD", "Số tờ", "Số thửa", "Diện tích", "Xứ đồng", "Kết quả", "Ghi chú"]); self.preview.horizontalHeader().setSectionResizeMode(10, QHeaderView.Stretch); layout.addWidget(self.preview, 1)
        self.tabs.addTab(page, "4. Xem trước và tạo file")

    def _choose_source(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file Excel dữ liệu", "", "Excel (*.xlsx *.xlsm)")
        if not path: return
        try:
            sheets, selected = self.service.load_workbook(path)
            self.source.setText(path); self.sheet.blockSignals(True); self.sheet.clear(); self.sheet.addItems(sheets); self.sheet.setCurrentText(selected); self.sheet.blockSignals(False); self._render_header(); self.status.setText(f"Đã đọc {len(sheets)} trang dữ liệu. Hãy sang bước 2 để kiểm tra cột."); self.tabs.setCurrentIndex(1)
        except Exception as exc: self._error(exc)

    def _sheet_changed(self, sheet_name: str):
        if not sheet_name or self.service.session.source_path is None: return
        try:
            self.service.change_sheet(sheet_name); self._render_header(); self._clear_preview(); self.status.setText("Đã đổi trang dữ liệu và làm lại phần nhận diện cột.")
        except Exception as exc: self._error(exc)

    def _detect_header(self):
        try:
            snapshot = self.service.session.snapshot
            if snapshot is None: raise ValueError("Hãy chọn Excel trước.")
            result = self.service.header_detector.detect(snapshot); self.header_start.setValue(result.start_row); self.header_count.setValue(result.row_count); self.data_start.setValue(result.data_start_row); self._resolve_header()
        except Exception as exc: self._error(exc)

    def _resolve_header(self):
        self.service.resolve_header(self.header_start.value(), self.header_count.value(), self.data_start.value()); self._render_header(); self._populate_mapping()

    def _render_header(self):
        snapshot = self.service.session.snapshot
        if snapshot is None: return
        try:
            self.service.resolve_header(self.header_start.value(), self.header_count.value(), self.data_start.value())
        except Exception: return
        descriptors = self.service.session.descriptors; self.header_preview.setRowCount(len(descriptors))
        for i, descriptor in enumerate(descriptors):
            values = [descriptor.column_letter, descriptor.display_name, descriptor.canonical_name, " | ".join(descriptor.raw_header_cells)]
            for j, value in enumerate(values): self.header_preview.setItem(i, j, QTableWidgetItem(str(value)))
        self._populate_mapping()

    def _populate_mapping(self):
        descriptors = self.service.session.descriptors
        if not descriptors: return
        self.mapping_combos.clear(); self.mapping_table.setRowCount(len(SYSTEM_FIELDS))
        suggestions = self.service.suggestions()
        for row, (field_id, label, required) in enumerate(SYSTEM_FIELDS):
            self.mapping_table.setItem(row, 0, QTableWidgetItem(label + (" *" if required else "")))
            combo = QComboBox(); combo.addItem("Không dùng", None)
            candidates = self.service.candidates(field_id)
            for candidate in candidates:
                combo.addItem(f"{candidate.column_letter} - {next((d.display_name.split(' - ',1)[1] for d in descriptors if d.column_index == candidate.column_index), '')} ({candidate.score:.0f}%)", candidate.column_index)
            suggestion = suggestions.get(field_id)
            if suggestion:
                combo.setCurrentIndex(next((i for i in range(combo.count()) if combo.itemData(i) == suggestion.column_index), 0))
                confidence = f"{suggestion.confidence.value} {suggestion.score:.0f}%"
                reasons = "; ".join(suggestion.reasons)
            else:
                confidence, reasons = "Cần xác nhận", "Không có gợi ý đủ tin cậy"
            self.mapping_table.setCellWidget(row, 1, combo); self.mapping_table.setItem(row, 2, QTableWidgetItem(confidence)); self.mapping_table.setItem(row, 3, QTableWidgetItem(reasons)); self.mapping_combos[field_id] = combo

    def _apply_suggestions(self):
        self._populate_mapping(); self.status.setText("Đã nạp lại gợi ý tự động. Hãy kiểm tra các dòng có dấu * rồi xác nhận.")

    def _confirm_mapping(self):
        columns = {field_id: combo.currentData() for field_id, combo in self.mapping_combos.items()}
        try:
            mapping = self.service.confirm_mapping(columns)
            missing = mapping.required_missing()
            if missing: raise ValueError("Chưa ánh xạ đủ trường bắt buộc: " + ", ".join(missing))
            self.status.setText("Đã xác nhận các cột. Hãy sang bước 3 để kiểm tra mẫu Word."); self.tabs.setCurrentIndex(2)
        except Exception as exc: self._error(exc)

    def _choose_template(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn mẫu Word", "", "Word (*.docx)")
        if not path: return
        try:
            self._load_template(path)
            self.status.setText(f"Đã đọc mẫu Word và tìm thấy {len(self.placeholder_rows)} mục cần điền.")
        except Exception as exc: self._error(exc)

    def _load_default_template(self):
        """Populate the template step with the shipped mẫu số 21 on startup."""

        path = default_template_path()
        try:
            inspection = self._load_template(path)
            self.status.setText(f"Đã nạp sẵn mẫu Word {path.name} ({len(inspection.placeholders)} placeholder). Hãy chọn file Excel.")
        except Exception as exc:
            self.status.setText(f"Không thể nạp mẫu Word mặc định: {exc}")

    def _load_template(self, path: str | Path):
        inspection = self.service.inspect_template(path)
        self.template.setText(str(Path(path).resolve()))
        self._populate_placeholders(inspection)
        return inspection

    @staticmethod
    def _table_editor_cell(editor: QWidget) -> QWidget:
        """Give table editors breathing room so adjacent rows do not touch."""

        cell = QWidget()
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.addWidget(editor)
        return cell

    def _populate_placeholders(self, inspection):
        self.placeholder_rows = []; self.placeholder_table.setRowCount(len(inspection.placeholders)); fields = [("Không dùng", None)] + [(label, field_id) for field_id, label, _ in SYSTEM_FIELDS]
        for row, token in enumerate(inspection.placeholders):
            label = PLACEHOLDER_LABELS.get(token, token.replace("_", " ").title())
            item = QTableWidgetItem(label)
            item.setToolTip(f"Tên trong mẫu Word: {{{{{token}}}}}")
            self.placeholder_table.setItem(row, 0, item); combo = QComboBox();
            is_shared_value = token == "XA"
            if is_shared_value:
                combo.addItem("Nhập tay (dùng chung)", None)
                combo.setToolTip("Xã / phường không lấy từ Excel; nhập một lần và dùng cho tất cả file.")
                combo.setAccessibleName("Xã / phường: nhập tay dùng chung")
                combo.setEnabled(False)
            else:
                for label, field_id in fields: combo.addItem(label, field_id)
            suggested_field = next((field for field, placeholder in inspection.required_suggestions.items() if placeholder == token), None)
            if suggested_field: combo.setCurrentIndex(next((i for i in range(combo.count()) if combo.itemData(i) == suggested_field), 0))
            edit = QLineEdit(); edit.setPlaceholderText("Nhập xã / phường (dùng chung cho mọi file)" if is_shared_value else "Nhập giá trị tĩnh nếu cần")
            if is_shared_value:
                edit.setToolTip("Giá trị này sẽ được điền giống nhau vào trường Xã / phường của mọi file Word.")
            self.placeholder_table.setCellWidget(row, 1, self._table_editor_cell(combo)); self.placeholder_table.setCellWidget(row, 2, self._table_editor_cell(edit)); self.placeholder_rows.append((token, combo, edit))

    def _placeholder_values(self):
        mapping = {}; custom = {}
        for token, combo, edit in self.placeholder_rows:
            field_id = combo.currentData(); value = edit.text().strip()
            if field_id: mapping[field_id] = token
            elif value: custom[token] = value
        return mapping, custom

    def _validated_generation_values(self):
        if not self.template.text().strip():
            raise ValueError("Chưa có mẫu Word. Hãy chọn mẫu ở bước 3.")
        if not self.service.session.records:
            self._parse()
        mapping, custom = self._placeholder_values()
        template = self.service.session.template
        if template and set(mapping.values()) | set(custom) != set(template.placeholders):
            missing = sorted(set(template.placeholders) - (set(mapping.values()) | set(custom)))
            if missing:
                labels = [PLACEHOLDER_LABELS.get(item, item.replace("_", " ").title()) for item in missing]
                raise ValueError("Mẫu Word còn mục chưa được điền: " + ", ".join(labels))
        valid = [record for record in self.service.session.records if record.status in {RecordStatus.VALID, RecordStatus.WARNING}]
        if not valid:
            raise ValueError("Chưa có dòng dữ liệu hợp lệ để xem trước.")
        return mapping, custom, valid

    def _preview_one(self):
        try:
            mapping, custom, valid = self._validated_generation_values()
            payload = self.service.render_preview(self.template.text().strip(), valid[0], mapping, custom)
            preview_dir = Path(tempfile.gettempdir()) / "HPNET-VBDLIS" / "registration-preview"
            preview_dir.mkdir(parents=True, exist_ok=True)
            preview_path = preview_dir / f"xem_truoc_don_dang_ky_{uuid.uuid4().hex[:8]}.docx"
            preview_path.write_bytes(payload)
            self.progress.setText(f"Đã tạo file xem trước: {preview_path}")
            self.status.setText("Đã mở hồ sơ đầu tiên để kiểm tra. Nếu đúng, bấm Tạo toàn bộ file Word.")
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(preview_path))):
                QMessageBox.information(self, "File xem trước", f"Đã tạo file xem trước tại:\n{preview_path}")
        except Exception as exc: self._error(exc)

    def _parse(self):
        try:
            if not self.service.session.mapping.confirmed: raise ValueError("Hãy quay lại bước 2 và xác nhận các cột trước.")
            records, stats = self.service.parse(self.data_start.value()); self._show_records(records, stats); self.tabs.setCurrentIndex(3)
        except Exception as exc: self._error(exc)

    def _show_records(self, records, stats):
        self.preview.setRowCount(len(records));
        for row, record in enumerate(records):
            values = [record.source_row, record.household_id, record.full_name, record.birth_date, record.identity_number, record.map_sheet_number, record.parcel_number, record.area, record.field_name, record.status.value, record.message]
            for col, value in enumerate(values): self.preview.setItem(row, col, QTableWidgetItem(str(value)))
        self.stats.setText(f"Đã kiểm tra {stats['analyzed']} dòng · Đạt: {stats['valid']} · Cần xem lại: {stats['warnings']} · Lỗi: {stats['errors']} · Bỏ qua: {stats['skipped']}")

    def _generate(self):
        try:
            if not self.output.text().strip(): raise ValueError("Hãy chọn nơi lưu file Word.")
            mapping, custom, _ = self._validated_generation_values()
            options = GenerationOptions(self.output.text().strip(), self.filename.text().strip(), self.separate.isChecked(), self.merged.isChecked(), self.merged_filename.text().strip() or "don_dang_ky_gop.docx")
            self.cancel_event.clear(); self._set_busy(True)
            self._start(lambda progress: self.service.export(options, self.template.text().strip(), mapping, custom, lambda done, total, rec: progress(int(done * 100 / max(1, total)), f"Đang tạo {done}/{total}"), self.cancel_event.is_set), self._export_done)
        except Exception as exc: self._error(exc)

    def _start(self, function, callback):
        worker = _Worker(function); self.worker = worker; worker.signals.progress.connect(lambda value, text: self.progress.setText(f"{text} ({value}%)")); worker.signals.finished.connect(lambda value: self._worker_done(value, callback)); worker.signals.failed.connect(self._worker_failed); self.pool.start(worker)

    def _worker_done(self, value, callback): self.worker = None; self._set_busy(False); callback(value)
    def _worker_failed(self, error): self.worker = None; self._set_busy(False); self._error(error)
    def _set_busy(self, busy):
        for button in (self.validate, self.preview_word, self.generate, self.detect_button, self.confirm_map, self.auto_map): button.setEnabled(not busy)
        self.cancel.setEnabled(busy)
    def _cancel(self): self.cancel_event.set(); self.progress.setText("Đã yêu cầu hủy, chờ bước hiện tại kết thúc…")
    def _export_done(self, result):
        paths, merged, report = result; self.progress.setText(f"Hoàn tất: {len(paths)} file riêng" + (" và file gộp" if merged else "")); self.status.setText(f"Báo cáo: {report}"); QMessageBox.information(self, "Hoàn tất", f"Đã tạo {len(paths)} đơn.\nBáo cáo: {report}"); QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(report).parent)))
    def _clear_preview(self): self.preview.setRowCount(0); self.stats.setText("Chưa phân tích dữ liệu.")
    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất")
        if path: self.output.setText(path)
    def _error(self, error): QMessageBox.warning(self, "Cần kiểm tra", str(error))
    def closeEvent(self, event):
        if self.worker is not None: self._cancel(); event.ignore(); return
        event.accept()
