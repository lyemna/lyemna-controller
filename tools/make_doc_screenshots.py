#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Regenerate the manual's screenshots (docs/user/images/*.png).

    QT_QPA_PLATFORM=offscreen python3 tools/make_doc_screenshots.py [--theme Blue]

Each page is built on its own and grabbed offscreen (the whole main window
can't be: its VTK 3D view crashes without a screen). The
window overview (layout.png) is drawn, not grabbed, and the website's
controller.png is taken by hand from the running simulation. Images are at most
_MAX_WIDTH px wide so the Help page shows them without scrolling sideways;
the same files are used by the repository and the website.

Run it after a UI change that the manual shows, and commit the images.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "user" / "images"
# Fits the Help page's manual pane (page column minus margins and the
# scrollbar) without a sideways scroll.
_MAX_WIDTH = 720
_PAGE_WIDTH = 844   # the right column's page width (850 minus margins)
_UI_FONT_POINT_SIZE = 11  # as main.py


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--theme", default="Blue", help="interface theme (Blue, Dark Blue, White)")
    parser.add_argument("--out", default=str(OUT), help="output folder")
    args = parser.parse_args()

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["LYEMNA_UI_THEME"] = args.theme
    # Pages read nc_files/ etc. from the working directory (next to the ini).
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication([])
    from cnc_ui.interface_config import app_stylesheet, apply_palette
    apply_palette(app)
    app.setStyleSheet(app_stylesheet())
    font = app.font()
    font.setPointSizeF(_UI_FONT_POINT_SIZE)
    app.setFont(font)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    def write(image, name):
        path = out / name
        if not image.save(str(path)):
            raise SystemExit(f"could not write {path}")
        print(f"{path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}  {image.width()}x{image.height()}")

    def save(widget, name, width, height=None, max_width=_MAX_WIDTH, scale=None):
        widget.setParent(None)
        widget.setAttribute(Qt.WA_DontShowOnScreen)
        if height is None:
            widget.setFixedWidth(width)
            height = min(1000, max(widget.sizeHint().height(), widget.minimumSizeHint().height(), 200))
        widget.setFixedSize(width, height)
        widget.show()
        image = widget.grab().toImage()
        target = round(image.width() * scale) if scale else min(max_width, image.width())
        if target != image.width():
            image = image.scaledToWidth(target, Qt.SmoothTransformation)
        write(image, name)
        return image

    from cnc_ui.widgets.fixedside import FixedSideWidget
    from cnc_ui.widgets.settings_dialog import SettingsDialog
    from cnc_ui.widgets.sidebar import SideBarWidget
    from cnc_ui.widgets.stackside import StackSideWidget
    from cnc_ui.widgets.topbar import TopBarWidget

    save(_layout_widget(), "layout.png", 1910, 1010)

    # The top bar is 1910 px wide and short: its left half over its right
    # half, so the text stays readable at the manual's width.
    from PySide6.QtGui import QImage, QPainter
    top = TopBarWidget()
    top.setParent(None)
    top.setAttribute(Qt.WA_DontShowOnScreen)
    top.setFixedSize(1910, max(48, top.sizeHint().height()))
    top.show()
    bar = top.grab().toImage()
    if hasattr(top, "shutdown"):
        top.shutdown()
    half = bar.width() // 2
    stacked = QImage(half, bar.height() * 2 + 6, QImage.Format_RGB32)
    stacked.fill(Qt.black)
    painter = QPainter(stacked)
    painter.drawImage(0, 0, bar, 0, 0, half, bar.height())
    painter.drawImage(0, bar.height() + 6, bar, half, 0, half, bar.height())
    painter.end()
    write(stacked.scaledToWidth(_MAX_WIDTH, Qt.SmoothTransformation), "top-bar.png")
    save(SideBarWidget(), "sidebar.png", 82, 980, scale=0.6)
    save(FixedSideWidget(), "bottom-panel.png", 980)

    pages = {
        "Machine": "machine-page.png", "Program": "program-page.png", "Tools": "tools-page.png",
        "ATC": "atc-page.png", "Probe": "probe-page.png", "Zones": "zones-page.png",
        "Calculator": "calculator-page.png", "Plugins": "plugins-page.png",
        "Design": "design-page.png", "ncCam": "nccam-page.png", "Help": "help-page.png",
    }
    for section, name in pages.items():
        side = StackSideWidget()
        page = side._stack.widget(side._section_index[section]).widget()
        height = 900 if section in ("Program", "Help", "Tools") else None
        save(page, name, _PAGE_WIDTH, height)
    side = StackSideWidget()
    side.tools_tabs.setCurrentIndex(1)
    save(side._stack.widget(side._section_index["Tools"]).widget(), "tool-library.png", _PAGE_WIDTH, 900)

    dialog = SettingsDialog()
    host = QWidget()
    host.resize(1910, 1010)
    dialog.open_over(host, "Interface")
    save(dialog._panel, "settings-dialog.png", 1200, 760)
    return 0


def _layout_widget():
    """The window's regions, drawn to scale (1910 x 1010) with their names."""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPen
    from PySide6.QtWidgets import QWidget

    from cnc_ui.theme import ACCENT, APP_BG, BORDER, BUTTON_BG, PANEL_BG, TEXT_COLOR

    regions = [
        (QRect(0, 0, 1910, 56), "Top bar: status, machine state, badges, clock", BUTTON_BG),
        (QRect(0, 60, 80, 950), "Sidebar", PANEL_BG),
        (QRect(84, 60, 972, 690), "3D view: program, tool, grid, zones", APP_BG),
        (QRect(84, 754, 972, 256), "Bottom panel: Spindle, Feed, Main (Play, Pause, Stop)", PANEL_BG),
        (QRect(1060, 60, 850, 640), "Page of the selected section", PANEL_BG),
        (QRect(1060, 704, 850, 306), "On-screen keyboard", BUTTON_BG),
    ]

    class Layout(QWidget):
        def paintEvent(self, _event):
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor(APP_BG))
            font = QFont(self.font())
            font.setPixelSize(30)
            font.setBold(True)
            painter.setFont(font)
            for rect, label, color in regions:
                painter.fillRect(rect.adjusted(2, 2, -2, -2), QColor(color))
                painter.setPen(QPen(QColor(ACCENT), 4))
                painter.drawRect(rect.adjusted(2, 2, -2, -2))
                painter.setPen(QColor(TEXT_COLOR))
                if rect.width() < 200:
                    painter.save()
                    painter.translate(rect.center())
                    painter.rotate(-90)
                    painter.drawText(QRect(-rect.height() // 2, -rect.width() // 2, rect.height(), rect.width()),
                                     Qt.AlignCenter, label)
                    painter.restore()
                else:
                    painter.drawText(rect.adjusted(20, 10, -20, -10), Qt.AlignCenter | Qt.TextWordWrap, label)
            painter.setPen(QPen(QColor(BORDER), 2))
            painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
            painter.end()

    return Layout()


if __name__ == "__main__":
    sys.exit(main())
