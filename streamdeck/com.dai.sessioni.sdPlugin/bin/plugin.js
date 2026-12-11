// DAI Sessioni Claude, plugin Stream Deck + (bozza 0.2, da provare con Matteo).
// Schema Codex Micro (manuale learn.chatgpt.com letto il 06/12/2026); fonte unica di stato: Cruscotto Daily /deck.json.
// Protocollo WebSocket SDK v2 senza dipendenze (Node 24: WebSocket e fetch globali). Non invia mai testo alle sessioni.
"use strict";
const { execFile } = require("child_process");

const arg = (k) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : undefined; };
const PORT = arg("-port"), UUID = arg("-pluginUUID"), REG = arg("-registerEvent");
const CR = process.env.DAI_CRUSCOTTO || "http://localhost:8765";  // variabile solo per le prove a secco
const H = { "X-Cruscotto": "1", "Content-Type": "application/json" };
// colori del manuale Micro: ambra attende, verde finita non letta, blu lavora, bianco inattiva, spento nessuna
const COL = { attende: "#E0A000", nonletta: "#2E9E4F", lavora: "#2F6FD0", inattiva: "#D8D8D8", vuoto: "#151515" };
const TXT = { attende: "#000", nonletta: "#fff", lavora: "#fff", inattiva: "#000", vuoto: "#555" };
const ETI = { attende: "attende", nonletta: "da vedere", lavora: "lavora", inattiva: "", vuoto: "" };
const DOPPIO_MS = 350, ATTENUA_MS = 3 * 60 * 1000;

const ws = new WebSocket(`ws://127.0.0.1:${PORT}`);
const ctx = new Map();          // context -> {action, idx}
let sessioni = [], sel = 0, scelta = null;   // scelta = "Si" | "No" mentre la manopola 2 e' in uso
let ultimoTocco = { idx: -1, t: 0 }, ultimaAttivita = Date.now(), attenuato = false, prima = new Map(), lampo = false;

