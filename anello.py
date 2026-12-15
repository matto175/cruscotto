#!/usr/bin/env python3
"""Pannello "Anello" del Cruscotto Daily (F3, 0.1.0 bozza, 09/12/2026).

Macchine dello studio (accese/spente, collegati), permessi di consultazione delle sessioni Claude Code
(lettore -> sorgente -> progetto, con scadenza e revoca) e registro delle consultazioni.
Dati e regole: ~/dai-tools/consulta-sessioni/vigile.py (decisione D1=B di Matteo, 09/12/2026). 0 token.
Le azioni (autorizza, revoca) passano da server.py solo da questo Mac e con intestazione X-Cruscotto.
"""
import json, os, re, socket, subprocess, sys, time, threading
from concurrent.futures import ThreadPoolExecutor

CS = os.path.expanduser("~/dai-tools/consulta-sessioni")
sys.path.insert(0, CS)
import vigile  # noqa: E402

V = vigile.Vigile()
_STATO = {"t": 0, "dati": {}}
_LOCK = threading.Lock()
PROGETTI_LOCALI = os.path.expanduser("~/.claude/projects")


def _acceso(ip):
    """ping e nc di sistema: il processo del cruscotto (launchd) non ha il permesso Rete locale per i socket diretti."""
    if ip == "127.0.0.1":
        return True
    for cmd in (["/sbin/ping", "-c", "1", "-t", "1", ip], ["/usr/bin/nc", "-z", "-G", "1", ip, "22"]):
        try:
            if subprocess.run(cmd, capture_output=True, timeout=3).returncode == 0:
                return True
        except Exception:
            pass
    return False


def _host_anello():
    """Sorgenti con collegamento installato: Host anello-<nome> in ~/.ssh/anello_config."""
    try:
        return set(re.findall(r"(?m)^Host\s+(anello-[a-z0-9-]+)\s*$", open(os.path.expanduser("~/.ssh/anello_config")).read()))
    except OSError:
        return set()


def macchine():
    with _LOCK:
        if time.time() - _STATO["t"] > 60:
            with ThreadPoolExecutor(9) as ex:
                st = dict(zip([m["nome"] for m in vigile.MACCHINE], ex.map(lambda m: _acceso(m["ip"]), vigile.MACCHINE)))
            _STATO.update(t=time.time(), dati=st)
        st = _STATO["dati"]
    d = V.leggi()
    out = []
    for m in vigile.MACCHINE:
        win = m["nome"] == "workstation"
        out.append({**m, "acceso": st.get(m["nome"]), "consenso": V.consenso(m["nome"], d),
                    "collegata": m["nome"] == "mac-studio" or f"anello-{m['nome']}" in _host_anello(),
                    "collegati": [] if m["nome"] == "mac-studio" else
                    ([["RDP", f"rdp://full%20address=s:{m['ip']}"]] if win else [["Schermo", f"vnc://{m['ip']}"]])
                    + [["SSH", f"ssh://{m['nome']}"]]})
    return out


_PL = {"t": 0, "dati": []}


