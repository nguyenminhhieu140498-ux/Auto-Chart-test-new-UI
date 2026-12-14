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
    # 1. _compute_label_layout angles: 0° small N, angled medium N, 90° dense/faceted N
    ang_small, _ = JMPGraphBuilderWindow._compute_label_layout(n_items=6, panel_w_in=10.0, max_chars=4)
    ang_med, _ = JMPGraphBuilderWindow._compute_label_layout(n_items=38, panel_w_in=10.0, max_chars=8)
    ang_dense, _ = JMPGraphBuilderWindow._compute_label_layout(n_items=70, panel_w_in=5.0, max_chars=4)
    assert ang_small == 0.0
    assert ang_med in (30.0, 45.0, 60.0, 75.0, 90.0)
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


def test_v30_bm_parser_table1_and_table2(tmp_path):
    import openpyxl
    from bm_parser import (
        detect_bm_structure,
        parse_build_matrix_table1,
        parse_build_matrix_table2,
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "FATP"

    # Table 1: Configs header at row 2, col 2; Configs in cols 3..5
    ws.cell(2, 2, "Configs")
    ws.cell(2, 3, "CFG_A")
    ws.cell(2, 4, "CFG_B")
    ws.cell(2, 5, "CFG_C")

    # Row 3: early columns (CFG_A, CFG_B) blank, only CFG_C has a note -> MUST be kept (Item 7)
    ws.cell(3, 2, "Special Note")
    ws.cell(3, 5, "Only C has note")

    # Row 4: normal vendor summary row
    ws.cell(4, 2, "Housing Vendor")
    ws.cell(4, 3, "BYD")
    ws.cell(4, 4, "Lens")
    ws.cell(4, 5, "BYD")

    # Row 5: Product Variants marker ends Table 1
    ws.cell(5, 2, "Product Variants")

    # Row 7: Section banner merged horizontally (span >= 6)
    ws.cell(7, 1, "Mechanical BOM")
    ws.merge_cells(start_row=7, start_column=1, end_row=7, end_column=7)

    # Row 8: Table 2 header
    ws.cell(8, 2, "Component")
    ws.cell(8, 3, "Vendor")
    ws.cell(8, 4, "Notes")
    ws.cell(8, 5, "CFG_A")
    ws.cell(8, 6, "CFG_B")
    ws.cell(8, 7, "CFG_C")

    # Rows 9-10: Vertically merged Component "Display" with two vendors
    ws.cell(9, 2, "Display")
    ws.merge_cells(start_row=9, start_column=2, end_row=10, end_column=2)
    ws.cell(9, 3, "SDC")
    ws.cell(9, 5, 1)
    ws.cell(9, 6, 0)         # 0 -> ignored
    ws.cell(9, 7, 1)

    ws.cell(10, 3, "LGD")
    ws.cell(10, 5, "No stuff")  # No stuff -> ignored
    ws.cell(10, 6, 1)
    ws.cell(10, 7, 2)           # > 0 -> multi-vendor "SDC | LGD"

    # Row 11: Single row Component "Battery" with blank and FOLLOW BOM
    ws.cell(11, 2, "Battery")
    ws.cell(11, 3, "ATL")
    ws.cell(11, 5, "FOLLOW BOM")
    ws.cell(11, 6, None)
    ws.cell(11, 7, 1)

    bm_path = tmp_path / "synthetic_bm.xlsx"
    wb.save(bm_path)

    info = detect_bm_structure(str(bm_path), "FATP")
    assert info["has_table1"] is True
    assert info["has_table2"] is True
    assert info["config_names"] == ["CFG_A", "CFG_B", "CFG_C"]

    # Table 1 assertions
    df_t1, cfg_col1, meta1 = parse_build_matrix_table1(str(bm_path), "FATP")
    assert cfg_col1 == "Config"
    assert meta1["mode"] == "table1"
    assert "Special Note" in df_t1.columns
    assert list(df_t1["Config"]) == ["CFG_A", "CFG_B", "CFG_C"]
    assert df_t1.loc[df_t1["Config"] == "CFG_C", "Special Note"].iloc[0] == "Only C has note"
    assert df_t1.loc[df_t1["Config"] == "CFG_A", "Housing Vendor"].iloc[0] == "BYD"

    # Table 2 assertions
    df_t2, cfg_col2, meta2 = parse_build_matrix_table2(str(bm_path), "FATP")
    assert cfg_col2 == "Config"
    assert meta2["mode"] == "table2"
    assert list(df_t2["Config"]) == ["CFG_A", "CFG_B", "CFG_C"]
    assert df_t2.loc[df_t2["Config"] == "CFG_A", "Display"].iloc[0] == "SDC"
    assert df_t2.loc[df_t2["Config"] == "CFG_B", "Display"].iloc[0] == "LGD"
    assert df_t2.loc[df_t2["Config"] == "CFG_C", "Display"].iloc[0] == "SDC | LGD"
    assert df_t2.loc[df_t2["Config"] == "CFG_A", "Battery"].iloc[0] == ""
    assert df_t2.loc[df_t2["Config"] == "CFG_C", "Battery"].iloc[0] == "ATL"

    # Optional real-world workbook check (guarded for portable CI / sandbox)
    real_bm = "/Users/pd/.gemini/antigravity/brain/d5159a56-a938-4cef-8cd3-bfcc632ad54c/.user_uploaded/media_1797064613747_33630ae8.xlsx"
    if os.path.exists(real_bm):
        r_t1, _, _ = parse_build_matrix_table1(real_bm)
        r_t2, _, _ = parse_build_matrix_table2(real_bm)
        assert not r_t1.empty
        assert not r_t2.empty


def test_v30_column_sources_prefixes_and_clean_export(qapp, tmp_path, monkeypatch):
    df = _sample_df()
    model = JMPDataTableModel(
        df=df,
        name="PrefixedTable",
        specs_by_col=_sample_specs(),
        sn_column="SN",
        column_sources={"Gap_Top": "ML", "Vendor": "BM"},
    )
    assert model.display_column_name("Gap_Top") == "Gap_Top"
    assert model.display_column_name("Vendor") == "Vendor"
    assert model.display_column_name("ML: Gap_Top") == "Gap_Top"
    assert model.display_column_name("BM: Vendor") == "Vendor"
    assert model.display_column_name("SN") == "SN"

    clean_df = model.export_dataframe()
    assert list(clean_df.columns) == ["SN", "Vendor", "Config", "Gap_Top", "Gap_Bot"]
    assert all(not str(c).startswith(("ML: ", "BM: ", "Raw: ")) for c in clean_df.columns)

    win = JMPDataTableWindow(model)
    win.show()
    qapp.processEvents()

    out_xlsx = tmp_path / "clean_export.xlsx"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(out_xlsx), "Excel"))
    assert win._export_to_file() is True
    assert out_xlsx.exists()
    read_back = pd.read_excel(out_xlsx)
    assert list(read_back.columns) == ["SN", "Vendor", "Config", "Gap_Top", "Gap_Bot"]
    win.close()


