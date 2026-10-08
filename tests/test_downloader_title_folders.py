"""PDF Downloader saves each trích yếu into its own folder under the parent folder."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = ROOT / "src" / "nodes_tools" / "runtime" / "node.exe"
SCRIPT = ROOT / "src" / "nodes_tools" / "Downloader" / "HPNet PDF Downloader - VNEID APP" / "hpnet-downloader.cjs"

# Fake Edge/HPNet: four trích yếu, each document carries one TBXN PDF.
RUNNER = r"""
const { main } = require(process.argv[2]);
const titles = JSON.parse(process.argv[4]);
const records = [];
titles.forEach((title, t) => {
  for (let i = 1; i <= 3; i++) records.push({ VanbanDiId: t * 10 + i, OrderIndex: t * 10 + i, Name: "TB-ĐKĐĐ", TrichYeu: `${title} thửa ${i}` });
});
records.push({ VanbanDiId: 999, OrderIndex: 999, Name: "TB-ĐKĐĐ", TrichYeu: "Văn bản khác" });
const json = (body) => ({ ok: () => true, status: () => 200, headers: () => ({}), url: () => "https://qlvb.hpnet.vn/x", json: async () => body });
const page = { url: () => "https://qlvb.hpnet.vn/?action=101", goto: async () => {}, bringToFront: async () => {} };
const context = {
  pages: () => [page], newPage: async () => page, close: async () => {},
  request: {
    post: async () => json({ Result: "OK", TotalRecordCount: records.length, Records: records }),
    get: async (url) => {
      const detail = /VanbanDiId=(\d+)/.exec(url);
      if (detail) return json({ Result: "OK", files: [{ FilePath: `https://qlvb.hpnet.vn/f/${detail[1]}.pdf`, FileName: `CHUACOGIAY_10930_50_${detail[1]}-TBXN.signed.pdf` }] });
      return { ok: () => true, status: () => 200, headers: () => ({}), url: () => url, body: async () => Buffer.from(`%PDF-${url}`) };
    },
  },
};
main({ configPath: process.argv[3], chromium: { launchPersistentContext: async () => context } }).catch((error) => { console.error(error.message); process.exit(1); });
"""


def run(tmp_path, **overrides):
    titles = ["Thông báo xác nhận - Lê Vũ", "Thông báo xác nhận - Đức Tân", "TB: Mao Điền / Thôn 3", "Kế hoạch đo đạc"]
    config = {"documentScope": "filtered", "fileNameMode": "legacy", "communeCode": "10930",
              "titleFilterEnabled": True, "allowedTitles": titles, "readFilter": "all",
              "outputDir": str(tmp_path / "TBXN"), **overrides}
    config_path = tmp_path / "cau_hinh.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    runner = tmp_path / "runner.cjs"
    runner.write_text(RUNNER, encoding="utf-8")
    result = subprocess.run([str(NODE), str(runner), str(SCRIPT), str(config_path), json.dumps(titles, ensure_ascii=False)],
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    return tmp_path / "TBXN", titles


def pdfs(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.pdf"))


def test_each_title_gets_its_own_subfolder(tmp_path):
    parent, _ = run(tmp_path, titleFolderMode="by_title")
    folders = sorted(p.name for p in parent.iterdir() if p.is_dir())
    assert folders == sorted(["Thông báo xác nhận - Lê Vũ", "Thông báo xác nhận - Đức Tân", "TB_ Mao Điền _ Thôn 3", "Kế hoạch đo đạc"])
    assert pdfs(parent / "Thông báo xác nhận - Lê Vũ") == [f"CHUACOGIAY_10930_50_{i}-TBXN.signed.pdf" for i in (1, 2, 3)]
    assert len(pdfs(parent)) == 12
    assert not list(parent.glob("*.pdf"))


def test_split_limit_applies_inside_each_title_folder(tmp_path):
    parent, _ = run(tmp_path, titleFolderMode="by_title", splitFolderEnabled=True, splitFolderLimit=2)
    title = parent / "Kế hoạch đo đạc"
    assert sorted(p.name for p in title.iterdir()) == ["Kế hoạch đo đạc_001", "Kế hoạch đo đạc_002"]
    assert len(pdfs(title / "Kế hoạch đo đạc_001")) == 2 and len(pdfs(title / "Kế hoạch đo đạc_002")) == 1


def test_custom_folder_per_title_and_default_for_the_rest(tmp_path):
    own = tmp_path / "Riêng Lê Vũ"
    parent, _ = run(tmp_path, titleFolderMode="custom", titleFolders={"Thông báo xác nhận - Lê Vũ": str(own)})
    assert pdfs(own) == [f"CHUACOGIAY_10930_50_{i}-TBXN.signed.pdf" for i in (1, 2, 3)]
    assert not (parent / "Thông báo xác nhận - Lê Vũ").exists()
    assert len(pdfs(parent / "Thông báo xác nhận - Đức Tân")) == 3


def test_single_folder_mode_is_unchanged(tmp_path):
    parent, _ = run(tmp_path)
    assert len(list(parent.glob("*.pdf"))) == 12
    assert not [p for p in parent.iterdir() if p.is_dir()]

