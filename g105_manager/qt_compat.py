"""PyQt6 / PyQt5 compatibility layer.

Automatically prefers PyQt6 when installed (unless G105_QT_BACKEND=pyqt5 is set)
and falls back seamlessly to PyQt5 on systems like Zorin OS / Ubuntu 24.04 where
python3-pyqt5 is preinstalled.
"""

from __future__ import annotations

import os

_preferred = os.environ.get("G105_QT_BACKEND", "").strip().lower()

QT_API: str = ""

if _preferred == "pyqt5":
    _try_order = ("PyQt5", "PyQt6")
else:
    _try_order = ("PyQt6", "PyQt5")

_last_err: Exception | None = None
for _candidate in _try_order:
    try:
        if _candidate == "PyQt6":
            from PyQt6 import QtCore, QtGui, QtNetwork, QtWidgets  # type: ignore
            from PyQt6.QtCore import QObject, QRect, Qt, QTimer, pyqtSignal  # type: ignore
            from PyQt6.QtGui import (  # type: ignore
                QAction,
                QActionGroup,
                QBrush,
                QCloseEvent,
                QColor,
                QFont,
                QIcon,
                QImage,
                QLinearGradient,
                QPainter,
                QPalette,
                QPen,
                QPixmap,
            )
            from PyQt6.QtNetwork import QLocalServer, QLocalSocket  # type: ignore
            from PyQt6.QtWidgets import (  # type: ignore
                QApplication,
                QButtonGroup,
                QCheckBox,
                QComboBox,
                QDialog,
                QDialogButtonBox,
                QDoubleSpinBox,
                QFileDialog,
                QFrame,
                QGridLayout,
                QGroupBox,
                QHBoxLayout,
                QLabel,
                QLineEdit,
                QListWidget,
                QListWidgetItem,
                QMainWindow,
                QMenu,
                QMessageBox,
                QPlainTextEdit,
                QPushButton,
                QScrollArea,
                QSizePolicy,
                QSlider,
                QSpinBox,
                QStackedWidget,
                QSystemTrayIcon,
                QTabWidget,
                QVBoxLayout,
                QWidget,
            )

            QT_API = "PyQt6"
            break
        else:
            from PyQt5 import QtCore, QtGui, QtNetwork, QtWidgets  # type: ignore
            from PyQt5.QtCore import QObject, QRect, Qt, QTimer, pyqtSignal  # type: ignore
            from PyQt5.QtGui import (  # type: ignore
                QBrush,
                QCloseEvent,
                QColor,
                QFont,
                QIcon,
                QImage,
                QLinearGradient,
                QPainter,
                QPalette,
                QPen,
                QPixmap,
            )
            from PyQt5.QtNetwork import QLocalServer, QLocalSocket  # type: ignore
            from PyQt5.QtWidgets import (  # type: ignore
                QAction,
                QActionGroup,
                QApplication,
                QButtonGroup,
                QCheckBox,
                QComboBox,
                QDialog,
                QDialogButtonBox,
                QDoubleSpinBox,
                QFileDialog,
                QFrame,
                QGridLayout,
                QGroupBox,
                QHBoxLayout,
                QLabel,
                QLineEdit,
                QListWidget,
                QListWidgetItem,
                QMainWindow,
                QMenu,
                QMessageBox,
                QPlainTextEdit,
                QPushButton,
                QScrollArea,
                QSizePolicy,
                QSlider,
                QSpinBox,
                QStackedWidget,
                QSystemTrayIcon,
                QTabWidget,
                QVBoxLayout,
                QWidget,
            )

            QT_API = "PyQt5"
            break
    except ImportError as exc:
        _last_err = exc

if not QT_API:
    raise ImportError(
        "Weder PyQt6 noch PyQt5 gefunden. Bitte python3-pyqt6 oder python3-pyqt5 installieren."
    ) from _last_err

