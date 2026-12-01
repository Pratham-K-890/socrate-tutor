import { useCallback, useEffect, useRef, useState } from 'react';
import { Excalidraw } from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';
import { Rich } from './Math';
import TeacherPanel from './TeacherPanel';
import { getBoardPayload } from '../boardPayload';
import { STUCK_OVERRIDE } from '../config';
import * as api from '../api';
import * as store from '../historyStore';

const TOPIC = { linear_equations: 'Linear equations', quadratic_equations: 'Quadratic equations',
                arithmetic_progression: 'Arithmetic progressions', other: 'Other' };
const WELCOME = { role: 'tutor', local: true,
  content: 'Write your first step on the board (text tool: press T), then press “Check my step”.' };
const toUi = (c) => ({ role: c.role, content: c.text, level: c.hint_level });

export default function Problem({ problem, problems, index, total, sessionId, progress,
                                  onSolved, onHint, onNext, onHistoryChange }) {
  const [saved] = useState(() => store.getRecord(sessionId, problem.id));   // null the first time

  const [excal, setExcal] = useState(null);
  const [msgs, setMsgs] = useState(() => (saved?.chat?.length ? saved.chat.map(toUi) : [WELCOME]));
  const [busy, setBusy] = useState(false);
  const [offerHint, setOfferHint] = useState(false);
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

  const changed = () => onHistoryChange?.();

  // ---- chat (persisted after every message) ----
  const add = (m) => {
    setMsgs((x) => [...x, m]);
    if (!m.error && !m.local) {
      store.appendChat(sessionId, problem, {
        role: m.role, text: m.content, ...(m.level !== undefined ? { hint_level: m.level } : {}),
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
    const payload = await getBoardPayload(excal, true);        // image goes to the API only
    showHint(await api.hint(baseBody(trigger, payload)), trigger);
  });

  const checkStep = () => run(async () => {
    persistRef.current?.();
    const payload = await getBoardPayload(excal, false);
    const lines = payload.board_text.split('\n').map((l) => l.trim()).filter(Boolean);
    const current = lines[lines.length - 1];
    if (!current) return add({ role: 'tutor', content: 'Write a step on the board first (text tool: press T).' });
    add({ role: 'student', content: current });
    const previous = steps.current[steps.current.length - 1] || problem.text;
    const [h, c] = await Promise.all([
      api.hint(baseBody('step_submitted', payload)),
      api.checkStep({ problem_id: problem.id, previous, current }),
    ]);
    showHint(h, 'step_submitted');
    if (c.equivalent) {
      steps.current.push(current);
      store.saveSteps(sessionId, problem, steps.current);
    }
    if (c.equivalent && c.final_answer_reached && !solved) {
      setSolved(true);
      const clean = !usedHint.current;
      store.patchStats(sessionId, problem, (s) => { s.solved = true; s.solved_without_hints = clean; });
      onSolved(clean);
      add({ role: 'tutor', content: '🎉 You solved it yourself. Press “Next problem”.' });
      changed();
    }
  });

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
              <div className={`inline-block max-w-[90%] rounded-2xl px-4 py-2 text-left ${
                m.role === 'student' ? 'bg-ink text-white font-mono text-sm' : m.error ? 'bg-red-50 text-margin' : 'bg-cream'}`}>
                <Rich>{m.content}</Rich>
              </div>
              {m.level !== undefined && (
                <span className="ml-2 align-middle text-xs font-mono bg-accent text-white rounded-full px-2 py-0.5">L{m.level}</span>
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
      </div>
    </div>
  );
}