def test_v30_numeric_object_columns_stay_numeric_in_data_table(qapp, tmp_path):
    from insight_raw_reader import read_insight_raw_sheet
    from jmp_models import JMPDataTableModel

    # 1) Object-dtype measurement columns in JMPDataTableModel stay Numeric
    df_obj = pd.DataFrame(
        {
            "SN": pd.Series(["00123", "00456", "00789"], dtype=object),
            "Code": pd.Series(["0089E3", "0089E4", "0089E5"], dtype=object),
            "Gap_A": pd.Series(["0.12", "0.18", None], dtype=object),
            "Gap_B": pd.Series([0.05, 0.08, -0.02], dtype=object),
            "Vendor": pd.Series(["FX", "EVW", "FX"], dtype=object),
        }
    )
    model = JMPDataTableModel(df=df_obj, name="ObjTest", sn_column="SN")
    assert model.column_types["Gap_A"] == "Numeric"
    assert model.column_types["Gap_B"] == "Numeric"
    assert model.column_types["SN"] == "Character"
    assert model.column_types["Code"] == "Character"
    assert model.column_types["Vendor"] == "Character"
    assert pd.api.types.is_numeric_dtype(model.df["Gap_A"])
    assert pd.api.types.is_numeric_dtype(model.df["Gap_B"])

    # 2) read_insight_raw_sheet coerces measurement columns to numeric dtype
    wb_path = tmp_path / "insight_obj.xlsx"
    raw_df = pd.DataFrame(
        [
            ["Meta", "", "", "", ""],
            ["Site", "Station", "SN", "30AA", "30AB"],
            ["Upper Limit", "", "", 0.5, 0.5],
            ["Lower Limit", "", "", -0.5, -0.5],
            ["S1", "F1", "SN001", 0.11, "0.21"],
            ["S1", "F1", "SN002", 0.15, "0.25"],
        ]
    )
    with pd.ExcelWriter(wb_path, engine="openpyxl") as writer:
        raw_df.to_excel(writer, sheet_name="Sheet1", header=False, index=False)

    cleaned, limits = read_insight_raw_sheet(str(wb_path), "Sheet1", header_row=2, return_limits=True)
    assert pd.api.types.is_numeric_dtype(cleaned["30AA"])
    assert pd.api.types.is_numeric_dtype(cleaned["30AB"])
    m2 = JMPDataTableModel(df=cleaned, specs_by_col=limits, sn_column="SN")
    assert m2.column_types["30AA"] == "Numeric"
    assert m2.column_types["30AB"] == "Numeric"
    assert m2.column_types["SN"] == "Character"