# Cross-version enum constants (PyQt6 uses scoped enums, PyQt5 uses flat enums)
if QT_API == "PyQt6":
    ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
    ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft
    ALIGN_BOTTOM = Qt.AlignmentFlag.AlignBottom
    ORIENT_HORIZONTAL = Qt.Orientation.Horizontal
    COLOR_TRANSPARENT = Qt.GlobalColor.transparent
    ASPECT_IGNORE = Qt.AspectRatioMode.IgnoreAspectRatio
    TRANSFORM_FAST = Qt.TransformationMode.FastTransformation
    ROLE_USER = Qt.ItemDataRole.UserRole

    RENDER_ANTIALIASING = QPainter.RenderHint.Antialiasing
    RENDER_TEXT_ANTIALIASING = QPainter.RenderHint.TextAntialiasing
    IMAGE_FORMAT_RGB888 = QImage.Format.Format_RGB888
    PALETTE_WINDOW = QPalette.ColorRole.Window

    FRAME_STYLED_PANEL = QFrame.Shape.StyledPanel
    FRAME_NO_FRAME = QFrame.Shape.NoFrame
    SIZE_EXPANDING = QSizePolicy.Policy.Expanding
    SIZE_MAXIMUM = QSizePolicy.Policy.Maximum
    SLIDER_TICKS_BELOW = QSlider.TickPosition.TicksBelow

    DIALOG_ACCEPTED = QDialog.DialogCode.Accepted
    BTN_OK = QDialogButtonBox.StandardButton.Ok
    BTN_CANCEL = QDialogButtonBox.StandardButton.Cancel
    BTN_CLOSE = QDialogButtonBox.StandardButton.Close
    MSG_YES = QMessageBox.StandardButton.Yes
    MSG_NO = QMessageBox.StandardButton.No

    TRAY_TRIGGER = QSystemTrayIcon.ActivationReason.Trigger
    TRAY_DOUBLE_CLICK = QSystemTrayIcon.ActivationReason.DoubleClick
    TRAY_ICON_WARNING = QSystemTrayIcon.MessageIcon.Warning
    TRAY_ICON_INFO = QSystemTrayIcon.MessageIcon.Information
    SOCKET_USER_ACCESS = QLocalServer.SocketOption.UserAccessOption
else:
    ALIGN_CENTER = Qt.AlignCenter
    ALIGN_LEFT = Qt.AlignLeft
    ALIGN_BOTTOM = Qt.AlignBottom
    ORIENT_HORIZONTAL = Qt.Horizontal
    COLOR_TRANSPARENT = Qt.transparent
    ASPECT_IGNORE = Qt.IgnoreAspectRatio
    TRANSFORM_FAST = Qt.FastTransformation
    ROLE_USER = Qt.UserRole

    RENDER_ANTIALIASING = QPainter.Antialiasing
    RENDER_TEXT_ANTIALIASING = QPainter.TextAntialiasing
    IMAGE_FORMAT_RGB888 = QImage.Format_RGB888
    PALETTE_WINDOW = QPalette.Window

    FRAME_STYLED_PANEL = QFrame.StyledPanel
    FRAME_NO_FRAME = QFrame.NoFrame
    SIZE_EXPANDING = QSizePolicy.Expanding
    SIZE_MAXIMUM = QSizePolicy.Maximum
    SLIDER_TICKS_BELOW = QSlider.TicksBelow

    DIALOG_ACCEPTED = QDialog.Accepted
    BTN_OK = QDialogButtonBox.Ok
    BTN_CANCEL = QDialogButtonBox.Cancel
    BTN_CLOSE = QDialogButtonBox.Close
    MSG_YES = QMessageBox.Yes
    MSG_NO = QMessageBox.No

    TRAY_TRIGGER = QSystemTrayIcon.Trigger
    TRAY_DOUBLE_CLICK = QSystemTrayIcon.DoubleClick
    TRAY_ICON_WARNING = QSystemTrayIcon.Warning
    TRAY_ICON_INFO = QSystemTrayIcon.Information
    SOCKET_USER_ACCESS = QLocalServer.UserAccessOption
