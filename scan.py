"""Scanner live 365Scores -> data.json (modello xg_live_ogni_minuto).
Sostituisce FotMob (dal 1/12/2026 risponde 401). Stessa logica e stesso formato di output."""
from zoneinfo import ZoneInfo
import json, math, re, time, datetime, urllib.request
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
API = "https://webws.365scores.com/web"
Q = "appTypeId=5&langId=1&timezoneName=Europe/Rome&userCountryId=1"
B = [-2.412608096676839, 1.005601849105514, 1.9986984621086132, 0.2625736292898376]; MED = 2.9770884993969213
def get(p):
    for i in range(3):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(API+p, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=25))
        except Exception:
            if i == 2: raise
            time.sleep(3)
def mult(a, b):
    d = abs(a-b); return (1 if a+b == 0 else 1.05) if d == 0 else 1.08 if d == 1 else .95 if d == 2 else .85
def rate90(mn, xg, sot, mu, a, b):
    m = max(mn, 1)
    return math.exp(B[0]+B[1]*math.log(xg/m*90+.3)+B[2]*math.log(mu)+B[3]*math.log1p(sot/m*90))*mult(a, b)
def minute(g):
    """(minuto, etichetta) come faceva FotMob: intervallo = 45."""
    st = str(g.get("shortStatusText") or "")
    if st.upper() in ("HT", "HALFTIME"): return 45, "Intervallo"
    disp = str(g.get("gameTimeDisplay") or "")
    m = re.match(r"(\d+)(?:\+(\d+))?", disp)
    if m: return int(m.group(1))+int(m.group(2) or 0), disp
    gt = g.get("gameTime")
    return (int(gt), disp) if isinstance(gt, (int, float)) and gt >= 0 else (None, disp)
STAT = {"Expected Goals": "expected_goals", "Shots On Target": "ShotsOnTarget", "Total Shots": "total_shots", "Corners": "corners"}
def stats(gid, hid, aid):
    out = {}
    for s in get(f"/game/stats/?{Q}&games={gid}").get("statistics") or []:
        k = STAT.get(s.get("name")); cid = s.get("competitorId")
        if not k or cid not in (hid, aid): continue
        try: v = float(str(s.get("value")).rstrip("%"))
        except Exception: continue
        out.setdefault(k, [None, None])[0 if cid == hid else 1] = v
    return {k: v for k, v in out.items() if None not in v}
def evaluate(mn, a, b, hx, ax, sot, sh):
    mu = MED; R = max(1, 94-mn); lam = R/90*rate90(mn, hx+ax, sot, mu, a, b); P = 1-math.exp(-lam)
    xm = max(hx, ax); tx = 1.4/60*mn; ts = 5/60*mn
    w = []
    if xm < mn/45: w.append(f"xG squadra migliore sotto {mn/45:.2f}")
    if sh < mn*12/45: w.append(f"tiri totali sotto {mn*12/45:.0f}")
    if sot < mn*2/45: w.append(f"meno di {mn*2/45:.1f} tiri in porta")
    if mn < 30: w.append("prima del 30': xG instabile")
    if mn >= 85: w.append("ultimi minuti: conta il recupero")
    ok = (xm >= tx) + (sot >= ts)
    v = "GIOCABILE" if ok == 2 and not w else "AL LIMITE" if ok >= 1 and len(w) <= 1 else "NO VALORE"
    z = a+b == 0
    rel = "ALTA" if z and 40 <= mn <= 65 else "MEDIA" if (z and 30 <= mn <= 75) or (not z and 40 <= mn <= 65 and abs(a-b) <= 1) else "BASSA"
    return {"p": round(P, 4), "fair": round(1/P, 2), "min_odd": round(1.05/P, 2), "lam": round(lam, 2), "verdict": v,
            "rel": rel, "warn": w, "thr_xg": round(tx, 2), "thr_sot": round(ts, 1), "xm": xm, "line": f"Over {a+b}.5"}
def is_womens_match(league, g):
    h, a = g.get("homeCompetitor") or {}, g.get("awayCompetitor") or {}
    if h.get("gender") == 2 or a.get("gender") == 2: return True
    names = " ".join([str(league or ""), str(h.get("name") or ""), str(a.get("name") or "")]).lower()
    return bool(re.search(r"\b(women|woman|femminil|femenin|femenina|femenino|nwsl|wsl|女子|女足|dames|frauen|damallsvenskan)\b|\(w\)|liga f\b", names, re.I))
