"""Offscreen PySide6 UI tests: multilingual switching, Fit-to-Frame zoom, Multi-Spec & Fail overlay."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidgetItem

from auto_charting_app import AutoChartingWindow
from chart_viewer import ChartOptionsDialog, ChartPreviewView
from i18n import LANGUAGES, TRANSLATIONS
from topsub_comparison_window import TopSubComparisonWindow
from ui_shared import (
    apply_app_theme,
    build_app_stylesheet,
    excel_column_label,
    filter_vendor_breakdown_fields,
    get_current_theme,
    set_app_theme,
    set_status_message,
)
from version import APP_DISPLAY_TITLE


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _sample_frame():
    return pd.DataFrame({
        "SN": ["P1", "P2", "P3", "F1"],
        "Vendor": ["EVW", "EVW", "FX", "FX"],
        "Breakdown": ["B1", "B2", "B1", "B1"],
        "11AA": [0.01, 0.02, -0.01, 0.15],
        "11AB": [0.00, 0.01, 0.02, 0.03],
        "11AD": [0.05, 0.04, 0.02, 0.01],
    })


def test_multilingual_switching_and_window_branding(qapp):
    win = AutoChartingWindow(language="en")
    assert win.windowTitle() == APP_DISPLAY_TITLE
    assert win.build_button.text() == "Build Chart"

    # Switch to Chinese
    win.lang_combo.setCurrentIndex(1)
    assert win.build_button.text() == "生成图表"
    assert win.fit_button.text() == "适应窗口"

    # Switch to Vietnamese
    win.lang_combo.setCurrentIndex(2)
    assert win.build_button.text() == "Tạo biểu đồ"
    assert win.fit_button.text() == "Vừa khung hình"
    win.close()


def test_persistent_column_selection_and_spec_mode_toggle(qapp):
    win = AutoChartingWindow(language="en")
    win._set_measurements(Path("sample.xlsx"), _sample_frame(), "DH2TC")

    # Select 11AA while filtered to "11AA"
    win.numeric_search.setText("11AA")
    assert win.columns.count() == 1
    win._select_visible_columns()
    assert win.selected_columns() == ["11AA"]

    # Filter to "11AD" and also select it -> 11AA must remain selected!
    win.numeric_search.setText("11AD")
    win._select_visible_columns()
    assert win.selected_columns() == ["11AA", "11AD"]

    # Toggle Single <-> Multi Spec cleanly without hiding controls
    assert win.single_mode.isChecked()
    assert not win.single_spec_box.isHidden()
    assert win.multi_spec_box.isHidden()

    win.multi_mode.setChecked(True)
    assert win.single_spec_box.isHidden()
    assert not win.multi_spec_box.isHidden()

    win.single_mode.setChecked(True)
    assert not win.single_spec_box.isHidden()
    assert win.multi_spec_box.isHidden()
    win.close()


def test_build_multispec_fit_mode_zoom_and_fail_overlay(qapp):
    win = AutoChartingWindow(language="en")
    win._set_measurements(Path("sample.xlsx"), _sample_frame(), "DH2TC")
    win.vendor_column.setCurrentText("Vendor")
    win.facet_column.setCurrentText("Breakdown")
    win._select_visible_columns()

    win.multi_mode.setChecked(True)
    win.spec_table.setRowCount(2)
    rows = [
        ["11AA", "11AB", "0.09", "0", "-0.11"],
        ["11AD", "11AD", "0.18", "0", "-0.20"],
    ]
    for r, vals in enumerate(rows):
        for c, val in enumerate(vals):
            win.spec_table.setItem(r, c, QTableWidgetItem(val))

    win.build_charts()
    assert win.chart_view.has_chart
    assert win.chart_view.is_fit_mode
    assert win.fit_button.isChecked()
    assert win.fail_table.rowCount() == 1
    assert win.fail_table.item(0, 0).text() == "F1"
    # Vendor commonality reflects Multi-Spec failure accurately!
    assert int(win._last_summary["Fail N"].sum()) == 1
    assert int(win._last_summary["Pass N"].sum()) == 3

    # Zoom in leaves Fit mode; Fit button re-enables Fit mode cleanly
    win.chart_view.zoom_by(1.5, animated=False)
    assert not win.chart_view.is_fit_mode
    assert not win.fit_button.isChecked()
    win.chart_view.fit_to_frame(animated=False)
    assert win.chart_view.is_fit_mode
    assert win.fit_button.isChecked()

    # Selecting Fail SN keeps all Pass baseline units + selected Fail SN
    win.fail_table.selectRow(0)
    assert len(win._chart_data) == 4

    # Start over resets everything cleanly
    win.start_over()
    assert not win.chart_view.has_chart
    assert win.data is None
    win.close()


def test_vendor_only_mapping_filter_vs_all_bm_fields_and_search(qapp):
    all_cols = ["SN", "Config", "Top Case VEndor", "BasePlate CustPN", "Color", "Keyboard"]
    map_added = {"Top Case VEndor", "BasePlate CustPN"}
    bm_added = {"Color", "Keyboard"}

    eligible = filter_vendor_breakdown_fields(all_cols, map_added, bm_added, "")
    assert "Top Case VEndor" in eligible
    assert "BasePlate CustPN" not in eligible  # Mapping non-vendor filtered out!
    assert "Color" in eligible and "Keyboard" in eligible  # All BM fields kept!

    searched = filter_vendor_breakdown_fields(all_cols, map_added, bm_added, "key")
    assert searched == ["Keyboard"]


def test_autofill_only_selected_and_topsub_window(qapp):
    win = AutoChartingWindow(language="en")
    limits = {"11AA": {"USL": 0.09, "LSL": -0.11}, "11AB": {"USL": 0.09, "LSL": -0.11}, "11AD": {"USL": 0.18, "LSL": -0.20}}
    win._set_measurements(Path("sample.xlsx"), _sample_frame(), "DH2TC", limits=limits, skipped_limit_rows=2)
    win.multi_mode.setChecked(True)
    # Select only 11AA
    win._selected_column_set = {"11AA"}
    win._populate_columns()
    win.auto_fill_sheet_specs()
    rows = win._spec_rows()
    assert rows == [{"Start Point": "11AA", "End Point": "11AA", "USL": "0.09", "Target": "", "LSL": "-0.11"}]
    win.close()

    ts_win = TopSubComparisonWindow(language="vi")
    assert ts_win.chk_boxplot.isChecked() and ts_win.chk_fail_lines.isChecked()
    ts_win._topsub_limits = {"11AA": {"USL": 0.1}}
    ts_win.point_search.setText("11AA")
    ts_win.start_over()
    assert ts_win._topsub_limits == {}
    assert ts_win.point_search.text() == ""
    ts_win.close()


def test_excel_column_label_beyond_z_and_light_theme(qapp):
    assert excel_column_label(0) == "A"
    assert excel_column_label(25) == "Z"
    assert excel_column_label(26) == "AA"
    assert excel_column_label(27) == "AB"

    apply_app_theme(qapp)
    assert qapp.property("_auto_charting_themed") is True
    assert "#0f4c5c" in qapp.styleSheet()
    assert qapp.palette().window().color().name() == "#f4f5f7"


def test_i18n_completeness_and_dark_theme_parity(qapp):
    for key, entry in TRANSLATIONS.items():
        for code, _ in LANGUAGES:
            assert entry.get(code, "").strip(), f"Missing {code} translation for {key}"
    assert "status_saved_report" in TRANSLATIONS

    dark_qss = build_app_stylesheet("dark")
    for token in ("#primaryButton", "#accentSecondary", "#chartToolbar", "#zoomBadge", "#fileBadge", "#miniLinkButton"):
        assert token in dark_qss

    win = AutoChartingWindow(language="en")
    try:
        set_status_message(win.status, "Build ok", "ok")
        assert win.chart_view.backgroundBrush().color().name() == "#f4f5f7"
        win.toggle_theme()
        assert get_current_theme() == "dark"
        assert win.chart_view.backgroundBrush().color().name() == "#0f172a"
        assert "#052e16" in win.status.styleSheet()
    finally:
        set_app_theme("light", qapp)
        win.close()


def test_chart_viewer_actual_size_pixmap_reuse_and_options_validation(qapp):
    win = AutoChartingWindow(language="en")
    try:
        win._set_measurements(Path("sample.xlsx"), _sample_frame(), "DH2TC")
        win._select_visible_columns()
        win.usl.setText("0.10")
        win.lsl.setText("-0.10")
        win.build_charts()

        win.chart_view.zoom_actual_size(animated=False)
        assert not win.chart_view.is_fit_mode
        assert abs(win.chart_view._current_scale - 1.0) < 1e-6
        assert "100%" in win.zoom_badge.text()

        # ChartOptionsDialog validation rejects inverted Y bounds and localizes groups
        dlg = win.chart_options_dialog
        dlg.y_min_edit.setText("1.0")
        dlg.y_max_edit.setText("0.5")
        dlg._on_apply_clicked()
        assert not dlg.lbl_validation.isHidden()

        dlg.apply_language("vi")
        assert dlg.grp_axis.title() == "Trục Y"
        dlg.reset_style()
        assert dlg.lbl_validation.isHidden()

        # start_over clears _all_items on filterable combos so stale columns cannot return
        win.start_over()
        assert (win.unit_key.property("_all_items") or []) == []
        win.unit_key_filter.setText("11AA")
        assert win.unit_key.count() <= 1
    finally:
        win.close()
