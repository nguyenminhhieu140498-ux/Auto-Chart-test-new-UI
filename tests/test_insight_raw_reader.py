"""Tests for Insight Raw reader with header-row selection and Column-C cleanup."""
from pathlib import Path

import pandas as pd
import pytest

from insight_raw_reader import (
    detect_tabular_format,
    list_workbook_sheets,
    preview_insight_raw_rows,
    read_insight_raw_sheet,
    read_tabular_sheet,
)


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


def test_detect_tabular_format_rejects_lock_and_sidecar_files(tmp_path):
    lock_file = tmp_path / "~$004_fleet data - PE test1.xlsx"
    lock_file.write_bytes(b"\x00\x01\x02")
    with pytest.raises(ValueError, match="temporary Excel lock file"):
        list_workbook_sheets(lock_file)

    sidecar_file = tmp_path / "._BC flatness raw data.xls"
    sidecar_file.write_bytes(b"\x00\x05\x16\x07Mac OS X")
    with pytest.raises(ValueError, match="macOS metadata sidecar"):
        list_workbook_sheets(sidecar_file)

    bin_file = tmp_path / "not_excel.xlsx"
    bin_file.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    with pytest.raises(ValueError, match="Unsupported or unrecognized file format"):
        detect_tabular_format(bin_file)


def test_text_xls_utf16_and_xlsx_work_without_engine_error(tmp_path):
    fake_xls = tmp_path / "cmm_export.xls"
    payload = "Site\tVendor\tSerialNumber\tVal\nS1\tV1\tSN001\t1.25\nS2\tV2\tSN002\t2.50\n"
    fake_xls.write_bytes(payload.encode("utf-16"))

    assert detect_tabular_format(fake_xls) == "text"
    assert list_workbook_sheets(fake_xls) == ["cmm_export"]
    df = read_tabular_sheet(fake_xls, sheet_name="cmm_export")
    assert list(df.columns) == ["Site", "Vendor", "SerialNumber", "Val"]
    assert len(df) == 2

    xlsx_path = tmp_path / "real.xlsx"
    pd.DataFrame({"SN": ["A", "B"], "X": [1.0, 2.0]}).to_excel(xlsx_path, index=False, sheet_name="Data")
    assert detect_tabular_format(xlsx_path) == "openpyxl"
    assert list_workbook_sheets(xlsx_path) == ["Data"]
    df_x = read_tabular_sheet(xlsx_path, sheet_name="Data")
    assert len(df_x) == 2


def test_real_utf16_xls_and_csv_from_fleet_template():
    data_dir = Path(
        r"C:\Users\ASUS\.gemini\antigravity\brain\ade6e70b-a87a-4299-8137-9006626ae968\scratch\fleet_data_template"
    )
    if not data_dir.is_dir():
        pytest.skip("fleet_data_template scratch directory not present")

    bc_xls = data_dir / "BC flatness raw data.xls"
    assert detect_tabular_format(bc_xls) == "text"
    assert list_workbook_sheets(bc_xls) == ["BC flatness raw data"]
    raw_bc = read_tabular_sheet(bc_xls, header=None, nrows=20, dtype=object)
    assert not raw_bc.empty

    csv_file = data_dir / "003_PJQ DH2TC offset multi specs.csv"
    assert list_workbook_sheets(csv_file) == ["003_PJQ DH2TC offset multi specs"]
    df_csv = read_tabular_sheet(csv_file)
    assert len(df_csv) > 0
