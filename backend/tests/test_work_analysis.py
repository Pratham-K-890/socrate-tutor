import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
pytest.importorskip("sympy")

from work_analysis import analyze_work, newest_for_hint, verdict_of, split_lines

LIN = "5*x - 7 = 2*x + 8"
QUAD = "x^2 - 5*x + 6 = 0"


def statuses(an):
    return [l["status"] for l in an["lines"]]


def test_whole_box_complete_linear():
    an = analyze_work(LIN, "3*x - 7 = 8\n3*x = 15\nx = 5", "x = 5")
    assert statuses(an) == ["correct"] * 3
    assert an["complete"] is True and an["first_error"] is None and an["final_reached"]
    assert verdict_of(an) == "complete"


def test_first_error_is_reported_not_the_last_line():
    an = analyze_work(LIN, "3*x - 7 = 8\n3*x = 16\nx = 16/3", "x = 5")
    assert an["first_error"] == 1
    assert an["complete"] is False and verdict_of(an) == "incorrect"
    assert an["accepted_lines"] == ["3*x - 7 = 8"]


def test_one_root_of_two_is_incomplete_not_wrong():
    an = analyze_work(QUAD, "(x - 2)*(x - 3) = 0\nx = 2", "x = 2 or x = 3")
    assert an["first_error"] is None
    assert statuses(an)[-1] == "partial"
    assert an["complete"] is False and an["missing"] == 1
    assert verdict_of(an) == "incomplete"


def test_roots_on_separate_lines_are_combined():
    an = analyze_work(QUAD, "(x - 2)*(x - 3) = 0\nx = 2\nx = 3", ["x = 2 or x = 3"])
    assert an["complete"] is True and an["missing"] == 0


def test_both_roots_on_one_line():
    an = analyze_work(QUAD, "(x - 2)*(x - 3) = 0\nx = 2 or x = 3", "x = 2 or x = 3")
    assert an["complete"] is True


def test_no_final_line_yet():
    an = analyze_work(LIN, "3*x - 7 = 8\n3*x = 15", "x = 5")
    assert an["complete"] is False and verdict_of(an) == "incomplete"


def test_prose_numbering_and_copy_of_problem_are_ignored():
    an = analyze_work(LIN, "5*x - 7 = 2*x + 8\nStep 1: Subtract 2x: 3*x - 7 = 8\nTherefore x = 5", "x = 5")
    assert statuses(an) == ["repeat", "correct", "correct"]
    assert an["complete"] is True


def test_newest_for_hint_keeps_stuck_state():
    an = analyze_work(LIN, "3*x - 7 = 8", "x = 5")
    assert newest_for_hint(an, ["3*x - 7 = 8"]) == (None, "none", None)       # nothing new
    assert newest_for_hint(an, [])[1] == "correct"
    bad = analyze_work(LIN, "3*x - 7 = 8\n3*x = 16", "x = 5")
    line, status, et = newest_for_hint(bad, [])
    assert (line, status) == ("3*x = 16", "incorrect") and et


def test_empty_box():
    an = analyze_work(LIN, "", "x = 5")
    assert an["lines"] == [] and an["complete"] is None and verdict_of(an) == "unclear"


def test_split_lines_caps():
    assert len(split_lines("\n".join(["x = 1"] * 100))) == 25


def test_ap_final_line_without_underscore_is_recognised():
    from work_analysis import analyze_work
    an = analyze_work("The 10th term of AP 2, 7, 12, ...",
                      "a = 2, d = 5\na10 = 2 + 9*5\na10 = 47", "a_10 = 47")
    assert an["complete"] is True and an["final_reached"] is True


# --- regressions: pair of equations (two unknowns) ---------------------------------
SYS = "x + 2y = 7 and 3x - y = 7"
SYS_ANS = "x = 3, y = 2"


def test_system_correct_work_is_never_flagged_wrong():
    from work_analysis import analyze_work
    work = ("x+2y=7\n3x-y=7\nfrom 1st eqation\nx=7-2y\nsub from 2nd equation\n3(7-2y)-y=7\n"
            "21-6y-y=7\n21-7y=7\n21-7=7y\n14=7y\n14/7=7y/7\ny=2\nx=7-2(2)\nx=7-4\nx=3")
    an = analyze_work(SYS, work, SYS_ANS)
    assert an["first_error"] is None
    assert not any(r["status"] == "incorrect" for r in an["lines"])
    assert an["complete"] is True


def test_system_incomplete_and_wrong_lines():
    from work_analysis import analyze_work
    an = analyze_work(SYS, "x=7-2y\n3(7-2y)-y=7\n21-7y=7\ny=2", SYS_ANS)
    assert an["first_error"] is None and an["complete"] is False and an["missing"] == 1
    an = analyze_work(SYS, "x=7-2y\n3(7-2y)-y=7\n21-5y=7", SYS_ANS)
    assert an["first_error"] == 2 and an["error_type"] == "arithmetic_error"
    an = analyze_work(SYS, "x=7-2y\n3(7-2y)-y=7\n21-7y=7\ny=-2", SYS_ANS)
    assert an["first_error"] == 3 and an["error_type"] == "sign_error"


def test_system_without_known_answer_flags_nothing():
    from work_analysis import analyze_work
    an = analyze_work(SYS, "x=7-2y\n3(7-2y)-y=7\n21-7y=7", None)
    assert an["first_error"] is None and an["complete"] is None
    assert not any(r["status"] == "incorrect" for r in an["lines"])