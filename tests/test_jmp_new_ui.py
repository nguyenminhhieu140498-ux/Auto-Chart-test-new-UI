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


def test_jmp_icons_all_toolbar_and_element_icons(qapp):
    from jmp_icons import make_column_icon, make_element_icon, make_toolbar_icon

    toolbar_names = [
        "Arrow",
        "Help",
        "Selection",
        "Scroller",
        "Grabber",
        "Brush",
        "Lasso",
        "Magnifier",
        "Crosshair",
        "Ruler",
        "Show Data Table",
        "Local Data Filter",
    ]
    assert len(toolbar_names) == 12
    for name in toolbar_names:
        ico = make_toolbar_icon(name, size=20)
        assert not ico.isNull(), f"Toolbar icon {name} is null"
        pm = ico.pixmap(20, 20)
        assert not pm.isNull() and pm.width() == 20 and pm.height() == 20

    element_names = [
        "Points",
        "Smoother",
        "Line of Fit",
        "Ellipse",
        "Contour",
        "Line",
        "Bar",
        "Area",
        "Box Plot",
        "Histogram",
        "Heatmap",
        "Pie",
        "Treemap",
        "Mosaic",
        "Caption Box (Per Factor)",
        "Formula",
    ]
    assert len(element_names) == 16
    for name in element_names:
        ico = make_element_icon(name, size=24)
        assert not ico.isNull(), f"Element icon {name} is null"
        pm = ico.pixmap(24, 24)
        assert not pm.isNull() and pm.width() == 24 and pm.height() == 24

    for ctype in ("Numeric", "Character"):
        ico = make_column_icon(ctype, size=13)
        assert not ico.isNull()


def test_local_data_filter_panel_and_or_inverse_clear(qapp):
    from jmp_local_filter import JMPLocalDataFilterPanel

    df = _sample_df()
    model = JMPDataTableModel(df=df, name="Filter Test", specs_by_col=_sample_specs(), sn_column="SN")
    panel = JMPLocalDataFilterPanel(model)
    panel.show()
    qapp.processEvents()

    # Initially no filter cards -> all True
    assert list(panel.compute_mask(df)) == [True] * len(df)

    # Add Vendor filter and toggle VendorA
    panel.add_filter_column("Vendor", join_op="AND")
    assert len(panel._cards) == 1
    vendor_card = panel._cards[0]
    btn_va = next(b for b in vendor_card._value_buttons if b.text() == "VendorA")
    btn_va.setChecked(True)
    qapp.processEvents()
    # Rows 0, 1, 2 are VendorA
    assert list(panel.compute_mask(df)) == [True, True, True, False, False, False]

    # Add Config filter with AND and toggle CFG1 -> VendorA AND CFG1 (rows 0, 1)
    panel.add_filter_column("Config", join_op="AND")
    assert len(panel._cards) == 2
    cfg_card = panel._cards[1]
    btn_cfg1 = next(b for b in cfg_card._value_buttons if b.text() == "CFG1")
    btn_cfg1.setChecked(True)
    qapp.processEvents()
    assert list(panel.compute_mask(df)) == [True, True, False, False, False, False]

    # Switch second card to OR -> VendorA OR CFG1 (rows 0, 1, 2, 3)
    cfg_card._toggle_join()
    assert cfg_card.join_op == "OR"
    qapp.processEvents()
    assert list(panel.compute_mask(df)) == [True, True, True, True, False, False]

    # Inverse flips mask -> rows 4, 5
    panel._inverse_chk.setChecked(True)
    qapp.processEvents()
    assert list(panel.compute_mask(df)) == [False, False, False, False, True, True]

    # Clear removes cards, resets Inverse, and restores all True
    panel.clear_filters()
    qapp.processEvents()
    assert len(panel._cards) == 0
    assert not panel._inverse_chk.isChecked()
    assert list(panel.compute_mask(df)) == [True] * len(df)

    panel.close()


