"""JMP-style Data Table window with virtualized QTableView, live row/column sidebars, and JMP toolbar."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from PySide6.QtCore import (
    QAbstractTableModel,
    QItemSelection,
    QItemSelectionModel,
    QItemSelectionRange,
    QModelIndex,
    Qt,
)
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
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
    QStatusBar,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from i18n import DEFAULT_LANGUAGE
from jmp_models import JMPDataTableModel, _extract_spec_bounds
from jmp_stack_dialog import JMPStackDialog, make_column_type_icon
from ui_shared import (
    apply_app_theme,
    disable_wheel_on_combos,
    fit_window_to_screen,
    get_current_theme,
    set_app_theme,
)
from version import APP_DISPLAY_TITLE


class _VirtualDataFrameModel(QAbstractTableModel):
    """High-performance virtualized table model backed by JMPDataTableModel."""

    def __init__(self, data_model: JMPDataTableModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data_model = data_model
        self._icon_numeric = make_column_type_icon("Numeric")
        self._icon_char = make_column_type_icon("Character")

        self._col_names: list[str] = []
        self._col_arrays: list[np.ndarray] = []
        self._col_is_numeric: list[bool] = []
        self._spec_bounds: list[tuple[float | None, float | None]] = []
        self._visible_rows: np.ndarray = np.arange(len(data_model.df), dtype=np.int64)
        self._row_to_visual: dict[int, int] = {}

        # Active filter state
        self._filter_col: str = ""
        self._filter_text: str = ""
        self._filter_fail_only: bool = False

        self.reload_from_model()

    def reload_from_model(self) -> None:
        """Refresh cached column arrays and apply current filter."""
        self.beginResetModel()
        df = self._data_model.df
        self._col_names = [str(c) for c in df.columns]
        self._col_arrays = [df[c].to_numpy() for c in df.columns]
        self._col_is_numeric = [
            self._data_model.column_types.get(c, "Character") == "Numeric"
            for c in self._col_names
        ]
        self._refresh_spec_bounds()
        self._recompute_visible_rows()
        self.endResetModel()

    def refresh_specs(self) -> None:
        """Re-cache spec bounds and trigger repaint."""
        self._refresh_spec_bounds()
        if self._filter_fail_only:
            self.apply_filter(self._filter_col, self._filter_text, self._filter_fail_only)
        elif self.rowCount() > 0 and self.columnCount() > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(self.rowCount() - 1, self.columnCount() - 1),
                [Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ForegroundRole],
            )

    def refresh_row_states(self) -> None:
        """Repaint rows when excluded/hidden/labeled states change."""
        if self.rowCount() > 0 and self.columnCount() > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(self.rowCount() - 1, self.columnCount() - 1),
                [Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.FontRole],
            )
            self.headerDataChanged.emit(Qt.Orientation.Vertical, 0, self.rowCount() - 1)

    def _refresh_spec_bounds(self) -> None:
        bounds: list[tuple[float | None, float | None]] = []
        for c in self._col_names:
            lsl, _, usl = _extract_spec_bounds(self._data_model.specs_by_col.get(c))
            bounds.append((lsl, usl))
        self._spec_bounds = bounds

    def apply_filter(self, col_name: str, text: str, fail_only: bool) -> None:
        """Filter visible rows using vectorized pandas/numpy operations."""
        self.beginResetModel()
        self._filter_col = col_name
        self._filter_text = text.strip()
        self._filter_fail_only = fail_only
        self._recompute_visible_rows()
        self.endResetModel()

    def _recompute_visible_rows(self) -> None:
        df = self._data_model.df
        n_rows = len(df)
        if n_rows == 0:
            self._visible_rows = np.empty(0, dtype=np.int64)
            self._row_to_visual = {}
            return

        mask = np.ones(n_rows, dtype=bool)
        if self._filter_fail_only:
            cols = [self._filter_col] if self._filter_col and self._filter_col in df.columns else None
            mask &= self._data_model.compute_fail_mask(cols)

        if self._filter_text:
            needle = self._filter_text.lower()
            if self._filter_col and self._filter_col in df.columns:
                series_str = df[self._filter_col].astype(str).str.lower()
                mask &= series_str.str.contains(needle, regex=False, na=False).to_numpy()
            else:
                text_mask = np.zeros(n_rows, dtype=bool)
                for col in df.columns:
                    text_mask |= (
                        df[col].astype(str).str.lower().str.contains(needle, regex=False, na=False).to_numpy()
                    )
                mask &= text_mask

        self._visible_rows = np.flatnonzero(mask)
        self._row_to_visual = {int(src): vis for vis, src in enumerate(self._visible_rows)}

    def source_row(self, visual_row: int) -> int:
        return int(self._visible_rows[visual_row])

    def visual_row(self, source_row: int) -> int | None:
        return self._row_to_visual.get(source_row)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return int(len(self._visible_rows))

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._col_names)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal:
            if not (0 <= section < len(self._col_names)):
                return None
            if role == Qt.ItemDataRole.DisplayRole:
                return self._col_names[section]
            if role == Qt.ItemDataRole.DecorationRole:
                return self._icon_numeric if self._col_is_numeric[section] else self._icon_char
            if role == Qt.ItemDataRole.ToolTipRole:
                ctype = "Numeric" if self._col_is_numeric[section] else "Character"
                lsl, usl = self._spec_bounds[section]
                spec_str = ""
                if lsl is not None or usl is not None:
                    spec_str = f"\nLSL={lsl}, USL={usl}"
                return f"{self._col_names[section]} ({ctype}){spec_str}"
            return None

        if orientation == Qt.Orientation.Vertical:
            if not (0 <= section < len(self._visible_rows)):
                return None
            src_row = int(self._visible_rows[section])
            if role == Qt.ItemDataRole.DisplayRole:
                prefix = "⊘ " if src_row in self._data_model.excluded_rows else ""
                return f"{prefix}{src_row + 1}"
            if role == Qt.ItemDataRole.ForegroundRole and src_row in self._data_model.excluded_rows:
                return QBrush(QColor("#94a3b8"))
            return None
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        v_row = index.row()
        col = index.column()
        if not (0 <= v_row < len(self._visible_rows)) or not (0 <= col < len(self._col_arrays)):
            return None

        src_row = int(self._visible_rows[v_row])
        val = self._col_arrays[col][src_row]

        if role == Qt.ItemDataRole.DisplayRole:
            if val is None or (isinstance(val, float) and np.isnan(val)):
                return ""
            try:
                if pd.isna(val):
                    return ""
            except (TypeError, ValueError):
                pass
            if isinstance(val, (float, np.floating)):
                return f"{float(val):.6g}"
            return str(val)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if self._col_is_numeric[col]:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        is_excluded = src_row in self._data_model.excluded_rows
        if role == Qt.ItemDataRole.FontRole and is_excluded:
            font = QFont()
            font.setStrikeOut(True)
            return font

        if role == Qt.ItemDataRole.ForegroundRole:
            if is_excluded:
                return QBrush(QColor("#94a3b8"))
            lsl, usl = self._spec_bounds[col]
            if (lsl is not None or usl is not None) and self._is_out_of_spec(val, lsl, usl):
                return QBrush(QColor("#dc2626"))
            return None

        if role == Qt.ItemDataRole.BackgroundRole:
            if is_excluded:
                dark = get_current_theme() == "dark"
                return QBrush(QColor("#1e293b") if dark else QColor("#f1f5f9"))
            lsl, usl = self._spec_bounds[col]
            if (lsl is not None or usl is not None) and self._is_out_of_spec(val, lsl, usl):
                dark = get_current_theme() == "dark"
                return QBrush(QColor(127, 29, 29, 95) if dark else QColor(254, 226, 226))
            return None

        return None

    @staticmethod
    def _is_out_of_spec(val: Any, lsl: float | None, usl: float | None) -> bool:
        try:
            fval = float(val)
        except (TypeError, ValueError):
            return False
        if np.isnan(fval):
            return False
        if lsl is not None and fval < lsl:
            return True
        if usl is not None and fval > usl:
            return True
        return False


class SpecLimitsDialog(QDialog):
    """Dialog to view and edit per-column LSL / Target / USL spec limits."""

    def __init__(self, model: JMPDataTableModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._model = model
        self.setWindowTitle("Spec Limits")
        self.resize(680, 440)
        self._build_ui()
        self._populate()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        info = QLabel("Edit LSL, Target, and USL for numeric columns. Leave blank to clear a bound.")
        info.setObjectName("mutedLabel")
        lay.addWidget(info)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Column", "LSL", "Target", "USL", "Current Fail"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 5):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        lay.addWidget(self.table, 1)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _populate(self) -> None:
        cols = list(
            dict.fromkeys(
                self._model.numeric_columns() + list(self._model.specs_by_col.keys())
            )
        )
        fail_df = self._model.fail_summary_df()
        fail_map: dict[str, int] = {}
        if not fail_df.empty:
            for _, row in fail_df.iterrows():
                fail_map[str(row["Column"])] = int(row["Fail Total"])

        self.table.setRowCount(len(cols))
        for r, col in enumerate(cols):
            name_item = QTableWidgetItem(col)
            name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 0, name_item)

            lsl, target, usl = _extract_spec_bounds(self._model.specs_by_col.get(col))
            for idx, val in enumerate((lsl, target, usl), start=1):
                txt = "" if val is None else f"{val:g}"
                self.table.setItem(r, idx, QTableWidgetItem(txt))

            fail_item = QTableWidgetItem(str(fail_map.get(col, 0)))
            fail_item.setFlags(fail_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            fail_item.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            self.table.setItem(r, 4, fail_item)

    @staticmethod
    def _parse_float(text: str) -> float | None:
        cleaned = text.strip()
        if not cleaned:
            return None
        return float(cleaned)

    def _on_save(self) -> None:
        new_specs: dict[str, dict[str, float | None]] = {}
        for r in range(self.table.rowCount()):
            col = self.table.item(r, 0).text()
            try:
                lsl = self._parse_float(self.table.item(r, 1).text())
                target = self._parse_float(self.table.item(r, 2).text())
                usl = self._parse_float(self.table.item(r, 3).text())
            except ValueError:
                QMessageBox.warning(self, "Spec Limits", f"Invalid numeric limit for column '{col}'.")
                return
            if lsl is not None or target is not None or usl is not None:
                new_specs[col] = {"LSL": lsl, "Target": target, "USL": usl}

        self._model.specs_by_col = new_specs
        self._model.specsChanged.emit()
        self.accept()


class JMPDataTableWindow(QMainWindow):
    """JMP-style Data Table window with virtualized grid, live sidebars, and analysis launchers."""

    def __init__(
        self,
        model: JMPDataTableModel,
        lang: str = DEFAULT_LANGUAGE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._lang = lang
        self._syncing_selection = False
        self._child_windows: list[QMainWindow] = []

        self._icon_numeric = make_column_type_icon("Numeric")
        self._icon_char = make_column_type_icon("Character")

        apply_app_theme()
        self.setWindowTitle(f"{self._model.name} — {APP_DISPLAY_TITLE}")
        self.setMinimumSize(960, 600)
        fit_window_to_screen(self, 1440, 880)

        self._build_toolbar()
        self._build_central()
        self._connect_model_signals()
        self._populate_sidebar()
        self._sync_model_to_table(self._model.selected_rows)
        disable_wheel_on_combos(self)

    def _build_toolbar(self) -> None:
        tb = QToolBar("JMP Tools", self)
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        self.act_stack = QAction("Stack", self)
        self.act_stack.setToolTip("Stack measurement columns into Label + Data (JMP Stack)")
        self.act_stack.triggered.connect(self._on_open_stack)
        tb.addAction(self.act_stack)

        self.act_filter = QAction("Data Filter", self)
        self.act_filter.setCheckable(True)
        self.act_filter.setToolTip("Toggle inline Data Filter bar")
        self.act_filter.toggled.connect(self._on_toggle_filter_bar)
        tb.addAction(self.act_filter)

        tb.addSeparator()

        self.act_graph_builder = QAction("Graph Builder", self)
        self.act_graph_builder.setToolTip("Open JMP Drag & Drop Graph Builder")
        self.act_graph_builder.triggered.connect(self._on_open_graph_builder)
        tb.addAction(self.act_graph_builder)

        self.act_spec_limits = QAction("Spec Limits", self)
        self.act_spec_limits.setToolTip("View and edit USL / Target / LSL spec limits")
        self.act_spec_limits.triggered.connect(self._on_open_spec_limits)
        tb.addAction(self.act_spec_limits)

        tb.addSeparator()

        self.act_topsub = QAction("TopSub vs FATP", self)
        self.act_topsub.setToolTip("Open TopSub vs FATP Comparison Window")
        self.act_topsub.triggered.connect(self._on_open_topsub)
        tb.addAction(self.act_topsub)

        self.act_flatness = QAction("Flatness 2D/3D", self)
        self.act_flatness.setToolTip("Open Flatness 2D/3D Heatmap Window")
        self.act_flatness.triggered.connect(self._on_open_flatness)
        tb.addAction(self.act_flatness)

        tb.addSeparator()

        self.act_export = QAction("Export Excel/CSV", self)
        self.act_export.setToolTip("Export active table rows to Excel (.xlsx) or CSV (.csv)")
        self.act_export.triggered.connect(self._on_export)
        tb.addAction(self.act_export)

        spacer = QWidget(self)
        spacer.setSizePolicy(
            spacer.sizePolicy().horizontalPolicy().Expanding,
            spacer.sizePolicy().verticalPolicy().Preferred,
        )
        tb.addWidget(spacer)

        self.btn_theme = QToolButton(self)
        self._update_theme_button_text()
        self.btn_theme.clicked.connect(self._on_toggle_theme)
        tb.addWidget(self.btn_theme)

    def _build_central(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(splitter)

        # Left sidebar
        sidebar = QWidget()
        sidebar.setMinimumWidth(240)
        sidebar.setMaximumWidth(340)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(8, 8, 6, 8)
        sb_lay.setSpacing(8)

        # 1. Table Info
        info_box = QGroupBox("Table Info")
        info_lay = QVBoxLayout(info_box)
        info_lay.setSpacing(3)
        self.lbl_table_name = QLabel(self._model.name)
        self.lbl_table_name.setObjectName("sectionTitle")
        self.lbl_table_name.setWordWrap(True)
        info_lay.addWidget(self.lbl_table_name)

        source_txt = self._model.source_info or "In-memory DataFrame"
        self.lbl_source = QLabel(f"Source: {source_txt}")
        self.lbl_source.setObjectName("mutedLabel")
        self.lbl_source.setWordWrap(True)
        info_lay.addWidget(self.lbl_source)

        self.lbl_sn_col = QLabel(f"SN Column: {self._model.sn_column or '—'}")
        self.lbl_sn_col.setObjectName("mutedLabel")
        info_lay.addWidget(self.lbl_sn_col)
        sb_lay.addWidget(info_box)

        # 2. Columns (N/selected)
        self.cols_box = QGroupBox("Columns (0/0)")
        cols_lay = QVBoxLayout(self.cols_box)
        cols_lay.setSpacing(6)

        self.edit_col_search = QLineEdit()
        self.edit_col_search.setPlaceholderText("Filter columns...")
        self.edit_col_search.setClearButtonEnabled(True)
        self.edit_col_search.textChanged.connect(self._filter_sidebar_columns)
        cols_lay.addWidget(self.edit_col_search)

        self.list_columns = QListWidget()
        self.list_columns.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_columns.itemSelectionChanged.connect(self._on_sidebar_col_selection_changed)
        self.list_columns.itemClicked.connect(self._on_sidebar_col_clicked)
        cols_lay.addWidget(self.list_columns, 1)
        sb_lay.addWidget(self.cols_box, 1)

        # 3. Rows summary
        rows_box = QGroupBox("Rows")
        rows_lay = QVBoxLayout(rows_box)
        rows_lay.setSpacing(4)
        self.lbl_rows_all = QLabel("All rows: 0")
        self.lbl_rows_selected = QLabel("Selected: 0")
        self.lbl_rows_excluded = QLabel("Excluded: 0")
        self.lbl_rows_hidden = QLabel("Hidden: 0")
        self.lbl_rows_labeled = QLabel("Labeled: 0")
        for lbl in (
            self.lbl_rows_all,
            self.lbl_rows_selected,
            self.lbl_rows_excluded,
            self.lbl_rows_hidden,
            self.lbl_rows_labeled,
        ):
            rows_lay.addWidget(lbl)
        sb_lay.addWidget(rows_box)

        splitter.addWidget(sidebar)

        # Right area: optional filter bar + virtualized QTableView
        right_panel = QWidget()
        right_lay = QVBoxLayout(right_panel)
        right_lay.setContentsMargins(0, 8, 8, 8)
        right_lay.setSpacing(6)

        # Inline Data Filter bar (hidden by default)
        self.filter_bar = QFrame()
        self.filter_bar.setObjectName("tableCard")
        self.filter_bar.setVisible(False)
        fb_lay = QHBoxLayout(self.filter_bar)
        fb_lay.setContentsMargins(8, 6, 8, 6)
        fb_lay.setSpacing(8)

        fb_lay.addWidget(QLabel("Filter:"))
        self.combo_filter_col = QComboBox()
        self.combo_filter_col.addItem("All Columns", "")
        self.combo_filter_col.currentIndexChanged.connect(self._apply_table_filter)
        fb_lay.addWidget(self.combo_filter_col)

        self.edit_filter_val = QLineEdit()
        self.edit_filter_val.setPlaceholderText("Contains text / value...")
        self.edit_filter_val.setClearButtonEnabled(True)
        self.edit_filter_val.textChanged.connect(self._apply_table_filter)
        fb_lay.addWidget(self.edit_filter_val, 1)

        self.chk_fail_only = QCheckBox("Fail Only")
        self.chk_fail_only.toggled.connect(self._apply_table_filter)
        fb_lay.addWidget(self.chk_fail_only)

        btn_clear_filter = QPushButton("Clear")
        btn_clear_filter.clicked.connect(self._clear_table_filter)
        fb_lay.addWidget(btn_clear_filter)

        right_lay.addWidget(self.filter_bar)

        # Virtualized QTableView
        self._table_model = _VirtualDataFrameModel(self._model, self)
        self.table_view = QTableView()
        self.table_view.setModel(self._table_model)
        self.table_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_view.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table_view.horizontalHeader().setSectionsMovable(True)
        self.table_view.verticalHeader().setDefaultSectionSize(24)

        self.table_view.selectionModel().selectionChanged.connect(self._on_table_selection_changed)
        right_lay.addWidget(self.table_view, 1)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([270, 1170])

        self._status_bar = QStatusBar(self)
        self.setStatusBar(self._status_bar)
        self._update_status_bar()

    def _connect_model_signals(self) -> None:
        self._model.selectionChanged.connect(self._on_model_selection_changed)
        self._model.rowStatesChanged.connect(self._on_model_row_states_changed)
        self._model.specsChanged.connect(self._on_model_specs_changed)
        self._model.dataChanged.connect(self._on_model_data_changed)

    def _populate_sidebar(self) -> None:
        self.list_columns.clear()
        self.combo_filter_col.blockSignals(True)
        self.combo_filter_col.clear()
        self.combo_filter_col.addItem("All Columns", "")

        for col in self._model.df.columns:
            col_name = str(col)
            col_type = self._model.column_types.get(col_name, "Character")
            icon = self._icon_numeric if col_type == "Numeric" else self._icon_char
            item = QListWidgetItem(icon, col_name)
            item.setData(Qt.ItemDataRole.UserRole, col_name)
            self.list_columns.addItem(item)
            self.combo_filter_col.addItem(col_name, col_name)

        self.combo_filter_col.blockSignals(False)
        self._update_column_count_label()
        self._update_rows_summary()

    def _update_column_count_label(self) -> None:
        total = len(self._model.df.columns)
        sel = len(self.list_columns.selectedItems())
        self.cols_box.setTitle(f"Columns ({total}/{sel})")

    def _update_rows_summary(self) -> None:
        self.lbl_rows_all.setText(f"All rows: {len(self._model.df):,}")
        self.lbl_rows_selected.setText(f"Selected: {len(self._model.selected_rows):,}")
        self.lbl_rows_excluded.setText(f"Excluded: {len(self._model.excluded_rows):,}")
        self.lbl_rows_hidden.setText(f"Hidden: {len(self._model.hidden_rows):,}")
        self.lbl_rows_labeled.setText(f"Labeled: {len(self._model.labeled_rows):,}")

    def _update_status_bar(self) -> None:
        vis = self._table_model.rowCount()
        tot = len(self._model.df)
        cols = len(self._model.df.columns)
        self._status_bar.showMessage(
            f"Showing {vis:,} / {tot:,} rows  |  {cols} columns  |  "
            f"Selected: {len(self._model.selected_rows):,}  |  "
            f"Excluded: {len(self._model.excluded_rows):,}"
        )

    def _filter_sidebar_columns(self, text: str) -> None:
        query = text.strip().lower()
        for i in range(self.list_columns.count()):
            item = self.list_columns.item(i)
            col_name = str(item.data(Qt.ItemDataRole.UserRole))
            item.setHidden(bool(query) and query not in col_name.lower())

    def _on_sidebar_col_selection_changed(self) -> None:
        self._update_column_count_label()

    def _on_sidebar_col_clicked(self, item: QListWidgetItem) -> None:
        col_name = str(item.data(Qt.ItemDataRole.UserRole))
        col_names = [str(c) for c in self._model.df.columns]
        if col_name in col_names:
            col_idx = col_names.index(col_name)
            idx = self._table_model.index(0, col_idx)
            if idx.isValid():
                self.table_view.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)

    # --- 2-way selection synchronization ---

    def _on_table_selection_changed(self) -> None:
        if self._syncing_selection:
            return
        sel_rows = {
            self._table_model.source_row(idx.row())
            for idx in self.table_view.selectionModel().selectedRows()
        }
        self._syncing_selection = True
        try:
            self._model.set_selected_rows(sel_rows)
        finally:
            self._syncing_selection = False
        self._update_rows_summary()
        self._update_status_bar()

    def _on_model_selection_changed(self, rows: object) -> None:
        self._update_rows_summary()
        self._update_status_bar()
        if self._syncing_selection:
            return
        row_set = set(rows) if isinstance(rows, (set, list, tuple)) else set(self._model.selected_rows)
        self._sync_model_to_table(row_set)

    def _sync_model_to_table(self, selected_source_rows: set[int]) -> None:
        sel_model = self.table_view.selectionModel()
        if sel_model is None:
            return
        self._syncing_selection = True
        try:
            col_count = self._table_model.columnCount()
            if not selected_source_rows or col_count == 0 or self._table_model.rowCount() == 0:
                sel_model.clearSelection()
                return

            vis_rows = sorted(
                vis
                for src in selected_source_rows
                if (vis := self._table_model.visual_row(src)) is not None
            )
            selection = QItemSelection()
            if vis_rows:
                start = prev = vis_rows[0]
                for r in vis_rows[1:]:
                    if r == prev + 1:
                        prev = r
                    else:
                        selection.append(
                            QItemSelectionRange(
                                self._table_model.index(start, 0),
                                self._table_model.index(prev, col_count - 1),
                            )
                        )
                        start = prev = r
                selection.append(
                    QItemSelectionRange(
                        self._table_model.index(start, 0),
                        self._table_model.index(prev, col_count - 1),
                    )
                )

            sel_model.select(
                selection,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            if vis_rows:
                self.table_view.scrollTo(
                    self._table_model.index(vis_rows[0], 0),
                    QAbstractItemView.ScrollHint.EnsureVisible,
                )
        finally:
            self._syncing_selection = False

    def _on_model_row_states_changed(self) -> None:
        self._table_model.refresh_row_states()
        self._update_rows_summary()
        self._update_status_bar()

    def _on_model_specs_changed(self) -> None:
        self._table_model.refresh_specs()
        self._update_status_bar()

    def _on_model_data_changed(self) -> None:
        self._table_model.reload_from_model()
        self._populate_sidebar()
        self._sync_model_to_table(self._model.selected_rows)
        self._update_status_bar()

    # --- Context menu ---

    def _on_table_context_menu(self, pos) -> None:
        menu = QMenu(self)
        sel = set(self._model.selected_rows)

        if sel:
            all_excluded = sel.issubset(self._model.excluded_rows)
            if all_excluded:
                act_toggle_excl = menu.addAction(f"Include Selected Rows ({len(sel)})")
                act_toggle_excl.triggered.connect(lambda: self._include_rows(sel))
            else:
                act_toggle_excl = menu.addAction(f"Exclude Selected Rows ({len(sel)})")
                act_toggle_excl.triggered.connect(lambda: self._model.exclude_rows(sel))

        if self._model.excluded_rows:
            act_clear_excl = menu.addAction(
                f"Clear All Exclusions ({len(self._model.excluded_rows)})"
            )
            act_clear_excl.triggered.connect(self._model.clear_exclusions)

        menu.addSeparator()

        act_clear_sel = menu.addAction("Clear Selection")
        act_clear_sel.setEnabled(bool(sel))
        act_clear_sel.triggered.connect(lambda: self._model.set_selected_rows(set()))

        act_invert_sel = menu.addAction("Invert Selection")
        act_invert_sel.triggered.connect(self._invert_selection)

        menu.exec(self.table_view.viewport().mapToGlobal(pos))

    def _include_rows(self, rows: set[int]) -> None:
        self._model.excluded_rows -= rows
        self._model.rowStatesChanged.emit()

    def _invert_selection(self) -> None:
        all_rows = set(range(len(self._model.df)))
        self._model.set_selected_rows(all_rows - self._model.selected_rows)

    # --- Data Filter bar ---

    def _on_toggle_filter_bar(self, checked: bool) -> None:
        self.filter_bar.setVisible(checked)
        if not checked:
            self._clear_table_filter()

    def _apply_table_filter(self) -> None:
        col_name = str(self.combo_filter_col.currentData() or "")
        text = self.edit_filter_val.text()
        fail_only = self.chk_fail_only.isChecked()
        self._table_model.apply_filter(col_name, text, fail_only)
        self._sync_model_to_table(self._model.selected_rows)
        self._update_status_bar()

    def _clear_table_filter(self) -> None:
        self.combo_filter_col.blockSignals(True)
        self.combo_filter_col.setCurrentIndex(0)
        self.combo_filter_col.blockSignals(False)
        self.edit_filter_val.blockSignals(True)
        self.edit_filter_val.clear()
        self.edit_filter_val.blockSignals(False)
        self.chk_fail_only.blockSignals(True)
        self.chk_fail_only.setChecked(False)
        self.chk_fail_only.blockSignals(False)
        self._table_model.apply_filter("", "", False)
        self._sync_model_to_table(self._model.selected_rows)
        self._update_status_bar()

    # --- Toolbar actions ---

    def _on_open_stack(self) -> None:
        dlg = JMPStackDialog(self._model, lang=self._lang, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_model is not None:
            win = JMPDataTableWindow(dlg.result_model, lang=self._lang)
            self._child_windows.append(win)
            win.show()

    def _on_open_graph_builder(self) -> None:
        try:
            from jmp_graph_builder import JMPGraphBuilderWindow
        except ImportError as exc:
            QMessageBox.warning(
                self,
                "Graph Builder",
                f"Graph Builder module is not available:\n{exc}",
            )
            return
        gb = JMPGraphBuilderWindow(self._model, lang=self._lang, parent=None)
        gb._source_table_window = self
        self._child_windows.append(gb)
        gb.show()

    def _on_open_spec_limits(self) -> None:
        dlg = SpecLimitsDialog(self._model, parent=self)
        dlg.exec()

    def _on_open_topsub(self) -> None:
        from topsub_comparison_window import TopSubComparisonWindow

        win = TopSubComparisonWindow(language=self._lang)
        self._child_windows.append(win)
        win.show()

    def _on_open_flatness(self) -> None:
        from flatness_heatmap import FlatnessHeatmapWindow

        win = FlatnessHeatmapWindow(lang=self._lang)
        self._child_windows.append(win)
        win.show()

    def _on_export(self) -> None:
        default_name = f"{self._model.name.replace(' ', '_')}.xlsx"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Data Table",
            default_name,
            "Excel Workbook (*.xlsx);;CSV File (*.csv)",
        )
        if not path:
            return
        df_out = self._model.active_dataframe()
        out_path = Path(path)
        try:
            if out_path.suffix.lower() == ".csv":
                df_out.to_csv(out_path, index=False)
            else:
                if out_path.suffix.lower() != ".xlsx":
                    out_path = out_path.with_suffix(".xlsx")
                df_out.to_excel(out_path, index=False)
            self._status_bar.showMessage(f"Exported {len(df_out):,} rows to {out_path.name}", 5000)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", f"Failed to export table:\n{exc}")

    def _on_toggle_theme(self) -> None:
        next_theme = "dark" if get_current_theme() == "light" else "light"
        set_app_theme(next_theme)
        self._update_theme_button_text()
        self._table_model.refresh_row_states()

    def _update_theme_button_text(self) -> None:
        if get_current_theme() == "dark":
            self.btn_theme.setText("☀ Light")
        else:
            self.btn_theme.setText("☾ Dark")
