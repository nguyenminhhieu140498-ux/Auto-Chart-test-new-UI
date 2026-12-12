"""Shared cross-platform Qt theme, light palette protection, and dialogs."""
from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from i18n import DEFAULT_LANGUAGE, tr

_CURRENT_THEME: str = "light"


def get_current_theme() -> str:
    return _CURRENT_THEME


def platform_font_family() -> str:
    """Return a crisp, native sans-serif stack for macOS, Windows, or Linux."""
    if sys.platform == "darwin":
        return '".AppleSystemUIFont", "SF Pro Text", "PingFang SC", "Helvetica Neue", sans-serif'
    if sys.platform == "win32":
        return '"Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif'
    return '"Noto Sans", "DejaVu Sans", sans-serif'


def build_app_stylesheet(theme: str = "light") -> str:
    """Precision Metrology Light/Dark QSS tailored for Operate-mode engineering tools."""
    font_stack = platform_font_family()
    if str(theme).lower() == "dark":
        return f"""
QMainWindow, QDialog {{
    background-color: #0f172a;
    color: #f1f5f9;
    font-family: {font_stack};
    font-size: 9.5pt;
}}
QWidget {{
    font-family: {font_stack};
    color: #e2e8f0;
}}
QFrame#topHeaderBar {{
    background-color: #1e293b;
    border-bottom: 1px solid #334155;
}}
QFrame#fileSourceBar {{
    background-color: #162032;
    border-bottom: 1px solid #334155;
}}
QFrame#chartCard, QFrame#tableCard, QFrame#jmpControlsCard {{
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 8px;
}}
QFrame#chartToolbar {{
    background-color: #162032;
    border-bottom: 1px solid #334155;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
}}
QFrame#chartToolbar QPushButton {{
    padding: 4px 7px;
}}
QLabel {{
    color: #e2e8f0;
    background-color: transparent;
}}
QLabel#appTitle, QLabel#appTitleLabel {{
    font-size: 11.5pt;
    font-weight: 700;
    color: #f8fafc;
}}
QLabel#versionBadge {{
    background-color: #0c4a6e;
    color: #7dd3fc;
    border: 1px solid #0369a1;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-weight: 700;
}}
QLabel#fileBadge {{
    background-color: #0f172a;
    border: 1px solid #334155;
    border-radius: 5px;
    padding: 3px 8px;
    color: #cbd5e1;
    font-size: 8.5pt;
}}
QLabel#zoomBadge {{
    background-color: #0f172a;
    border: 1px solid #334155;
    color: #e2e8f0;
    border-radius: 5px;
    padding: 3px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#pageLabel {{
    font-weight: 700;
    color: #f1f5f9;
    padding: 0 5px;
}}
QLabel#sectionTitle, QLabel#sectionHeader {{
    font-size: 9.5pt;
    font-weight: 700;
    color: #38bdf8;
}}
QLabel#mutedLabel, QLabel#subtleHint {{
    font-size: 8.5pt;
    color: #94a3b8;
}}
QGroupBox {{
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 8px;
    margin-top: 13px;
    padding: 13px 10px 10px 10px;
    font-weight: 700;
    color: #e2e8f0;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: #38bdf8;
    background-color: #1e293b;
}}
QPushButton, QToolButton {{
    background-color: #334155;
    color: #f1f5f9;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 5px 10px;
    font-weight: 600;
}}
QPushButton:hover, QToolButton:hover {{
    background-color: #475569;
    border-color: #64748b;
}}
QPushButton:pressed {{
    background-color: #1e293b;
}}
QPushButton:focus {{
    border: 1.5px solid #38bdf8;
}}
QPushButton:checked {{
    background-color: #0c4a6e;
    border-color: #38bdf8;
    color: #e0f2fe;
}}
QPushButton:disabled {{
    background-color: #1e293b;
    color: #64748b;
    border-color: #334155;
}}
QPushButton#primaryBtn, QPushButton#primaryButton, QPushButton#accentPrimary {{
    background-color: #0284c7;
    color: #ffffff;
    border: 1px solid #0369a1;
    padding: 6px 12px;
    font-weight: 700;
}}
QPushButton#primaryBtn:hover, QPushButton#primaryButton:hover, QPushButton#accentPrimary:hover {{
    background-color: #0369a1;
}}
QPushButton#primaryBtn:disabled, QPushButton#primaryButton:disabled, QPushButton#accentPrimary:disabled {{
    background-color: #334155;
    border-color: #475569;
    color: #64748b;
}}
QPushButton#accentBtn {{
    background-color: #059669;
    color: #ffffff;
    border: 1px solid #047857;
}}
QPushButton#accentBtn:hover {{
    background-color: #047857;
}}
QPushButton#accentSecondary {{
    background-color: #164e63;
    color: #bae6fd;
    border: 1px solid #0e7490;
}}
QPushButton#accentSecondary:hover {{
    background-color: #155e75;
    border-color: #38bdf8;
}}
QPushButton#modeButton {{
    background-color: #134e4a;
    color: #99f6e4;
    border: 1px solid #0f766e;
    font-weight: 700;
}}
QPushButton#modeButton:hover {{
    background-color: #115e59;
    border-color: #2dd4bf;
}}
QPushButton#dangerSubtle {{
    background-color: #450a0a;
    color: #fca5a5;
    border: 1px solid #991b1b;
}}
QPushButton#dangerSubtle:hover {{
    background-color: #7f1d1d;
}}
QPushButton#miniLinkButton {{
    background-color: transparent;
    border: none;
    color: #38bdf8;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#miniLinkButton:hover {{
    text-decoration: underline;
    background-color: #0f172a;
    border-radius: 4px;
}}
QPushButton#helpBadgeBtn {{
    background-color: #334155;
    color: #38bdf8;
    border: 1px solid #475569;
    border-radius: 9px;
    padding: 0px;
    font-size: 8pt;
    font-weight: 700;
}}
QPushButton#helpBadgeBtn:hover {{
    background-color: #0284c7;
    color: #ffffff;
    border-color: #0284c7;
}}
QLineEdit, QComboBox {{
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 22px;
}}
QSpinBox, QDoubleSpinBox {{
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 2px 4px;
    min-height: 24px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1.5px solid #38bdf8;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: #1e293b;
    color: #64748b;
    border-color: #334155;
}}
QComboBox QAbstractItemView {{
    background-color: #1e293b;
    color: #f1f5f9;
    border: 1px solid #475569;
    selection-background-color: #0284c7;
    selection-color: #ffffff;
    outline: 0;
}}
QCheckBox, QRadioButton {{
    color: #e2e8f0;
    spacing: 6px;
}}
QCheckBox:disabled, QRadioButton:disabled {{
    color: #64748b;
}}
QListWidget, QTableWidget {{
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 6px;
    alternate-background-color: #162032;
    selection-background-color: #0c4a6e;
    selection-color: #e0f2fe;
    gridline-color: #334155;
    outline: 0;
}}
QHeaderView::section {{
    background-color: #1e293b;
    color: #e2e8f0;
    border: none;
    border-right: 1px solid #334155;
    border-bottom: 1px solid #475569;
    padding: 5px 7px;
    font-weight: 700;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: #334155;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: #38bdf8;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: #0f172a;
    border: 1.5px solid #38bdf8;
    width: 13px;
    height: 13px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{
    background: #0c4a6e;
}}
QSplitter::handle {{
    background-color: #334155;
}}
QSplitter::handle:horizontal {{
    width: 4px;
}}
QSplitter::handle:vertical {{
    height: 4px;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #475569;
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: #64748b;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #475569;
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: #64748b;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    height: 0px;
}}
QTabWidget::pane {{
    border: 1px solid #334155;
    background-color: #1e293b;
    border-radius: 6px;
}}
QTabBar::tab {{
    background-color: #0f172a;
    color: #94a3b8;
    border: 1px solid #334155;
    padding: 5px 12px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
}}
QTabBar::tab:selected {{
    background-color: #1e293b;
    color: #38bdf8;
    font-weight: 700;
}}
QProgressBar {{
    border: 1px solid #334155;
    border-radius: 4px;
    background-color: #0f172a;
    text-align: center;
    color: #f1f5f9;
}}
QProgressBar::chunk {{
    background-color: #0284c7;
    border-radius: 3px;
}}
QScrollArea {{
    border: none;
    background-color: transparent;
}}
QToolTip {{
    background-color: #0f172a;
    color: #f8fafc;
    border: 1px solid #38bdf8;
    border-radius: 4px;
    padding: 5px 8px;
}}
"""
    return f"""
QMainWindow, QDialog {{
    background-color: #f4f5f7;
    color: #111827;
    font-family: {font_stack};
    font-size: 9.5pt;
}}
QWidget {{
    font-family: {font_stack};
}}
QFrame#topHeaderBar {{
    background-color: #ffffff;
    border-bottom: 1px solid #d6dde6;
}}
QFrame#fileSourceBar {{
    background-color: #f8fafc;
    border-bottom: 1px solid #e2e8f0;
}}
QFrame#chartCard, QFrame#tableCard, QFrame#jmpControlsCard {{
    background-color: #ffffff;
    border: 1px solid #d6dde6;
    border-radius: 8px;
}}
QFrame#chartToolbar {{
    background-color: #f8fafc;
    border-bottom: 1px solid #e2e8f0;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
}}
QFrame#chartToolbar QPushButton {{
    padding: 4px 7px;
}}
QGroupBox {{
    background-color: #ffffff;
    border: 1px solid #d6dde6;
    border-radius: 8px;
    margin-top: 13px;
    padding: 13px 10px 10px 10px;
    font-weight: 700;
    color: #111827;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: #0f4c5c;
    background-color: #ffffff;
}}
QLabel {{
    color: #374151;
}}
QLabel#appTitle, QLabel#appTitleLabel {{
    font-size: 11.5pt;
    font-weight: 700;
    color: #111827;
}}
QLabel#versionBadge {{
    background-color: #e6f2f5;
    color: #0f4c5c;
    border: 1px solid #b8dbe3;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-weight: 700;
}}
QLabel#fileBadge {{
    background-color: #ffffff;
    border: 1px solid #d6dde6;
    border-radius: 5px;
    padding: 3px 8px;
    color: #475569;
    font-size: 8.5pt;
}}
QLabel#zoomBadge {{
    background-color: #eef2f6;
    border: 1px solid #d6dde6;
    color: #1f2937;
    border-radius: 5px;
    padding: 3px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#pageLabel {{
    font-weight: 700;
    color: #111827;
    padding: 0 5px;
}}
QLabel#sectionTitle, QLabel#sectionHeader {{
    font-size: 10pt;
    font-weight: 700;
    color: #111827;
}}
QLabel#mutedLabel, QLabel#subtleHint {{
    font-size: 8.5pt;
    color: #64748b;
}}
QPushButton {{
    background-color: #ffffff;
    color: #1f2937;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 10px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #f8fafc;
    border-color: #94a3b8;
}}
QPushButton:pressed {{
    background-color: #e2e8f0;
}}
QPushButton:focus {{
    border: 1.5px solid #0f4c5c;
}}
QPushButton:checked {{
    background-color: #e6f2f5;
    border-color: #0f4c5c;
    color: #0f4c5c;
}}
QPushButton:disabled {{
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}}
QPushButton#primaryBtn, QPushButton#primaryButton, QPushButton#accentPrimary {{
    background-color: #0f4c5c;
    color: #ffffff;
    border: 1px solid #0b3a47;
    padding: 7px 14px;
    font-size: 10pt;
    font-weight: 700;
}}
QPushButton#primaryBtn:hover, QPushButton#primaryButton:hover, QPushButton#accentPrimary:hover {{
    background-color: #0b3a47;
}}
QPushButton#primaryBtn:pressed, QPushButton#primaryButton:pressed, QPushButton#accentPrimary:pressed {{
    background-color: #082b35;
}}
QPushButton#primaryBtn:disabled, QPushButton#primaryButton:disabled, QPushButton#accentPrimary:disabled {{
    background-color: #94a3b8;
    border-color: #94a3b8;
    color: #f8fafc;
}}
QPushButton#accentBtn {{
    background-color: #059669;
    color: #ffffff;
    border: 1px solid #047857;
    padding: 6px 12px;
    font-weight: 700;
}}
QPushButton#accentBtn:hover {{
    background-color: #047857;
}}
QPushButton#helpBadgeBtn {{
    background-color: #e0f2fe;
    color: #0369a1;
    border: 1px solid #bae6fd;
    border-radius: 9px;
    padding: 0px;
    font-size: 8pt;
    font-weight: 700;
}}
QPushButton#helpBadgeBtn:hover {{
    background-color: #0284c7;
    color: #ffffff;
    border-color: #0284c7;
}}
QPushButton#accentSecondary {{
    background-color: #eef6f8;
    color: #0f4c5c;
    border: 1px solid #b8dbe3;
}}
QPushButton#accentSecondary:hover {{
    background-color: #dceef3;
    border-color: #8bc3d1;
}}
QPushButton#modeButton {{
    background-color: #f0fdfa;
    color: #0f766e;
    border: 1px solid #99f6e4;
    font-weight: 700;
}}
QPushButton#modeButton:hover {{
    background-color: #ccfbf1;
}}
QPushButton#dangerSubtle {{
    color: #b91c1c;
    border-color: #fecaca;
    background-color: #fef2f2;
}}
QPushButton#dangerSubtle:hover {{
    background-color: #fee2e2;
}}
QPushButton#miniLinkButton {{
    background-color: transparent;
    border: none;
    color: #0f4c5c;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#miniLinkButton:hover {{
    text-decoration: underline;
    background-color: #eef6f8;
    border-radius: 4px;
}}
QLineEdit, QComboBox {{
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 4px 8px;
    color: #111827;
    min-height: 22px;
}}
QSpinBox, QDoubleSpinBox {{
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 2px 4px;
    color: #111827;
    min-height: 24px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1.5px solid #0f4c5c;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}}
QComboBox QAbstractItemView {{
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #cbd5e1;
    selection-background-color: #e6f2f5;
    selection-color: #0f4c5c;
    outline: 0;
}}
QCheckBox, QRadioButton {{
    color: #1f2937;
    spacing: 6px;
}}
QCheckBox:disabled, QRadioButton:disabled {{
    color: #94a3b8;
}}
QListWidget, QTableWidget {{
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    alternate-background-color: #f8fafc;
    selection-background-color: #e6f2f5;
    selection-color: #0f4c5c;
    gridline-color: #e2e8f0;
    outline: 0;
}}
QHeaderView::section {{
    background-color: #f1f5f9;
    color: #374151;
    font-weight: 700;
    padding: 5px 7px;
    border: none;
    border-right: 1px solid #e2e8f0;
    border-bottom: 1px solid #cbd5e1;
}}
QProgressBar {{
    background-color: #e2e8f0;
    border: none;
    border-radius: 4px;
    height: 8px;
}}
QProgressBar::chunk {{
    background-color: #0f4c5c;
    border-radius: 4px;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: #d6dde6;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: #0f4c5c;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: #ffffff;
    border: 1.5px solid #0f4c5c;
    width: 13px;
    height: 13px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{
    background: #e6f2f5;
}}
QSplitter::handle {{
    background-color: #e2e8f0;
}}
QSplitter::handle:horizontal {{
    width: 4px;
}}
QSplitter::handle:vertical {{
    height: 4px;
}}
QScrollArea {{
    border: none;
    background-color: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #cbd5e1;
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: #94a3b8;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #cbd5e1;
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: #94a3b8;
}}
QToolTip {{
    background-color: #111827;
    color: #f8fafc;
    border: 1px solid #374151;
    border-radius: 4px;
    padding: 4px 8px;
}}
"""


