#!/usr/bin/env python3
"""
Henter elmarkedsdata for DK1 fra Energi Data Service og gemmer dem som små
CSV-filer i dette repository, og skubber dem op på GitHub.

Data der hentes pr. døgn:
  - Spotpriser (DayAheadPrices), pr. kvarter
  - aFRR-kapacitetspriser (AfrrReservesNordic), pr. time
  - aFRR-aktiveringer (AfrrEnergyActivation), sekunddata som koges ned til kvarterer

Filerne lægges i én mappe pr. måned:
  data/2026-12/spot.csv
  data/2026-12/kapacitet.csv
  data/2026-12/aktivering.csv

Scriptet bruger kun Pythons standardbibliotek, så der skal ikke installeres noget.

Brug:
  python3 hent_eds.py                 # henter de seneste 3 døgn (standard)
  python3 hent_eds.py --dage 7        # henter de seneste 7 døgn
  python3 hent_eds.py --fra 2026-08-01 --til 2026-12-01   # henter en periode (til er ikke med)
  python3 hent_eds.py --ingen-push    # gem filerne, men skub ikke til GitHub
"""

import argparse
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# Indstillinger
# ---------------------------------------------------------------------------
PRISOMRAADE = "DK1"
API = "https://api.energidataservice.dk/dataset/"
MAPPE = os.path.dirname(os.path.abspath(__file__))     # repository-mappen
DATAMAPPE = os.path.join(MAPPE, "data")

# Kolonner der hentes fra hvert datasæt
SPOT_KOLONNER = ["TimeUTC", "TimeDK", "PriceArea", "DayAheadPriceEUR", "DayAheadPriceDKK"]
KAP_KOLONNER = ["TimeUTC", "TimeDK", "PriceArea", "UpProcuredMW", "DownProcuredMW",
                "UpPriceEUR", "UpPriceDKK", "DownPriceEUR", "DownPriceDKK"]
AKT_KOLONNER = ["TimeMsUTC", "PriceArea", "aFRR_Activated", "aFRR_ActivatedEUR"]


def log(tekst):
    print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {tekst}", flush=True)


# ---------------------------------------------------------------------------
# Hentning fra Energi Data Service
# ---------------------------------------------------------------------------
PAUSE = 5          # sekunder mellem forespørgsler, så Energi Data Service ikke afviser os
AKT_TIMER = 24     # aktiveringer hentes ét døgn pr. forespørgsel (færrest mulige forespørgsler)


def _hent_url(datasaet, kolonner, start_txt, slut_txt):
    params = {
        "start": start_txt,
        "end": slut_txt,
        "filter": json.dumps({"PriceArea": [PRISOMRAADE]}),
        "columns": ",".join(kolonner),
        "limit": "0",   # 0 = alle rækker
    }
    url = API + datasaet + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "elpriser-dk1 (Raspberry Pi)"})
    for forsoeg in range(1, 6):
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(req, timeout=300) as svar:
                data = json.load(svar)
            return data.get("records", [])
        except urllib.error.HTTPError as fejl:
            if fejl.code == 429:   # for mange forespørgsler: vent præcis det, serveren beder om
                try:
                    besked = fejl.read().decode("utf-8", "replace")
                except Exception:
                    besked = ""
                m = re.search(r"(\d+)\s*second", besked)
                vent = int(m.group(1)) if m else int(fejl.headers.get("Retry-After") or 0) or 120 * forsoeg
                vent += 5
                log(f"  {datasaet}: for mange forespørgsler, venter {vent} sek. (forsøg {forsoeg}). Svar: {besked[:200]}")
                time.sleep(vent)
            else:
                log(f"  {datasaet}: forsøg {forsoeg} fejlede ({fejl})")
                time.sleep(30 * forsoeg)
        except Exception as fejl:  # netværksfejl, timeout osv.
            log(f"  {datasaet}: forsøg {forsoeg} fejlede ({fejl})")
            time.sleep(30 * forsoeg)
    raise RuntimeError(f"Kunne ikke hente {datasaet} for {start_txt}")


def hent(datasaet, kolonner, start, slut):
    """Henter alle rækker for DK1 mellem start og slut (datoer, slut ikke med)."""
    if datasaet != "AfrrEnergyActivation":
        return _hent_url(datasaet, kolonner, start.strftime("%Y-%m-%dT00:00"), slut.strftime("%Y-%m-%dT00:00"))
    # Aktiveringer er store (én række pr. sekund), så de hentes i mindre bidder
    alle = []
    t = dt.datetime.combine(start, dt.time())
    slut_t = dt.datetime.combine(slut, dt.time())
    while t < slut_t:
        t2 = min(t + dt.timedelta(hours=AKT_TIMER), slut_t)
        alle += _hent_url(datasaet, kolonner, t.strftime("%Y-%m-%dT%H:%M"), t2.strftime("%Y-%m-%dT%H:%M"))
        t = t2
    return alle