def test_graph_builder_v26_undo_facets_combo_filter_and_axis_drag(qapp):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QLabel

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
    orig_len = len(stacked.df)

    gb = JMPGraphBuilderWindow(stacked)
    gb.show()
    qapp.processEvents()

    # Initially no zones assigned -> Recall / Dialog visible, Undo / Start Over hidden
    assert gb.btn_recall.isVisibleTo(gb)
    assert gb.btn_dialog.isVisibleTo(gb)
    assert not gb.btn_undo.isVisibleTo(gb)
    assert not gb.btn_start_over.isVisibleTo(gb)

    # Assign X and Y -> switches to Undo / Start Over
    gb.set_zones({"X": "Label", "Y": "Data"})
    qapp.processEvents()
    assert not gb.btn_recall.isVisibleTo(gb)
    assert not gb.btn_dialog.isVisibleTo(gb)
    assert gb.btn_undo.isVisibleTo(gb)
    assert gb.btn_start_over.isVisibleTo(gb)

    # Assign Group X and Group Y -> faceted rendering (2 Configs x 2 Vendors = 4 axes)
    gb.set_zones({"X": "Label", "Y": "Data", "Group X": "Config", "Group Y": "Vendor"})
    gb.set_active_elements(["Line", "Box Plot"])
    gb.render_graph()
    qapp.processEvents()
    assert len(gb.figure.axes) == 4

    # Stacked property cards for Line + Box Plot
    card_headers = [lbl.text() for lbl in gb.findChildren(QLabel) if lbl.text().startswith("▾ ")]
    assert any("Line" in t for t in card_headers)
    assert any("Box Plot" in t for t in card_headers)

    # Undo restores previous state (before set_active_elements -> back to Points only or previous zones)
    prev_elems = list(gb.get_active_elements())
    gb.undo()
    qapp.processEvents()
    assert gb.get_active_elements() != prev_elems or gb.get_zones()["Group X"] is None

    # Start Over clears all zones and switches back to Recall / Dialog
    gb.start_over()
    qapp.processEvents()
    assert all(v is None for v in gb.get_zones().values())
    assert gb.btn_recall.isVisibleTo(gb)
    assert gb.btn_dialog.isVisibleTo(gb)
    assert not gb.btn_undo.isVisibleTo(gb)

    # Re-assign and test Local Data Filter toggle without mutating model.df
    gb.set_zones({"X": "Label", "Y": "Data", "Overlay": "SN"})
    gb.set_active_elements(["Line"])
    gb.render_graph()
    qapp.processEvents()
    lines_before = sum(len(ax.lines) for ax in gb.figure.axes)

    filter_btn = gb._toolbar_buttons["Local Data Filter"]
    filter_btn.setChecked(True)
    qapp.processEvents()
    assert gb._local_filter_panel is not None
    assert gb._local_filter_panel.isVisibleTo(gb)

    gb._local_filter_panel.add_filter_column("Vendor")
    v_card = gb._local_filter_panel._cards[0]
    btn_va = next(b for b in v_card._value_buttons if b.text() == "VendorA")
    btn_va.setChecked(True)
    qapp.processEvents()
    lines_after = sum(len(ax.lines) for ax in gb.figure.axes)
    assert lines_after < lines_before
    assert len(stacked.df) == orig_len  # model.df untouched

    # Axis drag pan/zoom updates _y_axis_settings and ax.get_ylim()
    ax = gb.figure.axes[0]
    bbox = ax.get_window_extent()
    y0_before, y1_before = ax.get_ylim()
    gb._axis_drag = {
        "axis": "y",
        "mode": "pan",
        "ax": ax,
        "bbox": bbox,
        "start_x": bbox.x0 - 10.0,
        "start_y": bbox.y0 + bbox.height * 0.5,
        "ylim": (y0_before, y1_before),
        "xlim": ax.get_xlim(),
    }
    gb._on_canvas_hover(SimpleNamespace(x=bbox.x0 - 10.0, y=bbox.y0 + bbox.height * 0.75, inaxes=None))
    y0_after, y1_after = ax.get_ylim()
    assert y0_after != pytest.approx(y0_before)
    assert y1_after != pytest.approx(y1_before)
    assert gb._y_axis_settings.minimum == pytest.approx(min(y0_after, y1_after))
    assert gb._y_axis_settings.maximum == pytest.approx(max(y0_after, y1_after))
    gb._axis_drag = None

    gb.close()


