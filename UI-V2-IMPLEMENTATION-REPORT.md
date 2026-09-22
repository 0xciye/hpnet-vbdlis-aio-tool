# UI V2 implementation report

## Đã hoàn thành

- Shared desktop tokens và component polish tại `src/launcher_ui/theme.py` và
  `src/launcher_ui/components.py`.
- Launcher app shell: header, quick actions, license status card, dark mode,
  search/filter, card feedback và status bar.
- License dialog: hierarchy, copy tiếng Việt, primary action, trạng thái online/
  offline, giữ nguyên worker và lease validation.
- Component polish cho Excel Builder, Mẫu 22, VBDLIS validator, chuẩn hóa dữ liệu,
  thửa trùng, tạo Word, PDF cleaner và Admin Account Tool.
- Web public/admin: focus state, hover/active state, reduced motion và table/card
  hierarchy.
- Audit/design-system docs và ảnh kiểm tra 1366×768, 1920×1080.

## Bảo toàn chức năng

Không thay đổi service, API, database, SePay, license/device/HWID, update manifest,
checksum/signature, staged install, rollback, file processing hoặc output format.

## Kiểm thử

- Full regression với `--import-mode=importlib`: **579 passed, 4 skipped, 108
  subtests passed**.
- UI launcher/license/V2 shell: **40 passed**.
- Tool UI suites: **233 passed, 2 skipped**.
- Syntax check và `git diff --check`: đạt.

## V1 còn lại

Excel Builder và Mẫu 22 vẫn giữ các selector đặc thù cho bảng/mapping/stepper;
chúng đã dùng component polish chung nhưng chưa xoá stylesheet chuyên biệt vì có
nguy cơ làm thay đổi layout và thao tác hiện hành. Đây là phần duy nhất còn lại
nếu muốn loại bỏ hoàn toàn visual debt cũ.

## Cách kiểm tra nhanh

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
$env:PYTHONPATH = "src;server"
.\.venv\Scripts\python.exe -m pytest tests server/tests src/tools/notice_builder/tests `
  src/tools/signed_pdf_cleaner/tests src/tools/vbdlis_excel_builder/tests `
  src/tools/vbdlis_validation/tests src/tools/hpnet_file_generator/tests `
  -q --import-mode=importlib
```
