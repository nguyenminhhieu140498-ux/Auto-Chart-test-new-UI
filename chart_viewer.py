"""High-DPI smooth chart preview widget with animated zoom, pan, and Fit-to-Frame mode."""
from __future__ import annotations

from io import BytesIO

import numpy as np
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from cosmetic_charts import ChartStyleOptions
from i18n import DEFAULT_LANGUAGE, tr


def figure_to_pixmap(figure, dpi: int = 180) -> QPixmap:
    """Rasterize a Matplotlib Figure into a crisp high-DPI QPixmap."""
    buf = BytesIO()
    figure.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", facecolor=figure.get_facecolor())
    data = buf.getvalue()
    image = QImage.fromData(data, "PNG")
    return QPixmap.fromImage(image)


class _SmoothPixmapItem(QGraphicsPixmapItem):
    """Pixmap item that uses high-quality Lanczos-like downsampling when zoomed out."""

    def __init__(self, pixmap: QPixmap):
        super().__init__(pixmap)
        self._source_image = pixmap.toImage()
        self._cached_scaled: QPixmap | None = None
        self._cached_key: tuple[int, int] = (0, 0)
        self.setTransformationMode(Qt.TransformationMode.SmoothTransformation)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        transform = painter.worldTransform()
        # Estimate on-screen scale factor (including Retina DPR)
        scale = max(abs(transform.m11()), abs(transform.m22()))
        if 0.05 < scale < 0.85:
            dpr = widget.devicePixelRatioF() if widget is not None else 1.0
            tw = max(1, int(round(self._source_image.width() * scale * dpr)))
            th = max(1, int(round(self._source_image.height() * scale * dpr)))
            key = (tw, th)
            if self._cached_key != key or self._cached_scaled is None:
                scaled_img = self._source_image.scaled(
                    tw, th,
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                pix = QPixmap.fromImage(scaled_img)
                pix.setDevicePixelRatio(dpr)
                self._cached_scaled = pix
                self._cached_key = key
            painter.drawPixmap(self.boundingRect().toRect(), self._cached_scaled)
            return
        super().paint(painter, option, widget)


class ChartPreviewView(QGraphicsView):
    """Hardware-friendly QGraphicsView chart viewer with buttery zoom, pan, Fit-to-Frame & unit click hit-test."""

    zoomChanged = Signal(float, bool)  # (zoom_ratio, is_fit_mode)
    unitClicked = Signal(str)  # Emits unit SN when clicked, or "" on background click

    MIN_SCALE = 0.12
    MAX_SCALE = 6.0

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item: QGraphicsPixmapItem | None = None
        self._fit_mode: bool = True
        self._current_scale: float = 1.0
        self._target_scale: float = 1.0
        self._stretch_x: float = 1.0
        self._stretch_y: float = 1.0
        self._zoom_anchor_scene: QPointF | None = None
        self._zoom_anchor_view: QPointF | None = None
        self._figure = None
        self._figure_dpi: int = 180
        self._tight_bbox_px: tuple[float, float, float, float] | None = None
        self._press_pos: QPoint | None = None

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(QBrush(QColor("#f4f5f7")))
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setOptimizationFlag(QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing, True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        # Smooth zoom animator
        self._zoom_anim = QVariantAnimation(self)
        self._zoom_anim.setDuration(130)
        self._zoom_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._zoom_anim.valueChanged.connect(self._apply_animated_scale)

        # Subtle opacity fade-in when switching pages
        self._fade_effect: QGraphicsOpacityEffect | None = None
        self._fade_anim: QVariantAnimation | None = None

        # Empty-state overlay widget
        self._empty_overlay = QWidget(self.viewport())
        self._empty_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        ov_layout = QVBoxLayout(self._empty_overlay)
        ov_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title = QLabel("No Chart Generated Yet")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title.setStyleSheet("font-size: 13pt; font-weight: 700; color: #1f2937;")
        self._empty_hint = QLabel("")
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setWordWrap(True)
        self._empty_hint.setStyleSheet("font-size: 9.5pt; color: #64748b; margin-top: 6px;")
        ov_layout.addWidget(self._empty_title)
        ov_layout.addWidget(self._empty_hint)
        self._empty_overlay.show()

    def set_empty_text(self, title: str, hint: str) -> None:
        self._empty_title.setText(title)
        self._empty_hint.setText(hint)

    @property
    def is_fit_mode(self) -> bool:
        return self._fit_mode

    @property
    def has_chart(self) -> bool:
        return self._pixmap_item is not None and not self._pixmap_item.pixmap().isNull()

    def clear_chart(self) -> None:
        self._zoom_anim.stop()
        self._scene.clear()
        self._pixmap_item = None
        self._figure = None
        self._tight_bbox_px = None
        self._current_scale = 1.0
        self._target_scale = 1.0
        self.resetTransform()
        self._empty_overlay.show()
        self._position_overlay()
        self.zoomChanged.emit(1.0, self._fit_mode)

    def set_figure(self, figure, dpi: int = 180, *, animate: bool = True) -> None:
        """Render Figure to pixmap and store hit-test geometry for interactive unit selection."""
        self._figure = figure
        self._figure_dpi = dpi
        pixmap = figure_to_pixmap(figure, dpi=dpi)
        self._tight_bbox_px = None
        try:
            canvas = figure.canvas
            if canvas is not None:
                canvas.draw()
                renderer = canvas.get_renderer()
                tb = figure.get_tightbbox(renderer)
                if tb is not None:
                    pad_px = 0.1 * dpi
                    self._tight_bbox_px = (
                        tb.x0 * dpi - pad_px,
                        tb.y0 * dpi - pad_px,
                        tb.x1 * dpi + pad_px,
                        tb.y1 * dpi + pad_px,
                    )
        except Exception:
            self._tight_bbox_px = None
        self.set_pixmap(pixmap, animate=animate)

    def set_pixmap(self, pixmap: QPixmap, *, animate: bool = True) -> None:
        self._zoom_anim.stop()
        self._stretch_x = 1.0
        self._stretch_y = 1.0
        self._scene.clear()
        self._pixmap_item = _SmoothPixmapItem(pixmap)
        self._scene.addItem(self._pixmap_item)
        rect = QRectF(pixmap.rect())
        # Give clean padding around the chart canvas
        margin = 20.0
        self._scene.setSceneRect(rect.adjusted(-margin, -margin, margin, margin))
        self._empty_overlay.hide()

        if self._fit_mode:
            self.fit_to_frame(animated=False)
        else:
            self._set_scale_immediate(self._current_scale)
            self.centerOn(self._pixmap_item)

        if animate:
            self._play_fade_in()

    def _play_fade_in(self) -> None:
        if self._pixmap_item is None:
            return
        effect = QGraphicsOpacityEffect()
        effect.setOpacity(0.18)
        self._pixmap_item.setGraphicsEffect(effect)
        self._fade_effect = effect
        anim = QVariantAnimation(self)
        anim.setDuration(150)
        anim.setStartValue(0.18)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda v: effect.setOpacity(float(v)) if self._fade_effect is effect else None)
        anim.finished.connect(self._clear_fade_effect)
        self._fade_anim = anim
        anim.start()

    def _clear_fade_effect(self) -> None:
        if self._pixmap_item is not None and self._fade_effect is not None:
            self._pixmap_item.setGraphicsEffect(None)
        self._fade_effect = None

    def _compute_fit_scale(self) -> float:
        if not self.has_chart:
            return 1.0
        vp = self.viewport().rect()
        if vp.width() <= 20 or vp.height() <= 20:
            return 1.0
        pix = self._pixmap_item.pixmap()
        pw = max(1, pix.width())
        ph = max(1, pix.height())
        pad = 24
        scale_x = (vp.width() - pad) / pw
        scale_y = (vp.height() - pad) / ph
        return max(self.MIN_SCALE, min(self.MAX_SCALE, min(scale_x, scale_y)))

    def fit_to_frame(self, *, animated: bool = True) -> None:
        """Enable Fit-to-Frame mode and cleanly center the full chart inside viewport."""
        self._fit_mode = True
        if not self.has_chart:
            self.zoomChanged.emit(1.0, True)
            return
        target = self._compute_fit_scale()
        self._zoom_anchor_scene = None
        self._zoom_anchor_view = None
        if animated and abs(target - self._current_scale) > 0.005:
            self._animate_to_scale(target)
        else:
            self._set_scale_immediate(target)
        self.centerOn(self._pixmap_item)
        self.zoomChanged.emit(target, True)

    def set_fit_mode(self, enabled: bool) -> None:
        if enabled:
            self.fit_to_frame(animated=True)
        else:
            self._fit_mode = False
            self.zoomChanged.emit(self._current_scale, False)

    def zoom_actual_size(self) -> None:
        """Zoom smoothly to 100% (1:1 crisp visual scale, DPR-adjusted)."""
        if not self.has_chart:
            return
        self._fit_mode = False
        dpr = max(1.0, float(self.devicePixelRatioF()))
        # Rendered at 240 DPI (~2.5x 96dpi screen); 0.55x gives crisp 100% logical viewing scale
        logical_100 = min(1.0, 1.0 / max(1.0, dpr * 0.85))
        self._zoom_anchor_scene = None
        self._zoom_anchor_view = None
        self._animate_to_scale(logical_100)

    def zoom_by(self, factor: float, *, animated: bool = True, anchor_view_pos: QPointF | None = None) -> None:
        """Zoom smoothly by multiplicative factor (e.g., 1.25 to zoom in, 0.8 to zoom out)."""
        if not self.has_chart:
            return
        self._fit_mode = False
        base = self._target_scale if self._zoom_anim.state() == QVariantAnimation.State.Running else self._current_scale
        new_scale = max(self.MIN_SCALE, min(self.MAX_SCALE, base * factor))

        if anchor_view_pos is not None:
            self._zoom_anchor_view = QPointF(anchor_view_pos)
            self._zoom_anchor_scene = self.mapToScene(anchor_view_pos.toPoint())
        else:
            self._zoom_anchor_view = None
            self._zoom_anchor_scene = None

        if animated:
            self._animate_to_scale(new_scale)
        else:
            self._set_scale_immediate(new_scale)

    def _animate_to_scale(self, target_scale: float) -> None:
        self._target_scale = target_scale
        self._zoom_anim.stop()
        self._zoom_anim.setStartValue(self._current_scale)
        self._zoom_anim.setEndValue(target_scale)
        self._zoom_anim.start()

    def _apply_animated_scale(self, value) -> None:
        self._set_scale_immediate(float(value))

    def set_preview_stretch(self, sx: float, sy: float) -> None:
        """Apply instant non-uniform X/Y stretch while dragging sliders."""
        self._stretch_x = max(0.5, min(3.0, float(sx)))
        self._stretch_y = max(0.5, min(3.0, float(sy)))
        if self.has_chart:
            self._set_scale_immediate(self._current_scale)

    def _set_scale_immediate(self, scale: float) -> None:
        scale = max(self.MIN_SCALE, min(self.MAX_SCALE, scale))
        self._current_scale = scale
        self._target_scale = scale
        self.setTransform(QTransform.fromScale(scale * self._stretch_x, scale * self._stretch_y))
        if self._zoom_anchor_scene is not None and self._zoom_anchor_view is not None:
            new_view_pt = self.mapFromScene(self._zoom_anchor_scene)
            delta = new_view_pt - self._zoom_anchor_view.toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + delta.y())
        elif self._fit_mode and self._pixmap_item is not None:
            self.centerOn(self._pixmap_item)
        self.zoomChanged.emit(self._current_scale, self._fit_mode)

    def _position_overlay(self) -> None:
        self._empty_overlay.setGeometry(self.viewport().rect())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_overlay()
        if self._fit_mode and self.has_chart:
            self.fit_to_frame(animated=False)

    def wheelEvent(self, event) -> None:
        if not self.has_chart:
            super().wheelEvent(event)
            return
        # Smooth wheel zoom toward mouse cursor (works with both mouse wheel and trackpad scroll)
        pixel_delta = event.pixelDelta().y()
        angle_delta = event.angleDelta().y()
        if angle_delta:
            steps = angle_delta / 120.0
            factor = 1.18 ** steps
            self.zoom_by(factor, animated=True, anchor_view_pos=event.position())
            event.accept()
            return
        if pixel_delta:
            factor = 1.003 ** pixel_delta
            self.zoom_by(factor, animated=False, anchor_view_pos=event.position())
            event.accept()
            return
        super().wheelEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if not self.has_chart:
            super().mouseDoubleClickEvent(event)
            return
        if self._fit_mode:
            self.zoom_by(1.65, animated=True, anchor_view_pos=event.position())
        else:
            self.fit_to_frame(animated=True)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._press_pos is not None and self.has_chart:
            if (event.pos() - self._press_pos).manhattanLength() <= 5:
                scene_pt = self.mapToScene(event.pos())
                hit_sn = self._hit_test_unit(scene_pt)
                if hit_sn is not None:
                    self.unitClicked.emit(hit_sn)
        self._press_pos = None

    def _hit_test_unit(self, scene_pt: QPointF) -> str | None:
        """Map scene click coordinates to Matplotlib display pixels and find nearest Line2D with _unit_sn."""
        if self._figure is None or self._pixmap_item is None:
            return None
        pix = self._pixmap_item.pixmap()
        pw, ph = float(pix.width()), float(pix.height())
        if pw <= 0 or ph <= 0:
            return None
        sx, sy = scene_pt.x(), scene_pt.y()
        if sx < 0 or sy < 0 or sx > pw or sy > ph:
            return None

        try:
            fig_w_px, fig_h_px = self._figure.canvas.get_width_height()
            if self._tight_bbox_px is not None:
                x0, y0, x1, y1 = self._tight_bbox_px
                tw = max(1.0, x1 - x0)
                th = max(1.0, y1 - y0)
                disp_x = (sx / pw) * tw + x0
                disp_y = ((ph - sy) / ph) * th + y0
                ratio = float(self._figure.dpi) / float(self._figure_dpi or 180)
                mx = disp_x * ratio
                my = disp_y * ratio
            else:
                mx = (sx / pw) * fig_w_px
                my = ((ph - sy) / ph) * fig_h_px
        except Exception:
            return None

        best_sn: str | None = None
        best_dist = 9.0
        for ax in self._figure.axes:
            if not ax.get_visible():
                continue
            for line in ax.lines:
                sn = getattr(line, "_unit_sn", None)
                if not sn:
                    continue
                try:
                    xdata = np.asarray(line.get_xdata(), dtype=float)
                    ydata = np.asarray(line.get_ydata(), dtype=float)
                    valid = np.isfinite(xdata) & np.isfinite(ydata)
                    if valid.sum() < 2:
                        continue
                    pts = ax.transData.transform(np.column_stack([xdata[valid], ydata[valid]]))
                    p1 = pts[:-1]
                    p2 = pts[1:]
                    seg = p2 - p1
                    seg_len2 = np.sum(seg * seg, axis=1)
                    seg_len2 = np.where(seg_len2 < 1e-9, 1.0, seg_len2)
                    t = np.clip(np.sum((np.array([mx, my]) - p1) * seg, axis=1) / seg_len2, 0.0, 1.0)
                    proj = p1 + t[:, None] * seg
                    dists = np.hypot(proj[:, 0] - mx, proj[:, 1] - my)
                    d_min = float(np.min(dists))
                    if d_min < best_dist:
                        best_dist = d_min
                        best_sn = str(sn)
                except Exception:
                    continue
        return best_sn if best_sn is not None else ""

    def viewportEvent(self, event) -> bool:
        if event.type() == QEvent.Type.NativeGesture and self.has_chart:
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                val = float(event.value())
                if val:
                    factor = max(0.5, min(2.0, 1.0 + val))
                    self.zoom_by(factor, animated=False, anchor_view_pos=event.position())
                    return True
        return super().viewportEvent(event)


