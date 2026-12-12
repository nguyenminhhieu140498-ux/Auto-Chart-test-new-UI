"""JMP-style interactive Tabulate pivot table window."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QColor, QDrag, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGroupBox,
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cosmetic_charts import vendor_commonality_summary
from i18n import DEFAULT_LANGUAGE
from jmp_icons import make_column_icon
from jmp_models import JMPDataTableModel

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
    "Fail",
    "Yield %",
    "Column %",
    "Row %",
)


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


class _TabulateDropZone(QFrame):
    """Drop zone for rows or columns accepting columns and statistics, with drag-out-to-delete and right-click clear."""

    changed = Signal()

    def __init__(self, placeholder: str, orientation: str = "vertical", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._placeholder = placeholder
        self._orientation = orientation
        # Each entry is ("col", name) or ("stat", name)
        self._entries: list[tuple[str, str]] = []
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "_TabulateDropZone { background: #f8f9fb; border: 1px dashed #9aa1ad; border-radius: 4px; }"
        )
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)

        self.lbl_placeholder = QLabel(placeholder)
        self.lbl_placeholder.setStyleSheet("color: #6b7280; font-size: 11px;")
        lay.addWidget(self.lbl_placeholder)

        self.list_widget = QListWidget()
        self.list_widget.setFlow(
            QListWidget.Flow.LeftToRight if orientation == "horizontal" else QListWidget.Flow.TopToBottom
        )
        self.list_widget.setWrapping(orientation == "horizontal")
        self.list_widget.setDragEnabled(True)
        self.list_widget.setMaximumHeight(82 if orientation == "horizontal" else 300)
        self.list_widget.setStyleSheet("QListWidget { border: none; background: transparent; }")
        self.list_widget.startDrag = self._start_item_drag  # type: ignore[method-assign]
        lay.addWidget(self.list_widget, 1)

        if orientation == "horizontal":
            self.setMinimumHeight(74)
        else:
            self.setMinimumWidth(140)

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
        # Drag-out-to-delete: if dropped outside this widget, remove the item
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
    """JMP-style interactive Tabulate pivot window with Drag & Drop and Vendor Commonality preset."""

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
        self._history: list[tuple[list[tuple[str, str]], list[tuple[str, str]]]] = []
        self._custom_preset_df: pd.DataFrame | None = None

        self.setWindowTitle(f"{model.name} - Tabulate")
        self.resize(1040, 680)

        self._build_ui()
        self._populate_columns()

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

        # ── Left Sidebar ─────────────────────────────────────────────────
        self.sidebar = QWidget()
        side_lay = QVBoxLayout(self.sidebar)
        side_lay.setContentsMargins(4, 4, 4, 4)
        side_lay.setSpacing(8)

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
        self.btn_vendor_commonality = QPushButton("Vendor Commonality")
        self.btn_export = QPushButton("Export Excel/CSV")
        self.btn_vendor_commonality.clicked.connect(self.apply_vendor_commonality_preset)
        self.btn_export.clicked.connect(self._export_table)
        btn_row2.addWidget(self.btn_vendor_commonality)
        btn_row2.addWidget(self.btn_export)
        side_lay.addLayout(btn_row2)

        g_cols = QGroupBox("Columns")
        c_lay = QVBoxLayout(g_cols)
        c_lay.setSpacing(4)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search columns...")
        self.ed_search.textChanged.connect(self._populate_columns)
        c_lay.addWidget(self.ed_search)

        self.col_list = _DraggableColumnList()
        self.col_list.itemDoubleClicked.connect(self._on_col_double_clicked)
        c_lay.addWidget(self.col_list, 1)
        side_lay.addWidget(g_cols, 2)

        g_stats = QGroupBox("Statistics")
        s_lay = QVBoxLayout(g_stats)
        s_lay.setSpacing(4)
        self.stat_list = _DraggableStatList()
        for stat in TABULATE_STATISTICS:
            self.stat_list.addItem(QListWidgetItem(stat))
        self.stat_list.itemDoubleClicked.connect(self._on_stat_double_clicked)
        s_lay.addWidget(self.stat_list, 1)
        side_lay.addWidget(g_stats, 1)

        splitter.addWidget(self.sidebar)

        # ── Right Pivot Area ─────────────────────────────────────────────
        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(4, 4, 4, 4)
        r_lay.setSpacing(6)

        self.col_drop_zone = _TabulateDropZone("Drop zone for columns", orientation="horizontal")
        self.col_drop_zone.changed.connect(self._on_zones_changed)
        r_lay.addWidget(self.col_drop_zone)

        mid_row = QHBoxLayout()
        mid_row.setSpacing(6)
        self.row_drop_zone = _TabulateDropZone("Drop zone for rows", orientation="vertical")
        self.row_drop_zone.changed.connect(self._on_zones_changed)
        mid_row.addWidget(self.row_drop_zone, 1)

        g_res = QGroupBox("Resulting Cells")
        res_lay = QVBoxLayout(g_res)
        res_lay.setContentsMargins(6, 6, 6, 6)
        self.result_table = QTableWidget(0, 0)
        self.result_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.result_table.horizontalHeader().setStretchLastSection(True)
        res_lay.addWidget(self.result_table, 1)
        mid_row.addWidget(g_res, 4)

        r_lay.addLayout(mid_row, 1)
        splitter.addWidget(right)
        splitter.setSizes([270, 750])

    def _populate_columns(self) -> None:
        query = self.ed_search.text().strip().lower()
        self.col_list.clear()
        for col in self._model.df.columns:
            col_name = str(col)
            if query and query not in col_name.lower():
                continue
            col_type = self._model.column_types.get(col_name, "Character")
            item = QListWidgetItem(make_column_icon(col_type), col_name)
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
        self._custom_preset_df = None
        self._recompute_table()

    def _on_recall(self) -> None:
        if not self._history:
            return
        rows, cols = self._history.pop()
        self._custom_preset_df = None
        self.row_drop_zone.blockSignals(True)
        self.col_drop_zone.blockSignals(True)
        self.row_drop_zone.set_entries(rows)
        self.col_drop_zone.set_entries(cols)
        self.row_drop_zone.blockSignals(False)
        self.col_drop_zone.blockSignals(False)
        self._recompute_table()

    def _on_start_over(self) -> None:
        self._push_history()
        self._custom_preset_df = None
        self.row_drop_zone.blockSignals(True)
        self.col_drop_zone.blockSignals(True)
        self.row_drop_zone.clear_entries()
        self.col_drop_zone.clear_entries()
        self.row_drop_zone.blockSignals(False)
        self.col_drop_zone.blockSignals(False)
        self._recompute_table()

    def _on_done(self) -> None:
        self.sidebar.setVisible(not self.sidebar.isVisible())

    def _detect_vendor_and_facet_cols(self) -> tuple[str, str]:
        char_cols = [
            c for c in self._model.character_columns()
            if c != self._model.sn_column
        ]
        if not char_cols:
            char_cols = list(self._model.character_columns())
        vendor_col = ""
        facet_col = ""
        for c in char_cols:
            low = c.lower()
            if not vendor_col and ("vendor" in low or "supplier" in low or "line" in low or "cavity" in low):
                vendor_col = c
            elif not facet_col and ("config" in low or "build" in low or "stage" in low or "site" in low):
                facet_col = c
        if not vendor_col and char_cols:
            vendor_col = char_cols[0]
        if not facet_col:
            for c in char_cols:
                if c != vendor_col:
                    facet_col = c
                    break
        return vendor_col, facet_col

    def apply_vendor_commonality_preset(self) -> None:
        """Populate rows/columns/stats using vendor_commonality_summary or grouping columns."""
        self._push_history()
        df = self._model.active_dataframe()
        num_cols = self._model.numeric_columns()
        vendor_col, facet_col = self._detect_vendor_and_facet_cols()

        row_entries: list[tuple[str, str]] = []
        if vendor_col:
            row_entries.append(("col", vendor_col))
        if facet_col:
            row_entries.append(("col", facet_col))

        col_entries: list[tuple[str, str]] = [
            ("stat", "N"),
            ("stat", "Fail"),
            ("stat", "Yield %"),
            ("stat", "% of Total"),
        ]

        self.row_drop_zone.blockSignals(True)
        self.col_drop_zone.blockSignals(True)
        self.row_drop_zone.set_entries(row_entries)
        self.col_drop_zone.set_entries(col_entries)
        self.row_drop_zone.blockSignals(False)
        self.col_drop_zone.blockSignals(False)

        if not df.empty and num_cols and (vendor_col or facet_col):
            specs_list: list[dict[str, Any]] = []
            for idx, col in enumerate(num_cols):
                sp = self._model.specs_by_col.get(col)
                if sp:
                    specs_list.append({
                        "start_index": idx,
                        "end_index": idx,
                        "LSL": sp.get("LSL", sp.get("lsl")),
                        "USL": sp.get("USL", sp.get("usl")),
                    })
            summary_df = vendor_commonality_summary(
                df,
                num_cols,
                vendor_col,
                facet_column=facet_col,
                specs=specs_list or None,
            )
            if not summary_df.empty and "Total N" in summary_df.columns and "Pass N" in summary_df.columns:
                total_n = pd.to_numeric(summary_df["Total N"], errors="coerce").replace(0, np.nan)
                summary_df["Yield %"] = (pd.to_numeric(summary_df["Pass N"], errors="coerce") / total_n * 100.0).fillna(0.0)
            self._custom_preset_df = summary_df
            self._render_dataframe(summary_df)
        else:
            self._custom_preset_df = None
            self._recompute_table()

    def _compute_stat_value(
        self,
        stat: str,
        sub_df: pd.DataFrame,
        fail_series: pd.Series,
        num_col: str | None,
        total_n: int,
        row_total: int,
        col_total: int,
    ) -> Any:
        n = len(sub_df)
        if stat == "N":
            return n
        if stat == "% of Total":
            return (n / total_n * 100.0) if total_n > 0 else 0.0
        if stat == "Row %":
            return (n / row_total * 100.0) if row_total > 0 else 0.0
        if stat == "Column %":
            return (n / col_total * 100.0) if col_total > 0 else 0.0
        if stat == "Fail":
            return int(fail_series.loc[sub_df.index].sum()) if n > 0 else 0
        if stat == "Yield %":
            if n == 0:
                return 0.0
            fails = int(fail_series.loc[sub_df.index].sum())
            return (n - fails) / n * 100.0

        if not num_col or num_col not in sub_df.columns:
            return np.nan
        vals = pd.to_numeric(sub_df[num_col], errors="coerce").dropna()
        if vals.empty:
            return np.nan
        if stat == "Mean":
            return float(vals.mean())
        if stat == "Std Dev":
            return float(vals.std(ddof=1)) if len(vals) > 1 else 0.0
        if stat == "Min":
            return float(vals.min())
        if stat == "Max":
            return float(vals.max())
        if stat == "Range":
            return float(vals.max() - vals.min())
        return np.nan

    def _recompute_table(self) -> None:
        if self._custom_preset_df is not None:
            self._render_dataframe(self._custom_preset_df)
            return

        df = self._model.active_dataframe()
        row_entries = self.row_drop_zone.entries()
        col_entries = self.col_drop_zone.entries()

        if df.empty or (not row_entries and not col_entries):
            self._render_dataframe(pd.DataFrame())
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
        if not measure_cols and any(s in ("Mean", "Std Dev", "Min", "Max", "Range") for s in stats):
            measure_cols = num_cols[:1]

        # If a numeric column was explicitly placed in rows and no char cols exist, treat it as grouping
        if not row_group_cols and row_cols:
            row_group_cols = [row_cols[0]]
            if row_cols[0] in measure_cols:
                measure_cols.remove(row_cols[0])

        overall_fail = pd.Series(
            self._model.compute_fail_mask(measure_cols or num_cols or None),
            index=self._model.df.index,
        ).reindex(df.index, fill_value=False)
        fail_by_measure: dict[str | None, pd.Series] = {None: overall_fail}
        for m_col in measure_cols:
            if m_col in self._model.specs_by_col:
                fail_by_measure[m_col] = pd.Series(
                    self._model.compute_fail_mask([m_col]),
                    index=self._model.df.index,
                ).reindex(df.index, fill_value=False)
            else:
                fail_by_measure[m_col] = overall_fail

        total_n = len(df)

        if row_group_cols:
            row_groups = list(df.groupby(row_group_cols, dropna=False, sort=True))
        else:
            row_groups = [((), df)]

        if col_group_cols:
            col_groups = list(df.groupby(col_group_cols, dropna=False, sort=True))
        else:
            col_groups = [((), df)]

        # Build column leaf descriptors: each leaf has a header_tuple of equal depth
        target_measures: list[str | None] = list(measure_cols) if measure_cols else [None]
        col_leaves: list[tuple[tuple[str, ...], pd.DataFrame, str | None, str]] = []
        for c_key, c_df in col_groups:
            c_tuple = c_key if isinstance(c_key, tuple) else (c_key,)
            c_labels = tuple("" if pd.isna(v) else str(v) for v in c_tuple)
            for m_col in target_measures:
                m_labels = (m_col,) if m_col is not None else ()
                for stat in stats:
                    header_tuple = c_labels + m_labels + (stat,)
                    col_leaves.append((header_tuple, c_df, m_col, stat))

        row_keys_list: list[tuple[str, ...]] = []
        data_matrix: list[list[Any]] = []
        for r_key, r_df in row_groups:
            r_tuple = r_key if isinstance(r_key, tuple) else (r_key,)
            r_labels = tuple("" if pd.isna(v) else str(v) for v in r_tuple)
            row_keys_list.append(r_labels)
            row_total = len(r_df)
            row_vals: list[Any] = []
            for _hdr, c_df, m_col, stat in col_leaves:
                sub_idx = r_df.index.intersection(c_df.index)
                sub_df = df.loc[sub_idx]
                col_total = len(c_df)
                f_series = fail_by_measure.get(m_col, overall_fail)
                row_vals.append(
                    self._compute_stat_value(stat, sub_df, f_series, m_col, total_n, row_total, col_total)
                )
            data_matrix.append(row_vals)

        # Compute "All" summary bottom row across all rows
        all_row_vals: list[Any] = []
        for _hdr, c_df, m_col, stat in col_leaves:
            f_series = fail_by_measure.get(m_col, overall_fail)
            all_row_vals.append(
                self._compute_stat_value(stat, c_df, f_series, m_col, total_n, total_n, len(c_df))
            )

        self._render_pivot_table(
            row_group_cols=row_group_cols,
            row_keys_list=row_keys_list,
            col_leaves=col_leaves,
            data_matrix=data_matrix,
            all_row_vals=all_row_vals,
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
    ) -> None:
        """Render multi-level merged column headers, grouped row keys, and an All summary bottom row."""
        n_row_cols = len(row_group_cols)
        n_data_cols = len(col_leaves)
        total_cols = n_row_cols + n_data_cols
        n_hdr_rows = len(col_leaves[0][0]) if col_leaves else 1
        n_data_rows = len(data_matrix)
        has_all_row = n_data_cols > 0

        # Build flat DataFrame for Export Excel/CSV
        flat_cols = list(row_group_cols) + [" - ".join(hdr) for hdr, _, _, _ in col_leaves]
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
        self.result_table.horizontalHeader().setVisible(False)
        self.result_table.verticalHeader().setVisible(False)

        total_rows = n_hdr_rows + n_data_rows + (1 if has_all_row else 0)
        self.result_table.setColumnCount(total_cols)
        self.result_table.setRowCount(total_rows)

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
        col_tuples = [hdr for hdr, _, _, _ in col_leaves]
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

    def _render_dataframe(self, df: pd.DataFrame) -> None:
        self._current_df = df.copy()
        self.result_table.clear()
        self.result_table.clearSpans()
        self.result_table.horizontalHeader().setVisible(True)
        self.result_table.verticalHeader().setVisible(True)
        if df.empty and len(df.columns) == 0:
            self.result_table.setRowCount(0)
            self.result_table.setColumnCount(0)
            return

        self.result_table.setColumnCount(len(df.columns))
        self.result_table.setHorizontalHeaderLabels([str(c) for c in df.columns])
        self.result_table.setRowCount(len(df))

        for r in range(len(df)):
            for c in range(len(df.columns)):
                val = df.iat[r, c]
                item = QTableWidgetItem(self._format_cell_value(val))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.result_table.setItem(r, c, item)

    def _export_table(self) -> bool:
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Tabulate Table",
            f"{self._model.name}_Tabulate.xlsx",
            "Excel Workbook (*.xlsx);;CSV File (*.csv)",
        )
        if not path_str:
            return False
        out_path = Path(path_str)
        if out_path.suffix.lower() == ".csv":
            self._current_df.to_csv(out_path, index=False)
        else:
            if out_path.suffix.lower() != ".xlsx":
                out_path = out_path.with_suffix(".xlsx")
            self._current_df.to_excel(out_path, index=False)
        return True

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
            if self._export_table():
                event.accept()
            else:
                event.ignore()
        elif clicked == btn_dont:
            event.accept()
        elif clicked == btn_cancel:
            event.ignore()
        else:
            event.ignore()
