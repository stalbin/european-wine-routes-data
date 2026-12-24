#!/usr/bin/env python3
"""Handgjorda listor över vingårdar som komplement till OpenStreetMap.

Listan handgjord_<land>.json är sammanställd ur öppna källor (turistorganisationer,
vinodlarföreningar, vingårdarnas egna webbplatser) och får rättas för hand. Den
versionshanteras. Fält: namn, ort, landskap/region, webb, adress, provning
(ja/troligen/okand), vinstuga (true/false), kallor, anmarkning, och efter
geokodning lat, lon, lage (adress/namn/ort; "ort" är ungefärligt).

Användning:
  python3 handgjord.py se [--in ny_lista.json ...]
    --in  slår ihop nya poster med listan (befintliga behålls; samma namn eller
          samma webbplats räknas som samma vingård)
Skriver ut/vingardar_<land>.json: OSM-posterna (från cache/osm_<land>.json)
kompletterade med listan. En post i listan som redan finns i OSM berikar
OSM-posten i stället för att läggas till.
"""
import difflib
import json
import sys
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

import requests

import hamta_osm

HAR = Path(__file__).resolve().parent
UT = HAR / "ut"
CACHE = HAR / "cache"
UA = "EuropeanWineRoutes-datahamtare/0.1"
FYLLORD = ("vingard", "weingut", "winzer", "weinbau", "domaine", "chateau", "mat", "och", "und", "gmbh", "the")


def nyckel(namn: str) -> str:
    s = unicodedata.normalize("NFKD", namn.lower().split("(")[0]).replace("ß", "ss")
    s = "".join(c for c in s if c.isalnum())
    for ord_ in FYLLORD:
        s = s.replace(ord_, "")
    return s


STOPP = {"weingut", "weinbau", "weingueter", "wein", "weine", "sekt", "sektgut", "sektkellerei", "winzer",
         "winzerhof", "gbr", "und", "sohn", "sohne", "soehne", "familie", "strausswirtschaft", "gutsausschank",
         "weinstube", "vinothek", "kellerei", "domaine", "chateau", "vingard", "vingaard", "vineyard", "winery",
         "estate", "weinhaus", "weinkeller", "bioweingut", "gutsschanke", "heuriger", "heurigen", "buschenschank", "weinhof",
         "cantina", "cantine", "azienda", "agricola", "vitivinicola", "tenuta", "fattoria", "podere", "vini", "vino",
         "bodega", "bodegas", "vinos", "celler", "cellers", "cooperativa", "quinta", "herdade", "adega", "adegas",
         "vinhos", "cave", "caves", "maison", "vignobles", "vigneron", "vignerons", "vins", "earl", "gaec", "scea",
         "societa", "srl", "sociedad", "lda", "sarl", "the", "von", "der", "den", "des"}
# Inte vingårdar att besöka
BORT = ("weinautomat", "selbstbedienung", "automat")


def ord_i(namn: str) -> set:
    s = unicodedata.normalize("NFKD", namn.lower()).replace("ß", "ss")
    s = "".join(c if c.isalnum() else " " for c in s if not unicodedata.combining(c))
    return {w for w in s.split() if len(w) >= 4 and w not in STOPP}


def nara_osm(v, osm):
    """OSM-post inom cirka 200 m som delar ett namnord med v."""
    if "lat" not in v:
        return None
    ord_v = ord_i(v["namn"])
    for o in osm:
        if abs(o["lat"] - v["lat"]) < 0.0018 and abs(o["lon"] - v["lon"]) < 0.0028 and ord_v & ord_i(o["namn"]) \
                and samma_namn(v["namn"], o["namn"]):
            return o
    return None


def namnord(namn: str) -> set:
    s = unicodedata.normalize("NFKD", namn.lower()).replace("ß", "ss")
    s = "".join(c if c.isalnum() else " " for c in s if not unicodedata.combining(c))
    return {w for w in s.split() if len(w) >= 3 and w not in STOPP and w not in TYPORD and not w.isdigit()}


