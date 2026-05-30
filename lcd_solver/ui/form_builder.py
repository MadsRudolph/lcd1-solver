"""FormSpec → QWidget builder.

Each solver gets a FormSpec declaring its inputs. build_form() turns that into
a QWidget with the input fields, an options textarea, a Solve button, and a
ResultPanel wired to the solver function.
"""
from __future__ import annotations
import importlib
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QComboBox, QPushButton,
    QPlainTextEdit, QLabel,
)

from lcd_solver.match import match
from lcd_solver.types import Result, ResultKind
from lcd_solver.ui.widgets import TFInputWidget, ResultPanel
from lcd_solver.ui.examples import get_examples_for_function


FieldKind = Literal["float", "int", "str", "tf", "dropdown"]


def apply_stable_range_match(solver_function: str, raw: Any, options: list) -> list:
    """Flag options that fall inside a stable-K *range*.

    ``solve_stable_K_range`` returns a (low, high) interval, classified as PICK,
    which the point-value matcher leaves entirely unmatched. Here we re-flag each
    option by interval membership so the correct gain is highlighted (e.g. for a
    range (90, inf), an option K_P = 100 is the answer). Other solvers untouched.
    """
    if solver_function != "solve_stable_K_range":
        return options
    if not (isinstance(raw, tuple) and len(raw) == 2):
        return options
    try:
        low, high = float(raw[0]), float(raw[1])
    except (TypeError, ValueError):
        return options
    from lcd_solver.match import _parse_number
    import sympy
    for opt in options:
        try:
            val = _parse_number(opt.raw_text)
        except (ValueError, TypeError, sympy.SympifyError):
            continue
        inside = low < val < high
        opt.flag = "match" if inside else "no_match"
        opt.note = ("inside" if inside else "outside") + f" stable range ({low:g}, {high:g})"
    return options


@dataclass
class FieldSpec:
    name: str
    label: str
    kind: FieldKind
    default: Any = None
    options: list[str] | None = None
    placeholder: str = ""
    tooltip: str = ""


@dataclass
class FormSpec:
    title: str
    pattern: str
    variant: str
    fields: list[FieldSpec]
    solver_module: str         # e.g. "lcd_solver.solvers.p6_control"
    solver_function: str       # e.g. "solve_pi_lead"
    result_kind: ResultKind = ResultKind.NUMBER
    dict_match_keys: list[str] = field(default_factory=list)
    show_plot: bool = False
    explanation: str = ""


