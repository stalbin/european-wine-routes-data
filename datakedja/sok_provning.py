#!/usr/bin/env python3
"""Söker igenom vingårdarnas webbplatser efter tecken på vinprovning.

Användning: python3 sok_provning.py de fr
Läser ut/vingardar_<land>.json (från hamta_osm.py), hämtar varje webbplats
startsida (en sida per vingård, robots.txt respekteras) och skriver
cache/provning_<land>.json och ut/vingardar_<land>.json med fältet "provning".

provning:
  ja        OSM säger uttryckligen att provning finns
  troligen  webbplatsen nämner provning
  okand     webbplatsen nämner inte provning (eller går inte att läsa)
  nej       OSM säger uttryckligen nej
Resultaten sparas i cache/provning_<land>.json och återanvänds: bara nya webbplatser och sådana som
inte gick att läsa söks. Sidorna sparas i cache/sidor/; --om söker och hämtar allt på nytt.
"""
import json
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

HAR = Path(__file__).resolve().parent
CACHE = HAR / "cache"
UT = HAR / "ut"
UA = "EuropeanWineRoutes-datahamtare/0.1"
TRADAR = 16
TIDSGRANS = 12
OM = "--om" in sys.argv  # hämta sidorna på nytt; utan --om analyseras sparade sidor


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


# Ord som tyder på provning, utan accenter och med gemener.
# Starka ord räcker ensamma. Svaga ord ("degustation" kan vara en smaknotis)
# räknas bara med ett sammanhangsord i närheten eller som menylänk.
STARKA = [
    # tyska
    r"weinproben?", r"weinverkostung(en)?", r"probierstube", r"sektproben?", r"kellerfuhrung(en)?",
    # franska
    r"caveau", r"venez deguster", r"deguster nos vins", r"oenotourisme", r"visites? de (la )?caves?",
    r"visites? et degustations?", r"degustations? gratuite", r"degustations? sur",
    r"degustations? (et|&) vente", r"vente (et|&) degustations?", r"degustation de nos vins",
    # engelska
    r"wine tastings?", r"tasting room", r"cellar door", r"tasting tours?", r"winery tours?",
    # italienska
    r"degustazion[ei] (di )?vini", r"degustazion[ei] guidat[ae]", r"degustazion[ei] in cantina",
    r"visit[ae] (e degustazion[ei] )?in cantina", r"visite e degustazioni", r"enoturismo",
    # spanska och katalanska
    r"catas? de vinos?", r"catas? (y|de) degustacion", r"visitas? (a la )?bodegas?", r"visita y cata",
    r"visitas? guiadas?", r"enoturisme", r"tast de vins",
    # portugisiska
    r"provas? de vinhos?", r"visitas? (a|e) adegas?", r"visitas? e provas?",
    # övriga
    r"borkostol\w*", r"ochutnavk\w*", r"vinsmagning\w*", r"vingardsrundvisning\w*", r"rundvisning\w* (i|pa) vin\w*", r"wijnproeverij\w*",
    # svenska (utan prickar: vingardsbesok)
    r"vinprovning\w*", r"vinprovar\w*", r"vingardsbesok\w*", r"vingardsvisning\w*", r"vingardsrundtur\w*",
    r"guidade? turer? (i|pa) vingarden", r"guidad visning", r"provsmakning\w*",
    r"degustari de vin\w*", r"kusanje vina", r"sarap tad[iı]m\w*",
]
SVAGA = [r"degustations?", r"verkostung(en)?", r"tastings?", r"vinothek", r"degustazion[ei]",
         r"degustacion(es)?", r"degustac(ao|oes)", r"catas?", r"provas?", r"degustace", r"degustacij[aeu]",
         r"degustacia", r"degustare", r"provning(ar)?", r"guidade? turer?", r"visning(ar)?", r"smagning(er)?", r"rundvisning(er)?", r"degustacj[aei]", r"дегустаци\w*", r"γευσιγνωσι\w*", r"tad[iı]m"]
