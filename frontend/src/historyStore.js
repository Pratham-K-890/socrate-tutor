// Keys: tutor:{sid}:{problem_id} and tutor:{sid}:index
// Every read/write is try/catch-wrapped. Only scene JSON is stored, never base64 images.

const recKey = (sid, pid) => `tutor:${sid}:${pid}`;
const idxKey = (sid) => `tutor:${sid}:index`;

function read(key, fallback) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; }
  catch { return fallback; }
}
function write(key, val) {
  try { localStorage.setItem(key, JSON.stringify(val)); return true; }
  catch { return false; }   // full or blocked: the app carries on in memory
}

const emptyRecord = (p) => ({
  problem_id: p.id, problem_text: p.text, topic: p.topic, difficulty: p.difficulty,
  scene: { elements: [], appState: {}, files: {} },
  chat: [],     // { role, text, hint_level?, ts }
  events: [],   // { ts, trigger, read_as, step_status, hint_level, step }
  steps: [],    // accepted steps, so a reopened problem continues correctly
  stats: { mistakes: 0, hints_used: 0, seconds_spent: 0, solved: false, solved_without_hints: false },
});

export const getRecord = (sid, pid) => read(recKey(sid, pid), null);

export function updateRecord(sid, problem, mutate) {
  const rec = getRecord(sid, problem.id) || emptyRecord(problem);
  mutate(rec);
  const ok = write(recKey(sid, problem.id), rec);
  const idx = read(idxKey(sid), []);
  if (!idx.includes(problem.id)) write(idxKey(sid), [...idx, problem.id]);
  return ok;
}

export const appendChat = (sid, p, msg) => updateRecord(sid, p, (r) => { r.chat.push({ ...msg, ts: Date.now() }); });
export const appendEvent = (sid, p, ev) => updateRecord(sid, p, (r) => { r.events.push({ ...ev, ts: Date.now() }); });
export const patchStats = (sid, p, fn) => updateRecord(sid, p, (r) => { fn(r.stats); });
export const saveSteps = (sid, p, steps) => updateRecord(sid, p, (r) => { r.steps = steps; });

export function saveScene(sid, problem, elements, appState, files) {
  const scene = {
    elements: elements.filter((e) => !e.isDeleted),
    appState: {
      viewBackgroundColor: appState?.viewBackgroundColor || '#ffffff',
      scrollX: appState?.scrollX || 0,
      scrollY: appState?.scrollY || 0,
      zoom: appState?.zoom || { value: 1 },
    },
    files: files || {},
  };
  let ok = updateRecord(sid, problem, (r) => { r.scene = scene; });
  if (!ok) ok = updateRecord(sid, problem, (r) => { r.scene = { ...scene, files: {} }; }); // quota: drop inserted images
  return ok;
}

export function clearSession(sid) {
  try {
    const doomed = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(`tutor:${sid}:`)) doomed.push(k);
    }
    doomed.forEach((k) => localStorage.removeItem(k));
  } catch { /* ignore */ }
}

export function statusOf(rec) {
  if (!rec) return 'Not started';
  const s = rec.stats;
  if (s.solved) return s.hints_used === 0 ? 'Solved' : `Solved with ${s.hints_used} hint${s.hints_used > 1 ? 's' : ''}`;
  const touched = rec.scene.elements.length || rec.chat.some((m) => m.role === 'student');
  return touched ? 'In progress' : 'Not started';
}

export function teacherSummary(rec) {
  const levels = rec.events.map((e) => e.hint_level ?? 0);
  const maxLevel = levels.length ? Math.max(...levels) : 0;
  const stuckEv =
    rec.events.find((e) => e.trigger === 'stuck') ||
    (maxLevel > 0 ? rec.events.find((e) => (e.hint_level ?? 0) === maxLevel) : null);
  return {
    hintsUsed: rec.stats.hints_used,
    maxLevel,
    stuckStep: stuckEv ? (stuckEv.step ?? 0) + 1 : null,
    stuckRead: stuckEv?.read_as || null,
  };
}