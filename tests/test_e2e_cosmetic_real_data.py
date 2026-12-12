"""End-to-end and unit regression tests for Cosmetic Charts, BM Parser, Insight Reader, and Deduplication."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

import bm_parser as bp
import cosmetic_charts as cc
import insight_raw_reader as irr
from deduplication_fix import deduplicate_units

REAL_DATA_DIR = Path(
    r"C:\Users\ASUS\.gemini\antigravity\brain\ade6e70b-a87a-4299-8137-9006626ae968\scratch\fleet_data_template"
)
HAS_REAL_DATA = REAL_DATA_DIR.exists()


def _assert_no_text_overlaps(fig) -> None:
    if fig.canvas is None or not hasattr(fig.canvas, "get_renderer"):
        FigureCanvasAgg(fig)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        t_box = ax.title.get_window_extent(renderer) if ax.get_title() else None
        leg = ax.get_legend()
        leg_box = leg.get_window_extent(renderer) if leg is not None else None
        pills = []
        for txt in ax.texts:
            if not txt.get_visible() or not txt.get_text().strip():
                continue
            bp_patch = txt.get_bbox_patch()
            tb = bp_patch.get_window_extent(renderer) if bp_patch is not None else txt.get_window_extent(renderer)
            if t_box is not None:
                assert not tb.overlaps(t_box), f"Text {txt.get_text()!r} overlaps axis title {ax.get_title()!r}"
            if leg_box is not None:
                assert not tb.overlaps(leg_box), f"Text {txt.get_text()!r} overlaps axis legend"
            if bp_patch is not None and "N:" not in txt.get_text():
                pills.append((txt.get_text(), tb))
        for i in range(len(pills)):
            for j in range(i + 1, len(pills)):
                assert not pills[i][1].overlaps(pills[j][1]), (
                    f"Spec badges overlap: {pills[i][0]!r} vs {pills[j][0]!r}"
                )


# ---------------------------------------------------------------------------
# Unit / Synthetic Regression Tests (always run in CI)
# ---------------------------------------------------------------------------


def test_read_measurement_sheet_detects_insight_banner_and_metadata(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "InsightRaw"
    ws.append(["BC2TC-MEAS", "NPI_4.7", None, None, None, None, None, None, "Parametric"])
    ws.append(["Site", "Product", "SerialNumber", "Line", "Vendor", "M1", "M2", "M3", "M4"])
    ws.append(["Display Name ----->", None, None, None, None, "P1", "P2", "P3", "P4"])
    ws.append(["PDCA Priority ----->", None, None, None, None, 0, 0, 0, 0])
    ws.append(["Upper Limit ----->", None, None, None, None, 0.3, 0.3, 0.0, 0.2])
    ws.append(["Lower Limit ----->", None, None, None, None, 0.0, 0.0, 0.0, 0.2])
    ws.append(["Measurement Unit ----->", None, None, None, None, "mm", "mm", "mm", "mm"])
    ws.append(["QCMT", "J701", "SN001", "B11", "FX", 0.12, 0.15, 0.02, 0.18])
    ws.append(["QCMT", "J701", "SN002", "B11", "EVW", 0.35, 0.10, -0.01, 0.19])
    path = tmp_path / "insight_banner.xlsx"
    wb.save(path)

    df, lims, skipped = cc.read_measurement_sheet(path, "InsightRaw", return_limits=True)
    assert skipped == 5
    assert len(df) == 2
    assert df["SerialNumber"].tolist() == ["SN001", "SN002"]
    assert lims["M1"] == {"USL": 0.3, "LSL": 0.0}
    # Degenerate USL==LSL columns (M3, M4) are skipped in auto-fill spec rows
    spec_rows = cc.build_spec_rows_from_sheet_limits(["M1", "M2", "M3", "M4"], lims)
    assert spec_rows == [{"Start Point": "M1", "End Point": "M2", "USL": "0.3", "Target": "", "LSL": "0"}]


def test_insight_reader_extracts_pe_limits_beyond_col_c(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TP2TC_System"
    ws.append(["Config", "G1", "G2", "G3", "G4", "SN", "Date", "Limit", "30AB", "30AC"])
    ws.append([None, None, None, None, None, None, None, "USL(mm)", 0.38, 0.38])
    ws.append([None, None, None, None, None, None, None, "LSL(mm)", 0.18, 0.18])
    ws.append(["CFG1", "Pass", "Pass", "Pass", "Pass", "U001", 20260907, None, 0.25, 0.24])
    path = tmp_path / "pe_limits.xlsx"
    wb.save(path)

    df, lims = irr.read_insight_raw_sheet(path, "TP2TC_System", header_row=1, return_limits=True)
    assert len(df) == 1
    assert df["SN"].tolist() == ["U001"]
    assert lims == {"30AB": {"USL": 0.38, "LSL": 0.18}, "30AC": {"USL": 0.38, "LSL": 0.18}}


def test_nan_inf_zero_std_and_empty_group_handling():
    data = pd.DataFrame({
        "SN": ["U1", "U2", "U3", "U4"],
        "Vendor": ["FX", "FX", "EVW", "EVW"],
        "M1": [0.1, 0.1, np.nan, np.inf],
        "M2": [np.nan, np.nan, np.nan, np.nan],
    })
    specs = cc.validate_spec_ranges(
        [{"Start Point": "M1", "End Point": "M2", "USL": 0.3, "Target": 0.1, "LSL": 0.0}],
        ["M1", "M2"],
    )
    stats, overall = cc.analyze_measurements(data, ["M1", "M2"], specs=specs)
    m1_row = stats.loc[stats["Measurement Point"] == "M1"].iloc[0]
    assert m1_row["Count"] == 2
    assert np.isnan(m1_row["Cp"])  # zero-std -> Cp/Cpk must be NaN, not inf/crash
    assert m1_row["Yield %"] == pytest.approx(100.0)
    m2_row = stats.loc[stats["Measurement Point"] == "M2"].iloc[0]
    assert m2_row["Count"] == 0

    opts = cc.ChartStyleOptions(caption_stats=("N", "Mean", "Std Dev", "Fail %", "Per Factor"))
    for ct in cc.CHART_TYPES:
        fig = cc.render_chart(data, ["M1", "M2"], ct, group_column="Vendor", id_column="SN", spec_ranges=specs, spec_mode="Multi Spec", style_opts=opts)
        _assert_no_text_overlaps(fig)
    fig_f = cc.render_facet_chart(data, ["M1", "M2"], vendor_column="Vendor", vendor_values=["FX", "MISSING"], spec_ranges=specs, spec_mode="Multi Spec", style_opts=opts)
    _assert_no_text_overlaps(fig_f)
    fig_b = cc.render_boxplot_facets(data, ["M1", "M2"], vendor_column="Vendor", vendor_values=["FX", "MISSING"], spec_ranges=specs, spec_mode="Multi Spec", style_opts=opts)
    _assert_no_text_overlaps(fig_b)


def test_deduplicate_units_nullable_boolean_mask():
    data = pd.DataFrame({"SN": ["A", "A", "B"], "M": [1.0, 2.0, 3.0]})
    mask = pd.Series([True, pd.NA, False], dtype="boolean")
    res = deduplicate_units(data, "SN", "Keep last + NG", mask)
    assert res.set_index("SN")["M"].to_dict() == {"A": 1.0, "B": 3.0}


def test_bm_structure_includes_app_keys(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "FATP"
    ws.append(["Configs", "CFG-1", "CFG-2"])
    ws.append(["Color", "Silver", "Black"])
    ws.append(["Component", "Vendor", "CFG-1", "CFG-2"])
    ws.append(["Top Case", "FX", 1, 0])
    ws.append(["Top Case", "EVW", 0, 1])
    path = tmp_path / "bm.xlsx"
    wb.save(path)

    st = bp.detect_bm_structure(str(path), "FATP")
    assert st["table1_attributes"] == ["Color"]
    assert st["table2_components"] == ["Top Case"]
    assert st["configs"] == ["CFG-1", "CFG-2"]
    df2, cfg_col, _ = bp.parse_build_matrix_table2(str(path), "FATP")
    assert df2.set_index(cfg_col)["Top Case"].to_dict() == {"CFG-1": "FX", "CFG-2": "EVW"}


# ---------------------------------------------------------------------------
# Real Dataset End-to-End Regression Tests
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_REAL_DATA, reason="fleet_data_template scratch directory not present")
def test_e2e_real_pe_dh2tc_mapping_multispec_and_bm():
    pe_path = REAL_DATA_DIR / "004_fleet data - PE test1.xlsx"
    map_df = pd.read_excel(REAL_DATA_DIR / "002_Mappinglist test.xlsx", sheet_name="DownDetail")
    spec_rows = pd.read_csv(REAL_DATA_DIR / "003_PJQ DH2TC offset multi specs.csv").to_dict("records")
    bm_t1, bm_cfg, _ = bp.parse_build_matrix_table1(str(REAL_DATA_DIR / "Copy Build Matrix.xlsx"), "FATP")

    dh_df, dh_lims, skipped = cc.read_measurement_sheet(pe_path, "DH2TC ", return_limits=True)
    assert len(dh_df) == 753
    assert skipped == 2
    assert "Time" not in cc.numeric_columns(dh_df)

    dh_11 = [c for c in cc.numeric_columns(dh_df) if str(c).startswith("11")]
    assert len(dh_11) == 78
    specs = cc.validate_spec_ranges(spec_rows, dh_11)
    assert len(specs) == 6

    stats, overall = cc.analyze_measurements(dh_df, dh_11, specs=specs)
    assert overall["Count"] == 753 * 78
    assert overall["Fail"] == 0
    assert overall["Yield %"] == pytest.approx(100.0)
    assert len(stats) == 78

    mapped, map_info = cc.auto_map_units(dh_df, map_df, unit_key="SN")
    assert map_info["mapping_key"] == "PAL_SN111"
    assert map_info["matched_rows"] >= 750

    mapped_bm, bm_info = cc.map_build_matrix(mapped, bm_t1, bm_config_col=bm_cfg)
    assert bm_info["matched_rows"] >= 750

    opts = cc.ChartStyleOptions(caption_stats=("N", "Mean", "Std Dev", "Fail %"))
    fig_facet = cc.render_facet_chart(
        mapped_bm, dh_11, vendor_column="Top Case VEndor", facet_column="Color",
        id_column="SN", spec_ranges=specs, spec_mode="Multi Spec", style_opts=opts,
    )
    _assert_no_text_overlaps(fig_facet)

    fig_vc = cc.render_chart(
        mapped_bm, dh_11, "Vendor Comparison Chart", group_column="Top Case VEndor",
        id_column="SN", spec_ranges=specs, spec_mode="Multi Spec", style_opts=opts,
    )
    _assert_no_text_overlaps(fig_vc)


@pytest.mark.skipif(not HAS_REAL_DATA, reason="fleet_data_template scratch directory not present")
def test_e2e_real_pe_io2tc_tp2tc_bc2tc():
    pe_path = REAL_DATA_DIR / "004_fleet data - PE test1.xlsx"

    # IO2TC: 32 measurement points, 16 spec segments, 3 fail rows at 3,1E
    io_df, io_lims, skipped = cc.read_measurement_sheet(pe_path, "IO2TC ", return_limits=True)
    assert len(io_df) == 586 and skipped == 2 and len(io_lims) == 32
    io_cols = [c for c in cc.numeric_columns(io_df) if c in io_lims]
    io_specs = cc.validate_spec_ranges(cc.build_spec_rows_from_sheet_limits(io_cols, io_lims), io_cols)
    _, io_overall = cc.analyze_measurements(io_df, io_cols, specs=io_specs)
    assert io_overall["Fail"] == 3
    fig_io = cc.render_chart(io_df, io_cols, "Multi-Line Trend Chart", id_column="SN", spec_ranges=io_specs, spec_mode="Multi Spec")
    _assert_no_text_overlaps(fig_io)

    # TP2TC_System via insight_raw_reader(header_row=1)
    tp_df, tp_lims = irr.read_insight_raw_sheet(pe_path, "TP2TC_System", header_row=1, return_limits=True)
    assert len(tp_df) == 577 and len(tp_lims) == 65

    # BC2TC: skips degenerate 25A/25B/26A/26B placeholder limits cleanly
    bc_df, bc_lims, _ = cc.read_measurement_sheet(pe_path, "BC2TC", return_limits=True)
    bc_cols = [c for c in cc.numeric_columns(bc_df) if c in bc_lims]
    bc_specs = cc.validate_spec_ranges(cc.build_spec_rows_from_sheet_limits(bc_cols, bc_lims), bc_cols)
    assert len(bc_specs) == 18


@pytest.mark.skipif(not HAS_REAL_DATA, reason="fleet_data_template scratch directory not present")
def test_e2e_real_insight_raw_dedup_and_build_matrix():
    ins_path = REAL_DATA_DIR / "005_fleet data - insight test.xlsx"
    sheet = "PJQa PRB BC2TC GAP OFF-Export-I"

    rows, suggested = irr.preview_insight_raw_rows(ins_path, sheet)
    assert suggested == 2 and len(rows) == 50

    ins_df, ins_lims = irr.read_insight_raw_sheet(ins_path, sheet, suggested, return_limits=True)
    assert len(ins_df) == 571 and len(ins_lims) == 289

    # Verify read_measurement_sheet also auto-detects the Insight banner & strips metadata rows
    ins_df2, ins_lims2, skipped2 = cc.read_measurement_sheet(ins_path, sheet, return_limits=True)
    assert len(ins_df2) == 571 and skipped2 == 5 and len(ins_lims2) == 289

    ins_meas = [c for c in cc.numeric_columns(ins_df) if c in ins_lims]
    ins_specs = cc.validate_spec_ranges(cc.build_spec_rows_from_sheet_limits(ins_meas, ins_lims), ins_meas)
    fmask = cc.compute_row_fail_mask(ins_df[ins_meas].apply(pd.to_numeric, errors="coerce"), ins_meas, specs=ins_specs)
    deduped = deduplicate_units(ins_df, "SerialNumber", "Keep last + NG", fmask)
    assert len(deduped) == 553

    # Copy Build Matrix across all populated 2-part sheets
    bm_path = str(REAL_DATA_DIR / "Copy Build Matrix.xlsx")
    for bm_sheet in ("AJ", "CR", "FATP", "SMT"):
        st = bp.detect_bm_structure(bm_path, bm_sheet)
        assert st["has_table1"] and st["has_table2"]
        assert len(st["table1_attributes"]) == st["table1_rows_count"]
        assert st["table2_components"] == st["components"]
        assert st["configs"] == st["config_names"]
        t1, c1, _ = bp.parse_build_matrix_table1(bm_path, bm_sheet)
        t2, c2, _ = bp.parse_build_matrix_table2(bm_path, bm_sheet)
        assert len(t1) == len(t2) == st["config_count"]
