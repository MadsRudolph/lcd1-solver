"""Routing & extraction regression for the offline Smart Paste parser.

Cases are taken verbatim (modulo light cleanup) from real LCD1 past-exam
papers, including the garbled multi-line form produced by copy-pasting a
transfer function out of a PDF (``s3`` for ``s**3``, numerator and denominator
on separate lines). These guard the parser against regressions in routing,
transfer-function reconstruction, and parameter extraction.
"""
import pytest

# Smart Paste builds Qt widgets in __init__, which needs a QApplication.
from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])

from lcd_solver.ui.smart_paste import SmartPasteWidget

SP = SmartPasteWidget(None)


def _norm(x) -> str:
    return str(x).replace(" ", "")


# (id, text, expected_solver, {input_name: required_substring_or_None})
CASES = [
    ("S21Q4_stableK",
     "For the closed-loop system where P(s) = 1/(s+1)^3 is the system transfer "
     "function and K is a proportional controller. For which values of K is the "
     "closed loop stable?\n1. K >= 8\n2. -1 < K < 6\n3. 0 < K < 8\n4. K > -10",
     "solve_stable_K_range", {"G": "(s+1)"}),
    ("S21Q11_stableK_multiline",
     "Consider a system with transfer function\nG(s) =\n120\ns3 + 43s2 + 120s\n"
     "A P-controller KP is applied and the loop is closed with unit feedback. "
     "The closed-loop system is stable for:\na) KP = -1\nb) KP = 25\nc) KP = 71",
     "solve_stable_K_range", {"G": "120/(s**3+43*s**2+120*s)"}),
    ("S21Q6_PforPM",
     "A closed-loop system has a loop transfer function L(s) = K/(s(s+3)(s+10)). "
     "What is the gain K so that the phase margin is PM=40 degrees?\n"
     "1. K = 19.5\n2. K = 90\n3. K = 44\n4. K = 38.9\n5. K = 88",
     "solve_P_for_PM", {"G": "1/(s*(s+3)*(s+10))", "target_PM_deg": "40"}),
    ("ReF22Q14_PforPM_multiline",
     "Consider a system with transfer function\nG(s) =\n225\ns3 + 12s2 + 47s + 57\n"
     "A P-controller KP that ensures phase margin gamma_M = 50 degrees for the "
     "open-loop system is:\na) KP = 7.05\nb) KP = 0.71\nc) KP = -2.92",
     "solve_P_for_PM", {"G": "225/(s**3+12*s**2+47*s+57)", "target_PM_deg": "50"}),
    ("S21Q9_2ndorder",
     "For the unit feedback system, which is the gain K of the proportional "
     "controller so that the output has an overshoot of no more than 12% in "
     "response to a unit step?\n1. 0 <= K <= 20\n2. 5 <= K <= 25\n3. K >= 25",
     "solve_closed_loop_2nd_order", {"given_kind": "Mp"}),
    ("ReF22Q2_2ndorder",
     "Calculate the damped frequency wd such that the closed loop response of the "
     "system to a step input has 17% overshoot.\n1. wd = 2\n2. wd = 4\n"
     "3. wd = 1.73\n4. wd = 0.5",
     "solve_closed_loop_2nd_order", {"given_value": "0.17"}),
    ("F22Q13_pilead_MD",
     "Consider an open-loop system Gol(s) = KP CPI(s) CD(s) G(s). The Lead part "
     "CD(s) is defined as CD(s) = (0.355s + 1)/(a*0.355s + 1). If the magnitude "
     "curve in the Bode plot of Gol(s) is strictly decreasing and |Gol(10j)| = 1, "
     "what is the magnitude contribution MD in dB of the Lead part at the "
     "crossover frequency?\na) MD = 5.5 dB\nb) MD = 3.55 dB\nc) MD = 11 dB",
     "solve_pi_lead", {"omega_c": "10", "tau_d": "0.355"}),
    ("S21Q8_ode",
     "Consider the differential equation y'' + 2y' + y = u. Which are the poles "
     "of this system?\n1. s1=2, s2=-1\n2. s1=-1, s2=-1\n3. s1=1j, s2=-1j",
     "solve_ode_to_tf", {}),
    ("F22Q18_feedforward",
     "The objective is to attenuate the effect of the disturbance d(s) on the "
     "system output y(s) by designing a disturbance feed-forward controller "
     "Fd(s). Which design for Fd(s) is the most appropriate?",
     "pick_feedforward_form", {}),
    ("F22Q16_ess",
     "A P-controller with gain KP is applied and the loop is closed with unit "
     "feedback. If the steady state error ess = 0.555, the proportional gain KP "
     "is approximately:\na) KP = 1\nb) KP = 2\nc) KP = 2.5",
     "solve_KP_from_ess", {"ess_target": "0.555"}),
    ("S21Q16_ess_with_Kp",
     "Consider a system with transfer function\nG(s) =\n1224\ns3 + 30s2 + 257s + 612\n"
     "A P-controller with KP = 2 is applied to the system but it is placed in the "
     "feedback branch. The steady state error e(s) due to a unit step change in "
     "the reference signal is:\na) ess = 0\nb) ess = 2\nc) ess = 0.2",
     "solve_ess_table", {"G": "2*(1224/(s**3+30*s**2+257*s+612))"}),
    ("S21Q17_leadlag_beta",
     "A P-Lead-Lag controller with alpha = 0.2 needs to be designed. The new "
     "crossover frequency wc = 15 rad/s and the Lag phase phi_L = arctan(Ni(1-b)/"
     "(1+bNi^2)), where Ni = wc tau_i = 3. If a phase margin gamma_M = 70 degrees "
     "is desired, what is the value of the parameter beta of the Lag-part?\n"
     "a) b = 0\nb) b = 2\nc) b = -1.5",
     "solve_pi_lead", {"unknown": "beta", "alpha": "0.2", "N_i": "3"}),
]