def _cwd(path):
    """Prima cartella di lavoro registrata nella sessione (prime 50 righe)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for i, l in enumerate(f):
                if i > 50:
                    break
                try:
                    r = json.loads(l)
                except ValueError:
                    continue
                if isinstance(r, dict) and isinstance(r.get("cwd"), str):
                    return r["cwd"]
    except OSError:
        pass
    return None


_TIT = {}


def _titolo(path):
    """(titolo, data) di una sessione: ultimo custom-title/ai-title in coda al file, altrimenti la prima domanda."""
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    e = _TIT.get(path)
    if e and e[0] == st.st_mtime:
        return e[1], e[2]
    tit = prima = None
    try:
        with open(path, "rb") as f:
            f.seek(max(0, st.st_size - 262144))
            for l in f.read().decode("utf-8", "replace").splitlines():
                if '"custom-title"' in l or '"ai-title"' in l or '"summary"' in l:
                    try:
                        r = json.loads(l)
                    except ValueError:
                        continue
                    t = r.get("customTitle") or r.get("aiTitle") or r.get("title") or r.get("summary")
                    if isinstance(t, str) and t.strip():
                        tit = t.strip()
            if not tit:
                f.seek(0)
                for i, l in enumerate(f):
                    if i > 80:
                        break
                    try:
                        r = json.loads(l)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and r.get("type") == "user" and not r.get("isMeta"):
                        c = (r.get("message") or {}).get("content")
                        c = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict) and isinstance(b.get("text"), str))
                        if c.strip() and not c.lstrip().startswith("<"):
                            prima = " ".join(c.split())[:90]
                            break
    except OSError:
        pass
    from lettore import oscura
    t = oscura(tit or (prima and '"' + prima + '"') or "senza titolo")[:120]
    data = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
    _TIT[path] = (st.st_mtime, t, data)
    return t, data


def progetti_locali():
    """Anteprima per la sorgente mac-studio: cartelle di progetto, sessioni e cartelle di lavoro.
    'estranee' = cartelle di lavoro che non corrispondono al nome della cartella di progetto
    (sessioni nate altrove o omonimie della codifica di Claude Code). Cache 120 s."""
    if time.time() - _PL["t"] < 120:
        return _PL["dati"]
    out = []
    try:
        for d in sorted(os.listdir(PROGETTI_LOCALI)):
            p = os.path.join(PROGETTI_LOCALI, d)
            if os.path.islink(p) or not os.path.isdir(p):
                continue
            ff = [f for f in os.listdir(p) if f.endswith(".jsonl")]
            if not ff:
                continue
            cw, sess = {}, []
            for f in ff:
                c = _cwd(os.path.join(p, f)) or "n.d."
                cw[c] = cw.get(c, 0) + 1
                t, dt = _titolo(os.path.join(p, f))
                sess.append({"id": f[:-6], "titolo": t, "data": dt, "cartella": c,
                             "estranea": c == "n.d." or re.sub(r"[^A-Za-z0-9]", "-", c) != d})
            sess.sort(key=lambda x: x["data"] or "", reverse=True)
            lav = [{"cartella": c, "sessioni": n, "estranea": c == "n.d." or re.sub(r"[^A-Za-z0-9]", "-", c) != d}
                   for c, n in sorted(cw.items(), key=lambda x: -x[1])]
            nome = max(cw.items(), key=lambda x: x[1])[0] if cw else d
            out.append({"progetto": d, "nome": nome, "ultima": sess[0]["data"] if sess else "", "elenco": sess,
                        "sessioni": len(ff), "lavoro": lav,
                        "estranee": sum(x["sessioni"] for x in lav if x["estranea"])})
    except OSError:
        pass
    out.sort(key=lambda x: x["ultima"] or "", reverse=True)
    _PL.update(t=time.time(), dati=out)
    return out


_REM = {}


def progetti_remoti(nome):
    """Albero (progetti, titoli) di una sorgente remota collegata, letto in sola lettura con l'accesso
    di amministrazione già esistente (ssh BatchMode): stesse funzioni del Mac Studio, eseguite là. Cache 120 s."""
    import inspect
    m = next((x for x in vigile.MACCHINE if x["nome"] == nome), None)
    if not m or nome == "mac-studio" or f"anello-{nome}" not in _host_anello():
        raise ValueError("sorgente non collegata")
    e = _REM.get(nome)
    if e and time.time() - e[0] < 120:
        return e[1]
    src = ("import json, os, re, sys, time\nCS = os.path.expanduser('~/dai-tools/consulta-sessioni')\nsys.path.insert(0, CS)\n"
           "PROGETTI_LOCALI = os.path.expanduser('~/.claude/projects')\n_PL = {'t': 0, 'dati': []}\n_TIT = {}\n"
           + inspect.getsource(_cwd) + inspect.getsource(_titolo) + inspect.getsource(progetti_locali)
           + "print(json.dumps(progetti_locali(), ensure_ascii=False))\n")
    r = subprocess.run(["/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", nome, "/usr/bin/python3", "-"],
                       input=src, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise ValueError(f"lettura dell'elenco non riuscita (rc {r.returncode}): {r.stderr.strip()[-200:]}")
    dati = json.loads(r.stdout)
    _REM[nome] = (time.time(), dati)
    return dati


def progetti_json(nome):
    try:
        return True, json.dumps(progetti_locali() if nome == "mac-studio" else progetti_remoti(nome), ensure_ascii=False)
    except Exception as e:
        return False, str(e)


def stato_json():
    d = V.leggi()
    oggi = time.strftime("%Y-%m-%d")
    perm = []
    for p in reversed(d.get("permessi", [])):
        stato = "revocato" if p.get("revocato") else ("scaduto" if p["scade"] < oggi else "attivo")
        perm.append({**p, "stato": stato})
    return json.dumps({"macchine": macchine(), "permessi": perm, "registro": V.registro(50),
                       "progetti_mac_studio": progetti_locali()}, ensure_ascii=False)


def autorizza(lettore, sorgente, progetto, giorni, sessioni=""):
    try:
        if not str(giorni).isdigit():
            raise ValueError("durata obbligatoria: da 1 a 365 giorni")
        ss = [x for x in str(sessioni or "").split(",") if x]
        p = V.autorizza(lettore, sorgente, progetto, int(giorni), ss or None)
        cosa = f"{len(ss)} sessioni di {progetto}" if ss else f"tutto {progetto}"
        return True, f"autorizzato {p['id']}: {lettore} legge {sorgente} / {cosa} fino al {p['scade']}"
    except Exception as e:
        return False, str(e)


def revoca(pid):
    try:
        V.revoca(pid)
        return True, f"revocato {pid}"
    except Exception as e:
        return False, str(e)


def pagina():
    return """<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Anello | cruscotto</title><style>
