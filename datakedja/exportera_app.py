#!/usr/bin/env python3
"""Bygger appens datafil ur ut/vingardar_<land>.json.

Användning: python3 exportera_app.py [--bara-oppna]
Skriver app/vingardar.json och app/vingardar.json.gz (kompakt, korta nycklar) och app/index.json.
  --bara-oppna  tar bara med poster från källor med öppen licens (OSM, DATAtourisme,
                Open Data Hub Südtirol, RNAAT, Open Data Euskadi m.fl.) och från
                vingårdarnas egna webbplatser.

Nycklar per vingård:
  i id, n namn, la/lo läge, x 1 = läget är ungefärligt (ortens), c land, o ort,
  a adress, r region/appellation, w webb, t telefon, m mejl, h öppettider (OSM-format),
  p provning (2 = ja, 1 = troligen, 0 = okänt), s 1 = vinstuga (Heuriger m.fl.),
  ps provningssida, pr provningspris (t.ex. "25 €"), pp 1 = per person, f 2 = vin av bär/frukt och inte druvor, 1 = också bär/frukt, pc/pl/ph valuta (ISO) och lägsta/högsta belopp, b 1 = bokning nämns, d druvor som nämns på webbplatsen,
  k källor (domäner), q 1 = källan har oklar licens
"""
import gzip
import json
import math
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

HAR = Path(__file__).resolve().parent
UT = HAR / "ut"
APP = HAR.parent / "app"  # app/ överst i datarepot (det som apparna hämtar)

sys.path.insert(0, str(HAR))
from handgjord import nyckel  # noqa: E402
from sok_provning import sidfil  # noqa: E402

