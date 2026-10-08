"""Launcher presentation and help navigation. Callbacks never process user data."""
import unicodedata
from datetime import datetime, timezone
from PySide6.QtCore import Qt, QSize, QEvent, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QColor
from PySide6.QtWidgets import (QWidget,QFrame,QLabel,QPushButton,QLineEdit,QVBoxLayout,QHBoxLayout,
    QGridLayout,QScrollArea,QStackedWidget,QButtonGroup,QSizePolicy,QApplication,QLayout,QComboBox,
    QGraphicsDropShadowEffect,QProgressBar)
from .icons import icon
from .theme import colors_for_mode
from .help_page import HelpPage

TOOLS = (
    ("notice","prepare","MẪU 22","Tạo TBXN đất đai","Nhập dữ liệu từ Excel để tạo thông báo Word. Kiểm tra nội dung, xem trước và xác nhận khi đã đúng."),
    ("registration","prepare","ĐƠN ĐĂNG KÝ","Tạo DDK đất đai","Đọc dữ liệu Excel, tự chọn cột cho từng mục và tạo file Word Đơn đăng ký theo từng thửa."),
    ("excel","prepare","VBDLIS","Chuẩn bị hồ sơ VBDLIS","Sắp xếp dữ liệu Excel và đưa vào đúng cột để tạo hồ sơ VBDLIS."),
    ("validation","prepare","ĐỐI SOÁT","Kiểm tra dữ liệu upload VBDLIS","Đối chiếu Excel nguồn, dữ liệu upload, TBXN/DDK và chữ ký số theo từng thửa."),
    ("duplicate_parcel","prepare","EXCEL AN TOÀN","Kiểm tra thửa đất trùng","Tìm và xử lý các thửa đất bị trùng. Xem trước kết quả trước khi xóa dữ liệu."),
    ("rename","prepare","TỆP HỒ SƠ","Đặt tên hồ sơ tự động","Sao chép và đặt tên file Word, PDF theo thông tin hộ dân và thửa đất."),
    ("cleaner","prepare","PDF ĐÃ KÝ","Làm sạch tệp PDF","Kiểm tra file PDF, xem trước nội dung và chuẩn hóa tên văn bản đã ký."),
    ("downloader","hpnet","TẢI XUỐNG","PDF Downloader","Lọc, đối soát và tải văn bản PDF đã ký từ mục Văn bản đi trên HPNet."),
    ("upload","hpnet","TẢI LÊN","Upload Dự Thảo","Kiểm tra trùng và tải tệp Word vào mục Văn bản dự thảo trên HPNet."),
    ("approve","hpnet","CHUYỂN DUYỆT","Duyệt Dự Thảo","Quét hồ sơ, kiểm tra người nhận và xác nhận chuyển duyệt theo quy trình."),
)


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD",text.casefold().replace("đ","d")) if not unicodedata.combining(c))


def label(text,name=None):
    item=QLabel(text); item.setWordWrap(True)
    if name: item.setObjectName(name)
    return item


def _license_expiration(claims):
    value = (claims or {}).get("license_expiration")
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def license_remaining_text(claims, now=None):
    expiration = _license_expiration(claims)
    if expiration is None:
        return "Vĩnh viễn"
    remaining = expiration - (now or datetime.now(timezone.utc))
    seconds = int(remaining.total_seconds())
    if seconds <= 0:
        return "Đã hết hạn"
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes = seconds // 60
    if days:
        return f"Còn {days} ngày"
    if hours:
        return f"Còn {hours} giờ"
    return f"Còn {max(1, minutes)} phút"


def license_expiring_soon(claims, now=None):
    expiration = _license_expiration(claims)
    if expiration is None:
        return False
    seconds = (expiration - (now or datetime.now(timezone.utc))).total_seconds()
    return 0 < seconds <= 5 * 86400


