import { useCallback, useEffect, useRef, useState } from 'react';
import { Excalidraw } from '@excalidraw/excalidraw';
import * as ExcalidrawLib from '@excalidraw/excalidraw';   // convertToExcalidrawElements, CaptureUpdateAction
import '@excalidraw/excalidraw/index.css';
import { Rich } from './Math';
import TeacherPanel from './TeacherPanel';
import { getBoardPayload, scopeOf, inkKey, exportInk } from '../boardPayload';
import { STUCK_OVERRIDE } from '../config';
import * as api from '../api';
import * as store from '../historyStore';

const TOPIC = { linear_equations: 'Linear equations', quadratic_equations: 'Quadratic equations',
                arithmetic_progression: 'Arithmetic progressions', other: 'Other' };
const WELCOME = { role: 'tutor', local: true,
  content: 'Write your work on the board: type it (text tool, press T) or write by hand (pen, press P) and press “Convert handwriting”. '
    + 'Click a box to check just that box, then press “Check my step”. You can also ask me a doubt in the box below.' };
const toUi = (c) => ({ role: c.role, content: c.text, level: c.hint_level, kind: c.kind, badge: c.badge });
const BADGE = {
  complete: ['Complete', 'bg-green-600'], incomplete: ['Not complete yet', 'bg-amber-500'],
  incorrect: ['Needs a fix', 'bg-margin'], unclear: ['Could not check', 'bg-ink/60'],
};
const LINE_MARK = { correct: '✓', partial: '✓', incorrect: '✗', unreadable: '?', unchecked: '·', note: '·', repeat: '·' };

