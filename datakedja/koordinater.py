#!/usr/bin/env python3
"""Lägger in koordinater i en insamlad lista ur källornas egen rådata.

Användning: python3 koordinater.py lista.json rådata1 [rådata2 ...]
rådata kan vara JSON-filer eller mappar med JSON- och HTML-filer. Allt som
ser ut som en plats med namn och lat/lon (även schema.org "geo" i HTML)
samlas och matchas mot listan på namn eller webbplats. Listan skrivs om med
lat, lon och lage="kalla" för de poster som fick ett läge.
"""
import json
import re
import sys
from pathlib import Path

from handgjord import doman, nyckel

LAT = ("lat", "latitude", "geoLat", "breitengrad")
LON = ("lon", "lng", "long", "longitude", "geoLon", "laengengrad")
NAMN = ("name", "title", "namn", "label")
WEBB = ("website", "url", "web", "homepage", "www", "sameAs")


def tal(x):
    try:
        f = float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return f if f else None


def platser(obj, ut, namn=None, webb=None):
    """Går igenom JSON rekursivt. Namn och webb ärvs nedåt (t.ex. contact.address)."""
    if isinstance(obj, dict):
        n = next((obj[k] for k in NAMN if isinstance(obj.get(k), str) and obj[k].strip()), None) or namn
        w = next((obj[k] for k in WEBB if isinstance(obj.get(k), str) and "." in obj[k]), None) or webb
        lat = next((tal(obj[k]) for k in LAT if k in obj), None)
        lon = next((tal(obj[k]) for k in LON if k in obj), None)
        if lat and lon and 34 < lat < 72 and -25 < lon < 45 and n:
            ut.append((n, w, lat, lon))
        for v in obj.values():
            platser(v, ut, n, w)
    elif isinstance(obj, list):
        for v in obj:
            platser(v, ut, namn, webb)


RE_LDJSON = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)


def las(sokvag: Path, ut):
    filer = [sokvag] if sokvag.is_file() else [f for f in sokvag.rglob("*") if f.is_file()]
    for f in filer:
        try:
            text = f.read_text(errors="ignore")
        except OSError:
            continue
        if f.suffix == ".json":
            try:
                platser(json.loads(text), ut)
            except ValueError:
                pass
        elif f.suffix in (".html", ".htm", ""):
            for block in RE_LDJSON.findall(text):
                try:
                    platser(json.loads(block), ut)
                except ValueError:
                    pass


def main():
    lista_fil = Path(sys.argv[1])
    lista = json.loads(lista_fil.read_text())
    funna = []
    for s in sys.argv[2:]:
        las(Path(s), funna)
    efter_namn, efter_doman = {}, {}
    for n, w, lat, lon in funna:
        efter_namn.setdefault(nyckel(n), (lat, lon))
        if doman(w):
            efter_doman.setdefault(doman(w), (lat, lon))
    print(f"{len(funna)} platser med koordinater i rådatan")
    satta = 0
    for v in lista:
        if "lat" in v:
            continue
        k = efter_doman.get(doman(v.get("webb"))) or efter_namn.get(nyckel(v["namn"]))
        if k:
            v["lat"], v["lon"] = round(k[0], 6), round(k[1], 6)
            v["lage"] = "kalla"
            satta += 1
    lista_fil.write_text(json.dumps(lista, ensure_ascii=False, indent=1))
    print(f"{lista_fil.name}: {satta} av {len(lista)} fick läge ur källan, "
          f"{sum(1 for v in lista if 'lat' not in v)} saknar fortfarande")


if __name__ == "__main__":
    main()
