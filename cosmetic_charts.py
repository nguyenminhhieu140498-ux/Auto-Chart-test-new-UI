"""Core analytics, spec validation, high-DPI charting, and reporting for Cosmetic Data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator, MultipleLocator
import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as XLImage
from PIL import Image as PILImage

from deduplication_fix import deduplicate_units
from i18n import DEFAULT_LANGUAGE, tr
from insight_raw_reader import extract_insight_raw_limits, read_insight_raw_sheet, read_tabular_sheet
from version import APP_AUTHOR, APP_DISPLAY_TITLE, APP_NAME, APP_VERSION_TAG

CHART_TYPES = [
    "Multi-Line Trend Chart",
    "Vendor Comparison Chart",
    "Average Trend Chart",
    "Box Plot by Vendor",
    "Histogram",
    "Scatter Plot",
    "Control/SPC Chart",
]

KEY_HINTS = (
    "serial number",
    "serial_number",
    "serialnumber",
    "unit id",
    "unit_id",
    "unitid",
    "serial",
    "sn",
    "pal_sn111",
    "pal_sn",
    "fg_sn",
    "unit_sn",
)
GROUP_HINTS = ("vendor", "supplier", "manufacturer", "maker")
SPEC_COLUMNS = ["Start Point", "End Point", "USL", "Target", "LSL"]

_LIMIT_ROW_PATTERN = re.compile(
    r"^(usl|lsl|upper\s*limit|lower\s*limit|nominal|target)(\s*\([^)]*\)|\s*-+>)?$",
    re.IGNORECASE,
)
_INSIGHT_META_ROW_PATTERN = re.compile(
    r"^(display\s*name|pdca\s*priority|measurement\s*unit)(\s*-+>)?$",
    re.IGNORECASE,
)
_LAST_FONT_LANG: str | None = None
_INSTALLED_FONTS: set[str] | None = None


@dataclass
class ChartStyleOptions:
    """Interactive JMP-style chart appearance, axis, caption, highlight, and theme settings."""
    y_min: float | None = None
    y_max: float | None = None
    y_major_step: float | None = None
    y_minor_ticks: int = 0
    x_min: float | None = None
    x_max: float | None = None
    pass_color: str = "#3b82f6"
    fail_color: str = "#dc2626"
    highlight_color: str = "#f59e0b"
    mean_color: str = "#2563eb"
    line_width: float = 0.85
    caption_stats: tuple[str, ...] = ()
    mean_decimals: int = 2
    highlighted_unit: str | None = None
    highlighted_units: tuple[str, ...] = ()
    selected_fail_sns: tuple[str, ...] = ()
    theme: str = "light"


_MULTI_HIGHLIGHT_PALETTE = ("#f59e0b", "#10b981", "#ec4899", "#8b5cf6", "#06b6d4", "#eab308", "#f97316", "#14b8a6")


def _active_highlight_set(opts: ChartStyleOptions | None) -> list[str]:
    """Return ordered list of active highlighted SNs (supporting both single and multi-SN)."""
    if opts is None:
        return []
    seen: set[str] = set()
    res: list[str] = []
    for raw in (*(opts.highlighted_units or ()), opts.highlighted_unit or ""):
        s = str(raw).strip()
        if s and s not in seen:
            seen.add(s)
            res.append(s)
    return res


def _highlight_color_for_sn(sn: str, hl_list: list[str], opts: ChartStyleOptions) -> str:
    if len(hl_list) <= 1:
        return opts.highlight_color
    try:
        idx = hl_list.index(sn)
    except ValueError:
        idx = 0
    return opts.highlight_color if idx == 0 else _MULTI_HIGHLIGHT_PALETTE[idx % len(_MULTI_HIGHLIGHT_PALETTE)]


def _finite_1d(array) -> np.ndarray:
    arr = np.asarray(array, dtype=float)
    return arr[np.isfinite(arr)]


def _finite_col_means(values_or_arr) -> np.ndarray:
    arr = np.asarray(values_or_arr, dtype=float)
    if arr.ndim == 1:
        fin = arr[np.isfinite(arr)]
        return np.array([float(np.mean(fin)) if fin.size else np.nan], dtype=float)
    if arr.shape[0] == 0:
        return np.full(arr.shape[1], np.nan, dtype=float)
    out = np.full(arr.shape[1], np.nan, dtype=float)
    for j in range(arr.shape[1]):
        col = arr[:, j]
        fin = col[np.isfinite(col)]
        if fin.size:
            out[j] = float(np.mean(fin))
    return out


def _has_caption_box(opts: ChartStyleOptions | None) -> bool:
    if opts is None or not opts.caption_stats:
        return False
    return any(s != "Per Factor" for s in opts.caption_stats)


def _panel_title_pad(opts: ChartStyleOptions | None, default_pad: float = 10.0) -> float:
    return max(22.0, default_pad + 12.0) if _has_caption_box(opts) else default_pad


def _per_factor_strip_bottom(n_rows: int, n_pts: int, n_cols_grid: int = 1, decimals: int = 2) -> float:
    if n_rows <= 0:
        return 1.0
    dec = max(0, min(6, int(decimals)))
    dense = (n_pts * (dec + 3)) > (75 / max(1.0, n_cols_grid * 0.85))
    row_step = (0.105 if n_rows <= 2 else min(0.095, 0.28 / n_rows)) if dense else (0.048 if n_rows <= 3 else min(0.045, 0.16 / n_rows))
    extra = 0.14 if dense else 0.07
    return max(0.25, 0.985 - (n_rows - 1) * row_step - extra)


def _draw_top_per_factor_means(
    ax,
    x_positions: np.ndarray,
    series_rows: list[tuple[str, np.ndarray, str]],
    *,
    tc: dict[str, str],
    n_cols_grid: int = 1,
    locked_y: bool = False,
    decimals: int = 2,
) -> None:
    """Render all per-X-point mean values in a clean non-overlapping strip above the plot area."""
    if not series_rows or len(x_positions) == 0:
        return
    n_pts = len(x_positions)
    n_rows = len(series_rows)
    dec = max(0, min(6, int(decimals)))
    est_chars = dec + 3
    dense = (n_pts * est_chars) > (75 / max(1.0, n_cols_grid * 0.85))

    if not locked_y:
        y_lo, y_hi = ax.get_ylim()
        y_span = max(1e-9, y_hi - y_lo)
        if dense:
            ax.set_ylim(y_lo, y_hi + y_span * (0.125 * n_rows + 0.06))
        else:
            ax.set_ylim(y_lo, y_hi + y_span * (0.068 * n_rows + 0.045))

    if dense:
        base_fs = 6.2 if n_pts <= 35 else (5.6 if n_pts <= 55 else 5.2)
        if n_cols_grid >= 2:
            base_fs = max(4.8, base_fs - 0.5)
        row_step = 0.105 if n_rows <= 2 else min(0.095, 0.28 / n_rows)
        rot = 90
    else:
        base_fs = 7.4 if n_pts <= 18 else (6.5 if n_pts <= 30 else 5.7)
        if n_cols_grid >= 2:
            base_fs = max(5.2, base_fs - 0.7)
        row_step = 0.048 if n_rows <= 3 else min(0.045, 0.16 / n_rows)
        rot = 0

    x_trans = ax.get_xaxis_transform()  # x in data coords, y in axes [0..1]

    for r_idx, (row_lbl, means, color_hex) in enumerate(series_rows):
        y_ax = 0.985 - r_idx * row_step
        for i in range(n_pts):
            val = means[i] if i < len(means) else np.nan
            if np.isfinite(val):
                ax.text(
                    float(x_positions[i]),
                    y_ax,
                    f"{val:.{dec}f}",
                    transform=x_trans,
                    ha="center",
                    va="top",
                    rotation=rot,
                    fontsize=base_fs,
                    fontweight="bold",
                    color=color_hex,
                    zorder=9,
                    clip_on=False,
                )
        if row_lbl:
            ax.text(
                1.006,
                y_ax,
                row_lbl,
                transform=ax.transAxes,
                ha="left",
                va="top",
                fontsize=base_fs + 0.3,
                fontweight="bold",
                color=color_hex,
                zorder=9,
                clip_on=False,
            )


def _theme_colors(theme: str = "light") -> dict[str, str]:
    if str(theme).lower() == "dark":
        return {
            "fig_bg": "#0f172a",
            "ax_bg": "#1e293b",
            "text": "#f1f5f9",
            "muted": "#94a3b8",
            "grid": "#334155",
            "spine": "#475569",
            "legend_bg": "#1e293b",
            "legend_edge": "#475569",
            "caption_bg": "#0f172a",
            "caption_edge": "#475569",
        }
    return {
        "fig_bg": "#ffffff",
        "ax_bg": "#ffffff",
        "text": "#111827",
        "muted": "#374151",
        "grid": "#e5e7eb",
        "spine": "#4b5563",
        "legend_bg": "#ffffff",
        "legend_edge": "#cbd5e1",
        "caption_bg": "#f8fafc",
        "caption_edge": "#cbd5e1",
    }


def _apply_axis_style(
    ax,
    style_opts: ChartStyleOptions | None,
    *,
    panel_values: np.ndarray | None = None,
    panel_fail_count: int | None = None,
    panel_total: int | None = None,
    apply_limits: bool = True,
) -> None:
    """Apply JMP-style axis limits, tick increments, minor ticks, theme colors, and Caption Box."""
    opts = style_opts or ChartStyleOptions()
    tc = _theme_colors(opts.theme)
    ax.set_facecolor(tc["ax_bg"])
    ax.tick_params(axis="both", colors=tc["muted"], which="both")
    for spine_name in ("top", "bottom", "left", "right"):
        if spine_name in ax.spines:
            ax.spines[spine_name].set_visible(True)
            ax.spines[spine_name].set_color(tc["spine"])
            ax.spines[spine_name].set_linewidth(0.85)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color=tc["grid"], alpha=0.35 if opts.theme == "dark" else 0.85, linewidth=0.65)
    ax.xaxis.grid(False)

    if apply_limits:
        if opts.y_min is not None or opts.y_max is not None:
            cur_lo, cur_hi = ax.get_ylim()
            ax.set_ylim(
                opts.y_min if opts.y_min is not None else cur_lo,
                opts.y_max if opts.y_max is not None else cur_hi,
            )
        if opts.x_min is not None or opts.x_max is not None:
            cur_xlo, cur_xhi = ax.get_xlim()
            ax.set_xlim(
                opts.x_min if opts.x_min is not None else cur_xlo,
                opts.x_max if opts.x_max is not None else cur_xhi,
            )

    if opts.y_major_step is not None and opts.y_major_step > 0:
        ax.yaxis.set_major_locator(MultipleLocator(opts.y_major_step))
    if opts.y_minor_ticks and opts.y_minor_ticks > 0:
        ax.yaxis.set_minor_locator(AutoMinorLocator(int(opts.y_minor_ticks) + 1))
        ax.tick_params(axis="y", which="minor", length=3, color=tc["muted"])

    if opts.caption_stats and panel_values is not None:
        arr = np.asarray(panel_values, dtype=float)
        arr = arr[np.isfinite(arr)]
        parts: list[str] = []
        for stat in opts.caption_stats:
            if stat == "Per Factor":
                continue
            if stat == "Mean":
                parts.append(f"Mean: {np.mean(arr):.4g}" if arr.size else "Mean: —")
            elif stat == "N":
                n_val = panel_total if panel_total is not None else int(arr.size)
                parts.append(f"N: {n_val}")
            elif stat == "Std Dev":
                sd = float(np.std(arr, ddof=1)) if arr.size > 1 else (0.0 if arr.size == 1 else np.nan)
                parts.append(f"SD: {sd:.4g}" if np.isfinite(sd) else "SD: —")
            elif stat == "Min":
                parts.append(f"Min: {np.min(arr):.4g}" if arr.size else "Min: —")
            elif stat == "Max":
                parts.append(f"Max: {np.max(arr):.4g}" if arr.size else "Max: —")
            elif stat == "Fail %":
                tot = panel_total if panel_total is not None else int(arr.size)
                fc = panel_fail_count or 0
                pct = (fc / tot * 100.0) if tot else 0.0
                parts.append(f"Fail: {pct:.1f}%")
        if parts:
            ax.text(
                0.005, 1.012, "   |   ".join(parts),
                transform=ax.transAxes,
                ha="left", va="bottom",
                fontsize=7.3,
                fontweight="bold",
                color=tc["text"],
                zorder=9,
                bbox=dict(
                    boxstyle="round,pad=0.20",
                    facecolor=tc["caption_bg"],
                    edgecolor=tc["caption_edge"],
                    alpha=0.95,
                    linewidth=0.7,
                ),
            )


def _resolve_facet_grid(
    data: pd.DataFrame,
    vendor_column: str,
    facet_column: str,
    vendor_values: list[str] | None,
    facet_values: list[str] | None,
    lang: str = DEFAULT_LANGUAGE,
) -> dict:
    """Resolve flexible 0D, 1D (row-only / col-only / same-field), or 2D (vendor x facet) panel layout.

    Returns dict with:
      - mode: "2d" | "1d_vendor" | "1d_facet" | "single"
      - panels: list of dicts {row, col, mask, title, vendor, facet}
      - n_rows: int
      - n_cols: int
      - subtitle: str
    """
    has_v = bool(vendor_column and vendor_column in data.columns)
    has_f = bool(facet_column and facet_column in data.columns)
    same_field = has_v and has_f and vendor_column == facet_column

    if same_field:
        series = _group_labels(data, vendor_column)
        if vendor_values is not None and facet_values is not None:
            inter = [v for v in vendor_values if v in set(facet_values)]
            vals = inter if inter else list(dict.fromkeys([*vendor_values, *facet_values]))
        elif vendor_values is not None:
            vals = list(vendor_values)
        elif facet_values is not None:
            vals = list(facet_values)
        else:
            vals = [x for x in series.unique() if x != "(blank)"]
        vals = vals[:16] or ["(no selected values)"]
        n_cols = min(4, len(vals)) if len(vals) > 1 else 1
        n_rows = int(np.ceil(len(vals) / n_cols))
        panels = []
        for idx, val in enumerate(vals):
            r, c = divmod(idx, n_cols)
            panels.append({
                "row": r,
                "col": c,
                "mask": series.eq(val),
                "title": f"{vendor_column}: {val}",
                "vendor": val,
                "facet": val,
            })
        return {"mode": "1d_vendor", "panels": panels, "n_rows": n_rows, "n_cols": n_cols, "subtitle": vendor_column}

    if has_v and has_f:
        v_series = _group_labels(data, vendor_column)
        f_series = _group_labels(data, facet_column)
        vendors = list(vendor_values) if vendor_values is not None else [x for x in v_series.unique() if x != "(blank)"]
        facets = list(facet_values) if facet_values is not None else [x for x in f_series.unique() if x != "(blank)"]
        vendors = vendors[:8] or ["(no selected vendors)"]
        facets = facets[:8] or ["(no selected breakdowns)"]
        panels = []
        for r, facet in enumerate(facets):
            for c, vendor in enumerate(vendors):
                panels.append({
                    "row": r,
                    "col": c,
                    "mask": v_series.eq(vendor) & f_series.eq(facet),
                    "title": f"{vendor_column}: {vendor} | {facet_column}: {facet}",
                    "vendor": vendor,
                    "facet": facet,
                })
        return {"mode": "2d", "panels": panels, "n_rows": len(facets), "n_cols": len(vendors), "subtitle": f"{vendor_column} × {facet_column}"}

    if has_v or has_f:
        col_name = vendor_column if has_v else facet_column
        sel_vals = vendor_values if has_v else facet_values
        series = _group_labels(data, col_name)
        vals = list(sel_vals) if sel_vals is not None else [x for x in series.unique() if x != "(blank)"]
        vals = vals[:16] or ["(no selected values)"]
        n_cols = min(4, len(vals)) if len(vals) > 1 else 1
        n_rows = int(np.ceil(len(vals) / n_cols))
        panels = []
        for idx, val in enumerate(vals):
            r, c = divmod(idx, n_cols)
            panels.append({
                "row": r,
                "col": c,
                "mask": series.eq(val),
                "title": f"{col_name}: {val}",
                "vendor": val if has_v else tr("all_units", lang),
                "facet": val if has_f else tr("all_units", lang),
            })
        return {
            "mode": "1d_vendor" if has_v else "1d_facet",
            "panels": panels,
            "n_rows": n_rows,
            "n_cols": n_cols,
            "subtitle": col_name,
        }

    # Neither vendor nor facet selected -> single panel with all units
    return {
        "mode": "single",
        "panels": [{
            "row": 0,
            "col": 0,
            "mask": pd.Series(True, index=data.index),
            "title": tr("all_units", lang),
            "vendor": tr("all_units", lang),
            "facet": tr("all_units", lang),
        }],
        "n_rows": 1,
        "n_cols": 1,
        "subtitle": tr("all_units", lang),
    }


def configure_matplotlib_fonts(lang: str = DEFAULT_LANGUAGE) -> list[str]:
    """Configure cross-platform CJK/Vietnamese/Latin fonts with zero missing glyphs."""
    global _LAST_FONT_LANG, _INSTALLED_FONTS
    if _LAST_FONT_LANG == lang:
        return list(plt.rcParams.get("font.sans-serif", []))
    if _INSTALLED_FONTS is None:
        _INSTALLED_FONTS = {f.name for f in fm.fontManager.ttflist}
    if lang == "zh":
        preferred = [
            "Hiragino Sans GB",
            "Microsoft YaHei",
            "PingFang SC",
            "Arial Unicode MS",
            "Noto Sans CJK SC",
            "Source Han Sans SC",
            "SimHei",
            "STHeiti",
            "DejaVu Sans",
            "Arial",
        ]
    else:
        preferred = [
            "DejaVu Sans",
            "Arial Unicode MS",
            "Segoe UI",
            "Helvetica Neue",
            "Hiragino Sans GB",
            "Microsoft YaHei",
            "PingFang SC",
            "Arial",
        ]
    available = [name for name in preferred if name in _INSTALLED_FONTS]
    if "DejaVu Sans" not in available:
        available.append("DejaVu Sans")
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = available
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["axes.edgecolor"] = "#4b5563"
    plt.rcParams["axes.linewidth"] = 0.85
    plt.rcParams["grid.color"] = "#e5e7eb"
    plt.rcParams["grid.linestyle"] = "-"
    _LAST_FONT_LANG = lang
    return available


configure_matplotlib_fonts()


def _norm_name(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def _norm_key(value) -> str:
    if pd.isna(value):
        return ""
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"\.0+$", "", str(value).strip().upper()))


def _is_sn_like_column(col_name: str) -> bool:
    norm = _norm_name(col_name)
    if not norm or "count" in norm or "compsn" in norm or "comp" in norm:
        return False
    if norm in {"sn", "serial", "serialno", "serialnumber", "unitid", "unitnumber", "palsn", "palsn111", "fgsn", "unitsn"}:
        return True
    if "serialnumber" in norm or norm.endswith("sn") or norm.startswith("palsn"):
        return True
    return False


def detect_key_column(data: pd.DataFrame | None) -> str | None:
    if data is None or data.empty:
        return None
    normalized = {_norm_name(c): str(c) for c in data.columns}
    for hint in KEY_HINTS:
        norm_hint = _norm_name(hint)
        if norm_hint in normalized:
            return normalized[norm_hint]
    for col in data.columns:
        if _is_sn_like_column(str(col)):
            return str(col)
    return None


def detect_best_mapping_key(
    unit_data: pd.DataFrame | None,
    unit_key: str | None,
    mapping_data: pd.DataFrame | None,
) -> str | None:
    """Choose the mapping SN column with highest overlap against loaded unit SNs."""
    if mapping_data is None or mapping_data.empty:
        return None
    fallback = detect_key_column(mapping_data)
    if unit_data is None or unit_data.empty or not unit_key or unit_key not in unit_data:
        return fallback

    sample_units = {
        _norm_key(v)
        for v in unit_data[unit_key].dropna().head(250)
        if _norm_key(v)
    }
    if not sample_units:
        return fallback

    candidates = [str(c) for c in mapping_data.columns if _is_sn_like_column(str(c))]
    if not candidates:
        candidates = [str(c) for c in mapping_data.columns[:10]]

    best_col = fallback
    best_hits = 0
    for col in candidates:
        series = mapping_data[col].dropna()
        if series.empty:
            continue
        col_keys = {_norm_key(v) for v in series.head(5000)}
        hits = len(sample_units & col_keys)
        if hits > best_hits:
            best_hits = hits
            best_col = col
    return best_col


def detect_group_column(data: pd.DataFrame | None) -> str | None:
    if data is None:
        return None
    return next((str(c) for c in data.columns if any(h in _norm_name(c) for h in GROUP_HINTS)), None)


def numeric_columns(data: pd.DataFrame) -> list[str]:
    result = []
    for c in data.columns:
        series = data[c]
        if pd.api.types.is_numeric_dtype(series):
            if series.notna().any():
                result.append(str(c))
        else:
            non_null = series.dropna()
            if non_null.empty:
                continue
            parsed = pd.to_numeric(non_null, errors="coerce")
            n_ok = int(parsed.notna().sum())
            if n_ok > 0 and n_ok >= max(1, int(0.5 * len(non_null))):
                result.append(str(c))
    return result


def extract_pe_limit_rows(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, dict[str, float]], int]:
    """Identify and separate pure USL/LSL metadata rows embedded at the top of PE sheets.

    Returns (cleaned_frame, limits_by_col, skipped_row_count).
    Ordinary blank-SN data rows without USL/LSL markers are preserved untouched.
    """
    if frame is None or frame.empty:
        return frame, {}, 0

    key_col = detect_key_column(frame)
    scan_limit = min(10, len(frame))
    limit_row_indices: list[int] = []
    limits_by_col: dict[str, dict[str, float]] = {}

    for pos in range(scan_limit):
        row = frame.iloc[pos]
        if key_col and pd.notna(row[key_col]) and str(row[key_col]).strip():
            continue
        kind = None
        is_meta_only = False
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
            if _INSIGHT_META_ROW_PATTERN.match(text):
                is_meta_only = True
                break
        if kind is not None:
            limit_row_indices.append(pos)
            for col in frame.columns:
                num = pd.to_numeric(row[col], errors="coerce")
                if pd.notna(num) and np.isfinite(float(num)):
                    limits_by_col.setdefault(str(col), {})[kind] = float(num)
        elif is_meta_only:
            limit_row_indices.append(pos)

    if not limit_row_indices:
        return frame, {}, 0

    drop_labels = frame.index[limit_row_indices]
    cleaned = frame.drop(index=drop_labels).reset_index(drop=True)
    return cleaned, limits_by_col, len(limit_row_indices)


def build_spec_rows_from_sheet_limits(
    columns: list[str],
    limits_by_col: dict[str, dict[str, float]],
) -> list[dict]:
    """Group contiguous selected columns sharing identical USL/Target/LSL into Multi-Spec rows."""
    if not columns or not limits_by_col:
        return []
    grouped: list[dict] = []
    current = None
    for col in columns:
        entry = limits_by_col.get(col)
        if not entry:
            current = None
            continue
        usl = entry.get("USL")
        target = entry.get("Target")
        lsl = entry.get("LSL")
        if usl is None and lsl is None and target is None:
            current = None
            continue
        # Skip degenerate/placeholder limits (e.g. USL=0, LSL=0 in Apple PE/Insight exports)
        if usl is not None and lsl is not None and usl <= lsl:
            current = None
            continue
        sig = (usl, target, lsl)
        if current is not None and current["_sig"] == sig:
            current["End Point"] = col
        else:
            current = {
                "Start Point": col,
                "End Point": col,
                "USL": "" if usl is None else f"{usl:g}",
                "Target": "" if target is None else f"{target:g}",
                "LSL": "" if lsl is None else f"{lsl:g}",
                "_sig": sig,
            }
            grouped.append(current)
    for item in grouped:
        item.pop("_sig", None)
    return grouped


def read_measurement_sheet(path, sheet_name, *, return_limits: bool = False):
    """Keep normal row-1 headers; otherwise locate raw header using SN column or column C in rows 1-10."""
    standard = read_tabular_sheet(path, sheet_name=sheet_name, header=0)
    headers = [str(c).strip() for c in standard.columns]
    meaningful = [c for c in headers if not c.casefold().startswith("unnamed:") and c not in {"", "nan"}]
    has_sn_in_r0 = any(_is_sn_like_column(c) for c in meaningful)
    is_sparse_banner = len(headers) >= 6 and (len(meaningful) / max(1, len(headers))) < 0.50 and not has_sn_in_r0
    if len(meaningful) >= 2 and not is_sparse_banner:
        standard.columns = headers
        frame = standard
    else:
        raw = read_tabular_sheet(path, sheet_name=sheet_name, header=None, dtype=object)
        if raw.shape[1] < 3:
            raise ValueError("Raw measurement sheet must have a header row with data in column C.")
        header_row = next(
            (
                i
                for i in range(min(10, len(raw)))
                if sum(1 for v in raw.iloc[i].tolist()[:30] if pd.notna(v) and str(v).strip()) >= 2
                and any(
                    pd.notna(v) and _is_sn_like_column(str(v))
                    for v in raw.iloc[i].tolist()[:20]
                )
            ),
            None,
        )
        if header_row is None:
            header_row = next(
                (i for i in range(min(10, len(raw))) if pd.notna(raw.iat[i, 2]) and str(raw.iat[i, 2]).strip()),
                None,
            )
        if header_row is None:
            raise ValueError("Could not find the raw measurement header in column C within the first 10 rows.")
        raw_names = [
            str(v).strip() if pd.notna(v) and str(v).strip() else f"Unnamed: {i}"
            for i, v in enumerate(raw.iloc[header_row].tolist())
        ]
        names = _dedupe_column_names(raw_names)
        frame = raw.iloc[header_row + 1:].copy()
        frame.columns = names
        frame = frame.dropna(how="all").reset_index(drop=True)

    cleaned, limits_by_col, skipped = extract_pe_limit_rows(frame)
    if return_limits:
        return cleaned, limits_by_col, skipped
    return cleaned


def auto_map_units(
    unit_data,
    mapping_data,
    unit_key=None,
    mapping_key=None,
    append_columns=None,
    fuzzy=False,
    fuzzy_threshold=90,
):
    if unit_data is None or mapping_data is None:
        raise ValueError("Load both measurement and mapping worksheets first.")
    unit_key = unit_key or detect_key_column(unit_data)
    mapping_key = mapping_key or detect_best_mapping_key(unit_data, unit_key, mapping_data)
    if not unit_key or unit_key not in unit_data:
        raise ValueError("Select a valid unit serial-number column.")
    if not mapping_key or mapping_key not in mapping_data:
        raise ValueError("Select a valid mapping serial-number column.")
    if not 0 <= int(fuzzy_threshold) <= 100:
        raise ValueError("Fuzzy threshold must be between 0 and 100.")
    if append_columns is None:
        append_columns = [c for c in mapping_data.columns if c != mapping_key and c not in unit_data.columns]
    append_columns = list(
        dict.fromkeys(
            c for c in append_columns
            if c in mapping_data.columns and c != mapping_key and c not in unit_data.columns
        )
    )
    right = mapping_data[[mapping_key, *append_columns]].copy()
    right["__key"] = right[mapping_key].map(_norm_key)
    right = right[right["__key"].ne("")].drop_duplicates("__key", keep="first")
    lookup = right.set_index("__key")[append_columns]
    lookup_index_set = set(lookup.index)
    keys = list(lookup.index)
    if fuzzy:
        try:
            from rapidfuzz import fuzz, process
        except ImportError as exc:
            raise ValueError("Install rapidfuzz to use fuzzy mapping.") from exc
    keys_out, fuzzy_count = [], 0
    for value in unit_data[unit_key]:
        key = _norm_key(value)
        if key in lookup_index_set:
            keys_out.append(key)
        elif fuzzy and key:
            found = process.extractOne(key, keys, scorer=fuzz.ratio, score_cutoff=int(fuzzy_threshold))
            keys_out.append(found[0] if found else None)
            fuzzy_count += int(bool(found))
        else:
            keys_out.append(None)

    base = unit_data.copy().reset_index(drop=True)
    if append_columns:
        metadata = lookup.reindex(keys_out).reset_index(drop=True)
        result = pd.concat([base, metadata], axis=1)
    else:
        result = base

    matched, total = sum(k is not None for k in keys_out), len(result)
    return result, {
        "unit_rows": total,
        "matched_rows": matched,
        "unmatched_rows": total - matched,
        "match_rate_pct": matched / total * 100 if total else 0.0,
        "unit_key": unit_key,
        "mapping_key": mapping_key,
        "mapped_columns": append_columns,
        "fuzzy_matches": fuzzy_count,
    }


def _dedupe_column_names(names: list[str]) -> list[str]:
    result: list[str] = []
    counts: dict[str, int] = {}
    for idx, raw_name in enumerate(names):
        base = str(raw_name).strip() if raw_name is not None and str(raw_name).strip() else f"Field_{idx}"
        if base in counts:
            counts[base] += 1
            result.append(f"{base}.{counts[base]}")
        else:
            counts[base] = 0
            result.append(base)
    return result


def read_build_matrix_sheet(path, sheet_name) -> pd.DataFrame:
    """Read a Build Matrix worksheet, locate its 'Configs' header, and transpose rows/cols.

    In Build Matrix sheets (e.g. FATP), rows represent attribute names (Configs, Build Date,
    A model, Keyboard, Color, TC, MLB, BC, Trackpad, DH, ...) and columns represent individual
    build configs. Transposing converts each config into a row so it can be mapped against
    Mapping List / Fleet Data.
    """
    raw = read_tabular_sheet(path, sheet_name=sheet_name, header=None, dtype=object)
    if raw.empty:
        raise ValueError(f"Build Matrix worksheet '{sheet_name}' is empty.")

    anchor: tuple[int, int] | None = None
    for r in range(min(30, raw.shape[0])):
        for c in range(raw.shape[1]):
            val = raw.iat[r, c]
            if pd.notna(val) and str(val).strip().casefold() in {"configs", "config"}:
                anchor = (r, c)
                break
        if anchor is not None:
            break

    if anchor is None:
        raise ValueError(f"Could not find 'Configs' header cell in Build Matrix sheet '{sheet_name}'.")

    r0, c0 = anchor
    # Collect valid config columns starting from c0 + 1
    config_cols: list[int] = []
    config_names: list[str] = []
    for c in range(c0 + 1, raw.shape[1]):
        val = raw.iat[r0, c]
        if pd.notna(val) and str(val).strip():
            config_cols.append(c)
            config_names.append(str(val).strip())

    if not config_cols:
        raise ValueError(f"No config columns found to the right of 'Configs' in sheet '{sheet_name}'.")

    # Collect field rows from r0 + 1 downward where column c0 has a non-empty field name
    field_names: list[str] = ["Configs"]
    records: list[list[object]] = [[cfg] for cfg in config_names]

    for r in range(r0 + 1, raw.shape[0]):
        fname_val = raw.iat[r, c0]
        if pd.isna(fname_val) or not str(fname_val).strip():
            continue
        fname = re.sub(r"\s+", " ", str(fname_val).strip())
        row_vals = [raw.iat[r, c] for c in config_cols]
        # Skip completely empty separator rows
        if all(pd.isna(v) or not str(v).strip() for v in row_vals):
            continue
        field_names.append(fname)
        for idx, v in enumerate(row_vals):
            cleaned = None if pd.isna(v) else (str(v).strip() if isinstance(v, str) else v)
            records[idx].append(cleaned)

    unique_cols = _dedupe_column_names(field_names)
    transposed = pd.DataFrame(records, columns=unique_cols)
    transposed = transposed[transposed["Configs"].notna() & transposed["Configs"].astype(str).str.strip().ne("")]
    return transposed.drop_duplicates(subset=["Configs"], keep="first").reset_index(drop=True)


def detect_config_column(data: pd.DataFrame | None) -> str | None:
    if data is None or data.empty:
        return None
    norm_map = {_norm_name(c): str(c) for c in data.columns}
    for hint in ("configs", "config", "specialbuildname", "buildconfig"):
        if hint in norm_map:
            return norm_map[hint]
    for c in data.columns:
        if "config" in _norm_name(c):
            return str(c)
    return None


def _norm_config(value) -> str:
    if pd.isna(value):
        return ""
    return re.sub(r"\s+", "", str(value).strip().casefold())


def map_build_matrix(
    data: pd.DataFrame,
    bm_df: pd.DataFrame,
    data_config_col: str | None = None,
    bm_config_col: str | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Bridge Build Matrix metadata onto `data` using normalized Config values."""
    if data is None or bm_df is None:
        raise ValueError("Load measurement/mapping data and Build Matrix first.")
    data_config_col = data_config_col or detect_config_column(data)
    bm_config_col = bm_config_col or detect_config_column(bm_df)
    if not data_config_col or data_config_col not in data:
        raise ValueError("Select a valid Config column in your measurement/mapping data.")
    if not bm_config_col or bm_config_col not in bm_df:
        raise ValueError("Select a valid Config column in the Build Matrix.")

    append_cols = [c for c in bm_df.columns if c != bm_config_col]
    right = bm_df[[bm_config_col, *append_cols]].copy()
    right["__cfg_key"] = right[bm_config_col].map(_norm_config)
    right = right[right["__cfg_key"].ne("")].drop_duplicates("__cfg_key", keep="first")
    lookup = right.set_index("__cfg_key")[append_cols]
    lookup_set = set(lookup.index)

    keys_out = [
        _norm_config(v) if _norm_config(v) in lookup_set else None
        for v in data[data_config_col]
    ]
    base = data.copy().reset_index(drop=True)
    added_names: list[str] = []
    if append_cols:
        meta = lookup.reindex(keys_out).reset_index(drop=True)
        renamed: dict[str, str] = {}
        existing = set(base.columns)
        for c in meta.columns:
            out_name = c if c not in existing else f"BM: {c}"
            while out_name in existing or out_name in renamed.values():
                out_name = f"{out_name}_bm"
            renamed[c] = out_name
            added_names.append(out_name)
        meta = meta.rename(columns=renamed)
        result = pd.concat([base, meta], axis=1)
    else:
        result = base

    matched = sum(k is not None for k in keys_out)
    total = len(result)
    return result, {
        "unit_rows": total,
        "matched_rows": matched,
        "match_rate_pct": matched / total * 100 if total else 0.0,
        "data_config_col": data_config_col,
        "bm_config_col": bm_config_col,
        "bm_columns": added_names,
    }


