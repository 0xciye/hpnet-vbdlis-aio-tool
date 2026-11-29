# DESIGN.md — Archival Registry Workstation

## Hướng thẩm mỹ (Visual Direction)
Lấy cảm hứng từ **sổ địa chính & con dấu hành chính Việt Nam**: rõ ràng, điềm tĩnh, dứt khoát như giấy hồ sơ lưu trữ và mực đỏ dấu tròn — tuyệt đối tránh giao diện tối màu mặc định kiểu dashboard công nghệ chung chung (`slate-950` + `sky-500`), tránh thẻ lồng thẻ và tránh thuật ngữ kỹ thuật lọt ra giao diện người dùng.

## Bảng màu (Palette — 2 Core Neutrals + 1 Accent)
### Giao diện Sáng (Mặc định — Giấy lưu trữ ấm)
- `--bg-canvas`: `#F7F5F0` (nền giấy ấm nhẹ, dịu mắt khi làm việc cả ngày)
- `--bg-surface`: `#FFFFFF` (vùng nhập liệu và bảng số liệu)
- `--bg-subtle`: `#EFECE4` (thanh tiêu đề bảng, vùng phụ)
- `--border`: `#E2DDD0` / `--border-strong`: `#C8C0AE` (đường kẻ mảnh `1px`, không dùng bóng đổ nặng)
- `--text-primary`: `#1C1917` (mực đen ấm)
- `--text-secondary`: `#57534E` (ghi chú, nhãn phụ)
- `--text-muted`: `#78716C`

### Giao diện Tối (Tùy chọn qua nút chuyển Sáng/Tối — Đá phiến ấm)
- `--bg-canvas`: `#141311`
- `--bg-surface`: `#1C1A17`
- `--bg-subtle`: `#26231F`
- `--border`: `#2F2B25` / `--border-strong`: `#443E35`
- `--text-primary`: `#F2EFE9`
- `--text-secondary`: `#A8A29E`
- `--text-muted`: `#78716C`

### Màu nhấn duy nhất (Deliberate Accent — Đỏ son con dấu)
- `--accent`: `#B91C1C` (hover `#991B1B`, light tint `#B91C1C14`) — chỉ dùng cho **nút xác nhận/thực thi chính** và **vạch đánh dấu mục đang chọn ở thanh bên**.
- Trạng thái ngữ nghĩa chỉ dùng cho kết quả kiểm tra thực tế:
  - Hợp lệ / Thành công: `#15803D` (dark `#4ADE80`)
  - Cảnh báo: `#B45309` (dark `#FBBF24`)
  - Lỗi / Từ chối: `#B91C1C` (dark `#F87171`)

## Kiểu chữ & Nhịp bố cục
- **Font:** Self-hosted `Be Vietnam Pro` (400, 500, 600, 700) — hiển thị chuẩn dấu tiếng Việt.
- **Bảng & Số liệu:** Bắt buộc `font-variant-numeric: tabular-nums` cho cột dòng, số tờ, số thửa, diện tích, CCCD.
- **Cấu trúc phẳng:** Chia khối bằng đường kẻ `1px` và khoảng trống rõ ràng thay vì bo tròn lớn hay lồng card trong card.
- **Ngôn ngữ giao diện:** 100% tiếng Việt tự nhiên, súc tích; không hiển thị tên framework/ngôn ngữ lập trình hay từ khóa kỹ thuật (`PII-Safe`, `Dry-run`, `Sidecar`, `Ephemeral`) trên nhãn UI.
