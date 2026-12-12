"""JMP-style Y/X Axis Settings dialog with Scale, Tick/Bin Increment, Axis Label Row, Reference Lines/Ranges, and Live Preview."""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


@dataclass
class ReferenceLineSpec:
    """Single reference line or shaded spec range on an axis."""
    value: float
    max_value: float | None = None
    is_range: bool = False
    label: str = ""
    line_color: str = "#c84b59"
    opacity: int = 100
    line_style: str = "dashed"  # "solid" | "dashed" | "dotted" | "dashdot"
    line_width: int = 1
    label_color: str = "#c84b59"
    label_position: str = "Outside"  # "Outside" | "Inside"
    label_axis_side: str = "Same"  # "Same" | "Opposite"

    def display_text(self) -> str:
        if self.is_range and self.max_value is not None:
            base = f"[{self.value:g} .. {self.max_value:g}]"
        else:
            base = f"{self.value:g}"
        return f"{base}  {self.label}".strip()


@dataclass
class AxisSettings:
    """Full JMP Axis Settings configuration."""
    scale_type: str = "Linear"  # "Linear" | "Log"
    fmt: str = "Fixed Dec"
    width: int = 12
    dec: int = 3
    thousands_sep: bool = False
    minimum: float | None = None
    maximum: float | None = None
    reverse_order: bool = False
    increment: float | None = None
    minor_ticks: int = 4
    tick_offset: float = 0.0
    auto_font_size: bool = True
    auto_tick_marks: bool = True
    major_ticks: bool = True
    major_grid: bool = False
    major_grid_color: str = "#d0d4dc"
    major_labels: bool = True
    minor_ticks_show: bool = True
    minor_grid: bool = False
    minor_grid_color: str = "#e8eaef"
    minor_labels: bool = False
    ticks_inside: bool = False
    label_orientation: str = "Automatic"  # "Automatic" | "Horizontal" | "Vertical" | "Slanted"
    ref_lines: list[ReferenceLineSpec] = field(default_factory=list)
    value_order: list[str] = field(default_factory=list)
    value_labels: dict[str, str] = field(default_factory=dict)
    show_tick_labels: bool = True
    wrap_lines: int = 4


