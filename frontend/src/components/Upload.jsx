import { useState } from 'react';
import * as api from '../api';

const toB64 = (file) =>
  new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(',')[1]);
    r.onerror = rej;
    r.readAsDataURL(file);
  });

export default function Upload({ onProblems }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [name, setName] = useState('');

  async function handle(file) {
    if (!file) return;
    setName(file.name); setErr(''); setBusy(true);
    try {
      const image_b64 = await toB64(file);
      const { problems } = await api.extract({ image_b64, mime_type: file.type });
      if (!problems?.length) throw new Error('none');
      onProblems(problems);
    } catch (e) {
      setErr(e.message === 'HTTP 429' ? 'Reading limit reached for now. Please try again later.'
        : e.message === 'none' ? 'No maths problems found in this file. Try a clearer photo of your homework.'
        : 'Tutor is busy, try again.');
    }
    finally { setBusy(false); }
  }

  return (
    <div className="max-w-xl mx-auto mt-16 card grid-paper p-8">
      <p className="text-sm font-semibold tracking-widest muted">YOUR HOMEWORK</p>
      <h1 className="text-3xl font-bold mt-2">Upload your homework</h1>
      <p className="mt-2 muted">Take a photo or choose a PDF. Problems will appear one at a time on your whiteboard.</p>
      <label className={`btn-dark block text-center mt-6 cursor-pointer ${busy ? 'opacity-50 pointer-events-none' : ''}`}>
        {busy ? 'Reading your homework…' : 'Choose image or PDF'}
        <input type="file" accept="image/*,application/pdf" className="hidden" disabled={busy}
               onChange={(e) => handle(e.target.files[0])} />
      </label>
      {name && <p className="mt-3 text-sm muted">{name}</p>}
      {err && <p className="mt-3 text-margin font-medium">{err}</p>}
    </div>
  );
}