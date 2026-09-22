# HPNet V2 design system

## Nguyên tắc

V2 dùng một ngôn ngữ cho launcher, các tool desktop, license và web: rõ ràng,
điềm tĩnh, ưu tiên công việc hồ sơ. Mỗi màn hình có một tiêu đề, một hành động
chính và một trạng thái dễ nhận biết. Không dùng neon, gradient nặng hoặc animation
ảnh hưởng năng suất.

## Token desktop

| Token | Sáng | Tối | Dùng cho |
| --- | --- | --- | --- |
| canvas | `#F5F7FB` | `#202124` | nền cửa sổ |
| surface | `#FFFFFF` | `#2B2D31` | card, form, table |
| text | `#172B42` | `#F2F4F7` | chữ chính |
| muted | `#53657A` | `#B8C0CC` | mô tả, metadata |
| primary | `#2458C5` | `#76A7FF` | action chính, focus |
| tint | `#EAF0FD` | `#263E73` | selected/info |
| border | `#DCE4EF` | `#4A505A` | đường viền |
| success | `#2E7D32` | `#6CCB7A` | hoàn tất |
| warning | `#C47A00` | `#E5B65A` | cần chú ý |
| error | `#C53D45` | `#FF8D98` | thất bại |

Typography: Segoe UI, body 10pt, caption 9pt, section 13pt, page title 22pt.
Spacing: 4/8/12/16/24px. Radius: 5/8/12px. Hit target tối thiểu 40px.

## Component contract

- `Primary`: hành động tiếp tục/xác nhận/tải xuống.
- `Secondary`: chọn file, xem chi tiết, mở hướng dẫn.
- `Danger`: xóa, reset, hủy; luôn có xác nhận.
- `Card`: nền surface, border token, title + description + trạng thái.
- `Table`: header tương phản, hàng xen kẽ nhẹ, tooltip cho tiêu đề dài.
- `Progress`: luôn có câu mô tả (`Đang kiểm tra…`, `Đang tải…`), không chỉ có
  spinner.
- `Toast`: xác nhận ngắn; lỗi đầy đủ nằm trong dialog/diagnostic.
- `Empty`: nói rõ tại sao trống và hành động tiếp theo.

## Trạng thái và copy

`Đang xử lý…` → `Đã hoàn tất.` → `Không thể xử lý. Thử lại hoặc mở chẩn đoán.`
Không đưa traceback lên màn hình chính. Dùng “Chi tiết kỹ thuật” cho log/error
code. Dùng “Bản quyền”, “Cập nhật”, “Cài đặt”, “Thử lại”, “Xác nhận”.

## Launcher shell

Header: thương hiệu + mô tả ngắn + hành động Bản quyền/Cập nhật/Hướng dẫn.
Nội dung: license status card, ô tìm kiếm, bộ lọc, grid card tool.
Footer/status bar: phiên bản, trạng thái kết nối, thông báo không phá layout.

## Accessibility và DPI

- Luôn đặt accessible name/description cho input và nút.
- Focus ring dùng primary, không chỉ dựa vào màu hover.
- Không cố định chiều rộng khiến text tiếng Việt bị cắt.
- Kiểm tra 100/125/150% DPI và 1366×768/1920×1080.
- Tôn trọng `prefers-reduced-motion` ở web và không dùng animation bắt buộc ở
  desktop.

## Phạm vi migration

`src/launcher_ui/theme.py` là nguồn token desktop. `src/launcher_ui/components.py`
chứa lớp polish chung cho nút, input và bảng; các tool chỉ gọi helper này sau khi
khởi tạo widget. Stylesheet chuyên biệt của Excel Builder/Mẫu 22 vẫn được giữ
cho các control đặc thù, không copy lại business logic.
`server/static/site.css` và `admin.css` giữ token CSS tương ứng. Mỗi phase chỉ
đổi presentation, chạy regression tests trước khi chuyển tool tiếp theo.
