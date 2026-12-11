"""JMP-style interactive Drag & Drop Graph Builder window."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator, MultipleLocator
from matplotlib.widgets import RectangleSelector
from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap, QPolygon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cosmetic_charts import (
    ChartStyleOptions,
    _apply_axis_style,
    _draw_top_per_factor_means,
    _theme_colors,
    configure_matplotlib_fonts,
    export_pdf_report,
    export_pptx_report,
    vendor_commonality_summary,
)
from i18n import DEFAULT_LANGUAGE, tr
from jmp_models import JMPDataTableModel, _extract_spec_bounds
from ui_shared import get_current_theme, set_app_theme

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
    "Line",
    "Smoother",
    "Line of Fit",
    "Bar",
    "Box Plot",
    "Histogram",
    "Heatmap",
    "Caption Box (Per Factor)",
)

_PALETTE_COLORS: tuple[str, ...] = (
    "#2563eb",
    "#059669",
    "#d97706",
    "#7c3aed",
    "#0891b2",
    "#db2777",
    "#4f46e5",
    "#65a30d",
    "#ea580c",
    "#0d9488",
)


def _make_column_type_icon(col_type: str) -> QIcon:
    """Create JMP-style blue-triangle (Numeric) or red-bar (Character) icon."""
    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if col_type == "Numeric":
        painter.setBrush(QColor("#2563eb"))
        painter.setPen(QPen(QColor("#1d4ed8"), 1))
        poly = QPolygon([QPoint(2, 13), QPoint(14, 13), QPoint(14, 3)])
        painter.drawPolygon(poly)
    else:
        painter.setBrush(QColor("#dc2626"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(2, 9, 3, 5)
        painter.drawRect(6, 5, 3, 9)
        painter.drawRect(10, 2, 3, 12)
    painter.end()
    return QIcon(pix)


def _normalize_zone_name(name: str) -> str:
    """Normalize zone name case-insensitively to canonical ZONE_NAMES entry."""
    key = str(name).strip().lower().replace("_", " ")
    mapping = {z.lower(): z for z in ZONE_NAMES}
    if key in mapping:
        return mapping[key]
    raise ValueError(f"Unknown Graph Builder zone: {name!r}. Expected one of {ZONE_NAMES}.")


class _DraggableColumnsList(QListWidget):
    """Columns list supporting JMP MIME drag-and-drop and right-click quick-assign."""

    assignRequested = Signal(str, str)  # (zone_name, col_name)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def mimeTypes(self) -> list[str]:
        return [JMP_COLUMN_MIME, "text/plain"]

    def mimeData(self, items: list[QListWidgetItem]) -> QMimeData:
        mime = QMimeData()
        if items:
            col_name = str(items[0].data(Qt.ItemDataRole.UserRole) or items[0].text())
            mime.setData(JMP_COLUMN_MIME, col_name.encode("utf-8"))
            mime.setText(col_name)
        return mime

    def _show_context_menu(self, pos: QPoint) -> None:
        item = self.itemAt(pos)
        if item is None:
            return
        col_name = str(item.data(Qt.ItemDataRole.UserRole) or item.text())
        menu = QMenu(self)
        for zone in ZONE_NAMES:
            act = QAction(f"Assign to {zone}", menu)
            act.triggered.connect(lambda checked=False, z=zone, c=col_name: self.assignRequested.emit(z, c))
            menu.addAction(act)
        menu.exec(self.viewport().mapToGlobal(pos))


class _ColumnPill(QFrame):
    """Draggable column pill inside a drop zone with an 'x' remove button."""

    removed = Signal(str)
    dragStarted = Signal(str, str)  # (zone_name, col_name)

    def __init__(self, zone_name: str, col_name: str, col_type: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.zone_name = zone_name
        self.col_name = col_name
        self.setObjectName("jmpColumnPill")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "QFrame#jmpColumnPill { background-color: #dbeafe; color: #1e3a8a; "
            "border: 1px solid #93c5fd; border-radius: 10px; padding: 1px 4px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 1, 3, 1)
        layout.setSpacing(4)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(_make_column_type_icon(col_type).pixmap(12, 12))
        layout.addWidget(icon_lbl)

        text_lbl = QLabel(col_name)
        text_lbl.setStyleSheet("color: #1e3a8a; font-weight: 600; font-size: 8.5pt;")
        layout.addWidget(text_lbl)

        close_btn = QToolButton()
        close_btn.setText("×")
        close_btn.setToolTip(f"Remove {col_name} from {zone_name}")
        close_btn.setFixedSize(16, 16)
        close_btn.setStyleSheet(
            "QToolButton { border: none; background: transparent; color: #1e3a8a; font-weight: bold; padding: 0px; }"
            "QToolButton:hover { color: #dc2626; }"
        )
        close_btn.clicked.connect(lambda: self.removed.emit(self.zone_name))
        layout.addWidget(close_btn)


class _DropZoneWidget(QFrame):
    """JMP Graph Builder drop zone accepting column drops, swaps, and clearing."""

    columnDropped = Signal(str, str, str)  # (target_zone, col_name, source_zone_or_empty)
    zoneCleared = Signal(str)

    def __init__(
        self,
        zone_name: str,
        *,
        vertical: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.zone_name = zone_name
        self._col_name: str | None = None
        self._col_type: str = "Character"
        self.setAcceptDrops(True)
        self.setObjectName("jmpDropZone")
        self._set_hover_style(False)

        if vertical:
            self.setMinimumWidth(118)
            self.setMaximumWidth(155)
            self._layout = QVBoxLayout(self)
            self._layout.setContentsMargins(6, 6, 6, 6)
            self._layout.setSpacing(4)
        else:
            self.setMinimumHeight(34)
            self._layout = QHBoxLayout(self)
            self._layout.setContentsMargins(8, 3, 8, 3)
            self._layout.setSpacing(6)

        self._title_lbl = QLabel(zone_name)
        self._title_lbl.setStyleSheet("font-weight: 700; font-size: 8.5pt; color: #64748b;")
        self._layout.addWidget(self._title_lbl)

        self._content_host = QWidget()
        self._content_layout = QHBoxLayout(self._content_host)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(4)
        self._placeholder = QLabel("Drop column")
        self._placeholder.setStyleSheet("font-size: 8pt; color: #94a3b8; font-style: italic;")
        self._content_layout.addWidget(self._placeholder)
        self._layout.addWidget(self._content_host, 1)

    def _set_hover_style(self, hovering: bool) -> None:
        if hovering:
            self.setStyleSheet(
                "QFrame#jmpDropZone { border: 2px dashed #2563eb; border-radius: 6px; background-color: rgba(37, 99, 235, 0.08); }"
            )
        else:
            self.setStyleSheet(
                "QFrame#jmpDropZone { border: 1px dashed #94a3b8; border-radius: 6px; background-color: rgba(148, 163, 184, 0.06); }"
            )

    def set_column(self, col_name: str | None, col_type: str = "Character") -> None:
        self._col_name = col_name
        self._col_type = col_type
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if col_name:
            pill = _ColumnPill(self.zone_name, col_name, col_type, self)
            pill.removed.connect(self.zoneCleared.emit)
            self._content_layout.addWidget(pill)
            self._content_layout.addStretch(1)
        else:
            self._placeholder = QLabel("Drop column")
            self._placeholder.setStyleSheet("font-size: 8pt; color: #94a3b8; font-style: italic;")
            self._content_layout.addWidget(self._placeholder)

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasFormat(JMP_COLUMN_MIME) or mime.hasText():
            self._set_hover_style(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasFormat(JMP_COLUMN_MIME) or mime.hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_hover_style(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_hover_style(False)
        mime = event.mimeData()
        col_name = ""
        if mime.hasFormat(JMP_COLUMN_MIME):
            col_name = bytes(mime.data(JMP_COLUMN_MIME)).decode("utf-8", errors="replace").strip()
        elif mime.hasText():
            col_name = mime.text().strip()

        src_zone = ""
        if mime.hasFormat(JMP_ZONE_SOURCE_MIME):
            src_zone = bytes(mime.data(JMP_ZONE_SOURCE_MIME)).decode("utf-8", errors="replace").strip()

        if col_name:
            self.columnDropped.emit(self.zone_name, col_name, src_zone)
            event.acceptProposedAction()
        else:
            event.ignore()


class JMPGraphBuilderWindow(QMainWindow):
    """Interactive JMP-style Graph Builder with Drag & Drop zones, multi-element plots, and 2-way brushing."""

    def __init__(
        self,
        model: JMPDataTableModel,
        lang: str = DEFAULT_LANGUAGE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._lang = lang
        self._theme = get_current_theme()
        self._done_mode = False
        self._updating_selection = False
        self._show_fail_only = False
        self._highlight_fails = True
        self._page_filter_value: str = "__ALL__"

        self._zones: dict[str, str | None] = {z: None for z in ZONE_NAMES}
        self._zone_widgets: dict[str, _DropZoneWidget] = {}
        self._element_buttons: dict[str, QToolButton] = {}
        self._selectors: list[RectangleSelector] = []
        self._axes_point_records: dict[Any, list[tuple[float, float, int]]] = {}
        self._artist_row_map: dict[Any, list[int]] = {}
        self._last_rendered_axes: list[Any] = []
        self._style_opts = ChartStyleOptions(theme=self._theme)

        self.setWindowTitle(f"Graph Builder — {self._model.name}")
        self.resize(1380, 860)

        self._build_ui()
        self._populate_columns()
        self._populate_spec_editor()
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()

        # Connect 2-way model signals
        self._model.selectionChanged.connect(self._on_model_selection_changed)
        self._model.rowStatesChanged.connect(self._on_model_rows_changed)
        self._model.specsChanged.connect(self._on_model_specs_changed)
        self._model.dataChanged.connect(self._on_model_data_changed)

        self.render_graph()

    # ------------------------------------------------------------------
    # Public / Programmatic API
    # ------------------------------------------------------------------

    def assign_zone(self, zone_name: str, col_name: str | None) -> None:
        """Assign a column (or None to clear) to a Graph Builder drop zone and re-render."""
        canon = _normalize_zone_name(zone_name)
        if col_name is not None and col_name not in self._model.df.columns:
            raise ValueError(f"Column {col_name!r} not found in model DataFrame.")
        self._zones[canon] = col_name
        col_type = self._model.column_types.get(col_name, "Character") if col_name else "Character"
        if canon in self._zone_widgets:
            self._zone_widgets[canon].set_column(col_name, col_type)
        if canon == "Page":
            self._refresh_page_selector()
        if canon == "Y" and col_name is not None and not self.get_active_elements():
            self._element_buttons["Points"].setChecked(True)
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()
        self.render_graph()

    def set_zones(self, mapping: dict[str, str | None] | None = None, /, **kwargs: str | None) -> None:
        """Assign multiple zones at once and render once."""
        combined: dict[str, str | None] = {}
        if mapping:
            combined.update(mapping)
        combined.update(kwargs)
        for z_name, c_name in combined.items():
            canon = _normalize_zone_name(z_name)
            if c_name is not None and c_name not in self._model.df.columns:
                raise ValueError(f"Column {c_name!r} not found in model DataFrame.")
            self._zones[canon] = c_name
            col_type = self._model.column_types.get(c_name, "Character") if c_name else "Character"
            if canon in self._zone_widgets:
                self._zone_widgets[canon].set_column(c_name, col_type)
        self._refresh_page_selector()
        if self._zones.get("Y") and not self.get_active_elements():
            self._element_buttons["Points"].setChecked(True)
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()
        self.render_graph()

    def get_zones(self) -> dict[str, str | None]:
        """Return a copy of the current zone-to-column mapping."""
        return dict(self._zones)

    def clear_zones(self) -> None:
        """Clear all drop zones and re-render."""
        for z in ZONE_NAMES:
            self._zones[z] = None
            if z in self._zone_widgets:
                self._zone_widgets[z].set_column(None)
        self._refresh_page_selector()
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()
        self.render_graph()

    def set_active_elements(self, elements: Iterable[str]) -> None:
        """Set active plot elements by name and re-render."""
        wanted = {str(e).strip() for e in elements}
        for name, btn in self._element_buttons.items():
            btn.setChecked(name in wanted)
        self.render_graph()

    def get_active_elements(self) -> list[str]:
        """Return list of currently toggled-on plot element names."""
        return [name for name, btn in self._element_buttons.items() if btn.isChecked()]

    def set_done_mode(self, done: bool) -> None:
        """Toggle presentation ('Done') mode that hides edit chrome."""
        self._done_mode = bool(done)
        self._done_btn.blockSignals(True)
        self._done_btn.setChecked(self._done_mode)
        self._done_btn.blockSignals(False)
        self._apply_done_mode_visibility()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(6)

        # 1. Top Toolbar (Element Palette + Actions + Done toggle)
        self._top_bar = QFrame()
        self._top_bar.setObjectName("topHeaderBar")
        top_layout = QHBoxLayout(self._top_bar)
        top_layout.setContentsMargins(8, 5, 8, 5)
        top_layout.setSpacing(6)

        self._palette_container = QWidget()
        palette_layout = QHBoxLayout(self._palette_container)
        palette_layout.setContentsMargins(0, 0, 0, 0)
        palette_layout.setSpacing(4)

        palette_lbl = QLabel("Elements:")
        palette_lbl.setObjectName("sectionTitle")
        palette_layout.addWidget(palette_lbl)

        for elem in ELEMENT_NAMES:
            btn = QToolButton()
            btn.setText(elem)
            btn.setCheckable(True)
            btn.setChecked(elem == "Points")
            btn.setToolTip(f"Toggle {elem} layer")
            btn.toggled.connect(self.render_graph)
            self._element_buttons[elem] = btn
            palette_layout.addWidget(btn)

        top_layout.addWidget(self._palette_container, 1)

        # Right-side action buttons
        self._clear_zones_btn = QPushButton("Clear Zones")
        self._clear_zones_btn.clicked.connect(self.clear_zones)
        top_layout.addWidget(self._clear_zones_btn)

        self._drawer_toggle_btn = QPushButton("Inspector")
        self._drawer_toggle_btn.setCheckable(True)
        self._drawer_toggle_btn.setChecked(True)
        self._drawer_toggle_btn.toggled.connect(self._on_drawer_toggled)
        top_layout.addWidget(self._drawer_toggle_btn)

        self._theme_btn = QPushButton("Dark" if self._theme == "light" else "Light")
        self._theme_btn.clicked.connect(self._toggle_theme)
        top_layout.addWidget(self._theme_btn)

        self._export_btn = QToolButton()
        self._export_btn.setText("Export ▾")
        self._export_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        export_menu = QMenu(self._export_btn)
        export_menu.addAction("Export PNG...", lambda: self._export_chart("png"))
        export_menu.addAction("Export PDF Report...", lambda: self._export_chart("pdf"))
        export_menu.addAction("Export PPTX Report...", lambda: self._export_chart("pptx"))
        export_menu.addAction("Export Excel (.xlsx)...", lambda: self._export_chart("xlsx"))
        self._export_btn.setMenu(export_menu)
        top_layout.addWidget(self._export_btn)

        self._done_btn = QPushButton("Done")
        self._done_btn.setCheckable(True)
        self._done_btn.setToolTip("Hide editing panels for presentation view")
        self._done_btn.toggled.connect(self._on_done_toggled)
        top_layout.addWidget(self._done_btn)

        root_layout.addWidget(self._top_bar)

        # 2. Main 3-pane Splitter: Left Columns | Center Graph & Drop Zones | Right Inspector Drawer
        self._main_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Panel: Columns
        self._left_panel = QFrame()
        self._left_panel.setObjectName("jmpControlsCard")
        self._left_panel.setMinimumWidth(210)
        self._left_panel.setMaximumWidth(300)
        left_layout = QVBoxLayout(self._left_panel)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(6)

        cols_hdr = QLabel("Columns")
        cols_hdr.setObjectName("sectionTitle")
        left_layout.addWidget(cols_hdr)

        self._col_search = QLineEdit()
        self._col_search.setPlaceholderText("Search columns...")
        self._col_search.textChanged.connect(self._filter_columns_list)
        left_layout.addWidget(self._col_search)

        self._columns_list = _DraggableColumnsList(self._left_panel)
        self._columns_list.assignRequested.connect(self._on_assign_requested)
        left_layout.addWidget(self._columns_list, 1)

        # Quick-assign buttons
        quick_lbl = QLabel("Quick Assign Selected:")
        quick_lbl.setObjectName("mutedLabel")
        left_layout.addWidget(quick_lbl)

        quick_grid = QGridLayout()
        quick_grid.setSpacing(3)
        for idx, z_name in enumerate(ZONE_NAMES):
            qbtn = QPushButton(z_name)
            qbtn.setToolTip(f"Assign selected column to {z_name}")
            qbtn.clicked.connect(lambda checked=False, z=z_name: self._quick_assign_selected(z))
            quick_grid.addWidget(qbtn, idx // 2, idx % 2)
        left_layout.addLayout(quick_grid)

        self._main_splitter.addWidget(self._left_panel)

        # Center Panel: Drop Zones surrounding Matplotlib Canvas
        center_panel = QWidget()
        center_layout = QVBoxLayout(center_panel)
        center_layout.setContentsMargins(2, 2, 2, 2)
        center_layout.setSpacing(4)

        # Top drop zones row (Group X, Wrap, Page)
        self._top_zones_bar = QWidget()
        top_z_layout = QHBoxLayout(self._top_zones_bar)
        top_z_layout.setContentsMargins(0, 0, 0, 0)
        top_z_layout.setSpacing(6)
        for z_name in ("Group X", "Wrap", "Page"):
            dz = _DropZoneWidget(z_name, vertical=False, parent=self._top_zones_bar)
            dz.columnDropped.connect(self._on_zone_dropped)
            dz.zoneCleared.connect(self._on_zone_cleared)
            self._zone_widgets[z_name] = dz
            top_z_layout.addWidget(dz, 1)

        self._page_selector = QComboBox()
        self._page_selector.setVisible(False)
        self._page_selector.currentTextChanged.connect(self._on_page_changed)
        top_z_layout.addWidget(self._page_selector)
        center_layout.addWidget(self._top_zones_bar)

        # Middle row: Y zone | Canvas | Right zones (Group Y, Overlay, Color)
        mid_row = QHBoxLayout()
        mid_row.setSpacing(4)

        self._y_zone = _DropZoneWidget("Y", vertical=True, parent=center_panel)
        self._y_zone.columnDropped.connect(self._on_zone_dropped)
        self._y_zone.zoneCleared.connect(self._on_zone_cleared)
        self._zone_widgets["Y"] = self._y_zone
        mid_row.addWidget(self._y_zone)

        canvas_frame = QFrame()
        canvas_frame.setObjectName("chartCard")
        canvas_layout = QVBoxLayout(canvas_frame)
        canvas_layout.setContentsMargins(4, 4, 4, 4)
        canvas_layout.setSpacing(2)

        self.figure = Figure(figsize=(8.5, 5.5), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumSize(QSize(420, 320))
        self.mpl_toolbar = NavigationToolbar2QT(self.canvas, canvas_frame)
        canvas_layout.addWidget(self.mpl_toolbar)
        canvas_layout.addWidget(self.canvas, 1)

        self.canvas.mpl_connect("pick_event", self._on_pick)
        self.canvas.mpl_connect("button_press_event", self._on_canvas_click)

        mid_row.addWidget(canvas_frame, 1)

        self._right_zones_bar = QWidget()
        right_z_layout = QVBoxLayout(self._right_zones_bar)
        right_z_layout.setContentsMargins(0, 0, 0, 0)
        right_z_layout.setSpacing(6)
        for z_name in ("Group Y", "Overlay", "Color"):
            dz = _DropZoneWidget(z_name, vertical=True, parent=self._right_zones_bar)
            dz.columnDropped.connect(self._on_zone_dropped)
            dz.zoneCleared.connect(self._on_zone_cleared)
            self._zone_widgets[z_name] = dz
            right_z_layout.addWidget(dz)
        right_z_layout.addStretch(1)
        mid_row.addWidget(self._right_zones_bar)

        center_layout.addLayout(mid_row, 1)

        # Bottom drop zone: X
        self._x_zone = _DropZoneWidget("X", vertical=False, parent=center_panel)
        self._x_zone.columnDropped.connect(self._on_zone_dropped)
        self._x_zone.zoneCleared.connect(self._on_zone_cleared)
        self._zone_widgets["X"] = self._x_zone
        center_layout.addWidget(self._x_zone)

        self._main_splitter.addWidget(center_panel)

        # Right Inspector Drawer (Spec Limits, Fail SN, Vendor Commonality, Axis)
        self._inspector_drawer = self._build_inspector_drawer()
        self._main_splitter.addWidget(self._inspector_drawer)
        self._main_splitter.setStretchFactor(0, 0)
        self._main_splitter.setStretchFactor(1, 1)
        self._main_splitter.setStretchFactor(2, 0)

        root_layout.addWidget(self._main_splitter, 1)

        # Status bar
        self.statusBar().showMessage("Drag columns into X / Y zones or use Quick Assign.")

    def _build_inspector_drawer(self) -> QFrame:
        drawer = QFrame()
        drawer.setObjectName("jmpControlsCard")
        drawer.setMinimumWidth(275)
        drawer.setMaximumWidth(380)
        layout = QVBoxLayout(drawer)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        tabs = QTabWidget()

        # Tab 1: Axis Editor
        axis_tab = QWidget()
        axis_form = QFormLayout(axis_tab)
        self._y_min_edit = QLineEdit()
        self._y_min_edit.setPlaceholderText("Auto")
        self._y_max_edit = QLineEdit()
        self._y_max_edit.setPlaceholderText("Auto")
        self._y_step_edit = QLineEdit()
        self._y_step_edit.setPlaceholderText("Auto")
        self._y_minor_spin = QSpinBox()
        self._y_minor_spin.setRange(0, 10)
        self._y_minor_spin.setValue(0)
        self._x_min_edit = QLineEdit()
        self._x_min_edit.setPlaceholderText("Auto")
        self._x_max_edit = QLineEdit()
        self._x_max_edit.setPlaceholderText("Auto")

        axis_form.addRow("Y Min:", self._y_min_edit)
        axis_form.addRow("Y Max:", self._y_max_edit)
        axis_form.addRow("Y Increment:", self._y_step_edit)
        axis_form.addRow("Y Minor Ticks:", self._y_minor_spin)
        axis_form.addRow("X Min:", self._x_min_edit)
        axis_form.addRow("X Max:", self._x_max_edit)

        axis_btn_row = QHBoxLayout()
        apply_axis_btn = QPushButton("Apply Axis")
        apply_axis_btn.clicked.connect(self._apply_axis_inputs)
        reset_axis_btn = QPushButton("Reset")
        reset_axis_btn.clicked.connect(self._reset_axis_inputs)
        axis_btn_row.addWidget(apply_axis_btn)
        axis_btn_row.addWidget(reset_axis_btn)
        axis_form.addRow(axis_btn_row)
        tabs.addTab(axis_tab, "Axis")

        # Tab 2: Spec Limits Editor
        spec_tab = QWidget()
        spec_layout = QVBoxLayout(spec_tab)
        self._spec_table = QTableWidget(0, 4)
        self._spec_table.setHorizontalHeaderLabels(["Column", "LSL", "Target", "USL"])
        self._spec_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        spec_layout.addWidget(self._spec_table, 1)
        apply_spec_btn = QPushButton("Apply Spec Limits")
        apply_spec_btn.clicked.connect(self._apply_spec_edits)
        spec_layout.addWidget(apply_spec_btn)
        tabs.addTab(spec_tab, "Specs")

        # Tab 3: Fail SN Panel
        fail_tab = QWidget()
        fail_layout = QVBoxLayout(fail_tab)
        self._fail_search = QLineEdit()
        self._fail_search.setPlaceholderText("Search Fail SN...")
        self._fail_search.textChanged.connect(self._refresh_fail_sn_panel)
        fail_layout.addWidget(self._fail_search)

        chk_row = QHBoxLayout()
        self._chk_hl_fails = QCheckBox("Highlight Fails")
        self._chk_hl_fails.setChecked(True)
        self._chk_hl_fails.toggled.connect(self._on_fail_toggle)
        self._chk_fail_only = QCheckBox("Fail Only")
        self._chk_fail_only.setChecked(False)
        self._chk_fail_only.toggled.connect(self._on_fail_toggle)
        chk_row.addWidget(self._chk_hl_fails)
        chk_row.addWidget(self._chk_fail_only)
        fail_layout.addLayout(chk_row)

        self._fail_list = QListWidget()
        self._fail_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._fail_list.itemSelectionChanged.connect(self._on_fail_sn_selected)
        fail_layout.addWidget(self._fail_list, 1)

        clear_sel_btn = QPushButton("Clear Selection")
        clear_sel_btn.clicked.connect(lambda: self._model.set_selected_rows(set()))
        fail_layout.addWidget(clear_sel_btn)
        tabs.addTab(fail_tab, "Fail SNs")

        # Tab 4: Vendor Commonality Drawer
        vendor_tab = QWidget()
        vendor_layout = QVBoxLayout(vendor_tab)
        v_row = QHBoxLayout()
        v_row.addWidget(QLabel("Vendor Col:"))
        self._vendor_col_combo = QComboBox()
        self._vendor_col_combo.currentTextChanged.connect(self._refresh_vendor_commonality)
        v_row.addWidget(self._vendor_col_combo, 1)
        vendor_layout.addLayout(v_row)

        self._vendor_table = QTableWidget(0, 5)
        self._vendor_table.setHorizontalHeaderLabels(["Group", "Pass", "Fail", "Fail %", "Total"])
        self._vendor_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        vendor_layout.addWidget(self._vendor_table, 1)
        tabs.addTab(vendor_tab, "Vendor")

        layout.addWidget(tabs, 1)
        return drawer

    # ------------------------------------------------------------------
    # Population & Event Handlers
    # ------------------------------------------------------------------

    def _populate_columns(self) -> None:
        self._columns_list.clear()
        self._vendor_col_combo.blockSignals(True)
        self._vendor_col_combo.clear()
        self._vendor_col_combo.addItem("(Auto)")
        for col in self._model.df.columns:
            col_name = str(col)
            col_type = self._model.column_types.get(col_name, "Character")
            item = QListWidgetItem(_make_column_type_icon(col_type), col_name)
            item.setData(Qt.ItemDataRole.UserRole, col_name)
            self._columns_list.addItem(item)
            if col_type != "Numeric":
                self._vendor_col_combo.addItem(col_name)
        self._vendor_col_combo.blockSignals(False)
        self._filter_columns_list(self._col_search.text())

    def _filter_columns_list(self, text: str) -> None:
        query = text.strip().lower()
        for i in range(self._columns_list.count()):
            item = self._columns_list.item(i)
            col_name = str(item.data(Qt.ItemDataRole.UserRole) or item.text())
            item.setHidden(bool(query) and query not in col_name.lower())

    def _quick_assign_selected(self, zone_name: str) -> None:
        item = self._columns_list.currentItem()
        if item is None:
            return
        col_name = str(item.data(Qt.ItemDataRole.UserRole) or item.text())
        self.assign_zone(zone_name, col_name)

    def _on_assign_requested(self, zone_name: str, col_name: str) -> None:
        self.assign_zone(zone_name, col_name)

    def _on_zone_dropped(self, target_zone: str, col_name: str, src_zone: str) -> None:
        if src_zone and src_zone in self._zones and src_zone != target_zone:
            old_target_col = self._zones.get(target_zone)
            self.set_zones({target_zone: col_name, src_zone: old_target_col})
        else:
            self.assign_zone(target_zone, col_name)

    def _on_zone_cleared(self, zone_name: str) -> None:
        self.assign_zone(zone_name, None)

    def _refresh_page_selector(self) -> None:
        page_col = self._zones.get("Page")
        self._page_selector.blockSignals(True)
        self._page_selector.clear()
        if page_col and page_col in self._model.df.columns:
            vals = self._model.df[page_col].dropna().astype(str).unique().tolist()
            self._page_selector.addItem("All Pages", "__ALL__")
            for v in vals:
                self._page_selector.addItem(v, v)
            self._page_selector.setVisible(True)
            self._page_filter_value = "__ALL__"
        else:
            self._page_selector.setVisible(False)
            self._page_filter_value = "__ALL__"
        self._page_selector.blockSignals(False)

    def _on_page_changed(self, _text: str) -> None:
        data = self._page_selector.currentData()
        self._page_filter_value = data if data is not None else "__ALL__"
        self.render_graph()

    def _on_drawer_toggled(self, checked: bool) -> None:
        if not self._done_mode:
            self._inspector_drawer.setVisible(checked)

    def _on_done_toggled(self, checked: bool) -> None:
        self._done_mode = checked
        self._apply_done_mode_visibility()

    def _apply_done_mode_visibility(self) -> None:
        editing = not self._done_mode
        self._left_panel.setVisible(editing)
        self._palette_container.setVisible(editing)
        self._clear_zones_btn.setVisible(editing)
        self._drawer_toggle_btn.setVisible(editing)
        self._top_zones_bar.setVisible(editing)
        self._y_zone.setVisible(editing)
        self._right_zones_bar.setVisible(editing)
        self._x_zone.setVisible(editing)
        self._inspector_drawer.setVisible(editing and self._drawer_toggle_btn.isChecked())
        self._done_btn.setText("Edit" if self._done_mode else "Done")

    def _toggle_theme(self) -> None:
        new_theme = "dark" if self._theme == "light" else "light"
        self._theme = set_app_theme(new_theme)
        self._style_opts.theme = self._theme
        self._theme_btn.setText("Dark" if self._theme == "light" else "Light")
        self.render_graph()

    def _apply_axis_inputs(self) -> None:
        def _parse_opt(line_edit: QLineEdit) -> float | None:
            txt = line_edit.text().strip()
            if not txt:
                return None
            try:
                return float(txt)
            except ValueError:
                return None

        self._style_opts.y_min = _parse_opt(self._y_min_edit)
        self._style_opts.y_max = _parse_opt(self._y_max_edit)
        step = _parse_opt(self._y_step_edit)
        self._style_opts.y_major_step = step if (step is not None and step > 0) else None
        self._style_opts.y_minor_ticks = int(self._y_minor_spin.value())
        self._style_opts.x_min = _parse_opt(self._x_min_edit)
        self._style_opts.x_max = _parse_opt(self._x_max_edit)
        self.render_graph()

    def _reset_axis_inputs(self) -> None:
        for le in (self._y_min_edit, self._y_max_edit, self._y_step_edit, self._x_min_edit, self._x_max_edit):
            le.clear()
        self._y_minor_spin.setValue(0)
        self._style_opts.y_min = None
        self._style_opts.y_max = None
        self._style_opts.y_major_step = None
        self._style_opts.y_minor_ticks = 0
        self._style_opts.x_min = None
        self._style_opts.x_max = None
        self.render_graph()

    def _populate_spec_editor(self) -> None:
        cols = sorted(set(self._model.specs_by_col.keys()) | set(self._model.numeric_columns()))
        self._spec_table.setRowCount(len(cols))
        for r, col in enumerate(cols):
            lsl, target, usl = _extract_spec_bounds(self._model.specs_by_col.get(col))
            name_item = QTableWidgetItem(col)
            name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self._spec_table.setItem(r, 0, name_item)
            self._spec_table.setItem(r, 1, QTableWidgetItem("" if lsl is None else f"{lsl:g}"))
            self._spec_table.setItem(r, 2, QTableWidgetItem("" if target is None else f"{target:g}"))
            self._spec_table.setItem(r, 3, QTableWidgetItem("" if usl is None else f"{usl:g}"))

    def _apply_spec_edits(self) -> None:
        def _num(item: QTableWidgetItem | None) -> float | None:
            if item is None:
                return None
            txt = item.text().strip()
            if not txt:
                return None
            try:
                return float(txt)
            except ValueError:
                return None

        for r in range(self._spec_table.rowCount()):
            col_item = self._spec_table.item(r, 0)
            if col_item is None:
                continue
            col = col_item.text().strip()
            lsl = _num(self._spec_table.item(r, 1))
            target = _num(self._spec_table.item(r, 2))
            usl = _num(self._spec_table.item(r, 3))
            if lsl is None and target is None and usl is None:
                self._model.specs_by_col.pop(col, None)
            else:
                self._model.specs_by_col[col] = {"LSL": lsl, "Target": target, "USL": usl}
        self._model.specsChanged.emit()

    def _on_fail_toggle(self) -> None:
        self._highlight_fails = self._chk_hl_fails.isChecked()
        self._show_fail_only = self._chk_fail_only.isChecked()
        self.render_graph()

    def _refresh_fail_sn_panel(self) -> None:
        self._fail_list.blockSignals(True)
        self._fail_list.clear()
        df = self._model.active_dataframe()
        sn_col = self._model.sn_column
        if not df.empty and sn_col and sn_col in df.columns:
            fail_mask = self._compute_context_fail_mask(df)
            query = self._fail_search.text().strip().lower()
            seen: set[str] = set()
            for sn_val in df.loc[fail_mask, sn_col]:
                if pd.isna(sn_val):
                    continue
                s = str(sn_val).strip()
                if not s or s in seen:
                    continue
                seen.add(s)
                if query and query not in s.lower():
                    continue
                self._fail_list.addItem(s)
        self._fail_list.blockSignals(False)

    def _on_fail_sn_selected(self) -> None:
        sns = {item.text() for item in self._fail_list.selectedItems()}
        self._updating_selection = True
        try:
            self._model.select_by_sn(sns)
        finally:
            self._updating_selection = False
        self.render_graph()

    def _refresh_vendor_commonality(self) -> None:
        df = self._model.active_dataframe()
        if df.empty:
            self._vendor_table.setRowCount(0)
            return

        vendor_col = self._vendor_col_combo.currentText()
        if vendor_col == "(Auto)" or vendor_col not in df.columns:
            vendor_col = (
                self._zones.get("Overlay")
                or self._zones.get("Group X")
                or self._zones.get("Color")
                or ""
            )
        if not vendor_col or vendor_col not in df.columns:
            char_cols = self._model.character_columns()
            vendor_col = char_cols[0] if char_cols else ""

        y_col = self._zones.get("Y")
        measure_cols = [y_col] if (y_col and y_col in df.columns) else self._model.numeric_columns()
        if not vendor_col or not measure_cols:
            self._vendor_table.setRowCount(0)
            return

        x_col = self._zones.get("X")
        specs = self._build_cosmetic_specs(df, measure_cols, x_col)
        summary_df = vendor_commonality_summary(df, measure_cols, vendor_col, specs=specs)
        self._vendor_table.setRowCount(len(summary_df))
        for r, row in summary_df.iterrows():
            vals = [
                str(row.iloc[0]),
                str(int(row["Pass N"])),
                str(int(row["Fail N"])),
                f"{float(row['Fail % of Total']):.1f}%",
                str(int(row["Total N"])),
            ]
            for c, val in enumerate(vals):
                self._vendor_table.setItem(r, c, QTableWidgetItem(val))

    def _on_model_selection_changed(self, _selected: object) -> None:
        if self._updating_selection:
            return
        self.render_graph()

    def _on_model_rows_changed(self) -> None:
        self._refresh_fail_sn_panel()
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()
        self.render_graph()

    def _on_model_specs_changed(self) -> None:
        self._populate_spec_editor()
        self._refresh_fail_sn_panel()
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()
        self.render_graph()

    def _on_model_data_changed(self) -> None:
        self._populate_columns()
        self._populate_spec_editor()
        self._refresh_page_selector()
        self._refresh_fail_sn_panel()
        self._refresh_fail_sn_panel()
        self._refresh_vendor_commonality()
        self.render_graph()

    # ------------------------------------------------------------------
    # Spec & Fail Helpers
    # ------------------------------------------------------------------

    def _resolve_active_spec_mode(
        self, df: pd.DataFrame, x_col: str | None, y_col: str | None
    ) -> tuple[str, dict[str, tuple[float | None, float | None, float | None]]]:
        """Return ('multi', {x_cat: (lsl, target, usl)}) or ('single', {y_col: (lsl, target, usl)}) or ('none', {})."""
        if x_col and y_col and x_col in df.columns:
            x_vals = df[x_col].dropna().astype(str).unique().tolist()
            multi_map: dict[str, tuple[float | None, float | None, float | None]] = {}
            for xv in x_vals:
                if xv in self._model.specs_by_col:
                    bounds = _extract_spec_bounds(self._model.specs_by_col[xv])
                    if any(b is not None for b in bounds):
                        multi_map[xv] = bounds
            if multi_map:
                return "multi", multi_map

        if y_col and y_col in self._model.specs_by_col:
            bounds = _extract_spec_bounds(self._model.specs_by_col[y_col])
            if any(b is not None for b in bounds):
                return "single", {y_col: bounds}

        return "none", {}

    def _compute_context_fail_mask(self, df: pd.DataFrame) -> pd.Series:
        """Compute out-of-spec boolean mask aligned to df.index."""
        mask = pd.Series(False, index=df.index, dtype=bool)
        y_col = self._zones.get("Y")
        x_col = self._zones.get("X")
        mode, spec_map = self._resolve_active_spec_mode(df, x_col, y_col)
        if mode == "single" and y_col and y_col in df.columns:
            lsl, _, usl = spec_map[y_col]
            vals = pd.to_numeric(df[y_col], errors="coerce")
            if lsl is not None:
                mask |= vals.notna() & (vals < lsl)
            if usl is not None:
                mask |= vals.notna() & (vals > usl)
            return mask
        if mode == "multi" and x_col and y_col and x_col in df.columns and y_col in df.columns:
            vals = pd.to_numeric(df[y_col], errors="coerce")
            x_str = df[x_col].astype(str)
            for xv, (lsl, _, usl) in spec_map.items():
                sub = x_str == xv
                if lsl is not None:
                    mask |= sub & vals.notna() & (vals < lsl)
                if usl is not None:
                    mask |= sub & vals.notna() & (vals > usl)
            return mask

        # Fallback: model-wide fail mask sliced to df.index
        full_mask = self._model.compute_fail_mask()
        if len(full_mask) == len(self._model.df):
            return pd.Series(full_mask, index=self._model.df.index).reindex(df.index, fill_value=False)
        return mask

    def _build_cosmetic_specs(
        self, df: pd.DataFrame, cols: list[str], x_col: str | None
    ) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        for idx, c in enumerate(cols):
            if c in self._model.specs_by_col:
                lsl, target, usl = _extract_spec_bounds(self._model.specs_by_col[c])
                specs.append({"start_index": idx, "end_index": idx, "LSL": lsl, "Target": target, "USL": usl})
        return specs

    # ------------------------------------------------------------------
    # Core Graph Rendering
    # ------------------------------------------------------------------

    def render_graph(self) -> None:
        """Render the current zone configuration and active element layers onto the Matplotlib canvas."""
        configure_matplotlib_fonts(self._lang)
        tc = _theme_colors(self._theme)
        self.figure.clear()
        self.figure.patch.set_facecolor(tc["fig_bg"])
        self._selectors.clear()
        self._axes_point_records.clear()
        self._artist_row_map.clear()
        self._last_rendered_axes.clear()

        x_col = self._zones.get("X")
        y_col = self._zones.get("Y")
        gx_col = self._zones.get("Group X")
        gy_col = self._zones.get("Group Y")
        ovl_col = self._zones.get("Overlay")
        col_col = self._zones.get("Color")
        wrap_col = self._zones.get("Wrap")
        page_col = self._zones.get("Page")
        elements = self.get_active_elements()

        if not y_col and not x_col:
            ax = self.figure.add_subplot(111)
            ax.set_facecolor(tc["ax_bg"])
            ax.text(
                0.5,
                0.5,
                "Drag columns into X / Y drop zones to build a graph",
                ha="center",
                va="center",
                fontsize=12,
                color=tc["muted"],
                transform=ax.transAxes,
            )
            ax.set_xticks([])
            ax.set_yticks([])
            self.canvas.draw_idle()
            return

        # Active (non-excluded) DataFrame preserving original row indices
        df = self._model.active_dataframe()
        if page_col and page_col in df.columns and self._page_filter_value != "__ALL__":
            df = df[df[page_col].astype(str) == self._page_filter_value]

        if self._show_fail_only and not df.empty:
            f_mask = self._compute_context_fail_mask(df)
            df = df[f_mask]

        if df.empty:
            ax = self.figure.add_subplot(111)
            ax.set_facecolor(tc["ax_bg"])
            ax.text(0.5, 0.5, "No rows to display", ha="center", va="center", color=tc["muted"], transform=ax.transAxes)
            self.canvas.draw_idle()
            return

        # Resolve facet grid
        panels = self._build_facet_panels(df, gx_col, gy_col, wrap_col)
        n_rows, n_cols, panel_list = panels

        axes_grid = self.figure.subplots(n_rows, n_cols, squeeze=False, sharex=False, sharey=True)
        for r in range(n_rows):
            for c in range(n_cols):
                idx = r * n_cols + c
                ax = axes_grid[r, c]
                if idx >= len(panel_list):
                    ax.set_visible(False)
                    continue
                panel_title, sub_df = panel_list[idx]
                self._render_panel(
                    ax,
                    sub_df,
                    full_df=df,
                    x_col=x_col,
                    y_col=y_col,
                    ovl_col=ovl_col,
                    col_col=col_col,
                    elements=elements,
                    panel_title=panel_title,
                    n_cols_grid=n_cols,
                    tc=tc,
                )
                self._last_rendered_axes.append(ax)
                selector = RectangleSelector(
                    ax,
                    lambda eclick, erelease, target_ax=ax: self._on_brush_select(eclick, erelease, target_ax),
                    useblit=True,
                    button=[1],
                    minspanx=4,
                    minspany=4,
                    spancoords="pixels",
                    interactive=False,
                )
                self._selectors.append(selector)

        self.figure.tight_layout(pad=1.2)
        self.canvas.draw_idle()

        sel_count = len(self._model.selected_rows)
        self.statusBar().showMessage(
            f"Rows: {len(df)} | Selected: {sel_count} | Elements: {', '.join(elements) if elements else 'None'}"
        )

    def _build_facet_panels(
        self,
        df: pd.DataFrame,
        gx_col: str | None,
        gy_col: str | None,
        wrap_col: str | None,
    ) -> tuple[int, int, list[tuple[str, pd.DataFrame]]]:
        if gx_col and gx_col in df.columns and gy_col and gy_col in df.columns:
            gx_vals = df[gx_col].fillna("(blank)").astype(str).unique().tolist()
            gy_vals = df[gy_col].fillna("(blank)").astype(str).unique().tolist()
            panels: list[tuple[str, pd.DataFrame]] = []
            for yv in gy_vals:
                for xv in gx_vals:
                    sub = df[(df[gx_col].fillna("(blank)").astype(str) == xv) & (df[gy_col].fillna("(blank)").astype(str) == yv)]
                    panels.append((f"{gy_col}={yv} | {gx_col}={xv}", sub))
            return len(gy_vals), len(gx_vals), panels

        if gx_col and gx_col in df.columns:
            vals = df[gx_col].fillna("(blank)").astype(str).unique().tolist()
            panels = [(f"{gx_col}={v}", df[df[gx_col].fillna("(blank)").astype(str) == v]) for v in vals]
            return 1, max(1, len(panels)), panels

        if gy_col and gy_col in df.columns:
            vals = df[gy_col].fillna("(blank)").astype(str).unique().tolist()
            panels = [(f"{gy_col}={v}", df[df[gy_col].fillna("(blank)").astype(str) == v]) for v in vals]
            return max(1, len(panels)), 1, panels

        if wrap_col and wrap_col in df.columns:
            vals = df[wrap_col].fillna("(blank)").astype(str).unique().tolist()
            panels = [(f"{wrap_col}={v}", df[df[wrap_col].fillna("(blank)").astype(str) == v]) for v in vals]
            n_cols = max(1, int(np.ceil(np.sqrt(len(panels)))))
            n_rows = max(1, int(np.ceil(len(panels) / n_cols)))
            return n_rows, n_cols, panels

        return 1, 1, [("", df)]

    def _render_panel(
        self,
        ax,
        sub_df: pd.DataFrame,
        *,
        full_df: pd.DataFrame,
        x_col: str | None,
        y_col: str | None,
        ovl_col: str | None,
        col_col: str | None,
        elements: list[str],
        panel_title: str,
        n_cols_grid: int,
        tc: dict[str, str],
    ) -> None:
        if panel_title:
            ax.set_title(panel_title, fontsize=10, fontweight="bold", color=tc["text"])

        if sub_df.empty:
            ax.text(0.5, 0.5, "No data", ha="center", va="center", color=tc["muted"], transform=ax.transAxes)
            _apply_axis_style(ax, self._style_opts, apply_limits=True)
            return

        # Histogram-only or X-only histogram
        if "Histogram" in elements and not y_col and x_col:
            vals = pd.to_numeric(sub_df[x_col], errors="coerce").dropna()
            ax.hist(vals.to_numpy(), bins="auto", color="#3b82f6", alpha=0.75, edgecolor=tc["fig_bg"])
            ax.set_xlabel(x_col, color=tc["text"])
            ax.set_ylabel("Count", color=tc["text"])
            _apply_axis_style(ax, self._style_opts, panel_values=vals.to_numpy(), apply_limits=True)
            return

        if not y_col or y_col not in sub_df.columns:
            # X only count bar
            if x_col and x_col in sub_df.columns:
                counts = sub_df[x_col].fillna("(blank)").astype(str).value_counts()
                xs = np.arange(len(counts))
                ax.bar(xs, counts.to_numpy(), color="#3b82f6", alpha=0.8)
                ax.set_xticks(xs)
                ax.set_xticklabels(counts.index.tolist(), rotation=25, ha="right", fontsize=8)
                ax.set_xlabel(x_col, color=tc["text"])
                ax.set_ylabel("Count", color=tc["text"])
            _apply_axis_style(ax, self._style_opts, apply_limits=True)
            return

        y_vals = pd.to_numeric(sub_df[y_col], errors="coerce")
        valid_mask = y_vals.notna()
        plot_df = sub_df.loc[valid_mask].copy()
        if plot_df.empty:
            _apply_axis_style(ax, self._style_opts, apply_limits=True)
            return

        y_arr = pd.to_numeric(plot_df[y_col], errors="coerce").to_numpy(dtype=float)

        # Determine X coordinates (numeric vs categorical)
        is_x_numeric = False
        x_categories: list[str] = []
        if x_col and x_col in plot_df.columns:
            is_x_numeric = self._model.column_types.get(x_col) == "Numeric"
            if is_x_numeric:
                x_num = pd.to_numeric(plot_df[x_col], errors="coerce")
                num_valid = x_num.notna()
                plot_df = plot_df.loc[num_valid].copy()
                y_arr = pd.to_numeric(plot_df[y_col], errors="coerce").to_numpy(dtype=float)
                x_arr = x_num.loc[num_valid].to_numpy(dtype=float)
            else:
                # Preserve category order from full_df so facets align
                full_cats = full_df[x_col].fillna("(blank)").astype(str).unique().tolist()
                cat_to_idx = {cat: i for i, cat in enumerate(full_cats)}
                x_categories = full_cats
                x_arr = plot_df[x_col].fillna("(blank)").astype(str).map(cat_to_idx).to_numpy(dtype=float)
        else:
            x_categories = [y_col]
            x_arr = np.zeros(len(plot_df), dtype=float)

        row_indices = plot_df.index.to_numpy(dtype=int)
        selected_set = self._model.selected_rows
        has_selection = bool(selected_set)
        is_sel = np.array([int(r) in selected_set for r in row_indices], dtype=bool)
        fail_mask = self._compute_context_fail_mask(plot_df).to_numpy(dtype=bool)

        # Store point records for box brush selection
        self._axes_point_records[ax] = [
            (float(x_arr[i]), float(y_arr[i]), int(row_indices[i])) for i in range(len(row_indices))
        ]

        # Color / Overlay grouping
        group_col = ovl_col or col_col
        if group_col and group_col in plot_df.columns:
            group_vals = plot_df[group_col].fillna("(blank)").astype(str).to_numpy()
            unique_groups = list(dict.fromkeys(group_vals.tolist()))
        else:
            group_vals = np.array(["All"] * len(plot_df), dtype=object)
            unique_groups = ["All"]

        group_color_map = {g: _PALETTE_COLORS[i % len(_PALETTE_COLORS)] for i, g in enumerate(unique_groups)}

        # 1. Heatmap
        if "Heatmap" in elements:
            if len(x_arr) > 1 and len(y_arr) > 1:
                hb = ax.hexbin(x_arr, y_arr, gridsize=18, cmap="YlGnBu", mincnt=1, alpha=0.75, zorder=1)
                _ = hb

        # 2. Histogram (horizontal on Y if Y-only, or 2D/overlay)
        if "Histogram" in elements and not x_col:
            ax.hist(y_arr, bins="auto", orientation="horizontal", color="#3b82f6", alpha=0.65, edgecolor=tc["fig_bg"], zorder=2)

        # 3. Box Plot
        if "Box Plot" in elements:
            if is_x_numeric:
                bp = ax.boxplot([y_arr], positions=[float(np.median(x_arr))], widths=max(0.2, (np.ptp(x_arr) or 1.0) * 0.08), patch_artist=True, zorder=3)
                for box in bp["boxes"]:
                    box.set_facecolor("#93c5fd")
                    box.set_alpha(0.45)
            else:
                pos_list: list[float] = []
                data_list: list[np.ndarray] = []
                for idx_cat in range(len(x_categories)):
                    vals_cat = y_arr[x_arr == idx_cat]
                    if vals_cat.size > 0:
                        pos_list.append(float(idx_cat))
                        data_list.append(vals_cat)
                if data_list:
                    bp = ax.boxplot(data_list, positions=pos_list, widths=0.45, patch_artist=True, showfliers=False, zorder=3)
                    for box in bp["boxes"]:
                        box.set_facecolor("#93c5fd")
                        box.set_edgecolor("#2563eb")
                        box.set_alpha(0.38)
                    for med in bp["medians"]:
                        med.set_color("#1d4ed8")
                        med.set_linewidth(1.6)

        # 4. Bar
        if "Bar" in elements and not is_x_numeric:
            n_g = max(1, len(unique_groups))
            bar_w = 0.72 / n_g
            for g_i, grp in enumerate(unique_groups):
                g_mask = group_vals == grp
                means = [
                    float(np.mean(y_arr[(x_arr == c_i) & g_mask])) if np.any((x_arr == c_i) & g_mask) else np.nan
                    for c_i in range(len(x_categories))
                ]
                xs_bar = np.arange(len(x_categories)) + (g_i - (n_g - 1) / 2.0) * bar_w
                valid_b = np.isfinite(means)
                if np.any(valid_b):
                    ax.bar(
                        xs_bar[valid_b],
                        np.array(means)[valid_b],
                        width=bar_w * 0.92,
                        color=group_color_map[grp],
                        alpha=0.55 if has_selection else 0.75,
                        label=grp if grp != "All" else None,
                        zorder=2,
                    )

        # 5. Line (mean line per group)
        if "Line" in elements:
            for grp in unique_groups:
                g_mask = group_vals == grp
                if is_x_numeric:
                    order = np.argsort(x_arr[g_mask])
                    lx = x_arr[g_mask][order]
                    ly = y_arr[g_mask][order]
                    l_rows = row_indices[g_mask][order].tolist()
                else:
                    lx_list, ly_list, l_rows = [], [], []
                    for c_i in range(len(x_categories)):
                        cmask = g_mask & (x_arr == c_i)
                        if np.any(cmask):
                            lx_list.append(float(c_i))
                            ly_list.append(float(np.mean(y_arr[cmask])))
                            l_rows.extend(row_indices[cmask].tolist())
                    lx = np.array(lx_list, dtype=float)
                    ly = np.array(ly_list, dtype=float)
                if len(lx) > 0:
                    line_alpha = 0.35 if has_selection else 0.88
                    line_obj, = ax.plot(
                        lx,
                        ly,
                        color=group_color_map[grp],
                        linewidth=1.8,
                        alpha=line_alpha,
                        label=grp if grp != "All" else None,
                        picker=5,
                        zorder=4,
                    )
                    self._artist_row_map[line_obj] = l_rows

        # 6. Smoother (moving average / rolling mean)
        if "Smoother" in elements and len(x_arr) >= 3:
            order = np.argsort(x_arr)
            sx = x_arr[order]
            sy = y_arr[order]
            win = max(3, min(15, len(sx) // 5))
            smooth_y = pd.Series(sy).rolling(window=win, center=True, min_periods=1).mean().to_numpy()
            ax.plot(sx, smooth_y, color="#0d9488", linewidth=2.2, linestyle="-", alpha=0.85, label="Smoother", zorder=5)

        # 7. Line of Fit (linear regression)
        if "Line of Fit" in elements and len(x_arr) >= 2 and np.ptp(x_arr) > 0:
            slope, intercept = np.polyfit(x_arr, y_arr, 1)
            fx = np.array([float(np.min(x_arr)), float(np.max(x_arr))])
            fy = slope * fx + intercept
            ax.plot(fx, fy, color="#7c3aed", linewidth=2.0, linestyle="--", label=f"Fit (y={slope:.3g}x+{intercept:.3g})", zorder=5)

        # 8. Points (with 2-way selection highlighting + fail coloring)
        if "Points" in elements:
            rng = np.random.default_rng(42)
            jitter = np.zeros_like(x_arr) if is_x_numeric else rng.uniform(-0.14, 0.14, size=len(x_arr))
            px = x_arr + jitter

            for grp in unique_groups:
                g_mask = group_vals == grp
                base_c = group_color_map[grp]

                # Normal / unselected points
                unsel_mask = g_mask & (~is_sel)
                if np.any(unsel_mask):
                    pt_colors = [
                        "#dc2626" if (self._highlight_fails and fail_mask[i] and grp == "All") else base_c
                        for i in np.where(unsel_mask)[0]
                    ]
                    sc = ax.scatter(
                        px[unsel_mask],
                        y_arr[unsel_mask],
                        c=pt_colors,
                        s=26,
                        alpha=0.18 if has_selection else 0.78,
                        edgecolors="none",
                        picker=5,
                        label=grp if (grp != "All" and "Line" not in elements and "Bar" not in elements) else None,
                        zorder=6,
                    )
                    self._artist_row_map[sc] = row_indices[unsel_mask].tolist()

                # Selected points (bright highlight color)
                sel_mask = g_mask & is_sel
                if np.any(sel_mask):
                    sc_sel = ax.scatter(
                        px[sel_mask],
                        y_arr[sel_mask],
                        c="#f59e0b",
                        s=64,
                        alpha=1.0,
                        edgecolors="#111827",
                        linewidths=1.0,
                        picker=5,
                        zorder=10,
                    )
                    self._artist_row_map[sc_sel] = row_indices[sel_mask].tolist()

        # 9. Spec Limits (Single Spec & Multi-Spec)
        self._draw_panel_specs(ax, plot_df, x_col, y_col, x_categories, is_x_numeric)

        # X-axis labels
        if not is_x_numeric and x_categories:
            ax.set_xticks(np.arange(len(x_categories)))
            ax.set_xticklabels(x_categories, rotation=25 if len(x_categories) > 5 else 0, ha="right" if len(x_categories) > 5 else "center", fontsize=8.5)
        ax.set_xlabel(x_col or "", color=tc["text"])
        ax.set_ylabel(y_col, color=tc["text"])

        # Apply axis style & limits
        _apply_axis_style(ax, self._style_opts, panel_values=y_arr, apply_limits=True)

        # 10. Caption Box (Per Factor) reusing _draw_top_per_factor_means
        if "Caption Box (Per Factor)" in elements and not is_x_numeric and x_categories:
            x_positions = np.arange(len(x_categories), dtype=float)
            series_rows: list[tuple[str, np.ndarray, str]] = []
            for grp in unique_groups[:5]:
                g_mask = group_vals == grp
                means = np.array(
                    [
                        float(np.mean(y_arr[(x_arr == c_i) & g_mask])) if np.any((x_arr == c_i) & g_mask) else np.nan
                        for c_i in range(len(x_categories))
                    ],
                    dtype=float,
                )
                lbl = grp if grp != "All" else "Mean"
                series_rows.append((lbl, means, group_color_map[grp]))
            locked_y = self._style_opts.y_min is not None or self._style_opts.y_max is not None
            _draw_top_per_factor_means(
                ax,
                x_positions,
                series_rows,
                tc=tc,
                n_cols_grid=n_cols_grid,
                locked_y=locked_y,
            )

        handles, labels = ax.get_legend_handles_labels()
        if handles:
            ax.legend(loc="best", fontsize=8, framealpha=0.85)

    def _draw_panel_specs(
        self,
        ax,
        plot_df: pd.DataFrame,
        x_col: str | None,
        y_col: str,
        x_categories: list[str],
        is_x_numeric: bool,
    ) -> None:
        mode, spec_map = self._resolve_active_spec_mode(plot_df, x_col, y_col)
        if mode == "single":
            lsl, target, usl = spec_map[y_col]
            if usl is not None:
                ax.axhline(usl, color="#dc2626", linestyle="--", linewidth=1.2, alpha=0.85, zorder=2)
                ax.text(1.005, usl, f"USL {usl:g}", transform=ax.get_yaxis_transform(), color="#dc2626", fontsize=7.5, va="center", clip_on=False)
            if target is not None:
                ax.axhline(target, color="#16a34a", linestyle=":", linewidth=1.1, alpha=0.85, zorder=2)
                ax.text(1.005, target, f"Tgt {target:g}", transform=ax.get_yaxis_transform(), color="#16a34a", fontsize=7.5, va="center", clip_on=False)
            if lsl is not None:
                ax.axhline(lsl, color="#dc2626", linestyle="--", linewidth=1.2, alpha=0.85, zorder=2)
                ax.text(1.005, lsl, f"LSL {lsl:g}", transform=ax.get_yaxis_transform(), color="#dc2626", fontsize=7.5, va="center", clip_on=False)
        elif mode == "multi" and not is_x_numeric and x_categories:
            for c_i, cat in enumerate(x_categories):
                if cat not in spec_map:
                    continue
                lsl, target, usl = spec_map[cat]
                x0, x1 = c_i - 0.42, c_i + 0.42
                if usl is not None:
                    ax.hlines(usl, x0, x1, colors="#dc2626", linestyles="--", linewidth=1.3, zorder=2)
                if target is not None:
                    ax.hlines(target, x0, x1, colors="#16a34a", linestyles=":", linewidth=1.1, zorder=2)
                if lsl is not None:
                    ax.hlines(lsl, x0, x1, colors="#dc2626", linestyles="--", linewidth=1.3, zorder=2)

    # ------------------------------------------------------------------
    # 2-Way Canvas Interaction (Pick + Box Brush)
    # ------------------------------------------------------------------

    def _on_pick(self, event) -> None:
        artist = event.artist
        rows = self._artist_row_map.get(artist)
        if not rows:
            return
        ind = getattr(event, "ind", None)
        if ind is not None and len(ind) > 0:
            picked = {rows[int(i)] for i in ind if 0 <= int(i) < len(rows)}
        else:
            picked = set(rows)
        if not picked:
            return
        self._apply_canvas_selection(picked, additive=bool(getattr(event.mouseevent, "key", None) in ("shift", "control")))

    def _on_canvas_click(self, event) -> None:
        # Clear selection on plain click in empty area if no artist was picked
        if event.inaxes is None or event.button != 1:
            return

    def _on_brush_select(self, eclick, erelease, target_ax) -> None:
        if eclick.xdata is None or erelease.xdata is None or eclick.ydata is None or erelease.ydata is None:
            return
        x_lo, x_hi = sorted((float(eclick.xdata), float(erelease.xdata)))
        y_lo, y_hi = sorted((float(eclick.ydata), float(erelease.ydata)))
        records = self._axes_point_records.get(target_ax, [])
        matched = {row_idx for (px, py, row_idx) in records if x_lo <= px <= x_hi and y_lo <= py <= y_hi}
        additive = bool(getattr(erelease, "key", None) in ("shift", "control"))
        self._apply_canvas_selection(matched, additive=additive)

    def _apply_canvas_selection(self, rows: set[int], *, additive: bool = False) -> None:
        new_sel = (set(self._model.selected_rows) | rows) if additive else set(rows)
        self._updating_selection = True
        try:
            self._model.set_selected_rows(new_sel)
        finally:
            self._updating_selection = False
        self.render_graph()

    # ------------------------------------------------------------------
    # Export (PNG / PDF / PPTX / Excel)
    # ------------------------------------------------------------------

    def _export_chart(self, fmt: str) -> None:
        ext_map = {
            "png": ("Export PNG", "PNG Image (*.png)", ".png"),
            "pdf": ("Export PDF", "PDF Document (*.pdf)", ".pdf"),
            "pptx": ("Export PowerPoint", "PowerPoint (*.pptx)", ".pptx"),
            "xlsx": ("Export Excel", "Excel Workbook (*.xlsx)", ".xlsx"),
        }
        title, filt, suffix = ext_map[fmt]
        path_str, _ = QFileDialog.getSaveFileName(self, title, f"graph_builder{suffix}", filt)
        if not path_str:
            return
        out_path = Path(path_str).with_suffix(suffix)

        try:
            if fmt == "png":
                self.figure.savefig(out_path, dpi=220, bbox_inches="tight", facecolor=self.figure.get_facecolor())
            elif fmt in ("pdf", "pptx"):
                df = self._model.active_dataframe()
                y_col = self._zones.get("Y")
                measure_cols = [y_col] if (y_col and y_col in df.columns) else self._model.numeric_columns()
                vendor_col = self._zones.get("Overlay") or self._zones.get("Group X") or ""
                summary = (
                    vendor_commonality_summary(df, measure_cols, vendor_col)
                    if (vendor_col and measure_cols)
                    else pd.DataFrame()
                )
                fail_mask = self._compute_context_fail_mask(df)
                total_cnt = int(len(df))
                fail_cnt = int(fail_mask.sum()) if total_cnt else 0
                pass_cnt = max(0, total_cnt - fail_cnt)
                yield_pct = (pass_cnt / total_cnt * 100.0) if total_cnt else np.nan
                y_vals = (
                    pd.to_numeric(df[y_col], errors="coerce").dropna()
                    if (y_col and y_col in df.columns)
                    else pd.Series(dtype=float)
                )
                overall = {
                    "Count": total_cnt,
                    "Pass": pass_cnt,
                    "Fail": fail_cnt,
                    "Yield %": yield_pct,
                    "Mean": float(y_vals.mean()) if not y_vals.empty else np.nan,
                    "Std Dev": float(y_vals.std(ddof=1)) if len(y_vals) > 1 else np.nan,
                    "Cpk": np.nan,
                    "Ppk": np.nan,
                }
                if fmt == "pdf":
                    export_pdf_report(out_path, {"Graph Builder": self.figure}, summary, overall, lang=self._lang)
                else:
                    export_pptx_report(out_path, {"Graph Builder": self.figure}, summary, overall)
            elif fmt == "xlsx":
                df = self._model.active_dataframe()
                fail_df = self._model.fail_summary_df()
                with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
                    df.to_excel(writer, sheet_name="Data", index=False)
                    if not fail_df.empty:
                        fail_df.to_excel(writer, sheet_name="Fail Summary", index=False)
            self.statusBar().showMessage(f"Exported to {out_path}")
        except Exception as exc:
            QMessageBox.warning(self, "Export Error", str(exc))
