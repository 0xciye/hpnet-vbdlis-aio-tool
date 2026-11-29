# PRODUCT.md — HPNET & VBDLIS Suite v4.0

## Người dùng & Bối cảnh
- **Người dùng chính:** Cán bộ địa chính cấp xã/phường và chuyên viên văn phòng đăng ký đất đai tại Việt Nam.
- **Môi trường làm việc:** Máy tính Windows dùng lâu trong giờ hành chính, xử lý hàng trăm thửa đất/hộ dân từ Excel, sinh mẫu thông báo Word, thao tác trên cổng HPNet (đăng nhập VNeID) và đối soát tệp PDF chữ ký số trước khi nộp VBDLIS.
- **Chế độ bề mặt (Surface Mode):** **Operate** (bàn làm việc tác nghiệp chính xác). Ưu tiên sự rõ ràng, nhịp kiểm tra – xác nhận (Preview → Confirm), số liệu bảng biểu thẳng hàng (`tabular-nums`), trạng thái tiến trình trung thực và câu chữ tiếng Việt tự nhiên.

## Luồng nghiệp vụ 4 giai đoạn
1. **Chuẩn hóa dữ liệu:** Kiểm tra thửa đất trùng, chuẩn bị hồ sơ Excel 61 cột VBDLIS.
2. **Sinh hồ sơ hàng loạt:** Tạo TBXN (Mẫu 22 / Cẩm Giang), Tạo DDK (Mẫu 21), Đặt tên hồ sơ tự động.
3. **Thao tác HPNet (VNeID):** Upload Dự Thảo, Duyệt Dự Thảo, PDF Downloader — luôn mở trình duyệt trắng, không lưu phiên VNeID.
4. **Hậu kiểm & Đối soát:** Làm sạch tệp PDF đã ký, đối soát chéo Excel nguồn / Excel VBDLIS / chữ ký số PDF.
