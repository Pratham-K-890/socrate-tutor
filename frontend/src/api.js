import { USE_MOCKS, BASE_URL } from './config';
import * as mocks from './mocks';

async function call(path, method, body) {
  const r = await fetch(BASE_URL + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}
export const extract = (b) => (USE_MOCKS ? mocks.extract(b) : call('/api/extract', 'POST', b));
export const primer = (t) => (USE_MOCKS ? mocks.primer(t) : call('/api/primer?topic=' + t, 'GET'));
export const hint = (b) => (USE_MOCKS ? mocks.hint(b) : call('/api/hint', 'POST', b));
export const checkStep = (b) => (USE_MOCKS ? mocks.checkStep(b) : call('/api/check_step', 'POST', b));