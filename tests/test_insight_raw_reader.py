"""Tests for Insight Raw reader with header-row selection and Column-C cleanup."""
import pandas as pd
import pytest

from insight_raw_reader import preview_insight_raw_rows, read_insight_raw_sheet


@pytest.mark.parametrize("header_row", [2, 5, 8, 12])
def test_user_selected_header_row_is_used_and_column_c_cleanup_applies(monkeypatch, header_row):
    raw_sheet = pd.DataFrame([[None] * 4 for _ in range(header_row + 4)], dtype=object)
    raw_sheet.iloc[header_row - 1] = ["Site", "Vendor", "SerialNumber", "Measurement"]
    raw_sheet.iloc[header_row] = ["S1", "V1", "000123", "1.25"]
    raw_sheet.iloc[header_row + 1] = ["S2", "V2", "000124", "2.50"]
    raw_sheet.iloc[header_row + 2] = ["Display", None, "   ", "3.75"]
    raw_sheet.iloc[header_row + 3] = ["Upper", None, None, "4.00"]
    seen = {}

    def fake_read_excel(file_path, **kwargs):
        seen.update(kwargs)
        return raw_sheet.copy()

    monkeypatch.setattr(pd, "read_excel", fake_read_excel)
    result = read_insight_raw_sheet("insight.xlsx", "Raw", header_row)

    assert seen == {"sheet_name": "Raw", "header": None, "dtype": object}
    assert list(result.columns) == ["Site", "Vendor", "SerialNumber", "Measurement"]
    assert result["SerialNumber"].tolist() == ["000123", "000124"]
    assert result.index.tolist() == [0, 1]
    assert pd.to_numeric(result["Measurement"], errors="coerce").tolist() == [1.25, 2.5]


def test_insight_raw_deduplicates_repeated_header_names(monkeypatch):
    raw_sheet = pd.DataFrame([
        ["Meta", None, None, None],
        ["SN", "Vendor", "SF", "SF"],
        ["U1", "EVW", "1.0", "2.0"],
    ], dtype=object)
    monkeypatch.setattr(pd, "read_excel", lambda *args, **kwargs: raw_sheet.copy())
    result = read_insight_raw_sheet("insight.xlsx", "Raw", 2)
    assert list(result.columns) == ["SN", "Vendor", "SF", "SF.1"]


def test_insight_raw_rejects_out_of_bounds_and_blank_header(monkeypatch):
    raw_sheet = pd.DataFrame([[None, None, None], [None, None, None], ["A", "B", "C"]], dtype=object)
    monkeypatch.setattr(pd, "read_excel", lambda *args, **kwargs: raw_sheet.copy())
    with pytest.raises(ValueError, match="outside the worksheet"):
        read_insight_raw_sheet("bad.xlsx", "Raw", 4)
    with pytest.raises(ValueError, match="header row 2 is empty"):
        read_insight_raw_sheet("bad.xlsx", "Raw", 2)


def test_insight_raw_wraps_excel_loading_errors(monkeypatch):
    def fail_read(*args, **kwargs):
        raise OSError("corrupt workbook")

    monkeypatch.setattr(pd, "read_excel", fail_read)
    with pytest.raises(ValueError, match="Could not read Insight Raw"):
        read_insight_raw_sheet("bad.xlsx", "Raw", 2)


def test_preview_auto_detects_serial_number_header_row(monkeypatch):
    raw_sheet = pd.DataFrame([
        ["BC2TC-MEAS", "NPI_4.7", None],
        ["Site", "Product", "SerialNumber"],
        ["Display Name", None, None],
    ], dtype=object)
    monkeypatch.setattr(pd, "read_excel", lambda *args, **kwargs: raw_sheet.copy())
    rows, suggested = preview_insight_raw_rows("insight.xlsx", "Raw")
    assert suggested == 2
    assert len(rows) == 3
