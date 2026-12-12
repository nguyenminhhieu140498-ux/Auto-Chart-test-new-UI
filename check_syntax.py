"""Verify Python syntax across all application and build modules."""
from __future__ import annotations

import py_compile

MODULES = (
    "version.py",
    "i18n.py",
    "app_icon.py",
    "run_app.py",
    "deduplication_fix.py",
    "insight_raw_reader.py",
    "bm_parser.py",
    "cosmetic_charts.py",
    "chart_viewer.py",
    "ui_shared.py",
    "jmp_models.py",
    "jmp_icons.py",
    "jmp_local_filter.py",
    "jmp_axis_dialog.py",
    "jmp_data_table.py",
    "jmp_stack_dialog.py",
    "jmp_graph_builder.py",
    "jmp_tabulate.py",
    "jmp_launcher.py",
    "topsub_comparison_window.py",
    "flatness_heatmap.py",
    "auto_charting_app.py",
    "engineering_charts.py",
    "engineering_chart_analyzer.py",
    "build_macos_installer.py",
    "build_windows_installer.py",
    "generate_user_guide_ppt.py",
)

for name in MODULES:
    py_compile.compile(name, doraise=True)
print(f"Python syntax OK ({len(MODULES)} modules)")
