"""Explanations behind the "?" markers, keyed by the label text users see.

Keys are matched after removing "*" and a trailing colon, ignoring case; "|"
separates spellings of a label that changes with a mode. Each
text says what to enter, gives an example and names the common mistake.
"""

NOTICE = {
    # Bước 1 — Chọn file
    "Excel nguồn": "File Excel (.xlsx) chứa danh sách hộ và thửa. Phần mềm chỉ đọc, không sửa file này. Nên đóng file trong Excel trước khi chọn.",
    "Mẫu Word": "Mẫu thông báo (.docx) có các ô {{...}} để điền dữ liệu. Bấm nút “Dùng Mẫu …” để quay về mẫu chuẩn; chỉ đổi khi đơn vị có mẫu riêng.",
    # Bước 2 — Trang tính và tiêu đề
    "Trang tính": "Sheet trong Excel chứa bảng dữ liệu cần tạo thông báo.",
    "Dòng đầu tiêu đề": "Số dòng (số ở lề trái Excel) chứa tên cột, không phải dòng dữ liệu đầu tiên. Ví dụ tên cột ở dòng 5 thì nhập 5.",
    "Số tầng tiêu đề": "Chọn 2 tầng khi tên cột nằm trên hai dòng có ô gộp, ví dụ dòng 1 “Bản đồ địa chính”, dòng 2 “Số tờ”, “Số thửa”. Dữ liệu bắt đầu ngay dưới tầng cuối.",
    "Dòng bắt đầu xử lý": "Chỉ nhập khi muốn tạo cho một phần dữ liệu, ví dụ các dòng mới bổ sung. Nhập cùng Dòng kết thúc; để trống cả hai để xử lý toàn bộ file.",
    "Dòng kết thúc xử lý": "Dòng cuối cần xử lý, tính cả dòng này. Phải lớn hơn hoặc bằng Dòng bắt đầu và không vượt dòng cuối có dữ liệu.",
    # Bước 3 — Đối chiếu cột
    "STT hộ (dòng xác định Chủ hộ)": "Cột số thứ tự hộ. Dòng có STT bắt đầu một hộ mới và người ở dòng đó là Chủ hộ. Khi ô STT gộp nhiều dòng, mọi thửa trong ô gộp đứng tên Chủ hộ ở dòng đầu; dòng thửa nằm ngoài ô gộp mà không có STT sẽ bị báo lỗi.",
    "Tên hộ/thành viên": "Cột họ tên. Thông báo luôn đứng tên Chủ hộ (dòng có STT); tên ở các dòng không có STT chỉ được ghi là thành viên của hộ.",
    "Giấy tờ nhân thân (CCCD/CMND/khác)": "Cột số CCCD/CMND. Phần mềm lấy giấy tờ ở dòng có STT (của Chủ hộ). Nên định dạng cột là Text trong Excel để giữ số 0 ở đầu.",
    "Ngày sinh chủ hộ/thành viên (mẫu Cẩm Giang)": "Chỉ cần với mẫu Cẩm Giang (có bảng thành viên ở trang 3). Dùng Mẫu 22 thì để “Chưa chọn”.",
    "Tờ BĐ mới": "Cột số tờ bản đồ MỚI. Không chọn cột tờ cũ.",
    "Số thửa chính": "Cột số thửa bản đồ MỚI. Dòng thiếu tờ hoặc thửa không tạo thông báo.",
    "Số thửa fallback 1 (nếu có)": "Cột thửa dự phòng, chỉ dùng khi ô Số thửa chính của dòng đó trống. Để “Chưa chọn” nếu không cần.",
    "Số thửa fallback 2 (nếu có)": "Cột thửa dự phòng thứ hai, dùng khi cả Số thửa chính và fallback 1 đều trống.",
    "Diện tích": "Cột diện tích (m²) in vào thông báo, thường là diện tích bản đồ. Ô chỉ được chứa số dương, không kèm chữ “m2”.",
    "Xứ đồng (có thể trống)": "Cột tên xứ đồng hoặc vị trí thửa. Ô trống được xử lý theo lựa chọn “Xứ đồng khi bị trống” ở bước 4.",
    # Bước 4 — Thông tin thông báo
    "Mã đơn vị hành chính": "Mã xã gồm 5 chữ số, dùng trong tên file. Ví dụ 10930 → CHUACOGIAY_10930_50_66-TBXN.docx.",
    "Địa chỉ người sử dụng đất": "Địa chỉ in ở mục 1c, dùng chung cho mọi hộ. Ví dụ: thôn Tân Hòa, xã đang lập hồ sơ, TP Hải Phòng.",
    "Tên thôn": "Tên thôn hoặc tổ dân phố của thửa đất, in trong địa chỉ thửa. Ví dụ: Tân Hòa.",
    "Địa chỉ hành chính của thửa": "Phần địa chỉ sau tên thôn ở mục 2c, ví dụ: xã đang lập hồ sơ, TP Hải Phòng. Để trống nếu mẫu không dùng.",
    "Hậu tố tên file": "Phần cuối tên file sau dấu gạch ngang. Ví dụ nhập TBXN → CHUACOGIAY_10930_50_66-TBXN.docx.",
    "Tiền tố tên file": "Phần đầu tên file: CHUACOGIAY hoặc CHUACAPGIAY tùy loại hồ sơ.",
    "Ngày thông báo mặc định": "Ngày in trên thông báo. Nếu khai báo nhóm số theo ngày ở phía dưới, số thuộc nhóm dùng ngày của nhóm; các số còn lại dùng ngày này.",
    "Điền số thông báo vào văn bản": "Bỏ chọn nếu muốn để trống số thông báo để ghi tay hoặc cấp số sau.",
    "Cách cấp số": "Số bắt đầu: cấp liên tục, tăng dần sau mỗi file. Danh sách số: chỉ dùng các số bạn nhập, ví dụ các số còn trống trong sổ.",
    "Số bắt đầu": "Số của file đầu tiên; mỗi file tạo thành công dùng số kế tiếp. Hồ sơ lỗi không làm mất số.",
    "Danh sách số (tùy chọn)": "Nhập số rời và khoảng số, ví dụ 397-398,401-410. Có thể để trống nếu nhập theo từng nhóm số và ngày ở phía dưới.",
    "Tiếp tục sau khi hết danh sách": "Khi hết số trong danh sách mà vẫn còn hồ sơ, cấp tiếp từ Số tiếp nối. Bỏ chọn thì các hồ sơ còn lại được ghi “HẾT SỐ THÔNG BÁO”.",
    "Số tiếp nối": "Số dùng đầu tiên sau khi hết danh sách. Phải lớn hơn mọi số đã khai báo.",
    "Các số cần tạo và ngày": "Dùng khi các số còn thiếu thuộc nhiều ngày khác nhau: bấm “+ Thêm số hoặc khoảng số”, nhập nhóm số và ngày áp dụng. Các nhóm được dùng lần lượt từ trên xuống.",
    "Lưu thông báo tại": "Thư mục lưu file Word và thư mục Nhat_ky. File đã có sẵn không bị ghi đè.",
    "Tên xã": "Tên xã in ở phần đầu thông báo, ví dụ: XÃ TÂN HÒA.",
    "Địa điểm": "Địa danh in trước ngày tháng, ví dụ: Tân Hòa → “Tân Hòa, ngày … tháng … năm …”.",
    "Nguồn gốc sử dụng đất": "Nội dung mục nguồn gốc, ví dụ: Nhà nước giao đất không thu tiền sử dụng đất.",
    "Tài sản đăng ký (nhập Không nếu không có)": "Tài sản gắn liền với đất được đăng ký. Không có thì nhập “Không”.",
    "Giấy tờ đã nộp": "Giấy tờ người sử dụng đất đã nộp, ví dụ: Đơn đăng ký đất đai.",
    "Người ký": "Họ tên người ký thông báo, in dưới phần chữ ký.",
    "Chi nhánh Văn phòng đăng ký đất đai": "Tên chi nhánh ở mục Nơi nhận, ví dụ tên huyện/khu vực của chi nhánh.",
    "Cơ quan thuế": "Cơ quan thuế ở mục Nơi nhận, ví dụ: Thuế Cơ sở 11 TP Hải Phòng.",
    "Đơn vị lưu": "Đơn vị lưu ở dòng “Lưu: VT, …”, ví dụ: XDNN&MT.",
    "Diện tích sử dụng riêng": "Có thể để trống. Diện tích sử dụng chung tự lấy theo diện tích từng thửa nên không cần nhập.",
    "Thửa liền kề": "Chỉ nhập khi có quyền hoặc hạn chế quyền với thửa liền kề; không thì để trống.",
    "Tờ bản đồ liền kề": "Tờ bản đồ của thửa liền kề nêu ở trên; để trống nếu không có.",
    "Chủ sử dụng thửa liền kề": "Người sử dụng thửa liền kề; để trống nếu không có.",
    "Nội dung quyền đối với thửa liền kề": "Nội dung quyền hoặc hạn chế quyền, ví dụ quyền lối đi; để trống nếu không có.",
    "Ô không bắt buộc chưa có dữ liệu": "Ô không bắt buộc còn trống thì in trống, hoặc in “....” để ghi tay sau.",
    "Xứ đồng khi bị trống": "Khi ô xứ đồng trong Excel trống: để trống, hoặc dùng tên thôn thay thế.",
}

