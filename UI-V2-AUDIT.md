# UI V2 audit

## Phạm vi và nguyên tắc

Đây là audit giao diện, không thay đổi hợp đồng API, dữ liệu đầu vào/đầu ra hoặc
logic xử lý hồ sơ. Các thay đổi V2 chỉ đi qua lớp presentation và giữ nguyên
callback/service hiện có.

## Kiến trúc UI hiện tại

| Khu vực | Framework | Điểm vào | Trạng thái |
| --- | --- | --- | --- |
| Launcher | PySide6/Qt | `src/launcher.py`, `src/launcher_ui/view.py` | V2 phase 1: app header, quick actions, license status card, theme/search/card states |
| License | PySide6/Qt | `src/license_ui.py`, `src/license_client.py` | V2 phase 1: dialog hierarchy, Vietnamese copy, primary action, shared tokens |
| Update/repair | PySide6/Qt | `src/auto_update.py`, `src/update_diagnostics.py`, `src/updater_bootstrapper.py` | Logic staged/rollback đã giữ nguyên; UX tiến độ/lỗi nằm ở launcher |
| VBDLIS Excel Builder | PySide6/Qt | `src/tools/vbdlis_excel_builder/ui/` | V2 component polish đã áp dụng; stylesheet chuyên biệt giữ lại cho table/mapping |
| Mẫu 22/TBXN | PySide6/Qt | `src/tools/notice_builder/ui.py`, `presentation.py` | V2 component polish đã áp dụng; sidebar bước và presentation giữ nguyên |
| Chuẩn hóa dữ liệu | PySide6/Qt | `src/tools/data_normalizer/ui.py` | Source retained; excluded from unified launcher releases |
| Thửa trùng | PySide6/Qt | `src/tools/duplicate_parcel/ui.py` | V2 theme + button/input/table polish |
| Đối soát VBDLIS | PySide6/Qt | `src/tools/vbdlis_validation/ui.py` | V2 theme + component polish, giữ nguyên mapping/service |
| Tạo hồ sơ Word | PySide6/Qt | `src/tools/hpnet_file_generator/ui/main_window.py` | V2 theme + component polish |
| PDF đã ký | PySide6/Qt | `src/tools/signed_pdf_cleaner/ui/main_window.py` | V2 theme + component polish, giữ nguyên confirmation |
| HPNet Downloader/Upload/Approve | PowerShell/Node executable | `src/nodes_tools/*` | Cửa sổ ngoài; giữ nguyên workflow, chỉ chuẩn hóa launcher copy/trạng thái |
| Admin Account Tool | PySide6/Qt | `src/admin_account_tool.py` | V2 component polish; giữ nguyên HTTPS/SUPER_ADMIN flow |
| Web public | FastAPI + Jinja + CSS | `server/app/public_routes.py`, `server/templates/public/`, `server/static/site.css` | Có responsive design; cần chia sẻ token và trạng thái mua hàng |
| Web admin | FastAPI + Jinja + CSS | `server/app/admin_routes.py`, `server/templates/`, `server/static/admin.css` | Đủ key/payment/update management; cần hierarchy, filter và feedback nhất quán |

## UI surface inventory

- Launcher: danh mục công cụ, tìm kiếm, hướng dẫn, theme, trạng thái bản quyền,
  phiên bản, update, repair, toast và status bar.
- License: trạng thái online/offline, thời hạn, seat/HWID, nhập key, loading,
  lỗi xác minh, retry.
- Update: kiểm tra, tải, progress, checksum/signature, cài đặt ngoài tiến trình,
  rollback, mandatory update, repair và diagnostic bundle.
- Tool windows: form chọn file, combo/sheet, preview table, progress worker,
  success/error message, export/save dialogs.
- Web: home/download/support/changelog/buy/payment; admin login, dashboard,
  licenses, payments, releases, support settings.

## V1 visual debt

1. Một số cửa sổ dùng stylesheet riêng với màu xanh/navy khác nhau.
2. Một số nút còn viết hoa toàn bộ hoặc dùng từ kỹ thuật (`License`, `Utility`).
3. Lỗi chính vẫn có thể hiển thị exception thô; chi tiết kỹ thuật chưa tách khỏi
   thông báo dành cho người dùng.
4. Bảng lớn chưa có toolbar/filter/empty state chung.
5. Header launcher đang dồn nhiều hành động vào status bar.
6. Dialog license còn dạng form phẳng, chưa có trạng thái nổi bật và hướng dẫn
   kích hoạt dễ đọc.

## Tiến độ và lộ trình V2

1. **Hoàn thành phase 1:** token/theme desktop, app shell launcher, license card,
   license dialog, focus states và web/admin interaction polish.
2. Token bridge sâu hơn cho các selector chuyên biệt của Excel Builder/Mẫu 22.
3. Chuẩn hóa dialog, progress, table và error/empty states còn lại.
4. Đồng bộ public/admin CSS theo token web ở các trang legacy.
5. Chụp baseline/V2 ở 1366×768 và 1920×1080; kiểm tra DPI 100/125/150%.

## Tiêu chí kiểm thử

- Không mất routing tool, license validation, payment, updater, rollback hoặc
  file output.
- Không có scroll ngang ở 1366×768; text tiếng Việt dài được wrap.
- Tab order đi theo thứ tự đọc; mọi nút có accessible name.
- Dark mode không làm popup/combo thành nền đen khó đọc.
- Lỗi người dùng thấy được bằng tiếng Việt; log kỹ thuật vẫn giữ trong file log.