APP_STYLESHEET = build_app_stylesheet()


def _build_light_palette() -> QPalette:
    """Explicit light palette so macOS/Windows Dark Mode never bleeds into light QSS."""
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#f4f5f7"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#111827"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f8fafc"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#111827"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#f8fafc"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#111827"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#64748b"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#1f2937"))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#0f4c5c"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Link, QColor("#0f4c5c"))
    pal.setColor(QPalette.ColorRole.Light, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Midlight, QColor("#e2e8f0"))
    pal.setColor(QPalette.ColorRole.Mid, QColor("#94a3b8"))
    pal.setColor(QPalette.ColorRole.Dark, QColor("#64748b"))
    pal.setColor(QPalette.ColorRole.Shadow, QColor("#334155"))

    # Disabled group
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#94a3b8"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#94a3b8"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#94a3b8"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor("#f1f5f9"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor("#f1f5f9"))
    return pal


def _build_dark_palette() -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#0f172a"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#f1f5f9"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#0f172a"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#1e293b"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#0f172a"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#f8fafc"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#f1f5f9"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#64748b"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#334155"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#f1f5f9"))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#0284c7"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Link, QColor("#38bdf8"))
    pal.setColor(QPalette.ColorRole.Light, QColor("#334155"))
    pal.setColor(QPalette.ColorRole.Midlight, QColor("#1e293b"))
    pal.setColor(QPalette.ColorRole.Mid, QColor("#475569"))
    pal.setColor(QPalette.ColorRole.Dark, QColor("#0f172a"))
    pal.setColor(QPalette.ColorRole.Shadow, QColor("#020617"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#64748b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#64748b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#64748b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor("#1e293b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor("#1e293b"))
    return pal


def _ensure_offscreen_fonts() -> None:
    """Register bundled TrueType fonts in headless offscreen mode when the system font DB is empty."""
    if QFontDatabase.families():
        return
    try:
        import matplotlib
        ttf_dir = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
            font_path = ttf_dir / name
            if font_path.is_file():
                QFontDatabase.addApplicationFont(str(font_path))
    except Exception:
        pass


def apply_app_theme(app: QApplication | None = None, theme: str = "light", force: bool = False) -> None:
    """Apply cross-platform Fusion style, light/dark palette, font, and QSS."""
    global _CURRENT_THEME
    instance = app or QApplication.instance()
    if instance is None or not isinstance(instance, QApplication):
        return
    _ensure_offscreen_fonts()
    norm_theme = "dark" if str(theme).lower() == "dark" else "light"
    if instance.property("_auto_charting_themed") is True and instance.property("_auto_charting_theme") == norm_theme and not force:
        return
    _CURRENT_THEME = norm_theme
    instance.setStyle("Fusion")
    instance.setPalette(_build_dark_palette() if norm_theme == "dark" else _build_light_palette())
    if not instance.property("_auto_charting_font_set"):
        base_font = QFont()
        if sys.platform == "darwin":
            base_font.setFamily(".AppleSystemUIFont")
            base_font.setPointSize(11)
        elif sys.platform == "win32":
            base_font.setFamily("Segoe UI")
            base_font.setPointSize(9)
        else:
            base_font.setPointSize(9)
        instance.setFont(base_font)
        instance.setProperty("_auto_charting_font_set", True)
    instance.setStyleSheet(build_app_stylesheet(norm_theme))
    instance.setProperty("_auto_charting_themed", True)
    instance.setProperty("_auto_charting_theme", norm_theme)


def set_app_theme(theme: str, app: QApplication | None = None) -> str:
    """Switch application theme ('light' or 'dark') live across all windows."""
    apply_app_theme(app=app, theme=theme, force=True)
    return _CURRENT_THEME


class NoWheelEventFilter(QObject):
    """Prevent accidental mouse wheel / trackpad scroll changes on QComboBox widgets."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and isinstance(watched, QComboBox):
            event.ignore()
            return True
        return super().eventFilter(watched, event)


def disable_wheel_on_combos(root: QWidget) -> None:
    """Install NoWheelEventFilter on all QComboBox descendants of root."""
    filt = root.findChild(NoWheelEventFilter, "_noWheelComboFilter")
    if filt is None:
        filt = NoWheelEventFilter(root)
        filt.setObjectName("_noWheelComboFilter")
    for combo in root.findChildren(QComboBox):
        combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        combo.removeEventFilter(filt)
        combo.installEventFilter(filt)


def set_status_message(label: QLabel, message: str, level: str = "info") -> None:
    """Render a color-coded status message with clear icon/badge feedback."""
    is_dark = _CURRENT_THEME == "dark"
    palette_map = {
        "ok": ("✓", "#15803d" if not is_dark else "#4ade80", "#f0fdf4" if not is_dark else "#052e16", "#86efac" if not is_dark else "#166534"),
        "error": ("✕", "#b91c1c" if not is_dark else "#f87171", "#fef2f2" if not is_dark else "#450a0a", "#fca5a5" if not is_dark else "#991b1b"),
        "warning": ("⚠", "#b45309" if not is_dark else "#fbbf24", "#fffbeb" if not is_dark else "#451a03", "#fcd34d" if not is_dark else "#92400e"),
        "info": ("ℹ", "#1e293b" if not is_dark else "#e2e8f0", "#f8fafc" if not is_dark else "#1e293b", "#cbd5e1" if not is_dark else "#334155"),
    }
    icon, fg, bg, border = palette_map.get(level, palette_map["info"])
    label.setProperty("_status_level", level)
    label.setProperty("_status_raw_msg", message)
    label.setText(f"{icon}  {message}")
    label.setStyleSheet(
        f"color: {fg}; background-color: {bg}; border: 1px solid {border}; "
        "border-radius: 5px; padding: 3px 8px; font-weight: 600;"
    )


def refresh_status_message_theme(label: QLabel) -> None:
    """Re-apply theme-appropriate colors to a status label without changing its text."""
    raw = label.property("_status_raw_msg")
    level = label.property("_status_level") or "info"
    if raw is not None:
        set_status_message(label, str(raw), str(level))


class HelpBadge(QPushButton):
    """Compact '?' badge showing rich contextual help on hover and click."""

    def __init__(self, title: str, description: str, parent: QWidget | None = None):
        super().__init__("?", parent)
        self.setObjectName("helpBadgeBtn")
        self.setFixedSize(18, 18)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title = title
        self._description = description
        self.setToolTip(f"<b>{title}</b><br>{description}")
        self.clicked.connect(self._show_callout)

    def set_help(self, title: str, description: str) -> None:
        self._title = title
        self._description = description
        self.setToolTip(f"<b>{title}</b><br>{description}")

    def _show_callout(self) -> None:
        QToolTip.showText(self.mapToGlobal(self.rect().bottomRight()), f"<b>{self._title}</b><br>{self._description}", self)


class GuidedTourDialog(QDialog):
    """Step-by-step onboarding bubble guide for new users."""

    def __init__(
        self,
        steps: list[tuple[str, str]],
        title: str = "Quick Start Guide",
        parent: QWidget | None = None,
        lang: str = DEFAULT_LANGUAGE,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 320)
        self._steps = steps
        self._lang = lang
        self._idx = 0

        layout = QVBoxLayout(self)
        self.lbl_step = QLabel()
        self.lbl_step.setStyleSheet("font-size: 11.5pt; font-weight: 700;")
        self.lbl_body = QLabel()
        self.lbl_body.setWordWrap(True)
        self.lbl_body.setStyleSheet("font-size: 10pt; padding: 10px; border: 1px solid #cbd5e1; border-radius: 6px;")
        self.lbl_counter = QLabel()
        self.lbl_counter.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self.lbl_step)
        layout.addWidget(self.lbl_body, 1)
        layout.addWidget(self.lbl_counter)

        nav = QHBoxLayout()
        self.btn_prev = QPushButton(tr("tour_back", lang))
        self.btn_next = QPushButton(tr("tour_next", lang))
        self.btn_next.setObjectName("primaryBtn")
        self.btn_close = QPushButton(tr("tour_done", lang))
        self.btn_prev.clicked.connect(lambda: self._go(-1))
        self.btn_next.clicked.connect(lambda: self._go(1))
        self.btn_close.clicked.connect(self.accept)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.btn_next)
        nav.addStretch(1)
        nav.addWidget(self.btn_close)
        layout.addLayout(nav)
        self._render()

    def _go(self, delta: int) -> None:
        self._idx = max(0, min(len(self._steps) - 1, self._idx + delta))
        self._render()

    def _render(self) -> None:
        if not self._steps:
            return
        step_title, step_desc = self._steps[self._idx]
        self.lbl_step.setText(
            tr("tour_step_fmt", self._lang, idx=self._idx + 1, total=len(self._steps), title=step_title)
        )
        self.lbl_body.setText(step_desc)
        self.lbl_counter.setText("  ".join("●" if i == self._idx else "○" for i in range(len(self._steps))))
        self.btn_prev.setEnabled(self._idx > 0)
        self.btn_next.setEnabled(self._idx < len(self._steps) - 1)


def fit_window_to_screen(window: QMainWindow, preferred_w: int = 1500, preferred_h: int = 920) -> None:
    """Size window cleanly within the active screen's available geometry (MacBook & Windows DPI safe)."""
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        window.resize(preferred_w, preferred_h)
        return
    avail = screen.availableGeometry()
    w = min(preferred_w, max(960, int(avail.width() * 0.94)))
    h = min(preferred_h, max(620, int(avail.height() * 0.92)))
    window.resize(w, h)


def excel_column_label(index: int) -> str:
    """Convert 0-based column index to Excel letter (0 -> A, 25 -> Z, 26 -> AA)."""
    if index < 0:
        return "?"
    chars: list[str] = []
    n = index + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(65 + rem))
    return "".join(reversed(chars))


class TableZoomFilter(QObject):
    """Support macOS trackpad pinch and Ctrl/Cmd+Wheel font zoom on summary/fail tables."""

    def __init__(self, targets: dict[QObject, QTableWidget], parent=None):
        super().__init__(parent)
        self._targets = targets

    def eventFilter(self, watched, event):
        table = self._targets.get(watched)
        if table is None:
            return super().eventFilter(watched, event)
        if event.type() == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            val = float(event.value())
            if val:
                factor = max(0.5, min(2.0, 1.0 + val))
                self._zoom_table(table, factor)
                return True
        zoom_mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
        if event.type() == QEvent.Type.Wheel and (event.modifiers() & zoom_mods):
            steps = event.angleDelta().y() / 120.0
            if steps:
                self._zoom_table(table, 1.12 ** steps)
                return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _zoom_table(table: QTableWidget, factor: float):
        font = table.font()
        size = font.pointSizeF() or 10.0
        font.setPointSizeF(max(7.0, min(24.0, size * factor)))
        table.setFont(font)
        table.horizontalHeader().setFont(font)
        table.verticalHeader().setFont(font)
        table.resizeRowsToContents()


class MultiSheetDialog(QDialog):
    def __init__(self, sheets: list[str], lang: str = DEFAULT_LANGUAGE, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_select_sheets_title", lang))
        self.resize(420, 340)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("dlg_select_sheets_hint", lang)))
        self.items = QListWidget()
        self.items.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.items.addItems(sheets)
        for i in range(self.items.count()):
            self.items.item(i).setSelected(i == 0)
        layout.addWidget(self.items)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        disable_wheel_on_combos(self)

    def selected(self) -> list[str]:
        return [i.text() for i in self.items.selectedItems()]


