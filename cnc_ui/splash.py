# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Startup splash screen, configured from the ini's [SPLASH] section:

    [SPLASH]
    TIME = 2.5          # seconds on screen (0 = no splash)
    SIZE = 640 x 400    # width x height in px
    RADIUS = 24         # rounded corner radius in px
    OPACITY = 0.95      # 0.1 (very transparent) .. 1 (opaque)
"""

import configparser
import logging
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from .version import APP_VERSION

log = logging.getLogger(__name__)

_LOGO = Path(__file__).resolve().parent / "icons" / "logo_01.png"
_BG_TOP = QColor("#152d45")
_BG_BOTTOM = QColor("#0c1b2b")
_TEXT = QColor("#e6edf8")
_VERSION_TEXT = QColor("#8a93a6")


@dataclass
class SplashConfig:
    time_s: float = 2.5
    width: int = 640
    height: int = 400
    radius: int = 24
    opacity: float = 0.95


def load_splash_config(ini_path):
    """[SPLASH] from the ini; any missing or invalid value keeps its default
    (and is logged)."""
    config = SplashConfig()
    # LinuxCNC inis repeat keys (HALFILE, ...) and may hold '%' or ':' in
    # values, so: duplicates allowed, '=' only, no interpolation.
    parser = configparser.ConfigParser(
        inline_comment_prefixes=("#", ";"), strict=False, delimiters=("=",), interpolation=None
    )
    try:
        parser.read(ini_path, encoding="utf-8")
    except configparser.Error as exc:
        log.warning("splash: can't read %s (%s); using defaults", ini_path, exc)
        return config
    if not parser.has_section("SPLASH"):
        return config
    section = parser["SPLASH"]

    def number(key, cast, low, high):
        raw = section.get(key)
        if raw is None:
            return None
        try:
            value = cast(raw)
        except ValueError:
            log.warning("splash: %s = %r is not a number; using the default", key, raw)
            return None
        if not low <= value <= high:
            log.warning("splash: %s = %s outside %s..%s; using the default", key, raw, low, high)
            return None
        return value

    time_s = number("TIME", float, 0.0, 30.0)
    if time_s is not None:
        config.time_s = time_s
    radius = number("RADIUS", int, 0, 200)
    if radius is not None:
        config.radius = radius
    opacity = number("OPACITY", float, 0.1, 1.0)
    if opacity is not None:
        config.opacity = opacity

    size = section.get("SIZE")
    if size is not None:
        try:
            width, height = (int(part) for part in size.lower().replace(" ", "").split("x"))
            if not (200 <= width <= 4000 and 150 <= height <= 4000):
                raise ValueError
            config.width, config.height = width, height
        except ValueError:
            log.warning("splash: SIZE = %r should be like '640 x 400'; using the default", size)
    return config


class SplashScreen(QWidget):
    """Frameless, centered, rounded logo card shown while the app loads."""

    def __init__(self, config):
        super().__init__(
            None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self._config = config
        self._logo = QPixmap(str(_LOGO))
        # Corners outside the rounded card stay see-through.
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowOpacity(config.opacity)
        self.setFixedSize(config.width, config.height)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center() - self.rect().center())

    def paintEvent(self, _event):
        w, h = self.width(), self.height()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        card = QPainterPath()
        card.addRoundedRect(QRectF(0, 0, w, h), self._config.radius, self._config.radius)
        gradient = QLinearGradient(0, 0, 0, h)
        gradient.setColorAt(0.0, _BG_TOP)
        gradient.setColorAt(1.0, _BG_BOTTOM)
        painter.fillPath(card, gradient)

        # Logo in the upper ~60%, name underneath - as in the brand image.
        logo_size = int(h * 0.58)
        if not self._logo.isNull():
            logo = self._logo.scaled(
                logo_size, logo_size, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            painter.drawPixmap((w - logo.width()) // 2, int(h * 0.06), logo)

        font = QFont()
        font.setPixelSize(max(12, int(h * 0.15)))
        font.setWeight(QFont.Light)
        painter.setFont(font)
        painter.setPen(_TEXT)
        painter.drawText(
            QRectF(0, h * 0.64, w, h * 0.22), Qt.AlignHCenter | Qt.AlignVCenter, "Lyemna"
        )

        version_font = QFont()
        version_font.setPixelSize(max(10, int(h * 0.04)))
        painter.setFont(version_font)
        painter.setPen(_VERSION_TEXT)
        painter.drawText(
            QRectF(0, h * 0.86, w, h * 0.08), Qt.AlignHCenter | Qt.AlignVCenter,
            f"Version {APP_VERSION}",
        )
        painter.end()
