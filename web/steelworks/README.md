# Steelworks start-environment dataset

Het begin van het spel: de speler start op het terrein van zijn
**dichtstbijzijnde staalfabriek**, in een realistische omgeving met de
**rivier/waterdelta** waaraan die ligt. Geen foto's of derde-partij-tiles:
de omgeving wordt procedureel opgebouwd uit **echte OpenStreetMap-vectoren**
(fabrieks-footprints, rivierlopen, waterpolygonen, kustlijn, spoor, wegen).

## Bestanden

- `data/index.json` — wereldwijde index van staalfabrieken (id, naam,
  lat/lon; `detail: true` waar terreindata beschikbaar is). Gebouwd uit
  drie Overpass-strategieën: exacte tags (`man_made=works` +
  `product=steel|pig_iron|iron`, `industrial=steel|steelworks|…`) plus een
  meertalige naam-zoektocht (Steelworks/Stahlwerk/Hüttenwerk/aciérie/
  siderúrgica/製鉄所/钢铁/제철소/металлургический + bekende operators zoals
  Tata/ArcelorMittal/POSCO/Baowu/Nippon Steel), gededupliceerd op 2,5 km.
- `data/sites/<id>.json` — terrein per fabriek in **lokale meters** rond
  het fabriekscentrum (x = oost, y = zuid op scherm): `buildings`
  (footprints + oppervlak + evt. hoogte), `rivers` (polylines met naam,
  river/canal), `water` (polygonen), `coast` (kustlijn), `rail`, `roads`,
  `delta` (rivier + kust ≤ 20 km), `coast_nearby_km`, `river_names`.
- Gegenereerd door `tools/build_steel_sites.py` (gecachet in
  `tools/.steel_cache/`, gitignored).

## Licentie & attributie

Kaartdata **© OpenStreetMap-bijdragers, ODbL 1.0** — de attributie is in
elk databestand ge-embed en wordt in de game-UI getoond (verplicht).
Er worden geen foto's gescrapet of satelliet-tiles vendored.

## Uitbreiden naar meer locaties

```bash
python3 tools/build_steel_sites.py index        # ververs wereldindex
python3 tools/build_steel_sites.py details 48   # gecureerde subset
python3 tools/build_steel_sites.py site w6320127 …  # losse site(s) per id
```

De gecureerde lijst (CURATED in het script) dekt alle continenten; elke
extra site is één Overpass-call (~200 KB). De pagina valt voor een
niet-gedetailleerde fabriek automatisch terug op de dichtstbijzijnde site
mét terrein en meldt dat aan de speler.

## Rivieren → latere mijnbouw

De `rivers`-polylines (met naam) zijn bewust volledig bewaard: dit zijn de
aanknopingspunten voor de geplande mijnbouwactiviteiten op de rivier
(grondstofwinning), zodat die later dezelfde echte geometrie gebruiken.