REGISTRATION = {
    "File Excel dữ liệu": "File Excel (.xlsx) chứa danh sách người và thửa đất. Phần mềm chỉ đọc, không sửa file này.",
    "Trang dữ liệu": "Sheet chứa bảng dữ liệu cần tạo Đơn đăng ký.",
    "Dòng tiêu đề": "Khai báo vị trí tên cột: dòng bắt đầu tiêu đề và số dòng tiêu đề. Bấm “Tự tìm dòng tiêu đề” nếu chưa chắc, rồi “Làm mới danh sách cột”.",
    "Dòng bắt đầu tiêu đề": "Số dòng đầu tiên chứa tên cột, ví dụ 5 nếu tên cột bắt đầu ở dòng 5.",
    "Số dòng tiêu đề": "Số dòng mà phần tên cột chiếm. Tiêu đề gộp hai dòng thì nhập 2.",
    "Dòng dữ liệu bắt đầu": "Dòng dữ liệu đầu tiên. Để chế độ “Tự tính” thì bằng dòng bắt đầu tiêu đề cộng số dòng tiêu đề; chỉ nhập tay khi giữa tiêu đề và dữ liệu có dòng trống.",
    "Mẫu Word sử dụng": "Mẫu Đơn đăng ký (Mẫu số 21) được nạp sẵn. Chỉ đổi khi đơn vị có mẫu riêng chứa các ô {{...}}.",
    "Nơi lưu file Word": "Thư mục lưu các file Đơn đăng ký được tạo. Nên chọn thư mục trống để dễ kiểm tra.",
    "Cách đặt tên file": "Mẫu tên file; các biến trong ngoặc nhọn được thay bằng dữ liệu, ví dụ {STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}.",
    "Cách tạo file": "Chọn tạo từng file cho từng thửa (khuyên dùng) và/hoặc thêm một file gộp toàn bộ để in một lần.",
    "Tạo từng file cho từng thửa (khuyên dùng)": "Mỗi thửa một file Word riêng, dễ ký và lưu theo hồ sơ.",
    "Tạo thêm một file gộp toàn bộ": "Tạo thêm một file Word chứa mọi đơn nối tiếp nhau, tiện in hàng loạt.",
    "Tên file gộp": "Tên file Word gộp, ví dụ don_dang_ky_gop.docx.",
}

