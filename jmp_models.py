"""JMP-style data table model and dataframe stacking utilities."""
from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd
from PySide6.QtCore import QObject, Signal


def _coerce_numeric_series_if_applicable(series: pd.Series) -> tuple[pd.Series, bool]:
    """Coerce an object/string series to numeric when >=85% of non-empty values are valid numbers.

    Preserves leading-zero code strings (e.g. '00123') and bool/datetime columns as non-numeric.
    """
    if pd.api.types.is_bool_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
        return series, False
    if pd.api.types.is_numeric_dtype(series):
        return series, True

    non_null = series.dropna()
    if non_null.empty:
        return series, False
    s_str = non_null.astype(str).str.strip()
    non_empty = s_str[s_str != ""]
    if non_empty.empty:
        return series, False

    for val in non_empty.iloc[:200]:
        if (len(val) > 1 and val.startswith("0") and not val.startswith("0.")) or (
            len(val) > 2 and val.startswith("-0") and not val.startswith("-0.")
        ):
            return series, False

    parsed = pd.to_numeric(non_empty, errors="coerce")
    finite_count = int(np.isfinite(parsed.to_numpy(dtype=float, na_value=np.nan)).sum())
    if finite_count == 0:
        return series, False
    if finite_count / len(non_empty) >= 0.85:
        coerced = pd.to_numeric(series, errors="coerce")
        return coerced, True
    return series, False


def _detect_column_type(series: pd.Series) -> str:
    """Return 'Numeric' for numeric non-bool series, else 'Character'."""
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return "Numeric"
    return "Character"


def _to_finite_float(val: object) -> float | None:
    """Convert val to a finite float, returning None for None/NaN/Inf/invalid."""
    if val is None:
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    return fv if np.isfinite(fv) else None


def _extract_spec_bounds(
    spec: dict[str, float | None] | None,
) -> tuple[float | None, float | None, float | None]:
    """Extract (lsl, target, usl) from a spec dict, supporting common key casings."""
    if not spec:
        return None, None, None
    lsl = spec.get("LSL") if "LSL" in spec else spec.get("lsl")
    usl = spec.get("USL") if "USL" in spec else spec.get("usl")
    target = (
        spec.get("Target")
        if "Target" in spec
        else spec.get("target", spec.get("Nominal", spec.get("nominal")))
    )
    return (
        _to_finite_float(lsl),
        _to_finite_float(target),
        _to_finite_float(usl),
    )