# Druvor: visningsnamn -> mönster (utan accenter, gemener). Synonymer på flera språk.
DRUVOR = {
    "Riesling": r"riesling", "Silvaner": r"silvaner|sylvaner", "Müller-Thurgau": r"muller[- ]thurgau|rivaner",
    "Pinot Noir": r"pinot noir|spatburgunder|blauburgunder|pinot nero|pinot negro",
    "Pinot Gris": r"pinot gris|grauburgunder|pinot grigio|rulander", "Pinot Blanc": r"pinot blanc|weissburgunder|weisser burgunder|pinot bianco",
    "Chardonnay": r"chardonnay", "Sauvignon Blanc": r"sauvignon blanc|(?<!cabernet )sauvignon\b(?! gris)", "Gewürztraminer": r"gewurztraminer|traminer",
    "Muscat": r"muscat|muskateller|moscato|moscatel|muskat", "Chenin Blanc": r"chenin", "Sémillon": r"semillon",
    "Viognier": r"viognier", "Marsanne": r"marsanne", "Roussanne": r"roussanne", "Grüner Veltliner": r"gruner veltliner|veltliner",
    "Welschriesling": r"welschriesling|grasevina|olaszrizling|laski rizling", "Furmint": r"furmint|sipon",
    "Hárslevelű": r"harslevelu", "Albariño": r"albarino|alvarinho", "Verdejo": r"verdejo", "Godello": r"godello",
    "Garnacha": r"garnacha|grenache|cannonau|garnatxa", "Tempranillo": r"tempranillo|tinta roriz|aragonez|tinto fino|tinta del pais",
    "Monastrell": r"monastrell|mourvedre|mataro", "Cariñena": r"carinena|carignan|mazuelo|samso", "Syrah": r"syrah|shiraz",
    "Merlot": r"merlot", "Cabernet Sauvignon": r"cabernet sauvignon", "Cabernet Franc": r"cabernet franc",
    "Malbec": r"malbec|cot\b|auxerrois noir", "Gamay": r"gamay", "Cinsault": r"cinsault|cinsaut",
    "Petit Verdot": r"petit verdot", "Tannat": r"tannat", "Nebbiolo": r"nebbiolo|chiavennasca", "Sangiovese": r"sangiovese|brunello|prugnolo",
    "Barbera": r"barbera", "Dolcetto": r"dolcetto", "Montepulciano": r"montepulciano d.abruzzo|uva montepulciano",
    "Primitivo": r"primitivo|zinfandel|tribidrag|crljenak", "Nero d'Avola": r"nero d.avola", "Aglianico": r"aglianico",
    "Corvina": r"corvina", "Glera": r"glera", "Vermentino": r"vermentino|rolle", "Trebbiano": r"trebbiano|ugni blanc",
    "Lagrein": r"lagrein", "Schiava": r"schiava|vernatsch|trollinger", "Teroldego": r"teroldego", "Nerello Mascalese": r"nerello",
    "Touriga Nacional": r"touriga nacional", "Touriga Franca": r"touriga franca", "Baga": r"\bbaga\b", "Arinto": r"arinto",
    "Encruzado": r"encruzado", "Loureiro": r"loureiro", "Blaufränkisch": r"blaufrankisch|lemberger|kekfrankos|frankovka|modra frankinja",
    "Zweigelt": r"zweigelt", "St. Laurent": r"st\.? ?laurent|sankt laurent|svatovavrinecke", "Dornfelder": r"dornfelder",
    "Portugieser": r"portugieser", "Kerner": r"\bkerner\b", "Scheurebe": r"scheurebe", "Bacchus": r"\bbacchus\b",
    "Solaris": r"solaris", "Regent": r"\bregent\b", "Rondo": r"\brondo\b", "Johanniter": r"johanniter", "Seyval Blanc": r"seyval",
    "Saperavi": r"saperavi", "Rkatsiteli": r"rkatsiteli", "Mtsvane": r"mtsvane", "Areni": r"\bareni\b", "Xinomavro": r"xinomavro",
    "Assyrtiko": r"assyrtiko", "Agiorgitiko": r"agiorgitiko", "Moschofilero": r"moschofilero", "Feteasca": r"feteasca",
    "Mavrud": r"mavrud", "Melnik": r"melnik 55|shiroka melnishka", "Plavac Mali": r"plavac", "Malvazija": r"malvazija|malvasia",
    "Teran": r"\bteran\b|terrano|refosco", "Rebula": r"rebula|ribolla", "Vranac": r"vranac", "Žilavka": r"zilavka", "Prokupac": r"prokupac",
    "Tokaji Aszú": r"aszu", "Chasselas": r"chasselas|gutedel|fendant", "Petite Arvine": r"petite arvine", "Cornalin": r"cornalin",
    "Humagne": r"humagne", "Savagnin": r"savagnin|heida", "Trousseau": r"trousseau", "Poulsard": r"poulsard|ploussard",
    "Mondeuse": r"mondeuse", "Jacquère": r"jacquere", "Melon de Bourgogne": r"melon de bourgogne|muscadet",
    "Palomino": r"palomino", "Pedro Ximénez": r"pedro ximenez", "Hondarrabi Zuri": r"hondarrabi", "Mencía": r"mencia",
    "Bobal": r"\bbobal\b", "Listán": r"listan", "Prieto Picudo": r"prieto picudo", "Xarel·lo": r"xarel.?lo", "Macabeo": r"macabeo|viura",
    "Parellada": r"parellada", "Trepat": r"trepat",
}
RE_DRUVOR = [(namn, re.compile(r"\b(?:" + m + r")")) for namn, m in DRUVOR.items()]

# Källor med öppen licens (domäner i kallor eller värdet i licens)
OPPNA_DOMANER = ("datatourisme", "data.gouv.fr", "opendatahub", "dadosabertos.turismodeportugal", "dados.gov.pt",
                 "opendata.euskadi", "ribeirasacra.org")
OPPNA_LICENSER = ("cc0", "cc by", "cc-by", "licence ouverte", "etalab", "odbl", "open licence")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def sidtext(url):
    if not url:
        return ""
    f = sidfil(url)
    if not f.exists():
        return ""
    try:
        d = json.loads(f.read_text())
    except ValueError:
        return ""
    return d[0] if isinstance(d, list) else ""


