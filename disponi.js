// Dispone in griglia le finestre dell'app Claude sullo schermo principale, adattandosi allo schermo.
// Uso: osascript -l JavaScript disponi.js <n|0>   (0 = tutte quelle che entrano). Serve il permesso Accessibilità.
// Regole: celle non sotto MINW x MINH punti; tra le griglie possibili sceglie quella con le celle più vicine
// a un rettangolo 4:3 orizzontale e con meno caselle vuote. Se le finestre non entrano, dispone le prime e le conta.
ObjC.import('AppKit');
const MINW = 640, MINH = 460, FORMA = 1.33;

function griglia(k, W, H) {
  let best = null;
  for (let c = 1; c <= k; c++) {
    const r = Math.ceil(k / c), w = W / c, h = H / r;
    if (w < MINW || h < MINH) continue;
    const s = Math.abs(Math.log((w / h) / FORMA)) + 0.15 * (c * r - k);
    if (!best || s < best.s) best = { c, r, s };
  }
  return best;
}

// porta tutte le finestre di Claude sopra le altre app (anche quelle che non entrano nella griglia)
function primoPiano(fin) {
  for (let i = fin.length - 1; i >= 0; i--) { try { fin[i].actions['AXRaise'].perform(); } catch (e) {} }
  const apps = $.NSWorkspace.sharedWorkspace.runningApplications;
  for (let i = 0; i < apps.count; i++) { const a = apps.objectAtIndex(i); if (ObjC.unwrap(a.localizedName) === 'Claude') a.activateWithOptions(3); }
}

function run(argv) {
  const n = parseInt(argv[0] || '0', 10);
  const app = Application('System Events').processes.byName('Claude');
  const fin = app.windows().filter(w => { try { return w.subrole() === 'AXStandardWindow'; } catch (e) { return false; } });
  const tot = fin.length;
  const sc = $.NSScreen.mainScreen, pieno = sc.frame, vis = sc.visibleFrame;
  const W = vis.size.width, H = vis.size.height;
  const x0 = vis.origin.x, y0 = pieno.size.height - vis.origin.y - H;
  let k = n > 0 ? Math.min(n, tot) : tot;
  let g = griglia(k, W, H);
  while (!g && k > 1) g = griglia(--k, W, H);          // troppe per questo schermo: tiene le prime che entrano
  if (!g || k === 0) return JSON.stringify({ finestre: tot, disposte: 0, schermo: [W, H] });
  const w = Math.floor(W / g.c), h = Math.floor(H / g.r);
  for (let i = 0; i < k; i++) {
    const r = Math.floor(i / g.c), c = i % g.c;
    fin[i].position = [x0 + c * w, y0 + r * h];
    fin[i].size = [w, h];
  }
  primoPiano(fin);
  return JSON.stringify({ finestre: tot, disposte: k, griglia: g.c + 'x' + g.r, schermo: [Math.round(W), Math.round(H)] });
}
