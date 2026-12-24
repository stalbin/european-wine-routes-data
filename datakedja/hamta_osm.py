#!/usr/bin/env python3
"""Hämtar vingårdar och vinkällare ur OpenStreetMap via Overpass.

Användning: python3 hamta_osm.py de fr
Skriver cache/osm_<land>.json (rå Overpass-svar) och ut/vingardar_<land>.json.
Redan hämtade länder hämtas inte igen; --om hämtar på nytt.
"""
import json
import sys
import time
from pathlib import Path

import requests

HAR = Path(__file__).resolve().parent
CACHE = HAR / "cache"
UT = HAR / "ut"
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
UA = "EuropeanWineRoutes-datahamtare/0.1"

FRAGA = """[out:json][timeout:600];
area["ISO3166-1"="{land}"][admin_level=2]->.a;
(
  nwr(area.a)["craft"="winery"];
  nwr(area.a)["tourism"="wine_cellar"];
  nwr(area.a)["tourism"="winery"];
  nwr(area.a)["shop"="wine"]["winery"="yes"];
);
out center tags;
"""

# Länder som inte tas med förrän efter kriget (beslut 2026-12-23)
SPARRADE = {"RU", "BY"}

# Taggar som uttryckligen säger något om provning
PROVNINGSTAGGAR = ("tasting", "wine_tasting", "tasting:wine", "degustation")


def hamta(land: str, om: bool) -> Path:
    CACHE.mkdir(exist_ok=True)
    fil = CACHE / f"osm_{land.lower()}.json"
    if fil.exists() and not om:
        return fil
    fraga = FRAGA.format(land=land.upper())
    for url in OVERPASS:
        for forsok in range(3):
            try:
                r = requests.post(url, data={"data": fraga}, headers={"User-Agent": UA}, timeout=700)
                if r.status_code == 200:
                    try:
                        json.loads(r.content)
                    except ValueError:
                        print(f"  {url}: svaret är inte JSON", file=sys.stderr)
                    else:
                        fil.write_bytes(r.content)
                        return fil
                print(f"  {url}: HTTP {r.status_code}", file=sys.stderr)
            except requests.RequestException as e:
                print(f"  {url}: {e}", file=sys.stderr)
            time.sleep(20 * (forsok + 1))
    raise SystemExit(f"Kunde inte hämta {land}")


def kontakt(t: dict, *nycklar):
    for n in nycklar:
        for k in (n, f"contact:{n}"):
            if t.get(k):
                return t[k].split(";")[0].strip()
    return None


def forenkla(land: str, rad: dict) -> list:
    ut = []
    for e in rad["elements"]:
        t = e.get("tags", {})
        if e["type"] == "node":
            lat, lon = e["lat"], e["lon"]
        elif "center" in e:
            lat, lon = e["center"]["lat"], e["center"]["lon"]
        else:
            continue
        namn = t.get("name") or t.get("operator") or t.get("brand")
        if not namn:
            continue
        webb = kontakt(t, "website", "url")
        if webb and not webb.startswith(("http://", "https://")):
            webb = "https://" + webb
        provning = None
        for k in PROVNINGSTAGGAR:
            v = t.get(k)
            if v in ("yes", "no"):
                provning = v
            elif v in ("appointment", "by_appointment", "reservation"):
                provning = "bokning"
        ut.append({
            "id": f"{e['type'][0]}{e['id']}",
            "namn": namn,
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "typ": "vinkallare" if t.get("tourism") == "wine_cellar" else "vingard",
            "ort": t.get("addr:city") or t.get("addr:place") or t.get("addr:village"),
            "adress": " ".join(x for x in (t.get("addr:street"), t.get("addr:housenumber")) if x) or None,
            "postnummer": t.get("addr:postcode"),
            "webb": webb,
            "telefon": kontakt(t, "phone", "mobile"),
            "mejl": kontakt(t, "email"),
            "oppettider": t.get("opening_hours"),
            "provning_osm": provning,
            "land": land.upper(),
        })
    # Samma vingård kan finnas både som punkt och byggnad: behåll en per namn och närhet
    sett, unika = set(), []
    for v in sorted(ut, key=lambda v: (v["webb"] is None, v["id"])):
        nyckel = (v["namn"].lower(), round(v["lat"], 3), round(v["lon"], 3))
        if nyckel not in sett:
            sett.add(nyckel)
            unika.append(v)
    return unika


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    om = "--om" in sys.argv
    UT.mkdir(exist_ok=True)
    for land in args or ["de", "fr"]:
        if land.upper() in SPARRADE:
            print(f"{land.upper()}: spärrat, hämtas inte")
            continue
        fil = hamta(land, om)
        vingardar = forenkla(land, json.loads(fil.read_text()))
        (UT / f"vingardar_{land.lower()}.json").write_text(
            json.dumps(vingardar, ensure_ascii=False, indent=1))
        med_webb = sum(1 for v in vingardar if v["webb"])
        print(f"{land.upper()}: {len(vingardar)} vingårdar, {med_webb} med webbplats")


if __name__ == "__main__":
    main()
