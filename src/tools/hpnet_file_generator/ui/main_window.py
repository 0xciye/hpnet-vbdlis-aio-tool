import os
import json
import csv
from datetime import datetime
from pathlib import Path
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QLineEdit, QPushButton, QCheckBox, QComboBox, QTableWidget, 
    QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox, QProgressBar,
    QTabWidget, QFormLayout, QGroupBox, QSplitter, QApplication
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon

from tools.hpnet_file_generator.models.data_models import ProfileConfig, ActionStatus
from tools.hpnet_file_generator.core.excel_reader import ExcelReader
from tools.hpnet_file_generator.core.source_scanner import SourceScanner
from tools.hpnet_file_generator.core.person_matcher import PersonMatcher
from tools.hpnet_file_generator.core.action_planner import ActionPlanner
from tools.hpnet_file_generator.core.file_generator import FileGenerator
from tools.runtime_paths import tool_settings_path
from launcher_ui.theme import palette, style_for_mode, system_dark_mode
from launcher_ui.components import polish_window
from tools.help_tips import install_help_tips
from tools.help_texts import TOOL_HELP

CONFIG_FILE = "settings.json"

class Worker(QThread):
    progress = Signal(int, int)
    finished = Signal()
    error = Signal(str)

    def __init__(self, actions, generator):
        super().__init__()
        self.actions = actions
        self.generator = generator
        self.is_running = True

    def run(self):
        total = len(self.actions)
        for i, action in enumerate(self.actions):
            if not self.is_running:
                break
            self.generator.execute_action(action)
            self.progress.emit(i + 1, total)
        self.finished.emit()

    def stop(self):
        self.is_running = False

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VBDLIS - Đặt tên hồ sơ tự động")
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parents[1] / "assets" / "app_icon.ico")))
        self.resize(1000, 700)
        app = QApplication.instance(); mode = app.property("darkMode") if app else None
        dark = bool(mode) if mode is not None else system_dark_mode()
        self.setStyleSheet(style_for_mode(dark))
        self.setPalette(palette(dark))
        
        self.config = ProfileConfig()
        self.excel_records = []
        self.source_files = []
        self.action_plan = []
        self.worker = None
        self.last_report_path = None
        self.settings_file = tool_settings_path("Auto Rename", CONFIG_FILE, Path(__file__).resolve().parents[1], {"excel", "source", "output"})
        
        self.setup_ui()
        self.load_settings()
        polish_window(self)
        self.help_tips = install_help_tips(self, TOOL_HELP["rename"])

    def setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)
        
        self.setup_tab_excel()
        self.setup_tab_source()
        self.setup_tab_match()
        self.setup_tab_output()
        self.setup_tab_generate()
        
    def setup_tab_excel(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # File selector
        h1 = QHBoxLayout()
        h1.addWidget(QLabel("File Excel"))
        self.txt_excel = QLineEdit()
        self.txt_excel.setReadOnly(True)
        h1.addWidget(self.txt_excel)
        btn_browse = QPushButton("Chọn...")
        btn_browse.clicked.connect(self.browse_excel)
        h1.addWidget(btn_browse)
        layout.addLayout(h1)
        
        # Sheet & Header
        form = QFormLayout()
        self.cmb_sheet = QComboBox()
        self.spin_header = QLineEdit("1")
        form.addRow("Trang tính", self.cmb_sheet)
        form.addRow("Dòng tiêu đề", self.spin_header)
        layout.addLayout(form)
        
        btn_load = QPushButton("Đọc dữ liệu Excel")
        btn_load.clicked.connect(self.load_excel_headers)
        layout.addWidget(btn_load)
        
        self.lbl_excel_status = QLabel("Chưa tải file.")
        layout.addWidget(self.lbl_excel_status)
        layout.addStretch()
        
        self.tabs.addTab(tab, "1. Dữ liệu Excel")
        
    def setup_tab_source(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        h1 = QHBoxLayout()
        h1.addWidget(QLabel("Thư mục file nguồn"))
        self.txt_source_dir = QLineEdit()
        self.txt_source_dir.setReadOnly(True)
        h1.addWidget(self.txt_source_dir)
        btn_browse = QPushButton("Chọn...")
        btn_browse.clicked.connect(self.browse_source)
        h1.addWidget(btn_browse)
        layout.addLayout(h1)
        
        name_hint = QLabel("Chỉ lấy họ tên để đối chiếu (VD: 1.Nguyễn Thị Hảo_0001.pdf → Nguyễn Thị Hảo)")
        name_hint.setObjectName("muted")
        layout.addWidget(name_hint)
        
        btn_scan = QPushButton("Quét thư mục")
        btn_scan.clicked.connect(self.scan_source)
        layout.addWidget(btn_scan)
        
        self.tbl_source = QTableWidget(0, 3)
        self.tbl_source.setHorizontalHeaderLabels(["Tên file gốc", "Tên nhận diện", "Trạng thái"])
        self.tbl_source.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.tbl_source)
        
        self.tabs.addTab(tab, "2. File nguồn")
        
    def setup_tab_match(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        form = QFormLayout()
        self.cmb_map_name = QComboBox()
        self.cmb_map_sheet = QComboBox()
        self.cmb_map_parcel = QComboBox()
        self.cmb_map_stt = QComboBox()
        
        form.addRow("Cột Họ tên *", self.cmb_map_name)
        form.addRow("Cột Số tờ *", self.cmb_map_sheet)
        form.addRow("Cột Số thửa *", self.cmb_map_parcel)
        form.addRow("Cột STT / khóa phụ", self.cmb_map_stt)
        layout.addLayout(form)
        
        btn_match = QPushButton("Đối chiếu file với Excel")
        btn_match.clicked.connect(self.run_match)
        layout.addWidget(btn_match)
        
        self.tbl_match = QTableWidget(0, 7)
        self.tbl_match.setHorizontalHeaderLabels([
            "File nguồn", "Tên nhận diện", "Người trong Excel", "STT Excel",
            "Số thửa", "Trạng thái", "Chi tiết kiểm tra"
        ])
        self.tbl_match.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.tbl_match)
        
        self.tabs.addTab(tab, "3. Đối chiếu")
        
    def setup_tab_output(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        form = QFormLayout()
        self.txt_ma_dvhc = QLineEdit(self.config.ma_dvhc)
        self.txt_prefix = QLineEdit(self.config.prefix)
        self.txt_template = QLineEdit(self.config.template)
        
        form.addRow("Mã ĐVHC", self.txt_ma_dvhc)
        form.addRow("Tiền tố", self.txt_prefix)
        form.addRow("Mẫu tên file", self.txt_template)
        form.addRow("Hậu tố hồ sơ", QLabel("DDK (cố định)"))
        
        h1 = QHBoxLayout()
        self.txt_out_dir = QLineEdit()
        self.txt_out_dir.setReadOnly(True)
        h1.addWidget(self.txt_out_dir)
        btn_browse = QPushButton("Chọn...")
        btn_browse.clicked.connect(self.browse_out)
        h1.addWidget(btn_browse)
        form.addRow("Thư mục lưu", h1)
        
        layout.addLayout(form)
        
        lbl_hint = QLabel("Biến dùng được: {PREFIX}, {MA_DVHC}, {SO_TO}, {SO_THUA}, {HAU_TO}, {HO_TEN}, {STT}, {SOURCE_NAME}")
        lbl_hint.setObjectName("muted")
        layout.addWidget(lbl_hint)
        layout.addStretch()
        
        self.tabs.addTab(tab, "4. Tên file và nơi lưu")
        
    def setup_tab_generate(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        btn_plan = QPushButton("1. Xem trước")
        btn_plan.clicked.connect(self.build_action_plan)
        layout.addWidget(btn_plan)
        
        self.tbl_plan = QTableWidget(0, 7)
        self.tbl_plan.setHorizontalHeaderLabels([
            "Nguồn", "Người", "Tờ", "Thửa", "Output", "Trạng thái", "Chi tiết"
        ])
        self.tbl_plan.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.tbl_plan)
        
        self.lbl_stats = QLabel("Chưa có kết quả xem trước.")
        layout.addWidget(self.lbl_stats)
        
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.btn_report = QPushButton("Xuất báo cáo kiểm tra CSV")
        self.btn_report.setEnabled(False)
        self.btn_report.clicked.connect(self.export_report)
        layout.addWidget(self.btn_report)
        
        btn_run = QPushButton("2. Tạo file")
        btn_run.clicked.connect(self.run_generation)
        layout.addWidget(btn_run)
        
        self.tabs.addTab(tab, "5. Kiểm tra và tạo")
        
    def browse_excel(self):
        file, _ = QFileDialog.getOpenFileName(self, "Chọn file Excel", "", "Excel Files (*.xlsx *.xls)")
        if file:
            self.txt_excel.setText(file)
            reader = ExcelReader(file)
            reader.load()
            self.cmb_sheet.clear()
            self.cmb_sheet.addItems(reader.sheet_names)
            
    def load_excel_headers(self):
        file = self.txt_excel.text()
        sheet = self.cmb_sheet.currentText()
        if not file or not sheet:
            return
            
        try:
            row = int(self.spin_header.text())
            reader = ExcelReader(file)
            headers = reader.get_headers(sheet, row)
            depth = reader.header_depth(sheet, row)
            visible_headers = [header for header in headers if header]
            
            for cmb in [self.cmb_map_name, self.cmb_map_sheet, self.cmb_map_parcel, self.cmb_map_stt]:
                cmb.clear()
                cmb.addItem("")
                cmb.addItems(visible_headers)

            self._select_header(self.cmb_map_name, visible_headers, ("tên hộ", "họ và tên", "họ tên"))
            self._select_header(
                self.cmb_map_sheet, visible_headers,
                ("tờ bản đồ", "tờ bđ", "số tờ"), excluded_names=("số thửa",)
            )
            self._select_header(self.cmb_map_parcel, visible_headers, ("số thửa",))
            self._select_header(self.cmb_map_stt, visible_headers, ("stt", "số thứ tự"))
                
            self.lbl_excel_status.setText(
                f"Đã nhận diện {len(visible_headers)} cột từ {depth} dòng tiêu đề. "
                "Hãy kiểm tra các cột phần mềm đã chọn sẵn."
            )
            self.tabs.setCurrentIndex(1)
        except Exception as e:
            QMessageBox.warning(self, "Không đọc được cấu trúc Excel", self.friendly_error(e, "đọc cấu trúc Excel"))

    @staticmethod
    def _select_header(combo, headers, preferred_names, excluded_names=()):
        for preferred in preferred_names:
            for index, header in enumerate(headers, start=1):
                folded = header.casefold()
                if (preferred.casefold() in folded
                        and not any(excluded.casefold() in folded for excluded in excluded_names)):
                    combo.setCurrentIndex(index)
                    return
            
    def browse_source(self):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục Nguồn")
        if folder:
            self.txt_source_dir.setText(folder)
            
    def scan_source(self):
        folder = self.txt_source_dir.text()
        if not folder or not Path(folder).is_dir():
            QMessageBox.warning(self, "Chưa chọn đúng thư mục", "Hãy chọn thư mục đang chứa các file PDF/Word nguồn rồi thử lại.")
            return
            
        scanner = SourceScanner(folder, self.config.extensions)
        self.source_files = scanner.scan()
        
        self.tbl_source.setRowCount(0)
        for i, sf in enumerate(self.source_files):
            self.tbl_source.insertRow(i)
            self.tbl_source.setItem(i, 0, QTableWidgetItem(sf.filename))
            self.tbl_source.setItem(i, 1, QTableWidgetItem(sf.normalized_name))
            self.tbl_source.setItem(i, 2, QTableWidgetItem("Đã quét"))
            
        self.tabs.setCurrentIndex(2)

    def run_match(self):
        # 1. Read Excel records
        file = self.txt_excel.text()
        sheet = self.cmb_sheet.currentText()
        if not file or not self.cmb_map_name.currentText():
            QMessageBox.warning(self, "Lỗi", "Vui lòng chọn file Excel và map cột Họ tên.")
            return
            
        mapping = {
            'ho_ten': self.cmb_map_name.currentText(),
            'so_to': self.cmb_map_sheet.currentText(),
            'so_thua': self.cmb_map_parcel.currentText(),
        }
        if self.cmb_map_stt.currentText():
            mapping['secondary_key'] = self.cmb_map_stt.currentText()
            
        reader = ExcelReader(file)
        try:
            self.excel_records = reader.read_data(sheet, int(self.spin_header.text()), mapping)
        except Exception as e:
            QMessageBox.warning(self, "Không đọc được dữ liệu Excel", self.friendly_error(e, "đọc dữ liệu Excel"))
            return
            
        # 2. Match
        matcher = PersonMatcher(self.excel_records, self.source_files)
        matcher.match()
        
        self.tbl_match.setRowCount(0)
        for i, sf in enumerate(self.source_files):
            self.tbl_match.insertRow(i)
            self.tbl_match.setItem(i, 0, QTableWidgetItem(sf.filename))
            self.tbl_match.setItem(i, 1, QTableWidgetItem(sf.normalized_name))
            if sf.is_ambiguous:
                excel_name = ""
                excel_stt = ""
                parcel_count = "0"
                status = "AMBIGUOUS"
                detail = sf.match_issue or "Tên trùng, cần khóa phụ để phân biệt"
            elif sf.matched_person:
                excel_name = sf.matched_person.ho_ten
                excel_stt = sf.matched_person.secondary_key or ""
                parcel_count = str(len(sf.matched_person.parcels))
                status = "MATCHED" if sf.matched_person.parcels else "MATCHED_NO_PARCEL"
                detail = (f"Đã match; có {parcel_count} thửa hợp lệ."
                          if sf.matched_person.parcels
                          else "Đã match tên nhưng không có cặp Số tờ/Số thửa hợp lệ.")
            else:
                excel_name = ""
                excel_stt = ""
                parcel_count = "0"
                status = "NO_MATCH"
                detail = sf.match_issue or "Không tìm thấy tên trong Excel."
            values = [excel_name, excel_stt, parcel_count, status, detail]
            for column, value in enumerate(values, start=2):
                self.tbl_match.setItem(i, column, QTableWidgetItem(value))
                
        self.tabs.setCurrentIndex(3)
        
    def browse_out(self):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục Output")
        if folder:
            self.txt_out_dir.setText(folder)
            
    def build_action_plan(self):
        if not self.txt_out_dir.text():
            QMessageBox.warning(self, "Lỗi", "Vui lòng chọn thư mục Output.")
            return
            
        # Update config
        self.config.ma_dvhc = self.txt_ma_dvhc.text()
        self.config.prefix = self.txt_prefix.text()
        self.config.template = self.txt_template.text()
        
        self.config.suffixes = ["DDK"]
        
        planner = ActionPlanner(self.source_files, self.txt_out_dir.text(), self.config)
        self.action_plan = planner.build_plan()
        self.btn_report.setEnabled(True)
        
        self.tbl_plan.setRowCount(0)
        for i, a in enumerate(self.action_plan):
            self.tbl_plan.insertRow(i)
            self.tbl_plan.setItem(i, 0, QTableWidgetItem(a.source_file.filename))
            self.tbl_plan.setItem(i, 1, QTableWidgetItem(a.source_file.matched_person.ho_ten if a.source_file.matched_person else ""))
            self.tbl_plan.setItem(i, 2, QTableWidgetItem(a.parcel.so_to if a.parcel else ""))
            self.tbl_plan.setItem(i, 3, QTableWidgetItem(a.parcel.so_thua if a.parcel else ""))
            self.tbl_plan.setItem(i, 4, QTableWidgetItem(a.target_filename))
            
            status_text = a.status.value
            if a.status == ActionStatus.CONFLICT:
                status_text += f" ({a.conflict_path.name})"
            item = QTableWidgetItem(status_text)
            if a.status == ActionStatus.CONFLICT: item.setBackground(QColor(255, 200, 0))
            if a.status == ActionStatus.WARNING: item.setBackground(QColor(255, 150, 150))
            self.tbl_plan.setItem(i, 5, item)
            self.tbl_plan.setItem(i, 6, QTableWidgetItem(a.reason or "Sẵn sàng xử lý."))
            
        # Stats
        ready = sum(1 for a in self.action_plan if a.status == ActionStatus.READY)
        conflicts = sum(1 for a in self.action_plan if a.status == ActionStatus.CONFLICT)
        matched = sum(bool(sf.matched_person) for sf in self.source_files)
        no_match = sum(not sf.matched_person and not sf.is_ambiguous for sf in self.source_files)
        ambiguous = sum(sf.is_ambiguous for sf in self.source_files)
        matched_no_parcel = sum(bool(sf.matched_person) and not sf.matched_person.parcels for sf in self.source_files)
        excel_parcels = sum(len(record.parcels) for record in self.excel_records)
        self.lbl_stats.setText(
            f"Excel: {len(self.excel_records)} hộ / {excel_parcels} thửa | "
            f"Nguồn: {len(self.source_files)} | Match: {matched} | Không match: {no_match} | "
            f"Mơ hồ: {ambiguous} | Match không có thửa: {matched_no_parcel} | "
            f"Sẽ tạo: {ready} | Conflict: {conflicts}"
        )

    def run_generation(self):
        valid_actions = [a for a in self.action_plan if a.status in (ActionStatus.READY, ActionStatus.CONFLICT)]
        if not valid_actions:
            QMessageBox.warning(self, "Lỗi", "Không có file nào để tạo.")
            return
            
        generator = FileGenerator()
        self.progress.setVisible(True)
        self.progress.setMaximum(len(valid_actions))
        
        self.worker = Worker(valid_actions, generator)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.on_generate_finished)
        self.worker.start()
        
    def on_generate_finished(self):
        self.progress.setVisible(False)
        success = sum(1 for a in self.action_plan if a.status == ActionStatus.SUCCESS)
        errors = sum(1 for a in self.action_plan if a.status == ActionStatus.ERROR)
        conflicts = sum(1 for a in self.action_plan if a.status == ActionStatus.CONFLICT)
        warnings = sum(1 for a in self.action_plan if a.status == ActionStatus.WARNING)
        report_path = self.export_report()
        report_text = f"\nBáo cáo chi tiết: {report_path}" if report_path else ""
        QMessageBox.information(
            self,
            "Hoàn thành",
            f"Đã tạo thành công: {success} file\n"
            f"Lỗi khi tạo: {errors} file\n"
            f"Conflict: {conflicts} file\n"
            f"Cảnh báo cần kiểm tra: {warnings} mục"
            f"{report_text}"
        )

    def export_report(self):
        if not self.action_plan:
            return None
        if not self.txt_out_dir.text().strip():
            return None
        output_dir = Path(self.txt_out_dir.text())
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = output_dir / f"HPNet_File_Generator_Report_{stamp}.csv"
        fields = [
            "loai", "file_nguon", "ten_nhan_dien", "nguoi_excel", "stt_nguon",
            "stt_excel", "so_to", "so_thua", "output", "trang_thai", "chi_tiet"
        ]
        with report_path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for sf in self.source_files:
                person = sf.matched_person
                writer.writerow({
                    "loai": "MATCH",
                    "file_nguon": sf.filename,
                    "ten_nhan_dien": sf.normalized_name,
                    "nguoi_excel": person.ho_ten if person else "",
                    "stt_nguon": sf.stt or "",
                    "stt_excel": person.secondary_key if person else "",
                    "so_to": "",
                    "so_thua": "",
                    "output": "",
                    "trang_thai": (
                        "AMBIGUOUS" if sf.is_ambiguous else
                        "MATCHED" if person and person.parcels else
                        "MATCHED_NO_PARCEL" if person else "NO_MATCH"
                    ),
                    "chi_tiet": sf.match_issue or (
                        "Đã match và có thửa hợp lệ." if person and person.parcels
                        else "Đã match nhưng không có cặp Số tờ/Số thửa hợp lệ." if person
                        else "Không tìm thấy tên trong Excel."
                    ),
                })
            for action in self.action_plan:
                writer.writerow({
                    "loai": "OUTPUT",
                    "file_nguon": action.source_file.filename,
                    "ten_nhan_dien": action.source_file.normalized_name,
                    "nguoi_excel": action.source_file.matched_person.ho_ten if action.source_file.matched_person else "",
                    "stt_nguon": action.source_file.stt or "",
                    "stt_excel": action.source_file.matched_person.secondary_key if action.source_file.matched_person else "",
                    "so_to": action.parcel.so_to if action.parcel else "",
                    "so_thua": action.parcel.so_thua if action.parcel else "",
                    "output": str(action.target_path) if action.target_filename else "",
                    "trang_thai": action.status.value,
                    "chi_tiet": action.reason or "",
                })
        self.last_report_path = report_path
        return report_path

    def load_settings(self):
        if self.settings_file.exists():
            try:
                with self.settings_file.open('r', encoding='utf-8-sig') as f:
                    data = json.load(f)
                    self.txt_excel.setText(data.get('excel', ''))
                    self.txt_source_dir.setText(data.get('source', ''))
                    self.txt_out_dir.setText(data.get('output', ''))
            except:
                pass
                
    def closeEvent(self, event):
        data = {
            'excel': self.txt_excel.text(),
            'source': self.txt_source_dir.text(),
            'output': self.txt_out_dir.text()
        }
        with self.settings_file.open('w', encoding='utf-8') as f:
            json.dump(data, f)
        event.accept()
    @staticmethod
    def friendly_error(error, action="xử lý dữ liệu"):
        if isinstance(error, FileNotFoundError):
            return "Không tìm thấy file hoặc thư mục đã chọn. Hãy chọn lại đúng vị trí rồi thử lại."
        if isinstance(error, PermissionError):
            return "Không thể đọc hoặc ghi file. Hãy đóng file đang mở trong Excel/PDF, chọn thư mục bạn có quyền sử dụng rồi thử lại."
        if type(error).__name__ in {"BadZipFile", "InvalidFileException"}:
            return "File Excel không đọc được hoặc không đúng định dạng .xlsx. Hãy mở file bằng Excel, chọn Lưu thành .xlsx rồi thử lại."
        if isinstance(error, ValueError) and str(error).strip():
            return f"{error}\n\nHãy sửa mục được nêu rồi bấm thử lại."
        return f"Không thể {action}. Dữ liệu gốc chưa bị thay đổi. Hãy kiểm tra file đã chọn, đóng file đang mở và thử lại."
