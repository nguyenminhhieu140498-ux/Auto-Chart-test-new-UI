"""Tests for v2.5.0 features: UnitHighlightCard beside Fail SN, ChartOptionsDialog popup (no JMP),
complete per-factor mean labels with custom decimals, Start Over in top header, no USL/LSL/Target in legends,
Fail SN + Highlight SN coexistence, and hover highlight + arrow cursor on chart lines."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
from matplotlib.figure import Figure

@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


from auto_charting_app import AutoChartingWindow
from chart_viewer import ChartOptionsDialog, ChartPreviewView, UnitHighlightCard
import cosmetic_charts as cc
from topsub_comparison_window import TopSubComparisonWindow


def test_layout_highlight_card_chart_options_and_start_over_header(qapp):
    for win_cls in (AutoChartingWindow, TopSubComparisonWindow):
        win = win_cls()
        try:
            # 1. Highlight Unit SN card sits beside Fail SN table inside tables_splitter
            assert isinstance(win.highlight_card, UnitHighlightCard)
            fail_parent = win.fail_table.parentWidget()
            splitter = win.highlight_card.parentWidget()
            assert fail_parent is not None and fail_parent.parentWidget() is splitter
            assert splitter.indexOf(win.highlight_card) == splitter.indexOf(fail_parent) + 1

            # 2. Dedicated Chart Options button + popup dialog, no "JMP" in UI text, no inline JMP bar
            assert not hasattr(win, "jmp_controls")
            assert isinstance(win.chart_options_dialog, ChartOptionsDialog)
            assert "JMP" not in win.btn_chart_options.text().upper()
            assert "JMP" not in win.chart_options_dialog.windowTitle().upper()

            # 4. Start Over button is in the top header bar next to btn_theme
            assert win.btn_reset.parentWidget() is win.btn_theme.parentWidget()
        finally:
            win.close()


def test_per_factor_means_all_points_and_custom_decimals(qapp):
    cols = [f"PT_{i + 1}" for i in range(40)]
    rows = []
    for u in range(5):
        row = {"SN": f"U{u}", "Vendor": "V1"}
        for i, c in enumerate(cols):
            row[c] = 0.0444 + 0.001 * i
        rows.append(row)
    df = pd.DataFrame(rows)

    for dec, expected in ((2, "0.04"), (3, "0.044")):
        fig = cc.render_chart(
            df, cols, "Multi-Line Trend Chart",
            id_column="SN", usl=0.2, lsl=-0.2,
            style_opts=cc.ChartStyleOptions(caption_stats=("Per Factor",), mean_decimals=dec),
        )
        ax = fig.axes[0]
        num_texts = [t.get_text() for t in ax.texts if t.get_text().replace(".", "", 1).replace("-", "", 1).isdigit()]
        assert len(num_texts) == 40
        assert num_texts[0] == expected

    dlg = ChartOptionsDialog()
    dlg.mean_decimals_spin.setValue(3)
    assert dlg.to_style_options().mean_decimals == 3


def test_legends_exclude_usl_lsl_target():
    df = pd.DataFrame({
        "SN": ["S1", "S2", "S3"],
        "Vendor": ["A", "A", "B"],
        "P1": [0.01, 0.25, -0.02],
        "P2": [0.02, 0.30, -0.01],
    })
    specs = cc.spec_limits_for_columns(["P1", "P2"], "Single Spec", 0.15, 0.0, -0.15)
    for ctype in ("Multi-Line Trend Chart", "Box Plot by Vendor", "Vendor Comparison Chart", "Histogram"):
        fig = cc.render_chart(
            df, ["P1", "P2"], ctype,
            group_column="Vendor", id_column="SN",
            usl=0.15, target=0.0, lsl=-0.15, spec_mode="Single Spec",
        )
        leg_labels = []
        for leg in fig.legends:
            leg_labels.extend(t.get_text() for t in leg.get_texts())
        for ax in fig.axes:
            leg = ax.get_legend()
            if leg is not None:
                leg_labels.extend(t.get_text() for t in leg.get_texts())
        for bad in ("USL", "LSL", "Target"):
            assert all(bad not in lbl for lbl in leg_labels), f"Found {bad} in {ctype} legend: {leg_labels}"

    # Also check faceted chart
    fig_f = cc.render_facet_chart(
        df, ["P1", "P2"], vendor_column="Vendor", facet_column="",
        id_column="SN", usl=0.15, target=0.0, lsl=-0.15,
    )
    leg_labels_f = [t.get_text() for leg in fig_f.legends for t in leg.get_texts()]
    for bad in ("USL", "LSL", "Target"):
        assert all(bad not in lbl for lbl in leg_labels_f)


def test_fail_sn_and_highlight_sn_coexistence():
    df = pd.DataFrame({
        "SN": ["PASS_1", "FAIL_1", "FAIL_2", "PASS_2"],
        "Vendor": ["A", "A", "A", "A"],
        "P1": [0.01, 0.25, 0.30, 0.02],
        "P2": [0.02, 0.28, 0.35, 0.01],
    })
    specs = cc.spec_limits_for_columns(["P1", "P2"], "Single Spec", 0.15, 0.0, -0.15)
    composed = cc.compose_pass_fail_data(
        df, "SN", ["P1", "P2"], specs,
        selected_fail_sns=["FAIL_1"],
        highlighted_sns=["FAIL_2", "PASS_2"],
    )
    assert set(composed["SN"]) == {"PASS_1", "FAIL_1", "FAIL_2", "PASS_2"}

    opts = cc.ChartStyleOptions(
        highlighted_units=("PASS_2",),
        selected_fail_sns=("FAIL_1",),
    )
    fig = cc.render_facet_chart(
        composed, ["P1", "P2"], vendor_column="Vendor", facet_column="",
        id_column="SN", usl=0.15, lsl=-0.15, style_opts=opts,
    )
    ax = fig.axes[0]
    hl_line = [ln for ln in ax.lines if getattr(ln, "_unit_sn", "") == "PASS_2"][0]
    fail_line = [ln for ln in ax.lines if getattr(ln, "_unit_sn", "") == "FAIL_1"][0]
    assert hl_line.get_alpha() == 1.0
    assert fail_line.get_alpha() >= 0.9

    # TopSub parity
    ts_df = pd.DataFrame({"__unit_key": ["U1", "U2"], "TS1": [0.20, 0.01], "TS2": [0.22, 0.02]})
    fatp_df = pd.DataFrame({"__unit_key": ["U1", "U2"], "F1": [0.25, 0.02], "F2": [0.26, 0.01]})
    fig_ts = cc.render_topsub_fatp_fail_lines(
        ts_df, fatp_df, [("P1", "TS1", "F1"), ("P2", "TS2", "F2")], ["U1"],
        usl=0.10, lsl=-0.10,
        style_opts=cc.ChartStyleOptions(highlighted_units=("U2",), selected_fail_sns=("U1",)),
    )
    vis_axes = [a for a in fig_ts.axes if a.get_visible()]
    assert len(vis_axes) == 2
    assert all(ln.get_alpha() == 1.0 for a in vis_axes for ln in a.lines if getattr(ln, "_unit_sn", ""))


def test_chart_hover_highlight_and_arrow_cursor(qapp):
    view = ChartPreviewView()
    view.resize(600, 400)
    fig = Figure(figsize=(6, 4), dpi=100)
    ax = fig.add_subplot(111)
    ln = ax.plot([0, 1, 2], [0.0, 0.5, 1.0], color="#3b82f6")[0]
    ln._unit_sn = "SN_HOVER"
    ax.set_xlim(0, 2)
    ax.set_ylim(0, 1)

    view.set_figure(fig, dpi=100, animate=False)
    assert len(view._unit_polylines) == 1
    _sn, pts, _bbox, _path = view._unit_polylines[0]
    mid_scene = QPointF(float(pts[1, 0]), float(pts[1, 1]))
    mid_view = view.mapFromScene(mid_scene)

    ev_hit = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(mid_view),
        QPointF(mid_view),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(ev_hit)
    assert view._hovered_sn == "SN_HOVER"
    assert len(view._hover_items) == 2
    assert view.viewport().cursor().shape() == Qt.CursorShape.ArrowCursor
    assert view._hover_pill.text() == "SN: SN_HOVER"

    ev_miss = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(QPoint(5, 5)),
        QPointF(QPoint(5, 5)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(ev_miss)
    assert view._hovered_sn == ""
    assert len(view._hover_items) == 0
    assert view.viewport().cursor().shape() == Qt.CursorShape.OpenHandCursor