def test_v30_set_column_type_numeric_character_and_signal(qapp):
    df = pd.DataFrame({"SN": ["S1", "S2", "S3"], "Code": ["010", "020", "030"], "Val": [1.5, 2.5, 3.5]})
    model = JMPDataTableModel(df=df, name="TypeConvert", sn_column="SN")
    assert model.column_types["Code"] == "Character"
    assert model.column_types["Val"] == "Numeric"

    signals: list[bool] = []
    model.dataChanged.connect(lambda: signals.append(True))

    assert model.set_column_type("Code", "Numeric") is True
    assert model.column_types["Code"] == "Numeric"
    assert pd.api.types.is_numeric_dtype(model.df["Code"])
    assert len(signals) == 1

    assert model.set_column_type("Val", "Character") is True
    assert model.column_types["Val"] == "Character"
    assert list(model.df["Val"]) == ["1.5", "2.5", "3.5"]
    assert len(signals) == 2

    # Round-trip back
    assert model.set_column_type("Val", "Numeric") is True
    assert model.column_types["Val"] == "Numeric"
    assert len(signals) == 3


def test_v30_launcher_ui_controls_search_export_and_bm_mode(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLineEdit

    launcher = JMPLauncherWindow()
    launcher.show()
    qapp.processEvents()

    # Item 1: No measurement format combo, Open Data Table button has NO "JMP"
    assert not hasattr(launcher, "meas_format")
    assert "JMP" not in launcher.btn_open_jmp_table.text().upper()

    # Item 3: Search filter QLineEdits for mapping combos
    for attr in ("unit_key_filter", "mapping_key_filter", "bm_config_filter"):
        flt = getattr(launcher, attr, None)
        assert isinstance(flt, QLineEdit)

    # Item 5: BM Table 1 / Table 2 mode selector
    assert hasattr(launcher, "bm_mode_combo")
    modes = [launcher.bm_mode_combo.itemData(i) for i in range(launcher.bm_mode_combo.count())]
    assert "table1" in modes and "table2" in modes

    # Filter mapping_key combo via mapping_key_filter
    meas_df = pd.DataFrame({"SN": ["U1", "U2"], "Gap_A": [0.1, 0.2]})
    map_df = pd.DataFrame({"SN": ["U1", "U2"], "Vendor_Name": ["A", "B"], "Site_Code": ["S1", "S2"]})
    launcher._set_measurements(Path("u.xlsx"), meas_df, "Sheet1")
    launcher.mapping_data = map_df
    launcher._refresh_mapping_key_combo()
    launcher.mapping_key_filter.setText("Vendor")
    qapp.processEvents()
    visible_items = [launcher.mapping_key.itemText(i) for i in range(launcher.mapping_key.count())]
    assert "Vendor_Name" in visible_items

    # Item 4: Export Mapped Excel action
    launcher.mapping_key_filter.setText("")
    launcher.mapping_key.setCurrentText("SN")
    launcher.run_mapping()
    assert launcher.btn_export_mapped_excel.isEnabled()
    out_xlsx = tmp_path / "mapped_out.xlsx"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(out_xlsx), "Excel"))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **kw: QMessageBox.StandardButton.Ok)
    launcher.export_mapped_excel()
    assert out_xlsx.exists() and out_xlsx.stat().st_size > 0
    launcher.close()


def test_v30_tabulate_render_pixmap_and_copy_image(qapp):
    from jmp_tabulate import JMPTabulateWindow

    model = JMPDataTableModel(df=_sample_df(), name="TabPix", specs_by_col=_sample_specs(), sn_column="SN")
    tab = JMPTabulateWindow(model)
    tab.show()
    tab.row_drop_zone.set_entries([("col", "Vendor")])
    tab.col_drop_zone.set_entries([("col", "Config"), ("stat", "N"), ("stat", "% of Total")])
    qapp.processEvents()

    # Top column-name header row shows 'Config' merged across its value columns above stats
    assert tab.result_table.item(0, 1) is not None
    assert tab.result_table.item(0, 1).text() == "Config"
    assert tab.result_table.columnSpan(0, 1) == tab.result_table.columnCount() - 1
    assert tab.result_table.rowSpan(0, 0) == 3

    pix = tab.render_table_pixmap()
    assert not pix.isNull()
    assert pix.width() > 0 and pix.height() > 0
    assert pix.devicePixelRatio() >= 2.0

    tab._copy_table_image()
    cb_pix = QApplication.clipboard().pixmap()
    assert not cb_pix.isNull()
    tab.close()


