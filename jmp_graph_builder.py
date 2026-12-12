"""JMP-style interactive Drag & Drop Graph Builder window matching JMP layout, Y Axis Settings, and rendering."""
from __future__ import annotations

from collections.abc import Iterable
import io
import math
import os
from pathlib import Path
from typing import Any

import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
from matplotlib.path import Path as MplPath
import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator, MultipleLocator
from matplotlib.widgets import RectangleSelector
from PySide6.QtCore import QBuffer, QEvent, QEventLoop, QIODevice, QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QDrag, QIcon, QImage, QPainter, QPen, QPixmap, QPolygon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from cosmetic_charts import configure_matplotlib_fonts
from i18n import DEFAULT_LANGUAGE
from jmp_axis_dialog import AxisSettings, JMPAxisSettingsDialog, JMPXAxisSettingsDialog, ReferenceLineSpec
from jmp_icons import make_column_icon, make_element_icon, make_tool_cursor, make_toolbar_icon
from jmp_local_filter import JMPLocalDataFilterPanel
from jmp_models import JMPDataTableModel

JMP_COLUMN_MIME = "application/x-jmp-column"
JMP_ZONE_SOURCE_MIME = "application/x-jmp-zone-source"

ZONE_NAMES: tuple[str, ...] = (
    "X",
    "Y",
    "Group X",
    "Group Y",
    "Overlay",
    "Color",
    "Wrap",
    "Page",
)

ELEMENT_NAMES: tuple[str, ...] = (
    "Points",
    "Smoother",
    "Line of Fit",
    "Ellipse",
    "Contour",
    "Line",
    "Bar",
    "Area",
    "Box Plot",
    "Histogram",
    "Heatmap",
    "Pie",
    "Treemap",
    "Mosaic",
    "Caption Box (Per Factor)",
    "Formula",
)

_JMP_PALETTE: tuple[str, ...] = (
    "#3b6fd8",
    "#c84b59",
    "#2f8f5b",
    "#d97d2b",
    "#7e57c2",
    "#1f8ea3",
    "#8c564b",
    "#e377c2",
)

TOOLBAR_TOOLS: tuple[str, ...] = (
    "Arrow",
    "Help",
    "Selection",
    "Scroller",
    "Grabber",
    "Brush",
    "Lasso",
    "Magnifier",
    "Crosshair",
    "Ruler",
    "Show Data Table",
    "Local Data Filter",
)

_TOOL_MODE_NAMES: tuple[str, ...] = (
    "Arrow",
    "Help",
    "Selection",
    "Scroller",
    "Grabber",
    "Brush",
    "Lasso",
    "Magnifier",
    "Crosshair",
    "Ruler",
)


