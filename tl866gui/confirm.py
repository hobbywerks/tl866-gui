"""Confirmation before anything that changes a chip."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                               QLabel, QSpinBox, QVBoxLayout)

# minipro's TL866A/CS tables, used when minipro doesn't list the model's own (older minipro)
VPP_CHOICES = ["10", "12.5", "13.5", "14", "16", "17", "18", "21"]
V_CHOICES = ["3.3", "4", "4.5", "5", "5.5", "6.5"]


class ProgramOptions(QGroupBox):
    """Program options, plus EPROM voltages. get() -> dict."""

    def __init__(self, opts: list[tuple[str, str, bool]], volts: dict | None = None, parent=None,
                 start: dict | None = None):
        """volts: minipro's own values for the chip, and the voltages the programmer allows for it
        ("vpp_choices" etc.) when minipro lists them. start: values to preselect instead
        (the app's default or what was used last time for this chip)."""
        super().__init__("Options", parent)
        lay = QVBoxLayout(self)
        self.boxes = {}
        for key, label, checked in opts:
            cb = QCheckBox(label)
            cb.setChecked(checked)
            lay.addWidget(cb)
            self.boxes[key] = cb
        self.volt = {}
        self.volt_defaults = volts or {}
        if volts is not None:
            f = QFormLayout()
            for key, label, choices in (("vpp", "VPP programming voltage", VPP_CHOICES),
                                        ("vdd", "VDD write voltage", V_CHOICES),
                                        ("vcc", "VCC verify voltage", V_CHOICES)):
                if key not in volts:          # only settings this chip actually has
                    continue
                choices = list(volts.get(key + "_choices") or choices)
                dflt = volts.get(key)
                if dflt not in choices:       # never leave a voltage selected that nobody chose
                    choices.append(dflt)
                    choices.sort(key=float)
                cb = QComboBox()
                cb.addItems([c + " V" for c in choices])
                cb.setCurrentIndex(choices.index(dflt))
                cb.setItemText(choices.index(dflt), dflt + " V (minipro default)")
                pick = (start or {}).get(key)     # a value no longer offered (e.g. an old 15.5 V) is ignored
                if pick in choices:
                    cb.setCurrentIndex(choices.index(pick))
                f.addRow(label, cb)
                self.volt[key] = (cb, choices)
            if "pulse" in volts:
                sp = QSpinBox()
                sp.setRange(1, 65535)
                sp.setSuffix(" µs")
                sp.setValue(int((start or {}).get("pulse") or volts.get("pulse", 100) or 100))
                f.addRow("Program pulse", sp)
                self.volt["pulse"] = (sp, None)
            lay.addLayout(f)

    def get(self) -> dict:
        out = {k: cb.isChecked() for k, cb in self.boxes.items()}
        for k, (w, choices) in self.volt.items():
            if choices is None:
                v = str(w.value())
            else:
                v = choices[w.currentIndex()]
            out["chosen_" + k] = v   # remembered for next time
            if v != str(self.volt_defaults.get(k, "")):
                out[k] = v           # only values that differ from minipro's are passed to it
        return out


class ConfirmWrite(QDialog):
    """Names the chip, the areas, what will be lost; lock-out warnings need a tick."""

    def __init__(self, title: str, chip: str, areas: list[tuple[str, str, bool, bool]],
                 losses: list[str], warnings: list[str], notes: list[str], action: str, parent=None,
                 options: "ProgramOptions | None" = None, extra=None):
        """areas: [(key, label, checked, enabled)]. extra: another widget, shown under the options."""
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        head = QLabel(f"<h3>{title}: {chip}</h3>")
        lay.addWidget(head)
        self.boxes = {}
        if areas:
            g = QGroupBox("Write these areas")
            gl = QVBoxLayout(g)
            for key, label, checked, enabled in areas:
                cb = QCheckBox(label)
                cb.setChecked(checked)
                cb.setEnabled(enabled)
                cb.toggled.connect(self._update)
                gl.addWidget(cb)
                self.boxes[key] = cb
            lay.addWidget(g)
        self.options = options
        if options is not None:
            lay.addWidget(options)
        if extra is not None:
            lay.addWidget(extra)
        if losses:
            lost = QLabel("<b>What will be lost</b><ul>" + "".join(f"<li>{x}</li>" for x in losses) + "</ul>")
            lost.setWordWrap(True)
            lay.addWidget(lost)
        if notes:
            n = QLabel("<ul>" + "".join(f"<li>{x}</li>" for x in notes) + "</ul>")
            n.setWordWrap(True)
            lay.addWidget(n)
        self.ack = None
        if warnings:
            w = QLabel("<b style='color:#c33'>⚠ These settings can lock the chip</b><ul>" +
                       "".join(f"<li>{x}</li>" for x in warnings) + "</ul>")
            w.setWordWrap(True)
            lay.addWidget(w)
            self.ack = QCheckBox("I understand, write these settings anyway")
            self.ack.toggled.connect(self._update)
            lay.addWidget(self.ack)
        self.bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.go = self.bb.addButton(action, QDialogButtonBox.AcceptRole)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)
        self.bb.button(QDialogButtonBox.Cancel).setDefault(True)
        self.bb.button(QDialogButtonBox.Cancel).setFocus()
        self.resize(560, self.sizeHint().height())
        self._update()

    def selected(self) -> set[str]:
        return {k for k, cb in self.boxes.items() if cb.isChecked() and cb.isEnabled()}

    def _update(self, *_):
        ok = (not self.boxes or bool(self.selected()))
        if self.ack is not None and "config" in self.selected() | ({"config"} if not self.boxes else set()):
            ok = ok and self.ack.isChecked()
        self.go.setEnabled(ok)
