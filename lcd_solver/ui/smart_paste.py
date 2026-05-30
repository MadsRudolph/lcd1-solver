"""Smart Paste tab: offline question parser and router.

Detects transfer functions, spec constraints, and options from pasted text
using deterministic regex and keyword matching. Automatically populates the
target form and navigates to it.
"""
from __future__ import annotations
import re
from typing import Any

import sympy
from sympy.parsing.sympy_parser import (
    parse_expr, standard_transformations,
    implicit_multiplication_application, convert_xor,
)

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit,
    QMessageBox, QGroupBox,
)
from PyQt6.QtCore import Qt

_S = sympy.Symbol("s")
_TF_TRANSFORMS = standard_transformations + (
    implicit_multiplication_application, convert_xor,
)
# Characters that may legitimately appear inside a transfer-function expression
# pasted from an exam (variable s, gain symbols K/P, imaginary j, operators).
_TF_CHARS = set("0123456789sKPj.+-*/()^ \t")
# All the unicode dash/minus variants a PDF copy-paste can produce.
_DASHES = {"−": "-", "–": "-", "—": "-", "‐": "-",
           "‑": "-", "‒": "-", "―": "-", "⁃": "-"}


class SmartPasteWidget(QWidget):
    def __init__(self, main_window: Any) -> None:
        super().__init__()
        self.main_window = main_window

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>★ Smart Paste (Offline Exam Question Parser)</h2>"))

        explanation = QLabel(
            "Paste a full exam question including the prompt and multiple-choice options below. "
            "The tool will use deterministic parsing to identify the correct solver form, pre-fill all "
            "detected parameters and options, and jump directly to that form for you."
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet(
            "background-color: #eef2f7; border-left: 4px solid #007acc; "
            "padding: 10px; color: #334155; font-size: 10pt; border-radius: 4px;"
        )
        layout.addWidget(explanation)

        layout.addWidget(QLabel("<b>Paste Exam Question text here:</b>"))
        self.input_area = QPlainTextEdit()
        self.input_area.setPlaceholderText(
            "Example:\n"
            "Closed-loop TF is K / (s**2 + 2*s + K). Step response shows 17% overshoot. Find omega_d.\n"
            "Options:\n"
            "0.87\n"
            "1.0\n"
            "1.73\n"
            "2.0 rad/s"
        )
        layout.addWidget(self.input_area)

        # Buttons
        btn_layout = QHBoxLayout()
        parse_btn = QPushButton("Parse Question & Jump to Form")
        parse_btn.setStyleSheet("font-weight: bold; background-color: #007acc; color: white; padding: 8px;")
        parse_btn.clicked.connect(self._on_parse)
        btn_layout.addWidget(parse_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setStyleSheet("padding: 8px;")
        clear_btn.clicked.connect(self.input_area.clear)
        btn_layout.addWidget(clear_btn)

        layout.addLayout(btn_layout)

    def _on_parse(self) -> None:
        text = self.input_area.toPlainText().strip()
        if not text:
            QMessageBox.warning(self, "Empty input", "Please paste some question text first.")
            return

        routing = self.parse_question(text)
        if not routing or not routing.get("solver_function"):
            QMessageBox.information(
                self, "Parsing Unsuccessful",
                "Could not automatically match this question to a specific pattern.\n"
                "Please select the correct solver manually from the sidebar."
            )
            return

        func_name = routing["solver_function"]
        inputs = routing["inputs"]
        options = routing["options"]

        # Find and navigate to the target form in the main window
        found = False
        for i in range(self.main_window.sidebar.topLevelItemCount()):
            parent = self.main_window.sidebar.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                widget = child.data(0, Qt.ItemDataRole.UserRole)
                if widget and hasattr(widget, "spec") and widget.spec.solver_function == func_name:
                    # Clear the form first
                    widget._on_reset()

                    # Pre-fill inputs
                    for k, v in inputs.items():
                        if k in widget._field_widgets:
                            w = widget._field_widgets[k]
                            # Check field spec
                            fspec = next((f for f in widget.spec.fields if f.name == k), None)
                            if fspec and fspec.kind == "tf":
                                w.edit.setText(str(v))
                            elif hasattr(w, "setCurrentText"):
                                w.setCurrentText(str(v))
                            else:
                                w.setText(str(v))

                    # Pre-fill options
                    if options:
                        widget.options_box.setPlainText(options)

                    # Pre-select the metric to match against, when known.
                    mk = routing.get("match_key")
                    if mk and getattr(widget, "match_key_combo", None):
                        idx = widget.match_key_combo.findText(mk)
                        if idx >= 0:
                            widget.match_key_combo.setCurrentIndex(idx)

                    # Update visibility
                    widget._update_field_visibility()

                    # Switch current tree item and widget view
                    self.main_window.sidebar.setCurrentItem(child)
                    self.main_window.content.setCurrentWidget(widget)
                    found = True
                    break
            if found:
                break

        if found:
            QMessageBox.information(
                self, "Parse & Route Successful",
                f"Automatically matched to form: '{parent.text(0)} — {child.text(0)}'!\n"
                f"Populated {len(inputs)} fields and {len(options.splitlines())} options. Ready to solve!"
            )
        else:
            QMessageBox.warning(
                self, "Form Not Found",
                f"Matched to solver '{func_name}', but could not locate that form in the UI."
            )

    def parse_question(self, text: str) -> dict[str, Any] | None:
        """Deterministic parser that extracts TF, specifications, and options.

        Routing is ordered most-specific first. Real exam questions are pasted
        straight out of a PDF, so the text arrives with flattened superscripts
        (``s3`` for ``s**3``), unicode minus signs, and transfer functions split
        across several lines — all normalised here before matching.
        """
        text = self._normalize_dashes(text)
        low = text.lower()
        options = self._extract_options(text)

        # 1. ODE -> TF (P1)
        if (re.search(r"\bodes?\b", low) or "differential equation" in low
                or re.search(r"\by\s*\(\d+\)\s*\(t\)", low)
                or re.search(r"[̈̇]y|y['′]{1,3}", text)):
            return {"solver_function": "solve_ode_to_tf", "inputs": {}, "options": options}

        # 2. State-space -> TF (P1)
        if "state matrix" in low or "state-space" in low or "state space" in low:
            return {"solver_function": "solve_state_space_to_tf", "inputs": {}, "options": options}

        # 3. Feedforward formula (P7) — most specific, before block/PI-Lead.
        if ("feedforward" in low or "feed-forward" in low or "feed forward" in low
                or "proper-fast" in low or re.search(r"\bf_?d\s*\(s\)", low)):
            n_lags = self._extract_number(text, r"\b(\d+)\s+(?:first-order\s+lags|lags)")
            inputs = {"n_lags": int(n_lags)} if n_lags else {}
            return {"solver_function": "pick_feedforward_form", "inputs": inputs, "options": options}

        # 4. PI-Lead / Lead design (P6)
        if ("pi-lead" in low or "pi lead" in low or "p-lead" in low or "lead part" in low
                or "lead controller" in low or "lead-lag" in low or "phase budget" in low
                or re.search(r"\bc_?d\s*\(s\)", low)
                or ("lead" in low and ("crossover" in low or "α" in text or "alpha" in low))):
            inputs = self._extract_pi_lead(text)
            routing = {"solver_function": "solve_pi_lead", "inputs": inputs, "options": options}
            mk = {"beta": "beta", "KP": "K_P", "Ni": "N_i"}.get(inputs.get("unknown"))
            if mk is None and "magnitude" in low and "lead" in low:
                mk = "M_D"
            if mk:
                routing["match_key"] = mk
            return routing

        # 5. Proportional controller for a target phase margin (P6)
        has_pm = bool(re.search(r"phase margin", low) or re.search(r"\bpm\b", low)
                      or "gamma_m" in low or "γ" in text)
        wants_gain = bool(re.search(r"\bgain\s+k", low) or re.search(r"\bk_?p\b", low)
                          or "proportional" in low or re.search(r"\bp[- ]controller", low))
        if has_pm and wants_gain:
            plant = self._extract_tf(text)
            pm = self._extract_target_pm(text)
            inputs: dict[str, Any] = {}
            if plant:
                inputs["G"] = plant
            if pm is not None:
                inputs["target_PM_deg"] = pm
            return {"solver_function": "solve_P_for_PM", "inputs": inputs,
                    "options": options, "match_key": "K_P"}

        # 6. Closed-loop stable-K range (P3)
        if (re.search(r"stable\s+for", low) or "range of k" in low
                or re.search(r"values\s+of\s+k\b[^.]*\bstable", low)
                or re.search(r"\bstable\b[^.]*\bvalues\s+of\s+k", low)
                or (("closed loop" in low or "closed-loop" in low) and "stable" in low
                    and "overshoot" not in low)):
            plant = self._extract_tf(text)
            if plant:
                return {"solver_function": "solve_stable_K_range",
                        "inputs": {"G": plant}, "options": options}

        # 7. Generic loop margins (P3)
        if "margin" in low and ("gain crossover" in low or "phase crossover" in low
                                or re.search(r"\b(?:gm|pm)\b", low)):
            plant = self._extract_tf(text)
            return {"solver_function": "solve_margins",
                    "inputs": {"G": plant} if plant else {}, "options": options}

        # 8. Bode composition (P2)
        if "bode" in low and ("slope" in low or "corners" in low):
            return {"solver_function": "compose_tf_from_bode", "inputs": {}, "options": options}

        # 9. Nested steady state (P7)
        if "nested" in low or "inner loop" in low or "outer loop" in low or "two_kp_same" in low:
            return {"solver_function": "solve_nested_ess", "inputs": {}, "options": options}

        # 10. Block reduction (P1)
        if "block diagram" in low or "dsl" in low or "feedback(" in low:
            return {"solver_function": "reduce_block_diagram", "inputs": {}, "options": options}

        # 11. Closed-loop 2nd order (P4)
        if ("overshoot" in low or "damping ratio" in low or "damping factor" in low
                or "damped frequency" in low or "omega_d" in low or "omega_n" in low
                or "natural frequency" in low or "second order" in low or "second-order" in low
                or re.search(r"\bt_?p\b", low) or "settling" in low or "peak time" in low):
            cl_tf = self._extract_tf(text) or "K / (s**2 + 2*s + K)"
            inputs = {"closed_loop_str": cl_tf}
            spec = self._extract_2nd_order_spec(text)
            if spec:
                inputs.update(spec)
            routing = {"solver_function": "solve_closed_loop_2nd_order",
                       "inputs": inputs, "options": options}
            mk = self._asked_metric(low)
            if mk:
                routing["match_key"] = mk
            return routing

        # 12. Steady-state error (P5)
        if ("steady-state error" in low or "steady state error" in low
                or "system type" in low or re.search(r"\be_?ss\b", low)):
            plant = self._extract_tf(text)
            if plant:
                # A P-controller gain K_P scales the open-loop position constant,
                # so fold it into the plant: ess_step = 1/(1 + K_P*G(0)). Without
                # this the table reports the bare-plant ess (K_P = 1).
                gain = self._extract_p_gain(text)
                g_in = f"{gain:g}*({plant})" if gain not in (None, 1.0) else plant
                routing = {"solver_function": "solve_ess_table",
                           "inputs": {"G": g_in}, "options": options}
                if "step" in low and "ramp" not in low and "parabol" not in low:
                    routing["match_key"] = "ess_step"
                return routing
            inputs = self._extract_ess_inputs(text)
            return {"solver_function": "solve_KP_from_ess", "inputs": inputs, "options": options}

        # 13. Fallback: any TF present -> margins
        plant = self._extract_tf(text)
        if plant:
            return {"solver_function": "solve_margins",
                    "inputs": {"G": plant}, "options": options}

        return None

    # ----- extraction helpers --------------------------------------------

    @staticmethod
    def _normalize_dashes(text: str) -> str:
        for bad, good in _DASHES.items():
            text = text.replace(bad, good)
        return text

    def _extract_pi_lead(self, text: str) -> dict[str, Any]:
        wc = self._extract_number(text, r"\b(?:omega_c|ω_?c|w_?c)\b\s*=\s*(\d+(?:\.\d+)?)")
        if wc is None:
            wc = self._extract_number(
                text, r"\|G(?:ol)?\(\s*(?:j\s*\*?\s*)?(\d+(?:\.\d+)?)(?:\s*\*?\s*j)?\s*\)\|\s*=\s*1")
        if wc is None:
            wc = self._extract_number(
                text, r"crossover\s+frequency\b\D{0,18}?(\d+(?:\.\d+)?)\s*rad")
        # Only treat a numeric time constant as the Lead tau_d when it appears in
        # the Lead doublet (tau*s + 1)/(alpha*tau*s + 1) — the same coefficient
        # repeating after alpha. This avoids grabbing a *plant* pole time constant
        # such as the 0.25 in G(s) = 900/((0.25s+1)(...)).
        td = self._extract_number(
            text,
            r"(\d+(?:\.\d+)?)\s*\*?\s*s\s*\+\s*1\s*\)?\s*/\s*\(?\s*"
            r"(?:α|alpha|a)\s*\*?\s*\1\s*\*?\s*s")
        pm = self._extract_number(text, r"\b(?:gamma_m|γ_?m)\b\s*=\s*(\d+(?:\.\d+)?)")
        if pm is None:
            pm = self._extract_target_pm(text)
        phi_g = self._extract_number(text, r"\b(?:phi_g|φ_?g)\b\s*=\s*(-?\d+(?:\.\d+)?)")
        inputs: dict[str, Any] = {}
        unknown = self._pi_lead_unknown(text)
        if unknown:
            inputs["unknown"] = unknown
        if wc is not None:
            inputs["omega_c"] = str(wc)
        if td is not None:
            inputs["tau_d"] = str(td)
        if pm is not None:
            inputs["gamma_M_deg"] = pm
        if phi_g is not None:
            inputs["phi_G_deg"] = str(phi_g)
        # A *stated* alpha / N_i are inputs when they are not the unknown, e.g.
        # the Lag-beta (alpha given) and KP modes. In alpha/design modes alpha is
        # the output, so don't grab an option distractor as an input.
        if unknown not in ("alpha", "design"):
            alpha = self._extract_number(text, r"(?:α|alpha)\s*=\s*(\d+(?:\.\d+)?)")
            if alpha is not None:
                inputs["alpha"] = str(alpha)
        ni = self._extract_number(text, r"\bN_?i\b\s*=\s*(?:[^=\n]*=\s*)?(\d+(?:\.\d+)?)")
        if ni is not None:
            inputs["N_i"] = ni
        if unknown in ("KP", "design"):
            plant = self._extract_tf(text)
            if plant:
                inputs["G"] = plant
        return inputs

    @staticmethod
    def _pi_lead_unknown(text: str) -> str | None:
        """Which PI-Lead/Lead-Lag parameter the question asks for."""
        low = text.lower()
        if (re.search(r"parameter\s*(?:β|beta)", low) or re.search(r"value of\s*(?:β|beta)", low)
                or re.search(r"(?:β|beta)\s+of the lag", low)
                or ("lag" in low and re.search(r"\b(?:β|beta)\b", low))):
            return "beta"
        # Asks for alpha AND KP together -> full design.
        if (re.search(r"(?:α|alpha)\s+and\s+k_?p", low)
                or re.search(r"k_?p\s+and\s+(?:α|alpha)", low)):
            return "design"
        if (re.search(r"proportional gain\s*k_?p", low)
                or re.search(r"\bk_?p\b[^.\n]*\bis\b", low)
                or re.search(r"gain\s*k_?p\b", low)):
            return "KP"
        if re.search(r"value of\s*n_?i", low) or re.search(r"\bn_?i\b\s*\?", low):
            return "Ni"
        return None

    def _extract_target_pm(self, text: str) -> float | None:
        for pat in (
            r"\b(?:pm|phase margin|gamma_m|γ_?m)\b[^0-9\-]{0,12}=\s*(\d+(?:\.\d+)?)",
            r"phase margin\b[^0-9\-]{0,12}(\d+(?:\.\d+)?)\s*(?:deg|degrees|°)",
            r"\b(?:pm|gamma_m|γ_?m)\b\s*=\s*(\d+(?:\.\d+)?)",
            r"phase margin\b[^0-9\-]{0,20}(\d+(?:\.\d+)?)",
        ):
            v = self._extract_number(text, pat)
            if v is not None:
                return v
        return None

    @staticmethod
    def _asked_metric(low: str) -> str | None:
        """Which second-order metric the question asks for (for option matching)."""
        if "damped frequency" in low or re.search(r"\b(?:w_?d|omega_?d)\b", low):
            return "omega_d"
        if "natural frequency" in low or re.search(r"\b(?:w_?n|omega_?n)\b", low):
            return "omega_n"
        if re.search(r"\bgain\s+k\b", low) or re.search(r"value[^.]*\bof\s+k\b", low):
            return "K"
        if "damping" in low or "zeta" in low or "ζ" in low:
            return "zeta"
        if "peak time" in low or re.search(r"\bt_?p\b", low):
            return "t_p"
        if "settling" in low:
            return "t_s_2pct"
        if "rise time" in low:
            return "t_r"
        if "bandwidth" in low or "omega_bw" in low:
            return "omega_BW"
        if "overshoot" in low or re.search(r"\bm_?p\b", low):
            return "Mp"
        return None

    def _extract_p_gain(self, text: str) -> float | None:
        """Numeric P-controller gain K_P stated in the prose (not in options)."""
        for pat in (
            r"P-?\s*controller\s+with\s+(?:a\s+)?(?:gain\s+)?K_?P?\s*=\s*(\d+(?:\.\d+)?)",
            r"K_?P\s*=\s*(\d+(?:\.\d+)?)\s+is\s+applied",
            r"(?:gain|controller)\s+K_?P?\s*=\s*(\d+(?:\.\d+)?)",
        ):
            v = self._extract_number(text, pat)
            if v is not None:
                return v
        return None

    def _extract_ess_inputs(self, text: str) -> dict[str, Any]:
        inputs: dict[str, Any] = {}
        ess = self._extract_number(text, r"\be_?ss?\b\s*(?:=|is|of)?\s*(\d*\.\d+|\d+)")
        if ess is not None:
            inputs["ess_target"] = ess
        m = re.search(r"G\s*\(\s*0\s*\)\s*=\s*(-?\d+(?:\.\d+)?)\s*(dB)?", text, re.I)
        if m:
            inputs["G0"] = float(m.group(1))
            inputs["G0_unit"] = "dB" if m.group(2) else "linear"
        return inputs

    def _extract_2nd_order_spec(self, text: str) -> dict[str, Any]:
        overshoot = self._extract_number(text, r"(\d+(?:\.\d+)?)\s*%\s*overshoot")
        if overshoot is None:
            overshoot = self._extract_number(text, r"overshoot\D*(\d+(?:\.\d+)?)\s*%")
        if overshoot is None:
            overshoot = self._extract_number(text, r"\b(?:m_?p)\b\s*=\s*(\d+(?:\.\d+)?)")
        if overshoot is not None:
            val = float(overshoot) / 100.0 if float(overshoot) > 1.0 else float(overshoot)
            return {"given_kind": "Mp", "given_value": val}
        zeta = self._extract_number(text, r"\b(?:zeta|ζ|damping (?:ratio|factor))\b\D*(\d+(?:\.\d+)?)")
        if zeta is not None:
            return {"given_kind": "zeta", "given_value": float(zeta)}
        return {}

    # ----- transfer-function extraction ----------------------------------

    _TF_LABEL = r"(?:G_?ol|G|L|P|H|T)\s*\(\s*s\s*\)"

    def _extract_tf(self, text: str) -> str | None:
        """Find and canonicalise a transfer function from pasted exam text.

        Handles both inline ``G(s) = 12/((s+2)(s+3))`` and the multi-line PDF
        form where the numerator and denominator land on their own lines:

            G(s) =
            120
            s3 + 43s2 + 120s
        """
        text = self._normalize_dashes(text)
        lines = text.splitlines()

        # Inline: label = <expr on the same line>. Use [ \t]* (not \s*) after '='
        # so we don't accidentally swallow a newline into a multi-line TF.
        m = re.search(self._TF_LABEL + r"\s*=[ \t]*(\S[^\n]*)", text, re.I)
        if m:
            tf = self._finalize_tf(self._take_expr(m.group(1)))
            if tf:
                return tf

        # Multi-line: label '=' at end of a line, expression on following lines.
        for i, ln in enumerate(lines):
            if re.search(self._TF_LABEL + r"\s*=\s*$", ln.strip(), re.I):
                math_lines = []
                for nxt in lines[i + 1:]:
                    s = nxt.strip()
                    if not s:
                        continue
                    if self._looks_like_math(s):
                        math_lines.append(s)
                        if len(math_lines) >= 2:
                            break
                    else:
                        break
                if len(math_lines) >= 2:
                    tf = self._finalize_tf(f"({math_lines[0]})/({math_lines[1]})")
                    if tf:
                        return tf
                if len(math_lines) == 1:
                    tf = self._finalize_tf(math_lines[0])
                    if tf:
                        return tf

        # Generic fraction anywhere, e.g. "120 / (s**3 + ...)".
        m = re.search(r"([A-Za-z0-9_]+\s*/\s*\([^\n]+\))", text)
        if m:
            tf = self._finalize_tf(self._take_expr(m.group(1)))
            if tf:
                return tf
        return None

    @staticmethod
    def _take_expr(s: str) -> str:
        """Take the leading run of transfer-function characters, dropping prose."""
        out = []
        for ch in s.strip():
            if ch in _TF_CHARS:
                out.append(ch)
            else:
                break
        return "".join(out).strip(" .\t")

    @staticmethod
    def _looks_like_math(s: str) -> bool:
        if not re.fullmatch(r"[\s0-9sKPj.+\-*/()^]+", s):
            return False
        return bool(re.search(r"\d", s) or "s" in s)

    @staticmethod
    def _split_flattened_fraction(cand: str) -> str:
        """Rebuild a fraction whose bar collapsed to a space on PDF copy-paste.

        A copied fraction ``N / D`` often loses the '/', arriving as ``N D``.
        Three shapes cover the exams (only when there's no explicit '/'):
          (a) factored numerator:  ``...)  (...``   e.g. 0.7(s+0.5) (5s+1)(s2+...)
          (b) constant numerator:  ``600 (s+0.1)(s+20)...``
          (c) polynomial restart:  ``120 s3 + 43s2 + 120s`` / ``s+1 s2 + 43s - 90``
        """
        if "/" in cand:
            return cand
        m = re.search(r"\)\s+\(", cand)              # (a)
        if m:
            num, den = cand[:m.start() + 1].strip(), cand[m.end() - 1:].strip()
        elif re.match(r"^\d+(?:\.\d+)?\s+\(", cand):  # (b)
            m = re.match(r"^(\d+(?:\.\d+)?)\s+(\(.+)$", cand)
            num, den = m.group(1), m.group(2)
        else:                                          # (c)
            m = re.search(r"\s+(s(?:[2-9]|\*\*|\^))", cand)
            if not (m and m.start() > 0):
                return cand
            num, den = cand[:m.start()].strip(), cand[m.start():].strip()
        return f"({num})/({den})" if (num and den) else cand

    def _finalize_tf(self, cand: str) -> str | None:
        """Strip a leading proportional gain, normalise notation, canonicalise."""
        cand = cand.strip().strip(".").strip()
        if not cand:
            return None
        # Drop a leading controller gain factor: "K/(...)" -> "1/(...)", "K*..." -> "...".
        cand = re.sub(r"^\s*K_?[Pp]?\s*\*?\s*/", "1/", cand)
        cand = re.sub(r"^\s*K_?[Pp]?\s*\*\s*", "", cand)
        cand = self._split_flattened_fraction(cand)
        # Flattened superscripts: s3 -> s**3 (digit must hug the s).
        cand = re.sub(r"(?<![A-Za-z_])s(\d+)", r"s**\1", cand)
        try:
            expr = parse_expr(cand, local_dict={"s": _S}, transformations=_TF_TRANSFORMS)
        except (SyntaxError, TypeError, ValueError, sympy.SympifyError):
            return None
        if expr.free_symbols - {_S}:
            # Still carries K or another symbol — not a clean plant; let the
            # caller fall back to its default.
            return None
        return str(expr)

    def _extract_options(self, text: str) -> str:
        """Pull multiple-choice option *values* as matcher-ready bare numbers.

        The matcher sympifies each line, so we emit just the number (keeping a
        ``dB`` suffix, which it understands) and drop ``rad/s`` / ``°`` / ``%``.
        """
        text = self._normalize_dashes(text)
        # Strategy 1: inline labels on one line, "a) .. b) .." or "1. .. 2. ..".
        inline = re.findall(
            r"(?:(?<=\s)|^)([a-eA-E1-9])[)\.\:]\s+(.*?)(?=(?:\s+[a-eA-E1-9][)\.\:]\s)|$)", text)
        vals = [v for _, body in inline if (v := self._value_from(body))]
        if len(vals) >= 3:
            return "\n".join(vals)

        # Strategy 2: one option per line, labelled (a) / 1.) or a bare value line.
        vals = []
        for ln in text.splitlines():
            s = ln.strip()
            if not s or re.match(r"(?i)^(options|facit|answer|figure|page|solution|correct|wrong)\b", s):
                continue
            m = re.match(r"^[\(\[]?([a-eA-E1-9])[)\.\:\-]\s*(.+)$", s)
            if m:
                v = self._value_from(m.group(2))
                if v:
                    vals.append(v)
                continue
            if len(s) <= 26 and re.match(
                    r"(?i)^[a-z_]{0,8}\s*[=≈]?\s*-?\d+(?:\.\d+)?\s*(?:db|rad/s|deg|°|%)?$", s):
                v = self._value_from(s)
                if v:
                    vals.append(v)
        return "\n".join(vals)

    @staticmethod
    def _value_from(body: str) -> str | None:
        """Extract a bare numeric value (optionally with dB) from one option body."""
        body = re.split(r"\s\((?=[A-Za-z])", body)[0]
        body = re.split(r"(?i)\b(?:correct|wrong|false|true)\b", body)[0]
        m = re.search(r"(-?\d+(?:\.\d+)?)\s*(dB)?", body, re.I)
        if not m:
            return None
        return m.group(1) + (" dB" if m.group(2) else "")

    def _extract_number(self, text: str, pattern: str) -> float | None:
        m = re.search(pattern, text, re.I)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
        return None
