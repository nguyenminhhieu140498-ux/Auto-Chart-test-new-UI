# Changelog

All notable changes to **Auto Chart - test new UI** are documented here.
Each update increments `APP_VERSION` in `version.py` and tags the release (`vX.Y.Z`).

## v3.0.1 — 2026-12-14
### Embedded Spec Extraction Fix & Full-Frame Crisp Graph Builder Canvas
- **Restored Embedded Spec Limits on Data Table Open:** Fixed `insight_raw_reader.py` to detect PE-Format (`USL(mm)` / `LSL(mm)` / `Nominal` / `Target` in any column, including `Limit` col) and Insight Raw limit rows, strip them cleanly before data typing, and preserve all `specs_by_col` into Data Table & Graph Builder.
- **Full-Frame Crisp Graph Builder Canvas:** Removed the `QScrollArea` wrapper around `FigureCanvasQTAgg` that caused chart clipping and macOS Retina horizontal scroll smearing; charts now always fit cleanly within the viewport with debounced `resizeEvent` recalculation, adaptive font scaling, and 300-DPI tight exports.
- **Unified Scrollable Mapping & Clean Column Names:** Scrollable left mapping panel with non-clipping searchable dropdowns across JMP Launcher, Classic Mode, and TopSub vs FATP; no column source prefixes added after mapping; automatic numeric dtype preservation on Data Table open; Tabulate top column-name banner header row.

## v3.0.0 — 2026-12-12
### Legacy v2.5.0 Sync, 2-Part Build Matrix Parser, Column Prefixes & JMP Graph/Tabulate Polish
- **Legacy v2.5.0 Sync:** Synchronized Classic Mode (`auto_charting_app.py`), TopSub vs FATP (`topsub_comparison_window.py`), and Flatness Heatmap (`flatness_heatmap.py`) with the v2.5.0 baseline and latest stability fixes.
- **Streamlined Launcher (`jmp_launcher.py`):**
  - **Direct Measurement Preview:** Removed the redundant format selector for immediate measurement file preview.
  - **`"Open Data Table"` Rename & Direct Excel Export:** Renamed the primary launch button to **"Open Data Table"** and added **Export Mapped Excel** directly from the Launcher.
  - **Searchable Mapping Dropdowns:** Added searchable mapping dropdowns with clear file + role labels.
- **2-Part Build Matrix Parser (`bm_parser.py`):** Splits Build Matrix sheets into **Table 1** (Summary / Notes keeping all rows) and **Table 2** (Detailed BOM `Component -> Vendor` running values joined with `" | "`).
- **UI-Only Column Prefixes (`Raw:` / `ML:` / `BM:`):** Displays source prefixes (`Raw:`, `ML:`, `BM:`) in the UI to distinguish column origins while automatically stripping prefixes on all exports.
- **Data Table Type Conversion (`jmp_data_table.py`):** Added `Numeric <-> Character` column data type conversion in the Data Table.
- **Zero-Overlap, Zero-Skip Faceted Layout & 300-DPI Export (`jmp_graph_builder.py`):** Zero-overlap, zero-skip 2×2+ faceted X-axis and Per-Factor Mean layout with progressive label tilt and crisp 300-DPI export.
- **Thinner JMP-Style Lines & Easier Picking:** Refined line thickness to match JMP styling with a wider hit radius for easier click-to-pick selection.
- **Interactive Legend Swatches & Label Highlight:** Added clickable Legend color swatches (`QColorDialog`) for live color customization and Legend label click-to-highlight.
- **Tabulate Copy Table as Image (`jmp_tabulate.py`):** Added **Copy Table as Image** to copy the formatted Tabulate summary directly to the system clipboard.
- **Streamlined PDF / PPTX Export:** Simplified PDF and PowerPoint export options to **`Chart Only`** vs **`Chart + Tabulate`**.

