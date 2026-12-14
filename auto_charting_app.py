"""Auto Charting for Cosmetic Data — Modern Multilingual Desktop Application."""
from __future__ import annotations

from pathlib import Path
import sys

from matplotlib.figure import Figure
import numpy as np
import pandas as pd
from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QIcon, QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from chart_viewer import ChartOptionsDialog, ChartPreviewView, UnitHighlightCard, figure_to_pixmap
from bm_parser import (
    detect_bm_structure,
    get_bm_sheet_names,
    parse_build_matrix_table1,
    parse_build_matrix_table2,
)
from cosmetic_charts import (
    CHART_TYPES,
    SPEC_COLUMNS,
    ChartStyleOptions,
    analyze_measurements,
    auto_map_units,
    build_spec_rows_from_sheet_limits,
    compose_pass_fail_data,
    compute_row_fail_mask,
    deduplicate_units,
    detect_best_mapping_key,
    detect_config_column,
    detect_group_column,
    detect_key_column,
    export_engineering_charts,
    export_pdf_report,
    export_pptx_report,
    fail_sn_list,
    fail_sn_summary_table,
    map_build_matrix,
    numeric_columns,
    read_build_matrix_sheet,
    read_insight_raw_sheet,
    read_measurement_sheet,
    render_boxplot_facets,
    render_chart,
    render_facet_chart,
    spec_limits_for_columns,
    vendor_commonality_summary,
)
from flatness_heatmap import FlatnessHeatmapWindow
from i18n import DEFAULT_LANGUAGE, LANGUAGES, tr
from insight_raw_reader import list_workbook_sheets, preview_insight_raw_rows, read_tabular_sheet
from topsub_comparison_window import TopSubComparisonWindow
from ui_shared import (
    APP_STYLESHEET,
    ExportOptionsDialog,
    GuidedTourDialog,
    HelpBadge,
    InsightHeaderDialog,
    MultiSheetDialog,
    TableZoomFilter,
    apply_app_theme,
    disable_wheel_on_combos,
    filter_vendor_breakdown_fields,
    fit_window_to_screen,
    get_current_theme,
    make_filterable_combo,
    populate_filterable_combo,
    refresh_status_message_theme,
    set_app_theme,
    set_status_message,
)
from version import APP_AUTHOR, APP_DISPLAY_TITLE, APP_NAME, APP_VERSION_TAG

DUPLICATE_MODES = [
    ("Keep last + NG", "dup_keep_last_ng"),
    ("Keep last", "dup_keep_last"),
    ("Keep first", "dup_keep_first"),
]


