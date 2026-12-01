import * as store from '../historyStore';

const badge = (s) =>
  s.startsWith('Solved') ? 'bg-green-100 text-green-800'
  : s === 'In progress' ? 'bg-amber-100 text-amber-800'
  : 'bg-cream muted';

// histVer is only here to re-render when records change.
export default function History({ sessionId, problems, currentId, onOpen, onClose }) {
  return (
    <aside className="fixed top-0 right-0 h-full w-80 max-w-full bg-white border-l border-rule z-50 shadow-xl flex flex-col">
      <div className="flex items-center justify-between p-4 border-b border-rule">
        <h2 className="font-bold text-lg">History</h2>
        <button className="btn-outline !py-1 !px-3" onClick={onClose}>Close</button>
      </div>
      <ul className="flex-1 overflow-y-auto p-3 space-y-2">
        {problems.map((p, i) => {
          const rec = store.getRecord(sessionId, p.id);
          const status = store.statusOf(rec);
          return (
            <li key={p.id}>
              <button onClick={() => onOpen(i)}
                className={`w-full text-left card !p-3 hover:bg-cream ${p.id === currentId ? 'ring-2 ring-accent' : ''}`}>
                <div className="text-xs font-semibold tracking-widest muted">PROBLEM {i + 1}</div>
                <div className="font-mono text-sm mt-1 break-words">{p.text}</div>
                <span className={`inline-block mt-2 text-xs rounded-full px-2 py-0.5 ${badge(status)}`}>{status}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}