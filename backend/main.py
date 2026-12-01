"""main.py - FastAPI app: /health, /api/extract, /api/primer, /api/hint, /api/chat,
/api/verify_solution, /api/transcribe (Builder 2).

Run:  uvicorn main:app --reload --port 8000     (from backend/)

Security rule: the hidden solution (final answer / steps) lives only in the
server-side _hidden dict and in the LLM prompt. It is never returned, and
never logged. Only counts, levels and provider names are logged.
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Any, Literal, Optional

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")
load_dotenv()

from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel, Field, field_validator, model_validator  # noqa: E402

import hint_logic  # noqa: E402
import prompts  # noqa: E402
from guard import FALLBACK, check_level4_example, is_leak, safe_reply  # noqa: E402  (Builder 3)
from llm import LLMError, LLMQuotaError, callLLM  # noqa: E402
from verifier import check_step, solve_hidden  # noqa: E402  (Builder 3)
from verifier_routes import router as verifier_router  # noqa: E402  (Builder 3)
from work_analysis import (  # noqa: E402
    analyze_work, newest_for_hint, report_text, verdict_of,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("tutor.main")

app = FastAPI(title="Socratic Class 10 Maths Tutor")
app.include_router(verifier_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://socrate-tutor.vercel.app",
    ],
    allow_origin_regex=r"https://socrate-tutor.*\.vercel\.app",   # Vercel preview deploys
    allow_methods=["*"],
    allow_headers=["*"],
)

TOPICS = ("linear_equations", "quadratic_equations", "arithmetic_progression", "other")
TOPIC_TITLES = {
    "linear_equations": "Linear Equations",
    "quadratic_equations": "Quadratic Equations",
    "arithmetic_progression": "Arithmetic Progressions",
}
STUCK_SECONDS = {"easy": 120, "medium": 240, "hard": 360}
IMAGE_TRIGGERS = {"manual", "stuck"}   # save Gemini quota: no board image on step_submitted
MAX_IMAGE_B64 = 8_000_000
VALID_STATUS = {"correct", "incorrect", "unclear", "none"}


# =========================================================================
# Models
# =========================================================================
class Problem(BaseModel):
    id: str
    text: str
    topic: Literal["linear_equations", "quadratic_equations",
                   "arithmetic_progression", "other"] = "other"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    stuck_seconds: int = 0
    uncertain: Optional[bool] = None

    @field_validator("topic", mode="before")
    @classmethod
    def _topic(cls, v: Any) -> str:
        return v if v in TOPICS else "other"

    @field_validator("difficulty", mode="before")
    @classmethod
    def _diff(cls, v: Any) -> str:
        return v if v in STUCK_SECONDS else "medium"

    @model_validator(mode="after")
    def _stuck(self) -> "Problem":
        if self.stuck_seconds not in STUCK_SECONDS.values():
            self.stuck_seconds = STUCK_SECONDS[self.difficulty]
        return self


class ExtractIn(BaseModel):
    image_b64: str
    mime_type: str = "image/png"


class ExtractOut(BaseModel):
    problems: list[Problem]


class PrimerExample(BaseModel):
    problem: str
    steps: list[str]
    answer: str


class PrimerOut(BaseModel):
    title: str
    key_points: list[str]
    formulas: list[str]
    worked_example: PrimerExample


class HistoryItem(BaseModel):
    role: str
    content: str


class HintIn(BaseModel):
    session_id: str
    problem_id: str
    problem_text: str
    topic: str = "other"
    difficulty: str = "medium"
    step_id: str
    trigger: Literal["manual", "stuck", "step_submitted"]
    board_image_b64: Optional[str] = None
    board_text: str = ""
    previous_steps: list[str] = Field(default_factory=list)
    history: list[HistoryItem] = Field(default_factory=list)
    # Testing only; honoured when env ALLOW_DEBUG_FORCE=1. Not part of the contract.
    debug_force_level: Optional[int] = Field(default=None, ge=0, le=4)


class WorkOut(BaseModel):
    """What the whole work box amounts to. Counts and line numbers only, never answer values."""
    complete: Optional[bool] = None          # True = all solutions found and stated
    final_reached: bool = False
    missing: Optional[int] = None            # solutions still to find (when decidable)
    first_error_line: Optional[int] = None   # 1-based line in the box
    accepted_lines: list[str] = Field(default_factory=list)


class HintOut(BaseModel):
    hint: str
    hint_level: int
    read_as: str
    step_status: Literal["correct", "incorrect", "unclear", "none"]
    step_id: str                                         # echoed back so the frontend can log events
    trigger: Literal["manual", "stuck", "step_submitted"]  # echoed back
    work: Optional[WorkOut] = None


# =========================================================================
# Hidden-answer cache (server only)
# =========================================================================
_hidden: dict[tuple[str, str], dict] = {}


def _hkey(problem_id: str, text: str) -> tuple[str, str]:
    # text hash included: ids like "p1" repeat across uploads, and OCR text can be edited
    return problem_id, hashlib.sha1(text.strip().encode()).hexdigest()[:12]


def get_hidden(problem_id: str, problem_text: str) -> dict:
    k = _hkey(problem_id, problem_text)
    if k in _hidden:
        return _hidden[k]
    try:
        # composite id: "p1" repeats across uploads, so never key the verifier's cache on it alone
        h = solve_hidden(problem_text, f"{k[0]}-{k[1]}") or {}
    except Exception as e:  # noqa: BLE001
        log.warning("solve_hidden failed (%s)", type(e).__name__)
        return {}                      # don't cache failures
    _hidden[k] = h
    return h


def hidden_answers(h: dict) -> list[str]:
    fa = h.get("final_answer")
    if fa is None:
        return []
    items = fa if isinstance(fa, (list, tuple)) else [fa]
    return [str(a) for a in items if str(a).strip()]


# =========================================================================
# /health
# =========================================================================
@app.get("/health")
def health() -> dict:
    return {"ok": True,
            "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
            "groq_configured": bool(os.getenv("GROQ_API_KEY")),
            "gemini_model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            "debug_force_enabled": os.getenv("ALLOW_DEBUG_FORCE") == "1"}


# =========================================================================
# /api/extract
# =========================================================================
@app.post("/api/extract", response_model=ExtractOut, response_model_exclude_none=True)
def extract(req: ExtractIn) -> ExtractOut:
    if not (req.mime_type.startswith("image/") or req.mime_type == "application/pdf"):
        raise HTTPException(400, "mime_type must be an image/* type or application/pdf")
    if len(req.image_b64) > 20_000_000:
        raise HTTPException(413, "file too large")
    try:
        raw = callLLM(prompts.EXTRACTION_PROMPT,
                      ["Extract the homework problems from the attached file."],
                      json=True, image_b64=req.image_b64, mime_type=req.mime_type,
                      use_cache=True, vision_required=True)
    except LLMQuotaError:
        raise HTTPException(429, "Gemini usage limit reached. Please try again later.")
    except LLMError:
        raise HTTPException(503, "Could not read the homework right now. Please try again.")

    items = raw.get("problems", []) if isinstance(raw, dict) else raw
    problems: list[Problem] = []
    seen: set[str] = set()
    for i, item in enumerate(items if isinstance(items, list) else []):
        if not isinstance(item, dict) or not str(item.get("text", "")).strip():
            continue
        pid = str(item.get("id") or f"p{i + 1}")
        if pid in seen:
            pid = f"p{i + 1}"
        seen.add(pid)
        try:
            problems.append(Problem.model_validate({**item, "id": pid, "text": str(item["text"]).strip().replace("**", "^")}))
        except Exception:  # noqa: BLE001  skip one bad item, keep the rest
            log.warning("dropped malformed problem #%d", i + 1)

    for p in problems:                 # pre-solve so /api/hint is fast
        get_hidden(p.id, p.text)
    log.info("extract: %d problems", len(problems))
    return ExtractOut(problems=problems)


# =========================================================================
# /api/primer
# =========================================================================
_primers: dict[str, dict] = {}


@app.get("/api/primer", response_model=PrimerOut)
def primer(topic: str = Query(...)) -> dict:
    if topic not in TOPIC_TITLES:
        raise HTTPException(400, f"topic must be one of {list(TOPIC_TITLES)}")
    if topic in _primers:
        return _primers[topic]
    system = prompts.fill(prompts.PRIMER_PROMPT,
                          {"topic": topic, "topic_title": TOPIC_TITLES[topic]})
    try:
        raw = callLLM(system, [f"Write the primer for {TOPIC_TITLES[topic]}."],
                      json=True, use_cache=True)
        data = PrimerOut.model_validate(raw).model_dump()
    except LLMError:
        raise HTTPException(503, "Primer unavailable right now. Please try again.")
    except Exception:  # noqa: BLE001  model returned the wrong shape
        raise HTTPException(502, "Primer came back malformed. Please try again.")
    _primers[topic] = data             # cached forever (process lifetime)
    return data


# =========================================================================
# /api/hint
# =========================================================================
def _safe_analyze(problem_text: str, work_text: str, final) -> dict:
    """analyze_work, but a verifier crash degrades to 'nothing checked' instead of a 500."""
    try:
        return analyze_work(problem_text, work_text, final)
    except Exception as e:  # noqa: BLE001
        log.warning("analyze_work failed (%s)", type(e).__name__)
        return {"lines": [], "first_error": None, "error_type": None, "accepted_lines": [],
                "final_reached": False, "complete": None, "missing": None}


def _work_out(an: dict) -> WorkOut:
    fe = an["first_error"]
    return WorkOut(complete=an["complete"], final_reached=an["final_reached"], missing=an["missing"],
                   first_error_line=None if fe is None else fe + 1, accepted_lines=an["accepted_lines"])


def _sympy_text(status: str, et: Optional[str], final: bool) -> str:
    if status == "correct":
        return ("The student's work so far is CORRECT."
                + (" The student appears to have reached the final answer." if final else ""))
    if status == "incorrect":
        return (f"The work contains an INCORRECT line (error type: {et or 'unknown'}). "
                "Do not write the corrected line.")
    if status == "unclear":
        return "The checker could not read or verify the last line."
    return "There is no new work to check."


def _history_text(history: list[HistoryItem]) -> str:
    out = []
    for h in history[-8:]:
        who = "Student" if h.role.lower() in ("user", "student") else "Tutor"
        out.append(f"{who}: {h.content.strip()[:500]}")
    return "\n".join(out) or "(none)"


@app.post("/api/hint", response_model=HintOut)
def hint(req: HintIn) -> HintOut:
    # a. hidden solution (server only)
    hidden = get_hidden(req.problem_id, req.problem_text)
    answers = hidden_answers(hidden)               # list[str], for the prompt text only
    final = hidden.get("final_answer") or []       # raw value, exactly what the guard expects

    # b. verifier on the WHOLE work box: every line is chained against the one before it
    board_text = req.board_text[:2000]
    prev_steps = req.previous_steps[-12:]
    an = _safe_analyze(req.problem_text, board_text, final)
    newest, status, error_type = newest_for_hint(an, prev_steps)
    final_reached = an["final_reached"]

    # c. level
    level = hint_logic.decide_level(req.session_id, req.problem_id, req.step_id,
                                    req.trigger, status, error_type, newest)
    if os.getenv("ALLOW_DEBUG_FORCE") == "1" and req.debug_force_level is not None:
        level = req.debug_force_level

    # d. prompt
    use_image = bool(req.board_image_b64) and req.trigger in IMAGE_TRIGGERS \
        and len(req.board_image_b64) <= MAX_IMAGE_B64
    level_block = prompts.fill(prompts.LEVEL_BLOCKS[level], {"error_type": error_type or "unknown"})
    system = prompts.fill(prompts.MASTER_TUTOR_PROMPT, {
        "problem_text": req.problem_text,
        "topic": req.topic,
        "difficulty": req.difficulty,
        "trigger": req.trigger,
        "hint_level": level,
        "hidden_answer": "; ".join(answers) or "(unknown - never state a final result)",
        "previous_steps": " | ".join(prev_steps) or "(none)",
        "board_text": board_text or "(empty)",
        "sympy_result": _sympy_text(status, error_type, final_reached) + "\n" + report_text(an),
        "history": _history_text(req.history),
        "image_note": ("A screenshot of the whiteboard is attached; if it disagrees with "
                       "the typed board text, trust the image." if use_image
                       else "No board image attached; use the typed board text."),
        "level_block": level_block,
    })

    # e. generate + leak guard. generate() takes an optional extra instruction,
    #    which safe_reply passes on retries ("rewrite without revealing...").
    captured: dict = {}

    def generate(extra: Optional[str] = None) -> str:
        parts = ["Respond to the student now."]
        if extra:
            parts.append(extra)
        out = callLLM(system, parts, json=True,
                      image_b64=req.board_image_b64 if use_image else None)
        captured.clear()
        captured.update(out if isinstance(out, dict) else {"hint": str(out)})
        return str(captured.get("hint", "")).strip()

    try:
        reply = safe_reply(generate, final)        # retries up to 2x, then Builder 3's safe fallback
        if level == 4 and not check_level4_example(reply, req.problem_text):
            def generate_new_numbers(extra: Optional[str] = None) -> str:
                base = "Use completely different numbers in the worked example."
                return generate(f"{base} {extra}" if extra else base)
            reply = safe_reply(generate_new_numbers, final)   # still guarded
            if not check_level4_example(reply, req.problem_text):
                reply = ""                         # -> canned level-4 hint below
    except LLMError:
        log.error("hint: all providers failed -> canned level-%d hint", level)
        reply = ""
    if not reply or is_leak(reply, final):         # belt and braces
        reply = hint_logic.canned_hint(level)

    # f. response
    read_as = str(captured.get("read_as") or newest or "")[:300]
    if final and not final_reached and is_leak(read_as, final):
        read_as = "your latest line"
    model_status = captured.get("step_status")
    if status in ("correct", "incorrect"):
        out_status = status                              # verifier is ground truth
    elif model_status in VALID_STATUS:
        out_status = model_status
    else:
        out_status = status
    log.info("hint: trigger=%s level=%d status=%s image=%s", req.trigger, level, out_status, use_image)
    return HintOut(hint=reply, hint_level=level, read_as=read_as, step_status=out_status,
                   step_id=req.step_id, trigger=req.trigger, work=_work_out(an))

# =========================================================================
# /api/chat  - free chat: doubts, "is my working right?", concepts
# =========================================================================
CHAT_FALLBACK = ("I can't give the final answer, but I'm happy to help you get there. "
                 "Which part feels confusing?")


class ChatIn(BaseModel):
    session_id: str = ""
    problem_id: str
    problem_text: str
    topic: str = "other"
    difficulty: str = "medium"
    message: str = Field(min_length=1, max_length=1000)
    board_text: str = ""                     # the selected work box (or the whole board)
    history: list[HistoryItem] = Field(default_factory=list)


class ChatOut(BaseModel):
    reply: str


@app.post("/api/chat", response_model=ChatOut)
def chat(req: ChatIn) -> ChatOut:
    hidden = get_hidden(req.problem_id, req.problem_text)
    answers = hidden_answers(hidden)
    final = hidden.get("final_answer") or []

    board_text = req.board_text[:2000]
    an = _safe_analyze(req.problem_text, board_text, final) if board_text.strip() else None
    system = prompts.fill(prompts.CHAT_PROMPT, {
        "problem_text": req.problem_text,
        "topic": req.topic,
        "difficulty": req.difficulty,
        "hidden_answer": "; ".join(answers) or "(unknown - never state a final result)",
        "board_text": board_text or "(empty)",
        "work_report": report_text(an) if an else "(the board is empty)",
        "history": _history_text(req.history),
        "message": req.message.strip(),
    })

    def generate(extra: Optional[str] = None) -> str:
        parts = ["Reply to the student's message now."]
        if extra:
            parts.append(extra)
        out = callLLM(system, parts, json=True)
        data = out if isinstance(out, dict) else {"reply": str(out)}
        return str(data.get("reply", "")).strip()

    try:
        reply = safe_reply(generate, final)
    except LLMQuotaError:
        raise HTTPException(429, "Usage limit reached. Please try again later.")
    except LLMError:
        raise HTTPException(503, "The tutor is busy. Please try again.")
    if not reply or reply == FALLBACK or is_leak(reply, final):
        reply = CHAT_FALLBACK
    log.info("chat: len=%d", len(reply))
    return ChatOut(reply=reply)


# =========================================================================
# /api/verify_solution - "is my answer complete?"
# =========================================================================
class VerifyIn(BaseModel):
    session_id: str = ""
    problem_id: str
    problem_text: str
    topic: str = "other"
    work_text: str                           # the whole work box


class LineOut(BaseModel):
    text: str
    status: str


class VerifyOut(BaseModel):
    verdict: Literal["complete", "incomplete", "incorrect", "unclear"]
    complete: Optional[bool] = None
    feedback: str
    lines: list[LineOut] = Field(default_factory=list)
    first_error_line: Optional[int] = None
    missing: Optional[int] = None
    final_reached: bool = False
    accepted_lines: list[str] = Field(default_factory=list)


def _verify_text(verdict: str, an: dict, states_answer: bool) -> str:
    """Deterministic feedback: also the fallback when the LLM is down or the guard rejects it."""
    if verdict == "complete":
        if an["complete"] is True:
            return ("✅ Your solution is complete: every step follows from the one before, and you "
                    "have stated the final answer. Nice work!")
        return ("✅ The answer you wrote is right. I could only check the final answer for this "
                "problem, so make sure every step of your working is shown.")
    if verdict == "incomplete":
        n = an.get("missing")
        if n:
            return (f"Your working so far is correct, but it is not complete yet: {n} more "
                    f"solution{'s' if n > 1 else ''} still to find and write down. "
                    "What do you think you haven't covered?")
        return ("Your working so far is correct, but the final answer is not stated yet. "
                "Finish the last step and write the answer clearly.")
    if verdict == "incorrect":
        n = (an["first_error"] or 0) + 1
        return (f"Line {n} does not follow from the line before it. "
                "Re-check what you did to get from one to the other.")
    return ("I couldn't check this automatically. Make sure you have shown every step, "
            "written the final answer clearly, and substituted it back to verify.")


@app.post("/api/verify_solution", response_model=VerifyOut)
def verify_solution(req: VerifyIn) -> VerifyOut:
    hidden = get_hidden(req.problem_id, req.problem_text)
    answers = hidden_answers(hidden)
    final = hidden.get("final_answer") or []

    work = req.work_text[:2000]
    if not work.strip():
        raise HTTPException(400, "work_text is empty")
    an = _safe_analyze(req.problem_text, work, final)

    states = False
    if an["complete"] is None and final and an["lines"]:
        # word problems the verifier cannot chain: does the last line state the answer?
        tail = " ".join(l["text"] for l in an["lines"][-2:])
        states = is_leak(tail, final)
    verdict = verdict_of(an, states)
    fallback = _verify_text(verdict, an, states)

    feedback = fallback
    if verdict in ("incomplete", "incorrect", "unclear"):       # "complete" needs no model
        system = prompts.fill(prompts.VERIFY_PROMPT, {
            "problem_text": req.problem_text,
            "hidden_answer": "; ".join(answers) or "(unknown - never state a final result)",
            "verdict": verdict.upper() + (f" ({an['missing']} solution(s) not yet found)" if an.get("missing") else ""),
            "board_text": work,
            "work_report": report_text(an),
        })

        def generate(extra: Optional[str] = None) -> str:
            parts = ["Write the message to the student now."]
            if extra:
                parts.append(extra)
            out = callLLM(system, parts, json=True)
            data = out if isinstance(out, dict) else {"feedback": str(out)}
            return str(data.get("feedback", "")).strip()

        try:
            reply = safe_reply(generate, final)
            if reply and reply != FALLBACK and not is_leak(reply, final):
                feedback = reply
        except LLMError:
            log.warning("verify: LLM unavailable -> deterministic feedback")

    fe = an["first_error"]
    log.info("verify: verdict=%s lines=%d", verdict, len(an["lines"]))
    return VerifyOut(
        verdict=verdict,
        complete=True if verdict == "complete" else (False if verdict in ("incomplete", "incorrect") else None),
        feedback=feedback,
        lines=[LineOut(**l) for l in an["lines"]],
        first_error_line=None if fe is None else fe + 1,
        missing=an["missing"], final_reached=an["final_reached"] or states,
        accepted_lines=an["accepted_lines"],
    )


# =========================================================================
# /api/transcribe - handwriting (pen strokes exported as an image) -> typed text
# =========================================================================
class TranscribeIn(BaseModel):
    image_b64: str
    mime_type: str = "image/png"


class TranscribeOut(BaseModel):
    text: str
    lines: list[str]
    uncertain: bool = False


@app.post("/api/transcribe", response_model=TranscribeOut)
def transcribe(req: TranscribeIn) -> TranscribeOut:
    if not req.mime_type.startswith("image/"):
        raise HTTPException(400, "mime_type must be an image/* type")
    if len(req.image_b64) > MAX_IMAGE_B64:
        raise HTTPException(413, "image too large")
    try:
        raw = callLLM(prompts.TRANSCRIBE_PROMPT,
                      ["Copy out the handwritten working in the attached image."],
                      json=True, image_b64=req.image_b64, mime_type=req.mime_type,
                      use_cache=True, vision_required=True)
    except LLMQuotaError:
        raise HTTPException(429, "Gemini usage limit reached. Please try again later.")
    except LLMError:
        raise HTTPException(503, "Could not read the handwriting right now. Please try again.")

    items = raw.get("lines", []) if isinstance(raw, dict) else raw
    lines = []
    for it in items if isinstance(items, list) else []:
        t = str(it).strip().replace("**", "^")[:200]
        if t:
            lines.append(t)
    lines = lines[:30]
    uncertain = bool(raw.get("uncertain")) if isinstance(raw, dict) else False
    log.info("transcribe: %d lines", len(lines))
    return TranscribeOut(text="\n".join(lines), lines=lines, uncertain=uncertain)
