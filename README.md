# LCD1 Solver

An offline solver and study tool for the **DTU 34722 Linear Control Design 1** multiple-choice
exam. Paste a question (straight out of a past-exam PDF), and the tool routes it to the right
control-design calculation, solves it, and highlights the matching answer option.

Everything runs locally — no internet, no accounts — so it is exam-room friendly.

## What it can do

A **Smart Paste** parser reads a pasted question and picks the right solver automatically. It is
robust to the messy text you get when copying a transfer function out of a PDF (flattened fraction
bars like `120 s3 + 43s2 + 120s`, unicode minus signs, multi-line numerators/denominators).

Supported question types:

- **P1** — ODE / state-space / block diagram → transfer function
- **P2** — Compose `G(s)` from a Bode read-off
- **P3** — Gain/phase margins; stable-`K` range (handles RHP plants via Routh–Hurwitz)
- **P4** — Second-order specs (Mp ↔ ζ ↔ ω_n ↔ t_p ↔ t_s …); closed-loop `K` from one metric
- **P5** — Steady-state error: system type, K_p/K_v/K_a, and ess (folds in a stated P-gain)
- **P6** — PI-Lead phase-budget design: solve for **α**, **N_i**, **K_P**, the Lag-part **β**, or
  the **full design** (enter `G`, ω_c, γ_M, N_i → α, τ_d, τ_i, K_P in one step)
- **P7** — Feed-forward controller form; nested-loop steady-state error

For range answers (e.g. stability `0 < K < 43`) the matcher flags which option falls inside the range.

## Install

Requires Python 3.11+.

```bash
pip install -r requirements.txt
```

## Run

Graphical app (recommended):

```bash
python run.py
```

Open the **★ Smart Paste** tab, paste a full question including its options, and press
**Parse Question & Jump to Form**, then **Solve**.

Command-line version:

```bash
python run_cli.py --question "A closed-loop system has loop transfer function L(s) = K/(s(s+3)(s+10)). What gain K gives phase margin PM=40 degrees? 1. K=19.5 2. K=88"
python run_cli.py --file question.txt
python run_cli.py            # interactive paste
```

## Test

```bash
pytest
```

## Notes

- Figure-based questions (block diagrams, Bode/Nyquist/pole-zero plots given only as images)
  cannot be solved from pasted text alone — read the needed value (e.g. a plant phase φ_G) off the
  plot and type it into the form.
- The solvers are pure functions in `lcd_solver/solvers/`; the parsing/routing lives in
  `lcd_solver/ui/smart_paste.py`. Both are covered by the test suite.