class _AxisPreviewWidget(QWidget):
    """Live vertical axis preview bar matching JMP's right-side Preview pane."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumSize(105, 340)
        self._settings = AxisSettings()
        self._default_min = -0.35
        self._default_max = 0.10

    def set_preview_data(self, settings: AxisSettings, default_min: float, default_max: float) -> None:
        self._settings = settings
        self._default_min = default_min
        self._default_max = default_max
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#ececee"))

        top, bot = 22, h - 22
        bar_x, bar_w = 56, 22
        bar_h = max(40, bot - top)
        p.fillRect(bar_x, top, bar_w, bar_h, QColor("#ffffff"))
        p.setPen(QPen(QColor("#a0a4ac"), 1))
        p.drawRect(bar_x, top, bar_w, bar_h)

        vmin = self._settings.minimum if self._settings.minimum is not None else self._default_min
        vmax = self._settings.maximum if self._settings.maximum is not None else self._default_max
        if vmax <= vmin:
            vmax = vmin + 1.0

        def _val_to_y(v: float) -> int:
            frac = (v - vmin) / (vmax - vmin)
            if self._settings.reverse_order:
                frac = 1.0 - frac
            frac = max(0.0, min(1.0, frac))
            return int(round(bot - frac * bar_h))

        # Reference lines / ranges inside preview bar
        for rl in self._settings.ref_lines:
            c = QColor(rl.line_color)
            if rl.is_range and rl.max_value is not None:
                y1 = _val_to_y(rl.value)
                y2 = _val_to_y(rl.max_value)
                c.setAlpha(max(25, min(180, int(rl.opacity * 1.4))))
                p.fillRect(bar_x + 1, min(y1, y2), bar_w - 2, max(2, abs(y2 - y1)), c)
            else:
                y = _val_to_y(rl.value)
                p.setPen(QPen(c, 1.5))
                p.drawLine(bar_x + 1, y, bar_x + bar_w - 1, y)

        # Major ticks & labels
        inc = self._settings.increment
        if inc is None or inc <= 0:
            inc = (vmax - vmin) / 5.0
        n_ticks = min(14, max(2, int((vmax - vmin) / inc) + 1))
        p.setPen(QPen(QColor("#33363c"), 1))
        font = p.font()
        font.setPointSize(9)
        p.setFont(font)

        cur = vmin
        for _ in range(n_ticks):
            if cur > vmax + 1e-9:
                break
            y = _val_to_y(cur)
            if self._settings.major_ticks:
                p.drawLine(bar_x - 4, y, bar_x, y)
            if self._settings.major_labels:
                p.drawText(4, y - 7, bar_x - 7, 14, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{cur:.3g}")
            cur += inc


def _make_color_btn(hex_color: str) -> QPushButton:
    btn = QPushButton("")
    btn.setFixedSize(38, 22)
    btn.setStyleSheet(f"background-color: {hex_color}; border: 1px solid #8a8e96; border-radius: 2px;")
    return btn


class JMPAxisSettingsDialog(QDialog):
    """Exact JMP-style Y/X Axis Settings dialog with Scale, Tick/Bin Increment, Axis Label Row, Reference Lines/Ranges, and Preview."""

    def __init__(
        self,
        settings: AxisSettings | None = None,
        *,
        axis_title: str = "Y Axis Settings",
        default_min: float = -0.35,
        default_max: float = 0.10,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(axis_title)
        self.resize(760, 470)
        self._settings = settings or AxisSettings()
        self._default_min = float(default_min)
        self._default_max = float(default_max)
        self._ref_lines: list[ReferenceLineSpec] = [
            ReferenceLineSpec(**vars(r)) for r in (self._settings.ref_lines or [])
        ]
        self._line_color = "#c84b59"
        self._label_color = "#c84b59"
        self._maj_grid_color = self._settings.major_grid_color
        self._min_grid_color = self._settings.minor_grid_color

        self._build_ui()
        self._load_from_settings()
        self._refresh_preview()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        cols = QHBoxLayout()
        cols.setSpacing(10)
        root.addLayout(cols, 1)

        # ── Left Column: Scale + Tick/Bin Increment ──────────────────────
        left_col = QVBoxLayout()
        left_col.setSpacing(10)

        g_scale = QGroupBox("Scale")
        s_grid = QGridLayout(g_scale)
        s_grid.setSpacing(6)
        s_grid.addWidget(QLabel("Type:"), 0, 0)
        self.cb_type = QComboBox()
        self.cb_type.addItems(["Linear", "Log"])
        s_grid.addWidget(self.cb_type, 0, 1, 1, 2)

        s_grid.addWidget(QLabel("Format:"), 1, 0)
        self.cb_format = QComboBox()
        self.cb_format.addItems(["Fixed Dec", "Best", "Percent", "Scientific"])
        s_grid.addWidget(self.cb_format, 1, 1, 1, 2)

        w_row = QHBoxLayout()
        w_row.addWidget(QLabel("Width"))
        self.sp_width = QSpinBox()
        self.sp_width.setRange(2, 24)
        w_row.addWidget(self.sp_width)
        w_row.addWidget(QLabel("Dec"))
        self.sp_dec = QSpinBox()
        self.sp_dec.setRange(0, 8)
        w_row.addWidget(self.sp_dec)
        s_grid.addLayout(w_row, 2, 1, 1, 2)

        self.chk_thousands = QCheckBox("Use thousands separator (,)")
        s_grid.addWidget(self.chk_thousands, 3, 1, 1, 2)

        s_grid.addWidget(QLabel("Minimum:"), 4, 0)
        self.ed_min = QLineEdit()
        self.ed_min.setPlaceholderText(f"{self._default_min:g}")
        self.ed_min.textChanged.connect(self._refresh_preview)
        s_grid.addWidget(self.ed_min, 4, 1, 1, 2)

        s_grid.addWidget(QLabel("Maximum:"), 5, 0)
        self.ed_max = QLineEdit()
        self.ed_max.setPlaceholderText(f"{self._default_max:g}")
        self.ed_max.textChanged.connect(self._refresh_preview)
        s_grid.addWidget(self.ed_max, 5, 1, 1, 2)

        self.chk_reverse = QCheckBox("Reverse Order")
        self.chk_reverse.stateChanged.connect(lambda *_: self._refresh_preview())
        s_grid.addWidget(self.chk_reverse, 6, 1, 1, 2)
        left_col.addWidget(g_scale)

        g_tick = QGroupBox("Tick/Bin Increment")
        t_grid = QGridLayout(g_tick)
        t_grid.setSpacing(6)
        t_grid.addWidget(QLabel("Increment:"), 0, 0)
        self.ed_inc = QLineEdit()
        self.ed_inc.setPlaceholderText("Auto")
        self.ed_inc.textChanged.connect(self._refresh_preview)
        t_grid.addWidget(self.ed_inc, 0, 1)

        t_grid.addWidget(QLabel("# Minor Ticks:"), 1, 0)
        self.sp_minor = QSpinBox()
        self.sp_minor.setRange(0, 20)
        t_grid.addWidget(self.sp_minor, 1, 1)

        t_grid.addWidget(QLabel("Tick Offset:"), 2, 0)
        self.ed_offset = QLineEdit("0")
        t_grid.addWidget(self.ed_offset, 2, 1)
        left_col.addWidget(g_tick)
        left_col.addStretch(1)
        cols.addLayout(left_col, 2)

        # ── Middle Column: Axis Label Row + Reference Lines ──────────────
        mid_col = QVBoxLayout()
        mid_col.setSpacing(10)

        g_lbl = QGroupBox("Axis Label Row")
        l_lay = QVBoxLayout(g_lbl)
        l_lay.setSpacing(5)
        self.chk_auto_font = QCheckBox("Automatic Font Size")
        self.chk_auto_ticks = QCheckBox("Automatic Tick Marks")
        l_lay.addWidget(self.chk_auto_font)
        l_lay.addWidget(self.chk_auto_ticks)

        m_grid = QGridLayout()
        m_grid.addWidget(QLabel("Tick Marks"), 0, 1)
        m_grid.addWidget(QLabel("Grid Lines"), 0, 2, 1, 2)
        m_grid.addWidget(QLabel("Labels"), 0, 4)

        m_grid.addWidget(QLabel("Major"), 1, 0)
        self.chk_maj_ticks = QCheckBox()
        self.chk_maj_grid = QCheckBox()
        self.btn_maj_grid_col = _make_color_btn(self._maj_grid_color)
        self.btn_maj_grid_col.clicked.connect(lambda: self._pick_swatch("maj_grid"))
        self.chk_maj_lbl = QCheckBox()
        m_grid.addWidget(self.chk_maj_ticks, 1, 1, Qt.AlignmentFlag.AlignCenter)
        m_grid.addWidget(self.chk_maj_grid, 1, 2, Qt.AlignmentFlag.AlignCenter)
        m_grid.addWidget(self.btn_maj_grid_col, 1, 3)
        m_grid.addWidget(self.chk_maj_lbl, 1, 4, Qt.AlignmentFlag.AlignCenter)

        m_grid.addWidget(QLabel("Minor"), 2, 0)
        self.chk_min_ticks = QCheckBox()
        self.chk_min_grid = QCheckBox()
        self.btn_min_grid_col = _make_color_btn(self._min_grid_color)
        self.btn_min_grid_col.clicked.connect(lambda: self._pick_swatch("min_grid"))
        self.chk_min_lbl = QCheckBox()
        m_grid.addWidget(self.chk_min_ticks, 2, 1, Qt.AlignmentFlag.AlignCenter)
        m_grid.addWidget(self.chk_min_grid, 2, 2, Qt.AlignmentFlag.AlignCenter)
        m_grid.addWidget(self.btn_min_grid_col, 2, 3)
        m_grid.addWidget(self.chk_min_lbl, 2, 4, Qt.AlignmentFlag.AlignCenter)
        l_lay.addLayout(m_grid)

        self.chk_ticks_inside = QCheckBox("Tick Marks Inside Graph Frame")
        l_lay.addWidget(self.chk_ticks_inside)
        ori_row = QHBoxLayout()
        ori_row.addWidget(QLabel("Label Orientation:"))
        self.cb_orient = QComboBox()
        self.cb_orient.addItems(["Automatic", "Horizontal", "Vertical", "Slanted"])
        ori_row.addWidget(self.cb_orient, 1)
        l_lay.addLayout(ori_row)
        mid_col.addWidget(g_lbl)

        g_ref = QGroupBox("Reference Lines")
        r_lay = QHBoxLayout(g_ref)
        r_form = QGridLayout()
        r_form.setSpacing(5)
        self.chk_allow_ranges = QCheckBox("Allow Ranges")
        self.chk_allow_ranges.stateChanged.connect(self._toggle_range_mode)
        r_form.addWidget(self.chk_allow_ranges, 0, 0, 1, 3)

        self.lbl_val = QLabel("Value:")
        self.ed_ref_val = QLineEdit()
        self.ed_ref_val.setPlaceholderText("e.g. 0.38")
        r_form.addWidget(self.lbl_val, 1, 0)
        r_form.addWidget(self.ed_ref_val, 1, 1, 1, 2)

        self.lbl_max_val = QLabel("Max Value:")
        self.ed_ref_max = QLineEdit()
        self.ed_ref_max.setPlaceholderText("e.g. 0.38")
        self.lbl_max_val.setVisible(False)
        self.ed_ref_max.setVisible(False)
        r_form.addWidget(self.lbl_max_val, 2, 0)
        r_form.addWidget(self.ed_ref_max, 2, 1, 1, 2)

        r_form.addWidget(QLabel("Label:"), 3, 0)
        self.ed_ref_lbl = QLineEdit()
        self.ed_ref_lbl.setPlaceholderText("USL / LSL / Target")
        r_form.addWidget(self.ed_ref_lbl, 3, 1, 1, 2)

        r_form.addWidget(QLabel("Line Color:"), 4, 0)
        self.btn_ref_line_col = _make_color_btn(self._line_color)
        self.btn_ref_line_col.clicked.connect(lambda: self._pick_swatch("ref_line"))
        self.sp_ref_opacity = QSpinBox()
        self.sp_ref_opacity.setRange(10, 100)
        self.sp_ref_opacity.setSuffix("%")
        self.sp_ref_opacity.setValue(100)
        r_form.addWidget(self.btn_ref_line_col, 4, 1)
        r_form.addWidget(self.sp_ref_opacity, 4, 2)

        r_form.addWidget(QLabel("Line Style:"), 5, 0)
        self.cb_ref_style = QComboBox()
        self.cb_ref_style.addItems(["dashed", "solid", "dotted", "dashdot"])
        self.sp_ref_width = QSpinBox()
        self.sp_ref_width.setRange(1, 6)
        self.sp_ref_width.setValue(1)
        r_form.addWidget(self.cb_ref_style, 5, 1)
        r_form.addWidget(self.sp_ref_width, 5, 2)

        r_form.addWidget(QLabel("Label Color:"), 6, 0)
        self.btn_ref_lbl_col = _make_color_btn(self._label_color)
        self.btn_ref_lbl_col.clicked.connect(lambda: self._pick_swatch("ref_lbl"))
        r_form.addWidget(self.btn_ref_lbl_col, 6, 1)

        r_form.addWidget(QLabel("Label Position:"), 7, 0)
        self.cb_ref_pos = QComboBox()
        self.cb_ref_pos.addItems(["Outside", "Inside"])
        r_form.addWidget(self.cb_ref_pos, 7, 1, 1, 2)

        r_form.addWidget(QLabel("Label Axis Side:"), 8, 0)
        self.cb_ref_side = QComboBox()
        self.cb_ref_side.addItems(["Same", "Opposite"])
        r_form.addWidget(self.cb_ref_side, 8, 1, 1, 2)
        r_lay.addLayout(r_form, 2)

        # Reference Lines right side: Update / Add / Remove + List
        r_btns = QVBoxLayout()
        r_btns.setSpacing(5)
        self.btn_ref_update = QPushButton("Update")
        self.btn_ref_add = QPushButton("Add")
        self.btn_ref_remove = QPushButton("Remove")
        self.btn_ref_update.clicked.connect(self._update_ref_line)
        self.btn_ref_add.clicked.connect(self._add_ref_line)
        self.btn_ref_remove.clicked.connect(self._remove_ref_line)
        r_btns.addWidget(self.btn_ref_update)
        r_btns.addWidget(self.btn_ref_add)
        r_btns.addWidget(self.btn_ref_remove)
        r_btns.addStretch(1)
        r_lay.addLayout(r_btns)

        self.ref_list = QListWidget()
        self.ref_list.setMinimumWidth(115)
        self.ref_list.currentRowChanged.connect(self._on_ref_selected)
        r_lay.addWidget(self.ref_list, 1)
        mid_col.addWidget(g_ref)
        cols.addLayout(mid_col, 4)

        # ── Right Column: Preview ────────────────────────────────────────
        g_prev = QGroupBox("Preview")
        p_lay = QVBoxLayout(g_prev)
        self.preview = _AxisPreviewWidget()
        p_lay.addWidget(self.preview, 1)
        cols.addWidget(g_prev, 1)

        # ── Footer Buttons ───────────────────────────────────────────────
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_cancel = QPushButton("Cancel")
        btn_ok = QPushButton("OK")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self.accept)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_ok)
        root.addLayout(foot)

    def _toggle_range_mode(self) -> None:
        is_range = self.chk_allow_ranges.isChecked()
        self.lbl_val.setText("Min Value:" if is_range else "Value:")
        self.lbl_max_val.setVisible(is_range)
        self.ed_ref_max.setVisible(is_range)

    def _pick_swatch(self, kind: str) -> None:
        cur_map = {
            "maj_grid": self._maj_grid_color,
            "min_grid": self._min_grid_color,
            "ref_line": self._line_color,
            "ref_lbl": self._label_color,
        }
        chosen = QColorDialog.getColor(QColor(cur_map[kind]), self)
        if not chosen.isValid():
            return
        hx = chosen.name()
        btn_map = {
            "maj_grid": self.btn_maj_grid_col,
            "min_grid": self.btn_min_grid_col,
            "ref_line": self.btn_ref_line_col,
            "ref_lbl": self.btn_ref_lbl_col,
        }
        if kind == "maj_grid":
            self._maj_grid_color = hx
        elif kind == "min_grid":
            self._min_grid_color = hx
        elif kind == "ref_line":
            self._line_color = hx
        else:
            self._label_color = hx
        btn_map[kind].setStyleSheet(f"background-color: {hx}; border: 1px solid #8a8e96; border-radius: 2px;")

    def _load_from_settings(self) -> None:
        s = self._settings
        self.cb_type.setCurrentText(s.scale_type)
        self.cb_format.setCurrentText(s.fmt)
        self.sp_width.setValue(s.width)
        self.sp_dec.setValue(s.dec)
        self.chk_thousands.setChecked(s.thousands_sep)
        self.ed_min.setText("" if s.minimum is None else f"{s.minimum:g}")
        self.ed_max.setText("" if s.maximum is None else f"{s.maximum:g}")
        self.chk_reverse.setChecked(s.reverse_order)
        self.ed_inc.setText("" if s.increment is None else f"{s.increment:g}")
        self.sp_minor.setValue(s.minor_ticks)
        self.ed_offset.setText(f"{s.tick_offset:g}")
        self.chk_auto_font.setChecked(s.auto_font_size)
        self.chk_auto_ticks.setChecked(s.auto_tick_marks)
        self.chk_maj_ticks.setChecked(s.major_ticks)
        self.chk_maj_grid.setChecked(s.major_grid)
        self.chk_maj_lbl.setChecked(s.major_labels)
        self.chk_min_ticks.setChecked(s.minor_ticks_show)
        self.chk_min_grid.setChecked(s.minor_grid)
        self.chk_min_lbl.setChecked(s.minor_labels)
        self.chk_ticks_inside.setChecked(s.ticks_inside)
        self.cb_orient.setCurrentText(s.label_orientation)
        self._reload_ref_list()

    def _reload_ref_list(self) -> None:
        self.ref_list.clear()
        for rl in self._ref_lines:
            self.ref_list.addItem(QListWidgetItem(rl.display_text()))

    def _parse_opt_float(self, text: str) -> float | None:
        t = text.strip()
        if not t:
            return None
        try:
            return float(t)
        except ValueError:
            return None

    def _read_ref_from_form(self) -> ReferenceLineSpec | None:
        v = self._parse_opt_float(self.ed_ref_val.text())
        if v is None:
            return None
        is_rng = self.chk_allow_ranges.isChecked()
        mv = self._parse_opt_float(self.ed_ref_max.text()) if is_rng else None
        if is_rng and mv is None:
            mv = v
        return ReferenceLineSpec(
            value=v,
            max_value=mv,
            is_range=is_rng,
            label=self.ed_ref_lbl.text().strip(),
            line_color=self._line_color,
            opacity=int(self.sp_ref_opacity.value()),
            line_style=self.cb_ref_style.currentText(),
            line_width=int(self.sp_ref_width.value()),
            label_color=self._label_color,
            label_position=self.cb_ref_pos.currentText(),
            label_axis_side=self.cb_ref_side.currentText(),
        )

    def _add_ref_line(self) -> None:
        spec = self._read_ref_from_form()
        if spec is None:
            return
        self._ref_lines.append(spec)
        self._reload_ref_list()
        self._refresh_preview()

    def _update_ref_line(self) -> None:
        row = self.ref_list.currentRow()
        if row < 0 or row >= len(self._ref_lines):
            self._add_ref_line()
            return
        spec = self._read_ref_from_form()
        if spec is None:
            return
        self._ref_lines[row] = spec
        self._reload_ref_list()
        self.ref_list.setCurrentRow(row)
        self._refresh_preview()

    def _remove_ref_line(self) -> None:
        row = self.ref_list.currentRow()
        if 0 <= row < len(self._ref_lines):
            self._ref_lines.pop(row)
            self._reload_ref_list()
            self._refresh_preview()

    def _on_ref_selected(self, row: int) -> None:
        if row < 0 or row >= len(self._ref_lines):
            return
        rl = self._ref_lines[row]
        self.chk_allow_ranges.setChecked(rl.is_range)
        self.ed_ref_val.setText(f"{rl.value:g}")
        self.ed_ref_max.setText("" if rl.max_value is None else f"{rl.max_value:g}")
        self.ed_ref_lbl.setText(rl.label)
        self._line_color = rl.line_color
        self._label_color = rl.label_color
        self.btn_ref_line_col.setStyleSheet(f"background-color: {rl.line_color}; border: 1px solid #8a8e96; border-radius: 2px;")
        self.btn_ref_lbl_col.setStyleSheet(f"background-color: {rl.label_color}; border: 1px solid #8a8e96; border-radius: 2px;")
        self.sp_ref_opacity.setValue(rl.opacity)
        self.cb_ref_style.setCurrentText(rl.line_style)
        self.sp_ref_width.setValue(rl.line_width)
        self.cb_ref_pos.setCurrentText(rl.label_position)
        self.cb_ref_side.setCurrentText(rl.label_axis_side)

    def _refresh_preview(self) -> None:
        self.preview.set_preview_data(self.get_settings(), self._default_min, self._default_max)

    def get_settings(self) -> AxisSettings:
        return AxisSettings(
            scale_type=self.cb_type.currentText(),
            fmt=self.cb_format.currentText(),
            width=int(self.sp_width.value()),
            dec=int(self.sp_dec.value()),
            thousands_sep=self.chk_thousands.isChecked(),
            minimum=self._parse_opt_float(self.ed_min.text()),
            maximum=self._parse_opt_float(self.ed_max.text()),
            reverse_order=self.chk_reverse.isChecked(),
            increment=self._parse_opt_float(self.ed_inc.text()),
            minor_ticks=int(self.sp_minor.value()),
            tick_offset=self._parse_opt_float(self.ed_offset.text()) or 0.0,
            auto_font_size=self.chk_auto_font.isChecked(),
            auto_tick_marks=self.chk_auto_ticks.isChecked(),
            major_ticks=self.chk_maj_ticks.isChecked(),
            major_grid=self.chk_maj_grid.isChecked(),
            major_grid_color=self._maj_grid_color,
            major_labels=self.chk_maj_lbl.isChecked(),
            minor_ticks_show=self.chk_min_ticks.isChecked(),
            minor_grid=self.chk_min_grid.isChecked(),
            minor_grid_color=self._min_grid_color,
            minor_labels=self.chk_min_lbl.isChecked(),
            ticks_inside=self.chk_ticks_inside.isChecked(),
            label_orientation=self.cb_orient.currentText(),
            ref_lines=[ReferenceLineSpec(**vars(r)) for r in self._ref_lines],
            value_order=list(self._settings.value_order),
            value_labels=dict(self._settings.value_labels),
            show_tick_labels=self._settings.show_tick_labels,
            wrap_lines=self._settings.wrap_lines,
        )


class JMPValueOrderDialog(QDialog):
    """JMP-style Value Order dialog for customizing categorical X-axis ordering."""

    def __init__(
        self,
        values: list[str] | tuple[str, ...] = (),
        current_order: list[str] | None = None,
        *,
        title: str = "Value Order",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(400, 420)
        self._original_values: list[str] = [str(v) for v in values]
        initial_custom = bool(current_order)
        if current_order:
            seen: set[str] = set()
            ordered: list[str] = []
            for v in current_order:
                sv = str(v)
                if sv not in seen:
                    seen.add(sv)
                    ordered.append(sv)
            for v in self._original_values:
                if v not in seen:
                    seen.add(v)
                    ordered.append(v)
        else:
            ordered = list(self._original_values)

        self._build_ui(ordered, initial_custom)

    def _build_ui(self, ordered: list[str], initial_custom: bool) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self.chk_custom = QCheckBox("Custom Order")
        self.chk_custom.setChecked(initial_custom)
        self.chk_custom.stateChanged.connect(lambda *_: self._sync_enabled())
        root.addWidget(self.chk_custom)

        body = QHBoxLayout()
        body.setSpacing(8)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for v in ordered:
            self.list_widget.addItem(QListWidgetItem(v))
        body.addWidget(self.list_widget, 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(5)
        self.btn_up = QPushButton("Up")
        self.btn_down = QPushButton("Down")
        self.btn_reverse = QPushButton("Reverse")
        self.btn_top = QPushButton("Top")
        self.btn_bottom = QPushButton("Bottom")
        self.btn_reset = QPushButton("Reset")

        self.btn_up.clicked.connect(self._move_up)
        self.btn_down.clicked.connect(self._move_down)
        self.btn_reverse.clicked.connect(self._reverse_order)
        self.btn_top.clicked.connect(self._move_top)
        self.btn_bottom.clicked.connect(self._move_bottom)
        self.btn_reset.clicked.connect(self._reset_order)

        for b in (self.btn_up, self.btn_down, self.btn_reverse, self.btn_top, self.btn_bottom, self.btn_reset):
            btn_col.addWidget(b)
        btn_col.addStretch(1)
        body.addLayout(btn_col)
        root.addLayout(body, 1)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self.ed_enter_value = QLineEdit()
        self.ed_enter_value.setPlaceholderText("Enter value")
        self.ed_enter_value.returnPressed.connect(self._add_value)
        self.btn_add_value = QPushButton("+")
        self.btn_add_value.setFixedWidth(34)
        self.btn_add_value.clicked.connect(self._add_value)
        add_row.addWidget(self.ed_enter_value, 1)
        add_row.addWidget(self.btn_add_value)
        root.addLayout(add_row)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_ok = QPushButton("OK")
        self.btn_ok.setDefault(True)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok.clicked.connect(self.accept)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_ok)
        root.addLayout(foot)

        self._sync_enabled()

    def _sync_enabled(self) -> None:
        enabled = self.chk_custom.isChecked()
        for w in (
            self.list_widget,
            self.btn_up,
            self.btn_down,
            self.btn_reverse,
            self.btn_top,
            self.btn_bottom,
            self.btn_reset,
            self.ed_enter_value,
            self.btn_add_value,
        ):
            w.setEnabled(enabled)

    def _selected_rows(self) -> list[int]:
        return sorted({idx.row() for idx in self.list_widget.selectedIndexes()})

    def _all_items(self) -> list[str]:
        return [self.list_widget.item(i).text() for i in range(self.list_widget.count())]

    def _set_items(self, items: list[str], selected_texts: set[str] | None = None) -> None:
        self.list_widget.clear()
        for text in items:
            it = QListWidgetItem(text)
            self.list_widget.addItem(it)
            if selected_texts and text in selected_texts:
                it.setSelected(True)

    def _move_up(self) -> None:
        rows = self._selected_rows()
        if not rows or rows[0] == 0:
            return
        items = self._all_items()
        sel_texts = {items[r] for r in rows}
        for r in rows:
            items[r - 1], items[r] = items[r], items[r - 1]
        self._set_items(items, sel_texts)

    def _move_down(self) -> None:
        rows = self._selected_rows()
        items = self._all_items()
        if not rows or rows[-1] >= len(items) - 1:
            return
        sel_texts = {items[r] for r in rows}
        for r in reversed(rows):
            items[r + 1], items[r] = items[r], items[r + 1]
        self._set_items(items, sel_texts)

    def _move_top(self) -> None:
        rows = self._selected_rows()
        if not rows:
            return
        items = self._all_items()
        sel = [items[r] for r in rows]
        sel_set = set(sel)
        rest = [v for i, v in enumerate(items) if i not in set(rows)]
        self._set_items(sel + rest, sel_set)

    def _move_bottom(self) -> None:
        rows = self._selected_rows()
        if not rows:
            return
        items = self._all_items()
        sel = [items[r] for r in rows]
        sel_set = set(sel)
        rest = [v for i, v in enumerate(items) if i not in set(rows)]
        self._set_items(rest + sel, sel_set)

    def _reverse_order(self) -> None:
        items = self._all_items()
        sel_texts = {items[r] for r in self._selected_rows()}
        items.reverse()
        self._set_items(items, sel_texts)

    def _reset_order(self) -> None:
        self._set_items(list(self._original_values))

    def _add_value(self) -> None:
        val = self.ed_enter_value.text().strip()
        if not val:
            return
        if not self.chk_custom.isChecked():
            self.chk_custom.setChecked(True)
        existing = self._all_items()
        if val not in existing:
            self.list_widget.addItem(QListWidgetItem(val))
        self.ed_enter_value.clear()

    def get_order(self) -> list[str]:
        if not self.chk_custom.isChecked():
            return []
        return self._all_items()


class _XAxisPreviewWidget(QWidget):
    """Horizontal bottom X-axis preview bar matching JMP X Axis Settings."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(74)
        self._settings = AxisSettings()
        self._categories: list[str] = []
        self._default_min = 0.0
        self._default_max = 10.0

    def set_preview_data(
        self,
        settings: AxisSettings,
        categories: list[str],
        default_min: float,
        default_max: float,
    ) -> None:
        self._settings = settings
        self._categories = list(categories)
        self._default_min = default_min
        self._default_max = default_max
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#ececee"))

        left, right = 24, max(44, w - 24)
        bar_y, bar_h = 10, 20
        bar_w = max(40, right - left)
        p.fillRect(left, bar_y, bar_w, bar_h, QColor("#ffffff"))
        p.setPen(QPen(QColor("#a0a4ac"), 1))
        p.drawRect(left, bar_y, bar_w, bar_h)

        font = p.font()
        font.setPointSize(9)
        p.setFont(font)

        cats = list(self._settings.value_order) if self._settings.value_order else list(self._categories)
        if cats:
            if self._settings.reverse_order:
                cats = list(reversed(cats))
            n = len(cats)
            for idx, label in enumerate(cats[:16]):
                frac = (idx + 0.5) / min(n, 16)
                x = int(round(left + frac * bar_w))
                p.setPen(QPen(QColor("#33363c"), 1))
                p.drawLine(x, bar_y + bar_h, x, bar_y + bar_h + 4)
                if self._settings.show_tick_labels:
                    p.drawText(x - 28, bar_y + bar_h + 6, 56, 20, Qt.AlignmentFlag.AlignCenter, label[:10])
        else:
            vmin = self._settings.minimum if self._settings.minimum is not None else self._default_min
            vmax = self._settings.maximum if self._settings.maximum is not None else self._default_max
            if vmax <= vmin:
                vmax = vmin + 1.0
            inc = self._settings.increment
            if inc is None or inc <= 0:
                inc = (vmax - vmin) / 5.0
            n_ticks = min(12, max(2, int((vmax - vmin) / inc) + 1))
            cur = vmin
            for _ in range(n_ticks):
                if cur > vmax + 1e-9:
                    break
                frac = (cur - vmin) / (vmax - vmin)
                if self._settings.reverse_order:
                    frac = 1.0 - frac
                x = int(round(left + max(0.0, min(1.0, frac)) * bar_w))
                p.setPen(QPen(QColor("#33363c"), 1))
                p.drawLine(x, bar_y + bar_h, x, bar_y + bar_h + 4)
                if self._settings.show_tick_labels:
                    p.drawText(x - 22, bar_y + bar_h + 6, 44, 18, Qt.AlignmentFlag.AlignCenter, f"{cur:.3g}")
                cur += inc

        # Draw reference lines if numeric scale applies
        vmin = self._settings.minimum if self._settings.minimum is not None else self._default_min
        vmax = self._settings.maximum if self._settings.maximum is not None else self._default_max
        if vmax <= vmin:
            vmax = vmin + 1.0
        for rl in self._settings.ref_lines:
            frac = (rl.value - vmin) / (vmax - vmin)
            if self._settings.reverse_order:
                frac = 1.0 - frac
            frac = max(0.0, min(1.0, frac))
            x = int(round(left + frac * bar_w))
            p.setPen(QPen(QColor(rl.line_color), 1.5))
            p.drawLine(x, bar_y + 1, x, bar_y + bar_h - 1)


