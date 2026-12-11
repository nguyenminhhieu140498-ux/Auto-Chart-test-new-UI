from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jmp_data_table import JMPDataTableWindow
from jmp_graph_builder import JMPGraphBuilderWindow
from jmp_launcher import JMPLauncherWindow
from jmp_models import JMPDataTableModel, stack_dataframe
from jmp_stack_dialog import JMPStackDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "SN": ["SN001", "SN002", "SN003", "SN004", "SN005", "SN006"],
            "Vendor": ["VendorA", "VendorA", "VendorA", "VendorB", "VendorB", "VendorB"],
            "Config": ["CFG1", "CFG1", "CFG2", "CFG1", "CFG2", "CFG2"],
            "Gap_Top": [0.10, 0.14, 0.25, 0.11, np.nan, 0.13],
            "Gap_Bot": [0.05, 0.08, 0.09, 0.22, 0.06, 0.07],
        }
    )


def _sample_specs() -> dict[str, dict[str, float | None]]:
    return {
        "Gap_Top": {"LSL": 0.02, "Target": 0.10, "USL": 0.20},
        "Gap_Bot": {"LSL": 0.01, "Target": 0.06, "USL": 0.15},
    }


def test_jmp_model_and_stack_dataframe(qapp):
    df = _sample_df()
    specs = _sample_specs()
    model = JMPDataTableModel(
        df=df,
        name="Cosmetic Wide",
        source_info="sample.xlsx",
        specs_by_col=specs,
        sn_column="SN",
    )

    assert "Gap_Top" in model.numeric_columns()
    assert "Gap_Bot" in model.numeric_columns()
    assert "SN" in model.character_columns()
    assert "Vendor" in model.character_columns()

    fail_mask = model.compute_fail_mask()
    # SN003 fails Gap_Top (0.25 > 0.20); SN004 fails Gap_Bot (0.22 > 0.15)
    assert list(fail_mask) == [False, False, True, True, False, False]

    summary = model.fail_summary_df()
    assert not summary.empty
    assert set(summary["Column"]) == {"Gap_Top", "Gap_Bot"}

    # Stack Keep All + Eliminate missing rows
    stacked_keep = stack_dataframe(
        model,
        ["Gap_Top", "Gap_Bot"],
        data_col="Data",
        label_col="Label",
        output_name="Stacked Keep",
        keep_non_stacked="all",
        eliminate_missing=True,
    )
    assert stacked_keep.column_types["Label"] == "Character"
    assert stacked_keep.column_types["Data"] == "Numeric"
    assert set(["SN", "Vendor", "Config", "Label", "Data"]).issubset(stacked_keep.df.columns)
    # 6 rows * 2 cols - 1 NaN = 11 rows
    assert len(stacked_keep.df) == 11
    assert stacked_keep.df["Data"].isna().sum() == 0
    assert stacked_keep.specs_by_col["Gap_Top"]["USL"] == pytest.approx(0.20)
    assert stacked_keep.specs_by_col["Gap_Bot"]["USL"] == pytest.approx(0.15)

    # Stack Drop All + Keep missing rows
    stacked_drop = stack_dataframe(
        model,
        ["Gap_Top", "Gap_Bot"],
        data_col="Data",
        label_col="Label",
        output_name="Stacked Drop",
        keep_non_stacked="none",
        eliminate_missing=False,
    )
    assert list(stacked_drop.df.columns) == ["Label", "Data"]
    assert len(stacked_drop.df) == 12


def test_data_table_window_and_stack_dialog_sync(qapp):
    model = JMPDataTableModel(
        df=_sample_df(),
        name="Cosmetic Wide",
        specs_by_col=_sample_specs(),
        sn_column="SN",
    )
    win = JMPDataTableWindow(model)
    win.show()
    qapp.processEvents()

    # Model -> Table selection sync
    model.set_selected_rows({1, 3})
    qapp.processEvents()
    selected_from_table = {idx.row() for idx in win.table_view.selectionModel().selectedRows()}
    assert selected_from_table == {1, 3}

    # Table -> Model selection sync
    sel_model = win.table_view.selectionModel()
    sel_model.clearSelection()
    idx = win._table_model.index(4, 0)
    sel_model.select(
        idx,
        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
    )
    qapp.processEvents()
    assert model.selected_rows == {4}

    # Stack Dialog headless instantiation & execution
    dlg = JMPStackDialog(model, parent=win)
    dlg.set_stack_columns(["Gap_Top", "Gap_Bot"])
    dlg.chk_eliminate_missing.setChecked(True)
    dlg._on_accept()
    assert dlg.result_model is not None
    assert dlg.result_model.column_types["Label"] == "Character"
    assert dlg.result_model.column_types["Data"] == "Numeric"
    assert len(dlg.result_model.df) == 11

    win.close()


