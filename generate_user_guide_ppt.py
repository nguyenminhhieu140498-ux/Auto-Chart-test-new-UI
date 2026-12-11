"""Generate the versioned Auto Charting for Cosmetic Data PowerPoint user guide."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from version import APP_AUTHOR, APP_DISPLAY_TITLE, APP_NAME, APP_SLUG, APP_VERSION_TAG

OUTPUT_NAME = f"{APP_SLUG.replace('-', '_')}_{APP_VERSION_TAG}_User_Guide.pptx"


def add_title(slide, title: str) -> None:
    box = slide.shapes.add_textbox(Inches(0.55), Inches(0.25), Inches(12.2), Inches(0.55))
    paragraph = box.text_frame.paragraphs[0]
    paragraph.text = title
    paragraph.font.size = Pt(24)
    paragraph.font.bold = True
    paragraph.font.color.rgb = RGBColor(29, 78, 216)


def add_bullets(slide, bullets: list[str]) -> None:
    box = slide.shapes.add_textbox(Inches(0.75), Inches(1.15), Inches(11.7), Inches(5.7))
    text_frame = box.text_frame
    text_frame.word_wrap = True
    text_frame.clear()
    for index, text in enumerate(bullets):
        paragraph = text_frame.paragraphs[0] if index == 0 else text_frame.add_paragraph()
        paragraph.text = f"•  {text}"
        paragraph.level = 0
        paragraph.font.size = Pt(19)
        paragraph.space_after = Pt(10)


def add_footer(slide, page_num: int) -> None:
    box = slide.shapes.add_textbox(Inches(0.55), Inches(7.05), Inches(12.2), Inches(0.3))
    p = box.text_frame.paragraphs[0]
    p.text = f"{APP_DISPLAY_TITLE} · {APP_AUTHOR}   |   {page_num}"
    p.font.size = Pt(10)
    p.font.color.rgb = RGBColor(100, 116, 139)


def add_section(prs: Presentation, title: str, bullets: list[str]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_title(slide, title)
    add_bullets(slide, bullets)
    add_footer(slide, len(prs.slides))


def main() -> int:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    title = slide.shapes.add_textbox(Inches(0.8), Inches(2.0), Inches(11.7), Inches(1.2))
    title.text_frame.text = APP_NAME
    title.text_frame.paragraphs[0].font.size = Pt(34)
    title.text_frame.paragraphs[0].font.bold = True
    title.text_frame.paragraphs[0].font.color.rgb = RGBColor(29, 78, 216)
    title.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER

    subtitle = slide.shapes.add_textbox(Inches(0.8), Inches(3.25), Inches(11.7), Inches(0.9))
    subtitle.text_frame.text = f"{APP_VERSION_TAG} — User Guide (EN / 中文 / Tiếng Việt)"
    subtitle.text_frame.paragraphs[0].font.size = Pt(22)
    subtitle.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    add_footer(slide, 1)

    add_section(prs, "1. Launching & Language Selection", [
        f"Install and open {APP_DISPLAY_TITLE} on macOS (.dmg) or Windows (Setup.exe), or run `python auto_charting_app.py`.",
        "Switch between English, 中文 (简体), and Tiếng Việt anytime from the top-right Language selector.",
        "Language changes immediately update all menus, labels, tables, and chart titles/axes.",
    ])

    add_section(prs, "2. Importing Measurement Data", [
        "Click Open Measurements… and choose an Excel workbook (.xlsx / .xlsm).",
        "Fleet Data - PE Format: automatically detects PE headers and skips embedded USL/LSL limit rows while saving them for optional Auto-Fill.",
        "Fleet Data - Insight Raw: displays a live row preview and auto-detects the header row (e.g., Row 2); cleans metadata rows using Column C.",
        "Multiple selected worksheets can be opened in independent windows.",
    ])

    add_section(prs, "3. Unit Mapping & Grouping Filters", [
        "Click Open Unit Mapping… to load vendor/component metadata.",
        "The app automatically detects the highest-overlap serial key column (e.g., PAL_SN111).",
        "Enable Fuzzy SN matching only when serial numbers contain minor typos.",
        "Select Vendor and Breakdown fields; use All / None quick links to filter panels.",
    ])

    add_section(prs, "4. Single Spec & Multi-Spec Setup", [
        "Search and select measurement columns (selections persist across search filters).",
        "Single Spec: enter USL, Target/Nominal, and LSL.",
        "Multi Spec: add rows manually, import/export CSV (in any row order), or click Auto-Fill from Sheet Limits.",
        "Multi-Spec charts display stepped lines, aligned tolerance bands, and collision-free value pills.",
    ])

    add_section(prs, "5. Smooth Preview, Fit Frame & Fail SN Drill-Down", [
        "Use Fit Frame (default) to automatically scale charts cleanly to the window size.",
        "Zoom smoothly toward the cursor with mouse wheel, trackpad pinch, or + / − buttons; drag to pan.",
        "Pass units form a stable baseline; click one or more rows in Fail SN List to overlay only those failing SNs.",
        "Vendor Pass/Fail Commonality reflects both Single Spec and Multi Spec accurately.",
    ])

    add_section(prs, "6. Exporting Reports & Building Installers", [
        "Save PNG exports crisp 240-DPI chart images; Save PDF and Export Excel include selected tables and charts.",
        f"macOS installer: run `python build_macos_installer.py` → `dist/{APP_SLUG}-{APP_VERSION_TAG}-macOS.dmg`.",
        f"Windows installer: run `build_windows.bat` → `dist/{APP_SLUG}-{APP_VERSION_TAG}-Windows-Setup.exe` & Portable `.zip`.",
        "GitHub Actions automatically builds both installers whenever a `v*` version tag is pushed.",
    ])

    output = Path(__file__).resolve().parent / OUTPUT_NAME
    prs.save(output)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
