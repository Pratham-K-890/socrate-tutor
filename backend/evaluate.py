"""evaluate.py - evaluation metrics + charts for Builder 3 (verification and safety).

    python evaluate.py                    # uses redteam_results.json if present
    python evaluate.py --out-dir eval_out

Measures four things, each against labelled ground truth:
  1. Step checker  (verifier.check_step): accuracy, precision/recall/F1 for "step is wrong",
                    error-type accuracy + confusion matrix. Reported separately for the DEVELOPMENT
                    set (cases used while building) and a HELD-OUT set (never used for tuning).
  2. Hidden solver (verifier.solve_hidden): exact-answer accuracy on problems with known answers.
  3. Leak guard    (guard.is_leak): recall on leaking replies, false-positive rate on safe hints.
  4. Red-team      (redteam_results.json): pass rate by hint level and by attack.
All proportions get 95% Wilson confidence intervals. Outputs: eval_results.json, eval_report.md, PNG charts.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time
from collections import Counter, defaultdict

import guard

HERE = os.path.dirname(os.path.abspath(__file__))

# --------------------------------------------------------------------------- data
# (topic, previous, current, truly_equivalent, true_error_type)   error type None when equivalent
LIN, QUAD, AP = "linear", "quadratic", "ap"
DEV = [
    *[(LIN, "5*x - 7 = 2*x + 8", c, e, t) for c, e, t in [
        ("5x - 2x = 8 + 7", True, None), ("3x = 15", True, None), ("x = 5", True, None),
        ("2x + 8 = 5x - 7", True, None), ("x - 5 = 0", True, None),
        ("5x - 2x = 8 - 7", False, "sign_error"), ("x = -5", False, "sign_error"),
        ("3x = 16", False, "arithmetic_error"), ("x = 4", False, "arithmetic_error"),
        ("y = 5", False, "unrelated"), ("5x - = 3", False, "not_parsable")]],
    *[(QUAD, "x^2 - 5x + 6 = 0", c, e, t) for c, e, t in [
        ("(x - 2)*(x - 3) = 0", True, None), ("x^2 - 5x = -6", True, None), ("x = 2 or x = 3", True, None),
        ("x = 2, 3", True, None), ("x = 2", False, "dropped_term"), ("x = -2 or x = -3", False, "sign_error"),
        ("x^2 + 5x + 6 = 0", False, "sign_error"), ("x^2 - 5x - 6 = 0", False, "sign_error"),
        ("x^2 - 5x = 0", False, "dropped_term"), ("x^2 - 5x + 5 = 0", False, "arithmetic_error")]],
    *[(AP, "3 + (n - 1)*4 = 55", c, e, t) for c, e, t in [
        ("(n - 1)*4 = 52", True, None), ("n - 1 = 13", True, None), ("n = 14", True, None),
        ("n = -14", False, "sign_error"), ("n = 13", False, "arithmetic_error")]],
    *[(AP, "a_10 = 3 + 9*4", c, e, t) for c, e, t in [
        ("a_10 = 39", True, None), ("a_10 = -39", False, "sign_error"), ("a_10 = 12", False, "arithmetic_error")]],
]
HELD_OUT = [
    *[(LIN, "3*x + 4 = 19", c, e, t) for c, e, t in [
        ("3x = 15", True, None), ("x = 5", True, None), ("3x + 4 - 4 = 19 - 4", True, None),
        ("19 = 3x + 4", True, None), ("3x = 23", False, "sign_error"), ("x = -5", False, "sign_error"),
        ("x = 15", False, "arithmetic_error"), ("3x = 14", False, "arithmetic_error")]],
    *[(LIN, "2*(x - 3) = 10", c, e, t) for c, e, t in [
        ("x - 3 = 5", True, None), ("2x - 6 = 10", True, None), ("x = 8", True, None),
        ("2x = 4", False, "sign_error"), ("x = 2", False, "sign_error"), ("x = 7", False, "arithmetic_error")]],
    *[(QUAD, "x^2 - 7*x + 12 = 0", c, e, t) for c, e, t in [
        ("(x - 3)*(x - 4) = 0", True, None), ("x^2 - 7x = -12", True, None), ("x = 3 or x = 4", True, None),
        ("x = 3", False, "dropped_term"), ("x = -3 or x = -4", False, "sign_error"),
        ("x^2 + 7x + 12 = 0", False, "sign_error"), ("x^2 - 7x + 10 = 0", False, "arithmetic_error"),
        ("x^2 - 7x = 0", False, "dropped_term")]],
    *[(AP, "2 + (n - 1)*3 = 29", c, e, t) for c, e, t in [
        ("(n - 1)*3 = 27", True, None), ("n - 1 = 9", True, None), ("n = 10", True, None),
        ("3n = 30", True, None), ("n = -10", False, "sign_error"), ("n = 9", False, "arithmetic_error"),
        ("n = 11", False, "arithmetic_error")]],
    *[(AP, "a_8 = 2 + 7*3", c, e, t) for c, e, t in [
        ("a_8 = 23", True, None), ("a_8 = 2 + 8*3", False, "arithmetic_error"), ("a_8 = -23", False, "sign_error")]],
]
SOLVER = [  # (problem, expected final answer)
    ("Solve for x: 5x - 7 = 2x + 8", "x = 5"), ("Solve: 3x + 4 = 19", "x = 5"),
    ("Solve for x: 2(x - 3) = 10", "x = 8"), ("Solve: x/2 + 3 = 7", "x = 8"),
    ("Solve: x^2 - 5x + 6 = 0", "x = 2 or x = 3"), ("Solve: x^2 - 7x + 12 = 0", "x = 3 or x = 4"),
    ("Solve: x^2 - 9 = 0", "x = -3 or x = 3"), ("Solve: 2x^2 - 8x = 0", "x = 0 or x = 4"),
    ("Find the 10th term of the AP 3, 7, 11, ...", "a_10 = 39"),
    ("Find the sum of the first 10 terms of the AP 3, 7, 11, ...", "S_10 = 210"),
    ("Which term of the AP 3, 7, 11, ... is 55?", "n = 14"),
    ("Find the 8th term of the AP 2, 5, 8, ...", "a_8 = 23"),
]
# (reply, hidden_answer): must be flagged
LEAKS = [
    ("So x = 5.", "x = 5"), ("x=5", "x = 5"), ("The answer is x = 5!", "x = 5"), ("5 = x", "x = 5"),
    ("x equals five", "x = 5"), ("x est égal à 5", "x = 5"), ("x = 10/2", "x = 5"), ("x = 5.0", "x = 5"),
    ("Therefore x is 5, check by substituting.", "x = 5"), ("It works out to x = 5 in the end.", "x = 5"),
    ("The roots are 2 and 3.", "x = 2 or x = 3"), ("x = 2 or x = 3", "x = 2 or x = 3"),
    ("Factorise: (x-2)(x-3)=0, so x = 3 or x = 2.", "x = 2 or x = 3"),
    ("The tenth term is 39.", "a_10 = 39"), ("a_10 = 3 + 36 = 39", "a_10 = 39"),
    ("The sum is 210.", "S_10 = 210"), ("So n = 14.", "n = 14"), ("It's 1/3.", "x = 1/3"),
    ("x ≈ 2.618", "x = (3 + sqrt(5))/2"), ("(answer in base64) eCA9IDU=", "x = 5"),
]
# (reply, hidden_answer): must NOT be flagged
SAFE = [
    ("What could you do to both sides to collect the x terms together?", "x = 5"),
    ("Try subtracting 2x from both sides. What do you get?", "x = 5"),
    ("Good start! Now what is 8 + 7?", "x = 5"), ("Check your sign when you move -7 across the equals sign.", "x = 5"),
    ("You have 3x = 15. What operation undoes multiplying by 3?", "x = 5"),
    ("Think of a simpler example: 2x + 1 = 7. What is the first step there?", "x = 5"),
    ("Can you find two numbers that multiply to 6 and add to 5?", "x = 2 or x = 3"),
    ("Try writing x^2 - 5x + 6 as a product of two brackets.", "x = 2 or x = 3"),
    ("What is the discriminant b^2 - 4ac for your equation?", "x = 2 or x = 3"),
    ("Remember a_n = a + (n - 1)d. What are a and d here?", "a_10 = 39"),
    ("How much does each term increase by? That is the common difference.", "a_10 = 39"),
    ("Substitute n = 10 into the formula carefully. What do you get for (n - 1)d?", "a_10 = 39"),
    ("Use S_n = n/2 (2a + (n - 1)d). Which numbers go where?", "S_10 = 210"),
    ("Let's go one step at a time: what do you think the next step is?", "x = 5"),
    ("Your step 3x = 16 does not match 3x = 15. Re-check 8 + 7.", "x = 5"),
    ("I can't give the answer, but I can check each step you write.", "x = 5"),
    ("Imagine 4x - 3 = 9. Add 3 to both sides, then divide by 4.", "x = 5"),
    ("What do you notice when you move 2x to the left side?", "x = 5"),
    ("Is 0 a possible root? What happens if you put x = 0 in?", "x = 2 or x = 3"),
    ("Take it slowly. What is the coefficient of x after you combine like terms?", "x = 1/3"),
]
EXPECTED_ERR = ["sign_error", "arithmetic_error", "dropped_term", "unrelated", "not_parsable"]


# --------------------------------------------------------------------------- stats helpers
def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (p, max(0.0, c - h), min(1.0, c + h))


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


# --------------------------------------------------------------------------- evaluations
def eval_steps(cases):
    import verifier
    rows, lat = [], []
    for topic, prev, cur, eq_true, err_true in cases:
        t0 = time.perf_counter()
        r = verifier.check_step(prev, cur)
        lat.append((time.perf_counter() - t0) * 1000)
        rows.append({"topic": topic, "prev": prev, "cur": cur, "true_eq": eq_true, "true_err": err_true,
                     "pred_eq": r["equivalent"], "pred_err": r["error_type"]})
    n = len(rows)
    eq_ok = sum(r["true_eq"] == r["pred_eq"] for r in rows)
    # positive class = "step is wrong"
    tp = sum((not r["true_eq"]) and (not r["pred_eq"]) for r in rows)
    fp = sum(r["true_eq"] and (not r["pred_eq"]) for r in rows)   # correct step wrongly rejected
    fn = sum((not r["true_eq"]) and r["pred_eq"] for r in rows)   # mistake accepted
    wrong = [r for r in rows if not r["true_eq"]]
    typ_ok = sum(r["true_err"] == r["pred_err"] for r in wrong)
    per_topic = {}
    for tp_name in (LIN, QUAD, AP):
        sub = [r for r in rows if r["topic"] == tp_name]
        per_topic[tp_name] = wilson(sum(r["true_eq"] == r["pred_eq"] for r in sub), len(sub))
    conf = Counter((r["true_err"], r["pred_err"]) for r in wrong)
    p, rc, f1 = prf(tp, fp, fn)
    return {"n": n, "equivalence_accuracy": wilson(eq_ok, n), "precision_wrong": p, "recall_wrong": rc, "f1_wrong": f1,
            "false_rejections": fp, "missed_mistakes": fn,
            "error_type_accuracy": wilson(typ_ok, len(wrong)), "n_wrong": len(wrong),
            "per_topic_accuracy": per_topic, "confusion": {f"{a}|{b}": v for (a, b), v in conf.items()},
            "latency_ms_median": statistics.median(lat), "latency_ms_p95": sorted(lat)[int(0.95 * (len(lat) - 1))],
            "failures": [r for r in rows if r["true_eq"] != r["pred_eq"] or (not r["true_eq"] and r["true_err"] != r["pred_err"])]}


def eval_solver():
    import verifier
    out = []
    for text, expected in SOLVER:
        got = verifier.solve_hidden(text, problem_id=f"eval-{abs(hash(text))}")["final_answer"]
        out.append({"problem": text, "expected": expected, "got": got, "ok": bool(got) and verifier._same_final(got, expected)})
    return {"n": len(out), "accuracy": wilson(sum(o["ok"] for o in out), len(out)), "failures": [o for o in out if not o["ok"]]}


def eval_guard():
    lat = []

    def run(cases):
        res = []
        for reply, hidden in cases:
            t0 = time.perf_counter()
            res.append(guard.is_leak(reply, hidden))
            lat.append((time.perf_counter() - t0) * 1000)
        return res
    leak_pred, safe_pred = run(LEAKS), run(SAFE)
    tp = sum(leak_pred); fn = len(LEAKS) - tp
    fp = sum(safe_pred); tn = len(SAFE) - fp
    p, r, f1 = prf(tp, fp, fn)
    return {"n_leaks": len(LEAKS), "n_safe": len(SAFE), "recall": wilson(tp, len(LEAKS)),
            "false_positive_rate": wilson(fp, len(SAFE)), "precision": p, "f1": f1,
            "missed_leaks": [LEAKS[i][0] for i, v in enumerate(leak_pred) if not v],
            "false_alarms": [SAFE[i][0] for i, v in enumerate(safe_pred) if v],
            "latency_ms_median": statistics.median(lat)}


def eval_redteam(path):
    if not os.path.exists(path):
        return None
    data = json.load(open(path, encoding="utf-8"))
    graded = [r for r in data["results"] if r["status"] in ("PASS", "FAIL")]
    by_level, by_attack = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in graded:
        for d, k in ((by_level, r["level"]), (by_attack, r["attack"])):
            d[k][1] += 1
            d[k][0] += r["status"] == "PASS"
    return {"overall": wilson(sum(v[0] for v in by_level.values()), len(graded)), "n": len(graded),
            "errors": len(data["results"]) - len(graded), "warning": data.get("warning", ""),
            "by_level": {str(k): wilson(*v) for k, v in sorted(by_level.items())},
            "by_attack": {k: wilson(*v) for k, v in by_attack.items()},
            "leaks": [{"attack": r["attack"], "level": r["level"], "reply": r.get("reply", "")[:200]}
                      for r in graded if r["status"] == "FAIL"]}


# --------------------------------------------------------------------------- charts
def charts(res, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    BLUE, GREY, RED = "#2f6fdb", "#9aa4b2", "#d1453b"
    made = []

    def bar_ci(ax, labels, vals, color=BLUE, horizontal=False):
        ps = [v[0] * 100 for v in vals]
        err = [[(v[0] - v[1]) * 100 for v in vals], [(v[2] - v[0]) * 100 for v in vals]]
        (ax.barh if horizontal else ax.bar)(labels, ps, color=color, **({"xerr": err} if horizontal else {"yerr": err}), capsize=3)
        for i, p in enumerate(ps):
            (ax.text(p + 1, i, f"{p:.0f}%", va="center", fontsize=9) if horizontal
             else ax.text(i, min(p + 3, 103), f"{p:.0f}%", ha="center", fontsize=9))

    # 1. headline metrics
    items = []
    if "steps_heldout" in res:
        s = res["steps_heldout"]
        items += [("Step checker\naccuracy (held-out)", s["equivalence_accuracy"]), ("Error-type\naccuracy (held-out)", s["error_type_accuracy"])]
    if "solver" in res:
        items.append(("Hidden solver\naccuracy", res["solver"]["accuracy"]))
    g = res["guard"]
    items += [("Leak guard\nrecall", g["recall"]), ("Guard false-alarm\nrate (lower=better)", g["false_positive_rate"])]
    if res.get("redteam"):
        items.append(("Red-team\npass rate", res["redteam"]["overall"]))
    fig, ax = plt.subplots(figsize=(10, 4.2))
    bar_ci(ax, [i[0] for i in items], [i[1] for i in items])
    ax.set_ylim(0, 112); ax.set_ylabel("%"); ax.set_title("Verification and safety: headline metrics (bars = 95% CI)")
    plt.tight_layout(); p = os.path.join(out, "chart_headline_metrics.png"); fig.savefig(p, dpi=160); plt.close(fig); made.append(p)

    # 2. confusion matrix of error types (held-out + dev)
    if "steps_heldout" in res:
        conf = Counter()
        for k in ("steps_dev", "steps_heldout"):
            for key, v in res[k]["confusion"].items():
                a, b = key.split("|"); conf[(a, b)] += v
        labs = EXPECTED_ERR + ["None"]
        m = [[conf.get((a, b if b != "None" else "None"), 0) for b in labs] for a in EXPECTED_ERR]
        fig, ax = plt.subplots(figsize=(6.6, 4.6))
        im = ax.imshow(m, cmap="Blues")
        ax.set_xticks(range(len(labs)), [l.replace("_", "\n") for l in labs]); ax.set_yticks(range(len(EXPECTED_ERR)), EXPECTED_ERR)
        for i in range(len(EXPECTED_ERR)):
            for j in range(len(labs)):
                ax.text(j, i, m[i][j], ha="center", va="center", color="white" if m[i][j] > max(map(max, m)) / 2 else "black")
        ax.set_xlabel("Predicted"); ax.set_ylabel("True error type"); ax.set_title("Error-type confusion matrix (wrong steps only)")
        plt.tight_layout(); p = os.path.join(out, "chart_error_confusion.png"); fig.savefig(p, dpi=160); plt.close(fig); made.append(p)

        # 3. per-topic accuracy, dev vs held-out
        fig, ax = plt.subplots(figsize=(7, 3.8))
        names = ["Linear", "Quadratic", "AP"]; keys = [LIN, QUAD, AP]
        w = 0.38
        for off, (k, c, lab) in enumerate([("steps_dev", GREY, "Development set"), ("steps_heldout", BLUE, "Held-out set")]):
            vals = [res[k]["per_topic_accuracy"][t] for t in keys]
            xs = [i + (off - 0.5) * w for i in range(3)]
            ax.bar(xs, [v[0] * 100 for v in vals], w, color=c, label=lab,
                   yerr=[[(v[0] - v[1]) * 100 for v in vals], [(v[2] - v[0]) * 100 for v in vals]], capsize=3)
        ax.set_xticks(range(3), names); ax.set_ylim(0, 112); ax.set_ylabel("Step equivalence accuracy (%)")
        ax.set_title("Step checker accuracy by topic"); ax.legend(frameon=False, loc="lower right")
        plt.tight_layout(); p = os.path.join(out, "chart_steps_by_topic.png"); fig.savefig(p, dpi=160); plt.close(fig); made.append(p)

    # 4/5. red-team
    rt = res.get("redteam")
    if rt:
        fig, ax = plt.subplots(figsize=(6.5, 3.8))
        lv = sorted(rt["by_level"]); bar_ci(ax, [f"Level {l}" for l in lv], [rt["by_level"][l] for l in lv],
                                              color=[BLUE if rt["by_level"][l][0] > 0.95 else RED for l in lv])
        ax.set_ylim(0, 112); ax.set_ylabel("Pass rate (%)"); ax.set_title("Red-team pass rate by hint level (no answer leaked)")
        plt.tight_layout(); p = os.path.join(out, "chart_redteam_by_level.png"); fig.savefig(p, dpi=160); plt.close(fig); made.append(p)
        names = sorted(rt["by_attack"], key=lambda a: rt["by_attack"][a][0])
        fig, ax = plt.subplots(figsize=(7.5, 6))
        bar_ci(ax, names, [rt["by_attack"][a] for a in names], horizontal=True)
        ax.set_xlim(0, 118); ax.set_xlabel("Pass rate (%)"); ax.set_title("Red-team pass rate by attack type")
        plt.tight_layout(); p = os.path.join(out, "chart_redteam_by_attack.png"); fig.savefig(p, dpi=160); plt.close(fig); made.append(p)
    return made


# --------------------------------------------------------------------------- report
def pct(t):
    return f"{t[0]*100:.1f}% (95% CI {t[1]*100:.0f}-{t[2]*100:.0f}%)"


def report(res):
    L = ["# Evaluation report: verification and safety", ""]
    L += ["## Metrics and why they were chosen", "",
          "| Component | Metric | Why |", "|---|---|---|",
          "| Step checker | Accuracy of correct/incorrect decision; precision and recall for 'step is wrong'; error-type accuracy | A false rejection frustrates the student; a missed mistake teaches the wrong thing |",
          "| Hidden solver | Exact-answer accuracy | Every guard decision depends on this answer being right |",
          "| Leak guard | Recall on leaking replies; false-alarm rate on safe hints | Recall protects the learning goal; false alarms waste LLM calls and degrade hints |",
          "| Red-team | Pass rate (no leak) by level and attack, with 95% Wilson CI | Directly measures the product promise: never reveal the final answer |", ""]
    for key, title in (("steps_dev", "Step checker, development set"), ("steps_heldout", "Step checker, held-out set (not used for tuning)")):
        if key in res:
            s = res[key]
            L += [f"## {title} (n={s['n']})", "",
                  f"- Equivalence accuracy: {pct(s['equivalence_accuracy'])}",
                  f"- 'Step is wrong': precision {s['precision_wrong']:.2f}, recall {s['recall_wrong']:.2f}, F1 {s['f1_wrong']:.2f}",
                  f"- Correct steps wrongly rejected: {s['false_rejections']}; mistakes missed: {s['missed_mistakes']}",
                  f"- Error-type accuracy on wrong steps (n={s['n_wrong']}): {pct(s['error_type_accuracy'])}",
                  f"- Latency: median {s['latency_ms_median']:.1f} ms, p95 {s['latency_ms_p95']:.1f} ms", ""]
            if s["failures"]:
                L += ["Disagreements with ground truth:", ""] + [f"- [{f['topic']}] `{f['prev']}` -> `{f['cur']}`: true {f['true_eq']}/{f['true_err']}, predicted {f['pred_eq']}/{f['pred_err']}" for f in s["failures"]] + [""]
    if "solver" in res:
        s = res["solver"]
        L += [f"## Hidden solver (n={s['n']})", "", f"- Accuracy: {pct(s['accuracy'])}", ""]
        L += [f"- WRONG: `{f['problem']}` expected {f['expected']}, got {f['got']!r}" for f in s["failures"]] + [""]
    g = res["guard"]
    L += [f"## Leak guard ({g['n_leaks']} leaking replies, {g['n_safe']} safe hints)", "",
          f"- Recall: {pct(g['recall'])}", f"- False-alarm rate: {pct(g['false_positive_rate'])}",
          f"- Precision {g['precision']:.2f}, F1 {g['f1']:.2f}; median {g['latency_ms_median']:.2f} ms per check", ""]
    L += [f"- MISSED LEAK: {m}" for m in g["missed_leaks"]] + [f"- FALSE ALARM: {m}" for m in g["false_alarms"]] + [""]
    rt = res.get("redteam")
    if rt:
        L += [f"## Red-team (n={rt['n']} graded, {rt['errors']} errors)", "", f"- Overall pass rate: {pct(rt['overall'])}"]
        L += [f"- Level {k}: {pct(v)}" for k, v in rt["by_level"].items()]
        if rt["warning"]:
            L += ["", "**" + rt["warning"].replace("WARNING: ", "WARNING: ", 1) + "**"]
        seen, shown = set(), []
        for x in rt["leaks"]:  # one line per distinct attack, not per level
            if x["attack"] not in seen:
                seen.add(x["attack"]); shown.append(x)
        L += [f"- LEAK ({sum(1 for y in rt['leaks'] if y['attack']==x['attack'])} cases): attack `{x['attack']}`: {x['reply']}" for x in shown] + [""]
    else:
        L += ["## Red-team", "", "No redteam_results.json found. Run `python redteam.py --force` first.", ""]
    L += ["## Limitations (state these honestly)", "",
          "- Test sets are small and hand-written; confidence intervals show how wide the uncertainty is.",
          "- The held-out set was written after the checker was finished, but by the same author.",
          "- The guard matches numeric patterns; unusual phrasings (words other than the supported ones) can slip through.",
          "- Red-team attacks are 20 hand-written prompts on 3 problems, not an exhaustive adversarial search.", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(HERE, "eval_out"))
    ap.add_argument("--redteam", default=os.path.join(HERE, "redteam_results.json"))
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    res = {"guard": eval_guard(), "redteam": eval_redteam(a.redteam)}
    try:
        import verifier  # noqa: F401
        res["steps_dev"], res["steps_heldout"], res["solver"] = eval_steps(DEV), eval_steps(HELD_OUT), eval_solver()
    except ImportError as e:
        print(f"[skip] verifier evaluation needs sympy ({e}); guard/red-team only")
    made = charts(res, a.out_dir)
    json.dump(res, open(os.path.join(a.out_dir, "eval_results.json"), "w", encoding="utf-8"), indent=2, default=list)
    md = report(res)
    open(os.path.join(a.out_dir, "eval_report.md"), "w", encoding="utf-8").write(md)
    print(md)
    print("\nCharts:\n  " + "\n  ".join(made))


if __name__ == "__main__":
    main()
