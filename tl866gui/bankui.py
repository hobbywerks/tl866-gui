"""Dialogs for the 27C400…27C322 adapter chips: a general question box (resizable, unlike
QMessageBox) used for the bank prompts, the mode-switch reminder and the file checks."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout


def ask(parent, title: str, html: str, buttons: list[tuple[str, str]], default: str | None = None,
        small: str = "") -> str | None:
    """Shows html with buttons [(key, label)]; returns the key clicked, or None for Cancel / Esc.
    A button whose key is "cancel" rejects. small: a smaller note under the text."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    t = QLabel(html)
    t.setWordWrap(True)
    t.setTextFormat(Qt.RichText)
    t.setTextInteractionFlags(Qt.TextSelectableByMouse)
    lay.addWidget(t, 1)
    if small:
        s = QLabel(f"<small>{small}</small>")
        s.setWordWrap(True)
        s.setTextFormat(Qt.RichText)
        lay.addWidget(s)
    bb = QDialogButtonBox()
    chosen = {"key": None}
    for key, label in buttons:
        role = QDialogButtonBox.RejectRole if key == "cancel" else QDialogButtonBox.AcceptRole
        b = bb.addButton(label, role)
        b.clicked.connect(lambda _=False, k=key: (chosen.__setitem__("key", None if k == "cancel" else k),
                                                  dlg.accept() if k != "cancel" else dlg.reject()))
        # only the default button may become the default: otherwise Qt hands it to the first button
        # when that one gets the focus, and Enter presses the wrong button
        b.setAutoDefault(key == default)
        if key == default:
            b.setDefault(True)
            QTimer.singleShot(0, b.setFocus)
    lay.addWidget(bb)
    dlg.resize(max(480, dlg.sizeHint().width()), dlg.sizeHint().height())
    dlg.exec()
    return chosen["key"]
