"""JMP-style Unit Mapping Launcher — Default Entry Window for Auto Chart - test new UI."""
from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from bm_parser import (
    detect_bm_structure,
    get_bm_sheet_names,
    parse_build_matrix_table1,
    parse_build_matrix_table2,
)
from cosmetic_charts import (
    auto_map_units,
    detect_best_mapping_key,
    detect_config_column,
    detect_key_column,
    map_build_matrix,
    numeric_columns,
    read_insight_raw_sheet,
)
from deduplication_fix import deduplicate_units
from flatness_heatmap import FlatnessHeatmapWindow
from i18n import DEFAULT_LANGUAGE, LANGUAGES, tr
from insight_raw_reader import preview_insight_raw_rows
from jmp_models import JMPDataTableModel
from topsub_comparison_window import TopSubComparisonWindow
from ui_shared import (
    GuidedTourDialog,
    HelpBadge,
    InsightHeaderDialog,
    MultiSheetDialog,
    apply_app_theme,
    apply_combo_filter,
    disable_wheel_on_combos,
    fit_window_to_screen,
    get_current_theme,
    make_filterable_combo,
    populate_filterable_combo,
    set_app_theme,
    set_status_message,
)
from version import APP_AUTHOR, APP_DISPLAY_TITLE, APP_NAME, APP_VERSION_TAG

DUPLICATE_MODES = [
    ("Keep last + NG", "dup_keep_last_ng"),
    ("Keep last", "dup_keep_last"),
    ("Keep first", "dup_keep_first"),
]