## v2.9.0 — 2026-12-12
### Exact JMP Tabulate UI, Non-Overlapping Smart-Rotated Labels & Scaled Multi-Spec Labels
- **Exact JMP Tabulate UI (`jmp_tabulate.py`):** Refined Tabulate to match JMP's layout with interactive row/column resizing, merged multi-level Excel export, and no Vendor Commonality clutter.
- **100% Non-Overlapping X-Axis & Per-Factor Mean Labels:** Smart geometry-driven label rotation (`0°`/`38°`/`90°`) with panel-adaptive font scaling ensures X-axis ticks and Per-Factor Mean labels never overlap across dense or faceted panels.
- **Scaled Edge-Safe Multi-Spec Labels:** Multi-spec `USL`, `LSL`, and `Nominal` labels dynamically scale and stay safely inside panel edges.

## v2.8.0 — 2026-12-12
### Graph Builder Polish, Multi-Spec Labels, Data Table Toolbar & Nested Tabulate
- **Non-Overlapping Adaptive X Ticks:** Automatically strides and sizes X-axis tick labels so dense factor axes stay legible without overlap.
- **Multi-Spec Per-Segment Reference Labels:** Renders per-segment `USL`, `LSL`, and `Nominal` labels cleanly across multi-spec plots.
- **Caption Box `"Mean"` Inside Plot Frame:** Places the Caption Box `"Mean"` summary inside the plot frame for a tighter, authentic JMP layout.
- **Double-Click Inline Title Rename:** Supports double-clicking chart and axis titles to edit/rename them inline directly on the canvas.
- **Crisp JMP Box Plots with Small Adaptive Outliers:** Refined JMP Box Plot rendering with crisp edges and small adaptive outlier markers.
- **Prominent 24×24 Icon+Text Data Table Toolbar (`jmp_data_table.py`):** Upgraded the Data Table toolbar with larger 24×24 icons and text labels for key actions.
- **Nested Multi-Level `Tabulate` Pivot Table (`jmp_tabulate.py`):** Added multi-level nested grouping with merged headers and an `All` total summary row.

## v2.7.0 — 2026-12-12
### Spec Limits Excel Paste/Filter, Tabulate, Local Filter Search & Tool Cursors
- **Upgraded `SpecLimitsDialog` (`jmp_data_table.py`):** Added `Ctrl/Cmd+C` copy and `Ctrl/Cmd+V` rectangular multi-cell paste (Excel TSV or internal cells), plus an Excel-style header filter bar (`Search` box, `All / Missing Spec / Has Spec` filter, and `Apply to Filtered` quick action).
- **Data Table `Tabulate` & Close Prompt (`jmp_data_table.py`):** Added **Tabulate** toolbar button opening `JMPTabulateWindow`, and `closeEvent` prompting `Save` (Excel `.xlsx` / CSV `.csv`), `Don't Save`, or `Cancel` (skipped in offscreen/suppressed mode).
- **Local Data Filter Value Search (`jmp_local_filter.py`):** Added a live `"Search values..."` `QLineEdit` inside every filter card right above the value toggle buttons.
- **Toolbar Icons & Custom Tool Cursors (`jmp_icons.py`):** Added `"Reset View"` to `make_toolbar_icon` and `make_tool_cursor(tool_name)` returning custom `QCursor` shapes for all interactive tools (`Arrow`, `Help`, `Selection`, `Scroller`, `Grabber`, `Brush`, `Lasso`, `Magnifier`, `Crosshair`, `Ruler`).

## v2.6.0 — 2026-12-12
### JMP Graph Builder Polish, 12-Icon Toolbar & Local Data Filter
- **JMP Typography & Non-Overlapping X Labels:** Refined Graph Builder typography and adaptive X-axis label layout so dense factor labels remain crisp and non-overlapping.
- **Exact Element Styling:** Exact JMP styling for Box Plot, Points, Line, and Line+Box Plot combinations, plus **Group X / Group Y** faceted beige headers.
- **12-Icon JMP Top-Right Toolbar (`jmp_icons.py`):** Added full 12-icon JMP toolbar with **Selection** (including clipboard copy), **Grabber** pan/zoom, **Show Data Table** (raises/focuses the exact source `JMPDataTableWindow`), and **Local Data Filter** (`jmp_local_filter.py`) supporting multi-column **AND/OR** filtering.
- **Workflow & Axis Interaction:** Added **Undo / Start Over / Done** actions, direct axis drag pan/zoom, and double-click **Axis Settings** dialog.