def normalize_component_sn(value) -> str:
    """Normalize component serials (e.g. Top Case COMPSN 'DWNHVK0000R0001Q44+4' -> 'DWNHVK0000R0001Q44')."""
    if pd.isna(value):
        return ""
    text = str(value).strip().upper()
    if "+" in text:
        text = text.split("+", 1)[0]
    text = re.sub(r"\.0+$", "", text)
    return re.sub(r"[^A-Z0-9]", "", text)


def detect_topcase_sn_column(
    mapping_data: pd.DataFrame | None,
    topsub_data: pd.DataFrame | None = None,
    topsub_sn_col: str | None = None,
) -> str | None:
    """Find the Top Case SN column in Mapping List with highest overlap against Top Sub SNs."""
    if mapping_data is None or mapping_data.empty:
        return None
    candidates = [
        str(c) for c in mapping_data.columns
        if ("topcase" in _norm_name(c) and ("sn" in _norm_name(c) or "compsn" in _norm_name(c)))
    ]
    if not candidates:
        candidates = [str(c) for c in mapping_data.columns if "compsn" in _norm_name(c)]
    fallback = candidates[0] if candidates else detect_key_column(mapping_data)

    if topsub_data is None or topsub_data.empty or not topsub_sn_col or topsub_sn_col not in topsub_data:
        return fallback
    sample_ts = {normalize_component_sn(v) for v in topsub_data[topsub_sn_col].dropna().head(300) if normalize_component_sn(v)}
    if not sample_ts:
        return fallback

    best_col = fallback
    best_hits = 0
    scan_cols = candidates or [str(c) for c in mapping_data.columns if "sn" in _norm_name(c)]
    for col in scan_cols:
        series = mapping_data[col].dropna()
        if series.empty:
            continue
        col_keys = {normalize_component_sn(v) for v in series.head(6000)}
        hits = len(sample_ts & col_keys)
        if hits > best_hits:
            best_hits = hits
            best_col = col
    return best_col


_POINT_CODE_RE = re.compile(r"(\d{2,3}[A-Z]{1,3})$", re.IGNORECASE)


def pair_measurement_columns(topsub_cols: list[str], fatp_cols: list[str]) -> list[tuple[str, str, str]]:
    """Pair measurement columns between Top Sub and FATP Fleet in FATP X-axis order.

    Returns list of (display_label, topsub_col, fatp_col).
    """
    ts_exact = {str(c).strip(): str(c) for c in topsub_cols}
    # Index non-raw code columns first (e.g., OFFSET_F1_31AA -> 31AA), ignore *_TC_Raw / *_TP_Raw
    ts_by_code: dict[str, str] = {}
    for c in topsub_cols:
        cs = str(c).strip()
        if cs.casefold().endswith("_raw"):
            continue
        m = _POINT_CODE_RE.search(cs)
        if m:
            code = m.group(1).upper()
            ts_by_code.setdefault(code, cs)

    paired: list[tuple[str, str, str]] = []
    seen_labels: set[str] = set()
    for fc in fatp_cols:
        fcs = str(fc).strip()
        if fcs in seen_labels:
            continue
        if fcs in ts_exact:
            paired.append((fcs, ts_exact[fcs], fcs))
            seen_labels.add(fcs)
            continue
        m = _POINT_CODE_RE.search(fcs)
        if m:
            code = m.group(1).upper()
            if code in ts_by_code:
                paired.append((fcs, ts_by_code[code], fcs))
                seen_labels.add(fcs)
    return paired


