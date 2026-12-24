# European Wine Routes – data

Datafilen som appen European Wine Routes hämtar (högst en gång i veckan): vingårdar i Europa där man kan prova vin.

- `app/vingardar.json.gz` – alla vingårdar (gzip-komprimerad JSON med korta fältnamn, se `data/exportera_app.py` i appens kodrepo).
- `app/index.json` – version och antal per land.

## Källor och licenser

- Vingårdar och koordinater © OpenStreetMaps bidragsgivare, tillgängliga under Open Database License (ODbL 1.0): https://www.openstreetmap.org/copyright
- Turistdata: DATAtourisme (Licence Ouverte 2.0), Open Data Hub Sydtyrolen (CC0), Turismo de Portugal RNAAT (CC BY), Open Data Euskadi (CC BY) och regionala vinodlarföreningar.
- Valutakurser: Europeiska centralbankens referenskurser.
- Druvor, provningar och priser kommer från vingårdarnas egna webbplatser.

Kontakt: kontakt@claraverba.com

## Datakedjan och veckouppdateringen

Mappen `datakedja/` innehåller skripten som bygger datafilen, och arbetsflödet *Uppdatera vingårdar*
(`.github/workflows/uppdatera.yml`) kör dem varje måndag natt:

1. `hamta_osm.py`: vingårdar ur OpenStreetMap (Overpass).
2. `handgjord.py`: slår ihop med de handgjorda listorna `handgjord_<land>.json` (insamlade ur turistregister,
   vinodlarföreningar och vingårdarnas egna webbplatser).
3. `sok_provning.py`: söker igenom nya vingårdars webbplatser efter provning (robots.txt respekteras).
4. `exportera_app.py`: skriver `app/vingardar.json.gz` och `app/index.json`, med ECB:s växelkurser.

Filen publiceras bara om antalet vingårdar inte har minskat med mer än 10 % totalt eller 20 % i något land med minst 50.

## Data pipeline and weekly update

`datakedja/` holds the scripts that build the data file; the *Uppdatera vingårdar* workflow runs them every Monday night.