## v2.5.0 — 2026-12-11
### JMP-Style Multi-Window Architecture (Launcher -> Data Table -> Stack -> Graph Builder)
- **Unit Mapping Launcher (`jmp_launcher.py`):** New default entry window (`JMPLauncherWindow`) preserving all SN + Build Matrix Config mapping, Insight Raw header selection, fuzzy match, deduplication, and sheet spec auto-extraction, with a primary **"Open Data Table (JMP)"** button and quick-launch buttons for **Top Sub vs FATP**, **Flatness Heatmap (2D/3D)**, **Classic Mode**, Light/Dark theme, and EN/ZH/VI language switcher.
- **JMP Data Table (`jmp_data_table.py`) & Reactive Model (`jmp_models.py`):** Virtualized Data Table window with live `Columns` / `Rows` sidebar, `Data Filter`, `Spec Limits` editor, right-click row actions, and 2-way `selectionChanged` sync.
- **Stack Dialog (`jmp_stack_dialog.py`):** JMP-style column stacking into `(Label, Data)` with `Stack By Row`, `Eliminate missing rows`, `Move Columns`, and `Non-stacked columns` options while preserving `specs_by_col`.
- **Drag & Drop Graph Builder (`jmp_graph_builder.py` & `jmp_axis_dialog.py`):** Exact JMP Graph Builder layout with 16 element icon toggles, right-rail Legend, drag-out-to-delete drop zones, **Y/X Axis Settings** dialog (`Scale`, `Tick/Bin Increment`, `Axis Label Row`, `Reference Lines` / shaded `Allow Ranges` Spec Zones, live `Preview`), hover tooltip, 2-way canvas brush/click selection sync, **Done** presentation mode, and `PNG / PDF / PPTX / Excel` export.
- **Top Sub vs FATP JMP Bridge:** Added **"Open in JMP Table / Graph Builder"** button in `TopSubComparisonWindow` to open paired TopSub + FATP data and specs directly in `JMPDataTableWindow`.
- **Classic Mode Preserved:** `AutoChartingWindow` remains intact and accessible via **Classic Mode** in the launcher.

## v2.4.0 — 2026-12-11
### Top-Strip Per-Factor Means, Multi-SN Highlight, TopSub Fail Fix & 3D Scan Model
- **Top-Strip Per-Factor Means:** Moved all per-point mean values (Vendor Comparison, TopSub vs FATP Boxplot, and `Per Factor` Caption Box option) into a clean non-overlapping header strip above the plot with adaptive stride for dense X points.
- **Collapsible JMP Controls & Multi-SN Highlight:** Added collapse/expand toggle to `JMPChartControlsBar`, plus a scrollable checkable Unit SN list and direct comma-separated SN search/input to highlight one or multiple units simultaneously.
- **Fail SN Search & Show All / None:** Added live search/input + `Show All` and `None` buttons to the Fail SN table in both Main App and TopSub vs FATP windows.
- **TopSub vs FATP Fail Trajectory Fix:** Fixed Fail SN selection mapping (`fatp_sn_key` -> `__unit_key`) via `sn_aliases` so selecting Fail SNs in the table reliably renders their TopSub vs FATP trajectories.
- **3D Scan Flatness Model:** Upgraded `view_3d=True` in `flatness_heatmap.py` with discrete 14-band `3D Scan Rainbow` colormap, rounded chassis silhouette, Bottom Case rubber-foot markers, and hollowed-out Top Case Keyboard & Trackpad cutouts.