EXCEL = {
    "File dữ liệu": "File Excel nguồn (.xlsx) chứa thông tin hộ, người và thửa. Phần mềm chỉ đọc, không sửa file này.",
    "Trang tính": "Sheet chứa bảng dữ liệu cần chuyển sang biểu mẫu VBDLIS.",
    "Dòng tiêu đề": "Số dòng chứa tên cột, không phải dòng dữ liệu đầu tiên. Ví dụ tên cột ở dòng 6 thì nhập 6.",
    "Kiểu tiêu đề": "Bật “Tiêu đề 2 tầng” khi tên cột nằm trên hai dòng có ô gộp; phần mềm ghép hai dòng để nhận diện cột.",
    "Dòng dưới": "Dòng thứ hai của tiêu đề 2 tầng, thường bằng dòng tiêu đề cộng 1.",
    "Cấu hình hiện tại": "Bộ thông số đã lưu cho từng xã/đợt hồ sơ. Chọn đúng cấu hình trước khi kiểm tra; bấm Lưu sau khi sửa để dùng lại lần sau.",
    "Mã xã": "Mã đơn vị hành chính cấp xã theo VBDLIS, ví dụ 00481. Dùng trong Mục 2 và tên tài liệu khi thửa chưa có GCN.",
    "Địa chỉ": "Địa chỉ dùng thay khi dòng Excel thiếu xứ đồng (nếu chọn “Dùng địa chỉ đã nhập ở trên”).",
    "Tiền tố hồ sơ fallback": "Chỉ dùng cho thửa chưa có GCN khi mẫu có biến {{PREFIX}}, ví dụ CHUACOGIAY. Không ảnh hưởng thửa đã có GCN.",
    "Loại chủ thể": "Loại người sử dụng đất ghi vào hồ sơ, ví dụ Hộ gia đình, Cá nhân, Tổ chức.",
    "Vai trò chủ hộ": "Chữ ghi ở cột vai trò cho người đứng đầu hộ, theo cách gọi của đơn vị, ví dụ Chủ hộ.",
    "Vai trò thành viên": "Chữ ghi ở cột vai trò cho các thành viên còn lại, ví dụ Thành viên hộ gia đình.",
    "Loại hồ sơ": "Loại hồ sơ theo quy định nhập VBDLIS của đơn vị, ví dụ Loại 5.",
    "Mục 2 khi chưa có GCN": "Mẫu tạo Mục 2 cho thửa chưa có số GCN, ví dụ {PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}. Thửa có GCN luôn dùng số GCN.",
    "Kết quả Mục 2": "Ví dụ kết quả Mục 2 với mẫu đang nhập, để kiểm tra trước khi xuất.",
    "Cách xử lý": "Khi dòng thiếu xứ đồng: dùng địa chỉ đã nhập, để trống, hoặc dùng một giá trị khác.",
    "Giá trị thay thế": "Chỉ dùng khi chọn “Dùng giá trị khác” ở ô Cách xử lý.",
    "Chế độ GCN": "Tự động theo từng thửa: thửa có thông tin GCN thì dùng GCN. Toàn bộ chưa có GCN: bỏ qua cột GCN. Dữ liệu có GCN: cảnh báo thửa thiếu GCN.",
    "CCCD bất thường": "Cách xử lý CCCD/CMND không đủ 9 hoặc 12 số khi tắt “Tự động bỏ qua”: giữ nguyên và cảnh báo, hoặc dừng.",
    "Tự động bỏ qua": "Bỏ hộ thiếu họ tên, CCCD, tờ, thửa hoặc diện tích; bỏ riêng người có CCCD sai độ dài. Mọi trường hợp được ghi vào báo cáo.",
    "Giới tính (Mục 10)": "Tự tính từ CCCD 12 số: chữ số thứ 4 là 0/2 → Nam, 1/3 → Nữ. CMND 9 số hoặc CCCD sai để trống.",
    "File có cấu trúc hộ gia đình": "Bật khi dòng có STT bắt đầu một hộ và các dòng STT trống bên dưới là thành viên của hộ đó.",
    "Chuẩn hóa họ tên (sửa dấu, bỏ khoảng trắng thừa, IN HOA)": "Sửa dấu tiếng Việt, bỏ khoảng trắng thừa và viết IN HOA họ tên trong file kết quả. Excel nguồn không bị sửa.",
    "Tên file": "Tên file Excel kết quả; tự thêm .xlsx nếu thiếu.",
    "Thư mục": "Thư mục lưu file VBDLIS và báo cáo kiểm tra.",
    "Xuất báo cáo kiểm tra (5 trang tính)": "Tạo thêm file báo cáo liệt kê lỗi, cảnh báo, hộ bị bỏ qua kèm dòng và ô nguồn để sửa.",
}

