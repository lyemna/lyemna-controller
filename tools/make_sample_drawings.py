#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Make sample part drawings to try Help > Drawings during development.

    QT_QPA_PLATFORM=offscreen python3 tools/make_sample_drawings.py [--install]

Writes the same made-up part (a 200 x 100 mm plate with four holes and a
pocket, with dimensions and a title block) as PDF (two pages, for the page
buttons), SVG, PNG, JPG and BMP to tests/fixtures/drawings/, where the tests
open each one. --install also copies them to drawings/samples/ next to the
ini, the folder the Help page's file browser opens, which is gitignored.

The files are committed; rerun this only to change them. Sizes are kept
small (BMP is 1-bit) so the repository doesn't grow.
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "drawings"
INSTALL = ROOT / "drawings" / "samples"
NAME = "sample-plate"
SHEET_MM = (297.0, 210.0)   # A4 landscape
RASTER_WIDTH = 1600


def _draw_sheet(painter, width, height, page, pages):
    """Draw page `page` of the sheet on a width x height device (any units:
    everything is scaled from millimetres)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QFont, QPen

    scale = min(width / SHEET_MM[0], height / SHEET_MM[1])
    painter.save()
    painter.fillRect(QRectF(0, 0, width, height), Qt.white)
    painter.scale(scale, scale)
    painter.setRenderHint(painter.RenderHint.Antialiasing)

    def pen(mm, style=Qt.SolidLine):
        p = QPen(Qt.black, mm)
        p.setStyle(style)
        p.setCosmetic(False)
        return p

    def text(x, y, string, size=3.5, bold=False, align=Qt.AlignLeft):
        # Pixel size, not point size: points depend on the device's DPI
        # (PDF 300, SVG, image 96), pixels follow the mm scale on all of
        # them. Drawn 10x larger and scaled down because pixel sizes are
        # whole numbers.
        font = QFont("DejaVu Sans")
        font.setPixelSize(round(size * 10))
        font.setBold(bold)
        painter.save()
        painter.translate(x, y)
        painter.scale(0.1, 0.1)
        painter.setFont(font)
        left = -1000 if align & Qt.AlignHCenter else 0
        painter.drawText(QRectF(left, -size * 10, 2000, size * 16), align | Qt.AlignVCenter, string)
        painter.restore()

    # Border and title block
    painter.setPen(pen(0.5))
    painter.setBrush(Qt.NoBrush)
    painter.drawRect(QRectF(10, 10, SHEET_MM[0] - 20, SHEET_MM[1] - 20))
    block = QRectF(SHEET_MM[0] - 110, SHEET_MM[1] - 40, 100, 30)
    painter.drawRect(block)
    painter.setPen(pen(0.25))
    painter.drawLine(QPointF(block.left(), block.top() + 12), QPointF(block.right(), block.top() + 12))
    painter.drawLine(QPointF(block.left() + 50, block.top() + 12), QPointF(block.left() + 50, block.bottom()))
    text(block.left() + 3, block.top() + 6, "LYEMNA - SAMPLE PLATE", 5, bold=True)
    text(block.left() + 3, block.top() + 18, "Material: AL 6061, 10 mm", 3)
    text(block.left() + 3, block.top() + 24, "Units: mm   Scale 1:1", 3)
    text(block.left() + 53, block.top() + 18, "For testing only", 3)
    text(block.left() + 53, block.top() + 24, f"Sheet {page + 1} / {pages}", 3, bold=True)

    if page == 0:
        _draw_plate(painter, pen, text)
    else:
        _draw_hole_table(painter, pen, text)
    painter.restore()


def _draw_plate(painter, pen, text):
    """Top view: plate, holes, pocket and their dimensions."""
    from PySide6.QtCore import QPointF, QRectF, Qt

    ox, oy, w, h = 40.0, 50.0, 200.0, 100.0   # plate corner on the sheet
    text(ox, 25, "TOP VIEW", 6, bold=True)
    painter.setPen(pen(0.5))
    painter.drawRect(QRectF(ox, oy, w, h))
    holes = [(15, 15), (185, 15), (15, 85), (185, 85)]
    for hx, hy in holes:
        painter.drawEllipse(QPointF(ox + hx, oy + hy), 4.25, 4.25)
    painter.drawRoundedRect(QRectF(ox + 60, oy + 25, 80, 50), 6, 6)

    # Centre lines
    painter.setPen(pen(0.18, Qt.DashDotLine))
    for hx, hy in holes:
        painter.drawLine(QPointF(ox + hx - 7, oy + hy), QPointF(ox + hx + 7, oy + hy))
        painter.drawLine(QPointF(ox + hx, oy + hy - 7), QPointF(ox + hx, oy + hy + 7))
    painter.drawLine(QPointF(ox + w / 2, oy - 5), QPointF(ox + w / 2, oy + h + 5))
    painter.drawLine(QPointF(ox - 5, oy + h / 2), QPointF(ox + w + 5, oy + h / 2))

    # Dimensions
    painter.setPen(pen(0.18))

    def hdim(x1, x2, y, label):
        painter.drawLine(QPointF(x1, y), QPointF(x2, y))
        for x in (x1, x2):
            painter.drawLine(QPointF(x, y - 2), QPointF(x, y + 2))
        text((x1 + x2) / 2, y - 2.5, label, 3.5, align=Qt.AlignHCenter)

    def vdim(y1, y2, x, label):
        painter.drawLine(QPointF(x, y1), QPointF(x, y2))
        for y in (y1, y2):
            painter.drawLine(QPointF(x - 2, y), QPointF(x + 2, y))
        painter.save()
        painter.translate(x - 2.5, (y1 + y2) / 2)
        painter.rotate(-90)
        text(0, 0, label, 3.5, align=Qt.AlignHCenter)
        painter.restore()

    hdim(ox, ox + w, oy + h + 12, "200")
    hdim(ox, ox + 15, oy - 8, "15")
    hdim(ox + 60, ox + 140, oy + h + 22, "80 (pocket)")
    vdim(oy, oy + h, ox - 12, "100")
    vdim(oy, oy + 15, ox + w + 10, "15")
    vdim(oy + 25, oy + 75, ox + w + 20, "50")
    text(ox + 150, oy - 8, "4x Ø8.5 THRU", 3.5)
    text(ox + 65, oy + 40, "POCKET 5 DEEP, R6", 3.5)
    text(ox, oy + h + 30, "Work zero: X0 Y0 at the lower-left corner, Z0 on top.", 3.5)


def _draw_hole_table(painter, pen, text):
    """Second page: a hole table, to check the page buttons."""
    from PySide6.QtCore import QPointF

    text(40, 25, "HOLE TABLE", 6, bold=True)
    rows = [("Hole", "X", "Y", "Ø", "Depth"),
            ("A1", "15", "15", "8.5", "THRU"),
            ("A2", "185", "15", "8.5", "THRU"),
            ("A3", "15", "85", "8.5", "THRU"),
            ("A4", "185", "85", "8.5", "THRU"),
            ("P1", "100", "50", "80 x 50 R6", "5")]
    x0, y0, cw, rh = 40.0, 40.0, 30.0, 9.0
    painter.setPen(pen(0.25))
    for r in range(len(rows) + 1):
        painter.drawLine(QPointF(x0, y0 + r * rh), QPointF(x0 + cw * 5, y0 + r * rh))
    for c in range(6):
        painter.drawLine(QPointF(x0 + c * cw, y0), QPointF(x0 + c * cw, y0 + rh * len(rows)))
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            text(x0 + c * cw + 2, y0 + r * rh + rh / 2 + 1.5, cell, 3.5, bold=(r == 0))


def _raster(width):
    from PySide6.QtGui import QImage, QPainter
    height = round(width * SHEET_MM[1] / SHEET_MM[0])
    image = QImage(width, height, QImage.Format_RGB32)
    painter = QPainter(image)
    _draw_sheet(painter, width, height, 0, 2)
    painter.end()
    return image


def make(out):
    from PySide6.QtCore import QMarginsF, QRectF, QSize, Qt
    from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
    from PySide6.QtSvg import QSvgGenerator

    out.mkdir(parents=True, exist_ok=True)
    written = []

    pdf_path = out / f"{NAME}.pdf"
    writer = QPdfWriter(str(pdf_path))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape, QMarginsF()))
    writer.setResolution(300)
    writer.setTitle("Lyemna sample plate")
    painter = QPainter(writer)
    for page in range(2):
        if page:
            writer.newPage()
        _draw_sheet(painter, writer.width(), writer.height(), page, 2)
    painter.end()
    written.append(pdf_path)

    svg_path = out / f"{NAME}.svg"
    generator = QSvgGenerator()
    generator.setFileName(str(svg_path))
    generator.setSize(QSize(int(SHEET_MM[0] * 4), int(SHEET_MM[1] * 4)))
    generator.setViewBox(QRectF(0, 0, SHEET_MM[0] * 4, SHEET_MM[1] * 4))
    generator.setTitle("Lyemna sample plate")
    painter = QPainter(generator)
    _draw_sheet(painter, SHEET_MM[0] * 4, SHEET_MM[1] * 4, 0, 2)
    painter.end()
    written.append(svg_path)

    image = _raster(RASTER_WIDTH)
    for ext, kwargs in (("png", {}), ("jpg", {"quality": 85})):
        path = out / f"{NAME}.{ext}"
        if not image.save(str(path), **kwargs):
            raise RuntimeError(f"could not write {path}")
        written.append(path)
    # 1-bit BMP: BMP isn't compressed, and a line drawing needs no grey.
    bmp = image.convertToFormat(QImage.Format_Mono, Qt.ThresholdDither)
    bmp_path = out / f"{NAME}.bmp"
    if not bmp.save(str(bmp_path)):
        raise RuntimeError(f"could not write {bmp_path}")
    written.append(bmp_path)
    for path in written:
        os.chmod(path, 0o644)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(OUT), help="output folder")
    parser.add_argument("--install", action="store_true",
                        help=f"also copy them to {INSTALL.relative_to(ROOT)}/")
    args = parser.parse_args()

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])  # noqa: F841 (fonts need it)

    written = make(Path(args.out))
    for path in written:
        print(f"{path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}  {path.stat().st_size // 1024} KB")
    if args.install:
        INSTALL.mkdir(parents=True, exist_ok=True)
        for path in written:
            shutil.copy2(path, INSTALL / path.name)
        print(f"copied to {INSTALL.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
