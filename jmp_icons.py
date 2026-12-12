"""Vector QPainter icons for JMP-style column types, toolbar tools, and Graph Builder elements."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)


def make_column_icon(col_type: str, size: int = 13) -> QIcon:
    """Return a JMP column-type icon: blue triangle for Numeric, red bars for Character."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = size / 13.0
    p.scale(s, s)

    if col_type == "Numeric":
        grad = QLinearGradient(2.0, 2.0, 11.0, 11.0)
        grad.setColorAt(0.0, QColor("#5b9bd5"))
        grad.setColorAt(1.0, QColor("#1e5aa8"))
        p.setBrush(grad)
        p.setPen(QPen(QColor("#16437e"), 0.9))
        poly = QPolygonF([QPointF(11.0, 2.0), QPointF(11.0, 11.0), QPointF(2.0, 11.0)])
        p.drawPolygon(poly)
    else:
        p.setBrush(QColor("#c53030"))
        p.setPen(QPen(QColor("#8e1e1e"), 0.6))
        p.drawRect(QRectF(1.5, 7.5, 2.6, 3.8))
        p.drawRect(QRectF(5.2, 4.8, 2.6, 6.5))
        p.drawRect(QRectF(8.9, 2.0, 2.6, 9.3))

    p.end()
    return QIcon(pm)