class ToolCard(QPushButton):
    launch_finished=Signal(str,bool,str)

    def __init__(self,tool,handler,parent=None):
        super().__init__(parent); key,group,category,title,description=tool
        self.key=key; self.title=title; self.handler=handler; self.busy=False; self.hovered=False
        self.button=self  # Compatibility for launch routing; there is no nested action button.
        self.setObjectName("toolCard"); self.setMinimumHeight(206)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.setCursor(Qt.PointingHandCursor); self.setAccessibleName(f"Mở {title}")
        self.setAccessibleDescription(description); self.setToolTip(f"Bấm vào thẻ để mở {title} trong cửa sổ riêng")
        self.setProperty("cardState","idle")
        self.shadow=QGraphicsDropShadowEffect(self); self.shadow.setBlurRadius(2); self.shadow.setOffset(0,1)
        self.shadow.setColor(QColor(15,17,21,14)); self.setGraphicsEffect(self.shadow)
        self.feedback_timer=QTimer(self); self.feedback_timer.setSingleShot(True); self.feedback_timer.timeout.connect(self.reset_feedback)
        box=QVBoxLayout(self); box.setContentsMargins(20,20,20,16); box.setSpacing(10)
        row=QHBoxLayout(); self.symbol=QLabel(); self.symbol.setObjectName("toolIcon"); self.symbol.setFixedSize(40,40)
        self.symbol.setAlignment(Qt.AlignCenter)
        self.symbol.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.addWidget(self.symbol); row.addStretch(); self.badge=label(category,"badge"); row.addWidget(self.badge); box.addLayout(row)
        self.title_label=label(title,"cardTitle"); box.addWidget(self.title_label)
        self.description_label=label(description,"muted"); self.description_label.setMinimumHeight(46); box.addWidget(self.description_label,1)
        footer=QHBoxLayout(); footer.setSpacing(8)
        self.progress=QProgressBar(); self.progress.setObjectName("cardProgress"); self.progress.setRange(0,0); self.progress.setFixedSize(54,6); self.progress.hide()
        self.status=label("","cardStatus"); self.status.hide(); footer.addWidget(self.progress); footer.addWidget(self.status); footer.addStretch(1)
        self.arrow=QLabel(); self.arrow.setFixedSize(20,20); self.arrow.hide(); footer.addWidget(self.arrow)
        box.addLayout(footer)
        for child in (self.badge,self.title_label,self.description_label,self.progress,self.status,self.arrow):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.clicked.connect(self.start_launch)
        self.apply_icon_theme(False)

    def apply_icon_theme(self,dark):
        colors=colors_for_mode(dark)
        self.symbol.setPixmap(icon(self.key,colors["text"]).pixmap(22,22))
        self.arrow.setPixmap(icon("arrow",colors["text"]).pixmap(18,18))

    def refresh_style(self):
        self.style().unpolish(self); self.style().polish(self); self.update()

    def set_hovered(self,value):
        self.hovered=value; self.setProperty("hovered",value)
        if value:
            self.shadow.setBlurRadius(28); self.shadow.setOffset(0,8); self.shadow.setColor(QColor(15,17,21,30))
        else:
            self.shadow.setBlurRadius(2); self.shadow.setOffset(0,1); self.shadow.setColor(QColor(15,17,21,14))
        self.arrow.setVisible((value or self.hasFocus()) and not self.busy)
        self.refresh_style()

    def enterEvent(self,event): self.set_hovered(True); super().enterEvent(event)
    def leaveEvent(self,event): self.set_hovered(False); super().leaveEvent(event)
    def focusInEvent(self,event):
        self.arrow.setVisible(not self.busy); super().focusInEvent(event)
    def focusOutEvent(self,event):
        self.arrow.setVisible(self.hovered and not self.busy); super().focusOutEvent(event)

    def start_launch(self):
        if self.busy: return
        self.feedback_timer.stop(); self.busy=True; self.setEnabled(False); self.setCursor(Qt.ArrowCursor)
        self.setProperty("cardState","busy"); self.status.setText("Đang mở công cụ…"); self.status.show(); self.progress.show(); self.arrow.hide()
        self.refresh_style()
        QTimer.singleShot(0,self.invoke_handler)

    def invoke_handler(self):
        try:
            status_bar=self.window().statusBar() if hasattr(self.window(),"statusBar") else None
            if status_bar: status_bar.clearMessage()
            result=self.handler()
            core_status=status_bar.currentMessage() if status_bar else ""
            success=result is not False and (result is True or core_status.startswith("Đã mở"))
            message="Đã mở công cụ" if success else "Không thể mở công cụ"
        except Exception:
            success=False; message="Không thể mở công cụ"
        self.finish_launch(success,message)

    def finish_launch(self,success,message):
        self.busy=False; self.setEnabled(True); self.setCursor(Qt.PointingHandCursor)
        self.progress.hide(); self.status.setText(message); self.status.show()
        self.setProperty("cardState","success" if success else "error"); self.refresh_style()
        self.launch_finished.emit(self.title,success,message); self.feedback_timer.start(3000)

    def reset_feedback(self):
        if self.busy: return
        self.status.hide(); self.status.clear(); self.setProperty("cardState","idle")
        self.arrow.setVisible(self.hovered or self.hasFocus()); self.refresh_style()


