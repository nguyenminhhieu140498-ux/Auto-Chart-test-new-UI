# Auto Chart - test new UI (v3.0.1)

Cross-platform desktop application (**Windows** and **macOS**) featuring a **JMP-style Multi-Window Workspace** for cosmetic measurement analysis, unit-to-vendor mapping, 2-part Build Matrix bridging, interactive Data Table & Stack transformations, Tabulate summary tables, Drag & Drop Graph Builder, Top Sub vs FATP fleet comparison, BC/TC 2D & 3D Scan Flatness Heatmap visualization, and WYSIWYG Excel / PDF / PPTX report exports.

## JMP-Style Multi-Window Workflow (v3.0.0)

1. **Unit Mapping Launcher (`jmp_launcher.py` & `bm_parser.py`):**
   - **Direct Measurement Preview, Scrollable Panel & Searchable Mapping:** Opens measurement files directly into preview without a format selector, with a scrollable mapping panel, non-clipping searchable mapping dropdowns showing clear file + role labels, exact & fuzzy match, unit deduplication, color-coded status bar, and automatic spec extraction from raw sheet limit rows.
   - **2-Part Build Matrix Parser (`bm_parser.py`):** Automatically parses Build Matrix sheets into **Table 1** (Summary / Notes keeping all rows) and **Table 2** (Detailed BOM `Component -> Vendor` running values joined with `" | "`).
   - **Clean Column Names & Accurate Numeric Detection:** Keeps column names clean without adding source prefixes after mapping, and automatically preserves numeric measurement columns (even when loaded from `object`-dtype raw sheets) when opening the Data Table.
   - Primary **"Open Data Table"** button launches the interactive Data Table, alongside **Export Mapped Excel** directly from the Launcher, plus quick-launch buttons for **Top Sub vs FATP**, **Flatness Heatmap (2D/3D)**, **Classic Mode** (`AutoChartingWindow`), Light/Dark theme toggle, and EN/ZH/VI language switcher.
2. **JMP Data Table (`jmp_data_table.py`):**
   - Virtualized `QTableView` (20k+ rows) with a prominent **24×24 icon+text Data Table toolbar**, left sidebar (`Table Info`, `Columns` with Numeric/Character type icons and **`Numeric <-> Character` type conversion**, live `Rows` summary), inline `Data Filter`, upgraded `Spec Limits` editor (`Ctrl/Cmd+C` / `Ctrl/Cmd+V` rectangular multi-cell paste, Excel-style header search/filter bar, and `Apply to Filtered`), **Tabulate** launcher, Save/Don't Save/Cancel close prompt, right-click row exclusion/selection, and 2-way selection sync with Graph Builder.
3. **Stack Dialog (`jmp_stack_dialog.py`):**
   - JMP-style **Stack** dialog (`Tables -> Stack`) to stack multiple measurement columns into `(Label, Data)` with `Stack By Row`, `Eliminate missing rows`, `Move Columns` (`To First` / `To Last`), and `Non-stacked columns` (`Keep All` / `Drop All` / `Select`) while preserving per-column spec limits.
4. **Drag & Drop Graph Builder (`jmp_graph_builder.py`, `jmp_icons.py`, `jmp_local_filter.py` & `jmp_axis_dialog.py`) & Tabulate (`jmp_tabulate.py`):**
   - Exact JMP Graph Builder layout (`▾ Graph Builder`, `Undo`, `Start Over`, `Done`, 16 element icon toggles, left `Columns` + element properties, `Group X`/`Wrap`/`Overlay`/`Y`/`Group Y`/`Color`/`Size`/`Interval`/`Map Shape`/`X`/`Freq`/`Page` drop zones, and right-side Legend).
   - **Interactive Legend & Thinner JMP Lines:** Thinner JMP-style lines with easier click-to-pick selection, clickable Legend color swatches (`QColorDialog`), and Legend label click-to-highlight.
   - **JMP Top-Right Toolbar & Custom Tool Cursors:** Includes `Reset View`, `Selection` (with clipboard copy), `Grabber` (pan/zoom), `Show Data Table` (raises source Data Table), custom `QCursor` per active tool, and **Local Data Filter** with live per-card value search and AND/OR multi-column filtering.
   - **Publication-Grade JMP Rendering, Tabulate & Exports:** Zero-overlap, zero-skip 2×2+ faceted X-axis and Per-Factor Mean layout with progressive tilt and crisp **300-DPI** export, scaled edge-safe multi-spec `USL`/`LSL`/`Nominal` labels, Caption Box `"Mean"` rendered inside the plot frame, double-click inline rename for chart/axis titles, crisp JMP Box Plots with small adaptive outliers, Group X/Y faceted beige headers, drag-out-to-delete variable pills, direct axis drag pan/zoom + double-click **Axis Settings** (`Scale`, `Tick/Bin Increment`, `Axis Label Row`, `Reference Lines` & shaded `Allow Ranges` Spec Zones, live `Preview`), hover tooltip, 2-way canvas brush/click selection sync, **Done** presentation mode, exact JMP **Tabulate** UI with **Copy Table as Image** to clipboard, interactive row/column resizing, nested multi-level merged headers (including top column-name banner row for dragged column fields), `All` total row, merged multi-level Excel export, and streamlined PDF / PPTX export (**`Chart Only`** vs **`Chart + Tabulate`**).
