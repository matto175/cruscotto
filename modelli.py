#!/usr/bin/env python3
"""Cruscotto Daily | Modelli: scelta di modello e impegno degli agenti, e avviso dei modelli nuovi (15/12/2026).

Uso da script:  modelli.py leggi <ruolo> [impegno]   stampa "<modello> <impegno>"; rc 0 ok, 3 ruolo ignoto, 4 file o valori non validi
                modelli.py lancio <ruolo> <pid> <modello> <impegno>   annota un lancio in modelli_lanci.jsonl
                modelli.py controlla                 cerca modelli nuovi (cache di Codex, `agy models`)
Le scelte stanno in modelli.json (solo dati). Un modello si può scegliere solo se è in COLLAUDATI.
File assente: valgono i predefiniti. File guasto: errore, mai un ripiego silenzioso.
Nessuna chiave letta o copiata; subagenti, Kimi, Codex interattivo e sessioni Claude sono in sola lettura."""
import contextlib, datetime as dt, fcntl, glob, json, os, re, subprocess, sys, tempfile, tomllib

QUI = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(QUI, "modelli.json")
VISTI = os.path.join(QUI, "modelli_visti.json")
LANCI = os.path.join(QUI, "modelli_lanci.jsonl")
CASA = os.path.expanduser("~")
CACHE_CODEX = os.path.join(CASA, ".codex/models_cache.json")
AGY = os.path.join(CASA, ".local/bin/agy")
SAGGIO = os.path.join(CASA, ".claude/skills/saggi/bin/saggio.sh")
REVISIONE = os.path.join(CASA, ".claude/skills/revisione-incrociata/SKILL.md")
BASSI = ["low", "medium", "high"]
CODEX = BASSI + ["xhigh", "max"]  # ultra e persistent esclusi: delega automatica, non collaudata in profilo isolato
COLLAUDATI = {  # modello: esito del collaudo; aggiungere una riga solo dopo una prova riuscita
    "codex": {"gpt-6.2-astra": "22/11/2026: intestazione e difetto piantato",
              "gpt-6.3-astra": "15/12/2026: xhigh con file e web, 3 difetti piantati su 3"},
    "agy": {"gemini-4-carbon": "27/11/2026: cicli dei saggi"},
}
RUOLI = {
    "codex_revisore": {"nome": "Codex revisore", "fornitore": "codex", "modello": "gpt-6.3-astra", "impegno": "xhigh", "impegni": CODEX, "lettore": REVISIONE},
    "codex_saggi": {"nome": "Codex saggi", "fornitore": "codex", "modello": "gpt-6.3-astra", "impegno": "xhigh", "impegni": BASSI + ["xhigh"], "lettore": SAGGIO},
    "agy_revisore": {"nome": "Antigravity revisore", "fornitore": "agy", "modello": "gemini-4-carbon", "impegno": "medium", "impegni": BASSI, "lettore": REVISIONE},
    "agy_saggi": {"nome": "Antigravity saggi", "fornitore": "agy", "modello": "gemini-4-carbon", "impegno": "medium", "impegni": BASSI, "lettore": SAGGIO},
}


class Superata(Exception):
    """la scelta parte da una revisione vecchia del file"""


