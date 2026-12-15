"""Stato delle sessioni per lo Stream Deck (schema Codex Micro), dal Cruscotto come fonte unica.

Stati (manuale Codex Micro, learn.chatgpt.com, letto il 06/12/2026):
  attende  = ambra   (attesa vera del Cruscotto, non segnata fatta)
  nonletta = verde   (risultato nuovo non ancora aperto: stessa regola "visti" della pagina)
  lavora   = blu     (hook Claude Code: ~/claude-status-led/state.json = Y per uno dei suoi cliSessionId)
  inattiva = bianco
  errore   = rosso   (nessuna fonte affidabile oggi: non emesso)
Ordine "prioritarie": attende, nonletta, lavora, inattiva. Dentro ogni stato la piu' recente in alto; con "vecchie in alto"
scelto nella pagina, chi attende va dalla piu' vecchia: come "In corso", cosi' il tasto 1 e' la prima tessera (14/12/2026).
"""
import hashlib, json, os, time

LED = os.path.expanduser("~/claude-status-led/state.json")
PRIO = {"attende": 0, "nonletta": 1, "lavora": 2, "inattiva": 3}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _led():
    try:
        st = json.load(open(LED))
        return {k for k, v in st.items() if isinstance(v, dict) and v.get("s") == "Y" and time.time() - _num(v.get("t")) < 3 * 3600}
    except Exception:
        return set()


def stato(righe, pers, fatti, tipo_attesa):
    """righe = cruscotto.carica(...); restituisce l'elenco ordinato per il deck."""
    vis = (pers or {}).get("visti") or {}
    vda = _num((pers or {}).get("visti_da"))
    lavora = _led()
    out = []
    for r in righe:
        # millisecondi interi come nei pulsanti della pagina (data-u): un .5 non deve lasciare "da fare" ciò che è fatto
        fatto = r["id"] in fatti and int(r["ult"]) <= _num(fatti[r["id"]])
        if r.get("archiviata") and not (r.get("attesa") and not fatto):  # come la pagina: un'archiviata che aspetta resta in vista
            continue
        if r.get("attesa") and not fatto:
            s = "attende"
        elif any(c in lavora for c in r.get("cli") or []):
            s = "lavora"
        elif int(r["ult"]) > max(_num(vis.get(r["id"])), vda):
            s = "nonletta"
        else:
            s = "inattiva"
        out.append({"id": r["id"], "titolo": r.get("titolo", ""), "stato": s,
                    "tipo": tipo_attesa(r) if s == "attende" else "", "domanda": (r.get("azione") or "")[:300],
                    "dh": hashlib.md5((r.get("azione") or "").encode()).hexdigest()[:12],  # impronta della domanda intera: il deck riconosce se cambia oltre il carattere 300
                    "ult": r["ult"], "madre": r.get("madre") or ""})
    # chi attende: dalla piu' recente (14/12/2026, Matteo); dalla piu' vecchia solo se nella pagina e' scelto "vecchie in alto"
    vecchie = (pers or {}).get("ordine_vista") == "u+"
    out.sort(key=lambda x: (PRIO[x["stato"]], x["ult"] if (x["stato"] == "attende" and vecchie) else -x["ult"]))
    return out


def registra_risposta(percorso, d):
    """Registro delle risposte preparate dal deck (traccia per R36). Non invia nulla alla sessione."""
    voce = {"ms": int(time.time() * 1000), "sessione": str(d.get("id") or "")[:80], "titolo": str(d.get("titolo") or "")[:200],
            "risposta": str(d.get("risposta") or "")[:50], "domanda": str(d.get("domanda") or "")[:300], "canale": "deck"}
    try:
        lista = json.load(open(percorso))
        if not isinstance(lista, list):
            lista = []
    except Exception:
        lista = []
    lista = (lista + [voce])[-2000:]
    with open(percorso + ".tmp", "w") as f:
        json.dump(lista, f, ensure_ascii=False)
    os.replace(percorso + ".tmp", percorso)
    return voce
