"""Flatness Heatmap mode for Top Case & Bottom Case 2D/3D surface visualization."""
from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import re

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import LineCollection
from matplotlib.colors import Colormap, LinearSegmentedColormap
from matplotlib import colormaps
from matplotlib.figure import Figure
from matplotlib.ticker import FormatStrFormatter, MultipleLocator
import numpy as np
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from chart_viewer import ChartPreviewView
from cosmetic_charts import _theme_colors, configure_matplotlib_fonts
from i18n import DEFAULT_LANGUAGE, tr
from ui_shared import (
    HelpBadge,
    MultiSheetDialog,
    disable_wheel_on_combos,
    fit_window_to_screen,
    get_current_theme,
    set_app_theme,
    set_status_message,
)
from version import APP_DISPLAY_TITLE

JMP_CMAP_NAME = "JMP Blue-Gray-Red"
JMP_COLORMAP_STOPS = ["#2b4bff", "#798bff", "#c8c8cd", "#e86464", "#ff1a1a"]
SCAN_CMAP_NAME = "3D Scan Rainbow"
SCAN_COLORMAP_STOPS = ["#0b24fb", "#1b75ff", "#22e5ff", "#22e642", "#f7f022", "#ff8c1a", "#ff2a2a"]

_LOC_XYZ_RE = re.compile(
    r"Location\s+X\s*[\t,;]\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r".*?Location\s+Y\s*[\t,;]\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r".*?Location\s+Z\s*[\t,;]\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)",
    re.IGNORECASE,
)
_PROMPT_RE = re.compile(r"Prompt\s*\d*\s*:\s*Input\s*[\t,;]\s*([^\t\r\n,;]+)", re.IGNORECASE)
_JRP_COL_RE = re.compile(
    r'New\s+Column\s*\(\s*"([^"]+)"\s*,(?:(?!New\s+Column\s*\().)*?Set\s+Values\s*\(\s*\[(.*?)\]\s*\)',
    re.DOTALL | re.IGNORECASE,
)


@dataclass
class FlatnessDataset:
    """Normalized 2D flatness grid(s) loaded from a raw CMM/JRP/Excel/CSV file."""
    mode: str  # "grid" | "xyz" | "multi_unit" | "cmm_flatness" | "jrp"
    grids: dict[str, np.ndarray]  # label -> 2D float array (rows=Y, cols=X)
    x_labels: list[str]
    y_labels: list[str]
    source_name: str = ""
    point_clouds: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None
    x_edges: np.ndarray | None = None
    y_edges: np.ndarray | None = None
    case_type_hint: str | None = None


def _get_colormap(name: str) -> Colormap:
    if name == JMP_CMAP_NAME:
        return LinearSegmentedColormap.from_list(JMP_CMAP_NAME, JMP_COLORMAP_STOPS)
    if name == SCAN_CMAP_NAME:
        return LinearSegmentedColormap.from_list(SCAN_CMAP_NAME, SCAN_COLORMAP_STOPS, N=14)
    return colormaps[name].copy()


def _rounded_rect_mask(gx: np.ndarray, gy: np.ndarray, x0: float, x1: float, y0: float, y1: float, radius: float) -> np.ndarray:
    """Boolean mask True inside a rounded rectangle [x0, x1] x [y0, y1] with corner radius."""
    r = max(0.0, min(radius, (x1 - x0) * 0.25, (y1 - y0) * 0.25))
    inside = (gx >= x0) & (gx <= x1) & (gy >= y0) & (gy <= y1)
    if r <= 0.0:
        return inside
    cx_lo, cx_hi = x0 + r, x1 - r
    cy_lo, cy_hi = y0 + r, y1 - r
    dx = np.maximum(0.0, np.maximum(cx_lo - gx, gx - cx_hi))
    dy = np.maximum(0.0, np.maximum(cy_lo - gy, gy - cy_hi))
    return inside & ((dx * dx + dy * dy) <= (r * r + 1e-9))