VALIDATION = {
    "Excel Upload VBDLIS": "File Excel đã chuẩn bị để upload lên VBDLIS (kết quả của công cụ Chuẩn bị hồ sơ VBDLIS).",
    "Excel dữ liệu nguồn": "Excel gốc của xã để đối chiếu chủ hộ, tờ, thửa với file upload. Không có thì bật chế độ chỉ kiểm tra VBDLIS và PDF.",
    "Chế độ kiểm tra": "Bật khi không có Excel nguồn: chỉ kiểm tra dữ liệu VBDLIS và các file TBXN/DDK.",
    "Folder TBXN": "Thư mục chứa PDF thông báo xác nhận (TBXN) đã ký, đặt tên theo mẫu CHUACOGIAY_mã xã_tờ_thửa-TBXN.",
    "Folder DDK": "Thư mục chứa PDF Đơn đăng ký (DDK). Có thể trùng thư mục TBXN.",
    "TBXN và DDK dùng chung một folder": "Bật khi TBXN và DDK nằm chung một thư mục; phần mềm tự phân biệt theo hậu tố tên file.",
    "Nơi lưu kết quả": "Mỗi lần kiểm tra tạo một thư mục VBDLIS_VALIDATION_<thời gian> tại đây. File đầu vào không bị sửa.",
    "Sheet": "Sheet chứa bảng dữ liệu của từng file Excel.",
    "Tiêu đề tầng 1": "Số dòng chứa tên cột. Ví dụ tên cột ở dòng 6 thì nhập 6.",
    "Tiêu đề tầng 2": "Dòng tên cột thứ hai khi tiêu đề gộp hai dòng; để “Không dùng” nếu tiêu đề chỉ có một dòng.",
    "Tên chủ hộ": "Cột họ tên chủ hộ trong Excel nguồn.",
    "Mã hộ (nếu có)": "Cột mã hộ hoặc STT hộ, giúp ghép đúng hộ khi có người trùng tên. Không có thì để trống.",
    "Số tờ": "Cột số tờ bản đồ.",
    "Số thửa": "Cột số thửa đất.",
    "Tên người": "Cột họ tên từng người trong file upload VBDLIS.",
    "Vai trò": "Cột vai trò (Chủ hộ, Thành viên…). Phải nhận ra được Chủ hộ, hoặc cần chọn thêm cột Mã hộ.",
    "Cột TBXN": "Cột ghi tên file TBXN trong Excel upload, nếu có.",
    "Cột DDK": "Cột ghi tên file DDK trong Excel upload, nếu có.",
    "Cột tài liệu dùng chung": "Dùng khi một cột ghi cả tên TBXN và DDK.",
    "Cột bắt đầu → kết thúc": "Khoảng cột của Excel upload được giữ lại trong các file kết quả, ví dụ A đến AZ.",
    "Tách các thửa chưa ký số khỏi file dữ liệu đã đủ tài liệu": "Bật để chuyển thửa đủ TBXN + DDK nhưng chưa ký số sang file cần ký, không nằm trong file ĐỦ TÀI LIỆU.",
}

