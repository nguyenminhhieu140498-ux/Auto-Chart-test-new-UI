"""Raw-cell reader and header auto-detection for Fleet Data - Insight Raw workbooks."""
from __future__ import annotations

import csv
import io
import math
from pathlib import Path
import re
import pandas as pd

_LIMIT_MARKER_RE = re.compile(
    r"^(usl|lsl|upper\s*limit|lower\s*limit|nominal|target)(\s*\([^)]*\)|\s*-+>)?$",
    re.IGNORECASE,
)

_ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_OLE2_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"


def detect_tabular_format(file_path) -> str | None:
    """Detect engine ('openpyxl', 'xlrd', 'text') from filename/magic bytes; None if path is not on disk."""
    p = Path(file_path)
    if p.name.startswith("~$"):
        raise ValueError(
            f"'{p.name}' is a temporary Excel lock file, not a workbook. "
            "Close Excel or select the original file without '~$'."
        )
    if p.name.startswith("._"):
        raise ValueError(
            f"'{p.name}' is a macOS metadata sidecar file, not a workbook. "
            "Select the original file without '._'."
        )
    if not p.is_file():
        return None
    with p.open("rb") as fh:
        sample = fh.read(1024)
    if not sample:
        raise ValueError(f"File '{p.name}' is empty (0 bytes).")
    if sample[:4] in _ZIP_MAGICS:
        return "openpyxl"
    if sample[:8] == _OLE2_MAGIC:
        return "xlrd"
    if sample[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "text"
    if b"\x00" in sample:
        raise ValueError(
            f"Unsupported or unrecognized file format for '{p.name}'. "
            "Please select a valid Excel (.xlsx/.xlsm/.xls) or CSV/TSV file."
        )
    return "text"


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin1", errors="replace")


def _read_text_tabular(path: Path, *, header=0, nrows: int | None = None, dtype=None) -> pd.DataFrame:
    text = _read_text_auto(path)
    if not text.strip():
        return pd.DataFrame()
    if header is not None:
        try:
            return pd.read_csv(io.StringIO(text), sep=None, engine="python", header=header, nrows=nrows, dtype=dtype)
        except (pd.errors.ParserError, csv.Error, ValueError):
            pass

    lines = text.splitlines()
    preview = "\n".join(line for line in lines[:20] if line.strip())
    delim = "\t" if "\t" in preview else ","
    if delim == ",":
        try:
            delim = csv.Sniffer().sniff(preview, delimiters="\t,;|").delimiter
        except csv.Error:
            delim = ","
    rows: list[list[str]] = []
    for row in csv.reader(lines, delimiter=delim):
        rows.append(row)
        if header is None and nrows is not None and len(rows) >= nrows:
            break
    if not rows:
        return pd.DataFrame()
    max_cols = max(len(r) for r in rows)
    padded = [r + [None] * (max_cols - len(r)) for r in rows]
    if header is None:
        return pd.DataFrame(padded, dtype=dtype if dtype is not None else object)
    hdr_idx = int(header)
    if hdr_idx >= len(padded):
        return pd.DataFrame()
    cols = _build_insight_column_names(padded[hdr_idx])
    data_rows = padded[hdr_idx + 1:]
    if nrows is not None:
        data_rows = data_rows[:nrows]
    df = pd.DataFrame(data_rows, columns=cols)
    return df.astype(dtype) if dtype is not None else df


def list_workbook_sheets(file_path) -> list[str]:
    """Return worksheet names for Excel workbooks, or a single sheet label for CSV/TSV/text files."""
    fmt = detect_tabular_format(file_path)
    if fmt == "text":
        return [Path(file_path).stem or "Data"]
    kwargs = {"engine": fmt} if fmt is not None else {}
    try:
        with pd.ExcelFile(file_path, **kwargs) as xf:
            return list(xf.sheet_names)
    except Exception as exc:
        raise ValueError(f"Could not open '{Path(file_path).name}': {exc}") from exc


def read_tabular_sheet(file_path, sheet_name=0, *, header=0, nrows: int | None = None, dtype=None) -> pd.DataFrame:
    """Read an Excel worksheet or text-based tabular export using detected container format."""
    fmt = detect_tabular_format(file_path)
    if fmt == "text":
        return _read_text_tabular(Path(file_path), header=header, nrows=nrows, dtype=dtype)
    kwargs: dict[str, object] = {"sheet_name": sheet_name, "header": header}
    if nrows is not None:
        kwargs["nrows"] = nrows
    if dtype is not None:
        kwargs["dtype"] = dtype
    if fmt is not None:
        kwargs["engine"] = fmt
    return pd.read_excel(file_path, **kwargs)


def _find_sn_col_index(column_names: list[str]) -> int | None:
    for idx, name in enumerate(column_names):
        norm = re.sub(r"[^a-z0-9]", "", str(name).casefold())
        if norm in {"serialnumber", "serialno", "serial", "sn", "unitid"}:
            return idx
    return None


def preview_insight_raw_rows(
    file_path,
    sheet_name,
    max_rows: int = 50,
    max_cols: int = 30,
) -> tuple[list[list[str]], int]:
    """Return preview rows (1-based row previews) and auto-detected 1-based header row."""
    raw = read_tabular_sheet(file_path, sheet_name=sheet_name, header=None, nrows=max_rows, dtype=object)
    rows: list[list[str]] = []
    suggested_row = 2
    found_sn = False
    col_limit = min(int(max_cols), raw.shape[1]) if raw.shape[1] else 0
    for r_idx in range(len(raw)):
        vals = [
            "" if pd.isna(v) else str(v).strip()
            for v in raw.iloc[r_idx, :col_limit].tolist()
        ]
        rows.append(vals)
        if not found_sn:
            joined = " ".join(v.casefold().replace("_", "").replace(" ", "") for v in vals)
            if any(tok in joined for tok in ("serialnumber", "serialno", "unitid")) or any(
                v.strip().casefold() in {"sn", "serial", "serialnumber", "serial number"} for v in vals
            ):
                suggested_row = r_idx + 1
                found_sn = True
    return rows, suggested_row


def _build_insight_column_names(header: list) -> list[str]:
    column_names = []
    seen_counts: dict[str, int] = {}
    for index, value in enumerate(header):
        if pd.isna(value) or not str(value).strip():
            base = f"Unnamed: {index}"
        else:
            base = str(value).strip()
        if base in seen_counts:
            seen_counts[base] += 1
            column_names.append(f"{base}.{seen_counts[base]}")
        else:
            seen_counts[base] = 0
            column_names.append(base)
    return column_names


def _extract_limits_from_raw(
    raw: pd.DataFrame,
    header_index: int,
    column_names: list[str],
) -> dict[str, dict[str, float]]:
    """Extract embedded Upper Limit / Lower Limit / Nominal / USL / LSL rows below header_index."""
    limits_by_col: dict[str, dict[str, float]] = {}
    sn_idx = _find_sn_col_index(column_names)
    check_idx = sn_idx if sn_idx is not None else 2
    marker_scan_cols = min(len(column_names), 25)

    for r_idx in range(header_index + 1, min(len(raw.index), header_index + 10)):
        row = raw.iloc[r_idx]
        sn_cell = row.iloc[check_idx] if len(row) > check_idx else None
        if pd.notna(sn_cell) and str(sn_cell).strip():
            continue
        kind = None
        for c_idx in range(marker_scan_cols):
            val = row.iloc[c_idx]
            if pd.isna(val):
                continue
            text = str(val).strip()
            if not text:
                continue
            if _LIMIT_MARKER_RE.match(text):
                low = text.casefold()
                if "upper limit" in low or low.startswith("usl"):
                    kind = "USL"
                elif "lower limit" in low or low.startswith("lsl"):
                    kind = "LSL"
                else:
                    kind = "Target"
                break
        if kind is None:
            continue
        for c_idx, col_name in enumerate(column_names):
            num = pd.to_numeric(row.iloc[c_idx], errors="coerce")
            if pd.notna(num) and math.isfinite(float(num)):
                limits_by_col.setdefault(col_name, {})[kind] = float(num)
    return limits_by_col


def extract_insight_raw_limits(file_path, sheet_name, header_row: int = 2) -> dict[str, dict[str, float]]:
    """Extract embedded Upper Limit / Lower Limit / Nominal rows below header_row."""
    raw = read_tabular_sheet(file_path, sheet_name=sheet_name, header=None, nrows=int(header_row) + 10, dtype=object)
    header_index = int(header_row) - 1
    if header_index < 0 or header_index >= len(raw.index):
        return {}
    column_names = _build_insight_column_names(raw.iloc[header_index].tolist())
    return _extract_limits_from_raw(raw, header_index, column_names)


def read_insight_raw_sheet(file_path, sheet_name, header_row=2, *, return_limits: bool = False):
    """Load cells as objects and use the user-selected 1-based Excel header row."""
    try:
        raw = read_tabular_sheet(file_path, sheet_name=sheet_name, header=None, dtype=object)
    except Exception as exc:
        raise ValueError(f"Could not read Insight Raw worksheet '{sheet_name}': {exc}") from exc

    if not isinstance(raw, pd.DataFrame):
        raise ValueError("Insight Raw worksheet did not produce a tabular result.")
    try:
        row_number = int(header_row)
    except (TypeError, ValueError) as exc:
        raise ValueError("Header row must be a whole-number Excel row index.") from exc
    if row_number < 1 or row_number > len(raw.index):
        raise ValueError(f"Header row {row_number} is outside the worksheet (1–{len(raw.index)}).")
    if raw.shape[1] < 3:
        raise ValueError("Insight Raw worksheet must have at least three columns (A-C).")

    header_index = row_number - 1
    header = raw.iloc[header_index].tolist()
    if all(pd.isna(value) or not str(value).strip() for value in header):
        raise ValueError(f"Insight Raw header row {row_number} is empty.")

    column_names = _build_insight_column_names(header)

    limits_by_col = _extract_limits_from_raw(raw, header_index, column_names) if return_limits else {}

    # Keep the selected row as column names; remove metadata/blank rows where SN (or Column C) is empty.
    data = raw.iloc[header_index + 1:].copy()
    sn_idx = _find_sn_col_index(column_names)
    filter_idx = sn_idx if sn_idx is not None else 2
    key_series = data.iloc[:, filter_idx]
    keep = key_series.notna() & key_series.astype(str).str.strip().ne("")
    data = data.loc[keep].copy()
    data.columns = column_names
    cleaned = data.reset_index(drop=True)
    for col in cleaned.columns:
        series = cleaned[col]
        if pd.api.types.is_bool_dtype(series) or pd.api.types.is_datetime64_any_dtype(series) or pd.api.types.is_numeric_dtype(series):
            continue
        non_null = series.dropna()
        if non_null.empty:
            continue
        s_str = non_null.astype(str).str.strip()
        non_empty = s_str[s_str != ""]
        if non_empty.empty:
            continue
        if any(
            (len(v) > 1 and v.startswith("0") and not v.startswith("0."))
            or (len(v) > 2 and v.startswith("-0") and not v.startswith("-0."))
            for v in non_empty.iloc[:200]
        ):
            continue
        parsed = pd.to_numeric(non_empty, errors="coerce")
        if parsed.notna().sum() / len(non_empty) >= 0.85 and parsed.notna().sum() > 0:
            cleaned[col] = pd.to_numeric(series, errors="coerce")
    if return_limits:
        return cleaned, limits_by_col
    return cleaned
