/**
 * Contextual "?" field help texts ported from original repo (commit dd18fed, help_texts.py).
 */
export const FIELD_HELP = {
  excelSource:
    "Tệp Excel (.xlsx) chứa danh sách hộ và thửa. Phần mềm chỉ đọc, không sửa tệp gốc (nên đóng tệp trong Excel trước khi chọn).",
  sheetName: "Trang tính (sheet) chứa bảng dữ liệu hộ và thửa cần xử lý.",
  headerRow:
    "Số dòng (ở lề trái Excel) chứa tên cột tiêu đề, không phải dòng dữ liệu đầu tiên. Ví dụ tên cột ở dòng 5 thì nhập 5.",
  headerRow2:
    "Dòng tiêu đề thứ hai khi bảng có tiêu đề 2 tầng có ô gộp (ví dụ dòng 1 «Bản đồ địa chính», dòng 2 «Số tờ», «Số thửa»). Bỏ trống nếu tiêu đề chỉ có 1 dòng.",
  // Duplicate parcel
  dupClearRange:
    "Khoảng cột sẽ bị xóa nội dung ở các dòng thửa trùng khi xác nhận làm sạch. Các cột ngoài khoảng này và dòng «TỔNG DT» được giữ nguyên.",
  dupStartRow: "Dòng dữ liệu đầu tiên ngay dưới tiêu đề. Ví dụ tiêu đề ở dòng 3 thì nhập 4.",
  // VBDLIS Excel Builder
  vbdlisProfile:
    "Bộ thông số đã lưu cho từng xã/đợt hồ sơ. Chọn cấu hình trước khi kiểm tra; bấm Lưu sau khi sửa để tái sử dụng.",
  vbdlisCommuneCode:
    "Mã đơn vị hành chính cấp xã gồm 5 chữ số theo VBDLIS (ví dụ 10930). Dùng cho Mục 2 và tên tài liệu khi thửa chưa có GCN.",
  vbdlisHouseholdMode:
    "Bật khi dòng có STT bắt đầu một hộ mới và các dòng STT trống bên dưới là thành viên của hộ đó.",
  vbdlisKeepRefSheets:
    "Mặc định tắt để xóa các trang tính tham chiếu phụ trong file kết quả theo đúng quy định upload VBDLIS.",
  // Notice Builder (TBXN)
  noticeStt:
    "Cột số thứ tự hộ. Khi ô STT gộp nhiều dòng (ví dụ A2:A5), mọi thửa trong ô gộp đứng tên Chủ hộ ở dòng đầu; dòng thửa nằm ngoài ô gộp mà không có STT riêng sẽ được báo lỗi.",
  noticeFallback:
    "Cột số thửa dự phòng chỉ dùng khi ô Số thửa chính của dòng đó trống. Chọn «Không dùng» nếu không cần.",
  noticeNumberMode:
    "Số bắt đầu: cấp liên tục tăng dần. Danh sách số: chỉ dùng các số bạn nhập (ví dụ 397-398,401-410) và hỗ trợ gán ngày riêng theo từng nhóm số.",
  noticeContinueAfterList:
    "Khi hết danh sách số mà vẫn còn thửa, tự cấp tiếp từ Số tiếp nối (phải lớn hơn mọi số đã khai báo).",
  // Registration Builder (DDK)
  ddkMerged:
    "Tạo thêm một tệp Word gộp toàn bộ các đơn nối tiếp nhau (ví dụ don_dang_ky_gop.docx) để tiện in hàng loạt.",
  // File Generator
  renameSecondaryKey:
    "Cột phụ (ví dụ STT) dùng để phân biệt khi có nhiều hộ trùng họ tên. Để trống nếu không cần.",
  // HPNet Upload
  uploadSkipExisting:
    "Quét toàn bộ dự thảo trên HPNet và bỏ qua các thửa trùng mã ĐVHC, số tờ, số thửa và hậu tố (CHUACOGIAY/CHUACAPGIAY_<mã ĐVHC>_<tờ>_<thửa>-<hậu tố>).",
  uploadReuploadModified:
    "Với các file không theo mẫu tên thửa, chỉ tự động tải lại khi thời gian sửa file trên máy mới hơn thời gian tạo trên HPNet.",
  uploadDryRun:
    "Chỉ kiểm tra và ghi nhật ký SẼ UP / BỎ QUA mà không thực sự tải tệp lên HPNet.",
  // HPNet Downloader
  dlScope:
    "«Theo bộ lọc» chỉ tải văn bản thỏa điều kiện trích yếu/số/ngày; «Toàn bộ văn bản thấy» tải toàn bộ danh sách Văn bản đi hiển thị.",
  dlFolderMode:
    "«Một thư mục»: lưu chung. «Theo từng trích yếu»: tự tạo thư mục con theo từng trích yếu. «Thư mục riêng»: gán thư mục cụ thể cho từng trích yếu.",
  dlSplitLimit:
    "Tự chia sang thư mục con đánh số _001, _002… khi số tệp trong mỗi thư mục đạt giới hạn này.",
  // PDF Cleaner
  cleanerTargetMode:
    "Chọn dọn cặp tệp gốc + tệp đã ký, chỉ đổi tên tệp ký đơn độc (bỏ hậu tố), hoặc xử lý cả hai.",
  cleanerSuffixes:
    "Hậu tố của tệp cũ cần xóa (ví dụ .pdf) và tệp đã ký cần giữ lại (ví dụ .signed.pdf, .ldsigned.pdf). Nhiều hậu tố cách nhau bằng dấu phẩy.",
  // VBDLIS Validation
  valMode:
    "«Đối soát đầy đủ» so chéo Excel nguồn + Excel upload + PDF. «Chỉ kiểm tra VBDLIS & PDF» dùng khi không có Excel nguồn.",
  valSharedFolder:
    "Bật khi TBXN và DDK nằm chung một thư mục; phần mềm tự phân biệt theo hậu tố -TBXN / -DDK.",
  valExportRange:
    "Khoảng cột của Excel upload được giữ lại trong các file kết quả tách (ví dụ từ A đến AZ).",
} as const;