class SolverFormWidget(QWidget):
    def __init__(self, spec: FormSpec) -> None:
        super().__init__()
        self.spec = spec
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<h2>{spec.pattern} — {spec.variant}</h2>"))

        # Explanation Banner
        if spec.explanation:
            explanation_label = QLabel(spec.explanation)
            explanation_label.setWordWrap(True)
            explanation_label.setStyleSheet(
                "background-color: #f7f9fa; border-left: 4px solid #007acc; "
                "padding: 10px; color: #4b5563; font-size: 10pt; border-radius: 4px;"
            )
            layout.addWidget(explanation_label)

        # Examples Loader
        examples = get_examples_for_function(spec.solver_function)
        if examples:
            example_layout = QHBoxLayout()
            example_layout.addWidget(QLabel("<b>Load Past Exam Example:</b>"))
            self.example_combo = QComboBox()
            self.example_combo.addItem("-- select an example to populate fields --")
            for ex in examples:
                self.example_combo.addItem(ex["name"])
            self.example_combo.currentIndexChanged.connect(self._on_example_changed)
            example_layout.addWidget(self.example_combo)
            layout.addLayout(example_layout)
        else:
            self.example_combo = None

        form = QFormLayout()
        self._field_widgets: dict[str, QWidget] = {}
        self._field_rows: dict[str, tuple[QLabel, QWidget]] = {}

        for f in spec.fields:
            lbl = QLabel(f.label)
            if f.tooltip:
                lbl.setToolTip(f.tooltip)

            if f.kind == "tf":
                w = TFInputWidget(label="")
                if f.placeholder:
                    w.edit.setPlaceholderText(f.placeholder)
                if f.tooltip:
                    w.edit.setToolTip(f.tooltip)
            elif f.kind == "dropdown":
                w = QComboBox()
                w.addItems(f.options or [])
                if f.default is not None:
                    w.setCurrentText(str(f.default))
                if f.tooltip:
                    w.setToolTip(f.tooltip)
                w.currentTextChanged.connect(lambda _: self._update_field_visibility())
            else:
                w = QLineEdit()
                if f.default is not None:
                    w.setText(str(f.default))
                if f.placeholder:
                    w.setPlaceholderText(f.placeholder)
                if f.tooltip:
                    w.setToolTip(f.tooltip)

            form.addRow(lbl, w)
            self._field_widgets[f.name] = w
            self._field_rows[f.name] = (lbl, w)

        layout.addLayout(form)

        if spec.dict_match_keys:
            self.match_key_combo = QComboBox()
            self.match_key_combo.addItems(["auto"] + spec.dict_match_keys)
            row = QFormLayout()
            row.addRow("Match against key:", self.match_key_combo)
            layout.addLayout(row)
        else:
            self.match_key_combo = None

        layout.addWidget(QLabel("Options (one per line):"))
        self.options_box = QPlainTextEdit()
        self.options_box.setFixedHeight(120)
        self.options_box.setPlaceholderText("Paste option values from exam here, e.g.\n1.73\n2.0\n0.87")
        layout.addWidget(self.options_box)

        # Buttons layout
        btn_layout = QHBoxLayout()
        solve_btn = QPushButton("Solve")
        solve_btn.setStyleSheet("font-weight: bold; background-color: #007acc; color: white; padding: 6px;")
        solve_btn.clicked.connect(self._on_solve)
        btn_layout.addWidget(solve_btn)

        reset_btn = QPushButton("Reset / Clear All")
        reset_btn.setStyleSheet("padding: 6px;")
        reset_btn.clicked.connect(self._on_reset)
        btn_layout.addWidget(reset_btn)

        layout.addLayout(btn_layout)

        self.result_panel = ResultPanel(on_key_selected_callback=self._on_interactive_key_select)
        layout.addWidget(self.result_panel)

        # Run initial field visibility update
        self._update_field_visibility()

    def _on_interactive_key_select(self, key_name: str) -> None:
        if self.match_key_combo:
            index = self.match_key_combo.findText(key_name)
            if index >= 0:
                self.match_key_combo.setCurrentIndex(index)
                self._on_solve()

    def _update_field_visibility(self) -> None:
        if self.spec.solver_function == "solve_pi_lead":
            unknown = self._field_widgets["unknown"].currentText()
            for name, (lbl, w) in self._field_rows.items():
                if name == "unknown":
                    continue
                if unknown == "alpha":
                    visible = (name in ["omega_c", "tau_d", "gamma_M_deg", "phi_G_deg", "N_i"])
                elif unknown == "Ni":
                    visible = (name in ["omega_c", "tau_d", "gamma_M_deg", "phi_G_deg", "alpha"])
                elif unknown == "KP":
                    visible = (name in ["G", "gamma_M_deg", "alpha", "N_i"])
                elif unknown == "beta":
                    visible = (name in ["gamma_M_deg", "phi_G_deg", "alpha", "N_i"])
                elif unknown == "design":
                    visible = (name in ["G", "omega_c", "gamma_M_deg", "N_i"])
                else:
                    visible = True
                lbl.setVisible(visible)
                w.setVisible(visible)

        elif self.spec.solver_function == "solve_nested_ess":
            arch = self._field_widgets["architecture"].currentText()
            for name, (lbl, w) in self._field_rows.items():
                if name == "architecture":
                    continue
                if arch == "two_KP_same":
                    visible = (name in ["G0", "ess_target"])
                elif arch == "nested_K1_K2":
                    visible = (name in ["eps1", "eps2", "G2_0"])
                else:
                    visible = True
                lbl.setVisible(visible)
                w.setVisible(visible)

    def _on_example_changed(self, index: int) -> None:
        if index <= 0 or not self.example_combo:
            return
        examples = get_examples_for_function(self.spec.solver_function)
        ex = examples[index - 1]

        # Populate fields
        for name, value in ex["inputs"].items():
            if name in self._field_widgets:
                w = self._field_widgets[name]
                fspec = next((f for f in self.spec.fields if f.name == name), None)
                if fspec and fspec.kind == "tf":
                    w.edit.setText(str(value))
                elif isinstance(w, QComboBox):
                    w.setCurrentText(str(value))
                else:
                    w.setText(str(value))

        # Populate options
        if "options" in ex:
            self.options_box.setPlainText(ex["options"])

        # Update visibility
        self._update_field_visibility()

        # Clear result panel
        self.result_panel.display("—", [], [], raw_value=None, match_key=None)

    def _on_reset(self) -> None:
        if hasattr(self, "example_combo") and self.example_combo:
            self.example_combo.blockSignals(True)
            self.example_combo.setCurrentIndex(0)
            self.example_combo.blockSignals(False)

        for f in self.spec.fields:
            w = self._field_widgets[f.name]
            if f.kind == "tf":
                w.edit.clear()
            elif f.kind == "dropdown":
                if f.default is not None:
                    w.setCurrentText(str(f.default))
                else:
                    w.setCurrentIndex(0)
            else:
                if f.default is not None:
                    w.setText(str(f.default))
                else:
                    w.clear()

        if self.match_key_combo:
            self.match_key_combo.setCurrentIndex(0)

        self.options_box.clear()
        self.result_panel.display("—", [], [], raw_value=None, match_key=None)
        self._update_field_visibility()

    def _gather_inputs(self) -> dict[str, Any]:
        import ast
        kwargs: dict[str, Any] = {}
        for f in self.spec.fields:
            w = self._field_widgets[f.name]
            # Skip fields hidden by the current mode (e.g. tau_d in KP-mode):
            # they're irrelevant to this solver call and would be passed as
            # unexpected keyword arguments.
            if not w.isVisibleTo(self):
                continue
            if f.kind == "tf":
                txt = w.edit.text().strip() if hasattr(w, "edit") else w.text().strip()
                kwargs[f.name] = None if not txt else w.get_tf()
            elif f.kind == "dropdown":
                kwargs[f.name] = w.currentText()
            elif f.kind == "int":
                txt = w.text().strip()
                kwargs[f.name] = None if not txt else int(txt)
            elif f.kind == "float":
                txt = w.text().strip()
                kwargs[f.name] = None if not txt else float(txt)
            else:  # str — try Python-literal first for lists/tuples/etc.
                txt = w.text().strip() if hasattr(w, "text") else ""
                if not txt:
                    kwargs[f.name] = None
                else:
                    try:
                        kwargs[f.name] = ast.literal_eval(txt)
                    except (ValueError, SyntaxError):
                        kwargs[f.name] = txt
        # Strip None entries: solver kwargs use missing-means-default
        return {k: v for k, v in kwargs.items() if v is not None}

    def _call_solver(self, kwargs: dict[str, Any]):
        mod = importlib.import_module(self.spec.solver_module)
        fn: Callable = getattr(mod, self.spec.solver_function)
        return fn(**kwargs)

    @staticmethod
    def _solve_pi_lead_design(kwargs: dict[str, Any]) -> dict[str, float]:
        """Full PI-Lead design at a *given* crossover frequency.

        With G and omega_c known, phi_G = angle(G(j*omega_c)) is computed directly
        (no Bode read-off), then the phase budget gives alpha, and finally
        K_P = 1/|G*C_PI*C_Lead(j*omega_c)|.
        """
        import math
        import numpy as np
        import control
        from lcd_solver.solvers.p6_control import _phi_PI, _plant_phase_deg

        missing = [k for k in ("G", "omega_c", "gamma_M_deg", "N_i") if k not in kwargs]
        if missing:
            raise ValueError("Design mode needs G, omega_c, gamma_M and N_i.")
        G = kwargs["G"]
        wc = float(kwargs["omega_c"])
        gamma_M = float(kwargs["gamma_M_deg"])
        Ni = float(kwargs["N_i"])

        # Unwrapped plant phase swept up to omega_c, sampled at the end.
        omegas = np.logspace(-3, math.log10(wc), 200_000)
        _, phases = _plant_phase_deg(G, omegas)
        phi_G = float(phases[-1])

        phi_lead_req = -180 + gamma_M - phi_G - _phi_PI(Ni)
        s = math.sin(math.radians(phi_lead_req))
        alpha = (1 - s) / (1 + s)
        tau_i = Ni / wc
        tau_d = 1.0 / (wc * math.sqrt(alpha))

        s_tf = control.tf("s")
        C_PI = (tau_i * s_tf + 1) / (tau_i * s_tf)
        C_d = (tau_d * s_tf + 1) / (alpha * tau_d * s_tf + 1)
        L = G * C_PI * C_d
        H = complex(np.squeeze(np.asarray(control.evalfr(L, 1j * wc))))
        K_P = float(1.0 / abs(H))
        return {"alpha": alpha, "tau_d": tau_d, "tau_i": tau_i,
                "K_P": K_P, "phi_G_deg": phi_G, "omega_c": wc}

    @staticmethod
    def _solve_lag_beta(kwargs: dict[str, Any]) -> dict[str, float]:
        """Lag-part beta from the Lead-Lag phase budget.

            -180 + gamma_M = phi_G + phi_Lead + phi_Lag
            phi_Lead = asin((1-alpha)/(1+alpha))
            phi_Lag  = arctan(N_i*(1-beta)/(1+beta*N_i**2))
        """
        import math
        missing = [k for k in ("gamma_M_deg", "phi_G_deg", "alpha", "N_i") if k not in kwargs]
        if missing:
            raise ValueError(
                "Lag-beta needs alpha, N_i, gamma_M and phi_G "
                "(read phi_G off the Bode plot at the crossover frequency).")
        gamma_M = float(kwargs["gamma_M_deg"])
        phi_G = float(kwargs["phi_G_deg"])
        alpha = float(kwargs["alpha"])
        Ni = float(kwargs["N_i"])
        phi_lead = math.degrees(math.asin((1 - alpha) / (1 + alpha)))
        phi_lag_deg = -180 + gamma_M - phi_G - phi_lead
        t = math.tan(math.radians(phi_lag_deg))
        beta = (Ni - t) / (Ni * (Ni * t + 1))
        return {"beta": beta}

    def _on_solve(self) -> None:
        try:
            kwargs = self._gather_inputs()

            # Lag-part beta of a P-Lead-Lag controller (not in the locked solver):
            # phi_L = -180 + gamma_M - phi_G - phi_Lead, then beta from
            # tan(phi_L) = N_i*(1-beta)/(1+beta*N_i**2).
            if self.spec.solver_function == "solve_pi_lead" and kwargs.get("unknown") == "design":
                raw = self._solve_pi_lead_design(kwargs)
            elif self.spec.solver_function == "solve_pi_lead" and kwargs.get("unknown") == "beta":
                raw = self._solve_lag_beta(kwargs)
            # Handle Lead-only magnitude contribution case (avoids NoneType error if phase budget is incomplete)
            elif self.spec.solver_function == "solve_pi_lead" and kwargs.get("unknown") == "alpha" and "phi_G_deg" not in kwargs:
                if "tau_d" in kwargs and "omega_c" in kwargs:
                    try:
                        td_val = float(kwargs["tau_d"])
                        wc_val = float(kwargs["omega_c"])
                        raw = 1.0 / (td_val * wc_val) ** 2
                    except Exception as e:
                        self.result_panel.display(f"Error: {e}", [], [])
                        return
                else:
                    self.result_panel.display("Error: Please provide φ_G and γ_M to solve the phase budget, or both τ_d and ω_c for Lead-only magnitude.", [], [])
                    return
            else:
                raw = self._call_solver(kwargs)

            # Coerce solve_pi_lead float result to a dictionary containing derived metrics (like M_D, M_D_dB)
            if self.spec.solver_function == "solve_pi_lead":
                import math
                unknown = kwargs.get("unknown")
                if unknown == "alpha":
                    alpha_val = float(raw)
                    md_val = 1.0 / math.sqrt(alpha_val) if alpha_val > 0 else 0.0
                    md_db = 20.0 * math.log10(md_val) if md_val > 0 else 0.0
                    raw = {
                        "alpha": alpha_val,
                        "M_D": md_val,
                        "M_D_dB": md_db
                    }
                elif unknown == "Ni":
                    raw = {
                        "N_i": float(raw)
                    }
                elif unknown == "KP":
                    raw = {
                        "K_P": float(raw)
                    }
        except Exception as e:
            self.result_panel.display(f"Error: {e}", [], [])
            return

        # Solvers that show a plot return (value, matplotlib_figure)
        plot_fig = None
        if self.spec.show_plot and isinstance(raw, tuple) and len(raw) == 2:
            raw, plot_fig = raw

        # Build the value-text first so it's visible even if matching fails
        if self.spec.result_kind == ResultKind.NUMBER:
            value_text = f"{float(raw):.6g}"
        elif self.spec.result_kind == ResultKind.DICT:
            value_text = ", ".join(f"{k} = {v:.6g}" for k, v in raw.items())
        elif self.spec.result_kind == ResultKind.PICK:
            if isinstance(raw, tuple):
                value_text = f"({', '.join(f'{x:.6g}' if isinstance(x, float) else str(x) for x in raw)})"
            elif isinstance(raw, dict):
                value_text = raw.get("formula_latex") or str(raw)
            else:
                value_text = str(raw)
        else:  # TF
            value_text = str(raw)

        result = Result(value=raw, kind=self.spec.result_kind, plot_data=plot_fig)
        match_key = self.match_key_combo.currentText() if self.match_key_combo else None
        try:
            options = match(result, self.options_box.toPlainText(), match_key=match_key)
        except KeyError as e:
            available = list(raw.keys()) if isinstance(raw, dict) else "<not a dict>"
            self.result_panel.display(
                f"{value_text}   —   match-key {e} not in result; available: {available}",
                [], [],
            )
            return
        except Exception as e:
            self.result_panel.display(f"{value_text}   —   match error: {e}", [], [])
            return

        options = apply_stable_range_match(self.spec.solver_function, raw, options)
        self.result_panel.display(value_text, options, [], raw_value=raw, match_key=match_key)


def build_form(spec: FormSpec) -> SolverFormWidget:
    return SolverFormWidget(spec)
