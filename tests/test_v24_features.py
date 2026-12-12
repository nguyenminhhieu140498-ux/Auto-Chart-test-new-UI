"""Tests for v2.4.0 features: top-strip per-factor means, multi-SN highlight, collapsible JMP bar, TopSub fail trajectory fix, and 3D scan cutouts."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


from chart_viewer import JMPChartControlsBar
from cosmetic_charts import (
    ChartStyleOptions,
    render_chart,
    render_topsub_fatp_fail_lines,
)
from flatness_heatmap import _build_3d_scan_surface, render_flatness_heatmap


def test_top_strip_per_factor_means_and_dense_stride():
    # 40 measurement points across 2 vendors -> adaptive stride should avoid overlapping 40 labels per row
    cols = [f"SPC_MH {i + 1}" for i in range(40)]
    rng = np.random.default_rng(7)
    rows = []
    for v_idx, vendor in enumerate(["EVW", "FX"]):
        for u in range(8):
            row = {"SN": f"{vendor}_{u}", "Vendor": vendor}
            for c_i, c in enumerate(cols):
                row[c] = (v_idx * 0.04) + 0.002 * c_i + rng.normal(0, 0.01)
            rows.append(row)
    df = pd.DataFrame(rows)

    fig = render_chart(
        df,
        cols,
        "Vendor Comparison Chart",
        group_column="Vendor",
        id_column="SN",
        usl=0.25,
        target=0.0,
        lsl=-0.25,
        spec_mode="Single Spec",
        style_opts=ChartStyleOptions(caption_stats=("Per Factor", "Mean", "N")),
    )
    ax = fig.axes[0]
    texts = [t.get_text() for t in ax.texts]
    assert any("Mean(EVW)" in t for t in texts)
    assert any("Mean(FX)" in t for t in texts)
    # v2.5.0+ renders ALL per-factor mean labels without dropping any
    numeric_labels = [t for t in texts if t.replace(".", "", 1).replace("-", "", 1).isdigit()]
    assert len(numeric_labels) >= 80


def test_multi_sn_highlight_and_collapsible_jmp_bar(qapp):
    bar = JMPChartControlsBar()
    bar.set_available_units(["SN_01", "SN_02", "SN_03", "SN_04"])
    assert not bar.is_collapsed()
    bar.toggle_collapsed(True)
    assert bar.is_collapsed()
    assert not bar._body_widget.isVisible()

    bar.hl_search_edit.setText("SN_01, SN_03")
    bar._apply_sn_text_highlight()
    opts = bar.to_style_options()
    assert set(opts.highlighted_units) == {"SN_01", "SN_03"}

    df = pd.DataFrame({
        "SN": ["SN_01", "SN_02", "SN_03", "SN_04"],
        "P1": [0.01, 0.02, 0.03, 0.04],
        "P2": [0.02, 0.03, 0.04, 0.05],
    })
    fig = render_chart(
        df,
        ["P1", "P2"],
        "Multi-Line Trend Chart",
        id_column="SN",
        style_opts=opts,
    )
    hl_lines = [ln for ln in fig.axes[0].lines if getattr(ln, "_unit_sn", "") in {"SN_01", "SN_03"}]
    dim_lines = [ln for ln in fig.axes[0].lines if getattr(ln, "_unit_sn", "") in {"SN_02", "SN_04"}]
    assert len(hl_lines) == 2
    assert all(ln.get_alpha() == 1.0 for ln in hl_lines)
    assert all(ln.get_alpha() < 0.2 for ln in dim_lines)


def test_topsub_fail_trajectory_sn_alias_fix():
    # Simulate fatp_sn_key ("FATP-001") differing from __unit_key ("U001")
    ts_df = pd.DataFrame({"__unit_key": ["U001", "U002"], "TS_P1": [0.12, 0.02], "TS_P2": [0.18, 0.01]})
    fatp_df = pd.DataFrame({
        "__unit_key": ["U001", "U002"],
        "FATP_SN": ["FATP-001", "FATP-002"],
        "F_P1": [0.16, 0.01],
        "F_P2": [0.22, 0.02],
    })
    paired = [("P1", "TS_P1", "F_P1"), ("P2", "TS_P2", "F_P2")]
    aliases = {"FATP-001": "U001", "FATP-002": "U002"}

    fig = render_topsub_fatp_fail_lines(
        ts_df,
        fatp_df,
        paired,
        ["FATP-001"],
        usl=0.10,
        target=0.0,
        lsl=-0.10,
        spec_mode="Single Spec",
        sn_aliases=aliases,
    )
    ax = fig.axes[0]
    unit_lines = [ln for ln in ax.lines if getattr(ln, "_unit_sn", "") == "U001"]
    assert len(unit_lines) == 2  # Both FATP and TopSub trajectories plotted!


def test_3d_scan_flatness_tc_cutouts_and_bc_render():
    # Top Case point cloud around perimeter/palmrest (leaving keyboard & trackpad hollow)
    xs, ys, zs = [], [], []
    for xv in np.linspace(-140, 140, 7):
        for yv in np.linspace(-190, -10, 8):
            if (-125 < xv < 125 and -170 < yv < -100) or (-48 < xv < 48 and -72 < yv < -28):
                continue
            xs.append(xv)
            ys.append(yv)
            zs.append(2.0 + 0.002 * xv)
    pc = (np.asarray(xs), np.asarray(ys), np.asarray(zs))
    x_edges = np.linspace(-150.0, 150.0, 7)
    y_edges = np.linspace(-200.0, 0.0, 9)
    dummy_grid = np.full((8, 6), 2.0)

    gx, gy, gz = _build_3d_scan_surface(pc, dummy_grid, x_edges, y_edges, "Top Case")
    # Keyboard center (0, -135) and Trackpad center (0, -50) MUST be NaN (hollowed out)
    kb_mask = (np.abs(gx) < 30) & (gy > -155) & (gy < -115)
    tp_mask = (np.abs(gx) < 25) & (gy > -65) & (gy < -35)
    assert np.all(np.isnan(gz[kb_mask]))
    assert np.all(np.isnan(gz[tp_mask]))
    # Palmrest/border should be finite
    assert np.isfinite(gz).sum() > 100

    fig_tc = render_flatness_heatmap(dummy_grid, case_type="Top Case", view_3d=True, x_edges=x_edges, y_edges=y_edges, point_cloud=pc)
    assert "3D Scan Flatness" in fig_tc.axes[0].get_title()

    fig_bc = render_flatness_heatmap(np.full((8, 12), 5.0), case_type="Bottom Case", view_3d=True)
    assert "3D Scan Flatness" in fig_bc.axes[0].get_title()