def _build_3d_scan_surface(
    point_cloud: tuple[np.ndarray, np.ndarray, np.ndarray] | None,
    z_grid: np.ndarray,
    x_edges: np.ndarray | None,
    y_edges: np.ndarray | None,
    case_type: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Construct a high-res 3D scan surface mesh with rounded chassis and TC Trackpad/Keyboard cutouts."""
    arr = np.asarray(z_grid, dtype=float)
    ny_g, nx_g = arr.shape
    if x_edges is not None and y_edges is not None and len(x_edges) == nx_g + 1 and len(y_edges) == ny_g + 1:
        x0, x1 = float(x_edges[0]), float(x_edges[-1])
        y0, y1 = float(y_edges[0]), float(y_edges[-1])
    elif case_type == "Top Case":
        x0, x1, y0, y1 = -150.0, 150.0, -200.0, 0.0
    else:
        x0, x1, y0, y1 = -150.0, 150.0, -100.0, 100.0

    nx_m, ny_m = 120, 80
    gx_1d = np.linspace(x0, x1, nx_m)
    gy_1d = np.linspace(y0, y1, ny_m)
    gx, gy = np.meshgrid(gx_1d, gy_1d)

    min_dist = None
    if point_cloud is not None and len(point_cloud[0]) > 0:
        px, py, pz = point_cloud
        valid = np.isfinite(px) & np.isfinite(py) & np.isfinite(pz)
        px, py, pz = px[valid], py[valid], pz[valid]
        # Subsample if very large (e.g. Mean across 14 units) for fast responsive 3D rendering
        if len(px) > 600:
            step = max(1, len(px) // 500)
            px, py, pz = px[::step], py[::step], pz[::step]
        span_dom = max(1e-3, x1 - x0)
        smooth_r2 = max(64.0, (0.04 * span_dom) ** 2)
        dx = gx[..., None] - px[None, None, :]
        dy = gy[..., None] - py[None, None, :]
        d2 = dx * dx + dy * dy
        min_dist = np.sqrt(np.min(d2, axis=2))
        w = 1.0 / (d2 + smooth_r2) ** 1.5
        gz = np.sum(w * pz[None, None, :], axis=2) / np.sum(w, axis=2)
    else:
        # Smoothly interpolate from coarse grid finite centers
        xc = np.linspace(x0, x1, nx_g)
        yc = np.linspace(y0, y1, ny_g)
        xxc, yyc = np.meshgrid(xc, yc)
        fin = np.isfinite(arr)
        px, py, pz = xxc[fin], yyc[fin], arr[fin]
        dx = gx[..., None] - px[None, None, :]
        dy = gy[..., None] - py[None, None, :]
        d2 = dx * dx + dy * dy
        w = 1.0 / (d2 + 25.0) ** 1.5
        gz = np.sum(w * pz[None, None, :], axis=2) / np.sum(w, axis=2)

    span_x = x1 - x0
    span_y = y1 - y0
    mask = _rounded_rect_mask(gx, gy, x0, x1, y0, y1, radius=min(span_x, span_y) * 0.055)

    if case_type == "Top Case":
        # Hollow out Keyboard & Trackpad cutouts cleanly
        if x0 <= -120 and x1 >= 120 and y0 <= -180 and y1 >= -10:
            kb_cut = (gx >= -130.0) & (gx <= 130.0) & (gy >= -174.0) & (gy <= -98.0)
            tp_cut = (gx >= -52.0) & (gx <= 52.0) & (gy >= -76.0) & (gy <= -24.0)
            mask &= ~(kb_cut | tp_cut)
        else:
            # Generic proportional Top Case cutouts
            kb_cut = (gx >= x0 + 0.08 * span_x) & (gx <= x1 - 0.08 * span_x) & (gy >= y0 + 0.13 * span_y) & (gy <= y0 + 0.51 * span_y)
            tp_cut = (gx >= x0 + 0.33 * span_x) & (gx <= x1 - 0.33 * span_x) & (gy >= y0 + 0.62 * span_y) & (gy <= y0 + 0.88 * span_y)
            mask &= ~(kb_cut | tp_cut)
        if min_dist is not None:
            mask &= min_dist <= max(span_x, span_y) * 0.11

    gz_masked = np.where(mask, gz, np.nan)
    return gx, gy, gz_masked


def _is_excel_binary(path: Path) -> bool:
    """Check magic bytes: True only for ZIP (.xlsx/.xlsm) or OLE2 (.xls) binaries."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return False
    return head.startswith(b"PK\x03\x04") or head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")


def _read_text_auto(path: Path) -> str:
    """Read text file handling UTF-16 LE/BE BOM, UTF-8 BOM, UTF-8, and Latin-1."""
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_cmm_begin_end_text(text: str) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Parse CMM `:BEGIN` / `Prompt 2: Input` / `Point ... Location X/Y/Z` / `:END` blocks."""
    # Split concatenated `:END\t...:BEGIN` on the same line into separate lines
    normalized = re.sub(r":END\s*:BEGIN", ":END\n:BEGIN", text, flags=re.IGNORECASE)
    normalized = re.sub(r"(:END)([^\r\n]*:BEGIN)", r"\1\n\2", normalized, flags=re.IGNORECASE)

    units: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    in_block = False
    current_unit: str | None = None
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []

    def _flush_block() -> None:
        nonlocal current_unit, xs, ys, zs
        if not xs:
            current_unit = None
            xs, ys, zs = [], [], []
            return
        base_name = (current_unit or f"Unit {len(units) + 1}").strip()
        name = base_name
        suffix = 2
        while name in units:
            name = f"{base_name} ({suffix})"
            suffix += 1
        units[name] = (
            np.asarray(xs, dtype=float),
            np.asarray(ys, dtype=float),
            np.asarray(zs, dtype=float),
        )
        current_unit = None
        xs, ys, zs = [], [], []

    for raw_line in normalized.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if ":BEGIN" in upper:
            if in_block and xs:
                _flush_block()
            in_block = True
            current_unit = None
            xs, ys, zs = [], [], []
            # Handle case where Prompt appears on same line after :BEGIN
            m_p = _PROMPT_RE.search(line)
            if m_p:
                current_unit = m_p.group(1).strip()
            continue
        if ":END" in upper:
            _flush_block()
            in_block = False
            continue

        m_prompt = _PROMPT_RE.search(line)
        if m_prompt:
            if not in_block:
                in_block = True
            current_unit = m_prompt.group(1).strip()
            continue

        m_xyz = _LOC_XYZ_RE.search(line)
        if m_xyz:
            if not in_block:
                in_block = True
            xs.append(float(m_xyz.group(1)))
            ys.append(float(m_xyz.group(2)))
            zs.append(float(m_xyz.group(3)))

    if xs:
        _flush_block()

    if not units:
        raise ValueError("No CMM :BEGIN/:END Location X/Y/Z measurement blocks found.")
    return units


def _parse_cmm_begin_end_dataframe(df: pd.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Convert an Excel sheet containing `:BEGIN` / `Location X/Y/Z` rows into text and parse."""
    lines: list[str] = []
    header_tokens = [str(c) for c in df.columns if not str(c).startswith("Unnamed:")]
    if header_tokens:
        lines.append("\t".join(header_tokens))
    for _, row in df.iterrows():
        cells = [str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip() != ""]
        if cells:
            lines.append("\t".join(cells))
    return _parse_cmm_begin_end_text("\n".join(lines))


def _parse_jrp_text(text: str, source_name: str) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Parse JMP `.jrp` script extracting X, Y, and Z/data/raw data numeric arrays."""
    cols: dict[str, np.ndarray] = {}
    for m in _JRP_COL_RE.finditer(text):
        col_name = m.group(1).strip()
        vals_str = m.group(2).strip()
        if not vals_str:
            continue
        nums: list[float] = []
        for tok in re.split(r"[\s,]+", vals_str):
            if not tok:
                continue
            if tok == ".":
                nums.append(np.nan)
            else:
                try:
                    nums.append(float(tok))
                except ValueError:
                    continue
        if nums:
            cols[col_name] = np.asarray(nums, dtype=float)

    if not cols:
        raise ValueError("No numeric Set Values(...) columns found in JMP .jrp file.")

    cols_cf = {k.casefold(): k for k in cols}
    x_key = cols_cf.get("x")
    y_key = cols_cf.get("y")
    z_key = next(
        (cols_cf[k] for k in ("raw data", "data", "z", "flatness", "height", "value") if k in cols_cf),
        None,
    )
    if z_key is None:
        z_key = next((k for k in cols if k not in {x_key, y_key}), None)

    if not x_key or not y_key or not z_key:
        raise ValueError("JMP .jrp file must contain X, Y, and data/raw data/Z columns.")

    x, y, z = cols[x_key], cols[y_key], cols[z_key]
    n = min(len(x), len(y), len(z))
    if n == 0:
        raise ValueError("JMP .jrp columns contain no values.")
    label = Path(source_name).stem or "JRP Data"
    return {label: (x[:n], y[:n], z[:n])}


def _detect_case_type(
    x: np.ndarray,
    y: np.ndarray,
    unit_names: list[str] | None = None,
    source_name: str = "",
) -> str:
    """Auto-detect Top Case vs Bottom Case from Y coordinate range or naming hints."""
    finite_y = y[np.isfinite(y)]
    if finite_y.size:
        y_min = float(np.min(finite_y))
        y_max = float(np.max(finite_y))
        if y_min < -110.0 and y_max <= 15.0:
            return "Top Case"
        if y_min >= -110.0 and y_max > 15.0:
            return "Bottom Case"

    joined = " ".join([source_name, *(unit_names or [])]).casefold()
    if "-tc" in joined or "tc " in joined or "tc_" in joined or "top" in joined:
        return "Top Case"
    if "-bc" in joined or "bc " in joined or "bc_" in joined or "bottom" in joined:
        return "Bottom Case"
    return "Top Case"


def default_bin_counts(case_type: str) -> tuple[int, int]:
    """Return standard JMP (nx_bins, ny_bins) for Top Case (6x8) or Bottom Case (12x8)."""
    if case_type == "Bottom Case":
        return 12, 8
    return 6, 8


def _default_bin_edges(
    x: np.ndarray,
    y: np.ndarray,
    case_type: str,
    nx_bins: int | None = None,
    ny_bins: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute crisp JMP-style X and Y bin edges covering the coordinate domain."""
    def_nx, def_ny = default_bin_counts(case_type)
    nx = max(2, int(nx_bins or def_nx))
    ny = max(2, int(ny_bins or def_ny))

    fx = x[np.isfinite(x)]
    fy = y[np.isfinite(y)]
    x_min, x_max = (float(np.min(fx)), float(np.max(fx))) if fx.size else (-150.0, 150.0)
    y_min, y_max = (float(np.min(fy)), float(np.max(fy))) if fy.size else (-200.0, 0.0)

    if case_type == "Top Case" and x_min >= -160.0 and x_max <= 160.0 and y_min >= -210.0 and y_max <= 15.0:
        return np.linspace(-150.0, 150.0, nx + 1), np.linspace(-200.0, 0.0, ny + 1)
    if case_type == "Bottom Case" and x_min >= -160.0 and x_max <= 160.0 and y_min >= -110.0 and y_max <= 110.0:
        return np.linspace(-150.0, 150.0, nx + 1), np.linspace(-100.0, 100.0, ny + 1)

    x_span = max(1e-3, x_max - x_min)
    y_span = max(1e-3, y_max - y_min)
    return (
        np.linspace(x_min - 0.02 * x_span, x_max + 0.02 * x_span, nx + 1),
        np.linspace(y_min - 0.02 * y_span, y_max + 0.02 * y_span, ny + 1),
    )


def bin_xyz_to_grid(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    x_edges: np.ndarray,
    y_edges: np.ndarray,
) -> np.ndarray:
    """Aggregate (X, Y, Z) points into 2D binned means; empty cutout bins stay NaN."""
    valid = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    if not np.any(valid):
        return np.full((len(y_edges) - 1, len(x_edges) - 1), np.nan, dtype=float)
    xv, yv, zv = x[valid], y[valid], z[valid]
    cnts, _, _ = np.histogram2d(yv, xv, bins=[y_edges, x_edges])
    sums, _, _ = np.histogram2d(yv, xv, bins=[y_edges, x_edges], weights=zv)
    with np.errstate(invalid="ignore", divide="ignore"):
        grid = np.where(cnts > 0, sums / np.maximum(cnts, 1.0), np.nan)
    return grid


def _build_binned_dataset(
    point_clouds: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    *,
    mode: str,
    source_name: str,
    case_type: str | None = None,
    nx_bins: int | None = None,
    ny_bins: int | None = None,
) -> FlatnessDataset:
    clouds = dict(point_clouds)
    all_x = np.concatenate([v[0] for v in clouds.values()])
    all_y = np.concatenate([v[1] for v in clouds.values()])
    all_z = np.concatenate([v[2] for v in clouds.values()])

    if len(clouds) > 1 and "Mean (All Units)" not in clouds:
        clouds["Mean (All Units)"] = (all_x, all_y, all_z)

    detected_case = case_type or _detect_case_type(all_x, all_y, list(clouds.keys()), source_name)
    x_edges, y_edges = _default_bin_edges(all_x, all_y, detected_case, nx_bins=nx_bins, ny_bins=ny_bins)

    grids = {
        label: bin_xyz_to_grid(xv, yv, zv, x_edges, y_edges)
        for label, (xv, yv, zv) in clouds.items()
    }
    x_centers = 0.5 * (x_edges[:-1] + x_edges[1:])
    y_centers = 0.5 * (y_edges[:-1] + y_edges[1:])
    return FlatnessDataset(
        mode=mode,
        grids=grids,
        x_labels=[f"{v:g}" for v in x_centers],
        y_labels=[f"{v:g}" for v in y_centers],
        source_name=source_name,
        point_clouds=clouds,
        x_edges=x_edges,
        y_edges=y_edges,
        case_type_hint=detected_case,
    )


def rebin_flatness_dataset(
    ds: FlatnessDataset,
    *,
    case_type: str,
    nx_bins: int,
    ny_bins: int,
) -> FlatnessDataset:
    """Re-bin a point-cloud FlatnessDataset using new case type or X/Y bin counts."""
    if not ds.point_clouds:
        return ds
    return _build_binned_dataset(
        ds.point_clouds,
        mode=ds.mode,
        source_name=ds.source_name,
        case_type=case_type,
        nx_bins=nx_bins,
        ny_bins=ny_bins,
    )


def _read_raw_frame(file_path: str | Path, sheet_name: str | None = None) -> pd.DataFrame:
    p = Path(file_path)
    if not _is_excel_binary(p):
        text = _read_text_auto(p)
        return pd.read_csv(io.StringIO(text), sep=None, engine="python")
    if sheet_name:
        return pd.read_excel(p, sheet_name=sheet_name)
    return pd.read_excel(p, sheet_name=0)


def _xyz_to_grid(df: pd.DataFrame, x_col: str, y_col: str, z_col: str) -> tuple[np.ndarray, list[str], list[str]]:
    x = pd.to_numeric(df[x_col], errors="coerce")
    y = pd.to_numeric(df[y_col], errors="coerce")
    z = pd.to_numeric(df[z_col], errors="coerce")
    valid = x.notna() & y.notna() & z.notna()
    if not valid.any():
        raise ValueError("No valid numeric XYZ coordinates found.")
    xv = x.loc[valid].to_numpy(dtype=float)
    yv = y.loc[valid].to_numpy(dtype=float)
    zv = z.loc[valid].to_numpy(dtype=float)

    ux = np.unique(np.round(xv, 6))
    uy = np.unique(np.round(yv, 6))
    if 2 <= len(ux) <= 80 and 2 <= len(uy) <= 80 and len(ux) * len(uy) <= len(xv) * 3:
        grid = np.full((len(uy), len(ux)), np.nan, dtype=float)
        x_idx = {val: i for i, val in enumerate(ux)}
        y_idx = {val: i for i, val in enumerate(uy)}
        sums = np.zeros_like(grid)
        cnts = np.zeros_like(grid)
        for xi, yi, zi in zip(np.round(xv, 6), np.round(yv, 6), zv):
            r = y_idx[yi]
            c = x_idx[xi]
            sums[r, c] += zi
            cnts[r, c] += 1.0
        with np.errstate(invalid="ignore"):
            grid = np.where(cnts > 0, sums / np.maximum(cnts, 1.0), np.nan)
        return grid, [f"{v:g}" for v in ux], [f"{v:g}" for v in uy]

    # Irregular scatter -> IDW interpolation onto 24x24 grid
    nx, ny = 24, 24
    gx = np.linspace(float(xv.min()), float(xv.max()), nx)
    gy = np.linspace(float(yv.min()), float(yv.max()), ny)
    xx, yy = np.meshgrid(gx, gy)
    dx = xx[..., None] - xv[None, None, :]
    dy = yy[..., None] - yv[None, None, :]
    d2 = dx * dx + dy * dy + 1e-12
    w = 1.0 / d2
    grid = np.sum(w * zv[None, None, :], axis=2) / np.sum(w, axis=2)
    return grid, [f"{v:.2g}" for v in gx], [f"{v:.2g}" for v in gy]


def load_flatness_data(file_path: str | Path, sheet_name: str | None = None) -> FlatnessDataset:
    """Auto-detect CMM :BEGIN/:END, JMP .jrp, 2D matrix, XYZ table, or multi-unit flatness data."""
    p = Path(file_path)
    if p.suffix.casefold() == ".jrp":
        text = _read_text_auto(p)
        clouds = _parse_jrp_text(text, p.name)
        return _build_binned_dataset(clouds, mode="jrp", source_name=p.name)

    if not _is_excel_binary(p):
        text = _read_text_auto(p)
        if ":BEGIN" in text.upper() and "LOCATION X" in text.upper():
            clouds = _parse_cmm_begin_end_text(text)
            return _build_binned_dataset(clouds, mode="cmm_flatness", source_name=p.name)

    df = _read_raw_frame(p, sheet_name=sheet_name)
    if df is None or df.empty:
        raise ValueError("Flatness file is empty.")

    # Check if an Excel sheet holds CMM :BEGIN/:END rows
    head_blob = " ".join(str(c) for c in df.columns) + " " + " ".join(str(v) for v in df.head(15).to_numpy().ravel() if pd.notna(v))
    if ":BEGIN" in head_blob.upper() and "LOCATION X" in head_blob.upper():
        clouds = _parse_cmm_begin_end_dataframe(df)
        return _build_binned_dataset(clouds, mode="cmm_flatness", source_name=p.name)

    cols_cf = {str(c).strip().casefold(): str(c) for c in df.columns}
    x_cand = next((cols_cf[k] for k in ("x", "x_pos", "xpos", "coord_x", "x (mm)") if k in cols_cf), None)
    y_cand = next((cols_cf[k] for k in ("y", "y_pos", "ypos", "coord_y", "y (mm)") if k in cols_cf), None)
    z_cand = next((cols_cf[k] for k in ("z", "flatness", "height", "value", "z (mm)", "z_val", "raw data", "data") if k in cols_cf), None)

    if x_cand and y_cand and z_cand:
        xv = pd.to_numeric(df[x_cand], errors="coerce")
        yv = pd.to_numeric(df[y_cand], errors="coerce")
        zv = pd.to_numeric(df[z_cand], errors="coerce")
        valid = xv.notna() & yv.notna() & zv.notna()
        if valid.any():
            xa = xv.loc[valid].to_numpy(dtype=float)
            ya = yv.loc[valid].to_numpy(dtype=float)
            za = zv.loc[valid].to_numpy(dtype=float)
            # If coordinates match BC/TC CMM domain, preserve binned cutouts cleanly
            if np.nanmin(xa) < -50.0 and np.nanmax(xa) > 50.0:
                return _build_binned_dataset({"XYZ Surface": (xa, ya, za)}, mode="xyz", source_name=p.name)
        grid, x_lbls, y_lbls = _xyz_to_grid(df, x_cand, y_cand, z_cand)
        return FlatnessDataset(
            mode="xyz",
            grids={"XYZ Surface": grid},
            x_labels=x_lbls,
            y_labels=y_lbls,
            source_name=p.name,
        )

    # Check if first column is row labels (non-numeric) and rest are numeric grid columns
    num_df = df.apply(pd.to_numeric, errors="coerce")
    numeric_col_ratio = num_df.notna().mean()
    num_cols = [c for c in df.columns if numeric_col_ratio[c] >= 0.5]

    if not num_cols:
        raise ValueError("No numeric flatness values found in the selected file/sheet.")

    # If multiple rows and >= 4 numeric columns, check if it's a multi-unit table (SN column present) vs 2D grid
    first_col = str(df.columns[0])
    first_is_sn = any(tok in first_col.casefold() for tok in ("sn", "serial", "unit", "id"))
    if first_is_sn and len(num_cols) >= 4:
        mat = df[num_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        n_pts = len(num_cols)
        side_c = int(np.ceil(np.sqrt(n_pts)))
        side_r = int(np.ceil(n_pts / side_c))

        def _vec_to_grid(vec: np.ndarray) -> np.ndarray:
            padded = np.full(side_r * side_c, np.nan, dtype=float)
            padded[:len(vec)] = vec
            return padded.reshape(side_r, side_c)

        grids: dict[str, np.ndarray] = {"Mean (All Units)": _vec_to_grid(np.nanmean(mat, axis=0))}
        for idx in range(min(30, len(df))):
            sn_val = str(df.iloc[idx][first_col]).strip()
            if sn_val:
                grids[sn_val] = _vec_to_grid(mat[idx])
        return FlatnessDataset(
            mode="multi_unit",
            grids=grids,
            x_labels=[f"X{i + 1}" for i in range(side_c)],
            y_labels=[f"Y{i + 1}" for i in range(side_r)],
            source_name=p.name,
        )

    # 2D Grid/Matrix: if first column is non-numeric labels (e.g. Y1..Yn), use as y_labels
    if first_col not in num_cols:
        y_labels = [str(v) for v in df[first_col].tolist()]
        grid_df = df[num_cols].apply(pd.to_numeric, errors="coerce")
    else:
        y_labels = [f"R{i + 1}" for i in range(len(df))]
        grid_df = df[num_cols].apply(pd.to_numeric, errors="coerce")

    grid = grid_df.to_numpy(dtype=float)
    if not np.isfinite(grid).any():
        raise ValueError("Flatness grid contains no finite numeric values.")
    return FlatnessDataset(
        mode="grid",
        grids={"2D Grid": grid},
        x_labels=[str(c) for c in grid_df.columns],
        y_labels=y_labels,
        source_name=p.name,
    )


def save_flatness_template(output_path: str | Path) -> Path:
    """Create a sample Excel template with Top Case Grid, Bottom Case Grid, XYZ, and CMM Raw Format."""
    path = Path(output_path).with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)

    # 12x16 Top Case realistic bow/warp surface (mm)
    nx, ny = 16, 12
    x = np.linspace(-1.0, 1.0, nx)
    y = np.linspace(-1.0, 1.0, ny)
    xx, yy = np.meshgrid(x, y)
    rng = np.random.default_rng(42)
    top_z = 0.08 * (xx ** 2 - 0.6 * yy ** 2) + 0.03 * np.sin(2.5 * xx) + rng.normal(0, 0.008, size=(ny, nx))
    bot_z = -0.06 * (xx ** 2 + 0.5 * yy ** 2) + 0.025 * np.cos(2.0 * yy) + rng.normal(0, 0.007, size=(ny, nx))

    cols = [f"X{i + 1}" for i in range(nx)]
    rows = [f"Y{j + 1}" for j in range(ny)]

    top_df = pd.DataFrame(np.round(top_z, 4), columns=cols)
    top_df.insert(0, "Row \\ Col", rows)

    bot_df = pd.DataFrame(np.round(bot_z, 4), columns=cols)
    bot_df.insert(0, "Row \\ Col", rows)

    xyz_rows = []
    for yi, yv in enumerate(np.linspace(0, 220, ny)):
        for xi, xv in enumerate(np.linspace(0, 310, nx)):
            xyz_rows.append({"X": round(float(xv), 2), "Y": round(float(yv), 2), "Z": round(float(top_z[yi, xi]), 4)})
    xyz_df = pd.DataFrame(xyz_rows)

    # Sample CMM :BEGIN/:END block matching BC/TC raw format
    cmm_rows = [
        [":BEGIN", "", "", "", "", ""],
        ["Prompt 2: Input", "#18-tc", "", "", "", ""],
    ]
    pt_idx = 1
    for yv in np.linspace(-185.0, -10.0, 8):
        for xv in np.linspace(-135.0, 135.0, 6):
            # Leave trackpad & keyboard cutout empty
            if (-45.0 < xv < 45.0 and -70.0 < yv < -30.0) or (-95.0 < xv < 95.0 and -170.0 < yv < -105.0):
                continue
            zv = 2.0 - 0.5 * (xv / 135.0) + rng.normal(0, 0.05)
            cmm_rows.append([
                f"Point P{pt_idx}: Location X", round(float(xv), 4),
                f"Point P{pt_idx}: Location Y", round(float(yv), 4),
                f"Point P{pt_idx}: Location Z", round(float(zv), 4),
            ])
            pt_idx += 1
    cmm_rows.append([":END", "", "", "", "", ""])
    cmm_df = pd.DataFrame(cmm_rows, columns=["C1", "C2", "C3", "C4", "C5", "C6"])

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        top_df.to_excel(writer, sheet_name="Top Case Grid", index=False)
        bot_df.to_excel(writer, sheet_name="Bottom Case Grid", index=False)
        xyz_df.to_excel(writer, sheet_name="XYZ Format", index=False)
        cmm_df.to_excel(writer, sheet_name="CMM Raw Format", index=False)
    return path


def render_flatness_heatmap(
    z_grid: np.ndarray,
    *,
    case_type: str = "Top Case",
    z_min: float | None = None,
    z_max: float | None = None,
    cmap: str = JMP_CMAP_NAME,
    show_contours: bool = False,
    show_values: bool = False,
    show_points: bool = False,
    spec_limit: float | None = None,
    view_3d: bool = False,
    x_labels: list[str] | None = None,
    y_labels: list[str] | None = None,
    x_edges: np.ndarray | None = None,
    y_edges: np.ndarray | None = None,
    unit_label: str = "",
    point_cloud: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None,
    theme: str = "light",
    lang: str = DEFAULT_LANGUAGE,
    figure: Figure | None = None,
) -> Figure:
    """Render JMP-style binned 2D Heatmap (or 3D Surface) for Top Case / Bottom Case flatness."""
    configure_matplotlib_fonts(lang)
    tc = _theme_colors(theme)
    arr = np.asarray(z_grid, dtype=float)
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        raise ValueError("No finite values to plot in flatness heatmap.")

    d_min = float(np.min(finite))
    d_max = float(np.max(finite))
    d_mean = float(np.mean(finite))
    d_sd = float(np.std(finite, ddof=1)) if finite.size > 1 else 0.0
    flatness = d_max - d_min

    vmin = float(z_min) if z_min is not None else d_min
    vmax = float(z_max) if z_max is not None else d_max
    if vmax <= vmin:
        vmax = vmin + 1e-6

    spec_val = float(spec_limit) if (spec_limit is not None and float(spec_limit) > 0.0) else None
    spec_suffix = ""
    if spec_val is not None:
        verdict = "PASS" if flatness <= spec_val else "FAIL"
        spec_suffix = f"   |   Spec \u2264 {spec_val:.3g}: {verdict}"
    kpi_text = (
        f"Flatness (Max-Min): {flatness:.4g}   |   Min: {d_min:.4g}   |   "
        f"Max: {d_max:.4g}   |   Mean: {d_mean:.4g}   |   SD: {d_sd:.4g}   |   N: {finite.size}{spec_suffix}"
    )

    cm = _get_colormap(cmap).with_extremes(bad=(0.0, 0.0, 0.0, 0.0))

    fig = figure if figure is not None else Figure(figsize=(12.0, 7.2), dpi=160)
    if figure is not None:
        fig.set_size_inches(12.0, 7.2)
    fig.clear()
    fig.patch.set_facecolor(tc["fig_bg"])

    ny, nx = arr.shape
    binned_mode = x_edges is not None and y_edges is not None and len(x_edges) == nx + 1 and len(y_edges) == ny + 1
    cbar_ticks = np.linspace(vmin, vmax, 5)
    cbar_fmt = "%.2f" if (vmax - vmin) >= 0.2 else "%.3f"

    if view_3d:
        scan_cmap_name = SCAN_CMAP_NAME if cmap == JMP_CMAP_NAME else cmap
        scan_cm = _get_colormap(scan_cmap_name).with_extremes(bad=(0.0, 0.0, 0.0, 0.0))
        fig.patch.set_facecolor("#070b14")
        ax = fig.add_subplot(111, projection="3d")
        ax.set_facecolor("#070b14")
        if hasattr(ax, "computed_zorder"):
            ax.computed_zorder = False
        gx, gy, z_plot = _build_3d_scan_surface(point_cloud, arr, x_edges, y_edges, case_type)
        surf = ax.plot_surface(
            gx, gy, z_plot,
            cmap=scan_cm,
            vmin=vmin,
            vmax=vmax,
            rstride=1,
            cstride=1,
            linewidth=0,
            edgecolor="none",
            antialiased=False,
            shade=False,
            zorder=1,
        )
        span_x = max(1e-3, float(gx.max() - gx.min()))
        span_y = max(1e-3, float(gy.max() - gy.min()))
        z_span = max(0.2, vmax - vmin)
        # Bottom Case: 4 subtle corner rubber-foot pads rendered cleanly above surface
        if case_type == "Bottom Case":
            x0, x1 = float(gx.min()), float(gx.max())
            y0, y1 = float(gy.min()), float(gy.max())
            foot_x = [x0 + 0.08 * span_x, x1 - 0.08 * span_x, x0 + 0.08 * span_x, x1 - 0.08 * span_x]
            foot_y = [y0 + 0.12 * span_y, y0 + 0.12 * span_y, y1 - 0.12 * span_y, y1 - 0.12 * span_y]
            foot_z = [vmax + 0.12 * z_span] * 4
            ax.scatter(
                foot_x, foot_y, foot_z,
                s=190, facecolors="#e2e8f0", edgecolors="#64748b",
                linewidths=1.6, depthshade=False, zorder=10,
            )

        ax.set_zlim(vmin - 0.05 * z_span, vmax + 0.18 * z_span)
        ax.set_box_aspect((span_x, span_y, max(12.0, 0.08 * span_x)))
        ax.view_init(elev=78, azim=-90)
        ax.set_axis_off()
        cbar = fig.colorbar(surf, ax=ax, shrink=0.68, aspect=18, pad=0.02, ticks=cbar_ticks, format=cbar_fmt)
        cbar.ax.tick_params(colors="#e2e8f0", labelsize=9)
        cbar.ax.set_title("Z (mm)", color="#e2e8f0", fontsize=9.5, fontweight="bold", loc="left", pad=8)
        unit_prefix = f"{unit_label} — " if unit_label else ""
        ax.set_title(f"{unit_prefix}{case_type} 3D Scan Flatness\n{kpi_text}", fontsize=11.0, fontweight="bold", color="#f8fafc", pad=10)
        fig.tight_layout()
        # Place Flatness badge at figure level over plot center so 3D surface never occludes it
        pos = ax.get_position()
        badge_edge = "#16a34a" if (spec_val is not None and flatness <= spec_val) else ("#dc2626" if spec_val is not None else "#f59e0b")
        badge_txt = f"Flatness: {flatness:.3f} mm" + (f" ({'PASS' if flatness <= spec_val else 'FAIL'})" if spec_val is not None else "")
        fig.text(
            0.5 * (pos.x0 + pos.x1),
            0.5 * (pos.y0 + pos.y1),
            badge_txt,
            ha="center",
            va="center",
            fontsize=10.5,
            fontweight="bold",
            color="#0f172a",
            zorder=50,
            bbox=dict(boxstyle="round,pad=0.38", facecolor="#fffbeb", edgecolor=badge_edge, linewidth=1.6, alpha=0.95),
        )
        return fig
    elif binned_mode:
        ax = fig.add_subplot(111)
        ax.set_facecolor(tc["ax_bg"])
        masked_arr = np.ma.masked_invalid(arr)
        mesh = ax.pcolormesh(
            x_edges,
            y_edges,
            masked_arr,
            cmap=cm,
            vmin=vmin,
            vmax=vmax,
            edgecolors="none",
            shading="flat",
        )
        # Draw subtle cell dividers ONLY around populated cells so empty cutouts remain clean
        cell_edge = "#e2e8f0" if theme == "light" else "#334155"
        segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for r in range(ny):
            for c in range(nx):
                if np.isfinite(arr[r, c]):
                    x_l, x_r = float(x_edges[c]), float(x_edges[c + 1])
                    y_b, y_t = float(y_edges[r]), float(y_edges[r + 1])
                    segs.extend([
                        ((x_l, y_b), (x_r, y_b)),
                        ((x_r, y_b), (x_r, y_t)),
                        ((x_r, y_t), (x_l, y_t)),
                        ((x_l, y_t), (x_l, y_b)),
                    ])
        if segs:
            ax.add_collection(LineCollection(segs, colors=cell_edge, linewidths=0.55, alpha=0.85, zorder=2))

        xc = 0.5 * (x_edges[:-1] + x_edges[1:])
        yc = 0.5 * (y_edges[:-1] + y_edges[1:])
        if show_contours and ny >= 2 and nx >= 2:
            try:
                cs = ax.contour(xc, yc, masked_arr, levels=8, colors="#0f172a" if theme == "light" else "#f8fafc", linewidths=0.75, alpha=0.6, zorder=3)
                ax.clabel(cs, inline=True, fontsize=7, fmt="%.3g")
            except Exception:
                pass
        if show_points and point_cloud is not None and len(point_cloud[0]) > 0:
            px, py, pz = point_cloud
            v_pt = np.isfinite(px) & np.isfinite(py) & np.isfinite(pz)
            if np.any(v_pt):
                ax.scatter(
                    px[v_pt], py[v_pt],
                    s=12, facecolors="#0f172a" if theme == "light" else "#f8fafc",
                    edgecolors="#ffffff" if theme == "light" else "#0f172a",
                    linewidths=0.5, alpha=0.78, zorder=4,
                )
        if show_values and ny * nx <= 260:
            for r in range(ny):
                for c in range(nx):
                    val = arr[r, c]
                    if np.isfinite(val):
                        ax.text(
                            xc[c], yc[r], f"{val:.3g}",
                            ha="center", va="center", fontsize=6.5, color="#0f172a",
                            zorder=5,
                            bbox=dict(boxstyle="round,pad=0.1", facecolor="#ffffff", edgecolor="none", alpha=0.68),
                        )

        ax.set_xlim(float(x_edges[0]), float(x_edges[-1]))
        ax.set_ylim(float(y_edges[0]), float(y_edges[-1]))
        if np.isclose(x_edges[0], -150.0) and np.isclose(x_edges[-1], 150.0):
            ax.xaxis.set_major_locator(MultipleLocator(50))
            ax.xaxis.set_minor_locator(MultipleLocator(25))
        if (np.isclose(y_edges[0], -200.0) and np.isclose(y_edges[-1], 0.0)) or (
            np.isclose(y_edges[0], -100.0) and np.isclose(y_edges[-1], 100.0)
        ):
            ax.yaxis.set_major_locator(MultipleLocator(50))
            ax.yaxis.set_minor_locator(MultipleLocator(25))

        ax.set_xlabel("X", fontsize=9.5, color=tc["text"])
        ax.set_ylabel("Y", fontsize=9.5, color=tc["text"])
        ax.tick_params(colors=tc["muted"], labelsize=8.5)
        border_col = "#94a3b8" if theme == "light" else "#475569"
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color(border_col)
            spine.set_linewidth(0.95)
        cbar = fig.colorbar(
            mesh, ax=ax, shrink=0.52, aspect=13, anchor=(0.0, 0.92),
            fraction=0.032, pad=0.025, ticks=cbar_ticks, format=cbar_fmt,
        )
    else:
        ax = fig.add_subplot(111)
        ax.set_facecolor(tc["ax_bg"])
        masked_arr = np.ma.masked_invalid(arr)
        im = ax.imshow(masked_arr, cmap=cm, vmin=vmin, vmax=vmax, aspect="auto", origin="upper", interpolation="bilinear")
        if show_contours and ny >= 2 and nx >= 2:
            try:
                cs = ax.contour(masked_arr, levels=8, colors="#0f172a" if theme == "light" else "#f8fafc", linewidths=0.75, alpha=0.6)
                ax.clabel(cs, inline=True, fontsize=7, fmt="%.3g")
            except Exception:
                pass
        if show_values and ny * nx <= 260:
            for r in range(ny):
                for c in range(nx):
                    val = arr[r, c]
                    if np.isfinite(val):
                        ax.text(c, r, f"{val:.3g}", ha="center", va="center", fontsize=6.5, color="#0f172a",
                                bbox=dict(boxstyle="round,pad=0.1", facecolor="#ffffff", edgecolor="none", alpha=0.62))
        cbar = fig.colorbar(
            im, ax=ax, shrink=0.52, aspect=13, anchor=(0.0, 0.92),
            fraction=0.032, pad=0.025, ticks=cbar_ticks, format=cbar_fmt,
        )
        if x_labels and len(x_labels) == nx:
            step_x = max(1, int(np.ceil(nx / 16)))
            xticks = list(range(0, nx, step_x))
            ax.set_xticks(xticks, [x_labels[i] for i in xticks], rotation=45, ha="right", fontsize=8, color=tc["muted"])
        if y_labels and len(y_labels) == ny:
            step_y = max(1, int(np.ceil(ny / 14)))
            yticks = list(range(0, ny, step_y))
            ax.set_yticks(yticks, [y_labels[i] for i in yticks], fontsize=8, color=tc["muted"])
        ax.set_xlabel("X Position", fontsize=9.5, color=tc["text"])
        ax.set_ylabel("Y Position", fontsize=9.5, color=tc["text"])
        ax.tick_params(colors=tc["muted"], labelsize=8.5)
        border_col = "#94a3b8" if theme == "light" else "#475569"
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color(border_col)
            spine.set_linewidth(0.95)

    cbar.ax.tick_params(colors=tc["text"], labelsize=8.5)
    cbar.outline.set_edgecolor("#94a3b8" if theme == "light" else "#475569")
    cbar.outline.set_linewidth(0.75)
    cbar.ax.set_title("Z (mm)", color=tc["text"], fontsize=9.0, fontweight="bold", loc="left", pad=6)

    unit_prefix = f"{unit_label} — " if unit_label else ""
    ax.set_title(f"{unit_prefix}{case_type} Flatness Heatmap\n{kpi_text}", fontsize=11.0, fontweight="bold", color=tc["text"], pad=12)
    fig.tight_layout()
    return fig


def _ensure_offscreen_fonts() -> None:
    """Register Matplotlib TrueType DejaVu Sans fonts when headless Qt has an empty font DB."""
    if QFontDatabase.families():
        return
    try:
        import matplotlib
        ttf_dir = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        loaded_family = ""
        for ttf_name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
            ttf_path = ttf_dir / ttf_name
            if ttf_path.is_file():
                fid = QFontDatabase.addApplicationFont(str(ttf_path))
                if fid >= 0 and not loaded_family:
                    fams = QFontDatabase.applicationFontFamilies(fid)
                    if fams:
                        loaded_family = fams[0]
        if loaded_family:
            app = QApplication.instance()
            if app is not None:
                app.setFont(QFont(loaded_family, 9))
    except Exception:
        pass


class FlatnessHeatmapWindow(QMainWindow):
    """Dedicated Flatness Heatmap window — Import Raw Data -> Build Chart -> Adjust Z Height."""

    def __init__(self, lang: str = DEFAULT_LANGUAGE, parent: QWidget | None = None):
        super().__init__(parent)
        _ensure_offscreen_fonts()
        self._lang = lang
        self._dataset: FlatnessDataset | None = None
        self._figure: Figure | None = None
        self._data_zmin = -0.2
        self._data_zmax = 0.2
        self._build_ui()
        disable_wheel_on_combos(self)
        fit_window_to_screen(self, 1340, 840)

    def _t(self, key: str, **kwargs) -> str:
        return tr(key, self._lang, **kwargs)

    def _build_ui(self) -> None:
        self.setWindowTitle(f"{self._t('hm_window_title')} — {APP_DISPLAY_TITLE}")
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header bar
        top_bar = QFrame()
        top_bar.setObjectName("topHeaderBar")
        top_lay = QHBoxLayout(top_bar)
        top_lay.setContentsMargins(14, 8, 14, 8)
        self.lbl_title = QLabel(self._t("hm_window_title"))
        self.lbl_title.setObjectName("appTitle")
        top_lay.addWidget(self.lbl_title)
        top_lay.addWidget(HelpBadge(self._t("hm_window_title"), self._t("help_heatmap")))
        top_lay.addStretch(1)

        self.btn_template = QPushButton(self._t("hm_export_template"))
        self.btn_template.clicked.connect(self.export_template)
        self.btn_theme = QPushButton(self._t("btn_theme_dark") if get_current_theme() == "light" else self._t("btn_theme_light"))
        self.btn_theme.clicked.connect(self.toggle_theme)
        top_lay.addWidget(self.btn_template)
        top_lay.addWidget(self.btn_theme)
        root.addWidget(top_bar)

        # Body splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        # Left control panel
        left = QWidget()
        left.setMaximumWidth(340)
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(12, 12, 12, 12)
        left_lay.setSpacing(10)

        g_in = QGroupBox(self._t("hm_step1").replace("&", "&&"))
        in_lay = QVBoxLayout(g_in)
        self.btn_load = QPushButton(self._t("hm_load_raw"))
        self.btn_load.setObjectName("primaryBtn")
        self.btn_load.clicked.connect(self.open_file)
        self.lbl_file = QLabel(self._t("hm_no_file"))
        self.lbl_file.setWordWrap(True)

        row_case = QHBoxLayout()
        row_case.addWidget(QLabel(self._t("hm_case_type")))
        self.case_combo = QComboBox()
        self.case_combo.addItems(["Top Case", "Bottom Case"])
        self.case_combo.currentTextChanged.connect(self._on_case_changed)
        row_case.addWidget(self.case_combo, 1)

        row_unit = QHBoxLayout()
        row_unit.addWidget(QLabel(self._t("hm_slice")))
        self.slice_combo = QComboBox()
        self.slice_combo.currentIndexChanged.connect(self._on_slice_changed)
        row_unit.addWidget(self.slice_combo, 1)

        row_bins = QHBoxLayout()
        row_bins.addWidget(QLabel("X Bins:"))
        self.x_bins_spin = QSpinBox()
        self.x_bins_spin.setRange(2, 64)
        self.x_bins_spin.setValue(6)
        self.x_bins_spin.valueChanged.connect(self._on_bins_changed)
        row_bins.addWidget(self.x_bins_spin)
        row_bins.addWidget(QLabel("Y Bins:"))
        self.y_bins_spin = QSpinBox()
        self.y_bins_spin.setRange(2, 64)
        self.y_bins_spin.setValue(8)
        self.y_bins_spin.valueChanged.connect(self._on_bins_changed)
        row_bins.addWidget(self.y_bins_spin)

        self.btn_build = QPushButton(self._t("build_chart"))
        self.btn_build.setObjectName("accentBtn")
        self.btn_build.clicked.connect(self.build_chart)

        in_lay.addWidget(self.btn_load)
        in_lay.addWidget(self.lbl_file)
        in_lay.addLayout(row_case)
        in_lay.addLayout(row_unit)
        in_lay.addLayout(row_bins)
        in_lay.addWidget(self.btn_build)
        left_lay.addWidget(g_in)

        # Z-height interactive controls
        g_z = QGroupBox(self._t("hm_z_controls").replace("&", "&&"))
        z_lay = QVBoxLayout(g_z)

        zmin_row = QHBoxLayout()
        zmin_row.addWidget(QLabel("Z Min:"))
        self.zmin_spin = QDoubleSpinBox()
        self.zmin_spin.setRange(-1000.0, 1000.0)
        self.zmin_spin.setDecimals(4)
        self.zmin_spin.setSingleStep(0.01)
        self.zmin_spin.valueChanged.connect(self._on_z_changed)
        zmin_row.addWidget(self.zmin_spin, 1)
        z_lay.addLayout(zmin_row)

        self.zmin_slider = QSlider(Qt.Orientation.Horizontal)
        self.zmin_slider.setRange(0, 1000)
        self.zmin_slider.valueChanged.connect(self._on_zmin_slider)
        z_lay.addWidget(self.zmin_slider)

        zmax_row = QHBoxLayout()
        zmax_row.addWidget(QLabel("Z Max:"))
        self.zmax_spin = QDoubleSpinBox()
        self.zmax_spin.setRange(-1000.0, 1000.0)
        self.zmax_spin.setDecimals(4)
        self.zmax_spin.setSingleStep(0.01)
        self.zmax_spin.valueChanged.connect(self._on_z_changed)
        zmax_row.addWidget(self.zmax_spin, 1)
        z_lay.addLayout(zmax_row)

        self.zmax_slider = QSlider(Qt.Orientation.Horizontal)
        self.zmax_slider.setRange(0, 1000)
        self.zmax_slider.setValue(750)
        self.zmax_slider.valueChanged.connect(self._on_zmax_slider)
        z_lay.addWidget(self.zmax_slider)

        self.btn_auto_z = QPushButton(self._t("hm_auto_z"))
        self.btn_auto_z.clicked.connect(self.reset_auto_z)
        z_lay.addWidget(self.btn_auto_z)

        cmap_row = QHBoxLayout()
        cmap_row.addWidget(QLabel("Colormap:"))
        self.cmap_combo = QComboBox()
        self.cmap_combo.addItems([JMP_CMAP_NAME, SCAN_CMAP_NAME, "coolwarm", "RdYlBu_r", "jet", "turbo", "viridis", "plasma"])
        self.cmap_combo.currentTextChanged.connect(lambda *_: self._rerender())
        cmap_row.addWidget(self.cmap_combo, 1)
        z_lay.addLayout(cmap_row)

        spec_row = QHBoxLayout()
        spec_row.addWidget(QLabel("Flatness Spec (mm):"))
        self.spec_spin = QDoubleSpinBox()
        self.spec_spin.setRange(0.0, 100.0)
        self.spec_spin.setDecimals(3)
        self.spec_spin.setSingleStep(0.05)
        self.spec_spin.setSpecialValueText("Off")
        self.spec_spin.setValue(0.0)
        self.spec_spin.valueChanged.connect(lambda *_: self._rerender())
        spec_row.addWidget(self.spec_spin, 1)
        z_lay.addLayout(spec_row)

        self.chk_contour = QCheckBox(self._t("hm_contours"))
        self.chk_contour.setChecked(False)
        self.chk_contour.stateChanged.connect(lambda *_: self._rerender())
        self.chk_values = QCheckBox(self._t("hm_values"))
        self.chk_values.stateChanged.connect(lambda *_: self._rerender())
        self.chk_points = QCheckBox("Show Probe Points")
        self.chk_points.stateChanged.connect(lambda *_: self._rerender())
        self.chk_3d = QCheckBox(self._t("hm_3d"))
        self.chk_3d.stateChanged.connect(lambda *_: self._rerender())
        z_lay.addWidget(self.chk_contour)
        z_lay.addWidget(self.chk_values)
        z_lay.addWidget(self.chk_points)
        z_lay.addWidget(self.chk_3d)
        left_lay.addWidget(g_z)

        # Export
        g_exp = QGroupBox("3. Export")
        exp_lay = QHBoxLayout(g_exp)
        self.btn_png = QPushButton("PNG")
        self.btn_pdf = QPushButton("PDF")
        self.btn_png.clicked.connect(self.export_png)
        self.btn_pdf.clicked.connect(self.export_pdf)
        exp_lay.addWidget(self.btn_png)
        exp_lay.addWidget(self.btn_pdf)
        left_lay.addWidget(g_exp)
        left_lay.addStretch(1)

        # Right preview
        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(10, 10, 10, 10)
        self.chart_view = ChartPreviewView()
        self.chart_view.set_empty_text(self._t("hm_empty_title"), self._t("hm_empty_hint"))
        right_lay.addWidget(self.chart_view, 1)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

        # Status bar
        status_wrap = QHBoxLayout()
        status_wrap.setContentsMargins(12, 4, 12, 8)
        self.status_lbl = QLabel()
        set_status_message(self.status_lbl, self._t("hm_status_ready"), "info")
        status_wrap.addWidget(self.status_lbl, 1)
        root.addLayout(status_wrap)

    def toggle_theme(self) -> None:
        nxt = "dark" if get_current_theme() == "light" else "light"
        set_app_theme(nxt, QApplication.instance())
        self.btn_theme.setText(self._t("btn_theme_dark") if nxt == "light" else self._t("btn_theme_light"))
        self._rerender()

    def export_template(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self._t("hm_export_template"), "Flatness_Template.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        try:
            out = save_flatness_template(path)
            set_status_message(self.status_lbl, self._t("hm_status_tpl_saved", path=str(out)), "ok")
        except Exception as exc:
            set_status_message(self.status_lbl, str(exc), "error")
            QMessageBox.critical(self, "Error", str(exc))

    def open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            self._t("hm_load_raw"),
            "",
            "Flatness Raw Data (*.xls *.xlsx *.xlsm *.csv *.txt *.tsv *.jrp);;All Files (*)",
        )
        if not path:
            return
        try:
            sheet_name = None
            p = Path(path)
            if _is_excel_binary(p):
                xl = pd.ExcelFile(p)
                if len(xl.sheet_names) > 1:
                    dlg = MultiSheetDialog(xl.sheet_names, self._lang, self)
                    if not dlg.exec() or not dlg.selected():
                        return
                    sheet_name = dlg.selected()[0]
                else:
                    sheet_name = xl.sheet_names[0]
            ds = load_flatness_data(p, sheet_name=sheet_name)
            self._dataset = ds
            self.lbl_file.setText(f"{ds.source_name}" + (f" [{sheet_name}]" if sheet_name else ""))

            if ds.case_type_hint:
                self.case_combo.blockSignals(True)
                self.case_combo.setCurrentText(ds.case_type_hint)
                self.case_combo.blockSignals(False)
                nx, ny = default_bin_counts(ds.case_type_hint)
                self.x_bins_spin.blockSignals(True)
                self.y_bins_spin.blockSignals(True)
                self.x_bins_spin.setValue(nx)
                self.y_bins_spin.setValue(ny)
                self.x_bins_spin.blockSignals(False)
                self.y_bins_spin.blockSignals(False)

            self.slice_combo.blockSignals(True)
            self.slice_combo.clear()
            self.slice_combo.addItems(list(ds.grids.keys()))
            self.slice_combo.blockSignals(False)
            self.reset_auto_z(render=False)
            set_status_message(self.status_lbl, self._t("hm_status_loaded", name=ds.source_name, mode=ds.mode), "ok")
        except Exception as exc:
            set_status_message(self.status_lbl, str(exc), "error")
            QMessageBox.critical(self, "Error", str(exc))

    def _current_grid(self) -> np.ndarray | None:
        if self._dataset is None:
            return None
        key = self.slice_combo.currentText()
        grid = self._dataset.grids.get(key)
        return grid if grid is not None else next(iter(self._dataset.grids.values()), None)

    def _on_case_changed(self, case_type: str) -> None:
        nx, ny = default_bin_counts(case_type)
        self.x_bins_spin.blockSignals(True)
        self.y_bins_spin.blockSignals(True)
        self.x_bins_spin.setValue(nx)
        self.y_bins_spin.setValue(ny)
        self.x_bins_spin.blockSignals(False)
        self.y_bins_spin.blockSignals(False)
        self._on_bins_changed()

    def _on_bins_changed(self) -> None:
        if self._dataset is None:
            return
        if not self._dataset.point_clouds:
            if self._figure is not None:
                self._rerender()
            return
        cur_slice = self.slice_combo.currentText()
        self._dataset = rebin_flatness_dataset(
            self._dataset,
            case_type=self.case_combo.currentText(),
            nx_bins=self.x_bins_spin.value(),
            ny_bins=self.y_bins_spin.value(),
        )
        if cur_slice in self._dataset.grids:
            self.slice_combo.blockSignals(True)
            self.slice_combo.setCurrentText(cur_slice)
            self.slice_combo.blockSignals(False)
        self.reset_auto_z(render=self._figure is not None)

    def _on_slice_changed(self) -> None:
        if self._dataset is not None:
            self.reset_auto_z(render=self._figure is not None)

    def reset_auto_z(self, render: bool = True) -> None:
        grid = self._current_grid()
        if grid is None:
            return
        finite = grid[np.isfinite(grid)]
        if not finite.size:
            return
        self._data_zmin = float(np.min(finite))
        self._data_zmax = float(np.max(finite))
        span = max(1e-4, self._data_zmax - self._data_zmin)
        self.zmin_spin.blockSignals(True)
        self.zmax_spin.blockSignals(True)
        self.zmin_slider.blockSignals(True)
        self.zmax_slider.blockSignals(True)
        self.zmin_spin.setValue(self._data_zmin)
        self.zmax_spin.setValue(self._data_zmax)
        self.zmin_spin.setSingleStep(max(1e-4, span / 25.0))
        self.zmax_spin.setSingleStep(max(1e-4, span / 25.0))
        # [lo, hi] = [d_min - 0.5*span, d_max + 0.5*span] => d_min=250, d_max=750
        self.zmin_slider.setValue(250)
        self.zmax_slider.setValue(750)
        self.zmin_spin.blockSignals(False)
        self.zmax_spin.blockSignals(False)
        self.zmin_slider.blockSignals(False)
        self.zmax_slider.blockSignals(False)
        if render and self._figure is not None:
            self._rerender()

    def _sync_z_sliders(self) -> None:
        span = max(1e-4, self._data_zmax - self._data_zmin)
        lo = self._data_zmin - span * 0.5
        hi = self._data_zmax + span * 0.5
        denom = max(1e-9, hi - lo)
        pos_min = int(round(np.clip((self.zmin_spin.value() - lo) / denom, 0.0, 1.0) * 1000))
        pos_max = int(round(np.clip((self.zmax_spin.value() - lo) / denom, 0.0, 1.0) * 1000))
        self.zmin_slider.blockSignals(True)
        self.zmax_slider.blockSignals(True)
        self.zmin_slider.setValue(pos_min)
        self.zmax_slider.setValue(pos_max)
        self.zmin_slider.blockSignals(False)
        self.zmax_slider.blockSignals(False)

    def _on_zmin_slider(self, val: int) -> None:
        span = max(1e-4, self._data_zmax - self._data_zmin)
        lo = self._data_zmin - span * 0.5
        hi = self._data_zmax + span * 0.5
        z_val = min(lo + (val / 1000.0) * (hi - lo), float(self.zmax_spin.value()) - 1e-4)
        self.zmin_spin.blockSignals(True)
        self.zmin_spin.setValue(z_val)
        self.zmin_spin.blockSignals(False)
        self._rerender()

    def _on_zmax_slider(self, val: int) -> None:
        span = max(1e-4, self._data_zmax - self._data_zmin)
        lo = self._data_zmin - span * 0.5
        hi = self._data_zmax + span * 0.5
        z_val = max(lo + (val / 1000.0) * (hi - lo), float(self.zmin_spin.value()) + 1e-4)
        self.zmax_spin.blockSignals(True)
        self.zmax_spin.setValue(z_val)
        self.zmax_spin.blockSignals(False)
        self._rerender()

    def _on_z_changed(self) -> None:
        self._sync_z_sliders()
        self._rerender()

    def build_chart(self) -> None:
        if self._dataset is None:
            set_status_message(self.status_lbl, self._t("hm_err_no_data"), "error")
            return
        self._rerender(force=True)
        set_status_message(self.status_lbl, self._t("hm_status_built"), "ok")

    def _current_point_cloud(self) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        if self._dataset is None or not self._dataset.point_clouds:
            return None
        key = self.slice_combo.currentText()
        return self._dataset.point_clouds.get(key)

    def _rerender(self, force: bool = False) -> None:
        if self._dataset is None or (self._figure is None and not force):
            return
        grid = self._current_grid()
        if grid is None:
            return
        try:
            fig = render_flatness_heatmap(
                grid,
                case_type=self.case_combo.currentText(),
                z_min=float(self.zmin_spin.value()),
                z_max=float(self.zmax_spin.value()),
                cmap=self.cmap_combo.currentText(),
                show_contours=self.chk_contour.isChecked(),
                show_values=self.chk_values.isChecked(),
                show_points=self.chk_points.isChecked(),
                spec_limit=float(self.spec_spin.value()) if self.spec_spin.value() > 0.0 else None,
                view_3d=self.chk_3d.isChecked(),
                x_labels=self._dataset.x_labels,
                y_labels=self._dataset.y_labels,
                x_edges=self._dataset.x_edges,
                y_edges=self._dataset.y_edges,
                unit_label=self.slice_combo.currentText(),
                point_cloud=self._current_point_cloud(),
                theme=get_current_theme(),
                lang=self._lang,
                figure=self._figure,
            )
            self._figure = fig
            self.chart_view.set_figure(fig, dpi=180, animate=False)
        except Exception as exc:
            set_status_message(self.status_lbl, str(exc), "error")

    def export_png(self) -> None:
        if self._figure is None:
            set_status_message(self.status_lbl, self._t("hm_err_no_chart"), "error")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", "Flatness_Heatmap.png", "PNG (*.png)")
        if path:
            self._figure.savefig(path, dpi=240, bbox_inches="tight", facecolor=self._figure.get_facecolor())
            set_status_message(self.status_lbl, self._t("status_saved_report", path=path), "ok")

    def export_pdf(self) -> None:
        if self._figure is None:
            set_status_message(self.status_lbl, self._t("hm_err_no_chart"), "error")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF", "Flatness_Heatmap.pdf", "PDF (*.pdf)")
        if path:
            with PdfPages(path) as pdf:
                pdf.savefig(self._figure, dpi=220, bbox_inches="tight", facecolor=self._figure.get_facecolor())
            set_status_message(self.status_lbl, self._t("status_saved_report", path=path), "ok")
