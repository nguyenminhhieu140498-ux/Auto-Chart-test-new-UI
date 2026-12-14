"""Raw-cell reader and header auto-detection for Fleet Data - Insight Raw workbooks."""
from __future__ import annotations

import math
import re
import pandas as pd

_LIMIT_ROW_PATTERN = re.compile(
    r"^\s*(usl|lsl|upper\s*limit|lower\s*limit|upper\s*spec|lower\s*spec|nominal|target)(?:\b|[\s(\[:_-])",
    re.IGNORECASE,
)


def preview_insight_raw_rows(
    file_path,
    sheet_name,
    max_rows: int = 50,
    max_cols: int = 30,
) -> tuple[list[list[str]], int]:
    """Return preview rows (1-based row previews) and auto-detected 1-based header row."""
    raw = pd.read_excel(file_path, sheet_name=sheet_name, header=None, nrows=max_rows, dtype=object)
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


def extract_insight_raw_limits(file_path, sheet_name, header_row: int = 2) -> dict[str, dict[str, float]]:
    """Extract embedded Upper Limit / Lower Limit / Nominal rows below header_row."""
    raw = pd.read_excel(file_path, sheet_name=sheet_name, header=None, nrows=int(header_row) + 10, dtype=object)
    header_index = int(header_row) - 1
    if header_index < 0 or header_index >= len(raw.index):
        return {}
    column_names = _build_insight_column_names(raw.iloc[header_index].tolist())
    limits_by_col: dict[str, dict[str, float]] = {}

    for r_idx in range(header_index + 1, min(len(raw.index), header_index + 10)):
        row = raw.iloc[r_idx]
        # Limit rows have blank Column C (SerialNumber) and a marker in Column A/B
        col_c = row.iloc[2] if len(row) > 2 else None
        if pd.notna(col_c) and str(col_c).strip():
            continue
        marker = " ".join(str(v).strip().casefold() for v in row.iloc[:3] if pd.notna(v))
        if "upper limit" in marker or marker.startswith("usl"):
            kind = "USL"
        elif "lower limit" in marker or marker.startswith("lsl"):
            kind = "LSL"
        elif "nominal" in marker or "target" in marker:
            kind = "Target"
        else:
            continue
        for c_idx, col_name in enumerate(column_names):
            num = pd.to_numeric(row.iloc[c_idx], errors="coerce")
            if pd.notna(num) and math.isfinite(float(num)):
                limits_by_col.setdefault(col_name, {})[kind] = float(num)
    return limits_by_col


def read_insight_raw_sheet(file_path, sheet_name, header_row=2, *, return_limits: bool = False):
    """Load cells as objects and use the user-selected 1-based Excel header row."""
    try:
        raw = pd.read_excel(file_path, sheet_name=sheet_name, header=None, dtype=object)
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

    sn_col_indices = [
        idx
        for idx, cname in enumerate(column_names)
        if str(cname).strip().casefold().replace("_", " ") in {"sn", "serial", "serial number", "serialnumber", "unit sn", "unit_sn"}
    ]

    limits_by_col: dict[str, dict[str, float]] = {}
    limit_row_indices: set[int] = set()
    for r_idx in range(header_index + 1, min(len(raw.index), header_index + 11)):
        row = raw.iloc[r_idx]
        if sn_col_indices and any(pd.notna(row.iloc[si]) and str(row.iloc[si]).strip() for si in sn_col_indices):
            continue
        kind = None
        for val in row.tolist():
            if pd.isna(val):
                continue
            text = str(val).strip()
            match = _LIMIT_ROW_PATTERN.match(text)
            if match:
                token = match.group(1).casefold()
                if "usl" in token or "upper" in token:
                    kind = "USL"
                elif "lsl" in token or "lower" in token:
                    kind = "LSL"
                else:
                    kind = "Target"
                break
        if kind is None:
            continue
        limit_row_indices.add(r_idx)
        if return_limits:
            for c_idx, col_name in enumerate(column_names):
                num = pd.to_numeric(row.iloc[c_idx], errors="coerce")
                if pd.notna(num) and math.isfinite(float(num)):
                    limits_by_col.setdefault(col_name, {})[kind] = float(num)

    # Keep the selected row as column names; drop limit rows and metadata/blank rows where Column C is empty.
    data = raw.iloc[header_index + 1:].copy()
    if limit_row_indices:
        data = data.drop(index=[idx for idx in limit_row_indices if idx in data.index])
    column_c = data.iloc[:, 2]
    keep = column_c.notna() & column_c.astype(str).str.strip().ne("")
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