## v2.3.0 — 2026-12-11
### Interactive JMP Controls, Flatness Heatmap, Dark Mode & TopSub Parity
- **Vendor Breakdown Sync & Flexible Faceting:** Independent vendor/breakdown filter refresh preserving user selections across auto-map; supports row-only, column-only, and same-field breakdowns without empty cross-panels.
- **Interactive JMP Chart Preview:** Added `JMPChartControlsBar` (Y Min/Max, Major Step, Minor Ticks, Pass/Fail/Highlight colors, Caption Box stats) and click-to-highlight unit lines with dimming of other units.
- **Flatness Heatmap Mode (`flatness_heatmap.py`):** Dedicated Top Case / Bottom Case flatness heatmap workspace supporting CMM `:BEGIN/:END` raw data (UTF-16/UTF-8 `.xls`/`.txt`/`.csv`/`.xlsx`), JMP `.jrp` scripts, 2D grids, XYZ, and multi-unit tables; auto-detects Top Case (6×8 bins, preserving empty cutouts) vs Bottom Case (12×8 bins), JMP Blue-Gray-Red colormap, interactive Z-height sliders, X/Y bin controls, contours, and 3D surface view.
- **Vendor Comparison & Commonality:** Paired box plots + connected mean curves + per-point mean annotations on Vendor Comparison Chart; real field titles in Vendor Commonality summary; compact 2-column Fail Unit preview with full 3-column details in exports.
- **TopSub vs FATP Parity:** Added Fuzzy Match + threshold, fixed Vendor/Breakdown faceting, and synced all v2.3.0 enhancements.
- **UX & Polish:** Light/Dark theme switcher, `?` help badges and step-by-step Quick Start Guide, expanded Insight Raw preview (50×30 + load-more), color-coded status bar, Single Spec auto-fill, and mouse-wheel lock on field dropdowns.

## v2.2.0 — 2026-12-10
### Cross-Platform ZIP/Venv Support, Bug Fixes & Precision UI Redesign
- **Python 3.10–3.15 & pandas 3.x Wheel Fix:** Updated `requirements.txt` (`pandas>=2.2,<4`, `pytest>=8`, `Pillow>=10.0`) so Windows and macOS users on Python 3.10–3.15 install prebuilt binary wheels cleanly without C/Meson compiler errors.
- **Smart Launcher (`run_app.py`):** Added active virtual environment detection (`venv` / `conda` / `uv`), fast offline-safe dependency caching via `.auto_charting_deps.json`, macOS Homebrew/Framework Python discovery, Windows Microsoft Store stub filtering, ASCII-safe console output, and `--check`, `--reinstall`, `--upgrade`, `--isolated` flags.
- **Cross-Platform Precision Metrology Light UI:** Applied `Fusion` style with an explicit light `QPalette` immune to macOS/Windows Dark Mode bleed, native macOS/Windows typography, two-tier header + file source bar, 2-row chart toolbar, screen-clamped window sizing (`960×620` minimum for 13" laptops and Windows DPI scaling), and complete `:disabled` / focus states.
- **Bug Fixes:** Fixed `InsightHeaderDialog` column labels beyond `Z` (`AA`, `AB`, ...), `TopSubComparisonWindow.start_over()` full state reset, localized `err_map_topsub_first`, `QIntValidator` + safe parsing for max line count, Matplotlib figure cleanup on re-render/close, and `Ctrl/Cmd+O` / `Ctrl/Cmd+0` shortcuts.

## v2.1.0 — 2026-12-05
### New Capabilities & Improvements
- **Build Matrix Config Transpose & Bridging:** Added `read_build_matrix_sheet` and `map_build_matrix` to automatically transpose horizontal `Configs` Build Matrix sheets (e.g. `FATP`) and bridge the Fleet data.
- **Smart Vendor & Breakdown Field Filtering + Search:** Mapping List columns are filtered strictly to `*vendor*` fields while all Build Matrix columns remain available; added live keyword search.
- **Top Sub vs FATP Fleet Comparison Mode:** Added a dedicated comparison workspace.
- **Interactive Chart Stretch (X / Y):** Added chart stretching controls.
- **Strict Auto-Fill from Sheet Limits:** Auto-fill uses only currently selected measurement columns.
- **PowerPoint Report Export:** Added editable report generation.

## v2.0.1 — 2026-12-05
### Installer Script Fix
- Build scripts resolve and change to their own directory automatically.

## v2.0.0 — 2026-12-05
### Rebranding & Architecture
- Renamed the application and consolidated the modular codebase.
- Added centralized semantic versioning.
- Added multilingual desktop UI, interactive chart preview, chart exports, and cross-platform installer builders.
