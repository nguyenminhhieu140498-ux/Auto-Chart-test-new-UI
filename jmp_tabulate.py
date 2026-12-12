"""JMP-style interactive Tabulate pivot table window."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd
from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QColor, QDrag, QFont, QFontDatabase, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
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
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import DEFAULT_LANGUAGE
from jmp_icons import make_column_icon
from jmp_models import JMPDataTableModel, _extract_spec_bounds

JMP_COLUMN_MIME = "application/x-jmp-column"
JMP_STAT_MIME = "application/x-jmp-stat"

TABULATE_STATISTICS: tuple[str, ...] = (
    "N",
    "Mean",
    "Std Dev",
    "Min",
    "Max",
    "Range",
    "% of Total",
    "N Missing",
    "N Categories",
    "Sum",
    "Variance",
    "Std Err",
    "CV",
    "Median",
    "Q1",
    "Q3",
    "IQR",
    "Cp",
    "Cpk",
    "Column %",
    "Row %",
    "All",
)

_NUMERIC_STATS = frozenset({
    "Mean",
    "Std Dev",
    "Min",
    "Max",
    "Range",
    "N Missing",
    "Sum",
    "Variance",
    "Std Err",
    "CV",
    "Median",
    "Q1",
    "Q3",
    "IQR",
    "Cp",
    "Cpk",
})


class _DraggableColumnList(QListWidget):
    """Column list supporting drag-and-drop with application/x-jmp-column."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

    def startDrag(self, supportedActions: Qt.DropAction) -> None:  # noqa: N802
        item = self.currentItem()
        if item is None:
            return
        col_name = item.data(Qt.ItemDataRole.UserRole) or item.text()
        mime = QMimeData()
        mime.setData(JMP_COLUMN_MIME, str(col_name).encode("utf-8"))
        mime.setText(str(col_name))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class _DraggableStatList(QListWidget):
    """Statistics list supporting drag-and-drop with application/x-jmp-stat."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

    def startDrag(self, supportedActions: Qt.DropAction) -> None:  # noqa: N802
        item = self.currentItem()
        if item is None:
            return
        stat_name = item.text()
        mime = QMimeData()
        mime.setData(JMP_STAT_MIME, str(stat_name).encode("utf-8"))
        mime.setText(str(stat_name))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class _SingleColumnDropField(QLineEdit):
    """Single-column drop target for Freq, Weight, and Page Column."""

    changed = Signal()

    def __init__(self, placeholder: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column_name: str = ""
        self.setReadOnly(True)
        self.setAcceptDrops(True)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setStyleSheet(
            "_SingleColumnDropField { background: #ffffff; border: 1px solid #cbd5e1; "
            "border-radius: 3px; padding: 2px 6px; font-size: 11px; }"
        )
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def column_name(self) -> str:
        return self._column_name

    def set_column_name(self, name: str) -> None:
        clean = name.strip()
        if clean == self._column_name:
            return
        self._column_name = clean
        self.setText(clean)
        self.changed.emit()

    def clear_column(self) -> None:
        self.set_column_name("")

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        act_clear = QAction("Clear", self)
        act_clear.triggered.connect(self.clear_column)
        menu.addAction(act_clear)
        menu.exec(self.mapToGlobal(pos))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.clear_column()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(JMP_COLUMN_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if md.hasFormat(JMP_COLUMN_MIME):
            name = bytes(md.data(JMP_COLUMN_MIME)).decode("utf-8")
            self.set_column_name(name)
            event.acceptProposedAction()
        else:
            event.ignore()


class _TabulateDropZone(QFrame):
    """Drop zone for rows or columns accepting columns and statistics, with drag-out-to-delete and right-click clear."""

    changed = Signal()

    def __init__(self, placeholder: str, orientation: str = "vertical", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._placeholder = placeholder
        self._orientation = orientation
        self._entries: list[tuple[str, str]] = []
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "_TabulateDropZone { background: #ffffff; border: 1px dashed #94a3b8; border-radius: 3px; }"
        )
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(2)

        self.lbl_placeholder = QLabel(placeholder)
        self.lbl_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_placeholder.setStyleSheet("color: #64748b; font-size: 11px; border: none;")
        lay.addWidget(self.lbl_placeholder)

        self.list_widget = QListWidget()
        self.list_widget.setFlow(
            QListWidget.Flow.LeftToRight if orientation == "horizontal" else QListWidget.Flow.TopToBottom
        )
        self.list_widget.setWrapping(orientation == "horizontal")
        self.list_widget.setDragEnabled(True)
        self.list_widget.setMaximumHeight(68 if orientation == "horizontal" else 600)
        self.list_widget.setStyleSheet("QListWidget { border: none; background: transparent; font-size: 11px; }")
        self.list_widget.startDrag = self._start_item_drag  # type: ignore[method-assign]
        lay.addWidget(self.list_widget, 1)

        if orientation == "horizontal":
            self.setMinimumHeight(64)
            self.setMaximumHeight(84)
        else:
            self.setMinimumWidth(145)
            self.setMaximumWidth(210)

    def entries(self) -> list[tuple[str, str]]:
        return list(self._entries)

    def set_entries(self, entries: list[tuple[str, str]]) -> None:
        self._entries = list(entries)
        self._refresh_list()
        self.changed.emit()

    def clear_entries(self) -> None:
        if not self._entries:
            return
        self._entries.clear()
        self._refresh_list()
        self.changed.emit()

    def add_entry(self, kind: str, name: str) -> None:
        entry = (kind, name)
        if entry not in self._entries:
            self._entries.append(entry)
            self._refresh_list()
            self.changed.emit()

    def _refresh_list(self) -> None:
        self.list_widget.clear()
        for kind, name in self._entries:
            prefix = "[Stat] " if kind == "stat" else ""
            item = QListWidgetItem(f"{prefix}{name}")
            item.setData(Qt.ItemDataRole.UserRole, (kind, name))
            self.list_widget.addItem(item)
        self.lbl_placeholder.setVisible(len(self._entries) == 0)

    def _start_item_drag(self, supportedActions: Qt.DropAction) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        kind, name = item.data(Qt.ItemDataRole.UserRole)
        mime = QMimeData()
        mime_type = JMP_STAT_MIME if kind == "stat" else JMP_COLUMN_MIME
        mime.setData(mime_type, name.encode("utf-8"))
        mime.setText(name)
        drag = QDrag(self.list_widget)
        drag.setMimeData(mime)
        res = drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction)
        cursor_pos = self.mapFromGlobal(self.cursor().pos())
        if not self.rect().contains(cursor_pos) or res == Qt.DropAction.IgnoreAction:
            if (kind, name) in self._entries:
                self._entries.remove((kind, name))
                self._refresh_list()
                self.changed.emit()

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        act_clear = QAction("Clear", self)
        act_clear.triggered.connect(self.clear_entries)
        menu.addAction(act_clear)
        menu.exec(self.mapToGlobal(pos))

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if md.hasFormat(JMP_COLUMN_MIME) or md.hasFormat(JMP_STAT_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if md.hasFormat(JMP_COLUMN_MIME):
            name = bytes(md.data(JMP_COLUMN_MIME)).decode("utf-8")
            self.add_entry("col", name)
            event.acceptProposedAction()
        elif md.hasFormat(JMP_STAT_MIME):
            name = bytes(md.data(JMP_STAT_MIME)).decode("utf-8")
            self.add_entry("stat", name)
            event.acceptProposedAction()
        else:
            event.ignore()


class JMPTabulateWindow(QMainWindow):
    """JMP-style interactive Tabulate pivot window with Drag & Drop and resizable preview table."""

    def __init__(
        self,
        model: JMPDataTableModel,
        lang: str = DEFAULT_LANGUAGE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._lang = lang
        self._suppress_close_prompt = False
        self._current_df = pd.DataFrame()
        self._last_pivot_meta: dict[str, Any] | None = None
        self._history: list[tuple[list[tuple[str, str]], list[tuple[str, str]]]] = []

        self.setWindowTitle(f"{model.name} - Tabulate")
        self.resize(1100, 720)

        self._ensure_render_font()
        self._build_ui()
        self._populate_columns()

        self._model.dataChanged.connect(self._populate_columns)
        self._model.dataChanged.connect(self._recompute_table)
        self._model.specsChanged.connect(self._recompute_table)
        self._model.rowStatesChanged.connect(self._recompute_table)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        # ── Left Sidebar (Exact JMP Tabulate Control Panel) ─────────────
        self.sidebar = QWidget()
        self.sidebar.setMinimumWidth(295)
        side_lay = QVBoxLayout(self.sidebar)
        side_lay.setContentsMargins(4, 4, 4, 4)
        side_lay.setSpacing(6)

        # Header: ▾ Tabulate + Interactive table combo + instruction
        lbl_title = QLabel("▾ Tabulate")
        title_font = QFont(lbl_title.font())
        title_font.setBold(True)
        title_font.setPointSize(title_font.pointSize() + 1)
        lbl_title.setFont(title_font)
        side_lay.addWidget(lbl_title)

        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["Interactive table"])
        side_lay.addWidget(self.cmb_mode)

        lbl_instr = QLabel(
            "To use the interactive table, drag and drop columns or statistics into a drop zone."
        )
        lbl_instr.setWordWrap(True)
        lbl_instr.setStyleSheet("color: #475569; font-size: 11px;")
        side_lay.addWidget(lbl_instr)

        # Action buttons: Recall | Start Over | Done, plus Export Excel/CSV
        btn_row1 = QHBoxLayout()
        btn_row1.setSpacing(4)
        self.btn_recall = QPushButton("Recall")
        self.btn_start_over = QPushButton("Start Over")
        self.btn_done = QPushButton("Done")
        self.btn_recall.clicked.connect(self._on_recall)
        self.btn_start_over.clicked.connect(self._on_start_over)
        self.btn_done.clicked.connect(self._on_done)
        btn_row1.addWidget(self.btn_recall)
        btn_row1.addWidget(self.btn_start_over)
        btn_row1.addWidget(self.btn_done)
        side_lay.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        btn_row2.setSpacing(4)
        self.btn_export = QPushButton("Export Excel/CSV")
        self.btn_export.clicked.connect(self._export_table)
        btn_row2.addWidget(self.btn_export)

        self.btn_copy_image = QPushButton("Copy Table as Image")
        self.btn_copy_image.setToolTip("Copy the full Tabulate table as a high-DPI image to clipboard")
        self.btn_copy_image.clicked.connect(self._copy_table_image)
        btn_row2.addWidget(self.btn_copy_image)
        side_lay.addLayout(btn_row2)

        # Side-by-side: ▾ N Columns & Statistics
        lists_row = QHBoxLayout()
        lists_row.setSpacing(6)

        cols_panel = QFrame()
        cols_panel.setFrameShape(QFrame.Shape.StyledPanel)
        c_lay = QVBoxLayout(cols_panel)
        c_lay.setContentsMargins(4, 4, 4, 4)
        c_lay.setSpacing(4)
        self.lbl_columns_hdr = QLabel(f"▾ {len(self._model.df.columns)} Columns")
        self.lbl_columns_hdr.setStyleSheet("font-weight: bold; font-size: 11px;")
        c_lay.addWidget(self.lbl_columns_hdr)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search columns...")
        self.ed_search.textChanged.connect(self._populate_columns)
        c_lay.addWidget(self.ed_search)

        self.col_list = _DraggableColumnList()
        self.col_list.itemDoubleClicked.connect(self._on_col_double_clicked)
        c_lay.addWidget(self.col_list, 1)
        lists_row.addWidget(cols_panel, 3)

        stats_panel = QFrame()
        stats_panel.setFrameShape(QFrame.Shape.StyledPanel)
        s_lay = QVBoxLayout(stats_panel)
        s_lay.setContentsMargins(4, 4, 4, 4)
        s_lay.setSpacing(4)
        lbl_stats_hdr = QLabel("Statistics")
        lbl_stats_hdr.setStyleSheet("font-weight: bold; font-size: 11px;")
        s_lay.addWidget(lbl_stats_hdr)

        self.stat_list = _DraggableStatList()
        for stat in TABULATE_STATISTICS:
            self.stat_list.addItem(QListWidgetItem(stat))
        self.stat_list.itemDoubleClicked.connect(self._on_stat_double_clicked)
        s_lay.addWidget(self.stat_list, 1)
        lists_row.addWidget(stats_panel, 2)

        side_lay.addLayout(lists_row, 1)

        # Bottom Freq / Weight / Page Column drop fields
        roles_grid = QGridLayout()
        roles_grid.setContentsMargins(0, 2, 0, 2)
        roles_grid.setHorizontalSpacing(6)
        roles_grid.setVerticalSpacing(4)

        self.freq_drop = _SingleColumnDropField("Drop column")
        self.weight_drop = _SingleColumnDropField("Drop column")
        self.page_drop = _SingleColumnDropField("Drop column")
        self.freq_drop.changed.connect(self._recompute_table)
        self.weight_drop.changed.connect(self._recompute_table)
        self.page_drop.changed.connect(self._on_page_col_changed)

        for row_idx, (label_text, widget) in enumerate([
            ("Freq", self.freq_drop),
            ("Weight", self.weight_drop),
            ("Page Column", self.page_drop),
        ]):
            lbl = QLabel(label_text)
            lbl.setStyleSheet("font-size: 11px;")
            roles_grid.addWidget(lbl, row_idx, 0)
            roles_grid.addWidget(widget, row_idx, 1)
        side_lay.addLayout(roles_grid)

        # Bottom checkboxes
        self.chk_include_missing = QCheckBox("Include missing for grouping columns")
        self.chk_include_missing.setChecked(True)
        self.chk_order_by_count = QCheckBox("Order by count of grouping columns")
        self.chk_order_by_count.setChecked(False)
        self.chk_add_agg_stats = QCheckBox("Add Aggregate Statistics")
        self.chk_add_agg_stats.setChecked(True)

        for chk in (self.chk_include_missing, self.chk_order_by_count, self.chk_add_agg_stats):
            chk.setStyleSheet("font-size: 11px;")
            chk.toggled.connect(self._recompute_table)
            side_lay.addWidget(chk)

        splitter.addWidget(self.sidebar)

        # ── Right Pivot Area (2x2 JMP Drop Grid + Resizable Table) ──────
        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(4, 4, 4, 4)
        r_lay.setSpacing(6)

        # Optional Page filter bar (visible only when a Page Column is set)
        self._page_bar = QWidget()
        pb_lay = QHBoxLayout(self._page_bar)
        pb_lay.setContentsMargins(0, 0, 0, 0)
        pb_lay.setSpacing(6)
        self._lbl_page_name = QLabel("Page:")
        self._lbl_page_name.setStyleSheet("font-weight: bold; font-size: 11px;")
        self._cmb_page_value = QComboBox()
        self._cmb_page_value.currentIndexChanged.connect(self._recompute_table)
        pb_lay.addWidget(self._lbl_page_name)
        pb_lay.addWidget(self._cmb_page_value)
        pb_lay.addStretch(1)
        self._page_bar.setVisible(False)
        r_lay.addWidget(self._page_bar)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)

        # Top-left corner spacer in the 2x2 grid
        corner_spacer = QFrame()
        corner_spacer.setStyleSheet("background: transparent;")
        grid.addWidget(corner_spacer, 0, 0)

        # Top-right: Drop zone for columns
        self.col_drop_zone = _TabulateDropZone("Drop zone for columns", orientation="horizontal")
        self.col_drop_zone.changed.connect(self._on_zones_changed)
        grid.addWidget(self.col_drop_zone, 0, 1)

        # Bottom-left: Drop zone for rows
        self.row_drop_zone = _TabulateDropZone("Drop zone for rows", orientation="vertical")
        self.row_drop_zone.changed.connect(self._on_zones_changed)
        grid.addWidget(self.row_drop_zone, 1, 0)

        # Bottom-right: Stacked Resulting Cells placeholder (empty) vs Resizable QTableWidget
        self._result_stack = QStackedWidget()

        empty_cells = QFrame()
        empty_cells.setStyleSheet(
            "QFrame { background: #ffffff; border: 1px dashed #94a3b8; border-radius: 3px; }"
        )
        ec_lay = QVBoxLayout(empty_cells)
        lbl_res_empty = QLabel("Resulting Cells")
        lbl_res_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_res_empty.setStyleSheet("color: #64748b; font-size: 12px; border: none;")
        ec_lay.addWidget(lbl_res_empty)
        self._result_stack.addWidget(empty_cells)

        self.result_table = QTableWidget(0, 0)
        self.result_table.setStyleSheet(
            "QTableWidget { background: #ffffff; color: #0f172a; gridline-color: #cbd5e1; "
            "border: 1px solid #94a3b8; selection-background-color: #dbeafe; selection-color: #0f172a; }"
            "QHeaderView::section { background: #f8fafc; color: #64748b; border: 1px solid #e2e8f0; "
            "font-size: 10px; padding: 1px 4px; }"
        )
        h_hdr = self.result_table.horizontalHeader()
        v_hdr = self.result_table.verticalHeader()
        h_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        v_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        h_hdr.setSectionsMovable(False)
        v_hdr.setSectionsMovable(False)
        h_hdr.setStretchLastSection(False)
        h_hdr.setVisible(True)
        v_hdr.setVisible(True)
        h_hdr.setFixedHeight(18)
        v_hdr.setFixedWidth(28)
        self._result_stack.addWidget(self.result_table)

        grid.addWidget(self._result_stack, 1, 1)
        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 0)
        grid.setRowStretch(1, 1)

        r_lay.addLayout(grid, 1)
        splitter.addWidget(right)
        splitter.setSizes([315, 765])

    def _populate_columns(self) -> None:
        query = self.ed_search.text().strip().lower()
        self.lbl_columns_hdr.setText(f"▾ {len(self._model.df.columns)} Columns")
        self.col_list.clear()
        for col in self._model.df.columns:
            col_name = str(col)
            display_name = self._model.display_column_name(col_name)
            if query and query not in col_name.lower() and query not in display_name.lower():
                continue
            col_type = self._model.column_types.get(col_name, "Character")
            item = QListWidgetItem(make_column_icon(col_type), display_name)
            item.setData(Qt.ItemDataRole.UserRole, col_name)
            self.col_list.addItem(item)

    def _on_col_double_clicked(self, item: QListWidgetItem) -> None:
        col_name = item.data(Qt.ItemDataRole.UserRole) or item.text()
        self._push_history()
        self.row_drop_zone.add_entry("col", str(col_name))

    def _on_stat_double_clicked(self, item: QListWidgetItem) -> None:
        self._push_history()
        self.col_drop_zone.add_entry("stat", item.text())

    def _push_history(self) -> None:
        self._history.append((self.row_drop_zone.entries(), self.col_drop_zone.entries()))
        if len(self._history) > 20:
            self._history.pop(0)

    def _on_zones_changed(self) -> None:
        self._recompute_table()

    def _on_page_col_changed(self) -> None:
        page_col = self.page_drop.column_name()
        df = self._model.active_dataframe()
        self._cmb_page_value.blockSignals(True)
        self._cmb_page_value.clear()
        if page_col and page_col in df.columns:
            self._lbl_page_name.setText(f"Page ({page_col}):")
            self._cmb_page_value.addItem("All", None)
            vals = df[page_col].dropna().unique().tolist()
            for v in sorted(vals, key=str):
                self._cmb_page_value.addItem(str(v), v)
            self._page_bar.setVisible(True)
        else:
            self._page_bar.setVisible(False)
        self._cmb_page_value.blockSignals(False)
        self._recompute_table()

    def _on_recall(self) -> None:
        if not self._history:
            return
        rows, cols = self._history.pop()
        self.row_drop_zone.blockSignals(True)
        self.col_drop_zone.blockSignals(True)
        self.row_drop_zone.set_entries(rows)
        self.col_drop_zone.set_entries(cols)
        self.row_drop_zone.blockSignals(False)
        self.col_drop_zone.blockSignals(False)
        self._recompute_table()

    def _on_start_over(self) -> None:
        self._push_history()
        self.row_drop_zone.blockSignals(True)
        self.col_drop_zone.blockSignals(True)
        self.row_drop_zone.clear_entries()
        self.col_drop_zone.clear_entries()
        self.row_drop_zone.blockSignals(False)
        self.col_drop_zone.blockSignals(False)
        self.freq_drop.blockSignals(True)
        self.weight_drop.blockSignals(True)
        self.page_drop.blockSignals(True)
        self.freq_drop.clear_column()
        self.weight_drop.clear_column()
        self.page_drop.clear_column()
        self.freq_drop.blockSignals(False)
        self.weight_drop.blockSignals(False)
        self.page_drop.blockSignals(False)
        self._page_bar.setVisible(False)
        self._recompute_table()

    def _on_done(self) -> None:
        self.sidebar.setVisible(not self.sidebar.isVisible())

    def _compute_stat_value(
        self,
        stat: str,
        sub_df: pd.DataFrame,
        num_col: str | None,
        total_n: float,
        row_total: float,
        col_total: float,
        freq_col: str = "",
        weight_col: str = "",
    ) -> Any:
        if freq_col and freq_col in sub_df.columns:
            freq_vals = pd.to_numeric(sub_df[freq_col], errors="coerce").fillna(0.0)
            n = float(freq_vals.sum())
            if float(n).is_integer():
                n_disp: int | float = int(n)
            else:
                n_disp = n
        else:
            n = float(len(sub_df))
            n_disp = len(sub_df)

        if stat in ("N", "All"):
            if (
                stat == "N"
                and not (freq_col and freq_col in sub_df.columns)
                and num_col
                and num_col in sub_df.columns
                and num_col in self._model.numeric_columns()
            ):
                num_s = pd.to_numeric(sub_df[num_col], errors="coerce")
                return int(np.isfinite(num_s.to_numpy(dtype=float, na_value=np.nan)).sum())
            return n_disp
        if stat == "% of Total":
            return (n / total_n * 100.0) if total_n > 0 else 0.0
        if stat == "Row %":
            return (n / row_total * 100.0) if row_total > 0 else 0.0
        if stat == "Column %":
            return (n / col_total * 100.0) if col_total > 0 else 0.0

        if not num_col or num_col not in sub_df.columns:
            if stat == "N Categories":
                return len(sub_df)
            if stat == "N Missing":
                return 0
            return np.nan

        raw_series = sub_df[num_col]
        if stat == "N Categories":
            return int(raw_series.nunique(dropna=True))

        num_series = pd.to_numeric(raw_series, errors="coerce")
        finite_mask = np.isfinite(num_series.to_numpy(dtype=float, na_value=np.nan))
        if stat == "N Missing":
            return int((~finite_mask).sum())

        vals = num_series[finite_mask]
        if vals.empty:
            return np.nan

        if weight_col and weight_col in sub_df.columns:
            w = pd.to_numeric(sub_df.loc[vals.index, weight_col], errors="coerce").fillna(0.0)
            w_sum = float(w.sum())
            if w_sum > 0:
                w_mean = float((vals * w).sum() / w_sum)
                if stat == "Mean":
                    return w_mean
                if stat == "Sum":
                    return float((vals * w).sum())

        if stat == "Mean":
            return float(vals.mean())
        if stat == "Std Dev":
            return float(vals.std(ddof=1)) if len(vals) > 1 else np.nan
        if stat == "Variance":
            return float(vals.var(ddof=1)) if len(vals) > 1 else np.nan
        if stat == "Std Err":
            return float(vals.std(ddof=1) / np.sqrt(len(vals))) if len(vals) > 1 else np.nan
        if stat == "CV":
            mean_val = float(vals.mean())
            return float(vals.std(ddof=1) / mean_val * 100.0) if len(vals) > 1 and mean_val != 0 else np.nan
        if stat == "Min":
            return float(vals.min())
        if stat == "Max":
            return float(vals.max())
        if stat == "Range":
            return float(vals.max() - vals.min())
        if stat == "Sum":
            return float(vals.sum())
        if stat == "Median":
            return float(vals.median())
        if stat == "Q1":
            return float(vals.quantile(0.25))
        if stat == "Q3":
            return float(vals.quantile(0.75))
        if stat == "IQR":
            return float(vals.quantile(0.75) - vals.quantile(0.25))
        if stat in ("Cp", "Cpk"):
            if len(vals) <= 1:
                return np.nan
            std_val = float(vals.std(ddof=1))
            if not np.isfinite(std_val) or std_val <= 1e-15:
                return np.nan
            lsl, _tgt, usl = _extract_spec_bounds(self._model.specs_by_col.get(num_col))
            if stat == "Cp":
                if lsl is not None and usl is not None:
                    return float((usl - lsl) / (6.0 * std_val))
                return np.nan
            mean_val = float(vals.mean())
            cands: list[float] = []
            if usl is not None:
                cands.append((usl - mean_val) / (3.0 * std_val))
            if lsl is not None:
                cands.append((mean_val - lsl) / (3.0 * std_val))
            return float(min(cands)) if cands else np.nan
        return np.nan

    def _recompute_table(self) -> None:
        df = self._model.active_dataframe()
        page_col = self.page_drop.column_name()
        if page_col and page_col in df.columns and self._page_bar.isVisible():
            page_val = self._cmb_page_value.currentData()
            if page_val is not None:
                df = df[df[page_col] == page_val]

        row_entries = self.row_drop_zone.entries()
        col_entries = self.col_drop_zone.entries()

        if df.empty or (not row_entries and not col_entries):
            self._last_pivot_meta = None
            self._current_df = pd.DataFrame()
            self.result_table.clear()
            self.result_table.clearSpans()
            self.result_table.setRowCount(0)
            self.result_table.setColumnCount(0)
            self._result_stack.setCurrentIndex(0)
            return

        row_cols = [name for kind, name in row_entries if kind == "col" and name in df.columns]
        col_cols = [name for kind, name in col_entries if kind == "col" and name in df.columns]
        stats = [name for kind, name in (col_entries + row_entries) if kind == "stat"]
        if not stats:
            stats = ["N"]

        num_cols = self._model.numeric_columns()
        row_group_cols = [c for c in row_cols if c not in num_cols]
        col_group_cols = [c for c in col_cols if c not in num_cols]
        measure_cols = [c for c in (col_cols + row_cols) if c in num_cols]
        if not measure_cols and any(s in _NUMERIC_STATS for s in stats):
            measure_cols = num_cols[:1]

        if not row_group_cols and row_cols:
            row_group_cols = [row_cols[0]]
            if row_cols[0] in measure_cols:
                measure_cols.remove(row_cols[0])

        dropna = not self.chk_include_missing.isChecked()
        order_by_count = self.chk_order_by_count.isChecked()
        add_agg = self.chk_add_agg_stats.isChecked()
        freq_col = self.freq_drop.column_name()
        weight_col = self.weight_drop.column_name()

        if freq_col and freq_col in df.columns:
            total_n = float(pd.to_numeric(df[freq_col], errors="coerce").fillna(0.0).sum())
        else:
            total_n = float(len(df))

        if row_group_cols:
            row_groups = list(df.groupby(row_group_cols, dropna=dropna, sort=not order_by_count))
            if order_by_count:
                row_groups.sort(key=lambda pair: len(pair[1]), reverse=True)
        else:
            row_groups = [((), df)]

        if col_group_cols:
            col_groups = list(df.groupby(col_group_cols, dropna=dropna, sort=not order_by_count))
            if order_by_count:
                col_groups.sort(key=lambda pair: len(pair[1]), reverse=True)
        else:
            col_groups = [((), df)]

        target_measures: list[str | None] = list(measure_cols) if measure_cols else [None]
        col_group_banner = (" / ".join(col_group_cols),) if col_group_cols else ()
        col_leaves: list[tuple[tuple[str, ...], pd.DataFrame, str | None, str]] = []
        for c_key, c_df in col_groups:
            c_tuple = c_key if isinstance(c_key, tuple) else (c_key,)
            c_labels = tuple("Missing" if pd.isna(v) else str(v) for v in c_tuple)
            for m_col in target_measures:
                m_labels = (m_col,) if m_col is not None else ()
                for stat in stats:
                    header_tuple = col_group_banner + c_labels + m_labels + (stat,)
                    col_leaves.append((header_tuple, c_df, m_col, stat))

        def _group_n(g_df: pd.DataFrame) -> float:
            if freq_col and freq_col in g_df.columns:
                return float(pd.to_numeric(g_df[freq_col], errors="coerce").fillna(0.0).sum())
            return float(len(g_df))

        row_keys_list: list[tuple[str, ...]] = []
        data_matrix: list[list[Any]] = []
        for r_key, r_df in row_groups:
            r_tuple = r_key if isinstance(r_key, tuple) else (r_key,)
            r_labels = tuple("Missing" if pd.isna(v) else str(v) for v in r_tuple)
            row_keys_list.append(r_labels)
            row_total = _group_n(r_df)
            row_vals: list[Any] = []
            for _hdr, c_df, m_col, stat in col_leaves:
                sub_idx = r_df.index.intersection(c_df.index)
                sub_df = df.loc[sub_idx]
                col_total = _group_n(c_df)
                row_vals.append(
                    self._compute_stat_value(
                        stat, sub_df, m_col, total_n, row_total, col_total,
                        freq_col=freq_col, weight_col=weight_col,
                    )
                )
            data_matrix.append(row_vals)

        all_row_vals: list[Any] = []
        if add_agg:
            for _hdr, c_df, m_col, stat in col_leaves:
                col_total = _group_n(c_df)
                all_row_vals.append(
                    self._compute_stat_value(
                        stat, c_df, m_col, total_n, total_n, col_total,
                        freq_col=freq_col, weight_col=weight_col,
                    )
                )

        has_all = add_agg and len(col_leaves) > 0 and len(row_group_cols) > 0
        self._render_pivot_table(
            row_group_cols=row_group_cols,
            row_keys_list=row_keys_list,
            col_leaves=col_leaves,
            data_matrix=data_matrix,
            all_row_vals=all_row_vals,
            has_all_row=has_all,
        )

    @staticmethod
    def _format_cell_value(val: Any) -> str:
        if pd.isna(val):
            return ""
        if isinstance(val, (int, np.integer)):
            return str(int(val))
        if isinstance(val, (float, np.floating)):
            return f"{float(val):.4g}"
        return str(val)

    def _render_pivot_table(
        self,
        row_group_cols: list[str],
        row_keys_list: list[tuple[str, ...]],
        col_leaves: list[tuple[tuple[str, ...], pd.DataFrame, str | None, str]],
        data_matrix: list[list[Any]],
        all_row_vals: list[Any],
        has_all_row: bool = True,
    ) -> None:
        """Render multi-level merged column headers, grouped row keys, and an All summary bottom row."""
        self._result_stack.setCurrentIndex(1)

        n_row_cols = len(row_group_cols)
        n_data_cols = len(col_leaves)
        total_cols = n_row_cols + n_data_cols
        n_hdr_rows = len(col_leaves[0][0]) if col_leaves else 1
        n_data_rows = len(data_matrix)
        col_tuples = [hdr for hdr, _, _, _ in col_leaves]

        self._last_pivot_meta = {
            "row_group_cols": list(row_group_cols),
            "row_keys_list": list(row_keys_list),
            "col_tuples": list(col_tuples),
            "data_matrix": [list(r) for r in data_matrix],
            "all_row_vals": list(all_row_vals),
            "has_all_row": has_all_row,
        }

        # Build flat DataFrame for CSV export / inspection
        flat_cols = list(row_group_cols) + [" - ".join(hdr) for hdr in col_tuples]
        flat_records: list[list[Any]] = []
        for r_idx, vals in enumerate(data_matrix):
            keys = list(row_keys_list[r_idx]) if r_idx < len(row_keys_list) else []
            flat_records.append(keys + vals)
        if has_all_row:
            all_keys = (["All"] + [""] * max(0, n_row_cols - 1)) if n_row_cols > 0 else []
            flat_records.append(all_keys + all_row_vals)
        self._current_df = pd.DataFrame(flat_records, columns=flat_cols)

        self.result_table.clear()
        self.result_table.clearSpans()
        h_hdr = self.result_table.horizontalHeader()
        v_hdr = self.result_table.verticalHeader()
        h_hdr.setVisible(True)
        v_hdr.setVisible(True)
        h_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        v_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        h_hdr.setSectionsMovable(False)
        v_hdr.setSectionsMovable(False)

        total_rows = n_hdr_rows + n_data_rows + (1 if has_all_row else 0)
        self.result_table.setColumnCount(total_cols)
        self.result_table.setRowCount(total_rows)
        self.result_table.setHorizontalHeaderLabels(["" for _ in range(total_cols)])
        self.result_table.setVerticalHeaderLabels([str(i + 1) for i in range(total_rows)])

        hdr_bg = QColor("#e8edf3")
        hdr_fg = QColor("#1e293b")
        all_bg = QColor("#f1f5f9")
        bold_font = QFont(self.result_table.font())
        bold_font.setBold(True)

        # 1. Row-group column headers on the left (span vertically across header rows)
        for c in range(n_row_cols):
            item = QTableWidgetItem(row_group_cols[c])
            item.setFont(bold_font)
            item.setBackground(hdr_bg)
            item.setForeground(hdr_fg)
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.result_table.setItem(0, c, item)
            if n_hdr_rows > 1:
                self.result_table.setSpan(0, c, n_hdr_rows, 1)

        # 2. Multi-level merged column headers using setSpan
        for lvl in range(n_hdr_rows):
            c_idx = 0
            while c_idx < n_data_cols:
                prefix = col_tuples[c_idx][: lvl + 1]
                span_end = c_idx + 1
                while span_end < n_data_cols and col_tuples[span_end][: lvl + 1] == prefix:
                    span_end += 1
                span_len = span_end - c_idx
                item = QTableWidgetItem(col_tuples[c_idx][lvl])
                item.setFont(bold_font)
                item.setBackground(hdr_bg)
                item.setForeground(hdr_fg)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.result_table.setItem(lvl, n_row_cols + c_idx, item)
                if span_len > 1:
                    self.result_table.setSpan(lvl, n_row_cols + c_idx, 1, span_len)
                c_idx = span_end

        # 3. Data rows with grouped row headers (blanking repeated outer row keys)
        prev_keys: tuple[str, ...] | None = None
        for r_idx, vals in enumerate(data_matrix):
            tbl_row = n_hdr_rows + r_idx
            cur_keys = row_keys_list[r_idx] if r_idx < len(row_keys_list) else ()
            for c in range(n_row_cols):
                is_outer = c < n_row_cols - 1
                if is_outer and prev_keys is not None and cur_keys[: c + 1] == prev_keys[: c + 1]:
                    txt = ""
                else:
                    txt = cur_keys[c] if c < len(cur_keys) else ""
                item = QTableWidgetItem(txt)
                item.setFont(bold_font)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.result_table.setItem(tbl_row, c, item)
            prev_keys = cur_keys

            for c_idx, val in enumerate(vals):
                item = QTableWidgetItem(self._format_cell_value(val))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.result_table.setItem(tbl_row, n_row_cols + c_idx, item)

        # 4. "All" summary bottom row
        if has_all_row:
            all_row = n_hdr_rows + n_data_rows
            if n_row_cols > 0:
                all_lbl = QTableWidgetItem("All")
                all_lbl.setFont(bold_font)
                all_lbl.setBackground(all_bg)
                all_lbl.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                all_lbl.setFlags(all_lbl.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.result_table.setItem(all_row, 0, all_lbl)
                if n_row_cols > 1:
                    self.result_table.setSpan(all_row, 0, 1, n_row_cols)
            for c_idx, val in enumerate(all_row_vals):
                item = QTableWidgetItem(self._format_cell_value(val))
                item.setFont(bold_font)
                item.setBackground(all_bg)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.result_table.setItem(all_row, n_row_cols + c_idx, item)

        self.result_table.resizeColumnsToContents()
        self.result_table.resizeRowsToContents()
        for c in range(total_cols):
            self.result_table.setColumnWidth(c, max(self.result_table.columnWidth(c) + 14, 56))
        for r in range(total_rows):
            self.result_table.setRowHeight(r, max(self.result_table.rowHeight(r) + 4, 24))

    def _export_to_file(self, out_path: str | Path | None = None) -> bool:
        """Export the Tabulate table to .xlsx (with merged multi-level headers) or .csv."""
        if out_path is None:
            path_str, _ = QFileDialog.getSaveFileName(
                self,
                "Export Tabulate Table",
                f"{self._model.name}_Tabulate.xlsx",
                "Excel Workbook (*.xlsx);;CSV File (*.csv)",
            )
            if not path_str:
                return False
            target = Path(path_str)
        else:
            target = Path(out_path)

        if target.suffix.lower() == ".csv":
            self._current_df.to_csv(target, index=False)
            return True

        if target.suffix.lower() != ".xlsx":
            target = target.with_suffix(".xlsx")

        meta = self._last_pivot_meta
        if not meta:
            self._current_df.to_excel(target, index=False)
            return True

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tabulate"

        thin = Side(style="thin", color="94A3B8")
        cell_border = Border(left=thin, right=thin, top=thin, bottom=thin)
        hdr_fill = PatternFill(start_color="E8EDF3", end_color="E8EDF3", fill_type="solid")
        all_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        bold_font = Font(bold=True, color="1E293B")
        data_font = Font(color="0F172A")

        row_group_cols: list[str] = meta["row_group_cols"]
        row_keys_list: list[tuple[str, ...]] = meta["row_keys_list"]
        col_tuples: list[tuple[str, ...]] = meta["col_tuples"]
        data_matrix: list[list[Any]] = meta["data_matrix"]
        all_row_vals: list[Any] = meta["all_row_vals"]
        has_all_row: bool = meta["has_all_row"]

        n_row_cols = len(row_group_cols)
        n_data_cols = len(col_tuples)
        n_hdr_rows = len(col_tuples[0]) if col_tuples else 1
        n_data_rows = len(data_matrix)

        # 1. Row-group headers (vertical merge across n_hdr_rows)
        for c in range(n_row_cols):
            for r in range(n_hdr_rows):
                cell = ws.cell(row=r + 1, column=c + 1)
                if r == 0:
                    cell.value = row_group_cols[c]
                cell.font = bold_font
                cell.fill = hdr_fill
                cell.border = cell_border
                cell.alignment = Alignment(horizontal="left", vertical="bottom")
            if n_hdr_rows > 1:
                ws.merge_cells(start_row=1, start_column=c + 1, end_row=n_hdr_rows, end_column=c + 1)

        # 2. Multi-level merged column headers
        for lvl in range(n_hdr_rows):
            c_idx = 0
            while c_idx < n_data_cols:
                prefix = col_tuples[c_idx][: lvl + 1]
                span_end = c_idx + 1
                while span_end < n_data_cols and col_tuples[span_end][: lvl + 1] == prefix:
                    span_end += 1
                span_len = span_end - c_idx
                start_col = n_row_cols + c_idx + 1
                for k in range(span_len):
                    cell = ws.cell(row=lvl + 1, column=start_col + k)
                    if k == 0:
                        cell.value = col_tuples[c_idx][lvl]
                    cell.font = bold_font
                    cell.fill = hdr_fill
                    cell.border = cell_border
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                if span_len > 1:
                    ws.merge_cells(
                        start_row=lvl + 1,
                        start_column=start_col,
                        end_row=lvl + 1,
                        end_column=start_col + span_len - 1,
                    )
                c_idx = span_end

        def _excel_num(val: Any) -> Any:
            if pd.isna(val):
                return None
            if isinstance(val, (int, np.integer)):
                return int(val)
            if isinstance(val, (float, np.floating)):
                return float(val)
            return val

        # 3. Data rows (blanking repeated outer keys)
        prev_keys: tuple[str, ...] | None = None
        for r_idx, vals in enumerate(data_matrix):
            xl_row = n_hdr_rows + r_idx + 1
            cur_keys = row_keys_list[r_idx] if r_idx < len(row_keys_list) else ()
            for c in range(n_row_cols):
                is_outer = c < n_row_cols - 1
                if is_outer and prev_keys is not None and cur_keys[: c + 1] == prev_keys[: c + 1]:
                    txt = ""
                else:
                    txt = cur_keys[c] if c < len(cur_keys) else ""
                cell = ws.cell(row=xl_row, column=c + 1, value=txt)
                cell.font = bold_font
                cell.border = cell_border
                cell.alignment = Alignment(horizontal="left", vertical="center")
            prev_keys = cur_keys

            for c_idx, val in enumerate(vals):
                cell = ws.cell(row=xl_row, column=n_row_cols + c_idx + 1, value=_excel_num(val))
                cell.font = data_font
                cell.border = cell_border
                cell.alignment = Alignment(horizontal="right", vertical="center")

        # 4. "All" summary bottom row
        if has_all_row:
            all_xl_row = n_hdr_rows + n_data_rows + 1
            if n_row_cols > 0:
                for c in range(n_row_cols):
                    cell = ws.cell(row=all_xl_row, column=c + 1)
                    if c == 0:
                        cell.value = "All"
                    cell.font = bold_font
                    cell.fill = all_fill
                    cell.border = cell_border
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                if n_row_cols > 1:
                    ws.merge_cells(start_row=all_xl_row, start_column=1, end_row=all_xl_row, end_column=n_row_cols)
            for c_idx, val in enumerate(all_row_vals):
                cell = ws.cell(
                    row=all_xl_row,
                    column=n_row_cols + c_idx + 1,
                    value=_excel_num(val),
                )
                cell.font = bold_font
                cell.fill = all_fill
                cell.border = cell_border
                cell.alignment = Alignment(horizontal="right", vertical="center")

        # Auto-fit column widths
        total_cols = n_row_cols + n_data_cols
        for col_idx in range(1, total_cols + 1):
            max_len = 8
            for row_idx in range(1, ws.max_row + 1):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val is not None:
                    max_len = max(max_len, len(str(val)) + 3)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len, 40)

        wb.save(target)
        return True

    def get_table_dataframe(self) -> pd.DataFrame:
        """Return a copy of the current computed Tabulate DataFrame."""
        return self._current_df.copy()

    def export_table_dataframe(self) -> pd.DataFrame:
        """Alias for get_table_dataframe() for report-export callers."""
        return self.get_table_dataframe()

    def _ensure_render_font(self) -> None:
        """Ensure a real TrueType font is loaded even in headless QT_QPA_PLATFORM=offscreen."""
        if QFontDatabase.families():
            return
        try:
            import matplotlib
            ttf_dir = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
            loaded_family = ""
            for ttf_name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
                ttf_path = ttf_dir / ttf_name
                if ttf_path.exists():
                    fid = QFontDatabase.addApplicationFont(str(ttf_path))
                    if fid >= 0 and not loaded_family:
                        fams = QFontDatabase.applicationFontFamilies(fid)
                        if fams:
                            loaded_family = fams[0]
            if loaded_family:
                app = QApplication.instance()
                if app is not None:
                    app.setFont(QFont(loaded_family, 9))
                self.result_table.setFont(QFont(loaded_family, 9))
        except Exception:
            pass

    def render_table_pixmap(self, dpr: float = 2.0) -> QPixmap:
        """Render the full result_table (unclipped by scrollbars) onto a high-DPI QPixmap."""
        rows = self.result_table.rowCount()
        cols = self.result_table.columnCount()
        if rows == 0 or cols == 0 or self._result_stack.currentIndex() == 0:
            return QPixmap()
        self._ensure_render_font()

        frame_w = self.result_table.frameWidth()
        total_w = sum(self.result_table.columnWidth(c) for c in range(cols)) + 2 * frame_w
        total_h = sum(self.result_table.rowHeight(r) for r in range(rows)) + 2 * frame_w
        if self.result_table.verticalHeader().isVisible():
            total_w += self.result_table.verticalHeader().width()
        if self.result_table.horizontalHeader().isVisible():
            total_h += self.result_table.horizontalHeader().height()

        total_w = max(total_w, 1)
        total_h = max(total_h, 1)

        old_hbar = self.result_table.horizontalScrollBarPolicy()
        old_vbar = self.result_table.verticalScrollBarPolicy()
        old_min = self.result_table.minimumSize()
        old_max = self.result_table.maximumSize()
        old_size = self.result_table.size()

        pix = QPixmap(int(total_w * dpr), int(total_h * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.white)

        try:
            self.result_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.result_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.result_table.setFixedSize(total_w, total_h)
            painter = QPainter(pix)
            self.result_table.render(painter, QPoint())
            painter.end()
        finally:
            self.result_table.setMinimumSize(old_min)
            self.result_table.setMaximumSize(old_max)
            self.result_table.resize(old_size)
            self.result_table.setHorizontalScrollBarPolicy(old_hbar)
            self.result_table.setVerticalScrollBarPolicy(old_vbar)

        return pix

    def _copy_table_image(self) -> None:
        pix = self.render_table_pixmap()
        if pix.isNull():
            self.statusBar().showMessage("No Tabulate table to copy.", 4000)
            return
        QApplication.clipboard().setPixmap(pix)
        self.statusBar().showMessage("Copied Tabulate table image to clipboard.", 4000)

    def _export_table(self) -> bool:
        return self._export_to_file()

    def closeEvent(self, event) -> None:  # noqa: N802
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen" or getattr(self, "_suppress_close_prompt", False):
            event.accept()
            return
        msg = QMessageBox(self)
        msg.setWindowTitle("Save Tabulate Results?")
        msg.setText("Do you want to save the Tabulate table before closing?")
        btn_save = msg.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        btn_dont = msg.addButton("Don't Save", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_save)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked == btn_save:
            if self._export_to_file():
                event.accept()
            else:
                event.ignore()
        elif clicked == btn_dont:
            event.accept()
        elif clicked == btn_cancel:
            event.ignore()
        else:
            event.ignore()
