// DAI Sessioni Claude, plugin Stream Deck + (bozza 0.2, da provare con Matteo).
// Schema Codex Micro (manuale learn.chatgpt.com letto il 06/12/2026); fonte unica di stato: Cruscotto Daily /deck.json.
// Protocollo WebSocket SDK v2 senza dipendenze (Node 24: WebSocket e fetch globali). Non invia mai testo alle sessioni.
"use strict";
const { execFile } = require("child_process");

const arg = (k) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : undefined; };
const PORT = arg("-port"), UUID = arg("-pluginUUID"), REG = arg("-registerEvent");
const CR = process.env.DAI_CRUSCOTTO || "http://127.0.0.1:8765";  // non "localhost": su ::1 può rispondere un altro programma (15/12/2026)
//  // variabile solo per le prove a secco
const H = { "X-Cruscotto": "1", "Content-Type": "application/json" };
// colori del manuale Micro: ambra attende, verde finita non letta, blu lavora, bianco inattiva, spento nessuna
const COL = { attende: "#EE8A1C", approva: "#D9541A", nonletta: "#2E9E4F", lavora: "#2F6FD0", inattiva: "#D8D8D8", vuoto: "#151515" };
const TXT = { attende: "#000", approva: "#fff", nonletta: "#fff", lavora: "#fff", inattiva: "#000", vuoto: "#555" };
const ETI = { attende: "attende", nonletta: "da vedere", lavora: "lavora", inattiva: "", vuoto: "" };
const PRIO_OK = { attende: 1, nonletta: 1, lavora: 1, inattiva: 1 };   // gli stati che il cruscotto puo' mandare
const DOPPIO_MS = 350, ATTENUA_MS = 3 * 60 * 1000;

const ws = new WebSocket(`ws://127.0.0.1:${PORT}`);
const ctx = new Map();          // context -> {action, idx}
let sessioni = [], sel = 0, scelta = null;   // scelta = {v: "Si" | "No", id} mentre la manopola di risposta e' in uso: vale solo per quella sessione
let nPrep = 0;
let esitoR = { t: 0, txt: "", id: null };              // esito dell'ultima risposta preparata, mostrato per qualche secondo sulla striscia
const inVolo = new Set();
let ultimaAttivita = Date.now(), attenuato = false, prima = new Map(), lampo = false;

