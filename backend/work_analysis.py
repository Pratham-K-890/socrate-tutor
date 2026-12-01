"""work_analysis.py - check a student's WHOLE work box, line by line.

The old flow only looked at the last line. Here every line of the box is chained
against the one before it (via verifier.check_step), so the tutor sees the full
working, finds the FIRST wrong line, and can say whether the answer is COMPLETE
(all solutions found and stated), not just "the last line is fine".

The hidden answer is used only to count solutions / spot a partial answer. It is
never returned: callers get statuses, counts and line numbers, never values.
"""
from __future__ import annotations

import re
from typing import Any, Optional

import sympy as sp

from verifier import (  # same package; the guard already imports these helpers
    _extract_equations,
    _num_close,
    _statement_values,
    check_step,
    parse_equation,
)

MAX_LINES = 25
# verifier error_type values meaning "could not read the line" -> never a mistake
UNREADABLE = {"not_parsable", "unparseable", "parse_error", "unreadable"}

_LEAD_CONNECTOR = re.compile(r"^\s*(?:⇒|=>|→|->|∴|therefore|hence|thus|so)\b[\s,:]*", re.I)
_LEAD_NUMBER = re.compile(r"^\s*(?:step\s*\d+\s*[:.)-]|\(?\d+[.)]\s+|[-•]\s+)", re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def clean_line(raw: str) -> str:
    """'Step 2: Subtract 2x: 3x - 7 = 8' -> '3x - 7 = 8' (best effort)."""
    s = (raw or "").strip()
    s = _LEAD_NUMBER.sub("", s)
    s = _LEAD_CONNECTOR.sub("", s)
    if "=" in s and ":" in s:
        tail = s.rsplit(":", 1)[1].strip()
        if "=" in tail:
            s = tail
    return s.strip()


def split_lines(work_text: str) -> list[str]:
    return [l for l in (clean_line(x) for x in (work_text or "").splitlines()) if l][:MAX_LINES]


def _problem_equation(problem_text: str) -> Optional[str]:
    """The single equation in the problem, as text, or None (word / multi-equation problems)."""
    if parse_equation(problem_text) is not None:
        return problem_text
    try:
        eqs = _extract_equations(problem_text)
    except Exception:  # noqa: BLE001
        return None
    if len(eqs) == 1:
        import sympy as sp
        return f"{sp.sstr(eqs[0].lhs)} = {sp.sstr(eqs[0].rhs)}"
    return None


def _hidden_values(hidden_final: Any) -> Optional[list]:
    """Hidden answer -> list of sympy numbers (one per solution), or None if not parseable."""
    if hidden_final is None:
        return None
    items = hidden_final if isinstance(hidden_final, (list, tuple)) else [hidden_final]
    text = " or ".join(str(i) for i in items if str(i).strip())
    stmt = _statement_values(text) if text else None
    return list(stmt[1]) if stmt else None


def _has(vals: list, target) -> bool:
    return any(_num_close(target, v) for v in vals)


# --------------------------------------------------------------------------
# Systems of equations (two or more unknowns)
# --------------------------------------------------------------------------
# The line-to-line chain check in verifier.check_step only understands ONE unknown. Real
# working on a pair of equations (x = 7 - 2y, then substituting, ...) mixes unknowns from
# line to line, so chaining marked every line "unrelated" = WRONG. Here a line is judged
# by one property that ALL correct working has: it holds when the true solution is
# substituted. Correct work can therefore never be flagged wrong.

def _hidden_assignment(hidden_final: Any) -> Optional[dict]:
    """'x = 3, y = 2' -> {x: 3, y: 2}; None unless the answer assigns 2+ different unknowns."""
    if hidden_final is None:
        return None
    items = hidden_final if isinstance(hidden_final, (list, tuple)) else [hidden_final]
    text = ", ".join(str(i) for i in items if str(i).strip())
    out: dict = {}
    for part in re.split(r"\s*(?:,|;|\band\b|\bor\b)\s*", text):
        eq = parse_equation(part) if part.strip() else None
        if eq is None:
            continue
        if isinstance(eq.lhs, sp.Symbol) and not eq.rhs.free_symbols:
            out[eq.lhs] = eq.rhs
        elif isinstance(eq.rhs, sp.Symbol) and not eq.lhs.free_symbols:
            out[eq.rhs] = eq.lhs
    return out if len(out) >= 2 else None


def _problem_symbols(problem_text: str) -> set:
    try:
        return set().union(*[e.free_symbols for e in _extract_equations(problem_text)])
    except Exception:  # noqa: BLE001
        return set()


def _check_part(part: str, assign: dict) -> tuple[str, Optional[str], Optional[Any]]:
    """-> (status, error_type, symbol if the part is a plain 'var = value' statement)."""
    eq = parse_equation(part)
    if eq is None:
        return "unreadable", None, None
    if not eq.free_symbols <= set(assign):
        return "unchecked", None, None
    stmt_sym = None
    if isinstance(eq.lhs, sp.Symbol) and not eq.rhs.free_symbols:
        stmt_sym, val = eq.lhs, eq.rhs
    elif isinstance(eq.rhs, sp.Symbol) and not eq.lhs.free_symbols:
        stmt_sym, val = eq.rhs, eq.lhs
    holds = sp.simplify(eq.lhs.subs(assign) - eq.rhs.subs(assign)) == 0
    if holds:
        return "correct", None, stmt_sym
    if stmt_sym is not None and sp.simplify(val + assign[stmt_sym]) == 0:
        return "incorrect", "sign_error", stmt_sym
    return "incorrect", "arithmetic_error", stmt_sym


def _analyze_system(lines: list[str], problem_text: str, assign: dict) -> dict:
    given = {norm(p) for p in re.split(r"\band\b|,|;|\n", problem_text or "") if "=" in p}
    report: list[dict] = []
    accepted: list[str] = []
    first_error: Optional[int] = None
    error_type: Optional[str] = None
    stated: set = set()

    for text in lines:
        if "=" not in text:
            report.append({"text": text, "status": "note"})
            continue
        if norm(text) in given:
            report.append({"text": text, "status": "repeat"})
            continue
        parts = re.split(r"\s*(?:,|;|\band\b)\s*", text) if text.count("=") > 1 else [text]
        results = [_check_part(p, assign) for p in parts if "=" in p]
        statuses = [r[0] for r in results]
        if "incorrect" in statuses:
            status = "incorrect"
            et = next(r[1] for r in results if r[0] == "incorrect")
        elif statuses and all(s == "unreadable" for s in statuses):
            status, et = "unreadable", None
        elif "unchecked" in statuses or "unreadable" in statuses:
            status, et = "unchecked", None
        else:
            status, et = "correct", None
        report.append({"text": text, "status": status})
        if status == "incorrect":
            if first_error is None:
                first_error, error_type = len(report) - 1, et
        elif status == "correct":
            if first_error is None:
                accepted.append(text)
            stated.update(r[2] for r in results if r[2] is not None)

    missing: Optional[int] = None
    if first_error is not None:
        complete: Optional[bool] = False
    elif not any(r["status"] == "correct" for r in report):
        complete = None
    else:
        left = [s for s in assign if s not in stated]
        complete = not left
        missing = len(left) if stated else None
    return {
        "lines": report, "first_error": first_error, "error_type": error_type,
        "accepted_lines": accepted, "final_reached": bool(complete) and first_error is None,
        "complete": complete, "missing": missing,
    }


def analyze_work(problem_text: str, work_text: str, hidden_final: Any = None) -> dict:
    """Return the per-line report. Keys:

    lines            [{text, status}]  status: correct | incorrect | partial | unreadable |
                                       unchecked | note | repeat
    first_error      0-based index into lines, or None
    error_type       verifier error type of the first wrong line
    accepted_lines   lines verified correct before the first error (problem copies excluded)
    final_reached    a correct line states the final answer
    complete         True / False / None (None = cannot be decided automatically)
    missing          number of solutions not yet stated (only when decidable), else None
    """
    lines = split_lines(work_text)
    assign = _hidden_assignment(hidden_final)
    if assign:                                     # pair of equations: judge lines by the solution
        return _analyze_system(lines, problem_text, assign)
    if len(_problem_symbols(problem_text)) > 1:    # several unknowns, answer unknown: do not guess
        return {"lines": [{"text": t, "status": "unchecked" if "=" in t else "note"} for t in lines],
                "first_error": None, "error_type": None, "accepted_lines": [],
                "final_reached": False, "complete": None, "missing": None}
    problem_eq = _problem_equation(problem_text)
    prev: Optional[str] = problem_eq
    hvals = _hidden_values(hidden_final)

    report: list[dict] = []
    accepted: list[str] = []
    first_error: Optional[int] = None
    error_type: Optional[str] = None
    stated: list = []           # solution values the student has written (correct or partial lines)
    final_reached = False
    last_ok = norm(problem_eq) if problem_eq else None

    for text in lines:
        if "=" not in text:
            report.append({"text": text, "status": "note"})
            continue
        if norm(text) == last_ok or (not accepted and norm(text) in norm(problem_text)):
            report.append({"text": text, "status": "repeat"})
            continue
        if prev is None:    # nothing to compare with yet: the first equation becomes the anchor
            if parse_equation(text) is not None or _statement_values(text) is not None:
                prev, last_ok = text, norm(text)
            report.append({"text": text, "status": "unchecked"})
            continue

        try:
            res = check_step(prev, text) or {}
        except Exception:  # noqa: BLE001
            res = {"equivalent": False, "error_type": "not_parsable"}
        et, eq = res.get("error_type"), bool(res.get("equivalent"))
        stmt = _statement_values(text)

        if eq:
            report.append({"text": text, "status": "correct"})
            prev, last_ok = text, norm(text)
            if first_error is None:
                accepted.append(text)
            if stmt:
                stated.extend(stmt[1])
                final_reached = True
        elif et in UNREADABLE:
            report.append({"text": text, "status": "unreadable"})
        else:
            partial = False
            if stmt:        # "x = 2" for a two-root equation: right, but not everything
                if hvals:
                    partial = all(_has(hvals, v) for v in stmt[1]) and len(stmt[1]) < len(hvals)
                else:
                    partial = et == "dropped_term"
            if partial:
                report.append({"text": text, "status": "partial"})
                stated.extend(stmt[1])
            else:
                report.append({"text": text, "status": "incorrect"})
                if first_error is None:
                    first_error, error_type = len(report) - 1, et

    # ---- completeness
    complete: Optional[bool]
    missing: Optional[int] = None
    if first_error is not None:
        complete = False
    elif not any(r["status"] in ("correct", "partial") for r in report):
        complete = None                      # nothing verifiable written yet
    elif hvals:
        found = [h for h in hvals if _has(stated, h)]
        complete = bool(stated) and len(found) == len(hvals)
        missing = len(hvals) - len(found) if stated else None
    else:
        complete = final_reached

    return {
        "lines": report, "first_error": first_error, "error_type": error_type,
        "accepted_lines": accepted, "final_reached": final_reached and first_error is None,
        "complete": complete, "missing": missing,
    }


def newest_for_hint(an: dict, previous_steps: list[str]) -> tuple[Optional[str], str, Optional[str]]:
    """-> (newest_line, status, error_type) for the hint level logic.

    Keeps the old rule: work that adds nothing new on top of the last accepted step is
    'none', otherwise a re-check would reset the hint level and 'stuck' would restart.
    """
    if an["first_error"] is not None:
        return an["lines"][an["first_error"]]["text"], "incorrect", an["error_type"]
    eq_lines = [r for r in an["lines"] if r["status"] in ("correct", "partial", "unreadable", "unchecked")]
    if not eq_lines:
        return None, "none", None
    last = eq_lines[-1]
    if last["status"] == "unreadable":
        return last["text"], "unclear", None
    if last["status"] == "unchecked":
        return None, "none", None
    if previous_steps and norm(last["text"]) == norm(previous_steps[-1]):
        return None, "none", None
    return last["text"], "correct", None


def report_text(an: dict) -> str:
    """One-line-per-statement summary for the tutor prompt. Contains no answer values."""
    names = {"correct": "OK", "incorrect": "WRONG", "partial": "RIGHT BUT INCOMPLETE",
             "unreadable": "could not read", "unchecked": "not checked", "note": "note", "repeat": "(copy)"}
    out = [f"Line {i + 1} [{names[r['status']]}]: {r['text'][:80]}" for i, r in enumerate(an["lines"])]
    if an["complete"] is True:
        out.append("COMPLETENESS: the solution is complete and the final answer is stated.")
    elif an["complete"] is False and an["first_error"] is None:
        if an["missing"]:
            out.append(f"COMPLETENESS: INCOMPLETE - {an['missing']} more solution(s) still to be found "
                       "and stated. Never say what they are.")
        else:
            out.append("COMPLETENESS: INCOMPLETE - the final answer is not stated yet.")
    return "\n".join(out) or "(no equation lines)"


def verdict_of(an: dict, states_answer: Optional[bool] = None) -> str:
    """complete | incomplete | incorrect | unclear"""
    if an["first_error"] is not None:
        return "incorrect"
    if an["complete"] is True:
        return "complete"
    if an["complete"] is False:
        return "incomplete"
    if states_answer is True:       # fallback for word problems the verifier cannot chain
        return "complete"
    return "unclear"