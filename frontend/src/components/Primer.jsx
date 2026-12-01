import { useEffect, useState } from 'react';
import * as api from '../api';
import { Tex, Rich } from './Math';

export default function Primer({ topic, onReady }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    api.primer(topic).then(setData).catch(() => setErr('Tutor is busy, try again.'));
  }, [topic]);

  if (err) return <p className="text-center mt-20 text-margin">{err}</p>;
  if (!data) return <p className="text-center mt-20 muted">Loading primer…</p>;
  const ex = data.worked_example;
  return (
    <div className="max-w-2xl mx-auto mt-10 card grid-paper p-8">
      <p className="text-sm font-semibold tracking-widest muted">QUICK PRIMER</p>
      <h1 className="text-3xl font-bold mt-1">{data.title}</h1>
      <ul className="list-disc ml-6 mt-4 space-y-1">{data.key_points.map((k, i) => <li key={i}><Rich>{k}</Rich></li>)}</ul>
      <div className="mt-5 space-y-2 text-xl">{data.formulas.map((f, i) => <div key={i}><Tex block>{f}</Tex></div>)}</div>
      <div className="card mt-5 !bg-cream/70">
        <p className="font-semibold">Worked example</p>
        <p className="mt-2"><Rich math>{ex.problem}</Rich></p>
        <ol className="mt-2 space-y-1">{ex.steps.map((s, i) => <li key={i}><Rich math>{s}</Rich></li>)}</ol>
        <p className="mt-2 font-semibold">Answer: <Rich math>{ex.answer}</Rich></p>
      </div>
      <button className="btn-dark w-full mt-6" onClick={onReady}>I'm ready</button>
    </div>
  );
}