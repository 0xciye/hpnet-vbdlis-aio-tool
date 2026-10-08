"""Render the HPNet icon family (D1 system) from vector sources.

One family: an ink rounded tile with a white mark. The suite, its updater and
installer carry the "H"; every tool carries the same glyph it shows on its
launcher card (launcher_ui.icons.PATHS), so a taskbar full of HPNet windows
reads as one product with distinguishable tools.

Run from the repository root: python tools/create_hpnet_icons.py
"""
from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QByteArray, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

from launcher_ui.icons import PATHS  # noqa: E402
from tools.vbdlis_excel_builder.tools.create_app_icon import windows_icon  # noqa: E402

INK = "#0F1115"
EDGE = "#2A2E36"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
TILE = f'<rect x="8" y="8" width="240" height="240" rx="56" fill="{INK}" stroke="{EDGE}" stroke-width="4"/>'
H_MARK = '<path d="M80 64h32v48h32V64h32v128h-32v-50h-32v50H80z" fill="#FFFFFF"/>'

ICONS = {
    # relative output (without extension) -> mark
    "src/tools/vbdlis_excel_builder/resources/app_icon": "H",
    "src/tools/notice_builder/assets/app_icon": "notice",
    "src/tools/hpnet_file_generator/assets/app_icon": "rename",
    "src/tools/duplicate_parcel/assets/app_icon": "duplicate_parcel",
    "src/tools/data_normalizer/assets/app_icon": "excel",
    "src/tools/signed_pdf_cleaner/app_icon": "cleaner",
    "src/tools/signed_pdf_cleaner/icon": "cleaner",
    "src/nodes_tools/Downloader/app_icon": "downloader",
    "src/nodes_tools/Upload/app_icon": "upload",
    "src/nodes_tools/Duyet/app_icon": "approve",
}


def svg_for(mark: str) -> str:
    if mark == "H":
        body = H_MARK
    else:
        # 24px glyph centred at 6.5x: a 156px drawing area inside the 240px tile.
        body = (f'<g transform="translate(50 50) scale(6.5)" fill="none" stroke="#FFFFFF" stroke-width="1.9" '
                f'stroke-linecap="round" stroke-linejoin="round">{PATHS[mark]}</g>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">{TILE}{body}</svg>'


def render(svg: str, size: int = 512) -> Image.Image:
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    if not renderer.isValid():
        raise RuntimeError("Invalid icon SVG")
    canvas = QImage(size, size, QImage.Format_ARGB32)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    buffer = QByteArray()
    from PySide6.QtCore import QBuffer
    stream = QBuffer(buffer)
    stream.open(QBuffer.WriteOnly)
    canvas.save(stream, "PNG")
    return Image.open(BytesIO(bytes(buffer))).convert("RGBA")


def main() -> None:
    QGuiApplication.instance() or QGuiApplication([])
    for relative, mark in ICONS.items():
        base = ROOT / relative
        svg = svg_for(mark)
        image = render(svg)
        base.with_suffix(".ico").write_bytes(windows_icon(image, [(s, s) for s in SIZES]))
        if relative.endswith("resources/app_icon"):
            base.with_suffix(".svg").write_text(svg + "\n", encoding="utf-8")
            image.save(base.with_suffix(".png"))
        print(f"ICON_READY: {mark} -> {base.with_suffix('.ico').relative_to(ROOT)}")
    favicon = ROOT / "server/static/favicon.svg"
    favicon.write_text(svg_for("H") + "\n", encoding="utf-8")
    print(f"ICON_READY: H -> {favicon.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