class JMPXAxisSettingsDialog(QDialog):
    """JMP-style X Axis Settings dialog with Scale, Increment, Axis Label Row, Value Order, Reference Lines, and bottom Preview."""

    def __init__(
        self,
        settings: AxisSettings | None = None,
        *,
        categories: list[str] | None = None,
        axis_title: str = "X Axis Settings",
        default_min: float = 0.0,
        default_max: float = 10.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(axis_title)
        self.resize(740, 520)
        self._settings = settings or AxisSettings()
        self._categories: list[str] = [str(c) for c in (categories or [])]
        self._value_order: list[str] = list(self._settings.value_order)
        self._default_min = float(default_min)
        self._default_max = float(default_max)
        self._ref_lines: list[ReferenceLineSpec] = [
            ReferenceLineSpec(**vars(r)) for r in (self._settings.ref_lines or [])
        ]

        self._build_ui()
        self._load_from_settings()
        self._refresh_preview()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        top_cols = QHBoxLayout()
        top_cols.setSpacing(10)
        root.addLayout(top_cols, 1)

        # ── Left Column: Scale + Tick/Bin Increment ──────────────────────
        left_col = QVBoxLayout()
        left_col.setSpacing(10)

        g_scale = QGroupBox("Scale")
        s_grid = QGridLayout(g_scale)
        s_grid.setSpacing(6)
        s_grid.addWidget(QLabel("Minimum:"), 0, 0)
        self.ed_min = QLineEdit()
        self.ed_min.setPlaceholderText(f"{self._default_min:g}")
        self.ed_min.textChanged.connect(self._refresh_preview)
        s_grid.addWidget(self.ed_min, 0, 1)

        s_grid.addWidget(QLabel("Maximum:"), 1, 0)
        self.ed_max = QLineEdit()
        self.ed_max.setPlaceholderText(f"{self._default_max:g}")
        self.ed_max.textChanged.connect(self._refresh_preview)
        s_grid.addWidget(self.ed_max, 1, 1)

        self.chk_reverse = QCheckBox("Reverse Order")
        self.chk_reverse.stateChanged.connect(lambda *_: self._refresh_preview())
        s_grid.addWidget(self.chk_reverse, 2, 0, 1, 2)
        left_col.addWidget(g_scale)

        g_tick = QGroupBox("Tick/Bin Increment")
        t_grid = QGridLayout(g_tick)
        t_grid.setSpacing(6)
        t_grid.addWidget(QLabel("Increment:"), 0, 0)
        self.ed_inc = QLineEdit()
        self.ed_inc.setPlaceholderText("Auto")
        self.ed_inc.textChanged.connect(self._refresh_preview)
        t_grid.addWidget(self.ed_inc, 0, 1)
        left_col.addWidget(g_tick)
        left_col.addStretch(1)
        top_cols.addLayout(left_col, 2)

        # ── Middle Column: Axis Label Row ────────────────────────────────
        g_lbl = QGroupBox("Axis Label Row")
        l_lay = QVBoxLayout(g_lbl)
        l_lay.setSpacing(6)

        self.chk_auto_ticks = QCheckBox("Automatic Tick Marks")
        self.chk_show_tick_labels = QCheckBox("Show Tick Labels")
        self.chk_show_tick_labels.stateChanged.connect(lambda *_: self._refresh_preview())
        l_lay.addWidget(self.chk_auto_ticks)
        l_lay.addWidget(self.chk_show_tick_labels)

        ori_row = QHBoxLayout()
        ori_row.addWidget(QLabel("Label Orientation:"))
        self.cb_orient = QComboBox()
        self.cb_orient.addItems(["Automatic", "Horizontal", "Vertical", "Slanted"])
        ori_row.addWidget(self.cb_orient, 1)
        l_lay.addLayout(ori_row)

        wrap_row = QHBoxLayout()
        wrap_row.addWidget(QLabel("Wrap Lines:"))
        self.sp_wrap_lines = QSpinBox()
        self.sp_wrap_lines.setRange(1, 12)
        self.sp_wrap_lines.setValue(4)
        wrap_row.addWidget(self.sp_wrap_lines)
        wrap_row.addStretch(1)
        l_lay.addLayout(wrap_row)

        self.tbl_labels = QTableWidget(0, 2)
        self.tbl_labels.setHorizontalHeaderLabels(["Value", "Label"])
        self.tbl_labels.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_labels.verticalHeader().setVisible(False)
        self.tbl_labels.setMinimumHeight(140)
        l_lay.addWidget(self.tbl_labels, 1)

        val_order_row = QHBoxLayout()
        self.btn_value_order = QPushButton("Value Order…")
        self.btn_value_order.clicked.connect(self._open_value_order)
        val_order_row.addWidget(self.btn_value_order)
        val_order_row.addStretch(1)
        l_lay.addLayout(val_order_row)
        top_cols.addWidget(g_lbl, 3)

        # ── Right Column: Reference Lines ────────────────────────────────
        g_ref = QGroupBox("Reference Lines")
        r_lay = QVBoxLayout(g_ref)
        r_lay.setSpacing(6)

        r_form = QGridLayout()
        r_form.setSpacing(5)
        r_form.addWidget(QLabel("Value:"), 0, 0)
        self.ed_ref_val = QLineEdit()
        self.ed_ref_val.setPlaceholderText("e.g. 2.5")
        r_form.addWidget(self.ed_ref_val, 0, 1)

        r_form.addWidget(QLabel("Label:"), 1, 0)
        self.ed_ref_lbl = QLineEdit()
        self.ed_ref_lbl.setPlaceholderText("Target")
        r_form.addWidget(self.ed_ref_lbl, 1, 1)
        r_lay.addLayout(r_form)

        r_btns = QHBoxLayout()
        self.btn_ref_add = QPushButton("Add")
        self.btn_ref_remove = QPushButton("Remove")
        self.btn_ref_add.clicked.connect(self._add_ref_line)
        self.btn_ref_remove.clicked.connect(self._remove_ref_line)
        r_btns.addWidget(self.btn_ref_add)
        r_btns.addWidget(self.btn_ref_remove)
        r_lay.addLayout(r_btns)

        self.ref_list = QListWidget()
        r_lay.addWidget(self.ref_list, 1)
        top_cols.addWidget(g_ref, 2)

        # ── Bottom Horizontal Preview Bar ────────────────────────────────
        g_prev = QGroupBox("Preview")
        p_lay = QVBoxLayout(g_prev)
        p_lay.setContentsMargins(8, 6, 8, 6)
        self.preview = _XAxisPreviewWidget()
        p_lay.addWidget(self.preview)
        root.addWidget(g_prev)

        # ── Footer Buttons ───────────────────────────────────────────────
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_cancel = QPushButton("Cancel")
        btn_ok = QPushButton("OK")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self.accept)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_ok)
        root.addLayout(foot)

    def _load_from_settings(self) -> None:
        s = self._settings
        self.ed_min.setText("" if s.minimum is None else f"{s.minimum:g}")
        self.ed_max.setText("" if s.maximum is None else f"{s.maximum:g}")
        self.chk_reverse.setChecked(s.reverse_order)
        self.ed_inc.setText("" if s.increment is None else f"{s.increment:g}")
        self.chk_auto_ticks.setChecked(s.auto_tick_marks)
        self.chk_show_tick_labels.setChecked(s.show_tick_labels)
        self.cb_orient.setCurrentText(s.label_orientation)
        self.sp_wrap_lines.setValue(s.wrap_lines)
        self._reload_label_table()
        self._reload_ref_list()

    def _reload_label_table(self) -> None:
        ordered = list(self._value_order) if self._value_order else list(self._categories)
        self.tbl_labels.setRowCount(len(ordered))
        for i, val in enumerate(ordered):
            v_item = QTableWidgetItem(val)
            v_item.setFlags(v_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            lbl = self._settings.value_labels.get(val, val)
            l_item = QTableWidgetItem(lbl)
            self.tbl_labels.setItem(i, 0, v_item)
            self.tbl_labels.setItem(i, 1, l_item)

    def _open_value_order(self) -> None:
        dlg = JMPValueOrderDialog(self._categories, self._value_order, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._value_order = dlg.get_order()
            self._reload_label_table()
            self._refresh_preview()

    def _parse_opt_float(self, text: str) -> float | None:
        t = text.strip()
        if not t:
            return None
        try:
            return float(t)
        except ValueError:
            return None

    def _reload_ref_list(self) -> None:
        self.ref_list.clear()
        for rl in self._ref_lines:
            self.ref_list.addItem(QListWidgetItem(rl.display_text()))

    def _add_ref_line(self) -> None:
        v = self._parse_opt_float(self.ed_ref_val.text())
        if v is None:
            return
        spec = ReferenceLineSpec(value=v, label=self.ed_ref_lbl.text().strip())
        self._ref_lines.append(spec)
        self._reload_ref_list()
        self._refresh_preview()

    def _remove_ref_line(self) -> None:
        row = self.ref_list.currentRow()
        if 0 <= row < len(self._ref_lines):
            self._ref_lines.pop(row)
            self._reload_ref_list()
            self._refresh_preview()

    def _refresh_preview(self) -> None:
        self.preview.set_preview_data(self.get_settings(), self._categories, self._default_min, self._default_max)

    def get_settings(self) -> AxisSettings:
        s = self._settings
        show_lbl = self.chk_show_tick_labels.isChecked()
        val_labels: dict[str, str] = {}
        for r in range(self.tbl_labels.rowCount()):
            v_it = self.tbl_labels.item(r, 0)
            l_it = self.tbl_labels.item(r, 1)
            if v_it is not None and l_it is not None:
                v_txt = v_it.text()
                l_txt = l_it.text().strip()
                if l_txt and l_txt != v_txt:
                    val_labels[v_txt] = l_txt
        return AxisSettings(
            scale_type=s.scale_type,
            fmt=s.fmt,
            width=s.width,
            dec=s.dec,
            thousands_sep=s.thousands_sep,
            minimum=self._parse_opt_float(self.ed_min.text()),
            maximum=self._parse_opt_float(self.ed_max.text()),
            reverse_order=self.chk_reverse.isChecked(),
            increment=self._parse_opt_float(self.ed_inc.text()),
            minor_ticks=s.minor_ticks,
            tick_offset=s.tick_offset,
            auto_font_size=s.auto_font_size,
            auto_tick_marks=self.chk_auto_ticks.isChecked(),
            major_ticks=s.major_ticks,
            major_grid=s.major_grid,
            major_grid_color=s.major_grid_color,
            major_labels=show_lbl,
            minor_ticks_show=s.minor_ticks_show,
            minor_grid=s.minor_grid,
            minor_grid_color=s.minor_grid_color,
            minor_labels=s.minor_labels,
            ticks_inside=s.ticks_inside,
            label_orientation=self.cb_orient.currentText(),
            ref_lines=[ReferenceLineSpec(**vars(r)) for r in self._ref_lines],
            value_order=list(self._value_order),
            value_labels=val_labels,
            show_tick_labels=show_lbl,
            wrap_lines=int(self.sp_wrap_lines.value()),
        )