# Det exporten hittar på en webbsida (druvor, bär-/fruktvin) sparas per adress i sidinfo.json, så att exporten kan
# köras utan de sparade sidorna (cache/sidor, flera hundra MB), t.ex. i veckojobbet på GitHub.
SIDINFO_FIL = HAR / "sidinfo.json"
SIDINFO = json.loads(SIDINFO_FIL.read_text()) if SIDINFO_FIL.exists() else {}


def sidinfo(url):
    """{"d": druvor som nämns, "f": 1 om bär-/fruktvin nämns} för en webbsida, ur sidan om den finns, annars ur sidinfo.json."""
    if not url:
        return {}
    text = sidtext(url)
    if text.strip():
        info = {"d": [namn for namn, rx in RE_DRUVOR if rx.search(text)]}
        if RE_FRUKTVIN.search(text):
            info["f"] = 1
        SIDINFO[url] = info
    return SIDINFO.get(url, {})


def druvor(v):
    hittade = set(sidinfo(v.get("webb")).get("d", [])) | set(sidinfo(v.get("provningssida")).get("d", []))
    return [namn for namn, _ in RE_DRUVOR if namn in hittade][:12]


def fruktord(v):
    """Text som fruktvin() söker i: bär-/fruktvin nämns på webbplatsen eller provningssidan."""
    return "fruktvin" if sidinfo(v.get("webb")).get("f") or sidinfo(v.get("provningssida")).get("f") else ""


# Valuta i utdraget -> hur den visas
VALUTOR = [(r"€|eur\b|euro", "€", "post"), (r"chf|fr\.", "CHF", "post"), (r"£|gbp", "£", "pre"), (r"ft\b|huf", "Ft", "post"),
           (r"kc\b|czk", "Kč", "post"), (r"zl\b|pln", "zł", "post"), (r"sek|dkk|kr\b", "kr", "post"), (r"lei\b|ron\b", "lei", "post"),
           (r"rsd|din\b", "RSD", "post"), (r"tl\b|₺", "₺", "post"), (r"gel\b|₾", "₾", "post"), (r"amd", "AMD", "post"),
           (r"лв|лева", "лв", "post"), (r"грн", "₴", "post"), (r"kn\b", "kn", "post"), (r"mdl", "MDL", "post")]
RE_BELOPP = re.compile(r"(?:(€|£|chf)\s?(\d{1,4}(?:[.,]\d{1,2})?))|(?:(?<![\d.,])(\d{1,3}(?:[ .]\d{3})+(?:,\d{1,2})?|\d{1,6}(?:[.,]\d{1,2})?)\s?(" +
                       "|".join(v[0] for v in VALUTOR) + r"))")
RE_PER_PERSON = re.compile(r"person|pers\b|p\.\s?p\.|pax\b|adulte|adult|persona|pessoa|\bfo\b|fore|osob|kisi|ατομο|човек|"
                           r"a testa|pro gast|par pers|por pers|per pers|pro pers")


# Visad valuta -> ISO-kod (kr och lei beror på landet)
ISO = {"€": "EUR", "CHF": "CHF", "£": "GBP", "Ft": "HUF", "Kč": "CZK", "zł": "PLN", "RSD": "RSD", "₺": "TRY", "₾": "GEL",
       "AMD": "AMD", "лв": "BGN", "₴": "UAH", "kn": "HRK", "MDL": "MDL"}


def iso_kod(visning, land):
    if visning == "kr":
        return {"SE": "SEK", "DK": "DKK", "NO": "NOK", "IS": "ISK"}.get(land, "SEK")
    if visning == "lei":
        return "MDL" if land == "MD" else "RON"
    return ISO.get(visning)