def test_v27_clickable_legend_cursors_reset_view_and_caption_decimals(qapp):
    from PySide6.QtGui import QCursor
    from jmp_icons import make_tool_cursor

    model = JMPDataTableModel(df=_sample_df(), name="Wide", specs_by_col=_sample_specs(), sn_column="SN")
    stacked = stack_dataframe(model, ["Gap_Top", "Gap_Bot"], keep_non_stacked="all", eliminate_missing=True)
    gb = JMPGraphBuilderWindow(stacked)
    gb.show()
    gb.set_zones({"X": "Label", "Y": "Data", "Overlay": "Vendor"})
    gb.set_active_elements(["Box Plot", "Caption Box (Per Factor)"])
    gb.render_graph()
    qapp.processEvents()

    # 1. Clickable Legend: clicking VendorA selects only VendorA rows; clicking again toggles off
    expected_va = set(stacked.df.index[stacked.df["Vendor"] == "VendorA"].tolist())
    assert expected_va
    gb._on_legend_item_clicked("VendorA", "Vendor")
    qapp.processEvents()
    assert stacked.selected_rows == expected_va

    gb._on_legend_item_clicked("VendorA", "Vendor")
    qapp.processEvents()
    assert stacked.selected_rows == set()

    # 2. Custom tool cursors + reset_view() resetting axis settings & selection
    for mode in ("Arrow", "Help", "Selection", "Scroller", "Grabber", "Brush", "Lasso", "Magnifier", "Crosshair", "Ruler"):
        cur = make_tool_cursor(mode)
        assert isinstance(cur, QCursor)

    gb._on_legend_item_clicked("VendorB", "Vendor")
    gb._y_axis_settings.minimum = -1.0
    gb._y_axis_settings.maximum = 5.0
    gb._y_axis_settings.reverse_order = True
    gb.reset_view()
    qapp.processEvents()
    assert stacked.selected_rows == set()
    assert gb._y_axis_settings.reverse_order is False
    assert gb._x_axis_settings.minimum is None
    assert gb._x_axis_settings.maximum is None

    # 3. Caption Box sp_caption_dec formatting per-factor values cleanly
    gb.cb_caption_fmt.setCurrentText("Fixed Dec")
    gb.chk_caption_per_factor.setChecked(True)
    gb.sp_caption_dec.setValue(4)
    gb.render_graph()
    qapp.processEvents()
    ax = gb.figure.axes[0]
    texts = [t.get_text() for t in ax.texts]
    assert any("." in txt and len(txt.split(".")[-1].strip()) == 4 for txt in texts)

    # 4. Classic-style USL / Nominal / LSL lines & labels rendered from model.specs_by_col
    assert any("USL (" in txt for txt in texts)
    assert any("Nominal (" in txt for txt in texts)
    assert any("LSL (" in txt for txt in texts)

    gb.close()


def test_v27_xaxis_value_order_applied_in_render(qapp):
    from jmp_axis_dialog import JMPValueOrderDialog, JMPXAxisSettingsDialog

    model = JMPDataTableModel(df=_sample_df(), name="Wide", specs_by_col=_sample_specs(), sn_column="SN")
    stacked = stack_dataframe(model, ["Gap_Top", "Gap_Bot"], keep_non_stacked="all", eliminate_missing=True)

    # JMPValueOrderDialog reverse & custom order
    vo_dlg = JMPValueOrderDialog(["Gap_Top", "Gap_Bot"])
    vo_dlg.chk_custom.setChecked(True)
    vo_dlg._reverse_order()
    assert vo_dlg.get_order() == ["Gap_Bot", "Gap_Top"]

    # JMPXAxisSettingsDialog preserves custom value_order
    x_dlg = JMPXAxisSettingsDialog(categories=["Gap_Top", "Gap_Bot"])
    x_dlg._value_order = ["Gap_Bot", "Gap_Top"]
    x_settings = x_dlg.get_settings()
    assert x_settings.value_order == ["Gap_Bot", "Gap_Top"]

    gb = JMPGraphBuilderWindow(stacked)
    gb.show()
    gb.set_zones({"X": "Label", "Y": "Data"})
    gb._x_axis_settings = x_settings
    gb.render_graph()
    qapp.processEvents()

    ax = gb.figure.axes[0]
    tick_labels = [t.get_text() for t in ax.get_xticklabels()]
    assert tick_labels == ["Gap_Bot", "Gap_Top"]
    gb.close()


