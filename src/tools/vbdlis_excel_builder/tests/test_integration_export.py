from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

from tools.vbdlis_excel_builder.core import BuilderService
from tools.vbdlis_excel_builder.models import MappingProfile


PROJECT = Path(__file__).resolve().parents[1]


class IntegrationExportTests(unittest.TestCase):
    def test_source_to_output_and_audit_report(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            source = temp / "nguon.xlsx"
            workbook = Workbook()
            ws = workbook.active
            ws.title = "Du lieu"
            ws.append(["STT", "Họ và tên", "CCCD", "Ngày sinh", "Số tờ", "Số thửa", "Diện tích", "Xứ đồng", "Số GCN"])
            ws.append([1, "Nguyễn Văn A", "031080001234", "1980", 10, 300, 100, "", ""])
            ws.append([None, "Trần Thị B", "031185001235", "1985", 20, 400, 200, "Xứ Hai", "CS001"])
            ws.append([None, "TỔNG DT", None, None, None, None, 300])
            workbook.save(source)
            workbook.close()

            service = BuilderService(
                PROJECT / "resources" / "BieuMauThuThapThongTinGiayChungNhan.xlsx",
                PROJECT / "config" / "template_schema.json",
                diagnostics_dir=temp / "logs",
            )
            profile = MappingProfile(
                commune_code="10930",
                address="Thôn Test, Xã Test, Thành phố Hải Phòng",
                output_folder=str(temp),
                output_filename="ket_qua.xlsx",
                export_audit_report=True,
                source_mapping={
                    "household_stt": "A",
                    "person_name": "B",
                    "cccd": "C",
                    "birth_date": "D",
                    "sheet_number": "E",
                    "parcel_number": "F",
                    "area": "G",
                    "land_location": "H",
                    "gcn_issue_number": "I",
                },
            )
            process_progress = []
            result = service.process(
                source,
                "Du lieu",
                1,
                profile,
                progress=lambda value, message: process_progress.append((value, message)),
            )
            self.assertTrue(result.can_export, [issue.to_dict() for issue in result.issues])
            self.assertEqual(result.stats["output_rows"], 4)
            self.assertEqual(result.stats["people"], 2)
            self.assertEqual(result.stats["summary_rows_skipped"], 1)
            export_progress = []
            output, report, verification = service.export(
                result,
                profile,
                temp,
                "ket_qua.xlsx",
                progress=lambda value, message: export_progress.append((value, message)),
            )
            self.assertTrue(verification["pass"])
            self.assertTrue(output.exists())
            self.assertIsNotNone(report)
            self.assertTrue(report.exists())
            self.assertEqual(process_progress[-1][0], 100)
            self.assertEqual(export_progress[-1][0], 100)
            self.assertEqual(
                [value for value, _ in export_progress],
                sorted(value for value, _ in export_progress),
            )
            produced = load_workbook(output, read_only=False)
            self.assertEqual([produced.active[f"K{row}"].value for row in range(5, 9)],
                             ["Nam", "Nữ", "Nam", "Nữ"])
            self.assertEqual([produced.active[f"H{row}"].value for row in range(5, 9)],
                             ["NGUYỄN VĂN A", "TRẦN THỊ B", "NGUYỄN VĂN A", "TRẦN THỊ B"])
            legacy = "CHUACOGIAY_10930_10_300"
            self.assertEqual([produced.active[f"C{row}"].value for row in range(5, 9)],
                             [legacy, legacy, "CS001", "CS001"])
            self.assertEqual([produced.active[f"AX{row}"].value for row in range(5, 9)], [
                f"{legacy}-TBXN.pdf, {legacy}-DDK.pdf",
                f"{legacy}-TBXN.pdf, {legacy}-DDK.pdf",
                "CS001-GCN.pdf, CS001-GT.pdf",
                "CS001-GCN.pdf, CS001-GT.pdf",
            ])
            # Long VBDLIS values (especially Mục 49 file names) must remain
            # readable when the generated workbook is opened.
            self.assertGreaterEqual(produced.active.column_dimensions["AX"].width, 60)
            produced.close()
            report_wb = load_workbook(report, read_only=True)
            self.assertEqual(report_wb.sheetnames, ["Tong_quan", "Theo_ho", "Canh_bao", "GCN", "Mapping"])
            skipped = [row for row in report_wb["Canh_bao"].iter_rows(min_row=2, values_only=True)
                       if row[1] == "SUMMARY_ROW_SKIPPED"]
            self.assertEqual([(row[0], row[2], row[6]) for row in skipped], [("THÔNG TIN", 4, "TỔNG DT")])
            summary = dict(report_wb["Tong_quan"].iter_rows(min_row=2, max_col=2, values_only=True))
            self.assertEqual(summary["Số dòng tổng hợp đã bỏ qua"], 1)
            report_wb.close()

    def test_export_page_shows_percentage_progress(self):
        from PySide6.QtWidgets import QApplication

        from tools.vbdlis_excel_builder.ui.export_page import ExportPage

        app = QApplication.instance() or QApplication(["vbdlis-progress-test", "-platform", "offscreen"])
        page = ExportPage()
        page.show()
        page.set_busy(True, "Đang tạo file VBDLIS")
        page.set_progress(42, "Đang ghi dữ liệu")
        app.processEvents()

        self.assertTrue(page.progress.isTextVisible())
        self.assertEqual((page.progress.minimum(), page.progress.maximum()), (0, 100))
        self.assertEqual(page.progress.value(), 42)
        self.assertEqual(page.progress.format(), "%p%")
        self.assertIn("42%", page.stats.text())
        page.close()

    def test_settings_explains_item2_gcn_and_prefix_fallback_scope(self):
        from PySide6.QtWidgets import QApplication

        from tools.vbdlis_excel_builder.ui.settings_page import SettingsPage

        app = QApplication.instance() or QApplication(["vbdlis-settings-test", "-platform", "offscreen"])
        page = SettingsPage()
        page.commune_code.setText("01001")
        page.prefix.setText("CHUACAPGIAY")
        page.item2.setText("{{PREFIX}}_{{MADVHC}}_{{SOTO}}_{{SOTHUA}}")
        app.processEvents()

        self.assertEqual(page.item2_label.text(), "Mục 2 khi chưa có GCN")
        self.assertEqual(page.prefix_label.text(), "Tiền tố hồ sơ fallback")
        self.assertIn("Có GCN → CS123456", page.item2_preview.text())
        self.assertIn("Chưa có GCN → CHUACAPGIAY_01001_12_105", page.item2_preview.text())
        self.assertIn("Không ảnh hưởng Mục 2", page.prefix.toolTip())
        page.close()

    def test_main_window_can_run_two_background_jobs_sequentially(self):
        from PySide6.QtWidgets import QApplication

        from tools.vbdlis_excel_builder.ui.main_window import MainWindow

        app = QApplication.instance() or QApplication(["vbdlis-sequential-test", "-platform", "offscreen"])
        window = MainWindow()
        completed = []

        for label in ("file-1", "file-2"):
            window._run_worker(
                lambda progress, value=label: (progress(100, value), value)[1],
                completed.append,
                label,
            )
            deadline = time.monotonic() + 5
            while window._active_workers and time.monotonic() < deadline:
                app.processEvents()
            app.processEvents()
            self.assertFalse(window._active_workers)

        self.assertEqual(completed, ["file-1", "file-2"])
        window.close()

    def test_process_key_distinguishes_different_source_files(self):
        from tools.vbdlis_excel_builder.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            first = temp / "file-1.xlsx"
            second = temp / "file-2.xlsx"
            first.write_bytes(b"same")
            second.write_bytes(b"same")
            profile = MappingProfile()

            first_key = MainWindow._process_key((first, "Sheet1", 1, None, profile))
            second_key = MainWindow._process_key((second, "Sheet1", 1, None, profile))

            self.assertNotEqual(first_key, second_key)


if __name__ == "__main__":
    unittest.main()
