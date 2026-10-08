from collections import defaultdict
from contextlib import ExitStack
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import unicodedata
from openpyxl import load_workbook
from openpyxl.cell.cell import ERROR_CODES
from openpyxl.utils import get_column_letter, column_index_from_string
from .models import ColumnMapping, Inspection, NoticeRecord, UserError, file_hash
from .fields import has_content
from tools.vbdlis_excel_builder.models import Person
from tools.vbdlis_excel_builder.utils.dates import normalize_birth_date
from tools.land_identifier import normalize_land_identifier


def clean(value):
    return "" if value is None else " ".join(str(value).split())


def folded(value):
    return "".join(c for c in unicodedata.normalize("NFD", clean(value).casefold().replace("đ", "d"))
                   if not unicodedata.combining(c))


def is_summary(value):
    # Only complete labels, never a prefix that could match a person's name.
    return folded(value).rstrip(" :.;…：") in {"tong", "tong dt", "tong cong", "cong", "tong dien tich"}


def is_formula(value):
    return isinstance(value, str) and value.lstrip().startswith("=")


def cell_problem(source, cached, address, label):
    errors = {*ERROR_CODES, "#SPILL!", "#CALC!", "#FIELD!", "#BLOCKED!", "#UNKNOWN!", "#CONNECT!"}
    if source.data_type == "e" or cached.data_type == "e" or clean(cached.value).upper() in errors:
        return (f"Dữ liệu {label} không hợp lệ tại {address}: ô Excel đang báo lỗi «{clean(cached.value) or clean(source.value)}». "
                "Mở Excel, sửa lỗi tại ô này rồi lưu file và kiểm tra lại.")
    if source.data_type == "f" and not clean(cached.value):
        return (f"Dữ liệu {label} không hợp lệ tại {address}: ô chứa công thức nhưng chưa có kết quả để đọc. "
                "Mở Excel, tính lại công thức và lưu file; hoặc nhập giá trị đúng vào ô này rồi kiểm tra lại.")
    return ""


def identifier(value):
    normalized = normalize_land_identifier(value)
    if clean(value) and not normalized:
        raise ValueError("Số tờ/thửa phải là số nguyên dương; không được chứa chữ cái.")
    return normalized


def area_text(value):
    text = clean(value)
    if not text:
        return ""
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", text):
        raise ValueError("Diện tích phải là số dương, không chứa lỗi công thức hay đơn vị.")
    try:
        number = Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise ValueError("Diện tích không phải số.") from None
    if number <= 0:
        raise ValueError("Diện tích phải lớn hơn 0.")
    return format(number, "f").rstrip("0").rstrip(".") if "." in format(number, "f") else format(number, "f")


def optional_excel_row(value, label):
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
        raise UserError(f"{label} phải là số dòng Excel nguyên dương.")
    return int(text)


