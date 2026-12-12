"""Comprehensive tests for Auto Charting v2.3.0 features (items 1-16)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])

from auto_charting_app import AutoChartingWindow
import cosmetic_charts as cc
from insight_raw_reader import preview_insight_raw_rows
from topsub_comparison_window import TopSubComparisonWindow
from ui_shared import (
    GuidedTourDialog,
    HelpBadge,
    InsightHeaderDialog,
    get_current_theme,
    set_app_theme,
    set_status_message,
)


def _sample_df():
    return pd.DataFrame({
        "SerialNumber": ["SN001", "SN002", "SN003", "SN004"],
        "Topcase Vendor": ["EVW", "EVW", "FX", "FX"],
        "Housing Vendor": ["H1", "H2", "H1", "H2"],
        "Pt1": [0.01, 0.25, -0.02, 0.03],
        "Pt2": [0.02, 0.30, -0.01, -0.28],
        "Pt3": [0.00, 0.04, 0.01, 0.02],
    })


def test_same_field_and_single_axis_breakdown_charts():
    df = _sample_df()
    # Item 2: Same field in both vendor and facet -> 1D layout, no empty cross panels
    fig_same = cc.render_facet_chart(
        df, ["Pt1", "Pt2", "Pt3"],
        vendor_column="Topcase Vendor",
        facet_column="Topcase Vendor",
        id_column="SerialNumber",
        usl=0.15, lsl=-0.15,
    )
    visible_axes = [ax for ax in fig_same.axes if ax.get_visible()]
    assert len(visible_axes) == 2

    # Item 3: Row-only (facet_column only) and Neither
    fig_row_only = cc.render_facet_chart(
        df, ["Pt1", "Pt2"],
        vendor_column="",
        facet_column="Housing Vendor",
        id_column="SerialNumber",
    )
    assert len([ax for ax in fig_row_only.axes if ax.get_visible()]) == 2

    fig_box_only = cc.render_boxplot_facets(
        df, ["Pt1", "Pt2"],
        vendor_column="",
        facet_column="Topcase Vendor",
    )
    assert len([ax for ax in fig_box_only.axes if ax.get_visible()]) == 2


def test_jmp_style_caption_highlight_and_vendor_comparison():
    df = _sample_df()
    opts = cc.ChartStyleOptions(
        y_min=-0.5, y_max=0.5, y_major_step=0.1, y_minor_ticks=2,
        caption_stats=("Mean", "N", "Fail %"),
        highlighted_unit="SN002",
        theme="dark",
    )
    fig = cc.render_facet_chart(
        df, ["Pt1", "Pt2", "Pt3"],
        vendor_column="Topcase Vendor", facet_column="",
        id_column="SerialNumber", usl=0.15, lsl=-0.15, style_opts=opts,
    )
    ax = fig.axes[0]
    assert ax.get_ylim() == (-0.5, 0.5)
    # Check unit SN tag and highlight alpha/linewidth
    hl_lines = [ln for ln in ax.lines if getattr(ln, "_unit_sn", None) == "SN002"]
    other_lines = [ln for ln in ax.lines if getattr(ln, "_unit_sn", None) not in (None, "SN002")]
    assert hl_lines and hl_lines[0].get_linewidth() >= 2.5
    assert other_lines and other_lines[0].get_alpha() <= 0.15

    # Item 10: Vendor Comparison Chart paired boxplots + mean curve + mean annotations
    fig_vc = cc.render_chart(
        df, ["Pt1", "Pt2", "Pt3"], "Vendor Comparison Chart",
        group_column="Topcase Vendor", id_column="SerialNumber",
        usl=0.15, lsl=-0.15,
    )
    ax_vc = fig_vc.axes[0]
    assert len(ax_vc.texts) >= 6  # mean labels per point per vendor


def test_real_commonality_titles_and_compact_fail_summary():
    df = _sample_df()
    summary = cc.vendor_commonality_summary(df, ["Pt1", "Pt2"], "Topcase Vendor", "Housing Vendor", usl=0.15, lsl=-0.15)
    assert list(summary.columns[:2]) == ["Topcase Vendor", "Housing Vendor"]

    specs = cc.spec_limits_for_columns(["Pt1", "Pt2"], "Single Spec", 0.15, 0.0, -0.15)
    detailed_fails = cc.fail_sn_list(df, ["Pt1", "Pt2"], "SerialNumber", specs)
    assert list(detailed_fails.columns) == ["Fail SN", "Fail position", "Fail value"]
    assert len(detailed_fails) == 3  # SN002 fails Pt1 & Pt2; SN004 fails Pt2

    compact = cc.fail_sn_summary_table(detailed_fails)
    assert list(compact.columns) == ["Fail SN", "Failed Points"]
    assert len(compact) == 2
    row_sn002 = compact[compact["Fail SN"] == "SN002"].iloc[0]
    assert "Pt1" in row_sn002["Failed Points"] and "Pt2" in row_sn002["Failed Points"]


def test_topsub_fuzzy_match_and_faceted_boxplot():
    ts = pd.DataFrame({
        "TopCaseSN": ["TC-001", "TC-002"],
        "Pt1": [0.01, 0.02],
        "Pt2": [0.03, 0.04],
    })
    fatp = pd.DataFrame({
        "UnitSN": ["UN001", "UN002"],
        "Pt1": [0.02, 0.03],
        "Pt2": [0.04, 0.05],
    })
    mapping = pd.DataFrame({
        "TopCaseSN": ["TC-001", "TC-002X"],  # TC-002X requires fuzzy match to TC-002
        "UnitSN": ["UN001", "UN002"],
        "Topcase Vendor": ["EVW", "FX"],
    })
    res = cc.bridge_topsub_and_fatp(
        ts, fatp, mapping,
        topsub_sn_col="TopCaseSN", map_tc_col="TopCaseSN",
        map_unit_col="UnitSN", fatp_sn_col="UnitSN",
        fuzzy=True, fuzzy_threshold=80,
    )
    assert res["summary"]["paired_units"] == 2
    assert res["summary"]["fuzzy_matches"] >= 1
    assert "Topcase Vendor" in res["fatp_paired"].columns

    fig = cc.render_topsub_fatp_boxplot(
        res["topsub_paired"], res["fatp_paired"],
        [("Pt1", "Pt1", "Pt1"), ("Pt2", "Pt2", "Pt2")],
        vendor_column="Topcase Vendor",
    )
    assert len([ax for ax in fig.axes if ax.get_visible()]) == 2


def test_expanded_insight_raw_preview(tmp_path):
    # Header on row 25, col 15 -> must be found with default max_rows=50, max_cols=30
    rows = [[""] * 20 for _ in range(28)]
    rows[24][2] = "SerialNumber"
    rows[24][14] = "Pt_14"
    rows[25][2] = "SN_100"
    rows[25][14] = 0.05
    p = tmp_path / "deep_insight.xlsx"
    pd.DataFrame(rows).to_excel(p, index=False, header=False)
    prev, suggested = preview_insight_raw_rows(p, 0)
    assert len(prev) >= 26
    assert len(prev[0]) >= 15
    assert suggested == 25


def test_ui_v23_features_main_and_topsub(qapp):
    win = AutoChartingWindow(language="vi")
    df = _sample_df()
    limits = {"Pt1": {"USL": 0.15, "Target": 0.0, "LSL": -0.15}}
    win._set_measurements(pd.io.common.Path("sample.xlsx") if hasattr(pd.io.common, "Path") else __import__("pathlib").Path("sample.xlsx"), df, "Sheet1", limits=limits)

    # Item 15: Wheel event ignored on QComboBox
    wheel_ev = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(0, 120), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )
    qapp.sendEvent(win.vendor_column, wheel_ev)
    assert not wheel_ev.isAccepted()

    # Item 1: Changing facet_column does not wipe vendor_values check states
    win.vendor_column.setCurrentText("Topcase Vendor")
    win.vendor_values.item(0).setCheckState(Qt.CheckState.Unchecked)
    win.facet_column.setCurrentText("Housing Vendor")
    assert win.vendor_values.item(0).checkState() == Qt.CheckState.Unchecked

    # Item 14: Single Spec auto-fill
    win.single_mode.setChecked(True)
    assert not win.btn_auto_fill_specs.isHidden()
    win._selected_column_set = {"Pt1", "Pt2"}
    win._populate_columns()
    win.auto_fill_sheet_specs()
    assert win.usl.text() == "0.15"
    assert win.lsl.text() == "-0.15"

    # Item 5 & 9: Build charts -> 2-column compact fail table, real commonality headers
    win.build_charts()
    assert win.fail_table.columnCount() == 2
    assert win._last_failures.shape[1] == 3
    assert win.summary_table.horizontalHeaderItem(0).text() == "Topcase Vendor"

    # Item 7: Theme toggle
    win.toggle_theme()
    assert get_current_theme() == "dark"
    set_app_theme("light", qapp)

    # Item 11 & 13: HelpBadge, GuidedTourDialog, color-coded status
    hb = HelpBadge("Test", "Desc")
    assert "Test" in hb.toolTip()
    tour = GuidedTourDialog([("S1", "D1"), ("S2", "D2")])
    assert tour.lbl_step.text().startswith("Step 1")
    set_status_message(win.status, "OK", "ok")
    assert "#15803d" in win.status.styleSheet() or "#4ade80" in win.status.styleSheet()

    # Item 12: Expanded InsightHeaderDialog
    dlg = InsightHeaderDialog([["A", "B"], ["SN", "V1"]], 2)
    assert dlg.width() >= 900

    # TopSubComparisonWindow parity (v2.5.0+ uses chart_options_dialog instead of inline jmp_controls)
    ts_win = TopSubComparisonWindow(language="en")
    assert hasattr(ts_win, "fuzzy_enabled")
    assert hasattr(ts_win, "chart_options_dialog")
    assert not hasattr(ts_win, "jmp_controls")
    ts_win.close()
    win.close()