class InsightHeaderDialog(QDialog):
    """Friendly header-row chooser showing an expanded scrollable preview of worksheet rows & columns."""

    def __init__(
        self,
        preview_rows: list[list[str]],
        suggested_row: int,
        lang: str = DEFAULT_LANGUAGE,
        parent=None,
        load_more_cb=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_insight_header_title", lang))
        self.resize(980, 580)
        self._load_more_cb = load_more_cb
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("dlg_insight_header_prompt", lang)))

        row_bar = QHBoxLayout()
        self.spin = QSpinBox()
        self.spin.setRange(1, 1_000_000)
        self.spin.setValue(max(1, int(suggested_row)))
        row_bar.addWidget(self.spin)

        if load_more_cb is not None:
            row_bar.addSpacing(12)
            row_bar.addWidget(QLabel(tr("dlg_preview_rows_lbl", lang)))
            self.rows_combo = QComboBox()
            for cnt in (50, 100, 200):
                self.rows_combo.addItem(str(cnt), cnt)
            self.rows_combo.currentIndexChanged.connect(self._on_row_limit_changed)
            row_bar.addWidget(self.rows_combo)

        row_bar.addStretch(1)
        layout.addLayout(row_bar)

        self.preview = QTableWidget()
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.preview.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.preview.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.preview.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._populate_preview(preview_rows, suggested_row)
        self.preview.cellClicked.connect(lambda r, _c: self.spin.setValue(r + 1))
        self.spin.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self.preview, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        disable_wheel_on_combos(self)

    def _populate_preview(self, preview_rows: list[list[str]], select_row: int) -> None:
        max_cols = max((len(r) for r in preview_rows), default=0)
        self.preview.setRowCount(len(preview_rows))
        self.preview.setColumnCount(max_cols)
        self.preview.setVerticalHeaderLabels([f"Row {i + 1}" for i in range(len(preview_rows))])
        self.preview.setHorizontalHeaderLabels([f"Col {excel_column_label(c)}" for c in range(max_cols)])
        for r_idx, row_vals in enumerate(preview_rows):
            for c_idx, val in enumerate(row_vals):
                self.preview.setItem(r_idx, c_idx, QTableWidgetItem(val))
        self.preview.resizeColumnsToContents()
        for c_idx in range(max_cols):
            if self.preview.columnWidth(c_idx) > 220:
                self.preview.setColumnWidth(c_idx, 220)
        if 1 <= select_row <= len(preview_rows):
            self.preview.selectRow(select_row - 1)

    def _on_spin_changed(self, val: int) -> None:
        if 1 <= val <= self.preview.rowCount():
            self.preview.blockSignals(True)
            self.preview.selectRow(val - 1)
            self.preview.blockSignals(False)

    def _on_row_limit_changed(self) -> None:
        if self._load_more_cb is None:
            return
        cnt = int(self.rows_combo.currentData() or 50)
        rows = self._load_more_cb(cnt)
        self._populate_preview(rows, int(self.spin.value()))

    def header_row(self) -> int:
        return int(self.spin.value())