DUPLICATE = {
    "File Excel": "File Excel cần kiểm tra thửa trùng. Phần mềm chỉ ghi khi bạn bấm Áp dụng và luôn tạo bản sao lưu trước.",
    "Sheet": "Sheet chứa bảng hộ và thửa.",
    "Cột Họ và tên": "Cột họ tên, dùng để nhận ra hộ trong báo cáo trùng.",
    "Cột Số tờ": "Cột số tờ bản đồ. Hai dòng trùng cả số tờ và số thửa được coi là thửa trùng.",
    "Cột Số thửa": "Cột số thửa đất.",
    "Cột Diện tích": "Cột diện tích, hiển thị để so sánh các dòng trùng.",
    "Cột Xứ đồng": "Cột xứ đồng, hiển thị để so sánh các dòng trùng.",
    "Cột bắt đầu clear": "Cột đầu tiên sẽ bị xóa nội dung ở dòng trùng khi bạn xác nhận làm sạch.",
    "Cột kết thúc clear": "Cột cuối cùng sẽ bị xóa nội dung. Các cột ngoài khoảng này được giữ nguyên.",
    "Dòng bắt đầu": "Dòng dữ liệu đầu tiên (ngay dưới tiêu đề). Ví dụ tiêu đề ở dòng 3 thì nhập 4.",
}

