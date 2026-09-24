from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from tools.vbdlis_excel_builder.core.file_pattern_resolver import FilePatternResolver
from tools.vbdlis_excel_builder.models import DocumentTemplate, MappingProfile
from tools.vbdlis_excel_builder.utils.text import safe_template_replace
from .widgets import ComboBox as QComboBox


def _section_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "font-weight: 600; font-size: 9pt; color: palette(mid);"
        "border-bottom: 1px solid palette(midlight); padding-bottom: 4px; margin-top: 8px;"
    )
    return lbl


def _hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: palette(midlight);")
    return line


class PatternLineEdit(QLineEdit):
    activated = Signal(object)

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.activated.emit(self)
        super().focusInEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.activated.emit(self)
        super().mousePressEvent(event)


class DocumentPatternEditor(QWidget):
    """Small generic editor for the configurable Mục 49 document list."""

    SAMPLE_VALUES = {
        "PREFIX": "CHUACOGIAY", "MA_XA": "01001", "SO_TO": "12", "SO_THUA": "105",
        "MADVHC": "01001", "SOTO": "12", "SOTHUA": "105", "GCN": "CS123456",
        "HO_TEN": "NGUYỄN VĂN A", "CCCD": "001234567890", "DIA_CHI": "Địa chỉ mẫu",
        "XU_DONG": "Xứ đồng mẫu", "STT": 1,
    }

    def __init__(self):
        super().__init__()
        self._cards: list[dict[str, object]] = []
        self._active_editor: QLineEdit | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        description = QLabel(
            "Mỗi tài liệu có pattern khi có GCN và pattern fallback khi chưa có GCN. "
            "Tên được resolve theo từng dòng Excel và ghi vào Mục 49; ứng dụng không dò file trên ổ đĩa."
        )
        description.setWordWrap(True)
        description.setProperty("info", True)
        layout.addWidget(description)

        chips = QHBoxLayout()
        chips.addWidget(QLabel("Chèn biến:"))
        placeholders = (
            ("GCN", "Số Giấy chứng nhận từ cột GCN; cột và giá trị đều có thể để trống."),
            ("MADVHC", "Mã đơn vị hành chính/mã xã."),
            ("SOTO", "Số tờ của dòng hiện tại."),
            ("SOTHUA", "Số thửa của dòng hiện tại."),
            ("PREFIX", "Tiền tố hồ sơ, mặc định CHUACOGIAY."),
            ("HO_TEN", "Họ tên người."),
            ("CCCD", "Số CCCD/CMND."),
            ("DIA_CHI", "Địa chỉ cấu hình."),
            ("XU_DONG", "Xứ đồng/vị trí thửa."),
            ("STT", "Số thứ tự output."),
        )
        for name, tooltip in placeholders:
            button = QPushButton(f"+ {name}")
            button.setToolTip(f"{{{{{name}}}}}\n{tooltip}")
            button.clicked.connect(lambda _=False, value=name: self._insert_placeholder(value))
            chips.addWidget(button)
        chips.addStretch(1)
        layout.addLayout(chips)

        self.cards_widget = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_widget)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(8)
        layout.addWidget(self.cards_widget)

        add = QPushButton("＋ Thêm loại tài liệu")
        add.clicked.connect(lambda: self.add_document(DocumentTemplate(name="Tài liệu mới")))
        layout.addWidget(add)

    def _insert_placeholder(self, name: str) -> None:
        editor = self._active_editor
        if editor is None and self._cards:
            editor = self._cards[0]["primary"]  # type: ignore[assignment]
        if editor is not None:
            editor.insert(f"{{{{{name}}}}}")
            editor.setFocus()

    def _preview(self, card: dict[str, object]) -> None:
        primary = card["primary"]
        fallback = card["fallback"]
        preview = card["preview"]
        assert isinstance(primary, QLineEdit) and isinstance(fallback, QLineEdit) and isinstance(preview, QLabel)
        values = dict(self.SAMPLE_VALUES)
        try:
            primary_value = FilePatternResolver.resolve_pattern(primary.text(), values) if primary.text().strip() else "(bỏ qua)"
        except ValueError as exc:
            primary_value = f"⚠ {exc}"
        try:
            values["GCN"] = ""
            fallback_value = FilePatternResolver.resolve_pattern(fallback.text(), values) if fallback.text().strip() else "(bỏ qua)"
        except ValueError as exc:
            fallback_value = f"⚠ {exc}"
        preview.setText(f"Preview có GCN: {primary_value}\nPreview chưa có GCN: {fallback_value}")

    def add_document(self, document: DocumentTemplate) -> None:
        card_widget = QFrame()
        card_widget.setFrameShape(QFrame.StyledPanel)
        grid = QGridLayout(card_widget)
        enabled = QCheckBox("Sử dụng")
        enabled.setChecked(document.enabled)
        required = QCheckBox("Bắt buộc")
        required.setChecked(document.required)
        name = QLineEdit(document.name)
        name.setPlaceholderText("Tên/nhãn tài liệu")
        primary = PatternLineEdit(document.primary_pattern)
        primary.setPlaceholderText("Ví dụ: {{GCN}}-GCN.pdf")
        primary.setToolTip("Dùng theo từng dòng khi có Số GCN.")
        fallback = PatternLineEdit(document.fallback_pattern)
        fallback.setPlaceholderText("Ví dụ: {{PREFIX}}_{{MADVHC}}_{{SOTO}}_{{SOTHUA}}-TBXN.pdf")
        fallback.setToolTip("Dùng theo từng dòng khi không có cột GCN hoặc GCN của dòng bị trống.")
        remove = QPushButton("Xóa")
        preview = QLabel()
        preview.setWordWrap(True)
        preview.setProperty("info", True)

        grid.addWidget(enabled, 0, 0)
        grid.addWidget(required, 0, 1)
        grid.addWidget(QLabel("Tên"), 0, 2)
        grid.addWidget(name, 0, 3)
        grid.addWidget(remove, 0, 4)
        grid.addWidget(QLabel("Khi có GCN"), 1, 0)
        grid.addWidget(primary, 1, 1, 1, 4)
        grid.addWidget(QLabel("Khi chưa có GCN"), 2, 0)
        grid.addWidget(fallback, 2, 1, 1, 4)
        grid.addWidget(preview, 3, 0, 1, 5)

        card: dict[str, object] = {
            "widget": card_widget, "enabled": enabled, "required": required, "name": name,
            "primary": primary, "fallback": fallback, "preview": preview,
        }
        self._cards.append(card)
        self.cards_layout.addWidget(card_widget)
        primary.activated.connect(lambda editor: setattr(self, "_active_editor", editor))
        fallback.activated.connect(lambda editor: setattr(self, "_active_editor", editor))
        primary.textChanged.connect(lambda _text, item=card: self._preview(item))
        fallback.textChanged.connect(lambda _text, item=card: self._preview(item))
        remove.clicked.connect(lambda: self._remove_document(card))
        self._preview(card)

    def _remove_document(self, card: dict[str, object]) -> None:
        if card in self._cards:
            self._cards.remove(card)
            widget = card["widget"]
            assert isinstance(widget, QWidget)
            self.cards_layout.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
            if self._active_editor in (card["primary"], card["fallback"]):
                self._active_editor = None

    def set_documents(self, documents: list[DocumentTemplate]) -> None:
        for card in list(self._cards):
            self._remove_document(card)
        for document in documents:
            self.add_document(document)

    def documents(self) -> list[DocumentTemplate]:
        result = []
        for card in self._cards:
            enabled, required = card["enabled"], card["required"]
            name, primary, fallback = card["name"], card["primary"], card["fallback"]
            assert isinstance(enabled, QCheckBox) and isinstance(required, QCheckBox)
            assert isinstance(name, QLineEdit) and isinstance(primary, QLineEdit) and isinstance(fallback, QLineEdit)
            result.append(DocumentTemplate(
                name=name.text().strip() or "Tài liệu",
                enabled=enabled.isChecked(),
                required=required.isChecked(),
                primary_pattern=primary.text().strip(),
                fallback_pattern=fallback.text().strip(),
            ))
        return result


