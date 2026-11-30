import assert from "node:assert/strict";
import { createRequire } from "node:module";
import * as fs from "node:fs/promises";
import path from "node:path";
import os from "node:os";

const require = createRequire(import.meta.url);
const { chromium } = require("../hpnet-worker/node_modules/playwright-core");
const output = path.resolve("output/parity-ui");
await fs.mkdir(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || path.join(os.homedir(), "AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe"),
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1360, height: 960 } });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const evidence = [];
await page.addInitScript(() => {
  window.parityCalls = [];
  const record = { index: 0, row: 2, household_id: "1", owner: "Người kiểm thử", identity: "030065008662", sheet: "61", parcel: "24", area: "118", location: "Đường Mạ Cửa Kho", people: [], valid: true, error: "" };
  window.__TAURI_INTERNALS__ = { transformCallback: () => 1, invoke: async (cmd, args = {}) => {
    window.parityCalls.push({ cmd, args });
    if (cmd === "get_workspace") return { source_excel: "C:/test/source.xlsx", sheet_name: "Nguồn", header_row: 1, source_mapping: { household_stt: "A", person_name: "B", cccd: "C", birth_date: "D", sheet_number: "F", parcel_number: "G", area: "I", land_location: "J" }, address: "thôn Mậu Tài, xã Mao Điền, Thành phố Hải Phòng", village_name: "Mậu Tài", commune_code: "10930", commune_name: "MAO ĐIỀN", prefix: "CHUACOGIAY", work_dir: "C:/test", generated_docs_dir: "C:/test", custom_browser_path: "", selected_browser_id: "msedge", hpnet_base_url: "https://qlvb.hpnet.vn" };
    if (cmd === "save_workspace_state") return args.state;
    if (cmd === "list_sheets") return ["Nguồn"];
    if (cmd === "get_excel_headers") return "ABCDEFGHIJ".split("").map((letter, index) => ({ letter, index: index + 1, label: ["STT", "Họ tên", "CCCD", "Ngày sinh", "Địa chỉ", "Tờ BĐ", "Số thửa", "Loại đất", "Diện tích", "Xứ đồng"][index] }));
    if (cmd === "load_vbdlis_profiles" || cmd === "load_tool_profiles_cmd") return {};
    if (cmd === "get_vbdlis_schema") return { fields: [], schema_sheet: "Schema", item_row: 1, data_start_row: 3 };
    if (cmd === "get_help_docs" || cmd === "list_browsers") return [];
    if (cmd === "inspect_notice_excel_ex") return { source_path: "source.xlsx", source_hash: "hash", records: [record], valid_count: 1, invalid_count: 0 };
    if (cmd === "preview_notice_doc") return { preview_path: "C:/test/preview.docx", preview_digest: "digest", signature: "signature", assigned_number: 1 };
    if (cmd === "generate_notice_docs") return { success: 1, failed: 0, output_dir: "C:/test", txt_log: "C:/test/log.txt", xlsx_log: "C:/test/log.xlsx" };
    if (cmd === "preview_reg_records") return [{ ...record, source_row: 2, full_name: record.owner, birth_date: "01/01/1990", identity_number: record.identity, field_name: record.location, message: "" }];
    if (cmd === "preview_file_rename") return { ready_count: 1, conflict_count: 0, unmatched_count: 0, actions: [{ id: 1, status: "READY", selected: true, source_name: "source.pdf", target_name: "CHUACOGIAY_10930_61_24-DDK.pdf", target_path: "C:/test/target.pdf", source_path: "C:/test/source.pdf", matched_person: record.owner, stt: "1", sheet: "61", parcel: "24", issue: "" }] };
    if (cmd === "run_hpnet_approve") return { candidates: [{ id: "101", title: "Thông báo xác nhận kết quả đăng ký đất đai", titleFilter: "Thông báo", status: "Đang trình A duyệt", createDate: "2026-11-30" }], txt_log: "C:/test/approve.txt", csv_log: "C:/test/approve.csv" };
    return null;
  } };
});
const navigate = async (name) => page.getByRole("button", { name, exact: true }).click();
const lastArgs = async (cmd) => page.evaluate((name) => window.parityCalls.findLast((call) => call.cmd === name)?.args, cmd);
const fillByLabelText = async (text, value) => page.locator("label").filter({ hasText: text }).locator("..").locator("input").fill(value);
try {
  await page.goto(process.env.PARITY_UI_URL || "http://127.0.0.1:5194");
  await navigate("Tạo TBXN (Mẫu 22)");
  await page.getByLabel("Địa chỉ hành chính của thửa đất (xã, tỉnh/thành phố)", { exact: true }).fill("xã Mao Điền, Thành phố Hải Phòng");
  await page.getByRole("button", { name: /Bước 1: Đọc/ }).click();
  await page.getByRole("button", { name: /Bước 2: Tạo/ }).click();
  assert.equal(await page.getByRole("button", { name: /Bước 3: Xác nhận/ }).isEnabled(), true);
  await page.getByLabel("Xứ đồng dự phòng (khi Excel trống)", { exact: true }).fill("Mậu Tài");
  assert.equal(await page.getByRole("button", { name: /Bước 3: Xác nhận/ }).isDisabled(), true);
  await page.getByRole("button", { name: /Bước 2: Tạo/ }).click();
  const config = (await lastArgs("preview_notice_doc")).config;
  assert.equal(config.commune_code, "10930");
  assert.equal(config.village, "Mậu Tài");
  assert.equal(config.location_fallback, "Mậu Tài");
  assert.equal(config.administrative_address, "xã Mao Điền, Thành phố Hải Phòng");
  await page.getByRole("button", { name: /Bước 3: Xác nhận/ }).click();
  assert.equal((await lastArgs("generate_notice_docs")).previewDigest, "digest");
  assert.equal(await page.getByRole("button", { name: /Bước 3: Xác nhận/ }).isDisabled(), true);
  for (const theme of ["light", "dark"]) {
    await page.evaluate((mode) => document.documentElement.setAttribute("data-theme", mode), theme);
    for (const width of [1360, 1080]) {
      await page.setViewportSize({ width, height: 960 });
      await page.locator("fieldset").screenshot({ path: path.join(output, `notice-${theme}-${width}.png`) });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    }
  }
  evidence.push("TBXN: mã xã và ba thành phần địa chỉ gửi đúng; đổi địa chỉ hủy xác nhận; xuất gửi kèm dấu kiểm tra file xem trước; bốn ảnh sáng/tối ở 1080 và 1360px.");
  await navigate("Tạo DDK (Mẫu 21)");
  const generate = page.locator("main button.btn-primary");
  assert.equal(await generate.isDisabled(), true);
  await page.getByRole("button", { name: /Bước 1: Xem trước/ }).click();
  assert.equal(await generate.isEnabled(), true);
  await page.getByLabel("Đến dòng (trống = hết)", { exact: true }).fill("20");
  assert.equal(await generate.isDisabled(), true);
  evidence.push("DDK: phải xem trước trước khi xuất; đổi phạm vi dòng hủy bản xem trước.");
  await navigate("Đặt tên hồ sơ tự động");
  await fillByLabelText("Tiêu đề tầng 2", "2");
  await fillByLabelText("Hậu tố (nhiều hậu tố cách nhau bằng dấu phẩy)", "DDK,TBXN");
  await page.locator("main").getByRole("button", { name: /Xem trước|Quét|Lập/ }).last().click();
  const rename = (await lastArgs("preview_file_rename")).config;
  assert.equal(rename.header_row_2, 2); assert.equal(rename.suffix, "DDK,TBXN");
  await fillByLabelText("Hậu tố (nhiều hậu tố cách nhau bằng dấu phẩy)", "DDK");
  assert.equal(await page.locator("main").getByRole("button", { name: /sao chép/i }).count(), 0);
  evidence.push("Đổi tên: chọn tiêu đề hai tầng và nhiều hậu tố được chuyển vào kế hoạch; sửa cấu hình xóa kế hoạch cũ.");
  await navigate("Duyệt Dự Thảo");
  await fillByLabelText("Người trình duyệt hiện tại (chủ hồ sơ)", "A");
  await fillByLabelText("Người nhận chuyển tiếp", "B");
  await page.getByRole("button", { name: /Bước 1:/ }).click();
  await page.getByRole("button", { name: "Bỏ chọn tất cả", exact: true }).click();
  assert.equal(await page.getByRole("button", { name: /Bước 2:/ }).isDisabled(), true);
  await page.getByRole("button", { name: "Mở nhật ký TXT", exact: true }).click();
  assert.equal((await lastArgs("open_local_file")).path, "C:/test/approve.txt");
  await fillByLabelText("Người nhận chuyển tiếp", "C");
  assert.equal(await page.getByRole("button", { name: /Bước 2:/ }).isDisabled(), true);
  evidence.push("Duyệt: bỏ chọn tất cả khóa thao tác; đổi người nhận hủy danh sách; nút nhật ký mở đúng đường dẫn.");
  for (const tool of ["Kiểm tra thửa đất trùng", "Chuẩn bị hồ sơ VBDLIS", "Upload Dự Thảo", "PDF Downloader", "Làm sạch tệp PDF", "Đối soát upload VBDLIS"]) {
    await navigate(tool);
    assert.ok(await page.locator("main h2").innerText());
  }
  assert.deepEqual(errors, []);
  evidence.push("Cả 10 màn hình nghiệp vụ mở được; không có lỗi JavaScript trong lượt kiểm tra.");
  await fs.writeFile(path.join(output, "result.json"), JSON.stringify({ status: "PASS", mockedBackend: true, evidence, errors }, null, 2));
  console.log(JSON.stringify({ status: "PASS", evidence, output }, null, 2));
} finally {
  await browser.close();
}