export default function Problem({ problem, problems, index, total, sessionId, progress,
                                  onSolved, onHint, onNext, onHistoryChange }) {
  const [saved] = useState(() => store.getRecord(sessionId, problem.id));   // null the first time

  const [excal, setExcal] = useState(null);
  const [msgs, setMsgs] = useState(() => (saved?.chat?.length ? saved.chat.map(toUi) : [WELCOME]));
  const [busy, setBusy] = useState(false);
  const [offerHint, setOfferHint] = useState(false);
  const [draft, setDraft] = useState('');
  const [focus, setFocus] = useState({ mode: 'board', lines: 0, ink: 0 });   // what the tutor will read
  const [solved, setSolved] = useState(!!saved?.stats?.solved);
  const [lastRead, setLastRead] = useState(() => {
    const e = saved?.events?.[saved.events.length - 1];
    return e ? { read_as: e.read_as, step_status: e.step_status, hint_level: e.hint_level } : null;
  });

  const busyRef = useRef(false);
  const msgsRef = useRef(msgs); msgsRef.current = msgs;
  const steps = useRef(saved?.steps ? [...saved.steps] : []);
  const usedHint = useRef((saved?.stats?.hints_used || 0) > 0);
  const timer = useRef(); const deb = useRef(); const saveDeb = useRef();
  const lastSig = useRef('');
  const restored = useRef(false);
  const latest = useRef(null);
  const dirty = useRef(false);
  const t0 = useRef(Date.now());
  const chatEnd = useRef();
  const hintRef = useRef();
  const persistRef = useRef();
  const inkCache = useRef(new Map());          // stroke signature -> { text, uncertain }

  const changed = () => onHistoryChange?.();

  // ---- chat (persisted after every message) ----
  const add = (m) => {
    setMsgs((x) => [...x, m]);
    if (!m.error && !m.local) {
      store.appendChat(sessionId, problem, {
        role: m.role, text: m.content, ...(m.level !== undefined ? { hint_level: m.level } : {}),
        ...(m.kind ? { kind: m.kind } : {}), ...(m.badge ? { badge: m.badge } : {}),
      });
      changed();
    }
  };
  // braces matter: newer browsers return a Promise from scrollIntoView, and React treats a return value as cleanup
  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: 'smooth' }); }, [msgs, offerHint]);

  // ---- time spent ----
  const flushTime = () => {
    const s = Math.round((Date.now() - t0.current) / 1000);
    t0.current = Date.now();
    if (s > 0) store.patchStats(sessionId, problem, (st) => { st.seconds_spent += s; });
  };

  // ---- restore saved scene once Excalidraw is ready ----
  useEffect(() => {
    if (!excal || restored.current) return;
    try {
      const els = saved?.scene?.elements || [];
      if (els.length) {
        const files = Object.values(saved.scene.files || {});
        if (files.length) excal.addFiles(files);
        excal.updateScene({ elements: els });
        excal.scrollToContent(els, { fitToContent: true });
      }
    } catch (e) { console.warn('scene restore failed', e); }
    const t = setTimeout(() => { restored.current = true; }, 400);   // ignore the onChange the restore itself fires
    return () => clearTimeout(t);
  }, [excal]); // eslint-disable-line

  // ---- autosave scene (debounced 2s) ----
  const persistScene = () => {
    if (!dirty.current || !latest.current) return;
    const { elements, appState, files } = latest.current;
    store.saveScene(sessionId, problem, elements, appState, files);
    dirty.current = false;
    flushTime();
    changed();
  };
  persistRef.current = persistScene;

  // flush on leaving this problem (Next, History, Finish)
  useEffect(() => () => {
    clearTimeout(timer.current); clearTimeout(deb.current); clearTimeout(saveDeb.current);
    persistRef.current?.(); flushTime();
  }, []); // eslint-disable-line

  // ---- stuck timer ----
  const stuckMs = (STUCK_OVERRIDE ?? problem.stuck_seconds) * 1000;
  const resetTimer = useCallback(() => {
    clearTimeout(timer.current);
    setOfferHint(false);
    if (solved) return;
    timer.current = setTimeout(() => setOfferHint(true), stuckMs);   // only ask; never hint by itself
  }, [stuckMs, solved]);
  useEffect(() => { resetTimer(); return () => clearTimeout(timer.current); }, [resetTimer]);

  const onChange = (elements, appState, files) => {
    if (!restored.current) return;
    // selection changes don't touch the scene, so look at them before the scroll/zoom early-return
    const sc = scopeOf(elements, appState);
    setFocus((f) => (f.mode === sc.mode && f.lines === sc.lines && f.ink === sc.ink.length
      ? f : { mode: sc.mode, lines: sc.lines, ink: sc.ink.length }));
    const sig = elements.map((e) => e.id + ':' + e.version).join('|');
    if (sig === lastSig.current) return;            // scroll/zoom only
    lastSig.current = sig;
    latest.current = { elements, appState, files };
    dirty.current = true;
    clearTimeout(deb.current); deb.current = setTimeout(resetTimer, 1500);
    clearTimeout(saveDeb.current); saveDeb.current = setTimeout(() => persistRef.current?.(), 2000);
  };

  // ---- API calls ----
  async function run(fn) {
    if (!excal || busyRef.current) return;
    busyRef.current = true; setBusy(true);
    try { await fn(); }
    catch (e) { console.error(e); add({ role: 'tutor', content: 'Tutor is busy, try again.', error: true }); }
    finally { busyRef.current = false; setBusy(false); resetTimer(); }
  }

  // ---- handwriting: pen strokes -> typed text (cached per set of strokes) ----
  async function readInk(ink) {
    const key = inkKey(ink);
    const hit = inkCache.current.get(key);
    if (hit) return hit;
    const image_b64 = await exportInk(excal, ink);
    const r = await api.transcribe({ image_b64, mime_type: 'image/png' });
    const val = { text: r.text || '', uncertain: !!r.uncertain };
    inkCache.current.set(key, val);
    return val;
  }
  // used while checking: a failed read must not block the check, typed text still counts
  const transcribeSoft = async (ink) => {
    try { return (await readInk(ink)).text; }
    catch (e) {
      console.warn('handwriting read failed', e);
      add({ role: 'tutor', local: true, content: 'I could not read your handwriting just now, so I used only the typed text.' });
      return '';
    }
  };

  function baseBody(trigger, payload) {
    return {
      session_id: sessionId, problem_id: problem.id, problem_text: problem.text, topic: problem.topic,
      difficulty: problem.difficulty, step_id: String(steps.current.length), trigger,
      board_text: payload.board_text,
      ...(payload.board_image_b64 ? { board_image_b64: payload.board_image_b64 } : {}),
      previous_steps: steps.current,
      history: msgsRef.current.filter((m) => !m.error && !m.local)
        .map((m) => ({ role: m.role === 'tutor' ? 'assistant' : 'user', content: m.content })),
    };
  }

  // after EVERY /api/hint response: event + chat + stats
  function showHint(h, trigger) {
    setLastRead({ read_as: h.read_as, step_status: h.step_status, hint_level: h.hint_level });
    store.appendEvent(sessionId, problem, {
      trigger, read_as: h.read_as, step_status: h.step_status, hint_level: h.hint_level,
      step: steps.current.length,
    });
    if (h.step_status === 'incorrect') store.patchStats(sessionId, problem, (s) => { s.mistakes += 1; });
    add({ role: 'tutor', content: h.hint, level: h.hint_level });
    changed();
  }

  hintRef.current = (trigger) => run(async () => {
    add({ role: 'student', content: 'Hint please' });
    usedHint.current = true;
    onHint(problem.topic);
    store.patchStats(sessionId, problem, (s) => { s.hints_used += 1; });
    const payload = await getBoardPayload(excal, true, transcribeSoft);   // image goes to the API only
    showHint(await api.hint(baseBody(trigger, payload)), trigger);
  });

  function markSolved() {
    if (solved) return;
    setSolved(true);
    const clean = !usedHint.current;
    store.patchStats(sessionId, problem, (s) => { s.solved = true; s.solved_without_hints = clean; });
    onSolved(clean);
    changed();
  }

  // the whole selected box (or whole board) -> trimmed non-empty lines
  async function readWork() {
    persistRef.current?.();
    const payload = await getBoardPayload(excal, false, transcribeSoft);
    const lines = payload.board_text.split('\n').map((l) => l.trim()).filter(Boolean);
    return { payload, lines };
  }
  const EMPTY_MSG = 'Write your work on the board first: type it (press T) or write with the pen (press P) and press “Convert handwriting”.';

  const checkStep = () => run(async () => {
    const { payload, lines } = await readWork();
    if (!lines.length) return add({ role: 'tutor', content: EMPTY_MSG });
    add({ role: 'student', content: lines.join('\n'), kind: 'work' });
    const h = await api.hint(baseBody('step_submitted', payload));
    showHint(h, 'step_submitted');
    const w = h.work;
    if (w?.accepted_lines?.length) {
      steps.current = w.accepted_lines;
      store.saveSteps(sessionId, problem, steps.current);
    }
    if (w?.complete && !solved) {
      markSolved();
      add({ role: 'tutor', content: '🎉 Your solution is complete and correct. Press “Next problem” when you are ready.' });
    } else if (w?.complete === false && w.first_error_line == null && w.accepted_lines?.length) {
      add({ role: 'tutor', kind: 'chat', badge: 'incomplete',
        content: 'Your working so far is right, but the answer is not complete yet. Press “Verify my answer” for details.' });
    }
  });

  const verifyAnswer = () => run(async () => {
    const { lines } = await readWork();
    if (!lines.length) return add({ role: 'tutor', content: EMPTY_MSG });
    add({ role: 'student', content: 'Is my answer complete?', kind: 'chat' });
    const v = await api.verifySolution({
      session_id: sessionId, problem_id: problem.id, problem_text: problem.text, topic: problem.topic,
      work_text: lines.join('\n'),
    });
    add({ role: 'tutor', kind: 'chat', content: v.feedback, badge: v.verdict, lines: v.lines });
    if (v.accepted_lines?.length) {
      steps.current = v.accepted_lines;
      store.saveSteps(sessionId, problem, steps.current);
    }
    if (v.complete && !solved) {
      markSolved();
      add({ role: 'tutor', content: '🎉 Marked as solved. Press “Next problem” when you are ready.' });
    }
  });

  // ---- handwriting -> typed text on the board (undo with Ctrl+Z) ----
  const convertInk = () => run(async () => {
    const sc = scopeOf(excal.getSceneElementsIncludingDeleted(), excal.getAppState());
    if (!sc.ink.length) {
      return add({ role: 'tutor', local: true,
        content: 'I do not see any handwriting. Draw with the pen tool (press P), then press “Convert handwriting”.' });
    }
    const { text, uncertain } = await readInk(sc.ink);
    if (!text.trim()) {
      return add({ role: 'tutor', local: true, content: 'I could not read that. Try writing a little bigger and clearer.' });
    }
    const x = Math.min(...sc.ink.map((e) => e.x));
    const y = Math.min(...sc.ink.map((e) => e.y));
    const height = Math.max(...sc.ink.map((e) => e.y + e.height)) - y;
    const rows = text.split('\n').length;
    const fontSize = Math.max(20, Math.min(36, Math.round((height / rows) * 0.6)));
    const [box] = ExcalidrawLib.convertToExcalidrawElements([{ type: 'text', x, y, text, fontSize }]);
    const gone = new Set(sc.ink.map((e) => e.id));
    excal.updateScene({
      elements: [...excal.getSceneElementsIncludingDeleted().filter((e) => !gone.has(e.id)), box],
      appState: { selectedElementIds: { [box.id]: true } },
      captureUpdate: ExcalidrawLib.CaptureUpdateAction?.IMMEDIATELY,
    });
    add({ role: 'tutor', local: true,
      content: (uncertain ? 'Some of it was hard to read, so please double-check the text. ' : '')
        + 'I turned your handwriting into text. Double-click it to fix anything I misread, or press Ctrl+Z to get your handwriting back.' });
  });

  // ---- chat: ask a doubt ----
  const sendChat = () => {
    const q = draft.trim();
    if (!q || busyRef.current || !excal) return;
    setDraft('');
    run(async () => {
      const hist = msgsRef.current.filter((m) => !m.error && !m.local)
        .map((m) => ({ role: m.role === 'tutor' ? 'assistant' : 'user', content: m.content }));
      add({ role: 'student', content: q, kind: 'chat' });
      const payload = await getBoardPayload(excal, false, transcribeSoft);
      const r = await api.chat({
        session_id: sessionId, problem_id: problem.id, problem_text: problem.text, topic: problem.topic,
        difficulty: problem.difficulty, message: q, board_text: payload.board_text, history: hist,
      });
      add({ role: 'tutor', content: r.reply, kind: 'chat' });
    });
  };

  return (
    <div className="grid gap-4 p-4 lg:grid-cols-[300px_1fr_340px] h-[calc(100vh-80px)]">
      {/* LEFT */}
      <div className="flex flex-col gap-3 overflow-y-auto">
        <div className="card grid-paper pr-12">
          <p className="text-sm font-semibold tracking-widest muted">PROBLEM {index + 1} OF {total}</p>
          <p className="text-sm mt-1">{TOPIC[problem.topic]} · <span className="capitalize">{problem.difficulty}</span></p>
          <p className="text-xl mt-3 break-words"><Rich math>{problem.text}</Rich></p>
        </div>
        <button className="btn-outline" disabled={busy} onClick={() => hintRef.current('manual')}>Hint</button>
        <button className="btn-dark" disabled={busy || solved} onClick={checkStep}>Check my step</button>
        <button className="btn-outline" disabled={busy} onClick={verifyAnswer}>Verify my answer</button>
        <button className="btn-outline" disabled={busy} onClick={convertInk}>Convert handwriting</button>
        <p className="text-xs muted -mt-1">
          Reading: {focus.mode === 'selection' ? 'the box you selected' : 'the whole board'}
          {' · '}{focus.lines} typed line{focus.lines === 1 ? '' : 's'}
          {focus.ink > 0 && ` + ${focus.ink} handwritten stroke${focus.ink === 1 ? '' : 's'}`}
        </p>
        <button className="btn-blue" disabled={busy} onClick={onNext}>{index + 1 === total ? 'Finish' : 'Next problem'}</button>

        <div className="grid grid-cols-2 gap-2 text-center">
          <div className="card !p-3"><p className="text-sm muted">Solved</p><p className="font-mono text-2xl">{progress.solved}</p></div>
          <div className="card !p-3"><p className="text-sm muted">On my own</p><p className="font-mono text-2xl">{progress.solvedNoHints}</p></div>
        </div>

        <TeacherPanel sessionId={sessionId} problems={problems} lastRead={lastRead} />
      </div>

      {/* CENTRE */}
      <div className="card !p-0 overflow-hidden min-h-[400px]">
        <Excalidraw excalidrawAPI={setExcal} onChange={onChange}
          UIOptions={{ canvasActions: { loadScene: false, saveToActiveFile: false, export: false } }} />
      </div>

      {/* RIGHT */}
      <div className="card flex flex-col !p-0 min-h-[300px]">
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {msgs.map((m, i) => (
            <div key={i} className={m.role === 'student' ? 'text-right' : ''}>
              <div className={`inline-block max-w-[90%] rounded-2xl px-4 py-2 text-left whitespace-pre-wrap break-words ${
                m.role === 'student'
                  ? `bg-ink text-white ${m.kind === 'chat' ? '' : 'font-mono text-sm'}`
                  : m.error ? 'bg-red-50 text-margin' : 'bg-cream'}`}>
                <Rich>{m.content}</Rich>
                {m.lines?.length > 0 && (
                  <ul className="mt-2 pt-2 border-t border-rule font-mono text-sm whitespace-normal">
                    {m.lines.map((l, j) => (
                      <li key={j} className={l.status === 'incorrect' ? 'text-margin' : ''}>
                        <span className="inline-block w-5">{LINE_MARK[l.status] || '·'}</span>{l.text}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              {m.level !== undefined && (
                <span className="ml-2 align-middle text-xs font-mono bg-accent text-white rounded-full px-2 py-0.5">L{m.level}</span>
              )}
              {BADGE[m.badge] && (
                <span className={`ml-2 align-middle text-xs font-semibold text-white rounded-full px-2 py-0.5 ${BADGE[m.badge][1]}`}>
                  {BADGE[m.badge][0]}
                </span>
              )}
            </div>
          ))}
          {offerHint && !busy && !solved && (
            <div>
              <div className="inline-block max-w-[90%] rounded-2xl px-4 py-2 bg-cream">
                <p>Do you want a hint?</p>
                <div className="flex gap-2 mt-2">
                  <button className="btn-dark" onClick={() => hintRef.current('stuck')}>Yes</button>
                  <button className="btn-outline" onClick={resetTimer}>No</button>
                </div>
              </div>
            </div>
          )}
          {busy && <p className="muted text-sm">Tutor is thinking…</p>}
          <div ref={chatEnd} />
        </div>
        <form className="flex items-end gap-2 p-3 border-t border-rule"
              onSubmit={(e) => { e.preventDefault(); sendChat(); }}>
          <textarea rows={2} value={draft} maxLength={1000} disabled={busy}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChat(); } }}
            placeholder="Ask a doubt… (Enter to send)"
            className="flex-1 resize-none rounded-xl border border-rule px-3 py-2 text-base focus:outline-none focus:border-ink disabled:opacity-50" />
          <button type="submit" className="btn-dark !px-4 !py-2" disabled={busy || !draft.trim()}>Send</button>
        </form>
      </div>
    </div>
  );
}