def test_v27_spec_limits_copy_paste_filter_and_local_search(qapp):
    from PySide6.QtWidgets import QTableWidgetSelectionRange
    from jmp_data_table import SpecLimitsDialog
    from jmp_local_filter import JMPLocalDataFilterPanel

    model = JMPDataTableModel(
        df=_sample_df(),
        name="Wide",
        specs_by_col={"Gap_Top": {"LSL": 0.02, "Target": 0.10, "USL": 0.20}},
        sn_column="SN",
    )

    # SpecLimitsDialog: filter + _apply_to_filtered + rectangular copy/paste
    dlg = SpecLimitsDialog(model)
    dlg.show()
    qapp.processEvents()

    dlg.combo_filter.setCurrentText("Missing Spec")
    qapp.processEvents()
    # Gap_Top (row 0) has spec -> hidden; Gap_Bot (row 1) missing -> visible
    assert dlg.table.isRowHidden(0)
    assert not dlg.table.isRowHidden(1)

    dlg.edit_quick_lsl.setText("0.01")
    dlg.edit_quick_target.setText("0.06")
    dlg.edit_quick_usl.setText("0.15")
    dlg._apply_to_filtered()
    assert dlg.table.item(1, 1).text() == "0.01"
    assert dlg.table.item(1, 3).text() == "0.15"

    # Reset filter, test search & copy/paste
    dlg.combo_filter.setCurrentText("All")
    dlg.edit_search.setText("Gap_Top")
    qapp.processEvents()
    assert not dlg.table.isRowHidden(0)
    assert dlg.table.isRowHidden(1)

    dlg.edit_search.clear()
    dlg.table.setRangeSelected(QTableWidgetSelectionRange(0, 1, 0, 3), True)
    dlg.copy_selection()
    assert QApplication.clipboard().text() == "0.02\t0.1\t0.2"

    dlg.table.setCurrentCell(1, 1)
    dlg.paste_selection("0.03\t0.11\t0.25")
    assert dlg.table.item(1, 1).text() == "0.03"
    assert dlg.table.item(1, 2).text() == "0.11"
    assert dlg.table.item(1, 3).text() == "0.25"
    dlg.close()

    # JMPLocalDataFilterPanel inner _val_search filtering value buttons
    panel = JMPLocalDataFilterPanel(model)
    panel.add_filter_column("Vendor")
    card = panel._cards[0]
    assert card._val_search is not None
    card._val_search.setText("VendorB")
    qapp.processEvents()
    vis_map = {b.text(): not b.isHidden() for b in card._value_buttons}
    assert vis_map == {"VendorA": False, "VendorB": True}


def test_v29_tabulate_window_exact_jmp_ui_and_export(qapp, tmp_path):
    from PySide6.QtWidgets import QHeaderView
    import openpyxl
    from jmp_tabulate import JMPTabulateWindow

    model = JMPDataTableModel(df=_sample_df(), name="Wide", specs_by_col=_sample_specs(), sn_column="SN")
    win = JMPTabulateWindow(model)
    win.show()
    qapp.processEvents()

    # Removed per v2.9.0 user request
    assert not hasattr(win, "btn_vendor_commonality")
    assert not hasattr(win, "apply_vendor_commonality_preset")

    # Assigning rows + nested columns + stats renders merged setSpan headers + All row
    win.row_drop_zone.set_entries([("col", "Vendor"), ("col", "Config")])
    win.col_drop_zone.set_entries([("col", "Config"), ("stat", "N"), ("stat", "Mean")])
    qapp.processEvents()

    # Both horizontal and vertical headers are interactively resizable
    tbl = win.result_table
    assert tbl.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
    assert tbl.verticalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
    assert tbl.verticalHeader().isVisible() is True

    assert tbl.rowCount() >= 3
    assert tbl.columnCount() >= 4
    assert any(tbl.columnSpan(0, c) > 1 for c in range(tbl.columnCount()))
    last_row = tbl.rowCount() - 1
    assert tbl.item(last_row, 0) is not None
    assert tbl.item(last_row, 0).text() == "All"

    # Excel export writes merged headers and All row cleanly
    out_xlsx = tmp_path / "tabulate_v29.xlsx"
    assert win._export_to_file(out_xlsx) is True
    assert out_xlsx.exists()
    wb = openpyxl.load_workbook(out_xlsx)
    ws = wb["Tabulate"]
    assert len(ws.merged_cells.ranges) > 0
    assert ws.cell(row=ws.max_row, column=1).value == "All"
    win.close()