@pytest.mark.parametrize("cid,text,solver,checks", CASES, ids=[c[0] for c in CASES])
def test_routing_and_extraction(cid, text, solver, checks):
    routing = SP.parse_question(text)
    assert routing is not None, f"{cid}: parser returned None"
    assert routing["solver_function"] == solver, (
        f"{cid}: routed to {routing['solver_function']!r}, expected {solver!r}")
    inputs = routing["inputs"]
    for key, sub in checks.items():
        assert key in inputs, f"{cid}: missing input {key!r} (have {list(inputs)})"
        if sub is not None:
            assert _norm(sub) in _norm(inputs[key]), (
                f"{cid}: input {key}={inputs[key]!r} does not contain {sub!r}")


def test_pdf_multiline_tf_reconstruction():
    """The split-across-lines PDF form must rebuild as numerator/denominator."""
    tf = SP._extract_tf("G(s) =\n120\ns3 + 43s2 + 120s\nA P-controller ...")
    assert _norm(tf) == _norm("120/(s**3 + 43*s**2 + 120*s)")


def test_flattened_fraction_is_division_not_product():
    """A PDF fraction bar collapsed to a space must parse as division.

    'G(s) = 120 s3 + 43s2 + 120s' means 120/(s**3+43s**2+120s), NOT the product
    120*s**3+...; the product form inverts the stable-K range (1/43 vs 43).
    """
    tf = SP._extract_tf("G(s) = 120 s3 + 43s2 + 120s and Bode plot as shown")
    assert _norm(tf) == _norm("120/(s**3 + 43*s**2 + 120*s)")


def test_flattened_fraction_polynomial_numerator():
    """A flattened fraction with a polynomial numerator splits at the s^2 restart.

    'G(s) = s + 1 s2 + 43s - 90' is (s+1)/(s**2+43s-90), NOT s**2+44s-90 (which
    folds the numerator's s into the denominator).
    """
    tf = SP._extract_tf("G(s) = s + 1 s2 + 43s - 90 and Nyquist plot as shown")
    assert _norm(tf) == _norm("(s + 1)/(s**2 + 43*s - 90)")


def test_flattened_fraction_factored_both_sides():
    """Factored numerator AND denominator split at the ')<space>(' fraction bar.

    'G(s) = 0.7(s + 0.5) (5s + 1)(s2 + 0.2s + 0.6)(0.01s + 1)' is the Q18 plant,
    NOT the product of all those factors.
    """
    tf = SP._extract_tf(
        "G(s) = 0.7(s + 0.5) (5s + 1)(s2 + 0.2s + 0.6)(0.01s + 1) has the Bode plot")
    assert _norm(tf) == _norm("(0.7*s + 0.35)/((0.01*s + 1)*(5*s + 1)*(s**2 + 0.2*s + 0.6))")


def test_flattened_fraction_constant_over_factored_denominator():
    """A constant numerator over a parenthesised denominator product splits too."""
    tf = SP._extract_tf("G(s) = 600 (s+0.1)(s+20)(s+30) with the Bode plot")
    assert _norm(tf) == _norm("600/((s + 0.1)*(s + 20)*(s + 30))")