class SettingsPage(QWidget):
    profile_changed = Signal(str)
    profile_action = Signal(str)

    def __init__(self):
        super().__init__()

        # Vùng cuộn
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        container = QWidget()
        container.setObjectName("settingsContent")
        container.setStyleSheet("QWidget#settingsContent { background: palette(window); }")
        main_form = QVBoxLayout(container)
        main_form.setContentsMargins(20, 16, 20, 16)
        main_form.setSpacing(4)
        scroll.setWidget(container)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        # CẤU HÌNH (thay Profile)
        main_form.addWidget(_section_label("CẤU HÌNH"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(200)
        self.profile_combo.currentTextChanged.connect(self.profile_changed)

        profile_buttons = QHBoxLayout()
        profile_buttons.setSpacing(6)
        for text, action in (
            ("＋ Tạo mới", "new"),
            ("💾 Lưu", "save"),
            ("🗑 Xóa", "delete"),
            ("📥 Nhập từ file", "import"),
            ("📤 Xuất ra file", "export"),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, value=action: self.profile_action.emit(value))
            profile_buttons.addWidget(button)
        profile_buttons.addStretch(1)

        form0 = QFormLayout()
        form0.setVerticalSpacing(8)
        form0.setHorizontalSpacing(16)
        form0.addRow("Cấu hình hiện tại", self.profile_combo)
        main_form.addLayout(form0)
        main_form.addLayout(profile_buttons)
        main_form.addWidget(_hline())

        # THÔNG TIN ĐỊA PHƯƠNG
        main_form.addWidget(_section_label("THÔNG TIN ĐỊA PHƯƠNG"))
        custom_hint = QLabel(
            "Bạn có thể nhập giá trị riêng trực tiếp vào các ô dưới đây. "
            "Giá trị này sẽ được dùng cho toàn bộ dòng trong file Excel kết quả."
        )
        custom_hint.setWordWrap(True)
        custom_hint.setProperty("info", True)
        main_form.addWidget(custom_hint)
        self.commune_code = QLineEdit()
        self.commune_code.setPlaceholderText("VD: 00481")
        self.address = QLineEdit()
        self.address.setPlaceholderText("Địa chỉ dùng khi thiếu xứ đồng")
        self.prefix = QLineEdit("CHUACOGIAY")
        self.entity_type = QLineEdit("Hộ gia đình")
        self.entity_type.setPlaceholderText("Ví dụ: Hộ gia đình, Cá nhân, Tổ chức…")
        self.entity_type.setToolTip("Ô nhập tự do: có thể thay bằng loại chủ thể riêng của hồ sơ.")

        form1 = QFormLayout()
        form1.setVerticalSpacing(8)
        form1.setHorizontalSpacing(16)
        form1.addRow("Mã xã *", self.commune_code)
        form1.addRow("Địa chỉ", self.address)
        self.prefix.setToolTip(
            "Chỉ được dùng khi một fallback có biến {{PREFIX}}, ví dụ Mục 2 hoặc tên tài liệu của thửa chưa có GCN. "
            "Không ảnh hưởng Mục 2 và tên GCN/GT của thửa đã có GCN."
        )
        self.prefix_label = QLabel("Tiền tố hồ sơ fallback")
        form1.addRow(self.prefix_label, self.prefix)
        form1.addRow("Loại chủ thể", self.entity_type)
        main_form.addLayout(form1)
        prefix_hint = QLabel(
            "Tiền tố chỉ ảnh hưởng các pattern có {{PREFIX}}. Với thửa đã có GCN, Mục 2 dùng trực tiếp số GCN "
            "và tên file mặc định dùng {{GCN}}-GCN.pdf / {{GCN}}-GT.pdf."
        )
        prefix_hint.setWordWrap(True)
        prefix_hint.setProperty("info", True)
        main_form.addWidget(prefix_hint)
        main_form.addWidget(_hline())

        # VAI TRÒ & HỒ SƠ
        main_form.addWidget(_section_label("VAI TRÒ & HỒ SƠ"))
        self.owner_value = QLineEdit("Chủ hộ")
        self.member_value = QLineEdit("Thành viên hộ gia đình")
        self.document_type = QLineEdit("Loại 5")
        self.owner_value.setPlaceholderText("Ví dụ: Chủ hộ")
        self.member_value.setPlaceholderText("Ví dụ: Thành viên hộ gia đình")
        self.document_type.setPlaceholderText("Ví dụ: Loại 5")
        for editor in (self.owner_value, self.member_value, self.document_type):
            editor.setToolTip("Ô nhập tự do: nhập đúng cách gọi mà đơn vị bạn đang sử dụng.")
        self.item2 = QLineEdit()
        self.item2.setPlaceholderText("{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}")
        self.item2.setToolTip(
            "Chỉ dùng để tạo Mục 2 khi dòng Excel không có số GCN. Nếu có GCN, Mục 2 luôn là số GCN của dòng đó."
        )
        self.item2_label = QLabel("Mục 2 khi chưa có GCN")
        self.item2_preview = QLabel()
        self.item2_preview.setWordWrap(True)
        self.item2_preview.setProperty("info", True)

        form2 = QFormLayout()
        form2.setVerticalSpacing(8)
        form2.setHorizontalSpacing(16)
        form2.addRow("Vai trò chủ hộ", self.owner_value)
        form2.addRow("Vai trò thành viên", self.member_value)
        form2.addRow("Loại hồ sơ", self.document_type)
        form2.addRow(self.item2_label, self.item2)
        form2.addRow("Kết quả Mục 2", self.item2_preview)
        main_form.addLayout(form2)
        self.document_editor = DocumentPatternEditor()
        main_form.addWidget(QLabel("Mục 49 — CÁCH ĐẶT TÊN FILE"))
        main_form.addWidget(self.document_editor)
        main_form.addWidget(_hline())

        # KHI THIẾU XỨ ĐỒNG
        main_form.addWidget(_section_label("KHI THIẾU XỨ ĐỒNG"))
        self.fallback = QComboBox()
        self.fallback.addItem("Dùng địa chỉ đã nhập ở trên", "address")
        self.fallback.addItem("Để trống", "blank")
        self.fallback.addItem("Dùng giá trị khác", "value")
        self.fallback_value = QLineEdit()
        self.fallback_value.setPlaceholderText("Chỉ dùng khi chọn «Dùng giá trị khác»")

        form3 = QFormLayout()
        form3.setVerticalSpacing(8)
        form3.setHorizontalSpacing(16)
        form3.addRow("Cách xử lý", self.fallback)
        form3.addRow("Giá trị thay thế", self.fallback_value)
        main_form.addLayout(form3)
        main_form.addWidget(_hline())

        # CHẾ ĐỘ GCN & CCCD
        main_form.addWidget(_section_label("CHẾ ĐỘ GCN & CCCD"))
        self.gcn_mode = QComboBox()
        self.gcn_mode.addItem("Tự động theo từng thửa", "auto")
        self.gcn_mode.addItem("Toàn bộ chưa có GCN", "all_without")
        self.gcn_mode.addItem("Dữ liệu có GCN", "with_gcn")
        self.invalid_cccd = QComboBox()
        self.invalid_cccd.addItem("Giữ nguyên + cảnh báo", "keep")
        self.invalid_cccd.addItem("Dừng nếu không đủ 9 hoặc 12 số", "error")
        self.skip_invalid_data = QCheckBox("Bỏ hộ thiếu dữ liệu bắt buộc; bỏ người có CCCD sai; ghi báo cáo đầy đủ")
        self.skip_invalid_data.setChecked(True)
        self.skip_invalid_data.setToolTip("Thiếu họ tên/CCCD hoặc tờ/thửa/diện tích: bỏ cả hộ. CCCD/CMND có giá trị nhưng không đủ 9 hoặc 12 số: bỏ riêng người. Không kiểm tra ô trống bình thường ở dòng nối tiếp như một người/thửa mới.")
        self.invalid_cccd.setEnabled(False)
        self.skip_invalid_data.toggled.connect(lambda checked: self.invalid_cccd.setEnabled(not checked))

        form4 = QFormLayout()
        form4.setVerticalSpacing(8)
        form4.setHorizontalSpacing(16)
        form4.addRow("Chế độ GCN", self.gcn_mode)
        form4.addRow("CCCD bất thường", self.invalid_cccd)
        form4.addRow("Tự động bỏ qua", self.skip_invalid_data)
        gender_note = QLabel("Tự động từ CCCD 12 số: số thứ 4 là 0/2 → Nam, 1/3 → Nữ.\nCMND 9 số, số khác hoặc CCCD không đủ 12 chữ số → để trống.")
        gender_note.setWordWrap(True)
        gender_note.setProperty("info", True)
        form4.addRow("Giới tính (Mục 10)", gender_note)
        main_form.addLayout(form4)
        main_form.addWidget(_hline())

        # TÙY CHỌN XỬ LÝ
        main_form.addWidget(_section_label("TÙY CHỌN XỬ LÝ"))
        self.household_mode = QCheckBox("File có cấu trúc hộ gia đình (dòng STT bắt đầu hộ)")
        self.household_mode.setChecked(True)
        self.normalize_names = QCheckBox("Chuẩn hóa họ tên: sửa dấu, bỏ khoảng trắng thừa, IN HOA")
        self.normalize_names.setChecked(True)
        self.normalize_cccd = QCheckBox("Chuẩn hóa CCCD và giữ số 0 đầu (luôn bật)")
        self.normalize_cccd.setChecked(True)
        self.normalize_cccd.setEnabled(False)

        main_form.addWidget(self.household_mode)
        main_form.addWidget(self.normalize_names)
        main_form.addWidget(self.normalize_cccd)
        main_form.addStretch(1)

        self.item2.textChanged.connect(self._update_item2_preview)
        self.prefix.textChanged.connect(self._update_item2_preview)
        self.commune_code.textChanged.connect(self._update_item2_preview)
        self._update_item2_preview()

    def _update_item2_preview(self) -> None:
        values = {
            "PREFIX": self.prefix.text().strip() or "CHUACOGIAY",
            "MA_XA": self.commune_code.text().strip() or "01001",
            "SO_TO": "12",
            "SO_THUA": "105",
            "MADVHC": self.commune_code.text().strip() or "01001",
            "SOTO": "12",
            "SOTHUA": "105",
            "GCN": "CS123456",
            "HO_TEN": "NGUYỄN VĂN A",
            "CCCD": "001234567890",
            "DIA_CHI": self.address.text().strip() or "Địa chỉ mẫu",
            "XU_DONG": "Xứ đồng mẫu",
            "STT": 1,
        }
        try:
            fallback = safe_template_replace(self.item2.text().strip(), values)
            fallback = fallback or "(để trống)"
        except ValueError as exc:
            fallback = f"⚠ {exc}"
        self.item2_preview.setText(
            "Có GCN → CS123456 (lấy trực tiếp từ cột GCN của dòng Excel)\n"
            f"Chưa có GCN → {fallback}"
        )

    @staticmethod
    def _set_combo(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)

    def load_profile(self, profile: MappingProfile) -> None:
        self.commune_code.setText(profile.commune_code)
        self.address.setText(profile.address)
        self.prefix.setText(profile.prefix)
        self.entity_type.setText(profile.entity_type)
        self.owner_value.setText(profile.owner_value)
        self.member_value.setText(profile.member_value)
        self.document_type.setText(profile.document_type)
        self.item2.setText(profile.item_2_template)
        self.document_editor.set_documents(profile.documents)
        self._set_combo(self.fallback, profile.location_fallback)
        self.fallback_value.setText(profile.location_fallback_value)
        self._set_combo(self.gcn_mode, profile.gcn_mode)
        self._set_combo(self.invalid_cccd, profile.invalid_cccd_action)
        self.skip_invalid_data.setChecked(profile.skip_invalid_data)
        self.invalid_cccd.setEnabled(not profile.skip_invalid_data)
        self.household_mode.setChecked(profile.household_mode)
        self.normalize_names.setChecked(profile.normalize_names)
        self.normalize_cccd.setChecked(profile.normalize_cccd)
        self._update_item2_preview()

    def update_profile(self, profile: MappingProfile) -> MappingProfile:
        profile.profile_name = self.profile_combo.currentText() or profile.profile_name
        profile.commune_code = self.commune_code.text().strip()
        profile.address = self.address.text().strip()
        profile.prefix = self.prefix.text().strip() or "CHUACOGIAY"
        profile.entity_type = self.entity_type.text().strip()
        profile.owner_value = self.owner_value.text().strip()
        profile.member_value = self.member_value.text().strip()
        profile.document_type = self.document_type.text().strip()
        profile.item_2_template = self.item2.text().strip()
        profile.documents = self.document_editor.documents()
        # Retain a best-effort legacy field for older imported/exported configs.
        legacy_patterns = [
            document.fallback_pattern or document.primary_pattern
            for document in profile.documents if document.enabled
        ]
        profile.item_49_template = ", ".join(legacy_patterns).replace("{{", "{").replace("}}", "}")
        profile.location_fallback = self.fallback.currentData()
        profile.location_fallback_value = self.fallback_value.text().strip()
        profile.gcn_mode = self.gcn_mode.currentData()
        profile.invalid_cccd_action = self.invalid_cccd.currentData()
        profile.skip_invalid_data = self.skip_invalid_data.isChecked()
        profile.household_mode = self.household_mode.isChecked()
        profile.normalize_names = self.normalize_names.isChecked()
        profile.normalize_cccd = True
        return profile