class Toast(QFrame):
    def __init__(self,parent):
        super().__init__(parent); self.setObjectName("toast"); self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setProperty("toastState","success"); self.setFixedWidth(310); self.hide()
        row=QHBoxLayout(self); row.setContentsMargins(14,12,14,12); row.setSpacing(10)
        self.marker=QLabel(); self.marker.setObjectName("toastMarker"); self.marker.setFixedSize(8,8); row.addWidget(self.marker)
        self.text=QLabel(); self.text.setWordWrap(True); self.text.setObjectName("toastText"); row.addWidget(self.text,1)
        self.timer=QTimer(self); self.timer.setSingleShot(True); self.timer.timeout.connect(self.hide)

    def show_message(self,title,success):
        self.setProperty("toastState","success" if success else "error")
        self.text.setText(f"{title}\n{'Đã mở trong cửa sổ riêng.' if success else 'Không thể mở. Kiểm tra thông báo lỗi.'}")
        self.style().unpolish(self); self.style().polish(self); self.adjustSize(); self.setFixedWidth(310)
        self.move(max(16,self.parentWidget().width()-self.width()-24),max(16,self.parentWidget().height()-self.height()-24))
        self.show(); self.raise_(); self.timer.start(3000)


class LauncherView(QWidget):
    def __init__(self,hub):
        super().__init__(hub); self.hub=hub; self.setObjectName("launcherView")
        self.category="all"; self.cards={}; self.groups={}; self.grid_columns=0
        outer=QVBoxLayout(self); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        self.nav_group=QButtonGroup(self); self.nav_buttons={}
        header=QFrame(); header.setObjectName("appHeader")
        header_box=QHBoxLayout(header); header_box.setContentsMargins(24,10,20,10); header_box.setSpacing(10)
        tile=QLabel("H"); tile.setObjectName("brandTile"); tile.setFixedSize(28,28); tile.setAlignment(Qt.AlignCenter); header_box.addWidget(tile)
        brand=QLabel("HPNET Tools"); brand.setObjectName("brandMark"); header_box.addWidget(brand)
        caption=QLabel("Trung tâm tác nghiệp hồ sơ"); caption.setObjectName("brandCaption"); header_box.addWidget(caption)
        header_box.addStretch(1)
        header_box.addWidget(label("Giao diện", "muted")); self.theme_combo=QComboBox(); self.theme_combo.addItems(["Sáng", "Tối"])
        self.theme_combo.setCurrentIndex(1 if hub.dark_mode else 0); self.theme_combo.setFixedWidth(96); self.theme_combo.setAccessibleName("Chọn giao diện Sáng hoặc Tối")
        self.theme_combo.currentIndexChanged.connect(lambda index: hub.set_theme_mode("dark" if index == 1 else "light")); header_box.addWidget(self.theme_combo)
        divider=QFrame(); divider.setObjectName("headerDivider"); divider.setFixedSize(1,22); header_box.addWidget(divider)
        self.header_license = QPushButton("Bản quyền"); self.header_license.setObjectName("headerLicense")
        self.header_license.setCursor(Qt.PointingHandCursor); self.header_license.setAccessibleName("Bản quyền")
        self.header_license.clicked.connect(hub.show_license_dialog); header_box.addWidget(self.header_license)
        for text, handler, name in (("Cập nhật", lambda: hub.check_for_updates(manual=True), "headerUpdate"),
                                    ("Hướng dẫn", self.show_help, "headerHelp")):
            button=QPushButton(text); button.setObjectName(name); button.setCursor(Qt.PointingHandCursor)
            button.setAccessibleName(text); button.clicked.connect(handler); header_box.addWidget(button)
        outer.addWidget(header)
        self.license_warning=QFrame(); self.license_warning.setObjectName("licenseExpiryBanner")
        warning_box=QHBoxLayout(self.license_warning); warning_box.setContentsMargins(14,8,10,8); warning_box.setSpacing(10)
        self.license_warning_text=label("", "licenseExpiryText"); warning_box.addWidget(self.license_warning_text,1)
        self.license_warning_hide=QPushButton("Ẩn nhắc nhở"); self.license_warning_hide.setObjectName("licenseWarningHide")
        self.license_warning_hide.setCursor(Qt.PointingHandCursor); self.license_warning_hide.clicked.connect(self.dismiss_license_warning)
        warning_box.addWidget(self.license_warning_hide); self.license_warning.hide(); outer.addWidget(self.license_warning)
        self.pages=QStackedWidget(); outer.addWidget(self.pages,1)
        self.tools_page=QWidget(); page=QVBoxLayout(self.tools_page); page.setContentsMargins(32,28,32,20); page.setSpacing(12)
        self.heading=label("Chọn công cụ. Bắt đầu công việc.","pageTitle"); page.addWidget(self.heading)
        self.description=label("Mỗi công cụ mở trong cửa sổ riêng.","muted"); page.addWidget(self.description)
        category_row=QHBoxLayout(); category_row.setSpacing(8); category_row.setContentsMargins(0,4,0,4)
        for key,text,symbol in (("all","Tất cả công cụ","grid"),("prepare","Chuẩn bị hồ sơ","folder"),
                                ("hpnet","Làm việc với HPNet","approve"),("help","Hướng dẫn sử dụng","help")):
            button=QPushButton(text); button.setObjectName("navButton"); button.setCheckable(True)
            button.setProperty("navIcon",symbol); button.setIconSize(QSize(18,18)); button.setCursor(Qt.PointingHandCursor)
            button.setAccessibleName(text); button.clicked.connect(lambda checked=False,k=key:self.navigate(k))
            self.nav_group.addButton(button); self.nav_buttons[key]=button; category_row.addWidget(button)
        category_row.addStretch(1); page.addLayout(category_row)
        search_row=QHBoxLayout(); search_row.setSpacing(12); search_row.setContentsMargins(0,0,0,8)
        self.search=QLineEdit(); self.search.setPlaceholderText("Tìm công cụ, ví dụ: Excel, Word, PDF, duyệt…")
        self.search.setMaximumWidth(680)
        self.search.setAccessibleName("Tìm công cụ"); self.search.setClearButtonEnabled(True)
        self.search_action=self.search.addAction(icon("search","#5C6370"),QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.filter_tools); search_row.addWidget(self.search,1)
        self.count=label(f"{len(TOOLS)} công cụ","muted"); search_row.addStretch(1); search_row.addWidget(self.count); page.addLayout(search_row)
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content=QWidget(); content.setObjectName("toolContent"); body=QVBoxLayout(content); body.setContentsMargins(0,4,12,8); body.setSpacing(20)
        body.setSizeConstraint(QLayout.SetMinimumSize)
        handlers={"notice":hub.launch_notice_builder,"registration":hub.launch_registration_builder,"excel":hub.launch_excel_builder,"validation":hub.launch_vbdlis_validation,"rename":hub.launch_auto_rename,
                  "duplicate_parcel":hub.launch_duplicate_parcel,
                  "cleaner":hub.launch_pdf_cleaner,"downloader":lambda:hub.launch_external("downloader"),
                  "upload":lambda:hub.launch_external("upload"),"approve":lambda:hub.launch_external("approve")}
        for key,title,description in (("prepare","Chuẩn bị dữ liệu và hồ sơ","Tạo biểu mẫu, kiểm tra dữ liệu và sắp xếp tệp."),
                                      ("hpnet","Làm việc với HPNet","Đăng nhập VNeID và thực hiện công việc trong cửa sổ riêng.")):
            section=QWidget(); section_box=QVBoxLayout(section); section_box.setContentsMargins(0,0,0,0); section_box.setSpacing(12)
            section_box.setSizeConstraint(QLayout.SetMinimumSize)
            section_box.addWidget(label(title,"sectionTitle")); section_box.addWidget(label(description,"muted"))
            grid=QGridLayout(); grid.setContentsMargins(0,0,0,0); grid.setSpacing(16); section_box.addLayout(grid)
            self.groups[key]=(section,grid)
            for tool in TOOLS:
                if tool[1]==key:
                    card=ToolCard(tool,handlers[tool[0]]); card.launch_finished.connect(self.show_launch_result)
                    self.cards[tool[0]]=card; hub.tool_buttons[tool[0]]=card
            body.addWidget(section)
        self.empty=QFrame(); self.empty.setObjectName("safetyNote"); empty_box=QVBoxLayout(self.empty); empty_box.setContentsMargins(24,32,24,32)
        empty_box.addWidget(label("Không tìm thấy công cụ","sectionTitle"))
        empty_box.addWidget(label("Thử tên ngắn hơn, bỏ dấu hoặc quay lại tất cả công cụ.","muted"))
        reset=QPushButton("Hiện tất cả công cụ"); reset.clicked.connect(self.reset_search); empty_box.addWidget(reset,0,Qt.AlignLeft)
        body.addWidget(self.empty); self.empty.hide(); body.addStretch(1)
        self.scroll.setWidget(content); page.addWidget(self.scroll,1)
        self.pages.addWidget(self.tools_page); self.help_page=HelpPage(); self.help_page.back_requested.connect(lambda:self.navigate("all")); self.pages.addWidget(self.help_page)
        self.toast=Toast(self); self.toast.hide()
        self.license_clock=QTimer(self); self.license_clock.setInterval(60_000)
        self.license_clock.timeout.connect(self.refresh_license_card); self.license_clock.start()
        self.scroll.viewport().installEventFilter(self)
        self.nav_buttons["all"].setChecked(True); self.filter_tools()
        self.help_shortcut=QShortcut(QKeySequence("F1"),self); self.help_shortcut.activated.connect(self.show_help)
        self.search_shortcut=QShortcut(QKeySequence.Find,self); self.search_shortcut.activated.connect(self.focus_search)
        self.search_shortcut.setContext(Qt.WidgetWithChildrenShortcut); self.help_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        QApplication.instance().focusChanged.connect(self.keep_focus_visible)
        self.apply_icon_theme(hub.dark_mode)
        self.refresh_license_card()

    def apply_icon_theme(self,dark):
        """Vector icons are rasterised per colour, so re-render them for the mode."""
        colors=colors_for_mode(dark)
        for button in self.nav_buttons.values():
            button.setIcon(icon(button.property("navIcon"),colors["muted"]))
        self.search_action.setIcon(icon("search",colors["muted"]))
        for card in self.cards.values(): card.apply_icon_theme(dark)

    def dismiss_license_warning(self):
        status=getattr(self.hub, "license_status", None)
        expiration=(status.claims if status else {}).get("license_expiration", "")
        self.hub.settings.setValue("licenseExpiryWarningDismissedFor", str(expiration or ""))
        self.license_warning.hide()

    def refresh_license_card(self):
        """Refresh the compact header status and expiry reminder."""
        status=getattr(self.hub, "license_status", None)
        client=getattr(self.hub, "license_client", None)
        if status and status.valid and status.source != "DISABLED":
            holder=status.claims.get("customer_name") or "Cá nhân"
            offline=" · offline" if status.source == "OFFLINE" else ""
            remaining=license_remaining_text(status.claims)
            self.header_license.setText(f"Bản quyền · {remaining}")
            self.header_license.setToolTip(f"{holder} · Đang hoạt động{offline}\nBấm để xem chi tiết license.")
            self.header_license.setProperty("licenseState", "active")
            expiration=str(status.claims.get("license_expiration") or "")
            dismissed=str(self.hub.settings.value("licenseExpiryWarningDismissedFor", ""))
            if license_expiring_soon(status.claims) and dismissed != expiration:
                self.license_warning_text.setText(
                    f"Bản quyền sắp hết hạn ({remaining}). Vui lòng gia hạn để tiếp tục sử dụng.")
                self.license_warning.show()
            else:
                self.license_warning.hide()
        elif client and client.enabled:
            self.header_license.setText("Bản quyền · Chưa kích hoạt")
            self.header_license.setToolTip("Nhập license key để bắt đầu sử dụng.")
            self.header_license.setProperty("licenseState", "warning")
            self.license_warning.hide()
        else:
            self.header_license.setText("Bản quyền · Đang tắt")
            self.header_license.setToolTip("License đang tắt trong bản phát triển.")
            self.header_license.setProperty("licenseState", "error")
            self.license_warning.hide()
        self.header_license.style().unpolish(self.header_license); self.header_license.style().polish(self.header_license)
        self.header_license.update()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"toast") and self.toast.isVisible():
            self.toast.move(max(16,self.width()-self.toast.width()-24),max(16,self.height()-self.toast.height()-24))

    def set_latest_version(self, version, error=False):
        self.hub.set_latest_version(version, error)

    def show_launch_result(self,title,success,message):
        self.toast.show_message(title,success)
        self.hub.statusBar().showMessage(f"{message}: {title}.",3000)

    def keep_focus_visible(self,old,now):
        if now and self.scroll.isAncestorOf(now): self.scroll.ensureWidgetVisible(now,12,16)

    def eventFilter(self,watched,event):
        if watched is self.scroll.viewport() and event.type()==QEvent.Resize:
            columns=3 if event.size().width()>=1120 else 2 if event.size().width()>=620 else 1
            if columns!=self.grid_columns: self.grid_columns=columns; self.filter_tools()
        return super().eventFilter(watched,event)

    def filter_tools(self,*_):
        query=folded(self.search.text().strip()); visible=[]; columns=max(1,self.grid_columns)
        for group,(section,grid) in self.groups.items():
            while grid.count(): grid.takeAt(0)
            for column in range(3): grid.setColumnStretch(column,0)
            matching=[t for t in TOOLS if t[1]==group and self.category in ("all",group)
                      and all(word in folded(" ".join(t)) for word in query.split())]
            section.setVisible(bool(matching))
            for tool in TOOLS:
                if tool[1]==group: self.cards[tool[0]].setVisible(tool in matching)
            for index,tool in enumerate(matching):
                grid.addWidget(self.cards[tool[0]],index//columns,index%columns); grid.setColumnStretch(index%columns,1)
                visible.append(tool[0])
            # Recompute after re-showing a filtered section or changing grid columns.
            grid.invalidate(); section.layout().invalidate(); section.layout().activate()
            section.updateGeometry()
        self.count.setText(f"{len(visible)} / {len(TOOLS)} công cụ"); self.empty.setVisible(not visible)
        self.visible_tool_keys=visible
        controls=[self.search,*[self.hub.tool_buttons[key] for key in visible]]
        for before,after in zip(controls,controls[1:]): QWidget.setTabOrder(before,after)

    def navigate(self,key):
        self.nav_buttons[key].setChecked(True)
        if key=="help":
            self.pages.setCurrentIndex(1); return
        self.pages.setCurrentIndex(0); self.category=key
        self.heading.setText({"all":"Chọn công cụ. Bắt đầu công việc.","prepare":"Chuẩn bị hồ sơ, rõ ràng từng bước.","hpnet":"Làm việc với HPNet."}[key])
        self.filter_tools()

    def show_help(self): self.navigate("help")

    def focus_search(self):
        field=self.help_page.search if self.pages.currentIndex()==1 else self.search
        field.setFocus(); field.selectAll()

    def reset_search(self): self.search.clear(); self.navigate("all")