def bridge_topsub_and_fatp(
    topsub_df: pd.DataFrame,
    fatp_df: pd.DataFrame,
    mapping_df: pd.DataFrame,
    *,
    topsub_sn_col: str,
    map_tc_col: str,
    map_unit_col: str,
    fatp_sn_col: str,
    dup_mode: str = "Keep last + NG",
    bm_df: pd.DataFrame | None = None,
    bm_config_col: str | None = None,
    fuzzy: bool = False,
    fuzzy_threshold: int = 85,
) -> dict:
    """Bridge Top Sub (Top Case SN) ↔ Mapping List ↔ FATP Fleet (Unit SN) + optional Build Matrix."""
    for name, df in (("Top Sub", topsub_df), ("FATP Fleet", fatp_df), ("Mapping List", mapping_df)):
        if df is None or df.empty:
            raise ValueError(f"{name} workbook is empty or not loaded.")
    if topsub_sn_col not in topsub_df:
        raise ValueError(f"Column '{topsub_sn_col}' not found in Top Sub data.")
    if map_tc_col not in mapping_df or map_unit_col not in mapping_df:
        raise ValueError("Invalid Mapping List SN columns selected.")
    if fatp_sn_col not in fatp_df:
        raise ValueError(f"Column '{fatp_sn_col}' not found in FATP Fleet data.")

    # Deduplicate Top Sub and FATP first using normalized keys
    ts_clean = deduplicate_units(topsub_df, topsub_sn_col, mode="Keep last" if dup_mode == "Keep last + NG" else dup_mode)
    fatp_clean = deduplicate_units(fatp_df, fatp_sn_col, mode="Keep last" if dup_mode == "Keep last + NG" else dup_mode)

    # Build Mapping lookup indexed by normalized Top Case SN and Unit SN
    meta_cols = [c for c in mapping_df.columns if c not in {map_tc_col, map_unit_col}]
    mp_sub = mapping_df[[map_tc_col, map_unit_col, *meta_cols]].copy()
    mp_sub["__tc_key"] = mp_sub[map_tc_col].map(normalize_component_sn)
    mp_sub["__unit_key"] = mp_sub[map_unit_col].map(_norm_key)
    mp_sub = mp_sub[mp_sub["__tc_key"].ne("") & mp_sub["__unit_key"].ne("")].drop_duplicates("__unit_key", keep="first")

    fuzzy_matches = 0
    tc_to_unit_series = mp_sub.drop_duplicates("__tc_key", keep="first").set_index("__tc_key")["__unit_key"]
    tc_to_unit = tc_to_unit_series.to_dict()

    ts_clean = ts_clean.copy()
    ts_clean["__tc_key"] = ts_clean[topsub_sn_col].map(normalize_component_sn)
    ts_clean["__unit_key"] = ts_clean["__tc_key"].map(tc_to_unit)

    if fuzzy and tc_to_unit:
        from rapidfuzz import fuzz, process

        tc_choices = list(tc_to_unit.keys())
        unmatched_ts = ts_clean["__unit_key"].isna() & ts_clean["__tc_key"].ne("")
        for idx in ts_clean.index[unmatched_ts]:
            hit = process.extractOne(
                ts_clean.at[idx, "__tc_key"],
                tc_choices,
                scorer=fuzz.WRatio,
                score_cutoff=fuzzy_threshold,
            )
            if hit:
                ts_clean.at[idx, "__unit_key"] = tc_to_unit[hit[0]]
                fuzzy_matches += 1

    ts_mapped = ts_clean[ts_clean["__unit_key"].notna() & ts_clean["__unit_key"].astype(str).ne("")].copy()
    ts_mapped = ts_mapped.drop_duplicates("__unit_key", keep="last").reset_index(drop=True)

    fatp_clean = fatp_clean.copy()
    fatp_clean["__unit_key"] = fatp_clean[fatp_sn_col].map(_norm_key)
    fatp_clean = fatp_clean[fatp_clean["__unit_key"].ne("")].drop_duplicates("__unit_key", keep="last").reset_index(drop=True)

    if fuzzy and not ts_mapped.empty:
        from rapidfuzz import fuzz, process

        ts_unit_keys = ts_mapped["__unit_key"].astype(str).tolist()
        ts_unit_set = set(ts_unit_keys)
        unmatched_fatp = ~fatp_clean["__unit_key"].isin(ts_unit_set)
        for idx in fatp_clean.index[unmatched_fatp]:
            hit = process.extractOne(
                fatp_clean.at[idx, "__unit_key"],
                ts_unit_keys,
                scorer=fuzz.WRatio,
                score_cutoff=fuzzy_threshold,
            )
            if hit:
                fatp_clean.at[idx, "__unit_key"] = hit[0]
                fuzzy_matches += 1
        fatp_clean = fatp_clean.drop_duplicates("__unit_key", keep="last").reset_index(drop=True)

    paired_keys_set = set(ts_mapped["__unit_key"]) & set(fatp_clean["__unit_key"])
    # Preserve FATP order for aligned paired units
    fatp_paired = fatp_clean[fatp_clean["__unit_key"].isin(paired_keys_set)].copy().reset_index(drop=True)
    ordered_keys = fatp_paired["__unit_key"].tolist()

    ts_by_unit = ts_mapped.set_index("__unit_key")
    ts_paired = ts_by_unit.reindex(ordered_keys).reset_index()

    # Attach Mapping List metadata columns onto fatp_paired & ts_paired
    mp_by_unit = mp_sub.set_index("__unit_key")
    append_map_cols = [c for c in meta_cols if c not in fatp_paired.columns]
    if append_map_cols:
        map_meta = mp_by_unit[append_map_cols].reindex(ordered_keys).reset_index(drop=True)
        fatp_paired = pd.concat([fatp_paired, map_meta], axis=1)
    # Also ensure mapping columns that already existed on fatp_paired (e.g. Vendor) are filled if blank and tracked
    existing_map_cols = [c for c in meta_cols if c in fatp_paired.columns and c not in append_map_cols]
    for col in existing_map_cols:
        mapped_series = mp_by_unit[col].reindex(ordered_keys).reset_index(drop=True)
        blank_mask = fatp_paired[col].isna() | fatp_paired[col].astype(str).str.strip().eq("")
        fatp_paired.loc[blank_mask, col] = mapped_series.loc[blank_mask]
    tracked_mapping_cols = list(dict.fromkeys([*append_map_cols, *existing_map_cols]))

    ts_map_cols = [c for c in meta_cols if c not in ts_paired.columns]
    if ts_map_cols:
        ts_meta = mp_by_unit[ts_map_cols].reindex(ordered_keys).reset_index(drop=True)
        ts_paired = pd.concat([ts_paired, ts_meta], axis=1)

    bm_added_cols: list[str] = []
    if bm_df is not None and not bm_df.empty:
        fatp_paired, bm_info = map_build_matrix(fatp_paired, bm_df, bm_config_col=bm_config_col)
        bm_added_cols = list(bm_info["bm_columns"])
        # Copy BM columns to ts_paired aligned by row position
        for col in bm_added_cols:
            if col not in ts_paired.columns:
                ts_paired[col] = fatp_paired[col].to_numpy()

    return {
        "topsub_paired": ts_paired,
        "fatp_paired": fatp_paired,
        "paired_sns": ordered_keys,
        "mapping_columns": tracked_mapping_cols,
        "bm_columns": bm_added_cols,
        "summary": {
            "topsub_rows": len(ts_clean),
            "fatp_rows": len(fatp_clean),
            "paired_units": len(ordered_keys),
            "fuzzy_matches": fuzzy_matches,
        },
    }


def _optional_float(value):
    if value is None or (isinstance(value, str) and not value.strip()) or pd.isna(value):
        return None
    result = float(value)
    if not np.isfinite(result):
        raise ValueError("Spec values must be finite numbers.")
    return result


def validate_spec_ranges(spec_rows, categories):
    """Validate spec intervals against X-axis positions; CSV row order is irrelevant."""
    categories = list(categories)
    positions = {str(value): i for i, value in enumerate(categories)}
    ranges = []
    for row in spec_rows:
        start = str(row.get("Start Point", "")).strip()
        end = str(row.get("End Point", "")).strip()
        if not start or not end:
            continue
        if start not in positions or end not in positions:
            raise ValueError(f"Spec range points must exist on the X-axis: {start} – {end}.")
        lo, hi = positions[start], positions[end]
        if lo > hi:
            raise ValueError(f"Start Point must not come after End Point on the selected X-axis: {start} – {end}.")
        usl, target, lsl = (_optional_float(row.get(k)) for k in ("USL", "Target", "LSL"))
        if usl is not None and lsl is not None and usl < lsl:
            raise ValueError(f"USL must not be less than LSL in range {start} – {end}.")
        ranges.append({
            "Start Point": start,
            "End Point": end,
            "USL": usl,
            "Target": target,
            "LSL": lsl,
            "start_index": lo,
            "end_index": hi,
        })
    ranges.sort(key=lambda item: (item["start_index"], item["end_index"]))
    previous_end = -1
    for item in ranges:
        if item["start_index"] <= previous_end:
            raise ValueError(f"Spec ranges cannot overlap: {item['Start Point']} – {item['End Point']}.")
        previous_end = item["end_index"]
    return ranges


def spec_limits_for_columns(columns, mode="Single Spec", usl=None, target=None, lsl=None, spec_ranges=None):
    columns = list(columns)
    if not columns:
        return []
    if mode != "Multi Spec":
        if usl is not None and lsl is not None and usl < lsl:
            raise ValueError("USL must not be less than LSL.")
        return [{
            "Start Point": columns[0],
            "End Point": columns[-1],
            "USL": usl,
            "Target": target,
            "LSL": lsl,
            "start_index": 0,
            "end_index": len(columns) - 1,
        }]
    return validate_spec_ranges(spec_ranges or [], columns)


def _column_spec_map(columns: list[str], usl=None, lsl=None, specs=None) -> dict[str, tuple[float | None, float | None]]:
    """Map each measurement column name to its effective (USL, LSL)."""
    if specs:
        mapping: dict[str, tuple[float | None, float | None]] = {}
        for spec in specs:
            lo = int(spec["start_index"])
            hi = int(spec["end_index"])
            s_usl = spec.get("USL")
            s_lsl = spec.get("LSL")
            for col in columns[lo:hi + 1]:
                mapping[col] = (s_usl, s_lsl)
        return mapping
    return {col: (usl, lsl) for col in columns}


def compute_row_fail_mask(values: pd.DataFrame, columns: list[str], specs=None, usl=None, lsl=None) -> pd.Series:
    """Compute boolean row-level Pass/Fail mask using Single or Multi Spec limits."""
    fail = pd.Series(False, index=values.index, dtype=bool)
    if specs:
        for spec in specs:
            seg = values.iloc[:, spec["start_index"]:spec["end_index"] + 1]
            if spec.get("USL") is not None:
                fail |= seg.gt(spec["USL"]).any(axis=1)
            if spec.get("LSL") is not None:
                fail |= seg.lt(spec["LSL"]).any(axis=1)
    else:
        if usl is not None:
            fail |= values.gt(usl).any(axis=1)
        if lsl is not None:
            fail |= values.lt(lsl).any(axis=1)
    return fail


def _values(data, columns):
    columns = list(columns)
    if not columns:
        raise ValueError("Select at least one measurement column.")
    missing = [c for c in columns if c not in data]
    if missing:
        raise ValueError("Measurement column(s) not found: " + ", ".join(missing))
    return data[columns].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)