def test_flattened_fraction_guard_leaves_real_products_alone():
    """A numerator product with an explicit '/' must not be mis-split."""
    tf = SP._extract_tf("G(s) = 10 (s+1)/((s+0.1)(s2+20s+100))")
    assert _norm(tf) == _norm("(10*s + 10)/((s + 0.1)*(s**2 + 20*s + 100))")


def test_options_drop_non_db_units_and_keep_db():
    opts = SP._extract_options(
        "a) MD = 5.5 dB\nb) MD = 11 dB\nc) wd = 1.73 rad/s\nd) 82.29 deg")
    lines = opts.splitlines()
    assert "5.5 dB" in lines and "11 dB" in lines
    assert "1.73" in lines        # rad/s stripped
    assert "82.29" in lines       # deg stripped


def test_unicode_minus_normalised_in_options():
    opts = SP._extract_options("a) KP = −1\nb) KP = 25\nc) KP = −32")
    assert "-1" in opts.splitlines()
    assert "-32" in opts.splitlines()


def test_lead_lag_beta_computation():
    """Lag-part beta from the phase budget (S21Q17): with phi_G read off the Bode
    plot as -142.891, alpha=0.2, Ni=3, gamma_M=70 -> beta ~= 2."""
    from lcd_solver.ui.form_builder import SolverFormWidget
    out = SolverFormWidget._solve_lag_beta(
        {"gamma_M_deg": "70", "phi_G_deg": "-142.891", "alpha": "0.2", "N_i": "3"})
    assert out["beta"] == pytest.approx(2.0, abs=0.02)


def test_lead_lag_beta_requires_phi_G():
    """Without phi_G (the Bode read-off) it must error clearly, not crash."""
    from lcd_solver.ui.form_builder import SolverFormWidget
    with pytest.raises(ValueError, match="phi_G"):
        SolverFormWidget._solve_lag_beta({"gamma_M_deg": "70", "alpha": "0.2", "N_i": "3"})


def test_pi_lead_design_question_routes_to_design():
    """'a good selection for alpha and KP' -> full design mode with G + omega_c."""
    routing = SP.parse_question(
        "A PI-Lead controller is to be designed so that the open-loop system has "
        "phase margin gamma_M = 45 degrees and crossover frequency wc = 10 rad/s. "
        "G(s) = 0.7(s + 0.5) (5s + 1)(s2 + 0.2s + 0.6)(0.01s + 1). If Ni = 8, a "
        "good selection for alpha and KP is:\na) alpha = 0.5 and KP = 500\n"
        "b) alpha = 0.08 and KP = 200")
    assert routing["solver_function"] == "solve_pi_lead"
    inp = routing["inputs"]
    assert inp["unknown"] == "design"
    assert "G" in inp and "omega_c" in inp and "N_i" in inp
    assert "alpha" not in inp  # alpha is the output, not an input distractor


def test_pi_lead_design_computes_alpha_and_kp():
    """Q18 full design: phi_G read from G(j*omega_c) -> alpha ~= 0.08, KP ~= 200."""
    from lcd_solver.ui.form_builder import SolverFormWidget
    from lcd_solver.tf_input import parse_tf
    out = SolverFormWidget._solve_pi_lead_design({
        "G": parse_tf("(0.7*s + 0.35)/((0.01*s + 1)*(5*s + 1)*(s**2 + 0.2*s + 0.6))"),
        "omega_c": "10", "gamma_M_deg": "45", "N_i": "8",
    })
    assert out["alpha"] == pytest.approx(0.08, abs=0.01)
    assert out["K_P"] == pytest.approx(200, rel=0.05)
    assert out["tau_i"] == pytest.approx(0.8, abs=0.01)


def test_stable_range_match_flags_in_range_option():
    """A gain inside the stable interval must be flagged 'match'; others not."""
    from lcd_solver.ui.form_builder import apply_stable_range_match
    from lcd_solver.match import Option

    def mk(txt):
        return Option(raw_text=txt, parsed=None, distance=None, flag="no_match")

    opts = [mk("100"), mk("0.02"), mk("-0.0111")]
    apply_stable_range_match("solve_stable_K_range", (90.0, float("inf")), opts)
    assert opts[0].flag == "match"
    assert opts[1].flag == "no_match"
    assert opts[2].flag == "no_match"

    # Bounded interval (0, 43): 25 in, 45 out.
    opts = [mk("25"), mk("45"), mk("-1")]
    apply_stable_range_match("solve_stable_K_range", (0.0, 43.0), opts)
    assert [o.flag for o in opts] == ["match", "no_match", "no_match"]

    # Unrelated solver: untouched.
    opts = [mk("88")]
    apply_stable_range_match("solve_P_for_PM", {"K_P": 88}, opts)
    assert opts[0].flag == "no_match"
