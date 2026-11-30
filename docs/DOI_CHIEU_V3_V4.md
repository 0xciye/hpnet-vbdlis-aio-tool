# Đối chiếu công cụ nghiệp vụ v3.0.1 và v4.0.1

Ngày kiểm tra: 30/11/2026.

Bản chuẩn đối chiếu là [v3.0.1 trên GitHub](https://github.com/0xciye/hpnet-vbdlis-aio-tool/tree/v3.0.1), commit `d74cfe44dd0dea9db610a8aed388cef8ff9b89e2`. Bản v4 trước khi sửa ở commit `8bbfaee8141c61db0d326f256bf729c220d69f8b`.

Phạm vi là toàn bộ 10 công cụ nghiệp vụ trong launcher. Người dùng xác nhận không khôi phục mô-đun chuẩn hóa họ tên, license và cập nhật tự động. Các chức năng máy chủ không được sửa trong đợt này.

## Kết quả theo công cụ

| Công cụ | Chức năng đã đối chiếu | Kết quả và phần bổ sung |
| --- | --- | --- |
| Kiểm tra thửa trùng | Nhóm hộ, chuẩn hóa tờ/thửa, dòng tổng, trùng hoàn toàn và xung đột, chọn dòng xử lý, sao lưu, ô gộp, báo cáo 5 sheet | Giữ luồng có sẵn. Kiểm thử quét và thực thi có sao lưu, bảo toàn dòng tổng và ô gộp. |
| Chuẩn bị VBDLIS | Schema 61 trường, cấu hình, quy tắc từng trường, 5 thành viên × 10 thửa, ngày/CCCD/giới tính, tài liệu TBXN/DDK, sheet tham chiếu, thửa trùng/xung đột | Bổ sung tiêu đề nguồn hai tầng, lựa chọn dừng khi có thửa xung đột, hủy kết quả cũ khi đổi đầu vào. Công thức nguồn thiếu kết quả được báo lỗi thay vì dùng như dữ liệu người dân. |
| TBXN Mẫu 22 và Cẩm Giang | Ranh giới STT/ô gộp, chủ hộ và thành viên, 2 cột thửa dự phòng, phạm vi dòng, kiểm tra CCCD, xứ đồng và địa chỉ, mẫu tùy chỉnh, bảng thành viên, cấp số liên tiếp/danh sách/nhóm ngày, chấm hoặc trống, xem trước và xuất nhật ký | Bổ sung các ô địa chỉ; bắt buộc mã xã 5 số; kiểm tra ngày, diện tích, cột trùng/cột vượt bảng; đọc cấu hình trường bắt buộc riêng từng mẫu; fallback tên thôn; sửa mặc định nguồn gốc/cơ quan thuế/đơn vị lưu; thêm 5 trường nội dung tùy chọn và lưu/nạp cấu hình. |
| Kiểm tra trước khi xuất TBXN | Excel/mẫu thay đổi, cấu hình sau xem trước, file xem trước bị sửa, trùng tên đích | Dấu xác nhận bao gồm toàn bộ bản ghi, cấu hình, địa chỉ, tiền/hậu tố, mẫu và giá trị pháp lý. Kiểm tra dấu băm của file xem trước. Xuất file bằng cơ chế không ghi đè; nhật ký lần chạy sau có tên riêng. |
| DDK Mẫu 21 | Mẫu mặc định/tùy chỉnh, đọc trường, gán trường, nhận diện cột, kế thừa dữ liệu trong hộ, ngày sinh/CCCD/diện tích, xuất riêng/gộp và nhật ký | Bổ sung giới hạn dòng kết thúc; nhận diện tiêu đề hai tầng, ưu tiên thửa mới/diện tích theo bản đồ; không lấy CCCD/ngày sinh từ hộ trước; buộc có dữ liệu bắt buộc; phải xem trước trước khi xuất; thêm cấu hình lưu/nạp; tự thêm hậu tố số khi file đã tồn tại. |
| Đặt tên hồ sơ | Tên + STT, bỏ dấu và phần tên scan, tên trùng, gợi ý tên gần giống, thửa nối tiếp, thư mục con, mẫu tên, đa hậu tố, file trùng | Bổ sung tiêu đề hai tầng, nhiều hậu tố trong một lượt, dòng tờ/thửa lỗi được hiển thị, bỏ dòng ghi chú không phải người; cho chọn sao chép các nguồn tranh chấp vào đường dẫn riêng dưới `CONFLICT`; lưu/nạp cấu hình; hủy kế hoạch khi đổi đầu vào. |
| Upload dự thảo | Nhiều thư mục/trích yếu, người duyệt, chống trùng tên và khóa mã xã+tờ+thửa+hậu tố, ledger theo nội dung file, tải lại file mới sửa, ép tải, chạy kiểm tra, xác minh sau khi gửi, dừng/hủy | Giữ luồng và kiểm thử worker có sẵn; bổ sung nhật ký TXT và CSV UTF-8 cho cả thành công/lỗi/hủy, có nút mở nhật ký. Không thực hiện upload thật trong đợt kiểm tra. |
| Duyệt dự thảo | Lọc trích yếu/người trình/trạng thái, quét, chọn, đối chiếu bản ghi hiện tại, chọn đúng người nhận, xác nhận trạng thái đã đổi, tránh bấm lặp | Bỏ hành vi ngầm duyệt tất cả khi tập ID rỗng. Chỉ nhận danh sách đã chọn kèm ảnh chụp dữ liệu lần quét; bỏ văn bản đã đổi trích yếu/trạng thái/ngày tạo. Đổi điều kiện/người nhận hủy danh sách cũ. Bổ sung TXT/CSV và nút mở. Không chuyển duyệt thật trong đợt kiểm tra. |
| Tải PDF | Văn bản đi, phạm vi, đã đọc/chưa đọc, nhiều trích yếu, số/ký hiệu/ngày, mã xã và hậu tố, thư mục chung/theo trích yếu/tùy chọn, chia thư mục, CSV đối soát, phân trang động | Giữ triển khai có sẵn; đối chiếu bộ lọc, phân thư mục và kiểm thử chống trùng/phân trang trong worker. Không tải hồ sơ thật từ HPNet trong đợt kiểm tra. |
| Làm sạch PDF | Cặp bản cũ/bản ký, bản ký đơn độc, nhiều hậu tố/lặp hậu tố, đích giữ tên gốc, quét thư mục con, xác thực chữ ký, chọn thao tác, Thùng rác | Giữ triển khai có sẵn. Kiểm thử hậu tố phức tạp, chống dùng chữ ký giả, không thao tác ngoài thư mục/file PDF được phép. |
| Đối soát upload VBDLIS | Có/không Excel nguồn, tiêu đề hai tầng, chủ hộ/thành viên, quét tài liệu đệ quy, tên tệp chuẩn, trùng/thiếu tài liệu, chữ ký hỏng/chưa ký, AX, 4 nhóm Excel và thư mục tài liệu cần xử lý | Giữ triển khai có sẵn. Chạy ma trận phân loại và luồng liên thông VBDLIS → TBXN/DDK → đổi tên → PDF → đối soát. Bổ sung fixture có chữ ký RSA thật và kiểm thử sửa nội dung sau ký. |

## Kiểm chứng đã thực hiện

- 35 kiểm thử Rust, chạy toàn bộ thư viện thành công. Bao gồm các ca mới về mã xã, chữ ký xác nhận, sửa file xem trước, không ghi đè TBXN, không kế thừa CCCD giữa hộ, giới hạn dòng DDK, tên DDK không trùng, đa hậu tố/thư mục `CONFLICT`, công thức thiếu cache, số 0 đầu của CCCD và PDF RSA thật.
- 14 kiểm thử JavaScript/TypeScript: 2 giao diện, 10 worker có sẵn, 2 ca xác nhận danh sách duyệt và nhật ký khi hoàn tất/hủy.
- TypeScript của giao diện và worker đều kiểm tra thành công; Vite và worker bundle đều build thành công.
- `scripts/verify-parity-ui.mjs`: thao tác cả 10 màn hình; kiểm tra thay đổi địa chỉ/phạm vi/kế hoạch làm mất xác nhận cũ; kiểm tra danh sách duyệt rỗng và nút mở nhật ký; ảnh sáng/tối ở chiều rộng 1080 và 1360 px; không có lỗi JavaScript. Backend trong lượt này được mô phỏng.
- `scripts/verify-native-package.mjs`: chạy trên EXE Portable thật, không giả lập backend. Đọc được cấu hình `10930`, schema 61 trường và mẫu DDK 11 trường; thực hiện đọc Excel → xem trước → xuất TBXN; xuất DDK riêng và gộp; đổi tên một nguồn sang hai hậu tố; xác minh chữ ký RSA thật. Dữ liệu đầu vào là mẫu kiểm thử được ghi rõ, không phải hồ sơ người dân.
- Bộ Portable kèm Node, worker, Playwright, các mẫu Word/Excel, cấu hình và hướng dẫn. Bộ cài NSIS và Portable ZIP đã build; có SHA-256 trong `release/SHA256SUMS.txt`.
- `scripts/verify-bundled-runtime.mjs`: Node đi kèm chạy được RPC `ping` của worker; Playwright đi kèm mở và đóng được phiên trình duyệt trắng ở chế độ kiểm thử không hiện cửa sổ. Không phụ thuộc Node cài trên máy để chạy lượt này.

Kết quả máy và ảnh kiểm tra nằm dưới `output/parity-ui` và `output/native-package-smoke` (không đưa dữ liệu kiểm thử vào bản phân phối).

## Giới hạn kiểm chứng

Chưa đăng nhập HPNet để upload, chuyển duyệt hoặc tải hồ sơ thật. Các nhánh này đã được rà mã nguồn, kiểm thử worker và kiểm tra giao diện, nhưng chưa xác nhận đầu cuối trên tài khoản đang hoạt động. Không coi việc có kiểm thử là bằng chứng rằng mọi biến thể dữ liệu hoặc thay đổi của cổng HPNet đều đã được bao phủ.

Fixture chữ ký chỉ chứng minh việc kiểm tra toàn vẹn RSA/SHA-256 và phát hiện sửa nội dung. Đây không phải xác nhận pháp lý về chứng thư hoặc chuỗi tin cậy của chữ ký bên ngoài.

## Chạy lại

```powershell
npm test
cargo test --manifest-path src-tauri/Cargo.toml --lib
node scripts/verify-parity-ui.mjs
powershell -ExecutionPolicy Bypass -File scripts/build-release.ps1 -CopyPortableToDesktop
```

Kiểm tra giao diện cần Vite đang chạy tại cổng 5194 hoặc đặt `PARITY_UI_URL`. Kiểm tra EXE cần khởi chạy bản Portable với WebView2 có cổng gỡ lỗi cục bộ và đặt `PARITY_NATIVE_CDP` nếu dùng cổng khác. `scripts/create-signature-fixture.py` chỉ dùng để tạo lại fixture tổng hợp, không lưu khóa riêng và không phải phụ thuộc của bản Portable.

## Cổng kiểm tra giao diện

- PASS, chức năng: kiểm tra thao tác TBXN, DDK, đổi tên và duyệt theo các ca ghi ở trên; 10 màn hình mở được, không có lỗi JavaScript.
- PASS, bố cục phần bổ sung: đã xem ảnh địa chỉ TBXN ở cả hai giao diện, 1080 và 1360 px; không có tràn ngang ở các ca này.
- PASS, giữ hướng thiết kế: các trường mới dùng nhãn tiếng Việt, màu/chữ/ô nhập hiện có; không thêm tài nguyên hình ảnh, số liệu tiếp thị hoặc trang điều hướng mới.
- PASS, bản chạy: bản Portable thật đã xuất và kiểm tra được tài liệu bằng backend Rust đóng gói.
