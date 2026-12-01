const wait = (ms = 700) => new Promise((r) => setTimeout(r, ms));

const PROBLEMS = [
  { id: 'p1', text: '5*x - 7 = 2*x + 8', topic: 'linear_equations', difficulty: 'easy', stuck_seconds: 120 },
  { id: 'p2', text: '3*(x + 4) = 2*x + 19', topic: 'linear_equations', difficulty: 'medium', stuck_seconds: 240 },
  { id: 'p3', text: 'x^2 - 5*x + 6 = 0', topic: 'quadratic_equations', difficulty: 'hard', stuck_seconds: 360 },
];
export async function extract() { await wait(1200); return { problems: PROBLEMS }; }

const PRIMERS = {
  linear_equations: {
    title: 'Linear equations',
    key_points: ['Do the same thing to both sides.', 'Collect x terms on one side, numbers on the other.', 'Divide by the coefficient of x at the end.'],
    formulas: ['ax + b = c \\Rightarrow x = \\frac{c-b}{a}'],
    worked_example: { problem: '4*x + 3 = 11', steps: ['4*x = 11 - 3', '4*x = 8', 'x = 2'], answer: 'x = 2' },
  },
  quadratic_equations: {
    title: 'Quadratic equations',
    key_points: ['Standard form: ax² + bx + c = 0.', 'Try factorising first.', 'Otherwise use the quadratic formula.'],
    formulas: ['x = \\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}', 'D = b^2 - 4ac'],
    worked_example: { problem: 'x^2 - 7*x + 10 = 0', steps: ['(x - 2)*(x - 5) = 0', 'x - 2 = 0 or x - 5 = 0'], answer: 'x = 2 or x = 5' },
  },
  arithmetic_progression: {
    title: 'Arithmetic progressions',
    key_points: ['Common difference d = a₂ − a₁.', 'nth term: aₙ = a + (n−1)d.'],
    formulas: ['a_n = a + (n-1)d', 'S_n = \\frac{n}{2}\\left[2a + (n-1)d\\right]'],
    worked_example: { problem: '2, 5, 8, ... find the 10th term', steps: ['a = 2, d = 3', 'a_10 = 2 + 9*3'], answer: 'a_10 = 29' },
  },
};
export async function primer(topic) { await wait(400); return PRIMERS[topic] || PRIMERS.linear_equations; }

const counters = {};
const SCRIPT = [
  [0, 'What is the very first thing you could do to get the x terms together?'],
  [1, 'Look at one of your signs. What happens to a term when it crosses the = sign?'],
  [2, 'Check the term you moved. Is its sign the same before and after moving?'],
  [3, 'Let us split this: first, only deal with the x terms. What do you get?'],
  [4, 'Think of 2x + 1 = 7 (different numbers). Subtract 1, then divide by 2. Same idea here.'],
];
export async function hint(body) {
  await wait();
  const k = (counters[body.problem_id] = (counters[body.problem_id] || 0) + (body.trigger === 'step_submitted' ? 0 : 1));
  const [lvl, text] = SCRIPT[Math.min(k, 4)];
  const hasText = (body.board_text || '').trim().length > 0;
  const last = hasText ? body.board_text.split('\n').pop() : '(board looks empty)';
  return {
    hint: body.trigger === 'step_submitted' ? 'Good effort. ' + text : text,
    hint_level: lvl,
    read_as: last,
    work: { complete: /^\s*x\s*=\s*-?\d+(\.\d+)?\s*$/.test(last), final_reached: false, missing: null, first_error_line: null, accepted_lines: [] },
    step_status: !hasText ? 'none' : /x\s*=/.test(last) ? 'correct' : /\?/.test(last) ? 'incorrect' : 'unclear',
  };
}

export async function checkStep({ current }) {
  await wait(300);
  const final = /^\s*x\s*=\s*-?\d+(\.\d+)?\s*$/.test(current);
  return { equivalent: current.includes('='), final_answer_reached: final, error_type: null };
}

export async function chat({ message }) {
  await wait(500);
  return { reply: /answer|solution/i.test(message)
    ? 'I will not give the answer, but I will help you get there. What is the first thing you could do to both sides?'
    : 'Good question. When a term moves across the = sign, its sign flips. Try it on one term.' };
}

export async function verifySolution({ work_text }) {
  await wait(600);
  const lines = work_text.split('\n').map((t) => t.trim()).filter(Boolean);
  const done = /^x\s*=\s*-?\d+(\.\d+)?$/.test(lines[lines.length - 1] || '');
  return {
    verdict: done ? 'complete' : 'incomplete', complete: done,
    feedback: done ? 'Your solution is complete: every step follows and the answer is stated.'
                   : 'Your working so far is fine, but the final answer is not stated yet.',
    lines: lines.map((text) => ({ text, status: 'correct' })),
    first_error_line: null, missing: null, final_reached: done, accepted_lines: lines,
  };
}

export async function transcribe() {
  await wait(800);
  return { text: '3*x - 7 = 8', lines: ['3*x - 7 = 8'], uncertain: false };
}