class JMPDataTableModel(QObject):
    """Reactive data-table model holding DataFrame, specs, column types, and row states."""

    selectionChanged = Signal(object)
    rowStatesChanged = Signal()
    specsChanged = Signal()
    dataChanged = Signal()

    def __init__(
        self,
        df: pd.DataFrame | None = None,
        name: str = "Data Table",
        source_info: str = "",
        specs_by_col: dict[str, dict[str, float | None]] | None = None,
        sn_column: str = "",
        column_types: dict[str, str] | None = None,
        column_sources: dict[str, str] | None = None,
        selected_rows: set[int] | None = None,
        excluded_rows: set[int] | None = None,
        hidden_rows: set[int] | None = None,
        labeled_rows: set[int] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.df: pd.DataFrame = df.reset_index(drop=True).copy() if df is not None else pd.DataFrame()
        self.name: str = name
        self.source_info: str = source_info
        self.specs_by_col: dict[str, dict[str, float | None]] = (
            {str(k): dict(v) for k, v in specs_by_col.items()}
            if specs_by_col is not None
            else {}
        )
        self.sn_column: str = sn_column

        provided_types = column_types or {}
        self.column_types: dict[str, str] = {}
        for col in self.df.columns:
            col_name = str(col)
            if col_name in provided_types:
                self.column_types[col_name] = provided_types[col_name]
            elif col_name == self.sn_column:
                self.column_types[col_name] = _detect_column_type(self.df[col])
            else:
                coerced, is_num = _coerce_numeric_series_if_applicable(self.df[col])
                if is_num:
                    self.df[col] = coerced
                    self.column_types[col_name] = "Numeric"
                else:
                    self.column_types[col_name] = "Character"

        self.column_sources: dict[str, str] = (
            {str(k): str(v) for k, v in column_sources.items()}
            if column_sources is not None
            else {}
        )

        n_rows = len(self.df)
        self.selected_rows: set[int] = self._filter_valid_rows(selected_rows or set(), n_rows)
        self.excluded_rows: set[int] = self._filter_valid_rows(excluded_rows or set(), n_rows)
        self.hidden_rows: set[int] = self._filter_valid_rows(hidden_rows or set(), n_rows)
        self.labeled_rows: set[int] = self._filter_valid_rows(labeled_rows or set(), n_rows)

    @staticmethod
    def _filter_valid_rows(rows: Iterable[int], n_rows: int) -> set[int]:
        return {int(r) for r in rows if 0 <= int(r) < n_rows}

    def set_selected_rows(self, rows: set[int]) -> None:
        """Replace the active row selection and emit selectionChanged."""
        self.selected_rows = self._filter_valid_rows(rows, len(self.df))
        self.selectionChanged.emit(set(self.selected_rows))

    def select_by_sn(self, sns: set[str]) -> None:
        """Select all rows whose sn_column value matches any string in sns."""
        if not self.sn_column or self.sn_column not in self.df.columns or not sns:
            self.set_selected_rows(set())
            return

        target_sns = {str(s) for s in sns}
        col_series = self.df[self.sn_column]
        matched: set[int] = set()
        for idx, val in enumerate(col_series):
            if pd.notna(val) and str(val) in target_sns:
                matched.add(idx)
        self.set_selected_rows(matched)

    def exclude_rows(self, rows: set[int]) -> None:
        """Add row indices to excluded_rows and emit rowStatesChanged."""
        valid = self._filter_valid_rows(rows, len(self.df))
        self.excluded_rows |= valid
        self.rowStatesChanged.emit()

    def clear_exclusions(self) -> None:
        """Clear all excluded rows and emit rowStatesChanged."""
        self.excluded_rows.clear()
        self.rowStatesChanged.emit()

    def numeric_columns(self) -> list[str]:
        """Return column names typed as 'Numeric' in DataFrame column order."""
        return [
            str(col)
            for col in self.df.columns
            if self.column_types.get(str(col)) == "Numeric"
        ]

    def character_columns(self) -> list[str]:
        """Return column names typed as 'Character' in DataFrame column order."""
        return [
            str(col)
            for col in self.df.columns
            if self.column_types.get(str(col)) != "Numeric"
        ]

    @staticmethod
    def strip_source_prefix(col: str) -> str:
        """Strip any leading 'ML: ', 'BM: ', or 'Raw: ' source prefix from a column name."""
        for prefix in ("ML: ", "BM: ", "Raw: "):
            if col.startswith(prefix):
                return col[len(prefix):]
        return col

    def display_column_name(self, col: str) -> str:
        """Return clean unprefixed column name for UI display."""
        return self.strip_source_prefix(str(col))

    def export_dataframe(self, active_only: bool = False) -> pd.DataFrame:
        """Return a copy of df with guaranteed clean unprefixed column names."""
        df_out = self.active_dataframe() if active_only else self.df.copy()
        df_out.columns = [self.strip_source_prefix(str(c)) for c in df_out.columns]
        return df_out

    def set_column_type(self, col: str, new_type: str, *, emit_signal: bool = True) -> bool:
        """Convert a column between Numeric ('Continuous') and Character ('Nominal')."""
        if col not in self.df.columns:
            return False
        norm = new_type.strip().lower()
        if norm in ("numeric", "continuous"):
            self.df[col] = pd.to_numeric(self.df[col], errors="coerce")
            self.column_types[col] = "Numeric"
        elif norm in ("character", "nominal"):
            self.df[col] = self.df[col].where(self.df[col].notna(), "").astype(str)
            self.column_types[col] = "Character"
        else:
            return False
        if emit_signal:
            self.dataChanged.emit()
        return True

    def active_dataframe(self) -> pd.DataFrame:
        """Return a copy of df with excluded_rows removed."""
        if not self.excluded_rows:
            return self.df.copy()
        keep_indices = [i for i in range(len(self.df)) if i not in self.excluded_rows]
        return self.df.iloc[keep_indices].copy()

    def compute_fail_mask(self, cols: list[str] | None = None) -> np.ndarray:
        """Return a boolean array of length len(df) where True indicates an out-of-spec row."""
        n_rows = len(self.df)
        mask = np.zeros(n_rows, dtype=bool)
        if n_rows == 0:
            return mask

        target_cols = (
            [c for c in cols if c in self.df.columns]
            if cols is not None
            else [str(c) for c in self.df.columns if str(c) in self.specs_by_col]
        )

        for col in target_cols:
            lsl, _, usl = _extract_spec_bounds(self.specs_by_col.get(col))
            if lsl is None and usl is None:
                continue
            vals = pd.to_numeric(self.df[col], errors="coerce").to_numpy(dtype=float)
            if usl is not None:
                mask |= vals > usl
            if lsl is not None:
                mask |= vals < lsl
        return mask

    def fail_summary_df(self) -> pd.DataFrame:
        """Return per-column specification fail counts and yield on active (non-excluded) rows."""
        summary_cols = [
            "Column",
            "N",
            "LSL",
            "Target",
            "USL",
            "Fail Low",
            "Fail High",
            "Fail Total",
            "Yield (%)",
        ]
        active_df = self.active_dataframe()
        rows: list[dict[str, object]] = []

        for col in self.df.columns:
            col_name = str(col)
            if col_name not in self.specs_by_col:
                continue
            lsl, target, usl = _extract_spec_bounds(self.specs_by_col[col_name])
            series = pd.to_numeric(active_df[col_name], errors="coerce").dropna()
            n_valid = int(len(series))

            fail_low = int((series < lsl).sum()) if lsl is not None else 0
            fail_high = int((series > usl).sum()) if usl is not None else 0
            fail_mask = pd.Series(False, index=series.index)
            if lsl is not None:
                fail_mask |= series < lsl
            if usl is not None:
                fail_mask |= series > usl
            fail_total = int(fail_mask.sum())
            yield_pct = ((n_valid - fail_total) / n_valid * 100.0) if n_valid > 0 else 0.0

            rows.append(
                {
                    "Column": col_name,
                    "N": n_valid,
                    "LSL": lsl,
                    "Target": target,
                    "USL": usl,
                    "Fail Low": fail_low,
                    "Fail High": fail_high,
                    "Fail Total": fail_total,
                    "Yield (%)": round(yield_pct, 2),
                }
            )

        if not rows:
            return pd.DataFrame(columns=summary_cols)
        return pd.DataFrame(rows, columns=summary_cols)


def stack_dataframe(
    model: JMPDataTableModel,
    stack_cols: list[str],
    *,
    data_col: str = "Data",
    label_col: str = "Label",
    output_name: str = "Stacked Data",
    keep_non_stacked: str = "all",
    keep_cols: list[str] | None = None,
    stack_by_row: bool = True,
    eliminate_missing: bool = False,
    move_to: str = "last",
) -> JMPDataTableModel:
    """Stack measurement columns into (label_col, data_col) while preserving non-stacked columns and specs."""
    df = model.df
    valid_stack_cols = [c for c in stack_cols if c in df.columns]
    stack_set = set(valid_stack_cols)
    all_non_stacked = [str(c) for c in df.columns if str(c) not in stack_set]

    if keep_non_stacked == "none":
        kept_non_stacked: list[str] = []
    elif keep_non_stacked in ("selected", "custom") or keep_cols is not None:
        requested = set(keep_cols or [])
        kept_non_stacked = [c for c in all_non_stacked if c in requested]
    else:
        kept_non_stacked = all_non_stacked
    kept_non_stacked = [c for c in kept_non_stacked if c not in (data_col, label_col)]

    if not valid_stack_cols or len(df) == 0:
        empty_cols = (
            [label_col, data_col] + kept_non_stacked
            if move_to == "first"
            else kept_non_stacked + [label_col, data_col]
        )
        empty_df = pd.DataFrame(columns=empty_cols)
        col_types = {
            c: model.column_types.get(c, "Character") for c in kept_non_stacked
        }
        col_types[label_col] = "Character"
        col_types[data_col] = "Numeric"
        new_specs = {
            c: dict(model.specs_by_col[c])
            for c in kept_non_stacked + valid_stack_cols
            if c in model.specs_by_col
        }
        new_sources = {
            c: model.column_sources[c]
            for c in kept_non_stacked
            if c in model.column_sources
        }
        return JMPDataTableModel(
            df=empty_df,
            name=output_name,
            source_info=f"Stacked from {model.name}",
            specs_by_col=new_specs,
            sn_column=model.sn_column if model.sn_column in empty_cols else "",
            column_types=col_types,
            column_sources=new_sources,
        )

    n_rows = len(df)
    n_stack = len(valid_stack_cols)
    stacked_matrix = df[valid_stack_cols].to_numpy()

    if stack_by_row:
        row_idx = np.repeat(np.arange(n_rows), n_stack)
        labels = np.tile(np.array(valid_stack_cols, dtype=object), n_rows)
        values = stacked_matrix.ravel(order="C")
    else:
        row_idx = np.tile(np.arange(n_rows), n_stack)
        labels = np.repeat(np.array(valid_stack_cols, dtype=object), n_rows)
        values = stacked_matrix.ravel(order="F")

    data_dict: dict[str, object] = {}
    for col in kept_non_stacked:
        data_dict[col] = df[col].to_numpy()[row_idx]

    data_dict[label_col] = pd.Series(labels, dtype="object")
    data_dict[data_col] = pd.to_numeric(pd.Series(values), errors="coerce")

    if move_to == "first":
        ordered_cols = [label_col, data_col] + kept_non_stacked
    else:
        ordered_cols = kept_non_stacked + [label_col, data_col]

    result_df = pd.DataFrame(data_dict)[ordered_cols]

    if eliminate_missing:
        result_df = result_df.dropna(subset=[data_col]).reset_index(drop=True)
    else:
        result_df = result_df.reset_index(drop=True)

    col_types = {
        c: model.column_types.get(c, _detect_column_type(result_df[c]))
        for c in kept_non_stacked
    }
    col_types[label_col] = "Character"
    col_types[data_col] = "Numeric"

    new_specs: dict[str, dict[str, float | None]] = {}
    for col in kept_non_stacked + valid_stack_cols:
        if col in model.specs_by_col:
            new_specs[col] = dict(model.specs_by_col[col])

    sn_col = model.sn_column if model.sn_column in ordered_cols else ""
    new_sources = {
        c: model.column_sources[c]
        for c in kept_non_stacked
        if c in model.column_sources
    }

    return JMPDataTableModel(
        df=result_df,
        name=output_name,
        source_info=f"Stacked from {model.name}",
        specs_by_col=new_specs,
        sn_column=sn_col,
        column_types=col_types,
        column_sources=new_sources,
    )