SAMMANHANG = [
    r"venez", r"sur rendez", r"sur rdv", r"horaires", r"ouvert", r"accueil", r"reserv", r"rezerv", r"visit",
    r"tarif", r"groupe", r"buchen", r"anmeld", r"offnungszeit", r"geoffnet", r"besuch", r"termin",
    r"gruppe", r"vereinbarung", r"herzlich", r"gerne?\b", r"bereit", r"einlad", r"fragen sie",
    r"book", r"open", r"appointment", r"prenot", r"orari", r"apert", r"appuntamento", r"prezz",
    r"horario", r"abiert", r"cita previa", r"precio", r"marcac", r"preco", r"foglal", r"objedn",
    r"otevr", r"cena\b", r"cijena", r"cennik", r"pris\b", r"bestil", r"aben", r"program",
    r"boka", r"bokning", r"valkomm", r"oppettid", r"oppet", r"sommar", r"grupp", r"kronor", r"kr\b", r"bestil", r"abent", r"abning", r"velkom",
    r"брон", r"κρατησ", r"επισκεψ",
]
BOKNING = [
    r"buchen", r"buchung", r"reservier", r"anmeldung", r"nach vereinbarung", r"auf anfrage",
    r"reserver", r"reservation", r"sur rendez-vous", r"sur rdv",
    r"book now", r"booking", r"by appointment", r"prenota", r"su appuntamento",
    r"boka", r"bokning", r"reserva", r"cita previa", r"marcacao", r"rezerv", r"foglal", r"objedn", r"bestil",
    r"брон", r"κρατησ",
]


def _re(ord_):
    return re.compile(r"\b(" + "|".join(ord_) + r")\b")


RE_STARKA, RE_SVAGA, RE_SAMMANHANG = _re(STARKA), _re(SVAGA), re.compile("|".join(SAMMANHANG))
RE_BOKNING = re.compile(r"\b(" + "|".join(BOKNING) + r")")
VALUTA = r"(?:€|eur\b|euro|chf|fr\.|ft\b|huf|kc\b|czk|lei\b|ron\b|zl\b|pln|kr\b|dkk|sek|gbp|£|gel\b|₾|amd|лв|лева|грн|tl\b|₺|kn\b|rsd|din\b|mdl)"
RE_PRIS = re.compile(r"(\d{1,3}(?:[ .,]?\d{3})?(?:[.,]\d{1,2})?\s?" + VALUTA + r"|(?:€|£|chf)\s?\d{1,4}(?:[.,]\d{1,2})?)")
# Ett pris räknas bara med ett av dessa i närheten, och inte med frakt eller köp
RE_PRIS_JA = re.compile(r"person|p\.\s?p\.|pers\b|preis|prix|tarif|kosten|cout|price|pro gast|par adulte|"
                        r"prezzo|a testa|precio|por persona|preco|por pessoa|pax\b|osob|fo\b|fore|cena|cijena|"
                        r"cennik|pris\b|per pers|kr/pers|kr per|човек|ατομο|kisi")
RE_PRIS_NEJ = re.compile(r"versand|liefer|livraison|frais de port|shipping|achat|bestell|warenkorb|panier|"
                         r"bouteille|flasche|0,75|75 ?cl|spedizion|carrello|bottiglia|envio|carrito|botella|"
                         r"garrafa|portes|doprav|kosik|lahev|szallit|kosar|palack|cart\b|bottle|delivery")
# Vinstugor där vingården serverar sitt eget vin (Tyskland, Österrike, Sydtyrolen)
RE_VINSTUGA = re.compile(r"\b(strau(ss|ß)wirtschaft\w*|strau(ss|ß)enwirtschaft|besenwirtschaft\w*|\w*besen\b|"
                         r"heckenwirtschaft\w*|hackerwirtschaft\w*|ha(c)?kerwirtschaft|gutsausschank\w*|"
                         r"buschenschank\w*|heurige[rn]?|radlewirtschaft|schankwirtschaft|weinschanke|"
                         r"strau(ss|ß)e\b|buschenschenke)")