RENAME = {
    "File Excel": "File Excel danh sách hộ và thửa dùng để đặt tên file. Phần mềm chỉ đọc.",
    "Trang tính": "Sheet chứa danh sách.",
    "Dòng tiêu đề": "Số dòng chứa tên cột, ví dụ 1.",
    "Thư mục file nguồn": "Thư mục chứa các file Word/PDF cần đặt tên. Tên file nguồn phải có họ tên để đối chiếu, ví dụ 1.Nguyễn Thị Hảo_0001.pdf.",
    "Cột Họ tên": "Cột họ tên trong Excel để ghép với tên file nguồn.",
    "Cột Số tờ": "Cột số tờ bản đồ dùng trong tên file mới.",
    "Cột Số thửa": "Cột số thửa dùng trong tên file mới.",
    "Cột STT / khóa phụ": "Cột phụ để phân biệt khi có người trùng tên, ví dụ STT. Có thể để trống.",
    "Mã ĐVHC": "Mã đơn vị hành chính cấp xã gồm 5 chữ số, ví dụ 10930.",
    "Tiền tố": "Phần đầu tên file, ví dụ CHUACOGIAY.",
    "Mẫu tên file": "Mẫu tên file mới, dùng các biến như {PREFIX}_{MA_DVHC}_{SO_TO}_{SO_THUA}-{HAU_TO}.",
    "Hậu tố hồ sơ": "Cố định là DDK cho Đơn đăng ký.",
    "Thư mục lưu": "Thư mục nhận các bản sao đã đặt tên. File nguồn được giữ nguyên.",
}

CLEANER = {
    "Thư mục": "Thư mục chứa các file PDF cần làm sạch.",
    "Mục tiêu xử lý": "Chọn xử lý cặp file gốc + file đã ký, chỉ file ký đơn độc (bỏ hậu tố), hoặc cả hai.",
    "Bao gồm thư mục con": "Bật để quét cả các thư mục con bên trong.",
    "Hậu tố file cũ cần xóa": "Hậu tố của file chưa ký sẽ bị xóa khi đã có bản ký, ví dụ .pdf hoặc .signed. Nhiều hậu tố cách nhau bằng dấu phẩy.",
    "Hậu tố file ký cần giữ|Hậu tố ký cần bỏ (vẫn giữ .pdf)": "Hậu tố của file đã ký, ví dụ .signed.pdf. Phần mềm bỏ hậu tố này để file ký mang lại tên gốc .pdf. Nhiều hậu tố cách nhau bằng dấu phẩy.",
    "Chế độ xóa": "Đưa vào Recycle Bin để còn khôi phục được. Chỉ chọn Xóa vĩnh viễn khi đã sao lưu.",
}

TOOL_HELP = {
    "notice": NOTICE, "registration": REGISTRATION, "excel": EXCEL, "validation": VALIDATION,
    "duplicate_parcel": DUPLICATE, "rename": RENAME, "cleaner": CLEANER,
}