def ecb_kurser():
    """Euro i andra valutor (ECB:s referenskurser). Sparas i app/kurser.json; används om ECB inte svarar."""
    import urllib.request
    fil = APP / "kurser.json"
    try:
        req = urllib.request.Request("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",
                                     headers={"User-Agent": "EuropeanWineRoutes-datahamtare/0.1"})
        xml = urllib.request.urlopen(req, timeout=30).read().decode()
        kurser = {c: float(r) for c, r in re.findall(r"currency='([A-Z]{3})' rate='([0-9.]+)'", xml)}
        datum = re.search(r"time='([0-9-]+)'", xml).group(1)
        if len(kurser) > 20:
            # Fasta kurser för valutor som ersatts av euron (priser på gamla sidor)
            kurser.update({"EUR": 1.0, "BGN": 1.95583, "HRK": 7.5345})
            fil.write_text(json.dumps({"datum": datum, "kurser": kurser}, indent=1))
    except Exception as e:  # noqa: BLE001
        print("ECB svarade inte, använder sparade kurser:", e)
    return json.loads(fil.read_text()) if fil.exists() else {"datum": "", "kurser": {"EUR": 1.0}}


def rent_pris(utdrag, land=""):
    """"…precio: 25€/persona. ninos…" -> ("25 €", True, "EUR", 25, 25). Flera priser -> "5–12 €".
    (None, False, None, 0, 0) om inget rimligt pris finns."""
    if not utdrag:
        return None, False, None, 0, 0
    belopp, enhet = [], None
    for m in RE_BELOPP.finditer(utdrag):
        sym, tal = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        for rx, visning, plats in VALUTOR:
            if re.fullmatch(rx, sym):
                break
        else:
            continue
        if enhet and enhet[0] != visning:
            continue  # bara en valuta
        t = tal.replace(" ", "")
        t = t.replace(".", "").replace(",", ".") if re.search(r"[.,]\d{3}\b", t) or "," in t else t
        try:
            v = float(t)
        except ValueError:
            continue
        gräns = 300 if visning in ("€", "CHF", "£") else 100000
        if 0 < v <= gräns:
            belopp.append(v)
            enhet = (visning, plats)
    if not belopp:
        return None, False, None, 0, 0
    def f(v):
        return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",") if v % 1 else f"{int(v)}"
    lo, hi = min(belopp), max(belopp)
    tal = f(lo) if lo == hi else f"{f(lo)}–{f(hi)}"
    text = f"{enhet[0]}{tal}" if enhet[1] == "pre" else f"{tal} {enhet[0]}"
    return text, bool(RE_PER_PERSON.search(utdrag)), iso_kod(enhet[0], land), lo, hi


def domaner(kallor):
    ut = []
    for k in kallor or []:
        d = urlparse(k if "://" in k else "https://" + k).netloc.removeprefix("www.")
        if d and d not in ut:
            ut.append(d)
    return ut[:4]


def oklar(v, doms):
    if not v.get("provning_manuell") and not v.get("kallor"):
        return False  # bara OSM och vingårdens egen webbplats
    lic = norm(v.get("licens") or "")
    if any(l in lic for l in OPPNA_LICENSER):
        return False
    if any(o in d for d in doms for o in OPPNA_DOMANER):
        return False
    return bool(doms)


def regioner(land, vingardar):
    """Region per vingård: ur den handgjorda listan, annars närmaste vingård i listan inom 15 km."""
    fil = HAR / f"handgjord_{land}.json"
    if not fil.exists():
        return {}
    lista = json.loads(fil.read_text())
    per_id, punkter = {}, []
    for x in lista:
        r = x.get("region") or x.get("regione")
        if not r:
            continue
        per_id[x.get("osm") or f"h{land}{nyckel(x['namn'])}"] = r
        if "lat" in x:
            punkter.append((x["lat"], x["lon"], r))
    ut = {}
    rutnat = {}
    for p in punkter:
        rutnat.setdefault((round(p[0], 1), round(p[1], 1)), []).append(p)
    for v in vingardar:
        if v["id"] in per_id:
            ut[v["id"]] = per_id[v["id"]]
            continue
        bast, bd = None, 15.0
        for dx in (-0.1, 0, 0.1):
            for dy in (-0.1, 0, 0.1):
                for p in rutnat.get((round(v["lat"] + dx, 1), round(v["lon"] + dy, 1)), []):
                    d = math.hypot(p[0] - v["lat"], (p[1] - v["lon"]) * math.cos(math.radians(v["lat"]))) * 111
                    if d < bd:
                        bast, bd = p[2], d
        if bast:
            ut[v["id"]] = bast
    return ut


