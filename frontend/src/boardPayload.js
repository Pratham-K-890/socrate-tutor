import { exportToBlob } from '@excalidraw/excalidraw';

const blobToB64 = (blob) =>
  new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(',')[1]);
    r.onerror = rej;
    r.readAsDataURL(blob);
  });

export async function getBoardPayload(api, withImage = true) {
  const elements = api.getSceneElements().filter((e) => !e.isDeleted);
  const board_text = elements
    .filter((e) => e.type === 'text' && e.text)
    .sort((a, b) => a.y - b.y)
    .map((e) => e.text)
    .join('\n');

  let board_image_b64 = null;   // sent to the API only; never saved to localStorage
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
  return { board_text, board_image_b64 };
}