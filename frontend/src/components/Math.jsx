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