def test_v28_faceted_xtick_stride_multispec_caption_and_inline_rename(qapp):
    # 70 distinct X categories across 2x2 Group X x Group Y facets + 2 distinct spec levels
    n_cats = 70
    cats = [f"L{i:02d}" for i in range(n_cats)]
    rows = []
    specs: dict[str, dict[str, float | None]] = {}
    for i, cat in enumerate(cats):
        usl = 0.20 if i < 35 else 0.30
        specs[cat] = {"LSL": 0.02, "Target": 0.10, "USL": usl}
        for gx in ("CFG1", "CFG2"):
            for gy in ("VendorA", "VendorB"):
                val = 0.10 + 0.02 * ((i + (0 if gx == "CFG1" else 1)) % 5)
                rows.append({"SN": f"{gx}_{gy}_01", "Config": gx, "Vendor": gy, "Label": cat, "Data": val})

    df = pd.DataFrame(rows)
    model = JMPDataTableModel(df=df, name="Dense70", specs_by_col=specs, sn_column="SN")
    gb = JMPGraphBuilderWindow(model)
    gb.show()
    gb.resize(1200, 760)
    gb.set_zones({"X": "Label", "Y": "Data", "Group X": "Config", "Group Y": "Vendor", "Overlay": "SN"})
    gb.set_active_elements(["Line", "Caption Box (Per Factor)"])
    gb.render_graph()
    qapp.processEvents()

    assert len(gb.figure.axes) == 4
    axes_with_ticks = 0
    for ax in gb.figure.axes:
        non_empty_ticks = [t.get_text() for t in ax.get_xticklabels() if t.get_text().strip()]
        if non_empty_ticks:
            assert len(non_empty_ticks) == 70
            axes_with_ticks += 1
    assert axes_with_ticks >= 2

    # Multi-spec contiguous segment labeling: both distinct USL values appear in axes text
    all_texts = [t for ax in gb.figure.axes for t in ax.texts]
    all_text_strs = [t.get_text() for t in all_texts]
    assert any("USL (0.2)" in s or "USL (0.20)" in s for s in all_text_strs)
    assert any("USL (0.3)" in s or "USL (0.30)" in s for s in all_text_strs)

    # Caption Box "Mean" label stays inside [0, 1] axes fraction (x <= 1.0)
    mean_texts = [t for t in all_texts if t.get_text().strip() == "Mean"]
    assert mean_texts
    for mt in mean_texts:
        x_pos, _ = mt.get_position()
        assert 0.0 <= x_pos <= 1.0

    # Inline rename: set_custom_title, set_custom_xlabel, set_custom_ylabel
    gb.set_custom_title("Custom v2.8 Title")
    gb.set_custom_xlabel("Custom X Label")
    gb.set_custom_ylabel("Custom Y Label")
    qapp.processEvents()
    assert gb.lbl_graph_title.text() == "Custom v2.8 Title"
    assert any(ax.get_xlabel() == "Custom X Label" for ax in gb.figure.axes)
    assert any(ax.get_ylabel() == "Custom Y Label" for ax in gb.figure.axes)

    gb.close()


def test_v28_crisp_boxplot_adaptive_outliers(qapp):
    rng = np.random.default_rng(42)
    cats = [f"P{i:02d}" for i in range(45)]
    rows = []
    for cat in cats:
        for k in range(12):
            val = float(rng.normal(0.10, 0.02))
            if k == 0:
                val = 0.25  # explicit outlier
            rows.append({"SN": f"U{k:02d}", "Label": cat, "Data": val})

    df = pd.DataFrame(rows)
    model = JMPDataTableModel(df=df, name="Box45", sn_column="SN")
    gb = JMPGraphBuilderWindow(model)
    gb.show()
    gb.set_zones({"X": "Label", "Y": "Data"})
    gb.set_active_elements(["Box Plot"])
    gb.render_graph()
    qapp.processEvents()

    ax = gb.figure.axes[0]
    outlier_lines = [ln for ln in ax.lines if ln.get_marker() == "o" and ln.get_linestyle() == "None"]
    assert outlier_lines
    assert all(ln.get_markersize() <= 2.0 for ln in outlier_lines)
    gb.close()


def test_v28_data_table_toolbar_and_nested_tabulate(qapp):
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtWidgets import QToolBar
    from jmp_icons import make_datatable_toolbar_icon
    from jmp_tabulate import JMPTabulateWindow

    model = JMPDataTableModel(df=_sample_df(), name="Wide", specs_by_col=_sample_specs(), sn_column="SN")

    # 1. Data Table toolbar uses ToolButtonTextUnderIcon and 24x24 make_datatable_toolbar_icon icons
    dt_win = JMPDataTableWindow(model)
    dt_win.show()
    qapp.processEvents()

    toolbars = dt_win.findChildren(QToolBar)
    assert toolbars
    tb = toolbars[0]
    assert tb.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    assert tb.iconSize() == QSize(24, 24)
    for name in ("Stack", "Data Filter", "Tabulate", "Graph Builder", "Spec Limits", "TopSub vs FATP", "Flatness 2D/3D", "Export", "Theme"):
        ico = make_datatable_toolbar_icon(name, 24)
        assert not ico.isNull()
        pm = ico.pixmap(24, 24)
        assert pm.width() == 24 and pm.height() == 24
    dt_win.close()

    # 2. Nested JMPTabulateWindow: multi-level row/column grouping + merged column spans + bottom "All" row
    tab_win = JMPTabulateWindow(model)
    tab_win.show()
    tab_win.row_drop_zone.set_entries([("col", "Vendor"), ("col", "Config")])
    tab_win.col_drop_zone.set_entries([("col", "Config"), ("stat", "N"), ("stat", "Mean")])
    qapp.processEvents()

    tbl = tab_win.result_table
    has_merged_col_span = any(
        tbl.columnSpan(0, c) > 1 for c in range(tbl.columnCount())
    )
    assert has_merged_col_span
    last_row = tbl.rowCount() - 1
    assert tbl.item(last_row, 0) is not None
    assert tbl.item(last_row, 0).text() == "All"
    tab_win.close()


