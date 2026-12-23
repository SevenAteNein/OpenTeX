"""Symbol palette: a searchable panel of math symbols that inserts the command."""

from opentex.core import latex_data
from opentex.core.i18n import N, tr

PLUGIN = {"id": "symbols", "name": N("Symbol palette"), "description": N("Click a symbol to insert its LaTeX command.")}


def activate(api):
    def factory(parent):
        from PySide6.QtCore import QSize, Qt
        from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

        w = QWidget(parent)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        search = QLineEdit(placeholderText=tr("Search symbols (alpha, arrow, ≤ …)"))
        lst = QListWidget()
        lst.setViewMode(QListWidget.IconMode)
        lst.setResizeMode(QListWidget.Adjust)
        lst.setGridSize(QSize(46, 46))
        f = lst.font()
        f.setPointSize(f.pointSize() + 6)
        lst.setFont(f)
        lay.addWidget(search)
        lay.addWidget(lst, 1)
        for g in latex_data.symbol_groups():
            for s in g["symbols"]:
                it = QListWidgetItem(s["char"])
                it.setTextAlignment(Qt.AlignCenter)
                it.setToolTip(f"{s['cmd']}  ({g['group']}{', ' + s['package'] if s.get('package') else ''})")
                it.setData(Qt.UserRole, s["cmd"])
                it.setData(Qt.UserRole + 1, f"{s['cmd']} {s.get('name', '')} {g['group']} {s['char']}".lower())
                lst.addItem(it)

        def filt(text):
            t = text.lower().strip()
            for i in range(lst.count()):
                it = lst.item(i)
                it.setHidden(bool(t) and t not in it.data(Qt.UserRole + 1))

        search.textChanged.connect(filt)
        lst.itemActivated.connect(lambda it: api.insert_text(it.data(Qt.UserRole)))
        lst.itemClicked.connect(lambda it: api.insert_text(it.data(Qt.UserRole)))
        return w

    api.add_panel("symbols", tr("Symbols"), factory, area="right")
