"""JMP-style Stack Columns dialog for reshaping wide tables to long (Label, Data) format."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from i18n import DEFAULT_LANGUAGE
from jmp_models import JMPDataTableModel, stack_dataframe


def make_column_type_icon(col_type: str, size: int = 14) -> QIcon:
    """Create a JMP-style modeling-type icon: blue triangle for Numeric, red bars for Character."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if col_type == "Numeric":
        # Continuous blue upward triangle
        painter.setPen(QPen(QColor("#1d4ed8"), 1.0))
        painter.setBrush(QColor("#3b82f6"))
        pad = 2.0
        poly = QPolygonF(
            [
                QPointF(size / 2.0, pad),
                QPointF(size - pad, size - pad),
                QPointF(pad, size - pad),
            ]
        )
        painter.drawPolygon(poly)
    else:
        # Nominal red horizontal/stepped bars
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#dc2626"))
        bar_h = max(2, int(size * 0.18))
        painter.drawRect(2, 2, int(size * 0.45), bar_h)
        painter.drawRect(2, int(size * 0.42), int(size * 0.78), bar_h)
        painter.drawRect(2, int(size * 0.72), int(size * 0.60), bar_h)

    painter.end()
    return QIcon(pix)


class JMPStackDialog(QDialog):
    """JMP-style Stack Columns dialog producing a stacked JMPDataTableModel on accept."""

    def __init__(
        self,
        model: JMPDataTableModel,
        lang: str = DEFAULT_LANGUAGE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._lang = lang
        self.result_model: JMPDataTableModel | None = None

        self._icon_numeric = make_column_type_icon("Numeric")
        self._icon_char = make_column_type_icon("Character")

        self.setWindowTitle("Stack Columns (JMP)")
        self.resize(780, 560)
        self.setMinimumSize(680, 480)

        self._build_ui()
        self._populate_source_columns()
        self._refresh_non_stacked_picker()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Header hint
        header_lbl = QLabel(
            "Select numeric or measurement columns to stack into a single Data column "
            "and a Source Label column. Spec limits for stacked columns are preserved."
        )
        header_lbl.setObjectName("mutedLabel")
        header_lbl.setWordWrap(True)
        root.addWidget(header_lbl)

        # Top split: Select Columns | Buttons | Stack Columns
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        # Left: Select Columns
        left_box = QGroupBox("Select Columns")
        left_lay = QVBoxLayout(left_box)
        left_lay.setSpacing(6)

        search_row = QHBoxLayout()
        self.edit_col_search = QLineEdit()
        self.edit_col_search.setPlaceholderText("Search columns...")
        self.edit_col_search.setClearButtonEnabled(True)
        self.edit_col_search.textChanged.connect(self._filter_source_columns)
        search_row.addWidget(self.edit_col_search, 1)

        self.btn_select_all_numeric = QPushButton("Select All Numeric")
        self.btn_select_all_numeric.clicked.connect(self._on_select_all_numeric)
        search_row.addWidget(self.btn_select_all_numeric)
        left_lay.addLayout(search_row)

        self.list_source_cols = QListWidget()
        self.list_source_cols.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_source_cols.itemDoubleClicked.connect(lambda _: self._on_add_stack_cols())
        left_lay.addWidget(self.list_source_cols, 1)

        top_row.addWidget(left_box, 5)

        # Center: Action buttons
        mid_col = QVBoxLayout()
        mid_col.addStretch(1)
        self.btn_stack_cols = QPushButton("Stack Columns >>")
        self.btn_stack_cols.setObjectName("primaryButton")
        self.btn_stack_cols.clicked.connect(self._on_add_stack_cols)
        mid_col.addWidget(self.btn_stack_cols)

        self.btn_remove_cols = QPushButton("<< Remove")
        self.btn_remove_cols.clicked.connect(self._on_remove_stack_cols)
        mid_col.addWidget(self.btn_remove_cols)

        self.btn_clear_stack = QPushButton("Clear")
        self.btn_clear_stack.clicked.connect(self._on_clear_stack_cols)
        mid_col.addWidget(self.btn_clear_stack)
        mid_col.addStretch(1)
        top_row.addLayout(mid_col)

        # Right: Target Stack Columns
        right_box = QGroupBox("Stack Columns")
        right_lay = QVBoxLayout(right_box)
        right_lay.setSpacing(6)

        self.lbl_stack_count = QLabel("0 columns selected")
        self.lbl_stack_count.setObjectName("mutedLabel")
        right_lay.addWidget(self.lbl_stack_count)

        self.list_stack_cols = QListWidget()
        self.list_stack_cols.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_stack_cols.itemDoubleClicked.connect(lambda _: self._on_remove_stack_cols())
        right_lay.addWidget(self.list_stack_cols, 1)

        top_row.addWidget(right_box, 4)
        root.addLayout(top_row, 3)

        # Options area
        opts_row = QHBoxLayout()
        opts_row.setSpacing(10)

        # Left options: Output table & column names
        names_box = QGroupBox("Output Options")
        names_lay = QVBoxLayout(names_box)
        names_lay.setSpacing(6)

        def _add_labeled_field(parent_lay: QVBoxLayout, label_text: str, widget: QWidget) -> None:
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setMinimumWidth(145)
            row.addWidget(lbl)
            row.addWidget(widget, 1)
            parent_lay.addLayout(row)

        default_out = f"{self._model.name} (Stacked)" if self._model.name else "Stacked Data"
        self.edit_output_name = QLineEdit(default_out)
        _add_labeled_field(names_lay, "Output table name:", self.edit_output_name)

        self.edit_data_col = QLineEdit("Data")
        _add_labeled_field(names_lay, "Stacked Data Column:", self.edit_data_col)

        self.edit_label_col = QLineEdit("Label")
        _add_labeled_field(names_lay, "Source Label Column:", self.edit_label_col)

        self.combo_move_cols = QComboBox()
        self.combo_move_cols.addItem("To Last", "last")
        self.combo_move_cols.addItem("To First", "first")
        _add_labeled_field(names_lay, "Move Columns:", self.combo_move_cols)

        chk_row = QHBoxLayout()
        self.chk_stack_by_row = QCheckBox("Stack By Row")
        self.chk_stack_by_row.setChecked(True)
        chk_row.addWidget(self.chk_stack_by_row)

        self.chk_eliminate_missing = QCheckBox("Eliminate missing rows")
        self.chk_eliminate_missing.setChecked(False)
        chk_row.addWidget(self.chk_eliminate_missing)
        chk_row.addStretch(1)
        names_lay.addLayout(chk_row)
        names_lay.addStretch(1)

        opts_row.addWidget(names_box, 5)

        # Right options: Non-stacked columns
        non_stack_box = QGroupBox("Non-stacked columns")
        non_stack_lay = QVBoxLayout(non_stack_box)
        non_stack_lay.setSpacing(4)

        radio_row = QHBoxLayout()
        self.radio_keep_all = QRadioButton("Keep All")
        self.radio_drop_all = QRadioButton("Drop All")
        self.radio_select = QRadioButton("Select")
        self.radio_keep_all.setChecked(True)

        self._non_stack_group = QButtonGroup(self)
        self._non_stack_group.addButton(self.radio_keep_all)
        self._non_stack_group.addButton(self.radio_drop_all)
        self._non_stack_group.addButton(self.radio_select)

        radio_row.addWidget(self.radio_keep_all)
        radio_row.addWidget(self.radio_drop_all)
        radio_row.addWidget(self.radio_select)
        radio_row.addStretch(1)
        non_stack_lay.addLayout(radio_row)

        self.list_non_stacked = QListWidget()
        self.list_non_stacked.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.list_non_stacked.setEnabled(False)
        non_stack_lay.addWidget(self.list_non_stacked, 1)

        self.radio_select.toggled.connect(self._on_non_stacked_mode_changed)
        self.radio_keep_all.toggled.connect(self._on_non_stacked_mode_changed)
        self.radio_drop_all.toggled.connect(self._on_non_stacked_mode_changed)

        opts_row.addWidget(non_stack_box, 4)
        root.addLayout(opts_row, 2)

        # Bottom OK / Cancel
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        root.addWidget(sep)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        root.addWidget(btn_box)

    def _populate_source_columns(self) -> None:
        self.list_source_cols.clear()
        for col in self._model.df.columns:
            col_name = str(col)
            col_type = self._model.column_types.get(col_name, "Character")
            icon = self._icon_numeric if col_type == "Numeric" else self._icon_char
            item = QListWidgetItem(icon, col_name)
            item.setData(Qt.ItemDataRole.UserRole, col_name)
            item.setToolTip(f"{col_name} ({col_type})")
            self.list_source_cols.addItem(item)

    def _filter_source_columns(self, text: str) -> None:
        query = text.strip().lower()
        for i in range(self.list_source_cols.count()):
            item = self.list_source_cols.item(i)
            col_name = str(item.data(Qt.ItemDataRole.UserRole))
            item.setHidden(bool(query) and query not in col_name.lower())

    def _on_select_all_numeric(self) -> None:
        numeric_set = set(self._model.numeric_columns())
        self.list_source_cols.clearSelection()
        for i in range(self.list_source_cols.count()):
            item = self.list_source_cols.item(i)
            col_name = str(item.data(Qt.ItemDataRole.UserRole))
            if col_name in numeric_set and not item.isHidden():
                item.setSelected(True)

    def _on_add_stack_cols(self) -> None:
        selected = [
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in self.list_source_cols.selectedItems()
        ]
        if not selected:
            return
        self._add_stack_column_names(selected)

    def _add_stack_column_names(self, col_names: list[str]) -> None:
        existing = set(self.selected_stack_columns())
        for col_name in col_names:
            if col_name in existing or col_name not in self._model.df.columns:
                continue
            col_type = self._model.column_types.get(col_name, "Character")
            icon = self._icon_numeric if col_type == "Numeric" else self._icon_char
            item = QListWidgetItem(icon, col_name)
            item.setData(Qt.ItemDataRole.UserRole, col_name)
            self.list_stack_cols.addItem(item)
            existing.add(col_name)
        self._update_stack_count()
        self._refresh_non_stacked_picker()

    def _on_remove_stack_cols(self) -> None:
        for item in self.list_stack_cols.selectedItems():
            row = self.list_stack_cols.row(item)
            self.list_stack_cols.takeItem(row)
        self._update_stack_count()
        self._refresh_non_stacked_picker()

    def _on_clear_stack_cols(self) -> None:
        self.list_stack_cols.clear()
        self._update_stack_count()
        self._refresh_non_stacked_picker()

    def _update_stack_count(self) -> None:
        count = self.list_stack_cols.count()
        self.lbl_stack_count.setText(f"{count} column{'s' if count != 1 else ''} selected")

    def _on_non_stacked_mode_changed(self) -> None:
        self.list_non_stacked.setEnabled(self.radio_select.isChecked())

    def _refresh_non_stacked_picker(self) -> None:
        previously_selected = {
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in self.list_non_stacked.selectedItems()
        }
        stacked = set(self.selected_stack_columns())
        self.list_non_stacked.clear()
        for col in self._model.df.columns:
            col_name = str(col)
            if col_name in stacked:
                continue
            col_type = self._model.column_types.get(col_name, "Character")
            icon = self._icon_numeric if col_type == "Numeric" else self._icon_char
            item = QListWidgetItem(icon, col_name)
            item.setData(Qt.ItemDataRole.UserRole, col_name)
            self.list_non_stacked.addItem(item)
            if col_name in previously_selected or not previously_selected:
                item.setSelected(True)

    def selected_stack_columns(self) -> list[str]:
        """Return ordered list of columns chosen for stacking."""
        return [
            str(self.list_stack_cols.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.list_stack_cols.count())
        ]

    def set_stack_columns(self, cols: list[str]) -> None:
        """Programmatically set the target Stack Columns list."""
        self.list_stack_cols.clear()
        self._add_stack_column_names(cols)

    def _on_accept(self) -> None:
        stack_cols = self.selected_stack_columns()
        if not stack_cols:
            QMessageBox.warning(
                self,
                "Stack Columns",
                "Please add at least one column to Stack Columns.",
            )
            return

        data_col = self.edit_data_col.text().strip() or "Data"
        label_col = self.edit_label_col.text().strip() or "Label"
        if data_col == label_col:
            QMessageBox.warning(
                self,
                "Stack Columns",
                "Stacked Data Column and Source Label Column must have different names.",
            )
            return

        output_name = self.edit_output_name.text().strip() or "Stacked Data"
        move_to = str(self.combo_move_cols.currentData() or "last")
        stack_by_row = self.chk_stack_by_row.isChecked()
        eliminate_missing = self.chk_eliminate_missing.isChecked()

        if self.radio_drop_all.isChecked():
            keep_non_stacked = "none"
            keep_cols = None
        elif self.radio_select.isChecked():
            keep_non_stacked = "selected"
            keep_cols = [
                str(item.data(Qt.ItemDataRole.UserRole))
                for item in self.list_non_stacked.selectedItems()
            ]
        else:
            keep_non_stacked = "all"
            keep_cols = None

        self.result_model = stack_dataframe(
            self._model,
            stack_cols,
            data_col=data_col,
            label_col=label_col,
            output_name=output_name,
            keep_non_stacked=keep_non_stacked,
            keep_cols=keep_cols,
            stack_by_row=stack_by_row,
            eliminate_missing=eliminate_missing,
            move_to=move_to,
        )
        self.accept()
