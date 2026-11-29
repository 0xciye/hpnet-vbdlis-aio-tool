# HPNET & VBDLIS Suite v4.0

Bộ công cụ desktop hợp nhất (Windows 64-bit) viết lại hoàn toàn trên **Rust + Tauri v2 + React 19 + TypeScript + Playwright sidecar**, giúp xử lý trọn chu trình hồ sơ đất đai VBDLIS và tự động hóa tác vụ trên cổng HPNet.

> - **Không cần cài Python hay Node.js** — bản cài đặt (`-setup.exe`) và bản Portable đã đóng gói sẵn runtime tối giản.
> - **Không còn thư mục `_internal`**, không quảng cáo, không hệ thống license/tự động tải mã từ xa.
> - **Phiên trình duyệt trắng (ephemeral)** — không lưu cookie/mật khẩu/phiên đăng nhập VNeID trên ổ cứng.
> - **Tích hợp đầy đủ 10 công cụ nghiệp vụ** chia theo 4 chặng liền mạch, hỗ trợ Light / Dark / System theme và dấu `?` giải thích ngữ cảnh trên các trường nhập liệu.

---

## 10 công cụ theo 4 chặng nghiệp vụ

### Chặng 1 — Chuẩn hóa dữ liệu nguồn
1. **Kiểm tra thửa đất trùng**: Quét trùng theo `(Số tờ, Số thửa)`, nhận diện ranh giới hộ, bảo toàn dòng `TỔNG DT`, sao lưu bản gốc trước khi dọn sạch và xuất báo cáo Excel 5 sheet.
2. **Chuẩn bị hồ sơ VBDLIS**: Ánh xạ 61 trường chuẩn biểu mẫu VBDLIS, quản lý cấu hình (Profiles) theo từng xã, tách/xóa sheet tham chiếu phụ, tự suy ra giới tính từ CCCD 12 số, đồng bộ xử lý thửa lặp/xung đột giữa các hộ với công cụ TBXN.

### Chặng 2 — Sinh hồ sơ Word & đặt tên chuẩn
3. **Tạo Thông báo xác nhận (Mẫu 22 & Mẫu Cẩm Giang)**: Hỗ trợ tiêu đề 2 tầng, ràng buộc ranh giới hộ theo ô STT gộp dọc, 2 cột thửa dự phòng, cấp số liên tục hoặc theo danh sách số kèm ngày riêng từng nhóm, bắt buộc xem trước bản Word mẫu trước khi xuất hàng loạt.
4. **Tạo Đơn đăng ký đất đai (Mẫu số 21)**: Tự nhận diện cột từ Excel, xuất từng file riêng theo từng thửa và/hoặc gộp thành một file `don_dang_ky_gop.docx` để in hàng loạt.
5. **Đặt tên hồ sơ tự động**: Đối chiếu họ tên + STT từ Excel với tệp PDF/Word nguồn để sao chép sang chuẩn `CHUACOGIAY_<Mã ĐVHC>_<Tờ>_<Thửa>-<Hậu tố>.pdf`, phát hiện mơ hồ/xung đột tên.

### Chặng 3 — Tự động hóa cổng HPNet
6. **Upload Dự Thảo**: Tải nhiều thư mục dự thảo (chung hoặc riêng trích yếu), chống trùng theo đầy đủ `(Mã ĐVHC, Số tờ, Số thửa, Hậu tố)`, hỗ trợ tải lại file mới chỉnh sửa, chế độ kiểm tra khô (`dryRun`) và quản lý cấu hình theo đợt.
7. **Duyệt Dự Thảo**: Quét danh sách dự thảo đang trình theo cụm từ trích yếu/người trình, chọn từng hồ sơ trong bảng xem trước rồi mới xác nhận chuyển duyệt.
8. **PDF Downloader**: Lọc theo phạm vi, trạng thái đọc, nhiều trích yếu, dải số, ký hiệu, ngày ban hành; phân trang chống lặp khi danh sách HPNet tăng trong lúc quét; lưu chung, theo từng trích yếu hoặc thư mục riêng + tự chia thư mục con theo giới hạn và xuất sẵn 2 file CSV đối soát (UTF-8 BOM).

### Chặng 4 — Hậu kiểm VBDLIS & Chữ ký số
9. **Làm sạch tệp PDF**: Dọn cặp tệp chưa ký + đã ký hoặc đổi tên tệp ký đơn độc với nhiều hậu tố (`.signed, .ldsigned`), xác thực cấu trúc chữ ký số nhúng và đưa bản cũ vào Recycle Bin.
10. **Đối soát upload VBDLIS & Chữ ký số**: Hỗ trợ đối soát đầy đủ (Excel nguồn + Excel upload + PDF) hoặc chỉ kiểm tra VBDLIS & PDF, đọc tiêu đề 2 tầng, kiểm tra cột AX và chữ ký PKCS#7 ByteRange, xuất bộ 4 file Excel phân loại (`READY_TO_UPLOAD`, `NEED_SIGNATURE`, `MISSING_OR_INVALID`, `DOCUMENT_COMPLETE`) cùng thư mục `DOCUMENT_ACTIONS/`.

---

## Cài đặt & Sử dụng (Windows 10/11 64-bit)

Tải từ trang [GitHub Releases](https://github.com/0xciye/hpnet-vbdlis-aio-tool/releases):

- **Bản cài đặt chuẩn**: Chạy `HPNET VBDLIS Suite_4.0.0_x64-setup.exe`.
- **Bản Portable (không cần cài)**: Giải nén `HPNET-VBDLIS-Suite-v4.0.0-Portable.zip` ra một thư mục riêng rồi chạy `hpnet-vbdlis-suite.exe`.

**Yêu cầu máy tính**:
- Windows 10 hoặc Windows 11 (64-bit), có sẵn Microsoft Edge WebView2 (mặc định có trên Windows 10/11).
- Một trình duyệt bất kỳ (Edge, Chrome, Cốc Cốc, Brave, Firefox…) cho các tác vụ HPNet.

---

## Phát triển, Kiểm thử & Đóng gói từ mã nguồn

Yêu cầu môi trường build: **Node.js 20+** và **Rust (stable MSVC)**.

```powershell
# 1. Cài đặt dependencies
npm install
npm --prefix hpnet-worker install

# 2. Chạy toàn bộ test (Worker + Frontend + Rust)
npm --prefix hpnet-worker test
npm test
cargo test --manifest-path src-tauri/Cargo.toml

# 3. Build bộ cài đặt NSIS + Portable ZIP + SHA256SUMS.txt
powershell -ExecutionPolicy Bypass -File scripts/build-release.ps1
```

Sản phẩm sau khi build nằm tại thư mục `release/`:
- `HPNET VBDLIS Suite_4.0.0_x64-setup.exe`
- `HPNET-VBDLIS-Suite-v4.0.0-Portable.zip`
- `SHA256SUMS.txt`