# Butiker, barer och enoteche utan egen webbplats är nästan alltid vinbutiker i stan (OSM tourism=wine_cellar)
RE_INTE_VINGARD = re.compile(r"\b(caviste|cave [àa] vin|wine bar|weinbar|bar [àa] vin|enoteca|vinoteca|wine shop|weinhandel|"
                             r"weinhandlung|getränke|liquor|brewery|brauerei)\b", re.I)
RE_VINGARD = re.compile(r"weingut|wein\.?gut|winzer|weinbau|heurig|buschensch|weinhof|winery|vineyard|domaine|ch[âa]teau|"
                        r"cantina|bodega|quinta|adega|vina[řr]stv|vinarija|pince|azienda|tenuta|podere|kellerei|sektgut", re.I)


def bortlista():
    """Poster som inte är vingårdar (bort.json): (land, namn)."""
    f = HAR / "bort.json"
    if not f.exists():
        return set()
    return {(p.get("land", "").upper(), p["namn"]) for p in json.loads(f.read_text())["poster"]}


# Vin av bär eller frukt (vanligt i Norden och Baltikum); cider räknas inte, den gör många druvodlare också
RE_FRUKTVIN = re.compile(r"marjaviin|hedelmaviini|berry wine|fruit wine|barvin|fruktvin|marjavein|puuviljavein|ogu vin|auglu vin|"
                         r"vaisiu vyn|uogu vyn|fruchtwein|obstwein|frukt-/barvin")


def fruktlista():
    f = HAR / "fruktvin.json"
    if not f.exists():
        return set()
    return {(p.get("land", "").upper(), p["namn"]) for p in json.loads(f.read_text())["poster"]}


def fruktvin(v, land, frukt, druvor, sidtext):
    """2 = vin av bär eller frukt och inte druvor (egen lista), 1 = gör (också) det enligt insamlingen eller webbplatsen
    (som inte nämner druvor), 0 = inget känt."""
    if (land.upper(), v["namn"]) in frukt:
        return 2
    if RE_FRUKTVIN.search(norm(v.get("anmarkning") or "")):
        return 1
    return 1 if not druvor and RE_FRUKTVIN.search(sidtext) else 0


RE_FRIMEJL = re.compile(r"^(www\.)?(gmail|googlemail|hotmail|outlook|live|yahoo|icloud|aol|gmx|web|libero|orange|free|wanadoo|"
                        r"t-online|seznam|wp|o2|abv|mail|yandex|facebook|instagram)\.[a-z.]+$")


def rent_webb(w):
    """Rättar webbadresser som egentligen är mejladresser ("http://info@vingard.com") eller en mejltjänst ("gmail.com").
    Ger (webbadress eller None, mejladress eller None)."""
    u = urlparse(w if "://" in w else "http://" + w)
    host = (u.hostname or "").lower()
    if "@" in w.split("://", 1)[-1].split("/", 1)[0]:
        rest = w.split("://", 1)[-1].split("/", 1)[0]
        rest = re.sub(r"^www\.", "", rest)
        mejl = rest if re.fullmatch(r"[^@\s]+@[a-z0-9-]+(\.[a-z0-9-]+)+", rest.lower()) else None
        doman = rest.split("@", 1)[1].lower()
        if mejl and not RE_FRIMEJL.match(doman):
            return "https://" + doman, mejl  # info@vingard.com → vingårdens egen domän
        return None, mejl
    if not host or "." not in host or RE_FRIMEJL.match(host):
        return None, None
    return w, None


def inte_vingard(v, land, bort):
    if (land.upper(), v["namn"]) in bort or ("", v["namn"]) in bort:
        return True
    return bool(RE_INTE_VINGARD.search(v["namn"]) and not RE_VINGARD.search(v["namn"]) and not v.get("webb"))


