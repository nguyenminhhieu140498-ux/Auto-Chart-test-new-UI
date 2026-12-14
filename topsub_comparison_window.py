"""Dedicated window for comparing Top Sub measurements vs FATP Fleet measurements."""
from __future__ import annotations

from pathlib import Path
import sys

from matplotlib.figure import Figure
import numpy as np
import pandas as pd
from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QKeySequence, QShortcut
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
    SPEC_COLUMNS,
    _norm_key,
    analyze_measurements,
    bridge_topsub_and_fatp,
    build_spec_rows_from_sheet_limits,
    compute_row_fail_mask,
    detect_best_mapping_key,
    detect_config_column,
    detect_group_column,
    detect_key_column,
    detect_topcase_sn_column,
    export_engineering_charts,
    export_pdf_report,
    export_pptx_report,
    fail_sn_list,
    fail_sn_summary_table,
    numeric_columns,
    pair_measurement_columns,
    read_build_matrix_sheet,
    read_insight_raw_sheet,
    read_measurement_sheet,
    render_topsub_fatp_boxplot,
    render_topsub_fatp_fail_lines,
    spec_limits_for_columns,
    vendor_commonality_summary,
)
from i18n import DEFAULT_LANGUAGE, LANGUAGES, tr
from insight_raw_reader import (
    extract_insight_raw_limits,
    list_workbook_sheets,
    preview_insight_raw_rows,
    read_tabular_sheet,
)
from ui_shared import (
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
    set_app_theme,
    set_status_message,
)
from version import APP_AUTHOR, APP_NAME, APP_VERSION_TAG

TOPSUB_CHART_BOXPLOT = "Top Sub vs FATP Box Plot"
TOPSUB_CHART_FAIL_LINES = "Top Sub vs FATP Fail Lines"

DUPLICATE_MODES = [
    ("Keep last + NG", "dup_keep_last_ng"),
    ("Keep last", "dup_keep_last"),
    ("Keep first", "dup_keep_first"),
]


def _ensure_offscreen_fonts() -> None:
    """Register Matplotlib TrueType DejaVu Sans fonts when headless Qt has an empty font DB."""
    if QFontDatabase.families():
        return
    try:
        import matplotlib
        ttf_dir = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        loaded_family = ""
        for ttf_name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
            ttf_path = ttf_dir / ttf_name
            if ttf_path.is_file():
                fid = QFontDatabase.addApplicationFont(str(ttf_path))
                if fid >= 0 and not loaded_family:
                    fams = QFontDatabase.applicationFontFamilies(fid)
                    if fams:
                        loaded_family = fams[0]
        if loaded_family:
            app = QApplication.instance()
            if app is not None:
                app.setFont(QFont(loaded_family, 9))
    except Exception:
        pass