class JMPChartControlsBar(QFrame):
    """Collapsible interactive JMP-style axis, color, caption-box, and multi-unit highlight toolbar."""

    styleChanged = Signal()

    def __init__(self, lang: str = DEFAULT_LANGUAGE, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("jmpControlsCard")
        self._lang = lang
        self._pass_color = "#3b82f6"
        self._fail_color = "#dc2626"
        self._hl_color = "#f59e0b"
        self._highlighted_units: list[str] = []
        self._all_units: list[str] = []
        self._collapsed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 4, 8, 5)
        root.setSpacing(4)

        # Collapsible header bar
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        self.btn_toggle = QPushButton(tr("jmp_toggle_hide", lang))
        self.btn_toggle.setFlat(True)
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.setStyleSheet("text-align: left; font-weight: 700; padding: 2px 4px;")
        self.btn_toggle.clicked.connect(self.toggle_collapsed)
        hdr_row.addWidget(self.btn_toggle)

        self.lbl_hl_unit = QLabel("")
        self.lbl_hl_unit.setStyleSheet("font-weight: 700; color: #d97706;")
        self.btn_clear_hl = QPushButton("Clear Highlight")
        self.btn_clear_hl.setVisible(False)
        self.btn_clear_hl.clicked.connect(self.clear_highlight)
        hdr_row.addStretch(1)
        hdr_row.addWidget(self.lbl_hl_unit)
        hdr_row.addWidget(self.btn_clear_hl)
        root.addLayout(hdr_row)

        self._body_widget = QWidget()
        body_lay = QVBoxLayout(self._body_widget)
        body_lay.setContentsMargins(0, 2, 0, 0)
        body_lay.setSpacing(5)
        root.addWidget(self._body_widget)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.lbl_ymin = QLabel("Y Min:")
        self.y_min_edit = QLineEdit()
        self.y_min_edit.setMaximumWidth(64)
        self.y_min_edit.setPlaceholderText("Auto")

        self.lbl_ymax = QLabel("Y Max:")
        self.y_max_edit = QLineEdit()
        self.y_max_edit.setMaximumWidth(64)
        self.y_max_edit.setPlaceholderText("Auto")

        self.lbl_ystep = QLabel("Y Step:")
        self.y_step_edit = QLineEdit()
        self.y_step_edit.setMaximumWidth(60)
        self.y_step_edit.setPlaceholderText("Auto")

        self.lbl_minor = QLabel("Minor:")
        self.y_minor_spin = QSpinBox()
        self.y_minor_spin.setRange(0, 10)
        self.y_minor_spin.setValue(0)
        self.y_minor_spin.setMaximumWidth(52)

        self.btn_pass_color = QPushButton("Pass Color")
        self.btn_fail_color = QPushButton("Fail Color")
        self.btn_hl_color = QPushButton("Highlight Color")
        self._update_color_btn(self.btn_pass_color, self._pass_color)
        self._update_color_btn(self.btn_fail_color, self._fail_color)
        self._update_color_btn(self.btn_hl_color, self._hl_color)
        self.btn_pass_color.clicked.connect(lambda: self._pick_color("pass"))
        self.btn_fail_color.clicked.connect(lambda: self._pick_color("fail"))
        self.btn_hl_color.clicked.connect(lambda: self._pick_color("hl"))

        self.btn_apply = QPushButton("Apply")
        self.btn_apply.setObjectName("primaryBtn")
        self.btn_reset = QPushButton("Reset")
        self.btn_apply.clicked.connect(self.styleChanged.emit)
        self.btn_reset.clicked.connect(self.reset_style)

        for w in (
            self.lbl_ymin, self.y_min_edit,
            self.lbl_ymax, self.y_max_edit,
            self.lbl_ystep, self.y_step_edit,
            self.lbl_minor, self.y_minor_spin,
            self.btn_pass_color, self.btn_fail_color, self.btn_hl_color,
        ):
            row1.addWidget(w)
        row1.addStretch(1)
        row1.addWidget(self.btn_apply)
        row1.addWidget(self.btn_reset)
        body_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.lbl_caption = QLabel("Caption Box:")
        self.lbl_caption.setStyleSheet("font-weight: 700;")
        row2.addWidget(self.lbl_caption)

        self._stat_checks: dict[str, QCheckBox] = {}
        for stat in ("Per Factor", "Mean", "N", "Std Dev", "Min", "Max", "Fail %"):
            cb = QCheckBox(tr("jmp_per_factor", lang) if stat == "Per Factor" else stat)
            cb.stateChanged.connect(lambda *_: self.styleChanged.emit())
            self._stat_checks[stat] = cb
            row2.addWidget(cb)
        row2.addStretch(1)
        body_lay.addLayout(row2)

        # Row 3: Scrollable multi-select Unit SN Highlight panel + direct SN input
        row3 = QHBoxLayout()
        row3.setSpacing(6)
        hl_left = QVBoxLayout()
        hl_left.setSpacing(4)
        self.lbl_hl_units = QLabel(tr("jmp_hl_units_label", lang))
        self.lbl_hl_units.setStyleSheet("font-weight: 700;")
        hl_left.addWidget(self.lbl_hl_units)

        hl_inp_row = QHBoxLayout()
        hl_inp_row.setSpacing(4)
        self.hl_search_edit = QLineEdit()
        self.hl_search_edit.setPlaceholderText(tr("jmp_hl_search_ph", lang))
        self.hl_search_edit.textChanged.connect(self._filter_unit_list)
        self.hl_search_edit.returnPressed.connect(self._apply_sn_text_highlight)
        self.btn_hl_apply = QPushButton(tr("jmp_hl_apply", lang))
        self.btn_hl_apply.clicked.connect(self._apply_sn_text_highlight)
        self.btn_hl_none = QPushButton(tr("jmp_hl_none", lang))
        self.btn_hl_none.clicked.connect(self.clear_highlight)
        hl_inp_row.addWidget(self.hl_search_edit, 1)
        hl_inp_row.addWidget(self.btn_hl_apply)
        hl_inp_row.addWidget(self.btn_hl_none)
        hl_left.addLayout(hl_inp_row)
        row3.addLayout(hl_left, 1)

        self.hl_unit_list = QListWidget()
        self.hl_unit_list.setMaximumHeight(74)
        self.hl_unit_list.setMinimumWidth(260)
        self.hl_unit_list.itemChanged.connect(self._on_unit_item_changed)
        row3.addWidget(self.hl_unit_list, 2)
        body_lay.addLayout(row3)

        self.apply_language(lang)

    def toggle_collapsed(self, collapsed: bool | None = None) -> None:
        self._collapsed = (not self._collapsed) if collapsed is None else bool(collapsed)
        self._body_widget.setVisible(not self._collapsed)
        self.btn_toggle.setText(tr("jmp_toggle_show", self._lang) if self._collapsed else tr("jmp_toggle_hide", self._lang))

    def is_collapsed(self) -> bool:
        return self._collapsed

    def apply_language(self, lang: str) -> None:
        self._lang = lang
        self.btn_toggle.setText(tr("jmp_toggle_show", lang) if self._collapsed else tr("jmp_toggle_hide", lang))
        self.lbl_ymin.setText(tr("jmp_ymin", lang))
        self.lbl_ymax.setText(tr("jmp_ymax", lang))
        self.lbl_ystep.setText(tr("jmp_ystep", lang))
        self.lbl_minor.setText(tr("jmp_minor", lang))
        self.btn_pass_color.setText(tr("jmp_pass_color", lang))
        self.btn_fail_color.setText(tr("jmp_fail_color", lang))
        self.btn_hl_color.setText(tr("jmp_hl_color", lang))
        self.btn_apply.setText(tr("jmp_apply", lang))
        self.btn_reset.setText(tr("jmp_reset", lang))
        self.lbl_caption.setText(tr("jmp_caption", lang))
        self.btn_clear_hl.setText(tr("jmp_clear_hl", lang))
        self.lbl_hl_units.setText(tr("jmp_hl_units_label", lang))
        self.hl_search_edit.setPlaceholderText(tr("jmp_hl_search_ph", lang))
        self.btn_hl_apply.setText(tr("jmp_hl_apply", lang))
        self.btn_hl_none.setText(tr("jmp_hl_none", lang))
        if "Per Factor" in self._stat_checks:
            self._stat_checks["Per Factor"].setText(tr("jmp_per_factor", lang))
        self._refresh_hl_label()

    @staticmethod
    def _update_color_btn(btn: QPushButton, hex_color: str) -> None:
        btn.setStyleSheet(f"border-left: 6px solid {hex_color}; padding-left: 6px;")

    def _pick_color(self, kind: str) -> None:
        cur = self._pass_color if kind == "pass" else (self._fail_color if kind == "fail" else self._hl_color)
        chosen = QColorDialog.getColor(QColor(cur), self)
        if not chosen.isValid():
            return
        hex_c = chosen.name()
        if kind == "pass":
            self._pass_color = hex_c
            self._update_color_btn(self.btn_pass_color, hex_c)
        elif kind == "fail":
            self._fail_color = hex_c
            self._update_color_btn(self.btn_fail_color, hex_c)
        else:
            self._hl_color = hex_c
            self._update_color_btn(self.btn_hl_color, hex_c)
        self.styleChanged.emit()

    def set_available_units(self, sns: list[str]) -> None:
        """Populate the scrollable Unit SN list while preserving any active highlights."""
        unique = list(dict.fromkeys(str(s).strip() for s in sns if str(s).strip()))
        self._all_units = unique
        active = set(self._highlighted_units)
        self.hl_unit_list.blockSignals(True)
        self.hl_unit_list.clear()
        for sn in unique:
            it = QListWidgetItem(sn)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if sn in active else Qt.CheckState.Unchecked)
            self.hl_unit_list.addItem(it)
        self.hl_unit_list.blockSignals(False)
        self._filter_unit_list(self.hl_search_edit.text())

    def _filter_unit_list(self, text: str) -> None:
        tokens = [t.strip().casefold() for t in text.replace(";", ",").split(",") if t.strip()]
        for i in range(self.hl_unit_list.count()):
            it = self.hl_unit_list.item(i)
            sn_cf = it.text().casefold()
            visible = True if not tokens else any(tok in sn_cf for tok in tokens)
            it.setHidden(not visible)

    def _apply_sn_text_highlight(self) -> None:
        raw = self.hl_search_edit.text().strip()
        if not raw:
            return
        tokens = [t.strip() for t in raw.replace(";", ",").replace("\n", ",").split(",") if t.strip()]
        matched: list[str] = []
        if self._all_units:
            for tok in tokens:
                tok_cf = tok.casefold()
                exact = [u for u in self._all_units if u.casefold() == tok_cf]
                hits = exact if exact else [u for u in self._all_units if tok_cf in u.casefold()]
                for h in hits:
                    if h not in matched:
                        matched.append(h)
        if not matched:
            matched = tokens
        self.set_highlighted_units(matched)
        self.styleChanged.emit()

    def _on_unit_item_changed(self, _item: QListWidgetItem) -> None:
        selected: list[str] = []
        for i in range(self.hl_unit_list.count()):
            it = self.hl_unit_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                selected.append(it.text().strip())
        self._highlighted_units = selected
        self._refresh_hl_label()
        self.styleChanged.emit()

    def _refresh_hl_label(self) -> None:
        if self._highlighted_units:
            preview = ", ".join(self._highlighted_units[:3])
            if len(self._highlighted_units) > 3:
                preview += f" (+{len(self._highlighted_units) - 3})"
            self.lbl_hl_unit.setText(tr("jmp_hl_unit", self._lang, sn=preview))
            self.btn_clear_hl.setVisible(True)
        else:
            self.lbl_hl_unit.setText("")
            self.btn_clear_hl.setVisible(False)

    def set_highlighted_units(self, sns: list[str]) -> None:
        clean = list(dict.fromkeys(str(s).strip() for s in sns if str(s).strip()))
        self._highlighted_units = clean
        active = set(clean)
        self.hl_unit_list.blockSignals(True)
        for i in range(self.hl_unit_list.count()):
            it = self.hl_unit_list.item(i)
            it.setCheckState(Qt.CheckState.Checked if it.text().strip() in active else Qt.CheckState.Unchecked)
        self.hl_unit_list.blockSignals(False)
        self._refresh_hl_label()

    def set_highlighted_unit(self, sn: str | None) -> None:
        sn_clean = str(sn).strip() if sn else ""
        self.set_highlighted_units([sn_clean] if sn_clean else [])

    def highlighted_units(self) -> list[str]:
        return list(self._highlighted_units)

    def clear_highlight(self) -> None:
        self.hl_search_edit.clear()
        self.set_highlighted_units([])
        self.styleChanged.emit()

    def reset_style(self) -> None:
        self.y_min_edit.clear()
        self.y_max_edit.clear()
        self.y_step_edit.clear()
        self.y_minor_spin.setValue(0)
        self._pass_color = "#3b82f6"
        self._fail_color = "#dc2626"
        self._hl_color = "#f59e0b"
        self._update_color_btn(self.btn_pass_color, self._pass_color)
        self._update_color_btn(self.btn_fail_color, self._fail_color)
        self._update_color_btn(self.btn_hl_color, self._hl_color)
        for cb in self._stat_checks.values():
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self.hl_search_edit.clear()
        self.set_highlighted_units([])
        self.styleChanged.emit()

    @staticmethod
    def _opt_float(edit: QLineEdit) -> float | None:
        txt = edit.text().strip()
        if not txt:
            return None
        try:
            v = float(txt)
            return v if np.isfinite(v) else None
        except ValueError:
            return None

    def to_style_options(self, theme: str = "light") -> ChartStyleOptions:
        stats = tuple(k for k, cb in self._stat_checks.items() if cb.isChecked())
        hl_tuple = tuple(self._highlighted_units)
        return ChartStyleOptions(
            y_min=self._opt_float(self.y_min_edit),
            y_max=self._opt_float(self.y_max_edit),
            y_major_step=self._opt_float(self.y_step_edit),
            y_minor_ticks=int(self.y_minor_spin.value()),
            pass_color=self._pass_color,
            fail_color=self._fail_color,
            highlight_color=self._hl_color,
            caption_stats=stats,
            highlighted_unit=hl_tuple[0] if len(hl_tuple) == 1 else None,
            highlighted_units=hl_tuple,
            theme=theme,
        )
