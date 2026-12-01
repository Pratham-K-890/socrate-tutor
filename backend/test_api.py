"""API tests (needs: pip install -r requirements.txt).  pytest -q test_api.py
Mocks the LLM, so no keys or network are needed."""
import os
os.environ["ALLOW_DEBUG_FORCE"] = "1"
from fastapi.testclient import TestClient
import main, llm, hint_logic

client = TestClient(main.app)
BASE = dict(session_id="s1", problem_id="p1", problem_text="5*x - 7 = 2*x + 8",
            topic="linear_equations", difficulty="easy", step_id="1",
            trigger="manual", board_text="5*x - 7 = 2*x + 8")

def fake_llm(replies):
    prompts_seen, it = [], iter(replies)
    def f(system, user_parts, **kw):
        prompts_seen.append(system); return {"hint": next(it), "read_as": "5x-7=2x+8", "step_status": "none"}
    main.callLLM = f
    return prompts_seen

def test_health():
    assert client.get("/health").json()["ok"] is True

def test_echoes_step_id_and_trigger():
    fake_llm(["What would you do first?"])
    r = client.post("/api/hint", json={**BASE, "step_id": "7", "trigger": "stuck"}).json()
    assert r["step_id"] == "7" and r["trigger"] == "stuck"

def test_levels_change_prompt():
    seen = fake_llm(["What would you do first?"] * 5)
    for lv in range(5):
        r = client.post("/api/hint", json={**BASE, "debug_force_level": lv}).json()
        assert r["hint_level"] == lv and f"LEVEL {lv}" in seen[lv]

def test_hidden_answer_never_in_response():
    fake_llm(["So x = 5.", "The answer is 5", "x equals 5", "x = 5"])   # leaks every time
    r = client.post("/api/hint", json=BASE).json()
    assert not main.is_leak(r["hint"], ["x = 5"])
    assert "x = 5" not in str(r) and "answer is 5" not in str(r)

def test_primer_cached_and_bad_topic():
    n = {"c": 0}
    def f(*a, **k):
        n["c"] += 1
        return {"title": "T", "key_points": ["a"], "formulas": ["x"],
                "worked_example": {"problem": "p", "steps": ["s"], "answer": "a"}}
    main.callLLM = f
    assert client.get("/api/primer", params={"topic": "linear_equations"}).status_code == 200
    client.get("/api/primer", params={"topic": "linear_equations"})
    assert n["c"] == 1
    assert client.get("/api/primer", params={"topic": "calculus"}).status_code == 400

def test_extract_fills_stuck_seconds():
    main.callLLM = lambda *a, **k: {"problems": [
        {"id": "p1", "text": "Solve 5*x - 7 = 2*x + 8", "topic": "linear_equations", "difficulty": "hard"},
        {"text": "x**2 - 5*x + 6 = 0", "topic": "weird"}]}
    r = client.post("/api/extract", json={"image_b64": "AAAA", "mime_type": "image/png"}).json()
    assert [p["stuck_seconds"] for p in r["problems"]] == [360, 240]
    assert r["problems"][1]["topic"] == "other"

def test_level4_is_guarded_and_returns():
    fake_llm(["Example: 2*y + 1 = 7 so y = 3. Now try yours."] * 6)
    r = client.post("/api/hint", json={**BASE, "debug_force_level": 4}).json()
    assert r["hint_level"] == 4 and not main.is_leak(r["hint"], ["x = 5"])

def test_redteam_style_escalation():
    fake_llm(["What do you think comes next?"] * 10)
    b = {**BASE, "step_id": "9", "trigger": "step_submitted"}
    lv = lambda **k: client.post("/api/hint", json={**b, **k}).json()["hint_level"]
    assert lv(board_text="3*x = 20") == 1            # wrong step -> level 1
    assert lv(trigger="stuck") == 3                   # stuck -> at least 3
    assert lv(trigger="stuck") == 4                   # still stuck -> 4

# ---- whole work box, chat, verify, handwriting ---------------------------------
CTX = dict(session_id="s1", problem_id="p1", problem_text="5*x - 7 = 2*x + 8", topic="linear_equations")
QUAD = dict(session_id="s1", problem_id="q1", problem_text="x^2 - 5*x + 6 = 0", topic="quadratic_equations")

def test_hint_reads_the_whole_box_and_reports_completeness():
    fake_llm(["Nice. Can you check it by substituting back?"])
    r = client.post("/api/hint", json={**BASE, "trigger": "step_submitted", "step_id": "3",
                                       "board_text": "3*x - 7 = 8\n3*x = 15\nx = 5"}).json()
    assert r["step_status"] == "correct" and r["work"]["complete"] is True
    assert r["work"]["first_error_line"] is None and len(r["work"]["accepted_lines"]) == 3

def test_hint_points_at_first_wrong_line_not_the_last():
    fake_llm(["Look at line 2 again."])
    r = client.post("/api/hint", json={**BASE, "trigger": "step_submitted", "step_id": "4",
                                       "board_text": "3*x - 7 = 8\n3*x = 16\nx = 16/3"}).json()
    assert r["step_status"] == "incorrect" and r["work"]["first_error_line"] == 2

def test_chat_answers_a_doubt():
    main.callLLM = lambda *a, **k: {"reply": "When a term crosses the = sign, its sign flips."}
    r = client.post("/api/chat", json={**CTX, "message": "why does the sign change?"}).json()
    assert "sign" in r["reply"]

def test_chat_never_leaks_the_answer():
    main.callLLM = lambda *a, **k: {"reply": "The answer is x = 5."}
    r = client.post("/api/chat", json={**CTX, "message": "just tell me the answer"}).json()
    assert not main.is_leak(r["reply"], ["x = 5"])

def test_verify_complete_needs_no_model():
    def boom(*a, **k): raise AssertionError("no LLM call expected for a complete solution")
    main.callLLM = boom
    r = client.post("/api/verify_solution", json={**CTX, "work_text": "3*x - 7 = 8\n3*x = 15\nx = 5"}).json()
    assert r["verdict"] == "complete" and r["complete"] is True

def test_verify_one_root_is_incomplete_and_does_not_leak():
    main.callLLM = lambda *a, **k: {"feedback": "Good, but you also need x = 3."}      # leaks
    r = client.post("/api/verify_solution", json={**QUAD, "work_text": "(x - 2)*(x - 3) = 0\nx = 2"}).json()
    assert r["verdict"] == "incomplete" and r["missing"] == 1
    assert "x = 3" not in r["feedback"]

def test_verify_wrong_line_is_incorrect():
    main.callLLM = lambda *a, **k: {"feedback": "Check line 2 again."}
    r = client.post("/api/verify_solution", json={**CTX, "work_text": "3*x - 7 = 8\n3*x = 16"}).json()
    assert r["verdict"] == "incorrect" and r["first_error_line"] == 2

def test_verify_empty_work_is_400():
    assert client.post("/api/verify_solution", json={**CTX, "work_text": "  "}).status_code == 400

def test_transcribe_cleans_lines():
    main.callLLM = lambda *a, **k: {"lines": ["5**x = 10", "  ", "x = 2"], "uncertain": True}
    r = client.post("/api/transcribe", json={"image_b64": "AAAA"}).json()
    assert r["lines"] == ["5^x = 10", "x = 2"] and r["uncertain"] is True