class TopSubComparisonWindow(QMainWindow):
    """Dedicated comparison workspace: Top Sub (Top Case SN) ↔ Mapping ↔ FATP Fleet (Unit SN)."""

    def __init__(self, language: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        _ensure_offscreen_fonts()
        self._settings = QSettings("HiroNguyen", "AutoChartingForCosmeticData")
        saved_lang = language or str(self._settings.value("language", DEFAULT_LANGUAGE))
        valid_codes = {code for code, _ in LANGUAGES}
        self._lang = saved_lang if saved_lang in valid_codes else DEFAULT_LANGUAGE

        apply_app_theme()
        self.setMinimumSize(960, 620)
        fit_window_to_screen(self, 1500, 920)
        self._apply_window_icon()

        # Loaded datasets
        self.topsub_raw: pd.DataFrame | None = None
        self.fatp_raw: pd.DataFrame | None = None
        self.mapping_data: pd.DataFrame | None = None
        self.bm_path: Path | None = None
        self.bm_data: pd.DataFrame | None = None
        self._bm_config_col: str = ""
        self._bm_structure: dict | None = None
        self._topsub_limits: dict[str, dict[str, float]] = {}
        self._fatp_limits: dict[str, dict[str, float]] = {}

        # Bridged datasets
        self.topsub_paired: pd.DataFrame | None = None
        self.fatp_paired: pd.DataFrame | None = None
        self._mapping_added_cols: set[str] = set()
        self._bm_added_cols: set[str] = set()
        self._paired_points: list[tuple[str, str, str]] = []  # (label, ts_col, fatp_col)
        self._selected_point_set: set[str] = set()

        # Chart & Report state
        self._chart_figures: dict[str, Figure] = {}
        self._pixmap_cache: dict[str, object] = {}
        self._chart_names: list[str] = []
        self._page: int = 0
        self._stretch_x: float = 1.0
        self._stretch_y: float = 1.0
        self._last_stats: pd.DataFrame | None = None
        self._last_overall: dict | None = None
        self._last_summary: pd.DataFrame = pd.DataFrame()
        self._last_failures: pd.DataFrame = pd.DataFrame()
        self._last_specs: list[dict] = []
        self._fail_selection_ready: bool = False
        self._build_context: dict | None = None
        self._child_windows: list[QMainWindow] = []

        self._last_vendor_col = ""
        self._last_facet_col = ""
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

        t_row = QHBoxLayout()
        t_row.setSpacing(8)
        self.title_label = QLabel()
        self.title_label.setObjectName("appTitleLabel")
        self.version_badge = QLabel(APP_VERSION_TAG)
        self.version_badge.setObjectName("versionBadge")
        t_row.addWidget(self.title_label)
        t_row.addWidget(self.version_badge)
        h_layout.addLayout(t_row)

        h_layout.addStretch(1)
        self.btn_theme = QPushButton()
        self.btn_theme.clicked.connect(self.toggle_theme)
        self.btn_reset = QPushButton()
        self.btn_reset.setObjectName("dangerSubtle")
        self.btn_reset.clicked.connect(self.start_over)
        self.btn_guide = QPushButton()
        self.btn_guide.clicked.connect(self.open_guided_tour)
        h_layout.addWidget(self.btn_theme)
        h_layout.addWidget(self.btn_reset)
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
        s_layout = QGridLayout(source_bar)
        s_layout.setContentsMargins(10, 6, 10, 6)
        s_layout.setHorizontalSpacing(8)
        s_layout.setVerticalSpacing(4)

        self.btn_open_topsub = QPushButton()
        self.btn_open_topsub.setObjectName("accentSecondary")
        self.btn_open_topsub.clicked.connect(self.open_topsub)
        self.lbl_topsub = QLabel()
        self.lbl_topsub.setObjectName("fileBadge")
        self.lbl_topsub.setMinimumWidth(70)
        self.lbl_topsub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        self.btn_open_fatp = QPushButton()
        self.btn_open_fatp.setObjectName("accentSecondary")
        self.btn_open_fatp.clicked.connect(self.open_fatp)
        self.lbl_fatp = QLabel()
        self.lbl_fatp.setObjectName("fileBadge")
        self.lbl_fatp.setMinimumWidth(70)
        self.lbl_fatp.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        self.btn_open_map = QPushButton()
        self.btn_open_map.clicked.connect(self.open_mapping)
        self.lbl_map = QLabel()
        self.lbl_map.setObjectName("fileBadge")
        self.lbl_map.setMinimumWidth(70)
        self.lbl_map.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        self.btn_open_bm = QPushButton()
        self.btn_open_bm.clicked.connect(self.open_build_matrix)
        self.lbl_bm = QLabel()
        self.lbl_bm.setObjectName("fileBadge")
        self.lbl_bm.setMinimumWidth(70)
        self.lbl_bm.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        self.btn_open_jmp = QPushButton("JMP Table")
        self.btn_open_jmp.setToolTip("Open in JMP Table / Graph Builder")
        self.btn_open_jmp.setObjectName("accentPrimary")
        self.btn_open_jmp.clicked.connect(self.open_in_jmp_table)

        s_layout.addWidget(self.btn_open_topsub, 0, 0)
        s_layout.addWidget(self.lbl_topsub, 0, 1)
        s_layout.addWidget(self.btn_open_fatp, 0, 2)
        s_layout.addWidget(self.lbl_fatp, 0, 3)
        s_layout.addWidget(self.btn_open_map, 1, 0)
        s_layout.addWidget(self.lbl_map, 1, 1)
        s_layout.addWidget(self.btn_open_bm, 1, 2)
        s_layout.addWidget(self.lbl_bm, 1, 3)
        s_layout.addWidget(self.btn_open_jmp, 0, 4, 2, 1)
        s_layout.setColumnStretch(1, 1)
        s_layout.setColumnStretch(3, 1)
        root.addWidget(source_bar)

        # ── Body Splitter ───────────────────────────────────────────────────
        body_wrap = QWidget()
        body_layout = QVBoxLayout(body_wrap)
        body_layout.setContentsMargins(10, 10, 10, 8)
        body_layout.setSpacing(8)

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)

        self.input_scroll_area = QScrollArea()
        self.input_scroll_area.setWidgetResizable(True)
        self.input_scroll_area.setMinimumWidth(360)
        self.input_scroll_area.setMaximumWidth(600)
        self.input_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        controls_container = QWidget()
        cl = QVBoxLayout(controls_container)
        cl.setContentsMargins(4, 2, 8, 12)
        cl.setSpacing(10)

        # Card 1: Unit SN ↔ Top Case SN Mapping
        self.grp_bridge = QGroupBox()
        f1 = QFormLayout(self.grp_bridge)
        f1.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        f1.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        f1.setSpacing(6)
        self.lbl_ts_sn = QLabel("Top Sub File — Top Case SN")
        self.lbl_map_tc = QLabel("Mapping List — Top Case SN")
        self.lbl_map_unit = QLabel("Mapping List — Unit SN")
        self.lbl_fatp_sn = QLabel("FATP File — Unit SN")
        self.lbl_dup_mode = QLabel()
        self.lbl_bm_sheet = QLabel("Build Matrix — Sheet")
        self.lbl_bm_mode = QLabel("Build Matrix — Mode")
        self.lbl_bm_cfg = QLabel("Build Matrix — Config Column")

        ts_wrap, self.ts_sn_filter, self.ts_sn_col = make_filterable_combo("Filter Top Sub columns...")
        tc_wrap, self.map_tc_filter, self.map_tc_col = make_filterable_combo("Filter Mapping Top Case columns...")
        mu_wrap, self.map_unit_filter, self.map_unit_col = make_filterable_combo("Filter Mapping Unit SN columns...")
        fatp_wrap, self.fatp_sn_filter, self.fatp_sn_col = make_filterable_combo("Filter FATP columns...")
        bm_cfg_wrap, self.bm_cfg_filter, self.bm_cfg_col = make_filterable_combo("Filter Build Matrix config columns...")

        self.bm_sheet_combo = QComboBox()
        self.bm_sheet_combo.setMinimumHeight(30)
        self.bm_sheet_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.bm_sheet_combo.currentIndexChanged.connect(self._reload_build_matrix_from_selection)

        self.bm_mode_combo = QComboBox()
        self.bm_mode_combo.setMinimumHeight(30)
        self.bm_mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.bm_mode_combo.addItem("Table 1 — Summary / Notes", "table1")
        self.bm_mode_combo.addItem("Table 2 — Detailed BOM (Component → Vendor)", "table2")
        self.bm_mode_combo.setCurrentIndex(1)
        self.bm_mode_combo.currentIndexChanged.connect(self._reload_build_matrix_from_selection)

        self.lbl_bm_structure = QLabel("")
        self.lbl_bm_structure.setObjectName("mutedLabel")
        self.lbl_bm_structure.setWordWrap(True)

        self.duplicate_mode = QComboBox()
        self.duplicate_mode.setMinimumHeight(30)
        self.duplicate_mode.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for internal_mode, _ in DUPLICATE_MODES:
            self.duplicate_mode.addItem(internal_mode, internal_mode)

        fuzzy_row = QHBoxLayout()
        fuzzy_row.setSpacing(6)
        self.fuzzy_enabled = QCheckBox()
        self.fuzzy_enabled.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.fuzzy_threshold = QSpinBox()
        self.fuzzy_threshold.setRange(50, 100)
        self.fuzzy_threshold.setValue(90)
        self.fuzzy_threshold.setSuffix("%")
        self.fuzzy_threshold.setFixedWidth(70)
        fuzzy_row.addWidget(self.fuzzy_enabled, 1)
        fuzzy_row.addWidget(self.fuzzy_threshold)

        self.btn_bridge = QPushButton()
        self.btn_bridge.setObjectName("primaryButton")
        self.btn_bridge.clicked.connect(self.run_bridging)

        self.btn_export_bridged_excel = QPushButton("Export Mapped Excel (.xlsx)")
        self.btn_export_bridged_excel.setObjectName("accentSecondary")
        self.btn_export_bridged_excel.setEnabled(False)
        self.btn_export_bridged_excel.clicked.connect(self.export_bridged_excel)

        self.help_bridge = HelpBadge("", "", self)
        hdr_hb = QHBoxLayout()
        hdr_hb.addStretch(1)
        hdr_hb.addWidget(self.help_bridge)
        f1.addRow(hdr_hb)
        f1.addRow(self.lbl_ts_sn, ts_wrap)
        f1.addRow(self.lbl_map_tc, tc_wrap)
        f1.addRow(self.lbl_map_unit, mu_wrap)
        f1.addRow(self.lbl_fatp_sn, fatp_wrap)
        f1.addRow(fuzzy_row)
        f1.addRow(self.lbl_dup_mode, self.duplicate_mode)
        f1.addRow(self.lbl_bm_sheet, self.bm_sheet_combo)
        f1.addRow(self.lbl_bm_mode, self.bm_mode_combo)
        f1.addRow("", self.lbl_bm_structure)
        f1.addRow(self.lbl_bm_cfg, bm_cfg_wrap)
        f1.addRow(self.btn_bridge)
        f1.addRow(self.btn_export_bridged_excel)
        cl.addWidget(self.grp_bridge)

        # Card 2: Vendor · Breakdown Filters (with search)
        self.grp_grouping = QGroupBox()
        f2 = QFormLayout(self.grp_grouping)
        f2.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        f2.setSpacing(6)
        self.lbl_vendor_field = QLabel()
        self.vendor_field_search = QLineEdit()
        self.vendor_field_search.setClearButtonEnabled(True)
        self.vendor_field_search.textChanged.connect(lambda: self._populate_field_combos())
        self.vendor_column = QComboBox()
        self.vendor_column.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.vendor_column.setMinimumContentsLength(6)
        self.vendor_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        f2.addRow(self.lbl_vendor_field, self.vendor_field_search)
        f2.addRow("", self.vendor_column)

        v_box = QVBoxLayout()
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
        self.vendor_values.setMinimumHeight(70)
        self.vendor_values.setMaximumHeight(98)
        v_box.addLayout(v_hdr)
        v_box.addWidget(self.vendor_values)
        f2.addRow(v_box)

        self.lbl_breakdown_field = QLabel()
        self.facet_field_search = QLineEdit()
        self.facet_field_search.setClearButtonEnabled(True)
        self.facet_field_search.textChanged.connect(lambda: self._populate_field_combos())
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
        self.facet_values.setMinimumHeight(70)
        self.facet_values.setMaximumHeight(98)
        b_box.addLayout(b_hdr)
        b_box.addWidget(self.facet_values)
        f2.addRow(b_box)
        cl.addWidget(self.grp_grouping)

        # Card 3: Comparison Chart Types & Paired Measurement Points
        self.grp_points = QGroupBox()
        c3 = QVBoxLayout(self.grp_points)
        c3.setSpacing(6)
        self.chk_boxplot = QCheckBox()
        self.chk_boxplot.setChecked(True)
        self.chk_fail_lines = QCheckBox()
        self.chk_fail_lines.setChecked(True)
        c3.addWidget(self.chk_boxplot)
        c3.addWidget(self.chk_fail_lines)

        pt_hdr = QHBoxLayout()
        self.lbl_paired_cols = QLabel()
        self.lbl_pt_count = QLabel()
        self.lbl_pt_count.setObjectName("subtleHint")
        self.btn_pt_all = QPushButton()
        self.btn_pt_all.setObjectName("miniLinkButton")
        self.btn_pt_clear = QPushButton()
        self.btn_pt_clear.setObjectName("miniLinkButton")
        self.btn_pt_all.clicked.connect(self._select_visible_points)
        self.btn_pt_clear.clicked.connect(self._clear_selected_points)
        pt_hdr.addWidget(self.lbl_paired_cols)
        pt_hdr.addStretch(1)
        pt_hdr.addWidget(self.lbl_pt_count)
        pt_hdr.addWidget(self.btn_pt_all)
        pt_hdr.addWidget(self.btn_pt_clear)
        c3.addLayout(pt_hdr)

        self.point_search = QLineEdit()
        self.point_search.setClearButtonEnabled(True)
        self.point_search.textChanged.connect(self._populate_points)
        c3.addWidget(self.point_search)

        self.points_list = QListWidget()
        self.points_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.points_list.setMinimumHeight(140)
        self.points_list.itemSelectionChanged.connect(self._sync_selected_points)
        c3.addWidget(self.points_list)
        cl.addWidget(self.grp_points)

        # Card 4: Spec Limits
        self.grp_specs = QGroupBox()
        s4 = QVBoxLayout(self.grp_specs)
        s4.setSpacing(6)
        mode_row = QHBoxLayout()
        self.single_mode = QRadioButton()
        self.multi_mode = QRadioButton()
        self.single_mode.setChecked(True)
        mode_row.addWidget(self.single_mode)
        mode_row.addWidget(self.multi_mode)
        mode_row.addStretch(1)
        s4.addLayout(mode_row)

        self.single_spec_box = QWidget()
        sf = QFormLayout(self.single_spec_box)
        sf.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        sf.setContentsMargins(0, 2, 0, 2)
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
        self.spec_table = QTableWidget(0, 5)
        self.spec_table.setMinimumHeight(135)
        self.spec_table.setAlternatingRowColors(True)
        self.spec_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        mf.addWidget(self.spec_table)

        spec_btns = QGridLayout()
        spec_btns.setSpacing(6)
        self.btn_add_spec = QPushButton()
        self.btn_del_spec = QPushButton()
        self.btn_imp_spec = QPushButton()
        self.btn_exp_spec = QPushButton()
        self.btn_add_spec.clicked.connect(self.add_spec_row)
        self.btn_del_spec.clicked.connect(self.delete_spec_row)
        self.btn_imp_spec.clicked.connect(self.import_specs)
        self.btn_exp_spec.clicked.connect(self.export_specs)
        spec_btns.addWidget(self.btn_add_spec, 0, 0)
        spec_btns.addWidget(self.btn_del_spec, 0, 1)
        spec_btns.addWidget(self.btn_imp_spec, 1, 0)
        spec_btns.addWidget(self.btn_exp_spec, 1, 1)
        mf.addLayout(spec_btns)

        self.btn_auto_fill_specs = QPushButton()
        self.btn_auto_fill_specs.setObjectName("accentSecondary")
        self.btn_auto_fill_specs.clicked.connect(self.auto_fill_sheet_specs)
        self.btn_auto_fill_specs.setVisible(False)
        s4.addWidget(self.multi_spec_box)
        s4.addWidget(self.btn_auto_fill_specs)
        cl.addWidget(self.grp_specs)

        # Card 5: Build & Export
        self.grp_actions = QGroupBox()
        a5 = QVBoxLayout(self.grp_actions)
        a5.setSpacing(7)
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
        cl.addWidget(self.grp_actions)
        cl.addStretch(1)

        self.input_scroll_area.setWidget(controls_container)
        self.main_splitter.addWidget(self.input_scroll_area)

        # ── Right Panel: Preview + Tables ───────────────────────────────────
        right_panel = QWidget()
        rl = QVBoxLayout(right_panel)
        rl.setContentsMargins(4, 0, 0, 0)
        rl.setSpacing(8)

        self.preview_splitter = QSplitter(Qt.Orientation.Vertical)
        self.preview_splitter.setChildrenCollapsible(False)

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

        tb = QHBoxLayout()
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(3)

        self.prev = QPushButton("◀")
        self.prev.setFixedWidth(28)
        self.next = QPushButton("▶")
        self.next.setFixedWidth(28)
        self.prev.clicked.connect(lambda: self.show_page(-1))
        self.next.clicked.connect(lambda: self.show_page(1))
        self.page_label = QLabel()
        self.page_label.setObjectName("pageLabel")
        self.page_label.setMinimumWidth(56)
        self.page_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        tb.addWidget(self.prev)
        tb.addWidget(self.page_label)
        tb.addWidget(self.next)
        tb.addStretch(1)

        self.fit_button = QPushButton()
        self.fit_button.setCheckable(True)
        self.fit_button.setChecked(True)
        self.fit_button.clicked.connect(lambda checked: self.chart_view.set_fit_mode(checked))
        self.actual_size_button = QPushButton()
        self.actual_size_button.clicked.connect(lambda: self.chart_view.zoom_actual_size())
        self.zoom_out_button = QPushButton("−")
        self.zoom_out_button.setFixedWidth(26)
        self.zoom_out_button.clicked.connect(lambda: self.chart_view.zoom_by(0.78))
        self.zoom_badge = QLabel("Fit")
        self.zoom_badge.setObjectName("zoomBadge")
        self.zoom_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_badge.setMinimumWidth(62)
        self.zoom_in_button = QPushButton("+")
        self.zoom_in_button.setFixedWidth(26)
        self.zoom_in_button.clicked.connect(lambda: self.chart_view.zoom_by(1.28))
        self.zoom_reset_button = QPushButton()
        self.zoom_reset_button.clicked.connect(lambda: self.chart_view.fit_to_frame(animated=True))

        for w in (
            self.fit_button, self.actual_size_button,
            self.zoom_out_button, self.zoom_badge, self.zoom_in_button,
            self.zoom_reset_button,
        ):
            tb.addWidget(w)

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
        self.btn_chart_options.clicked.connect(self._open_chart_options)
        tb_stretch.addWidget(self.btn_chart_options)

        tb_wrap.addLayout(tb)
        tb_wrap.addLayout(tb_stretch)
        cc_layout.addWidget(chart_toolbar)

        self.chart_options_dialog = ChartOptionsDialog(self._lang, self)
        self.chart_options_dialog.styleChanged.connect(self._on_jmp_style_changed)

        self.chart_view = ChartPreviewView(self)
        self.chart_view.zoomChanged.connect(self._on_zoom_changed)
        self.chart_view.unitClicked.connect(self._on_unit_clicked)
        cc_layout.addWidget(self.chart_view, 1)
        self.preview_splitter.addWidget(chart_card)

        tables_splitter = QSplitter(Qt.Orientation.Horizontal)
        tables_splitter.setChildrenCollapsible(False)

        summary_card = QFrame()
        summary_card.setObjectName("tableCard")
        sc_layout = QVBoxLayout(summary_card)
        sc_layout.setContentsMargins(10, 8, 10, 8)
        self.vendor_summary_title = QLabel()
        self.vendor_summary_title.setObjectName("sectionHeader")
        self.vendor_summary_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.summary_table = QTableWidget()
        self.summary_table.setAlternatingRowColors(True)
        self.summary_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        sc_layout.addWidget(self.vendor_summary_title)
        sc_layout.addWidget(self.summary_table, 1)
        summary_card.setMinimumWidth(200)
        tables_splitter.addWidget(summary_card)

        fail_card = QFrame()
        fail_card.setObjectName("tableCard")
        fail_card.setMinimumWidth(200)
        fc_layout = QVBoxLayout(fail_card)
        fc_layout.setContentsMargins(10, 8, 10, 8)
        fh = QHBoxLayout()
        self.fail_title = QLabel()
        self.fail_title.setObjectName("sectionHeader")
        self.fail_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_fail_show_all = QPushButton(self._t("btn_show_all_fail"))
        self.btn_fail_show_all.setObjectName("miniLinkButton")
        self.btn_fail_show_all.clicked.connect(lambda: self.fail_table.selectAll())
        self.btn_clear_fail = QPushButton(self._t("btn_clear_fail_none"))
        self.btn_clear_fail.setObjectName("miniLinkButton")
        self.btn_clear_fail.clicked.connect(lambda: self.fail_table.clearSelection())
        fh.addWidget(self.fail_title, 1)
        fh.addWidget(self.btn_fail_show_all)
        fh.addWidget(self.btn_clear_fail)
        self.fail_search_edit = QLineEdit()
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
        self.fail_table.itemSelectionChanged.connect(self._on_fail_selection_changed)
        fc_layout.addLayout(fh)
        fc_layout.addWidget(self.fail_search_edit)
        fc_layout.addWidget(self.fail_hint)
        fc_layout.addWidget(self.fail_table, 1)
        tables_splitter.addWidget(fail_card)

        self.highlight_card = UnitHighlightCard(self._lang, self)
        self.highlight_card.setMinimumWidth(200)
        self.highlight_card.highlightChanged.connect(self._on_jmp_style_changed)
        tables_splitter.addWidget(self.highlight_card)

        tables_splitter.setStretchFactor(0, 5)
        tables_splitter.setStretchFactor(1, 3)
        tables_splitter.setStretchFactor(2, 3)
        tables_splitter.setSizes([420, 280, 260])

        tables_scroll = QScrollArea()
        tables_scroll.setWidgetResizable(True)
        tables_scroll.setFrameShape(QFrame.Shape.NoFrame)
        tables_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        tables_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tables_scroll.setWidget(tables_splitter)

        self.preview_splitter.addWidget(tables_scroll)
        self.preview_splitter.setStretchFactor(0, 8)
        self.preview_splitter.setStretchFactor(1, 3)
        self.preview_splitter.setSizes([640, 230])
        rl.addWidget(self.preview_splitter, 1)

        self.main_splitter.addWidget(right_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([410, 1090])
        body_layout.addWidget(self.main_splitter, 1)

        status_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(120)
        self.status = QLabel()
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.version = QLabel()
        self.version.setObjectName("subtleHint")
        self.version.setMinimumWidth(0)
        self.version.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.version.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.progress)
        status_row.addWidget(self.status, 3)
        status_row.addWidget(self.version, 2)
        body_layout.addLayout(status_row)
        root.addWidget(body_wrap, 1)

        self.vendor_column.currentTextChanged.connect(self._refresh_vendor_filter)
        self.facet_column.currentTextChanged.connect(self._refresh_facet_filter)
        self.single_mode.toggled.connect(self._spec_mode_changed)
        self.multi_mode.toggled.connect(self._spec_mode_changed)

        zoom_targets = {self.summary_table: self.summary_table, self.summary_table.viewport(): self.summary_table,
                        self.fail_table: self.fail_table, self.fail_table.viewport(): self.fail_table}
        self._table_zoom_filter = TableZoomFilter(zoom_targets, self)
        for t in zoom_targets:
            t.installEventFilter(self._table_zoom_filter)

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
        if self._build_context is not None:
            self._rerender_all_charts()

    def _apply_language(self) -> None:
        self.setWindowTitle(f"{self._t('ts_window_title')} — {APP_VERSION_TAG}")
        self.title_label.setText(self._t("ts_window_title"))
        self.btn_theme.setText(self._t("btn_theme_dark") if get_current_theme() == "light" else self._t("btn_theme_light"))
        self.btn_guide.setText(self._t("btn_guide"))
        self.btn_chart_options.setText(self._t("btn_chart_options"))
        self.chart_options_dialog.apply_language(self._lang)
        self.highlight_card.apply_language(self._lang)
        self.help_bridge.set_help(self._t("ts_sec_bridge"), self._t("help_sec_data"))
        self.fuzzy_enabled.setText(self._t("fuzzy_enable"))
        self.lang_label.setText(self._t("language_label"))
        self.btn_open_topsub.setText(self._t("ts_open_topsub"))
        self.btn_open_fatp.setText(self._t("ts_open_fatp"))
        self.btn_open_map.setText(self._t("ts_open_mapping"))
        self.btn_open_bm.setText(self._t("open_build_matrix"))
        if self.topsub_raw is None:
            self.lbl_topsub.setText(self._t("ts_not_loaded"))
        if self.fatp_raw is None:
            self.lbl_fatp.setText(self._t("ts_not_loaded"))
        if self.mapping_data is None:
            self.lbl_map.setText(self._t("ts_not_loaded"))
        if self.bm_data is None:
            self.lbl_bm.setText(self._t("bm_optional"))

        self.grp_bridge.setTitle(self._t("ts_sec_bridge"))
        self.lbl_ts_sn.setText("Top Sub File — Top Case SN")
        self.lbl_map_tc.setText("Mapping List — Top Case SN")
        self.lbl_map_unit.setText("Mapping List — Unit SN")
        self.lbl_fatp_sn.setText("FATP File — Unit SN")
        self.lbl_dup_mode.setText(self._t("duplicate_mode"))
        self.lbl_bm_cfg.setText("Build Matrix — Config Column")
        self.btn_bridge.setText(self._t("ts_bridge_btn"))

        cur_dup = self.duplicate_mode.currentData()
        self.duplicate_mode.blockSignals(True)
        for i, (iv, tk) in enumerate(DUPLICATE_MODES):
            self.duplicate_mode.setItemText(i, self._t(tk))
            self.duplicate_mode.setItemData(i, iv)
        if cur_dup:
            idx = self.duplicate_mode.findData(cur_dup)
            if idx >= 0:
                self.duplicate_mode.setCurrentIndex(idx)
        self.duplicate_mode.blockSignals(False)

        self.grp_grouping.setTitle(self._t("sec_grouping"))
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

        self.grp_points.setTitle(self._t("ts_sec_points"))
        self.chk_boxplot.setText(self._t("ts_chart_boxplot"))
        self.chk_fail_lines.setText(self._t("ts_chart_fail_lines"))
        self.lbl_paired_cols.setText(self._t("numeric_columns"))
        self.point_search.setPlaceholderText(self._t("find_measurements"))
        self.btn_pt_all.setText(self._t("select_visible"))
        self.btn_pt_clear.setText(self._t("clear_selection"))
        self._update_point_counter()

        self.grp_specs.setTitle(self._t("sec_specs"))
        self.single_mode.setText(self._t("single_spec"))
        self.multi_mode.setText(self._t("multi_spec"))
        self.lbl_usl.setText(self._t("usl"))
        self.lbl_target.setText(self._t("target_nominal"))
        self.lbl_lsl.setText(self._t("lsl"))
        self.spec_table.setHorizontalHeaderLabels([self._t("col_start_point"), self._t("col_end_point"), "USL", "Target", "LSL"])
        self.btn_add_spec.setText(self._t("add_spec_row"))
        self.btn_del_spec.setText(self._t("delete_spec_row"))
        self.btn_imp_spec.setText(self._t("import_csv"))
        self.btn_exp_spec.setText(self._t("export_csv"))
        self.btn_auto_fill_specs.setText(self._t("auto_fill_sheet_specs"))

        self.grp_actions.setTitle(self._t("sec_actions"))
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
        ver_txt = self._t("version_footer", app_name=APP_NAME, version=APP_VERSION_TAG, author=APP_AUTHOR)
        self.version.setText(ver_txt)
        self.version.setToolTip(ver_txt)

        if self._chart_names:
            cur_name = self._chart_names[self._page]
            full_pg = self._t("chart_page_fmt", idx=self._page + 1, total=len(self._chart_names), name=self._t(f"chart_{cur_name}"))
            self.page_label.setText(f"Chart {self._page + 1} / {len(self._chart_names)}")
            self.page_label.setToolTip(full_pg)
        else:
            self.page_label.setText(self._t("chart_page_empty"))
            self.page_label.setToolTip("")

    def toggle_theme(self) -> None:
        nxt = "dark" if get_current_theme() == "light" else "light"
        set_app_theme(nxt, QApplication.instance())
        self.btn_theme.setText(self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light"))
        self._rerender_all_charts()

    def open_guided_tour(self) -> None:
        steps = [
            (self._t("ts_sec_bridge"), self._t("help_sec_data")),
            (self._t("sec_grouping"), self._t("help_sec_vendor")),
            (self._t("ts_sec_points"), self._t("help_sec_charts")),
            (self._t("sec_specs"), self._t("help_sec_spec")),
            (self._t("sec_actions"), self._t("help_sec_export")),
        ]
        GuidedTourDialog(steps, title=self._t("btn_guide"), parent=self).exec()

    def _open_chart_options(self) -> None:
        self.chart_options_dialog.show()
        self.chart_options_dialog.raise_()
        self.chart_options_dialog.activateWindow()

    def _on_jmp_style_changed(self) -> None:
        self._rerender_all_charts()

    def _on_unit_clicked(self, sn: str) -> None:
        self.highlight_card.set_highlighted_unit(sn or None)
        self._rerender_all_charts()

    def _progress(self, value: int, message: str, *, level: str | None = None) -> None:
        self.progress.setValue(value)
        resolved = level or ("ok" if value >= 100 else "info")
        set_status_message(self.status, message, resolved)
        QApplication.processEvents()

    def _error(self, message: str) -> None:
        self.progress.setValue(0)
        set_status_message(self.status, f"ERROR — {message}", "error")
        QMessageBox.critical(self, self._t("error_title"), message)

    # ── File Loaders ────────────────────────────────────────────────────────
    def _load_measurement_dialog(self, title_key: str):
        path, _ = QFileDialog.getOpenFileName(
            self,
            self._t(title_key),
            "",
            "Excel / CSV (*.xlsx *.xlsm *.xls *.csv *.tsv);;All Files (*)",
        )
        if not path:
            return None
        sheets = list_workbook_sheets(path)
        sheet = sheets[0]
        if len(sheets) > 1:
            dlg = MultiSheetDialog(sheets, self._lang, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            chosen = dlg.selected()
            if not chosen:
                return None
            sheet = chosen[0]
        prev_rows, suggested = preview_insight_raw_rows(path, sheet, max_rows=50, max_cols=30)
        hdr_dlg = InsightHeaderDialog(
            prev_rows,
            suggested,
            self._lang,
            self,
            load_more_cb=lambda n: preview_insight_raw_rows(path, sheet, max_rows=n, max_cols=30)[0],
        )
        if hdr_dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        hdr = hdr_dlg.header_row()
        frame, limits = read_insight_raw_sheet(path, sheet, hdr, return_limits=True)
        return Path(path), sheet, frame, limits

    def open_topsub(self) -> None:
        try:
            loaded = self._load_measurement_dialog("ts_open_topsub")
            if not loaded:
                return
            path, sheet, frame, limits = loaded
            self.topsub_raw = frame
            self._topsub_limits = limits
            self.lbl_topsub.setText(f"{path.name} ({len(frame):,})")
            self._refresh_bridge_combos()
            self._refresh_auto_fill_visibility()
            self._progress(100, self._t("status_loaded_rows", rows=len(frame), sheet=sheet, extra=""))
        except Exception as exc:
            self._error(str(exc))

    def open_fatp(self) -> None:
        try:
            loaded = self._load_measurement_dialog("ts_open_fatp")
            if not loaded:
                return
            path, sheet, frame, limits = loaded
            self.fatp_raw = frame
            self._fatp_limits = limits
            self.lbl_fatp.setText(f"{path.name} — {sheet} ({len(frame):,})")
            self._refresh_bridge_combos()
            self._refresh_auto_fill_visibility()
            self._progress(100, self._t("status_loaded_rows", rows=len(frame), sheet=sheet, extra=""))
        except Exception as exc:
            self._error(str(exc))

    def open_mapping(self) -> None:
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                self._t("ts_open_mapping"),
                "",
                "Excel / CSV (*.xlsx *.xlsm *.xls *.csv *.tsv);;All Files (*)",
            )
            if not path:
                return
            sheets = list_workbook_sheets(path)
            sheet = sheets[0]
            if len(sheets) > 1:
                sheet, ok = QInputDialog.getItem(self, self._t("ts_open_mapping"), "Sheet:", sheets, 0, False)
                if not ok:
                    return
            self.mapping_data = read_tabular_sheet(path, sheet_name=sheet)
            self.lbl_map.setText(f"{Path(path).name} ({len(self.mapping_data):,})")
            self._refresh_bridge_combos()
            self._progress(100, self._t("status_mapping_loaded", rows=len(self.mapping_data)))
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
            self.bm_path = Path(path)
            sheets = get_bm_sheet_names(path)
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
            struct = detect_bm_structure(path, sheet)
            self._bm_structure = struct
            if mode == "table1":
                bm_df, cfg_col, meta = parse_build_matrix_table1(path, sheet)
            else:
                bm_df, cfg_col, meta = parse_build_matrix_table2(path, sheet)
            self.bm_data = bm_df
            self._bm_config_col = cfg_col or "Config"
            self.lbl_bm.setText(f"{self.bm_path.name} — {sheet} ({len(bm_df)})")
            t1_n = len(struct.get("table1_attributes", []))
            t2_n = len(struct.get("table2_components", []))
            n_cfg = len(struct.get("configs", []))
            self.lbl_bm_structure.setText(
                f"Sheet '{sheet}' | Table 1: {t1_n} attr rows × {n_cfg} configs | Table 2: {t2_n} components × {n_cfg} configs"
            )
            self._refresh_bridge_combos()
            self._progress(100, self._t("status_bm_loaded", rows=len(self.bm_data), cols=len(self.bm_data.columns)))
        except Exception as exc:
            self._error(str(exc))

    @staticmethod
    def _set_combo(combo: QComboBox, names: list[str], selected: str = "") -> None:
        populate_filterable_combo(combo, names, selected)

    def _refresh_bridge_combos(self) -> None:
        if self.topsub_raw is not None:
            cols = [str(c) for c in self.topsub_raw.columns]
            self._set_combo(self.ts_sn_col, cols, detect_key_column(self.topsub_raw) or "")
        if self.fatp_raw is not None:
            cols = [str(c) for c in self.fatp_raw.columns]
            self._set_combo(self.fatp_sn_col, cols, detect_key_column(self.fatp_raw) or "")
        if self.mapping_data is not None:
            mcols = [str(c) for c in self.mapping_data.columns]
            best_tc = detect_topcase_sn_column(self.mapping_data, self.topsub_raw, self.ts_sn_col.currentText()) or ""
            best_unit = detect_best_mapping_key(self.fatp_raw, self.fatp_sn_col.currentText(), self.mapping_data) or ""
            self._set_combo(self.map_tc_col, mcols, best_tc)
            self._set_combo(self.map_unit_col, mcols, best_unit)
        if self.bm_data is not None:
            bcols = [str(c) for c in self.bm_data.columns]
            self._set_combo(self.bm_cfg_col, bcols, detect_config_column(self.bm_data) or "")

    def run_bridging(self) -> None:
        try:
            dup_mode = str(self.duplicate_mode.currentData() or "Keep last + NG")
            res = bridge_topsub_and_fatp(
                self.topsub_raw,
                self.fatp_raw,
                self.mapping_data,
                topsub_sn_col=self.ts_sn_col.currentText(),
                map_tc_col=self.map_tc_col.currentText(),
                map_unit_col=self.map_unit_col.currentText(),
                fatp_sn_col=self.fatp_sn_col.currentText(),
                dup_mode=dup_mode,
                bm_df=self.bm_data,
                bm_config_col=self.bm_cfg_col.currentText() or None,
                fuzzy=self.fuzzy_enabled.isChecked(),
                fuzzy_threshold=self.fuzzy_threshold.value(),
            )
            self.topsub_paired = res["topsub_paired"]
            self.fatp_paired = res["fatp_paired"]
            self._mapping_added_cols = set(res["mapping_columns"])
            self._bm_added_cols = set(res["bm_columns"])
            self.btn_export_bridged_excel.setEnabled(self.fatp_paired is not None and not self.fatp_paired.empty)

            excluded_cols = {
                *(str(c) for c in self._mapping_added_cols),
                *(str(c) for c in self._bm_added_cols),
                "__unit_key",
                "__tc_key",
            }
            non_meas_cf = {
                "ct", "sf", "sf.1", "date", "time", "sn count", "a test count",
                "unit number", "machine cycle time", "transdatetime", "inputdatetime",
                "wo", "unit", "line", "remark",
            }
            ts_num = [
                c for c in numeric_columns(self.topsub_paired)
                if c not in excluded_cols and c.strip().casefold() not in non_meas_cf
            ]
            fatp_num = [
                c for c in numeric_columns(self.fatp_paired)
                if c not in excluded_cols and c.strip().casefold() not in non_meas_cf
            ]
            self._paired_points = pair_measurement_columns(ts_num, fatp_num)
            self._selected_point_set = {lbl for lbl, _ts, _fc in self._paired_points}
            self._populate_points()
            self._populate_field_combos()
            self._refresh_auto_fill_visibility()
            s = res["summary"]
            if s["paired_units"] == 0:
                self._progress(100, self._t("status_mapping_zero"), level="error")
            else:
                self._progress(
                    100,
                    self._t(
                        "ts_status_bridged_fuzzy",
                        paired=s["paired_units"],
                        ts_n=s["topsub_rows"],
                        fatp_n=s["fatp_rows"],
                        fuzzy=s.get("fuzzy_matches", 0),
                        pts=len(self._paired_points),
                    ),
                    level="ok",
                )
        except Exception as exc:
            self._error(str(exc))

    def export_bridged_excel(self) -> None:
        if self.fatp_paired is None or self.fatp_paired.empty:
            self._error("Run bridging first before exporting.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Mapped Excel", "topsub_fatp_mapped.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        try:
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                self.fatp_paired.to_excel(writer, sheet_name="FATP_Mapped", index=False)
                if self.topsub_paired is not None and not self.topsub_paired.empty:
                    self.topsub_paired.to_excel(writer, sheet_name="TopSub_Mapped", index=False)
            self._progress(100, f"Exported mapped Excel ({len(self.fatp_paired):,} rows) -> {Path(path).name}", level="ok")
        except Exception as exc:
            self._error(str(exc))

    def _populate_field_combos(self) -> None:
        if self.fatp_paired is None:
            return
        all_cols = [str(c) for c in self.fatp_paired.columns if c not in {"__unit_key", "__tc_key"}]
        v_eligible = filter_vendor_breakdown_fields(all_cols, self._mapping_added_cols, self._bm_added_cols, self.vendor_field_search.text())
        b_eligible = filter_vendor_breakdown_fields(all_cols, self._mapping_added_cols, self._bm_added_cols, self.facet_field_search.text())

        prev_v = self.vendor_column.currentText()
        auto_v = detect_group_column(self.fatp_paired[v_eligible]) if v_eligible else ""
        self._set_combo(self.vendor_column, v_eligible, prev_v if prev_v in v_eligible else (auto_v or ""))

        prev_b = self.facet_column.currentText()
        auto_b = next(
            (c for c in b_eligible if any(k in c.casefold() for k in ("housing", "trackpad", "config", "station", "color"))),
            "",
        )
        self._set_combo(self.facet_column, b_eligible, prev_b if prev_b in b_eligible else auto_b)
        self._refresh_vendor_filter()
        self._refresh_facet_filter()

    def _refresh_single_filter(self, widget: QListWidget, col: str, prev_col_attr: str) -> None:
        if self.fatp_paired is None:
            return
        prev_col = getattr(self, prev_col_attr, "")
        prev_states: dict[str, Qt.CheckState] = {}
        if col == prev_col and widget.count() > 0:
            for i in range(widget.count()):
                it = widget.item(i)
                prev_states[it.text()] = it.checkState()
        setattr(self, prev_col_attr, col)

        widget.clear()
        if col and col in self.fatp_paired:
            vals = sorted(self.fatp_paired[col].astype("object").where(self.fatp_paired[col].notna(), "(blank)").astype(str).unique())
            has_non_blank = any(v != "(blank)" for v in vals)
            for v in vals:
                it = QListWidgetItem(v)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                if v in prev_states:
                    it.setCheckState(prev_states[v])
                else:
                    it.setCheckState(Qt.CheckState.Unchecked if (v == "(blank)" and has_non_blank) else Qt.CheckState.Checked)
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
        return [widget.item(i).text() for i in range(widget.count()) if widget.item(i).checkState() == Qt.CheckState.Checked]

    def _populate_points(self, *_) -> None:
        q = self.point_search.text().strip().casefold()
        self.points_list.blockSignals(True)
        self.points_list.clear()
        for lbl, ts_col, _fc in self._paired_points:
            if q and q not in lbl.casefold() and q not in ts_col.casefold():
                continue
            display = lbl if lbl == ts_col else f"{lbl}  ←  {ts_col}"
            item = QListWidgetItem(display)
            item.setData(Qt.ItemDataRole.UserRole, lbl)
            self.points_list.addItem(item)
            if lbl in self._selected_point_set:
                item.setSelected(True)
        self.points_list.blockSignals(False)
        self._update_point_counter()

    def _sync_selected_points(self) -> None:
        visible = {self.points_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.points_list.count())}
        vis_sel = {i.data(Qt.ItemDataRole.UserRole) for i in self.points_list.selectedItems()}
        self._selected_point_set = (self._selected_point_set - visible) | vis_sel
        self._update_point_counter()

    def _select_visible_points(self) -> None:
        self.points_list.blockSignals(True)
        for i in range(self.points_list.count()):
            it = self.points_list.item(i)
            it.setSelected(True)
            self._selected_point_set.add(it.data(Qt.ItemDataRole.UserRole))
        self.points_list.blockSignals(False)
        self._update_point_counter()

    def _clear_selected_points(self) -> None:
        self._selected_point_set.clear()
        self.points_list.blockSignals(True)
        self.points_list.clearSelection()
        self.points_list.blockSignals(False)
        self._update_point_counter()

    def _update_point_counter(self) -> None:
        self.lbl_pt_count.setText(self._t("selected_count", selected=len(self._selected_point_set), total=len(self._paired_points)))

    def selected_paired_points(self) -> list[tuple[str, str, str]]:
        return [pt for pt in self._paired_points if pt[0] in self._selected_point_set]

    # ── Specs ───────────────────────────────────────────────────────────────
    def _refresh_auto_fill_visibility(self) -> None:
        has_limits = bool(self._fatp_limits or self._topsub_limits)
        self.btn_auto_fill_specs.setVisible(has_limits)

    def _spec_mode_changed(self, *_) -> None:
        multi = self.multi_mode.isChecked()
        self.single_spec_box.setVisible(not multi)
        self.multi_spec_box.setVisible(multi)
        self._refresh_auto_fill_visibility()

    def add_spec_row(self) -> None:
        r = self.spec_table.rowCount()
        self.spec_table.insertRow(r)
        for c in range(5):
            self.spec_table.setItem(r, c, QTableWidgetItem(""))

    def delete_spec_row(self) -> None:
        r = self.spec_table.currentRow()
        if r >= 0:
            self.spec_table.removeRow(r)

    def _spec_rows(self) -> list[dict[str, str]]:
        return [
            {name: (self.spec_table.item(r, c).text().strip() if self.spec_table.item(r, c) else "")
             for c, name in enumerate(SPEC_COLUMNS)}
            for r in range(self.spec_table.rowCount())
        ]

    def auto_fill_sheet_specs(self) -> None:
        selected = self.selected_paired_points()
        if not selected:
            self._error(self._t("err_select_cols"))
            return
        labels = [lbl for lbl, _ts, _fc in selected]
        # Prefer FATP sheet limits, fallback to Top Sub limits for selected points ONLY
        fatp_lim_cf = {str(k).strip().casefold(): v for k, v in self._fatp_limits.items()}
        ts_lim_cf = {str(k).strip().casefold(): v for k, v in self._topsub_limits.items()}
        merged_limits: dict[str, dict[str, float]] = {}
        for lbl, ts_col, fatp_col in selected:
            if fatp_col in self._fatp_limits:
                merged_limits[lbl] = self._fatp_limits[fatp_col]
            elif fatp_col.strip().casefold() in fatp_lim_cf:
                merged_limits[lbl] = fatp_lim_cf[fatp_col.strip().casefold()]
            elif ts_col in self._topsub_limits:
                merged_limits[lbl] = self._topsub_limits[ts_col]
            elif ts_col.strip().casefold() in ts_lim_cf:
                merged_limits[lbl] = ts_lim_cf[ts_col.strip().casefold()]
            elif lbl.strip().casefold() in fatp_lim_cf:
                merged_limits[lbl] = fatp_lim_cf[lbl.strip().casefold()]
            elif lbl.strip().casefold() in ts_lim_cf:
                merged_limits[lbl] = ts_lim_cf[lbl.strip().casefold()]
        rows = build_spec_rows_from_sheet_limits(labels, merged_limits)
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
        self.spec_table.setRowCount(0)
        self.spec_table.setRowCount(len(rows))
        for r, rec in enumerate(rows):
            for c, cname in enumerate(SPEC_COLUMNS):
                self.spec_table.setItem(r, c, QTableWidgetItem(str(rec.get(cname, ""))))
        self._progress(100, self._t("status_auto_filled_specs", count=len(rows)), level="ok")

    def import_specs(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self._t("import_csv"), "", "CSV (*.csv)")
        if not path:
            return
        try:
            lines = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if not lines:
                raise ValueError("CSV file is empty.")
            sep = max((",", ";", "\t"), key=lambda c: lines[0].count(c))
            df = pd.read_csv(path, sep=sep, decimal="," if sep == ";" else ".", encoding="utf-8-sig")
            df.columns = [str(c).strip() for c in df.columns]
            missing = [c for c in SPEC_COLUMNS if c not in df.columns]
            if missing:
                raise ValueError("CSV missing columns: " + ", ".join(missing))
            self.spec_table.setRowCount(len(df))
            for r, (_, vals) in enumerate(df.iterrows()):
                for c, name in enumerate(SPEC_COLUMNS):
                    v = vals[name]
                    self.spec_table.setItem(r, c, QTableWidgetItem("" if pd.isna(v) else str(v)))
            self._progress(100, self._t("status_imported_specs", count=len(df)))
        except Exception as exc:
            self._error(str(exc))

    def export_specs(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self._t("export_csv"), "topsub_fatp_specs.csv", "CSV (*.csv)")
        if path:
            pd.DataFrame(self._spec_rows(), columns=SPEC_COLUMNS).to_csv(path, index=False)
            self._progress(100, self._t("status_exported_specs", path=path))

    @staticmethod
    def _number(widget: QLineEdit) -> float | None:
        t = widget.text().strip()
        if not t:
            return None
        v = float(t)
        if not np.isfinite(v):
            raise ValueError("Spec values must be finite.")
        return v

    # ── Chart Building & Stretch ────────────────────────────────────────────
    def _on_stretch_sliding(self, *_args) -> None:
        sx = self.slider_x.value() / 100.0
        sy = self.slider_y.value() / 100.0
        self.chart_view.set_preview_stretch(sx / max(0.01, self._stretch_x), sy / max(0.01, self._stretch_y))

    def _on_stretch_committed(self) -> None:
        self._stretch_x = self.slider_x.value() / 100.0
        self._stretch_y = self.slider_y.value() / 100.0
        if self._build_context is not None:
            self._rerender_all_charts()

    def _reset_stretch(self) -> None:
        self.slider_x.blockSignals(True)
        self.slider_y.blockSignals(True)
        self.slider_x.setValue(100)
        self.slider_y.setValue(100)
        self.slider_x.blockSignals(False)
        self.slider_y.blockSignals(False)
        self._stretch_x = 1.0
        self._stretch_y = 1.0
        self.chart_view.set_preview_stretch(1.0, 1.0)
        if self._build_context is not None:
            self._rerender_all_charts()

    def _on_zoom_changed(self, scale: float, is_fit: bool) -> None:
        self.fit_button.blockSignals(True)
        self.fit_button.setChecked(is_fit)
        self.fit_button.blockSignals(False)
        pct = int(round(scale * 100))
        self.zoom_badge.setText(f"{pct}%")

    def open_in_jmp_table(self) -> None:
        """Convert the paired Top Sub + FATP dataset and specs into a JMPDataTableModel and open JMPDataTableWindow."""
        if self.topsub_paired is None or self.fatp_paired is None:
            self._error(self._t("err_map_topsub_first"))
            return
        try:
            from jmp_data_table import JMPDataTableWindow
            from jmp_models import JMPDataTableModel

            pts = self.selected_paired_points() or self._paired_points
            if not pts:
                raise ValueError(self._t("err_select_cols"))

            fatp_sn_key = self.fatp_sn_col.currentText() or "__unit_key"
            ts_sn_key = self.ts_sn_col.currentText() or "__unit_key"
            meta_cols: list[str] = []
            for c in ["__unit_key", fatp_sn_key, *sorted(self._mapping_added_cols), *sorted(self._bm_added_cols)]:
                if c and c in self.fatp_paired.columns and c not in meta_cols:
                    meta_cols.append(c)

            ts_part = pd.DataFrame({"Stage": ["Top Sub"] * len(self.topsub_paired)})
            fatp_part = pd.DataFrame({"Stage": ["FATP"] * len(self.fatp_paired)})
            for mc in meta_cols:
                if mc == fatp_sn_key and fatp_sn_key not in self.topsub_paired.columns and ts_sn_key in self.topsub_paired.columns:
                    ts_part[mc] = self.topsub_paired[ts_sn_key].to_numpy()
                elif mc in self.topsub_paired.columns:
                    ts_part[mc] = self.topsub_paired[mc].to_numpy()
                else:
                    ts_part[mc] = self.fatp_paired[mc].to_numpy()
                fatp_part[mc] = self.fatp_paired[mc].to_numpy()

            labels: list[str] = []
            for lbl, ts_col, fc_col in pts:
                labels.append(lbl)
                ts_part[lbl] = pd.to_numeric(self.topsub_paired[ts_col], errors="coerce").to_numpy()
                fatp_part[lbl] = pd.to_numeric(self.fatp_paired[fc_col], errors="coerce").to_numpy()

            combined = pd.concat([ts_part, fatp_part], ignore_index=True)

            is_multi = self.multi_mode.isChecked()
            usl = None if is_multi else self._number(self.usl)
            target = None if is_multi else self._number(self.target)
            lsl = None if is_multi else self._number(self.lsl)
            spec_mode = "Multi Spec" if is_multi else "Single Spec"
            raw_specs = spec_limits_for_columns(labels, spec_mode, usl, target, lsl, self._spec_rows())

            specs_by_col: dict[str, dict[str, float | None]] = {}
            for row in raw_specs:
                start_pt = str(row.get("Start Point", "")).strip()
                end_pt = str(row.get("End Point", "")).strip() or start_pt
                if start_pt in labels:
                    i0 = labels.index(start_pt)
                    i1 = labels.index(end_pt) if end_pt in labels else i0
                    lo, hi = min(i0, i1), max(i0, i1)
                    for col_lbl in labels[lo : hi + 1]:
                        specs_by_col[col_lbl] = {
                            "LSL": row.get("LSL"),
                            "Target": row.get("Target"),
                            "USL": row.get("USL"),
                        }

            for lbl, ts_col, fc_col in pts:
                if lbl not in specs_by_col:
                    lim = self._fatp_limits.get(fc_col) or self._topsub_limits.get(ts_col)
                    if lim:
                        specs_by_col[lbl] = {
                            "LSL": lim.get("LSL"),
                            "Target": lim.get("Target"),
                            "USL": lim.get("USL"),
                        }

            sn_col = fatp_sn_key if fatp_sn_key in combined.columns else "__unit_key"
            model = JMPDataTableModel(
                df=combined,
                name="Top Sub vs FATP (Paired)",
                source_info=f"{len(self.fatp_paired):,} paired units × {len(labels)} points",
                specs_by_col=specs_by_col,
                sn_column=sn_col,
            )
            self._child_windows = [w for w in self._child_windows if w.isVisible()]
            win = JMPDataTableWindow(model, lang=self._lang)
            win.show()
            self._child_windows.append(win)
            self._progress(100, f"Opened JMP Data Table ({len(combined):,} rows)", level="ok")
        except Exception as exc:
            self._error(str(exc))

    def build_charts(self) -> None:
        if self.topsub_paired is None or self.fatp_paired is None:
            self._error(self._t("err_map_topsub_first"))
            return
        selected_pts = self.selected_paired_points()
        if not selected_pts:
            self._error(self._t("err_select_cols"))
            return
        chart_names: list[str] = []
        if self.chk_boxplot.isChecked():
            chart_names.append(TOPSUB_CHART_BOXPLOT)
        if self.chk_fail_lines.isChecked():
            chart_names.append(TOPSUB_CHART_FAIL_LINES)
        if not chart_names:
            self._error(self._t("err_select_chart"))
            return

        try:
            labels = [lbl for lbl, _ts, _fc in selected_pts]
            fatp_cols = [fc for _lbl, _ts, fc in selected_pts]
            is_multi = self.multi_mode.isChecked()
            usl = None if is_multi else self._number(self.usl)
            target = None if is_multi else self._number(self.target)
            lsl = None if is_multi else self._number(self.lsl)
            spec_mode = "Multi Spec" if is_multi else "Single Spec"
            specs = spec_limits_for_columns(labels, spec_mode, usl, target, lsl, self._spec_rows())

            vendor = self.vendor_column.currentText()
            facet = self.facet_column.currentText()
            vsel = self.checked(self.vendor_values) if (vendor and vendor in self.fatp_paired) else None
            fsel = self.checked(self.facet_values) if (facet and facet in self.fatp_paired) else None
            mask = pd.Series(True, index=self.fatp_paired.index)
            if vendor and vendor in self.fatp_paired and vsel is not None:
                mask &= self.fatp_paired[vendor].astype("object").where(self.fatp_paired[vendor].notna(), "(blank)").astype(str).isin(vsel)
            if facet and facet in self.fatp_paired and fsel is not None:
                mask &= self.fatp_paired[facet].astype("object").where(self.fatp_paired[facet].notna(), "(blank)").astype(str).isin(fsel)

            fatp_filt = self.fatp_paired.loc[mask].copy().reset_index(drop=True)
            ts_filt = self.topsub_paired.loc[mask].copy().reset_index(drop=True)
            if fatp_filt.empty:
                raise ValueError(self._t("err_no_rows"))

            fatp_sn_key = self.fatp_sn_col.currentText() or "__unit_key"
            # Rename fatp columns temporarily to canonical labels for commonality / Fail SN calculation
            fatp_canon = fatp_filt.copy()
            for lbl, _ts, fc in selected_pts:
                if lbl != fc and fc in fatp_canon:
                    fatp_canon[lbl] = fatp_canon[fc]

            self._last_stats, self._last_overall = analyze_measurements(fatp_canon, labels, usl, lsl, specs=specs)
            self._last_summary = vendor_commonality_summary(fatp_canon, labels, vendor, facet, usl, lsl, specs=specs)
            self._last_failures = fail_sn_list(fatp_canon, labels, fatp_sn_key, specs)
            self._last_specs = specs

            # Collect failing normalized SNs from FATP (and Top Sub) + map display SN -> __unit_key
            fail_vals = fatp_canon[labels].apply(pd.to_numeric, errors="coerce")
            fail_row_mask = compute_row_fail_mask(fail_vals, labels, specs=specs)
            all_fail_sns = fatp_filt.loc[fail_row_mask, "__unit_key"].astype(str).tolist()
            fail_sn_to_unit_key: dict[str, str] = {}
            if fatp_sn_key in fatp_filt.columns and "__unit_key" in fatp_filt.columns:
                for disp_sn, uk in zip(fatp_filt[fatp_sn_key].astype(str), fatp_filt["__unit_key"].astype(str)):
                    nk = _norm_key(disp_sn)
                    if nk and _norm_key(uk):
                        fail_sn_to_unit_key[nk] = _norm_key(uk)

            self._build_context = {
                "ts_df": ts_filt,
                "fatp_df": fatp_filt,
                "paired_points": selected_pts,
                "specs": specs,
                "usl": usl,
                "target": target,
                "lsl": lsl,
                "spec_mode": spec_mode,
                "all_fail_sns": all_fail_sns,
                "fail_sn_to_unit_key": fail_sn_to_unit_key,
                "chart_names": chart_names,
                "vendor": vendor,
                "facet": facet,
                "vendor_values": vsel,
                "facet_values": fsel,
            }
            self._chart_names = chart_names
            self._page = 0

            self._show_table(self.summary_table, self._last_summary)
            self._fail_selection_ready = False
            self._show_table(self.fail_table, fail_sn_summary_table(self._last_failures))
            self.fail_table.clearSelection()
            self._filter_fail_table(self.fail_search_edit.text())
            self._fail_selection_ready = True

            unit_sns = fatp_filt["__unit_key"].astype(str).str.strip().tolist() if "__unit_key" in fatp_filt.columns else []
            self.highlight_card.set_available_units(unit_sns)

            self._rerender_all_charts()

            n_total = len(fatp_filt)
            n_fail = int(fail_row_mask.sum())
            n_pass = n_total - n_fail
            has_spec = any(s.get("USL") is not None or s.get("LSL") is not None for s in specs)
            yield_str = f"{(n_pass / n_total * 100):.2f}%" if (n_total and has_spec) else "N/A"
            self._progress(100, self._t("status_charts_ready", pages=len(chart_names), units=n_total, passed=n_pass, failed=n_fail, yield_str=yield_str))
        except Exception as exc:
            self._error(str(exc))

    def _selected_fail_sns(self) -> list[str]:
        if self.fail_table.selectionModel() is None:
            return []
        alias_map = (self._build_context or {}).get("fail_sn_to_unit_key", {})
        res = []
        for idx in self.fail_table.selectionModel().selectedRows():
            it = self.fail_table.item(idx.row(), 0)
            if it is not None and it.text().strip():
                nk = _norm_key(it.text())
                res.append(alias_map.get(nk, nk))
        return res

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

    def _on_fail_selection_changed(self) -> None:
        if not self._fail_selection_ready or self._build_context is None:
            return
        self._rerender_all_charts()

    def _close_figures(self) -> None:
        for fig in self._chart_figures.values():
            try:
                fig.clear()
            except Exception:
                pass
        self._chart_figures = {}

    def closeEvent(self, event) -> None:
        self._close_figures()
        super().closeEvent(event)

    @staticmethod
    def _ensure_boxplot_top_headroom(fig: Figure, specs: list[dict], style_opts, n_pts: int) -> None:
        """Keep top USL spec badges below rotated Per-Factor Mean labels without clipping."""
        if getattr(style_opts, "y_max", None) is not None:
            return
        if "Per Factor" not in getattr(style_opts, "caption_stats", ("Per Factor",)):
            return
        spec_vals = [
            float(s[k])
            for s in (specs or [])
            for k in ("USL", "Target")
            if s.get(k) is not None and np.isfinite(float(s[k]))
        ]
        if not spec_vals:
            return
        max_spec = max(spec_vals)
        max_ax_frac = 0.56 if n_pts > 15 else 0.72
        for ax in fig.axes:
            if not ax.get_visible():
                continue
            y_lo, y_hi = ax.get_ylim()
            if max_spec > y_lo:
                needed_hi = y_lo + (max_spec - y_lo) / max_ax_frac
                if needed_hi > y_hi:
                    ax.set_ylim(y_lo, needed_hi)

    def _rerender_all_charts(self) -> None:
        ctx = self._build_context
        if ctx is None:
            return
        sel_fails = self._selected_fail_sns()
        fail_sns = sel_fails if sel_fails else ctx["all_fail_sns"]

        hl_units = self.highlight_card.highlighted_units()
        style_opts = self.chart_options_dialog.to_style_options(
            get_current_theme(),
            highlighted_units=hl_units,
            selected_fail_sns=sel_fails,
        )
        figures: dict[str, Figure] = {}
        for cname in ctx["chart_names"]:
            fig = Figure(figsize=(14, 7.6), dpi=160)
            if cname == TOPSUB_CHART_BOXPLOT:
                render_topsub_fatp_boxplot(
                    ctx["ts_df"], ctx["fatp_df"], ctx["paired_points"],
                    specs=ctx["specs"], usl=ctx["usl"], target=ctx["target"], lsl=ctx["lsl"],
                    spec_mode=ctx["spec_mode"], figure=fig, lang=self._lang,
                    stretch_x=self._stretch_x, stretch_y=self._stretch_y,
                    vendor_column=ctx.get("vendor", ""),
                    facet_column=ctx.get("facet", ""),
                    vendor_values=ctx.get("vendor_values"),
                    facet_values=ctx.get("facet_values"),
                    style_opts=style_opts,
                )
                self._ensure_boxplot_top_headroom(fig, ctx["specs"], style_opts, len(ctx["paired_points"]))
            else:
                render_topsub_fatp_fail_lines(
                    ctx["ts_df"], ctx["fatp_df"], ctx["paired_points"], fail_sns,
                    specs=ctx["specs"], usl=ctx["usl"], target=ctx["target"], lsl=ctx["lsl"],
                    spec_mode=ctx["spec_mode"], figure=fig, lang=self._lang,
                    stretch_x=self._stretch_x, stretch_y=self._stretch_y,
                    style_opts=style_opts,
                    sn_aliases=ctx.get("fail_sn_to_unit_key"),
                )
            figures[cname] = fig

        self._close_figures()
        self._chart_figures = figures
        self._pixmap_cache.clear()
        self._render_page(animate=False)

    def _render_page(self, *, animate: bool = True) -> None:
        if not self._chart_names:
            return
        self._page = self._page % len(self._chart_names)
        name = self._chart_names[self._page]
        fig = self._chart_figures.get(name)
        if fig is None:
            return
        self.chart_view.set_figure(fig, dpi=180, animate=animate)
        full_pg = self._t("chart_page_fmt", idx=self._page + 1, total=len(self._chart_names), name=self._t(f"chart_{name}"))
        self.page_label.setText(f"Chart {self._page + 1} / {len(self._chart_names)}")
        self.page_label.setToolTip(full_pg)

    def show_page(self, delta: int) -> None:
        if not self._chart_names:
            return
        self._page = (self._page + delta) % len(self._chart_names)
        self._render_page(animate=True)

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
                    item.setForeground(QColor("#dc2626"))
                table.setItem(r, c, item)
        table.resizeColumnsToContents()

    # ── Exports ─────────────────────────────────────────────────────────────
    def _export_options(self) -> dict[str, bool] | None:
        dlg = ExportOptionsDialog(not self._last_failures.empty, self._lang, self)
        return dlg.selected() if dlg.exec() == QDialog.DialogCode.Accepted else None

    def save_png(self) -> None:
        if not self._chart_figures:
            self._error(self._t("err_build_first"))
            return
        path, _ = QFileDialog.getSaveFileName(self, self._t("save_png"), f"TopSub_vs_FATP_{APP_VERSION_TAG}.png", "PNG (*.png)")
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
            self.status.setText(self._t("status_export_cancelled"))
            return
        title_key = "save_pdf" if kind == "pdf" else ("save_pptx" if kind == "pptx" else "export_excel")
        path, _ = QFileDialog.getSaveFileName(self, self._t(title_key), f"TopSub_vs_FATP_Report_{APP_VERSION_TAG}.{kind}", f"{kind.upper()} (*.{kind})")
        if not path:
            return
        try:
            figs = self._chart_figures if opts["charts"] else {}
            summary = self._last_summary if opts["summary"] else pd.DataFrame()
            stats = self._last_stats if opts["stats"] else pd.DataFrame()
            fails = self._last_failures if opts["failures"] else pd.DataFrame()
            report_title = f"{self._t('ts_window_title')} — {APP_VERSION_TAG}"
            if kind == "pdf":
                out = export_pdf_report(
                    path, figs, summary, self._last_overall, report_title,
                    stats=stats, failures=fails, lang=self._lang,
                    include_charts=opts["charts"], include_summary=opts["summary"],
                    include_stats=opts["stats"], include_failures=opts["failures"],
                )
            elif kind == "pptx":
                out = export_pptx_report(
                    path, figs, summary, self._last_overall, report_title,
                    stats=stats, failures=fails,
                    include_charts=opts["charts"], include_summary=opts["summary"],
                    include_stats=opts["stats"], include_failures=opts["failures"],
                )
            else:
                out = export_engineering_charts(
                    path, figs, stats, self._last_overall, summary, pd.DataFrame(self._last_specs),
                    mapped_data=self._build_context["fatp_df"] if self._build_context else None,
                    failures=fails,
                    include_charts=opts["charts"], include_summary=opts["summary"],
                    include_stats=opts["stats"], include_failures=opts["failures"], include_data=opts["data"],
                )
            self._progress(100, self._t("status_exported_report", path=out))
            ans = QMessageBox.question(
                self, self._t("dlg_open_report_title"), self._t("dlg_open_report_msg", path=out),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(out).resolve())))
        except Exception as exc:
            self._error(str(exc))

    def start_over(self) -> None:
        self.topsub_raw = None
        self.fatp_raw = None
        self.mapping_data = None
        self.bm_path = None
        self.bm_data = None
        self._bm_config_col = ""
        self._bm_structure = None
        self.topsub_paired = None
        self.fatp_paired = None
        self._mapping_added_cols = set()
        self._bm_added_cols = set()
        self._topsub_limits = {}
        self._fatp_limits = {}
        self._paired_points = []
        self._selected_point_set.clear()
        self._last_stats = None
        self._last_overall = None
        self._last_summary = pd.DataFrame()
        self._last_failures = pd.DataFrame()
        self._last_specs = []
        self._fail_selection_ready = False
        self._close_figures()
        self._pixmap_cache.clear()
        self._chart_names = []
        self._build_context = None
        self.lbl_topsub.setText(self._t("ts_not_loaded"))
        self.lbl_fatp.setText(self._t("ts_not_loaded"))
        self.lbl_map.setText(self._t("ts_not_loaded"))
        self.lbl_bm.setText(self._t("bm_optional"))
        for cb in (self.ts_sn_col, self.map_tc_col, self.map_unit_col, self.fatp_sn_col, self.bm_cfg_col, self.bm_sheet_combo, self.vendor_column, self.facet_column):
            cb.clear()
        self.lbl_bm_structure.setText("")
        self.btn_export_bridged_excel.setEnabled(False)
        for flt in (self.ts_sn_filter, self.map_tc_filter, self.map_unit_filter, self.fatp_sn_filter, self.bm_cfg_filter):
            flt.clear()
        for lst in (self.vendor_values, self.facet_values, self.points_list):
            lst.clear()
        self.vendor_field_search.clear()
        self.facet_field_search.clear()
        self.point_search.clear()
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
        self.fail_table.clear()
        self.fail_table.setRowCount(0)
        self.fail_table.setColumnCount(0)
        self.chart_view.clear_chart()
        self.page_label.setText(self._t("chart_page_empty"))
        self._reset_stretch()
        self._update_point_counter()
        self._progress(0, self._t("status_reset"))