class AutoChartingWindow(QMainWindow):
    """Main desktop window for Auto Charting for Cosmetic Data (Map by Vendors mode)."""

    def __init__(self, language: str | None = None):
        super().__init__()
        self._settings = QSettings("HiroNguyen", "AutoChartingForCosmeticData")
        saved_lang = language or str(self._settings.value("language", DEFAULT_LANGUAGE))
        valid_codes = {code for code, _ in LANGUAGES}
        self._lang = saved_lang if saved_lang in valid_codes else DEFAULT_LANGUAGE

        apply_app_theme()
        self.setWindowTitle(APP_DISPLAY_TITLE)
        self.setMinimumSize(960, 620)
        fit_window_to_screen(self, 1500, 920)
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

        # Chart & report state
        self._last_stats: pd.DataFrame | None = None
        self._last_overall: dict | None = None
        self._last_summary: pd.DataFrame = pd.DataFrame()
        self._last_failures: pd.DataFrame = pd.DataFrame()
        self._last_specs: list[dict] = []
        self._chart_figures: dict[str, Figure] = {}
        self._pixmap_cache: dict[str, object] = {}
        self._chart_names: list[str] = []
        self._page: int = 0
        self._stretch_x: float = 1.0
        self._stretch_y: float = 1.0
        self._chart_data: pd.DataFrame | None = None
        self._full_filtered_data: pd.DataFrame | None = None
        self._chart_context: dict | None = None
        self._fail_selection_ready: bool = False
        self._selected_column_set: set[str] = set()
        self._all_numeric_cols: list[str] = []
        self._child_windows: list[QMainWindow] = []
        self._last_status_key: str = "status_ready"
        self._last_status_kwargs: dict = {}

        self._last_vendor_col = ""
        self._last_facet_col = ""
        self._heatmap_window: FlatnessHeatmapWindow | None = None
        self._stretch_commit_timer = QTimer(self)
        self._stretch_commit_timer.setSingleShot(True)
        self._stretch_commit_timer.setInterval(150)
        self._stretch_commit_timer.timeout.connect(self._on_stretch_committed)
        self._build_ui()
        disable_wheel_on_combos(self)
        self._apply_language()
        self._spec_mode_changed()

    def _apply_window_icon(self) -> None:
        base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        for candidate in (base_dir / "assets" / "app_icon.png", Path(__file__).resolve().parent / "assets" / "app_icon.png"):
            if candidate.exists():
                self.setWindowIcon(QIcon(str(candidate)))
                break

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Top Header Bar + File Source Strip ──────────────────────────────
        header = QFrame()
        header.setObjectName("topHeaderBar")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(14, 8, 14, 8)
        h_layout.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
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

        self.btn_heatmap_mode = QPushButton()
        self.btn_heatmap_mode.setObjectName("modeButton")
        self.btn_heatmap_mode.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_heatmap_mode.clicked.connect(self.open_flatness_heatmap)
        h_layout.addWidget(self.btn_heatmap_mode)

        self.btn_topsub_mode = QPushButton()
        self.btn_topsub_mode.setObjectName("modeButton")
        self.btn_topsub_mode.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_topsub_mode.clicked.connect(self.open_topsub_comparison)
        h_layout.addWidget(self.btn_topsub_mode)

        self.btn_theme = QPushButton()
        self.btn_theme.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_theme.clicked.connect(self.toggle_theme)
        h_layout.addWidget(self.btn_theme)

        self.btn_reset = QPushButton()
        self.btn_reset.setObjectName("dangerSubtle")
        self.btn_reset.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_reset.clicked.connect(self.start_over)
        h_layout.addWidget(self.btn_reset)

        self.btn_guide = QPushButton()
        self.btn_guide.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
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

        source_bar = QFrame()
        source_bar.setObjectName("fileSourceBar")
        s_layout = QHBoxLayout(source_bar)
        s_layout.setContentsMargins(14, 6, 14, 6)
        s_layout.setSpacing(8)

        self.open_meas_btn = QPushButton()
        self.open_meas_btn.setObjectName("accentSecondary")
        self.open_meas_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.open_meas_btn.clicked.connect(self.open_measurements)
        s_layout.addWidget(self.open_meas_btn)

        self.data_label = QLabel()
        self.data_label.setObjectName("fileBadge")
        self.data_label.setMinimumWidth(70)
        self.data_label.setMaximumWidth(260)
        self.data_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        s_layout.addWidget(self.data_label, 1)

        s_layout.addSpacing(4)
        self.open_map_btn = QPushButton()
        self.open_map_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.open_map_btn.clicked.connect(self.open_mapping)
        s_layout.addWidget(self.open_map_btn)

        self.mapping_label = QLabel()
        self.mapping_label.setObjectName("fileBadge")
        self.mapping_label.setMinimumWidth(70)
        self.mapping_label.setMaximumWidth(240)
        self.mapping_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        s_layout.addWidget(self.mapping_label, 1)

        s_layout.addSpacing(4)
        self.open_bm_btn = QPushButton()
        self.open_bm_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.open_bm_btn.clicked.connect(self.open_build_matrix)
        s_layout.addWidget(self.open_bm_btn)

        self.bm_label = QLabel()
        self.bm_label.setObjectName("fileBadge")
        self.bm_label.setMinimumWidth(70)
        self.bm_label.setMaximumWidth(240)
        self.bm_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        s_layout.addWidget(self.bm_label, 1)
        s_layout.addStretch(1)

        root.addWidget(source_bar)

        # ── Main Body Splitter ──────────────────────────────────────────────
        body_wrap = QWidget()
        body_layout = QVBoxLayout(body_wrap)
        body_layout.setContentsMargins(10, 10, 10, 8)
        body_layout.setSpacing(8)

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)

        # Left Panel (Scrollable parameter cards)
        self.input_scroll_area = QScrollArea()
        self.input_scroll_area.setObjectName("inputControlsScrollArea")
        self.input_scroll_area.setWidgetResizable(True)
        self.input_scroll_area.setMinimumWidth(360)
        self.input_scroll_area.setMaximumWidth(560)
        self.input_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.input_scroll_area.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

        controls_container = QWidget()
        controls_layout = QVBoxLayout(controls_container)
        controls_layout.setContentsMargins(4, 2, 8, 12)
        controls_layout.setSpacing(10)

        # Card 1: Data, Unit Mapping & Build Matrix
        self.grp_mapping = QGroupBox()
        f1 = QFormLayout(self.grp_mapping)
        f1.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        f1.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        f1.setSpacing(6)
        self.help_data = HelpBadge("", "", self)
        hdr_h1 = QHBoxLayout()
        hdr_h1.addStretch(1)
        hdr_h1.addWidget(self.help_data)
        f1.addRow(hdr_h1)
        unit_wrap, self.unit_key_filter, self.unit_key = make_filterable_combo("Filter measurement columns...")
        map_wrap, self.mapping_key_filter, self.mapping_key = make_filterable_combo("Filter mapping columns...")
        self.lbl_unit_key = QLabel("Measurement File — SN Column")
        self.lbl_mapping_key = QLabel("Mapping List — SN Column")
        f1.addRow(self.lbl_unit_key, unit_wrap)
        f1.addRow(self.lbl_mapping_key, map_wrap)

        fuzzy_row = QHBoxLayout()
        self.fuzzy_enabled = QCheckBox()
        self.fuzzy_threshold = QSpinBox()
        self.fuzzy_threshold.setRange(50, 100)
        self.fuzzy_threshold.setValue(90)
        self.fuzzy_threshold.setSuffix("%")
        self.fuzzy_threshold.setFixedWidth(74)
        fuzzy_row.addWidget(self.fuzzy_enabled, 1)
        fuzzy_row.addWidget(self.fuzzy_threshold)
        f1.addRow(fuzzy_row)

        self.duplicate_mode = QComboBox()
        self.duplicate_mode.setMinimumHeight(30)
        self.duplicate_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.duplicate_mode.setMinimumContentsLength(6)
        self.duplicate_mode.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for internal_mode, _ in DUPLICATE_MODES:
            self.duplicate_mode.addItem(internal_mode, internal_mode)
        self.lbl_dup_mode = QLabel()
        f1.addRow(self.lbl_dup_mode, self.duplicate_mode)

        self.auto_map_btn = QPushButton()
        self.auto_map_btn.setObjectName("accentSecondary")
        self.auto_map_btn.clicked.connect(self.run_mapping)
        f1.addRow(self.auto_map_btn)

        # Build Matrix bridge controls (2-part parser + searchable config selector)
        self.lbl_bm_sheet = QLabel("Build Matrix — Sheet")
        self.bm_sheet_combo = QComboBox()
        self.bm_sheet_combo.setMinimumHeight(30)
        self.bm_sheet_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.bm_sheet_combo.currentIndexChanged.connect(self._reload_build_matrix_from_selection)
        f1.addRow(self.lbl_bm_sheet, self.bm_sheet_combo)

        self.lbl_bm_mode = QLabel("Build Matrix — Mode")
        self.bm_mode_combo = QComboBox()
        self.bm_mode_combo.setMinimumHeight(30)
        self.bm_mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.bm_mode_combo.addItem("Table 1 — Summary / Notes", "table1")
        self.bm_mode_combo.addItem("Table 2 — Detailed BOM (Component → Vendor)", "table2")
        self.bm_mode_combo.setCurrentIndex(1)
        self.bm_mode_combo.currentIndexChanged.connect(self._reload_build_matrix_from_selection)
        f1.addRow(self.lbl_bm_mode, self.bm_mode_combo)

        self.lbl_bm_structure = QLabel("")
        self.lbl_bm_structure.setObjectName("mutedLabel")
        self.lbl_bm_structure.setWordWrap(True)
        f1.addRow("", self.lbl_bm_structure)

        self.lbl_bm_config = QLabel("Mapped Data — Config Column")
        bm_cfg_wrap, self.bm_config_filter, self.bm_config_key = make_filterable_combo("Filter config columns...")
        f1.addRow(self.lbl_bm_config, bm_cfg_wrap)

        self.btn_bridge_bm = QPushButton()
        self.btn_bridge_bm.setObjectName("accentSecondary")
        self.btn_bridge_bm.clicked.connect(self.run_build_matrix_bridge)
        f1.addRow(self.btn_bridge_bm)

        self.btn_export_mapped_excel = QPushButton("Export Mapped Excel (.xlsx)")
        self.btn_export_mapped_excel.setObjectName("accentSecondary")
        self.btn_export_mapped_excel.setEnabled(False)
        self.btn_export_mapped_excel.clicked.connect(self.export_mapped_excel)
        f1.addRow(self.btn_export_mapped_excel)
        controls_layout.addWidget(self.grp_mapping)

        # Card 2: Vendor & Breakdown Filters (with keyword search + Mapping vendor-only filter)
        self.grp_grouping = QGroupBox()
        f2 = QFormLayout(self.grp_grouping)
        f2.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        f2.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        f2.setSpacing(6)
        self.help_vendor = HelpBadge("", "", self)
        hdr_h2 = QHBoxLayout()
        hdr_h2.addStretch(1)
        hdr_h2.addWidget(self.help_vendor)
        f2.addRow(hdr_h2)
        self.lbl_vendor_field = QLabel()
        self.vendor_field_search = QLineEdit()
        self.vendor_field_search.setClearButtonEnabled(True)
        self.vendor_field_search.textChanged.connect(self._populate_vendor_breakdown_combos)
        self.vendor_column = QComboBox()
        self.vendor_column.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.vendor_column.setMinimumContentsLength(6)
        self.vendor_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        f2.addRow(self.lbl_vendor_field, self.vendor_field_search)
        f2.addRow("", self.vendor_column)

        v_box = QVBoxLayout()
        v_box.setSpacing(3)
        v_hdr = QHBoxLayout()
        self.lbl_vendor_values = QLabel()
        self.btn_v_all = QPushButton()
        self.btn_v_all.setObjectName("miniLinkButton")
        self.btn_v_none = QPushButton()
        self.btn_v_none.setObjectName("miniLinkButton")
        self.btn_v_all.clicked.connect(lambda: self._check_all_list(self.vendor_values, True))
        self.btn_v_none.clicked.connect(lambda: self._check_all_list(self.vendor_values, False))
        v_hdr.addWidget(self.lbl_vendor_values)
        v_hdr.addStretch(1)
        v_hdr.addWidget(self.btn_v_all)
        v_hdr.addWidget(self.btn_v_none)
        self.vendor_values = QListWidget()
        self.vendor_values.setMinimumHeight(74)
        self.vendor_values.setMaximumHeight(105)
        v_box.addLayout(v_hdr)
        v_box.addWidget(self.vendor_values)
        f2.addRow(v_box)

        self.lbl_breakdown_field = QLabel()
        self.facet_field_search = QLineEdit()
        self.facet_field_search.setClearButtonEnabled(True)
        self.facet_field_search.textChanged.connect(self._populate_vendor_breakdown_combos)
        self.facet_column = QComboBox()
        self.facet_column.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.facet_column.setMinimumContentsLength(6)
        self.facet_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        f2.addRow(self.lbl_breakdown_field, self.facet_field_search)
        f2.addRow("", self.facet_column)

        b_box = QVBoxLayout()
        b_hdr = QHBoxLayout()
        self.lbl_breakdown_values = QLabel()
        self.btn_b_all = QPushButton()
        self.btn_b_all.setObjectName("miniLinkButton")
        self.btn_b_none = QPushButton()
        self.btn_b_none.setObjectName("miniLinkButton")
        self.btn_b_all.clicked.connect(lambda: self._check_all_list(self.facet_values, True))
        self.btn_b_none.clicked.connect(lambda: self._check_all_list(self.facet_values, False))
        b_hdr.addWidget(self.lbl_breakdown_values)
        b_hdr.addStretch(1)
        b_hdr.addWidget(self.btn_b_all)
        b_hdr.addWidget(self.btn_b_none)
        self.facet_values = QListWidget()
        self.facet_values.setMinimumHeight(74)
        self.facet_values.setMaximumHeight(105)
        b_box.addLayout(b_hdr)
        b_box.addWidget(self.facet_values)
        f2.addRow(b_box)
        controls_layout.addWidget(self.grp_grouping)

        # Card 3: Chart Types & Measurement Points
        self.grp_charts = QGroupBox()
        c3 = QVBoxLayout(self.grp_charts)
        c3.setSpacing(6)
        self.help_charts = HelpBadge("", "", self)
        c3_top = QHBoxLayout()
        self.lbl_chart_types = QLabel()
        c3_top.addWidget(self.lbl_chart_types)
        c3_top.addStretch(1)
        c3_top.addWidget(self.help_charts)
        c3.addLayout(c3_top)
        self.chart_checks = QListWidget()
        self.chart_checks.setMinimumHeight(115)
        self.chart_checks.setMaximumHeight(145)
        for idx_c, name in enumerate(CHART_TYPES):
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if idx_c == 0 else Qt.CheckState.Unchecked)
            self.chart_checks.addItem(item)
        self.chart_checks.itemChanged.connect(self._mark_ready)
        c3.addWidget(self.chart_checks)

        col_hdr = QHBoxLayout()
        self.lbl_numeric_cols = QLabel()
        self.lbl_col_count = QLabel()
        self.lbl_col_count.setObjectName("subtleHint")
        self.btn_col_vis = QPushButton()
        self.btn_col_vis.setObjectName("miniLinkButton")
        self.btn_col_clear = QPushButton()
        self.btn_col_clear.setObjectName("miniLinkButton")
        self.btn_col_vis.clicked.connect(self._select_visible_columns)
        self.btn_col_clear.clicked.connect(self._clear_selected_columns)
        col_hdr.addWidget(self.lbl_numeric_cols)
        col_hdr.addStretch(1)
        col_hdr.addWidget(self.lbl_col_count)
        col_hdr.addWidget(self.btn_col_vis)
        col_hdr.addWidget(self.btn_col_clear)
        c3.addLayout(col_hdr)

        self.numeric_search = QLineEdit()
        self.numeric_search.setClearButtonEnabled(True)
        self.numeric_search.textChanged.connect(self._populate_columns)
        c3.addWidget(self.numeric_search)

        self.columns = QListWidget()
        self.columns.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.columns.setMinimumHeight(150)
        self.columns.itemSelectionChanged.connect(self._sync_selected_columns)
        c3.addWidget(self.columns)
        controls_layout.addWidget(self.grp_charts)

        # Card 4: Specification Limits
        self.grp_specs = QGroupBox()
        s4 = QVBoxLayout(self.grp_specs)
        s4.setSpacing(7)
        self.help_specs = HelpBadge("", "", self)
        mode_row = QHBoxLayout()
        self.single_mode = QRadioButton()
        self.multi_mode = QRadioButton()
        self.single_mode.setChecked(True)
        mode_row.addWidget(self.single_mode)
        mode_row.addWidget(self.multi_mode)
        mode_row.addStretch(1)
        mode_row.addWidget(self.help_specs)
        s4.addLayout(mode_row)

        self.single_spec_box = QWidget()
        sf = QFormLayout(self.single_spec_box)
        sf.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        sf.setContentsMargins(0, 2, 0, 2)
        sf.setSpacing(6)
        self.usl = QLineEdit()
        self.target = QLineEdit()
        self.lsl = QLineEdit()
        self.lbl_usl = QLabel()
        self.lbl_target = QLabel()
        self.lbl_lsl = QLabel()
        sf.addRow(self.lbl_usl, self.usl)
        sf.addRow(self.lbl_target, self.target)
        sf.addRow(self.lbl_lsl, self.lsl)
        s4.addWidget(self.single_spec_box)

        self.multi_spec_box = QWidget()
        mf = QVBoxLayout(self.multi_spec_box)
        mf.setContentsMargins(0, 2, 0, 2)
        mf.setSpacing(6)
        self.spec_table = QTableWidget(0, 5)
        self.spec_table.setMinimumHeight(150)
        self.spec_table.setAlternatingRowColors(True)
        self.spec_table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.spec_table.setTabKeyNavigation(True)
        self.spec_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        mf.addWidget(self.spec_table)

        spec_btn_grid = QGridLayout()
        spec_btn_grid.setSpacing(6)
        self.btn_add_spec = QPushButton()
        self.btn_del_spec = QPushButton()
        self.btn_imp_spec = QPushButton()
        self.btn_exp_spec = QPushButton()
        self.btn_add_spec.clicked.connect(self.add_spec_row)
        self.btn_del_spec.clicked.connect(self.delete_spec_row)
        self.btn_imp_spec.clicked.connect(self.import_specs)
        self.btn_exp_spec.clicked.connect(self.export_specs)
        spec_btn_grid.addWidget(self.btn_add_spec, 0, 0)
        spec_btn_grid.addWidget(self.btn_del_spec, 0, 1)
        spec_btn_grid.addWidget(self.btn_imp_spec, 1, 0)
        spec_btn_grid.addWidget(self.btn_exp_spec, 1, 1)
        self._spec_buttons = [self.btn_add_spec, self.btn_del_spec, self.btn_imp_spec, self.btn_exp_spec]
        mf.addLayout(spec_btn_grid)

        self.btn_auto_fill_specs = QPushButton()
        self.btn_auto_fill_specs.setObjectName("accentSecondary")
        self.btn_auto_fill_specs.clicked.connect(self.auto_fill_sheet_specs)
        self.btn_auto_fill_specs.setVisible(False)
        s4.addWidget(self.multi_spec_box)
        s4.addWidget(self.btn_auto_fill_specs)
        controls_layout.addWidget(self.grp_specs)

        # Card 5: Build & Export (including Save PPTX!)
        self.grp_actions = QGroupBox()
        a5 = QVBoxLayout(self.grp_actions)
        a5.setSpacing(8)
        self.help_export = HelpBadge("", "", self)
        sample_row = QHBoxLayout()
        self.lbl_max_lines = QLabel()
        self.sample = QLineEdit("350")
        self.sample.setValidator(QIntValidator(25, 100000, self))
        self.sample.setFixedWidth(80)
        sample_row.addWidget(self.lbl_max_lines)
        sample_row.addWidget(self.sample)
        sample_row.addStretch(1)
        sample_row.addWidget(self.help_export)
        a5.addLayout(sample_row)

        self.fail_toggle = QCheckBox()
        self.fail_toggle.setChecked(True)
        self.fail_toggle.stateChanged.connect(self._mark_ready)
        a5.addWidget(self.fail_toggle)

        self.build_button = QPushButton()
        self.build_button.setObjectName("primaryButton")
        self.build_button.clicked.connect(self.build_charts)
        a5.addWidget(self.build_button)

        exp_grid = QGridLayout()
        exp_grid.setSpacing(6)
        self.btn_save_png = QPushButton()
        self.btn_save_pdf = QPushButton()
        self.btn_export_xlsx = QPushButton()
        self.btn_save_pptx = QPushButton()
        self.btn_save_png.clicked.connect(self.save_png)
        self.btn_save_pdf.clicked.connect(self.save_pdf)
        self.btn_export_xlsx.clicked.connect(self.export_excel)
        self.btn_save_pptx.clicked.connect(self.save_pptx)
        exp_grid.addWidget(self.btn_save_png, 0, 0)
        exp_grid.addWidget(self.btn_save_pdf, 0, 1)
        exp_grid.addWidget(self.btn_export_xlsx, 1, 0)
        exp_grid.addWidget(self.btn_save_pptx, 1, 1)
        a5.addLayout(exp_grid)
        controls_layout.addWidget(self.grp_actions)
        controls_layout.addStretch(1)

        self.input_scroll_area.setWidget(controls_container)
        self.main_splitter.addWidget(self.input_scroll_area)

        # ── Right Panel: Chart Preview + Analysis Tables ────────────────────
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.setSpacing(8)

        self.preview_splitter = QSplitter(Qt.Orientation.Vertical)
        self.preview_splitter.setChildrenCollapsible(False)

        # Top: Chart Card with Toolbar + Stretch Sliders + Smooth Viewer
        chart_card = QFrame()
        chart_card.setObjectName("chartCard")
        cc_layout = QVBoxLayout(chart_card)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_layout.setSpacing(0)

        chart_toolbar = QFrame()
        chart_toolbar.setObjectName("chartToolbar")
        tb_wrap = QVBoxLayout(chart_toolbar)
        tb_wrap.setContentsMargins(10, 6, 10, 6)
        tb_wrap.setSpacing(4)

        tb_layout = QHBoxLayout()
        tb_layout.setContentsMargins(0, 0, 0, 0)
        tb_layout.setSpacing(5)

        self.prev = QPushButton("◀")
        self.prev.setFixedWidth(30)
        self.next = QPushButton("▶")
        self.next.setFixedWidth(30)
        self.prev.clicked.connect(lambda: self.show_page(-1))
        self.next.clicked.connect(lambda: self.show_page(1))
        self.page_label = QLabel()
        self.page_label.setObjectName("pageLabel")
        self.page_label.setMinimumWidth(80)
        self.page_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        tb_layout.addWidget(self.prev)
        tb_layout.addWidget(self.page_label, 1)
        tb_layout.addWidget(self.next)

        self.fit_button = QPushButton()
        self.fit_button.setCheckable(True)
        self.fit_button.setChecked(True)
        self.fit_button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.fit_button.clicked.connect(self._on_fit_toggled)

        self.actual_size_button = QPushButton()
        self.actual_size_button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.actual_size_button.clicked.connect(self._on_actual_size)

        self.zoom_out_button = QPushButton("−")
        self.zoom_out_button.setFixedWidth(28)
        self.zoom_out_button.clicked.connect(lambda: self.chart_view.zoom_by(0.78))

        self.zoom_badge = QLabel("Fit")
        self.zoom_badge.setObjectName("zoomBadge")
        self.zoom_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_badge.setMinimumWidth(78)

        self.zoom_in_button = QPushButton("+")
        self.zoom_in_button.setFixedWidth(28)
        self.zoom_in_button.clicked.connect(lambda: self.chart_view.zoom_by(1.28))

        self.zoom_reset_button = QPushButton()
        self.zoom_reset_button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.zoom_reset_button.clicked.connect(lambda: self.chart_view.fit_to_frame(animated=True))

        for w in (
            self.fit_button, self.actual_size_button,
            self.zoom_out_button, self.zoom_badge, self.zoom_in_button,
            self.zoom_reset_button,
        ):
            tb_layout.addWidget(w)

        tb_stretch = QHBoxLayout()
        tb_stretch.setContentsMargins(0, 0, 0, 0)
        tb_stretch.setSpacing(6)
        self.lbl_stretch_x = QLabel()
        self.slider_x = QSlider(Qt.Orientation.Horizontal)
        self.slider_x.setRange(60, 260)
        self.slider_x.setValue(100)
        self.slider_x.setFixedWidth(90)
        self.lbl_stretch_y = QLabel()
        self.slider_y = QSlider(Qt.Orientation.Horizontal)
        self.slider_y.setRange(60, 260)
        self.slider_y.setValue(100)
        self.slider_y.setFixedWidth(90)
        self.btn_stretch_reset = QPushButton("1:1")
        self.btn_stretch_reset.setFixedWidth(36)
        self.slider_x.valueChanged.connect(self._on_stretch_sliding)
        self.slider_y.valueChanged.connect(self._on_stretch_sliding)
        self.slider_x.sliderReleased.connect(self._on_stretch_committed)
        self.slider_y.sliderReleased.connect(self._on_stretch_committed)
        self.btn_stretch_reset.clicked.connect(self._reset_stretch)
        for w in (self.lbl_stretch_x, self.slider_x, self.lbl_stretch_y, self.slider_y, self.btn_stretch_reset):
            tb_stretch.addWidget(w)
        tb_stretch.addStretch(1)

        self.btn_chart_options = QPushButton()
        self.btn_chart_options.setObjectName("accentSecondary")
        self.btn_chart_options.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_chart_options.clicked.connect(self._open_chart_options)
        tb_stretch.addWidget(self.btn_chart_options)

        tb_wrap.addLayout(tb_layout)
        tb_wrap.addLayout(tb_stretch)
        cc_layout.addWidget(chart_toolbar)

        self.chart_options_dialog = ChartOptionsDialog(self._lang, self)
        self.chart_options_dialog.styleChanged.connect(self._on_jmp_style_changed)

        self.chart_view = ChartPreviewView(self)
        self.chart_view.zoomChanged.connect(self._on_zoom_changed)
        self.chart_view.unitClicked.connect(self._on_unit_clicked)
        cc_layout.addWidget(self.chart_view, 1)
        self.preview_splitter.addWidget(chart_card)

        # Bottom: Tables horizontal splitter
        tables_splitter = QSplitter(Qt.Orientation.Horizontal)
        tables_splitter.setChildrenCollapsible(False)

        summary_card = QFrame()
        summary_card.setObjectName("tableCard")
        sc_layout = QVBoxLayout(summary_card)
        sc_layout.setContentsMargins(10, 8, 10, 8)
        sc_layout.setSpacing(5)
        self.vendor_summary_title = QLabel()
        self.vendor_summary_title.setObjectName("sectionHeader")
        self.summary_table = QTableWidget()
        self.summary_table.setAlternatingRowColors(True)
        self.summary_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.summary_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        sc_layout.addWidget(self.vendor_summary_title)
        sc_layout.addWidget(self.summary_table, 1)
        summary_card.setMinimumWidth(220)
        tables_splitter.addWidget(summary_card)

        fail_card = QFrame()
        fail_card.setObjectName("tableCard")
        fail_card.setMinimumWidth(190)
        fc_layout = QVBoxLayout(fail_card)
        fc_layout.setContentsMargins(10, 8, 10, 8)
        fc_layout.setSpacing(5)
        fail_hdr = QHBoxLayout()
        self.fail_title = QLabel()
        self.fail_title.setObjectName("sectionHeader")
        self.btn_fail_show_all = QPushButton(self._t("btn_show_all_fail"))
        self.btn_fail_show_all.setObjectName("miniLinkButton")
        self.btn_fail_show_all.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_fail_show_all.clicked.connect(self._select_all_fails)
        self.btn_clear_fail = QPushButton(self._t("btn_clear_fail_none"))
        self.btn_clear_fail.setObjectName("miniLinkButton")
        self.btn_clear_fail.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_clear_fail.clicked.connect(self._clear_fail_selection)
        fail_hdr.addWidget(self.fail_title)
        fail_hdr.addStretch(1)
        fail_hdr.addWidget(self.btn_fail_show_all)
        fail_hdr.addWidget(self.btn_clear_fail)
        self.fail_search_edit = QLineEdit()
        self.fail_search_edit.setClearButtonEnabled(True)
        self.fail_search_edit.setPlaceholderText(self._t("fail_search_ph"))
        self.fail_search_edit.textChanged.connect(self._filter_fail_table)
        self.fail_search_edit.returnPressed.connect(self._select_fail_by_text)
        self.fail_hint = QLabel()
        self.fail_hint.setObjectName("subtleHint")
        self.fail_hint.setWordWrap(True)
        self.fail_table = QTableWidget()
        self.fail_table.setAlternatingRowColors(True)
        self.fail_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fail_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fail_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.fail_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.fail_table.itemSelectionChanged.connect(self._on_fail_selection_changed)
        fc_layout.addLayout(fail_hdr)
        fc_layout.addWidget(self.fail_search_edit)
        fc_layout.addWidget(self.fail_hint)
        fc_layout.addWidget(self.fail_table, 1)
        tables_splitter.addWidget(fail_card)

        self.highlight_card = UnitHighlightCard(self._lang, self)
        self.highlight_card.setMinimumWidth(190)
        self.highlight_card.highlightChanged.connect(self._on_jmp_style_changed)
        tables_splitter.addWidget(self.highlight_card)

        tables_splitter.setStretchFactor(0, 5)
        tables_splitter.setStretchFactor(1, 3)
        tables_splitter.setStretchFactor(2, 3)
        tables_splitter.setSizes([460, 300, 280])

        self.preview_splitter.addWidget(tables_splitter)
        self.preview_splitter.setStretchFactor(0, 8)
        self.preview_splitter.setStretchFactor(1, 3)
        self.preview_splitter.setSizes([640, 230])
        right_layout.addWidget(self.preview_splitter, 1)

        self.main_splitter.addWidget(right_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([410, 1090])
        body_layout.addWidget(self.main_splitter, 1)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(2, 2, 2, 0)
        status_row.setSpacing(10)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(120)
        self.status = QLabel()
        self.version = QLabel()
        self.version.setObjectName("subtleHint")
        self.version.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.progress)
        status_row.addWidget(self.status, 3)
        status_row.addWidget(self.version, 2)
        body_layout.addLayout(status_row)

        root.addWidget(body_wrap, 1)

        self.vendor_column.currentTextChanged.connect(self._refresh_vendor_filter)
        self.facet_column.currentTextChanged.connect(self._refresh_facet_filter)
        self.vendor_values.itemChanged.connect(self._mark_ready)
        self.facet_values.itemChanged.connect(self._mark_ready)
        self.usl.textEdited.connect(self._mark_ready)
        self.target.textEdited.connect(self._mark_ready)
        self.lsl.textEdited.connect(self._mark_ready)
        self.single_mode.toggled.connect(self._spec_mode_changed)
        self.multi_mode.toggled.connect(self._spec_mode_changed)

        zoom_targets = {
            self.summary_table: self.summary_table,
            self.summary_table.viewport(): self.summary_table,
            self.fail_table: self.fail_table,
            self.fail_table.viewport(): self.fail_table,
        }
        self._table_zoom_filter = TableZoomFilter(zoom_targets, self)
        for target in zoom_targets:
            target.installEventFilter(self._table_zoom_filter)

        self._shortcut_open = QShortcut(QKeySequence.StandardKey.Open, self)
        self._shortcut_open.activated.connect(self.open_measurements)
        self._shortcut_fit = QShortcut(QKeySequence("Ctrl+0"), self)
        self._shortcut_fit.activated.connect(lambda: self.chart_view.fit_to_frame(animated=True))

    # ── Localization ────────────────────────────────────────────────────────
    def _t(self, key: str, **kwargs) -> str:
        return tr(key, self._lang, **kwargs)

    def _on_language_changed(self, index: int) -> None:
        code = self.lang_combo.itemData(index)
        if not code or code == self._lang:
            return
        self._lang = str(code)
        self._settings.setValue("language", self._lang)
        self._apply_language()
        if self._full_filtered_data is not None and self._chart_context is not None:
            self._render_composed_chart_data(self._selected_fail_sns() or None)

    @staticmethod
    def _set_file_badge(label: QLabel, text: str) -> None:
        label.setToolTip(text)
        avail = max(80, label.maximumWidth() - 16)
        elided = QFontMetrics(label.font()).elidedText(text, Qt.TextElideMode.ElideMiddle, avail)
        label.setText(elided)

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
        self.btn_chart_options.setText(self._t("btn_chart_options"))
        self.chart_options_dialog.apply_language(self._lang)
        self.highlight_card.apply_language(self._lang)
        self.help_data.set_help(self._t("sec_data_mapping"), self._t("help_sec_data"))
        self.help_vendor.set_help(self._t("sec_grouping"), self._t("help_sec_vendor"))
        self.help_charts.set_help(self._t("sec_charts_columns"), self._t("help_sec_charts"))
        self.help_specs.set_help(self._t("sec_specs"), self._t("help_sec_spec"))
        self.help_export.set_help(self._t("sec_actions"), self._t("help_sec_export"))
        if self.measurement_data is None:
            self._set_file_badge(self.data_label, self._t("meas_not_loaded"))
        if self.mapping_data is None:
            self._set_file_badge(self.mapping_label, self._t("mapping_optional"))
        if self.bm_data is None:
            self._set_file_badge(self.bm_label, self._t("bm_optional"))

        self.grp_mapping.setTitle(self._t("sec_data_mapping"))
        self.grp_grouping.setTitle(self._t("sec_grouping"))
        self.grp_charts.setTitle(self._t("sec_charts_columns"))
        self.grp_specs.setTitle(self._t("sec_specs"))
        self.grp_actions.setTitle(self._t("sec_actions"))

        self.lbl_unit_key.setText(self._t("unit_key_data"))
        self.lbl_mapping_key.setText(self._t("unit_key_mapping"))
        self.unit_key_filter.setPlaceholderText(self._t("meas_filter_cols_ph"))
        self.mapping_key_filter.setPlaceholderText(self._t("map_filter_cols_ph"))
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
        self.lbl_bm_sheet.setText(self._t("bm_sheet_lbl"))
        self.lbl_bm_mode.setText(self._t("bm_mode_lbl"))
        cur_bm_mode = self.bm_mode_combo.currentData()
        self.bm_mode_combo.blockSignals(True)
        self.bm_mode_combo.setItemText(0, self._t("bm_table1"))
        self.bm_mode_combo.setItemText(1, self._t("bm_table2"))
        if cur_bm_mode:
            bm_idx = self.bm_mode_combo.findData(cur_bm_mode)
            if bm_idx >= 0:
                self.bm_mode_combo.setCurrentIndex(bm_idx)
        self.bm_mode_combo.blockSignals(False)
        if self._bm_structure is not None and self.bm_sheet_combo.currentText():
            self.lbl_bm_structure.setText(
                self._t(
                    "bm_structure_fmt",
                    sheet=self.bm_sheet_combo.currentText(),
                    t1=len(self._bm_structure.get("table1_attributes", [])),
                    t2=len(self._bm_structure.get("table2_components", [])),
                    cfg=len(self._bm_structure.get("configs", [])),
                )
            )
        self.lbl_bm_config.setText(self._t("bm_config_key"))
        self.bm_config_filter.setPlaceholderText(self._t("bm_filter_config_ph"))
        self.btn_bridge_bm.setText(self._t("bm_bridge_btn"))
        self.btn_export_mapped_excel.setText(self._t("bm_export_mapped"))

        self.lbl_vendor_field.setText(self._t("vendor_field"))
        self.vendor_field_search.setPlaceholderText(self._t("search_vendor_field"))
        self.lbl_vendor_values.setText(self._t("vendor_values"))
        self.lbl_breakdown_field.setText(self._t("breakdown_field"))
        self.facet_field_search.setPlaceholderText(self._t("search_breakdown_field"))
        self.lbl_breakdown_values.setText(self._t("breakdown_values"))
        for b in (self.btn_v_all, self.btn_b_all):
            b.setText(self._t("select_all"))
        for b in (self.btn_v_none, self.btn_b_none):
            b.setText(self._t("select_none"))

        self.lbl_chart_types.setText(self._t("chart_types_label"))
        self.chart_checks.blockSignals(True)
        for i in range(self.chart_checks.count()):
            item = self.chart_checks.item(i)
            chart_id = item.data(Qt.ItemDataRole.UserRole)
            item.setText(self._t(f"chart_{chart_id}"))
        self.chart_checks.blockSignals(False)

        self.lbl_numeric_cols.setText(self._t("numeric_columns"))
        self.numeric_search.setPlaceholderText(self._t("find_measurements"))
        self.btn_col_vis.setText(self._t("select_visible"))
        self.btn_col_clear.setText(self._t("clear_selection"))
        self._update_column_counter()

        self.single_mode.setText(self._t("single_spec"))
        self.multi_mode.setText(self._t("multi_spec"))
        self.lbl_usl.setText(self._t("usl"))
        self.lbl_target.setText(self._t("target_nominal"))
        self.lbl_lsl.setText(self._t("lsl"))
        self.spec_table.setHorizontalHeaderLabels([
            self._t("col_start_point"),
            self._t("col_end_point"),
            "USL",
            "Target",
            "LSL",
        ])
        self.btn_add_spec.setText(self._t("add_spec_row"))
        self.btn_del_spec.setText(self._t("delete_spec_row"))
        self.btn_imp_spec.setText(self._t("import_csv"))
        self.btn_exp_spec.setText(self._t("export_csv"))
        self.btn_auto_fill_specs.setText(self._t("auto_fill_sheet_specs"))

        self.lbl_max_lines.setText(self._t("max_lines"))
        self.fail_toggle.setText(self._t("show_fail_toggle"))
        self.build_button.setText(self._t("build_chart"))
        self.btn_save_png.setText(self._t("save_png"))
        self.btn_save_pdf.setText(self._t("save_pdf"))
        self.btn_export_xlsx.setText(self._t("export_excel"))
        self.btn_save_pptx.setText(self._t("save_pptx"))
        self.btn_reset.setText(self._t("start_over"))

        self.lbl_stretch_x.setText(self._t("stretch_x"))
        self.lbl_stretch_y.setText(self._t("stretch_y"))
        self.slider_x.setToolTip(self._t("stretch_tooltip"))
        self.slider_y.setToolTip(self._t("stretch_tooltip"))
        self.btn_stretch_reset.setText(self._t("stretch_reset"))
        self.fit_button.setText(self._t("fit_to_frame"))
        self.actual_size_button.setText(self._t("actual_size"))
        self.zoom_in_button.setToolTip(self._t("zoom_in"))
        self.zoom_out_button.setToolTip(self._t("zoom_out"))
        self.zoom_reset_button.setText(self._t("zoom_reset"))
        self.chart_view.set_empty_text(self._t("empty_preview_title"), self._t("empty_preview_hint"))

        self.vendor_summary_title.setText(self._t("vendor_commonality_title"))
        self.fail_title.setText(self._t("fail_sn_title"))
        self.fail_hint.setText(self._t("fail_sn_hint"))
        self.btn_fail_show_all.setText(self._t("btn_show_all_fail"))
        self.btn_clear_fail.setText(self._t("btn_clear_fail_none"))
        self.fail_search_edit.setPlaceholderText(self._t("fail_search_ph"))
        self._apply_summary_headers()
        self._apply_fail_headers()

        if self._chart_names:
            cur_name = self._chart_names[self._page]
            page_txt = self._t("chart_page_fmt", idx=self._page + 1, total=len(self._chart_names), name=self._t(f"chart_{cur_name}"))
            self.page_label.setText(page_txt)
            self.page_label.setToolTip(page_txt)
        else:
            empty_txt = self._t("chart_page_empty")
            self.page_label.setText(empty_txt)
            self.page_label.setToolTip(empty_txt)

        self.version.setText(self._t("version_footer", app_name=APP_NAME, version=APP_VERSION_TAG, author=APP_AUTHOR))
        if self._last_status_key:
            lvl = str(self.status.property("_status_level") or "info")
            set_status_message(self.status, self._t(self._last_status_key, **self._last_status_kwargs), lvl)

    def open_topsub_comparison(self) -> None:
        self._child_windows = [w for w in self._child_windows if w.isVisible()]
        win = TopSubComparisonWindow(language=self._lang)
        win.show()
        self._topsub_window = win
        self._child_windows.append(win)

    def open_flatness_heatmap(self) -> None:
        if self._heatmap_window is None:
            self._heatmap_window = FlatnessHeatmapWindow(lang=self._lang, parent=None)
        self._heatmap_window.show()
        self._heatmap_window.raise_()
        self._heatmap_window.activateWindow()

    def toggle_theme(self) -> None:
        nxt = "dark" if get_current_theme() == "light" else "light"
        set_app_theme(nxt, QApplication.instance())
        self.btn_theme.setText(self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light"))
        self.chart_view.sync_theme(nxt)
        refresh_status_message_theme(self.status)
        if not self._last_summary.empty:
            self._show_table(self.summary_table, self._last_summary)
            self._apply_summary_headers()
        if self._full_filtered_data is not None and self._chart_context is not None:
            self._render_composed_chart_data(self._selected_fail_sns() or None)
        for child in list(self._child_windows):
            if child.isVisible():
                if hasattr(child, "btn_theme"):
                    child.btn_theme.setText(self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light"))
                if hasattr(child, "chart_view") and hasattr(child.chart_view, "sync_theme"):
                    child.chart_view.sync_theme(nxt)
                if hasattr(child, "_rerender_all_charts"):
                    child._rerender_all_charts()
                elif hasattr(child, "_render_composed_chart_data") and getattr(child, "_full_filtered_data", None) is not None:
                    child._render_composed_chart_data(child._selected_fail_sns() or None)
        if self._heatmap_window is not None and self._heatmap_window.isVisible():
            self._heatmap_window.btn_theme.setText(self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light"))
            self._heatmap_window.chart_view.sync_theme(nxt)
            self._heatmap_window._rerender()

    def open_guided_tour(self) -> None:
        steps = [
            (self._t("sec_data_mapping"), self._t("help_sec_data")),
            (self._t("sec_grouping"), self._t("help_sec_vendor")),
            (self._t("sec_charts_columns"), self._t("help_sec_charts")),
            (self._t("sec_specs"), self._t("help_sec_spec")),
            (self._t("sec_actions"), self._t("help_sec_export")),
        ]
        GuidedTourDialog(steps, title=self._t("btn_guide"), parent=self, lang=self._lang).exec()

    def _open_chart_options(self) -> None:
        self.chart_options_dialog.show()
        self.chart_options_dialog.raise_()
        self.chart_options_dialog.activateWindow()

    def _on_jmp_style_changed(self) -> None:
        if self._full_filtered_data is not None and self._chart_context is not None:
            self._render_composed_chart_data(self._selected_fail_sns() or None)

    def _on_unit_clicked(self, sn: str) -> None:
        self.highlight_card.set_highlighted_unit(sn or None)
        self._on_jmp_style_changed()

    def _close_figures(self) -> None:
        for fig in self._chart_figures.values():
            try:
                fig.clear()
            except Exception:
                pass
        self._chart_figures = {}

    def closeEvent(self, event) -> None:
        self._stretch_commit_timer.stop()
        self._close_figures()
        if self._heatmap_window is not None:
            try:
                self._heatmap_window.close()
            except Exception:
                pass
            self._heatmap_window = None
        for win in list(self._child_windows):
            try:
                win.close()
            except Exception:
                pass
        self._child_windows.clear()
        super().closeEvent(event)

    # ── Status & Error Helpers ──────────────────────────────────────────────
    def _progress(
        self,
        value: int,
        message: str,
        *,
        status_key: str | None = None,
        status_kwargs: dict | None = None,
        level: str | None = None,
    ) -> None:
        self.progress.setValue(value)
        resolved_level = level or ("ok" if value >= 100 else "info")
        set_status_message(self.status, message, resolved_level)
        if status_key is not None:
            self._last_status_key = status_key
            self._last_status_kwargs = dict(status_kwargs or {})
        else:
            self._last_status_key = ""
        QApplication.processEvents()

    def _error(self, message: str) -> None:
        self.progress.setValue(0)
        self._last_status_key = ""
        set_status_message(self.status, message, "error")
        QMessageBox.critical(self, self._t("error_title"), message)

    # ── Stretch & Zoom Callbacks ────────────────────────────────────────────
    def _on_stretch_sliding(self, *_args) -> None:
        sx = self.slider_x.value() / 100.0
        sy = self.slider_y.value() / 100.0
        self.chart_view.set_preview_stretch(sx / max(0.01, self._stretch_x), sy / max(0.01, self._stretch_y))
        if not self.slider_x.isSliderDown() and not self.slider_y.isSliderDown():
            self._stretch_commit_timer.start()

    def _on_stretch_committed(self) -> None:
        self._stretch_commit_timer.stop()
        self._stretch_x = self.slider_x.value() / 100.0
        self._stretch_y = self.slider_y.value() / 100.0
        if self._full_filtered_data is not None and self._chart_context is not None:
            self._render_composed_chart_data(self._selected_fail_sns() or None)

    def _reset_stretch(self) -> None:
        self._stretch_commit_timer.stop()
        self.slider_x.blockSignals(True)
        self.slider_y.blockSignals(True)
        self.slider_x.setValue(100)
        self.slider_y.setValue(100)
        self.slider_x.blockSignals(False)
        self.slider_y.blockSignals(False)
        self._stretch_x = 1.0
        self._stretch_y = 1.0
        self.chart_view.set_preview_stretch(1.0, 1.0)
        if self._full_filtered_data is not None and self._chart_context is not None:
            self._render_composed_chart_data(self._selected_fail_sns() or None)

    def _on_fit_toggled(self, checked: bool) -> None:
        self.chart_view.set_fit_mode(checked)

    def _on_actual_size(self) -> None:
        self.chart_view.zoom_actual_size()

    def _on_zoom_changed(self, scale: float, is_fit: bool) -> None:
        self.fit_button.blockSignals(True)
        self.fit_button.setChecked(is_fit)
        self.fit_button.blockSignals(False)
        pct = int(round(scale * 100))
        self.zoom_badge.setText(f"{self._t('fit_to_frame')} · {pct}%" if is_fit else f"{pct}%")

    # ── File Loading ────────────────────────────────────────────────────────
    def _read_measurement(self, path: str, sheet: str):
        return read_measurement_sheet(path, sheet, return_limits=True)

    def open_measurements(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                self._t("dlg_open_meas"),
                "",
                "Excel / CSV (*.xlsx *.xlsm *.xls *.csv *.tsv);;All Files (*)",
            )
            if not path:
                return
            self._progress(10, self._t("status_loading_file", name=Path(path).name), level="info")
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                sheets = list_workbook_sheets(path)
            finally:
                QApplication.restoreOverrideCursor()
            dialog = MultiSheetDialog(sheets, self._lang, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._progress(0, self._t(self._last_status_key or "status_ready", **self._last_status_kwargs), level="info")
                return
            chosen = dialog.selected()
            if not chosen:
                return

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                preview_rows, suggested = preview_insight_raw_rows(path, chosen[0], max_rows=50, max_cols=30)
            finally:
                QApplication.restoreOverrideCursor()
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
                self, self._t("dlg_select_sheets_title"), self._t("dlg_multi_sheets_q", count=len(chosen)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            ) == QMessageBox.StandardButton.Cancel:
                return

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                for sheet in chosen:
                    if header_row == 1:
                        frame, limits, skipped = self._read_measurement(path, sheet)
                        if not limits:
                            ir_frame, ir_limits = read_insight_raw_sheet(path, sheet, header_row, return_limits=True)
                            if ir_limits or len(ir_frame) > len(frame):
                                frame, limits, skipped = ir_frame, ir_limits, 0
                    else:
                        frame, limits = read_insight_raw_sheet(path, sheet, header_row, return_limits=True)
                        skipped = 0
                    if len(chosen) == 1:
                        self._set_measurements(Path(path), frame, sheet, limits=limits, skipped_limit_rows=skipped)
                    else:
                        child = AutoChartingWindow(language=self._lang)
                        child._set_measurements(Path(path), frame, sheet, limits=limits, skipped_limit_rows=skipped)
                        child.show()
                        self._child_windows.append(child)
            finally:
                QApplication.restoreOverrideCursor()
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
        self.btn_auto_fill_specs.setVisible(bool(self._sheet_limits))
        self.btn_export_mapped_excel.setEnabled(True)
        self._set_file_badge(self.data_label, f"{path.name} — {sheet} ({len(frame):,})")
        self._selected_column_set.clear()
        self._refresh_controls()
        extra = self._t("status_skipped_limits", n=skipped_limit_rows) if skipped_limit_rows else ""
        kw = dict(rows=len(frame), sheet=sheet, extra=extra)
        self._progress(100, self._t("status_loaded_rows", **kw), status_key="status_loaded_rows", status_kwargs=kw, level="ok")

    def open_mapping(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                self._t("dlg_open_map"),
                "",
                "Excel / CSV (*.xlsx *.xlsm *.xls *.csv *.tsv);;All Files (*)",
            )
            if not path:
                return
            self._progress(20, self._t("status_loading_file", name=Path(path).name), level="info")
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                sheets = list_workbook_sheets(path)
            finally:
                QApplication.restoreOverrideCursor()
            sheet = sheets[0]
            if len(sheets) > 1:
                sheet, ok = QInputDialog.getItem(self, self._t("dlg_open_map"), self._t("sheet_label"), sheets, 0, False)
                if not ok:
                    return
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self.mapping_data = read_tabular_sheet(path, sheet_name=sheet)
            finally:
                QApplication.restoreOverrideCursor()
            self._set_file_badge(self.mapping_label, f"{Path(path).name} — {sheet}")
            self._refresh_mapping_key_combo()
            kw = dict(rows=len(self.mapping_data))
            self._progress(100, self._t("status_mapping_loaded", **kw), status_key="status_mapping_loaded", status_kwargs=kw, level="ok")
        except Exception as exc:
            self._error(str(exc))

    def open_build_matrix(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                self._t("dlg_open_bm"),
                "",
                "Excel / CSV (*.xlsx *.xlsm *.xls *.csv *.tsv);;All Files (*)",
            )
            if not path:
                return
            self._progress(20, self._t("status_loading_file", name=Path(path).name), level="info")
            self.bm_path = Path(path)
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                sheets = get_bm_sheet_names(path)
            finally:
                QApplication.restoreOverrideCursor()
            default_idx = next((i for i, s in enumerate(sheets) if s.strip().casefold() == "fatp"), 0)
            self.bm_sheet_combo.blockSignals(True)
            self.bm_sheet_combo.clear()
            self.bm_sheet_combo.addItems(sheets)
            if 0 <= default_idx < len(sheets):
                self.bm_sheet_combo.setCurrentIndex(default_idx)
            self.bm_sheet_combo.blockSignals(False)
            self._reload_build_matrix_from_selection()
        except Exception as exc:
            self._error(str(exc))

    def _reload_build_matrix_from_selection(self, *_) -> None:
        if self.bm_path is None or not self.bm_sheet_combo.currentText():
            return
        try:
            path = str(self.bm_path)
            sheet = self.bm_sheet_combo.currentText()
            mode = self.bm_mode_combo.currentData() or "table2"
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                struct = detect_bm_structure(path, sheet)
                self._bm_structure = struct
                if mode == "table1":
                    bm_df, cfg_col, meta = parse_build_matrix_table1(path, sheet)
                else:
                    bm_df, cfg_col, meta = parse_build_matrix_table2(path, sheet)
            finally:
                QApplication.restoreOverrideCursor()
            self.bm_data = bm_df
            self._bm_config_col = cfg_col or "Config"
            self._set_file_badge(self.bm_label, f"{self.bm_path.name} — {sheet} ({len(bm_df)})")
            t1_n = len(struct.get("table1_attributes", []))
            t2_n = len(struct.get("table2_components", []))
            n_cfg = len(struct.get("configs", []))
            self.lbl_bm_structure.setText(
                self._t("bm_structure_fmt", sheet=sheet, t1=t1_n, t2=t2_n, cfg=n_cfg)
            )
            self._refresh_bm_config_combo()
            kw = dict(rows=len(self.bm_data), cols=len(self.bm_data.columns))
            self._progress(100, self._t("status_bm_loaded", **kw), status_key="status_bm_loaded", status_kwargs=kw, level="ok")
        except Exception as exc:
            self._error(str(exc))

    # ── Controls & Filters ──────────────────────────────────────────────────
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
        # Prefer Mapping List 'Configs' when available, else measurement 'Config'
        preferred = "Configs" if "Configs" in names else (detect_config_column(self.data) or "")
        self._combo(self.bm_config_key, names, preferred)

    def _populate_vendor_breakdown_combos(self, *_) -> None:
        if self.data is None:
            return
        all_cols = [str(c) for c in self.data.columns]
        v_eligible = filter_vendor_breakdown_fields(
            all_cols, self._mapping_added_cols, self._bm_added_cols, self.vendor_field_search.text()
        )
        b_eligible = filter_vendor_breakdown_fields(
            all_cols, self._mapping_added_cols, self._bm_added_cols, self.facet_field_search.text()
        )

        prev_vendor = self.vendor_column.currentText()
        auto_vendor = detect_group_column(self.data[v_eligible]) if v_eligible else ""
        self._combo(self.vendor_column, v_eligible, prev_vendor if prev_vendor in v_eligible else (auto_vendor or ""))

        prev_facet = self.facet_column.currentText()
        auto_facet = next(
            (c for c in b_eligible if c.casefold().replace("_", " ") in {
                "trackpad vendor", "trackpad", "build matrix", "bm", "product", "station", "config", "configs", "housing vendor", "top case vendor"
            }),
            "",
        )
        self._combo(self.facet_column, b_eligible, prev_facet if prev_facet in b_eligible else auto_facet)
        self._refresh_vendor_filter()
        self._refresh_facet_filter()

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
        self._populate_vendor_breakdown_combos()
        self._all_numeric_cols = numeric_columns(self.data)
        self._selected_column_set &= set(self._all_numeric_cols)
        self._populate_columns()
        self._refresh_filters()

    def _populate_columns(self, *_) -> None:
        if self.data is None:
            return
        q = self.numeric_search.text().strip().casefold()
        self.columns.blockSignals(True)
        self.columns.clear()
        for name in self._all_numeric_cols:
            if q and q not in name.casefold():
                continue
            item = QListWidgetItem(name)
            self.columns.addItem(item)
            if name in self._selected_column_set:
                item.setSelected(True)
        self.columns.blockSignals(False)
        self._update_column_counter()

    def _sync_selected_columns(self) -> None:
        visible = {self.columns.item(i).text() for i in range(self.columns.count())}
        visible_selected = {i.text() for i in self.columns.selectedItems()}
        self._selected_column_set = (self._selected_column_set - visible) | visible_selected
        self._update_column_counter()
        self._mark_ready()

    def _select_visible_columns(self) -> None:
        self.columns.blockSignals(True)
        for i in range(self.columns.count()):
            item = self.columns.item(i)
            item.setSelected(True)
            self._selected_column_set.add(item.text())
        self.columns.blockSignals(False)
        self._update_column_counter()
        self._mark_ready()

    def _clear_selected_columns(self) -> None:
        self._selected_column_set.clear()
        self.columns.blockSignals(True)
        self.columns.clearSelection()
        self.columns.blockSignals(False)
        self._update_column_counter()
        self._mark_ready()

    def _update_column_counter(self) -> None:
        self.lbl_col_count.setText(
            self._t("selected_count", selected=len(self._selected_column_set), total=len(self._all_numeric_cols))
        )

    def selected_columns(self) -> list[str]:
        if not self._all_numeric_cols:
            return [i.text() for i in self.columns.selectedItems()]
        return [c for c in self._all_numeric_cols if c in self._selected_column_set]

    def _refresh_single_filter(self, widget: QListWidget, col: str, prev_col_attr: str) -> None:
        if self.data is None:
            return
        prev_col = getattr(self, prev_col_attr, "")
        prev_states: dict[str, Qt.CheckState] = {}
        if col == prev_col and widget.count() > 0:
            for i in range(widget.count()):
                it = widget.item(i)
                prev_states[it.text()] = it.checkState()
        setattr(self, prev_col_attr, col)

        widget.clear()
        if col and col in self.data:
            vals = sorted(self.data[col].astype("object").where(self.data[col].notna(), "(blank)").astype(str).unique())
            has_non_blank = any(v != "(blank)" for v in vals)
            for v in vals:
                it = QListWidgetItem(v)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                if v in prev_states:
                    it.setCheckState(prev_states[v])
                else:
                    checked = not (v == "(blank)" and has_non_blank)
                    it.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                widget.addItem(it)

    def _refresh_vendor_filter(self, *_) -> None:
        self._refresh_single_filter(self.vendor_values, self.vendor_column.currentText(), "_last_vendor_col")

    def _refresh_facet_filter(self, *_) -> None:
        self._refresh_single_filter(self.facet_values, self.facet_column.currentText(), "_last_facet_col")

    def _refresh_filters(self, *_) -> None:
        self._refresh_vendor_filter()
        self._refresh_facet_filter()

    @staticmethod
    def _check_all_list(widget: QListWidget, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(widget.count()):
            widget.item(i).setCheckState(state)

    @staticmethod
    def checked(widget: QListWidget) -> list[str]:
        return [
            widget.item(i).text()
            for i in range(widget.count())
            if widget.item(i).checkState() == Qt.CheckState.Checked
        ]

    def run_mapping(self) -> None:
        if self.measurement_data is None or self.mapping_data is None:
            self._error(self._t("err_load_both_first"))
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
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
                self._progress(100, self._t("status_mapping_zero"), status_key="status_mapping_zero", level="error")
            elif rate_pct < 50.0:
                kw = dict(matched=matched_n, total=self.mapping_info["unit_rows"], rate=rate_pct)
                self._progress(100, self._t("status_mapping_low", **kw), status_key="status_mapping_low", status_kwargs=kw, level="warning")
            else:
                kw = dict(
                    matched=matched_n,
                    total=self.mapping_info["unit_rows"],
                    rate=rate_pct,
                    fuzzy=self.mapping_info["fuzzy_matches"],
                )
                self._progress(100, self._t("status_mapped", **kw), status_key="status_mapped", status_kwargs=kw, level="ok")
        except Exception as exc:
            self._error(str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def run_build_matrix_bridge(self) -> None:
        if self.data is None or self.bm_data is None:
            self._error(self._t("err_load_bm_first"))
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
            kw = dict(
                matched=bm_info["matched_rows"],
                total=bm_info["unit_rows"],
                rate=bm_info["match_rate_pct"],
                cols=len(bm_info["bm_columns"]),
            )
            self._progress(
                100,
                self._t("status_bm_bridged", **kw),
                status_key="status_bm_bridged",
                status_kwargs=kw,
                level="ok",
            )
        except Exception as exc:
            self._error(str(exc))

    def export_mapped_excel(self) -> None:
        if self.data is None or self.data.empty:
            self._error(self._t("err_load_meas_first"))
            return
        default_name = f"{self.workbook_path.stem}_mapped.xlsx" if self.workbook_path else "mapped_data.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, self._t("bm_export_mapped"), default_name, "Excel (*.xlsx)")
        if not path:
            return
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                out = self.data.copy()
                out.to_excel(path, index=False)
            finally:
                QApplication.restoreOverrideCursor()
            kw = dict(rows=len(out), name=Path(path).name)
            self._progress(100, self._t("status_exported_mapped", **kw), status_key="status_exported_mapped", status_kwargs=kw, level="ok")
        except Exception as exc:
            self._error(str(exc))

    # ── Specification Limits ────────────────────────────────────────────────
    def _spec_mode_changed(self, *_) -> None:
        multi = self.multi_mode.isChecked()
        self.single_spec_box.setVisible(not multi)
        self.multi_spec_box.setVisible(multi)
        self.btn_auto_fill_specs.setVisible(bool(self._sheet_limits))

    def add_spec_row(self) -> None:
        row = self.spec_table.rowCount()
        self.spec_table.insertRow(row)
        for c in range(5):
            self.spec_table.setItem(row, c, QTableWidgetItem(""))

    def delete_spec_row(self) -> None:
        row = self.spec_table.currentRow()
        if row >= 0:
            self.spec_table.removeRow(row)

    def _spec_rows(self) -> list[dict[str, str]]:
        return [
            {
                name: (self.spec_table.item(r, c).text().strip() if self.spec_table.item(r, c) else "")
                for c, name in enumerate(SPEC_COLUMNS)
            }
            for r in range(self.spec_table.rowCount())
        ]

    def auto_fill_sheet_specs(self) -> None:
        """Strictly fill specs ONLY for the currently selected measurement columns (Single or Multi Spec)."""
        selected = self.selected_columns()
        if not selected:
            self._error(self._t("err_select_cols"))
            return
        rows = build_spec_rows_from_sheet_limits(selected, self._sheet_limits)
        if not rows:
            self._progress(0, self._t("status_no_sheet_specs"), level="warning")
            return
        if not self.multi_mode.isChecked():
            first = rows[0]
            self.usl.setText("" if first.get("USL", "") == "" else str(first["USL"]))
            self.target.setText("" if first.get("Target", "") == "" else str(first["Target"]))
            self.lsl.setText("" if first.get("LSL", "") == "" else str(first["LSL"]))
            self._progress(
                100,
                self._t("status_auto_filled_single", usl=self.usl.text() or "—", target=self.target.text() or "—", lsl=self.lsl.text() or "—"),
                level="ok",
            )
            return
        # Clear any previously populated rows so unselected specs never remain
        self.spec_table.setRowCount(0)
        self.spec_table.setRowCount(len(rows))
        for r, record in enumerate(rows):
            for c, col_name in enumerate(SPEC_COLUMNS):
                self.spec_table.setItem(r, c, QTableWidgetItem(str(record.get(col_name, ""))))
        self._progress(100, self._t("status_auto_filled_specs", count=len(rows)), level="ok")

    def import_specs(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self._t("import_csv"), "", "CSV (*.csv)")
        if not path:
            return
        try:
            lines = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if not lines:
                raise ValueError("CSV file is empty.")
            first_line = lines[0]
            separator = max((",", ";", "\t"), key=lambda cand: first_line.count(cand))
            frame = pd.read_csv(path, sep=separator, decimal="," if separator == ";" else ".", encoding="utf-8-sig")
            frame.columns = [str(c).strip() for c in frame.columns]
            missing = [c for c in SPEC_COLUMNS if c not in frame.columns]
            if missing:
                raise ValueError("CSV missing columns: " + ", ".join(missing))
            self.spec_table.setRowCount(len(frame))
            for r, (_, vals) in enumerate(frame.iterrows()):
                for c, name in enumerate(SPEC_COLUMNS):
                    v = vals[name]
                    self.spec_table.setItem(r, c, QTableWidgetItem("" if pd.isna(v) else str(v)))
            self._progress(100, self._t("status_imported_specs", count=len(frame)))
        except Exception as exc:
            self._error(str(exc))

    def export_specs(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self._t("export_csv"), "multi_specs.csv", "CSV (*.csv)")
        if path:
            pd.DataFrame(self._spec_rows(), columns=SPEC_COLUMNS).to_csv(path, index=False)
            self._progress(100, self._t("status_exported_specs", path=path))

    def _mark_ready(self, *_) -> None:
        if self.data is not None:
            self._last_status_key = "status_selection_changed"
            self._last_status_kwargs = {}
            set_status_message(self.status, self._t("status_selection_changed"), "info")

    def _checked_charts(self) -> list[str]:
        result = []
        for i in range(self.chart_checks.count()):
            item = self.chart_checks.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                result.append(str(item.data(Qt.ItemDataRole.UserRole) or item.text()))
        return result

    @staticmethod
    def _number(widget: QLineEdit) -> float | None:
        text = widget.text().strip()
        if not text:
            return None
        val = float(text)
        if not np.isfinite(val):
            raise ValueError("Spec values must be finite.")
        return val

    # ── Chart Building & Pass/Fail Composition ──────────────────────────────
    def build_charts(self) -> None:
        if self.data is None:
            self._error(self._t("err_load_meas_first"))
            return
        columns = self.selected_columns()
        charts = self._checked_charts()
        if not columns:
            self._error(self._t("err_select_cols"))
            return
        if not charts:
            self._error(self._t("err_select_chart"))
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._progress(15, self._t("status_computing"), level="info")
            is_multi = self.multi_mode.isChecked()
            usl = None if is_multi else self._number(self.usl)
            target = None if is_multi else self._number(self.target)
            lsl = None if is_multi else self._number(self.lsl)
            spec_mode = "Multi Spec" if is_multi else "Single Spec"
            specs = spec_limits_for_columns(columns, spec_mode, usl, target, lsl, self._spec_rows())

            vals = self.data[columns].apply(pd.to_numeric, errors="coerce")
            fail_mask = compute_row_fail_mask(vals, columns, specs=specs)
            key = self.unit_key.currentText()
            dup_mode = str(self.duplicate_mode.currentData() or "Keep last + NG")
            dedup = deduplicate_units(self.data, key, dup_mode, fail_mask.to_numpy())
            cols = [c for c in columns if c in dedup]

            vendor = self.vendor_column.currentText()
            facet = self.facet_column.currentText()
            filtered = dedup.copy()
            vsel = self.checked(self.vendor_values)
            fsel = self.checked(self.facet_values)
            if vendor and vendor in filtered:
                v_series = filtered[vendor].astype("object").where(filtered[vendor].notna(), "(blank)").astype(str)
                filtered = filtered.loc[v_series.isin(vsel)]
            if facet and facet in filtered:
                f_series = filtered[facet].astype("object").where(filtered[facet].notna(), "(blank)").astype(str)
                filtered = filtered.loc[f_series.isin(fsel)]
            if filtered.empty:
                raise ValueError(self._t("err_no_rows"))

            raw_limit = self.sample.text().strip() or "350"
            try:
                limit = max(25, int(raw_limit))
            except ValueError as exc:
                raise ValueError(self._t("err_invalid_sample_limit")) from exc
            self._full_filtered_data = filtered.copy()
            self._chart_context = {
                "key": key,
                "columns": cols,
                "specs": specs,
                "usl": usl,
                "lsl": lsl,
                "target": target,
                "spec_mode": spec_mode,
                "vendor": vendor,
                "facet": facet,
                "vendor_values": vsel,
                "facet_values": fsel,
                "sample_limit": limit,
                "highlight_oos": self.fail_toggle.isChecked(),
                "chart_names": list(charts),
            }
            self._chart_names = list(charts)
            self._page = 0

            self._progress(45, self._t("status_calculating"), level="info")
            self._last_stats, self._last_overall = analyze_measurements(filtered, cols, usl, lsl, specs=specs)
            self._last_summary = vendor_commonality_summary(filtered, cols, vendor, facet, usl, lsl, specs=specs)
            self._last_failures = (
                fail_sn_list(filtered, cols, key, specs)
                if self.fail_toggle.isChecked()
                else pd.DataFrame(columns=["Fail SN", "Fail position", "Fail value"])
            )
            self._last_specs = specs

            self._show_table(self.summary_table, self._last_summary)
            self._apply_summary_headers()
            self._fail_selection_ready = False
            self._show_table(self.fail_table, fail_sn_summary_table(self._last_failures))
            self._apply_fail_headers()
            self.fail_table.clearSelection()
            self._filter_fail_table(self.fail_search_edit.text())
            self._fail_selection_ready = True

            unit_sns = filtered[key].astype(str).str.strip().tolist() if key and key in filtered.columns else []
            self.highlight_card.set_available_units(unit_sns)

            self._progress(75, self._t("status_rendering"), level="info")
            self._render_composed_chart_data(None)

            filtered_vals = filtered[cols].apply(pd.to_numeric, errors="coerce")
            filtered_fail_mask = compute_row_fail_mask(filtered_vals, cols, specs=specs)
            n_total = len(filtered)
            n_fail = int(filtered_fail_mask.sum())
            n_pass = n_total - n_fail
            has_spec = any(s.get("USL") is not None or s.get("LSL") is not None for s in specs)
            yield_str = f"{(n_pass / n_total * 100):.2f}%" if (n_total and has_spec) else "N/A"
            status_kw = dict(
                pages=len(charts),
                units=n_total,
                passed=n_pass,
                failed=n_fail,
                yield_str=yield_str,
            )
            self._progress(100, self._t("status_charts_ready", **status_kw), status_key="status_charts_ready", status_kwargs=status_kw)
        except Exception as exc:
            self._error(str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def _render_composed_chart_data(self, selected_fail_sns: list[str] | None) -> None:
        source = self._full_filtered_data
        ctx = self._chart_context
        if source is None or source.empty or ctx is None:
            return
        hl_units = self.highlight_card.highlighted_units()
        chart_data = compose_pass_fail_data(
            source, ctx["key"], ctx["columns"], ctx["specs"], selected_fail_sns, highlighted_sns=hl_units
        )
        style_opts = self.chart_options_dialog.to_style_options(
            get_current_theme(),
            highlighted_units=hl_units,
            selected_fail_sns=selected_fail_sns or (),
        )
        figures: dict[str, Figure] = {}
        for chart_name in ctx["chart_names"]:
            figure = Figure(figsize=(13, 7.2), dpi=160)
            common = dict(
                usl=ctx["usl"],
                lsl=ctx["lsl"],
                target=ctx["target"],
                spec_ranges=ctx["specs"],
                spec_mode=ctx["spec_mode"],
                figure=figure,
                lang=self._lang,
                stretch_x=self._stretch_x,
                stretch_y=self._stretch_y,
                style_opts=style_opts,
            )
            if chart_name == "Multi-Line Trend Chart":
                render_facet_chart(
                    chart_data,
                    ctx["columns"],
                    vendor_column=ctx["vendor"],
                    facet_column=ctx["facet"],
                    id_column=ctx["key"],
                    sample_limit=ctx["sample_limit"],
                    vendor_values=ctx["vendor_values"],
                    facet_values=ctx["facet_values"],
                    highlight_oos=ctx["highlight_oos"],
                    **common,
                )
            elif chart_name == "Box Plot by Vendor":
                render_boxplot_facets(
                    chart_data,
                    ctx["columns"],
                    vendor_column=ctx["vendor"],
                    facet_column=ctx["facet"],
                    vendor_values=ctx["vendor_values"],
                    facet_values=ctx["facet_values"],
                    **common,
                )
            else:
                render_chart(
                    chart_data,
                    ctx["columns"],
                    chart_name,
                    group_column=ctx["vendor"] or ctx["facet"],
                    id_column=ctx["key"],
                    sample_limit=ctx["sample_limit"],
                    highlight_oos=ctx["highlight_oos"],
                    **common,
                )
            figures[chart_name] = figure

        self._close_figures()
        self._chart_figures = figures
        self._pixmap_cache.clear()
        self._chart_data = chart_data
        self._render_page(animate=True)

    def _render_page(self, *, animate: bool = True) -> None:
        if not self._chart_names:
            return
        self._page = self._page % len(self._chart_names)
        name = self._chart_names[self._page]
        fig = self._chart_figures.get(name)
        if fig is None:
            return
        pixmap = self._pixmap_cache.get(name)
        if pixmap is None:
            pixmap = figure_to_pixmap(fig, dpi=180)
            self._pixmap_cache[name] = pixmap
        self.chart_view.set_figure(fig, dpi=180, animate=animate, pixmap=pixmap)
        page_txt = self._t("chart_page_fmt", idx=self._page + 1, total=len(self._chart_names), name=self._t(f"chart_{name}"))
        self.page_label.setText(page_txt)
        self.page_label.setToolTip(page_txt)

    def show_page(self, delta: int) -> None:
        if not self._chart_names:
            return
        self._page = (self._page + delta) % len(self._chart_names)
        self._render_page(animate=True)

    def _selected_fail_sns(self) -> list[str]:
        selected = []
        if self.fail_table.selectionModel() is None:
            return selected
        for index in self.fail_table.selectionModel().selectedRows():
            item = self.fail_table.item(index.row(), 0)
            if item is not None and item.text().strip():
                selected.append(item.text().strip())
        return selected

    def _on_fail_selection_changed(self) -> None:
        if not self._fail_selection_ready or not self.fail_toggle.isChecked():
            return
        selected = self._selected_fail_sns()
        self._render_composed_chart_data(selected or None)
        if self._full_filtered_data is not None and self._chart_context is not None:
            vals = self._full_filtered_data[self._chart_context["columns"]].apply(pd.to_numeric, errors="coerce")
            fail_mask = compute_row_fail_mask(vals, self._chart_context["columns"], specs=self._chart_context["specs"])
            n_total = len(self._full_filtered_data)
            n_fail = int(fail_mask.sum())
            n_pass = n_total - n_fail
            if selected:
                kw = dict(passed=n_pass, sel=len(set(selected)))
                self._last_status_key = "status_fail_overlay"
                self._last_status_kwargs = kw
                set_status_message(self.status, self._t("status_fail_overlay", **kw), "info")
            else:
                has_spec = any(s.get("USL") is not None or s.get("LSL") is not None for s in self._chart_context["specs"])
                yield_str = f"{(n_pass / n_total * 100):.2f}%" if (n_total and has_spec) else "N/A"
                kw = dict(pages=len(self._chart_names), units=n_total, passed=n_pass, failed=n_fail, yield_str=yield_str)
                self._last_status_key = "status_charts_ready"
                self._last_status_kwargs = kw
                set_status_message(self.status, self._t("status_charts_ready", **kw), "ok")

    def _clear_fail_selection(self) -> None:
        self.fail_table.clearSelection()

    def _select_all_fails(self) -> None:
        self.fail_table.selectAll()

    def _filter_fail_table(self, text: str) -> None:
        tokens = [t.strip().casefold() for t in text.replace(";", ",").split(",") if t.strip()]
        for r in range(self.fail_table.rowCount()):
            it = self.fail_table.item(r, 0)
            sn = it.text().strip().casefold() if it else ""
            it_pos = self.fail_table.item(r, 1)
            pos = it_pos.text().strip().casefold() if it_pos else ""
            visible = True if not tokens else any(tok in sn or tok in pos for tok in tokens)
            self.fail_table.setRowHidden(r, not visible)

    def _select_fail_by_text(self) -> None:
        raw = self.fail_search_edit.text().strip()
        if not raw:
            return
        tokens = [t.strip().casefold() for t in raw.replace(";", ",").split(",") if t.strip()]
        self._fail_selection_ready = False
        self.fail_table.clearSelection()
        for r in range(self.fail_table.rowCount()):
            it = self.fail_table.item(r, 0)
            sn = it.text().strip().casefold() if it else ""
            if any(tok == sn or tok in sn for tok in tokens):
                self.fail_table.selectRow(r)
        self._fail_selection_ready = True
        self._on_fail_selection_changed()

    # ── Tables Rendering ────────────────────────────────────────────────────
    def _show_table(self, table: QTableWidget, frame: pd.DataFrame) -> None:
        table.clear()
        shown = frame.head(500)
        table.setRowCount(len(shown))
        table.setColumnCount(len(frame.columns))
        table.setHorizontalHeaderLabels([str(c) for c in frame.columns])
        for r, row in enumerate(shown.itertuples(index=False, name=None)):
            for c, v in enumerate(row):
                col_name = str(frame.columns[c])
                if pd.isna(v):
                    text = ""
                elif isinstance(v, (float, np.floating)) and "%" in col_name:
                    text = f"{v:,.2f}%"
                elif isinstance(v, (float, np.floating)):
                    text = f"{v:,.4g}"
                else:
                    text = str(v)
                item = QTableWidgetItem(text)
                if "Fail" in col_name and isinstance(v, (int, float, np.number)) and v > 0:
                    item.setForeground(QColor("#f87171" if get_current_theme() == "dark" else "#dc2626"))
                table.setItem(r, c, item)
        table.resizeColumnsToContents()

    def _apply_summary_headers(self) -> None:
        if self.summary_table.columnCount() != 7:
            return
        if not self._last_summary.empty and len(self._last_summary.columns) >= 2:
            col1_title = str(self._last_summary.columns[0])
            col2_title = str(self._last_summary.columns[1])
        else:
            col1_title = self.vendor_column.currentText() or "Vendor"
            col2_title = self.facet_column.currentText() or self._t("all_units")
        self.summary_table.setHorizontalHeaderLabels([
            col1_title,
            col2_title,
            self._t("col_fail_n"),
            self._t("col_fail_pct"),
            self._t("col_pass_n"),
            self._t("col_pass_pct"),
            self._t("col_total_n"),
        ])
        self.summary_table.resizeColumnsToContents()

    def _apply_fail_headers(self) -> None:
        if self.fail_table.columnCount() == 2:
            self.fail_table.setHorizontalHeaderLabels([
                self._t("col_fail_sn"),
                self._t("col_failed_points"),
            ])
        elif self.fail_table.columnCount() == 3:
            self.fail_table.setHorizontalHeaderLabels([
                self._t("col_fail_sn"),
                self._t("col_fail_pos"),
                self._t("col_fail_val"),
            ])
        self.fail_table.resizeColumnsToContents()

    # ── Export & Reset ──────────────────────────────────────────────────────
    def _export_options(self) -> dict[str, bool] | None:
        dlg = ExportOptionsDialog(not self._last_failures.empty, self._lang, self)
        return dlg.selected() if dlg.exec() == QDialog.DialogCode.Accepted else None

    def save_png(self) -> None:
        if not self._chart_figures:
            self._error(self._t("err_build_first"))
            return
        default_name = f"Cosmetic_Chart_{APP_VERSION_TAG}.png"
        path, _ = QFileDialog.getSaveFileName(self, self._t("save_png"), default_name, "PNG (*.png)")
        if path:
            fig = self._chart_figures[self._chart_names[self._page]]
            fig.savefig(path, dpi=240, bbox_inches="tight", facecolor=fig.get_facecolor())
            self._progress(100, self._t("status_saved_png", path=path))

    def save_pdf(self) -> None:
        self._save_report("pdf")

    def export_excel(self) -> None:
        self._save_report("xlsx")

    def save_pptx(self) -> None:
        self._save_report("pptx")

    def _save_report(self, kind: str) -> None:
        if not self._chart_figures:
            self._error(self._t("err_build_first"))
            return
        opts = self._export_options()
        if opts is None:
            self._last_status_key = "status_export_cancelled"
            self._last_status_kwargs = {}
            set_status_message(self.status, self._t("status_export_cancelled"), "info")
            return
        default_name = f"Cosmetic_Data_Report_{APP_VERSION_TAG}.{kind}"
        title_key = "save_pdf" if kind == "pdf" else ("save_pptx" if kind == "pptx" else "export_excel")
        path, _ = QFileDialog.getSaveFileName(
            self,
            self._t(title_key),
            default_name,
            f"{kind.upper()} (*.{kind})",
        )
        if not path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            figs = self._chart_figures if opts["charts"] else {}
            summary = self._last_summary if opts["summary"] else pd.DataFrame()
            stats = self._last_stats if opts["stats"] else pd.DataFrame()
            fails = self._last_failures if opts["failures"] else pd.DataFrame()
            if kind == "pdf":
                out = export_pdf_report(
                    path,
                    figs,
                    summary,
                    self._last_overall,
                    f"{APP_DISPLAY_TITLE} Report",
                    stats=stats,
                    failures=fails,
                    include_charts=opts["charts"],
                    include_summary=opts["summary"],
                    include_stats=opts["stats"],
                    include_failures=opts["failures"],
                    lang=self._lang,
                )
            elif kind == "pptx":
                out = export_pptx_report(
                    path,
                    figs,
                    summary,
                    self._last_overall,
                    f"{APP_DISPLAY_TITLE} Report",
                    stats=stats,
                    failures=fails,
                    include_charts=opts["charts"],
                    include_summary=opts["summary"],
                    include_stats=opts["stats"],
                    include_failures=opts["failures"],
                )
            else:
                out = export_engineering_charts(
                    path,
                    figs,
                    stats,
                    self._last_overall,
                    summary,
                    pd.DataFrame(self._last_specs),
                    mapped_data=self._chart_data,
                    failures=fails,
                    include_charts=opts["charts"],
                    include_summary=opts["summary"],
                    include_stats=opts["stats"],
                    include_failures=opts["failures"],
                    include_data=opts["data"],
                )
        except Exception as exc:
            self._error(str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._progress(100, self._t("status_exported_report", path=out), status_key="status_exported_report", status_kwargs=dict(path=out), level="ok")
        answer = QMessageBox.question(
            self,
            self._t("dlg_open_report_title"),
            self._t("dlg_open_report_msg", path=out),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(out).resolve())))

    def start_over(self) -> None:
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
        self._last_stats = None
        self._last_overall = None
        self._last_summary = pd.DataFrame()
        self._last_failures = pd.DataFrame()
        self._last_specs = []
        self._close_figures()
        self._pixmap_cache.clear()
        self._chart_names = []
        self._chart_data = None
        self._full_filtered_data = None
        self._chart_context = None
        self._selected_column_set.clear()
        self._all_numeric_cols = []
        self._fail_selection_ready = False
        self._last_vendor_col = ""
        self._last_facet_col = ""
        self._page = 0

        self._set_file_badge(self.data_label, self._t("meas_not_loaded"))
        self._set_file_badge(self.mapping_label, self._t("mapping_optional"))
        self._set_file_badge(self.bm_label, self._t("bm_optional"))
        for combo in (self.unit_key, self.mapping_key, self.bm_config_key, self.bm_sheet_combo, self.vendor_column, self.facet_column):
            combo.blockSignals(True)
            combo.clear()
            combo.setProperty("_all_items", [])
            combo.blockSignals(False)
        self.lbl_bm_structure.setText("")
        self.btn_export_mapped_excel.setEnabled(False)
        for flt in (self.unit_key_filter, self.mapping_key_filter, self.bm_config_filter):
            flt.clear()
        for lst in (self.vendor_values, self.facet_values, self.columns):
            lst.clear()
        self.vendor_field_search.clear()
        self.facet_field_search.clear()
        self.numeric_search.clear()
        self.usl.clear()
        self.target.clear()
        self.lsl.clear()
        self.spec_table.setRowCount(0)
        self.btn_auto_fill_specs.setVisible(False)
        self.summary_table.clear()
        self.summary_table.setRowCount(0)
        self.summary_table.setColumnCount(0)
        self.fail_search_edit.clear()
        self.highlight_card.set_available_units([])
        self.highlight_card.clear_highlight()
        self.chart_options_dialog.reset_style()
        self.fail_table.clear()
        self.fail_table.setRowCount(0)
        self.fail_table.setColumnCount(0)
        self.chart_view.clear_chart()
        empty_txt = self._t("chart_page_empty")
        self.page_label.setText(empty_txt)
        self.page_label.setToolTip(empty_txt)
        self._reset_stretch()
        self._update_column_counter()
        self._progress(0, self._t("status_reset"), status_key="status_reset", level="info")


# Compatibility alias
EngineeringChartWindow = AutoChartingWindow


def main() -> int:
    from jmp_launcher import JMPLauncherWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_TITLE)
    apply_app_theme(app)
    window = JMPLauncherWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
