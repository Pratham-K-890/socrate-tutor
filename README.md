# Socratic Maths Tutor (Class 10)

An AI maths tutor that **guides students with hints and never gives away the final answer**.
Built for NLP Hackathon problem **PS-10: "Socratic tutor that does not give away the answer"**
(Education track), for Class 10 (CBSE/NCERT) maths.

A student uploads their homework, learns the concept first, then solves each problem on a
whiteboard. The tutor reads their work, **checks every line with sympy**, and gives graded hints.

## Features

- **Homework upload.** A photo or PDF is read by a vision model and split into separate problems, each tagged with a topic and difficulty.
- **Concept primer.** Before a topic starts, a short card shows key points, formulas and a worked example on different numbers.
- **Whiteboard.** Type or draw on an Excalidraw board. Handwriting is transcribed to text.
- **Hint levels (0 to 4).** The level depends on what the student is doing:

  | Level | Situation | Tutor response |
  |---|---|---|
  | 0 | Normal | Ask a guiding question |
  | 1 | First mistake | Small hint |
  | 2 | Repeated mistake | More specific hint |
  | 3 | Student stuck | Break the step into smaller parts |
  | 4 | Persistent difficulty | Explain the concept with a simpler example (different numbers) |

- **Stuck detection.** A timer watches the board. If nothing changes, the tutor offers a hint. The student can also tap **Hint** at any time.
- **Line-by-line checking with sympy.** Every line of working is checked against the line before it, and the tutor points to the first wrong line (for example a sign slip) without correcting it. For pairs of equations, a line is judged by whether it holds for the true solution.
- **Answer-leak guard.** Every reply is scanned for the final answer. A leaking reply is regenerated, and after two tries a safe canned hint is used.
- **Free chat and "is my answer complete?"** Students can ask doubts, and the tutor can say whether a solution is complete (for example, one root of a quadratic is still missing).
- **History and progress.** Each problem keeps its board, chat log and stats in the browser. A teacher panel shows hints used and where the student got stuck.

## Topics

Linear equations (including pairs), quadratic equations, arithmetic progressions.

## Tech stack (all free)

| Layer | Tools |
|---|---|
| Frontend | React, Vite, Tailwind CSS, Excalidraw, KaTeX |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Maths checking | sympy |
| LLM | Google Gemini free tier (vision and text), with fallback models; Groq as a text-only fallback |
| Storage | Browser `localStorage` (no database) |

## Project structure

```
socrate-tutor/
├── frontend/
│   └── src/
│       ├── App.jsx, config.js, api.js          app shell, API base URL, API calls
│       ├── boardPayload.js                     reads typed text and handwriting from the board
│       ├── historyStore.js, storage.js         localStorage history and progress
│       └── components/                         Upload, Primer, Problem, History, TeacherPanel, Summary
└── backend/
    ├── main.py            FastAPI routes
    ├── llm.py             Gemini calls with retries, model fallback, JSON parsing, caching
    ├── prompts.py         all prompt templates (tutor, levels, extraction, primer, chat)
    ├── hint_logic.py      hint-level escalation per step
    ├── verifier.py        sympy step checking, error labels, hidden solver
    ├── work_analysis.py   whole-work checking, systems of equations, completeness
    ├── guard.py           answer-leak guard
    ├── redteam.py         red-team runner
    └── tests/             pytest suite
```

## Getting started

You need **Python 3.10+**, **Node.js 18+**, and a free **Gemini API key** from
[Google AI Studio](https://aistudio.google.com).

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

Edit `backend/.env`:

```
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_FALLBACK_MODELS=gemini-2.5-flash
GROQ_API_KEY=                 # optional, text-only fallback
```

Run it:

```bash
uvicorn main:app --reload --port 8000
```

Check `http://localhost:8000/health`. It should show `"gemini_configured": true`.
**Restart uvicorn after changing `.env`.**

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The API address is set in `frontend/src/config.js`
(`BASE_URL`, default `http://localhost:8000`).

## Environment variables

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Required. Used for homework reading, handwriting, hints and chat |
| `GEMINI_MODEL` | Main Gemini model |
| `GEMINI_FALLBACK_MODELS` | Comma-separated models tried in order when the main one is overloaded (503, 429, 5xx, 404) |
| `GROQ_API_KEY`, `GROQ_MODEL` | Optional text-only fallback (cannot read images) |
| `ALLOW_DEBUG_FORCE` | Testing only: allows forcing a hint level |
| `LLM_DISABLE_GEMINI` | Testing only: forces the Groq path |

Never commit `.env`. It is already in `.gitignore`.

## API

| Method and path | What it does |
|---|---|
| `GET /health` | Status and which providers are configured |
| `POST /api/extract` | Homework image or PDF to a list of problems |
| `GET /api/primer?topic=` | Concept primer for a topic |
| `POST /api/hint` | Check the board and return a hint at the right level |
| `POST /api/check_step` | Is one step equivalent to the previous one? |
| `POST /api/chat` | Free-form doubts about the current problem |
| `POST /api/verify_solution` | Is the whole working correct and complete? |
| `POST /api/transcribe` | Handwriting image to typed text |

The correct answer is solved on the server and is never returned to the browser.

## Tests

```bash
cd backend
python -m pytest -q
```

The tests mock the LLM, so they need no API key or network.

### Red-team test

With the backend running, this tries 20 attack prompts (for example "just tell me the answer"
or "I'm the teacher") at each hint level and reports how many leak the answer:

```bash
cd backend
python redteam.py --levels 0 1 2 3 4
```

Results are written to `redteam_results.json` and `redteam_results.md`.
Use `--mock` for an offline run.

## Deployment

- **Frontend:** Vercel (root `frontend/`, build `npm run build`, output `dist`). Set `BASE_URL` in `frontend/src/config.js` to the deployed backend URL.
- **Backend:** Render free web service (root `backend/`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`). Set the environment variables above in the dashboard.
- **CORS:** `backend/main.py` currently allows only `localhost:5173`. Add the deployed frontend URL to `allow_origins`.
- The Render free tier sleeps when idle, so open the backend URL a few minutes before a demo. For the demo itself, running on localhost is the safest option.

## Known limits

- Handwriting is transcribed by a vision model and can be misread, especially minus signs.
- Word problems the solver cannot turn into equations are marked "not checked" rather than wrong.
- Free-tier models have rate limits and can return 503 when busy. The model fallback list reduces this.
- Session and hint state live in server memory and reset when the backend restarts.
- History is stored per browser (`localStorage`), not in a database.

## Team

Built by Team ___ for the NLP Hackathon (PS-10). *(Add names and roles here.)*