def workbook_info(path, sheet_name=None, header_row=None, depth=2):
    wb = load_workbook(path, data_only=True, read_only=False)
    try:
        names = wb.sheetnames
        if sheet_name and sheet_name not in names:
            raise UserError("Trang tính đã chọn không còn trong file Excel.")
        ws = wb[sheet_name or names[0]]
        if header_row is None:
            candidates = []
            for number in range(1, min(ws.max_row, 30) + 1):
                texts = [folded(c.value) for c in ws[number]]
                score = sum(any(key in t for key in ("ten ho", "ho ten", "to bd", "to ban do", "so thua", "thua", "dien tich", "dt bd")) for t in texts)
                if any(m.min_row == number and m.max_row == number + 1 for m in ws.merged_cells.ranges):
                    score += 2
                candidates.append((score, -number))
            header_row = -max(candidates)[1]
            depth = 2 if any(m.min_row == header_row and m.max_row == header_row + 1 for m in ws.merged_cells.ranges) else 1
        if not 1 <= header_row <= ws.max_row or depth not in (1, 2) or header_row + depth > ws.max_row + 1:
            raise UserError("Dòng tiêu đề/số tầng không nằm trong dữ liệu của trang tính.")
        def header_value(row, col):
            cell = ws.cell(row, col)
            if cell.value is not None:
                return clean(cell.value)
            for merged in ws.merged_cells.ranges:
                if merged.min_row <= row <= merged.max_row and merged.min_col <= col <= merged.max_col:
                    return clean(ws.cell(merged.min_row, merged.min_col).value)
            return ""
        headers = {}
        leaves = {}
        for col in range(1, ws.max_column + 1):
            labels = list(dict.fromkeys(header_value(r, col) for r in range(header_row, header_row + depth)))
            headers[get_column_letter(col)] = " / ".join(v for v in labels if v) or "[Không có tiêu đề]"
            # The lowest header row names the column itself; upper rows are group labels.
            leaves[get_column_letter(col)] = header_value(header_row + depth - 1, col)
        first_data = header_row + depth

        def samples(col):
            values = []
            for row in range(first_data, min(ws.max_row, first_data + 40) + 1):
                value = ws[f"{col}{row}"].value
                if clean(value):
                    values.append(value)
            return values

        def numeric_only(col):
            values = samples(col)
            return bool(values) and all(re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", clean(v)) for v in values)

        def suggest(aliases, exclude=lambda col: False):
            columns = [col for col in headers if not exclude(col)]
            for alias in aliases:
                for labels, exact in ((leaves, True), (headers, True), (leaves, False), (headers, False)):
                    matches = [col for col in columns
                               if (folded(labels[col]) == alias if exact else alias in folded(labels[col]))]
                    if len(matches) == 1:
                        return matches[0]
            return ""

        suggestions = {}
        for field_name, aliases in {"household_index": ("stt", "so tt", "stt ho", "so thu tu"),
                                   "owner": ("ten ho", "ho va ten", "ho ten"),
                                   "sheet": ("to bd moi", "to ban do moi", "to ban do", "so to", "to bd"),
                                   "parcel": ("thua bd moi", "thua ban do moi", "so thua", "thua"),
                                   "area": ("dt bd", "dien tich ban do", "dien tich theo ban do", "dt",
                                            "dien tich giao", "dien tich dat"),
                                   "location": ("xu dong", "vi tri",),
                                   "identity": ("giay to nhan than", "so dinh danh", "cccd / so", "cccd", "cmnd"),
                                   "birth_date": ("ngay sinh", "ngay thang nam sinh", "nam sinh")}.items():
            # A field name is text; a "Vị trí" column holding only numbers is not it.
            suggestions[field_name] = suggest(aliases, numeric_only if field_name == "location" else lambda col: False)
        if not suggestions["household_index"]:
            # Some sheets leave the STT column untitled; accept a leading untitled
            # column whose data are whole numbers.
            for col in list(headers)[:2]:
                values = samples(col)
                if (headers[col] == "[Không có tiêu đề]" and values and col not in suggestions.values()
                        and all(re.fullmatch(r"[0-9]+", clean(v)) for v in values)):
                    suggestions["household_index"] = col
                    break
        merges = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]
        return {"source": str(Path(path).resolve()), "sheets": names, "sheet": ws.title, "rows": ws.max_row, "columns": ws.max_column,
                "header_row": header_row, "depth": depth, "headers": headers, "suggestions": suggestions,
                "merges": merges}
    except (OSError, ValueError) as exc:
        if isinstance(exc, UserError):
            raise
        raise UserError("Không đọc được cấu trúc Excel. Kiểm tra file .xlsx và trang tính đã chọn.") from exc
    finally:
        wb.close()


