#!/usr/bin/env python3
"""Pannello audio del Cruscotto Daily: elenca e cambia ingresso/uscita di macOS con SwitchAudioSource.

Preset in audio_preset.json (modificabile a mano): [{"nome": ..., "ingresso": nome o null, "uscita": nome o null}].
Uso da riga di comando (anche per lo Stream Deck):  audio.py ingresso "Nome"  |  audio.py uscita "Nome"  |  audio.py preset "Nome"
"""
import json, os, subprocess, sys, html

QUI = os.path.dirname(os.path.abspath(__file__))
SAS = "/opt/homebrew/bin/SwitchAudioSource"
PRESET = os.path.join(QUI, "audio_preset.json")
PRESET_BASE = [
    {"nome": "Scrivania: C200 + Jabra", "ingresso": "Anker PowerConf C200", "uscita": "Jabra Link 380"},
    {"nome": "Solo Jabra (micro e cuffia)", "ingresso": "Jabra Link 380", "uscita": "Jabra Link 380"},
    {"nome": "C200 + altoparlanti Mac", "ingresso": "Anker PowerConf C200", "uscita": "Altoparlanti Mac Studio"},
    {"nome": "Remoto: Jump Desktop", "ingresso": "Jump Desktop Microphone", "uscita": "Jump Desktop Audio"},
]
TIPI = {"ingresso": "input", "uscita": "output"}


def _sas(*a):
    return subprocess.run([SAS, *a], capture_output=True, text=True, timeout=10)


def dispositivi():
    out = {"ingresso": [], "uscita": []}
    for riga in _sas("-a", "-f", "json").stdout.splitlines():
        try:
            d = json.loads(riga)
        except ValueError:
            continue
        for k, t in TIPI.items():
            if d.get("type") == t:
                out[k].append(d["name"])
    attuali = {k: _sas("-c", "-t", t).stdout.strip() for k, t in TIPI.items()}
    return out, attuali


def preset():
    try:
        with open(PRESET) as f:
            p = json.load(f)
        if isinstance(p, list):
            return p
    except (OSError, ValueError):
        pass
    with open(PRESET, "w") as f:
        json.dump(PRESET_BASE, f, ensure_ascii=False, indent=2)
    return PRESET_BASE


def imposta(tipo, nome):
    """Restituisce (ok, messaggio). Rifiuta nomi non presenti tra i dispositivi."""
    if tipo not in TIPI:
        return False, "tipo non valido"
    disp, _ = dispositivi()
    if nome not in disp[tipo]:
        return False, f"{tipo} non collegato: {nome}"
    r = _sas("-t", TIPI[tipo], "-s", nome)
    if TIPI[tipo] == "output":  # anche i suoni di sistema seguono l'uscita scelta
        _sas("-t", "system", "-s", nome)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def applica_preset(nome):
    for p in preset():
        if p.get("nome") == nome:
            msg = []
            for k in TIPI:
                if p.get(k):
                    ok, m = imposta(k, p[k])
                    msg.append(m)
            return True, " | ".join(msg)
    return False, "preset non trovato"


def stato_json():
    disp, att = dispositivi()
    return json.dumps({"dispositivi": disp, "attuali": att, "preset": preset()}, ensure_ascii=False)


def pagina():
    return """<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Audio | cruscotto</title><style>
:root{--bg:#1c1b19;--pan:#262522;--bd:#3a3834;--tx:#ece8e1;--tx2:#9a948a;--acc:#d06a42}
@media (prefers-color-scheme:light){:root{--bg:#f6f4f0;--pan:#fff;--bd:#d9d5ce;--tx:#1f1d1a;--tx2:#6b665e;--acc:#b8532f}}
body{background:var(--bg);color:var(--tx);font:15px -apple-system,system-ui,sans-serif;margin:0;padding:0 20px 40px}
header{display:flex;gap:16px;align-items:baseline;padding:16px 0;border-bottom:1px solid var(--bd)}h1{font-size:18px;margin:0}
a{color:var(--tx2)}h2{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--tx2);margin:22px 0 8px}
.col{display:grid;grid-template-columns:1fr 1fr;gap:20px}@media(max-width:600px){.col{grid-template-columns:1fr}}
button{display:block;width:100%;text-align:left;background:var(--pan);color:var(--tx);border:1px solid var(--bd);border-radius:6px;padding:10px 12px;margin:0 0 6px;font:inherit;cursor:pointer}
button.on{border-color:var(--acc);font-weight:600}button.on::before{content:"\\25CF  ";color:var(--acc)}
#msg{color:var(--tx2);min-height:1.4em;margin-top:14px}
</style></head><body><header><h1>&#10095; audio</h1><a href="/">&larr; cruscotto</a></header>
<h2>Preset</h2><div id="pre"></div>
<div class="col"><div><h2>Ingresso (microfono)</h2><div id="ing"></div></div><div><h2>Uscita (ascolto)</h2><div id="usc"></div></div></div>
<div id="msg"></div>
<script>
const H={"X-Cruscotto":"1"};const m=document.getElementById("msg");
function b(t,on,f){const x=document.createElement("button");x.textContent=t;if(on)x.className="on";x.onclick=f;return x;}
function vai(u){fetch(u,{headers:H}).then(r=>r.text().then(t=>{m.textContent=(r.ok?"":"errore: ")+t;carica();}));}
function carica(){fetch("/audio.json").then(r=>r.json()).then(s=>{
 const pre=document.getElementById("pre");pre.textContent="";
 s.preset.forEach(p=>pre.append(b(p.nome+"  \\u2192  "+(p.ingresso||"=")+" / "+(p.uscita||"="),p.ingresso==s.attuali.ingresso&&p.uscita==s.attuali.uscita,()=>vai("/audio/preset?n="+encodeURIComponent(p.nome)))));
 for(const [k,id] of [["ingresso","ing"],["uscita","usc"]]){const el=document.getElementById(id);el.textContent="";
  s.dispositivi[k].forEach(n=>el.append(b(n,n==s.attuali[k],()=>vai("/audio/imposta?t="+k+"&n="+encodeURIComponent(n)))));}
});}
carica();setInterval(carica,5000);
</script></body></html>"""


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in TIPI:
        ok, msg = imposta(sys.argv[1], sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "preset":
        ok, msg = applica_preset(sys.argv[2])
    else:
        ok, msg = True, stato_json()
    print(msg)
    sys.exit(0 if ok else 1)
