"""The Macros menu: text styles, and the commands that people add to it themselves."""

from __future__ import annotations

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from opentex.core.i18n import tr


def as_macro(entry) -> dict | None:
    """A macro from the settings, which people can edit by hand."""
    if not isinstance(entry, dict) or not str(entry.get("name") or "").strip():
        return None
    return {key: str(entry.get(key) or "") for key in ("name", "before", "after", "shortcut")}


class MacroDialog(QDialog):
    """`taken`: shortcuts that something else has already, and what."""

    def __init__(self, taken: dict[str, str], macro: dict | None = None, parent=None):
        super().__init__(parent)
        self.taken = taken
        macro = macro or {"name": "", "before": "", "after": "", "shortcut": ""}
        self.setWindowTitle(tr("Change a custom macro") if macro["name"] else tr("Add a custom macro"))
        self.setMinimumWidth(460)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.setVerticalSpacing(12)
        self.name = QLineEdit(macro["name"], placeholderText=tr("Vector"))
        self.name.setMaxLength(60)
        self.before = QPlainTextEdit(macro["before"], placeholderText="\\vec{")
        self.after = QPlainTextEdit(macro["after"], placeholderText="}")
        for box in (self.before, self.after):
            box.setFixedHeight(54)
            box.setTabChangesFocus(True)
            box.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.keys = QKeySequenceEdit(QKeySequence(macro["shortcut"]))
        form.addRow(tr("Name"), self.name)
        form.addRow(tr("Before the selection"), self.before)
        form.addRow(tr("After the selection"), self.after)
        form.addRow(tr("Shortcut (optional)"), self.keys)
        note = QLabel(tr("The macro puts these around what is selected, or around the cursor. Leave the second one empty to insert only the first."))
        note.setObjectName("smallNote")
        note.setWordWrap(True)
        self.clash = QLabel()
        self.clash.setObjectName("smallNote")
        self.clash.setWordWrap(True)
        self.box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.box.accepted.connect(self.accept)
        self.box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 16)
        lay.setSpacing(12)
        lay.addLayout(form)
        lay.addWidget(note)
        lay.addWidget(self.clash)
        lay.addWidget(self.box)
        self.name.textChanged.connect(self._check)
        self.before.textChanged.connect(self._check)
        self.after.textChanged.connect(self._check)
        self.keys.keySequenceChanged.connect(self._check)
        self._check()

    def _shortcut(self) -> str:
        return self.keys.keySequence().toString(QKeySequence.PortableText)

    def _check(self, *_) -> None:
        other = self.taken.get(self._shortcut()) if self._shortcut() else None
        self.clash.setText(tr("“{keys}” already belongs to “{name}”.", keys=self.keys.keySequence().toString(QKeySequence.NativeText), name=other) if other else "")
        self.clash.setVisible(bool(other))
        full = bool(self.name.text().strip() and (self.before.toPlainText() or self.after.toPlainText()))
        self.box.button(QDialogButtonBox.Ok).setEnabled(full and not other)

    def value(self) -> dict:
        return {
            "name": self.name.text().strip(),
            "before": self.before.toPlainText(),
            "after": self.after.toPlainText(),
            "shortcut": self._shortcut(),
        }


class MacrosDialog(QDialog):
    """All custom macros, to change or remove. `macros` is the list as it becomes."""

    def __init__(self, macros: list[dict], taken, parent=None):
        super().__init__(parent)
        self.macros, self.taken = [dict(m) for m in macros], taken
        self.setWindowTitle(tr("Remove or change a custom macro"))
        self.setMinimumSize(460, 300)
        self.list = QListWidget()
        self.b_change = QPushButton(tr("Change…"))
        self.b_remove = QPushButton(tr("Remove"))
        self.b_change.clicked.connect(self.change)
        self.b_remove.clicked.connect(self.remove)
        self.list.itemDoubleClicked.connect(lambda *_: self.change())
        self.list.currentRowChanged.connect(self._sync)
        side = QVBoxLayout()
        side.addWidget(self.b_change)
        side.addWidget(self.b_remove)
        side.addStretch(1)
        middle = QHBoxLayout()
        middle.addWidget(self.list, 1)
        middle.addLayout(side)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(self.accept)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 16)
        lay.addLayout(middle)
        lay.addWidget(box)
        self._fill(0)

    def _fill(self, row: int) -> None:
        self.list.clear()
        for m in self.macros:
            words = " … ".join(" ".join(m[k].split()) for k in ("before", "after") if m[k])
            keys = QKeySequence(m["shortcut"]).toString(QKeySequence.NativeText)
            self.list.addItem("    ".join(x for x in (m["name"], words, keys) if x))
        self.list.setCurrentRow(min(row, len(self.macros) - 1))
        self._sync()

    def _sync(self, *_) -> None:
        for b in (self.b_change, self.b_remove):
            b.setEnabled(self.list.currentRow() >= 0)

    def change(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        others = [m for i, m in enumerate(self.macros) if i != row]
        dialog = MacroDialog(self.taken(others), self.macros[row], self)
        if dialog.exec():
            self.macros[row] = dialog.value()
            self._fill(row)

    def remove(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        text = tr("Remove the macro “{name}”?", name=self.macros[row]["name"])
        if QMessageBox.question(self, self.windowTitle(), text) == QMessageBox.Yes:
            del self.macros[row]
            self._fill(row)