5. **Legacy v2.5.0 Sync (`Classic Mode`, `Top Sub vs FATP` & `Flatness Heatmap`):**
   - **Classic Mode**, **Top Sub vs FATP** (including **"Open in JMP Table / Graph Builder"**), and **Flatness Heatmap (2D/3D)** are synchronized with the v2.5.0 baseline, and both **Classic Mode** and **Top Sub vs FATP** share the same unified scrollable mapping UI (direct measurement preview, searchable file+role dropdowns, 2-part Build Matrix Table 1 / Table 2 selector, and Export Mapped Excel).

## Key Features (v2.4.0 – v2.5.0)

- **Top-Strip Per-Factor Mean Values & Collapsible JMP Controls:** Per-factor means render in a clean, non-overlapping header strip above the plot (with adaptive stride for dense X points); `JMPChartControlsBar` collapses/expands to maximize chart preview space.
- **Scrollable Multi-Unit SN Highlight & Fail SN Search:** Search or enter one or multiple Unit SNs (comma-separated) or check them from a scrollable list to highlight multiple trajectories simultaneously; Fail SN tables include search input + **Show All** / **None** buttons.
- **Top Sub vs FATP Fail Trajectory Fix & Parity:** Fixed Fail SN selection mapping (`fatp_sn_key` -> `__unit_key`) so Fail Unit Trajectory always plots reliably, with full search, Show All / None, and multi-SN highlight support.
- **3D Scan Flatness Heatmap Model:** Realistic GOM/ATOS-style 3D scan surface with discrete 14-band Rainbow colormap, rounded chassis silhouette, 4 corner rubber-foot markers on Bottom Case, and hollowed-out **Keyboard & Trackpad cutouts** on Top Case.
- **BC / TC Flatness Heatmap Mode:** Import CMM `:BEGIN/:END` raw data (`.xls`/`.txt`/`.csv`/`.xlsx`, including UTF-16 BOM) or JMP `.jrp` files, auto-detect Top Case (6×8 bins) vs Bottom Case (12×8 bins), adjust Z Min/Max sliders interactively, and export PNG/PDF.
- **Flexible Breakdown, Vendor Comparison & Light/Dark Theme:** Row-only / column-only / same-field breakdowns, paired box plots + connected mean curves, Light/Dark mode, `?` help badges, and WYSIWYG exports.

- **Interactive JMP-Style Chart Controls:** Live Y-axis Min/Max, Major Step, Minor Ticks, Pass/Fail/Highlight line colors, Caption Box stats (Mean per factor, N), and click-to-highlight individual units (dimming all others) with WYSIWYG export.
- **BC / TC Flatness Heatmap Mode:** Import CMM `:BEGIN/:END` raw data (`.xls`/`.txt`/`.csv`/`.xlsx`, including UTF-16 BOM) or JMP `.jrp` files, auto-detect Top Case (6×8 bins, preserving empty trackpad/keyboard cutouts) vs Bottom Case (12×8 bins), switch units or Mean across units, adjust Z Min/Max sliders interactively, and export PNG/PDF.
- **Flexible Breakdown & Vendor Sync:** Independent vendor filter sync after Auto-Map; supports row-only, column-only, and same-field breakdowns without empty cross-panels; real breakdown field titles in Vendor Commonality tables.
- **Vendor Comparison & Fail Preview:** Paired box plots + connected mean curves + per-point mean annotations; compact 2-column Fail Unit preview with full 3-column details in exported reports.
- **Top Sub vs FATP Fleet Parity:** Fuzzy Match + threshold, fixed Vendor/Breakdown faceting, and full v2.3.0 chart controls & theme parity.
- **UX & Polish:** Light/Dark theme switcher, `?` help badges and step-by-step Quick Start Guide, expanded Insight Raw preview (50×30 + load-more), color-coded status bar, Single Spec auto-fill, and mouse-wheel lock on field dropdowns.