def test_v29_graph_builder_70pts_all_x_and_mean_labels_and_layout(qapp):
    # 1. _compute_label_layout angles: 0° small N, 38° medium N (~35-40 pts), 90° dense/faceted N
    ang_small, _ = JMPGraphBuilderWindow._compute_label_layout(n_items=6, panel_w_in=10.0, max_chars=4)
    ang_med, _ = JMPGraphBuilderWindow._compute_label_layout(n_items=38, panel_w_in=10.0, max_chars=4)
    ang_dense, _ = JMPGraphBuilderWindow._compute_label_layout(n_items=70, panel_w_in=5.0, max_chars=4)
    assert ang_small == 0.0
    assert ang_med == 38.0
    assert ang_dense == 90.0

    # Build 70-point dataset across 2x2 Group X x Group Y facets
    n_cats = 70
    cats = [f"L{i:02d}" for i in range(n_cats)]
    rows = []
    specs: dict[str, dict[str, float | None]] = {}
    for i, cat in enumerate(cats):
        specs[cat] = {"LSL": 0.02, "Target": 0.10, "USL": 0.25}
        for gx in ("CFG1", "CFG2"):
            for gy in ("VendorA", "VendorB"):
                val = 0.08 + 0.02 * ((i + (0 if gx == "CFG1" else 1)) % 6)
                rows.append({"SN": f"{gx}_{gy}_01", "Config": gx, "Vendor": gy, "Label": cat, "Data": val})

    df = pd.DataFrame(rows)
    model = JMPDataTableModel(df=df, name="Dense70_v29", specs_by_col=specs, sn_column="SN")

    # 2. 70-point 1-panel Graph Builder: ALL 70 X-axis tick labels + ALL 70 Per-Factor Mean labels
    gb1 = JMPGraphBuilderWindow(model)
    gb1.show()
    gb1.resize(1200, 720)
    gb1.set_zones({"X": "Label", "Y": "Data"})
    gb1.set_active_elements(["Line", "Caption Box (Per Factor)"])
    gb1.render_graph()
    qapp.processEvents()

    assert len(gb1.figure.axes) == 1
    ax1 = gb1.figure.axes[0]
    ticks1 = [t.get_text() for t in ax1.get_xticklabels() if t.get_text().strip()]
    means1 = [t.get_text() for t in ax1.texts if t.get_color() == "#1e3a8a" and t.get_text().strip() != "Mean"]
    assert len(ticks1) == 70
    assert len(means1) == 70
    gb1.close()

    # 3. 70-point 2x2 faceted Graph Builder: ALL 70 X-axis tick labels + ALL 70 Per-Factor Mean labels per panel
    gb2 = JMPGraphBuilderWindow(model)
    gb2.show()
    gb2.resize(1280, 820)
    gb2.set_zones({"X": "Label", "Y": "Data", "Group X": "Config", "Group Y": "Vendor", "Overlay": "SN"})
    gb2.set_active_elements(["Line", "Caption Box (Per Factor)"])
    gb2.render_graph()
    qapp.processEvents()

    assert len(gb2.figure.axes) == 4
    axes_with_ticks_2x2 = 0
    for ax in gb2.figure.axes:
        ticks = [t.get_text() for t in ax.get_xticklabels() if t.get_text().strip()]
        means = [t.get_text() for t in ax.texts if t.get_color() == "#1e3a8a" and t.get_text().strip() != "Mean"]
        if ticks:
            assert len(ticks) == 70
            axes_with_ticks_2x2 += 1
        assert len(means) == 70
    assert axes_with_ticks_2x2 >= 2
    gb2.close()