def main():
    bara_oppna = "--bara-oppna" in sys.argv
    APP.mkdir(exist_ok=True)
    kurser = ecb_kurser()
    alla, per_land, sedda = [], {}, set()
    bort, borttagna = bortlista(), 0
    frukt, antal_frukt = fruktlista(), 0
    for fil in sorted(UT.glob("vingardar_*.json")):
        land = fil.stem.split("_")[1]
        vingardar = json.loads(fil.read_text())
        reg = regioner(land, vingardar)
        n = 0
        for v in vingardar:
            if "provning" not in v or v["id"] in sedda:
                continue  # landet är inte genomsökt än, eller vingården finns redan (OSM-objekt nära en gräns)
            sedda.add(v["id"])
            if inte_vingard(v, land, bort):
                borttagna += 1
                continue
            if not (27 <= v["lat"] <= 72 and -32 <= v["lon"] <= 53):
                continue  # utomeuropeiska delar (Réunion, Nya Kaledonien m.fl.); Kanarieöarna och Azorerna är med
            doms = domaner(v.get("kallor"))
            q = oklar(v, doms)
            if bara_oppna and q:
                continue
            p = {"ja": 2, "troligen": 1}.get(v["provning"], 0)
            o = {"i": v["id"], "n": v["namn"], "la": round(v["lat"], 5), "lo": round(v["lon"], 5), "c": land.upper()}
            for kort, lang in (("o", "ort"), ("a", "adress"), ("w", "webb"), ("t", "telefon"), ("m", "mejl"),
                               ("h", "oppettider"), ("ps", "provningssida")):
                if v.get(lang):
                    o[kort] = v[lang]
            if o.get("w"):
                w, mejl = rent_webb(o["w"])
                if w:
                    o["w"] = w
                else:
                    del o["w"]
                if mejl and not o.get("m"):
                    o["m"] = mejl
            pris, per_person, kod, lo, hi = rent_pris(v.get("pris_utdrag"), land.upper())
            if pris:
                o["pr"] = pris
                if per_person:
                    o["pp"] = 1
                if kod:
                    o["pc"], o["pl"], o["ph"] = kod, lo, hi
            if reg.get(v["id"]):
                o["r"] = reg[v["id"]]
            if p:
                o["p"] = p
            if v.get("vinstuga"):
                o["s"] = 1
            if v.get("bokning_nämns"):
                o["b"] = 1
            if v.get("lage") == "ort":
                o["x"] = 1
            d = druvor(v)
            if d:
                o["d"] = d
            f = fruktvin(v, land, frukt, d, fruktord(v))
            if f:
                o["f"] = f
                antal_frukt += 1
            if doms:
                o["k"] = doms
            if q:
                o["q"] = 1
            alla.append(o)
            n += 1
        per_land[land.upper()] = n
    data = json.dumps({"version": date.today().isoformat(), "rates": kurser["kurser"], "ratesDate": kurser["datum"], "wineries": alla}, ensure_ascii=False, separators=(",", ":"))
    (APP / "vingardar.json").write_text(data)
    # Packad kopia: följer med appen (assets) och hämtas av appen högst en gång i veckan
    with gzip.GzipFile(APP / "vingardar.json.gz", "wb", mtime=0) as f:
        f.write(data.encode())
    SIDINFO_FIL.write_text(json.dumps(dict(sorted(SIDINFO.items())), ensure_ascii=False, separators=(",", ":")))
    (APP / "index.json").write_text(json.dumps({"version": date.today().isoformat(), "count": len(alla),
                                                "countries": per_land}, ensure_ascii=False, indent=1))
    storlek = (APP / "vingardar.json").stat().st_size / 1e6
    print(f"{len(alla)} vingårdar i {len(per_land)} länder, {storlek:.1f} MB ({borttagna} som inte är vingårdar borttagna, {antal_frukt} med frukt- och bärvin)")
    print(f"  provning ja {sum(1 for o in alla if o.get('p') == 2)}, troligen {sum(1 for o in alla if o.get('p') == 1)}, "
          f"vinstugor {sum(1 for o in alla if o.get('s'))}, med druvor {sum(1 for o in alla if o.get('d'))}, "
          f"med region {sum(1 for o in alla if o.get('r'))}, oklar licens {sum(1 for o in alla if o.get('q'))}")


if __name__ == "__main__":
    main()