def _stats(array, usl=None, lsl=None):
    x = np.asarray(array, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    mean = float(np.mean(x)) if n else np.nan
    sd = float(np.std(x, ddof=1)) if n > 1 else np.nan
    above = int((x > usl).sum()) if usl is not None else 0
    below = int((x < lsl).sum()) if lsl is not None else 0
    if usl is not None and lsl is not None:
        failed = int(((x > usl) | (x < lsl)).sum())
    elif usl is not None:
        failed = above
    elif lsl is not None:
        failed = below
    else:
        failed = 0
    within = float(np.std(np.diff(x), ddof=1) / np.sqrt(2)) if n > 2 else np.nan
    cp = cpk = np.nan
    if usl is not None and lsl is not None and usl > lsl and np.isfinite(within) and within > 0:
        cp = (usl - lsl) / (6 * within)
        cpk = min((usl - mean) / (3 * within), (mean - lsl) / (3 * within))
    pp = ppk = np.nan
    if usl is not None and lsl is not None and usl > lsl and np.isfinite(sd) and sd > 0:
        pp = (usl - lsl) / (6 * sd)
        ppk = min((usl - mean) / (3 * sd), (mean - lsl) / (3 * sd))
    q1, q3 = np.percentile(x, [25, 75]) if n else (np.nan, np.nan)
    iqr = q3 - q1
    return {
        "Count": n,
        "Mean": mean,
        "Median": float(np.median(x)) if n else np.nan,
        "Std Dev": sd,
        "Min": float(np.min(x)) if n else np.nan,
        "Max": float(np.max(x)) if n else np.nan,
        "Range": float(np.ptp(x)) if n else np.nan,
        "Cp": cp,
        "Cpk": cpk,
        "Pp": pp,
        "Ppk": ppk,
        "Above USL": above,
        "Below LSL": below,
        "Pass": n - failed,
        "Fail": failed,
        "Yield %": (n - failed) / n * 100 if n and (usl is not None or lsl is not None) else np.nan,
        "Outlier Count": int(((x < q1 - 1.5 * iqr) | (x > q3 + 1.5 * iqr)).sum()) if n else 0,
    }


def analyze_measurements(data, columns, usl=None, lsl=None, specs=None):
    """Calculate per-point and overall statistics supporting both Single and Multi Spec."""
    columns = list(columns)
    matrix = _values(data, columns)
    col_specs = _column_spec_map(columns, usl=usl, lsl=lsl, specs=specs)

    rows = []
    total_above = 0
    total_below = 0
    total_failed = 0
    total_checked = 0
    any_spec_defined = False

    for i, c in enumerate(columns):
        c_usl, c_lsl = col_specs.get(c, (None, None))
        st = _stats(matrix[:, i], c_usl, c_lsl)
        rows.append({"Measurement Point": c, "USL": c_usl, "LSL": c_lsl, **st})
        if c_usl is not None or c_lsl is not None:
            any_spec_defined = True
            total_above += st["Above USL"]
            total_below += st["Below LSL"]
            total_failed += st["Fail"]
            total_checked += st["Count"]

    stats = pd.DataFrame(rows)
    if specs and len(specs) > 1:
        overall = _stats(matrix.ravel(), None, None)
        overall["Above USL"] = total_above
        overall["Below LSL"] = total_below
        overall["Fail"] = total_failed
        overall["Pass"] = max(0, total_checked - total_failed)
        overall["Yield %"] = (total_checked - total_failed) / total_checked * 100 if total_checked and any_spec_defined else np.nan
    elif specs and len(specs) == 1:
        overall = _stats(matrix.ravel(), specs[0].get("USL"), specs[0].get("LSL"))
    else:
        overall = _stats(matrix.ravel(), usl, lsl)
    return stats, overall


def _labels(series):
    return series.astype("object").where(series.notna(), "(blank)").astype(str)


def _group_labels(data, column):
    if not column or column not in data:
        return pd.Series("", index=data.index, dtype="object")
    return _labels(data[column])


def vendor_commonality_summary(data, columns, vendor_column, facet_column="", usl=None, lsl=None, specs=None):
    """Return stable Vendor/Breakdown Pass/Fail counts using actual field titles."""
    cols = list(columns)
    has_v = bool(vendor_column and vendor_column in data)
    has_f = bool(facet_column and facet_column in data)
    same_field = has_v and has_f and vendor_column == facet_column

    if has_v and has_f and not same_field:
        col1_title = str(vendor_column)
        col2_title = str(facet_column)
    elif has_v:
        col1_title = str(vendor_column)
        col2_title = "Breakdown"
    elif has_f:
        col1_title = str(facet_column)
        col2_title = "Breakdown"
    else:
        col1_title = "Vendor"
        col2_title = "Breakdown"

    if col2_title == col1_title:
        col2_title = "Breakdown"

    out_cols = [col1_title, col2_title, "Fail N", "Fail % of Total", "Pass N", "Pass % of Total", "Total N"]
    if not has_v and not has_f:
        return pd.DataFrame(columns=out_cols)

    values = data[cols].apply(pd.to_numeric, errors="coerce")
    valid = values.notna().any(axis=1)
    fail = compute_row_fail_mask(values, cols, specs=specs, usl=usl, lsl=lsl)
    if has_v:
        primary = _group_labels(data, vendor_column)
    else:
        primary = _group_labels(data, facet_column)

    secondary = (
        _group_labels(data, facet_column)
        if has_v and has_f and not same_field
        else pd.Series("All units", index=data.index)
    )

    frame = pd.DataFrame({col1_title: primary, col2_title: secondary, "__fail": fail, "__valid": valid})
    frame = frame.loc[frame["__valid"] & frame[col1_title].ne("(blank)") & frame[col2_title].ne("(blank)")]
    if frame.empty:
        return pd.DataFrame(columns=out_cols)
    grouped = (
        frame.groupby([col1_title, col2_title, "__fail"], observed=True)
        .size()
        .unstack("__fail", fill_value=0)
        .reindex(columns=[False, True], fill_value=0)
    )
    result = grouped.reset_index()
    result["Pass N"] = grouped[False].to_numpy()
    result["Fail N"] = grouped[True].to_numpy()
    total = int(result["Pass N"].sum() + result["Fail N"].sum())
    result["Pass % of Total"] = result["Pass N"] / total * 100 if total else 0.0
    result["Fail % of Total"] = result["Fail N"] / total * 100 if total else 0.0
    result["Total N"] = result["Pass N"] + result["Fail N"]
    return result[out_cols].sort_values([col1_title, col2_title], kind="stable").reset_index(drop=True)


def vendor_summary(data, columns, group_column, usl=None, lsl=None, specs=None):
    return vendor_commonality_summary(data, columns, group_column, "", usl, lsl, specs=specs)


def fail_sn_list(data, columns, key_column, specs):
    """Return every (Fail SN, Fail position, Fail value) exceeding USL or below LSL."""
    output = []
    if not key_column or key_column not in data or not specs:
        return pd.DataFrame(columns=["Fail SN", "Fail position", "Fail value"])
    cols = list(columns)
    vals = data[cols].apply(pd.to_numeric, errors="coerce")
    for spec in specs:
        s_usl = spec.get("USL")
        s_lsl = spec.get("LSL")
        if s_usl is None and s_lsl is None:
            continue
        for column in cols[spec["start_index"]:spec["end_index"] + 1]:
            series = vals[column]
            mask = pd.Series(False, index=data.index, dtype=bool)
            if s_usl is not None:
                mask |= series.notna() & (series > s_usl)
            if s_lsl is not None:
                mask |= series.notna() & (series < s_lsl)
            for index in data.index[mask]:
                sn_val = data.at[index, key_column]
                output.append({
                    "Fail SN": "" if pd.isna(sn_val) else str(sn_val),
                    "Fail position": column,
                    "Fail value": float(series.at[index]),
                })
    return pd.DataFrame(output, columns=["Fail SN", "Fail position", "Fail value"])


def fail_sn_summary_table(detailed_fail_df: pd.DataFrame) -> pd.DataFrame:
    """Collapse detailed Fail SN list into 1 row per unique Fail SN with comma-joined failed points."""
    out_cols = ["Fail SN", "Failed Points"]
    if detailed_fail_df is None or detailed_fail_df.empty or "Fail SN" not in detailed_fail_df.columns:
        return pd.DataFrame(columns=out_cols)
    pos_col = "Fail position" if "Fail position" in detailed_fail_df.columns else detailed_fail_df.columns[1]
    grouped: dict[str, list[str]] = {}
    for sn_val, pos_val in zip(detailed_fail_df["Fail SN"], detailed_fail_df[pos_col]):
        sn_str = "" if pd.isna(sn_val) else str(sn_val).strip()
        pos_str = "" if pd.isna(pos_val) else str(pos_val).strip()
        if not sn_str:
            continue
        pts = grouped.setdefault(sn_str, [])
        if pos_str and pos_str not in pts:
            pts.append(pos_str)
    rows = [{"Fail SN": sn, "Failed Points": ", ".join(pts)} for sn, pts in grouped.items()]
    return pd.DataFrame(rows, columns=out_cols)


def compose_pass_fail_data(data, key_column, columns, specs, selected_fail_sns=None, highlighted_sns=None):
    """Keep all Pass Units as stable baseline; overlay all or selected Fail Units and any highlighted SNs."""
    if data is None or data.empty or not key_column or key_column not in data:
        return data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame()
    if not selected_fail_sns:
        return data.copy()
    failures = fail_sn_list(data, columns, key_column, specs)
    fail_keys = {_norm_key(v) for v in failures["Fail SN"] if _norm_key(v)} if not failures.empty else set()
    selected_keys = {_norm_key(v) for v in selected_fail_sns if _norm_key(v)}
    hl_keys = {_norm_key(v) for v in (highlighted_sns or ()) if _norm_key(v)}
    normalized = data[key_column].map(_norm_key)
    keep = ~normalized.isin(fail_keys) | normalized.isin((selected_keys | hl_keys) & fail_keys)
    return data.loc[keep].copy()


def dashboard_findings(data, columns, group_column="", usl=None, lsl=None, specs=None):
    cols = list(columns)
    values = data[cols].apply(pd.to_numeric, errors="coerce")
    col_specs = _column_spec_map(cols, usl=usl, lsl=lsl, specs=specs)
    bad = pd.DataFrame(False, index=data.index, columns=values.columns)
    for col in cols:
        c_usl, c_lsl = col_specs.get(col, (None, None))
        if c_usl is not None:
            bad[col] |= values[col].gt(c_usl)
        if c_lsl is not None:
            bad[col] |= values[col].lt(c_lsl)
    rows = [
        {"Finding": "Top Fail Measurement Point", "Category": c, "Count": int(bad[c].sum())}
        for c in bad
        if bad[c].any()
    ]
    if bad.to_numpy().any() and group_column in data:
        counts = _group_labels(data, group_column).loc[bad.any(axis=1)].value_counts().drop("(blank)", errors="ignore")
        if not counts.empty:
            rows.append({"Finding": "Top Fail Vendor", "Category": counts.index[0], "Count": int(counts.iloc[0])})
    return pd.DataFrame(rows, columns=["Finding", "Category", "Count"])


# ---------------------------------------------------------------------------
# Multi-Spec anti-overlap rendering helpers
# ---------------------------------------------------------------------------

def _merge_contiguous_runs(specs: list[dict], key: str) -> list[dict]:
    """Merge adjacent spec ranges that share the exact same numeric value for `key`."""
    runs: list[dict] = []
    for spec in specs:
        val = spec.get(key)
        if val is None:
            continue
        lo, hi = int(spec["start_index"]), int(spec["end_index"])
        if runs and runs[-1]["end_index"] + 1 == lo and np.isclose(runs[-1]["value"], val, rtol=0, atol=1e-12):
            runs[-1]["end_index"] = hi
        else:
            runs.append({"start_index": lo, "end_index": hi, "value": float(val)})
    return runs


def _segment_x_bounds(lo: int, hi: int, n_cols: int) -> tuple[float, float]:
    """Compute data-space x bounds so adjacent segments meet seamlessly at i+0.5."""
    x0 = max(-0.48, lo - 0.5)
    x1 = min(n_cols - 0.52, hi + 0.5)
    if x1 <= x0:
        x0, x1 = lo - 0.4, lo + 0.4
    return x0, x1


def _pad_y_limits_for_specs(ax, specs: list[dict]) -> tuple[float, float]:
    """Ensure generous top/bottom breathing room so USL/LSL labels never clip or crowd data."""
    ax.autoscale_view()
    y_lo, y_hi = ax.get_ylim()
    spec_vals = [
        float(spec[k])
        for spec in specs
        for k in ("USL", "LSL", "Target")
        if spec.get(k) is not None
    ]
    if spec_vals:
        y_lo = min(y_lo, min(spec_vals))
        y_hi = max(y_hi, max(spec_vals))
    span = y_hi - y_lo
    if not np.isfinite(span) or span <= 1e-12:
        span = max(abs(y_hi) * 0.2, 1.0)
    has_multi = len(specs) > 1
    pad_frac = 0.24 if has_multi else 0.16
    new_lo = y_lo - span * pad_frac
    new_hi = y_hi + span * pad_frac
    ax.set_ylim(new_lo, new_hi)
    return new_lo, new_hi


def _compute_global_ylim(values: pd.DataFrame, specs: list[dict]) -> tuple[float, float]:
    """Compute a single clean Y-axis range across all plotted data + specs with label headroom."""
    arr = values.to_numpy(dtype=float)
    finite = arr[np.isfinite(arr)]
    lo_candidates = [float(np.min(finite))] if finite.size else []
    hi_candidates = [float(np.max(finite))] if finite.size else []
    for spec in specs:
        for k in ("USL", "LSL", "Target"):
            v = spec.get(k)
            if v is not None and np.isfinite(float(v)):
                lo_candidates.append(float(v))
                hi_candidates.append(float(v))
    if not lo_candidates:
        return (-1.0, 1.0)
    y_lo = min(lo_candidates)
    y_hi = max(hi_candidates)
    span = y_hi - y_lo
    if not np.isfinite(span) or span <= 1e-12:
        span = max(abs(y_hi) * 0.25, 1.0)
    pad_frac = 0.24 if len(specs) > 1 else 0.16
    return (y_lo - span * pad_frac, y_hi + span * pad_frac)


def _draw_specs(ax, columns, specs, *, panel_cols: int = 1, panel_rows: int = 1, fixed_ylim: tuple[float, float] | None = None):
    """Draw crisp stepped spec lines, aligned tolerance bands, and collision-free value pills."""
    if not specs:
        return
    n_cols = max(1, len(columns))
    ax.set_xlim(-0.6, n_cols - 0.4)

    # 1. Draw data-coordinate shaded tolerance bands (aligned pixel-perfectly to spec lines)
    for spec in specs:
        usl_v, lsl_v = spec.get("USL"), spec.get("LSL")
        if usl_v is not None and lsl_v is not None:
            x0, x1 = _segment_x_bounds(spec["start_index"], spec["end_index"], n_cols)
            ax.fill_between(
                [x0, x1], [lsl_v, lsl_v], [usl_v, usl_v],
                color="#38bdf8", alpha=0.11, zorder=0, linewidth=0,
            )

    # 2. Merge contiguous equal-value runs for crisp stepped USL, LSL, and Target lines
    usl_runs = _merge_contiguous_runs(specs, "USL")
    lsl_runs = _merge_contiguous_runs(specs, "LSL")
    target_runs = _merge_contiguous_runs(specs, "Target")

    usl_color = "#dc2626"
    lsl_color = "#dc2626"
    target_color = "#16a34a"

    def draw_step_runs(runs: list[dict], color: str, label: str, linestyle: str, lw: float):
        for idx, run in enumerate(runs):
            x0, x1 = _segment_x_bounds(run["start_index"], run["end_index"], n_cols)
            ax.plot(
                [x0, x1], [run["value"], run["value"]],
                linestyle=linestyle, linewidth=lw, color=color, zorder=6,
                label="_nolegend_",
            )
            # Connect adjacent step transitions with a crisp vertical dashed riser
            if idx > 0:
                prev = runs[idx - 1]
                if prev["end_index"] + 1 == run["start_index"]:
                    ax.plot(
                        [x0, x0], [prev["value"], run["value"]],
                        linestyle=":", linewidth=1.0, color=color, alpha=0.65, zorder=5,
                        label="_nolegend_",
                    )

    draw_step_runs(usl_runs, usl_color, "USL", "--", 1.5)
    draw_step_runs(lsl_runs, lsl_color, "LSL", "--", 1.5)
    draw_step_runs(target_runs, target_color, "Target", "-.", 1.35)

    # 3. Set Y-limits cleanly ONCE (avoiding cumulative expansion on sharey=True subplots!)
    if fixed_ylim is not None:
        y_min, y_max = fixed_ylim
        ax.set_ylim(y_min, y_max)
    else:
        y_min, y_max = _pad_y_limits_for_specs(ax, specs)
    y_span = max(1e-9, y_max - y_min)
    x_min, x_max = ax.get_xlim()
    x_span = max(1e-9, x_max - x_min)

    # Scale label font gently when there are many facet panels or many spec runs
    density_penalty = max(panel_cols - 1, panel_rows - 1)
    n_spec_runs = len(usl_runs) + len(lsl_runs) + len(target_runs)
    fontsize = max(6.2, 8.2 - 0.35 * density_penalty - (0.8 if n_spec_runs > 12 else 0.0))

    # Conservative label box dimensions in normalized axes coordinates (0..1)
    # so badges NEVER touch or overlap even in dense multi-spec or multi-panel layouts
    char_w_frac = 0.0155 * (fontsize / 8.0) * (1.0 + 0.14 * max(0, panel_cols - 1))
    box_h_frac = 0.068 * (fontsize / 8.0) * (1.0 + 0.16 * max(0, panel_rows - 1))

    placed_boxes: list[tuple[float, float, float, float]] = []

    def overlaps_any(bx0: float, bx1: float, by0: float, by1: float) -> bool:
        for ox0, ox1, oy0, oy1 in placed_boxes:
            if not (bx1 < ox0 - 0.008 or bx0 > ox1 + 0.008 or by1 < oy0 - 0.006 or by0 > oy1 + 0.006):
                return True
        return False

    def place_badge(
        x_anchor: float,
        y_val: float,
        text: str,
        color: str,
        direction: int,  # +1 above line, -1 below line, 0 right/inline
        preferred_ha: str = "center",
    ):
        w_frac = max(0.055, (len(text) + 1.8) * char_w_frac)
        x_frac = (x_anchor - x_min) / x_span
        y_frac = (y_val - y_min) / y_span

        # Clamp alignment at left/right edges so badges NEVER clip past spines
        ha = preferred_ha
        if ha == "center":
            if x_frac - w_frac / 2 < 0.012:
                ha = "left"
                x_frac = max(0.012, x_frac)
            elif x_frac + w_frac / 2 > 0.988:
                ha = "right"
                x_frac = min(0.988, x_frac)
        elif ha == "left":
            x_frac = max(0.012, min(0.988 - w_frac, x_frac))
        elif ha == "right":
            x_frac = min(0.988, max(0.012 + w_frac, x_frac))

        def x_interval(xf: float, align: str) -> tuple[float, float]:
            if align == "left":
                return xf, xf + w_frac
            if align == "right":
                return xf - w_frac, xf
            return xf - w_frac / 2, xf + w_frac / 2

        # Candidate vertical tiers (normalized axes fractions away from the line)
        tier_step = max(0.072, box_h_frac + 0.008)
        if direction > 0:
            y_tiers = [0.016, tier_step, 2 * tier_step, 3 * tier_step, 4 * tier_step, -tier_step, -2 * tier_step, 5 * tier_step, -3 * tier_step, 6 * tier_step]
        elif direction < 0:
            y_tiers = [-0.016, -tier_step, -2 * tier_step, -3 * tier_step, -4 * tier_step, tier_step, 2 * tier_step, -5 * tier_step, 3 * tier_step, -6 * tier_step]
        else:
            y_tiers = [0.0, tier_step, -tier_step, 2 * tier_step, -2 * tier_step, 3 * tier_step, -3 * tier_step, 4 * tier_step, -4 * tier_step]

        chosen_x = x_frac
        chosen_y = y_frac
        chosen_ha = ha
        chosen_dir = direction
        found = False

        for tier_dy in y_tiers:
            if tier_dy > 0:
                by0 = y_frac + tier_dy
                by1 = by0 + box_h_frac
                va = "bottom"
            elif tier_dy < 0:
                by1 = y_frac + tier_dy
                by0 = by1 - box_h_frac
                va = "top"
            else:
                by0 = y_frac - box_h_frac / 2
                by1 = y_frac + box_h_frac / 2
                va = "center"

            if by0 < 0.01 or by1 > 0.99:
                continue

            # Try original x, then horizontal nudges if needed
            for dx in (0.0, 0.03, -0.03, 0.06, -0.06, 0.10, -0.10, 0.15, -0.15):
                cand_x = x_frac + dx
                bx0, bx1 = x_interval(cand_x, ha)
                if bx0 < 0.008 or bx1 > 0.992:
                    continue
                if not overlaps_any(bx0, bx1, by0, by1):
                    chosen_x = cand_x
                    chosen_y = y_frac + tier_dy
                    chosen_ha = ha
                    chosen_dir = 1 if va == "bottom" else (-1 if va == "top" else 0)
                    placed_boxes.append((bx0, bx1, by0, by1))
                    found = True
                    break
            if found:
                break

        if not found:
            # Coarse global search near anchor to avoid collisions even in ultra-dense multi-spec plots
            best_cand = None
            best_dist = float("inf")
            for cy in np.linspace(0.05, 0.95 - box_h_frac, 18):
                for cx in np.linspace(0.02 + w_frac / 2, 0.98 - w_frac / 2, 16):
                    bx0, bx1 = cx - w_frac / 2, cx + w_frac / 2
                    by0, by1 = cy, cy + box_h_frac
                    if not overlaps_any(bx0, bx1, by0, by1):
                        dist = (cx - x_frac) ** 2 + (cy - y_frac) ** 2
                        if dist < best_dist:
                            best_dist = dist
                            best_cand = (cx, cy, bx0, bx1, by0, by1)
            if best_cand is not None:
                chosen_x, chosen_y, bx0, bx1, by0, by1 = best_cand
                chosen_ha = "center"
                chosen_dir = 1
                placed_boxes.append((bx0, bx1, by0, by1))
            else:
                chosen_y = min(0.95, max(0.05, y_frac + (0.02 if direction >= 0 else -0.02)))
                bx0, bx1 = x_interval(chosen_x, chosen_ha)
                placed_boxes.append((bx0, bx1, chosen_y - box_h_frac / 2, chosen_y + box_h_frac / 2))

        target_x_data = x_min + chosen_x * x_span
        target_y_data = y_min + chosen_y * y_span
        va_final = "bottom" if chosen_dir > 0 else ("top" if chosen_dir < 0 else "center")

        need_leader = abs(chosen_y - y_frac) > 0.055 or abs(chosen_x - (x_anchor - x_min) / x_span) > 0.025
        arrowprops = (
            dict(arrowstyle="-", color=color, lw=0.75, alpha=0.75, shrinkA=1, shrinkB=1)
            if need_leader
            else None
        )
        ax.annotate(
            text,
            xy=(x_anchor, y_val),
            xytext=(target_x_data, target_y_data),
            textcoords="data",
            color=color,
            fontsize=fontsize,
            fontweight="bold",
            ha=chosen_ha,
            va=va_final,
            zorder=15,
            arrowprops=arrowprops,
            bbox=dict(
                boxstyle="round,pad=0.20",
                facecolor="#ffffff",
                edgecolor=color,
                alpha=0.94,
                linewidth=0.75,
            ),
        )

    # 4. Place USL labels (clean pill badges above each merged USL run)
    is_multi = len(usl_runs) > 1 or len(lsl_runs) > 1
    for idx, run in enumerate(usl_runs):
        x0, x1 = _segment_x_bounds(run["start_index"], run["end_index"], n_cols)
        mid = (x0 + x1) / 2.0
        width = run["end_index"] - run["start_index"] + 1
        pref_ha = "left" if (idx == 0 and width <= max(4, n_cols * 0.08)) else (
            "right" if (idx == len(usl_runs) - 1 and width <= max(4, n_cols * 0.08)) else "center"
        )
        anchor_x = x0 + 0.1 if pref_ha == "left" else (x1 - 0.1 if pref_ha == "right" else mid)
        label_txt = f"USL {run['value']:g}" if (not is_multi or width >= 4) else f"{run['value']:g}"
        place_badge(anchor_x, run["value"], label_txt, usl_color, direction=+1, preferred_ha=pref_ha)

    # 5. Place LSL labels (clean pill badges below each merged LSL run)
    for idx, run in enumerate(lsl_runs):
        x0, x1 = _segment_x_bounds(run["start_index"], run["end_index"], n_cols)
        mid = (x0 + x1) / 2.0
        width = run["end_index"] - run["start_index"] + 1
        pref_ha = "left" if (idx == 0 and width <= max(4, n_cols * 0.08)) else (
            "right" if (idx == len(lsl_runs) - 1 and width <= max(4, n_cols * 0.08)) else "center"
        )
        anchor_x = x0 + 0.1 if pref_ha == "left" else (x1 - 0.1 if pref_ha == "right" else mid)
        label_txt = f"LSL {run['value']:g}" if (not is_multi or width >= 4) else f"{run['value']:g}"
        place_badge(anchor_x, run["value"], label_txt, lsl_color, direction=-1, preferred_ha=pref_ha)

    # 6. Place Target/Nominal numeric-only labels (V1.8 rule: numeric value only, clean pill)
    for idx, run in enumerate(target_runs):
        x0, x1 = _segment_x_bounds(run["start_index"], run["end_index"], n_cols)
        if len(target_runs) == 1:
            # Uniform target across the panel: place cleanly on the right side
            anchor_x = x1 - 0.15
            pref_ha = "right"
        else:
            anchor_x = (x0 + x1) / 2.0
            pref_ha = "center"
        place_badge(anchor_x, run["value"], f"{run['value']:g}", target_color, direction=0, preferred_ha=pref_ha)


def _apply_smart_xticks(ax, columns: list[str], specs: list[dict], *, rotation: int = 75, panel_cols: int = 1):
    """Set readable X-axis ticks without overlapping text, preserving all spec boundaries."""
    n = len(columns)
    x = np.arange(n)
    eff_n = n * max(1, panel_cols)
    if eff_n <= 45:
        ax.set_xticks(x, columns, rotation=rotation, ha="right", fontsize=7.5)
        return
    if eff_n <= 85:
        ax.set_xticks(x, columns, rotation=90, ha="center", fontsize=6.4)
        return
    # Dense columns or multi-column facet panels: thin ticks cleanly while keeping spec start boundaries & endpoints
    target_ticks = max(14, int(52 / max(1.0, panel_cols * 0.85)))
    step = max(2, int(np.ceil(n / target_ticks)))
    anchors = {0, n - 1}
    for sp in specs:
        anchors.add(int(sp["start_index"]))
    min_gap = max(2, step - 1)
    kept: list[int] = []
    for idx in sorted(anchors):
        if not kept or idx - kept[-1] >= min_gap or idx == n - 1:
            kept.append(idx)
    kept_set = set(kept)
    for idx in range(0, n, step):
        if all(abs(idx - k) >= min_gap for k in kept_set):
            kept_set.add(idx)
    indices = sorted(kept_set)
    ax.set_xticks(indices, [columns[i] for i in indices], rotation=90, ha="center", fontsize=6.2)


def _boxplot_with_compatible_labels(ax, distributions, positions, labels, **kwargs):
    import inspect
    parameters = inspect.signature(ax.boxplot).parameters
    label_keyword = "tick_labels" if "tick_labels" in parameters else "labels"
    return ax.boxplot(distributions, positions=positions, **{label_keyword: labels}, **kwargs)


def _apply_stretch_size(fig_w: float, fig_h: float, stretch_x: float = 1.0, stretch_y: float = 1.0) -> tuple[float, float]:
    sx = max(0.5, min(3.0, float(stretch_x or 1.0)))
    sy = max(0.5, min(3.0, float(stretch_y or 1.0)))
    return min(36.0, max(6.0, fig_w * sx)), min(24.0, max(4.0, fig_h * sy))


def render_facet_chart(
    data,
    columns,
    *,
    vendor_column="",
    facet_column="",
    id_column="",
    usl=None,
    lsl=None,
    target=None,
    sample_limit=350,
    figure=None,
    vendor_values=None,
    facet_values=None,
    highlight_oos=True,
    spec_ranges=None,
    spec_mode="Single Spec",
    lang: str = DEFAULT_LANGUAGE,
    stretch_x: float = 1.0,
    stretch_y: float = 1.0,
    style_opts: ChartStyleOptions | None = None,
):
    """Render high-clarity flexible Vendor / Breakdown Multi-Line Trend Chart."""
    configure_matplotlib_fonts(lang)
    columns = list(columns)
    if not columns:
        raise ValueError("Select at least one numeric measurement column.")
    opts = style_opts or ChartStyleOptions()
    tc = _theme_colors(opts.theme)

    values = data[columns].apply(pd.to_numeric, errors="coerce")
    specs = spec_limits_for_columns(columns, spec_mode, usl, target, lsl, spec_ranges)
    failed = compute_row_fail_mask(values, columns, specs=specs)
    sn_series = (
        data[id_column].astype(str)
        if id_column and id_column in data.columns
        else pd.Series([f"Row_{i + 1}" for i in range(len(data))], index=data.index)
    )
    hl_list = _active_highlight_set(opts)
    hl_set = set(hl_list) | {_norm_key(s) for s in hl_list if _norm_key(s)}
    sel_fail_set = {_norm_key(s) for s in (opts.selected_fail_sns or ()) if _norm_key(s)} | {
        str(s).strip() for s in (opts.selected_fail_sns or ()) if str(s).strip()
    }

    grid = _resolve_facet_grid(data, vendor_column, facet_column, vendor_values, facet_values, lang=lang)
    n_rows, n_cols_grid = grid["n_rows"], grid["n_cols"]
    base_w = min(19.0, max(11.5, 5.2 * n_cols_grid + (1.4 if len(columns) > 40 else 0.0)))
    base_h = min(14.0, max(6.4, 3.6 * n_rows + 1.3))
    fig_w, fig_h = _apply_stretch_size(base_w, base_h, stretch_x, stretch_y)
    fig = figure if figure is not None else Figure(figsize=(fig_w, fig_h), dpi=160)
    if figure is not None:
        fig.set_size_inches(fig_w, fig_h)
    fig.clear()
    fig.patch.set_facecolor(tc["fig_bg"])

    global_ylim = _compute_global_ylim(values, specs)
    if opts.y_min is not None or opts.y_max is not None:
        global_ylim = (
            opts.y_min if opts.y_min is not None else (global_ylim[0] if global_ylim else None),
            opts.y_max if opts.y_max is not None else (global_ylim[1] if global_ylim else None),
        )
    axes = fig.subplots(n_rows, n_cols_grid, squeeze=False, sharex=True, sharey=True)
    x = np.arange(len(columns))
    pass_label_added = False
    fail_label_added = False
    hl_label_added = False
    used_slots: set[tuple[int, int]] = set()

    for panel in grid["panels"]:
        r, c = panel["row"], panel["col"]
        used_slots.add((r, c))
        ax = axes[r, c]
        ids = np.flatnonzero(panel["mask"].to_numpy())
        fail_ids = [idx for idx in ids if bool(failed.iloc[idx])]
        pass_ids = [idx for idx in ids if not bool(failed.iloc[idx])]
        if len(pass_ids) > sample_limit:
            sel = np.linspace(0, len(pass_ids) - 1, sample_limit, dtype=int)
            pass_ids = [pass_ids[i] for i in sel]
            if hl_set:
                for idx in ids:
                    if not bool(failed.iloc[idx]):
                        sn_raw = sn_series.iloc[idx].strip()
                        if (sn_raw in hl_set or _norm_key(sn_raw) in hl_set) and idx not in pass_ids:
                            pass_ids.append(idx)

        base_lw = max(0.3, float(opts.line_width or 0.85))
        for idx in pass_ids:
            sn_val = sn_series.iloc[idx].strip()
            is_hl = bool(hl_set and (sn_val in hl_set or _norm_key(sn_val) in hl_set))
            if is_hl:
                lbl = f"Selected: {sn_val}" if not hl_label_added else "_nolegend_"
                hl_label_added = True
                ln = ax.plot(
                    x, values.iloc[idx].to_numpy(dtype=float),
                    color=_highlight_color_for_sn(sn_val, hl_list, opts), linewidth=2.6, alpha=1.0, zorder=8, label=lbl,
                )[0]
            else:
                lbl = tr("legend_pass", lang) if not pass_label_added else "_nolegend_"
                pass_label_added = True
                ln = ax.plot(
                    x, values.iloc[idx].to_numpy(dtype=float),
                    color=opts.pass_color,
                    linewidth=0.55 if hl_set else base_lw,
                    alpha=0.08 if hl_set else 0.30,
                    zorder=1 if hl_set else 2,
                    label=lbl,
                )[0]
            ln._unit_sn = sn_val

        for idx in fail_ids:
            sn_val = sn_series.iloc[idx].strip()
            is_hl = bool(hl_set and (sn_val in hl_set or _norm_key(sn_val) in hl_set))
            is_sel_fail = bool(sel_fail_set and (sn_val in sel_fail_set or _norm_key(sn_val) in sel_fail_set))
            if is_hl:
                lbl = f"Selected: {sn_val}" if not hl_label_added else "_nolegend_"
                hl_label_added = True
                ln = ax.plot(
                    x, values.iloc[idx].to_numpy(dtype=float),
                    color=_highlight_color_for_sn(sn_val, hl_list, opts), linewidth=2.6, alpha=1.0, zorder=8, label=lbl,
                )[0]
            elif is_sel_fail:
                lbl = tr("legend_fail", lang) if not fail_label_added else "_nolegend_"
                fail_label_added = True
                ln = ax.plot(
                    x, values.iloc[idx].to_numpy(dtype=float),
                    color=opts.fail_color if highlight_oos else opts.pass_color,
                    linewidth=max(1.7, base_lw * 2.0) if highlight_oos else base_lw,
                    alpha=0.95 if highlight_oos else 0.30,
                    zorder=7,
                    label=lbl,
                )[0]
            else:
                lbl = tr("legend_fail", lang) if not fail_label_added else "_nolegend_"
                fail_label_added = True
                ln = ax.plot(
                    x, values.iloc[idx].to_numpy(dtype=float),
                    color=opts.fail_color if highlight_oos else opts.pass_color,
                    linewidth=0.65 if hl_set else (max(1.5, base_lw * 1.9) if highlight_oos else base_lw),
                    alpha=0.12 if hl_set else (0.95 if highlight_oos else 0.30),
                    zorder=2 if hl_set else 4,
                    label=lbl,
                )[0]
            ln._unit_sn = sn_val

        _draw_specs(ax, columns, specs, panel_cols=n_cols_grid, panel_rows=n_rows, fixed_ylim=global_ylim)
        n_total_panel = len(ids)
        n_fail_panel = len(fail_ids)
        subtitle = f" (n={n_total_panel}, Fail={n_fail_panel})" if n_total_panel else " (n=0)"
        ax.set_title(f"{panel['title']}{subtitle}", fontsize=9.2, fontweight="bold", color=tc["text"], pad=_panel_title_pad(opts, 10.0))
        panel_arr = values.iloc[ids].to_numpy(dtype=float) if len(ids) else np.array([], dtype=float)
        _apply_axis_style(
            ax, opts,
            panel_values=panel_arr,
            panel_fail_count=n_fail_panel,
            panel_total=n_total_panel,
            apply_limits=True,
        )
        if "Per Factor" in (opts.caption_stats or ()) and len(ids):
            p_means = _finite_col_means(panel_arr)
            _draw_top_per_factor_means(
                ax, x, [("Mean", p_means, opts.mean_color)],
                tc=tc, n_cols_grid=n_cols_grid,
                locked_y=(opts.y_min is not None or opts.y_max is not None),
                decimals=opts.mean_decimals,
            )
        if c == 0:
            ax.set_ylabel(tr("axis_meas_value", lang), fontsize=8.5, color=tc["muted"])
        if r == n_rows - 1 or (r + 1, c) not in [(p["row"], p["col"]) for p in grid["panels"]]:
            _apply_smart_xticks(ax, columns, specs, panel_cols=n_cols_grid)
            ax.set_xlabel(tr("axis_meas_point", lang), fontsize=8.5, color=tc["muted"])

    for r in range(n_rows):
        for c in range(n_cols_grid):
            if (r, c) not in used_slots:
                axes[r, c].set_visible(False)

    title_main = tr("chart_Multi-Line Trend Chart", lang)
    fig.suptitle(f"{title_main} — {grid['subtitle']}", fontsize=12.5, fontweight="bold", color=tc["text"], y=0.985)

    handles, labels = [], []
    for ax in axes.ravel():
        if not ax.get_visible():
            continue
        h, l = ax.get_legend_handles_labels()
        for hi_item, li_item in zip(h, l):
            if li_item not in labels and li_item != "_nolegend_":
                handles.append(hi_item)
                labels.append(li_item)
    if handles:
        leg = fig.legend(
            handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.955),
            ncol=min(6, len(handles)), frameon=True, facecolor=tc["legend_bg"],
            edgecolor=tc["legend_edge"], fontsize=8.5,
        )
        for txt in leg.get_texts():
            txt.set_color(tc["text"])
    fig.tight_layout(rect=(0.01, 0.01, 0.99, 0.91 if handles else 0.945), h_pad=1.6 if _has_caption_box(opts) else 1.1)
    return fig