class JMPLauncherWindow(QMainWindow):
    """Spacious Unit Mapping Launcher that prepares data and opens JMP Data Table."""

    def __init__(self, language: str | None = None):
        super().__init__()
        self._settings = QSettings("HiroNguyen", "AutoChartingForCosmeticData")
        saved_lang = language or str(self._settings.value("language", DEFAULT_LANGUAGE))
        valid_codes = {code for code, _ in LANGUAGES}
        self._lang = saved_lang if saved_lang in valid_codes else DEFAULT_LANGUAGE

        apply_app_theme()
        self.setWindowTitle(APP_DISPLAY_TITLE)
        self.setMinimumSize(960, 620)
        fit_window_to_screen(self, 1360, 840)
        self._apply_window_icon()

        # Core state
        self.workbook_path: Path | None = None
        self.sheet_name: str = ""
        self.measurement_data: pd.DataFrame | None = None
        self.mapping_data: pd.DataFrame | None = None
        self.bm_path: Path | None = None
        self.bm_data: pd.DataFrame | None = None
        self._bm_config_col: str = ""
        self._bm_structure: dict | None = None
        self.data: pd.DataFrame | None = None
        self.mapping_info: dict | None = None
        self._mapping_added_cols: set[str] = set()
        self._bm_added_cols: set[str] = set()
        self._sheet_limits: dict[str, dict[str, float]] = {}

        self._child_windows: list[QMainWindow] = []
        self._heatmap_window: FlatnessHeatmapWindow | None = None
        self._last_status_key: str = "status_ready"
        self._last_status_kwargs: dict = {}

        self._build_ui()
        disable_wheel_on_combos(self)
        self._apply_language()

    def _apply_window_icon(self) -> None:
        base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        for candidate in (
            base_dir / "assets" / "app_icon.png",
            Path(__file__).resolve().parent / "assets" / "app_icon.png",
        ):
            if candidate.exists():
                self.setWindowIcon(QIcon(str(candidate)))
                break

    def _t(self, key: str, **kwargs) -> str:
        return tr(key, self._lang, **kwargs)

    # ── UI Construction ─────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Top Header Bar ──────────────────────────────────────────────────
        header = QFrame()
        header.setObjectName("topHeaderBar")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(16, 10, 16, 10)
        h_layout.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("appTitleLabel")
        self.version_badge = QLabel(APP_VERSION_TAG)
        self.version_badge.setObjectName("versionBadge")
        title_row.addWidget(self.title_label)
        title_row.addWidget(self.version_badge)
        title_row.addStretch(1)
        self.subtitle_label = QLabel()
        self.subtitle_label.setObjectName("subtleHint")
        title_col.addLayout(title_row)
        title_col.addWidget(self.subtitle_label)
        h_layout.addLayout(title_col)
        h_layout.addStretch(1)

        self.btn_topsub_mode = QPushButton()
        self.btn_topsub_mode.setObjectName("modeButton")
        self.btn_topsub_mode.clicked.connect(self.open_topsub_comparison)
        h_layout.addWidget(self.btn_topsub_mode)

        self.btn_heatmap_mode = QPushButton()
        self.btn_heatmap_mode.setObjectName("modeButton")
        self.btn_heatmap_mode.clicked.connect(self.open_flatness_heatmap)
        h_layout.addWidget(self.btn_heatmap_mode)

        self.btn_classic_mode = QPushButton("Classic Mode")
        self.btn_classic_mode.setObjectName("modeButton")
        self.btn_classic_mode.clicked.connect(self.open_classic_mode)
        h_layout.addWidget(self.btn_classic_mode)

        self.btn_theme = QPushButton()
        self.btn_theme.clicked.connect(self.toggle_theme)
        h_layout.addWidget(self.btn_theme)

        self.btn_guide = QPushButton()
        self.btn_guide.clicked.connect(self.open_guided_tour)
        h_layout.addWidget(self.btn_guide)

        self.lang_label = QLabel()
        self.lang_combo = QComboBox()
        for code, display in LANGUAGES:
            self.lang_combo.addItem(display, code)
        idx = next((i for i, (c, _) in enumerate(LANGUAGES) if c == self._lang), 0)
        self.lang_combo.setCurrentIndex(idx)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        h_layout.addWidget(self.lang_label)
        h_layout.addWidget(self.lang_combo)

        root.addWidget(header)

        # ── File Source Bar ─────────────────────────────────────────────────
        source_bar = QFrame()
        source_bar.setObjectName("fileSourceBar")
        s_layout = QHBoxLayout(source_bar)
        s_layout.setContentsMargins(16, 8, 16, 8)
        s_layout.setSpacing(8)

        self.open_meas_btn = QPushButton()
        self.open_meas_btn.setObjectName("accentSecondary")
        self.open_meas_btn.clicked.connect(self.open_measurements)
        s_layout.addWidget(self.open_meas_btn)

        self.data_label = QLabel()
        self.data_label.setObjectName("fileBadge")
        self.data_label.setMinimumWidth(150)
        self.data_label.setMaximumWidth(250)
        s_layout.addWidget(self.data_label)

        s_layout.addSpacing(6)
        self.open_map_btn = QPushButton()
        self.open_map_btn.clicked.connect(self.open_mapping)
        s_layout.addWidget(self.open_map_btn)

        self.mapping_label = QLabel()
        self.mapping_label.setObjectName("fileBadge")
        self.mapping_label.setMinimumWidth(130)
        self.mapping_label.setMaximumWidth(230)
        s_layout.addWidget(self.mapping_label)

        s_layout.addSpacing(6)
        self.open_bm_btn = QPushButton()
        self.open_bm_btn.clicked.connect(self.open_build_matrix)
        s_layout.addWidget(self.open_bm_btn)

        self.bm_label = QLabel()
        self.bm_label.setObjectName("fileBadge")
        self.bm_label.setMinimumWidth(130)
        self.bm_label.setMaximumWidth(230)
        s_layout.addWidget(self.bm_label)

        s_layout.addStretch(1)
        self.btn_reset = QPushButton()
        self.btn_reset.clicked.connect(self.start_over)
        s_layout.addWidget(self.btn_reset)
        root.addWidget(source_bar)

        # ── Main Body Splitter ──────────────────────────────────────────────
        body_wrap = QWidget()
        body_layout = QVBoxLayout(body_wrap)
        body_layout.setContentsMargins(14, 12, 14, 10)
        body_layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left Panel: Unit Mapping & Build Matrix Controls (scrollable)
        self.left_scroll_area = QScrollArea()
        self.left_scroll_area.setObjectName("inputControlsScrollArea")
        self.left_scroll_area.setWidgetResizable(True)
        self.left_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.left_scroll_area.setMinimumWidth(520)
        self.left_scroll_area.setMaximumWidth(640)
        self.left_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.left_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(2, 2, 12, 8)
        left_layout.setSpacing(12)

        self.grp_mapping = QGroupBox()
        map_form = QFormLayout(self.grp_mapping)
        map_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        map_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        map_form.setSpacing(10)
        map_form.setContentsMargins(14, 16, 14, 14)

        self.help_data = HelpBadge("", "", self)
        hdr_row = QHBoxLayout()
        hdr_row.addStretch(1)
        hdr_row.addWidget(self.help_data)
        map_form.addRow(hdr_row)

        self.lbl_unit_key = QLabel("Measurement File — SN Column")
        unit_wrap, self.unit_key_filter, self.unit_key = self._make_filterable_combo("Filter measurement columns...")
        map_form.addRow(self.lbl_unit_key, unit_wrap)

        self.lbl_mapping_key = QLabel("Mapping List — SN Column")
        map_wrap, self.mapping_key_filter, self.mapping_key = self._make_filterable_combo("Filter mapping columns...")
        map_form.addRow(self.lbl_mapping_key, map_wrap)

        fuzzy_row = QHBoxLayout()
        self.fuzzy_enabled = QCheckBox()
        self.fuzzy_enabled.setChecked(True)
        self.fuzzy_threshold = QDoubleSpinBox()
        self.fuzzy_threshold.setRange(0.50, 1.00)
        self.fuzzy_threshold.setSingleStep(0.05)
        self.fuzzy_threshold.setValue(0.85)
        self.fuzzy_threshold.setDecimals(2)
        fuzzy_row.addWidget(self.fuzzy_enabled)
        fuzzy_row.addWidget(self.fuzzy_threshold)
        map_form.addRow("", fuzzy_row)

        self.lbl_dup_mode = QLabel()
        self.duplicate_mode = QComboBox()
        self.duplicate_mode.setMinimumHeight(30)
        self.duplicate_mode.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for internal_val, tkey in DUPLICATE_MODES:
            self.duplicate_mode.addItem(self._t(tkey), internal_val)
        map_form.addRow(self.lbl_dup_mode, self.duplicate_mode)

        self.chk_dedup_on_open = QCheckBox("Deduplicate units when opening Data Table")
        self.chk_dedup_on_open.setChecked(True)
        map_form.addRow("", self.chk_dedup_on_open)

        self.auto_map_btn = QPushButton()
        self.auto_map_btn.setObjectName("accentSecondary")
        self.auto_map_btn.clicked.connect(self.run_mapping)
        map_form.addRow(self.auto_map_btn)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        map_form.addRow(sep)

        self.lbl_bm_sheet = QLabel("Build Matrix — Sheet")
        self.bm_sheet_combo = QComboBox()
        self.bm_sheet_combo.setMinimumHeight(30)
        self.bm_sheet_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.bm_sheet_combo.currentIndexChanged.connect(self._reload_build_matrix_from_selection)
        map_form.addRow(self.lbl_bm_sheet, self.bm_sheet_combo)

        self.lbl_bm_mode = QLabel("Build Matrix — Mode")
        self.bm_mode_combo = QComboBox()
        self.bm_mode_combo.setMinimumHeight(30)
        self.bm_mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.bm_mode_combo.addItem("Table 1 — Summary / Notes", "table1")
        self.bm_mode_combo.addItem("Table 2 — Detailed BOM (Component → Vendor)", "table2")
        self.bm_mode_combo.setCurrentIndex(1)
        self.bm_mode_combo.currentIndexChanged.connect(self._reload_build_matrix_from_selection)
        map_form.addRow(self.lbl_bm_mode, self.bm_mode_combo)

        self.lbl_bm_structure = QLabel("")
        self.lbl_bm_structure.setObjectName("subtleHint")
        self.lbl_bm_structure.setWordWrap(True)
        map_form.addRow("", self.lbl_bm_structure)

        self.lbl_bm_config = QLabel("Mapped Data — Config Column")
        bm_cfg_wrap, self.bm_config_filter, self.bm_config_key = self._make_filterable_combo("Filter config columns...")
        map_form.addRow(self.lbl_bm_config, bm_cfg_wrap)

        self.btn_bridge_bm = QPushButton()
        self.btn_bridge_bm.setObjectName("accentSecondary")
        self.btn_bridge_bm.clicked.connect(self.run_build_matrix_bridge)
        map_form.addRow(self.btn_bridge_bm)

        left_layout.addWidget(self.grp_mapping)

        # Primary CTA Card
        cta_card = QGroupBox("Launch Workspace")
        cta_layout = QVBoxLayout(cta_card)
        cta_layout.setContentsMargins(14, 16, 14, 14)
        cta_layout.setSpacing(8)

        self.lbl_cta_hint = QLabel(
            "Open your mapped dataset in the Data Table to inspect columns, "
            "stack measurement points, filter rows, and launch Drag & Drop Graph Builder."
        )
        self.lbl_cta_hint.setWordWrap(True)
        self.lbl_cta_hint.setObjectName("subtleHint")
        cta_layout.addWidget(self.lbl_cta_hint)

        self.btn_open_jmp_table = QPushButton("Open Data Table")
        self.btn_open_jmp_table.setObjectName("accentPrimary")
        self.btn_open_jmp_table.setMinimumHeight(46)
        self.btn_open_jmp_table.clicked.connect(self.open_data_table)
        cta_layout.addWidget(self.btn_open_jmp_table)

        self.btn_export_mapped_excel = QPushButton("Export Mapped Excel (.xlsx)")
        self.btn_export_mapped_excel.setObjectName("accentSecondary")
        self.btn_export_mapped_excel.setEnabled(False)
        self.btn_export_mapped_excel.clicked.connect(self.export_mapped_excel)
        cta_layout.addWidget(self.btn_export_mapped_excel)

        left_layout.addWidget(cta_card)
        left_layout.addStretch(1)
        self.left_scroll_area.setWidget(left_panel)
        splitter.addWidget(self.left_scroll_area)

        # Right Panel: Summary Metrics & Live Data Preview
        right_panel = QGroupBox("Dataset Summary & Preview")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(14, 16, 14, 14)
        right_layout.setSpacing(10)

        stats_bar = QHBoxLayout()
        stats_bar.setSpacing(12)
        self.lbl_stat_rows = QLabel("Rows: —")
        self.lbl_stat_cols = QLabel("Columns: —")
        self.lbl_stat_numeric = QLabel("Numeric: —")
        self.lbl_stat_specs = QLabel("Auto Specs: —")
        for lbl in (self.lbl_stat_rows, self.lbl_stat_cols, self.lbl_stat_numeric, self.lbl_stat_specs):
            lbl.setObjectName("fileBadge")
            stats_bar.addWidget(lbl)
        stats_bar.addStretch(1)
        right_layout.addLayout(stats_bar)

        self.preview_table = QTableWidget()
        self.preview_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.horizontalHeader().setStretchLastSection(False)
        self.preview_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        right_layout.addWidget(self.preview_table, 1)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([540, 820])
        body_layout.addWidget(splitter, 1)

        # ── Bottom Status Bar ───────────────────────────────────────────────
        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setTextVisible(False)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.version = QLabel()
        self.version.setObjectName("subtleHint")
        status_row.addWidget(self.progress)
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.version)
        body_layout.addLayout(status_row)

        root.addWidget(body_wrap, 1)

        # Shortcuts
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.open_measurements)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.open_data_table)

    # ── Language & Theme ────────────────────────────────────────────────────
    def _on_language_changed(self, index: int) -> None:
        code = self.lang_combo.itemData(index)
        if not code or code == self._lang:
            return
        self._lang = str(code)
        self._settings.setValue("language", self._lang)
        self._apply_language()

    def _apply_language(self) -> None:
        self.setWindowTitle(APP_DISPLAY_TITLE)
        self.subtitle_label.setText(self._t("app_subtitle"))
        self.lang_label.setText(self._t("language_label"))
        self.open_meas_btn.setText(self._t("open_measurements"))
        self.open_map_btn.setText(self._t("open_mapping"))
        self.open_bm_btn.setText(self._t("open_build_matrix"))
        self.btn_heatmap_mode.setText(self._t("btn_flatness_heatmap"))
        self.btn_topsub_mode.setText(self._t("mode_topsub_fatp"))
        self.btn_theme.setText(self._t("btn_theme_dark") if get_current_theme() == "light" else self._t("btn_theme_light"))
        self.btn_guide.setText(self._t("btn_guide"))
        self.btn_reset.setText(self._t("start_over"))
        self.help_data.set_help(self._t("sec_data_mapping"), self._t("help_sec_data"))

        if self.measurement_data is None:
            self.data_label.setText(self._t("meas_not_loaded"))
        if self.mapping_data is None:
            self.mapping_label.setText(self._t("mapping_optional"))
        if self.bm_data is None:
            self.bm_label.setText(self._t("bm_optional"))

        self.grp_mapping.setTitle(self._t("sec_data_mapping"))
        self.lbl_unit_key.setText("Measurement File — SN Column")
        self.lbl_mapping_key.setText("Mapping List — SN Column")
        self.fuzzy_enabled.setText(self._t("fuzzy_enable"))
        self.lbl_dup_mode.setText(self._t("duplicate_mode"))

        cur_dup = self.duplicate_mode.currentData()
        self.duplicate_mode.blockSignals(True)
        for i, (internal_val, tkey) in enumerate(DUPLICATE_MODES):
            self.duplicate_mode.setItemText(i, self._t(tkey))
            self.duplicate_mode.setItemData(i, internal_val)
        if cur_dup:
            idx = self.duplicate_mode.findData(cur_dup)
            if idx >= 0:
                self.duplicate_mode.setCurrentIndex(idx)
        self.duplicate_mode.blockSignals(False)

        self.auto_map_btn.setText(self._t("auto_map_btn"))
        self.lbl_bm_sheet.setText("Build Matrix — Sheet")
        self.lbl_bm_mode.setText("Build Matrix — Mode")
        self.lbl_bm_config.setText("Mapped Data — Config Column")
        self.btn_bridge_bm.setText(self._t("bm_bridge_btn"))
        self.version.setText(
            self._t("version_footer", app_name=APP_NAME, version=APP_VERSION_TAG, author=APP_AUTHOR)
        )
        if self._last_status_key:
            self.status.setText(self._t(self._last_status_key, **self._last_status_kwargs))

    def toggle_theme(self) -> None:
        nxt = "dark" if get_current_theme() == "light" else "light"
        set_app_theme(nxt, QApplication.instance())
        self.btn_theme.setText(self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light"))
        if self._heatmap_window is not None and self._heatmap_window.isVisible():
            self._heatmap_window.btn_theme.setText(
                self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light")
            )
            self._heatmap_window._rerender()

    # ── Status & Error Helpers ──────────────────────────────────────────────
    def _progress(self, value: int, message: str, *, level: str | None = None) -> None:
        self.progress.setValue(value)
        if level is None:
            msg_low = message.casefold()
            if "error" in msg_low or "failed" in msg_low:
                level = "error"
            elif "warning" in msg_low or "no " in msg_low:
                level = "warning"
            elif value >= 100:
                level = "ok"
            else:
                level = "info"
        set_status_message(self.status, message, level=level)
        self._last_status_key = ""

    def _error(self, message: str) -> None:
        self.progress.setValue(0)
        set_status_message(self.status, message, level="error")
        QMessageBox.critical(self, APP_NAME, message)

    # ── Quick-Launch Modes ──────────────────────────────────────────────────
    def open_topsub_comparison(self) -> None:
        self._child_windows = [w for w in self._child_windows if w.isVisible()]
        win = TopSubComparisonWindow(language=self._lang)
        win.show()
        self._child_windows.append(win)

    def open_flatness_heatmap(self) -> None:
        if self._heatmap_window is None:
            self._heatmap_window = FlatnessHeatmapWindow(lang=self._lang, parent=None)
        self._heatmap_window.show()
        self._heatmap_window.raise_()
        self._heatmap_window.activateWindow()

    def open_classic_mode(self) -> None:
        from auto_charting_app import AutoChartingWindow

        self._child_windows = [w for w in self._child_windows if w.isVisible()]
        win = AutoChartingWindow(language=self._lang)
        if self.data is not None and self.workbook_path is not None:
            win._set_measurements(
                self.workbook_path,
                self.data.copy(),
                self.sheet_name or "Sheet1",
                limits=self._sheet_limits,
            )
        win.show()
        self._child_windows.append(win)

    def open_guided_tour(self) -> None:
        steps = [
            (self._t("sec_data_mapping"), self._t("help_sec_data")),
            ("Open Data Table", "Click 'Open Data Table' to inspect your dataset, stack measurement columns, and launch Drag & Drop Graph Builder."),
            ("Top Sub vs FATP & Flatness", "Use the top bar buttons to launch Top Sub vs FATP comparison or 2D/3D Flatness Heatmap."),
        ]
        GuidedTourDialog(steps, title=self._t("btn_guide"), parent=self).exec()

    # ── File Loading ────────────────────────────────────────────────────────
    def open_measurements(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(self, self._t("dlg_open_meas"), "", "Excel (*.xlsx *.xlsm)")
            if not path:
                return
            sheets = pd.ExcelFile(path).sheet_names
            dialog = MultiSheetDialog(sheets, self._lang, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            chosen = dialog.selected()
            if not chosen:
                return

            preview_rows, suggested = preview_insight_raw_rows(path, chosen[0], max_rows=50, max_cols=30)
            hdr_dialog = InsightHeaderDialog(
                preview_rows,
                suggested,
                self._lang,
                self,
                load_more_cb=lambda n: preview_insight_raw_rows(path, chosen[0], max_rows=n, max_cols=30)[0],
            )
            if hdr_dialog.exec() != QDialog.DialogCode.Accepted:
                return
            header_row = hdr_dialog.header_row()

            if len(chosen) > 1 and QMessageBox.question(
                self,
                self._t("dlg_select_sheets_title"),
                self._t("dlg_multi_sheets_q", count=len(chosen)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            ) == QMessageBox.StandardButton.Cancel:
                return

            for sheet in chosen:
                frame, limits = read_insight_raw_sheet(path, sheet, header_row, return_limits=True)
                if len(chosen) == 1:
                    self._set_measurements(Path(path), frame, sheet, limits=limits, skipped_limit_rows=0)
                else:
                    child = JMPLauncherWindow(language=self._lang)
                    child._set_measurements(Path(path), frame, sheet, limits=limits, skipped_limit_rows=0)
                    child.show()
                    self._child_windows.append(child)
        except Exception as exc:
            self._error(str(exc))

    def _set_measurements(
        self,
        path: Path,
        frame: pd.DataFrame,
        sheet: str,
        *,
        limits: dict[str, dict[str, float]] | None = None,
        skipped_limit_rows: int = 0,
    ) -> None:
        self.workbook_path = path
        self.sheet_name = sheet
        self.measurement_data = frame
        self.data = frame.copy()
        self._mapping_added_cols = set()
        self._bm_added_cols = set()
        self._sheet_limits = dict(limits or {})
        self.data_label.setText(f"{path.name} — {sheet} ({len(frame):,})")
        self._refresh_controls()
        extra = self._t("status_skipped_limits", n=skipped_limit_rows) if skipped_limit_rows else ""
        self._progress(100, self._t("status_loaded_rows", rows=len(frame), sheet=sheet, extra=extra), level="ok")

    def open_mapping(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(self, self._t("dlg_open_map"), "", "Excel (*.xlsx *.xlsm)")
            if not path:
                return
            sheets = pd.ExcelFile(path).sheet_names
            sheet = sheets[0]
            if len(sheets) > 1:
                sheet, ok = QInputDialog.getItem(self, self._t("dlg_open_map"), "Sheet:", sheets, 0, False)
                if not ok:
                    return
            self.mapping_data = pd.read_excel(path, sheet_name=sheet)
            self.mapping_label.setText(f"{Path(path).name} — {sheet}")
            self._refresh_mapping_key_combo()
            self._progress(100, self._t("status_mapping_loaded", rows=len(self.mapping_data)), level="ok")
        except Exception as exc:
            self._error(str(exc))

    def open_build_matrix(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(
                self, self._t("dlg_open_bm"), "", "Excel / CSV (*.xlsx *.xlsm *.csv *.tsv)"
            )
            if not path:
                return
            self.bm_path = Path(path)
            sheets = get_bm_sheet_names(path)
            self.bm_sheet_combo.blockSignals(True)
            self.bm_sheet_combo.clear()
            if sheets:
                self.bm_sheet_combo.addItems(sheets)
                default_idx = next((i for i, s in enumerate(sheets) if s.strip().casefold() == "fatp"), 0)
                self.bm_sheet_combo.setCurrentIndex(default_idx)
            self.bm_sheet_combo.blockSignals(False)
            self._reload_build_matrix_from_selection()
        except Exception as exc:
            self._error(str(exc))

    def _reload_build_matrix_from_selection(self) -> None:
        if self.bm_path is None:
            return
        try:
            path_str = str(self.bm_path)
            sheet = self.bm_sheet_combo.currentText() or None
            mode = str(self.bm_mode_combo.currentData() or "table2")
            struct = detect_bm_structure(path_str, sheet)
            self._bm_structure = struct
            if mode == "table1":
                df_bm, cfg_col, meta = parse_build_matrix_table1(path_str, sheet)
            else:
                df_bm, cfg_col, meta = parse_build_matrix_table2(path_str, sheet)

            self.bm_data = df_bm
            self._bm_config_col = cfg_col
            sheet_disp = struct.get("sheet_name") or (sheet or "Sheet1")
            self.bm_label.setText(f"{self.bm_path.name} — {sheet_disp} ({len(df_bm)})")
            self.lbl_bm_structure.setText(struct.get("summary", ""))
            self._refresh_bm_config_combo()
            self._progress(
                100,
                self._t("status_bm_loaded", rows=len(self.bm_data), cols=len(self.bm_data.columns)),
                level="ok",
            )
        except Exception as exc:
            self._error(str(exc))

    # ── Combo Refresh & Mapping ─────────────────────────────────────────────
    def _make_filterable_combo(self, placeholder: str = "Filter...") -> tuple[QWidget, QLineEdit, QComboBox]:
        return make_filterable_combo(placeholder)

    @staticmethod
    def _apply_combo_filter(combo: QComboBox, filter_text: str) -> None:
        apply_combo_filter(combo, filter_text)

    @staticmethod
    def _combo(combo: QComboBox, names: list[str], selected: str = "") -> None:
        populate_filterable_combo(combo, names, selected)

    def _refresh_mapping_key_combo(self) -> None:
        if self.mapping_data is None:
            return
        best = detect_best_mapping_key(self.measurement_data, self.unit_key.currentText(), self.mapping_data) or ""
        self._combo(self.mapping_key, [str(c) for c in self.mapping_data.columns], best)

    def _refresh_bm_config_combo(self) -> None:
        if self.data is None:
            return
        names = [str(c) for c in self.data.columns]
        preferred = "Configs" if "Configs" in names else (detect_config_column(self.data) or "")
        self._combo(self.bm_config_key, names, preferred)

    def _refresh_controls(self) -> None:
        if self.measurement_data is None or self.data is None:
            return
        prev_unit_key = self.unit_key.currentText()
        detected_key = detect_key_column(self.measurement_data) or ""
        self._combo(
            self.unit_key,
            [str(c) for c in self.measurement_data.columns],
            prev_unit_key if prev_unit_key in self.measurement_data.columns else detected_key,
        )
        self._refresh_mapping_key_combo()
        self._refresh_bm_config_combo()
        self._update_preview()

    def _update_preview(self) -> None:
        has_data = self.data is not None
        self.btn_export_mapped_excel.setEnabled(has_data)
        if self.data is None:
            self.lbl_stat_rows.setText("Rows: —")
            self.lbl_stat_cols.setText("Columns: —")
            self.lbl_stat_numeric.setText("Numeric: —")
            self.lbl_stat_specs.setText("Auto Specs: —")
            self.preview_table.setRowCount(0)
            self.preview_table.setColumnCount(0)
            return

        num_cols = numeric_columns(self.data)
        self.lbl_stat_rows.setText(f"Rows: {len(self.data):,}")
        self.lbl_stat_cols.setText(f"Columns: {len(self.data.columns):,}")
        self.lbl_stat_numeric.setText(f"Numeric: {len(num_cols):,}")
        self.lbl_stat_specs.setText(f"Auto Specs: {len(self._sheet_limits):,}")

        preview_df = self.data.head(50)
        cols = [str(c) for c in preview_df.columns]
        self.preview_table.setColumnCount(len(cols))
        self.preview_table.setHorizontalHeaderLabels(cols)
        self.preview_table.setRowCount(len(preview_df))
        for r_idx in range(len(preview_df)):
            for c_idx in range(len(cols)):
                val = preview_df.iloc[r_idx, c_idx]
                text = "" if pd.isna(val) else str(val)
                self.preview_table.setItem(r_idx, c_idx, QTableWidgetItem(text))

    def run_mapping(self) -> None:
        if self.measurement_data is None or self.mapping_data is None:
            self._error(self._t("err_load_both_first"))
            return
        try:
            self.data, self.mapping_info = auto_map_units(
                self.measurement_data,
                self.mapping_data,
                self.unit_key.currentText(),
                self.mapping_key.currentText(),
                fuzzy=self.fuzzy_enabled.isChecked(),
                fuzzy_threshold=self.fuzzy_threshold.value(),
            )
            self._mapping_added_cols = set(self.mapping_info.get("mapped_columns", []))
            self._bm_added_cols = set()
            self._refresh_controls()
            matched_n = int(self.mapping_info["matched_rows"])
            rate_pct = float(self.mapping_info["match_rate_pct"])
            if matched_n == 0:
                self._progress(100, self._t("status_mapping_zero"), level="error")
            elif rate_pct < 50.0:
                self._progress(
                    100,
                    self._t(
                        "status_mapping_low",
                        matched=matched_n,
                        total=self.mapping_info["unit_rows"],
                        rate=rate_pct,
                    ),
                    level="warning",
                )
            else:
                self._progress(
                    100,
                    self._t(
                        "status_mapped",
                        matched=matched_n,
                        total=self.mapping_info["unit_rows"],
                        rate=rate_pct,
                        fuzzy=self.mapping_info["fuzzy_matches"],
                    ),
                    level="ok",
                )
        except Exception as exc:
            self._error(str(exc))

    def run_build_matrix_bridge(self) -> None:
        if self.data is None or self.bm_data is None:
            self._error("Load measurement/mapping data and Build Matrix first.")
            return
        try:
            cfg_col = self.bm_config_key.currentText() or detect_config_column(self.data)
            self.data, bm_info = map_build_matrix(
                self.data,
                self.bm_data,
                data_config_col=cfg_col,
                bm_config_col=self._bm_config_col or None,
            )
            self._bm_added_cols |= set(bm_info.get("bm_columns", []))
            self._refresh_controls()
            self._progress(
                100,
                self._t(
                    "status_bm_bridged",
                    matched=bm_info["matched_rows"],
                    total=bm_info["unit_rows"],
                    rate=bm_info["match_rate_pct"],
                    cols=len(bm_info["bm_columns"]),
                ),
                level="ok",
            )
        except Exception as exc:
            self._error(str(exc))

    # ── Open JMP Data Table ─────────────────────────────────────────────────
    def build_jmp_model(self) -> JMPDataTableModel:
        """Build a JMPDataTableModel from the current mapped/raw dataset and extracted sheet specs."""
        if self.data is None:
            raise ValueError(self._t("err_load_meas_first"))

        df_out = self.data.copy()
        sn_col = self.unit_key.currentText() or (detect_key_column(df_out) or "")

        specs_by_col: dict[str, dict[str, float | None]] = {}
        for col, entry in self._sheet_limits.items():
            if col in df_out.columns:
                specs_by_col[str(col)] = {
                    "LSL": entry.get("LSL"),
                    "Target": entry.get("Target"),
                    "USL": entry.get("USL"),
                }

        if self.chk_dedup_on_open.isChecked() and sn_col and sn_col in df_out.columns:
            dup_mode = str(self.duplicate_mode.currentData() or "Keep last + NG")
            spec_cols = [c for c in specs_by_col if c in df_out.columns]
            if spec_cols:
                fail_mask = JMPDataTableModel(
                    df=df_out,
                    specs_by_col=specs_by_col,
                ).compute_fail_mask(spec_cols)
            else:
                fail_mask = None
            df_out = deduplicate_units(df_out, sn_col, dup_mode, fail_mask)

        raw_cols = set(self.measurement_data.columns) if self.measurement_data is not None else set()
        column_sources: dict[str, str] = {}
        for c in df_out.columns:
            cs = str(c)
            if cs in self._bm_added_cols:
                column_sources[cs] = "BM"
            elif cs in self._mapping_added_cols:
                column_sources[cs] = "ML"
            elif cs in raw_cols:
                column_sources[cs] = "Raw"

        table_name = self.sheet_name or (self.workbook_path.stem if self.workbook_path else "Data Table")
        source_info = f"{self.workbook_path.name} — {self.sheet_name}" if self.workbook_path else ""
        return JMPDataTableModel(
            df=df_out,
            name=table_name,
            source_info=source_info,
            specs_by_col=specs_by_col,
            sn_column=sn_col,
            column_sources=column_sources,
        )

    def open_data_table(self) -> None:
        if self.data is None:
            self._error(self._t("err_load_meas_first"))
            return
        try:
            from jmp_data_table import JMPDataTableWindow

            model = self.build_jmp_model()
            self._child_windows = [w for w in self._child_windows if w.isVisible()]
            win = JMPDataTableWindow(model, lang=self._lang)
            win.show()
            self._child_windows.append(win)
            self._progress(100, f"Opened Data Table: {model.name} ({len(model.df):,} rows)", level="ok")
        except Exception as exc:
            self._error(str(exc))

    def export_mapped_excel(self) -> None:
        if self.data is None:
            self._error(self._t("err_load_meas_first"))
            return
        try:
            default_stem = self.workbook_path.stem if self.workbook_path else "mapped_data"
            default_name = f"{default_stem}_mapped.xlsx"
            out_path, _ = QFileDialog.getSaveFileName(self, "Export Mapped Excel", default_name, "Excel (*.xlsx)")
            if not out_path:
                return
            if not out_path.lower().endswith(".xlsx"):
                out_path += ".xlsx"
            df_export = self.build_jmp_model().export_dataframe()
            df_export.to_excel(out_path, index=False)
            self._progress(100, f"Exported mapped Excel ({len(df_export):,} rows) to {Path(out_path).name}", level="ok")
        except Exception as exc:
            self._error(str(exc))

    def start_over(self) -> None:
        self.workbook_path = None
        self.sheet_name = ""
        self.measurement_data = None
        self.mapping_data = None
        self.bm_path = None
        self.bm_data = None
        self._bm_config_col = ""
        self._bm_structure = None
        self.data = None
        self.mapping_info = None
        self._mapping_added_cols = set()
        self._bm_added_cols = set()
        self._sheet_limits = {}
        self.data_label.setText(self._t("meas_not_loaded"))
        self.mapping_label.setText(self._t("mapping_optional"))
        self.bm_label.setText(self._t("bm_optional"))
        self.lbl_bm_structure.setText("")
        self.bm_sheet_combo.clear()
        for flt in (self.unit_key_filter, self.mapping_key_filter, self.bm_config_filter):
            flt.clear()
        for cb in (self.unit_key, self.mapping_key, self.bm_config_key):
            cb.setProperty("_all_items", [])
            cb.clear()
        self._update_preview()
        self._progress(0, self._t("status_reset"), level="info")
