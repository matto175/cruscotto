#!/usr/bin/env python3
"""Stato delle sessioni Claude Code per uno Stream Deck a 8 tasti (bozza, sola lettura).

Legge ~/claude-status-led/state.json (scritto dagli hook esistenti: R attende/permesso,
Y lavora, G finito) e ricava il progetto dal transcript in ~/.claude/projects/.
Schema: tasti 1-5 = sessioni piu' urgenti, 6 = Apri Cruscotto, 7 = Daily, 8 = Nuova sessione.
Non invia nulla alle sessioni e non modifica file.
Uso: deck_stato.py [--json]
"""
import json, os, sys, glob, time

STATE = os.path.expanduser("~/claude-status-led/state.json")
PROJ = os.path.expanduser("~/.claude/projects")
PRIO = {"R": 0, "Y": 1, "G": 2}
COLORE = {"R": "ambra (attende te)", "Y": "blu (lavora)", "G": "verde (finito)"}
TASTI_SESSIONE = 5


def progetto(sid):
    hit = glob.glob(os.path.join(PROJ, "*", sid + ".jsonl"))
    if not hit:
        return "?"
    nome = os.path.basename(os.path.dirname(hit[0]))
    return nome.strip("-").split("-")[-1] or nome


def main():
    try:
        st = json.load(open(STATE))
    except Exception:
        st = {}
    now = time.time()
    righe = sorted(
        ({"sid": k, "s": v["s"], "min": int((now - v["t"]) / 60)} for k, v in st.items()),
        key=lambda r: (PRIO.get(r["s"], 9), -r["min"] if r["s"] == "R" else r["min"]),
    )
    tasti = []
    for i in range(TASTI_SESSIONE):
        if i < len(righe):
            r = righe[i]
            tasti.append({"tasto": i + 1, "progetto": progetto(r["sid"]), "stato": r["s"],
                          "colore": COLORE.get(r["s"], "?"), "da_min": r["min"], "sid": r["sid"]})
        else:
            tasti.append({"tasto": i + 1, "progetto": "", "stato": "-", "colore": "spento"})
    tasti += [{"tasto": 6, "azione": "Apri Cruscotto"}, {"tasto": 7, "azione": "Daily"},
              {"tasto": 8, "azione": "Nuova sessione"}]
    extra = max(0, len(righe) - TASTI_SESSIONE)
    if "--json" in sys.argv:
        out = {"tasti": tasti, "sessioni_non_mostrate": extra}
        if "--tutte" in sys.argv:  # elenco completo per la manopola del plugin
            out["sessioni"] = [{"sid": r["sid"], "progetto": progetto(r["sid"]), "stato": r["s"],
                                "da_min": r["min"]} for r in righe]
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    for t in tasti:
        if "azione" in t:
            print(f"[{t['tasto']}] {t['azione']}")
        elif t["stato"] == "-":
            print(f"[{t['tasto']}] (vuoto)")
        else:
            print(f"[{t['tasto']}] {t['progetto'][:20]:20} {t['colore']:20} da {t['da_min']} min")
    if extra:
        print(f"+{extra} sessioni non mostrate")


if __name__ == "__main__":
    main()
