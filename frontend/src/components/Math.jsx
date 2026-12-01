import katex from 'katex';
import 'katex/dist/katex.min.css';

export const toTex = (s = '') =>
  s.replace(/(\d)\*([a-z(])/gi, '$1$2').replace(/\*/g, '\\cdot ').replace(/<=/g, '\\le ').replace(/>=/g, '\\ge ');

export function Tex({ children, block = false }) {
  let html;
  try { html = katex.renderToString(children, { throwOnError: false, displayMode: block }); }
  catch { html = children; }
  return <span dangerouslySetInnerHTML={{ __html: html }} />;
}

// A real word outside LaTeX commands means a sentence. KaTeX would drop its spaces and never wrap it.
const isProse = (s) => /[a-z]{3,}/i.test(s.replace(/\\text\{[^}]*\}|\\[a-z]+/gi, ''));

// Text from the backend may mix prose with $...$ maths.
// math: treat a string with no $ as pure maths, unless it reads as a sentence.
export function Rich({ children, math = false }) {
  const s = String(children ?? '');
  if (!s.includes('$')) {
    if (!math) return s;
    return isProse(s) ? s.replace(/\^2(?!\d)/g, '²').replace(/\^3(?!\d)/g, '³') : <Tex>{toTex(s)}</Tex>;
  }
  return s.split(/(\$\$[^$]+\$\$|\$[^$]+\$)/).map((part, i) => {
    if (i % 2 === 0) return part;
    return <Tex key={i}>{toTex(part.replace(/^\$+|\$+$/g, ''))}</Tex>;
  });
}