def inspect_workbook(path, sheet_name, header_row, depth, mapping, *, require_identity=False,
                     start_row=None, end_row=None):
    path = Path(path).resolve()
    digest = file_hash(path)
    info = workbook_info(path, sheet_name, header_row, depth)
    mapping.validate(info["columns"])
    records, blanks, summaries, name_only = [], [], [], []
    groups = defaultdict(list)
    current_household = ""; household_problem = ""
    current_owner = ""; owner_row = None; owner_problem = ""
    current_identity = ""; identity_row = None; identity_problem = ""
    current_people: list[Person] = []
    maximum_household = 0
    unresolved_household = False
    household_prefix = {}
    # A vertically merged STT cell spans exactly one household; its first named
    # row stays the head. Remember where each merged STT ends.
    stt_column = column_index_from_string(mapping.household_index)
    stt_merge_end = {top: bottom for top, left, bottom, right in info["merges"]
                     if left == right == stt_column and bottom > top}
    household_start = household_end = None
    with ExitStack() as stack:
        wb = load_workbook(path, read_only=True, data_only=True)
        stack.callback(wb.close)
        formulas = load_workbook(path, read_only=True, data_only=False)
        stack.callback(formulas.close)
        ws = wb[sheet_name]
        source_ws = formulas[sheet_name]
        indices = {k: column_index_from_string(v)-1 for k,v in vars_mapping(mapping).items() if v}
        first = header_row + depth
        requested_start = optional_excel_row(start_row, "Dòng bắt đầu")
        requested_end = optional_excel_row(end_row, "Dòng kết thúc")
        if (requested_start is None) != (requested_end is None):
            raise UserError("Hãy nhập đủ cả dòng bắt đầu và dòng kết thúc, hoặc để trống cả hai để xử lý toàn bộ file.")
        row_options = {"min_row": first}
        if requested_start is not None:
            if requested_start > requested_end:
                raise UserError("Dòng bắt đầu phải nhỏ hơn hoặc bằng dòng kết thúc.")
            if requested_start < first:
                raise UserError(f"Dòng bắt đầu phải từ dòng {first} trở đi, sau phần tiêu đề.")
            last_data_row = first - 1
            for number, source_cells in enumerate(source_ws.iter_rows(min_row=first), first):
                if any(clean(cell.value) for cell in source_cells):
                    last_data_row = number
            if last_data_row < first:
                raise UserError("Trang tính không có dòng dữ liệu nào sau phần tiêu đề.")
            if requested_start > last_data_row:
                raise UserError(f"Dòng bắt đầu {requested_start} vượt quá dòng cuối có dữ liệu ({last_data_row}).")
            if requested_end > last_data_row:
                raise UserError(f"Dòng kết thúc {requested_end} vượt quá dòng cuối có dữ liệu ({last_data_row}).")
            # Scan from the first data row to preserve the owning household when a selected
            # range begins on a parcel/member row. Only selected rows become output records.
            row_options = {"min_row": first, "max_row": requested_end}
        for number, (cells, source_cells) in enumerate(zip(ws.iter_rows(**row_options), source_ws.iter_rows(**row_options), strict=True), row_options["min_row"]):
            household_prefix[number - 1] = (maximum_household, unresolved_household)
            selected = requested_start is None or number >= requested_start
            if not any(clean(c.value) for c in source_cells):
                if selected: blanks.append(number)
                continue
            def value(key):
                return cells[indices[key]].value if key in indices else None
            def problem(key, label):
                if key not in indices:
                    return ""
                return cell_problem(source_cells[indices[key]], cells[indices[key]], f"{getattr(mapping,key)}{number}", label)
            owner = clean(value("owner"))
            marker_issue = problem("household_index", "STT hộ")
            marker = clean(value("household_index"))
            marker_source = source_cells[indices["household_index"]]
            # Cleaned workbooks can lose formula caches. Resolve only the exact
            # running MAX(STT from first data row through an earlier row)+1 pattern.
            # Never evaluate arbitrary formulas or guess across an unresolved STT.
            column = re.escape(mapping.household_index)
            sequence = rf"=MAX\(\$?{column}\$?{first}:\$?{column}\$?([0-9]+)\)\+1"
            if (marker_source.data_type == "f" and isinstance(marker_source.value, str)
                    and value("household_index") is None):
                match = re.fullmatch(sequence, re.sub(r"\s+", "", marker_source.value), re.IGNORECASE)
                if match and first <= int(match[1]) < number:
                    prior_max, prior_unresolved = household_prefix[int(match[1])]
                    if not prior_unresolved:
                        marker, marker_issue = str(prior_max + 1), ""
            if marker_issue:
                unresolved_household = True
            elif marker:
                try:
                    maximum_household = max(maximum_household, int(identifier(marker)))
                except ValueError:
                    unresolved_household = True
            summary_label = next((clean(value(key)) for key in ("owner", "location")
                                  if key in indices and is_summary(value(key))), "")
            if summary_label:
                if selected: summaries.append(number)
                continue
            if marker or marker_issue:
                household_start, household_end = number, stt_merge_end.get(number)
            elif household_end is not None and number > household_end:
                # The merged STT block has closed; never attach a later row to it.
                household_problem = (f"Dòng {number} nằm ngoài ô STT gộp {mapping.household_index}{household_start}:"
                                     f"{mapping.household_index}{household_end} của hộ STT {current_household} "
                                     "và không có STT riêng.")
                current_household = ""
                current_owner, owner_row, owner_problem = "", number, ""
                current_identity, identity_row, identity_problem = "", None, ""
                current_people = []
                household_start = household_end = None
            if marker_issue:
                current_household, household_problem = "", marker_issue
                current_owner, owner_row, owner_problem = "", number, ""
                current_identity, identity_row, identity_problem = "", None, ""
                current_people = []
            elif marker:
                try:
                    current_household = identifier(marker)
                except ValueError:
                    current_household = ""
                    household_problem = f"Dữ liệu STT hộ không hợp lệ tại {mapping.household_index}{number}: «{marker}». STT phải là số nguyên dương."
                    current_owner, owner_row, owner_problem = "", number, ""
                    current_identity, identity_row, identity_problem = "", None, ""
                    current_people = []
                else:
                    household_problem = ""
                    current_people = []
                    issue = problem("owner", "tên hộ")
                    if owner and not has_content(owner) and not issue:
                        issue = f"Dữ liệu tên hộ không hợp lệ tại {mapping.owner}{number}: chỉ có dấu/khoảng trống, chưa có họ tên. Hãy nhập họ tên đúng vào ô nguồn."
                    if issue:
                        current_owner, owner_row, owner_problem = "", number, issue
                    elif not owner:
                        current_owner, owner_row = "", number
                        owner_problem = f"Thiếu tên chủ hộ tại {mapping.owner}{number}, cùng dòng với STT hộ {current_household}."
                    else:
                        current_owner, owner_row, owner_problem = owner, number, ""
                    current_identity, identity_row, identity_problem = "", None, ""
                    identity_issue = problem("identity", "giấy tờ nhân thân")
                    raw_identity = value("identity")
                    if identity_issue:
                        current_identity, identity_row, identity_problem = "", number, identity_issue
                    elif clean(raw_identity) and not owner_problem:
                        # Only the identity on the STT row belongs to the household head.
                        current_identity = clean(raw_identity)
                        if isinstance(raw_identity, (int, float)) and not isinstance(raw_identity, bool) and raw_identity == int(raw_identity):
                            current_identity = str(int(raw_identity))
                            fmt = source_cells[indices["identity"]].number_format
                            if re.fullmatch(r"0+", fmt): current_identity = current_identity.zfill(len(fmt))
                        identity_row, identity_problem = number, ""
                    if current_owner:
                        current_people.append(Person(
                            name=current_owner,
                            cccd=current_identity,
                            birth_date=normalize_birth_date(value("birth_date")),
                            is_head=len(current_people) == 0,
                            source_row=number,
                        ))
            elif owner and current_household:
                # Reuse the VBDLIS household rule and model: after the STT row,
                # each named person belongs to the current household and is not
                # the head.  These people feed the Cẩm Giang page-3 table only.
                member_identity = clean(value("identity"))
                raw_member_identity = value("identity")
                if (isinstance(raw_member_identity, (int, float)) and
                        not isinstance(raw_member_identity, bool) and
                        raw_member_identity == int(raw_member_identity)):
                    member_identity = str(int(raw_member_identity))
                    if "identity" in indices:
                        fmt = source_cells[indices["identity"]].number_format
                        if re.fullmatch(r"0+", fmt):
                            member_identity = member_identity.zfill(len(fmt))
                if not current_owner:
                    current_owner, owner_row, owner_problem = owner, number, ""
                    current_identity, identity_row, identity_problem = member_identity, number, problem("identity", "giấy tờ nhân thân")
                person_key=(folded(owner),member_identity.replace(" ",""))
                if not any((folded(person.name),person.cccd.replace(" ",""))==person_key for person in current_people):
                    current_people.append(Person(
                        name=owner,
                        cccd=member_identity,
                        birth_date=normalize_birth_date(value("birth_date")),
                        is_head=len(current_people) == 0,
                        source_row=number,
                    ))
            if not selected:
                continue
            has_sheet = clean(source_cells[indices["sheet"]].value)
            parcel_sources = ("parcel", "parcel_fallback_1", "parcel_fallback_2")
            has_parcel = any(key in indices and clean(source_cells[indices[key]].value) for key in parcel_sources)
            if not (has_sheet and has_parcel):
                if is_formula(source_cells[indices["area"]].value): summaries.append(number)
                else: name_only.append(number)
                continue
            errors = []
            if household_problem:
                errors.append(household_problem + " Không xác định được chủ hộ; không kế thừa tên của hộ phía trên.")
            elif not current_household:
                errors.append(f"Thiếu STT hộ tại {mapping.household_index}{number}; chưa xác định được dòng chủ hộ gần nhất phía trên.")
            if identity_problem:
                errors.append(identity_problem)
            elif require_identity and not has_content(current_identity):
                address = f"{mapping.identity}{owner_row or number}" if mapping.identity else "bước 3 (Đối chiếu cột)"
                errors.append(f"Thiếu giấy tờ nhân thân tại {address}. Chọn đúng cột và bổ sung giấy tờ của hộ này; không lấy giấy tờ của hộ trước.")
            if owner_problem:
                errors.append(owner_problem + (f" Dòng {number} không được kế thừa tên hộ trước ô lỗi này." if number != owner_row else " Không dùng tên hộ phía trên để thay thế."))
            elif not current_owner:
                errors.append(f"Thiếu tên hộ tại {mapping.owner}{number}; chưa có tên phía trên để kế thừa.")
            normalized = {}
            for key, label, convert in (("sheet", "tờ BĐ mới", identifier), ("area", "diện tích", area_text)):
                raw = value(key)
                issue = problem(key, label)
                source_cell = source_cells[indices[key]]
                if (key == "area" and raw is None and source_cell.data_type == "f"
                        and isinstance(source_cell.value, str)):
                    # Only literal subtraction; no eval, cell references or functions.
                    subtraction = re.fullmatch(r"=\s*([0-9]+(?:\.[0-9]+)?)\s*-\s*([0-9]+(?:\.[0-9]+)?)\s*", source_cell.value)
                    if subtraction:
                        raw = Decimal(subtraction[1]) - Decimal(subtraction[2])
                        issue = ""
                if issue:
                    normalized[key] = ""; errors.append(issue); continue
                try:
                    normalized[key] = convert(raw)
                    if not normalized[key]:
                        errors.append(f"Thiếu {label} tại {getattr(mapping,key)}{number}.")
                except ValueError:
                    normalized[key] = ""
                    errors.append(f"Dữ liệu {label} không hợp lệ tại {getattr(mapping,key)}{number}: «{clean(raw)}». Hãy kiểm tra ô nguồn.")
            parcel_errors = []
            normalized["parcel"] = ""
            for key in ("parcel", "parcel_fallback_1", "parcel_fallback_2"):
                if key not in indices:
                    continue
                raw = value(key)
                issue = problem(key, "thửa BĐ mới" if key == "parcel" else key.replace("_", " "))
                if issue:
                    parcel_errors.append(issue)
                    continue
                try:
                    candidate = identifier(raw)
                except ValueError:
                    parcel_errors.append(f"Dữ liệu {'thửa BĐ mới' if key == 'parcel' else key.replace('_', ' ')} không hợp lệ tại {getattr(mapping,key)}{number}: «{clean(raw)}». Hãy kiểm tra ô nguồn.")
                    continue
                if candidate and not normalized["parcel"]:
                    normalized["parcel"] = candidate
            if not normalized["parcel"] and parcel_errors:
                errors.extend(parcel_errors)
            if not normalized["parcel"]:
                errors.append(f"Thiếu thửa BĐ mới tại {mapping.parcel}{number} và các cột fallback.")
            location_issue = problem("location", "xứ đồng")
            if location_issue: errors.append(location_issue)
            record = NoticeRecord(number, current_owner, owner_row, normalized["sheet"], normalized["parcel"],
                                  normalized["area"], "" if location_issue else clean(value("location")), errors,
                                  identity=current_identity, identity_row=identity_row, household_number=current_household,
                                  household_people=current_people)
            records.append(record)
            if record.sheet and record.parcel:
                groups[(record.sheet, record.parcel)].append(record)
        # Một hộ có nhiều thành viên có thể lặp lại cùng tờ/thửa trên từng dòng
        # người. Chỉ tạo một thông báo cho thửa đó khi dữ liệu thửa giống nhau;
        # cùng tờ/thửa xuất hiện ở các hộ khác nhau vẫn là xung đột phải chặn.
        # The same owner listed again under another STT with an identical parcel is
        # one notice too (the VBDLIS builder keeps one row for it as well).
        repeated_member_rows = set()
        by_parcel = defaultdict(list)
        for record in records:
            if record.sheet and record.parcel:
                by_parcel[(record.sheet, record.parcel)].append(record)
        for same_parcel in by_parcel.values():
            if len(same_parcel) < 2 or len({(r.area, r.location) for r in same_parcel}) != 1:
                continue
            same_household = len({r.household_number for r in same_parcel}) == 1
            same_owner = len({(folded(r.owner), r.identity.replace(" ", "")) for r in same_parcel}) == 1
            if same_household or (same_owner and same_parcel[0].owner):
                repeated_member_rows.update(r.source_row for r in same_parcel[1:])
        if repeated_member_rows:
            records = [record for record in records if record.source_row not in repeated_member_rows]
            groups = defaultdict(list)
            for record in records:
                if record.sheet and record.parcel:
                    groups[(record.sheet, record.parcel)].append(record)
        for group in groups.values():
            if len(group) > 1:
                for record in group:
                    record.duplicate_rows = [r.source_row for r in group]
    if file_hash(path) != digest:
        raise UserError("File Excel đã thay đổi trong khi đọc. Hãy kiểm tra lại dữ liệu.")
    return Inspection(path, sheet_name, digest, records, info["rows"], blanks, summaries, name_only,
                      header_row, depth, mapping, requested_start, requested_end)


def vars_mapping(mapping):
    from dataclasses import asdict
    return asdict(mapping)