def render_boxplot_facets(
    data,
    columns,
    *,
    vendor_column="",
    facet_column="",
    figure=None,
    vendor_values=None,
    facet_values=None,
    spec_ranges=None,
    spec_mode="Single Spec",
    usl=None,
    lsl=None,
    target=None,
    lang: str = DEFAULT_LANGUAGE,
    stretch_x: float = 1.0,
    stretch_y: float = 1.0,
    style_opts: ChartStyleOptions | None = None,
):
    """Render Box Plot as one crisp panel per flexible Vendor / Breakdown selection."""
    configure_matplotlib_fonts(lang)
    columns = list(columns)
    if not columns:
        raise ValueError("Select at least one numeric measurement column.")
    opts = style_opts or ChartStyleOptions()
    tc = _theme_colors(opts.theme)

    values = data[columns].apply(pd.to_numeric, errors="coerce")
    specs = spec_limits_for_columns(columns, spec_mode, usl, target, lsl, spec_ranges)
    failed = compute_row_fail_mask(values, columns, specs=specs)
    grid = _resolve_facet_grid(data, vendor_column, facet_column, vendor_values, facet_values, lang=lang)
    n_rows, n_cols_grid = grid["n_rows"], grid["n_cols"]

    base_w = min(19.0, max(11.5, 5.2 * n_cols_grid + (1.4 if len(columns) > 40 else 0.0)))
    base_h = min(14.0, max(6.4, 3.8 * n_rows + 1.3))
    fig_w, fig_h = _apply_stretch_size(base_w, base_h, stretch_x, stretch_y)
    fig = figure if figure is not None else Figure(figsize=(fig_w, fig_h), dpi=160)
    if figure is not None:
        fig.set_size_inches(fig_w, fig_h)
    fig.clear()
    fig.patch.set_facecolor(tc["fig_bg"])

    global_ylim = _compute_global_ylim(values, specs)
    if opts.y_min is not None or opts.y_max is not None:
        global_ylim = (
            opts.y_min if opts.y_min is not None else (global_ylim[0] if global_ylim else None),
            opts.y_max if opts.y_max is not None else (global_ylim[1] if global_ylim else None),
        )
    axes = fig.subplots(n_rows, n_cols_grid, squeeze=False, sharey=True)
    used_slots: set[tuple[int, int]] = set()

    for panel in grid["panels"]:
        row, col = panel["row"], panel["col"]
        used_slots.add((row, col))
        ax = axes[row, col]
        mask = panel["mask"]
        distributions = [_finite_1d(values.loc[mask, name].to_numpy(dtype=float)) for name in columns]
        nonempty = [idx for idx, array in enumerate(distributions) if len(array)]
        if nonempty:
            _boxplot_with_compatible_labels(
                ax,
                [distributions[idx] for idx in nonempty],
                nonempty,
                [columns[idx] for idx in nonempty],
                showfliers=True,
                patch_artist=True,
                boxprops={"facecolor": "#1e3a8a" if opts.theme == "dark" else "#dbeafe", "edgecolor": opts.pass_color, "linewidth": 0.9},
                medianprops={"color": opts.mean_color, "linewidth": 1.3},
                whiskerprops={"color": tc["muted"], "linewidth": 0.8},
                capprops={"color": tc["muted"], "linewidth": 0.8},
                flierprops={"marker": "o", "markersize": 2.8, "markerfacecolor": opts.fail_color, "markeredgecolor": "none", "alpha": 0.7},
            )
            rng = np.random.default_rng(42)
            for idx in nonempty:
                pts = distributions[idx]
                if len(pts) > 80:
                    pts = pts[np.linspace(0, len(pts) - 1, 80, dtype=int)]
                jx = idx + rng.uniform(-0.14, 0.14, size=len(pts))
                ax.scatter(jx, pts, s=7, color=opts.pass_color, alpha=0.22, linewidths=0, zorder=3)
            p_means_line = np.array([float(np.mean(a)) if len(a) else np.nan for a in distributions])
            ax.plot(np.arange(len(columns)), p_means_line, marker="D", markersize=3.8, linewidth=1.35, color=opts.mean_color, zorder=5, label="_nolegend_")
        else:
            ax.text(0.5, 0.5, tr("no_measurements", lang), ha="center", va="center", transform=ax.transAxes, color=tc["muted"])
        _draw_specs(ax, columns, specs, panel_cols=n_cols_grid, panel_rows=n_rows, fixed_ylim=global_ylim)
        n_total_panel = int(mask.sum())
        n_fail_panel = int((mask & failed).sum())
        ax.set_title(f"{panel['title']} (n={n_total_panel})", fontsize=9.2, fontweight="bold", color=tc["text"], pad=_panel_title_pad(opts, 10.0))
        ax.set_ylabel(tr("axis_meas_value", lang), fontsize=8.5, color=tc["muted"])
        _apply_smart_xticks(ax, columns, specs, rotation=65, panel_cols=n_cols_grid)
        panel_arr = values.loc[mask].to_numpy(dtype=float) if n_total_panel else np.array([], dtype=float)
        _apply_axis_style(
            ax, opts,
            panel_values=panel_arr,
            panel_fail_count=n_fail_panel,
            panel_total=n_total_panel,
            apply_limits=True,
        )
        if "Per Factor" in (opts.caption_stats or ()) and n_total_panel:
            p_means = _finite_col_means(panel_arr)
            _draw_top_per_factor_means(
                ax, np.arange(len(columns)), [("Mean", p_means, opts.mean_color)],
                tc=tc, n_cols_grid=n_cols_grid,
                locked_y=(opts.y_min is not None or opts.y_max is not None),
                decimals=opts.mean_decimals,
            )

    for r in range(n_rows):
        for c in range(n_cols_grid):
            if (r, c) not in used_slots:
                axes[r, c].set_visible(False)

    fig.suptitle(
        f"{tr('chart_Box Plot by Vendor', lang)} — {grid['subtitle']}",
        fontsize=12.5, fontweight="bold", color=tc["text"], y=0.985,
    )
    fig.tight_layout(rect=(0.01, 0.01, 0.99, 0.945), h_pad=1.6 if _has_caption_box(opts) else 1.1)
    return fig


