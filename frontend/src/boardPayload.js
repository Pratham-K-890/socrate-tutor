import { exportToBlob } from '@excalidraw/excalidraw';

const blobToB64 = (blob) =>
  new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(',')[1]);
    r.onerror = rej;
    r.readAsDataURL(blob);
  });

// originalText is the text as typed; `text` has soft-wrap newlines inserted into long lines
const textOf = (e) => (e.originalText ?? e.text ?? '').trim();
const readingOrder = (a, b) => a.y - b.y || a.x - b.x;
const minOf = (els, k) => Math.min(...els.map((e) => e[k]));

/**
 * What the tutor should read.
 *  - a box (text box and/or handwriting) is selected  -> the WHOLE of that selection
 *  - nothing useful selected                          -> the whole board
 * Works on plain data so it can also run inside Excalidraw's onChange.
 */
export function scopeOf(elements, appState) {
  const all = elements.filter((e) => !e.isDeleted);
  const sel = appState?.selectedElementIds || {};
  const picked = new Set(all.filter((e) => sel[e.id]).map((e) => e.id));
  // text typed inside a selected shape belongs to it
  const inSelection = all.filter((e) => picked.has(e.id) || (e.containerId && picked.has(e.containerId)));

  const pick = (els) => ({
    texts: els.filter((e) => e.type === 'text' && textOf(e)),
    ink: els.filter((e) => e.type === 'freedraw'),
  });
  let { texts, ink } = pick(inSelection);
  let mode = 'selection';
  if (!texts.length && !ink.length) { ({ texts, ink } = pick(all)); mode = 'board'; }

  const lines = texts.reduce((n, e) => n + textOf(e).split('\n').filter((l) => l.trim()).length, 0);
  return { mode, texts, ink, lines, all };
}

export const inkKey = (ink) => ink.map((e) => e.id + ':' + e.version).join('|');

/** Export pen strokes as a PNG for handwriting recognition (null when there are none). */
export async function exportInk(api, ink) {
  if (!ink.length) return null;
  const blob = await exportToBlob({
    elements: ink,
    appState: { ...api.getAppState(), exportBackground: true, viewBackgroundColor: '#ffffff' },
    files: api.getFiles(),
    mimeType: 'image/png',
    exportPadding: 24,
    getDimensions: (w, h) => {
      const s = Math.min(2, 1400 / Math.max(w, h));
      return { width: Math.round(w * s), height: Math.round(h * s), scale: s };
    },
  });
  return blobToB64(blob);
}

/**
 * Text the tutor reads, plus (optionally) the board picture.
 * `transcribe(inkElements)` turns unconverted handwriting into text; its result is placed
 * where the strokes are on the page, so typed and handwritten lines stay in reading order.
 */
export async function getBoardPayload(api, withImage = true, transcribe = null) {
  const scope = scopeOf(api.getSceneElements(), api.getAppState());
  const blocks = scope.texts.map((e) => ({ x: e.x, y: e.y, text: textOf(e) }));

  if (scope.ink.length && transcribe) {
    const t = await transcribe(scope.ink);
    if (t) blocks.push({ x: minOf(scope.ink, 'x'), y: minOf(scope.ink, 'y'), text: t });
  }
  const board_text = blocks.sort(readingOrder).map((b) => b.text).join('\n');

  let board_image_b64 = null;   // sent to the API only; never saved to localStorage
  const elements = scope.all;
  if (withImage && elements.length) {
    try {
      const blob = await exportToBlob({
        elements,
        appState: { ...api.getAppState(), exportBackground: true, viewBackgroundColor: '#ffffff' },
        files: api.getFiles(),
        mimeType: 'image/png',
        getDimensions: (w, h) => {
          const s = Math.min(1, 800 / w);
          return { width: Math.round(w * s), height: Math.round(h * s), scale: s };
        },
      });
      board_image_b64 = await blobToB64(blob);
    } catch (e) { console.warn('board export failed', e); }
  }
  return { board_text, board_image_b64, mode: scope.mode, lines: scope.lines, ink: scope.ink.length };
}