def url(g, comp):
    h, a = g["homeCompetitor"], g["awayCompetitor"]
    cs = re.sub(r"[^a-z0-9]+", "-", str(comp.get("nameForURL") or comp.get("name") or "match").lower()).strip("-")
    return f"https://www.365scores.com/football/match/{cs}-{g['competitionId']}/{h.get('nameForURL')}-{a.get('nameForURL')}-{h['id']}-{a['id']}-{g['competitionId']}#id={g['id']}"
def score(g):
    try: return int(g["homeCompetitor"].get("score") or 0), int(g["awayCompetitor"].get("score") or 0)
    except Exception: return 0, 0
def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    seen, out, noxg, status = set(), [], 0, {}
    try: saved = json.load(open("saved.json"))
    except Exception: saved = {}
    # 1) partite live (una richiesta per tutte le competizioni)
    try: cur = get(f"/games/current/?{Q}&sports=1")
    except Exception as e: print("games/current", e); cur = {"games": [], "competitions": []}
    comps = {c["id"]: c for c in cur.get("competitions") or []}
    for g in cur.get("games") or []:
        status[str(g["id"])] = g
        if g.get("statusGroup") != 3 or g["id"] in seen: continue   # 3 = in corso
        seen.add(g["id"]); mn, lt = minute(g)
        comp = comps.get(g.get("competitionId")) or {}
        lname = g.get("competitionDisplayName") or comp.get("name")
        if mn is None or mn < 45 or mn >= 71 or is_womens_match(lname, g): continue
        if "Extra" in str(g.get("statusText")) or "Penalt" in str(g.get("statusText")): continue
        a, b = score(g)
        try:
            row = {"id": g["id"], "lega": lname, "casa": g["homeCompetitor"]["name"], "ospite": g["awayCompetitor"]["name"],
                   "min": mn, "tempo": lt, "gol": [a, b], "url": url(g, comp), "fonte": "365scores"}
            try: s = stats(g["id"], g["homeCompetitor"]["id"], g["awayCompetitor"]["id"])
            except Exception as e: print("stats", g["id"], e); continue
            if "expected_goals" not in s: noxg += 1; continue
            (hx, ax), sot, sh = s["expected_goals"], sum(s.get("ShotsOnTarget", [0, 0])), sum(s.get("total_shots", [0, 0]))
            row.update({"xg": [hx, ax], "sot": sot, "tiri": sh, "corner": sum(s.get("corners", [0, 0]))})
            row.update(evaluate(mn, a, b, hx, ax, sot, sh)); out.append(row); time.sleep(.4)
        except Exception as e: print("partita saltata", g.get("id"), type(e).__name__, e); continue
    rome = now.astimezone(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y %H:%M")
    for r in out:
        k = str(r["id"])
        if r["verdict"] == "GIOCABILE" and k not in saved:
            saved[k] = {"ora": rome, "lega": r["lega"], "casa": r["casa"], "ospite": r["ospite"], "min": r["min"], "gol": r["gol"],
                        "xg": r["xg"], "sot": r["sot"], "tiri": r["tiri"], "corner": r["corner"], "p": r["p"], "min_odd": r["min_odd"],
                        "rel": r["rel"], "url": r["url"], "finale": None, "esito": None, "fonte": "365scores"}
    # 2) chiusura esiti: solo segnali salvati con fonte 365scores (gli id FotMob vecchi non sono confrontabili)
    for k, e in saved.items():
        if e.get("finale") is not None or e.get("fonte") != "365scores": continue
        g = status.get(k)
        if not g or g.get("statusGroup") != 4:
            try: g = get(f"/game/?{Q}&gameId={k}").get("game")
            except Exception as ex: print("esito", k, ex); continue
        if g and g.get("statusGroup") == 4:   # 4 = finita
            fa, fb = score(g)
            e["finale"] = [fa, fb]; e["esito"] = "SÌ" if fa+fb > sum(e["gol"]) else "NO"
    json.dump(saved, open("saved.json", "w"), ensure_ascii=False, indent=1)
    out = [r for r in out if r["verdict"] == "GIOCABILE"]
    out.sort(key=lambda r: -r["p"])
    json.dump({"updated": now.isoformat(timespec="seconds"), "fonte": "365scores", "live_tot": len(seen), "senza_xg": noxg, "matches": out},
              open("data.json", "w"), ensure_ascii=False, indent=1)
    print(f"live {len(seen)}, con xG {len(out)} giocabili, senza xG {noxg}")
if __name__ == "__main__": main()
