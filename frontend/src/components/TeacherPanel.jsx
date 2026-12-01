import * as store from '../historyStore';

export default function TeacherPanel({ sessionId, problems, lastRead }) {
  const rows = problems
    .map((p, i) => ({ p, i, rec: store.getRecord(sessionId, p.id) }))
    .filter((r) => r.rec);

  return (
    <details className="card text-sm">
      <summary className="cursor-pointer font-semibold">
        How the tutor checked your work <span className="muted font-normal">for teachers</span>
      </summary>

      {lastRead ? (
        <dl className="mt-2 space-y-1 font-mono text-xs">
          <div>read_as: {lastRead.read_as}</div>
          <div>step_status: {lastRead.step_status}</div>
          <div>hint_level: {lastRead.hint_level}</div>
        </dl>
      ) : <p className="mt-2 muted">Nothing checked yet.</p>}

      <div className="mt-3 space-y-2">
        {rows.map(({ p, i, rec }) => {
          const t = store.teacherSummary(rec);
          return (
            <div key={p.id} className="border-t border-rule pt-2">
              <div className="font-semibold">Problem {i + 1}: {store.statusOf(rec)}</div>
              <div className="muted">
                Hints used: {t.hintsUsed} · Highest level: L{t.maxLevel} · Mistakes: {rec.stats.mistakes}
              </div>
              <div className="muted">
                {t.stuckStep
                  ? <>Stuck at step {t.stuckStep}{t.stuckRead ? <> (read as <span className="font-mono">{t.stuckRead}</span>)</> : null}</>
                  : 'Never got stuck'}
              </div>
            </div>
          );
        })}
      </div>
    </details>
  );
}