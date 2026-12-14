"""2-Part Build Matrix (BM) Excel parser for Table 1 (Summary/Notes) and Table 2 (Detailed BOM).

Supports Apple/OEM Build Matrix workbooks (e.g. FATP, CR, AJ, SMT sheets) with:
- Table 1: Horizontal config header row ("Configs") with summary/note attribute rows below it
  down to "Product Variants" (or right before Table 2).
- Table 2: Detailed BOM matrix starting at the "Component" (or "Ref Des") + "Vendor" header row,
  where vertically merged component blocks map (Component, Config) -> Vendor(s) for numeric qty > 0.
- Graceful fallback for legacy single-table Build Matrix files.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from insight_raw_reader import detect_tabular_format, list_workbook_sheets, read_tabular_sheet

_IGNORE_QTY_STRINGS = frozenset({"", "no stuff", "nostuff", "follow bom", "n/a", "na", "none", "-", "tbd"})
_IGNORE_VENDOR_STRINGS = frozenset({"", "none", "n/a", "na", "-"})


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    return str(val).strip()


def _is_positive_qty(val: Any) -> bool:
    """Return True if val represents a numeric quantity > 0."""
    if val is None or isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return not math.isnan(float(val)) and float(val) > 0
    s = _clean_str(val)
    if s.lower() in _IGNORE_QTY_STRINGS:
        return False
    try:
        num = float(s.replace(",", ""))
        return not math.isnan(num) and num > 0
    except ValueError:
        return False


def _resolve_sheet(wb: openpyxl.Workbook, sheet_name: str | None) -> tuple[Any, str]:
    names = list(wb.sheetnames)
    if not names:
        raise ValueError("Workbook contains no sheets.")
    if sheet_name and sheet_name in names:
        return wb[sheet_name], sheet_name
    target = wb.active.title if wb.active and wb.active.title in names else names[0]
    return wb[target], target


def _find_table1_markers(ws: Any) -> tuple[int | None, int | None, int | None]:
    """Locate (configs_row, configs_col, product_variants_row) in worksheet (1-based)."""
    configs_row: int | None = None
    configs_col: int | None = None
    pv_row: int | None = None

    for r in range(1, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            val = ws.cell(r, c).value
            if not isinstance(val, str):
                continue
            vl = val.strip().lower()
            if configs_row is None and vl == "configs":
                # Verify there is at least one non-empty cell to the right or below
                configs_row = r
                configs_col = c
                break
        if configs_row is not None:
            break

    if configs_row is not None and configs_col is not None:
        for r in range(configs_row + 1, ws.max_row + 1):
            val = ws.cell(r, configs_col).value
            if isinstance(val, str) and "product variant" in val.strip().lower():
                pv_row = r
                break

    return configs_row, configs_col, pv_row


def _find_table2_markers(ws: Any) -> tuple[int | None, int | None, int | None]:
    """Locate (header_row, component_col, vendor_col) for Table 2 (1-based)."""
    for r in range(1, ws.max_row + 1):
        comp_col: int | None = None
        for c in range(1, min(ws.max_column + 1, 6)):
            val = _clean_str(ws.cell(r, c).value).lower()
            if val in ("component", "ref des"):
                comp_col = c
                break
        if comp_col is None:
            continue
        vendor_col: int | None = None
        for c in range(comp_col + 1, min(ws.max_column + 1, 35)):
            val = _clean_str(ws.cell(r, c).value).lower()
            if val == "vendor":
                vendor_col = c
                break
        if vendor_col is not None:
            return r, comp_col, vendor_col
    return None, None, None


def _extract_t1_config_columns(ws: Any, configs_row: int, configs_col: int) -> list[tuple[int, str]]:
    """Return list of (col_idx, config_name) to the right of configs_col on configs_row."""
    cols: list[tuple[int, str]] = []
    seen: dict[str, int] = {}
    for c in range(configs_col + 1, ws.max_column + 1):
        name = _clean_str(ws.cell(configs_row, c).value)
        if not name:
            continue
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        cols.append((c, name))
    return cols


def _extract_t2_config_columns(
    ws: Any,
    t2_row: int,
    t1_configs: list[tuple[int, str]],
    vendor_col: int,
) -> list[tuple[int, str]]:
    """Determine (col_idx, config_name) in Table 2 header row."""
    if t1_configs:
        t1_by_col = {c: name for c, name in t1_configs}
        t1_by_name_cf = {" ".join(name.split()).casefold(): name for _, name in t1_configs}
        matched: list[tuple[int, str]] = []
        for c, name in t1_configs:
            cell_name = " ".join(_clean_str(ws.cell(t2_row, c).value).split()).casefold()
            if cell_name and cell_name == " ".join(name.split()).casefold():
                matched.append((c, name))
        if len(matched) == len(t1_configs):
            return matched
        # Fallback: scan row for matching names
        by_scan: list[tuple[int, str]] = []
        for c in range(vendor_col + 1, ws.max_column + 1):
            cell_raw = _clean_str(ws.cell(t2_row, c).value)
            cell_cf = " ".join(cell_raw.split()).casefold()
            if cell_cf in t1_by_name_cf:
                by_scan.append((c, t1_by_name_cf[cell_cf]))
            elif not cell_raw and c in t1_by_col:
                by_scan.append((c, t1_by_col[c]))
        if by_scan:
            return by_scan

    # Standalone Table 2 without Table 1: find headers after Notes / OEM Notes / Vendor
    start_c = vendor_col + 1
    for c in range(vendor_col + 1, ws.max_column + 1):
        h = _clean_str(ws.cell(t2_row, c).value).lower()
        if h in ("notes", "oem notes", "avail today", "demand", "left"):
            start_c = c + 1
    cols: list[tuple[int, str]] = []
    for c in range(start_c, ws.max_column + 1):
        name = _clean_str(ws.cell(t2_row, c).value)
        if name:
            cols.append((c, name))
    return cols


def _build_vertical_merge_map(ws: Any, comp_col: int, start_row: int) -> dict[int, str]:
    """Map every row inside a vertically merged comp_col range to its top-cell text."""
    merge_map: dict[int, str] = {}
    for m in ws.merged_cells.ranges:
        if m.min_col <= comp_col <= m.max_col and m.max_row >= start_row:
            if m.max_col - m.min_col <= 1 and m.max_row > m.min_row:
                top_val = _clean_str(ws.cell(m.min_row, m.min_col).value) or _clean_str(ws.cell(m.min_row, comp_col).value)
                if top_val:
                    for r in range(m.min_row, m.max_row + 1):
                        merge_map[r] = top_val
    return merge_map


def _horizontal_banner_rows(ws: Any, start_row: int, min_span: int = 5) -> set[int]:
    """Return row indices that have a wide horizontal merge (section banner)."""
    banners: set[int] = set()
    for m in ws.merged_cells.ranges:
        if m.min_row >= start_row and m.min_row == m.max_row and (m.max_col - m.min_col) >= min_span:
            banners.add(m.min_row)
    return banners


def get_bm_sheet_names(path: str) -> list[str]:
    """Return sheet names for an Excel workbook, or [] for CSV/TSV."""
    fmt = detect_tabular_format(path)
    if fmt == "text":
        return []
    if fmt == "openpyxl":
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()
    return list_workbook_sheets(path)


def detect_bm_structure(path: str, sheet_name: str | None = None) -> dict[str, Any]:
    """Inspect a Build Matrix file/sheet and report Table 1 & Table 2 structure."""
    if detect_tabular_format(path) != "openpyxl":
        return {
            "sheet_name": sheet_name or "",
            "sheet_names": [],
            "has_table1": False,
            "has_table2": False,
            "is_legacy": True,
            "table1_configs_row": None,
            "table1_configs_col": None,
            "table1_end_row": None,
            "table1_rows_count": 0,
            "table2_header_row": None,
            "table2_component_col": None,
            "table2_vendor_col": None,
            "table1_attributes": [],
            "table2_components": [],
            "configs": [],
            "config_names": [],
            "config_count": 0,
            "components": [],
            "component_count": 0,
            "summary": "Legacy single-table Build Matrix",
        }

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        names = list(wb.sheetnames)
        ws, resolved_sheet = _resolve_sheet(wb, sheet_name)
        t1_row, t1_col, pv_row = _find_table1_markers(ws)
        t2_row, t2_comp_col, t2_vendor_col = _find_table2_markers(ws)

        t1_configs = _extract_t1_config_columns(ws, t1_row, t1_col) if (t1_row and t1_col) else []
        t1_end: int | None = None
        t1_rows_count = 0
        t1_attributes: list[str] = []
        if t1_row is not None and t1_col is not None:
            end_candidates = [r for r in (pv_row, t2_row) if r is not None and r > t1_row]
            t1_end = min(end_candidates) - 1 if end_candidates else ws.max_row
            for r in range(t1_row + 1, t1_end + 1):
                if any(_clean_str(ws.cell(r, c).value) for c in [t1_col] + [cc for cc, _ in t1_configs]):
                    t1_rows_count += 1
                    lbl = _clean_str(ws.cell(r, t1_col).value) or f"Row_{r}"
                    t1_attributes.append(lbl)

        t2_configs: list[tuple[int, str]] = []
        components: list[str] = []
        if t2_row is not None and t2_comp_col is not None and t2_vendor_col is not None:
            t2_configs = _extract_t2_config_columns(ws, t2_row, t1_configs, t2_vendor_col)
            merge_map = _build_vertical_merge_map(ws, t2_comp_col, t2_row + 1)
            banners = _horizontal_banner_rows(ws, t2_row + 1)
            seen_comp: set[str] = set()
            current_comp = ""
            for r in range(t2_row + 1, ws.max_row + 1):
                if r in banners:
                    current_comp = ""
                    continue
                vendor = _clean_str(ws.cell(r, t2_vendor_col).value)
                has_qty = any(_is_positive_qty(ws.cell(r, cc).value) for cc, _ in t2_configs)
                if not vendor and not has_qty:
                    current_comp = ""
                    continue
                comp = merge_map.get(r) or _clean_str(ws.cell(r, t2_comp_col).value) or current_comp
                if comp:
                    current_comp = comp
                    if comp not in seen_comp:
                        seen_comp.add(comp)
                        components.append(comp)

        has_t1 = bool(t1_configs and t1_rows_count > 0)
        has_t2 = bool(t2_row is not None and t2_configs and components)
        is_legacy = not has_t1 and not has_t2
        cfg_names = [n for _, n in (t1_configs or t2_configs)]

        parts: list[str] = [f"Sheet '{resolved_sheet}'"]
        if has_t1:
            parts.append(f"Table 1: {t1_rows_count} attr rows × {len(t1_configs)} configs")
        if has_t2:
            parts.append(f"Table 2: {len(components)} components × {len(t2_configs)} configs")
        if is_legacy:
            parts.append("Legacy single-table format")

        return {
            "sheet_name": resolved_sheet,
            "sheet_names": names,
            "has_table1": has_t1,
            "has_table2": has_t2,
            "is_legacy": is_legacy,
            "table1_configs_row": t1_row,
            "table1_configs_col": t1_col,
            "table1_end_row": t1_end,
            "table1_rows_count": t1_rows_count,
            "table2_header_row": t2_row,
            "table2_component_col": t2_comp_col,
            "table2_vendor_col": t2_vendor_col,
            "table1_attributes": t1_attributes,
            "table2_components": components,
            "configs": cfg_names,
            "config_names": cfg_names,
            "config_count": len(cfg_names),
            "components": components,
            "component_count": len(components),
            "summary": " | ".join(parts),
        }
    finally:
        wb.close()


def _legacy_fallback(path: str, sheet_name: str | None = None) -> tuple[pd.DataFrame, str, dict[str, Any]]:
    """Fallback parser for legacy single-table Build Matrix files."""
    p = Path(path)
    fmt = detect_tabular_format(path)
    if fmt in ("openpyxl", "xlrd"):
        df = read_tabular_sheet(path, sheet_name=sheet_name or 0)
    elif p.suffix.lower() == ".tsv":
        df = pd.read_csv(path, sep="\t")
    elif fmt == "text":
        df = read_tabular_sheet(path, sheet_name=sheet_name or 0)
    else:
        df = pd.read_csv(path)
    df = df.dropna(how="all").reset_index(drop=True)
    df.columns = [str(c).strip() for c in df.columns]
    config_col = ""
    for c in df.columns:
        if "config" in c.lower():
            config_col = c
            break
    if not config_col and len(df.columns) > 0:
        config_col = str(df.columns[0])
    meta = {
        "mode": "legacy",
        "sheet_name": sheet_name or "",
        "config_count": len(df),
        "attribute_count": max(0, len(df.columns) - 1),
        "is_legacy": True,
    }
    return df, config_col, meta


def parse_build_matrix_table1(path: str, sheet_name: str | None = None) -> tuple[pd.DataFrame, str, dict[str, Any]]:
    """Parse Table 1 (Summary / Notes) from a 2-part Build Matrix sheet.

    Finds the "Configs" row (case-insensitive) and extracts config columns to the right,
    taking all rows below "Configs" down to "Product Variants" (or right before Table 2).
    Keeps ALL rows that have ANY non-empty cell anywhere across the row (even if early
    config columns are blank).
    """
    p = Path(path)
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        return _legacy_fallback(path, sheet_name)

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        ws, resolved_sheet = _resolve_sheet(wb, sheet_name)
        t1_row, t1_col, pv_row = _find_table1_markers(ws)
        t2_row, _, _ = _find_table2_markers(ws)
        if t1_row is None or t1_col is None:
            return _legacy_fallback(path, sheet_name)

        t1_configs = _extract_t1_config_columns(ws, t1_row, t1_col)
        if not t1_configs:
            return _legacy_fallback(path, sheet_name)

        end_candidates = [r for r in (pv_row, t2_row) if r is not None and r > t1_row]
        t1_end = min(end_candidates) - 1 if end_candidates else ws.max_row

        # Build records per config
        records: list[dict[str, Any]] = [{"Config": cfg_name} for _, cfg_name in t1_configs]
        seen_attr: dict[str, int] = {}
        attr_names: list[str] = []

        for r in range(t1_row + 1, t1_end + 1):
            label = _clean_str(ws.cell(r, t1_col).value)
            row_vals = [_clean_str(ws.cell(r, cc).value) for cc, _ in t1_configs]
            # Item 7: keep row if ANY cell across the row (label or any config col) is non-empty
            if not label and not any(row_vals):
                continue
            if not label:
                label = f"Row_{r}"
            if label in seen_attr:
                seen_attr[label] += 1
                col_label = f"{label} ({seen_attr[label]})"
            else:
                seen_attr[label] = 1
                col_label = label
            attr_names.append(col_label)
            for idx, val in enumerate(row_vals):
                records[idx][col_label] = val

        df = pd.DataFrame(records)
        if "Config" in df.columns:
            cols = ["Config"] + [c for c in df.columns if c != "Config"]
            df = df[cols]

        meta = {
            "mode": "table1",
            "sheet_name": resolved_sheet,
            "config_count": len(df),
            "attribute_count": len(attr_names),
            "attributes": attr_names,
            "is_legacy": False,
        }
        return df, "Config", meta
    finally:
        wb.close()


def parse_build_matrix_table2(path: str, sheet_name: str | None = None) -> tuple[pd.DataFrame, str, dict[str, Any]]:
    """Parse Table 2 (Detailed BOM: Component -> Vendor) from a 2-part Build Matrix sheet.

    Locates the "Component" (or "Ref Des") + "Vendor" header row, skips section banners,
    forward-fills vertically merged Component names, and for each (Component, Config) collects
    every Vendor where the config cell is numeric > 0 (ignoring blank, 0, "No stuff", "FOLLOW BOM").
    Multiple vendors per (Component, Config) are deduplicated preserving order and joined with " | ".
    """
    p = Path(path)
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        return _legacy_fallback(path, sheet_name)

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        ws, resolved_sheet = _resolve_sheet(wb, sheet_name)
        t1_row, t1_col, _ = _find_table1_markers(ws)
        t1_configs = _extract_t1_config_columns(ws, t1_row, t1_col) if (t1_row and t1_col) else []

        t2_row, comp_col, vendor_col = _find_table2_markers(ws)
        if t2_row is None or comp_col is None or vendor_col is None:
            df, cfg_col, meta = parse_build_matrix_table1(path, sheet_name)
            meta["fallback_to_table1"] = True
            return df, cfg_col, meta

        t2_configs = _extract_t2_config_columns(ws, t2_row, t1_configs, vendor_col)
        if not t2_configs:
            df, cfg_col, meta = parse_build_matrix_table1(path, sheet_name)
            meta["fallback_to_table1"] = True
            return df, cfg_col, meta

        merge_map = _build_vertical_merge_map(ws, comp_col, t2_row + 1)
        banners = _horizontal_banner_rows(ws, t2_row + 1)

        # Ordered list of components and (component, config_idx) -> list[vendor]
        components: list[str] = []
        seen_comps: set[str] = set()
        comp_cfg_vendors: dict[tuple[str, int], list[str]] = {}
        current_comp = ""

        for r in range(t2_row + 1, ws.max_row + 1):
            if r in banners:
                current_comp = ""
                continue

            vendor = _clean_str(ws.cell(r, vendor_col).value)
            qty_hits = [idx for idx, (cc, _) in enumerate(t2_configs) if _is_positive_qty(ws.cell(r, cc).value)]

            if not vendor and not qty_hits:
                current_comp = ""
                continue

            comp = merge_map.get(r) or _clean_str(ws.cell(r, comp_col).value) or current_comp
            if not comp:
                continue
            current_comp = comp
            if comp not in seen_comps:
                seen_comps.add(comp)
                components.append(comp)

            if vendor.lower() in _IGNORE_VENDOR_STRINGS:
                continue

            for idx in qty_hits:
                key = (comp, idx)
                vlist = comp_cfg_vendors.setdefault(key, [])
                if vendor not in vlist:
                    vlist.append(vendor)

        records: list[dict[str, Any]] = []
        for idx, (_, cfg_name) in enumerate(t2_configs):
            row_dict: dict[str, Any] = {"Config": cfg_name}
            for comp in components:
                vendors = comp_cfg_vendors.get((comp, idx), [])
                row_dict[comp] = " | ".join(vendors)
            records.append(row_dict)

        df = pd.DataFrame(records)
        if "Config" in df.columns:
            cols = ["Config"] + [c for c in df.columns if c != "Config"]
            df = df[cols]

        meta = {
            "mode": "table2",
            "sheet_name": resolved_sheet,
            "config_count": len(df),
            "component_count": len(components),
            "components": components,
            "is_legacy": False,
        }
        return df, "Config", meta
    finally:
        wb.close()