:root{--bg:#1c1b19;--pan:#262522;--bd:#3a3834;--tx:#ece8e1;--tx2:#9a948a;--acc:#d06a42;--ok:#6f9a5a}
@media (prefers-color-scheme:light){:root{--bg:#f6f4f0;--pan:#fff;--bd:#d9d5ce;--tx:#1f1d1a;--tx2:#6b665e;--acc:#b8532f;--ok:#4f7a3a}}
body{background:var(--bg);color:var(--tx);font:14px -apple-system,system-ui,sans-serif;margin:0;padding:0 16px 40px}
header{display:flex;gap:16px;align-items:baseline;padding:16px 0;border-bottom:1px solid var(--bd)}h1{font-size:18px;margin:0}
a{color:var(--tx2)}h2{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--tx2);margin:24px 0 8px}
.tab{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:560px}
th,td{border-bottom:1px solid var(--bd);padding:6px 8px;text-align:left;vertical-align:top}th{font-weight:600;color:var(--tx2)}
.on{color:var(--ok)}tr.nc td{color:var(--tx2);opacity:.6}option.nc{color:#888}.off{color:var(--tx2)}td.n{color:var(--tx2);white-space:nowrap}
button,select,input{background:var(--pan);color:var(--tx);border:1px solid var(--bd);border-radius:5px;padding:5px 8px;font:inherit}
button{cursor:pointer}form{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
#ant{color:var(--tx2);margin:8px 0}#ant ul{margin:6px 0 0;padding-left:20px}#ant li.est{color:var(--acc)}#albero{max-height:420px;overflow:auto;border:1px solid var(--bd);border-radius:6px;padding:6px 10px;margin-top:8px}
#albero details{border-bottom:1px solid var(--bd);padding:4px 0}#albero summary{cursor:pointer}#albero .c{color:var(--tx2);font-size:12px}
#albero label{display:block;padding:2px 0 2px 18px}#albero label.est{color:var(--acc)}#albero label.tutto{font-weight:600}
#msg{min-height:1.4em;margin-top:10px;color:var(--tx2)}
</style></head><body><header><h1>Anello</h1><a href="/">&larr; cruscotto</a><span id="agg" class="off"></span></header>
<h2>Macchine</h2><div class="tab"><table><thead><tr><th>Macchina</th><th>Stato</th><th>Titolare</th><th>Consultabile</th><th>Collegamento</th><th>Collegati</th></tr></thead><tbody id="mac"></tbody></table></div>
<h2>Nuovo permesso</h2>
<form onsubmit="return false"><select id="let"></select> pu&ograve; consultare <select id="sor"></select>
<input id="pron" placeholder="nome cartella del progetto remoto" style="display:none"><input id="cer" placeholder="cerca progetto o sessione"> per <input id="gg" type="number" value="90" min="1" max="365" style="width:5em"> giorni
<button id="ant_b">Anteprima</button><button id="aut_b" disabled>Autorizza</button></form><div id="albero"></div><div id="ant"></div>
<h2>Permessi</h2><div class="tab"><table><thead><tr><th>Id</th><th>Lettore</th><th>Sorgente</th><th>Progetto</th><th>Sessioni</th><th>Scade</th><th>Stato</th><th></th></tr></thead><tbody id="per"></tbody></table></div>
<h2>Registro delle consultazioni (ultime 50)</h2><div class="tab"><table><thead><tr><th>Ora</th><th>Chi</th><th>Sorgente</th><th>Strumento</th><th>Argomenti</th><th>Esito</th><th>Passi</th><th>Fonte</th></tr></thead><tbody id="reg"></tbody></table></div>
<div id="msg"></div>
<script>
const H={"X-Cruscotto":"1"},$=i=>document.getElementById(i),m=$("msg");let S=null;
function td(t,c){const x=document.createElement("td");x.textContent=t==null?"n.d.":t;if(c)x.className=c;return x}
function tr(cells){const r=document.createElement("tr");cells.forEach(c=>r.append(c));return r}
function vai(u,dopo){fetch(u,{headers:H}).then(r=>r.text().then(t=>{m.textContent=(r.ok?"":"errore: ")+t;if(r.ok&&dopo)dopo();if(!r.ok&&dopo&&$("aut_b"))$("aut_b").disabled=false;if(r.ok||!dopo)carica()})).catch(()=>{m.textContent="errore: il cruscotto non risponde, nulla è stato cambiato"})}
function opz(sel,vals){const v=sel.value;sel.textContent="";vals.forEach(([k,t])=>{const o=document.createElement("option");o.value=k;o.textContent=t;sel.append(o)});if(vals.some(x=>x[0]==v))sel.value=v}
let SEL={p:null,tutto:false,s:new Set()};
function reset(){$("aut_b").disabled=true;$("ant").textContent="";A=null}
function scegli(pr,tutto,id,on){if(SEL.p!=pr)SEL={p:pr,tutto:false,s:new Set()};if(tutto!=null)SEL.tutto=tutto;
 if(id){on?SEL.s.add(id):SEL.s.delete(id)}if(SEL.tutto)SEL.s.clear();if(!SEL.tutto&&!SEL.s.size)SEL.p=null;albero();reset()}
let PR={};
function lista(){return PR[$("sor").value]||null}
function albero(){const so=$("sor").value,L=lista();$("pron").style.display="none";
 if(!L){$("albero").textContent="caricamento elenco di "+so+"...";if(!PR["_"+so]){PR["_"+so]=1;fetch("/anello/progetti?s="+encodeURIComponent(so)).then(r=>r.text().then(t=>{
   if(r.ok){PR[so]=JSON.parse(t)}else{delete PR["_"+so];if($("sor").value==so)$("albero").textContent="errore: "+t;return}if($("sor").value==so)albero()})).catch(()=>{delete PR["_"+so];if($("sor").value==so)$("albero").textContent="elenco non caricato (connessione): cambia sorgente e torna qui per riprovare"})}return}const q=$("cer").value.trim().toLowerCase(),box=$("albero"),aperti=new Set([...box.querySelectorAll("details[open]")].map(d=>d.dataset.p));box.textContent="";
 L.forEach(P=>{const ok=!q||P.nome.toLowerCase().includes(q)||P.elenco.some(x=>x.titolo.toLowerCase().includes(q));if(!ok)return;
  const d=document.createElement("details");d.dataset.p=P.progetto;if(aperti.has(P.progetto)||SEL.p==P.progetto||(q&&P.elenco.some(x=>x.titolo.toLowerCase().includes(q))))d.open=true;
  const su=document.createElement("summary");su.textContent=P.nome+"  ";const c=document.createElement("span");c.className="c";
  c.textContent=P.sessioni+" sessioni, ultima "+(P.ultima||"n.d.")+(P.estranee?", "+P.estranee+" da altre cartelle":"")+(SEL.p==P.progetto?(SEL.tutto?"  | SCELTO: tutto":"  | SCELTE: "+SEL.s.size):"");su.append(c);su.title="clic: seleziona o deseleziona tutto il progetto";su.style.cursor="pointer";
  su.onclick=e=>{e.preventDefault();d.open=true;scegli(P.progetto,!(SEL.p==P.progetto&&SEL.tutto),null)};d.append(su);
  const lt=document.createElement("label");lt.className="tutto";const ct=document.createElement("input");ct.type="checkbox";ct.checked=SEL.p==P.progetto&&SEL.tutto;
  ct.onchange=()=>scegli(P.progetto,ct.checked,null);lt.append(ct," tutto il progetto (anche le sessioni future)");d.append(lt);
  P.elenco.forEach(x=>{if(q&&!P.nome.toLowerCase().includes(q)&&!x.titolo.toLowerCase().includes(q))return;const l=document.createElement("label");if(x.estranea)l.className="est";
   const cb=document.createElement("input");cb.type="checkbox";cb.checked=SEL.p==P.progetto&&(SEL.tutto||SEL.s.has(x.id));cb.disabled=SEL.p==P.progetto&&SEL.tutto;
   cb.onchange=()=>scegli(P.progetto,null,x.id,cb.checked);l.append(cb," "+(x.data||"").slice(0,10)+"  "+x.titolo+(x.estranea?"  | lavorava in "+x.cartella:""));l.title=x.id;d.append(l)});
  box.append(d)})}
function progetti(){SEL={p:null,tutto:false,s:new Set()};albero();reset()}
function carica(){fetch("/anello.json").then(r=>r.json()).then(s=>{S=s;$("agg").textContent="aggiornato "+new Date().toLocaleTimeString("it-IT");
 const b=$("mac");b.textContent="";s.macchine.forEach(x=>{const c=document.createElement("td");
  x.collegati.forEach(([t,u])=>{const a=document.createElement("a");a.href=u;a.textContent=t;c.append(a," ")});
  const r=tr([td(x.nome),td(x.acceso?"\\u25CF acceso":"\\u25CB spento",x.acceso?"on":"off"),td(x.titolare),td(x.consenso?"s\\u00EC":"no (D2)"),td(x.collegata?"installato":"da installare"),c]);if(!x.collegata)r.className="nc";b.append(r)});
 opz($("let"),s.macchine.map(x=>[x.nome,x.nome]));opz($("sor"),s.macchine.filter(x=>x.consenso).map(x=>[x.nome,x.nome+(x.collegata?"":" (da installare)")]));
 [...$("sor").options].forEach(o=>{const x=s.macchine.find(y=>y.nome==o.value);if(x&&!x.collegata){o.disabled=true;o.className="nc"}});
 if(!window.AVVIATO){window.AVVIATO=true;progetti()}  // solo la prima volta: un filtro senza risultati non azzera le spunte
 const p=$("per");p.textContent="";s.permessi.forEach(x=>{const c=document.createElement("td");
  if(x.stato=="attivo"){const k=document.createElement("button");k.textContent="revoca";k.onclick=()=>{if(confirm("Revocare "+x.id+"?"))vai("/anello/revoca?id="+encodeURIComponent(x.id))};c.append(k)}
  p.append(tr([td(x.id,"n"),td(x.lettore),td(x.sorgente),td(x.progetto),td(x.sessioni?x.sessioni.length+" scelte":"tutte"),td(x.scade,"n"),td(x.stato),c]))});
 const g=$("reg");g.textContent="";s.registro.forEach(x=>g.append(tr([td((x.ora||"").replace("T"," ").slice(0,16),"n"),td(x.chiamante),td(x.sorgente),td(x.strumento),td(JSON.stringify(x.argomenti||{})),td(x.esito),td(x.passi),td(x.fonte||(x.sorgente=="mac-studio"?"vigile locale":"n.d."))])));
})}
$("sor").onchange=progetti;$("cer").oninput=albero;$("let").onchange=$("pron").oninput=$("gg").oninput=reset;let A=null;
$("ant_b").onclick=()=>{const so=$("sor").value,pr=SEL.p,le=$("let").value,gg=$("gg").value,LL=lista()||[];
 if(!pr){m.textContent="spunta il progetto intero o almeno una sessione";return}
 const ss=!SEL.tutto?[...SEL.s]:[];if(!/^[0-9]+$/.test(gg)||+gg<1||+gg>365){m.textContent="durata: da 1 a 365 giorni";return}if(le==so){m.textContent="lettore e sorgente coincidono";return}
 const info=(LL.find(p=>p.progetto==pr)||{}).sessioni;
 const P0=LL.find(p=>p.progetto==pr);
 $("ant").textContent=le+" potr\\u00E0 consultare in sola lettura "+(ss.length?"SOLO "+ss.length+" sessioni scelte (non le future)":info!=null?"le "+info+" sessioni attuali e le future":"tutte le sessioni (numero non verificabile da qui)")+
  " del progetto "+(P0?P0.nome:pr)+" su "+so+", per "+$("gg").value+" giorni (incluso oggi). Ogni consultazione finisce nel registro.";
 const P=!ss.length?P0:null;
 if(ss.length){const u=document.createElement("ul");P0.elenco.filter(x=>SEL.s.has(x.id)).forEach(x=>{const li=document.createElement("li");li.textContent=(x.data||"").slice(0,10)+"  "+x.titolo;u.append(li)});$("ant").append(u)}
 if(P){const h=document.createElement("div");h.textContent=P.estranee?"ATTENZIONE: "+P.estranee+" sessioni di questa cartella hanno lavorato in altre cartelle e saranno leggibili anch'esse:":"Cartelle di lavoro delle sessioni (tutte coerenti con il progetto):";
  const u=document.createElement("ul");P.lavoro.forEach(x=>{const li=document.createElement("li");li.textContent=x.cartella+" ("+x.sessioni+")"+(x.estranea?" | estranea":"");if(x.estranea)li.className="est";u.append(li)});h.append(u);$("ant").append(h)}

 A={l:le,s:so,p:pr,g:$("gg").value,x:ss.join(",")};$("aut_b").disabled=false};
$("aut_b").onclick=()=>{if(!A)return;const A0=A;$("aut_b").disabled=true;  // si invia esattamente ciò che l'anteprima ha mostrato, una volta sola
 vai("/anello/autorizza?l="+encodeURIComponent(A.l)+"&s="+encodeURIComponent(A.s)+"&p="+encodeURIComponent(A.p)+"&g="+encodeURIComponent(A.g)+"&x="+encodeURIComponent(A.x),()=>{if(A!==A0)return;A=null;SEL={p:null,tutto:false,s:new Set()};albero();$("aut_b").disabled=true;$("ant").textContent=""})};  // le spunte si azzerano solo ad autorizzazione riuscita
carica();setInterval(carica,30000);
</script></body></html>"""
