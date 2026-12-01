import { useEffect, useState } from 'react';
import Upload from './components/Upload';
import Primer from './components/Primer';
import Problem from './components/Problem';
import Summary from './components/Summary';
import History from './components/History';
import { load, save, blank, wipe } from './storage';
import { clearSession } from './historyStore';

// the backend has no primer for 'other'
const stageFor = (p, seen) => (p.topic === 'other' || seen.includes(p.topic) ? 'problem' : 'primer');

export default function App() {
  const [stage, setStage] = useState('upload');   // upload -> primer -> problem -> summary
  const [problems, setProblems] = useState([]);
  const [idx, setIdx] = useState(0);
  const [seen, setSeen] = useState([]);
  const [progress, setProgress] = useState(load);
  const [histOpen, setHistOpen] = useState(false);
  const [histVer, setHistVer] = useState(0);      // bump to refresh History/Teacher views
  useEffect(() => save(progress), [progress]);

  const cur = problems[idx];
  const sid = progress.session_id;
  const bump = () => setHistVer((v) => v + 1);

  function start(ps) {
    clearSession(sid);                            // new homework = fresh session + new anonymous id
    setProgress(blank());
    setProblems(ps); setIdx(0); setSeen([]); setStage(stageFor(ps[0], []));
  }
  function primerDone() { setSeen((s) => [...s, cur.topic]); setStage('problem'); }
  function next() {
    const n = idx + 1;
    if (n >= problems.length) return setStage('summary');
    setIdx(n);
    setStage(stageFor(problems[n], seen));
  }
  function openFromHistory(i) { setIdx(i); setStage('problem'); setHistOpen(false); }

  function startOver() {
    clearSession(sid); wipe();
    setProgress(blank());
    setProblems([]); setIdx(0); setSeen([]); setHistOpen(false); setStage('upload');
  }

  const onSolved = (noHints) => setProgress((p) => ({ ...p, solved: p.solved + 1, solvedNoHints: p.solvedNoHints + (noHints ? 1 : 0) }));
  const onHint = (topic) => setProgress((p) => ({ ...p, hintsUsed: p.hintsUsed + 1,
    topicsNeedingHints: { ...p.topicsNeedingHints, [topic]: (p.topicsNeedingHints[topic] || 0) + 1 } }));

  return (
    <>
      <header className="flex items-center justify-between px-6 h-20 border-b border-rule bg-cream">
        <div className="flex items-center gap-3">
          <svg width="40" height="40" viewBox="0 0 40 40"><rect x="2" y="2" width="36" height="36" rx="9" fill="#fff" stroke="#1f2433" strokeWidth="2.5"/><path d="M11 21l7 7 12-15" fill="none" stroke="#e5524b" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"/></svg>
          <span className="text-2xl font-bold">Socratic Maths Tutor</span>
        </div>
        <div className="flex items-center gap-4">
          <span className="muted hidden sm:block">Let's practise Class 10 maths</span>
          {problems.length > 0 && <button className="btn-outline !py-2" onClick={() => setHistOpen(true)}>History</button>}
        </div>
      </header>

      {stage === 'upload' && <Upload onProblems={start} />}
      {stage === 'primer' && <Primer topic={cur.topic} onReady={primerDone} />}
      {stage === 'problem' && (
        <Problem key={cur.id} problem={cur} problems={problems} index={idx} total={problems.length}
                 sessionId={sid} progress={progress} histVer={histVer}
                 onSolved={onSolved} onHint={onHint} onNext={next} onHistoryChange={bump} />
      )}
      {stage === 'summary' && <Summary progress={progress} onRestart={startOver} />}

      {histOpen && (
        <History key={histVer} sessionId={sid} problems={problems} currentId={cur?.id}
                 onOpen={openFromHistory} onClose={() => setHistOpen(false)} />
      )}

      <p className="text-center text-xs muted py-2">
        Your progress is saved in this browser.{' '}
        <button className="underline" onClick={startOver}>Start over (clear my progress)</button>
      </p>
    </>
  );
}