def tid(tekst):
    """Laver en tekst som '2026-12-02T23:15:00' eller '...59.119' om til et UTC-tidspunkt."""
    tekst = str(tekst).replace("Z", "")
    return dt.datetime.fromisoformat(tekst).replace(tzinfo=dt.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def kvarter(t):
    return t.replace(minute=(t.minute // 15) * 15, second=0, microsecond=0)


# ---------------------------------------------------------------------------
# Omformning af data
# ---------------------------------------------------------------------------
def spot_raekker(records):
    ud = {}
    for r in records:
        t = tid(r["TimeUTC"])
        ud[iso(t)] = {"TimeUTC": iso(t), "TimeDK": r.get("TimeDK"),
                      "DayAheadPriceDKK": r.get("DayAheadPriceDKK"),
                      "DayAheadPriceEUR": r.get("DayAheadPriceEUR")}
    return ud


def kap_raekker(records):
    ud = {}
    for r in records:
        t = tid(r["TimeUTC"])
        ud[iso(t)] = {"TimeUTC": iso(t), "TimeDK": r.get("TimeDK"),
                      "UpProcuredMW": r.get("UpProcuredMW"), "DownProcuredMW": r.get("DownProcuredMW"),
                      "UpPriceDKK": r.get("UpPriceDKK"), "DownPriceDKK": r.get("DownPriceDKK"),
                      "UpPriceEUR": r.get("UpPriceEUR"), "DownPriceEUR": r.get("DownPriceEUR")}
    return ud


def akt_raekker(records):
    """Koger sekunddata ned til kvarterer.

    For hvert kvarter:
      op_mw / ned_mw   = gennemsnitlig aktiveret effekt op / ned (MW)
      op_pris_eur      = gennemsnitlig aktiveringspris i de sekunder, der var aktiveret op
      ned_pris_eur     = gennemsnitlig aktiveringspris i de sekunder, der var aktiveret ned
      sekunder         = antal sekunder med data i kvarteret
    Positiv aktivering = op-regulering, negativ = ned-regulering.
    """
    sum_ = {}
    for r in records:
        x = r.get("aFRR_Activated")
        if x is None:
            continue
        q = iso(kvarter(tid(r["TimeMsUTC"])))
        s = sum_.setdefault(q, {"n": 0, "op": 0.0, "ned": 0.0, "pop": 0.0, "nop": 0, "pned": 0.0, "nned": 0})
        s["n"] += 1
        pris = r.get("aFRR_ActivatedEUR")
        if x > 0:
            s["op"] += x
            if pris is not None:
                s["pop"] += pris; s["nop"] += 1
        elif x < 0:
            s["ned"] += -x
            if pris is not None:
                s["pned"] += pris; s["nned"] += 1
    ud = {}
    for q, s in sum_.items():
        ud[q] = {"TimeUTC": q,
                 "op_mw": round(s["op"] / s["n"], 4),
                 "ned_mw": round(s["ned"] / s["n"], 4),
                 "op_pris_eur": round(s["pop"] / s["nop"], 4) if s["nop"] else "",
                 "ned_pris_eur": round(s["pned"] / s["nned"], 4) if s["nned"] else "",
                 "sekunder": s["n"]}
    return ud


# ---------------------------------------------------------------------------
# Gem i månedsfiler (nye rækker erstatter gamle med samme tidspunkt)
# ---------------------------------------------------------------------------
def gem(navn, raekker):
    if not raekker:
        return 0
    pr_maaned = {}
    for noegle, r in raekker.items():
        pr_maaned.setdefault(noegle[:7], {})[noegle] = r
    antal = 0
    for maaned, nye in pr_maaned.items():
        mappe = os.path.join(DATAMAPPE, maaned)
        os.makedirs(mappe, exist_ok=True)
        fil = os.path.join(mappe, navn + ".csv")
        alle = {}
        if os.path.exists(fil):
            with open(fil, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    alle[r["TimeUTC"]] = r
        alle.update(nye)
        felter = list(next(iter(nye.values())).keys())
        with open(fil, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=felter)
            w.writeheader()
            for k in sorted(alle):
                w.writerow({k2: alle[k].get(k2, "") for k2 in felter})
        antal += len(nye)
    return antal


# ---------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------
def git(*args):
    return subprocess.run(["git", "-C", MAPPE, *args], capture_output=True, text=True)


def skub(beskrivelse):
    git("pull", "--rebase", "--autostash")
    git("add", "data")
    if git("diff", "--cached", "--quiet").returncode == 0:
        log("Ingen ændringer at skubbe.")
        return
    git("commit", "-m", beskrivelse)
    r = git("push")
    if r.returncode != 0:
        raise RuntimeError("git push fejlede:\n" + r.stderr)
    log("Skubbet til GitHub.")


# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dage", type=int, default=3, help="antal døgn bagud (standard 3)")
    p.add_argument("--fra", help="startdato ÅÅÅÅ-MM-DD")
    p.add_argument("--til", help="slutdato ÅÅÅÅ-MM-DD (ikke med)")
    p.add_argument("--ingen-push", action="store_true")
    a = p.parse_args()

    idag = dt.date.today()
    if a.fra:
        fra = dt.date.fromisoformat(a.fra)
        til = dt.date.fromisoformat(a.til) if a.til else idag
    else:
        til = idag
        fra = idag - dt.timedelta(days=a.dage)

    log(f"Henter {PRISOMRAADE} fra {fra} til {til} (ikke med)")
    dag = fra
    fejl = 0
    while dag < til:
        naeste = dag + dt.timedelta(days=1)
        try:
            n1 = gem("spot", spot_raekker(hent("DayAheadPrices", SPOT_KOLONNER, dag, naeste)))
            n2 = gem("kapacitet", kap_raekker(hent("AfrrReservesNordic", KAP_KOLONNER, dag, naeste)))
            n3 = gem("aktivering", akt_raekker(hent("AfrrEnergyActivation", AKT_KOLONNER, dag, naeste)))
            log(f"{dag}: spot {n1}, kapacitet {n2}, aktivering {n3} kvarterer")
        except Exception as e:
            fejl += 1
            log(f"{dag}: FEJL {e}")
        dag = naeste

    if not a.ingen_push:
        try:
            skub(f"Data {fra} til {til - dt.timedelta(days=1)}")
        except Exception as e:
            fejl += 1
            log(f"FEJL ved skub til GitHub: {e}")
    sys.exit(1 if fejl else 0)


if __name__ == "__main__":
    main()