# Ord som säger vad stället är men inte vems det är (ignoreras när två namn jämförs)
TYPORD = {"champagne", "pince", "pinceszet", "borospince", "pincehaz", "vendeghaz", "panzio", "vinarstvi", "vinarstvo",
          "vinarija", "vinarna", "vinny", "sklep", "rodinne", "rodiny", "domacija", "kmetija", "turisticna", "wines",
          "wine", "vineyard", "vineyards", "vinery", "weinkellerei", "wijngaard", "wijndomein", "viinitila",
          "edelbrande", "gastehaus", "schankhaus", "weinbauer", "winzerin", "hof", "haus", "kg", "sas", "scv", "sca",
          "les", "la", "le", "du", "de", "del", "della", "di", "da", "et", "fils", "filles", "freres", "pere",
          "and", "sons", "family", "rodina", "obitelj", "podrum", "vinograd", "vinogradi", "vignoble", "vigne",
          "vigneti", "kellerei", "cantinas", "kft", "bor", "boraszat", "winnica", "vinoteka", "vinarska", "klet",
          "bioweine", "bio", "gmbh", "zrt", "trading", "gastezimmer", "gutsweinstube", "borozo", "borozgatoja",
          "pinceje", "pincezete", "pinceszete", "csaladi", "domeniile", "domeniul", "produttori", "agrivinicola",
          "koscher", "farm"}


def samma_namn(a: str, b: str) -> bool:
    """Alla särskiljande ord i det kortare namnet finns (ungefär) i det andra, så att
    Edi Keber och Renato Keber inte slås ihop bara för att de delar efternamn."""
    a, b = sorted((namnord(a), namnord(b)), key=len)
    return all(any(x == y or difflib.SequenceMatcher(None, x, y).ratio() >= 0.85 for y in b) for x in a)


def doman(url):
    if not url:
        return None
    d = urlparse(url if "://" in url else "https://" + url).netloc.lower().removeprefix("www.")
    return None if any(x in d for x in ("facebook.", "instagram.")) else d or None


def orter(ort):
    """'Hablingbo/Havdhem (Gotlands kommun)' -> ['Hablingbo', 'Havdhem', 'Gotlands kommun']"""
    if not ort:
        return []
    huvud, _, kommun = ort.partition("(")
    delar = [d.strip() for d in huvud.split("/") if d.strip()]
    if kommun:
        delar.append(kommun.strip(" )"))
    return delar


