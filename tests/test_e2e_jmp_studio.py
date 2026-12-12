"""End-to-end regression tests for JMP Studio (real datasets + synthetic edge cases)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import warnings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cosmetic_charts import read_insight_raw_sheet
from flatness_heatmap import load_flatness_data
from jmp_axis_dialog import AxisSettings, JMPXAxisSettingsDialog, ReferenceLineSpec
from jmp_data_table import JMPDataTableWindow, SpecLimitsDialog
from jmp_graph_builder import JMPGraphBuilderWindow
from jmp_launcher import JMPLauncherWindow
from jmp_local_filter import JMPLocalDataFilterPanel
from jmp_models import JMPDataTableModel, _extract_spec_bounds, stack_dataframe
from jmp_stack_dialog import JMPStackDialog
from jmp_tabulate import JMPTabulateWindow

DATA_DIR = Path(
    r"C:\Users\ASUS\.gemini\antigravity\brain\ade6e70b-a87a-4299-8137-9006626ae968\scratch\fleet_data_template"
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_models_and_datatable_edge_cases(qapp):
    # NaN / Inf spec bounds sanitized to None
    lsl, tgt, usl = _extract_spec_bounds({"LSL": np.nan, "Target": float("inf"), "USL": 0.25})
    assert lsl is None
    assert tgt is None
    assert usl == pytest.approx(0.25)

    # Non-0-based DataFrame index normalized cleanly to 0..N-1
    df = pd.DataFrame(
        {
            "SN": ["S1", "S2", "S3"],
            "Group": ["A", "B", "A"],
            "Data": [0.10, np.nan, 0.30],
        },
        index=[10, 20, 30],
    )
    model = JMPDataTableModel(df=df, name="IdxNorm", specs_by_col={"Data": {"LSL": 0.0, "USL": 0.2}}, sn_column="SN")
    assert list(model.df.index) == [0, 1, 2]
    assert list(model.compute_fail_mask()) == [False, False, True]

    # stack_dataframe avoids duplicate columns when label_col/data_col collide
    df_col = pd.DataFrame({"Label": ["x", "y"], "M1": [1.0, 2.0], "M2": [3.0, 4.0]})
    m_col = JMPDataTableModel(df=df_col, name="Collide")
    stacked = stack_dataframe(m_col, ["M1", "M2"], label_col="Label", data_col="Data")
    assert list(stacked.df.columns).count("Label") == 1

    # SpecLimitsDialog emits zero DeprecationWarnings (fixed setTextAlignment)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dlg = SpecLimitsDialog(model)
        dlg.show()
        qapp.processEvents()
        dlg.close()
    depr = [w for w in caught if issubclass(w.category, DeprecationWarning) and "setTextAlignment" in str(w.message)]
    assert not depr

    # _VirtualDataFrameModel text filter does not match NaN cells for query "nan"
    dt = JMPDataTableWindow(model)
    dt._table_model.apply_filter("Data", "nan", False)
    assert dt._table_model.rowCount() == 0
    dt.close()


def test_tabulate_stats_quantiles_cpk_and_edge_cases(qapp):
    df = pd.DataFrame(
        {
            "Grp": [
                "Normal", "Normal", "Normal", "Normal",
                "WithNaN", "WithNaN", "WithNaN",
                "SingleRow",
                "Constant", "Constant", "Constant",
                "NonNumeric", "NonNumeric",
            ],
            "Val": [
                0.08, 0.10, 0.12, 0.14,
                0.10, np.nan, 0.20,
                0.15,
                0.10, 0.10, 0.10,
                "abc", "def",
            ],
        }
    )
    model = JMPDataTableModel(
        df=df,
        name="TabEdge",
        specs_by_col={"Val": {"LSL": 0.0, "Target": 0.10, "USL": 0.25}},
        column_types={"Grp": "Character", "Val": "Numeric"},
    )
    tab = JMPTabulateWindow(model)
    tab.show()
    tab.row_drop_zone.set_entries([("col", "Grp")])
    tab.col_drop_zone.set_entries(
        [
            ("col", "Val"),
            ("stat", "N"),
            ("stat", "N Missing"),
            ("stat", "Mean"),
            ("stat", "Std Dev"),
            ("stat", "Min"),
            ("stat", "Max"),
            ("stat", "Median"),
            ("stat", "Q1"),
            ("stat", "Q3"),
            ("stat", "IQR"),
            ("stat", "Cp"),
            ("stat", "Cpk"),
        ]
    )
    qapp.processEvents()

    out = tab.get_table_dataframe()
    by_grp = {str(r["Grp"]): r for _, r in out.iterrows() if str(r["Grp"]) != "All"}

    # Normal group: [0.08, 0.10, 0.12, 0.14]
    nrm = by_grp["Normal"]
    assert nrm["Val - N"] == 4
    assert nrm["Val - Mean"] == pytest.approx(0.11)
    assert nrm["Val - Q1"] == pytest.approx(0.095)
    assert nrm["Val - Q3"] == pytest.approx(0.125)
    assert nrm["Val - IQR"] == pytest.approx(0.03)
    assert np.isfinite(nrm["Val - Cp"]) and nrm["Val - Cp"] > 0
    assert np.isfinite(nrm["Val - Cpk"]) and nrm["Val - Cpk"] > 0

    # WithNaN: [0.10, nan, 0.20] -> N=2, N Missing=1, Mean=0.15
    wn = by_grp["WithNaN"]
    assert wn["Val - N"] == 2
    assert wn["Val - N Missing"] == 1
    assert wn["Val - Mean"] == pytest.approx(0.15)

    # SingleRow: N=1 -> Std Dev, Cp, Cpk are NaN
    sr = by_grp["SingleRow"]
    assert sr["Val - N"] == 1
    assert pd.isna(sr["Val - Std Dev"])
    assert pd.isna(sr["Val - Cp"])
    assert pd.isna(sr["Val - Cpk"])

    # Constant: [0.10, 0.10, 0.10] -> Std Dev == 0.0, Cp/Cpk are NaN (zero std)
    cst = by_grp["Constant"]
    assert cst["Val - N"] == 3
    assert cst["Val - Std Dev"] == pytest.approx(0.0)
    assert pd.isna(cst["Val - Cp"])
    assert pd.isna(cst["Val - Cpk"])

    # NonNumeric: N=0, N Missing=2, Mean=NaN
    nn = by_grp["NonNumeric"]
    assert nn["Val - N"] == 0
    assert nn["Val - N Missing"] == 2
    assert pd.isna(nn["Val - Mean"])

    # No row grouping columns -> no duplicate nameless "All" row
    tab.row_drop_zone.clear_entries()
    qapp.processEvents()
    out_single = tab.get_table_dataframe()
    assert len(out_single) == 1
    tab.close()


def test_local_filter_high_cardinality_search_and_type_sync(qapp):
    df = pd.DataFrame(
        {
            "SN": [f"SN_{i:03d}" for i in range(120)],
            "Code": ["010", "020", "030"] * 40,
            "Val": np.linspace(0.0, 1.0, 120),
        }
    )
    model = JMPDataTableModel(df=df, name="FilterEdge", sn_column="SN")
    panel = JMPLocalDataFilterPanel(model)
    panel.add_filter_column("SN")
    card = panel._cards[0]
    assert card._val_search is not None
    # Search for value beyond initial 60 items
    card._val_search.setText("SN_115")
    qapp.processEvents()
    btn = next(b for b in card._value_buttons if b.text() == "SN_115")
    btn.setChecked(True)
    qapp.processEvents()
    mask = panel.compute_mask(df)
    assert int(mask.sum()) == 1 and bool(mask.iloc[115])

    # Column type change rebuilds filter card cleanly
    panel.add_filter_column("Code")
    assert panel._cards[1].col_type == "Character"
    model.set_column_type("Code", "Numeric")
    qapp.processEvents()
    assert panel._cards[1].col_type == "Numeric"
    panel.close()


def test_graph_builder_all_elements_wrap_page_and_axis_settings(qapp, tmp_path):
    rng = np.random.default_rng(7)
    rows = []
    for pg in ("P1", "P2"):
        for wr in ("W1", "W2", "W3"):
            for cat in ("A", "B", "C", "D"):
                for k in range(8):
                    rows.append(
                        {
                            "PageCol": pg,
                            "WrapCol": wr,
                            "Cat": cat,
                            "XNum": float(k) + rng.normal(0, 0.1),
                            "YNum": 0.1 * k + (0.05 if wr == "W2" else 0.0) + rng.normal(0, 0.03),
                            "ColorCol": "RedGrp" if k % 2 == 0 else "BlueGrp",
                        }
                    )
    df = pd.DataFrame(rows)
    model = JMPDataTableModel(
        df=df,
        name="AllCharts",
        specs_by_col={"YNum": {"LSL": -0.1, "Target": 0.35, "USL": 0.85}},
    )
    gb = JMPGraphBuilderWindow(model)
    gb.show()

    # Wrap layout with 3 values hides 4th trailing subplot
    gb.set_zones({"X": "Cat", "Y": "YNum", "Wrap": "WrapCol", "Color": "ColorCol"})
    for elem in ("Bar", "Smoother", "Line of Fit", "Area", "Box Plot", "Histogram", "Heatmap", "Points"):
        gb.set_active_elements([elem])
        qapp.processEvents()
        visible_axes = [ax for ax in gb.figure.axes if ax.get_visible()]
        assert len(visible_axes) == 3

    # Page zone filtering
    gb.set_zones({"X": "XNum", "Y": "YNum", "Page": "PageCol", "Color": "ColorCol"})
    gb.set_active_elements(["Points", "Smoother", "Line of Fit"])
    assert gb._page_bar.isVisibleTo(gb)
    idx_p2 = gb._cmb_page_value.findData("P2")
    assert idx_p2 >= 0
    gb._cmb_page_value.setCurrentIndex(idx_p2)
    qapp.processEvents()

    # Numeric X Histogram & Y-only Histogram & Box Plot
    gb.set_zones({"X": None, "Y": "YNum"})
    gb.set_active_elements(["Histogram"])
    qapp.processEvents()
    assert any(ax.patches for ax in gb.figure.axes)

    gb.set_active_elements(["Box Plot"])
    qapp.processEvents()
    assert len(gb.figure.axes[0].lines) > 0

    # X Axis Settings value_labels + X reference line applied
    x_dlg = JMPXAxisSettingsDialog(
        AxisSettings(ref_lines=[ReferenceLineSpec(value=1.5, label="Cut")]),
        categories=["A", "B", "C"],
    )
    x_dlg.tbl_labels.item(0, 1).setText("Alpha")
    x_s = x_dlg.get_settings()
    assert x_s.value_labels.get("A") == "Alpha"

    gb.clear_zones()
    gb.set_zones({"X": "Cat", "Y": "YNum"})
    gb.set_active_elements(["Box Plot"])
    gb._x_axis_settings = x_s
    gb.render_graph()
    qapp.processEvents()
    tick_txts = [t.get_text() for t in gb.figure.axes[0].get_xticklabels()]
    assert tick_txts[0] == "Alpha"
    assert any("Cut" in t.get_text() for t in gb.figure.axes[0].texts)

    out_png = tmp_path / "all_charts.png"
    gb._save_to_path(out_png, "png")
    assert out_png.exists() and out_png.stat().st_size > 0
    gb.close()


def test_e2e_real_005_insight_file(qapp, tmp_path):
    p5 = DATA_DIR / "005_fleet data - insight test.xlsx"
    if not p5.exists():
        pytest.skip("Real fleet_data_template not present")

    df5, lim5 = read_insight_raw_sheet(str(p5), "PJQa PRB BC2TC GAP OFF-Export-I", 2, return_limits=True)
    launcher = JMPLauncherWindow()
    launcher._set_measurements(p5, df5, "PJQa PRB BC2TC GAP OFF-Export-I", limits=lim5)
    launcher.chk_dedup_on_open.setChecked(False)
    model = launcher.build_jmp_model()
    assert len(model.specs_by_col) >= 200
    assert model.sn_column == "SerialNumber"

    stack_cols = [c for c in ["20AA", "20AB", "20AC", "20AD", "20AE", "20AF", "20AG", "20AH"] if c in model.df.columns]
    dlg = JMPStackDialog(model)
    dlg.set_stack_columns(stack_cols)
    dlg.chk_eliminate_missing.setChecked(True)
    dlg._on_accept()
    stacked = dlg.result_model
    assert stacked is not None and not stacked.df.empty

    gb = JMPGraphBuilderWindow(stacked)
    gb.show()
    gb.set_zones(
        {
            "X": "Label",
            "Y": "Data",
            "Group X": "Special Build Name",
            "Overlay": "SerialNumber",
            "Color": "Test Pass/Fail Status",
        }
    )
    gb.set_active_elements(["Line", "Box Plot", "Caption Box (Per Factor)"])
    gb.render_graph()
    qapp.processEvents()
    assert len(gb.figure.axes) >= 2
    lines_before = sum(len(ax.lines) for ax in gb.figure.axes)

    # Local Data Filter sync
    gb._toolbar_buttons["Local Data Filter"].setChecked(True)
    gb._local_filter_panel.add_filter_column("Test Pass/Fail Status")
    card = gb._local_filter_panel._cards[0]
    btn_fail = next(b for b in card._value_buttons if b.text() == "FAIL")
    btn_fail.setChecked(True)
    qapp.processEvents()
    fail_lines = sum(len(ax.lines) for ax in gb.figure.axes)
    assert 0 < fail_lines < lines_before

    # Tabulate on real 005 data
    tab = JMPTabulateWindow(stacked)
    tab.show()
    tab.row_drop_zone.set_entries([("col", "Special Build Name")])
    tab.col_drop_zone.set_entries([("col", "Data"), ("stat", "N"), ("stat", "Mean"), ("stat", "Std Dev"), ("stat", "Q1"), ("stat", "Q3")])
    qapp.processEvents()
    tab_df = tab.get_table_dataframe()
    assert not tab_df.empty
    assert not tab.render_table_pixmap().isNull()

    gb.close()
    tab.close()
    launcher.close()


def test_e2e_real_004_and_003_multispec(qapp):
    p4 = DATA_DIR / "004_fleet data - PE test1.xlsx"
    p3 = DATA_DIR / "003_PJQ DH2TC offset multi specs.csv"
    if not (p4.exists() and p3.exists()):
        pytest.skip("Real 003/004 files not present")

    df4, _ = read_insight_raw_sheet(str(p4), "DH2TC ", 1, return_limits=True)
    model = JMPDataTableModel(df=df4, name="DH2TC_PE", sn_column="SN")

    spec_dlg = SpecLimitsDialog(model)
    updated = spec_dlg.import_multi_spec_csv(p3)
    assert updated > 20
    spec_dlg._on_save()
    assert "11AA" in model.specs_by_col
    assert model.specs_by_col["11AA"]["USL"] == pytest.approx(0.09)
    assert model.specs_by_col["11AD"]["USL"] == pytest.approx(0.18)

    pts_11 = [c for c in model.numeric_columns() if str(c).startswith("11") and len(str(c)) == 4][:24]
    stacked = stack_dataframe(model, pts_11, eliminate_missing=True)
    gb = JMPGraphBuilderWindow(stacked)
    gb.show()
    gb.set_zones({"X": "Label", "Y": "Data", "Group X": "Config", "Overlay": "SN"})
    gb.set_active_elements(["Line", "Box Plot"])
    gb.render_graph()
    qapp.processEvents()
    assert len(gb.figure.axes) >= 2
    gb.close()


def test_e2e_real_flatness_bc_tc_xls(qapp):
    for fn in ("BC flatness raw data.xls", "TC flatness raw data.xls"):
        p = DATA_DIR / fn
        if not p.exists():
            pytest.skip(f"{fn} not present")
        ds = load_flatness_data(p)
        rows = []
        for unit, (xs, ys, zs) in (ds.point_clouds or {}).items():
            for x, y, z in zip(xs, ys, zs):
                rows.append({"Unit": str(unit), "X": float(x), "Y": float(y), "Z": float(z)})
        df = pd.DataFrame(rows)
        model = JMPDataTableModel(df=df, name=fn, sn_column="Unit")

        gb = JMPGraphBuilderWindow(model)
        gb.show()
        gb.set_zones({"X": "X", "Y": "Y", "Wrap": "Unit"})
        gb.set_active_elements(["Heatmap"])
        gb.render_graph()
        qapp.processEvents()
        assert len([ax for ax in gb.figure.axes if ax.get_visible()]) == len(ds.point_clouds)

        tab = JMPTabulateWindow(model)
        tab.row_drop_zone.set_entries([("col", "Unit")])
        tab.col_drop_zone.set_entries([("col", "Z"), ("stat", "N"), ("stat", "Mean"), ("stat", "Std Dev"), ("stat", "Q1"), ("stat", "Q3")])
        qapp.processEvents()
        assert len(tab.get_table_dataframe()) >= len(ds.point_clouds)
        gb.close()
        tab.close()