const send = (event, context, payload) => ws.send(JSON.stringify({ event, context, payload }));
const esc = (s) => String(s || "").replace(/[<&>"]/g, "");
// tasto: titolo su 2 righe (circa 11 caratteri l'una), sotto lo stato
const a3 = (t) => { const w = String(t || "").split(/\s+/), r = [""]; for (const x of w) { if ((r[r.length - 1] + " " + x).trim().length > 13 && r[r.length - 1]) r.push(x); else r[r.length - 1] = (r[r.length - 1] + " " + x).trim(); } if (r.length > 3) r[2] = r[2].slice(0, 12) + "."; while (r.length < 3) r.push(""); return r.slice(0, 3).map((x) => x.slice(0, 14)); };
const svg = (bg, fg, t1, t2, bordo) => { const l = a3(t1); return "data:image/svg+xml;charset=utf8," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144"><rect width="144" height="144" fill="${bg}"/>` +
  (bordo ? `<rect x="5" y="5" width="134" height="134" fill="none" stroke="#fff" stroke-width="8"/>` : "") +
  l.map((x, i) => `<text x="72" y="${36 + i * 26}" font-family="Helvetica" font-weight="bold" font-size="20" fill="${fg}" text-anchor="middle">${esc(x)}</text>`).join("") +
  `<text x="72" y="125" font-family="Helvetica" font-size="17" fill="${fg}" text-anchor="middle">${esc(t2).slice(0, 13)}</text></svg>`); };
const LOGF = require("path").join(__dirname, "..", "logs", "dai.log");
const log = (m) => { try { require("fs").mkdirSync(require("path").dirname(LOGF), { recursive: true }); require("fs").appendFileSync(LOGF, new Date().toISOString() + " " + m + "\n"); } catch (e) {} };
const TIPO = { appr: "approva", risp: "rispondi", fare: "da fare" };  // stessa classificazione del Cruscotto
const eti = (s) => (s.stato === "attende" && TIPO[s.tipo]) || ETI[s.stato];
// testo a capo per la striscia: n righe da circa 30 caratteri, l'ultima con i puntini
const righe = (t, n) => { const w = String(t || "").split(/\s+/), out = [""]; for (const x of w) { if ((out[out.length - 1] + " " + x).trim().length > 22) out.push(x); else out[out.length - 1] = (out[out.length - 1] + " " + x).trim(); } while (out.length < n) out.push(""); if (out.length > n) out[n - 1] += " ..."; return out.slice(0, n); };
const breve = (t) => String(t || "").split(/\s+/).slice(0, 2).join(" ");

let inCorso = false, falliti = 0;
const STABILE_MS = 500;   // un tasto che ha appena cambiato sessione apre ancora la precedente: nessuno legge e preme in mezzo secondo
async function aggiorna() {
  if (inCorso) return;            // una richiesta alla volta: se il cruscotto e' lento non si accodano
  inCorso = true;
  try {
    const r = await fetch(CR + "/deck.json", { headers: H, signal: AbortSignal.timeout(4000) });
    if (!r.ok) throw new Error("risposta " + r.status);
    const d = await r.json();
    // risposta leggibile ma incompleta = errore come gli altri: si contano, e i dati buoni restano
    if (!d || !Array.isArray(d.sessioni) || d.sessioni.some((s) => !s || typeof s.id !== "string" || typeof s.stato !== "string" || !Object.hasOwn(PRIO_OK, s.stato) || typeof s.titolo !== "string" || !Number.isFinite(s.ult))) throw new Error("risposta non valida");
    const nuove = d.sessioni;
    falliti = 0;
    // risveglio solo quando una sessione PASSA ad "attende" (manuale: le luci tornano quando un agente cambia stato)
    for (const s of nuove) if (s.stato === "attende" && prima.get(s.id) !== "attende") ultimaAttivita = Date.now();
    prima = new Map(nuove.map((s) => [s.id, s.stato]));
    sessioni = nuove;
    if (sel >= sessioni.length) sel = Math.max(0, sessioni.length - 1);
  } catch (e) {
    // un errore isolato non spegne i tasti: si tengono gli ultimi dati buoni; dopo 10 errori di fila si svuota
    if (++falliti === 1 || falliti % 30 === 0) log("cruscotto non raggiungibile (" + falliti + "): " + e.message);
    if (falliti >= 10) sessioni = [];
  } finally { inCorso = false; }
  attenuato = Date.now() - ultimaAttivita > ATTENUA_MS;
  lampo = !lampo;
  disegna();
}

const dom = (s) => (s && (s.dh || s.domanda)) || "";   // impronta della domanda intera se il cruscotto la manda
const valida = (sc, s) => !!(s && s.id === sc.id && s.stato === "attende" && s.tipo === "appr" && dom(s) === sc.domanda && s.ult === sc.ult);
function disegna() {
  // la scelta si convalida PRIMA di disegnare qualsiasi tasto: il tasto rosso "Annulla" c'e' solo se c'e' davvero una scelta
  if (scelta && !valida(scelta, sessioni[sel])) scelta = null;
  for (const [c, a] of ctx) {
    if (a.action.endsWith(".sessione")) {
      const s = sessioni[a.idx] || null;
      // il bersaglio del tasto e' la sessione DISEGNATA; se cambia si ricorda la precedente per STABILE_MS (vedi keyDown)
      if ((s ? s.id : null) !== (a.sess ? a.sess.id : null)) { a.prec = s ? a.sess || null : null; a.tCambio = Date.now(); }   // tasto svuotato: nessun bersaglio
      a.sess = s;
      if (!s) { send("setImage", c, { image: svg(COL.vuoto, TXT.vuoto, "", "") }); continue; }
      const k = attenuato && s.stato !== "attende" ? "vuoto" : (s.stato === "attende" && s.tipo === "appr" ? "approva" : s.stato);
      const pulsa = a.idx === sel && lampo;          // la sessione evidenziata pulsa, come sul Micro
      send("setImage", c, { image: svg(COL[k], TXT[k], s.titolo, eti(s), pulsa) });
    } else if (a.action.endsWith(".comando")) {
      if (a.idx === 7 && scelta) send("setImage", c, { image: svg("#C02020", "#fff", "Annulla", "") });
      else send("setImage", c, { image: svg("#333", "#fff", comando(a.idx).nome, "") });
    } else if (a.action.endsWith(".scorri") || a.action.endsWith(".manopola")) {
      // la striscia intera mostra le sessioni: manopola 1 la scelta, 2-4 le successive
      const i = sessioni.length ? (sel + a.idx) % sessioni.length : 0, s = sessioni[i];
      a.sess = (!s || (a.idx && sessioni.length <= a.idx)) ? null : s;   // il tocco apre solo cio' che il segmento mostra
      if (!a.sess) { send("setFeedback", c, { title: "", r1: "", r2: "", r3: "", indicator: { value: 0 } }); continue; }
      const t = righe(s.titolo, 3);
      send("setFeedback", c, { title: Date.now() - (a.err || 0) < 4000 ? "NON APERTA" : `${i + 1}/${sessioni.length}  ${eti(s)}`, r1: t[0], r2: t[1], r3: t[2], indicator: { value: a.idx ? 0 : Math.round(100 * (sel + 1) / sessioni.length) } });
    } else if (a.action.endsWith(".risposta")) {
      const s = sessioni[sel];
      const ok = s && s.stato === "attende" && s.tipo === "appr";   // Si/No solo dove c'e' da approvare
      // il layout ha tre righe (r1-r3): domanda su due, la terza per scelta ed esito
      const d = righe(s ? (s.domanda || s.titolo) : "", 2);
      send("setFeedback", c, { title: s ? breve(s.titolo) : "Risposta", r1: d[0], r2: d[1],
        r3: Date.now() - esitoR.t < 5000 && s && esitoR.id === s.id ? esitoR.txt : ok ? (scelta ? "> " + scelta.v + "  (premi)" : "ruota: <No  Si>") : "non da approvare",
        indicator: { value: scelta && scelta.v === "Si" ? 100 : 0 } });
    }
  }
}

// tasti 6, 7, 8 (indici 5, 6, 7 sulla griglia 4x2)
function comando(idx) {
  if (idx === 6) return { nome: "Daily", fn: (c) => apriTitolo(/^Task Daily/, c) };
  if (idx === 7) return { nome: "Claude", fn: (c) => execFile("open", ["-a", "Claude"], (err) => err && c && send("showAlert", c)) };   // porta Claude in primo piano (non crea una sessione)
  return { nome: "Cruscotto", fn: () => execFile("open", [CR]) };
}

// manopole 2-4: volume, zoom, scorrimento della finestra in primo piano
const osa = (x) => execFile("osascript", ["-e", x], (err) => err && log("osascript: " + err.message));
const tasto = (k, n, cmd) => osa(`tell application "System Events" to repeat ${n} times\n key code ${k}${cmd ? " using command down" : ""}\n end repeat`);
function manopola(idx, t) {
  if (idx === 1) volume(t);
  else if (idx === 2) tasto(t > 0 ? 24 : 27, Math.abs(t), true);   // Cmd + / Cmd -
  else if (idx === 3) tasto(t > 0 ? 125 : 126, Math.abs(t), false); // freccia giu / su
}
// volume: gli scatti si sommano e si applica un comando alla volta (due letture insieme perdevano scatti); valore fra 0 e 100.
// alcune uscite (monitor, HDMI, certe cuffie USB) non hanno volume regolabile: "output volume" e' missing value
let volPend = 0, volAttivo = false;
function volume(t) {
  volPend += t;
  if (volAttivo || !volPend) return;
  volAttivo = true;
  const d = volPend * 4; volPend = 0;
  execFile("osascript", ["-e", `set v to output volume of (get volume settings)\nif v is not missing value then\nset n to v + (${d})\nif n > 100 then set n to 100\nif n < 0 then set n to 0\nset volume output volume n\nend if`],
    (err) => { if (err) log("osascript volume: " + err.message); volAttivo = false; volume(0); });
}
function premi(idx) {
  if (idx === 1) osa("set m to output muted of (get volume settings)\nif m is not missing value then set volume output muted (not m)");
  else if (idx === 2) tasto(29, 1, true);                          // Cmd 0
  else if (idx === 3) tasto(125, 1, true);                         // Cmd freccia giu
}

// le aperture vanno una alla volta, nell'ordine delle pressioni: l'ultima premuta e' quella che resta davanti
let coda = Promise.resolve();
const inCoda = (fn) => { const p = coda.then(fn); coda = p.catch(() => false); return p; };
function apri(s, c) { return inCoda(() => apri1(s, c)); }
async function apri1(s, c) {
  if (!s) return false;
  try {
    const r = await fetch(`${CR}/apri?id=${encodeURIComponent(s.id)}&t=${encodeURIComponent(s.titolo)}`, { headers: H, signal: AbortSignal.timeout(50000) });   // il server aspetta al piu' 10 s il suo turno e 30 s lo script
    const esito = await r.text();
    log(`apri ${s.titolo}: ${r.status} ${esito}`);
    // il tasto conferma solo se il cruscotto ha aperto davvero; altrimenti il triangolo di avviso
    const ok = r.ok && !/non riuscita|non aperta|non valido|scaduto/.test(esito);
    if (c) send(ok ? "showOk" : "showAlert", c);
    if (!ok) return false;
    // aperta = vista: stessa regola della pagina del Cruscotto, cosi' il verde "da vedere" si spegne
    fetch(CR + "/personalizza", { method: "POST", headers: H, signal: AbortSignal.timeout(5000), body: JSON.stringify({ tipo: "visto", id: s.id, u: Math.floor(s.ult) }) }).catch((e) => log("visto: " + e.message));
    return true;
  } catch (e) { log("apri: " + e.message); if (c) send("showAlert", c); return false; }
}
function apriTitolo(re, c) { return inCoda(() => apriTitolo1(re, c)); }   // in coda dalla pressione, ricerca compresa
async function apriTitolo1(re, c) {
  // la piu' recente fra TUTTE le sessioni dell'ultimo mese, non solo fra quelle del periodo o della selezione del cruscotto
  let s = sessioni.filter((x) => re.test(x.titolo)).sort((a, b) => b.ult - a.ult)[0];
  try {
    const r = await fetch(CR + "/elenco.json?ore=720", { headers: H, signal: AbortSignal.timeout(8000) });
    const x = (await r.json()).filter((e) => e && typeof e.id === "string" && Number.isFinite(e.u) && re.test(e.t || "")).sort((a, b) => b.u - a.u)[0];
    if (x && (!s || x.u > s.ult)) s = { id: x.id, titolo: x.t, ult: x.u };
  } catch (e) { log("elenco: " + e.message); }
  if (!s) { log("nessuna sessione con titolo " + re); if (c) send("showAlert", c); return false; }
  return apri1(s, c);
}

function preparaRisposta(sc) { return inCoda(() => prepara1(sc)); }   // copia, registro e apertura in coda come un'operazione sola
async function prepara1(sc) {
  // all'uscita dalla coda si ricontrolla sui dati di ADESSO: se la sessione non chiede piu' quella approvazione non si copia nulla
  const s = sessioni.find((x) => x.id === sc.id), v = sc.v;
  if (!valida(sc, s)) { log("risposta scartata: la sessione non chiede piu' quella approvazione"); return false; }
  // nessun invio automatico: copia negli appunti, registra nel Cruscotto, apre la sessione; Matteo incolla e invia.
  // Restituisce true solo se tutti e tre i passi sono riusciti.
  const testo = v === "Si" ? "si, procedi" : "no";
  try {
    await new Promise((ok, ko) => { const p = execFile("pbcopy", (err) => (err ? ko(err) : ok())); p.stdin.end(testo); });
    const r = await fetch(CR + "/deck/risposta", { method: "POST", headers: H, signal: AbortSignal.timeout(5000), body: JSON.stringify({ id: s.id, titolo: s.titolo, risposta: testo, domanda: s.domanda }) });
    if (!r.ok) throw new Error("registro: risposta " + r.status);
  } catch (e) { log("risposta non preparata: " + e.message); return false; }
  return apri1(s);
}

ws.onerror = (e) => log("ws errore " + (e.message || e.type));
ws.onclose = (e) => log("ws chiuso " + e.code);
ws.onopen = () => { log("connesso, registro"); ws.send(JSON.stringify({ event: REG, uuid: UUID })); aggiorna(); setInterval(aggiorna, 1000); };
ws.onmessage = (m) => {
  const e = JSON.parse(m.data), c = e.context;
  if (!["dialRotate"].includes(e.event)) log("evento " + e.event + " " + (e.action || "") + " " + JSON.stringify((e.payload || {}).coordinates || ""));
  if (["keyDown", "dialRotate", "dialDown", "touchTap"].includes(e.event)) { ultimaAttivita = Date.now(); attenuato = false; }
  switch (e.event) {
    case "willAppear": {
      const co = (e.payload && e.payload.coordinates) || { column: 0, row: 0 };
      ctx.set(c, { action: e.action, idx: co.row * 4 + co.column });
      disegna(); break;
    }
    case "willDisappear": ctx.delete(c); break;
    case "keyDown": {
      const a = ctx.get(c); if (!a) break;
      if (a.action.endsWith(".sessione")) {
        const now = Date.now();
        // un tocco = apre la sessione disegnata sul tasto; se il disegno e' cambiato da meno di STABILE_MS, quella di prima
        const bersaglio = (now - (a.tCambio || 0) < STABILE_MS && a.prec) || a.sess;
        if (!bersaglio) { send("showAlert", c); log("tasto " + a.idx + ": nessuna sessione"); }
        else {
          const i = sessioni.findIndex((x) => x.id === bersaglio.id); if (i >= 0) sel = i;
          // un secondo tocco sulla STESSA sessione e' ignorato solo mentre la sua apertura e' in corso (e per DOPPIO_MS dopo): se fallisce si puo' riprovare subito
          if (!inVolo.has(bersaglio.id)) { const id = bersaglio.id; inVolo.add(id); apri(bersaglio, c).then((ok) => (ok ? setTimeout(() => inVolo.delete(id), DOPPIO_MS) : inVolo.delete(id)), () => inVolo.delete(id)); }
        }
      } else if (a.action.endsWith(".comando")) {
        if (a.idx === 7 && scelta) scelta = null;   // tasto 8 rosso = annulla la scelta in corso
        else comando(a.idx).fn(c);
      }
      disegna(); break;
    }
    case "dialRotate": {
      const a = ctx.get(c); if (!a) break;
      const t = e.payload.ticks || 0;
      if (a.action.endsWith(".manopola") && t) manopola(a.idx, t);
      if (a.action.endsWith(".scorri") && sessioni.length) sel = (sel + t + sessioni.length * 10) % sessioni.length;
      const s0 = sessioni[sel];
      // verso della rotazione, non numero di eventi: destra = Si, sinistra = No, comunque arrivino raggruppati gli scatti
      if (a.action.endsWith(".risposta") && t && s0 && s0.stato === "attende" && s0.tipo === "appr") { scelta = { v: t > 0 ? "Si" : "No", id: s0.id, domanda: dom(s0), ult: s0.ult }; esitoR.t = 0; }   // nuova scelta: l'esito precedente non vale piu'
      disegna(); break;
    }
    case "dialDown": case "touchTap": {
      const a = ctx.get(c); if (!a) break;
      // striscia: il tocco e la pressione di "scorri" aprono la sessione mostrata su QUEL segmento; un segmento vuoto non fa nulla
      const striscia = (x) => { if (x.sess) apri(x.sess).then((ok) => { if (!ok) { x.err = Date.now(); disegna(); } }); };   // apertura fallita: lo dice il segmento
      if (a.action.endsWith(".scorri")) striscia(a);
      if (a.action.endsWith(".manopola")) { if (e.event === "touchTap") striscia(a); else premi(a.idx); }
      if (a.action.endsWith(".risposta") && scelta) {
        // la risposta va solo alla sessione per cui e' stata scelta, e solo se chiede ancora un'approvazione
        const sc0 = scelta, s = sessioni.find((x) => x.id === sc0.id); scelta = null;
        if (valida(sc0, s)) {
          const giro = ++nPrep;   // solo l'ultima preparazione puo' scrivere l'esito: negli appunti c'e' la sua risposta
          esitoR = { t: Date.now(), txt: "preparo...", id: s.id };
          preparaRisposta(sc0).then((ok) => { if (giro !== nPrep) return; esitoR = { t: Date.now(), txt: ok ? "copiata " + (sc0.v === "Si" ? "SI" : "NO") + ": incolla" : "NON riuscita", id: s.id }; disegna(); });
        } else esitoR = { t: Date.now(), txt: "non piu' da approvare", id: sc0.id };
      }
      disegna(); break;
    }
  }
};