NARA = 120  # tecken runt ett ord som räknas som "i närheten"

session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en;q=0.9,*;q=0.5"})


def tillatet(url: str) -> bool:
    p = urlparse(url)
    rp = RobotFileParser()
    try:
        r = session.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=TIDSGRANS)
        if r.status_code >= 400:
            return True
        rp.parse(r.text.splitlines())
        return rp.can_fetch(UA, url)
    except requests.RequestException:
        return True


def utdrag(text: str, m: re.Match) -> str:
    a, b = max(0, m.start() - 60), min(len(text), m.end() + 60)
    return " ".join(text[a:b].split())


SIDOR = CACHE / "sidor"


def sidfil(url: str) -> Path:
    import hashlib
    return SIDOR / (hashlib.sha1(url.encode()).hexdigest() + ".json")


def hamta_sida(url: str):
    """Returnerar (text, länkar, slutlig url) eller en felsträng. Sparas i cache/sidor/."""
    f = sidfil(url)
    if f.exists() and not OM:
        d = json.loads(f.read_text())
        return d if isinstance(d, str) else tuple(d)
    res = _hamta_sida(url)
    SIDOR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(res, ensure_ascii=False))
    return res


def _hamta_sida(url: str):
    try:
        r = session.get(url, timeout=TIDSGRANS, allow_redirects=True)
    except requests.RequestException as e:
        return type(e).__name__
    if r.status_code >= 400:
        return f"HTTP {r.status_code}"
    if "html" not in r.headers.get("content-type", "html"):
        return "inte html"
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    lankar = []
    for a in soup.find_all("a", href=True):
        etikett = norm(a.get_text(" ")) + " " + norm(a["href"]).replace("-", " ").replace("_", " ").replace("/", " ")
        lankar.append((etikett, urljoin(r.url, a["href"])))
    return norm(soup.get_text(" ")), lankar[:400], r.url


def hitta(text: str):
    """Första träffen på provning: starkt ord, eller svagt ord med sammanhang i närheten."""
    m = RE_STARKA.search(text)
    if m:
        return m
    for m in RE_SVAGA.finditer(text):
        omgivning = text[max(0, m.start() - NARA):m.start()] + " | " + text[m.end():m.end() + NARA]
        if RE_SAMMANHANG.search(omgivning):
            return m
    return None


def detaljer(text: str, res: dict):
    """Bokning och pris i närheten av provningsorden."""
    for m in list(RE_STARKA.finditer(text)) + list(RE_SVAGA.finditer(text)):
        omr = text[max(0, m.start() - 200):m.end() + 300]
        if "bokning" not in res and (b := RE_BOKNING.search(omr)):
            res["bokning"] = b.group(1)
        if "pris" not in res:
            for p in RE_PRIS.finditer(omr):
                nara = omr[max(0, p.start() - 50):p.end() + 40]
                if RE_PRIS_JA.search(nara) and not RE_PRIS_NEJ.search(nara):
                    res["pris"] = " ".join(omr[max(0, p.start() - 60):p.end() + 20].split())
                    break


# Webbplatser som inte är vingårdens egen
ANDRAS = ("facebook.com", "instagram.com", "unesco.org", "wikipedia.org", "turistautak.hu", "tripadvisor.",
          "google.", "youtube.com", "linkedin.com", "twitter.com", "x.com", "booking.com", "yelp.")