class _DraggableColumnsList(QListWidget):
    """JMP Columns list initiating QDrag with JMP_COLUMN_MIME."""

    def startDrag(self, supportedActions) -> None:  # noqa: N802
        item = self.currentItem()
        if item is None:
            return
        col = item.data(Qt.ItemDataRole.UserRole) or item.text()
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(JMP_COLUMN_MIME, str(col).encode("utf-8"))
        mime.setText(str(col))
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class _DropZoneWidget(QFrame):
    """Exact JMP drop zone supporting drop-in, drag-out-to-delete, and drag-to-move."""

    variableDropped = Signal(str, str, str)  # target_zone, col_name, source_zone
    variableRemoved = Signal(str)  # zone_name

    def __init__(
        self,
        zone_name: str,
        *,
        vertical: bool = False,
        min_w: int = 0,
        min_h: int = 24,
        max_w: int | None = None,
        max_h: int | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.zone_name = zone_name
        self._vertical = vertical
        self._column_name: str | None = None
        self._display_name: str | None = None
        self._drag_start_pos: QPoint | None = None

        self.setAcceptDrops(True)
        if min_w:
            self.setMinimumWidth(min_w)
        if min_h:
            self.setMinimumHeight(min_h)
        if max_w:
            self.setMaximumWidth(max_w)
        if max_h:
            self.setMaximumHeight(max_h)
        self._apply_idle_style()

    def _apply_idle_style(self, highlight: bool = False) -> None:
        if highlight:
            self.setStyleSheet(
                "QFrame { background-color: #dbeafe; border: 1.5px solid #3b82f6; border-radius: 2px; }"
            )
        elif self._column_name:
            self.setStyleSheet(
                "QFrame { background-color: #f8f9fb; border: 1px solid #b8bcc4; border-radius: 2px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame { background-color: #f4f4f6; border: 1px solid #d4d6dc; border-radius: 2px; }"
            )

    def column_name(self) -> str | None:
        return self._column_name

    def set_column(self, col_name: str | None, display_name: str | None = None) -> None:
        clean = str(col_name).strip() if col_name else None
        self._column_name = clean or None
        disp = str(display_name).strip() if display_name else None
        self._display_name = (disp or self._column_name) if self._column_name else None
        self._apply_idle_style()
        self.setToolTip(
            f"{self.zone_name}: {self._display_name} (drag out to delete, right-click to clear)"
            if self._column_name
            else f"Drop column here for {self.zone_name}"
        )
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        if self._column_name:
            shown = self._display_name or self._column_name
            text = (
                f"{self.zone_name}: {shown}"
                if self.zone_name in ("Overlay", "Color", "Size", "Interval")
                else shown
            )
            p.setPen(QColor("#1f2328"))
            font = p.font()
            font.setBold(True)
            font.setPointSize(9)
            p.setFont(font)
        else:
            text = self.zone_name
            p.setPen(QColor("#8c919a"))
            font = p.font()
            font.setBold(True)
            font.setPointSize(9)
            p.setFont(font)

        if self._vertical:
            p.save()
            p.translate(self.width() / 2.0, self.height() / 2.0)
            p.rotate(-90 if self.zone_name == "Y" else 90)
            p.drawText(
                int(-self.height() / 2.0),
                int(-self.width() / 2.0),
                self.height(),
                self.width(),
                Qt.AlignmentFlag.AlignCenter,
                text,
            )
            p.restore()
        else:
            p.drawText(self.rect().adjusted(4, 0, -4, 0), Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._column_name:
            self._drag_start_pos = event.position().toPoint()
        elif event.button() == Qt.MouseButton.RightButton and self._column_name:
            menu = QMenu(self)
            act_rm = menu.addAction(f"Remove '{self._column_name}' from {self.zone_name}")
            if menu.exec(event.globalPosition().toPoint()) == act_rm:
                self.variableRemoved.emit(self.zone_name)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if (
            self._column_name
            and self._drag_start_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and (event.position().toPoint() - self._drag_start_pos).manhattanLength() >= 8
        ):
            col = self._column_name
            self._drag_start_pos = None
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(JMP_COLUMN_MIME, col.encode("utf-8"))
            mime.setData(JMP_ZONE_SOURCE_MIME, self.zone_name.encode("utf-8"))
            mime.setText(col)
            drag.setMimeData(mime)
            result = drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction)
            # Dragged out into empty space -> delete variable from this zone!
            if result == Qt.DropAction.IgnoreAction:
                self.variableRemoved.emit(self.zone_name)
            return
        super().mouseMoveEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(JMP_COLUMN_MIME) or event.mimeData().hasText():
            self._apply_idle_style(highlight=True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._apply_idle_style(highlight=False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._apply_idle_style(highlight=False)
        mime = event.mimeData()
        if mime.hasFormat(JMP_COLUMN_MIME):
            col = bytes(mime.data(JMP_COLUMN_MIME)).decode("utf-8", errors="ignore").strip()
        else:
            col = mime.text().strip()
        src_zone = ""
        if mime.hasFormat(JMP_ZONE_SOURCE_MIME):
            src_zone = bytes(mime.data(JMP_ZONE_SOURCE_MIME)).decode("utf-8", errors="ignore").strip()
        if col:
            self.variableDropped.emit(self.zone_name, col, src_zone)
            event.acceptProposedAction()


class JMPGraphBuilderWindow(QMainWindow):
    """Exact JMP-style Graph Builder with Drag-Out-to-Delete, Y Axis Settings Dialog, and Publication Rendering."""

    def __init__(self, model: JMPDataTableModel, lang: str = DEFAULT_LANGUAGE, parent: QWidget | None = None):
        super().__init__(parent)
        self._model = model
        self._lang = lang
        self._syncing_selection = False
        self._done_mode = False
        self._tool_mode = "Arrow"

        self._zone_values: dict[str, str | None] = {z: None for z in ZONE_NAMES}
        self._extra_zones: dict[str, str | None] = {"Map Shape": None, "Size": None, "Interval": None, "Freq": None}
        self._active_elements: list[str] = ["Points"]
        self._undo_stack: list[tuple[dict[str, str | None], dict[str, str | None], list[str]]] = []
        self._y_axis_settings = AxisSettings(minor_ticks=4, dec=2)
        self._x_axis_settings = AxisSettings(minor_ticks=0, dec=2, label_orientation="Automatic")
        self._specs_seeded = False
        self._custom_title: str | None = None
        self._custom_xlabel: str | None = None
        self._custom_ylabel: str | None = None

        self._artist_rows: list[tuple[Any, list[int], str]] = []  # (artist, row_indices, label)
        self._rect_selector: RectangleSelector | None = None
        self._hover_annot = None
        self._crosshair_v = None
        self._crosshair_h = None
        self._ruler_pts: list[tuple[Any, float, float]] = []
        self._ruler_line = None
        self._ruler_annot = None
        self._ruler_drag: dict[str, Any] | None = None
        self._help_filter_installed = False
        self._lasso_pts: list[tuple[float, float]] = []
        self._lasso_ax = None
        self._lasso_line = None
        self._pan_drag: dict[str, Any] | None = None
        self._axis_drag: dict[str, Any] | None = None
        self._local_filter_panel: JMPLocalDataFilterPanel | None = None
        self._custom_color_overrides: dict[str, str] = {}

        self._build_ui()
        self._populate_columns()
        self._seed_specs_into_y_axis()
        self._update_action_buttons()

        self._model.selectionChanged.connect(self._on_model_selection_changed)
        self._model.rowStatesChanged.connect(self.render_graph)
        self._model.specsChanged.connect(self._on_specs_changed)
        self._model.dataChanged.connect(self._on_data_changed)
        self.render_graph()

    def _build_ui(self) -> None:
        self.setWindowTitle(f"{self._model.name} - Graph Builder")
        self.resize(1260, 820)
        self.setStyleSheet(
            """
            QMainWindow { background-color: #ececee; }
            QWidget { font-size: 12px; }
            QToolBar, QFrame#jmpTopStrip { background-color: #f4f4f6; border-bottom: 1px solid #d0d2d8; }
            QToolButton.jmpElemBtn {
                background-color: #ffffff; border: 1px solid #d0d2d8; border-radius: 3px;
                padding: 2px; min-width: 26px; min-height: 26px;
            }
            QToolButton.jmpElemBtn:checked {
                background-color: #dbeafe; border: 1.5px solid #2563eb;
            }
            QToolButton.jmpElemBtn:hover { background-color: #eef2ff; }
            """
        )

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Exact 12-Icon JMP Top-Right Toolbar ──────────────────────────
        top_strip = QFrame()
        top_strip.setObjectName("jmpTopStrip")
        ts_lay = QHBoxLayout(top_strip)
        ts_lay.setContentsMargins(8, 3, 8, 3)
        ts_lay.setSpacing(3)

        self._toolbar_buttons: dict[str, QToolButton] = {}
        tool_tips = {
            "Arrow": "Arrow — Click/drag-drop or select points/lines",
            "Help": "Help — Click any widget or zone for context help",
            "Selection": "Selection — Drag rectangle to copy high-DPI PNG to clipboard",
            "Scroller": "Scroller — Drag inside plot to scroll X/Y axes",
            "Grabber": "Grabber — Drag inside plot to pan X/Y axes live",
            "Brush": "Brush — Drag rectangle to select rows (2-way sync)",
            "Lasso": "Lasso — Freehand polygon to select rows (2-way sync)",
            "Magnifier": "Magnifier — Drag box or click to zoom (double-click resets)",
            "Crosshair": "Crosshair — Live X/Y coordinate readout",
            "Ruler": "Ruler — 2-point ΔX / ΔY distance measurement",
            "Show Data Table": "Show Data Table — Focus or open source JMP Data Table",
            "Local Data Filter": "Local Data Filter — Toggle far-left filter panel",
        }

        ts_lay.addStretch(1)
        for tname in TOOLBAR_TOOLS:
            tb = QToolButton()
            tb.setIcon(make_toolbar_icon(tname, size=18))
            tb.setIconSize(QSize(18, 18))
            tb.setToolTip(tool_tips.get(tname, tname))
            tb.setAutoRaise(True)
            tb.setFixedSize(26, 26)
            if tname == "Show Data Table":
                tb.setCheckable(False)
                tb.clicked.connect(self._on_show_data_table)
            elif tname == "Local Data Filter":
                tb.setCheckable(True)
                tb.setChecked(False)
                tb.toggled.connect(self._on_toggle_local_filter)
            else:
                tb.setCheckable(True)
                tb.setChecked(tname == "Arrow")
                tb.clicked.connect(lambda _=False, m=tname: self._set_tool_mode(m))
            self._toolbar_buttons[tname] = tb
            ts_lay.addWidget(tb)
            if tname == "Arrow":
                self.btn_reset_view = QToolButton()
                self.btn_reset_view.setIcon(make_toolbar_icon("Reset View", size=18))
                self.btn_reset_view.setIconSize(QSize(18, 18))
                self.btn_reset_view.setToolTip("Reset View — Reset zoom, pan, axis limits, and selection")
                self.btn_reset_view.setAutoRaise(True)
                self.btn_reset_view.setFixedSize(26, 26)
                self.btn_reset_view.clicked.connect(self.reset_view)
                ts_lay.addWidget(self.btn_reset_view)

        self.btn_export = QToolButton()
        self.btn_export.setText("Export ▾")
        self.btn_export.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        exp_menu = QMenu(self.btn_export)
        for fmt_lbl, fmt_key in [("PNG Image…", "png"), ("PDF Report…", "pdf"), ("PowerPoint (PPTX)…", "pptx"), ("Excel Summary…", "xlsx")]:
            act = QAction(fmt_lbl, exp_menu)
            act.triggered.connect(lambda _=False, fk=fmt_key: self._export_chart(fk))
            exp_menu.addAction(act)
        self.btn_export.setMenu(exp_menu)
        ts_lay.addWidget(self.btn_export)
        root.addWidget(top_strip)

        # ── Sub-header: ▾ Graph Builder | Recall/Undo | Dialog/Start Over | Done | 16 Element Icons ──
        sub_bar = QFrame()
        sub_bar.setStyleSheet("QFrame { background-color: #f4f4f6; border-bottom: 1px solid #d0d2d8; }")
        sb_lay = QHBoxLayout(sub_bar)
        sb_lay.setContentsMargins(8, 4, 8, 4)
        sb_lay.setSpacing(6)

        hdr_left = QWidget()
        hl_lay = QVBoxLayout(hdr_left)
        hl_lay.setContentsMargins(0, 0, 0, 0)
        hl_lay.setSpacing(3)
        lbl_gb = QLabel("▾ Graph Builder")
        lbl_gb.setStyleSheet("font-weight: 700; font-size: 13px; color: #1f2328;")
        hl_lay.addWidget(lbl_gb)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)
        self.btn_recall = QPushButton("Recall")
        self.btn_recall.setFixedHeight(22)
        self.btn_recall.clicked.connect(self._recall_defaults)
        self.btn_dialog = QPushButton("Dialog")
        self.btn_dialog.setFixedHeight(22)
        self.btn_dialog.clicked.connect(self.open_y_axis_settings)
        self.btn_undo = QPushButton("Undo")
        self.btn_undo.setFixedHeight(22)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_start_over = QPushButton("Start Over")
        self.btn_start_over.setFixedHeight(22)
        self.btn_start_over.clicked.connect(self.start_over)
        self.btn_done = QPushButton("Done")
        self.btn_done.setCheckable(True)
        self.btn_done.setFixedHeight(22)
        self.btn_done.toggled.connect(self.set_done_mode)
        btn_row.addWidget(self.btn_recall)
        btn_row.addWidget(self.btn_dialog)
        btn_row.addWidget(self.btn_undo)
        btn_row.addWidget(self.btn_start_over)
        btn_row.addWidget(self.btn_done)
        hl_lay.addLayout(btn_row)
        sb_lay.addWidget(hdr_left)

        # 16 JMP icon-only element toggles using crisp make_element_icon
        self._elem_buttons: dict[str, QToolButton] = {}
        elem_strip = QHBoxLayout()
        elem_strip.setSpacing(3)
        for ename in ELEMENT_NAMES:
            tb = QToolButton()
            tb.setProperty("class", "jmpElemBtn")
            tb.setObjectName("jmpElemBtn")
            tb.setIcon(make_element_icon(ename, size=20))
            tb.setIconSize(QSize(20, 20))
            tb.setToolTip(ename)
            tb.setCheckable(True)
            tb.setChecked(ename in self._active_elements)
            tb.clicked.connect(lambda _=False, n=ename: self._on_element_toggled(n))
            self._elem_buttons[ename] = tb
            elem_strip.addWidget(tb)
        sb_lay.addLayout(elem_strip)
        sb_lay.addStretch(1)
        root.addWidget(sub_bar)

        # ── Main Body Splitter (Optional Local Filter | Left Columns+Props | Center JMP Grid) ──
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.main_splitter, 1)

        self._local_filter_panel = JMPLocalDataFilterPanel(self._model, parent=self)
        self._local_filter_panel.setVisible(False)
        self._local_filter_panel.filterChanged.connect(self.render_graph)
        self.main_splitter.addWidget(self._local_filter_panel)

        # Left Panel (Columns + Stacked Element Property Cards)
        self.left_panel = QWidget()
        self.left_panel.setMinimumWidth(205)
        self.left_panel.setMaximumWidth(270)
        lp_lay = QVBoxLayout(self.left_panel)
        lp_lay.setContentsMargins(8, 6, 6, 8)
        lp_lay.setSpacing(6)

        self.lbl_cols_hdr = QLabel(f"▾ {len(self._model.df.columns)} Columns")
        self.lbl_cols_hdr.setStyleSheet("font-weight: 700; color: #1f2328;")
        self.col_search = QLineEdit()
        self.col_search.setPlaceholderText("Enter column name")
        self.col_search.textChanged.connect(self._filter_columns)
        self.col_list = _DraggableColumnsList()
        self.col_list.setDragEnabled(True)
        self.col_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.col_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.col_list.customContextMenuRequested.connect(self._on_col_context_menu)

        lp_lay.addWidget(self.lbl_cols_hdr)
        lp_lay.addWidget(self.col_search)
        lp_lay.addWidget(self.col_list, 1)

        # Stacked Element Property Cards container
        self._props_container = QWidget()
        self._props_layout = QVBoxLayout(self._props_container)
        self._props_layout.setContentsMargins(0, 0, 0, 0)
        self._props_layout.setSpacing(4)

        self.lbl_props_hdr = QLabel("▾ Points")
        self.lbl_props_hdr.setStyleSheet("font-weight: 700; border: none;")

        self.cb_summary_stat = QComboBox()
        self.cb_summary_stat.addItems(["None", "Mean", "Median", "Min", "Max"])
        self.cb_summary_stat.currentTextChanged.connect(lambda *_: self.render_graph())
        self.cb_err_interval = QComboBox()
        self.cb_err_interval.addItems(["Auto", "None", "Std Dev", "Std Err"])
        self.cb_err_interval.currentTextChanged.connect(lambda *_: self.render_graph())
        self.cb_interval_style = QComboBox()
        self.cb_interval_style.addItems(["Error Bar", "Band"])
        self.cb_jitter = QComboBox()
        self.cb_jitter.addItems(["Auto", "None", "Random Uniform"])
        self.cb_jitter.currentTextChanged.connect(lambda *_: self.render_graph())
        self.sl_jitter = QSlider(Qt.Orientation.Horizontal)
        self.sl_jitter.setRange(0, 100)
        self.sl_jitter.setValue(45)
        self.sl_jitter.valueChanged.connect(lambda *_: self.render_graph())

        self.cb_caption_stat = QComboBox()
        self.cb_caption_stat.addItems(["Mean", "Median", "Min", "Max"])
        self.cb_caption_stat.currentTextChanged.connect(lambda *_: self.render_graph())
        self.cb_caption_xpos = QComboBox()
        self.cb_caption_xpos.addItems(["Center", "Left", "Right"])
        self.cb_caption_xpos.currentTextChanged.connect(lambda *_: self.render_graph())
        self.cb_caption_ypos = QComboBox()
        self.cb_caption_ypos.addItems(["Top", "Bottom"])
        self.cb_caption_ypos.currentTextChanged.connect(lambda *_: self.render_graph())
        self.chk_caption_per_factor = QCheckBox("Per Factor")
        self.chk_caption_per_factor.setChecked(True)
        self.chk_caption_per_factor.toggled.connect(lambda *_: self.render_graph())
        self.cb_caption_fmt = QComboBox()
        self.cb_caption_fmt.addItems(["Fixed Dec", "Best"])
        self.cb_caption_fmt.currentTextChanged.connect(lambda *_: self.render_graph())
        self.sp_caption_dec = QSpinBox()
        self.sp_caption_dec.setRange(0, 6)
        self.sp_caption_dec.setValue(2)
        self.sp_caption_dec.valueChanged.connect(lambda *_: self.render_graph())

        self._rebuild_property_cards()
        lp_lay.addWidget(self._props_container)
        self.main_splitter.addWidget(self.left_panel)

        # ── Center JMP Drop-Zone Grid + Canvas ───────────────────────────
        center_host = QWidget()
        center_host.setStyleSheet("background-color: #f2f2f4;")
        c_grid = QGridLayout(center_host)
        c_grid.setContentsMargins(6, 4, 8, 8)
        c_grid.setSpacing(4)

        self.lbl_graph_title = QLabel("Title")
        self.lbl_graph_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_graph_title.setStyleSheet("font-weight: 700; font-size: 13px; color: #1f2328;")
        self.lbl_graph_title.setToolTip("Double-click to rename chart title")
        self.lbl_graph_title.installEventFilter(self)
        c_grid.addWidget(self.lbl_graph_title, 0, 1)

        self._zone_widgets: dict[str, _DropZoneWidget] = {}

        def _make_zone(zname: str, **kw) -> _DropZoneWidget:
            zw = _DropZoneWidget(zname, **kw)
            zw.variableDropped.connect(self._on_zone_dropped)
            zw.variableRemoved.connect(self._on_zone_removed)
            self._zone_widgets[zname] = zw
            return zw

        # Row 1: Group X | Wrap | Overlay
        c_grid.addWidget(_make_zone("Group X", min_h=24, max_h=26), 1, 1)
        c_grid.addWidget(_make_zone("Wrap", min_w=36, max_w=46, min_h=24, max_h=26), 1, 2)
        c_grid.addWidget(_make_zone("Overlay", min_w=96, max_w=128, min_h=24, max_h=26), 1, 3)

        # Row 2: Y | Canvas | Group Y | Right Stack (Color, Size, Interval, Legend)
        c_grid.addWidget(_make_zone("Y", vertical=True, min_w=28, max_w=34, min_h=260), 2, 0)

        self.figure = Figure(figsize=(8.6, 5.6), dpi=130)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setAcceptDrops(True)
        self.canvas.mpl_connect("button_press_event", self._on_canvas_click)
        self.canvas.mpl_connect("motion_notify_event", self._on_canvas_hover)
        self.canvas.mpl_connect("button_release_event", self._on_canvas_release)
        self.canvas_scroll = QScrollArea()
        self.canvas_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.canvas_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.canvas_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.canvas_scroll.setWidgetResizable(True)
        self.canvas_scroll.setWidget(self.canvas)
        c_grid.addWidget(self.canvas_scroll, 2, 1)

        c_grid.addWidget(_make_zone("Group Y", vertical=True, min_w=26, max_w=32, min_h=260), 2, 2)

        right_rail = QWidget()
        rr_lay = QVBoxLayout(right_rail)
        rr_lay.setContentsMargins(0, 0, 0, 0)
        rr_lay.setSpacing(4)
        rr_lay.addWidget(_make_zone("Color", min_w=96, max_w=128, min_h=34, max_h=40))
        rr_lay.addWidget(_make_zone("Size", min_w=96, max_w=128, min_h=34, max_h=40))
        rr_lay.addWidget(_make_zone("Interval", min_w=96, max_w=128, min_h=34, max_h=40))

        self.legend_panel = QFrame()
        self.legend_panel.setMinimumWidth(96)
        self.legend_panel.setMaximumWidth(128)
        self.legend_panel.setStyleSheet("QFrame { background-color: transparent; border: none; }")
        self.legend_layout = QVBoxLayout(self.legend_panel)
        self.legend_layout.setContentsMargins(2, 6, 2, 4)
        self.legend_layout.setSpacing(3)
        rr_lay.addWidget(self.legend_panel)
        rr_lay.addStretch(1)
        c_grid.addWidget(right_rail, 2, 3)

        # Row 3: Map Shape | X | Freq | Page
        c_grid.addWidget(_make_zone("Map Shape", min_w=34, max_w=46, min_h=30, max_h=34), 3, 0)
        c_grid.addWidget(_make_zone("X", min_h=30, max_h=34), 3, 1)
        c_grid.addWidget(_make_zone("Freq", min_w=36, max_w=46, min_h=30, max_h=34), 3, 2)
        c_grid.addWidget(_make_zone("Page", min_w=96, max_w=128, min_h=30, max_h=34), 3, 3)

        c_grid.setColumnStretch(1, 1)
        c_grid.setRowStretch(2, 1)

        self.main_splitter.addWidget(center_host)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setStretchFactor(2, 1)

    def _display_col(self, col_name: str) -> str:
        fn = getattr(self._model, "display_column_name", None)
        return fn(col_name) if callable(fn) else col_name

    # ── Columns & Drop-Zone Management ───────────────────────────────────
    def _populate_columns(self) -> None:
        self.col_list.clear()
        cols = list(self._model.df.columns)
        self.lbl_cols_hdr.setText(f"▾ {len(cols)} Columns")
        for c in cols:
            ctype = self._model.column_types.get(c, "Character")
            disp = self._display_col(c)
            it = QListWidgetItem(make_column_icon(ctype, size=13), disp)
            it.setData(Qt.ItemDataRole.UserRole, c)
            self.col_list.addItem(it)

    def _filter_columns(self, text: str) -> None:
        q = text.strip().casefold()
        for i in range(self.col_list.count()):
            it = self.col_list.item(i)
            raw_col = str(it.data(Qt.ItemDataRole.UserRole) or "")
            match = (q in it.text().casefold()) or (q in raw_col.casefold())
            it.setHidden(bool(q) and not match)

    def _on_col_context_menu(self, pos: QPoint) -> None:
        it = self.col_list.itemAt(pos)
        if it is None:
            return
        col = it.data(Qt.ItemDataRole.UserRole) or it.text()
        menu = QMenu(self)
        for z in ZONE_NAMES:
            act = menu.addAction(f"Assign to {z}")
            act.triggered.connect(lambda _=False, zn=z, cn=col: self.assign_zone(zn, cn))
        menu.exec(self.col_list.viewport().mapToGlobal(pos))

    def _has_any_zone_var(self) -> bool:
        return any(self._zone_values.values()) or any(self._extra_zones.values())

    def _update_action_buttons(self) -> None:
        has_vars = self._has_any_zone_var()
        self.btn_recall.setVisible(not has_vars)
        self.btn_dialog.setVisible(not has_vars)
        self.btn_undo.setVisible(has_vars)
        self.btn_start_over.setVisible(has_vars)
        self.btn_undo.setEnabled(bool(self._undo_stack))

    def _push_undo_state(self) -> None:
        snap = (dict(self._zone_values), dict(self._extra_zones), list(self._active_elements))
        if not self._undo_stack or self._undo_stack[-1] != snap:
            self._undo_stack.append(snap)

    def _rebuild_property_cards(self) -> None:
        # Detach shared form widgets before clearing cards so they stay alive
        for w in (
            self.lbl_props_hdr,
            self.cb_summary_stat,
            self.cb_err_interval,
            self.cb_interval_style,
            self.cb_jitter,
            self.sl_jitter,
            self.cb_caption_stat,
            self.cb_caption_xpos,
            self.cb_caption_ypos,
            self.chk_caption_per_factor,
            self.cb_caption_fmt,
            self.sp_caption_dec,
        ):
            w.setParent(None)
        while self._props_layout.count():
            item = self._props_layout.takeAt(0)
            if item.widget():
                w = item.widget()
                w.setParent(None)
                w.deleteLater()

        elems = self._active_elements or ["Points"]
        last_title = "Caption Box" if elems[-1] == "Caption Box (Per Factor)" else elems[-1]
        self.lbl_props_hdr.setText(f"▾ {last_title}")
        for idx, ename in enumerate(elems):
            card = QFrame()
            card.setStyleSheet("QFrame { background-color: #f4f4f6; border: 1px solid #d0d2d8; border-radius: 3px; }")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(6, 5, 6, 6)
            cl.setSpacing(4)
            disp_name = "Caption Box" if ename == "Caption Box (Per Factor)" else ename
            hdr = self.lbl_props_hdr if idx == len(elems) - 1 else QLabel(f"▾ {disp_name}")
            hdr.setStyleSheet("font-weight: 700; border: none; color: #1f2328;")
            cl.addWidget(hdr)

            form = QFormLayout()
            form.setSpacing(4)
            if ename == "Points":
                form.addRow("Summary Statistic", self.cb_summary_stat)
                form.addRow("Error Interval", self.cb_err_interval)
                form.addRow("Jitter", self.cb_jitter)
                form.addRow("Jitter Limit", self.sl_jitter)
            elif ename == "Line":
                form.addRow("Summary Statistic", self.cb_summary_stat)
                form.addRow("Error Interval", self.cb_err_interval)
                form.addRow("Interval Style", self.cb_interval_style)
            elif ename == "Box Plot":
                lbl_style = QLabel("Outliers, Quantile Box")
                lbl_style.setStyleSheet("border: none; color: #4b5563; font-size: 11px;")
                form.addRow("Box Style", lbl_style)
            elif ename == "Caption Box (Per Factor)":
                form.addRow("Summary Statistic", self.cb_caption_stat)
                form.addRow("X Position", self.cb_caption_xpos)
                form.addRow("Y Position", self.cb_caption_ypos)
                form.addRow("", self.chk_caption_per_factor)
                form.addRow("Number Format", self.cb_caption_fmt)
                form.addRow("Decimals", self.sp_caption_dec)
            else:
                lbl_info = QLabel("Active")
                lbl_info.setStyleSheet("border: none; color: #4b5563; font-size: 11px;")
                form.addRow("Status", lbl_info)
            cl.addLayout(form)
            self._props_layout.addWidget(card)

    def _on_zone_dropped(self, target_zone: str, col_name: str, src_zone: str) -> None:
        self._push_undo_state()
        if src_zone and src_zone != target_zone:
            self._set_zone_internal(src_zone, None)
        self._set_zone_internal(target_zone, col_name)
        if target_zone == "Y":
            self._seed_specs_into_y_axis()
        self._update_action_buttons()
        self.render_graph()

    def _on_zone_removed(self, zone_name: str) -> None:
        self._push_undo_state()
        self._set_zone_internal(zone_name, None)
        self._update_action_buttons()
        self.render_graph()

    def _set_zone_internal(self, zone_name: str, col_name: str | None) -> None:
        clean = str(col_name).strip() if col_name else None
        if clean and clean not in self._model.df.columns:
            clean = None
        if zone_name in self._zone_values:
            self._zone_values[zone_name] = clean
        elif zone_name in self._extra_zones:
            self._extra_zones[zone_name] = clean
        if zone_name in self._zone_widgets:
            self._zone_widgets[zone_name].set_column(clean, self._display_col(clean) if clean else None)

    def assign_zone(self, zone_name: str, col_name: str | None) -> None:
        self._push_undo_state()
        self._set_zone_internal(zone_name, col_name)
        if zone_name == "Y":
            self._seed_specs_into_y_axis()
        self._update_action_buttons()
        self.render_graph()

    def set_zones(self, mapping: dict[str, str | None] | None = None, /, **kwargs: str | None) -> None:
        self._push_undo_state()
        combined = dict(mapping or {})
        combined.update(kwargs)
        for zn, cn in combined.items():
            self._set_zone_internal(zn, cn)
        self._seed_specs_into_y_axis()
        self._update_action_buttons()
        self.render_graph()

    def get_zones(self) -> dict[str, str | None]:
        return dict(self._zone_values)

    def clear_zones(self) -> None:
        self._push_undo_state()
        for zn in list(self._zone_values) + list(self._extra_zones):
            self._set_zone_internal(zn, None)
        self._update_action_buttons()
        self.render_graph()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        z_vals, e_vals, elems = self._undo_stack.pop()
        for zn, cn in z_vals.items():
            self._set_zone_internal(zn, cn)
        for zn, cn in e_vals.items():
            self._set_zone_internal(zn, cn)
        self._active_elements = [e for e in elems if e in ELEMENT_NAMES] or ["Points"]
        for ename, btn in self._elem_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(ename in self._active_elements)
            btn.blockSignals(False)
        self._rebuild_property_cards()
        self._update_action_buttons()
        self._seed_specs_into_y_axis()
        self.render_graph()

    def start_over(self) -> None:
        if self._has_any_zone_var():
            self._push_undo_state()
        for zn in list(self._zone_values) + list(self._extra_zones):
            self._set_zone_internal(zn, None)
        self._active_elements = ["Points"]
        for ename, btn in self._elem_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(ename == "Points")
            btn.blockSignals(False)
        self._rebuild_property_cards()
        self._update_action_buttons()
        self.render_graph()

    def _on_element_toggled(self, name: str) -> None:
        self._push_undo_state()
        checked = self._elem_buttons[name].isChecked()
        if checked and name not in self._active_elements:
            self._active_elements.append(name)
        elif not checked and name in self._active_elements:
            self._active_elements.remove(name)
        if not self._active_elements:
            self._active_elements = ["Points"]
            self._elem_buttons["Points"].setChecked(True)
        self._rebuild_property_cards()
        self._update_action_buttons()
        self.render_graph()

    def set_active_elements(self, elements: Iterable[str]) -> None:
        self._push_undo_state()
        chosen = [e for e in elements if e in ELEMENT_NAMES]
        self._active_elements = chosen or ["Points"]
        for ename, btn in self._elem_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(ename in self._active_elements)
            btn.blockSignals(False)
        self._rebuild_property_cards()
        self._update_action_buttons()
        self.render_graph()

    def get_active_elements(self) -> list[str]:
        return list(self._active_elements)

    def set_done_mode(self, done: bool) -> None:
        self._done_mode = bool(done)
        self.left_panel.setVisible(not self._done_mode)
        for zn, zw in self._zone_widgets.items():
            if zw.column_name() is None:
                zw.setVisible(not self._done_mode)
        self.btn_done.setChecked(self._done_mode)

    def _recall_defaults(self) -> None:
        num_cols = self._model.numeric_columns()
        char_cols = self._model.character_columns()
        y_col = "Data" if "Data" in num_cols else (num_cols[0] if num_cols else None)
        x_col = "Label" if "Label" in char_cols else (char_cols[0] if char_cols else None)
        ov_col = self._model.sn_column if self._model.sn_column in self._model.df.columns else None
        self.set_zones({"X": x_col, "Y": y_col, "Overlay": ov_col})
        self.set_active_elements(["Line" if ov_col else "Points"])

    def _set_tool_mode(self, mode: str) -> None:
        alias = {"select": "Arrow", "brush": "Brush"}
        norm = alias.get(mode, mode)
        if norm not in _TOOL_MODE_NAMES:
            norm = "Arrow"
        self._tool_mode = norm
        for tname in _TOOL_MODE_NAMES:
            btn = self._toolbar_buttons.get(tname)
            if btn is not None:
                btn.setChecked(tname == norm)
        if self._rect_selector is not None:
            self._rect_selector.set_active(norm in ("Brush", "Selection", "Magnifier"))

        cursor = make_tool_cursor(norm)
        self.canvas.setCursor(cursor)
        app = QApplication.instance()
        if norm == "Help":
            self.setCursor(cursor)
            if app is not None and not self._help_filter_installed:
                app.installEventFilter(self)
                self._help_filter_installed = True
        else:
            self.unsetCursor()
            if app is not None and self._help_filter_installed:
                app.removeEventFilter(self)
                self._help_filter_installed = False

    def _contextual_help_for(self, widget: QWidget | None) -> str:
        w = widget
        while w is not None:
            if w is self.canvas:
                return (
                    "Graph Builder Canvas: Drag variables into X, Y, Group X, Group Y, Overlay, or Color drop zones. "
                    "Drag axis ends to zoom, drag axis middle to pan, or double-click an axis for Axis Settings."
                )
            if isinstance(w, _DropZoneWidget):
                return f"Drop Zone ({w.zone_name}): Drag a column here to assign it, or drag out / right-click to remove."
            if w is self.col_list or w is self.col_search:
                return "Columns List: Drag columns into Graph Builder drop zones, or right-click to assign directly."
            if w is self.legend_panel:
                return "Legend: Click an entry (e.g. Fail, Pass) to select/highlight matching rows. Ctrl/Cmd+click to multi-select."
            if w is self._props_container:
                return "Element Properties: Adjust summary statistics, error intervals, jitter, or caption box formatting."
            if w is self.btn_reset_view:
                return "Reset View: Restore initial axis limits, zoom, pan, and clear row selection."
            if w is self:
                break
            w = w.parentWidget()
        return "Graph Builder: Select a tool from the top-right toolbar or drag columns into drop zones to build plots."

    def set_custom_title(self, text: str | None) -> None:
        val = (text or "").strip()
        self._custom_title = val if val else None
        self.render_graph()

    def set_custom_xlabel(self, text: str | None) -> None:
        val = (text or "").strip()
        self._custom_xlabel = val if val else None
        self.render_graph()

    def set_custom_ylabel(self, text: str | None) -> None:
        val = (text or "").strip()
        self._custom_ylabel = val if val else None
        self.render_graph()

    def _prompt_rename_title(self) -> None:
        cur = self._custom_title if self._custom_title is not None else self.lbl_graph_title.text()
        text, ok = QInputDialog.getText(self, "Rename Chart Title", "Chart Title:", text=cur)
        if ok:
            self.set_custom_title(text)

    def _prompt_rename_xlabel(self) -> None:
        cur = self._custom_xlabel if self._custom_xlabel is not None else (self._zone_values.get("X") or "")
        text, ok = QInputDialog.getText(self, "Rename X Axis", "X Axis Label:", text=cur)
        if ok:
            self.set_custom_xlabel(text)

    def _prompt_rename_ylabel(self) -> None:
        cur = self._custom_ylabel if self._custom_ylabel is not None else (self._zone_values.get("Y") or "")
        text, ok = QInputDialog.getText(self, "Rename Y Axis", "Y Axis Label:", text=cur)
        if ok:
            self.set_custom_ylabel(text)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.lbl_graph_title and event.type() == QEvent.Type.MouseButtonDblClick:
            self._prompt_rename_title()
            return True
        if (
            self._tool_mode == "Help"
            and event.type() == QEvent.Type.MouseButtonPress
            and isinstance(watched, QWidget)
            and (watched is self or self.isAncestorOf(watched))
        ):
            # Allow clicking toolbar mode buttons to switch out of Help mode
            for btn in self._toolbar_buttons.values():
                if watched is btn or btn.isAncestorOf(watched):
                    return False
            if watched is self.btn_reset_view:
                return False
            if watched is self.canvas:
                return False
            help_text = self._contextual_help_for(watched)
            QToolTip.showText(QCursor.pos(), help_text, watched)
            self.statusBar().showMessage(help_text, 6000)
            return True
        return super().eventFilter(watched, event)

    def reset_view(self) -> None:
        self._y_axis_settings.minimum = None
        self._y_axis_settings.maximum = None
        self._y_axis_settings.increment = None
        self._y_axis_settings.reverse_order = False
        self._y_axis_settings.scale_type = "Linear"
        self._x_axis_settings.minimum = None
        self._x_axis_settings.maximum = None
        self._x_axis_settings.increment = None
        self._x_axis_settings.reverse_order = False
        self._x_axis_settings.scale_type = "Linear"
        self._specs_seeded = False
        self._custom_title: str | None = None
        self._custom_xlabel: str | None = None
        self._custom_ylabel: str | None = None
        self._seed_specs_into_y_axis()
        self._syncing_selection = True
        self._model.set_selected_rows(set())
        self._syncing_selection = False
        self.render_graph()

    def _on_show_data_table(self) -> None:
        win = getattr(self, "_source_table_window", None)
        if win is not None:
            win.show()
            win.raise_()
            win.activateWindow()
            return
        from jmp_data_table import JMPDataTableWindow
        win = JMPDataTableWindow(self._model, lang=self._lang, parent=None)
        self._source_table_window = win
        win.show()
        win.raise_()
        win.activateWindow()

    def _on_toggle_local_filter(self, checked: bool) -> None:
        if self._local_filter_panel is not None:
            self._local_filter_panel.setVisible(bool(checked))
        self.render_graph()

    # ── Spec Limits & Y Axis Settings Dialog ─────────────────────────────
    def _seed_specs_into_y_axis(self) -> None:
        if self._specs_seeded and self._y_axis_settings.ref_lines:
            return
        y_col = self._zone_values.get("Y")
        if not y_col:
            return
        refs: list[ReferenceLineSpec] = []
        if y_col in self._model.specs_by_col:
            sp = self._model.specs_by_col[y_col]
            if sp.get("USL") is not None:
                refs.append(ReferenceLineSpec(value=float(sp["USL"]), label=f"USL ({sp['USL']:g})", line_color="#c84b59", line_style="dashed"))
            if sp.get("Target") is not None:
                refs.append(ReferenceLineSpec(value=float(sp["Target"]), label=f"Nominal ({sp['Target']:g})", line_color="#2f8f5b", line_style="dashdot"))
            if sp.get("LSL") is not None:
                refs.append(ReferenceLineSpec(value=float(sp["LSL"]), label=f"LSL ({sp['LSL']:g})", line_color="#c84b59", line_style="dashed"))
        elif len(self._model.specs_by_col) == 1:
            sp = next(iter(self._model.specs_by_col.values()))
            if sp.get("USL") is not None:
                refs.append(ReferenceLineSpec(value=float(sp["USL"]), label=f"USL ({sp['USL']:g})", line_color="#c84b59", line_style="dashed"))
            if sp.get("LSL") is not None:
                refs.append(ReferenceLineSpec(value=float(sp["LSL"]), label=f"LSL ({sp['LSL']:g})", line_color="#c84b59", line_style="dashed"))
        if refs:
            self._y_axis_settings.ref_lines = refs
            self._specs_seeded = True

    def open_y_axis_settings(self) -> None:
        y_col = self._zone_values.get("Y")
        dmin, dmax = -0.35, 0.10
        if y_col and y_col in self._model.df.columns:
            vals = pd.to_numeric(self._model.df[y_col], errors="coerce").dropna()
            if not vals.empty:
                dmin, dmax = float(vals.min()), float(vals.max())
        dlg = JMPAxisSettingsDialog(
            self._y_axis_settings,
            axis_title=f"{y_col or 'Y'} Axis Settings",
            default_min=dmin,
            default_max=dmax,
            parent=self,
        )
        if dlg.exec():
            self._y_axis_settings = dlg.get_settings()
            self._specs_seeded = True
            self.render_graph()

    def _current_x_categories(self, df: pd.DataFrame | None = None) -> list[str]:
        x_col = self._zone_values.get("X")
        if not x_col or self._model.column_types.get(x_col) == "Numeric":
            return []
        src_df = df if df is not None else self._model.active_dataframe()
        if df is None and self._local_filter_panel is not None:
            src_df = src_df.loc[self._local_filter_panel.compute_mask(src_df)]
        if x_col not in src_df.columns:
            return []
        cats = list(dict.fromkeys(src_df[x_col].astype(str).tolist()))
        if self._x_axis_settings.value_order:
            ordered = [v for v in self._x_axis_settings.value_order if v in cats]
            seen = set(ordered)
            cats = ordered + [v for v in cats if v not in seen]
        return cats

    def open_x_axis_settings(self) -> None:
        x_col = self._zone_values.get("X")
        dmin, dmax = 0.0, 10.0
        if x_col and x_col in self._model.df.columns and self._model.column_types.get(x_col) == "Numeric":
            vals = pd.to_numeric(self._model.df[x_col], errors="coerce").dropna()
            if not vals.empty:
                dmin, dmax = float(vals.min()), float(vals.max())
        x_cats = self._current_x_categories()
        dlg = JMPXAxisSettingsDialog(
            self._x_axis_settings,
            categories=x_cats or None,
            axis_title=f"{x_col or 'X'} Axis Settings",
            default_min=dmin,
            default_max=dmax,
            parent=self,
        )
        if dlg.exec():
            self._x_axis_settings = dlg.get_settings()
            self.render_graph()

    # ── Model Callbacks ──────────────────────────────────────────────────
    def _on_model_selection_changed(self, _rows: set[int]) -> None:
        if self._syncing_selection:
            return
        self.render_graph()

    def _on_specs_changed(self) -> None:
        self._specs_seeded = False
        self._custom_title: str | None = None
        self._custom_xlabel: str | None = None
        self._custom_ylabel: str | None = None
        self._seed_specs_into_y_axis()
        self.render_graph()

    def _on_data_changed(self) -> None:
        self._populate_columns()
        for zname, zw in self._zone_widgets.items():
            col = zw.column_name()
            if col:
                zw.set_column(col, self._display_col(col))
        self.render_graph()

    # ── Right Legend Panel ───────────────────────────────────────────────
    @staticmethod
    def _make_legend_icon(hex_col: str, kind: str) -> QIcon:
        pm = QPixmap(14, 14)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(hex_col), 2.2)
        p.setPen(pen)
        if kind == "box":
            p.drawRect(2, 2, 10, 10)
        else:
            p.drawLine(1, 7, 13, 7)
        p.end()
        return QIcon(pm)

    def _on_legend_item_clicked(self, label: str, color_source: str | None) -> None:
        if not color_source:
            return
        active_df = self._model.active_dataframe()
        if self._local_filter_panel is not None:
            active_df = active_df.loc[self._local_filter_panel.compute_mask(active_df)]
        if color_source not in active_df.columns:
            return
        matching = set(active_df.index[active_df[color_source].astype(str) == str(label)].tolist())
        if not matching:
            return
        mods = QApplication.keyboardModifiers()
        multi = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        cur = set(self._model.selected_rows)
        if multi:
            new_sel = (cur - matching) if matching.issubset(cur) else (cur | matching)
        else:
            new_sel = set() if cur == matching else matching
        self._syncing_selection = True
        self._model.set_selected_rows(new_sel)
        self._syncing_selection = False
        self.render_graph()

    def _on_legend_color_clicked(self, label: str, current_hex: str) -> None:
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return
        chosen = QColorDialog.getColor(QColor(str(current_hex)), self, f"Choose Color for {label}")
        if chosen.isValid():
            self._custom_color_overrides[label] = chosen.name()
            self.render_graph()

    def _update_legend_panel(
        self,
        title: str,
        entries: list[tuple[Any, ...]],
        *,
        color_source: str | None = None,
        active_df: pd.DataFrame | None = None,
    ) -> None:
        while self.legend_layout.count():
            item = self.legend_layout.takeAt(0)
            if item.widget():
                w = item.widget()
                w.setParent(None)
                w.deleteLater()
        if not entries:
            return
        if title:
            lbl_t = QLabel(self._display_col(title))
            lbl_t.setWordWrap(True)
            lbl_t.setStyleSheet("font-weight: 700; font-size: 11px; color: #1f2328;")
            self.legend_layout.addWidget(lbl_t)
        sel_rows = self._model.selected_rows
        for entry in entries[:14]:
            label = str(entry[0])
            hex_col = self._custom_color_overrides.get(label, str(entry[1]))

            row_w = QWidget()
            row_lay = QHBoxLayout(row_w)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(4)

            btn_swatch = QPushButton()
            btn_swatch.setFixedSize(22, 14)
            btn_swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_swatch.setToolTip("Click to change line color")
            btn_swatch.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; border: 1px solid #64748b; border-radius: 2px; }}"
                f"QPushButton:hover {{ border: 1.5px solid #1e293b; }}"
            )
            btn_swatch.clicked.connect(
                lambda _=False, lbl=label, hc=hex_col: self._on_legend_color_clicked(lbl, hc)
            )
            row_lay.addWidget(btn_swatch)

            btn = QPushButton(label)
            btn.setCheckable(True)
            is_active = False
            if color_source and active_df is not None and color_source in active_df.columns and sel_rows:
                matching = set(active_df.index[active_df[color_source].astype(str) == label].tolist())
                is_active = bool(matching) and matching.issubset(sel_rows)
            btn.setChecked(is_active)
            btn.setCursor(Qt.CursorShape.PointingHandCursor if color_source else Qt.CursorShape.ArrowCursor)
            btn.setStyleSheet(
                "QPushButton { text-align: left; border: 1px solid transparent; border-radius: 3px; "
                "padding: 2px 4px; font-size: 11px; color: #1f2328; background: transparent; }"
                "QPushButton:hover { background-color: #e5e7eb; }"
                "QPushButton:checked { background-color: #dbeafe; border: 1px solid #2563eb; font-weight: 700; color: #1e3a8a; }"
            )
            if color_source:
                btn.clicked.connect(lambda _=False, lbl=label, cs=color_source: self._on_legend_item_clicked(lbl, cs))
            row_lay.addWidget(btn, 1)
            self.legend_layout.addWidget(row_w)

    # ── Axis Settings & Reference Line Application ───────────────────────
    def _apply_jmp_axis_settings(self, ax, settings: AxisSettings, is_y: bool = True) -> None:
        if settings.scale_type == "Log":
            if is_y:
                ax.set_yscale("log")
            else:
                ax.set_xscale("log")

        if settings.minimum is not None or settings.maximum is not None:
            lo, hi = ax.get_ylim() if is_y else ax.get_xlim()
            nlo = settings.minimum if settings.minimum is not None else lo
            nhi = settings.maximum if settings.maximum is not None else hi
            if settings.reverse_order:
                nlo, nhi = nhi, nlo
            if is_y:
                ax.set_ylim(nlo, nhi)
            else:
                ax.set_xlim(nlo, nhi)
        elif settings.reverse_order:
            lo, hi = ax.get_ylim() if is_y else ax.get_xlim()
            if is_y:
                ax.set_ylim(hi, lo)
            else:
                ax.set_xlim(hi, lo)

        axis_obj = ax.yaxis if is_y else ax.xaxis
        if settings.increment is not None and settings.increment > 0:
            axis_obj.set_major_locator(MultipleLocator(settings.increment))
        if settings.minor_ticks > 0 and settings.minor_ticks_show:
            axis_obj.set_minor_locator(AutoMinorLocator(settings.minor_ticks + 1))

        direction = "in" if settings.ticks_inside else "out"
        tick_size = 7.8
        ax.tick_params(axis="y" if is_y else "x", which="major", direction=direction, length=4 if settings.major_ticks else 0, labelsize=tick_size)
        ax.tick_params(axis="y" if is_y else "x", which="minor", direction=direction, length=2.5 if settings.minor_ticks_show else 0)

        if settings.major_grid:
            ax.grid(True, which="major", axis="y" if is_y else "x", color=settings.major_grid_color, linewidth=0.6, alpha=0.8)
        if settings.minor_grid:
            ax.grid(True, which="minor", axis="y" if is_y else "x", color=settings.minor_grid_color, linewidth=0.4, alpha=0.7)

        # Reference lines & shaded spec ranges
        if is_y:
            x_lo, x_hi = ax.get_xlim()
            for rl in settings.ref_lines:
                alpha = max(0.1, min(1.0, rl.opacity / 100.0))
                if rl.is_range and rl.max_value is not None:
                    ax.axhspan(min(rl.value, rl.max_value), max(rl.value, rl.max_value), color=rl.line_color, alpha=min(0.22, alpha * 0.22), zorder=1)
                else:
                    ls_map = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-."}
                    ax.axhline(rl.value, color=rl.line_color, linestyle=ls_map.get(rl.line_style, "--"), linewidth=rl.line_width, alpha=alpha, zorder=2)
                    if rl.label:
                        ha = "right" if rl.label_position == "Inside" else "left"
                        x_pos = x_hi if rl.label_axis_side == "Opposite" else x_lo
                        ax.text(x_pos, rl.value, f" {rl.label} ", color=rl.label_color, fontsize=7.8, va="bottom", ha=ha, zorder=8)

    @staticmethod
    def _compute_label_layout(n_items: int, panel_w_in: float, max_chars: int) -> tuple[float, float]:
        slot_pt = (panel_w_in * 72.0) / max(1, n_items)
        mc = max(1, max_chars)
        # 0 deg horizontal if label fits comfortably in slot_pt * 0.90
        horiz_w_min = mc * 5.8 * 0.58 + 2.0
        if horiz_w_min <= slot_pt * 0.90:
            font_pt = min(8.5, max(5.8, (slot_pt * 0.90 - 2.0) / (mc * 0.58)))
            return 0.0, font_pt

        # Progressively test angles 30, 45, 60, 75, 90 for smallest non-overlapping angle
        cand_fs = min(8.2, max(4.8, slot_pt * 0.85))
        for deg in (30.0, 45.0, 60.0, 75.0, 90.0):
            rad = math.radians(deg)
            proj_w = (mc * cand_fs * 0.56) * math.cos(rad) + cand_fs * math.sin(rad)
            if proj_w <= slot_pt * 0.88:
                font_pt = min(8.2, max(4.8, cand_fs))
                return deg, font_pt

        return 90.0, min(8.2, max(4.8, slot_pt * 0.85))

    def _draw_caption_box(
        self,
        ax,
        x_categories: list[str],
        sub: pd.DataFrame,
        x_col: str | None,
        y_col: str | None,
        n_cols_grid: int,
    ) -> None:
        if not y_col or y_col not in sub.columns:
            return
        stat_name = self.cb_caption_stat.currentText()
        xpos_mode = self.cb_caption_xpos.currentText()
        ypos_mode = self.cb_caption_ypos.currentText()
        per_factor = self.chk_caption_per_factor.isChecked()
        fmt_mode = self.cb_caption_fmt.currentText()
        dec = self.sp_caption_dec.value()

        def _calc_stat(series: pd.Series) -> float:
            vals = pd.to_numeric(series, errors="coerce").dropna()
            if vals.empty:
                return float("nan")
            if stat_name == "Median":
                return float(vals.median())
            if stat_name == "Min":
                return float(vals.min())
            if stat_name == "Max":
                return float(vals.max())
            return float(vals.mean())

        def _fmt_val(v: float) -> str:
            if fmt_mode == "Fixed Dec":
                return f"{v:.{dec}f}"
            return f"{v:.{max(1, dec + 1)}g}"

        if per_factor and x_categories and x_col and x_col in sub.columns:
            stat_vals = np.array([_calc_stat(sub.loc[sub[x_col].astype(str) == c, y_col]) for c in x_categories], dtype=float)
            n_pts = len(x_categories)
            fig_w = float(self.figure.get_figwidth())
            panel_w_in = (fig_w * 0.86) / max(1, n_cols_grid)
            max_val_chars = max([len(_fmt_val(v)) for v in stat_vals if np.isfinite(v)] or [dec + 3])
            angle, fs = self._compute_label_layout(n_pts, panel_w_in, max_chars=max_val_chars)

            locked_y = self._y_axis_settings.minimum is not None or self._y_axis_settings.maximum is not None
            if not locked_y and not any(getattr(a, "_caption_ylim_padded", False) for a in ax.get_shared_y_axes().get_siblings(ax)):
                y_lo, y_hi = ax.get_ylim()
                y_span = max(1e-9, y_hi - y_lo)
                lbl_h_pt = max_val_chars * fs * 0.62 * math.sin(math.radians(angle)) + fs * 1.4
                headroom = max(0.15, min(0.46, lbl_h_pt / 135.0 + 0.09))
                if ypos_mode == "Bottom":
                    ax.set_ylim(y_lo - y_span * headroom, y_hi)
                else:
                    ax.set_ylim(y_lo, y_hi + y_span * headroom)
                ax._caption_ylim_padded = True

            # Place stat title ("Mean") in top-right sub-band and Mean values cleanly below it without collision
            if ypos_mode == "Top":
                y_title = 0.988
                y_ax = 0.922
                va = "top"
            else:
                y_title = 0.012
                y_ax = 0.078
                va = "bottom"

            if angle >= 85.0:
                ha = "center"
            elif angle > 0.0:
                ha = "right" if ypos_mode == "Top" else "left"
            else:
                ha = {"Left": "left", "Right": "right"}.get(xpos_mode, "center")
            x_trans = ax.get_xaxis_transform()
            for i in range(n_pts):
                val = stat_vals[i]
                if np.isfinite(val):
                    ax.text(
                        float(i),
                        y_ax,
                        _fmt_val(val),
                        transform=x_trans,
                        ha=ha,
                        va=va,
                        rotation=angle,
                        rotation_mode="anchor" if angle > 0.0 else None,
                        fontsize=fs,
                        fontweight="bold",
                        color="#1e3a8a",
                        zorder=9,
                        clip_on=True,
                    )
            ax.text(
                0.992,
                y_title,
                stat_name,
                transform=ax.transAxes,
                ha="right",
                va=va,
                fontsize=max(5.5, min(7.5, fs + 0.4)),
                fontweight="bold",
                color="#1e3a8a",
                zorder=10,
                clip_on=True,
            )
        else:
            overall = _calc_stat(sub[y_col])
            if np.isfinite(overall):
                x_ax = {"Left": 0.02, "Right": 0.98}.get(xpos_mode, 0.5)
                y_ax = 0.96 if ypos_mode == "Top" else 0.04
                ha = {"Left": "left", "Right": "right"}.get(xpos_mode, "center")
                va = "top" if ypos_mode == "Top" else "bottom"
                ax.text(
                    x_ax,
                    y_ax,
                    f"{stat_name}: {_fmt_val(overall)}",
                    transform=ax.transAxes,
                    ha=ha,
                    va=va,
                    fontsize=8.2,
                    fontweight="bold",
                    color="#1e3a8a",
                    bbox=dict(boxstyle="round,pad=0.25", fc="#ffffff", ec="#cbd5e1", lw=0.8),
                    zorder=12,
                )

    def _draw_spec_limits_and_labels(
        self,
        ax,
        x_categories: list[str],
        y_col: str | None,
        n_rows_grid: int = 1,
        n_cols_grid: int = 1,
    ) -> None:
        specs = self._model.specs_by_col
        if not specs:
            return
        if n_rows_grid >= 2 and n_cols_grid >= 2:
            spec_fs = 5.0
        elif n_rows_grid >= 2 or n_cols_grid >= 2:
            spec_fs = 5.8
        else:
            spec_fs = 6.8
        x_lo, x_hi = ax.get_xlim()
        # Multi-spec stacked (Label / Data)
        if x_categories and any(c in specs for c in x_categories):
            xs = np.arange(len(x_categories))
            usl_pts = np.array([specs.get(c, {}).get("USL", np.nan) for c in x_categories], dtype=float)
            lsl_pts = np.array([specs.get(c, {}).get("LSL", np.nan) for c in x_categories], dtype=float)
            tgt_pts = np.array([specs.get(c, {}).get("Target", np.nan) for c in x_categories], dtype=float)

            both_fin = np.isfinite(usl_pts) & np.isfinite(lsl_pts)
            if both_fin.any():
                ax.fill_between(xs, lsl_pts, usl_pts, where=both_fin, step="mid", facecolor="#d8fcfc", alpha=0.75, zorder=0)

            def _contiguous_runs(arr: np.ndarray) -> list[tuple[int, int, float]]:
                runs: list[tuple[int, int, float]] = []
                n = len(arr)
                i = 0
                while i < n:
                    if not np.isfinite(arr[i]):
                        i += 1
                        continue
                    v = float(arr[i])
                    j = i
                    while j + 1 < n and np.isfinite(arr[j + 1]) and abs(float(arr[j + 1]) - v) <= 1e-9:
                        j += 1
                    runs.append((i, j, v))
                    i = j + 1
                return runs

            # Detect contiguous (USL, Target, LSL) segments along X and label every distinct segment cleanly
            spec_tuples = [
                (
                    round(float(usl_pts[k]), 9) if np.isfinite(usl_pts[k]) else None,
                    round(float(tgt_pts[k]), 9) if np.isfinite(tgt_pts[k]) else None,
                    round(float(lsl_pts[k]), 9) if np.isfinite(lsl_pts[k]) else None,
                )
                for k in range(len(x_categories))
            ]
            # Draw step curves for USL, Nominal, LSL
            for pts, col, ls in (
                (usl_pts, "#c84b59", "--"),
                (tgt_pts, "#2f8f5b", "-."),
                (lsl_pts, "#c84b59", "--"),
            ):
                if np.isfinite(pts).any():
                    ax.step(xs, pts, where="mid", color=col, linestyle=ls, linewidth=1.1, zorder=6)

            # Label every contiguous USL segment just above the line, LSL just below, Nominal at left margin
            n_cats = len(x_categories)
            for seg_start, seg_end, val in _contiguous_runs(usl_pts):
                if seg_start == 0:
                    x_pos = float(seg_start) + 0.15
                    ha = "left"
                elif seg_end == n_cats - 1:
                    x_pos = float(seg_end) - 0.15
                    ha = "right"
                else:
                    x_pos = 0.5 * (seg_start + seg_end)
                    ha = "center"
                ax.annotate(
                    f"USL ({val:g})",
                    xy=(x_pos, val),
                    xytext=(0, 2),
                    textcoords="offset points",
                    color="#c84b59",
                    fontsize=spec_fs,
                    fontweight="bold",
                    va="bottom",
                    ha=ha,
                    clip_on=True,
                    zorder=8,
                )

            for seg_start, seg_end, val in _contiguous_runs(lsl_pts):
                if seg_start == 0:
                    x_pos = float(seg_start) + 0.15
                    ha = "left"
                elif seg_end == n_cats - 1:
                    x_pos = float(seg_end) - 0.15
                    ha = "right"
                else:
                    x_pos = 0.5 * (seg_start + seg_end)
                    ha = "center"
                ax.annotate(
                    f"LSL ({val:g})",
                    xy=(x_pos, val),
                    xytext=(0, -2),
                    textcoords="offset points",
                    color="#c84b59",
                    fontsize=spec_fs,
                    fontweight="bold",
                    va="top",
                    ha=ha,
                    clip_on=True,
                    zorder=8,
                )

            for seg_start, seg_end, val in _contiguous_runs(tgt_pts):
                if seg_start == 0:
                    x_pos = float(seg_start) + 0.15
                    ha = "left"
                    xyoff = (2, 2)
                elif seg_end == n_cats - 1:
                    x_pos = float(seg_end) - 0.15
                    ha = "right"
                    xyoff = (-2, 2)
                else:
                    x_pos = 0.5 * (seg_start + seg_end)
                    ha = "center"
                    xyoff = (0, 2)
                ax.annotate(
                    f"Nominal ({val:g})",
                    xy=(x_pos, val),
                    xytext=xyoff,
                    textcoords="offset points",
                    color="#2f8f5b",
                    fontsize=spec_fs,
                    fontweight="bold",
                    va="bottom",
                    ha=ha,
                    clip_on=True,
                    zorder=8,
                )
            _ = spec_tuples  # contiguous (USL, Target, LSL) segments accounted for above
            return

        # Single-spec
        sp = specs.get(y_col) if (y_col and y_col in specs) else (next(iter(specs.values())) if len(specs) == 1 else None)
        if not sp:
            return
        y_usl = float(sp["USL"]) if sp.get("USL") is not None else None
        y_lsl = float(sp["LSL"]) if sp.get("LSL") is not None else None
        y_tgt = float(sp["Target"]) if sp.get("Target") is not None else None
        if y_usl is not None and y_lsl is not None:
            ax.axhspan(min(y_lsl, y_usl), max(y_lsl, y_usl), facecolor="#d8fcfc", alpha=0.75, zorder=0)

        existing_vals = [rl.value for rl in self._y_axis_settings.ref_lines]
        for val, prefix, col, ls in (
            (y_usl, "USL", "#c84b59", "--"),
            (y_tgt, "Nominal", "#2f8f5b", "-."),
            (y_lsl, "LSL", "#c84b59", "--"),
        ):
            if val is None:
                continue
            if any(abs(ev - val) < 1e-9 for ev in existing_vals):
                continue
            ax.axhline(val, color=col, linestyle=ls, linewidth=1.1, zorder=6)
            ax.text(x_lo, val, f" {prefix} ({val:g}) ", color=col, fontsize=spec_fs, va="bottom", ha="left", zorder=8)

    # ── Core JMP Rendering Engine ────────────────────────────────────────
    def render_graph(self) -> None:
        configure_matplotlib_fonts(self._lang)
        jmp_fonts = ["Helvetica Neue", "Arial", "DejaVu Sans"]
        cur_fonts = list(plt.rcParams.get("font.sans-serif", []))
        plt.rcParams["font.family"] = "sans-serif"
        plt.rcParams["font.sans-serif"] = jmp_fonts + [f for f in cur_fonts if f not in jmp_fonts]

        self.figure.clear()
        self.figure.patch.set_facecolor("#f2f2f4")
        self._artist_rows.clear()
        self._rect_selector = None
        self._hover_annot = None
        self._crosshair_v = None
        self._crosshair_h = None
        self._ruler_pts.clear()
        self._ruler_line = None
        self._ruler_annot = None

        x_col = self._zone_values.get("X")
        y_col = self._zone_values.get("Y")
        gx_col = self._zone_values.get("Group X")
        gy_col = self._zone_values.get("Group Y")
        ov_col = self._zone_values.get("Overlay")
        col_col = self._zone_values.get("Color")

        if not y_col and not x_col:
            self.canvas_scroll.setWidgetResizable(True)
            self.canvas.setMinimumSize(0, 0)
            self.canvas.setMaximumSize(16777215, 16777215)
            ax = self.figure.add_subplot(111)
            ax.set_facecolor("#ffffff")
            ax.text(0.5, 0.5, "Drag variables into drop zones", ha="center", va="center", fontsize=17, fontweight="bold", color="#b0b4bc", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_color("#c0c4cc")
                sp.set_linewidth(0.75)
            self.lbl_graph_title.setText(self._custom_title if self._custom_title else "Title")
            self._update_legend_panel("", [])
            self.figure.subplots_adjust(left=0.05, right=0.99, top=0.985, bottom=0.06)
            self.canvas.draw_idle()
            return

        active_df = self._model.active_dataframe()
        if self._local_filter_panel is not None:
            lmask = self._local_filter_panel.compute_mask(active_df)
            active_df = active_df.loc[lmask]
        if active_df.empty:
            self.canvas_scroll.setWidgetResizable(True)
            self.canvas.setMinimumSize(0, 0)
            self.canvas.setMaximumSize(16777215, 16777215)
            ax = self.figure.add_subplot(111)
            ax.set_facecolor("#ffffff")
            ax.text(0.5, 0.5, "No matching rows", ha="center", va="center", fontsize=13, color="#6b7280", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
            self.canvas.draw_idle()
            return

        title_parts = [p for p in (y_col, x_col) if p]
        auto_title = " vs. ".join(title_parts) if len(title_parts) == 2 else title_parts[0]
        self.lbl_graph_title.setText(self._custom_title if self._custom_title else auto_title)

        gx_vals = list(dict.fromkeys(active_df[gx_col].astype(str).tolist()))[:4] if gx_col and gx_col in active_df.columns else [None]
        gy_vals = list(dict.fromkeys(active_df[gy_col].astype(str).tolist()))[:4] if gy_col and gy_col in active_df.columns else [None]
        n_rows_g = len(gy_vals)
        n_cols_g = len(gx_vals)
        x_categories = self._current_x_categories(active_df)
        n_cats_total = len(x_categories) if x_categories else 1

        # Expand figure & scroll canvas for dense multi-facet grids so every category has >= 8.5pt slot width
        dpi_val = float(self.figure.get_dpi() or 130.0)
        if x_categories and (n_cols_g * n_cats_total > 50):
            fig_w = max(10.0, n_cols_g * max(4.8, n_cats_total * 0.12))
            fig_h = max(6.2, n_rows_g * 3.6)
            self.figure.set_size_inches(fig_w, fig_h, forward=True)
            self.canvas_scroll.setWidgetResizable(False)
            self.canvas.setFixedSize(int(round(fig_w * dpi_val)), int(round(fig_h * dpi_val)))
        else:
            self.canvas_scroll.setWidgetResizable(True)
            self.canvas.setMinimumSize(0, 0)
            self.canvas.setMaximumSize(16777215, 16777215)
            if n_rows_g > 1 or n_cols_g > 1:
                self.figure.set_size_inches(max(8.6, n_cols_g * 4.6), max(5.6, n_rows_g * 3.2), forward=True)
            else:
                self.figure.set_size_inches(8.6, 5.6, forward=True)

        axes = self.figure.subplots(n_rows_g, n_cols_g, squeeze=False, sharex=True, sharey=True)

        sel_rows = self._model.selected_rows
        has_sel = bool(sel_rows)

        # Build color map from Color zone (or Overlay if Color is unset)
        color_source = col_col if (col_col and col_col in active_df.columns) else (ov_col if (ov_col and ov_col in active_df.columns) else None)
        legend_entries: list[tuple[Any, ...]] = []
        color_map: dict[str, str] = {}
        has_pass_fail = False
        if color_source:
            raw_vals = active_df[color_source].astype(str)
            counts = raw_vals.value_counts()
            uniq_vals = list(counts.index)
            norm_set = {v.strip().casefold() for v in uniq_vals}
            has_pass_fail = bool(norm_set & {"pass", "ok"}) and bool(norm_set & {"fail", "ng", "oos"})
            for idx, v in enumerate(uniq_vals):
                cf = v.strip().casefold()
                if has_pass_fail and cf in {"fail", "ng", "oos"}:
                    color_map[v] = "#d62728"
                elif has_pass_fail and cf in {"pass", "ok"}:
                    color_map[v] = "#b5b9f5"
                elif col_col is None and ov_col is not None:
                    # Overlay without Color -> crisp JMP blue
                    color_map[v] = "#4a6fd4"
                else:
                    color_map[v] = _JMP_PALETTE[idx % len(_JMP_PALETTE)]
                if v in self._custom_color_overrides:
                    color_map[v] = self._custom_color_overrides[v]
            if col_col and col_col in active_df.columns:
                legend_entries = [(v, color_map[v], "line") for v in sorted(uniq_vals)]
            elif ov_col and len(uniq_vals) <= 12:
                legend_entries = [(v, color_map[v], "line") for v in sorted(uniq_vals)]

        if not legend_entries and "Line" in self._active_elements and "Box Plot" in self._active_elements:
            mean_col = self._custom_color_overrides.get("Mean", "#365187")
            data_col = self._custom_color_overrides.get("Data", "#222222")
            legend_entries = [("Mean", mean_col, "line"), ("Data", data_col, "box")]
            self._update_legend_panel("", legend_entries, color_source=None, active_df=active_df)
        else:
            self._update_legend_panel(color_source or "", legend_entries, color_source=color_source, active_df=active_df)

        # Determine X label rotation
        orient = self._x_axis_settings.label_orientation
        rotate_x_vertical = bool(x_categories) and (
            orient == "Vertical" or (orient == "Automatic" and (len(x_categories) > 18 or n_cols_g > 1))
        )
        rotate_x_slanted = bool(x_categories) and (orient == "Slanted")

        # Single-Y spec limits for light cyan #d8fcfc tolerance band
        y_usl: float | None = None
        y_lsl: float | None = None
        if y_col and y_col in self._model.specs_by_col:
            sp = self._model.specs_by_col[y_col]
            y_usl = float(sp["USL"]) if sp.get("USL") is not None else None
            y_lsl = float(sp["LSL"]) if sp.get("LSL") is not None else None
        elif len(self._model.specs_by_col) == 1:
            sp = next(iter(self._model.specs_by_col.values()))
            y_usl = float(sp["USL"]) if sp.get("USL") is not None else None
            y_lsl = float(sp["LSL"]) if sp.get("LSL") is not None else None

        for r_i, gy_v in enumerate(gy_vals):
            for c_i, gx_v in enumerate(gx_vals):
                ax = axes[r_i, c_i]
                ax.set_facecolor("#ffffff")
                for sp in ax.spines.values():
                    sp.set_color("#c0c4cc")
                    sp.set_linewidth(0.75)

                mask = pd.Series(True, index=active_df.index)
                if gx_v is not None and gx_col:
                    mask &= active_df[gx_col].astype(str) == gx_v
                if gy_v is not None and gy_col:
                    mask &= active_df[gy_col].astype(str) == gy_v
                sub = active_df.loc[mask]
                if sub.empty:
                    continue

                if x_col and x_col in sub.columns:
                    if x_categories:
                        cat_idx = {c: i for i, c in enumerate(x_categories)}
                        xv_all = sub[x_col].astype(str).map(cat_idx).to_numpy(dtype=float)
                    else:
                        xv_all = pd.to_numeric(sub[x_col], errors="coerce").to_numpy(dtype=float)
                else:
                    xv_all = np.arange(len(sub), dtype=float)

                yv_all = pd.to_numeric(sub[y_col], errors="coerce").to_numpy(dtype=float) if y_col and y_col in sub.columns else np.arange(len(sub), dtype=float)

                # Render active JMP elements
                if "Box Plot" in self._active_elements and x_categories:
                    groups_x = []
                    pos_x = []
                    for xi, cat in enumerate(x_categories):
                        vals_c = yv_all[(sub[x_col].astype(str).to_numpy() == cat) & np.isfinite(yv_all)]
                        if vals_c.size:
                            groups_x.append(vals_c)
                            pos_x.append(xi)
                    if groups_x:
                        n_cats = len(x_categories)
                        box_w = min(0.56, max(0.30, 18.0 / max(10, n_cats)))
                        flier_ms = 1.5 if n_cats > 35 else (2.0 if n_cats > 18 else 2.6)
                        box_ec = self._custom_color_overrides.get("Data", "#333333")
                        ax.boxplot(
                            groups_x,
                            positions=pos_x,
                            widths=box_w,
                            patch_artist=True,
                            boxprops={"facecolor": "#ffffff", "edgecolor": box_ec, "linewidth": 0.65},
                            medianprops={"color": "#111111", "linewidth": 1.0},
                            whiskerprops={"color": box_ec, "linewidth": 0.6},
                            capprops={"color": box_ec, "linewidth": 0.6},
                            flierprops={
                                "marker": "o",
                                "markersize": flier_ms,
                                "markerfacecolor": box_ec,
                                "markeredgecolor": "none",
                                "markeredgewidth": 0,
                                "alpha": 0.72,
                            },
                            zorder=3,
                        )

                if "Line" in self._active_elements:
                    if ov_col and ov_col in sub.columns:
                        # Group by Overlay (e.g. SN); if Color has Pass/Fail, periwinkle Pass + crimson Fail on top
                        grouped_ov = []
                        for ov_val, grp in sub.groupby(sub[ov_col].astype(str), sort=False):
                            c_val = str(grp[color_source].iloc[0]) if color_source else ""
                            c_hex = color_map.get(c_val, "#4a6fd4")
                            cf = c_val.strip().casefold()
                            if has_pass_fail:
                                priority = 1 if cf in {"fail", "ng", "oos"} else 0
                            else:
                                priority = 1 if (col_col and c_val in color_map and list(color_map).index(c_val) > 0) else 0
                            grouped_ov.append((priority, ov_val, c_val, c_hex, grp))
                        grouped_ov.sort(key=lambda t: t[0])

                        n_lines = len(grouped_ov)
                        for prio, ov_val, c_val, c_hex, grp in grouped_ov:
                            if x_categories:
                                gx_pts = grp[x_col].astype(str).map({c: i for i, c in enumerate(x_categories)}).to_numpy(dtype=float)
                            else:
                                gx_pts = pd.to_numeric(grp[x_col], errors="coerce").to_numpy(dtype=float) if x_col else np.arange(len(grp), dtype=float)
                            gy_pts = pd.to_numeric(grp[y_col], errors="coerce").to_numpy(dtype=float) if y_col else np.arange(len(grp), dtype=float)
                            order = np.argsort(gx_pts)
                            gx_pts, gy_pts = gx_pts[order], gy_pts[order]
                            row_ids = grp.index.to_list()
                            is_sel = bool(has_sel and any(r in sel_rows for r in row_ids))
                            is_fail_line = has_pass_fail and prio > 0
                            if is_fail_line:
                                base_lw = 1.15
                                base_alpha = 0.92
                            elif has_pass_fail:
                                base_lw = 0.75
                                base_alpha = 0.72
                            elif n_lines > 20:
                                base_lw = 0.75
                                base_alpha = 0.72
                            else:
                                base_lw = 0.95
                                base_alpha = 0.85
                            lw = 2.1 if is_sel else (0.55 if has_sel else base_lw)
                            alpha = 1.0 if is_sel else (0.14 if has_sel else base_alpha)
                            zord = 12 if is_sel else (5 if prio > 0 else 4)
                            ln = ax.plot(
                                gx_pts,
                                gy_pts,
                                color=c_hex,
                                linewidth=lw,
                                alpha=alpha,
                                zorder=zord,
                                antialiased=True,
                                picker=6,
                            )[0]
                            lbl_txt = f"Mean({color_source}): {c_val}" if color_source else f"{ov_col}: {ov_val}"
                            self._artist_rows.append((ln, row_ids, lbl_txt))
                    else:
                        # Mean curve per Color group (or dark-blue Mean curve #365187 over Box Plots)
                        has_color_col = bool(col_col and col_col in sub.columns)
                        grp_iter = sub.groupby(sub[col_col].astype(str), sort=False) if has_color_col else [("Mean", sub)]
                        default_mean_hex = self._custom_color_overrides.get("Mean", "#365187")
                        for g_val, grp in grp_iter:
                            c_hex = color_map.get(g_val, default_mean_hex) if has_color_col else default_mean_hex
                            if x_categories:
                                means = [pd.to_numeric(grp.loc[grp[x_col].astype(str) == c, y_col], errors="coerce").mean() for c in x_categories]
                                ln = ax.plot(np.arange(len(x_categories)), means, color=c_hex, linewidth=1.25, zorder=6, antialiased=True, picker=6)[0]
                                self._artist_rows.append((ln, grp.index.to_list(), f"Mean: {g_val}" if has_color_col else "Mean"))
                            else:
                                gx_pts = pd.to_numeric(grp[x_col], errors="coerce").to_numpy(dtype=float) if x_col else np.arange(len(grp), dtype=float)
                                gy_pts = pd.to_numeric(grp[y_col], errors="coerce").to_numpy(dtype=float) if y_col else np.arange(len(grp), dtype=float)
                                order = np.argsort(gx_pts)
                                ln = ax.plot(gx_pts[order], gy_pts[order], color=c_hex, linewidth=1.25, zorder=6, antialiased=True, picker=6)[0]
                                self._artist_rows.append((ln, grp.index.to_list(), f"Mean: {g_val}" if has_color_col else "Mean"))

                if "Points" in self._active_elements or ("Line" not in self._active_elements and "Box Plot" not in self._active_elements):
                    has_col_or_ov = bool((col_col and col_col in sub.columns) or (ov_col and ov_col in sub.columns))
                    jit_mode = self.cb_jitter.currentText()
                    use_jit = bool(x_categories) and (
                        jit_mode == "Random Uniform" or (jit_mode == "Auto" and not has_col_or_ov)
                    )
                    jit = (self.sl_jitter.value() / 100.0) * 0.22 if use_jit else 0.0
                    rng = np.random.default_rng(42)
                    x_jit = xv_all + rng.uniform(-jit, jit, size=len(xv_all)) if jit > 0 else xv_all
                    pt_cols = [color_map.get(str(v), "#111111") for v in sub[col_col]] if (col_col and col_col in sub.columns) else ["#111111"] * len(sub)
                    alphas = np.array([1.0 if (not has_sel or r in sel_rows) else 0.18 for r in sub.index])
                    sc = ax.scatter(x_jit, yv_all, c=pt_cols, s=7, alpha=alphas, edgecolors="none", zorder=4, picker=True)
                    self._artist_rows.append((sc, sub.index.to_list(), y_col or ""))

                x_angle_used = 0.0
                x_max_chars = 1
                self._apply_jmp_axis_settings(ax, self._y_axis_settings, is_y=True)
                if x_categories:
                    n_cats = len(x_categories)
                    fig_w = float(self.figure.get_figwidth())
                    panel_w_in = (fig_w * 0.86) / max(1, n_cols_g)
                    x_max_chars = max((len(str(c)) for c in x_categories), default=1)
                    angle, fs = self._compute_label_layout(n_cats, panel_w_in, x_max_chars)
                    if orient == "Vertical":
                        angle = 90.0
                    elif orient == "Slanted":
                        angle = 38.0
                    elif orient == "Horizontal":
                        angle = 0.0
                    x_angle_used = angle
                    ax.set_xticks(
                        range(n_cats),
                        x_categories,
                        rotation=angle,
                        fontsize=fs,
                        ha=("right" if 0 < angle < 90 else "center"),
                    )
                    if self._x_axis_settings.reverse_order:
                        ax.set_xlim(n_cats - 0.4, -0.6)
                    else:
                        ax.set_xlim(-0.6, n_cats - 0.4)
                else:
                    self._apply_jmp_axis_settings(ax, self._x_axis_settings, is_y=False)

                self._draw_spec_limits_and_labels(ax, x_categories, y_col, n_rows_g, n_cols_g)

                if "Caption Box (Per Factor)" in self._active_elements:
                    self._draw_caption_box(ax, x_categories, sub, x_col, y_col, n_cols_g)

                x_lbl_text = self._custom_xlabel if self._custom_xlabel else (x_col or "")
                if r_i == n_rows_g - 1 and x_lbl_text:
                    ax.set_xlabel(x_lbl_text, fontsize=9, fontweight="bold", color="#1f2328")
                if c_i == 0 and self._custom_ylabel:
                    ax.set_ylabel(self._custom_ylabel, fontsize=9, fontweight="bold", color="#1f2328")

                # Warm beige #e4e3d8 Group X facet header strip above each column
                if gx_v is not None and r_i == 0:
                    ax.add_patch(
                        Rectangle(
                            (0.0, 1.0), 1.0, 0.085,
                            transform=ax.transAxes, clip_on=False,
                            facecolor="#e4e3d8", edgecolor="#b8bcc4", linewidth=0.8, zorder=10,
                        )
                    )
                    ax.text(
                        0.5, 1.042, str(gx_v),
                        transform=ax.transAxes, clip_on=False,
                        ha="center", va="center", fontsize=8.5, fontweight="bold", color="#1f2328", zorder=11,
                    )

                # Warm beige #e4e3d8 Group Y rotated facet header strip on the right
                if gy_v is not None and c_i == n_cols_g - 1:
                    ax.add_patch(
                        Rectangle(
                            (1.0, 0.0), 0.045, 1.0,
                            transform=ax.transAxes, clip_on=False,
                            facecolor="#e4e3d8", edgecolor="#b8bcc4", linewidth=0.8, zorder=10,
                        )
                    )
                    ax.text(
                        1.022, 0.5, str(gy_v),
                        transform=ax.transAxes, clip_on=False,
                        ha="center", va="center", rotation=-90, fontsize=8.5, fontweight="bold", color="#1f2328", zorder=11,
                    )

        # Top spanning Group X column name strip & right spanning Group Y column name strip
        if gx_col and gx_vals[0] is not None:
            left_x0 = axes[0, 0].get_position().x0
            right_x1 = axes[0, -1].get_position().x1
            top_y = 0.945 if not rotate_x_vertical else 0.945
            self.figure.text(
                (left_x0 + right_x1) / 2.0, 0.975, gx_col,
                ha="center", va="center", fontsize=9, fontweight="bold", color="#1f2328",
            )
        if gy_col and gy_vals[0] is not None:
            self.figure.text(
                0.982, 0.52, gy_col,
                ha="center", va="center", rotation=-90, fontsize=9, fontweight="bold", color="#1f2328",
            )

        left_m = 0.085 if self._custom_ylabel else 0.065
        top_m = 0.90 if (gx_col and gx_vals[0] is not None) else 0.975
        right_m = 0.935 if (gy_col and gy_vals[0] is not None) else 0.99
        fig_h_in = float(self.figure.get_figheight())
        if x_categories:
            lbl_need_in = max(0.55, (x_max_chars * 0.062) * math.sin(math.radians(x_angle_used)) + 0.42)
            bot_m = max(0.085, min(0.32, lbl_need_in / max(3.5, fig_h_in)))
        else:
            bot_m = 0.09
        hspace_m = 0.11 if n_rows_g > 1 else 0.08
        wspace_m = 0.075 if n_cols_g > 1 else 0.06
        self.figure.subplots_adjust(left=left_m, right=right_m, top=top_m, bottom=bot_m, wspace=wspace_m, hspace=hspace_m)

        # Hover tooltip annotation
        self._hover_annot = axes[0, 0].annotate(
            "", xy=(0, 0), xytext=(12, 12), textcoords="offset points",
            bbox=dict(boxstyle="round,pad=0.3", fc="#ffffff", ec="#cbd5e1", lw=0.9),
            fontsize=8.5, color="#1f2328", zorder=20,
        )
        self._hover_annot.set_visible(False)

        # RectangleSelector for Brush / Selection / Magnifier
        self._rect_selector = RectangleSelector(
            axes[0, 0],
            self._on_rect_selected,
            useblit=False,
            button=[1],
            minspanx=4,
            minspany=4,
            spancoords="pixels",
            interactive=False,
        )
        self._rect_selector.set_active(self._tool_mode in ("Brush", "Selection", "Magnifier"))
        self.canvas.draw_idle()

    # ── Canvas Interactions (Axis Drag Pan/Zoom, DblClick Settings, 10 Tools) ──
    def _hit_axis_strip(self, event) -> tuple[str, Any, Any] | None:
        if event.x is None or event.y is None or not self.figure.axes:
            return None
        for ax in self.figure.axes:
            bbox = ax.get_window_extent()
            if ax.xaxis.label.get_text():
                hit_xl, _ = ax.xaxis.label.contains(event)
                if hit_xl:
                    return ("xlabel", ax, bbox)
            if ax.yaxis.label.get_text():
                hit_yl, _ = ax.yaxis.label.contains(event)
                if hit_yl:
                    return ("ylabel", ax, bbox)
            if event.x <= bbox.x0 + 10 and bbox.y0 <= event.y <= bbox.y1:
                if event.x <= max(16.0, bbox.x0 - 42.0):
                    return ("ylabel", ax, bbox)
                return ("y", ax, bbox)
            if event.y <= bbox.y0 - 2 and bbox.x0 <= event.x <= bbox.x1:
                if event.y <= 16.0:
                    return ("xlabel", ax, bbox)
                return ("x", ax, bbox)
        return None

    def _on_canvas_click(self, event) -> None:
        if not self.figure.axes:
            return

        # Direct axis double-click -> rename axis label or JMPAxisSettingsDialog; single-click -> pan/zoom drag
        axis_hit = self._hit_axis_strip(event)
        if axis_hit is not None:
            axis_kind, ax, bbox = axis_hit
            if getattr(event, "dblclick", False):
                if axis_kind == "xlabel":
                    self._prompt_rename_xlabel()
                elif axis_kind == "ylabel":
                    self._prompt_rename_ylabel()
                elif axis_kind == "y":
                    self.open_y_axis_settings()
                else:
                    self.open_x_axis_settings()
                return
            if axis_kind in ("xlabel", "ylabel"):
                return
            if event.button == 1:
                if axis_kind == "y":
                    rel = (event.y - bbox.y0) / max(1.0, bbox.height)
                    mode = "zoom_high" if rel >= 0.75 else ("zoom_low" if rel <= 0.25 else "pan")
                else:
                    rel = (event.x - bbox.x0) / max(1.0, bbox.width)
                    mode = "zoom_high" if rel >= 0.75 else ("zoom_low" if rel <= 0.25 else "pan")
                self._axis_drag = {
                    "axis": axis_kind,
                    "mode": mode,
                    "ax": ax,
                    "bbox": bbox,
                    "start_x": event.x,
                    "start_y": event.y,
                    "ylim": ax.get_ylim(),
                    "xlim": ax.get_xlim(),
                }
                self.canvas.setCursor(Qt.CursorShape.ClosedHandCursor)
                return

        if self._tool_mode == "Help":
            help_text = (
                "Graph Builder Canvas: Drag variables into X, Y, Group X, Group Y, Overlay, or Color drop zones. "
                "Drag axis ends to zoom, drag axis middle to pan, or double-click an axis for Axis Settings."
            )
            QToolTip.showText(QCursor.pos(), help_text, self.canvas)
            self.statusBar().showMessage(help_text, 6000)
            return

        if event.inaxes is None:
            return

        if self._tool_mode == "Magnifier":
            if getattr(event, "dblclick", False):
                self._y_axis_settings.minimum = None
                self._y_axis_settings.maximum = None
                self._x_axis_settings.minimum = None
                self._x_axis_settings.maximum = None
                self.render_graph()
                return
            if event.button == 1 and event.xdata is not None and event.ydata is not None:
                ax = event.inaxes
                x0, x1 = ax.get_xlim()
                y0, y1 = ax.get_ylim()
                dx = (x1 - x0) / 3.0
                dy = (y1 - y0) / 3.0
                self._y_axis_settings.minimum = event.ydata - dy
                self._y_axis_settings.maximum = event.ydata + dy
                if not self._is_x_categorical():
                    self._x_axis_settings.minimum = event.xdata - dx
                    self._x_axis_settings.maximum = event.xdata + dx
                for a in self.figure.axes:
                    a.set_ylim(event.ydata - dy, event.ydata + dy)
                    a.set_xlim(event.xdata - dx, event.xdata + dx)
                self.canvas.draw_idle()
            return

        if self._tool_mode in ("Grabber", "Scroller") and event.button == 1:
            ax = event.inaxes
            self._pan_drag = {
                "ax": ax,
                "bbox": ax.get_window_extent(),
                "start_x": event.x,
                "start_y": event.y,
                "xlim": ax.get_xlim(),
                "ylim": ax.get_ylim(),
            }
            self.canvas.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        if self._tool_mode == "Lasso" and event.button == 1 and event.xdata is not None and event.ydata is not None:
            self._lasso_ax = event.inaxes
            self._lasso_pts = [(float(event.xdata), float(event.ydata))]
            self._lasso_line = self._lasso_ax.plot(
                [event.xdata], [event.ydata], color="#2563eb", linestyle="--", linewidth=1.2, zorder=25
            )[0]
            self.canvas.draw_idle()
            return

        if self._tool_mode == "Ruler" and event.button == 1 and event.xdata is not None and event.ydata is not None:
            ax = event.inaxes
            if self._ruler_line is not None:
                self._ruler_line.remove()
                self._ruler_line = None
            if self._ruler_annot is not None:
                self._ruler_annot.remove()
                self._ruler_annot = None
            self._ruler_drag = {
                "ax": ax,
                "x0": float(event.xdata),
                "y0": float(event.ydata),
                "px0": float(event.x),
                "py0": float(event.y),
            }
            if len(self._ruler_pts) >= 2:
                self._ruler_pts.clear()
            self._ruler_pts.append((ax, float(event.xdata), float(event.ydata)))
            if len(self._ruler_pts) == 2:
                _a0, x0, y0 = self._ruler_pts[0]
                _a1, x1, y1 = self._ruler_pts[1]
                self._draw_ruler_measurement(ax, x0, y0, x1, y1)
                self._ruler_drag = None
            return

        if self._tool_mode != "Arrow":
            return

        hit_rows: set[int] = set()
        for art, row_ids, _lbl in reversed(self._artist_rows):
            try:
                hit, details = art.contains(event)
            except Exception:
                hit, details = False, {}
            if hit:
                if hasattr(art, "get_offsets") and "ind" in details and len(details["ind"]):
                    for idx_pt in details["ind"]:
                        if 0 <= idx_pt < len(row_ids):
                            hit_rows.add(row_ids[idx_pt])
                else:
                    hit_rows.update(row_ids)
                break

        # Pixel-space nearest-segment fallback within 10 px for effortless line picking
        if not hit_rows and event.inaxes is not None and event.x is not None and event.y is not None:
            px, py = float(event.x), float(event.y)
            best_dist = 10.0
            best_rows: list[int] | None = None
            target_ax = event.inaxes
            for art, row_ids, _lbl in reversed(self._artist_rows):
                if getattr(art, "axes", None) is not target_ax:
                    continue
                if not hasattr(art, "get_xdata") or not hasattr(art, "get_ydata"):
                    continue
                try:
                    xd = np.asarray(art.get_xdata(), dtype=float)
                    yd = np.asarray(art.get_ydata(), dtype=float)
                    finite = np.isfinite(xd) & np.isfinite(yd)
                    if finite.sum() < 2:
                        continue
                    pts = target_ax.transData.transform(np.column_stack([xd[finite], yd[finite]]))
                    p0 = pts[:-1]
                    p1 = pts[1:]
                    seg = p1 - p0
                    seg_len2 = np.sum(seg * seg, axis=1)
                    click_vec = np.array([px, py]) - p0
                    t = np.where(seg_len2 > 1e-9, np.sum(click_vec * seg, axis=1) / np.maximum(seg_len2, 1e-9), 0.0)
                    t = np.clip(t, 0.0, 1.0)
                    proj = p0 + t[:, None] * seg
                    dists = np.hypot(proj[:, 0] - px, proj[:, 1] - py)
                    d_min = float(np.min(dists))
                    if d_min <= best_dist:
                        best_dist = d_min
                        best_rows = row_ids
                except Exception:
                    continue
            if best_rows:
                hit_rows.update(best_rows)

        self._syncing_selection = True
        self._model.set_selected_rows(hit_rows)
        self._syncing_selection = False
        self.render_graph()

    def _is_x_categorical(self) -> bool:
        x_col = self._zone_values.get("X")
        return bool(x_col and self._model.column_types.get(x_col) != "Numeric")

    def _on_canvas_hover(self, event) -> None:
        # 1. Active direct axis pan/zoom drag
        if self._axis_drag is not None and event.x is not None and event.y is not None:
            drag = self._axis_drag
            bbox = drag["bbox"]
            if drag["axis"] == "y":
                y0, y1 = drag["ylim"]
                dy_px = event.y - drag["start_y"]
                if drag["mode"] == "pan":
                    dy_data = (dy_px / max(1.0, bbox.height)) * (y1 - y0)
                    ny0, ny1 = y0 - dy_data, y1 - dy_data
                elif drag["mode"] == "zoom_high":
                    scale = float(np.exp(-dy_px / max(40.0, bbox.height * 0.5)))
                    ny0, ny1 = y0, y0 + (y1 - y0) * scale
                else:
                    scale = float(np.exp(dy_px / max(40.0, bbox.height * 0.5)))
                    ny0, ny1 = y1 - (y1 - y0) * scale, y1
                self._y_axis_settings.minimum = float(min(ny0, ny1))
                self._y_axis_settings.maximum = float(max(ny0, ny1))
                for a in self.figure.axes:
                    a.set_ylim(ny0, ny1)
            else:
                x0, x1 = drag["xlim"]
                dx_px = event.x - drag["start_x"]
                if drag["mode"] == "pan":
                    dx_data = (dx_px / max(1.0, bbox.width)) * (x1 - x0)
                    nx0, nx1 = x0 - dx_data, x1 - dx_data
                elif drag["mode"] == "zoom_high":
                    scale = float(np.exp(-dx_px / max(40.0, bbox.width * 0.5)))
                    nx0, nx1 = x0, x0 + (x1 - x0) * scale
                else:
                    scale = float(np.exp(dx_px / max(40.0, bbox.width * 0.5)))
                    nx0, nx1 = x1 - (x1 - x0) * scale, x1
                if not self._is_x_categorical():
                    self._x_axis_settings.minimum = float(min(nx0, nx1))
                    self._x_axis_settings.maximum = float(max(nx0, nx1))
                for a in self.figure.axes:
                    a.set_xlim(nx0, nx1)
            self.canvas.draw_idle()
            return

        # 2. Active Grabber / Scroller plot pan drag
        if self._pan_drag is not None and event.x is not None and event.y is not None:
            drag = self._pan_drag
            bbox = drag["bbox"]
            x0, x1 = drag["xlim"]
            y0, y1 = drag["ylim"]
            dx_data = ((event.x - drag["start_x"]) / max(1.0, bbox.width)) * (x1 - x0)
            dy_data = ((event.y - drag["start_y"]) / max(1.0, bbox.height)) * (y1 - y0)
            nx0, nx1 = x0 - dx_data, x1 - dx_data
            ny0, ny1 = y0 - dy_data, y1 - dy_data
            self._y_axis_settings.minimum = float(min(ny0, ny1))
            self._y_axis_settings.maximum = float(max(ny0, ny1))
            if not self._is_x_categorical():
                self._x_axis_settings.minimum = float(min(nx0, nx1))
                self._x_axis_settings.maximum = float(max(nx0, nx1))
            for a in self.figure.axes:
                a.set_xlim(nx0, nx1)
                a.set_ylim(ny0, ny1)
            self.canvas.draw_idle()
            return

        # 3. Active Lasso freehand draw
        if self._lasso_line is not None and event.inaxes == self._lasso_ax and event.xdata is not None and event.ydata is not None:
            self._lasso_pts.append((float(event.xdata), float(event.ydata)))
            xs, ys = zip(*self._lasso_pts)
            self._lasso_line.set_data(xs, ys)
            self.canvas.draw_idle()
            return

        # 3b. Active Ruler drag measurement
        if self._ruler_drag is not None and event.inaxes == self._ruler_drag["ax"] and event.xdata is not None and event.ydata is not None:
            self._draw_ruler_measurement(
                self._ruler_drag["ax"],
                self._ruler_drag["x0"],
                self._ruler_drag["y0"],
                float(event.xdata),
                float(event.ydata),
            )
            return

        # 4. Hovering over Y-axis or X-axis strip sets OpenHandCursor
        if self._hit_axis_strip(event) is not None:
            self.canvas.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        else:
            self.canvas.setCursor(make_tool_cursor(self._tool_mode))

        if event.inaxes is None:
            return

        # 5. Crosshair live X/Y coordinate readout
        if self._tool_mode == "Crosshair" and event.xdata is not None and event.ydata is not None:
            ax = event.inaxes
            if self._crosshair_v is not None:
                self._crosshair_v.remove()
            if self._crosshair_h is not None:
                self._crosshair_h.remove()
            self._crosshair_v = ax.axvline(event.xdata, color="#64748b", linestyle="--", linewidth=0.9, zorder=20)
            self._crosshair_h = ax.axhline(event.ydata, color="#64748b", linestyle="--", linewidth=0.9, zorder=20)
            msg = f"X={event.xdata:.4g}, Y={event.ydata:.4g}"
            QToolTip.showText(QCursor.pos(), msg, self.canvas)
            self.statusBar().showMessage(msg, 2000)
            self.canvas.draw_idle()
            return

        if self._hover_annot is None:
            return
        shown = False
        for art, _row_ids, lbl in reversed(self._artist_rows):
            if not lbl:
                continue
            try:
                hit, _ = art.contains(event)
            except Exception:
                hit = False
            if hit and event.xdata is not None and event.ydata is not None:
                self._hover_annot.xy = (event.xdata, event.ydata)
                self._hover_annot.set_text(lbl)
                self._hover_annot.set_visible(True)
                shown = True
                break
        if not shown and self._hover_annot.get_visible():
            self._hover_annot.set_visible(False)
        self.canvas.draw_idle()

    def _draw_ruler_measurement(self, ax, x0: float, y0: float, x1: float, y1: float) -> None:
        if self._ruler_line is not None:
            self._ruler_line.remove()
            self._ruler_line = None
        if self._ruler_annot is not None:
            self._ruler_annot.remove()
            self._ruler_annot = None
        dx = x1 - x0
        dy = y1 - y0
        dist = float(np.hypot(dx, dy))
        self._ruler_line = ax.plot([x0, x1], [y0, y1], color="#d97706", marker="o", markersize=4, linewidth=1.4, zorder=25)[0]
        msg = f"ΔX={dx:.4g}, ΔY={dy:.4g}, Dist={dist:.4g}"
        self._ruler_annot = ax.annotate(
            msg, xy=((x0 + x1) / 2.0, (y0 + y1) / 2.0), xytext=(8, 8), textcoords="offset points",
            bbox=dict(boxstyle="round,pad=0.3", fc="#fffbeb", ec="#d97706", lw=0.9),
            fontsize=8, color="#1f2328", zorder=26,
        )
        self.statusBar().showMessage(msg, 6000)
        self.canvas.draw_idle()

    def _on_canvas_release(self, event) -> None:
        if self._axis_drag is not None:
            self._axis_drag = None
            self.canvas.setCursor(Qt.CursorShape.OpenHandCursor if self._hit_axis_strip(event) else make_tool_cursor(self._tool_mode))
            return
        if self._pan_drag is not None:
            self._pan_drag = None
            self.canvas.setCursor(make_tool_cursor(self._tool_mode))
            return
        if self._ruler_drag is not None:
            drag = self._ruler_drag
            self._ruler_drag = None
            if event.x is not None and event.y is not None and event.xdata is not None and event.ydata is not None:
                if np.hypot(event.x - drag["px0"], event.y - drag["py0"]) >= 4.0:
                    self._draw_ruler_measurement(drag["ax"], drag["x0"], drag["y0"], float(event.xdata), float(event.ydata))
                    self._ruler_pts.clear()
            return
        if self._lasso_line is not None:
            pts = list(self._lasso_pts)
            self._lasso_pts.clear()
            self._lasso_line.remove()
            self._lasso_line = None
            self._lasso_ax = None
            if len(pts) >= 3:
                poly = MplPath(pts)
                selected: set[int] = set()
                for art, row_ids, _lbl in self._artist_rows:
                    if hasattr(art, "get_offsets"):
                        offs = np.asarray(art.get_offsets())
                        if offs.size:
                            inside = poly.contains_points(offs)
                            for i in np.flatnonzero(inside):
                                if i < len(row_ids):
                                    selected.add(row_ids[int(i)])
                    elif hasattr(art, "get_xdata"):
                        xd = np.asarray(art.get_xdata(), dtype=float)
                        yd = np.asarray(art.get_ydata(), dtype=float)
                        if xd.size and np.any(poly.contains_points(np.column_stack([xd, yd]))):
                            selected.update(row_ids)
                self._syncing_selection = True
                self._model.set_selected_rows(selected)
                self._syncing_selection = False
                self.render_graph()
            else:
                self.canvas.draw_idle()

    def _on_rect_selected(self, eclick, erelease) -> None:
        if self._tool_mode == "Selection":
            buf = io.BytesIO()
            self.figure.savefig(buf, format="png", dpi=220, bbox_inches="tight", facecolor=self.figure.get_facecolor())
            img = QImage.fromData(buf.getvalue(), "PNG")
            if not img.isNull():
                QApplication.clipboard().setImage(img)
                self.statusBar().showMessage("Copied high-DPI chart PNG to clipboard", 4000)
            return
        if self._tool_mode == "Magnifier":
            if eclick.xdata is None or erelease.xdata is None:
                return
            x0, x1 = sorted([eclick.xdata, erelease.xdata])
            y0, y1 = sorted([eclick.ydata, erelease.ydata])
            self._y_axis_settings.minimum = float(y0)
            self._y_axis_settings.maximum = float(y1)
            if not self._is_x_categorical():
                self._x_axis_settings.minimum = float(x0)
                self._x_axis_settings.maximum = float(x1)
            for a in self.figure.axes:
                a.set_xlim(x0, x1)
                a.set_ylim(y0, y1)
            self.canvas.draw_idle()
            return
        self._on_box_brush(eclick, erelease)

    def _on_box_brush(self, eclick, erelease) -> None:
        if eclick.xdata is None or erelease.xdata is None:
            return
        x0, x1 = sorted([eclick.xdata, erelease.xdata])
        y0, y1 = sorted([eclick.ydata, erelease.ydata])
        brushed: set[int] = set()
        for art, row_ids, _lbl in self._artist_rows:
            if hasattr(art, "get_offsets"):
                offs = np.asarray(art.get_offsets())
                if offs.size:
                    in_box = (offs[:, 0] >= x0) & (offs[:, 0] <= x1) & (offs[:, 1] >= y0) & (offs[:, 1] <= y1)
                    for i in np.flatnonzero(in_box):
                        if i < len(row_ids):
                            brushed.add(row_ids[int(i)])
            elif hasattr(art, "get_xdata"):
                xd = np.asarray(art.get_xdata(), dtype=float)
                yd = np.asarray(art.get_ydata(), dtype=float)
                if np.any((xd >= x0) & (xd <= x1) & (yd >= y0) & (yd <= y1)):
                    brushed.update(row_ids)
        self._syncing_selection = True
        self._model.set_selected_rows(brushed)
        self._syncing_selection = False
        self.render_graph()

    # ── Close Prompt & Exports ───────────────────────────────────────────
    def closeEvent(self, event) -> None:  # noqa: N802
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen" or getattr(self, "_suppress_close_prompt", False):
            event.accept()
            super().closeEvent(event)
            return
        box = QMessageBox(self)
        box.setWindowTitle("Save Graph?")
        box.setText("Do you want to save this Graph Builder view before closing?")
        btn_save = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Don't Save", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_save)
        box.exec()
        clicked = box.clickedButton()
        if clicked == btn_cancel:
            event.ignore()
            return
        if clicked == btn_save:
            path_str, selected_filter = QFileDialog.getSaveFileName(
                self,
                "Save Graph",
                f"{self._model.name}_Graph.png",
                "PNG (*.png);;PDF (*.pdf);;PowerPoint (*.pptx)",
            )
            if not path_str:
                event.ignore()
                return
            p = Path(path_str)
            ext = p.suffix.lower()
            if not ext:
                ext = ".pdf" if "PDF" in selected_filter else (".pptx" if "PowerPoint" in selected_filter else ".png")
                p = p.with_suffix(ext)
            fmt = "pdf" if ext == ".pdf" else ("pptx" if ext == ".pptx" else "png")
            self._save_to_path(p, fmt)
        event.accept()
        super().closeEvent(event)

    def _export_chart(self, fmt: str) -> None:
        tabulate_pixmap: QPixmap | None = None
        is_offscreen = os.environ.get("QT_QPA_PLATFORM") == "offscreen"
        if fmt in ("pdf", "pptx") and not is_offscreen:
            dlg = ExportModeDialog(self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            if dlg.selected_mode() == "chart_and_tabulate":
                tabulate_pixmap = self._capture_tabulate_for_export()
                if tabulate_pixmap is None:
                    return
        ext_map = {"png": "PNG (*.png)", "pdf": "PDF (*.pdf)", "pptx": "PowerPoint (*.pptx)", "xlsx": "Excel (*.xlsx)"}
        path_str, _ = QFileDialog.getSaveFileName(self, f"Export {fmt.upper()}", f"{self._model.name}_Graph.{fmt}", ext_map[fmt])
        if not path_str:
            return
        self._save_to_path(Path(path_str), fmt, tabulate_pixmap=tabulate_pixmap)

    def _capture_tabulate_for_export(self) -> QPixmap | None:
        from jmp_tabulate import JMPTabulateWindow

        tab_win = JMPTabulateWindow(self._model, parent=self)
        tab_win.setWindowTitle(f"{self._model.name} - Tabulate (Build Table & Confirm Export)")
        confirmed = {"ok": False}
        loop = QEventLoop(self)

        btn_confirm = QPushButton("Confirm & Export Report")
        btn_confirm.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: #ffffff; font-weight: 700; "
            "padding: 5px 12px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
        )

        def _on_confirm() -> None:
            confirmed["ok"] = True
            tab_win.close()

        btn_confirm.clicked.connect(_on_confirm)
        if hasattr(tab_win, "statusBar") and tab_win.statusBar() is not None:
            tab_win.statusBar().addPermanentWidget(btn_confirm)

        orig_close = tab_win.closeEvent

        def _on_close(ev) -> None:
            orig_close(ev)
            if ev.isAccepted():
                loop.quit()

        tab_win.closeEvent = _on_close  # type: ignore[method-assign]
        tab_win.show()
        loop.exec()

        if not confirmed["ok"]:
            return None
        render_fn = getattr(tab_win, "render_table_pixmap", None)
        if callable(render_fn):
            pm = render_fn()
            if pm is not None and not pm.isNull():
                return pm
        if hasattr(tab_win, "table") and tab_win.table is not None:
            return tab_win.table.grab()
        return tab_win.grab()

    def _save_to_path(self, p: Path, fmt: str, *, tabulate_pixmap: QPixmap | None = None) -> None:
        if fmt == "png":
            self.figure.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.18, facecolor=self.figure.get_facecolor())
        elif fmt == "pdf":
            export_streamlined_pdf(p, self.figure, tabulate_pixmap=tabulate_pixmap)
        elif fmt == "pptx":
            export_streamlined_pptx(p, self.figure, tabulate_pixmap=tabulate_pixmap)
        elif fmt == "xlsx":
            export_fn = getattr(self._model, "export_dataframe", None)
            export_df = export_fn() if callable(export_fn) else self._model.active_dataframe()
            with pd.ExcelWriter(p, engine="openpyxl") as writer:
                export_df.to_excel(writer, sheet_name="Data", index=False)
                self._model.fail_summary_df().to_excel(writer, sheet_name="Fail_SN", index=False)
        self.statusBar().showMessage(f"Saved to {p}", 5000)


class ExportModeDialog(QDialog):
    """Modal dialog choosing between Chart Only and Chart + Tabulate export."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Report Mode")
        self.setModal(True)
        self.resize(320, 140)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        lbl = QLabel("Choose what to include in the exported report:")
        lbl.setStyleSheet("font-weight: 700; color: #1f2328;")
        lay.addWidget(lbl)

        self.rb_chart_only = QRadioButton("Chart Only")
        self.rb_chart_only.setChecked(True)
        self.rb_chart_tabulate = QRadioButton("Chart + Tabulate")
        lay.addWidget(self.rb_chart_only)
        lay.addWidget(self.rb_chart_tabulate)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def selected_mode(self) -> str:
        return "chart_and_tabulate" if self.rb_chart_tabulate.isChecked() else "chart_only"


def _qpixmap_to_png_bytes(pixmap: QPixmap) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def export_streamlined_pdf(
    path: Path | str,
    chart_fig: Figure,
    tabulate_pixmap: QPixmap | None = None,
) -> None:
    """Export high-DPI Chart Only (or Chart + Tabulate) PDF without legacy summary pages."""
    out_path = Path(path)
    with PdfPages(str(out_path)) as pdf:
        pdf.savefig(
            chart_fig,
            dpi=300,
            bbox_inches="tight",
            pad_inches=0.18,
            facecolor=chart_fig.get_facecolor(),
        )
        if tabulate_pixmap is not None and not tabulate_pixmap.isNull():
            png_bytes = _qpixmap_to_png_bytes(tabulate_pixmap)
            img = mpimg.imread(io.BytesIO(png_bytes), format="png")
            ih, iw = img.shape[:2]
            fig_w = 11.0
            fig_h = max(4.0, min(14.0, fig_w * (ih / max(1, iw))))
            tab_fig = Figure(figsize=(fig_w, fig_h), dpi=300, facecolor="#ffffff")
            ax = tab_fig.add_subplot(111)
            ax.imshow(img)
            ax.axis("off")
            tab_fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)
            pdf.savefig(tab_fig, dpi=300, bbox_inches="tight", pad_inches=0.18, facecolor="#ffffff")


def export_streamlined_pptx(
    path: Path | str,
    chart_fig: Figure,
    tabulate_pixmap: QPixmap | None = None,
) -> None:
    """Export high-DPI Chart Only (or Chart + Tabulate) PowerPoint without legacy summary slides."""
    from pptx import Presentation
    from pptx.util import Inches

    out_path = Path(path)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    def _add_image_slide(png_stream: io.BytesIO, img_w_px: int, img_h_px: int) -> None:
        slide = prs.slides.add_slide(blank_layout)
        max_w = Inches(12.833)
        max_h = Inches(7.0)
        aspect = img_w_px / max(1, img_h_px)
        w = max_w
        h = int(w / aspect)
        if h > max_h:
            h = max_h
            w = int(h * aspect)
        left = int((prs.slide_width - w) / 2)
        top = int((prs.slide_height - h) / 2)
        slide.shapes.add_picture(png_stream, left, top, width=w, height=h)

    chart_buf = io.BytesIO()
    chart_fig.savefig(
        chart_buf,
        format="png",
        dpi=300,
        bbox_inches="tight",
        pad_inches=0.18,
        facecolor=chart_fig.get_facecolor(),
    )
    chart_buf.seek(0)
    chart_arr = mpimg.imread(io.BytesIO(chart_buf.getvalue()), format="png")
    ch, cw = chart_arr.shape[:2]
    _add_image_slide(chart_buf, cw, ch)

    if tabulate_pixmap is not None and not tabulate_pixmap.isNull():
        tab_bytes = _qpixmap_to_png_bytes(tabulate_pixmap)
        _add_image_slide(io.BytesIO(tab_bytes), tabulate_pixmap.width(), tabulate_pixmap.height())

    prs.save(str(out_path))
