export default function Summary({ progress, onRestart }) {
  const topics = Object.entries(progress.topicsNeedingHints);
  return (
    <div className="max-w-xl mx-auto mt-12 card grid-paper p-8">
      <p className="text-sm font-semibold tracking-widest muted">SESSION SUMMARY</p>
      <h1 className="text-3xl font-bold mt-1">Nice work!</h1>
      <div className="grid grid-cols-3 gap-3 mt-5 text-center">
        {[['Solved', progress.solved], ['On my own', progress.solvedNoHints], ['Hints used', progress.hintsUsed]].map(([l, v]) => (
          <div key={l} className="card !p-3"><p className="text-sm muted">{l}</p><p className="font-mono text-3xl">{v}</p></div>
        ))}
      </div>
      <h2 className="font-semibold mt-6">Topics to revise</h2>
      {topics.length ? (
        <ul className="mt-1 list-disc ml-6">{topics.map(([t, n]) => <li key={t}>{t.replace(/_/g, ' ')} ({n} hints)</li>)}</ul>
      ) : <p className="muted mt-1">No hints needed. 🎉</p>}
      <p className="muted text-sm mt-4">Use the History button (top right) to reopen any problem.</p>
      <button className="btn-dark w-full mt-4" onClick={onRestart}>Start a new session</button>
    </div>
  );
}