def render_chart(
    data,
    columns,
    chart_type,
    *,
    group_column="",
    id_column="",
    vendor_column="",
    bm_column="",
    usl=None,
    lsl=None,
    target=None,
    highlight_oos=True,
    selected_vendor="",
    sample_limit=500,
    figure=None,
    spec_ranges=None,
    spec_mode="Single Spec",
    lang: str = DEFAULT_LANGUAGE,
    stretch_x: float = 1.0,
    stretch_y: float = 1.0,
    style_opts: ChartStyleOptions | None = None,
):
    """Render any of the 7 engineering chart types with crisp styling and clear specs."""
    configure_matplotlib_fonts(lang)
    columns = list(columns)
    if not columns:
        raise ValueError("Select at least one numeric measurement column.")
    opts = style_opts or ChartStyleOptions()
    tc = _theme_colors(opts.theme)

    values = data[columns].apply(pd.to_numeric, errors="coerce")
    specs = spec_limits_for_columns(columns, spec_mode, usl, target, lsl, spec_ranges)
    failed = compute_row_fail_mask(values, columns, specs=specs)
    sn_series = (
        data[id_column].astype(str)
        if id_column and id_column in data.columns
        else pd.Series([f"Row_{i + 1}" for i in range(len(data))], index=data.index)
    )
    hl_list = _active_highlight_set(opts)
    hl_set = set(hl_list) | {_norm_key(s) for s in hl_list if _norm_key(s)}
    sel_fail_set = {_norm_key(s) for s in (opts.selected_fail_sns or ()) if _norm_key(s)} | {
        str(s).strip() for s in (opts.selected_fail_sns or ()) if str(s).strip()
    }

    base_w = min(18.0, max(12.5, 11.5 + (len(columns) * 0.08 if len(columns) > 30 else 0)))
    base_h = 7.2
    fig_w, fig_h = _apply_stretch_size(base_w, base_h, stretch_x, stretch_y)
    fig = figure if figure is not None else Figure(figsize=(fig_w, fig_h), dpi=160)
    if figure is not None:
        fig.set_size_inches(fig_w, fig_h)
    fig.clear()
    fig.patch.set_facecolor(tc["fig_bg"])

    ax = fig.add_subplot(111)
    ax.set_facecolor(tc["ax_bg"])
    x = np.arange(len(columns))
    labels = _group_labels(data, group_column) if group_column and group_column in data else None

    if chart_type == "Multi-Line Trend Chart":
        ids = np.arange(len(data))
        fail_ids = [i for i in ids if bool(failed.iloc[i])]
        pass_ids = [i for i in ids if not bool(failed.iloc[i])]
        if len(pass_ids) > sample_limit:
            sel = np.linspace(0, len(pass_ids) - 1, sample_limit, dtype=int)
            pass_ids = [pass_ids[i] for i in sel]
            if hl_set:
                for i in ids:
                    if not bool(failed.iloc[i]):
                        sn_raw = sn_series.iloc[i].strip()
                        if (sn_raw in hl_set or _norm_key(sn_raw) in hl_set) and i not in pass_ids:
                            pass_ids.append(i)
        base_lw = max(0.3, float(opts.line_width or 0.85))
        pass_lbl_done = False
        fail_lbl_done = False
        hl_lbl_done = False
        for i in pass_ids:
            sn_val = sn_series.iloc[i].strip()
            is_hl = bool(hl_set and (sn_val in hl_set or _norm_key(sn_val) in hl_set))
            if is_hl:
                lbl = f"Selected: {sn_val}" if (not hl_lbl_done or len(hl_list) <= 5) else "_nolegend_"
                hl_lbl_done = True
                ln = ax.plot(
                    x, values.iloc[i].to_numpy(dtype=float),
                    color=_highlight_color_for_sn(sn_val, hl_list, opts), alpha=1.0, linewidth=2.6, zorder=8, label=lbl,
                )[0]
            else:
                lbl = tr("legend_pass", lang) if not pass_lbl_done else "_nolegend_"
                pass_lbl_done = True
                ln = ax.plot(
                    x, values.iloc[i].to_numpy(dtype=float),
                    color=opts.pass_color,
                    alpha=0.08 if hl_set else 0.32,
                    linewidth=0.55 if hl_set else base_lw,
                    zorder=1 if hl_set else 2,
                    label=lbl,
                )[0]
            ln._unit_sn = sn_val
        for i in fail_ids:
            sn_val = sn_series.iloc[i].strip()
            is_hl = bool(hl_set and (sn_val in hl_set or _norm_key(sn_val) in hl_set))
            is_sel_fail = bool(sel_fail_set and (sn_val in sel_fail_set or _norm_key(sn_val) in sel_fail_set))
            if is_hl:
                lbl = f"Selected: {sn_val}" if (not hl_lbl_done or len(hl_list) <= 5) else "_nolegend_"
                hl_lbl_done = True
                ln = ax.plot(
                    x, values.iloc[i].to_numpy(dtype=float),
                    color=_highlight_color_for_sn(sn_val, hl_list, opts), alpha=1.0, linewidth=2.6, zorder=8, label=lbl,
                )[0]
            elif is_sel_fail:
                lbl = tr("legend_fail", lang) if not fail_lbl_done else "_nolegend_"
                fail_lbl_done = True
                ln = ax.plot(
                    x, values.iloc[i].to_numpy(dtype=float),
                    color=opts.fail_color if highlight_oos else opts.pass_color,
                    alpha=0.95 if highlight_oos else 0.32,
                    linewidth=max(1.7, base_lw * 2.0) if highlight_oos else base_lw,
                    zorder=7,
                    label=lbl,
                )[0]
            else:
                lbl = tr("legend_fail", lang) if not fail_lbl_done else "_nolegend_"
                fail_lbl_done = True
                ln = ax.plot(
                    x, values.iloc[i].to_numpy(dtype=float),
                    color=opts.fail_color if highlight_oos else opts.pass_color,
                    alpha=0.12 if hl_set else (0.95 if highlight_oos else 0.32),
                    linewidth=0.65 if hl_set else (max(1.5, base_lw * 1.9) if highlight_oos else base_lw),
                    zorder=2 if hl_set else 4,
                    label=lbl,
                )[0]
            ln._unit_sn = sn_val
        _apply_smart_xticks(ax, columns, specs)
        ax.set_xlabel(tr("axis_meas_point", lang), fontsize=9.5, color=tc["muted"])
        ax.set_ylabel(tr("axis_meas_value", lang), fontsize=9.5, color=tc["muted"])

    elif chart_type == "Box Plot by Vendor":
        distributions = [_finite_1d(values[col].to_numpy(dtype=float)) for col in columns]
        nonempty = [idx for idx, arr in enumerate(distributions) if len(arr)]
        if nonempty:
            _boxplot_with_compatible_labels(
                ax,
                [distributions[idx] for idx in nonempty],
                nonempty,
                [columns[idx] for idx in nonempty],
                showfliers=True,
                patch_artist=True,
                boxprops={"facecolor": "#1e3a8a" if opts.theme == "dark" else "#dbeafe", "edgecolor": opts.pass_color, "linewidth": 1.0},
                medianprops={"color": opts.mean_color, "linewidth": 1.4},
                whiskerprops={"color": tc["muted"], "linewidth": 0.8},
                capprops={"color": tc["muted"], "linewidth": 0.8},
                flierprops={"marker": "o", "markersize": 3, "markerfacecolor": opts.fail_color, "markeredgecolor": "none", "alpha": 0.7},
            )
            rng = np.random.default_rng(42)
            for idx in nonempty:
                pts = distributions[idx]
                if len(pts) > 100:
                    pts = pts[np.linspace(0, len(pts) - 1, 100, dtype=int)]
                jx = idx + rng.uniform(-0.14, 0.14, size=len(pts))
                ax.scatter(jx, pts, s=8, color=opts.pass_color, alpha=0.22, linewidths=0, zorder=3)
            box_means = np.array([float(np.mean(a)) if len(a) else np.nan for a in distributions])
            ax.plot(x, box_means, marker="D", markersize=4.5, linewidth=1.6, color=opts.mean_color, zorder=6, label="Mean")
        else:
            ax.text(0.5, 0.5, tr("no_measurements", lang), ha="center", va="center", transform=ax.transAxes, color=tc["muted"])
        _apply_smart_xticks(ax, columns, specs)
        ax.set_xlabel(tr("axis_meas_point", lang), fontsize=9.5, color=tc["muted"])
        ax.set_ylabel(tr("axis_meas_value", lang), fontsize=9.5, color=tc["muted"])

    elif chart_type in ("Vendor Comparison Chart", "Average Trend Chart"):
        palette = ["#2563eb", "#059669", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#4f46e5", "#65a30d"]
        vendor_mean_rows: list[tuple[str, np.ndarray, str]] = []
        if chart_type == "Vendor Comparison Chart" and labels is not None:
            names = [n for n in labels.unique() if n != "(blank)"][:8]
            k_vendors = max(1, len(names))
            total_w = min(0.76, 0.24 * k_vendors)
            box_w = total_w / k_vendors
            offsets = (np.arange(k_vendors) - (k_vendors - 1) / 2.0) * box_w
            x_f = x.astype(float)

            for idx, name in enumerate(names):
                col_hex = palette[idx % len(palette)]
                v_mask = labels.eq(name)
                v_vals = values.loc[v_mask]
                v_arrays = [_finite_1d(v_vals[c].to_numpy(dtype=float)) for c in columns]
                nonempty = [i for i, a in enumerate(v_arrays) if len(a)]
                if nonempty:
                    _boxplot_with_compatible_labels(
                        ax,
                        [v_arrays[i] for i in nonempty],
                        x_f[nonempty] + offsets[idx],
                        ["" for _ in nonempty],
                        widths=box_w * 0.82,
                        showfliers=True,
                        patch_artist=True,
                        boxprops={"facecolor": col_hex, "alpha": 0.22, "edgecolor": col_hex, "linewidth": 0.9},
                        medianprops={"color": col_hex, "linewidth": 1.3},
                        whiskerprops={"color": col_hex, "linewidth": 0.75, "alpha": 0.85},
                        capprops={"color": col_hex, "linewidth": 0.75, "alpha": 0.85},
                        flierprops={"marker": "o", "markersize": 2.4, "markerfacecolor": col_hex, "markeredgecolor": "none", "alpha": 0.55},
                    )
                means = np.array([float(np.mean(a)) if len(a) else np.nan for a in v_arrays])
                ax.plot(
                    x_f + offsets[idx], means,
                    marker="D", markersize=4.2, linewidth=1.9,
                    color=col_hex, label=f"{name} (n={int(v_mask.sum())})", zorder=6,
                )
                vendor_mean_rows.append((f"Mean({name})", means, col_hex))
            ax.set_xlim(-0.7, len(columns) - 0.3)
        else:
            col_means = _finite_col_means(values.to_numpy(dtype=float))
            ax.plot(x, col_means, marker="D", markersize=4.5, linewidth=2.0, color=opts.mean_color, label="Mean", zorder=3)
        _apply_smart_xticks(ax, columns, specs)
        ax.set_xlabel(tr("axis_meas_point", lang), fontsize=9.5, color=tc["muted"])
        ax.set_ylabel(tr("axis_meas_value", lang), fontsize=9.5, color=tc["muted"])

    elif chart_type == "Histogram":
        flat = _finite_1d(values.to_numpy())
        if len(flat):
            ax.hist(flat, bins="fd", color=opts.pass_color, edgecolor=tc["fig_bg"], alpha=0.85, linewidth=0.5)
        else:
            ax.text(0.5, 0.5, tr("no_measurements", lang), ha="center", va="center", transform=ax.transAxes, color=tc["muted"])
        x_tr = ax.get_xaxis_transform()
        for sp in specs[:1]:
            if sp.get("USL") is not None:
                ax.axvline(sp["USL"], color=opts.fail_color, linestyle="--", linewidth=1.6, label="_nolegend_")
                ax.text(sp["USL"], 0.98, f"USL {sp['USL']:g}", transform=x_tr, color=opts.fail_color, fontsize=7.5, fontweight="bold", ha="center", va="top", bbox=dict(boxstyle="round,pad=0.15", facecolor=tc["ax_bg"], edgecolor=opts.fail_color, alpha=0.9))
            if sp.get("LSL") is not None:
                ax.axvline(sp["LSL"], color=opts.fail_color, linestyle="--", linewidth=1.6, label="_nolegend_")
                ax.text(sp["LSL"], 0.89, f"LSL {sp['LSL']:g}", transform=x_tr, color=opts.fail_color, fontsize=7.5, fontweight="bold", ha="center", va="top", bbox=dict(boxstyle="round,pad=0.15", facecolor=tc["ax_bg"], edgecolor=opts.fail_color, alpha=0.9))
            if sp.get("Target") is not None:
                ax.axvline(sp["Target"], color="#16a34a", linestyle="-.", linewidth=1.4, label="_nolegend_")
                ax.text(sp["Target"], 0.80, f"{sp['Target']:g}", transform=x_tr, color="#16a34a", fontsize=7.5, fontweight="bold", ha="center", va="top", bbox=dict(boxstyle="round,pad=0.15", facecolor=tc["ax_bg"], edgecolor="#16a34a", alpha=0.9))
        ax.set_xlabel(tr("axis_meas_value", lang), fontsize=9.5, color=tc["muted"])
        ax.set_ylabel(tr("axis_frequency", lang), fontsize=9.5, color=tc["muted"])

    elif chart_type == "Scatter Plot":
        if len(columns) < 2:
            raise ValueError("Select at least two measurements for scatter plot.")
        xv = values.iloc[:, 0].to_numpy(dtype=float)
        yv = values.iloc[:, 1].to_numpy(dtype=float)
        fin_mask = np.isfinite(xv) & np.isfinite(yv)
        if fin_mask.any():
            colors = np.where((failed.to_numpy() & highlight_oos)[fin_mask], opts.fail_color, opts.pass_color)
            ax.scatter(xv[fin_mask], yv[fin_mask], c=colors, alpha=0.68, s=26, edgecolors=tc["fig_bg"], linewidths=0.3)
        else:
            ax.text(0.5, 0.5, tr("no_measurements", lang), ha="center", va="center", transform=ax.transAxes, color=tc["muted"])
        ax.set_xlabel(columns[0], fontsize=9.5, color=tc["muted"])
        ax.set_ylabel(columns[1], fontsize=9.5, color=tc["muted"])

    elif chart_type == "Control/SPC Chart":
        raw_series = values.iloc[:, 0].to_numpy(dtype=float)
        series = np.where(np.isfinite(raw_series), raw_series, np.nan)
        fin = series[np.isfinite(series)]
        mean = float(np.mean(fin)) if fin.size else np.nan
        sd = float(np.std(fin, ddof=1)) if fin.size > 1 else np.nan
        if fin.size:
            ax.plot(np.arange(len(series)), series, color=opts.mean_color, linewidth=1.0, alpha=0.9)
        else:
            ax.text(0.5, 0.5, tr("no_measurements", lang), ha="center", va="center", transform=ax.transAxes, color=tc["muted"])
        if np.isfinite(mean):
            ax.axhline(mean, color="#16a34a", linewidth=1.4, label=f"CL ({mean:.4g})")
        if np.isfinite(sd) and sd > 0:
            ax.axhline(mean + 3 * sd, color=opts.fail_color, linestyle="--", linewidth=1.3, label=f"UCL ({mean + 3 * sd:.4g})")
            ax.axhline(mean - 3 * sd, color=opts.fail_color, linestyle="--", linewidth=1.3, label=f"LCL ({mean - 3 * sd:.4g})")
        ax.set_xlabel(id_column or tr("axis_unit_row", lang), fontsize=9.5, color=tc["muted"])
        ax.set_ylabel(columns[0], fontsize=9.5, color=tc["muted"])
    else:
        raise ValueError(f"Unsupported chart type: {chart_type}")

    if chart_type not in ("Control/SPC Chart", "Histogram", "Scatter Plot"):
        _draw_specs(ax, columns, specs, panel_cols=1, panel_rows=1)

    _apply_axis_style(
        ax, opts,
        panel_values=values.to_numpy(dtype=float),
        panel_fail_count=int(failed.sum()),
        panel_total=len(data),
        apply_limits=True,
    )

    locked_y = opts.y_min is not None or opts.y_max is not None
    n_pf_rows = 0
    if chart_type == "Vendor Comparison Chart" and labels is not None and vendor_mean_rows:
        _draw_top_per_factor_means(ax, x, vendor_mean_rows, tc=tc, n_cols_grid=1, locked_y=locked_y, decimals=opts.mean_decimals)
        n_pf_rows = len(vendor_mean_rows)
    elif chart_type in ("Multi-Line Trend Chart", "Box Plot by Vendor", "Average Trend Chart") and "Per Factor" in (opts.caption_stats or ()):
        col_means = _finite_col_means(values.to_numpy(dtype=float))
        _draw_top_per_factor_means(ax, x, [("Mean", col_means, opts.mean_color)], tc=tc, n_cols_grid=1, locked_y=locked_y, decimals=opts.mean_decimals)
        n_pf_rows = 1

    handles, leg_labels = ax.get_legend_handles_labels()
    if handles:
        leg_y = _per_factor_strip_bottom(n_pf_rows, len(columns), n_cols_grid=1, decimals=opts.mean_decimals) if n_pf_rows else 1.0
        leg = ax.legend(
            handles, leg_labels, loc="upper left", bbox_to_anchor=(1.01, leg_y), frameon=True,
            facecolor=tc["legend_bg"], edgecolor=tc["legend_edge"], fontsize=8.5,
        )
        for txt in leg.get_texts():
            txt.set_color(tc["text"])

    vendor_title = group_column or tr("all_units", lang)
    ax.set_title(
        f"{tr(f'chart_{chart_type}', lang)} — {vendor_title}",
        fontsize=12, fontweight="bold", color=tc["text"], pad=_panel_title_pad(opts, 14.0),
    )
    fig.tight_layout()
    return fig


def _round_frame(frame):
    if frame is None or not isinstance(frame, pd.DataFrame):
        return frame
    result = frame.copy()
    for col in result.select_dtypes(include="number").columns:
        result[col] = result[col].round(4)
    return result


def export_engineering_charts(
    output_path,
    figures,
    stats,
    overall,
    vendors,
    spec_analysis,
    spc_metrics=None,
    mapped_data=None,
    failures=None,
    include_charts=True,
    include_summary=True,
    include_stats=True,
    include_failures=True,
    include_data=True,
):
    path = Path(output_path).with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = load_workbook(path) if path.exists() else Workbook()
    if workbook.sheetnames == ["Sheet"] and workbook["Sheet"]["A1"].value is None:
        workbook.remove(workbook.active)

    def add_table(name, frame):
        if name in workbook.sheetnames:
            del workbook[name]
        sheet = workbook.create_sheet(name)
        if frame is None or frame.empty:
            return
        rounded = _round_frame(frame)
        for j, column in enumerate(rounded.columns, 1):
            sheet.cell(1, j, str(column))
        for i, row in enumerate(rounded.itertuples(index=False, name=None), 2):
            for j, value in enumerate(row, 1):
                if isinstance(value, np.generic):
                    value = value.item()
                sheet.cell(i, j, None if pd.isna(value) else value)

    if include_charts:
        if "Charts" in workbook.sheetnames:
            del workbook["Charts"]
        sheet = workbook.create_sheet("Charts")
        items = list(figures.items()) if isinstance(figures, dict) else [("Chart", figures)]
        row_cursor = 1
        for name, figure in items:
            sheet.cell(row_cursor, 1, str(name))
            buffer = BytesIO()
            figure.savefig(buffer, format="png", dpi=200, bbox_inches="tight", facecolor="#ffffff")
            buffer.seek(0)
            with PILImage.open(buffer) as pil_img:
                img_w, img_h = pil_img.size
            buffer.seek(0)
            image = XLImage(buffer)
            target_w = 960
            target_h = max(320, int(target_w * (img_h / max(1, img_w))))
            image.width = target_w
            image.height = target_h
            image.anchor = f"A{row_cursor + 1}"
            sheet.add_image(image)
            row_cursor += max(26, int(target_h / 19) + 4)

    if include_stats:
        add_table("EngineeringStats", stats)
    if include_summary:
        add_table("VendorCommonality", vendors)
    if include_failures:
        add_table("FailSNList", failures)
    add_table("SpecAnalysis", spec_analysis)
    if spc_metrics is not None:
        add_table("SPCMetrics", spc_metrics)
    if include_data and mapped_data is not None:
        add_table("MappedUnits", mapped_data)
    workbook.save(path)
    return path


def render_topsub_fatp_boxplot(
    topsub_df: pd.DataFrame,
    fatp_df: pd.DataFrame,
    paired_points: list[tuple[str, str, str]],
    *,
    specs=None,
    usl=None,
    target=None,
    lsl=None,
    spec_mode: str = "Single Spec",
    figure=None,
    lang: str = DEFAULT_LANGUAGE,
    stretch_x: float = 1.0,
    stretch_y: float = 1.0,
    subtitle: str = "",
    vendor_column: str = "",
    facet_column: str = "",
    vendor_values: list[str] | None = None,
    facet_values: list[str] | None = None,
    style_opts: ChartStyleOptions | None = None,
):
    """Render paired Box Plot comparing Top Sub vs FATP Fleet with optional Vendor/Breakdown faceting & JMP style."""
    configure_matplotlib_fonts(lang)
    if not paired_points:
        raise ValueError("Select at least one paired measurement point.")
    opts = style_opts or ChartStyleOptions()
    tc = _theme_colors(opts.theme)

    labels = [lbl for lbl, _ts, _fatp in paired_points]
    ts_cols = [ts for _lbl, ts, _fatp in paired_points]
    fatp_cols = [fc for _lbl, _ts, fc in paired_points]

    ts_vals_all = topsub_df[ts_cols].apply(pd.to_numeric, errors="coerce")
    fatp_vals_all = fatp_df[fatp_cols].apply(pd.to_numeric, errors="coerce")
    specs_resolved = specs if specs is not None else spec_limits_for_columns(labels, spec_mode, usl, target, lsl, None)

    has_breakdown = bool(
        (vendor_column and vendor_column in fatp_df.columns)
        or (facet_column and facet_column in fatp_df.columns)
    )
    if has_breakdown:
        grid = _resolve_facet_grid(fatp_df, vendor_column, facet_column, vendor_values, facet_values, lang=lang)
    else:
        grid = {
            "mode": "single",
            "panels": [{"row": 0, "col": 0, "mask": pd.Series(True, index=fatp_df.index), "title": "", "vendor": "", "facet": ""}],
            "n_rows": 1,
            "n_cols": 1,
            "subtitle": subtitle,
        }

    n = len(labels)
    n_rows, n_cols_grid = grid["n_rows"], grid["n_cols"]
    if n_rows == 1 and n_cols_grid == 1:
        base_w = min(22.0, max(13.0, 0.42 * n + 4.5))
        base_h = 7.8
    else:
        base_w = min(24.0, max(13.0, 6.5 * n_cols_grid + 2.5))
        base_h = min(15.0, max(6.8, 4.4 * n_rows + 1.5))

    fig_w, fig_h = _apply_stretch_size(base_w, base_h, stretch_x, stretch_y)
    fig = figure if figure is not None else Figure(figsize=(fig_w, fig_h), dpi=160)
    if figure is not None:
        fig.set_size_inches(fig_w, fig_h)
    fig.clear()
    fig.patch.set_facecolor(tc["fig_bg"])

    axes = fig.subplots(n_rows, n_cols_grid, squeeze=False, sharey=(n_rows * n_cols_grid > 1))
    x = np.arange(n, dtype=float)
    ts_color = opts.pass_color or "#2563eb"
    fatp_color = opts.fail_color or "#dc2626"
    used_slots: set[tuple[int, int]] = set()
    global_ylim = _compute_global_ylim(pd.concat([ts_vals_all.reset_index(drop=True), fatp_vals_all.reset_index(drop=True)], axis=1), specs_resolved)
    if opts.y_min is not None or opts.y_max is not None:
        global_ylim = (
            opts.y_min if opts.y_min is not None else (global_ylim[0] if global_ylim else None),
            opts.y_max if opts.y_max is not None else (global_ylim[1] if global_ylim else None),
        )

    for panel in grid["panels"]:
        r, c = panel["row"], panel["col"]
        used_slots.add((r, c))
        ax = axes[r, c]
        mask_arr = panel["mask"].to_numpy()
        ts_vals = ts_vals_all.iloc[mask_arr]
        fatp_vals = fatp_vals_all.iloc[mask_arr]

        ts_arrays = [_finite_1d(ts_vals[col].to_numpy(dtype=float)) for col in ts_cols]
        fatp_arrays = [_finite_1d(fatp_vals[col].to_numpy(dtype=float)) for col in fatp_cols]
        ts_nonempty = [i for i, a in enumerate(ts_arrays) if len(a)]
        fatp_nonempty = [i for i, a in enumerate(fatp_arrays) if len(a)]

        if ts_nonempty:
            _boxplot_with_compatible_labels(
                ax,
                [ts_arrays[i] for i in ts_nonempty],
                x[ts_nonempty] - 0.16,
                ["" for _ in ts_nonempty],
                widths=0.27,
                showfliers=True,
                patch_artist=True,
                boxprops={"facecolor": "#1e3a8a" if opts.theme == "dark" else "#eff6ff", "edgecolor": ts_color, "linewidth": 0.95},
                medianprops={"color": ts_color, "linewidth": 1.25},
                whiskerprops={"color": ts_color, "linewidth": 0.8},
                capprops={"color": ts_color, "linewidth": 0.8},
                flierprops={"marker": "o", "markersize": 2.8, "markerfacecolor": ts_color, "markeredgecolor": "none", "alpha": 0.72},
            )
        if fatp_nonempty:
            _boxplot_with_compatible_labels(
                ax,
                [fatp_arrays[i] for i in fatp_nonempty],
                x[fatp_nonempty] + 0.16,
                ["" for _ in fatp_nonempty],
                widths=0.27,
                showfliers=True,
                patch_artist=True,
                boxprops={"facecolor": "#7f1d1d" if opts.theme == "dark" else "#fef2f2", "edgecolor": fatp_color, "linewidth": 0.95},
                medianprops={"color": fatp_color, "linewidth": 1.25},
                whiskerprops={"color": fatp_color, "linewidth": 0.8},
                capprops={"color": fatp_color, "linewidth": 0.8},
                flierprops={"marker": "o", "markersize": 2.8, "markerfacecolor": fatp_color, "markeredgecolor": "none", "alpha": 0.72},
            )

        ts_means = np.array([float(np.mean(a)) if len(a) else np.nan for a in ts_arrays])
        fatp_means = np.array([float(np.mean(a)) if len(a) else np.nan for a in fatp_arrays])
        ax.plot(x - 0.16, ts_means, color=ts_color, linewidth=1.9, marker="o", markersize=3.2, zorder=7, label="Mean (Top Sub)" if (r == 0 and c == 0) else "_nolegend_")
        ax.plot(x + 0.16, fatp_means, color=fatp_color, linewidth=1.9, marker="o", markersize=3.2, zorder=7, label="Mean (FATP Fleet)" if (r == 0 and c == 0) else "_nolegend_")

        _draw_specs(ax, labels, specs_resolved, panel_cols=n_cols_grid, panel_rows=n_rows, fixed_ylim=global_ylim)
        ax.set_xlim(-0.7, n - 0.3)

        _apply_smart_xticks(ax, labels, specs_resolved, rotation=60, panel_cols=n_cols_grid)
        if c == 0:
            ax.set_ylabel(tr("axis_meas_value", lang), fontsize=9.0, color=tc["muted"])
        if r == n_rows - 1 or (r + 1, c) not in [(p["row"], p["col"]) for p in grid["panels"]]:
            ax.set_xlabel(tr("axis_meas_point", lang), fontsize=9.0, color=tc["muted"])

        n_panel = int(mask_arr.sum())
        if panel["title"]:
            ax.set_title(f"{panel['title']} (n={n_panel})", fontsize=9.5, fontweight="bold", color=tc["text"], pad=_panel_title_pad(opts, 10.0))
        panel_arr = fatp_vals.to_numpy(dtype=float) if n_panel else np.array([], dtype=float)
        _apply_axis_style(ax, opts, panel_values=panel_arr, panel_total=n_panel, apply_limits=True)
        _draw_top_per_factor_means(
            ax,
            x,
            [("Mean(Top Sub)", ts_means, ts_color), ("Mean(FATP)", fatp_means, fatp_color)],
            tc=tc,
            n_cols_grid=n_cols_grid,
            locked_y=(opts.y_min is not None or opts.y_max is not None),
            decimals=opts.mean_decimals,
        )

    for r in range(n_rows):
        for c in range(n_cols_grid):
            if (r, c) not in used_slots:
                axes[r, c].set_visible(False)

    box_ts_patch = mpatches.Patch(facecolor="#1e3a8a" if opts.theme == "dark" else "#eff6ff", edgecolor=ts_color, label=f"Top Sub (n={len(topsub_df)})")
    box_fatp_patch = mpatches.Patch(facecolor="#7f1d1d" if opts.theme == "dark" else "#fef2f2", edgecolor=fatp_color, label=f"FATP Fleet (n={len(fatp_df)})")
    handles, leg_labels = axes[0, 0].get_legend_handles_labels()
    handles = [box_ts_patch, box_fatp_patch, *handles]
    leg_labels = [box_ts_patch.get_label(), box_fatp_patch.get_label(), *leg_labels]

    title_txt = tr("ts_chart_boxplot", lang)
    sub_lbl = subtitle or (grid["subtitle"] if has_breakdown else "")
    if sub_lbl:
        title_txt = f"{title_txt} — {sub_lbl}"

    if n_rows == 1 and n_cols_grid == 1:
        leg_y = _per_factor_strip_bottom(2, len(labels), n_cols_grid=1, decimals=opts.mean_decimals)
        leg = axes[0, 0].legend(handles, leg_labels, loc="upper left", bbox_to_anchor=(1.01, leg_y), frameon=True, facecolor=tc["legend_bg"], edgecolor=tc["legend_edge"], fontsize=8.5)
        for txt in leg.get_texts():
            txt.set_color(tc["text"])
        axes[0, 0].set_title(title_txt, fontsize=12.5, fontweight="bold", color=tc["text"], pad=_panel_title_pad(opts, 12.0))
        fig.tight_layout()
    else:
        fig.suptitle(title_txt, fontsize=12.5, fontweight="bold", color=tc["text"], y=0.985)
        leg = fig.legend(handles, leg_labels, loc="upper center", bbox_to_anchor=(0.5, 0.955), ncol=min(6, len(handles)), frameon=True, facecolor=tc["legend_bg"], edgecolor=tc["legend_edge"], fontsize=8.5)
        for txt in leg.get_texts():
            txt.set_color(tc["text"])
        fig.tight_layout(rect=(0.01, 0.01, 0.99, 0.91), h_pad=1.6 if _has_caption_box(opts) else 1.1)
    return fig


def render_topsub_fatp_fail_lines(
    topsub_df: pd.DataFrame,
    fatp_df: pd.DataFrame,
    paired_points: list[tuple[str, str, str]],
    fail_sns: list[str],
    *,
    specs=None,
    usl=None,
    target=None,
    lsl=None,
    spec_mode: str = "Single Spec",
    figure=None,
    lang: str = DEFAULT_LANGUAGE,
    stretch_x: float = 1.0,
    stretch_y: float = 1.0,
    style_opts: ChartStyleOptions | None = None,
    sn_aliases: dict[str, str] | None = None,
):
    """Render side-by-side trajectory panels for Fail SNs comparing Top Sub (red) vs FATP Fleet (blue)."""
    configure_matplotlib_fonts(lang)
    if not paired_points:
        raise ValueError("Select at least one paired measurement point.")
    opts = style_opts or ChartStyleOptions()
    tc = _theme_colors(opts.theme)

    labels = [lbl for lbl, _ts, _fatp in paired_points]
    ts_cols = [ts for _lbl, ts, _fatp in paired_points]
    fatp_cols = [fc for _lbl, _ts, fc in paired_points]
    specs_resolved = specs if specs is not None else spec_limits_for_columns(labels, spec_mode, usl, target, lsl, None)

    alias_map = {_norm_key(k): _norm_key(v) for k, v in (sn_aliases or {}).items() if _norm_key(k) and _norm_key(v)}
    hl_list = _active_highlight_set(opts)
    hl_resolved = [alias_map.get(_norm_key(s), _norm_key(s)) for s in hl_list if _norm_key(s)]
    resolved_sns = [alias_map.get(_norm_key(s), _norm_key(s)) for s in fail_sns if _norm_key(s)]
    unique_sns = list(dict.fromkeys(s for s in (*resolved_sns, *hl_resolved) if s))
    if not unique_sns:
        fig_w, fig_h = _apply_stretch_size(12.0, 6.2, stretch_x, stretch_y)
        fig = figure if figure is not None else Figure(figsize=(fig_w, fig_h), dpi=160)
        if figure is not None:
            fig.set_size_inches(fig_w, fig_h)
        fig.clear()
        fig.patch.set_facecolor(tc["fig_bg"])
        ax = fig.add_subplot(111)
        ax.text(0.5, 0.5, tr("ts_no_fail_units", lang), ha="center", va="center", fontsize=12, color=tc["muted"], transform=ax.transAxes)
        ax.set_axis_off()
        return fig

    ts_by_key = topsub_df.copy()
    ts_by_key["__k"] = ts_by_key["__unit_key"].map(_norm_key) if "__unit_key" in ts_by_key else ts_by_key.iloc[:, 0].map(_norm_key)
    ts_by_key = ts_by_key.drop_duplicates("__k", keep="last").set_index("__k")

    fatp_by_key = fatp_df.copy()
    fatp_by_key["__k"] = fatp_by_key["__unit_key"].map(_norm_key) if "__unit_key" in fatp_by_key else fatp_by_key.iloc[:, 0].map(_norm_key)
    fatp_by_key = fatp_by_key.drop_duplicates("__k", keep="last").set_index("__k")

    shown_sns = unique_sns[:12]
    n_panels = len(shown_sns)
    n_cols_grid = min(3, n_panels) if n_panels > 2 else n_panels
    n_rows = int(np.ceil(n_panels / n_cols_grid))

    base_w = min(22.0, max(12.0, 5.8 * n_cols_grid))
    base_h = min(15.0, max(6.2, 4.4 * n_rows + 1.1))
    fig_w, fig_h = _apply_stretch_size(base_w, base_h, stretch_x, stretch_y)
    fig = figure if figure is not None else Figure(figsize=(fig_w, fig_h), dpi=160)
    if figure is not None:
        fig.set_size_inches(fig_w, fig_h)
    fig.clear()
    fig.patch.set_facecolor(tc["fig_bg"])

    ts_numeric = ts_by_key.reindex(shown_sns)[ts_cols].apply(pd.to_numeric, errors="coerce")
    fatp_numeric = fatp_by_key.reindex(shown_sns)[fatp_cols].apply(pd.to_numeric, errors="coerce")
    combined = pd.concat([ts_numeric.reset_index(drop=True), fatp_numeric.reset_index(drop=True)], axis=1)
    global_ylim = _compute_global_ylim(combined, specs_resolved)
    if opts.y_min is not None or opts.y_max is not None:
        global_ylim = (
            opts.y_min if opts.y_min is not None else (global_ylim[0] if global_ylim else None),
            opts.y_max if opts.y_max is not None else (global_ylim[1] if global_ylim else None),
        )

    axes = fig.subplots(n_rows, n_cols_grid, squeeze=False, sharex=True, sharey=True)
    x = np.arange(len(labels))
    fatp_color = opts.pass_color or "#2563eb"
    ts_color = opts.fail_color or "#dc2626"
    hl_set = set(hl_list) | {_norm_key(s) for s in hl_list if _norm_key(s)} | set(hl_resolved)
    sel_fail_resolved = {alias_map.get(_norm_key(s), _norm_key(s)) for s in (opts.selected_fail_sns or ()) if _norm_key(s)}

    for idx_panel, sn_key in enumerate(shown_sns):
        r, c = divmod(idx_panel, n_cols_grid)
        ax = axes[r, c]
        is_hl = bool(hl_set and (sn_key in hl_set or _norm_key(sn_key) in hl_set))
        is_sel_fail = bool(sel_fail_resolved and (_norm_key(sn_key) in sel_fail_resolved or sn_key in sel_fail_resolved))
        dim_alpha = 0.18 if (hl_set and not is_hl and not is_sel_fail) else 1.0
        lw = 2.6 if is_hl else 1.8
        hl_col = _highlight_color_for_sn(sn_key, hl_list, opts) if is_hl else fatp_color

        panel_vals_list = []
        if sn_key in fatp_numeric.index:
            y_fatp = fatp_numeric.loc[sn_key].to_numpy(dtype=float)
            panel_vals_list.append(y_fatp)
            ln = ax.plot(x, y_fatp, color=hl_col, linewidth=lw, alpha=dim_alpha, label="FATP Fleet" if idx_panel == 0 else "_nolegend_", zorder=6 if is_hl else 4)[0]
            ln._unit_sn = sn_key
        if sn_key in ts_numeric.index:
            y_ts = ts_numeric.loc[sn_key].to_numpy(dtype=float)
            panel_vals_list.append(y_ts)
            ln = ax.plot(x, y_ts, color=ts_color, linewidth=lw, alpha=dim_alpha, linestyle="--" if is_hl else "-", label="Top Sub" if idx_panel == 0 else "_nolegend_", zorder=6 if is_hl else 4)[0]
            ln._unit_sn = sn_key

        _draw_specs(ax, labels, specs_resolved, panel_cols=n_cols_grid, panel_rows=n_rows, fixed_ylim=global_ylim)
        ax.set_title(
            f"SN: {sn_key}", fontsize=9.8, fontweight="bold", color=tc["text"], pad=_panel_title_pad(opts, 10.0),
            bbox=dict(boxstyle="round,pad=0.25", facecolor=tc["caption_bg"], edgecolor=hl_col if is_hl else tc["caption_edge"], linewidth=1.4 if is_hl else 0.7),
        )
        panel_arr = np.concatenate(panel_vals_list) if panel_vals_list else np.array([], dtype=float)
        _apply_axis_style(ax, opts, panel_values=panel_arr, panel_total=1, apply_limits=True)
        if "Per Factor" in (opts.caption_stats or ()) and panel_vals_list:
            rows_pf = []
            if sn_key in fatp_numeric.index:
                rows_pf.append(("FATP", fatp_numeric.loc[sn_key].to_numpy(dtype=float), hl_col))
            if sn_key in ts_numeric.index:
                rows_pf.append(("TopSub", ts_numeric.loc[sn_key].to_numpy(dtype=float), ts_color))
            _draw_top_per_factor_means(
                ax, x, rows_pf, tc=tc, n_cols_grid=n_cols_grid,
                locked_y=(opts.y_min is not None or opts.y_max is not None),
                decimals=opts.mean_decimals,
            )
        if c == 0:
            ax.set_ylabel(tr("axis_meas_value", lang), fontsize=8.5, color=tc["muted"])
        if r == n_rows - 1:
            _apply_smart_xticks(ax, labels, specs_resolved, rotation=70, panel_cols=n_cols_grid)
            ax.set_xlabel(tr("axis_meas_point", lang), fontsize=8.5, color=tc["muted"])

    for idx_extra in range(n_panels, n_rows * n_cols_grid):
        r, c = divmod(idx_extra, n_cols_grid)
        axes[r, c].set_visible(False)

    fig.suptitle(tr("ts_chart_fail_lines", lang), fontsize=12.5, fontweight="bold", color=tc["text"], y=0.985)
    handles, leg_labels = axes[0, 0].get_legend_handles_labels()
    if handles:
        leg = fig.legend(handles, leg_labels, loc="upper center", bbox_to_anchor=(0.5, 0.955), ncol=min(5, len(handles)),
                         frameon=True, facecolor=tc["legend_bg"], edgecolor=tc["legend_edge"], fontsize=8.5)
        for txt in leg.get_texts():
            txt.set_color(tc["text"])
    fig.tight_layout(rect=(0.01, 0.01, 0.99, 0.91 if handles else 0.945), h_pad=1.6 if _has_caption_box(opts) else 1.1)
    return fig


def _style_pdf_table(ax, df: pd.DataFrame, bbox: list[float], *, col_widths: list[float] | None = None, highlight_fail: bool = True):
    """Render a crisp publication-grade Matplotlib table inside bbox."""
    shown = df.fillna("").astype(str)
    tbl = ax.table(
        cellText=shown.values,
        colLabels=[str(c) for c in shown.columns],
        colWidths=col_widths,
        loc="upper left",
        bbox=bbox,
        cellLoc="center",
    )
    tbl.auto_set_font_size(False)
    n_cols = len(shown.columns)
    font_sz = 8.5 if n_cols <= 8 else max(6.8, 8.5 - (n_cols - 8) * 0.25)
    tbl.set_fontsize(font_sz)

    for (row, col), cell in tbl.get_celld().items():
        cell.set_edgecolor("#cbd5e1")
        cell.set_linewidth(0.55)
        if row == 0:
            cell.set_facecolor("#1e3a8a")
            cell.set_text_props(color="#ffffff", fontweight="bold", fontsize=font_sz)
        else:
            cell.set_facecolor("#f8fafc" if row % 2 == 1 else "#ffffff")
            col_name = str(shown.columns[col])
            cell_txt = cell.get_text().get_text()
            is_bad = False
            if highlight_fail and "Fail" in col_name and "%" not in col_name:
                try:
                    is_bad = float(cell_txt.replace(",", "")) > 0
                except ValueError:
                    is_bad = False
            cell.set_text_props(color="#dc2626" if is_bad else "#1e293b", fontweight="bold" if is_bad else "normal")
            if col == 0 or col_name in {"Measurement Point", "Vendor", "Breakdown", "Fail SN", "Fail position"}:
                cell._loc = "left"
    return tbl


def _add_pdf_chrome(fig, title: str, subtitle: str, page_num: int, total_pages: int):
    """Draw consistent executive header banner and page footer on a PDF report page."""
    ax_bg = fig.add_axes([0, 0, 1, 1], zorder=-1)
    ax_bg.axis("off")
    # Top navy banner
    ax_bg.add_patch(mpatches.Rectangle((0, 0.915), 1.0, 0.085, transform=ax_bg.transAxes, facecolor="#0f172a", edgecolor="none"))
    ax_bg.add_patch(mpatches.Rectangle((0, 0.912), 1.0, 0.004, transform=ax_bg.transAxes, facecolor="#2563eb", edgecolor="none"))
    ax_bg.text(0.025, 0.962, title, transform=ax_bg.transAxes, color="#ffffff", fontsize=14, fontweight="bold", va="center")
    ax_bg.text(0.025, 0.931, subtitle, transform=ax_bg.transAxes, color="#93c5fd", fontsize=9, va="center")
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    ax_bg.text(0.975, 0.950, f"{APP_NAME} {APP_VERSION_TAG}  ·  {timestamp}", transform=ax_bg.transAxes,
               color="#cbd5e1", fontsize=8.5, ha="right", va="center")
    # Footer
    ax_bg.plot([0.025, 0.975], [0.042, 0.042], color="#e2e8f0", linewidth=0.8, transform=ax_bg.transAxes)
    ax_bg.text(0.025, 0.023, f"{APP_DISPLAY_TITLE} — {APP_AUTHOR}", transform=ax_bg.transAxes, color="#64748b", fontsize=8, va="center")
    ax_bg.text(0.975, 0.023, f"Page {page_num} / {total_pages}", transform=ax_bg.transAxes, color="#475569", fontsize=8, fontweight="bold", ha="right", va="center")


def export_pdf_report(
    output_path,
    figures,
    summary,
    overall,
    title=f"{APP_DISPLAY_TITLE} Report",
    stats=None,
    failures=None,
    include_charts=True,
    include_summary=True,
    include_stats=True,
    include_failures=True,
    lang: str = DEFAULT_LANGUAGE,
):
    """Export a clean, paginated A4 landscape executive PDF report with unified fonts & KPIs."""
    configure_matplotlib_fonts(lang)
    path = Path(output_path).with_suffix(".pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    chart_items = list(figures.items()) if isinstance(figures, dict) else [("Chart", figures)]

    # Pre-plan pages so Page X / N is exact
    pages: list[tuple[str, object]] = []
    if include_stats or (include_summary and summary is not None and not summary.empty):
        sum_df = _round_frame(summary) if (include_summary and summary is not None and not summary.empty) else pd.DataFrame()
        pages.append(("exec_summary", sum_df.iloc[:15] if not sum_df.empty else sum_df))
        for start in range(15, len(sum_df), 22):
            pages.append(("summary_cont", sum_df.iloc[start:start + 22]))

    if include_charts:
        for chart_name, fig_obj in chart_items:
            pages.append(("chart", (chart_name, fig_obj)))

    if include_stats and stats is not None and not stats.empty:
        st_df = _round_frame(stats)
        for start in range(0, len(st_df), 20):
            pages.append(("stats_table", st_df.iloc[start:start + 20]))

    if include_failures and failures is not None and not failures.empty:
        fl_df = _round_frame(failures)
        for start in range(0, len(fl_df), 22):
            pages.append(("fail_table", fl_df.iloc[start:start + 22]))

    if not pages:
        pages.append(("exec_summary", pd.DataFrame()))

    total_pages = len(pages)
    with PdfPages(path) as pdf:
        for page_idx, (kind, payload) in enumerate(pages, start=1):
            fig = Figure(figsize=(11.69, 8.27), dpi=160)
            fig.patch.set_facecolor("#ffffff")

            if kind == "exec_summary":
                _add_pdf_chrome(fig, title, "Executive Summary & Vendor Pass/Fail Commonality", page_idx, total_pages)
                ax = fig.add_axes([0.025, 0.06, 0.95, 0.83])
                ax.axis("off")
                y_cur = 0.96

                # 6 KPI Summary Cards
                if overall:
                    cnt = overall.get("Count", 0)
                    passed = overall.get("Pass", 0)
                    failed = overall.get("Fail", 0)
                    yld = overall.get("Yield %", np.nan)
                    mean_v = overall.get("Mean", np.nan)
                    sd_v = overall.get("Std Dev", np.nan)
                    cpk_v = overall.get("Cpk", np.nan)
                    ppk_v = overall.get("Ppk", np.nan)
                    kpis = [
                        ("Total Points", f"{int(cnt):,}" if pd.notna(cnt) else "—", "#1e3a8a", "#eff6ff"),
                        ("Pass", f"{int(passed):,}" if pd.notna(passed) else "—", "#15803d", "#f0fdf4"),
                        ("Fail", f"{int(failed):,}" if pd.notna(failed) else "—", "#dc2626" if (pd.notna(failed) and failed > 0) else "#334155", "#fef2f2" if (pd.notna(failed) and failed > 0) else "#f8fafc"),
                        ("Yield %", f"{yld:.2f}%" if pd.notna(yld) and np.isfinite(yld) else "N/A", "#1d4ed8", "#eff6ff"),
                        ("Mean / SD", f"{mean_v:.4g} ± {sd_v:.3g}" if pd.notna(mean_v) and pd.notna(sd_v) else "—", "#0f172a", "#f8fafc"),
                        ("Cpk / Ppk", f"{cpk_v:.2f} / {ppk_v:.2f}" if pd.notna(cpk_v) and pd.notna(ppk_v) else "N/A", "#0f172a", "#f8fafc"),
                    ]
                    card_w = 0.155
                    gap = (1.0 - 6 * card_w) / 5.0
                    for k_i, (k_lbl, k_val, fg, bg) in enumerate(kpis):
                        cx = k_i * (card_w + gap)
                        card = mpatches.FancyBboxPatch(
                            (cx, y_cur - 0.145), card_w, 0.135,
                            boxstyle="round,pad=0.008,rounding_size=0.014",
                            facecolor=bg, edgecolor="#cbd5e1", linewidth=0.9,
                            transform=ax.transAxes,
                        )
                        ax.add_patch(card)
                        ax.text(cx + card_w / 2, y_cur - 0.042, k_lbl, transform=ax.transAxes, ha="center", va="center", fontsize=8.5, color="#475569", fontweight="bold")
                        ax.text(cx + card_w / 2, y_cur - 0.102, k_val, transform=ax.transAxes, ha="center", va="center", fontsize=12.5, color=fg, fontweight="bold")
                    y_cur -= 0.19

                if isinstance(payload, pd.DataFrame) and not payload.empty:
                    ax.text(0.0, y_cur, "Vendor Pass / Fail Commonality", transform=ax.transAxes, fontsize=11, fontweight="bold", color="#0f172a")
                    row_h = min(0.045, (y_cur - 0.04) / max(2, len(payload) + 1))
                    tbl_h = min(y_cur - 0.04, (len(payload) + 1.2) * row_h)
                    _style_pdf_table(ax, payload, [0.0, y_cur - 0.025 - tbl_h, 1.0, tbl_h])

            elif kind == "summary_cont":
                _add_pdf_chrome(fig, title, "Vendor Pass / Fail Commonality (continued)", page_idx, total_pages)
                ax = fig.add_axes([0.025, 0.06, 0.95, 0.83])
                ax.axis("off")
                tbl_h = min(0.92, (len(payload) + 1.2) * 0.038)
                _style_pdf_table(ax, payload, [0.0, 0.96 - tbl_h, 1.0, tbl_h])

            elif kind == "chart":
                chart_name, source_fig = payload
                _add_pdf_chrome(fig, title, f"Chart — {chart_name}", page_idx, total_pages)
                buf = BytesIO()
                source_fig.savefig(buf, format="png", dpi=220, bbox_inches="tight", facecolor=source_fig.get_facecolor())
                buf.seek(0)
                img_arr = plt.imread(buf, format="png")
                ax = fig.add_axes([0.025, 0.06, 0.95, 0.83])
                ax.imshow(img_arr, aspect="equal")
                ax.axis("off")

            elif kind == "stats_table":
                _add_pdf_chrome(fig, title, "Engineering Statistics by Measurement Point", page_idx, total_pages)
                ax = fig.add_axes([0.025, 0.06, 0.95, 0.83])
                ax.axis("off")
                keep_cols = [c for c in ["Measurement Point", "Count", "Mean", "Std Dev", "Min", "Max", "USL", "LSL", "Cpk", "Ppk", "Pass", "Fail", "Yield %"] if c in payload.columns]
                sub = payload[keep_cols] if keep_cols else payload
                tbl_h = min(0.92, (len(sub) + 1.2) * 0.039)
                _style_pdf_table(ax, sub, [0.0, 0.96 - tbl_h, 1.0, tbl_h])

            elif kind == "fail_table":
                _add_pdf_chrome(fig, title, "Out-of-Spec / Fail SN List", page_idx, total_pages)
                ax = fig.add_axes([0.025, 0.06, 0.95, 0.83])
                ax.axis("off")
                tbl_h = min(0.92, (len(payload) + 1.2) * 0.038)
                _style_pdf_table(ax, payload, [0.0, 0.96 - tbl_h, 1.0, tbl_h], highlight_fail=False)

            pdf.savefig(fig, dpi=200, facecolor="#ffffff")
            plt.close(fig)
    return path


def _add_pptx_native_table(slide, df: pd.DataFrame, x: float, y: float, w: float, max_h: float):
    """Add a clean editable native PowerPoint table formatted for quick copy-pasting."""
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    shown = df.fillna("").astype(str)
    n_rows = len(shown) + 1
    n_cols = len(shown.columns)
    row_h = min(0.42, max_h / max(2, n_rows))
    shape = slide.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y), Inches(w), Inches(row_h * n_rows))
    table = shape.table

    for c_idx, col_name in enumerate(shown.columns):
        cell = table.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor(30, 58, 138)
        p = cell.text_frame.paragraphs[0]
        p.text = str(col_name)
        p.font.bold = True
        p.font.size = Pt(11 if n_cols <= 8 else 9.5)
        p.font.color.rgb = RGBColor(255, 255, 255)
        p.alignment = PP_ALIGN.CENTER

    for r_idx, row_vals in enumerate(shown.itertuples(index=False, name=None), start=1):
        bg = RGBColor(248, 250, 252) if r_idx % 2 == 1 else RGBColor(255, 255, 255)
        for c_idx, val in enumerate(row_vals):
            cell = table.cell(r_idx, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            p = cell.text_frame.paragraphs[0]
            p.text = str(val)
            p.font.size = Pt(10.5 if n_cols <= 8 else 9)
            col_name = str(shown.columns[c_idx])
            is_bad = False
            if "Fail" in col_name and "%" not in col_name:
                try:
                    is_bad = float(str(val).replace(",", "")) > 0
                except ValueError:
                    is_bad = False
            p.font.bold = is_bad
            p.font.color.rgb = RGBColor(220, 38, 38) if is_bad else RGBColor(30, 41, 59)
            p.alignment = PP_ALIGN.LEFT if c_idx == 0 else PP_ALIGN.CENTER
    return shape


def export_pptx_report(
    output_path,
    figures,
    summary,
    overall,
    title=f"{APP_DISPLAY_TITLE} Report",
    stats=None,
    failures=None,
    include_charts=True,
    include_summary=True,
    include_stats=True,
    include_failures=True,
):
    """Export charts and editable native tables (Vendor Commonality, Fail SN, Stats) to PowerPoint (.pptx)."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    path = Path(output_path).with_suffix(".pptx")
    path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    def add_header(slide, heading: str, sub: str = ""):
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(0.75))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(15, 23, 42)
        bar.line.fill.background()
        tb = slide.shapes.add_textbox(Inches(0.45), Inches(0.12), Inches(9.5), Inches(0.5))
        p = tb.text_frame.paragraphs[0]
        p.text = heading
        p.font.size = Pt(20)
        p.font.bold = True
        p.font.color.rgb = RGBColor(255, 255, 255)
        if sub:
            sb = slide.shapes.add_textbox(Inches(9.5), Inches(0.22), Inches(3.4), Inches(0.35))
            sp = sb.text_frame.paragraphs[0]
            sp.text = sub
            sp.alignment = PP_ALIGN.RIGHT
            sp.font.size = Pt(11)
            sp.font.color.rgb = RGBColor(147, 197, 253)

    # Slide 1: Cover + Overall KPIs
    cover = prs.slides.add_slide(blank)
    cover.background.fill.solid()
    cover.background.fill.fore_color.rgb = RGBColor(248, 250, 252)
    top_band = cover.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(2.2))
    top_band.fill.solid()
    top_band.fill.fore_color.rgb = RGBColor(15, 23, 42)
    top_band.line.fill.background()

    tb_title = cover.shapes.add_textbox(Inches(0.7), Inches(0.55), Inches(11.9), Inches(0.75))
    p = tb_title.text_frame.paragraphs[0]
    p.text = title
    p.font.size = Pt(30)
    p.font.bold = True
    p.font.color.rgb = RGBColor(255, 255, 255)

    tb_sub = cover.shapes.add_textbox(Inches(0.7), Inches(1.35), Inches(11.9), Inches(0.45))
    ps = tb_sub.text_frame.paragraphs[0]
    ps.text = f"{APP_DISPLAY_TITLE}  ·  {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ps.font.size = Pt(15)
    ps.font.color.rgb = RGBColor(147, 197, 253)

    if overall:
        cnt = overall.get("Count", 0)
        passed = overall.get("Pass", 0)
        failed = overall.get("Fail", 0)
        yld = overall.get("Yield %", np.nan)
        mean_v = overall.get("Mean", np.nan)
        sd_v = overall.get("Std Dev", np.nan)
        cards = [
            ("Total Points", f"{int(cnt):,}" if pd.notna(cnt) else "—", RGBColor(30, 58, 138)),
            ("Pass", f"{int(passed):,}" if pd.notna(passed) else "—", RGBColor(21, 128, 61)),
            ("Fail", f"{int(failed):,}" if pd.notna(failed) else "—", RGBColor(220, 38, 38) if (pd.notna(failed) and failed > 0) else RGBColor(51, 65, 85)),
            ("Yield %", f"{yld:.2f}%" if pd.notna(yld) and np.isfinite(yld) else "N/A", RGBColor(29, 78, 216)),
            ("Mean", f"{mean_v:.4g}" if pd.notna(mean_v) else "—", RGBColor(15, 23, 42)),
            ("Std Dev", f"{sd_v:.4g}" if pd.notna(sd_v) else "—", RGBColor(15, 23, 42)),
        ]
        cw = 1.9
        gap = 0.14
        start_x = 0.6
        for idx, (lbl, val, fg) in enumerate(cards):
            cx = start_x + idx * (cw + gap)
            card = cover.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(2.9), Inches(cw), Inches(1.6))
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor(255, 255, 255)
            card.line.color.rgb = RGBColor(203, 213, 225)
            tf = card.text_frame
            tf.word_wrap = True
            p1 = tf.paragraphs[0]
            p1.text = lbl
            p1.alignment = PP_ALIGN.CENTER
            p1.font.size = Pt(13)
            p1.font.bold = True
            p1.font.color.rgb = RGBColor(100, 116, 139)
            p2 = tf.add_paragraph()
            p2.text = val
            p2.alignment = PP_ALIGN.CENTER
            p2.font.size = Pt(24)
            p2.font.bold = True
            p2.font.color.rgb = fg

    # Chart slides (220 DPI, aspect-ratio preserved)
    if include_charts:
        items = list(figures.items()) if isinstance(figures, dict) else [("Chart", figures)]
        for chart_name, fig_obj in items:
            slide = prs.slides.add_slide(blank)
            add_header(slide, str(chart_name), APP_DISPLAY_TITLE)
            buf = BytesIO()
            fig_obj.savefig(buf, format="png", dpi=220, bbox_inches="tight", facecolor=fig_obj.get_facecolor())
            buf.seek(0)
            with PILImage.open(buf) as pil_img:
                iw, ih = pil_img.size
            buf.seek(0)
            box_w, box_h = 12.4, 6.2
            scale = min(box_w / max(1, iw), box_h / max(1, ih))
            draw_w, draw_h = iw * scale, ih * scale
            x_pos = 0.46 + (box_w - draw_w) / 2.0
            y_pos = 0.95 + (box_h - draw_h) / 2.0
            slide.shapes.add_picture(buf, Inches(x_pos), Inches(y_pos), width=Inches(draw_w), height=Inches(draw_h))

    # Vendor Commonality slides (native editable PowerPoint table!)
    if include_summary and summary is not None and not summary.empty:
        rounded_sum = _round_frame(summary)
        for start in range(0, len(rounded_sum), 14):
            slide = prs.slides.add_slide(blank)
            add_header(slide, "Vendor Pass / Fail Commonality", APP_DISPLAY_TITLE)
            _add_pptx_native_table(slide, rounded_sum.iloc[start:start + 14], 0.5, 1.0, 12.33, 6.0)

    # Fail SN slides (native editable PowerPoint table!)
    if include_failures and failures is not None and not failures.empty:
        rounded_fail = _round_frame(failures)
        for start in range(0, len(rounded_fail), 14):
            slide = prs.slides.add_slide(blank)
            add_header(slide, "Fail SN List", APP_DISPLAY_TITLE)
            _add_pptx_native_table(slide, rounded_fail.iloc[start:start + 14], 0.5, 1.0, 12.33, 6.0)

    # Engineering Stats slides
    if include_stats and stats is not None and not stats.empty:
        keep_cols = [c for c in ["Measurement Point", "Count", "Mean", "Std Dev", "Min", "Max", "USL", "LSL", "Cpk", "Pass", "Fail", "Yield %"] if c in stats.columns]
        st_sub = _round_frame(stats[keep_cols] if keep_cols else stats)
        for start in range(0, len(st_sub), 14):
            slide = prs.slides.add_slide(blank)
            add_header(slide, "Engineering Statistics", APP_DISPLAY_TITLE)
            _add_pptx_native_table(slide, st_sub.iloc[start:start + 14], 0.4, 1.0, 12.53, 6.0)

    prs.save(path)
    return path
