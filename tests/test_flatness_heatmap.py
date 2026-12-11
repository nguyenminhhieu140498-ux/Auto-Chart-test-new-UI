"""Tests for Flatness Heatmap mode (Top Case / Bottom Case 2D/3D)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])

from flatness_heatmap import (
    FlatnessHeatmapWindow,
    load_flatness_data,
    render_flatness_heatmap,
    save_flatness_template,
)


def test_flatness_template_roundtrip_and_render(tmp_path):
    tpl = save_flatness_template(tmp_path / "flatness_tpl.xlsx")
    assert tpl.exists()

    ds_top = load_flatness_data(tpl, sheet_name="Top Case Grid")
    assert ds_top.mode == "grid"
    grid = next(iter(ds_top.grids.values()))
    assert grid.shape == (12, 16)

    fig = render_flatness_heatmap(grid, case_type="Top Case", z_min=-0.2, z_max=0.2, show_contours=True)
    assert len(fig.axes) >= 1
    assert "Top Case Flatness Heatmap" in fig.axes[0].get_title()

    ds_xyz = load_flatness_data(tpl, sheet_name="XYZ Format")
    assert ds_xyz.mode == "xyz"
    fig_3d = render_flatness_heatmap(
        next(iter(ds_xyz.grids.values())),
        case_type="Bottom Case",
        view_3d=True,
        theme="dark",
    )
    assert fig_3d.get_facecolor()[:3] != (1.0, 1.0, 1.0)


def test_flatness_multi_unit_and_window(qapp, tmp_path):
    df = pd.DataFrame({
        "SN": ["U1", "U2", "U3"],
        "P1": [0.01, 0.02, -0.01],
        "P2": [0.03, 0.01, 0.00],
        "P3": [-0.02, 0.04, 0.02],
        "P4": [0.05, -0.01, 0.01],
    })
    csv_path = tmp_path / "flat_units.csv"
    df.to_csv(csv_path, index=False)

    ds = load_flatness_data(csv_path)
    assert ds.mode == "multi_unit"
    assert "Mean (All Units)" in ds.grids
    assert "U1" in ds.grids

    win = FlatnessHeatmapWindow()
    win._dataset = ds
    win.slice_combo.addItems(list(ds.grids.keys()))
    win.reset_auto_z(render=False)
    win.build_chart()
    assert win._figure is not None
    assert win.chart_view.has_chart
    win.close()


def test_cmm_begin_end_utf16_xls_top_and_bottom(qapp, tmp_path):
    # Top Case UTF-16 LE BOM .xls with concatenated :END\t:BEGIN on one line and empty interior cutouts
    tc_lines = [
        ":BEGIN\t\t\t\t\t",
        "Prompt 2: Input\t#26-tc\t\t\t\t",
        "Point A1: Location X\t-130.0\tPoint A1: Location Y\t-15.0\tPoint A1: Location Z\t2.40",
        "Point A2: Location X\t130.0\tPoint A2: Location Y\t-185.0\tPoint A2: Location Z\t1.30",
        ":END\t\t\t\t\t:BEGIN",
        "Prompt 2: Input\t#43\t\t\t\t",
        "Point A1: Location X\t-130.0\tPoint A1: Location Y\t-15.0\tPoint A1: Location Z\t2.55",
        "Point A2: Location X\t130.0\tPoint A2: Location Y\t-185.0\tPoint A2: Location Z\t1.45",
        ":END\t\t\t\t\t",
    ]
    tc_path = tmp_path / "TC_raw.xls"
    tc_path.write_bytes(("\r\n".join(tc_lines)).encode("utf-16"))

    ds_tc = load_flatness_data(tc_path)
    assert ds_tc.mode == "cmm_flatness"
    assert ds_tc.case_type_hint == "Top Case"
    assert "#26-tc" in ds_tc.grids
    assert "#43" in ds_tc.grids
    assert "Mean (All Units)" in ds_tc.grids
    grid_tc = ds_tc.grids["#26-tc"]
    assert grid_tc.shape == (8, 6)
    # Empty interior cutout bins must remain NaN (no interpolation across holes)
    assert np.isnan(grid_tc).sum() == 46

    fig_tc = render_flatness_heatmap(
        grid_tc,
        case_type=ds_tc.case_type_hint,
        x_edges=ds_tc.x_edges,
        y_edges=ds_tc.y_edges,
        unit_label="#26-tc",
    )
    assert "#26-tc" in fig_tc.axes[0].get_title()

    # Bottom Case UTF-16 .xls (12x8 bins)
    bc_lines = [
        ":BEGIN\t\t\t\t\t",
        "Prompt 2: Input\t#292\t\t\t\t",
        "Point O3: Location X\t139.14\tPoint O3: Location Y\t63.97\tPoint O3: Location Z\t4.47",
        "Point O4: Location X\t-139.14\tPoint O4: Location Y\t-85.0\tPoint O4: Location Z\t6.12",
        ":END\t\t\t\t\t",
    ]
    bc_path = tmp_path / "BC_raw.xls"
    bc_path.write_bytes(("\r\n".join(bc_lines)).encode("utf-16"))

    ds_bc = load_flatness_data(bc_path)
    assert ds_bc.case_type_hint == "Bottom Case"
    assert ds_bc.grids["#292"].shape == (8, 12)


def test_jrp_file_parsing(tmp_path):
    jrp_text = '''New Table( "TC",
\tAdd Rows( 2 ),
\tNew Column( "X", Numeric, "Continuous", Set Values( [-125, 125] ) ),
\tNew Column( "Y", Numeric, "Continuous", Set Values( [-12.5, -187.5] ) ),
\tNew Column( "raw data", Numeric, "Continuous", Set Values( [2.6, 1.3] ) )
);'''
    jrp_path = tmp_path / "tc_sample.jrp"
    jrp_path.write_text(jrp_text, encoding="utf-8")

    ds = load_flatness_data(jrp_path)
    assert ds.mode == "jrp"
    assert ds.case_type_hint == "Top Case"
    grid = next(iter(ds.grids.values()))
    assert grid.shape == (8, 6)
    assert np.isfinite(grid).sum() == 2
