"""Comprehensive tests for cosmetic_charts core logic, Multi-Spec, and exports."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

import cosmetic_charts as cc


def test_extract_pe_limit_rows_removes_usl_lsl_metadata_only():
    frame = pd.DataFrame({
        "SN": [None, None, "U001", "U002", None],
        "Limit": ["USL(mm)", "LSL(mm)", None, None, None],
        "11AA": [0.09, -0.11, 0.01, 0.02, 0.03],
        "11AB": [0.09, -0.11, 0.00, -0.02, 0.01],
    })
    cleaned, limits, skipped = cc.extract_pe_limit_rows(frame)
    assert skipped == 2
    assert len(cleaned) == 3  # Keeps U001, U002, AND non-limit blank-SN row!
    assert limits["11AA"] == {"USL": 0.09, "LSL": -0.11}
    rows = cc.build_spec_rows_from_sheet_limits(["11AA", "11AB"], limits)
    assert rows == [{"Start Point": "11AA", "End Point": "11AB", "USL": "0.09", "Target": "", "LSL": "-0.11"}]


def test_detect_best_mapping_key_prefers_matching_pal_sn_column():
    units = pd.DataFrame({"SN": ["C17LV21N99", "C1YJHGDXCM", "C24LTF3WGH"], "M1": [0.1, 0.2, 0.0]})
    mapping = pd.DataFrame({
        "PAL_SN": ["SC17LV21N99", "SC1YJHGDXCM", "SC24LTF3WGH"],
        "PAL_SN111": ["C17LV21N99", "C1YJHGDXCM", "C24LTF3WGH"],
        "Vendor": ["EVW", "FX", "EVW"],
    })
    assert cc.detect_best_mapping_key(units, "SN", mapping) == "PAL_SN111"
    merged, info = cc.auto_map_units(units, mapping, unit_key="SN")
    assert info["mapping_key"] == "PAL_SN111"
    assert info["matched_rows"] == 3
    assert merged["Vendor"].tolist() == ["EVW", "FX", "EVW"]


def test_fail_sn_list_handles_usl_only_lsl_only_both_and_none():
    data = pd.DataFrame({"SN": ["A", "B", "C"], "M1": [0.5, 0.0, -0.5]})
    # Neither USL nor LSL -> zero failures (previously marked all rows as fail!)
    assert cc.fail_sn_list(data, ["M1"], "SN", [{"start_index": 0, "end_index": 0, "USL": None, "LSL": None}]).empty
    # LSL-only -> only C fails (previously marked A, B, C as fail!)
    lsl_only = cc.fail_sn_list(data, ["M1"], "SN", [{"start_index": 0, "end_index": 0, "USL": None, "LSL": -0.2}])
    assert lsl_only["Fail SN"].tolist() == ["C"]
    # USL-only -> only A fails
    usl_only = cc.fail_sn_list(data, ["M1"], "SN", [{"start_index": 0, "end_index": 0, "USL": 0.2, "LSL": None}])
    assert usl_only["Fail SN"].tolist() == ["A"]
    # Both -> A and C fail
    both = cc.fail_sn_list(data, ["M1"], "SN", [{"start_index": 0, "end_index": 0, "USL": 0.2, "LSL": -0.2}])
    assert set(both["Fail SN"]) == {"A", "C"}


def test_multispec_commonality_and_stats_match_fail_sn_list():
    cols = ["11AA", "11AB", "11AD", "11AE"]
    specs = cc.validate_spec_ranges([
        {"Start Point": "11AD", "End Point": "11AE", "USL": "0.18", "Target": "-0.01", "LSL": "-0.20"},
        {"Start Point": "11AA", "End Point": "11AB", "USL": "0.09", "Target": "-0.01", "LSL": "-0.11"},
    ], cols)
    assert [s["Start Point"] for s in specs] == ["11AA", "11AD"]

    data = pd.DataFrame({
        "SN": ["P1", "P2", "F1", "F2"],
        "Vendor": ["EVW", "EVW", "FX", "FX"],
        "Breakdown": ["B1", "B1", "B1", "B1"],
        "11AA": [0.01, 0.02, 0.12, 0.00],  # F1 fails 11AA (>0.09)
        "11AB": [0.00, 0.01, 0.00, 0.00],
        "11AD": [0.10, 0.12, 0.05, -0.25],  # F2 fails 11AD (<-0.20); P1/P2 pass (<0.18)
        "11AE": [0.00, 0.00, 0.00, 0.00],
    })
    fails = cc.fail_sn_list(data, cols, "SN", specs)
    assert set(fails["Fail SN"]) == {"F1", "F2"}

    summary = cc.vendor_commonality_summary(data, cols, "Vendor", "Breakdown", specs=specs)
    fx_row = summary[summary["Vendor"] == "FX"].iloc[0]
    evw_row = summary[summary["Vendor"] == "EVW"].iloc[0]
    assert fx_row["Fail N"] == 2 and fx_row["Pass N"] == 0
    assert evw_row["Fail N"] == 0 and evw_row["Pass N"] == 2

    stats, overall = cc.analyze_measurements(data, cols, specs=specs)
    assert overall["Fail"] == 2
    assert stats.loc[stats["Measurement Point"] == "11AA", "USL"].iloc[0] == pytest.approx(0.09)
    assert stats.loc[stats["Measurement Point"] == "11AD", "USL"].iloc[0] == pytest.approx(0.18)


def test_pass_baseline_and_selected_fail_sn_overlay():
    pass_vals = [0.05] * 159
    fail_vals = [1.25]
    data = pd.DataFrame({
        "SN": [f"P{i+1}" for i in range(159)] + ["F1"],
        "M1": pass_vals + fail_vals,
        "M2": pass_vals + fail_vals,
    })
    specs = [{"start_index": 0, "end_index": 1, "USL": 1.0, "LSL": -1.0, "Target": 0.0}]
    # Default: all units (159 Pass + 1 Fail)
    default_view = cc.compose_pass_fail_data(data, "SN", ["M1", "M2"], specs, None)
    assert len(default_view) == 160
    # Selecting F1 keeps all 159 Pass + F1
    sel_view = cc.compose_pass_fail_data(data, "SN", ["M1", "M2"], specs, ["F1"])
    assert len(sel_view) == 160
    # With 2 fails, selecting only F1 keeps all 159 Pass + F1 (hiding F2)
    data2 = pd.concat([data, pd.DataFrame({"SN": ["F2"], "M1": [1.5], "M2": [1.5]})], ignore_index=True)
    sel_one = cc.compose_pass_fail_data(data2, "SN", ["M1", "M2"], specs, ["F1"])
    assert len(sel_one) == 160
    assert "F2" not in sel_one["SN"].tolist()


def test_multispec_draw_merges_equal_target_and_keeps_numeric_only_label():
    cols = ["11AA", "11AB", "11AC", "11AD", "11AE"]
    specs = cc.validate_spec_ranges([
        {"Start Point": "11AA", "End Point": "11AC", "USL": 0.09, "Target": -0.01, "LSL": -0.11},
        {"Start Point": "11AD", "End Point": "11AE", "USL": 0.18, "Target": -0.01, "LSL": -0.20},
    ], cols)
    fig = Figure(figsize=(10, 5))
    ax = fig.add_subplot(111)
    ax.plot(range(len(cols)), [0.0] * len(cols))
    cc._draw_specs(ax, cols, specs)
    texts = [t.get_text() for t in ax.texts]
    # Uniform Target -0.01 merged into ONE numeric-only pill (no "Target/Nominal:" text)
    assert texts.count("-0.01") == 1
    assert not any("Target/Nominal" in t for t in texts)
    assert any("0.09" in t for t in texts)
    assert any("0.18" in t for t in texts)
    assert any("-0.2" in t for t in texts)


def test_all_chart_types_and_exports(tmp_path):
    data = pd.DataFrame({
        "SN": [f"U{i}" for i in range(12)],
        "Vendor": ["EVW", "FX"] * 6,
        "Breakdown": ["B1", "B1", "B2", "B2"] * 3,
        "M1": np.linspace(-0.1, 0.25, 12),
        "M2": np.linspace(-0.05, 0.15, 12),
    })
    cols = ["M1", "M2"]
    specs = cc.spec_limits_for_columns(cols, "Single Spec", usl=0.18, target=0.0, lsl=-0.18)

    figures = {}
    for lang in ("en", "zh", "vi"):
        fig = cc.render_facet_chart(data, cols, vendor_column="Vendor", facet_column="Breakdown", spec_ranges=specs, lang=lang)
        assert len(fig.axes) == 4
    for chart_type in cc.CHART_TYPES:
        fig = cc.render_chart(data, cols, chart_type, group_column="Vendor", id_column="SN", spec_ranges=specs)
        assert fig.axes
        figures[chart_type] = fig
    box_fig = cc.render_boxplot_facets(data, cols, vendor_column="Vendor", facet_column="Breakdown", spec_ranges=specs)
    assert len(box_fig.axes) == 4

    stats, overall = cc.analyze_measurements(data, cols, specs=specs)
    summary = cc.vendor_commonality_summary(data, cols, "Vendor", "Breakdown", specs=specs)
    fails = cc.fail_sn_list(data, cols, "SN", specs)

    xlsx = cc.export_engineering_charts(tmp_path / "report.xlsx", figures, stats, overall, summary, pd.DataFrame(specs), mapped_data=data, failures=fails)
    pdf = cc.export_pdf_report(tmp_path / "report.pdf", {"Multi-Line": figures["Multi-Line Trend Chart"]}, summary, overall, stats=stats, failures=fails)
    pptx = cc.export_pptx_report(tmp_path / "report.pptx", {"Multi-Line": figures["Multi-Line Trend Chart"]}, summary, overall, stats=stats, failures=fails)
    assert xlsx.exists() and xlsx.stat().st_size > 1000
    assert pdf.exists() and pdf.stat().st_size > 1000
    assert pptx.exists() and pptx.stat().st_size > 1000


def test_build_matrix_transpose_and_bridge(monkeypatch):
    raw_bm = pd.DataFrame([
        ["Project: PJQA", None, None, None],
        [None, "Configs", "CFG-A", "CFG-B"],
        [None, "Color", "S", "B"],
        [None, "Keyboard", "ISO", "ANSI"],
        [None, "Trackpad", "LYT", "BYD"],
    ], dtype=object)
    monkeypatch.setattr(pd, "read_excel", lambda *args, **kwargs: raw_bm.copy())
    bm = cc.read_build_matrix_sheet("bm.xlsx", "FATP")
    assert list(bm.columns) == ["Configs", "Color", "Keyboard", "Trackpad"]
    assert bm["Configs"].tolist() == ["CFG-A", "CFG-B"]

    data = pd.DataFrame({"SN": ["U1", "U2"], "Configs": ["CFG-A", "CFG-B"], "M1": [0.1, 0.2]})
    merged, info = cc.map_build_matrix(data, bm, data_config_col="Configs")
    assert info["matched_rows"] == 2
    assert merged["Color"].tolist() == ["S", "B"]
    assert merged["Trackpad"].tolist() == ["LYT", "BYD"]


def test_topsub_to_fatp_bridging_pairing_and_charts():
    topsub = pd.DataFrame({
        "SerialNumber": ["DWNHVK0000R", "DWNHVK0000F"],
        "OFFSET_F1_31AA": [-0.02, -0.05],
        "31AA_TC_Raw": [9.9, 9.9],
        "OFFSET_F1_31AB": [-0.03, -0.08],
    })
    mapping = pd.DataFrame({
        "PAL_SN111": ["U001", "U002"],
        "Top Case COMPSN": ["DWNHVK0000R+4", "DWNHVK0000F+4"],
        "Top Case VEndor": ["EVW", "FX"],
        "Configs": ["CFG-A", "CFG-B"],
    })
    fatp = pd.DataFrame({
        "SN": ["U001", "U002"],
        "31AA": [-0.04, -0.35],
        "31AB": [-0.05, -0.25],
    })
    tc_col = cc.detect_topcase_sn_column(mapping, topsub, "SerialNumber")
    assert tc_col == "Top Case COMPSN"

    paired_cols = cc.pair_measurement_columns(["OFFSET_F1_31AA", "31AA_TC_Raw", "OFFSET_F1_31AB"], ["31AA", "31AB"])
    assert paired_cols == [("31AA", "OFFSET_F1_31AA", "31AA"), ("31AB", "OFFSET_F1_31AB", "31AB")]

    res = cc.bridge_topsub_and_fatp(
        topsub, fatp, mapping,
        topsub_sn_col="SerialNumber", map_tc_col=tc_col, map_unit_col="PAL_SN111", fatp_sn_col="SN",
    )
    assert res["summary"]["paired_units"] == 2

    box_fig = cc.render_topsub_fatp_boxplot(
        res["topsub_paired"], res["fatp_paired"], paired_cols,
        usl=0.08, target=-0.09, lsl=-0.32, stretch_x=1.4, stretch_y=1.2,
    )
    assert box_fig.axes and box_fig.get_size_inches()[0] > 14.0

    line_fig = cc.render_topsub_fatp_fail_lines(
        res["topsub_paired"], res["fatp_paired"], paired_cols, ["U002"],
        usl=0.08, target=-0.09, lsl=-0.32,
    )
    assert line_fig.axes and len(line_fig.axes[0].lines) >= 2


def test_strict_autofill_only_selected_columns():
    limits = {
        "11AA": {"USL": 0.09, "LSL": -0.11},
        "11AB": {"USL": 0.09, "LSL": -0.11},
        "11AC": {"USL": 0.09, "LSL": -0.11},
        "11AD": {"USL": 0.18, "LSL": -0.20},
    }
    rows = cc.build_spec_rows_from_sheet_limits(["11AA", "11AB"], limits)
    assert rows == [{"Start Point": "11AA", "End Point": "11AB", "USL": "0.09", "Target": "", "LSL": "-0.11"}]