def test_v30_graph_builder_2x2_70pt_lines_colors_and_streamlined_export(qapp, tmp_path):
    import re
    from pptx import Presentation
    from jmp_graph_builder import export_streamlined_pdf, export_streamlined_pptx
    from jmp_tabulate import JMPTabulateWindow

    n_cats = 70
    cats = [f"P{i:02d}" for i in range(n_cats)]
    rows = []
    specs: dict[str, dict[str, float | None]] = {}
    for i, cat in enumerate(cats):
        specs[cat] = {"LSL": 0.01, "Target": 0.10, "USL": 0.25}
        for gx in ("CFG1", "CFG2"):
            for gy in ("VendorA", "VendorB"):
                for sn_idx in (1, 2):
                    val = 0.07 + 0.015 * ((i + sn_idx) % 6)
                    rows.append({
                        "SN": f"{gx}_{gy}_{sn_idx}",
                        "Config": gx,
                        "Vendor": gy,
                        "Label": cat,
                        "Data": val,
                    })
    model = JMPDataTableModel(df=pd.DataFrame(rows), name="Dense2x2_v30", specs_by_col=specs, sn_column="SN")

    gb = JMPGraphBuilderWindow(model)
    gb.show()
    gb.resize(1280, 820)
    gb.set_zones({"X": "Label", "Y": "Data", "Group X": "Config", "Group Y": "Vendor", "Overlay": "SN", "Color": "Vendor"})
    gb.set_active_elements(["Line", "Caption Box (Per Factor)"])
    gb.render_graph()
    qapp.processEvents()

    # Item 11, 12, 15: 2x2 faceted chart with 70 categories, all 70 ticks & 70 Means, thin lines <= 1.2, picker set
    assert len(gb.figure.axes) == 4
    axes_with_ticks = 0
    for ax in gb.figure.axes:
        ticks = [t.get_text() for t in ax.get_xticklabels() if t.get_text().strip()]
        means = [t.get_text() for t in ax.texts if t.get_color() == "#1e3a8a" and t.get_text().strip() != "Mean"]
        if ticks:
            assert len(ticks) == 70
            axes_with_ticks += 1
        assert len(means) == 70
    assert axes_with_ticks >= 2
    curve_lines = [a for a, _, _ in gb._artist_rows if hasattr(a, "get_linewidth")]
    assert curve_lines
    for ln in curve_lines:
        assert ln.get_linewidth() <= 1.2
        assert ln.get_picker() is not None

    # Canvas resize cleanly
    gb.resize(1400, 900)
    qapp.processEvents()
    assert gb.figure.get_figwidth() > 0 and gb.figure.get_figheight() > 0

    # Item 13: _custom_color_overrides changes line color and Legend swatch reflects it
    gb._custom_color_overrides["VendorA"] = "#ff00aa"
    gb.render_graph()
    qapp.processEvents()
    found_custom_line = any(
        str(ln.get_color()).lower() == "#ff00aa"
        for ax in gb.figure.axes
        for ln in ax.lines
    )
    assert found_custom_line
    from PySide6.QtWidgets import QPushButton
    swatch_styles = [
        btn.styleSheet().lower()
        for btn in gb.legend_panel.findChildren(QPushButton)
        if "#ff00aa" in btn.styleSheet().lower()
    ]
    assert swatch_styles

    # Item 16: Streamlined PDF & PPTX exports (1 page/slide Chart Only; 2 pages/slides Chart + Tabulate)
    tab = JMPTabulateWindow(model)
    tab.row_drop_zone.set_entries([("col", "Vendor")])
    tab.col_drop_zone.set_entries([("stat", "N"), ("stat", "Mean")])
    qapp.processEvents()
    tab_pix = tab.render_table_pixmap()

    pdf_1 = tmp_path / "stream_1.pdf"
    pdf_2 = tmp_path / "stream_2.pdf"
    export_streamlined_pdf(pdf_1, gb.figure, tabulate_pixmap=None)
    export_streamlined_pdf(pdf_2, gb.figure, tabulate_pixmap=tab_pix)
    assert len(re.findall(rb"/Type\s*/Page\b", pdf_1.read_bytes())) == 1
    assert len(re.findall(rb"/Type\s*/Page\b", pdf_2.read_bytes())) == 2

    pptx_1 = tmp_path / "stream_1.pptx"
    pptx_2 = tmp_path / "stream_2.pptx"
    export_streamlined_pptx(pptx_1, gb.figure, tabulate_pixmap=None)
    export_streamlined_pptx(pptx_2, gb.figure, tabulate_pixmap=tab_pix)
    assert len(Presentation(str(pptx_1)).slides) == 1
    assert len(Presentation(str(pptx_2)).slides) == 2

    tab.close()
    gb.close()