const send = (event, context, payload) => ws.send(JSON.stringify({ event, context, payload }));
const esc = (s) => String(s || "").replace(/[<&>"]/g, "");
const svg = (bg, fg, t1, t2, bordo) => "data:image/svg+xml;charset=utf8," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144"><rect width="144" height="144" fill="${bg}"/>` +
  (bordo ? `<rect x="5" y="5" width="134" height="134" fill="none" stroke="#fff" stroke-width="8"/>` : "") +
  `<text x="72" y="66" font-family="Helvetica" font-size="21" fill="${fg}" text-anchor="middle">${esc(t1).slice(0, 12)}</text>` +
  `<text x="72" y="98" font-family="Helvetica" font-size="17" fill="${fg}" text-anchor="middle">${esc(t2).slice(0, 13)}</text></svg>`);
const LOGF = require("path").join(__dirname, "..", "logs", "dai.log");
const log = (m) => { try { require("fs").mkdirSync(require("path").dirname(LOGF), { recursive: true }); require("fs").appendFileSync(LOGF, new Date().toISOString() + " " + m + "\n"); } catch (e) {} };
const TIPO = { appr: "approva", risp: "rispondi", fare: "da fare" };  // stessa classificazione del Cruscotto
const eti = (s) => (s.stato === "attende" && TIPO[s.tipo]) || ETI[s.stato];
// testo a capo per la striscia: n righe da circa 30 caratteri, l'ultima con i puntini
const righe = (t, n) => { const w = String(t || "").split(/\s+/), out = [""]; for (const x of w) { if ((out[out.length - 1] + " " + x).trim().length > 30) out.push(x); else out[out.length - 1] = (out[out.length - 1] + " " + x).trim(); } while (out.length < n) out.push(""); if (out.length > n) out[n - 1] += " ..."; return out.slice(0, n); };
const breve = (t) => String(t || "").split(/\s+/).slice(0, 2).join(" ");

async function aggiorna() {
  try {
    const r = await fetch(CR + "/deck.json", { headers: H });
    const d = await r.json();
    const nuove = d.sessioni || [];
    // risveglio solo quando una sessione PASSA ad "attende" (manuale: le luci tornano quando un agente cambia stato)
    for (const s of nuove) if (s.stato === "attende" && prima.get(s.id) !== "attende") ultimaAttivita = Date.now();
    prima = new Map(nuove.map((s) => [s.id, s.stato]));
    sessioni = nuove;
    if (sel >= sessioni.length) sel = Math.max(0, sessioni.length - 1);
  } catch (e) { log("cruscotto non raggiungibile: " + e.message); sessioni = []; }
  attenuato = Date.now() - ultimaAttivita > ATTENUA_MS;
  lampo = !lampo;
  disegna();
}

function disegna() {
  for (const [c, a] of ctx) {
    if (a.action.endsWith(".sessione")) {
      const s = sessioni[a.idx];
      if (!s) { send("setImage", c, { image: svg(COL.vuoto, TXT.vuoto, "", "") }); continue; }
      const k = attenuato && s.stato !== "attende" ? "vuoto" : s.stato;
      const pulsa = a.idx === sel && lampo;          // la sessione evidenziata pulsa, come sul Micro
      send("setImage", c, { image: svg(COL[k], TXT[k], breve(s.titolo), eti(s), pulsa) });
    } else if (a.action.endsWith(".comando")) {
      if (a.idx === 7 && scelta) send("setImage", c, { image: svg("#C02020", "#fff", "Annulla", "") });
      else send("setImage", c, { image: svg("#333", "#fff", comando(a.idx).nome, "") });
    } else if (a.action.endsWith(".scorri")) {
      const s = sessioni[sel];
      if (!s) { send("setFeedback", c, { title: "Sessioni", r1: "nessuna", r2: "", r3: "", r4: "", indicator: { value: 0 } }); continue; }
      const t = righe(s.titolo, 3);
      send("setFeedback", c, { title: `${sel + 1}/${sessioni.length}  ${eti(s)}`, r1: t[0], r2: t[1], r3: t[2],
        r4: s.stato === "attende" ? "premi: apri" : "", indicator: { value: Math.round(100 * (sel + 1) / sessioni.length) } });
    } else if (a.action.endsWith(".risposta")) {
      const s = sessioni[sel];
      const ok = s && s.stato === "attende" && s.tipo === "appr";   // Si/No solo dove c'e' da approvare
      const d = righe(s ? (s.domanda || s.titolo) : "", 3);
      send("setFeedback", c, { title: s ? breve(s.titolo) : "Risposta", r1: d[0], r2: d[1], r3: d[2],
        r4: ok ? (scelta ? "> " + scelta + "  (premi)" : "ruota: Si / No") : "non da approvare", indicator: { value: scelta === "Si" ? 100 : 0 } });
    }
  }
}

// tasti 6, 7, 8 (indici 5, 6, 7 sulla griglia 4x2)
function comando(idx) {
  if (idx === 6) return { nome: "Daily", fn: () => apriTitolo(/^Task Daily/) };
  if (idx === 7) return { nome: "Nuova", fn: () => execFile("open", ["-a", "Claude"]) };
  return { nome: "Cruscotto", fn: () => execFile("open", [CR]) };
}

async function apri(s) {
  if (!s) return;
  try {
    const r = await fetch(`${CR}/apri?id=${encodeURIComponent(s.id)}&t=${encodeURIComponent(s.titolo)}`, { headers: H });
    log(`apri ${s.titolo}: ${await r.text()}`);
    // aperta = vista: stessa regola della pagina del Cruscotto, cosi' il verde "da vedere" si spegne
    await fetch(CR + "/personalizza", { method: "POST", headers: H, body: JSON.stringify({ tipo: "visto", id: s.id, u: s.ult }) });
  } catch (e) { log("apri: " + e.message); }
}
function apriTitolo(re) { apri(sessioni.filter((s) => re.test(s.titolo)).sort((a, b) => b.ult - a.ult)[0]); }

async function preparaRisposta(s) {
  // nessun invio automatico: registra nel Cruscotto, copia negli appunti, apre la sessione; Matteo incolla e invia
  const testo = scelta === "Si" ? "si, procedi" : "no";
  const p = execFile("pbcopy"); p.stdin.end(testo);
  try { await fetch(CR + "/deck/risposta", { method: "POST", headers: H, body: JSON.stringify({ id: s.id, titolo: s.titolo, risposta: testo, domanda: s.domanda }) }); }
  catch (e) { log("registro risposta: " + e.message); }
  await apri(s);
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
        if (ultimoTocco.idx === a.idx && now - ultimoTocco.t < DOPPIO_MS) apri(sessioni[a.idx]);  // doppio tocco = apre
        else sel = a.idx;                                                                           // tocco singolo = evidenzia
        ultimoTocco = { idx: a.idx, t: now };
      } else if (a.action.endsWith(".comando")) {
        if (a.idx === 7 && scelta) scelta = null;   // tasto 8 rosso = annulla la scelta in corso
        else comando(a.idx).fn();
      }
      disegna(); break;
    }
    case "dialRotate": {
      const a = ctx.get(c); if (!a) break;
      const t = e.payload.ticks || 0;
      if (a.action.endsWith(".scorri") && sessioni.length) sel = (sel + t + sessioni.length * 10) % sessioni.length;
      const s0 = sessioni[sel];
      if (a.action.endsWith(".risposta") && t && s0 && s0.stato === "attende" && s0.tipo === "appr") scelta = scelta === "Si" ? "No" : "Si";
      disegna(); break;
    }
    case "dialDown": case "touchTap": {
      const a = ctx.get(c); if (!a) break;
      if (a.action.endsWith(".scorri")) apri(sessioni[sel]);
      if (a.action.endsWith(".risposta") && scelta && sessioni[sel]) { preparaRisposta(sessioni[sel]); scelta = null; send("showOk", c); }
      disegna(); break;
    }
  }
};