class ExportOptionsDialog(QDialog):
    def __init__(self, has_fail: bool, lang: str = DEFAULT_LANGUAGE, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_export_opts_title", lang))
        layout = QVBoxLayout(self)
        self.options: dict[str, QCheckBox] = {}
        for key, label_key, checked in [
            ("charts", "opt_charts", True),
            ("summary", "opt_summary", True),
            ("stats", "opt_stats", True),
            ("failures", "opt_failures", has_fail),
            ("data", "opt_data", True),
        ]:
            cb = QCheckBox(tr(label_key, lang))
            cb.setChecked(checked)
            self.options[key] = cb
            layout.addWidget(cb)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        disable_wheel_on_combos(self)

    def selected(self) -> dict[str, bool]:
        return {k: v.isChecked() for k, v in self.options.items()}


def filter_vendor_breakdown_fields(
    all_columns: list[str],
    mapping_added_cols: set[str],
    bm_added_cols: set[str],
    search_query: str = "",
) -> list[str]:
    """Return eligible Vendor/Breakdown fields:
    - Original columns from measurement file (always available)
    - Columns from Mapping List: ONLY those containing 'vendor' (case-insensitive)
    - Columns from Build Matrix: ALL columns
    Filtered optionally by `search_query`.
    """
    q = search_query.strip().casefold()
    eligible: list[str] = []
    for col in all_columns:
        if col in mapping_added_cols and col not in bm_added_cols:
            if "vendor" not in col.casefold():
                continue
        if q and q not in col.casefold():
            continue
        eligible.append(col)
    return eligible


def apply_combo_filter(combo: QComboBox, filter_text: str) -> None:
    """Filter a QComboBox's stored `_all_items` case-insensitively while preserving selection."""
    all_items: list[str] = list(combo.property("_all_items") or [])
    cur = combo.currentText()
    needle = filter_text.strip().casefold()
    filtered = [item for item in all_items if needle in item.casefold()] if needle else all_items
    if cur and cur in all_items and cur not in filtered:
        filtered = [cur] + filtered
    combo.blockSignals(True)
    combo.clear()
    combo.addItem("")
    combo.addItems(filtered)
    if cur and cur in filtered:
        combo.setCurrentText(cur)
    combo.blockSignals(False)


def populate_filterable_combo(
    combo: QComboBox,
    names: list[str],
    selected: str = "",
    filter_edit: QLineEdit | None = None,
) -> None:
    """Populate a filterable QComboBox and re-apply any active filter query."""
    clean_names = [str(n) for n in names]
    combo.setProperty("_all_items", clean_names)
    combo.blockSignals(True)
    combo.clear()
    combo.addItem("")
    combo.addItems(clean_names)
    if selected and selected in clean_names:
        combo.setCurrentText(selected)
    combo.blockSignals(False)
    if filter_edit is not None and filter_edit.text().strip():
        apply_combo_filter(combo, filter_edit.text())


def make_filterable_combo(placeholder: str = "Filter...") -> tuple[QWidget, QLineEdit, QComboBox]:
    """Create a non-squishing (QLineEdit + QComboBox) wrapper suitable for QFormLayout."""
    wrap = QWidget()
    wrap.setMinimumHeight(64)
    wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    v = QVBoxLayout(wrap)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)

    flt = QLineEdit()
    flt.setPlaceholderText(placeholder)
    flt.setClearButtonEnabled(True)
    flt.setMinimumHeight(28)
    flt.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    combo = QComboBox()
    combo.setMinimumHeight(30)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    combo.setProperty("_all_items", [])

    flt.textChanged.connect(lambda text, cb=combo: apply_combo_filter(cb, text))
    v.addWidget(flt)
    v.addWidget(combo)
    return wrap, flt, combo