def make_toolbar_icon(tool_name: str, size: int = 20) -> QIcon:
    """Return one of the 12 crisp JMP top-right toolbar icons drawn with QPainter."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 20.0, size / 20.0)

    dark = QColor("#1f2937")
    mid = QColor("#4b5563")
    blue = QColor("#2563eb")
    light_blue = QColor("#93c5fd")
    red = QColor("#dc2626")
    orange = QColor("#ea580c")

    if tool_name == "Arrow":
        # Black pointer arrow
        p.setBrush(dark)
        p.setPen(QPen(QColor("#ffffff"), 0.8))
        poly = QPolygonF(
            [
                QPointF(5.0, 2.5),
                QPointF(5.0, 15.5),
                QPointF(8.4, 12.2),
                QPointF(11.2, 17.2),
                QPointF(13.2, 16.2),
                QPointF(10.5, 11.2),
                QPointF(14.8, 11.2),
            ]
        )
        p.drawPolygon(poly)

    elif tool_name == "Help":
        # Question mark
        p.setPen(QPen(blue, 1.5))
        p.setBrush(QColor("#eff6ff"))
        p.drawEllipse(QRectF(2.5, 2.5, 15.0, 15.0))
        f = QFont("Arial", 10, QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(blue)
        p.drawText(QRectF(2.5, 2.5, 15.0, 15.0), Qt.AlignmentFlag.AlignCenter, "?")

    elif tool_name == "Selection":
        # Thick cross selection cursor (JMP style)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(dark, 1.3))
        poly = QPolygonF(
            [
                QPointF(8.0, 2.5),
                QPointF(12.0, 2.5),
                QPointF(12.0, 8.0),
                QPointF(17.5, 8.0),
                QPointF(17.5, 12.0),
                QPointF(12.0, 12.0),
                QPointF(12.0, 17.5),
                QPointF(8.0, 17.5),
                QPointF(8.0, 12.0),
                QPointF(2.5, 12.0),
                QPointF(2.5, 8.0),
                QPointF(8.0, 8.0),
            ]
        )
        p.drawPolygon(poly)

    elif tool_name == "Scroller":
        # 4-way scroller arrows
        p.setPen(QPen(dark, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(10.0, 3.0), QPointF(10.0, 17.0))
        p.drawLine(QPointF(3.0, 10.0), QPointF(17.0, 10.0))
        p.setBrush(dark)
        p.setPen(Qt.PenStyle.NoPen)
        # Up, Down, Left, Right arrowheads
        p.drawPolygon(QPolygonF([QPointF(10.0, 2.0), QPointF(7.2, 5.5), QPointF(12.8, 5.5)]))
        p.drawPolygon(QPolygonF([QPointF(10.0, 18.0), QPointF(7.2, 14.5), QPointF(12.8, 14.5)]))
        p.drawPolygon(QPolygonF([QPointF(2.0, 10.0), QPointF(5.5, 7.2), QPointF(5.5, 12.8)]))
        p.drawPolygon(QPolygonF([QPointF(18.0, 10.0), QPointF(14.5, 7.2), QPointF(14.5, 12.8)]))

    elif tool_name == "Grabber":
        # Open hand grabber
        p.setBrush(QColor("#fef3c7"))
        p.setPen(QPen(dark, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        # Palm + 4 fingers + thumb
        path = QPainterPath()
        path.moveTo(6.2, 11.0)
        path.lineTo(6.2, 5.5)
        path.quadTo(6.2, 4.3, 7.3, 4.3)
        path.quadTo(8.3, 4.3, 8.3, 5.5)
        path.lineTo(8.3, 9.2)
        path.lineTo(8.3, 4.0)
        path.quadTo(8.3, 2.8, 9.4, 2.8)
        path.quadTo(10.5, 2.8, 10.5, 4.0)
        path.lineTo(10.5, 9.0)
        path.lineTo(10.5, 4.5)
        path.quadTo(10.5, 3.3, 11.6, 3.3)
        path.quadTo(12.7, 3.3, 12.7, 4.5)
        path.lineTo(12.7, 9.3)
        path.lineTo(12.7, 6.0)
        path.quadTo(12.7, 4.9, 13.8, 4.9)
        path.quadTo(14.8, 4.9, 14.8, 6.0)
        path.lineTo(14.8, 12.8)
        path.quadTo(14.8, 16.5, 10.8, 17.2)
        path.lineTo(7.4, 17.2)
        path.quadTo(5.6, 16.8, 4.2, 13.8)
        path.lineTo(3.4, 11.6)
        path.quadTo(3.2, 10.5, 4.3, 10.2)
        path.quadTo(5.2, 10.0, 6.2, 11.8)
        p.drawPath(path)

    elif tool_name == "Brush":
        # Red-tip brush
        # Wooden handle
        p.setBrush(QColor("#d97706"))
        p.setPen(QPen(dark, 1.1))
        p.drawPolygon(QPolygonF([QPointF(14.5, 2.5), QPointF(17.5, 5.5), QPointF(10.2, 12.8), QPointF(7.2, 9.8)]))
        # Ferrule
        p.setBrush(QColor("#9ca3af"))
        p.drawPolygon(QPolygonF([QPointF(7.2, 9.8), QPointF(10.2, 12.8), QPointF(8.6, 14.4), QPointF(5.6, 11.4)]))
        # Red bristles tip
        p.setBrush(red)
        p.setPen(QPen(QColor("#991b1b"), 1.0))
        p.drawPolygon(QPolygonF([QPointF(5.6, 11.4), QPointF(8.6, 14.4), QPointF(4.8, 17.4), QPointF(2.6, 16.8), QPointF(3.5, 14.0)]))

    elif tool_name == "Lasso":
        # Lasso loop
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(dark, 1.5))
        p.drawEllipse(QRectF(3.5, 3.0, 13.0, 9.2))
        p.setBrush(dark)
        p.drawEllipse(QRectF(7.8, 11.0, 2.4, 2.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(9.0, 12.2)
        path.cubicTo(9.0, 15.5, 13.5, 15.5, 15.5, 17.5)
        p.drawPath(path)

    elif tool_name == "Magnifier":
        # Magnifying glass
        p.setBrush(QColor("#dbeafe"))
        p.setPen(QPen(dark, 1.6))
        p.drawEllipse(QRectF(3.0, 3.0, 10.2, 10.2))
        p.setPen(QPen(dark, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(11.8, 11.8), QPointF(17.0, 17.0))
        # Subtle glare arc
        p.setPen(QPen(QColor("#ffffff"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(4.8, 4.8, 6.5, 6.5), 110 * 16, 60 * 16)

    elif tool_name == "Crosshair":
        # y/x crosshair
        p.setPen(QPen(mid, 1.2, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(10.0, 2.0), QPointF(10.0, 18.0))
        p.drawLine(QPointF(2.0, 10.0), QPointF(18.0, 10.0))
        p.setPen(QPen(blue, 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(5.5, 5.5, 9.0, 9.0))
        p.setBrush(red)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(8.7, 8.7, 2.6, 2.6))

    elif tool_name == "Ruler":
        # Angled blue ruler
        p.save()
        p.translate(10.0, 10.0)
        p.rotate(-38.0)
        grad = QLinearGradient(-8.0, -3.0, 8.0, 3.0)
        grad.setColorAt(0.0, QColor("#60a5fa"))
        grad.setColorAt(1.0, QColor("#2563eb"))
        p.setBrush(grad)
        p.setPen(QPen(QColor("#1e3a8a"), 1.0))
        p.drawRect(QRectF(-8.0, -3.0, 16.0, 6.0))
        p.setPen(QPen(QColor("#ffffff"), 1.0))
        for tx in (-5.5, -2.5, 0.5, 3.5, 6.0):
            h = 2.6 if tx in (-5.5, 0.5, 6.0) else 1.6
            p.drawLine(QPointF(tx, -3.0), QPointF(tx, -3.0 + h))
        p.restore()

    elif tool_name == "Show Data Table":
        # JMP table + orange arrow
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(mid, 1.1))
        p.drawRect(QRectF(2.5, 3.0, 12.5, 11.5))
        p.setBrush(light_blue)
        p.drawRect(QRectF(2.5, 3.0, 12.5, 3.2))
        p.setPen(QPen(QColor("#9ca3af"), 0.8))
        p.drawLine(QPointF(6.8, 6.2), QPointF(6.8, 14.5))
        p.drawLine(QPointF(10.8, 6.2), QPointF(10.8, 14.5))
        p.drawLine(QPointF(2.5, 9.0), QPointF(15.0, 9.0))
        p.drawLine(QPointF(2.5, 11.8), QPointF(15.0, 11.8))
        # Orange arrow pointing to table
        p.setBrush(orange)
        p.setPen(QPen(QColor("#9a3412"), 0.8))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(11.0, 14.0),
                    QPointF(15.0, 10.5),
                    QPointF(15.0, 12.6),
                    QPointF(18.5, 12.6),
                    QPointF(18.5, 15.4),
                    QPointF(15.0, 15.4),
                    QPointF(15.0, 17.5),
                ]
            )
        )

    elif tool_name == "Local Data Filter":
        # JMP grid + blue row filter funnel/highlight
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(mid, 1.1))
        p.drawRect(QRectF(2.5, 3.0, 12.0, 12.5))
        p.setBrush(QColor("#dbeafe"))
        p.setPen(QPen(blue, 0.9))
        p.drawRect(QRectF(2.5, 6.8, 12.0, 3.2))
        p.setPen(QPen(QColor("#9ca3af"), 0.8))
        p.drawLine(QPointF(6.5, 3.0), QPointF(6.5, 15.5))
        p.drawLine(QPointF(10.5, 3.0), QPointF(10.5, 15.5))
        p.drawLine(QPointF(2.5, 12.5), QPointF(14.5, 12.5))
        # Blue filter funnel on bottom-right
        p.setBrush(blue)
        p.setPen(QPen(QColor("#1e3a8a"), 0.8))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(11.0, 10.5),
                    QPointF(18.5, 10.5),
                    QPointF(15.8, 14.0),
                    QPointF(15.8, 17.8),
                    QPointF(13.7, 17.8),
                    QPointF(13.7, 14.0),
                ]
            )
        )

    elif tool_name == "Reset View":
        # Circular reset / home-view arrow
        p.setPen(QPen(blue, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(3.5, 3.5, 13.0, 13.0), 40 * 16, 285 * 16)
        p.setBrush(blue)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(16.8, 3.8), QPointF(12.4, 4.3), QPointF(15.8, 8.2)]))

    else:
        p.setPen(QPen(dark, 1.4))
        p.drawRect(QRectF(4.0, 4.0, 12.0, 12.0))

    p.end()
    return QIcon(pm)


def make_tool_cursor(tool_name: str) -> QCursor:
    """Return a crisp custom QCursor matching the active JMP toolbar tool."""
    if tool_name == "Arrow":
        return QCursor(Qt.CursorShape.ArrowCursor)

    size = 24
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    dark = QColor("#1f2937")
    white = QColor("#ffffff")
    blue = QColor("#2563eb")
    red = QColor("#dc2626")
    hot_x, hot_y = 4, 4

    if tool_name == "Help":
        # Small pointer + blue ? badge
        p.setBrush(dark)
        p.setPen(QPen(white, 0.9))
        p.drawPolygon(QPolygonF([QPointF(2.0, 2.0), QPointF(2.0, 13.0), QPointF(5.0, 10.2), QPointF(8.0, 14.0), QPointF(9.5, 13.0), QPointF(6.8, 9.2), QPointF(10.5, 9.2)]))
        p.setBrush(QColor("#eff6ff"))
        p.setPen(QPen(blue, 1.3))
        p.drawEllipse(QRectF(10.5, 10.5, 11.5, 11.5))
        p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        p.setPen(blue)
        p.drawText(QRectF(10.5, 10.5, 11.5, 11.5), Qt.AlignmentFlag.AlignCenter, "?")
        hot_x, hot_y = 2, 2

    elif tool_name == "Selection":
        # Thick JMP cross selection cursor
        p.setBrush(white)
        p.setPen(QPen(dark, 1.3))
        poly = QPolygonF(
            [
                QPointF(10.0, 3.0), QPointF(14.0, 3.0), QPointF(14.0, 10.0),
                QPointF(21.0, 10.0), QPointF(21.0, 14.0), QPointF(14.0, 14.0),
                QPointF(14.0, 21.0), QPointF(10.0, 21.0), QPointF(10.0, 14.0),
                QPointF(3.0, 14.0), QPointF(3.0, 10.0), QPointF(10.0, 10.0),
            ]
        )
        p.drawPolygon(poly)
        hot_x, hot_y = 12, 12

    elif tool_name == "Scroller":
        p.setPen(QPen(white, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(12.0, 3.5), QPointF(12.0, 20.5))
        p.drawLine(QPointF(3.5, 12.0), QPointF(20.5, 12.0))
        p.setPen(QPen(dark, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(12.0, 3.5), QPointF(12.0, 20.5))
        p.drawLine(QPointF(3.5, 12.0), QPointF(20.5, 12.0))
        p.setBrush(dark)
        p.setPen(QPen(white, 0.7))
        p.drawPolygon(QPolygonF([QPointF(12.0, 1.5), QPointF(9.0, 5.5), QPointF(15.0, 5.5)]))
        p.drawPolygon(QPolygonF([QPointF(12.0, 22.5), QPointF(9.0, 18.5), QPointF(15.0, 18.5)]))
        p.drawPolygon(QPolygonF([QPointF(1.5, 12.0), QPointF(5.5, 9.0), QPointF(5.5, 15.0)]))
        p.drawPolygon(QPolygonF([QPointF(22.5, 12.0), QPointF(18.5, 9.0), QPointF(18.5, 15.0)]))
        hot_x, hot_y = 12, 12

    elif tool_name == "Grabber":
        p.setBrush(QColor("#fef3c7"))
        p.setPen(QPen(dark, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath()
        path.moveTo(7.5, 13.0)
        path.lineTo(7.5, 6.5)
        path.quadTo(7.5, 5.2, 8.7, 5.2)
        path.quadTo(9.9, 5.2, 9.9, 6.5)
        path.lineTo(9.9, 10.8)
        path.lineTo(9.9, 4.8)
        path.quadTo(9.9, 3.5, 11.2, 3.5)
        path.quadTo(12.4, 3.5, 12.4, 4.8)
        path.lineTo(12.4, 10.6)
        path.lineTo(12.4, 5.4)
        path.quadTo(12.4, 4.1, 13.7, 4.1)
        path.quadTo(14.9, 4.1, 14.9, 5.4)
        path.lineTo(14.9, 11.0)
        path.lineTo(14.9, 7.2)
        path.quadTo(14.9, 6.0, 16.1, 6.0)
        path.quadTo(17.3, 6.0, 17.3, 7.2)
        path.lineTo(17.3, 15.0)
        path.quadTo(17.3, 19.8, 12.8, 20.5)
        path.lineTo(8.8, 20.5)
        path.quadTo(6.6, 19.8, 5.0, 16.2)
        path.lineTo(4.0, 13.8)
        path.quadTo(3.8, 12.5, 5.0, 12.2)
        path.quadTo(6.2, 12.0, 7.5, 13.8)
        p.drawPath(path)
        hot_x, hot_y = 12, 12

    elif tool_name == "Brush":
        p.setBrush(QColor("#d97706"))
        p.setPen(QPen(dark, 1.1))
        p.drawPolygon(QPolygonF([QPointF(17.5, 2.5), QPointF(21.0, 6.0), QPointF(12.0, 15.0), QPointF(8.5, 11.5)]))
        p.setBrush(QColor("#9ca3af"))
        p.drawPolygon(QPolygonF([QPointF(8.5, 11.5), QPointF(12.0, 15.0), QPointF(10.0, 17.0), QPointF(6.5, 13.5)]))
        p.setBrush(red)
        p.setPen(QPen(QColor("#991b1b"), 1.0))
        p.drawPolygon(QPolygonF([QPointF(6.5, 13.5), QPointF(10.0, 17.0), QPointF(5.5, 20.8), QPointF(2.8, 20.2), QPointF(4.0, 16.8)]))
        hot_x, hot_y = 3, 20

    elif tool_name == "Lasso":
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(white, 2.6))
        p.drawEllipse(QRectF(4.0, 3.5, 15.5, 11.0))
        p.setPen(QPen(dark, 1.5))
        p.drawEllipse(QRectF(4.0, 3.5, 15.5, 11.0))
        p.setBrush(dark)
        p.drawEllipse(QRectF(9.5, 13.2, 3.0, 3.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(11.0, 14.8)
        path.cubicTo(11.0, 18.8, 16.2, 18.8, 19.0, 21.2)
        p.drawPath(path)
        hot_x, hot_y = 11, 14

    elif tool_name == "Magnifier":
        p.setBrush(QColor(219, 234, 254, 180))
        p.setPen(QPen(dark, 1.7))
        p.drawEllipse(QRectF(3.0, 3.0, 12.2, 12.2))
        p.setPen(QPen(dark, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(13.6, 13.6), QPointF(20.5, 20.5))
        p.setPen(QPen(blue, 1.4))
        p.drawLine(QPointF(9.1, 6.4), QPointF(9.1, 11.8))
        p.drawLine(QPointF(6.4, 9.1), QPointF(11.8, 9.1))
        hot_x, hot_y = 9, 9

    elif tool_name == "Crosshair":
        p.setPen(QPen(white, 2.4))
        p.drawLine(QPointF(12.0, 2.0), QPointF(12.0, 22.0))
        p.drawLine(QPointF(2.0, 12.0), QPointF(22.0, 12.0))
        p.setPen(QPen(dark, 1.2))
        p.drawLine(QPointF(12.0, 2.0), QPointF(12.0, 22.0))
        p.drawLine(QPointF(2.0, 12.0), QPointF(22.0, 12.0))
        p.setPen(QPen(blue, 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(6.5, 6.5, 11.0, 11.0))
        p.setBrush(red)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(10.5, 10.5, 3.0, 3.0))
        hot_x, hot_y = 12, 12

    elif tool_name == "Ruler":
        p.save()
        p.translate(12.0, 12.0)
        p.rotate(-38.0)
        p.setBrush(QColor("#60a5fa"))
        p.setPen(QPen(QColor("#1e3a8a"), 1.1))
        p.drawRect(QRectF(-9.5, -3.5, 19.0, 7.0))
        p.setPen(QPen(white, 1.0))
        for tx in (-6.5, -3.0, 0.5, 4.0, 7.0):
            h = 3.0 if tx in (-6.5, 0.5, 7.0) else 1.8
            p.drawLine(QPointF(tx, -3.5), QPointF(tx, -3.5 + h))
        p.restore()
        hot_x, hot_y = 4, 18

    else:
        p.end()
        return QCursor(Qt.CursorShape.ArrowCursor)

    p.end()
    return QCursor(pm, hot_x, hot_y)


def _draw_l_axes(p: QPainter) -> None:
    """Draw clean L-frame axes in a 24x24 coordinate space."""
    p.setPen(QPen(QColor("#475569"), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap))
    p.drawLine(QPointF(3.5, 3.0), QPointF(3.5, 20.5))
    p.drawLine(QPointF(3.5, 20.5), QPointF(21.0, 20.5))


def _blue_gradient(x1: float, y1: float, x2: float, y2: float) -> QLinearGradient:
    grad = QLinearGradient(x1, y1, x2, y2)
    grad.setColorAt(0.0, QColor("#a5ccf9"))
    grad.setColorAt(1.0, QColor("#2c6cb8"))
    return grad


def make_element_icon(elem_name: str, size: int = 24) -> QIcon:
    """Return one of the 16 crisp JMP Graph Builder element icons."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 24.0, size / 24.0)

    stroke = QColor("#1e4e8c")
    bright_blue = QColor("#2b6cb0")

    if elem_name == "Points":
        _draw_l_axes(p)
        p.setBrush(bright_blue)
        p.setPen(QPen(stroke, 0.7))
        for x, y in [(6.5, 16.5), (9.5, 11.0), (12.5, 14.5), (15.0, 7.5), (18.5, 11.5), (11.5, 6.5)]:
            p.drawEllipse(QRectF(x - 1.5, y - 1.5, 3.0, 3.0))

    elif elem_name == "Smoother":
        _draw_l_axes(p)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(bright_blue, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        path = QPainterPath()
        path.moveTo(5.0, 17.0)
        path.cubicTo(8.5, 8.5, 13.0, 15.5, 19.5, 5.5)
        p.drawPath(path)

    elif elem_name == "Line of Fit":
        _draw_l_axes(p)
        p.setPen(QPen(bright_blue, 1.6))
        p.drawLine(QPointF(5.0, 17.5), QPointF(19.5, 5.5))
        p.setBrush(bright_blue)
        p.setPen(QPen(stroke, 0.6))
        for x, y in [(7.0, 14.0), (11.5, 13.5), (14.0, 8.0), (17.5, 8.5)]:
            p.drawEllipse(QRectF(x - 1.2, y - 1.2, 2.4, 2.4))

    elif elem_name == "Ellipse":
        _draw_l_axes(p)
        p.save()
        p.translate(12.2, 11.8)
        p.rotate(-25.0)
        p.setBrush(QColor(147, 197, 253, 95))
        p.setPen(QPen(bright_blue, 1.4))
        p.drawEllipse(QRectF(-6.8, -4.0, 13.6, 8.0))
        p.restore()

    elif elem_name == "Contour":
        _draw_l_axes(p)
        p.setBrush(_blue_gradient(5.0, 5.0, 20.0, 18.0))
        p.setPen(QPen(stroke, 1.1))
        p.drawEllipse(QRectF(5.2, 5.5, 14.2, 11.8))
        p.setBrush(QColor("#bfdbfe"))
        p.drawEllipse(QRectF(8.2, 8.0, 8.2, 6.8))
        p.setBrush(QColor("#1e4e8c"))
        p.drawEllipse(QRectF(10.8, 10.2, 3.0, 2.4))

    elif elem_name == "Line":
        _draw_l_axes(p)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(bright_blue, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(
            QPolygonF([QPointF(5.0, 17.0), QPointF(9.5, 9.5), QPointF(14.0, 13.8), QPointF(19.5, 5.5)])
        )

    elif elem_name == "Bar":
        _draw_l_axes(p)
        p.setPen(QPen(stroke, 1.0))
        for x, h in [(5.5, 8.0), (10.2, 14.0), (15.0, 10.5)]:
            y = 20.5 - h
            p.setBrush(_blue_gradient(x, y, x, 20.5))
            p.drawRect(QRectF(x, y, 3.8, h))

    elif elem_name == "Area":
        _draw_l_axes(p)
        p.setBrush(_blue_gradient(5.0, 5.5, 5.0, 20.5))
        p.setPen(QPen(stroke, 1.2))
        poly = QPolygonF(
            [
                QPointF(4.5, 20.5),
                QPointF(4.5, 13.0),
                QPointF(9.5, 8.0),
                QPointF(14.5, 12.5),
                QPointF(19.5, 6.0),
                QPointF(19.5, 20.5),
            ]
        )
        p.drawPolygon(poly)

    elif elem_name == "Box Plot":
        _draw_l_axes(p)
        for cx, top_w, box_y, box_h, med_y, bot_w in [
            (8.5, 4.5, 8.0, 7.0, 11.5, 18.0),
            (15.8, 5.5, 9.5, 6.5, 12.5, 18.5),
        ]:
            p.setPen(QPen(stroke, 1.2))
            p.drawLine(QPointF(cx, top_w), QPointF(cx, bot_w))
            p.drawLine(QPointF(cx - 1.8, top_w), QPointF(cx + 1.8, top_w))
            p.drawLine(QPointF(cx - 1.8, bot_w), QPointF(cx + 1.8, bot_w))
            p.setBrush(_blue_gradient(cx - 2.4, box_y, cx + 2.4, box_y + box_h))
            p.drawRect(QRectF(cx - 2.4, box_y, 4.8, box_h))
            p.drawLine(QPointF(cx - 2.4, med_y), QPointF(cx + 2.4, med_y))

    elif elem_name == "Histogram":
        _draw_l_axes(p)
        p.setPen(QPen(stroke, 0.9))
        for y, w in [(4.5, 8.5), (8.2, 14.5), (11.9, 11.0), (15.6, 5.5)]:
            p.setBrush(_blue_gradient(3.5, y, 3.5 + w, y))
            p.drawRect(QRectF(3.5, y, w, 3.2))

    elif elem_name == "Heatmap":
        _draw_l_axes(p)
        shades = [
            ["#dbeafe", "#60a5fa", "#1d4ed8"],
            ["#93c5fd", "#2563eb", "#60a5fa"],
            ["#3b82f6", "#bfdbfe", "#93c5fd"],
        ]
        p.setPen(QPen(QColor("#ffffff"), 0.6))
        for r in range(3):
            for c in range(3):
                p.setBrush(QColor(shades[r][c]))
                p.drawRect(QRectF(5.0 + c * 5.0, 4.5 + r * 5.0, 4.8, 4.8))

    elif elem_name == "Pie":
        p.setBrush(_blue_gradient(3.5, 3.5, 20.5, 20.5))
        p.setPen(QPen(stroke, 1.2))
        p.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        p.setBrush(QColor("#dbeafe"))
        p.drawPie(QRectF(3.5, 3.5, 17.0, 17.0), 30 * 16, 110 * 16)
        p.setBrush(QColor("#1e4e8c"))
        p.drawPie(QRectF(3.5, 3.5, 17.0, 17.0), 140 * 16, 75 * 16)

    elif elem_name == "Treemap":
        p.setPen(QPen(stroke, 1.1))
        p.setBrush(_blue_gradient(3.0, 3.0, 12.0, 13.0))
        p.drawRect(QRectF(3.0, 3.0, 9.5, 10.0))
        p.setBrush(QColor("#60a5fa"))
        p.drawRect(QRectF(12.5, 3.0, 8.5, 18.0))
        p.setBrush(QColor("#bfdbfe"))
        p.drawRect(QRectF(3.0, 13.0, 9.5, 8.0))

    elif elem_name == "Mosaic":
        p.setPen(QPen(stroke, 1.1))
        p.setBrush(_blue_gradient(3.0, 3.0, 10.0, 14.0))
        p.drawRect(QRectF(3.0, 3.0, 7.5, 11.0))
        p.setBrush(QColor("#bfdbfe"))
        p.drawRect(QRectF(3.0, 14.0, 7.5, 7.0))
        p.setBrush(QColor("#60a5fa"))
        p.drawRect(QRectF(10.5, 3.0, 10.5, 7.5))
        p.setBrush(QColor("#2563eb"))
        p.drawRect(QRectF(10.5, 10.5, 10.5, 10.5))

    elif elem_name == "Caption Box (Per Factor)":
        _draw_l_axes(p)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(stroke, 1.1))
        p.drawRect(QRectF(5.5, 4.5, 14.5, 11.0))
        p.setBrush(_blue_gradient(5.5, 4.5, 20.0, 7.5))
        p.drawRect(QRectF(5.5, 4.5, 14.5, 3.2))
        p.setPen(QPen(stroke, 1.0))
        p.drawLine(QPointF(7.5, 10.2), QPointF(17.5, 10.2))
        p.drawLine(QPointF(7.5, 13.0), QPointF(15.0, 13.0))

    elif elem_name == "Formula":
        p.setBrush(QColor("#eff6ff"))
        p.setPen(QPen(stroke, 1.2))
        p.drawRoundedRect(QRectF(3.0, 4.5, 18.0, 15.0), 2.5, 2.5)
        f = QFont("Georgia", 9, QFont.Weight.Bold)
        f.setItalic(True)
        p.setFont(f)
        p.setPen(stroke)
        p.drawText(QRectF(3.0, 4.5, 18.0, 15.0), Qt.AlignmentFlag.AlignCenter, "f(x)")

    else:
        _draw_l_axes(p)
        p.setBrush(QColor("#60a5fa"))
        p.setPen(QPen(stroke, 1.1))
        p.drawRect(QRectF(7.0, 7.0, 10.0, 10.0))

    p.end()
    return QIcon(pm)


def make_datatable_toolbar_icon(action_name: str, size: int = 24) -> QIcon:
    """Return a crisp 24x24 JMP Data Table toolbar icon drawn with QPainter."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 24.0, size / 24.0)

    stroke = QColor("#1e3a5f")
    blue = QColor("#2563eb")
    slate = QColor("#475569")
    green = QColor("#16a34a")
    red = QColor("#dc2626")
    amber = QColor("#d97706")

    if action_name == "Stack":
        # Three stacked sheets / columns converging into a vertical stack
        p.setPen(QPen(stroke, 1.1))
        for idx, (y, fill) in enumerate(
            [(3.5, "#dbeafe"), (7.5, "#93c5fd"), (11.5, "#3b82f6")]
        ):
            p.setBrush(QColor(fill))
            p.drawRoundedRect(QRectF(3.0, y, 13.0, 4.2), 1.0, 1.0)
        # Downward stack arrow on the right
        p.setPen(QPen(stroke, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(19.0, 5.0), QPointF(19.0, 18.0))
        p.setBrush(stroke)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(19.0, 20.5), QPointF(15.8, 16.0), QPointF(22.2, 16.0)]))

    elif action_name == "Data Filter":
        # Classic JMP funnel
        p.setBrush(_blue_gradient(3.5, 4.0, 20.5, 20.0))
        p.setPen(QPen(stroke, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        funnel = QPolygonF(
            [
                QPointF(3.5, 4.5),
                QPointF(20.5, 4.5),
                QPointF(14.0, 12.2),
                QPointF(14.0, 19.5),
                QPointF(10.0, 17.5),
                QPointF(10.0, 12.2),
            ]
        )
        p.drawPolygon(funnel)

    elif action_name == "Tabulate":
        # Pivot table with blue header, row band, and cells
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(stroke, 1.2))
        p.drawRoundedRect(QRectF(3.0, 3.5, 18.0, 17.0), 1.5, 1.5)
        p.setBrush(_blue_gradient(3.0, 3.5, 21.0, 8.0))
        p.drawRect(QRectF(3.0, 3.5, 18.0, 4.5))
        p.setBrush(QColor("#dbeafe"))
        p.drawRect(QRectF(3.0, 8.0, 5.2, 12.5))
        p.setPen(QPen(QColor("#94a3b8"), 0.9))
        p.drawLine(QPointF(8.2, 8.0), QPointF(8.2, 20.5))
        p.drawLine(QPointF(14.6, 8.0), QPointF(14.6, 20.5))
        p.drawLine(QPointF(3.0, 12.2), QPointF(21.0, 12.2))
        p.drawLine(QPointF(3.0, 16.4), QPointF(21.0, 16.4))

    elif action_name == "Graph Builder":
        # L-axes with points and smooth curve
        _draw_l_axes(p)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(blue, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        path = QPainterPath()
        path.moveTo(5.0, 17.2)
        path.cubicTo(9.0, 8.5, 14.0, 15.0, 19.5, 5.5)
        p.drawPath(path)
        p.setBrush(QColor("#f97316"))
        p.setPen(QPen(stroke, 0.7))
        for x, y in [(6.0, 15.5), (10.5, 10.5), (14.5, 13.0), (18.5, 7.0)]:
            p.drawEllipse(QRectF(x - 1.5, y - 1.5, 3.0, 3.0))

    elif action_name == "Spec Limits":
        # USL / LSL dashed lines with center nominal and data points
        _draw_l_axes(p)
        p.setPen(QPen(red, 1.3, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(4.8, 6.2), QPointF(20.5, 6.2))
        p.drawLine(QPointF(4.8, 17.5), QPointF(20.5, 17.5))
        p.setPen(QPen(green, 1.2))
        p.drawLine(QPointF(4.8, 11.8), QPointF(20.5, 11.8))
        p.setBrush(blue)
        p.setPen(QPen(stroke, 0.6))
        for x, y in [(7.0, 13.2), (10.5, 9.8), (14.0, 12.4), (17.8, 5.0)]:
            if y < 6.2:
                p.setBrush(red)
            else:
                p.setBrush(blue)
            p.drawEllipse(QRectF(x - 1.4, y - 1.4, 2.8, 2.8))

    elif action_name == "TopSub vs FATP":
        # Two side-by-side comparison columns + <-> arrow
        p.setPen(QPen(stroke, 1.1))
        p.setBrush(_blue_gradient(3.0, 6.0, 9.5, 19.5))
        p.drawRoundedRect(QRectF(3.0, 7.5, 6.2, 12.0), 1.2, 1.2)
        grad_orange = QLinearGradient(14.8, 5.5, 21.0, 19.5)
        grad_orange.setColorAt(0.0, QColor("#fed7aa"))
        grad_orange.setColorAt(1.0, QColor("#ea580c"))
        p.setBrush(grad_orange)
        p.drawRoundedRect(QRectF(14.8, 5.5, 6.2, 14.0), 1.2, 1.2)
        # Double-headed comparison arrow
        p.setPen(QPen(stroke, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(9.8, 12.0), QPointF(14.2, 12.0))
        p.drawLine(QPointF(11.0, 10.3), QPointF(9.5, 12.0))
        p.drawLine(QPointF(11.0, 13.7), QPointF(9.5, 12.0))
        p.drawLine(QPointF(13.0, 10.3), QPointF(14.5, 12.0))
        p.drawLine(QPointF(13.0, 13.7), QPointF(14.5, 12.0))

    elif action_name == "Flatness 2D/3D":
        # 3x3 thermal contour grid
        palette = [
            ["#2563eb", "#38bdf8", "#4ade80"],
            ["#38bdf8", "#facc15", "#fb923c"],
            ["#4ade80", "#fb923c", "#ef4444"],
        ]
        p.setPen(QPen(QColor("#ffffff"), 0.7))
        for r in range(3):
            for c in range(3):
                p.setBrush(QColor(palette[r][c]))
                p.drawRect(QRectF(3.5 + c * 5.6, 3.5 + r * 5.6, 5.4, 5.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(stroke, 1.2))
        p.drawRoundedRect(QRectF(3.3, 3.3, 17.2, 17.2), 1.2, 1.2)

    elif action_name == "Export":
        # Sheet with export arrow
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(stroke, 1.2))
        p.drawRoundedRect(QRectF(3.5, 3.5, 13.0, 17.0), 1.5, 1.5)
        p.setPen(QPen(QColor("#94a3b8"), 1.0))
        p.drawLine(QPointF(6.0, 8.0), QPointF(13.5, 8.0))
        p.drawLine(QPointF(6.0, 11.5), QPointF(13.5, 11.5))
        p.drawLine(QPointF(6.0, 15.0), QPointF(11.0, 15.0))
        # Export arrow
        p.setPen(QPen(green, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(12.5, 13.5), QPointF(20.5, 13.5))
        p.setBrush(green)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(21.8, 13.5), QPointF(17.5, 10.2), QPointF(17.5, 16.8)]))

    elif action_name == "Theme":
        # Contrast sun/moon circle
        p.setBrush(QColor("#fef3c7"))
        p.setPen(QPen(slate, 1.3))
        p.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        p.setBrush(QColor("#1e293b"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPie(QRectF(3.8, 3.8, 16.4, 16.4), 90 * 16, 180 * 16)
        p.setBrush(amber)
        p.drawEllipse(QRectF(12.5, 9.5, 4.0, 4.0))

    else:
        p.setBrush(_blue_gradient(4.0, 4.0, 20.0, 20.0))
        p.setPen(QPen(stroke, 1.2))
        p.drawRoundedRect(QRectF(4.0, 4.0, 16.0, 16.0), 2.5, 2.5)

    p.end()
    return QIcon(pm)