def sok(url: str) -> dict:
    if any(d in urlparse(url).netloc for d in ANDRAS):
        return {"status": "andras"}
    if not sidfil(url).exists() and not tillatet(url):
        return {"status": "sparrad"}
    sida = hamta_sida(url)
    if isinstance(sida, str):
        return {"status": "fel", "fel": sida}
    text, lankar, slut = sida
    res = {"status": "ok", "ord": len(text.split())}
    if m := hitta(text):
        res["provning"] = m.group(1)
        res["utdrag"] = utdrag(text, m)
    # Menylänk till en provningssida på samma webbplats: läs den också
    doman = urlparse(slut).netloc.removeprefix("www.")
    kandidater = [u for e, u in lankar
                  if urlparse(u).netloc.removeprefix("www.") == doman and urlparse(u).path.strip("/")
                  and (RE_STARKA.search(e) or RE_SVAGA.search(e))]
    kandidater.sort(key=lambda u: not RE_STARKA.search(norm(u).replace("-", " ")))
    if kandidater:
        res["provningssida"] = kandidater[0]
        undersida = hamta_sida(kandidater[0])
        if not isinstance(undersida, str):
            utext = undersida[0]
            if "provning" not in res and (m := hitta(utext) or RE_SVAGA.search(utext)):
                # En egen sida om provning räcker, även med bara svaga ord
                res["provning"] = m.group(1)
                res["utdrag"] = utdrag(utext, m)
            detaljer(utext, res)
    detaljer(text, res)
    if m := RE_VINSTUGA.search(text):
        res["vinstuga"] = m.group(1)
    if "provning" not in res:
        res.pop("provningssida", None)
        res.pop("bokning", None)
        res.pop("pris", None)
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    om = "--om" in sys.argv
    for land in args or ["de", "fr"]:
        land = land.lower()
        fil_v = UT / f"vingardar_{land}.json"
        fil_c = CACHE / f"provning_{land}.json"
        vingardar = json.loads(fil_v.read_text())
        # Tidigare sökningar återanvänds; bara nya webbplatser och sådana som inte gick att läsa söks (--om söker alla).
        cache = {} if om or not fil_c.exists() else {
            u: s for u, s in json.loads(fil_c.read_text()).items() if s.get("status") != "fel"}
        att_soka = sorted({v["webb"] for v in vingardar if v["webb"] and v["webb"] not in cache})
        print(f"{land.upper()}: söker {len(att_soka)} webbplatser", flush=True)
        with ThreadPoolExecutor(TRADAR) as ex:
            framtid = {ex.submit(sok, u): u for u in att_soka}
            for i, f in enumerate(as_completed(framtid), 1):
                try:
                    cache[framtid[f]] = f.result()
                except Exception as e:  # noqa: BLE001 – en trasig adress ska inte stoppa hela landet
                    cache[framtid[f]] = {"status": "fel", "fel": f"{type(e).__name__}: {e}"[:200]}
                if i % 200 == 0:
                    print(f"  {i}/{len(att_soka)}", flush=True)
                    fil_c.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        fil_c.write_text(json.dumps(cache, ensure_ascii=False, indent=1))

        for v in vingardar:
            s = cache.get(v["webb"]) if v["webb"] else None
            if v["provning_osm"] in ("yes", "bokning") or v.get("provning_manuell") == "ja":
                v["provning"] = "ja"
            elif v["provning_osm"] == "no":
                v["provning"] = "nej"
            elif (s and s.get("provning")) or v.get("provning_manuell") == "troligen":
                v["provning"] = "troligen"
            else:
                v["provning"] = "okand"
            v["provningssida"] = s.get("provningssida") if s else None
            v["bokning_nämns"] = bool(s and s.get("bokning"))
            v["pris_utdrag"] = s.get("pris") if s else None
            v["vinstuga"] = bool(RE_VINSTUGA.search(norm(v["namn"])) or (s and s.get("vinstuga"))
                                 or v.get("vinstuga_manuell"))
        fil_v.write_text(json.dumps(vingardar, ensure_ascii=False, indent=1))

        from collections import Counter
        print(f"{land.upper()}:", dict(Counter(v["provning"] for v in vingardar)),
              "| vinstugor:", sum(1 for v in vingardar if v["vinstuga"]),
              "| webb:", dict(Counter(s["status"] for s in cache.values())))


if __name__ == "__main__":
    main()
