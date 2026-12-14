# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Render the macOS iconset from the Erast VPN shield."""
from pathlib import Path
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)


def render(pixels: int) -> QImage:
    canvas = QImage(pixels, pixels, QImage.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.transparent)
    paint = QPainter(canvas)
    paint.setRenderHint(QPainter.Antialiasing)
    paint.scale(pixels / 1024, pixels / 1024)

    paint.setPen(Qt.NoPen)
    paint.setBrush(QColor(8, 24, 39, 68))
    paint.drawRoundedRect(QRectF(99, 112, 826, 826), 195, 195)
    background = QLinearGradient(180, 90, 848, 930)
    background.setColorAt(0, QColor("#183654"))
    background.setColorAt(1, QColor("#0b5b59"))
    paint.setBrush(background)
    paint.drawRoundedRect(QRectF(99, 94, 826, 826), 195, 195)

    shield = QPainterPath(QPointF(512, 214))
    shield.lineTo(707, 277)
    shield.lineTo(707, 397)
    shield.cubicTo(707, 506, 623, 597, 512, 646)
    shield.cubicTo(401, 597, 317, 506, 317, 397)
    shield.lineTo(317, 277)
    shield.closeSubpath()
    paint.setBrush(QColor("#163d54"))
    paint.setPen(QPen(QColor("#f4fffe"), 36, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    paint.drawPath(shield)

    paint.setBrush(Qt.NoBrush)
    paint.setPen(QPen(QColor("#79efd4"), 24, Qt.SolidLine, Qt.RoundCap))
    paint.drawArc(QRectF(465, 326, 94, 114), 0, 180 * 16)
    paint.setPen(Qt.NoPen)
    paint.setBrush(QColor("#79efd4"))
    paint.drawRoundedRect(QRectF(431, 389, 162, 121), 18, 18)
    paint.setBrush(QColor("#163d54"))
    paint.drawEllipse(QRectF(501, 422, 22, 22))
    paint.drawRoundedRect(QRectF(507, 437, 10, 25), 5, 5)

    if pixels >= 48:
        font = QFont("Helvetica Neue")
        font.setPixelSize(137)
        font.setWeight(QFont.Bold)
        paint.setFont(font)
        paint.setPen(QColor("#f4fffe"))
        paint.drawText(QRectF(220, 663, 584, 161), Qt.AlignCenter, "VPN")
    else:
        paint.setBrush(QColor("#79efd4"))
        paint.setPen(Qt.NoPen)
        paint.drawRoundedRect(QRectF(413, 730, 198, 29), 14, 14)

    paint.end()
    return canvas


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    directory = Path(sys.argv[1])
    directory.mkdir()
    for points in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            suffix = "@2x" if scale == 2 else ""
            file = directory / f"icon_{points}x{points}{suffix}.png"
            if not render(points * scale).save(str(file)):
                raise RuntimeError(f"Unable to write {file}")
