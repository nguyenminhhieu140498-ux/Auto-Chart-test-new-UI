"""Multilingual UI and chart localization (English, Simplified Chinese, Vietnamese)."""
from __future__ import annotations

LANGUAGES: list[tuple[str, str]] = [
    ("en", "English"),
    ("zh", "中文 (简体)"),
    ("vi", "Tiếng Việt"),
]

DEFAULT_LANGUAGE = "en"

TRANSLATIONS: dict[str, dict[str, str]] = {
    # Window & Header
    "app_subtitle": {
        "en": "Cosmetic Measurement Yield & Multi-Spec Analytics",
        "zh": "外观量测良率与多规格图表分析工具",
        "vi": "Phân tích dữ liệu đo ngoại quan & biểu đồ đa tiêu chuẩn",
    },
    "language_label": {
        "en": "Language",
        "zh": "语言",
        "vi": "Ngôn ngữ",
    },
    "version_footer": {
        "en": "{app_name} {version} — Designed & developed by {author}",
        "zh": "{app_name} {version} — 设计与开发：{author}",
        "vi": "{app_name} {version} — Thiết kế & phát triển bởi {author}",
    },
    "open_measurements": {
        "en": "Open Measurements…",
        "zh": "打开量测数据…",
        "vi": "Mở file dữ liệu đo…",
    },
    "open_mapping": {
        "en": "Open Unit Mapping…",
        "zh": "打开映射表…",
        "vi": "Mở file Mapping…",
    },
    "open_build_matrix": {
        "en": "Open Build Matrix…",
        "zh": "打开 Build Matrix…",
        "vi": "Mở Build Matrix…",
    },
    "bm_optional": {
        "en": "Build Matrix: optional",
        "zh": "Build Matrix：可选",
        "vi": "Build Matrix: tùy chọn",
    },
    "mode_label": {
        "en": "Mode",
        "zh": "模式",
        "vi": "Chế độ",
    },
    "mode_vendor_map": {
        "en": "Map by Vendors",
        "zh": "按供应商分析",
        "vi": "Phân tích theo Vendor",
    },
    "mode_topsub_fatp": {
        "en": "Top Sub vs FATP",
        "zh": "Top Sub vs FATP 对比",
        "vi": "So sánh Top Sub vs FATP",
    },
    "meas_not_loaded": {
        "en": "Measurement workbook: not loaded",
        "zh": "量测工作簿：未加载",
        "vi": "File dữ liệu đo: chưa tải",
    },
    "mapping_optional": {
        "en": "Mapping workbook: optional",
        "zh": "映射工作簿：可选",
        "vi": "File Mapping: tùy chọn",
    },

    # Left panel sections (avoid bare '&' which Qt treats as mnemonic accelerator!)
    "sec_data_mapping": {
        "en": "1. Data · Unit Mapping",
        "zh": "1. 数据与序列号映射",
        "vi": "1. Dữ liệu · Ghép nối Mapping",
    },
    "sec_grouping": {
        "en": "2. Vendor · Breakdown Filters",
        "zh": "2. 供应商与分组筛选",
        "vi": "2. Bộ lọc Vendor · Phân nhóm",
    },
    "sec_charts_columns": {
        "en": "3. Chart Types · Measurement Points",
        "zh": "3. 图表类型与量测点位",
        "vi": "3. Loại biểu đồ · Điểm đo",
    },
    "sec_specs": {
        "en": "4. Specification Limits",
        "zh": "4. 规格上下限设置",
        "vi": "4. Cài đặt giới hạn Spec",
    },
    "sec_actions": {
        "en": "5. Generate · Export",
        "zh": "5. 生成图表与导出报告",
        "vi": "5. Tạo biểu đồ · Xuất báo cáo",
    },

    # Controls labels
    "unit_key_data": {
        "en": "Unit / Serial key (data)",
        "zh": "数据序列号列 (SN)",
        "vi": "Cột SN / Mã máy (dữ liệu)",
    },
    "unit_key_mapping": {
        "en": "Unit / Serial key (mapping)",
        "zh": "映射表序列号列",
        "vi": "Cột SN / Mã máy (mapping)",
    },
    "fuzzy_enable": {
        "en": "Allow fuzzy (similar) SN matches",
        "zh": "允许模糊匹配序列号",
        "vi": "Cho phép ghép gần đúng (Fuzzy SN)",
    },
    "fuzzy_threshold": {
        "en": "Fuzzy threshold (%)",
        "zh": "模糊匹配阈值 (%)",
        "vi": "Ngưỡng khớp mờ (%)",
    },
    "duplicate_mode": {
        "en": "Duplicate SN handling",
        "zh": "重复序列号处理",
        "vi": "Xử lý trùng SN",
    },
    "dup_keep_last_ng": {
        "en": "Keep last + NG",
        "zh": "保留最后一条 + NG 优先",
        "vi": "Giữ lần cuối + ưu tiên NG",
    },
    "dup_keep_last": {
        "en": "Keep last",
        "zh": "保留最后一条",
        "vi": "Giữ lần đo cuối",
    },
    "dup_keep_first": {
        "en": "Keep first",
        "zh": "保留第一条",
        "vi": "Giữ lần đo đầu",
    },
    "auto_map_btn": {
        "en": "Auto-Map Units Before Charting",
        "zh": "自动匹配供应商信息",
        "vi": "Tự động ghép Mapping",
    },
    "vendor_field": {
        "en": "Vendor field (columns / X)",
        "zh": "供应商字段 (列 / X)",
        "vi": "Trường Vendor (cột / X)",
    },
    "search_vendor_field": {
        "en": "Search vendor field…",
        "zh": "搜索供应商字段…",
        "vi": "Tìm trường Vendor…",
    },
    "vendor_values": {
        "en": "Vendor values",
        "zh": "供应商筛选",
        "vi": "Giá trị Vendor",
    },
    "breakdown_field": {
        "en": "Breakdown field (rows / Y)",
        "zh": "细分字段 (行 / Y)",
        "vi": "Trường phân tách (hàng / Y)",
    },
    "search_breakdown_field": {
        "en": "Search breakdown field…",
        "zh": "搜索细分字段…",
        "vi": "Tìm trường phân tách…",
    },
    "breakdown_values": {
        "en": "Breakdown values",
        "zh": "细分筛选",
        "vi": "Giá trị phân tách",
    },
    "select_all": {
        "en": "All",
        "zh": "全选",
        "vi": "Tất cả",
    },
    "select_none": {
        "en": "None",
        "zh": "清空",
        "vi": "Bỏ chọn",
    },
    "select_visible": {
        "en": "Select all",
        "zh": "全选",
        "vi": "Chọn hết",
    },
    "clear_selection": {
        "en": "Clear",
        "zh": "清除",
        "vi": "Bỏ chọn",
    },
    "chart_types_label": {
        "en": "Chart types (multi-select)",
        "zh": "图表类型 (可多选)",
        "vi": "Loại biểu đồ (chọn nhiều)",
    },
    "find_measurements": {
        "en": "Filter measurement columns…",
        "zh": "搜索量测点位列…",
        "vi": "Tìm kiếm cột điểm đo…",
    },
    "numeric_columns": {
        "en": "Measurement columns",
        "zh": "数值量测点位列",
        "vi": "Cột điểm đo",
    },
    "selected_count": {
        "en": "{selected}/{total}",
        "zh": "{selected}/{total}",
        "vi": "{selected}/{total}",
    },
    "spec_mode": {
        "en": "Spec mode",
        "zh": "规格模式",
        "vi": "Chế độ Spec",
    },
    "single_spec": {
        "en": "Single Spec",
        "zh": "单一规格",
        "vi": "Single Spec",
    },
    "multi_spec": {
        "en": "Multi Spec",
        "zh": "多区间规格",
        "vi": "Multi Spec",
    },
    "usl": {
        "en": "USL",
        "zh": "规格上限 (USL)",
        "vi": "Giới hạn trên (USL)",
    },
    "target_nominal": {
        "en": "Target / Nominal",
        "zh": "目标值 (Target)",
        "vi": "Mục tiêu (Target)",
    },
    "lsl": {
        "en": "LSL",
        "zh": "规格下限 (LSL)",
        "vi": "Giới hạn dưới (LSL)",
    },
    "spec_table_label": {
        "en": "Multi-Spec Configuration",
        "zh": "多区间规格配置表",
        "vi": "Bảng cấu hình Multi-Spec",
    },
    "col_start_point": {
        "en": "Start Point",
        "zh": "起始点位",
        "vi": "Điểm bắt đầu",
    },
    "col_end_point": {
        "en": "End Point",
        "zh": "结束点位",
        "vi": "Điểm kết thúc",
    },
    "add_spec_row": {
        "en": "Add Row",
        "zh": "添加行",
        "vi": "Thêm dòng",
    },
    "delete_spec_row": {
        "en": "Delete Row",
        "zh": "删除行",
        "vi": "Xóa dòng",
    },
    "import_csv": {
        "en": "Import CSV",
        "zh": "导入 CSV",
        "vi": "Nhập CSV",
    },
    "export_csv": {
        "en": "Export CSV",
        "zh": "导出 CSV",
        "vi": "Xuất CSV",
    },
    "auto_fill_sheet_specs": {
        "en": "Auto-Fill from Sheet Limits",
        "zh": "从工作表自动读取规格",
        "vi": "Tự điền Spec từ Sheet",
    },
    "max_lines": {
        "en": "Max lines per panel",
        "zh": "每图最大曲线数",
        "vi": "Số đường tối đa / khung",
    },
    "show_fail_toggle": {
        "en": "Show Fail / Out-of-Spec units",
        "zh": "高亮显示超规 (Fail) 机台",
        "vi": "Hiển thị máy lỗi (Fail / OOS)",
    },
    "build_chart": {
        "en": "Build Chart",
        "zh": "生成图表",
        "vi": "Tạo biểu đồ",
    },
    "save_png": {
        "en": "Save PNG…",
        "zh": "保存 PNG…",
        "vi": "Lưu PNG…",
    },
    "save_pdf": {
        "en": "Save PDF…",
        "zh": "导出 PDF…",
        "vi": "Xuất PDF…",
    },
    "export_excel": {
        "en": "Export Excel…",
        "zh": "导出 Excel…",
        "vi": "Xuất Excel…",
    },
    "save_pptx": {
        "en": "Save PPTX…",
        "zh": "导出 PPTX…",
        "vi": "Lưu PPTX…",
    },
    "stretch_x": {
        "en": "X:",
        "zh": "横拉:",
        "vi": "Giãn X:",
    },
    "stretch_y": {
        "en": "Y:",
        "zh": "纵拉:",
        "vi": "Giãn Y:",
    },
    "stretch_reset": {
        "en": "1:1",
        "zh": "1:1",
        "vi": "1:1",
    },
    "stretch_tooltip": {
        "en": "Stretch chart horizontally (X) or vertically (Y) to spread dense labels",
        "zh": "自由拉伸图表横轴 (X) 或纵轴 (Y)，避免数值拥挤",
        "vi": "Kéo giãn biểu đồ theo chiều ngang (X) hoặc dọc (Y) để nhìn rõ trục X/Y",
    },
    "bm_config_key": {
        "en": "Config key (data / mapping)",
        "zh": "Config 匹配列 (数据/映射表)",
        "vi": "Cột Config (dữ liệu / mapping)",
    },
    "bm_bridge_btn": {
        "en": "Bridge Build Matrix",
        "zh": "桥接 Build Matrix",
        "vi": "Ghép Build Matrix (bắc cầu)",
    },
    "dlg_open_bm": {
        "en": "Open Build Matrix Workbook",
        "zh": "打开 Build Matrix 工作簿",
        "vi": "Mở file Build Matrix",
    },
    "status_bm_loaded": {
        "en": "Build Matrix loaded & transposed ({rows} configs × {cols} fields).",
        "zh": "Build Matrix 已加载并转置（{rows} 个 Config × {cols} 个字段）。",
        "vi": "Đã tải & chuyển vị Build Matrix ({rows} config × {cols} trường).",
    },
    "status_bm_bridged": {
        "en": "Bridged Build Matrix: matched {matched:,} / {total:,} units ({rate:.1f}%), added {cols} breakdown fields.",
        "zh": "已桥接 Build Matrix：匹配 {matched:,} / {total:,} 台（{rate:.1f}%），新增 {cols} 个细分字段。",
        "vi": "Đã ghép Build Matrix: khớp {matched:,} / {total:,} máy ({rate:.1f}%), thêm {cols} trường phân tách.",
    },
    "ts_window_title": {
        "en": "Top Sub vs FATP Fleet Comparison",
        "zh": "Top Sub 与 FATP Fleet 数据对比",
        "vi": "So sánh Top Sub vs FATP Fleet",
    },
    "ts_open_topsub": {
        "en": "1. Open Top Sub Data…",
        "zh": "1. 打开 Top Sub 数据…",
        "vi": "1. Mở dữ liệu Top Sub…",
    },
    "ts_open_fatp": {
        "en": "2. Open FATP Fleet Data…",
        "zh": "2. 打开 FATP Fleet 数据…",
        "vi": "2. Mở dữ liệu FATP Fleet…",
    },
    "ts_open_mapping": {
        "en": "3. Open Mapping List…",
        "zh": "3. 打开 Mapping List…",
        "vi": "3. Mở Mapping List…",
    },
    "ts_not_loaded": {
        "en": "Not loaded",
        "zh": "未加载",
        "vi": "Chưa tải",
    },
    "ts_sec_bridge": {
        "en": "Unit SN ↔ Top Case SN Mapping",
        "zh": "机台 SN ↔ Top Case SN 桥接映射",
        "vi": "Ghép nối Unit SN ↔ Top Case SN",
    },
    "ts_topsub_sn_col": {
        "en": "Top Sub SN col (Top Case SN)",
        "zh": "Top Sub 序列号列 (Top Case SN)",
        "vi": "Cột SN Top Sub (Top Case SN)",
    },
    "ts_map_tc_col": {
        "en": "Mapping Top Case SN col",
        "zh": "映射表 Top Case SN 列",
        "vi": "Cột Top Case SN (Mapping)",
    },
    "ts_map_unit_col": {
        "en": "Mapping Unit SN col",
        "zh": "映射表机台 SN 列",
        "vi": "Cột Unit SN (Mapping)",
    },
    "ts_fatp_sn_col": {
        "en": "FATP Fleet SN col",
        "zh": "FATP Fleet 序列号列",
        "vi": "Cột SN FATP Fleet",
    },
    "ts_bridge_btn": {
        "en": "Map Top Sub ↔ FATP Units",
        "zh": "执行 Top Sub ↔ FATP 桥接匹配",
        "vi": "Ghép nối Top Sub ↔ FATP",
    },
    "ts_sec_points": {
        "en": "Paired Measurement Points",
        "zh": "配对量测点位 (Top Sub ↔ FATP)",
        "vi": "Điểm đo tương ứng (Top Sub ↔ FATP)",
    },
    "ts_chart_boxplot": {
        "en": "Paired Box Plot + Mean Curve (Top Sub vs FATP)",
        "zh": "配对箱线图 + 均值连线 (Top Sub vs FATP)",
        "vi": "Box Plot phân bố + nối đường Mean (Top Sub vs FATP)",
    },
    "ts_chart_fail_lines": {
        "en": "Fail Unit Trajectory (Top Sub → FATP)",
        "zh": "不良机台变化曲线 (Top Sub → FATP)",
        "vi": "Đường dữ liệu máy Fail (Top Sub → FATP)",
    },
    "ts_status_bridged": {
        "en": "Bridged {paired:,} paired units (Top Sub: {ts_n:,}, FATP: {fatp_n:,}) · {pts} paired measurement points.",
        "zh": "成功桥接 {paired:,} 台配对机台（Top Sub: {ts_n:,}，FATP: {fatp_n:,}）· {pts} 个配对量测点。",
        "vi": "Đã ghép {paired:,} máy khớp nhau (Top Sub: {ts_n:,}, FATP: {fatp_n:,}) · {pts} điểm đo tương ứng.",
    },
    "ts_no_fail_units": {
        "en": "No Fail units found for current specification limits.",
        "zh": "当前规格下未检测到不良 (Fail) 机台。",
        "vi": "Không có máy Fail nào theo giới hạn Spec hiện tại.",
    },
    "start_over": {
        "en": "Start Over",
        "zh": "重置全部",
        "vi": "Làm lại từ đầu",
    },

    # Preview & Toolbar
    "chart_page_empty": {
        "en": "Chart 0 / 0",
        "zh": "图表 0 / 0",
        "vi": "Biểu đồ 0 / 0",
    },
    "chart_page_fmt": {
        "en": "Chart {idx} / {total} — {name}",
        "zh": "图表 {idx} / {total} — {name}",
        "vi": "Biểu đồ {idx} / {total} — {name}",
    },
    "fit_to_frame": {
        "en": "Fit Frame",
        "zh": "适应窗口",
        "vi": "Vừa khung hình",
    },
    "actual_size": {
        "en": "100%",
        "zh": "100%",
        "vi": "100%",
    },
    "zoom_in": {
        "en": "Zoom In",
        "zh": "放大",
        "vi": "Phóng to",
    },
    "zoom_out": {
        "en": "Zoom Out",
        "zh": "缩小",
        "vi": "Thu nhỏ",
    },
    "zoom_reset": {
        "en": "Reset View",
        "zh": "重置视图",
        "vi": "Đặt lại góc nhìn",
    },
    "empty_preview_title": {
        "en": "No Chart Generated Yet",
        "zh": "尚未生成图表",
        "vi": "Chưa có biểu đồ nào được tạo",
    },
    "empty_preview_hint": {
        "en": "1. Open a measurement Excel file (PE Format or Insight Raw)\n2. Optionally load & auto-map a Unit Mapping file\n3. Choose measurement columns, configure Single/Multi Spec, and click Build Chart",
        "zh": "1. 打开量测 Excel 文件（PE 格式或 Insight Raw）\n2. 可选加载并自动匹配映射表 (Unit Mapping)\n3. 选择量测列与规格上下限，点击「生成图表」",
        "vi": "1. Mở file Excel dữ liệu đo (PE Format hoặc Insight Raw)\n2. Tùy chọn tải & ghép nối file Unit Mapping\n3. Chọn cột điểm đo, cấu hình Single/Multi Spec và nhấn «Tạo biểu đồ»",
    },

    # Tables
    "vendor_commonality_title": {
        "en": "Vendor Pass / Fail Commonality",
        "zh": "供应商良率统计 (Pass / Fail)",
        "vi": "Thống kê Pass / Fail theo Vendor",
    },
    "fail_sn_title": {
        "en": "Fail SN List",
        "zh": "超规序列号列表 (Fail SN)",
        "vi": "Danh sách Fail SN",
    },
    "fail_sn_hint": {
        "en": "Select row(s) to overlay specific Fail SNs on the Pass baseline",
        "zh": "选择行可仅在 Pass 基准上叠加指定 Fail SN",
        "vi": "Chọn dòng để chỉ phủ SN lỗi đó lên nền các máy Pass",
    },
    "clear_fail_sel": {
        "en": "Show All",
        "zh": "显示全部",
        "vi": "Hiện tất cả",
    },
    "header_vendor_value": {
        "en": "Vendor: {field}",
        "zh": "供应商: {field}",
        "vi": "Vendor: {field}",
    },
    "header_breakdown_value": {
        "en": "Breakdown: {field}",
        "zh": "分组: {field}",
        "vi": "Phân nhóm: {field}",
    },
    "col_fail_n": {"en": "Fail N", "zh": "不良数", "vi": "Số Fail"},
    "col_fail_pct": {"en": "Fail % of Total", "zh": "不良占比 %", "vi": "% Fail / Tổng"},
    "col_pass_n": {"en": "Pass N", "zh": "良品数", "vi": "Số Pass"},
    "col_pass_pct": {"en": "Pass % of Total", "zh": "良品占比 %", "vi": "% Pass / Tổng"},
    "col_total_n": {"en": "Total N", "zh": "总数", "vi": "Tổng số"},
    "col_fail_sn": {"en": "Fail SN", "zh": "不良 SN", "vi": "SN lỗi"},
    "col_fail_pos": {"en": "Fail Position", "zh": "不良点位", "vi": "Vị trí lỗi"},
    "col_fail_val": {"en": "Fail Value", "zh": "不良数值", "vi": "Giá trị lỗi"},

    # Chart type display labels (internal IDs remain English for compatibility)
    "chart_Multi-Line Trend Chart": {
        "en": "Multi-Line Trend Chart",
        "zh": "多曲线趋势图 (Multi-Line)",
        "vi": "Biểu đồ đường xu hướng (Multi-Line)",
    },
    "chart_Vendor Comparison Chart": {
        "en": "Vendor Comparison Chart",
        "zh": "供应商均值对比图",
        "vi": "Biểu đồ so sánh Vendor",
    },
    "chart_Average Trend Chart": {
        "en": "Average Trend Chart",
        "zh": "均值趋势图",
        "vi": "Biểu đồ xu hướng trung bình",
    },
    "chart_Box Plot by Vendor": {
        "en": "Box Plot by Vendor",
        "zh": "箱线图 (Box Plot)",
        "vi": "Biểu đồ hộp (Box Plot)",
    },
    "chart_Histogram": {
        "en": "Histogram",
        "zh": "直方图 (Histogram)",
        "vi": "Biểu đồ tần suất (Histogram)",
    },
    "chart_Scatter Plot": {
        "en": "Scatter Plot",
        "zh": "散点图 (Scatter)",
        "vi": "Biểu đồ phân tán (Scatter)",
    },
    "chart_Control/SPC Chart": {
        "en": "Control/SPC Chart",
        "zh": "管制图 (Control/SPC)",
        "vi": "Biểu đồ kiểm soát (Control/SPC)",
    },
    "chart_Top Sub vs FATP Box Plot": {
        "en": "Paired Box Plot + Mean Curve (Top Sub vs FATP)",
        "zh": "配对箱线图 + 均值连线 (Top Sub vs FATP)",
        "vi": "Box Plot phân bố + nối đường Mean (Top Sub vs FATP)",
    },
    "chart_Top Sub vs FATP Fail Lines": {
        "en": "Fail Unit Trajectory (Top Sub → FATP)",
        "zh": "不良机台变化曲线 (Top Sub → FATP)",
        "vi": "Đường dữ liệu máy Fail (Top Sub → FATP)",
    },

    # Chart axis & title labels
    "axis_meas_point": {
        "en": "Measurement Point",
        "zh": "量测点位",
        "vi": "Điểm đo",
    },
    "axis_meas_value": {
        "en": "Measurement Value",
        "zh": "量测值",
        "vi": "Giá trị đo",
    },
    "axis_frequency": {
        "en": "Frequency",
        "zh": "频数",
        "vi": "Tần suất",
    },
    "axis_unit_row": {
        "en": "Unit / Row",
        "zh": "机台 / 行号",
        "vi": "Máy / Dòng",
    },
    "all_units": {
        "en": "All units",
        "zh": "全部机台",
        "vi": "Tất cả máy",
    },
    "no_measurements": {
        "en": "No measurements",
        "zh": "无量测数据",
        "vi": "Không có dữ liệu đo",
    },
    "legend_pass": {
        "en": "Pass units",
        "zh": "良品 (Pass)",
        "vi": "Đạt (Pass)",
    },
    "legend_fail": {
        "en": "Fail / OOS",
        "zh": "超规 (Fail)",
        "vi": "Lỗi (Fail / OOS)",
    },

    # Dialogs & Messages
    "dlg_open_meas": {
        "en": "Open Measurement Workbook",
        "zh": "打开量测工作簿",
        "vi": "Mở file dữ liệu đo",
    },
    "dlg_open_map": {
        "en": "Open Unit Mapping Workbook",
        "zh": "打开映射工作簿",
        "vi": "Mở file Unit Mapping",
    },
    "dlg_select_template": {
        "en": "Select Measurement Data Template",
        "zh": "选择量测数据模板",
        "vi": "Chọn định dạng dữ liệu đo",
    },
    "dlg_template_prompt": {
        "en": "Data template:",
        "zh": "数据格式模板：",
        "vi": "Định dạng dữ liệu:",
    },
    "dlg_select_sheets_title": {
        "en": "Select Measurement Worksheets",
        "zh": "选择量测工作表",
        "vi": "Chọn trang tính (Worksheet)",
    },
    "dlg_select_sheets_hint": {
        "en": "Select one or more sheets. Each selected sheet opens in its own window.",
        "zh": "可选择一个或多个工作表，每个工作表将在独立窗口中打开。",
        "vi": "Chọn một hoặc nhiều sheet. Mỗi sheet sẽ mở trong cửa sổ riêng.",
    },
    "dlg_insight_header_title": {
        "en": "Insight Raw — Select Header Row",
        "zh": "Insight Raw — 选择表头行",
        "vi": "Insight Raw — Chọn dòng tiêu đề (Header)",
    },
    "dlg_insight_header_prompt": {
        "en": "Excel row number containing column headers (preview below):",
        "zh": "请输入包含列标题的 Excel 行号（下方为前几行预览）：",
        "vi": "Nhập số dòng Excel chứa tên cột (xem trước bên dưới):",
    },
    "dlg_multi_sheets_q": {
        "en": "Open {count} sheets in separate windows?",
        "zh": "是否在独立窗口中打开 {count} 个工作表？",
        "vi": "Mở {count} sheet trong các cửa sổ riêng biệt?",
    },
    "dlg_export_opts_title": {
        "en": "Select Report Contents",
        "zh": "选择报告内容",
        "vi": "Chọn nội dung báo cáo xuất",
    },
    "opt_charts": {"en": "Charts", "zh": "图表", "vi": "Biểu đồ"},
    "opt_summary": {
        "en": "Vendor commonality summary",
        "zh": "供应商良率汇总表",
        "vi": "Bảng tổng hợp Pass/Fail theo Vendor",
    },
    "opt_stats": {
        "en": "Engineering statistics",
        "zh": "工程统计数据 (Cp/Cpk/Yield)",
        "vi": "Thống kê kỹ thuật (Cp/Cpk/Yield)",
    },
    "opt_failures": {
        "en": "Fail SN list",
        "zh": "超规 SN 列表",
        "vi": "Danh sách Fail SN",
    },
    "opt_data": {
        "en": "Mapped / filtered data (Excel only)",
        "zh": "已映射与筛选数据（仅 Excel）",
        "vi": "Dữ liệu đã ghép & lọc (chỉ Excel)",
    },
    "dlg_open_report_title": {
        "en": "Open Exported Report?",
        "zh": "打开导出的报告？",
        "vi": "Mở báo cáo vừa xuất?",
    },
    "dlg_open_report_msg": {
        "en": "Open the exported file now?\n{path}",
        "zh": "是否立即打开导出的报告？\n{path}",
        "vi": "Bạn có muốn mở file vừa xuất ngay bây giờ?\n{path}",
    },
    "error_title": {
        "en": "Analyzer Error",
        "zh": "分析器错误",
        "vi": "Lỗi phân tích",
    },

    # Status messages
    "status_ready": {
        "en": "Ready. Open a measurement Excel file to begin.",
        "zh": "就绪。请打开量测 Excel 文件以开始。",
        "vi": "Sẵn sàng. Hãy mở file Excel dữ liệu đo để bắt đầu.",
    },
    "status_loaded_rows": {
        "en": "Loaded {rows:,} units from '{sheet}'{extra}.",
        "zh": "已从「{sheet}」加载 {rows:,} 条记录{extra}。",
        "vi": "Đã tải {rows:,} máy từ sheet «{sheet}»{extra}.",
    },
    "status_skipped_limits": {
        "en": " (extracted & skipped {n} embedded limit rows)",
        "zh": "（已识别并跳过 {n} 行内置规格行）",
        "vi": " (đã nhận diện & bỏ qua {n} dòng tiêu đề USL/LSL)",
    },
    "status_mapping_loaded": {
        "en": "Mapping workbook loaded ({rows:,} rows).",
        "zh": "映射工作簿已加载（{rows:,} 行）。",
        "vi": "Đã tải file Mapping ({rows:,} dòng).",
    },
    "status_mapped": {
        "en": "Mapped {matched:,} / {total:,} units ({rate:.1f}%; fuzzy: {fuzzy}).",
        "zh": "已匹配 {matched:,} / {total:,} 台机台（匹配率 {rate:.1f}%；模糊匹配 {fuzzy}）。",
        "vi": "Đã ghép {matched:,} / {total:,} máy ({rate:.1f}%; khớp mờ: {fuzzy}).",
    },
    "status_selection_changed": {
        "en": "Selections updated. Click Build Chart to refresh.",
        "zh": "配置已变更，请点击「生成图表」刷新。",
        "vi": "Cấu hình đã thay đổi. Nhấn «Tạo biểu đồ» để cập nhật.",
    },
    "status_charts_ready": {
        "en": "Charts ready ({pages} page(s)) — {units:,} units · Pass: {passed:,} · Fail: {failed:,} · Yield: {yield_str}",
        "zh": "图表已就绪（{pages} 页）— 共 {units:,} 台 · 良品: {passed:,} · 不良: {failed:,} · 良率: {yield_str}",
        "vi": "Biểu đồ sẵn sàng ({pages} trang) — {units:,} máy · Pass: {passed:,} · Fail: {failed:,} · Yield: {yield_str}",
    },
    "status_fail_overlay": {
        "en": "Showing all {passed:,} Pass units + {sel} selected Fail SN(s).",
        "zh": "当前显示全部 {passed:,} 台良品 + 已选 {sel} 个不良 SN。",
        "vi": "Đang hiển thị toàn bộ {passed:,} máy Pass + {sel} SN Fail đã chọn.",
    },
    "status_saved_png": {
        "en": "Chart PNG saved: {path}",
        "zh": "图表 PNG 已保存：{path}",
        "vi": "Đã lưu ảnh PNG: {path}",
    },
    "status_exported_report": {
        "en": "Report exported: {path}",
        "zh": "报告已导出：{path}",
        "vi": "Đã xuất báo cáo: {path}",
    },
    "status_export_cancelled": {
        "en": "Report export cancelled.",
        "zh": "已取消导出报告。",
        "vi": "Đã hủy xuất báo cáo.",
    },
    "status_imported_specs": {
        "en": "Imported {count} spec range(s); order auto-aligned to X-axis.",
        "zh": "已导入 {count} 条规格区间，将按 X 轴顺序自动对齐。",
        "vi": "Đã nhập {count} vùng Spec; thứ tự sẽ tự khớp theo trục X.",
    },
    "status_exported_specs": {
        "en": "Spec ranges exported: {path}",
        "zh": "规格区间已导出：{path}",
        "vi": "Đã xuất file CSV Spec: {path}",
    },
    "status_auto_filled_specs": {
        "en": "Auto-filled {count} spec range(s) from embedded sheet USL/LSL limits.",
        "zh": "已从工作表内置 USL/LSL 自动填充 {count} 条规格区间。",
        "vi": "Đã tự điền {count} vùng Spec từ dòng USL/LSL có sẵn trong sheet.",
    },
    "status_no_sheet_specs": {
        "en": "No embedded USL/LSL limit rows found for the selected columns.",
        "zh": "当前所选列未检测到内置 USL/LSL 规格行。",
        "vi": "Không tìm thấy dòng giới hạn USL/LSL tích hợp cho các cột đã chọn.",
    },
    "status_reset": {
        "en": "Session reset complete.",
        "zh": "已重置全部数据。",
        "vi": "Đã đặt lại phiên làm việc.",
    },
    "err_load_meas_first": {
        "en": "Load measurement data first.",
        "zh": "请先加载量测数据。",
        "vi": "Vui lòng tải file dữ liệu đo trước.",
    },
    "err_load_both_first": {
        "en": "Load both measurement and mapping workbooks first.",
        "zh": "请先加载量测数据与映射工作簿。",
        "vi": "Vui lòng tải cả file dữ liệu đo và file Mapping trước.",
    },
    "err_select_cols": {
        "en": "Select at least one numeric measurement column.",
        "zh": "请至少选择一个数值量测列。",
        "vi": "Vui lòng chọn ít nhất một cột điểm đo dạng số.",
    },
    "err_select_chart": {
        "en": "Select at least one chart type.",
        "zh": "请至少选择一种图表类型。",
        "vi": "Vui lòng chọn ít nhất một loại biểu đồ.",
    },
    "err_build_first": {
        "en": "Build charts first before exporting.",
        "zh": "请先生成图表后再导出。",
        "vi": "Vui lòng tạo biểu đồ trước khi xuất.",
    },
    "err_no_rows": {
        "en": "Current filters leave no rows to plot.",
        "zh": "当前筛选条件无匹配数据。",
        "vi": "Bộ lọc hiện tại không còn dòng dữ liệu nào.",
    },
    "err_map_topsub_first": {
        "en": "Map Top Sub and FATP units first.",
        "zh": "请先完成 Top Sub 与 FATP 序列号映射。",
        "vi": "Vui lòng ánh xạ cặp đơn vị Top Sub và FATP trước.",
    },
    "err_invalid_sample_limit": {
        "en": "Max lines must be a whole number (at least 25).",
        "zh": "最大显示线条数必须为整数（不少于 25）。",
        "vi": "Số đường tối đa phải là số nguyên (tối thiểu 25).",
    },
    # ── v2.3.0 Additions ──
    "btn_theme_dark": {
        "en": "🌙 Dark Mode",
        "zh": "🌙 深色模式",
        "vi": "🌙 Giao diện tối",
    },
    "btn_theme_light": {
        "en": "☀ Light Mode",
        "zh": "☀ 浅色模式",
        "vi": "☀ Giao diện sáng",
    },
    "btn_flatness_heatmap": {
        "en": "Flatness Heatmap",
        "zh": "平面度热力图",
        "vi": "Heatmap Flatness",
    },
    "btn_guide": {
        "en": "? Guide",
        "zh": "? 新手引导",
        "vi": "? Hướng dẫn",
    },
    "dlg_preview_rows_lbl": {
        "en": "Preview rows:",
        "zh": "预览行数：",
        "vi": "Số hàng xem trước:",
    },
    "col_failed_points": {
        "en": "Failed Points",
        "zh": "不良点位",
        "vi": "Các điểm Fail",
    },
    "jmp_toggle": {
        "en": "Chart Style & Caption",
        "zh": "图表样式与统计框",
        "vi": "Tùy chỉnh biểu đồ",
    },
    "jmp_ymin": {
        "en": "Y Min:",
        "zh": "Y 下限:",
        "vi": "Y Min:",
    },
    "jmp_ymax": {
        "en": "Y Max:",
        "zh": "Y 上限:",
        "vi": "Y Max:",
    },
    "jmp_ystep": {
        "en": "Y Step:",
        "zh": "步长:",
        "vi": "Bước Y:",
    },
    "jmp_minor": {
        "en": "Minor:",
        "zh": "次刻度:",
        "vi": "Vạch phụ:",
    },
    "jmp_pass_color": {
        "en": "Pass Color",
        "zh": "良品颜色",
        "vi": "Màu Pass",
    },
    "jmp_fail_color": {
        "en": "Fail Color",
        "zh": "不良颜色",
        "vi": "Màu Fail",
    },
    "jmp_hl_color": {
        "en": "Highlight",
        "zh": "高亮颜色",
        "vi": "Màu Highlight",
    },
    "jmp_apply": {
        "en": "Apply",
        "zh": "应用",
        "vi": "Áp dụng",
    },
    "jmp_reset": {
        "en": "Reset",
        "zh": "重置",
        "vi": "Đặt lại",
    },
    "jmp_caption": {
        "en": "Caption Box:",
        "zh": "统计框:",
        "vi": "Caption Box:",
    },
    "jmp_clear_hl": {
        "en": "Clear Highlight",
        "zh": "清除高亮",
        "vi": "Bỏ chọn Unit",
    },
    "jmp_hl_unit": {
        "en": "Highlighted: {sn}",
        "zh": "当前高亮: {sn}",
        "vi": "Đang chọn Unit: {sn}",
    },
    "jmp_toggle_hide": {
        "en": "▾ Chart Controls",
        "zh": "▾ 图表控制面板",
        "vi": "▾ Thanh tinh chỉnh biểu đồ",
    },
    "jmp_toggle_show": {
        "en": "▸ Chart Controls — Click to expand",
        "zh": "▸ 图表控制面板 — 点击展开",
        "vi": "▸ Thanh tinh chỉnh biểu đồ — Bấm để mở rộng",
    },
    "btn_chart_options": {
        "en": "⚙ Chart Options",
        "zh": "⚙ 图表选项",
        "vi": "⚙ Tùy chỉnh biểu đồ",
    },
    "chart_options_title": {
        "en": "Chart Options",
        "zh": "图表选项",
        "vi": "Tùy chỉnh biểu đồ",
    },
    "opt_mean_decimals": {
        "en": "Mean Decimals:",
        "zh": "均值小数位:",
        "vi": "Số thập phân Mean:",
    },
    "btn_close": {
        "en": "Close",
        "zh": "关闭",
        "vi": "Đóng",
    },
    "jmp_per_factor": {
        "en": "Per Factor",
        "zh": "各点均值",
        "vi": "Theo từng điểm",
    },
    "jmp_hl_units_label": {
        "en": "Highlight Unit SN:",
        "zh": "高亮 Unit SN:",
        "vi": "Nổi bật Unit SN:",
    },
    "jmp_hl_search_ph": {
        "en": "Search or enter SN(s), comma-separated...",
        "zh": "搜索或输入 SN (可用逗号分隔)...",
        "vi": "Tìm hoặc nhập Unit SN (cách nhau dấu phẩy)...",
    },
    "jmp_hl_apply": {
        "en": "Highlight",
        "zh": "高亮",
        "vi": "Nổi bật",
    },
    "jmp_hl_all": {
        "en": "All",
        "zh": "全选",
        "vi": "Tất cả",
    },
    "jmp_hl_none": {
        "en": "None",
        "zh": "清空",
        "vi": "Bỏ chọn",
    },
    "fail_search_ph": {
        "en": "Search / enter Fail SN(s)...",
        "zh": "搜索 / 输入 Fail SN...",
        "vi": "Tìm / nhập Fail SN...",
    },
    "btn_show_all_fail": {
        "en": "Show All",
        "zh": "全部显示",
        "vi": "Hiện tất cả",
    },
    "btn_clear_fail_none": {
        "en": "None",
        "zh": "清空",
        "vi": "Bỏ chọn",
    },
    "status_auto_filled_single": {
        "en": "Auto-filled Single Spec from sheet limits (USL={usl}, Target={target}, LSL={lsl}).",
        "zh": "已从工作表限制自动填充单规格 (USL={usl}, Target={target}, LSL={lsl})。",
        "vi": "Đã tự điền Single Spec từ sheet (USL={usl}, Target={target}, LSL={lsl}).",
    },
    "status_mapping_low": {
        "en": "Warning: Low mapping rate ({matched:,}/{total:,}, {rate:.1f}%). Check SN columns or enable Fuzzy Match.",
        "zh": "警告：匹配率较低 ({matched:,}/{total:,}, {rate:.1f}%)，请检查 SN 列或启用模糊匹配。",
        "vi": "Cảnh báo: Tỉ lệ ghép thấp ({matched:,}/{total:,}, {rate:.1f}%). Hãy kiểm tra cột SN hoặc bật Fuzzy Match.",
    },
    "status_mapping_zero": {
        "en": "0 units mapped! Check your Unit/Mapping SN columns or enable Fuzzy Match.",
        "zh": "未能匹配任何机台！请检查 SN 列或开启模糊匹配。",
        "vi": "Không ghép được unit nào! Hãy kiểm tra lại cột SN hoặc bật Fuzzy Match.",
    },
    "ts_status_bridged_fuzzy": {
        "en": "Paired {paired:,} units (Top Sub: {ts_n:,}, FATP: {fatp_n:,}, Fuzzy: {fuzzy:,}) across {pts} points.",
        "zh": "已配对 {paired:,} 台 (Top Sub: {ts_n:,}, FATP: {fatp_n:,}, 模糊匹配: {fuzzy:,})，共 {pts} 个点位。",
        "vi": "Đã ghép {paired:,} máy (Top Sub: {ts_n:,}, FATP: {fatp_n:,}, Fuzzy: {fuzzy:,}) trên {pts} điểm đo.",
    },
    "help_sec_data": {
        "en": "Import measurement workbook, optional Mapping List (for Vendor info), and optional Build Matrix. Choose SN columns and click Auto-Map.",
        "zh": "导入量测数据、可选 Mapping 表与 Build Matrix。选择 SN 列并点击自动匹配。",
        "vi": "Nhập file dữ liệu đo, file Mapping (để lấy thông tin Vendor) và Build Matrix (tùy chọn). Chọn cột SN rồi nhấn Tự động ghép.",
    },
    "help_sec_vendor": {
        "en": "Choose Vendor (columns) and/or Breakdown (rows). You can pick only one, both, or the same field without empty panels.",
        "zh": "选择供应商（列）和/或细分字段（行）。可单选行、单选列或同字段，不会产生空白图。",
        "vi": "Chọn trường Vendor (cột) và/hoặc Breakdown (hàng). Có thể chỉ chọn 1 chiều, hoặc chọn cùng 1 trường mà không bị biểu đồ trống.",
    },
    "help_sec_charts": {
        "en": "Select chart types and measurement points (X-axis). Click any unit line in the preview to highlight it.",
        "zh": "选择图表类型和量测点位（X 轴）。点击预览图中的任意曲线即可高亮该机台。",
        "vi": "Chọn loại biểu đồ và các điểm đo (trục X). Nhấn trực tiếp vào đường của 1 unit trên biểu đồ để highlight và kiểm tra phân bố.",
    },
    "help_sec_spec": {
        "en": "Set Single Spec or Multi-Spec limits. Auto-Fill reads embedded USL/Target/LSL rows for both modes.",
        "zh": "设置单规格或多规格上下限。自动填充支持单规格与多规格模式。",
        "vi": "Thiết lập giới hạn Spec đơn hoặc đa vùng. Nút Tự điền hỗ trợ cả Single Spec và Multi-Spec.",
    },
    "help_sec_export": {
        "en": "Generate charts and export PNG, PDF, Excel, or PowerPoint reports matching your current chart edits.",
        "zh": "生成图表并导出与当前预览完全一致的 PNG、PDF、Excel 或 PPTX 报告。",
        "vi": "Tạo biểu đồ và xuất báo cáo PNG, PDF, Excel, PPTX đúng theo những gì đã chỉnh sửa trên giao diện.",
    },
    "help_heatmap": {
        "en": "Import raw Top Case / Bottom Case flatness data (2D grid, XYZ, or multi-unit) and drag Z sliders to inspect surface warpage.",
        "zh": "导入 Top Case / Bottom Case 平面度原始数据（二维矩阵、XYZ 或多机台），拖动 Z 轴滑块调节色阶范围。",
        "vi": "Nhập raw data độ phẳng Top Case / Bottom Case (dạng bảng 2D, XYZ hoặc nhiều unit), nhấn Tạo biểu đồ và kéo thanh Z để chỉnh dải màu.",
    },
    "hm_window_title": {
        "en": "Flatness Heatmap (Top Case / Bottom Case)",
        "zh": "平面度热力图 (Top Case / Bottom Case)",
        "vi": "Bản đồ nhiệt Flatness (Top Case / Bottom Case)",
    },
    "hm_step1": {
        "en": "1. Raw Data & Case Type",
        "zh": "1. 原始数据与壳体类型",
        "vi": "1. Dữ liệu thô & Loại vỏ",
    },
    "hm_load_raw": {
        "en": "Open Flatness Raw Data…",
        "zh": "打开平面度原始数据…",
        "vi": "Mở file Raw Data Flatness…",
    },
    "hm_no_file": {
        "en": "No file loaded yet",
        "zh": "尚未加载文件",
        "vi": "Chưa tải file nào",
    },
    "hm_case_type": {
        "en": "Case Type:",
        "zh": "壳体类型:",
        "vi": "Loại Case:",
    },
    "hm_slice": {
        "en": "Unit / View:",
        "zh": "机台 / 视图:",
        "vi": "Unit / Chế độ:",
    },
    "hm_z_controls": {
        "en": "2. Z-Height Range & Style",
        "zh": "2. Z 轴高度范围与样式",
        "vi": "2. Chỉnh chiều cao Z & Hiển thị",
    },
    "hm_auto_z": {
        "en": "Auto-Fit Z Range",
        "zh": "自动适应 Z 范围",
        "vi": "Tự động khớp dải Z",
    },
    "hm_contours": {
        "en": "Show Contour Lines",
        "zh": "显示等高线",
        "vi": "Hiện đường đồng mức",
    },
    "hm_values": {
        "en": "Show Cell Values",
        "zh": "显示网格数值",
        "vi": "Hiện giá trị từng ô",
    },
    "hm_3d": {
        "en": "3D Surface View",
        "zh": "3D 曲面视图",
        "vi": "Xem dạng 3D Surface",
    },
    "hm_export_template": {
        "en": "Export Sample Template…",
        "zh": "导出示例模板…",
        "vi": "Xuất file Template mẫu…",
    },
    "hm_empty_title": {
        "en": "Flatness Heatmap Ready",
        "zh": "平面度热力图已就绪",
        "vi": "Sẵn sàng vẽ Heatmap Flatness",
    },
    "hm_empty_hint": {
        "en": "Load your Top Case / Bottom Case raw data (or export a template to see the format), then click Build Chart.",
        "zh": "加载 Top Case / Bottom Case 原始数据（或先导出模板查看格式），然后点击「生成图表」。",
        "vi": "Tải file raw data Top Case / Bottom Case (hoặc xuất template mẫu), sau đó nhấn «Tạo biểu đồ».",
    },
    "hm_status_ready": {
        "en": "Load flatness raw data and click Build Chart.",
        "zh": "请加载平面度数据并点击「生成图表」。",
        "vi": "Hãy tải file raw data flatness và nhấn Tạo biểu đồ.",
    },
    "hm_status_loaded": {
        "en": "Loaded {name} (detected format: {mode}). Click Build Chart.",
        "zh": "已加载 {name}（格式：{mode}），请点击「生成图表」。",
        "vi": "Đã tải {name} (định dạng: {mode}). Nhấn Tạo biểu đồ để xem.",
    },
    "hm_status_built": {
        "en": "Flatness heatmap generated. Drag Z Min / Z Max sliders to adjust color scale.",
        "zh": "热力图已生成，拖动 Z Min / Z Max 滑块可实时调节高度范围。",
        "vi": "Đã vẽ xong Heatmap Flatness. Kéo thanh trượt Z Min / Z Max để chỉnh dải màu.",
    },
    "hm_status_tpl_saved": {
        "en": "Sample flatness template saved: {path}",
        "zh": "平面度示例模板已保存：{path}",
        "vi": "Đã lưu file template flatness mẫu: {path}",
    },
    "hm_err_no_data": {
        "en": "Load flatness raw data first.",
        "zh": "请先加载平面度原始数据。",
        "vi": "Vui lòng tải file raw data flatness trước.",
    },
    "hm_err_no_chart": {
        "en": "Build the heatmap first before exporting.",
        "zh": "请先生成热力图后再导出。",
        "vi": "Vui lòng vẽ heatmap trước khi xuất.",
    },
    "status_saved_report": {
        "en": "Report saved: {path}",
        "zh": "报告已保存：{path}",
        "vi": "Đã lưu báo cáo: {path}",
    },
    "bm_sheet_lbl": {
        "en": "Build Matrix — Sheet",
        "zh": "Build Matrix — 工作表",
        "vi": "Build Matrix — Sheet",
    },
    "bm_mode_lbl": {
        "en": "Build Matrix — Mode",
        "zh": "Build Matrix — 解析模式",
        "vi": "Build Matrix — Chế độ",
    },
    "bm_table1": {
        "en": "Table 1 — Summary / Notes",
        "zh": "表 1 — 摘要 / 备注",
        "vi": "Bảng 1 — Tóm tắt / Ghi chú",
    },
    "bm_table2": {
        "en": "Table 2 — Detailed BOM (Component → Vendor)",
        "zh": "表 2 — BOM 明细 (物料 → 供应商)",
        "vi": "Bảng 2 — BOM chi tiết (Linh kiện → Vendor)",
    },
    "bm_structure_fmt": {
        "en": "Sheet '{sheet}' | Table 1: {t1} attr rows × {cfg} configs | Table 2: {t2} components × {cfg} configs",
        "zh": "工作表「{sheet}」| 表 1: {t1} 属性行 × {cfg} Config | 表 2: {t2} 物料 × {cfg} Config",
        "vi": "Sheet «{sheet}» | Bảng 1: {t1} dòng × {cfg} config | Bảng 2: {t2} linh kiện × {cfg} config",
    },
    "bm_export_mapped": {
        "en": "Export Mapped Excel (.xlsx)",
        "zh": "导出已映射 Excel (.xlsx)",
        "vi": "Xuất Excel đã ghép (.xlsx)",
    },
    "meas_filter_cols_ph": {
        "en": "Filter measurement columns…",
        "zh": "搜索量测列…",
        "vi": "Lọc cột dữ liệu đo…",
    },
    "map_filter_cols_ph": {
        "en": "Filter mapping columns…",
        "zh": "搜索映射表列…",
        "vi": "Lọc cột file Mapping…",
    },
    "bm_filter_config_ph": {
        "en": "Filter config columns…",
        "zh": "搜索 Config 列…",
        "vi": "Lọc cột Config…",
    },
    "sheet_label": {
        "en": "Sheet:",
        "zh": "工作表：",
        "vi": "Chọn Sheet:",
    },
    "err_load_bm_first": {
        "en": "Load measurement/mapping data and Build Matrix first.",
        "zh": "请先加载量测/映射数据与 Build Matrix。",
        "vi": "Vui lòng tải dữ liệu đo/Mapping và Build Matrix trước.",
    },
    "status_exported_mapped": {
        "en": "Exported mapped Excel ({rows:,} rows) → {name}",
        "zh": "已导出映射 Excel ({rows:,} 行) → {name}",
        "vi": "Đã xuất Excel đã ghép ({rows:,} dòng) → {name}",
    },
    "status_loading_file": {
        "en": "Loading workbook '{name}'…",
        "zh": "正在加载工作簿「{name}」…",
        "vi": "Đang tải file «{name}»…",
    },
    "status_computing": {
        "en": "Computing specifications & filters…",
        "zh": "正在计算规格与筛选条件…",
        "vi": "Đang tính toán giới hạn Spec & bộ lọc…",
    },
    "status_calculating": {
        "en": "Calculating statistics & commonality…",
        "zh": "正在计算统计数据与良率…",
        "vi": "Đang tính thống kê & tỉ lệ Pass/Fail…",
    },
    "status_rendering": {
        "en": "Rendering high-DPI charts…",
        "zh": "正在渲染高分辨率图表…",
        "vi": "Đang vẽ biểu đồ độ phân giải cao…",
    },
    "opt_yaxis_group": {
        "en": "Y-Axis",
        "zh": "Y 轴设置",
        "vi": "Trục Y",
    },
    "opt_colors_group": {
        "en": "Colors",
        "zh": "颜色设置",
        "vi": "Màu sắc",
    },
    "opt_auto_ph": {
        "en": "Auto",
        "zh": "自动",
        "vi": "Tự động",
    },
    "opt_invalid_axis": {
        "en": "Invalid axis setting: enter finite numbers (Y Min < Y Max, Y Step > 0).",
        "zh": "Y 轴参数无效：请输入有效数字（Y 下限 < Y 上限，步长 > 0）。",
        "vi": "Thông số trục Y không hợp lệ: nhập số hợp lệ (Y Min < Y Max, Bước Y > 0).",
    },
    "tour_back": {
        "en": "← Back",
        "zh": "← 上一步",
        "vi": "← Quay lại",
    },
    "tour_next": {
        "en": "Next →",
        "zh": "下一步 →",
        "vi": "Tiếp theo →",
    },
    "tour_done": {
        "en": "Done",
        "zh": "完成",
        "vi": "Hoàn tất",
    },
    "tour_step_fmt": {
        "en": "Step {idx} of {total}: {title}",
        "zh": "第 {idx} / {total} 步：{title}",
        "vi": "Bước {idx} / {total}: {title}",
    },
}


def tr(key: str, lang: str = DEFAULT_LANGUAGE, **kwargs) -> str:
    """Translate a key into the requested language with English fallback."""
    entry = TRANSLATIONS.get(key)
    if entry is None:
        return key
    template = entry.get(lang) or entry.get("en") or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template
