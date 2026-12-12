"""JMP-style interactive Tabulate pivot table window."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QDrag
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
        self.list_widget.setMaximumHeight(54 if orientation == "horizontal" else 260)
        self.list_widget.setStyleSheet("QListWidget { border: none; background: transparent; }")
        self.list_widget.startDrag = self._start_item_drag  # type: ignore[method-assign]
        lay.addWidget(self.list_widget, 1)

        if orientation == "horizontal":
            self.setMinimumHeight(68)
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
        # Separate grouping columns (Character or few unique values) vs numeric measure columns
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

        raw_fail = self._model.compute_fail_mask(measure_cols or num_cols or None)
        fail_series = pd.Series(raw_fail, index=self._model.df.index).reindex(df.index, fill_value=False)
        total_n = len(df)

        if row_group_cols:
            row_groups = list(df.groupby(row_group_cols, dropna=False, sort=True))
        else:
            row_groups = [((), df)]

        if col_group_cols:
            col_groups = list(df.groupby(col_group_cols, dropna=False, sort=True))
        else:
            col_groups = [((), df)]

        records: list[dict[str, Any]] = []
        for r_key, r_df in row_groups:
            rec: dict[str, Any] = {}
            r_tuple = r_key if isinstance(r_key, tuple) else (r_key,)
            for cname, val in zip(row_group_cols, r_tuple):
                rec[cname] = "" if pd.isna(val) else str(val)

            row_total = len(r_df)
            for c_key, c_df in col_groups:
                c_tuple = c_key if isinstance(c_key, tuple) else (c_key,)
                c_prefix = " / ".join("" if pd.isna(v) else str(v) for v in c_tuple)
                sub_idx = r_df.index.intersection(c_df.index)
                sub_df = df.loc[sub_idx]
                col_total = len(c_df)

                target_measures = measure_cols if measure_cols else [None]
                for stat in stats:
                    needs_measure = stat in ("Mean", "Std Dev", "Min", "Max", "Range")
                    measures_for_stat = target_measures if needs_measure else [None]
                    for m_col in measures_for_stat:
                        parts = [p for p in (c_prefix, m_col, stat) if p]
                        col_header = " - ".join(parts)
                        rec[col_header] = self._compute_stat_value(
                            stat, sub_df, fail_series, m_col, total_n, row_total, col_total
                        )
            records.append(rec)

        out_df = pd.DataFrame(records)
        self._render_dataframe(out_df)

    def _render_dataframe(self, df: pd.DataFrame) -> None:
        self._current_df = df.copy()
        self.result_table.clear()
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
                if pd.isna(val):
                    txt = ""
                elif isinstance(val, (float, np.floating)):
                    txt = f"{float(val):.4g}"
                else:
                    txt = str(val)
                item = QTableWidgetItem(txt)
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