def geokoda(v: dict, land: str):
    o = orter(v.get("ort"))
    namn = v["namn"].split("(")[0].strip()
    fragor = []
    if v.get("adress"):
        fragor.append((v["adress"] if not o or o[0] in v["adress"] else f"{v['adress']}, {o[0]}", "adress"))
    fragor += [(f"{namn}, {d}", "namn") for d in o[:1]] + [(namn, "namn")]
    fragor += [(d, "ort") for d in o]
    for q, typ in fragor:
        time.sleep(1.1)  # Nominatims villkor: högst en fråga per sekund
        try:
            r = requests.get("https://nominatim.openstreetmap.org/search",
                             params={"q": q, "format": "json", "limit": 1, "countrycodes": land},
                             headers={"User-Agent": UA}, timeout=30)
        except requests.RequestException:
            continue
        if r.ok and r.json():
            h = r.json()[0]
            return round(float(h["lat"]), 6), round(float(h["lon"]), 6), typ
    return None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    land = args[0].lower()
    lista_fil = HAR / f"handgjord_{land}.json"
    lista = json.loads(lista_fil.read_text()) if lista_fil.exists() else []

    # Nya poster
    i = 1
    while "--in" in sys.argv[i:]:
        i = sys.argv.index("--in", i) + 1
        ny = json.loads(Path(sys.argv[i]).read_text())
        namn = {nyckel(v["namn"]) for v in lista}
        dom = {doman(v.get("webb")) for v in lista} - {None}
        tillagda = 0
        for v in ny:
            if nyckel(v["namn"]) in namn or (doman(v.get("webb")) in dom):
                continue
            lista.append(v)
            namn.add(nyckel(v["namn"]))
            if doman(v.get("webb")):
                dom.add(doman(v.get("webb")))
            tillagda += 1
        print(f"{sys.argv[i]}: {tillagda} nya av {len(ny)}")

    for v in lista:
        if v.get("webb") and not v["webb"].startswith(("http://", "https://")):
            v["webb"] = "https://" + v["webb"]

    # OSM-posterna
    osm = []
    if (CACHE / f"osm_{land}.json").exists():
        osm = hamta_osm.forenkla(land, json.loads((CACHE / f"osm_{land}.json").read_text()))
    osm_namn = {nyckel(v["namn"]): v for v in osm}
    osm_dom = {doman(v["webb"]): v for v in osm if doman(v["webb"])}

    berikade = geokodade = 0
    nya = []
    lista_fil.write_text(json.dumps(lista, ensure_ascii=False, indent=1))
    lista = [v for v in lista if not any(b in v["namn"].lower() for b in BORT)]
    osm = [v for v in osm if not any(b in v["namn"].lower() for b in BORT)]
    upptagna = set()
    for v in lista:
        o = osm_namn.get(nyckel(v["namn"])) or osm_dom.get(doman(v.get("webb"))) or nara_osm(v, osm)
        if o and o["id"] in upptagna and not (osm_namn.get(nyckel(v["namn"])) is o):
            o = None  # redan kopplad till en annan post i listan
        if o:
            upptagna.add(o["id"])
        if o:
            # Finns i OSM: komplettera OSM-posten
            for f in ("webb", "adress", "ort"):
                if not o.get(f) and v.get(f):
                    o[f] = v[f]
            o["provning_manuell"] = v.get("provning")
            o["vinstuga_manuell"] = bool(v.get("vinstuga"))
            o["anmarkning"] = v.get("anmarkning")
            o["kallor"] = v.get("kallor")
            o["licens"] = v.get("licens")
            v["osm"] = o["id"]
            berikade += 1
            continue
        v.pop("osm", None)
        if "lat" not in v:
            g = geokoda(v, land)
            geokodade += 1
            if geokodade % 25 == 0:
                # Spara under vägen så att ett avbrott inte kastar bort lägena
                lista_fil.write_text(json.dumps(lista, ensure_ascii=False, indent=1))
                print(f"  {geokodade} geokodade", flush=True)
            if g:
                v["lat"], v["lon"], v["lage"] = g
            else:
                print(f"  inget läge: {v['namn']}, {v.get('ort')}")
                continue
        nya.append({
            "id": f"h{land}{nyckel(v['namn'])}",
            "namn": v["namn"], "lat": v["lat"], "lon": v["lon"], "typ": "vingard",
            "ort": v.get("ort"), "adress": v.get("adress"), "postnummer": None,
            "webb": v.get("webb"), "telefon": None, "mejl": None, "oppettider": None,
            "provning_osm": None, "provning_manuell": v.get("provning"),
            "vinstuga_manuell": bool(v.get("vinstuga")), "anmarkning": v.get("anmarkning"),
            "kallor": v.get("kallor"), "licens": v.get("licens"),
            "lage": v.get("lage") or "kalla", "land": land.upper(),
        })

    lista.sort(key=lambda v: (v.get("landskap") or v.get("region") or "", v["namn"]))
    lista_fil.write_text(json.dumps(lista, ensure_ascii=False, indent=1))
    ut = osm + nya
    UT.mkdir(exist_ok=True)
    (UT / f"vingardar_{land}.json").write_text(json.dumps(ut, ensure_ascii=False, indent=1))
    print(f"{land.upper()}: {len(osm)} från OSM, varav {berikade} kompletterade ur listan, "
          f"{len(nya)} nya ur listan ({sum(1 for v in nya if v.get('lage') == 'ort')} med bara ortens läge)")


if __name__ == "__main__":
    main()