---

## Quick Start from GitHub ZIP (Windows & macOS — No `.app` or `.dmg` Required)

### Requirements (Python Version & OS)
- **Supported Python:** **Python 3.10 – 3.14 (64-bit) recommended**.
  - **Not supported:** Python **3.16+** (PySide6 does not yet provide wheels for 3.16) or 32-bit Python.
- **OS:** Windows 10/11 (64-bit) or macOS 12+ (Apple Silicon `arm64` / Intel `x86_64`).
- **Network:** Internet connection is required **on the first run only** to install packages into `.venv` (`PySide6`, `pandas`, `numpy`, `matplotlib`, `openpyxl`, `xlrd`, `rapidfuzz`, `python-pptx`, `Pillow`, `pytest`). All subsequent launches run offline.

### 1. Download & Extract
1. Click **Code → Download ZIP** on GitHub and extract the folder (the folder containing `run_app.py`).
2. Either double-click **`start_windows.bat`** (Windows) / **`start_macos.command`** (macOS), **OR** open **PowerShell / Command Prompt** (Windows) or **Terminal** (macOS) inside that extracted folder and run the command below.

### 2. Run Directly (Automatic `.venv` Setup)

**Windows (PowerShell or Command Prompt):**
```powershell
py -3 run_app.py
```
*(If `py` is unavailable and Python is on `PATH`, use `python run_app.py`.)*

**macOS (Terminal):**
```bash
python3 run_app.py
```

On the first run, `run_app.py` automatically selects a compatible Python (3.10–3.14), creates a local `.venv` folder, installs dependencies, verifies imports, and launches the desktop app. Subsequent runs skip `pip` and start immediately (even offline).

### 3. Run Inside Your Own Virtual Environment (`venv` / `conda` / `uv`)
If you already activated a Python 3.10–3.14 virtual environment, `run_app.py` detects and reuses it without creating a nested `.venv`:

**Windows:**
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python run_app.py
```

**macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
python run_app.py
```

### Launcher Options & Troubleshooting
- `python run_app.py --check` — Verify/install dependencies without opening the GUI.
- `python run_app.py --reinstall` — Force reinstalling dependencies from `requirements.txt`.
- `python run_app.py --upgrade` — Upgrade `pip` and reinstall dependencies.
- `python run_app.py --isolated` — Force using local `.venv` even when another venv is active.
- **Windows "Python was not found" (Microsoft Store alias):** Always prefer `py -3 run_app.py`, or install Python 3.12 from [python.org](https://www.python.org/downloads/windows/) with **"Add python.exe to PATH"** checked.
- **macOS `python3` missing or unsupported version:** Install Python 3.12 via [python.org](https://www.python.org/downloads/macos/) or `brew install python@3.12` (the launcher automatically checks `/opt/homebrew/bin`, `/usr/local/bin`, and `/Library/Frameworks/Python.framework`).

---

## Optional: Standalone Installers (`.app` / `.dmg` / `.exe`)

If you want to package a standalone installer that does not require Python on recipient machines:

- **macOS (`.app` & `.dmg`):**
  ```bash
  ./build_macos.sh
  ```
  Produces `dist/Auto-Chart-test-new-UI-v3.0.0-macOS-arm64.dmg` (Apple Silicon) or `...-x86_64.dmg` (Intel). Optional signing/notarization uses `MACOS_SIGN_IDENTITY` and `MACOS_NOTARY_PROFILE`.
- **Windows (`.exe` & portable `.zip`):**
  ```bat
  build_windows.bat
  ```

---

## Running Tests

```bash
# Windows (PowerShell)
$env:QT_QPA_PLATFORM="offscreen"; .\.venv\Scripts\python.exe -m pytest -v

# macOS / Linux
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -v
```