def test_graph_builder_zones_elements_specs_and_export(qapp, tmp_path, monkeypatch):
    def _fail_on_msgbox(parent, title, text, *args, **kwargs):
        raise RuntimeError(f"Unexpected QMessageBox ({title}): {text}")

    monkeypatch.setattr(QMessageBox, "warning", _fail_on_msgbox)
    monkeypatch.setattr(QMessageBox, "critical", _fail_on_msgbox)
    monkeypatch.setattr(QMessageBox, "information", _fail_on_msgbox)
    wide_model = JMPDataTableModel(
        df=_sample_df(),
        name="Wide",
        specs_by_col=_sample_specs(),
        sn_column="SN",
    )
    stacked = stack_dataframe(
        wide_model,
        ["Gap_Top", "Gap_Bot"],
        eliminate_missing=True,
    )
    gb = JMPGraphBuilderWindow(stacked)
    gb.show()

    gb.set_zones({"X": "Label", "Y": "Data", "Group X": "Config", "Overlay": "SN", "Color": "Vendor"})
    gb.set_active_elements(["Line", "Box Plot", "Caption Box (Per Factor)"])
    gb.render_graph()
    qapp.processEvents()

    zones = gb.get_zones()
    assert zones["X"] == "Label"
    assert zones["Y"] == "Data"
    assert zones["Group X"] == "Config"
    assert zones["Overlay"] == "SN"
    assert zones["Color"] == "Vendor"
    assert set(gb.get_active_elements()) == {"Line", "Box Plot", "Caption Box (Per Factor)"}
    assert len(gb.figure.axes) >= 1

    # Drag-out-to-delete removes zone variable cleanly
    gb._on_zone_removed("Group X")
    assert gb.get_zones()["Group X"] is None

    # Y Axis Settings dialog: Scale min/max/increment + Reference Line & Shaded Spec Range
    from jmp_axis_dialog import JMPAxisSettingsDialog
    dlg = JMPAxisSettingsDialog(gb._y_axis_settings, default_min=0.0, default_max=0.3, parent=gb)
    dlg.ed_min.setText("-0.05")
    dlg.ed_max.setText("0.30")
    dlg.ed_inc.setText("0.05")
    dlg.chk_allow_ranges.setChecked(True)
    dlg.ed_ref_val.setText("0.02")
    dlg.ed_ref_max.setText("0.20")
    dlg.ed_ref_lbl.setText("Spec Band")
    dlg._add_ref_line()
    new_settings = dlg.get_settings()
    assert new_settings.minimum == pytest.approx(-0.05)
    assert new_settings.maximum == pytest.approx(0.30)
    assert new_settings.increment == pytest.approx(0.05)
    assert any(r.is_range and r.label == "Spec Band" for r in new_settings.ref_lines)
    gb._y_axis_settings = new_settings
    gb.render_graph()

    # Export PNG
    png_out = tmp_path / "chart.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(png_out), "PNG"))
    gb._export_chart("png")
    assert png_out.exists() and png_out.stat().st_size > 0

    # Export PDF
    pdf_out = tmp_path / "chart.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(pdf_out), "PDF"))
    gb._export_chart("pdf")
    assert pdf_out.exists() and pdf_out.stat().st_size > 0

    gb.close()


def test_launcher_end_to_end_mapping_to_data_table(qapp):
    launcher = JMPLauncherWindow()
    launcher.show()

    meas_df = pd.DataFrame(
        {
            "SN": ["U001", "U002", "U003"],
            "Gap_A": [0.10, 0.25, 0.12],
            "Gap_B": [0.05, 0.06, 0.08],
        }
    )
    map_df = pd.DataFrame(
        {
            "SN": ["U001", "U002", "U003"],
            "Vendor": ["V1", "V2", "V1"],
            "Config": ["C1", "C1", "C2"],
        }
    )
    launcher._set_measurements(
        Path("unit_test.xlsx"),
        meas_df,
        "Sheet1",
        limits={"Gap_A": {"LSL": 0.0, "Target": 0.1, "USL": 0.2}},
    )
    launcher.mapping_data = map_df
    launcher._refresh_mapping_key_combo()
    launcher._refresh_controls()

    launcher.run_mapping()
    assert launcher.data is not None
    assert "Vendor" in launcher.data.columns

    model = launcher.build_jmp_model()
    assert model.sn_column == "SN"
    assert model.specs_by_col["Gap_A"]["USL"] == pytest.approx(0.2)
    assert len(model.df) == 3

    launcher.open_data_table()
    qapp.processEvents()
    assert any(isinstance(w, JMPDataTableWindow) for w in launcher._child_windows)
    for w in launcher._child_windows:
        w.close()
    launcher.close()
