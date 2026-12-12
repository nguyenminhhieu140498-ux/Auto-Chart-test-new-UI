"""End-to-end regression tests for Flatness Heatmap (.xls/.jrp/2D/3D) and TopSub Comparison."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication

from bm_parser import parse_build_matrix_table2
from cosmetic_charts import read_insight_raw_sheet
from flatness_heatmap import (
    FlatnessHeatmapWindow,
    load_flatness_data,
    render_flatness_heatmap,
)
from topsub_comparison_window import TopSubComparisonWindow

DATA_DIR = Path(
    r"C:\Users\ASUS\.gemini\antigravity\brain\ade6e70b-a87a-4299-8137-9006626ae968\scratch\fleet_data_template"
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_jrp_character_column_before_x_and_missing_dots(tmp_path):
    """Regression: Character Set Values({...}) before X must not swallow the X column."""
    jrp_text = '''Local Here(
\t(table1 = New Table( "BC",
\t\tAdd Rows( 3 ),
\t\tNew Column( "points",
\t\t\tCharacter,
\t\t\t"Nominal",
\t\t\tSet Values( {"Point O3: Location X", "Point O4: Location X", "Point O5: Location X"} )
\t\t),
\t\tNew Column( "X",
\t\t\tNumeric,
\t\t\t"Continuous",
\t\t\tSet Values( [-140.0, 0.0, 140.0] )
\t\t),
\t\tNew Column( "Y",
\t\t\tNumeric,
\t\t\t"Continuous",
\t\t\tSet Values( [80.0, 0.0, -80.0] )
\t\t),
\t\tNew Column( "data",
\t\t\tNumeric,
\t\t\t"Continuous",
\t\t\tSet Selected,
\t\t\tSet Values( [5.6, ., 7.2] )
\t\t)
\t)) << Run Formulas;
)'''
    p = tmp_path / "bc_char_first.jrp"
    p.write_text(jrp_text, encoding="utf-8")

    ds = load_flatness_data(p)
    assert ds.mode == "jrp"
    assert ds.case_type_hint == "Bottom Case"
    grid = next(iter(ds.grids.values()))
    assert grid.shape == (8, 12)
    assert np.isfinite(grid).sum() == 2


def test_flatness_2d_3d_spec_threshold_and_window_controls(qapp, tmp_path):
    """Verify spec_limit, probe points, cutouts, 3D figure-level badge, and window sync."""
    xs, ys, zs = [], [], []
    for xv in np.linspace(-140.0, 140.0, 6):
        for yv in np.linspace(-190.0, -10.0, 8):
            if (-100.0 < xv < 100.0 and -175.0 < yv < -100.0) or (-50.0 < xv < 50.0 and -75.0 < yv < -25.0):
                continue
            xs.append(xv)
            ys.append(yv)
            zs.append(2.0 + 0.004 * xv)
    df = pd.DataFrame({"X": xs, "Y": ys, "Z": zs})
    csv_path = tmp_path / "tc_points.csv"
    df.to_csv(csv_path, index=False)

    ds = load_flatness_data(csv_path)
    assert ds.case_type_hint == "Top Case"
    grid = next(iter(ds.grids.values()))
    pc = next(iter(ds.point_clouds.values()))

    fig_2d = render_flatness_heatmap(
        grid,
        case_type="Top Case",
        x_edges=ds.x_edges,
        y_edges=ds.y_edges,
        point_cloud=pc,
        show_contours=True,
        show_points=True,
        spec_limit=0.8,
        unit_label="Unit-TC",
    )
    assert "FAIL" in fig_2d.axes[0].get_title()
    assert "N:" in fig_2d.axes[0].get_title()

    fig_3d = render_flatness_heatmap(
        grid,
        case_type="Top Case",
        x_edges=ds.x_edges,
        y_edges=ds.y_edges,
        point_cloud=pc,
        spec_limit=2.5,
        view_3d=True,
        unit_label="Unit-TC",
    )
    # 3D Flatness badge must live at figure level so the 3D surface never occludes it
    assert any("Flatness:" in t.get_text() and "PASS" in t.get_text() for t in fig_3d.texts)

    # Window controls: plain 2D grid without point_clouds should still re-render on case change
    win = FlatnessHeatmapWindow(lang="en")
    try:
        plain_csv = tmp_path / "plain_grid.csv"
        pd.DataFrame({"Row": ["Y1", "Y2"], "X1": [0.1, 0.2], "X2": [0.3, 0.4]}).to_csv(plain_csv, index=False)
        win._dataset = load_flatness_data(plain_csv)
        win.slice_combo.addItems(list(win._dataset.grids.keys()))
        win.reset_auto_z(render=False)
        win.build_chart()
        assert "Top Case" in win._figure.axes[0].get_title()
        win.case_combo.setCurrentText("Bottom Case")
        assert "Bottom Case" in win._figure.axes[0].get_title()
        win.spec_spin.setValue(0.2)
        assert "FAIL" in win._figure.axes[0].get_title()
        out_png = tmp_path / "exported.png"
        win._figure.savefig(out_png, dpi=240, bbox_inches="tight")
        assert out_png.exists() and out_png.stat().st_size > 10_000
    finally:
        win.close()


def test_topsub_excludes_mapping_and_metadata_from_paired_points(qapp):
    """Regression: TransDateTime/InputDateTime/WO/CT/SF must never pollute paired measurement points."""
    win = TopSubComparisonWindow(language="en")
    try:
        win.topsub_raw = pd.DataFrame({
            "SerialNumber": ["TC001", "TC002", "TC003"],
            "GAP_F1_30AB": [0.25, 0.26, 0.27],
            "OFFSET_F1_31AA": [-0.05, -0.04, -0.06],
            "CT": [21.0, 22.0, 21.5],
            "SF": [1.0, 1.0, 1.0],
        })
        win.fatp_raw = pd.DataFrame({
            "SN": ["U001", "U002", "U003"],
            "30AB": [0.24, 0.25, 0.41],
            "31AA": [-0.06, -0.05, -0.35],
            "CT": [35.0, 34.0, 36.0],
            "SF": [0.0, 0.0, 0.0],
        })
        win.mapping_data = pd.DataFrame({
            "Top Case COMPSN": ["TC001", "TC002", "TC003"],
            "PAL_SN111": ["U001", "U002", "U003"],
            "TransDateTime": [20261003084844, 20261003084845, 20261003084846],
            "InputDateTime": [2.026e13, 2.026e13, 2.026e13],
            "WO": [304206020, 304206020, 304206020],
            "Top Case VEndor": ["V1", "V1", "V2"],
        })
        win._topsub_limits = {"GAP_F1_30AB": {"USL": 0.38, "LSL": 0.18}}
        win._refresh_bridge_combos()
        win._refresh_auto_fill_visibility()
        assert not win.btn_auto_fill_specs.isHidden()

        win.run_bridging()
        paired_labels = [lbl for lbl, _ts, _fc in win._paired_points]
        assert paired_labels == ["30AB", "31AA"]

        win.show()
        qapp.processEvents()
        win.usl.setText("0.38")
        win.lsl.setText("-0.30")
        win.build_charts()
        assert len(win._chart_figures) == 2
        assert win.fail_table.rowCount() == 1
        # Verify toolbar zoom badge does not overlap zoom_in button at minimum width (960px)
        assert win.zoom_badge.geometry().right() <= win.zoom_in_button.geometry().left() + 2
    finally:
        win.close()


@pytest.mark.skipif(not DATA_DIR.exists(), reason="Real fleet_data_template files not present")
def test_real_bc_tc_jrp_and_topsub_files_e2e(qapp):
    """End-to-end check against real BC/TC .xls, .jrp templates, and TopSub/FATP/Mapping/BM Excel files."""
    # 1. Real BC/TC .xls and .jrp files
    ds_bc = load_flatness_data(DATA_DIR / "BC flatness raw data.xls")
    assert ds_bc.case_type_hint == "Bottom Case"
    assert "#25" in ds_bc.grids and ds_bc.grids["#25"].shape == (8, 12)

    ds_tc = load_flatness_data(DATA_DIR / "TC flatness raw data.xls")
    assert ds_tc.case_type_hint == "Top Case"
    assert "#26-tc" in ds_tc.grids and ds_tc.grids["#26-tc"].shape == (8, 6)
    assert np.isnan(ds_tc.grids["#26-tc"]).sum() == 16

    ds_bc_jrp = load_flatness_data(DATA_DIR / "BC flatness graph template.jrp")
    assert ds_bc_jrp.case_type_hint == "Bottom Case"
    assert np.isfinite(next(iter(ds_bc_jrp.grids.values()))).sum() == 96

    ds_tc_jrp = load_flatness_data(DATA_DIR / "TC flatness graph template.jrp")
    assert ds_tc_jrp.case_type_hint == "Top Case"
    assert np.isfinite(next(iter(ds_tc_jrp.grids.values()))).sum() == 32

    # 2. Real TopSub vs PE FATP + Mapping + Build Matrix
    ts_path = next(DATA_DIR.glob("TP2TC sub-Export-*.xlsx"))
    ts_df, ts_lim = read_insight_raw_sheet(str(ts_path), pd.ExcelFile(ts_path).sheet_names[0], 2, return_limits=True)
    fatp_df, fatp_lim = read_insight_raw_sheet(str(DATA_DIR / "004_fleet data - PE test1.xlsx"), "TP2TC_System", 1, return_limits=True)
    map_df = pd.read_excel(DATA_DIR / "002_Mappinglist test.xlsx", sheet_name="DownDetail")
    bm_df, bm_cfg, _ = parse_build_matrix_table2(str(DATA_DIR / "Copy Build Matrix.xlsx"), "FATP")

    win = TopSubComparisonWindow(language="en")
    try:
        win.topsub_raw = ts_df
        win._topsub_limits = ts_lim
        win.fatp_raw = fatp_df
        win._fatp_limits = fatp_lim
        win.mapping_data = map_df
        win.bm_data = bm_df
        win._bm_config_col = bm_cfg
        win._refresh_bridge_combos()
        win.run_bridging()

        assert len(win._paired_points) == 60
        labels = [lbl for lbl, _ts, _fc in win._paired_points]
        assert "TransDateTime" not in labels
        assert "CT" not in labels

        win.multi_mode.setChecked(True)
        win.auto_fill_sheet_specs()
        assert win.spec_table.rowCount() == 2

        win.build_charts()
        assert len(win._chart_figures) == 2
        assert win.fail_table.rowCount() == 2
        assert "Yield: 99.61%" in win.status.text()
    finally:
        win.close()
