"""Programmatic crisp icon generation for Window and System Tray (Zorin OS)."""

from __future__ import annotations

from .qt_compat import (
    ALIGN_CENTER,
    COLOR_TRANSPARENT,
    RENDER_ANTIALIASING,
    RENDER_TEXT_ANTIALIASING,
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QRect,
)

PROFILE_COLORS = {
    "M1": ("#2563EB", "#1D4ED8"),  # Logitech Blue
    "M2": ("#0D9488", "#0F766E"),  # Teal
    "M3": ("#7C3AED", "#6D28D9"),  # Violet
}


def build_app_icon(
    profile: str = "M1",
    connected: bool = False,
    paused: bool = False,
    size: int = 64,
) -> QIcon:
    """Render a crisp rounded-square keyboard-profile icon for tray and taskbar."""
    pixmap = QPixmap(size, size)
    pixmap.fill(COLOR_TRANSPARENT)

    painter = QPainter(pixmap)
    painter.setRenderHint(RENDER_ANTIALIASING, True)
    painter.setRenderHint(RENDER_TEXT_ANTIALIASING, True)

    c_top, c_bot = PROFILE_COLORS.get(profile, PROFILE_COLORS["M1"])
    if paused:
        c_top, c_bot = ("#64748B", "#475569")

    margin = max(2, size // 16)
    rect = QRect(margin, margin, size - 2 * margin, size - 2 * margin)

    gradient = QLinearGradient(0, rect.top(), 0, rect.bottom())
    gradient.setColorAt(0.0, QColor(c_top))
    gradient.setColorAt(1.0, QColor(c_bot))

    painter.setBrush(QBrush(gradient))
    painter.setPen(QPen(QColor(255, 255, 255, 45), max(1, size // 32)))
    radius = size * 0.22
    painter.drawRoundedRect(rect, radius, radius)

    # Profile label ("M1" / "M2" / "M3")
    font = QFont("Sans Serif")
    font.setBold(True)
    font.setPixelSize(int(size * 0.42))
    painter.setFont(font)
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(rect.adjusted(0, -int(size * 0.03), 0, 0), ALIGN_CENTER, profile)

    # Subtle bottom-right connection status dot
    dot_d = max(10, int(size * 0.26))
    dot_x = size - dot_d - margin
    dot_y = size - dot_d - margin
    dot_color = (
        QColor("#F59E0B")
        if paused
        else (QColor("#22C55E") if connected else QColor("#EF4444"))
    )
    painter.setBrush(QBrush(dot_color))
    painter.setPen(QPen(QColor("#0F172A"), max(1.5, size / 24)))
    painter.drawEllipse(dot_x, dot_y, dot_d, dot_d)

    painter.end()
    return QIcon(pixmap)