def test_v30_unified_mapping_ui_scroll_and_unclipped_combos(qapp):
    from PySide6.QtWidgets import QScrollArea
    from auto_charting_app import AutoChartingWindow
    from jmp_launcher import JMPLauncherWindow
    from topsub_comparison_window import TopSubComparisonWindow

    launcher = JMPLauncherWindow(language="en")
    launcher.show()
    qapp.processEvents()
    assert isinstance(launcher.left_scroll_area, QScrollArea)
    for combo in (launcher.unit_key, launcher.mapping_key, launcher.bm_config_key):
        parent_wrap = combo.parentWidget()
        assert parent_wrap is not None
        assert parent_wrap.minimumHeight() >= 60
        assert combo.height() >= 28
    launcher.close()

    classic = AutoChartingWindow(language="en")
    classic.show()
    qapp.processEvents()
    assert hasattr(classic, "bm_sheet_combo")
    assert hasattr(classic, "bm_mode_combo")
    assert hasattr(classic, "btn_export_mapped_excel")
    for flt in (classic.unit_key_filter, classic.mapping_key_filter, classic.bm_config_filter):
        assert flt.minimumHeight() >= 26
    classic.close()

    topsub = TopSubComparisonWindow(language="en")
    topsub.show()
    qapp.processEvents()
    assert hasattr(topsub, "bm_sheet_combo")
    assert hasattr(topsub, "bm_mode_combo")
    assert hasattr(topsub, "btn_export_bridged_excel")
    for flt in (
        topsub.ts_sn_filter,
        topsub.map_tc_filter,
        topsub.map_unit_filter,
        topsub.fatp_sn_filter,
        topsub.bm_cfg_filter,
    ):
        assert flt.minimumHeight() >= 26
    topsub.close()


def test_v301_pe_format_limit_rows_preserved_in_data_table(qapp, tmp_path):
    from insight_raw_reader import read_insight_raw_sheet
    from jmp_graph_builder import JMPGraphBuilderWindow
    from jmp_launcher import JMPLauncherWindow

    wb_path = tmp_path / "pe_limits.xlsx"
    rows = [
        ["Config", "SN", "Date", "Fixture", "Limit", "30AB", "30AC"],
        [None, None, None, None, "USL(mm)", 0.380, 0.380],
        [None, None, None, None, "LSL(mm)", 0.180, 0.180],
        ["CFG1", "SN001", "20260907", "A", None, 0.250, 0.240],
        ["CFG1", "SN002", "20260907", "A", None, 0.270, 0.260],
    ]
    with pd.ExcelWriter(wb_path, engine="openpyxl") as writer:
        pd.DataFrame(rows).to_excel(writer, sheet_name="Sheet1", header=False, index=False)

    cleaned, limits = read_insight_raw_sheet(str(wb_path), "Sheet1", header_row=1, return_limits=True)
    assert len(cleaned) == 2
    assert "30AB" in limits and limits["30AB"]["USL"] == 0.38 and limits["30AB"]["LSL"] == 0.18
    assert "30AC" in limits and limits["30AC"]["USL"] == 0.38 and limits["30AC"]["LSL"] == 0.18
    assert pd.api.types.is_numeric_dtype(cleaned["30AB"])

    launcher = JMPLauncherWindow(language="en")
    launcher._set_measurements(wb_path, cleaned, "Sheet1", limits=limits)
    model = launcher.build_jmp_model()
    assert "30AB" in model.specs_by_col
    assert model.specs_by_col["30AB"]["USL"] == 0.38
    assert model.specs_by_col["30AB"]["LSL"] == 0.18
    launcher.close()

    gb = JMPGraphBuilderWindow(model)
    gb.resize(1100, 720)
    gb.show()
    gb._on_zone_dropped("X", "Config", "")
    gb._on_zone_dropped("Y", "30AB", "")
    qapp.processEvents()
    assert not hasattr(gb, "canvas_scroll")
    assert gb.canvas.width() <= gb.width()
    gb.close()
