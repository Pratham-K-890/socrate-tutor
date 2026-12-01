const KEY = 'socratic_progress_v1';
export const blank = () => ({
  session_id: crypto.randomUUID(),   // anonymous, no names or emails
  solved: 0, solvedNoHints: 0, hintsUsed: 0, topicsNeedingHints: {},
});
export function load() {
  try { return { ...blank(), ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch { return blank(); }
}
export function save(p) { try { localStorage.setItem(KEY, JSON.stringify(p)); } catch {} }
export function wipe() { try { localStorage.removeItem(KEY); } catch {} }