@contextlib.contextmanager
def _blocco():
    with open(FILE + ".lock", "w") as f:  # vale anche fra processi diversi
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _scrivi(p, dati):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix="." + os.path.basename(p))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(dati, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _valida(ruolo, modello, impegno):
    r = RUOLI.get(ruolo)
    if not r:
        raise ValueError("ruolo ignoto")
    if modello not in COLLAUDATI[r["fornitore"]]:
        raise ValueError("modello non collaudato")
    if impegno not in r["impegni"]:
        raise ValueError("impegno non ammesso per questo ruolo")


def _scelte():
    """{"rev": n, "ruoli": {...}}; file assente = predefiniti; file guasto = ValueError"""
    try:
        with open(FILE) as f:
            d = json.load(f)
    except FileNotFoundError:
        return {"rev": 0, "ruoli": {}}
    if not isinstance(d, dict) or not isinstance(d.get("rev"), int) or not isinstance(d.get("ruoli"), dict):
        raise ValueError("modelli.json: struttura non valida")
    for k, v in d["ruoli"].items():
        if not isinstance(v, dict):
            raise ValueError("modelli.json: ruolo non valido")
        _valida(k, v.get("modello"), v.get("impegno"))
    return d


def leggi(ruolo):
    if ruolo not in RUOLI:
        raise KeyError(ruolo)
    v = _scelte()["ruoli"].get(ruolo) or RUOLI[ruolo]
    return v["modello"], v["impegno"]


def imposta(ruolo, modello, impegno, rev, origine="pagina Saggi"):
    _valida(ruolo, modello, impegno)
    with _blocco():
        d = _scelte()
        if type(rev) is not int or rev != d["rev"]:
            raise Superata()
        prima = d["ruoli"].get(ruolo) or RUOLI[ruolo]
        d["ruoli"][ruolo] = {"modello": modello, "impegno": impegno, "il": dt.datetime.now().isoformat(timespec="seconds"),
                             "origine": origine, "prima": [prima["modello"], prima["impegno"]]}
        d["rev"] += 1
        if os.path.exists(FILE):
            with open(FILE) as f:
                _scrivi(FILE + ".prec", json.load(f))
        _scrivi(FILE, d)
    return d["rev"]


def lancio(ruolo, pid, modello, impegno):
    _valida(ruolo, modello, impegno)
    riga = {"ruolo": ruolo, "pid": int(pid), "ora": dt.datetime.now().isoformat(timespec="seconds"), "modello": modello, "impegno": impegno}
    with _blocco(), open(LANCI, "a") as f:
        f.write(json.dumps(riga) + "\n")


def _ultimo_lancio():
    ult = {}
    try:
        with open(LANCI, errors="replace") as f:
            for r in f.readlines()[-500:]:
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    x = json.loads(r)
                    ult[x["ruolo"]] = x
    except OSError:
        pass
    return ult


# --- modelli nuovi ---
def _visti():
    try:
        with open(VISTI) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _elenco_codex():
    with open(CACHE_CODEX) as f:
        d = json.load(f)
    return [m["slug"] for m in d["models"] if isinstance(m.get("slug"), str)], str(d.get("fetched_at", ""))[:19]


def _elenco_agy():
    r = subprocess.run([AGY, "models"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    nomi = [x.split()[0] for x in r.stdout.splitlines() if re.match(r"gemini-\S+\s", x)]
    return list(dict.fromkeys(re.sub(r"-(low|medium|high|xhigh)$", "", n) for n in nomi)), dt.datetime.now().isoformat(timespec="seconds")


def controlla():
    """primo giro: tutto ciò che c'è è già visto, tranne i modelli Codex più nuovi di quello in uso"""
    trovati = {}
    for forn, fn in (("codex", _elenco_codex), ("agy", _elenco_agy)):
        try:
            nomi, quando = fn()
            if not nomi:
                raise ValueError("elenco vuoto")
            trovati[forn] = (nomi, quando)
        except Exception as e:
            trovati[forn] = (None, f"{type(e).__name__}: {e}"[:160])
    with _blocco():
        d = _visti()
        for forn, (nomi, info) in trovati.items():
            v = d.setdefault(forn, {"visti": None, "nuovi": [], "elenco": []})
            if nomi is None:  # fonte non letta: si conserva l'ultimo elenco buono e lo si dice
                v["errore"] = info
                continue
            v.pop("errore", None)
            if v["visti"] is None:
                uso = RUOLI[forn + "_revisore"]["modello"]
                v["nuovi"] = nomi[:nomi.index(uso)] if forn == "codex" and uso in nomi else []
            else:
                v["nuovi"] = [n for n in v["nuovi"] if n in nomi] + [n for n in nomi if n not in v["visti"]]
            v["visti"] = sorted(set(v["visti"] or []) | set(nomi))
            v["elenco"], v["letto"] = nomi, info
        d["controllo"] = dt.datetime.now().isoformat(timespec="seconds")
        _scrivi(VISTI, d)
    return d


def ignora(fornitore, modello):
    with _blocco():
        d = _visti()
        if modello not in d.get(fornitore, {}).get("nuovi", []):
            raise ValueError("avviso non trovato")
        d[fornitore]["nuovi"].remove(modello)
        _scrivi(VISTI, d)


def ciclo(log=print):
    """nel server: un controllo al giorno, il primo un minuto dopo l'avvio"""
    import time
    time.sleep(60)
    while True:
        try:
            ult = _visti().get("controllo")
            if not ult or dt.datetime.now() - dt.datetime.fromisoformat(ult) > dt.timedelta(hours=24):
                controlla()
        except Exception as e:
            log(f"controllo modelli: {e}")
        time.sleep(3600)


# --- righe in sola lettura ---
def _toml(p):
    with open(p, "rb") as f:
        return tomllib.load(f)


def _sola_lettura():
    out = []

    def agg(nome, dove, fn):
        try:
            m, i = fn()
        except (OSError, ValueError, KeyError):
            m, i = "non letto", ""
        out.append({"nome": nome, "modello": m, "impegno": i, "dove": dove})

    def codex():
        d = _toml(os.path.join(CASA, ".codex/config.toml"))
        return d.get("model", "predefinito"), d.get("model_reasoning_effort", "predefinito")

    def kimi(v):
        d = _toml(os.path.join(CASA, f"kimi-review/isolato-{v}.toml"))
        return d["models"][d["default_model"]]["model"], "ragionamento " + ("attivo" if d.get("default_thinking") else "spento")

    def claude():
        with open(os.path.join(CASA, ".claude/settings.json")) as f:
            d = json.load(f)
        return d.get("model", "scelto nell'app"), d.get("effortLevel", "scelto nell'app")
    agg("Codex interattivo", "~/.codex/config.toml", codex)
    agg("Kimi base", "~/kimi-review/isolato-base.toml", lambda: kimi("base"))
    agg("Kimi web", "~/kimi-review/isolato-web.toml", lambda: kimi("web"))
    agg("Sessioni Claude nuove", "~/.claude/settings.json", claude)
    for p in sorted(glob.glob(os.path.join(CASA, ".claude/agents/*.md"))):
        def agente(p=p):
            with open(p) as f:
                t = f.read().split("---", 2)
            c = dict(re.findall(r"(?m)^(model|effort):[ \t]*(\S+)", t[1])) if len(t) > 2 else {}
            return c.get("model", "ereditato"), c.get("effort", "ereditato")
        agg("Subagente " + os.path.basename(p)[:-3], "centro di governance", agente)
    return out


def _collegato(p):
    """la skill legge già modelli.json?"""
    try:
        with open(p) as f:
            return "cruscotto/modelli.py" in f.read()
    except OSError:
        return False


def stato():
    d, errore = {"rev": -1, "ruoli": {}}, None
    try:
        d = _scelte()
    except ValueError as e:
        errore = str(e)
    ult, v = _ultimo_lancio(), _visti()
    ruoli = []
    for k, r in RUOLI.items():
        s = d["ruoli"].get(k) or {}
        ruoli.append({"id": k, "nome": r["nome"], "modello": s.get("modello", r["modello"]), "impegno": s.get("impegno", r["impegno"]),
                      "modelli": list(COLLAUDATI[r["fornitore"]]), "impegni": r["impegni"], "il": s.get("il"),
                      "collegato": _collegato(r["lettore"]), "in_uso": [r["modello"], r["impegno"]], "ultimo": ult.get(k)})
    nuovi = [{"fornitore": f, "modello": m, "collaudo": COLLAUDATI[f].get(m)} for f in COLLAUDATI for m in v.get(f, {}).get("nuovi", [])]
    fonti = {f: {k: v.get(f, {}).get(k) for k in ("letto", "errore")} for f in COLLAUDATI}
    return {"rev": d["rev"], "errore": errore, "ruoli": ruoli, "lettura": _sola_lettura(), "nuovi": nuovi, "controllo": v.get("controllo"), "fonti": fonti}


def _main(a):
    try:
        if a[:1] == ["leggi"] and len(a) in (2, 3):
            m, i = leggi(a[1])
            if len(a) == 3:
                i = a[2]
                _valida(a[1], m, i)
            print(m, i)
        elif a[:1] == ["lancio"] and len(a) == 5:
            lancio(*a[1:])
        elif a == ["controlla"]:
            d = controlla()
            print(json.dumps({f: {k: d[f].get(k) for k in ("nuovi", "letto", "errore")} for f in COLLAUDATI}, ensure_ascii=False))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except KeyError as e:
        print(f"BLOCCO: ruolo ignoto {e}", file=sys.stderr)
        return 3
    except (ValueError, OSError) as e:
        print(f"BLOCCO: {e}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
