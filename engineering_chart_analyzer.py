"""Compatibility launcher forwarding to Auto Charting for Cosmetic Data."""
from auto_charting_app import (  # noqa: F401
    AutoChartingWindow,
    EngineeringChartWindow,
    ExportOptionsDialog,
    InsightHeaderDialog,
    MultiSheetDialog,
    main,
)
from version import APP_DISPLAY_TITLE as VERSION_TEXT  # noqa: F401

if __name__ == "__main__":
    raise SystemExit(main())
